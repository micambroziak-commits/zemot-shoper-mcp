"""Klient API (token, 429, stronicowanie, brak sekretów w logach) i narzędzia odczytu."""
import asyncio
import logging

import pytest

from zemot_shoper_mcp import odczyt, serwer
from zemot_shoper_mcp.api import BladApi, Ogranicznik, ShoperKlient
from zemot_shoper_mcp.konfiguracja import Konfiguracja, ustaw_log


def test_token_raz_i_ponowienie_po_429(ctx, atrapa, czekania):
    atrapa.wymus_429 = 2
    p = ctx.klient.get("products", 1)
    assert p["code"] == "LZD-2247"
    assert [c for c in czekania if c >= 0.5] == [1.0, 1.0]  # Retry-After
    ctx.klient.get("products", 2)
    assert sum(1 for m, s, _ in atrapa.zapytania if s == "auth") == 1


def test_wygasly_token_odswiezany(ctx, atrapa):
    ctx.klient.get("products", 1)
    atrapa.token = "NOWY-TOKEN-777"  # stary token przestaje działać → 401 → ponowne logowanie
    assert ctx.klient.get("products", 2)["code"] == "WES-100"
    assert sum(1 for m, s, _ in atrapa.zapytania if s == "auth") == 2


def test_zle_haslo_bez_hasla_w_komunikacie(tmp_path, atrapa):
    konf = Konfiguracja(url="https://zemot.test", login="api_user", haslo="zle-haslo-xyz", folder=tmp_path, tempo=1000)
    k = ShoperKlient(konf, transport=atrapa.transport(), czekaj=lambda s: None)
    with pytest.raises(BladApi) as e:
        k.get("products", 1)
    assert e.value.status == 401 and "zle-haslo-xyz" not in str(e.value)


def test_log_bez_danych_dostepowych(ctx, atrapa, konf):
    ustaw_log(konf.plik_logu)
    from zemot_shoper_mcp import tresci
    tresci.wykonaj(ctx, "t", {1: {("translations", "en_GB", "seo_title"): "x"}}, True)
    logging.getLogger("zemot_shoper_mcp").info("test Bearer %s hasło %s", atrapa.token, atrapa.haslo)
    tekst = konf.plik_logu.read_text(encoding="utf-8")
    assert "ZAPIS PUT products/1" in tekst
    assert atrapa.token not in tekst and atrapa.haslo not in tekst


def test_stronicowanie(ctx):
    el, n = ctx.klient.lista("products")
    assert n == 62 and len(el) == 62
    el, n = ctx.klient.lista("products", maks=10)
    assert len(el) == 10 and n == 62


def test_ogranicznik_tempa():
    czas = [0.0]
    czekania = []
    o = Ogranicznik(2, zegar=lambda: czas[0], czekaj=czekania.append)
    for _ in range(3):
        o.przed_zapytaniem()
    assert czekania == [0.5, 1.0]


def test_zamowienia_filtry_i_klient(ctx):
    w = odczyt.zamowienia(ctx, "2026-11-02", "2026-11-03")
    assert [r["numer"] for r in w["wiersze"]] == [5820, 5821]
    r = {r["numer"]: r for r in w["wiersze"]}
    assert r[5820]["klient"] == "Jan Kowalski" and r[5820]["status"] == "wysłane" and r[5820]["platnosc"] == "Przelewy24"
    assert r[5821]["klient"] == "Auto-Serwis s.c." and r[5821]["kraj"] == "CZ" and r[5821]["waluta"] == "EUR"
    assert [x["numer"] for x in odczyt.zamowienia(ctx, None, None, waluta="EUR")["wiersze"]] == [5821]
    assert [x["numer"] for x in odczyt.zamowienia(ctx, None, None, status="nowe")["wiersze"]] == [5821]


def test_zamowienie_i_pozycje_csv(ctx, konf):
    z = odczyt.zamowienie(ctx, 5820)
    assert [p["kod"] for p in z["pozycje"]] == ["LZD-2247", "WES-100"] and z["kwota"] == 135.6
    w = odczyt.pozycje_zamowien(ctx, "2026-11-01", "2026-11-30", limit=2, eksport_csv=True)
    assert w["laczna_liczba"] == 5 and w["pokazano"] == 2
    assert open(w["plik_csv"], encoding="utf-8-sig").read().count("\n") == 6


def test_kupowane_razem(ctx):
    w = odczyt.kupowane_razem(ctx, "2026-11-01", "2026-11-30", min_wystapien=2)
    assert w["wiersze"] == [{"produkt_a": "LZD-2247", "nazwa_a": "LZD-2247", "produkt_b": "WES-100",
                             "nazwa_b": "WES-100", "liczba_zamowien": 2, "udzial_proc": 66.67}]


def test_produkt_i_braki(ctx, atrapa):
    p = odczyt.produkt(ctx, 1)
    assert set(p["tlumaczenia"]) == {"pl_PL", "en_GB", "de_DE"} and p["cena_zakupu"] == "40.00"
    assert p["zdjecia"]["liczba"] == 2 and p["atrybuty"] == {"31": "12V", "32": ""}
    assert [x["id_produktu"] for x in odczyt.produkty(ctx, kod="LZD")["wiersze"]] == [1]
    atrapa.produkty[2]["translations"]["en_GB"]["seo_title"] = ""
    b = odczyt.braki_w_produktach(ctx, jezyk="en_GB", id_grupy_atrybutow=3, limit=100)
    r = {x["id_produktu"]: x["braki"] for x in b["wiersze"]}
    assert "SEO tytuł en_GB" in r[2] and "atrybuty 32" in r[1] and "SEO tytuł" not in r[1]


def test_serwer_narzedzia_i_bledy(ctx):
    nazwy = {t.name for t in asyncio.run(serwer.mcp.list_tools())}
    wymagane = {"zamowienia", "zamowienie", "pozycje_zamowien", "kupowane_razem", "produkty", "produkt",
                "braki_w_produktach", "atrybuty", "kategorie", "jezyki_i_waluty", "statusy_zamowien",
                "zmien_tresc_produktu", "zmien_tresci_zbiorczo", "ustaw_atrybuty", "ustaw_cene_zakupu",
                "dodaj_zdjecie", "zmien_alt_zdjec", "ustaw_kolejnosc_zdjec", "usun_zdjecie", "braki_alt",
                "cofnij_zmiane", "dziennik_zmian"}
    assert wymagane <= nazwy
    serwer.ustaw_kontekst(ctx)
    try:
        w = serwer.zmien_tresc_produktu(1, "pl_PL", {"nazwa": "X"}, zapisz=True)
        assert "Polska nazwa" in str(w["odrzucone"])
        w = serwer.zmien_tresc_produktu(1, "en_GB", {"cena": "1"})
        assert "Nieznane pole" in w["blad"]
        w = serwer.ustaw_cene_zakupu([{"kod": "WES-100", "cena": 12.5}, {"kod": "BRAK", "cena": 1}])
        assert w["tryb"].startswith("PODGLĄD") and w["nie_znaleziono"][0]["pozycja"]["kod"] == "BRAK"
    finally:
        serwer.ustaw_kontekst(None)
