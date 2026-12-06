"""LISTA DOZWOLONYCH ZAPISÓW – jedyne miejsce, które może wydać przepustkę na zapis do API.

Wszystko spoza listy jest odrzucane (wyjątek NiedozwolonyZapis). Łącznik NIGDY nie zmienia:
cen sprzedaży, stanów, polskiej nazwy, kodu, EAN, producenta, kategorii, drzewa kategorii,
zamówień, klientów, płatności, dostaw ani ustawień sklepu; nie zakłada i nie usuwa produktów.

Dozwolone:
  PUT  products/{id}:
       translations.<jezyk>.{description, short_description, seo_title, seo_description,
                             seo_keywords, seo_url}
       translations.<jezyk ≠ pl_PL>.name
       attributes.<id_atrybutu> = wartość
       stock.price_buying (cena zakupu)
  POST product-images:      product_id + (url | content) [+ name, translations.<jezyk>.name, order, main]
  PUT  product-images/{id}: translations.<jezyk>.name (alt), name, order, main
  DELETE product-images/{id}  (wywoływane tylko przez usun_zdjecie po udanej kopii pliku)
"""

from __future__ import annotations

import re
from typing import Any

from . import pola_api as P
from .api import Przepustka, ShoperKlient, podpis_danych
from .html_walidacja import bledy_html

JEZYK_PL = "pl_PL"
WZOR_JEZYKA = re.compile(r"^[a-z]{2}_[A-Z]{2}$")

POLA_TLUMACZENIA_PRODUKTU = {P.T_OPIS, P.T_OPIS_KROTKI, *P.POLA_SEO}
POLA_TLUMACZENIA_PRODUKTU_OBCE = POLA_TLUMACZENIA_PRODUKTU | {P.T_NAZWA}

DOZWOLONE_OPERACJE = {
    ("PUT", P.Z_PRODUKTY),
    ("POST", P.Z_ZDJECIA),
    ("PUT", P.Z_ZDJECIA),
    ("DELETE", P.Z_ZDJECIA),
}


class NiedozwolonyZapis(ValueError):
    pass


def _jezyk(j: Any) -> str:
    if not isinstance(j, str) or not WZOR_JEZYKA.match(j):
        raise NiedozwolonyZapis(f"Nieprawidłowy kod języka: {j!r} (oczekiwano np. pl_PL, en_GB)")
    return j


def _slownik(x: Any, co: str) -> dict:
    if not isinstance(x, dict) or not x:
        raise NiedozwolonyZapis(f"{co}: oczekiwano niepustego słownika")
    return x


def _sprawdz_tlumaczenia_produktu(tl: Any) -> None:
    for jezyk, pola in _slownik(tl, "translations").items():
        _jezyk(jezyk)
        dozw = POLA_TLUMACZENIA_PRODUKTU if jezyk == JEZYK_PL else POLA_TLUMACZENIA_PRODUKTU_OBCE
        for pole, wartosc in _slownik(pola, f"translations.{jezyk}").items():
            if pole not in dozw:
                if pole == P.T_NAZWA and jezyk == JEZYK_PL:
                    raise NiedozwolonyZapis("Polska nazwa produktu jest zarządzana w WAPRO Mag – zapis zabroniony")
                raise NiedozwolonyZapis(f"Pole translations.{jezyk}.{pole} nie jest na liście dozwolonych")
            if not isinstance(wartosc, str):
                raise NiedozwolonyZapis(f"translations.{jezyk}.{pole}: wartość musi być tekstem")
            if pole in P.POLA_HTML:
                bledy = bledy_html(wartosc)
                if bledy:
                    raise NiedozwolonyZapis(f"HTML w translations.{jezyk}.{pole} ma błędy: " + "; ".join(bledy[:5]))


def _sprawdz_atrybuty(atr: Any) -> None:
    for id_atr, wartosc in _slownik(atr, "attributes").items():
        if not str(id_atr).isdigit():
            raise NiedozwolonyZapis(f"attributes: klucz musi być identyfikatorem atrybutu, jest {id_atr!r}")
        ok = isinstance(wartosc, (str, int, float)) and not isinstance(wartosc, bool)
        ok = ok or (isinstance(wartosc, list) and all(isinstance(v, (str, int)) for v in wartosc))
        if not ok:
            raise NiedozwolonyZapis(f"attributes.{id_atr}: nieprawidłowa wartość {wartosc!r}")


def _sprawdz_stock(stock: Any) -> None:
    for pole, wartosc in _slownik(stock, "stock").items():
        if pole != P.P_CENA_ZAKUPU:
            raise NiedozwolonyZapis(f"Pole stock.{pole} nie jest na liście dozwolonych (ceny i stany zarządza WAPRO Mag)")
        if isinstance(wartosc, bool) or not isinstance(wartosc, (int, float)) or wartosc < 0:
            raise NiedozwolonyZapis(f"stock.{pole}: oczekiwano liczby ≥ 0")


