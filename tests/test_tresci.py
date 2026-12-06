"""Podgląd, kopia przed zapisem, weryfikacja, częściowa aktualizacja tłumaczeń, cofanie, dziennik, partie."""
import json

from atrapa import AtrapaShopera
from zemot_shoper_mcp import cofanie, kopie, tresci
from zemot_shoper_mcp.api import ShoperKlient
from zemot_shoper_mcp.kontekst import Kontekst

EN = {("translations", "en_GB", "description"): "<p>New <b>EN</b></p>"}


def test_podglad_nic_nie_zapisuje(ctx, atrapa, konf):
    w = tresci.wykonaj(ctx, "t", {1: EN}, zapisz_zmiany=False)
    assert w["tryb"].startswith("PODGLĄD")
    assert w["roznice"] == [{"id_produktu": 1, "kod": "LZD-2247", "jezyk": "en_GB", "pole": "description",
                             "stara": "<p>Old EN</p>", "nowa": "<p>New <b>EN</b></p>"}]
    assert atrapa.zapisy() == []
    assert not konf.folder_kopii.exists()
    assert not konf.plik_dziennika.exists()


def test_kopia_przed_zapisem_i_potwierdzenie(ctx, atrapa, konf):
    w = tresci.wykonaj(ctx, "zmien_tresc_produktu", {1: EN}, zapisz_zmiany=True)
    assert w["udane"] == [{"id_produktu": 1, "status": "zapisano i potwierdzono"}]
    kopia = json.loads(open(w["kopia"], encoding="utf-8").read())
    z = kopia["zmiany"][0]
    assert (z["id_produktu"], z["jezyk"], z["pole"], z["wartosc"]) == (1, "en_GB", "description", "<p>Old EN</p>")
    assert z["czas"]
    # kopia powstała przed PUT: w kopii jest stara wartość, a w sklepie już nowa
    assert atrapa.produkty[1]["translations"]["en_GB"]["description"] == "<p>New <b>EN</b></p>"
    # weryfikacja: po PUT był ponowny GET produktu
    metody = [(m, s) for m, s, _ in atrapa.zapytania]
    i_put = metody.index(("PUT", "products/1"))
    assert ("GET", "products/1") in metody[i_put + 1:]
    wiersze, n = kopie.czytaj_dziennik(konf)
    assert n == 1 and wiersze[0]["wynik"] == "zapisano i potwierdzono" and wiersze[0]["kod"] == "LZD-2247"


def test_html_zapisany_dokladnie(ctx, atrapa):
    html = '<div class="x">\n  <p>Opis&nbsp;<br>linia</p>\n<ul><li>a</li></ul></div>'
    tresci.wykonaj(ctx, "t", {1: {("translations", "en_GB", "description"): html}}, True)
    put = [c for m, s, c in atrapa.zapytania if m == "PUT"][0]
    assert put["translations"]["en_GB"]["description"] == html


def test_czesciowa_aktualizacja_wysyla_tylko_jeden_jezyk(ctx, atrapa):
    tresci.wykonaj(ctx, "t", {1: EN}, True)
    put = [c for m, s, c in atrapa.zapytania if m == "PUT"][0]
    assert put == {"translations": {"en_GB": {"description": "<p>New <b>EN</b></p>"}}}
    # tryb „scalanie”: pozostałe języki i pola nietknięte
    tl = atrapa.produkty[1]["translations"]
    assert tl["pl_PL"]["description"] == "<p>Stary opis</p>" and tl["de_DE"]["name"] == "Lampa zespolona DE"
    assert tl["en_GB"]["short_description"] == "short"


def test_gdy_api_kasuje_inne_jezyki_weryfikacja_to_wykrywa_i_cofniecie_przywraca(tmp_path):
    atrapa = AtrapaShopera(tryb_tlumaczen="zastepowanie")
    from zemot_shoper_mcp.konfiguracja import Konfiguracja
    konf = Konfiguracja(url="https://zemot.test", login=atrapa.login, haslo=atrapa.haslo, folder=tmp_path, tempo=1000)
    ctx = Kontekst(konf, ShoperKlient(konf, transport=atrapa.transport(), czekaj=lambda s: None))
    w = tresci.wykonaj(ctx, "t", {1: EN}, True)
    assert w["udane"] == []
    nieud = w["nieudane"][0]
    assert nieud["status"] == "zapisano, ale wykryto różnicę"
    pola = {u["pole"] for u in nieud["zmiany_uboczne"]}
    assert "translations.de_DE.description" in pola and "translations.pl_PL.description" in pola
    # przywrócenie migawki: jedno PUT ze wszystkimi tłumaczeniami (bez polskiej nazwy)
    c = cofanie.cofnij(ctx, w["id_zmiany"], None, None, zapisz_zmiany=True, przywroc_migawke=True)
    assert c["produkty"]["nieudane"] == [] or all("pl_PL.name" in str(x) for x in c["produkty"]["nieudane"])
    tl = atrapa.produkty[1]["translations"]
    assert tl["de_DE"]["description"] == "<p>Alt DE</p>"
    assert tl["en_GB"]["description"] == "<p>Old EN</p>"
    ostatni_put = [cc for m, s, cc in atrapa.zapytania if m == "PUT"][-1]
    assert "name" not in ostatni_put["translations"]["pl_PL"]


