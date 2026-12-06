"""Serwer MCP „zemot-shoper” (FastMCP, stdio)."""

from __future__ import annotations

import functools
import logging
from typing import Any

from mcp.server.fastmcp import FastMCP

from . import cofanie, kopie, odczyt, tresci, zdjecia
from . import pola_api as P
from .api import ShoperKlient
from .konfiguracja import ukryj_sekrety, ustaw_log, zaladuj
from .kontekst import Kontekst

mcp = FastMCP(
    "zemot-shoper",
    instructions=(
        "Dane sklepu zemot.com.pl (Shoper). Odczyt zamówień i produktów oraz poprawianie treści produktów: "
        "opisy, SEO, tłumaczenia, atrybuty, cena zakupu, zdjęcia i ich alt. Narzędzia zapisu domyślnie "
        "zwracają tylko PODGLĄD różnic; zapis dopiero z zapisz=true – pokaż podgląd użytkownikowi i zapisuj "
        "po jego zgodzie. Ceny sprzedaży, stany, polskie nazwy, kody, EAN, kategorie i zamówienia zmienia "
        "WAPRO Mag (Multi Integrator) – tego łącznik nie zapisuje."
    ),
)

_ctx: Kontekst | None = None
log = logging.getLogger("zemot_shoper_mcp")


def ctx() -> Kontekst:
    global _ctx
    if _ctx is None:
        konf = zaladuj()
        ustaw_log(konf.plik_logu)
        _ctx = Kontekst(konf, ShoperKlient(konf))
    return _ctx


def ustaw_kontekst(k: Kontekst | None) -> None:
    """Dla testów: podstawienie kontekstu z atrapą API."""
    global _ctx
    _ctx = k


def narzedzie(f):
    @functools.wraps(f)
    def opakowanie(*a, **kw) -> Any:
        try:
            return f(*a, **kw)
        except Exception as e:  # noqa: BLE001 – narzędzie zwraca błąd modelowi, nie wywraca serwera
            log.exception("Błąd w narzędziu %s", f.__name__)
            return {"blad": ukryj_sekrety(f"{type(e).__name__}: {e}")}
    return mcp.tool()(opakowanie)


# ======================================================================== ODCZYT

@narzedzie
def zamowienia(od: str | None = None, do: str | None = None, status: str | None = None,
               zrodlo: str | None = None, waluta: str | None = None, limit: int = 50,
               eksport_csv: bool = False) -> dict:
    """Lista zamówień. Daty RRRR-MM-DD. status: id lub nazwa (zob. statusy_zamowien), waluta: np. PLN, EUR,
    zrodlo: wartość pola origin. Zwraca numer, datę, klienta (firma lub osoba, kraj), kwotę z walutą,
    status, dostawę i płatność. Długie listy przycinane do `limit`; eksport_csv=true zapisuje całość do CSV."""
    return odczyt.zamowienia(ctx(), od, do, status, zrodlo, waluta, limit, eksport_csv)


@narzedzie
def zamowienie(numer: int) -> dict:
    """Szczegóły jednego zamówienia (numer = order_id w Shoperze) z pozycjami: kod, nazwa, ilość, cena, wariant."""
    return odczyt.zamowienie(ctx(), numer)


@narzedzie
def pozycje_zamowien(od: str, do: str, limit: int = 50, eksport_csv: bool = False) -> dict:
    """Płaska tabela pozycji zamówień z zakresu dat (RRRR-MM-DD). eksport_csv=true – pełna tabela do CSV."""
    return odczyt.pozycje_zamowien(ctx(), od, do, limit, eksport_csv)


@narzedzie
def kupowane_razem(od: str, do: str, min_wystapien: int = 2, limit: int = 30) -> dict:
    """Pary produktów najczęściej kupowanych w jednym zamówieniu: liczba zamówień i udział w % zamówień z okresu."""
    return odczyt.kupowane_razem(ctx(), od, do, min_wystapien, limit)


@narzedzie
def produkty(kod: str | None = None, ean: str | None = None, nazwa: str | None = None,
             id_kategorii: int | None = None, id_producenta: int | None = None, limit: int = 50,
             eksport_csv: bool = False) -> dict:
    """Wyszukiwanie produktów po kodzie (fragment), EAN, nazwie polskiej (fragment), kategorii lub producencie."""
    return odczyt.produkty(ctx(), kod, ean, nazwa, id_kategorii, id_producenta, limit, eksport_csv)