def _sprawdz_produkt(dane: dict) -> None:
    for klucz, wartosc in _slownik(dane, "dane").items():
        if klucz == P.P_TLUMACZENIA:
            _sprawdz_tlumaczenia_produktu(wartosc)
        elif klucz == P.P_ATRYBUTY:
            _sprawdz_atrybuty(wartosc)
        elif klucz == P.P_MAGAZYN:
            _sprawdz_stock(wartosc)
        else:
            raise NiedozwolonyZapis(f"Pole produktu {klucz!r} nie jest na liście dozwolonych")


def _sprawdz_tlumaczenia_zdjecia(tl: Any) -> None:
    for jezyk, pola in _slownik(tl, "translations").items():
        _jezyk(jezyk)
        for pole, wartosc in _slownik(pola, f"translations.{jezyk}").items():
            if pole != P.Z_ALT:
                raise NiedozwolonyZapis(f"Pole zdjęcia translations.{jezyk}.{pole} nie jest na liście dozwolonych")
            if not isinstance(wartosc, str):
                raise NiedozwolonyZapis("alt musi być tekstem")


def _sprawdz_wspolne_zdjecia(klucz: str, wartosc: Any) -> bool:
    if klucz == P.Z_TLUMACZENIA:
        _sprawdz_tlumaczenia_zdjecia(wartosc)
    elif klucz == P.Z_NAZWA:
        if not isinstance(wartosc, str):
            raise NiedozwolonyZapis("name zdjęcia musi być tekstem")
    elif klucz == P.Z_KOLEJNOSC:
        if isinstance(wartosc, bool) or not isinstance(wartosc, int) or wartosc < 0:
            raise NiedozwolonyZapis("order zdjęcia: liczba całkowita ≥ 0")
    elif klucz == P.Z_GLOWNE:
        if wartosc not in (0, 1):
            raise NiedozwolonyZapis("main zdjęcia: 0 lub 1")
    else:
        return False
    return True


def _sprawdz_nowe_zdjecie(dane: dict) -> None:
    _slownik(dane, "dane")
    if not isinstance(dane.get(P.Z_PRODUKT), int) or dane[P.Z_PRODUKT] <= 0:
        raise NiedozwolonyZapis("Nowe zdjęcie: wymagany product_id")
    zrodla = [k for k in (P.Z_URL, P.Z_ZAWARTOSC) if k in dane]
    if len(zrodla) != 1:
        raise NiedozwolonyZapis("Nowe zdjęcie: podaj dokładnie jedno z pól url / content")
    for klucz, wartosc in dane.items():
        if klucz in (P.Z_PRODUKT, P.Z_URL, P.Z_ZAWARTOSC):
            if klucz != P.Z_PRODUKT and (not isinstance(wartosc, str) or not wartosc):
                raise NiedozwolonyZapis(f"{klucz}: wymagany tekst")
            continue
        if not _sprawdz_wspolne_zdjecia(klucz, wartosc):
            raise NiedozwolonyZapis(f"Pole nowego zdjęcia {klucz!r} nie jest na liście dozwolonych")


def _sprawdz_zmiane_zdjecia(dane: dict) -> None:
    for klucz, wartosc in _slownik(dane, "dane").items():
        if not _sprawdz_wspolne_zdjecia(klucz, wartosc):
            raise NiedozwolonyZapis(f"Pole zdjęcia {klucz!r} nie jest na liście dozwolonych")


def zatwierdz(metoda: str, zasob: str, id_obiektu: int | None, dane: dict | None) -> Przepustka:
    """Sprawdza operację z listą dozwolonych i wydaje przepustkę. Jedyna droga do zapisu."""
    metoda = metoda.upper()
    if (metoda, zasob) not in DOZWOLONE_OPERACJE:
        raise NiedozwolonyZapis(f"Operacja {metoda} {zasob} nie jest dozwolona")
    if metoda in ("PUT", "DELETE"):
        if isinstance(id_obiektu, bool) or not isinstance(id_obiektu, int) or id_obiektu <= 0:
            raise NiedozwolonyZapis("Wymagany identyfikator obiektu")
    elif id_obiektu is not None:
        raise NiedozwolonyZapis("POST nie przyjmuje identyfikatora")

    if (metoda, zasob) == ("PUT", P.Z_PRODUKTY):
        _sprawdz_produkt(dane)  # type: ignore[arg-type]
    elif (metoda, zasob) == ("POST", P.Z_ZDJECIA):
        _sprawdz_nowe_zdjecie(dane)  # type: ignore[arg-type]
    elif (metoda, zasob) == ("PUT", P.Z_ZDJECIA):
        _sprawdz_zmiane_zdjecia(dane)  # type: ignore[arg-type]
    elif (metoda, zasob) == ("DELETE", P.Z_ZDJECIA):
        if dane:
            raise NiedozwolonyZapis("DELETE nie przyjmuje danych")
        dane = None
    return Przepustka(metoda, zasob, id_obiektu, dane, podpis_danych(metoda, zasob, id_obiektu, dane))


def zapisz(klient: ShoperKlient, metoda: str, zasob: str, id_obiektu: int | None, dane: dict | None) -> Any:
    """JEDYNA funkcja zapisu: sprawdzenie listy dozwolonych + wysłanie."""
    return klient.wyslij(zatwierdz(metoda, zasob, id_obiektu, dane))