def test_weryfikacja_wykrywa_niezapisane_pole(ctx, atrapa):
    atrapa.ignoruj_put_pola = {"seo_title"}
    w = tresci.wykonaj(ctx, "t", {1: {("translations", "en_GB", "seo_title"): "Nowy tytuł"}}, True)
    assert w["nieudane"][0]["status"] == "zapisano, ale wykryto różnicę"
    assert w["nieudane"][0]["roznice"][0]["jest"] == "T"


def test_cofanie_po_id_zmiany(ctx, atrapa):
    w = tresci.wykonaj(ctx, "t", {1: EN, 2: EN}, True)
    podglad = cofanie.cofnij(ctx, w["id_zmiany"], None, None, zapisz_zmiany=False)
    assert podglad["produkty"]["liczba_zmian"] == 2
    assert atrapa.produkty[1]["translations"]["en_GB"]["description"] == "<p>New <b>EN</b></p>"
    c = cofanie.cofnij(ctx, w["id_zmiany"], None, None, zapisz_zmiany=True)
    assert len(c["produkty"]["udane"]) == 2
    assert atrapa.produkty[1]["translations"]["en_GB"]["description"] == "<p>Old EN</p>"


def test_cofanie_po_produkcie_i_dacie(ctx, atrapa):
    w = tresci.wykonaj(ctx, "t", {2: EN}, True)
    dzien = kopie.data_z_id(w["id_zmiany"])
    c = cofanie.cofnij(ctx, None, 2, dzien, zapisz_zmiany=True)
    assert c["cofana_zmiana"] == w["id_zmiany"]
    assert atrapa.produkty[2]["translations"]["en_GB"]["description"] == "<p>Old EN</p>"


def test_limit_partii_50(ctx, atrapa):
    zad = {i: EN for i in range(100, 151)}
    w = tresci.wykonaj(ctx, "t", zad, True)
    assert "najwyżej 50" in w["blad"] and atrapa.zapisy() == []


def test_partia_udane_i_nieudane(ctx, atrapa):
    atrapa.bledy_put = {101: 400}
    zad = {i: {("translations", "de_DE", "short_description"): f"neu {i}"} for i in range(100, 150)}
    w = tresci.wykonaj(ctx, "zmien_tresci_zbiorczo", zad, True)
    assert len(w["udane"]) == 49 and [x["id_produktu"] for x in w["nieudane"]] == [101]
    # odczyt przed zmianą przez /bulk (paczki po 25)
    assert sum(1 for m, s, _ in atrapa.zapytania if s == "bulk") == 2


def test_niedozwolone_pole_w_partii_odrzucone_reszta_przechodzi(ctx, atrapa):
    zad = {1: {("translations", "pl_PL", "name"): "Nowa nazwa"}, 2: EN}
    w = tresci.wykonaj(ctx, "t", zad, True)
    assert w["odrzucone"][0]["id_produktu"] == 1 and "Polska nazwa" in w["odrzucone"][0]["blad"]
    assert atrapa.produkty[1]["translations"]["pl_PL"]["name"] == "Lampa zespolona"
    assert [x["id_produktu"] for x in w["udane"]] == [2]


def test_bledny_html_odrzucony_bez_zapisu(ctx, atrapa):
    w = tresci.wykonaj(ctx, "t", {1: {("translations", "en_GB", "description"): "<p>bez zamknięcia"}}, True)
    assert "HTML" in w["odrzucone"][0]["blad"] and atrapa.zapisy() == []


def test_bez_zmian_nie_wysyla(ctx, atrapa):
    w = tresci.wykonaj(ctx, "t", {1: {("translations", "en_GB", "description"): "<p>Old EN</p>"}}, True)
    assert w["bez_zmian"] == [1] and atrapa.zapisy() == []


def test_atrybuty_i_cena_zakupu(ctx, atrapa):
    w = tresci.wykonaj(ctx, "ustaw_atrybuty", {1: {("attributes", "31"): "24V", ("attributes", "32"): "E20"}}, True)
    assert w["udane"][0]["status"] == "zapisano i potwierdzono"
    assert atrapa.produkty[1]["attributes"]["3"] == {"31": "24V", "32": "E20"}
    idp = tresci.znajdz_po_kodzie(ctx, "WES-100")
    w = tresci.wykonaj(ctx, "ustaw_cene_zakupu", {idp: {("stock", "price_buying"): 37.9}}, True)
    assert w["udane"][0]["status"] == "zapisano i potwierdzono"
    put = [c for m, s, c in atrapa.zapytania if m == "PUT"][-1]
    assert put == {"stock": {"price_buying": 37.9}}
    assert atrapa.produkty[2]["stock"]["price"] == "100.00"