@narzedzie
def produkt(id_produktu: int, pelne_opisy: bool = False) -> dict:
    """Szczegóły produktu: tłumaczenia we wszystkich językach (nazwa, opisy, SEO, URL), atrybuty, kategorie,
    cena zakupu, zdjęcia (liczba, adresy, kolejność, alt). Długie opisy skracane, chyba że pelne_opisy=true."""
    return odczyt.produkt(ctx(), id_produktu, pelne_opisy)


@narzedzie
def braki_w_produktach(id_kategorii: int | None = None, id_producenta: int | None = None,
                       jezyk: str | None = None, id_grupy_atrybutow: int | None = None,
                       limit: int = 50, eksport_csv: bool = False) -> dict:
    """Raport braków: tłumaczenie, opis, opis krótki, SEO, EAN, cena zakupu, atrybuty z grupy.
    Filtr kategorii, producenta lub języka (domyślnie wszystkie aktywne języki)."""
    return odczyt.braki_w_produktach(ctx(), id_kategorii, id_producenta, jezyk, id_grupy_atrybutow, limit, eksport_csv)


@narzedzie
def atrybuty(id_grupy: int | None = None) -> dict:
    """Grupy atrybutów i atrybuty (id, nazwa, typ, opcje). Opcjonalnie tylko z jednej grupy."""
    return odczyt.atrybuty(ctx(), id_grupy)


@narzedzie
def kategorie() -> dict:
    """Drzewo kategorii (tylko odczyt)."""
    return odczyt.kategorie(ctx())


@narzedzie
def jezyki_i_waluty() -> dict:
    """Języki sklepu (kod np. pl_PL, en_GB, aktywność) i waluty."""
    return odczyt.jezyki_i_waluty(ctx())


@narzedzie
def statusy_zamowien() -> dict:
    """Statusy zamówień (id, nazwa, typ)."""
    return odczyt.statusy_zamowien(ctx())


@narzedzie
def braki_alt(jezyk: str | None = None, id_kategorii: int | None = None, id_producenta: int | None = None,
              limit: int = 50, eksport_csv: bool = False) -> dict:
    """Raport zdjęć bez tekstu alternatywnego (alt) albo z altem równym nazwie pliku – według języka,
    kategorii i producenta. Tylko odczyt."""
    c = ctx()
    return odczyt.wynik_listy(c, zdjecia.braki_alt(c, jezyk, id_kategorii, id_producenta), limit,
                              "braki_alt", eksport_csv)


@narzedzie
def dziennik_zmian(od: str | None = None, do: str | None = None, id_produktu: int | None = None,
                   limit: int = 50) -> dict:
    """Ostatnie zmiany zapisane przez łącznik (od najnowszych), z filtrem dat RRRR-MM-DD lub id produktu."""
    w, n = kopie.czytaj_dziennik(ctx().konf, od, do, id_produktu, limit)
    return {"laczna_liczba": n, "pokazano": len(w), "wiersze": w}


# ======================================================================== ZAPIS (domyślnie podgląd)

@narzedzie
def zmien_tresc_produktu(id_produktu: int, jezyk: str, pola: dict[str, str], zapisz: bool = False) -> dict:
    """Zmiana treści produktu w jednym języku (np. pl_PL, en_GB, de_DE).
    pola: opis, opis_krotki, seo_tytul, seo_opis, seo_slowa_kluczowe, seo_url, nazwa (nazwa TYLKO w językach
    obcych). HTML zapisywany dokładnie tak, jak podany (sprawdzane tylko domknięcie znaczników).
    zapisz=false (domyślnie) – tylko podgląd różnic. zapisz=true – kopia, zapis, weryfikacja."""
    return tresci.wykonaj(ctx(), "zmien_tresc_produktu",
                          {int(id_produktu): tresci.zadanie_tresci(jezyk, pola)}, zapisz)


@narzedzie
def zmien_tresci_zbiorczo(zmiany: list[dict], zapisz: bool = False) -> dict:
    """Zbiorcza zmiana treści, najwyżej 50 produktów. zmiany: lista {id_produktu, jezyk, pola} jak w
    zmien_tresc_produktu. Wynik: udane i nieudane. zapisz=false – podgląd."""
    zad: dict[int, dict] = {}
    for z in zmiany:
        zad.setdefault(int(z["id_produktu"]), {}).update(tresci.zadanie_tresci(z["jezyk"], z["pola"]))
    return tresci.wykonaj(ctx(), "zmien_tresci_zbiorczo", zad, zapisz)


@narzedzie
def ustaw_atrybuty(id_produktu: int, atrybuty: list[dict], zapisz: bool = False) -> dict:
    """Ustawia wartości atrybutów produktu. atrybuty: lista {id_atrybutu, wartosc}. Nie zakłada ani nie usuwa
    grup atrybutów. zapisz=false – podgląd."""
    zad = {(P.P_ATRYBUTY, str(int(a["id_atrybutu"]))): a["wartosc"] for a in atrybuty}
    return tresci.wykonaj(ctx(), "ustaw_atrybuty", {int(id_produktu): zad}, zapisz)


@narzedzie
def ustaw_cene_zakupu(ceny: list[dict], zapisz: bool = False) -> dict:
    """Cena zakupu (koszt) produktów – wartości z WAPRO Mag. ceny: lista {id_produktu albo kod, cena}.
    Najwyżej 50 produktów. zapisz=false – podgląd."""
    c = ctx()
    zad: dict[int, dict] = {}
    bledy = []
    for x in ceny:
        try:
            idp = int(x["id_produktu"]) if x.get("id_produktu") else tresci.znajdz_po_kodzie(c, str(x["kod"]))
            zad[idp] = {(P.P_MAGAZYN, P.P_CENA_ZAKUPU): round(float(x["cena"]), 2)}
        except Exception as e:  # noqa: BLE001
            bledy.append({"pozycja": x, "blad": str(e)})
    w = tresci.wykonaj(c, "ustaw_cene_zakupu", zad, zapisz)
    if bledy:
        w["nie_znaleziono"] = bledy
    return w


@narzedzie
def dodaj_zdjecie(id_produktu: int, plik: str | None = None, url: str | None = None,
                  alt: dict[str, str] | None = None, pozycja: int | None = None, glowne: bool = False,
                  zapisz: bool = False) -> dict:
    """Dodaje zdjęcie do produktu z pliku lokalnego (ścieżka) albo z adresu URL (np. rysunek z horpol.pl).
    alt: słownik język → tekst alternatywny. pozycja: miejsce w galerii (1 = pierwsze). glowne: zdjęcie główne.
    Sprawdza format (JPG, PNG, WEBP) i rozmiar; plik wysyłany bez zmian. zapisz=false – podgląd."""
    return zdjecia.dodaj(ctx(), id_produktu, plik, url, alt, pozycja, glowne, zapisz)


@narzedzie
def zmien_alt_zdjec(zmiany: list[dict], zapisz: bool = False) -> dict:
    """Tekst alternatywny i nazwa zdjęć. zmiany: lista {gfx_id, jezyk, alt, nazwa} (alt/nazwa opcjonalne).
    Działa zbiorczo, do 50 produktów. zapisz=false – podgląd."""
    return zdjecia.zmien_alt(ctx(), zmiany, zapisz)


@narzedzie
def ustaw_kolejnosc_zdjec(id_produktu: int, kolejnosc: list[int] | None = None, glowne: int | None = None,
                          zapisz: bool = False) -> dict:
    """Kolejność zdjęć w galerii (lista gfx_id od pierwszego; pominięte zostają za nimi w dotychczasowym
    porządku) i/lub zdjęcie główne (gfx_id). zapisz=false – podgląd."""
    return zdjecia.ustaw_kolejnosc(ctx(), id_produktu, kolejnosc, glowne, zapisz)


@narzedzie
def usun_zdjecie(gfx_id: int, zapisz: bool = False) -> dict:
    """Usuwa zdjęcie produktu. Przed usunięciem pobiera oryginalny plik w pełnej rozdzielczości z danymi
    (alt, nazwa, kolejność, główne) do kopie\\RRRR-MM-DD\\zdjecia\\{id_produktu}\\. Bez udanej kopii nie usuwa.
    zapisz=false – podgląd."""
    return zdjecia.usun(ctx(), gfx_id, zapisz)


@narzedzie
def cofnij_zmiane(id_zmiany: str | None = None, id_produktu: int | None = None, data: str | None = None,
                  przywroc_migawke: bool = False, zapisz: bool = False) -> dict:
    """Przywraca stan z pliku kopii: po id_zmiany (z wyniku zapisu lub dziennik_zmian) albo po id produktu
    i dacie RRRR-MM-DD. Przywraca też zdjęcia (ponowne wgranie pliku z altem i pozycją) i usuwa zdjęcia
    dodane tą zmianą. przywroc_migawke=true – przywraca wszystkie tłumaczenia produktu sprzed zmiany
    (gdy weryfikacja wykazała zmiany uboczne). zapisz=false – podgląd."""
    return cofanie.cofnij(ctx(), id_zmiany, id_produktu, data, zapisz, przywroc_migawke)


def main() -> None:
    mcp.run()


if __name__ == "__main__":
    main()
