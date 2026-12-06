"""Zapis treści produktów: tłumaczenia (opisy, SEO, nazwa obca), atrybuty, cena zakupu.

Przebieg każdej zmiany:
  1. odczyt aktualnego stanu produktów (GET, w paczkach przez /bulk),
  2. sprawdzenie z listą dozwolonych (dozwolone.zatwierdz) – jeszcze przed czymkolwiek,
  3. różnice: pole, stara wartość, nowa wartość (pola bez zmian są pomijane),
  4. zapisz=false → tylko podgląd różnic,
  5. zapisz=true  → kopia JSON starego stanu → PUT tylko zmienionych pól → ponowny GET
     → porównanie (także czy inne języki/pola się nie zmieniły) → dziennik CSV.
"""

from __future__ import annotations

import logging
from typing import Any

from . import kopie
from . import pola_api as P
from .api import BladApi
from .dozwolone import NiedozwolonyZapis, zapisz, zatwierdz
from .kontekst import Kontekst

log = logging.getLogger("zemot_shoper_mcp.tresci")

MAKS_PRODUKTOW = 50
PODGLAD_ZNAKOW = 1500

# nazwy pól w narzędziach (po polsku) → pola tłumaczenia w API
POLA_TRESCI = {
    "opis": P.T_OPIS,
    "opis_krotki": P.T_OPIS_KROTKI,
    "seo_tytul": P.T_SEO_TYTUL,
    "seo_opis": P.T_SEO_OPIS,
    "seo_slowa_kluczowe": P.T_SEO_SLOWA,
    "seo_url": P.T_SEO_URL,
    "nazwa": P.T_NAZWA,  # tylko języki obce – pl_PL odrzuci lista dozwolonych
}

Sciezka = tuple  # np. ("translations", "en_GB", "description"), ("attributes", "12"), ("stock", "price_buying")


# ------------------------------------------------------------------ odczyt wartości

def splaszcz_atrybuty(atr: Any) -> dict[str, Any]:
    """GET products zwraca atrybuty jako {grupa: {atrybut: wartość}} lub {atrybut: wartość}."""
    wynik: dict[str, Any] = {}
    if isinstance(atr, dict):
        for k, v in atr.items():
            if isinstance(v, dict):
                for ka, va in v.items():
                    wynik[str(ka)] = va
            else:
                wynik[str(k)] = v
    elif isinstance(atr, list):
        for el in atr:
            if isinstance(el, dict) and "attribute_id" in el:
                wynik[str(el["attribute_id"])] = el.get("value")
    return wynik


def wartosc(produkt: dict, sciezka: Sciezka) -> Any:
    if sciezka[0] == P.P_ATRYBUTY:
        return splaszcz_atrybuty(produkt.get(P.P_ATRYBUTY)).get(str(sciezka[1]))
    obj: Any = produkt
    for k in sciezka:
        if not isinstance(obj, dict):
            return None
        obj = obj.get(k)
    return obj


def rowne(a: Any, b: Any, sciezka: Sciezka) -> bool:
    if sciezka[-1] == P.P_CENA_ZAKUPU:
        try:
            return abs(float(a or 0) - float(b or 0)) < 0.005
        except (TypeError, ValueError):
            return False
    if a is None:
        a = ""
    if b is None:
        b = ""
    if isinstance(a, list) or isinstance(b, list):
        return [str(x) for x in (a if isinstance(a, list) else [a])] == \
               [str(x) for x in (b if isinstance(b, list) else [b])]
    return str(a) == str(b)


def ustaw(dane: dict, sciezka: Sciezka, v: Any) -> None:
    obj = dane
    for k in sciezka[:-1]:
        obj = obj.setdefault(k, {})
    obj[sciezka[-1]] = v


def stan_tlumaczen(produkt: dict) -> dict:
    """Migawka wszystkich tłumaczeń (do kontroli, czy zapis nie skasował innych języków)."""
    tl = produkt.get(P.P_TLUMACZENIA) or {}
    pola = (P.T_NAZWA, P.T_OPIS, P.T_OPIS_KROTKI, *P.POLA_SEO)
    return {j: {p: v.get(p) for p in pola if p in v} for j, v in tl.items() if isinstance(v, dict)}


def kod_produktu(produkt: dict) -> str:
    return str(produkt.get(P.P_KOD) or (produkt.get(P.P_MAGAZYN) or {}).get("code") or "")


def opis_sciezki(s: Sciezka) -> tuple[str, str]:
    """(język, pole) do wyników i dziennika."""
    if s[0] == P.P_TLUMACZENIA:
        return s[1], s[2]
    if s[0] == P.P_ATRYBUTY:
        return "", f"atrybut {s[1]}"
    return "", ".".join(s)


def _przytnij(v: Any) -> Any:
    if isinstance(v, str) and len(v) > PODGLAD_ZNAKOW:
        return v[:PODGLAD_ZNAKOW] + f"… [+{len(v) - PODGLAD_ZNAKOW} znaków]"
    return v


def pobierz_produkty(ctx: Kontekst, ids: list[int]) -> dict[int, Any]:
    if len(ids) == 1:
        try:
            return {ids[0]: ctx.klient.get(P.Z_PRODUKTY, ids[0])}
        except BladApi as e:
            return {ids[0]: e}
    odp = ctx.klient.bulk_odczyt((str(i), f"{P.Z_PRODUKTY}/{i}", None) for i in ids)
    return {i: odp.get(str(i), BladApi(404, "brak odpowiedzi")) for i in ids}


# ------------------------------------------------------------------ silnik

def wykonaj(ctx: Kontekst, narzedzie: str, zadania: dict[int, dict[Sciezka, Any]],
            zapisz_zmiany: bool, id_zmiany: str | None = None) -> dict:
    """zadania: {id_produktu: {ścieżka: nowa wartość}}"""
    if not zadania:
        return {"wynik": "brak zmian do wykonania"}
    if len(zadania) > MAKS_PRODUKTOW:
        return {"blad": f"Jedno wywołanie zmienia najwyżej {MAKS_PRODUKTOW} produktów (podano {len(zadania)})."}

    # 1. lista dozwolonych – przed odczytem i zapisem
    odrzucone: list[dict] = []
    dobre: dict[int, dict[Sciezka, Any]] = {}
    for idp, sciezki in zadania.items():
        dane: dict = {}
        for s, v in sciezki.items():
            ustaw(dane, s, v)
        try:
            zatwierdz("PUT", P.Z_PRODUKTY, idp, dane)
            dobre[idp] = sciezki
        except NiedozwolonyZapis as e:
            odrzucone.append({"id_produktu": idp, "blad": str(e)})

    # 2. aktualny stan
    stany = pobierz_produkty(ctx, list(dobre))
    roznice: dict[int, list[tuple[Sciezka, Any, Any]]] = {}
    bez_zmian: list[int] = []
    for idp, sciezki in dobre.items():
        prod = stany[idp]
        if isinstance(prod, Exception):
            odrzucone.append({"id_produktu": idp, "blad": f"nie udało się odczytać produktu: {prod}"})
            continue
        r = [(s, wartosc(prod, s), v) for s, v in sciezki.items() if not rowne(wartosc(prod, s), v, s)]
        if s_brak := [s for s, _ in sciezki.items() if s[0] == P.P_TLUMACZENIA
                      and s[1] not in (prod.get(P.P_TLUMACZENIA) or {})]:
            log.info("Produkt %s nie ma jeszcze tłumaczenia %s", idp, {x[1] for x in s_brak})
        if r:
            roznice[idp] = r
        else:
            bez_zmian.append(idp)

    podglad = [
        {"id_produktu": idp, "kod": kod_produktu(stany[idp]), "jezyk": opis_sciezki(s)[0],
         "pole": opis_sciezki(s)[1], "stara": _przytnij(st), "nowa": _przytnij(nw)}
        for idp, lst in roznice.items() for s, st, nw in lst
    ]
    wynik: dict[str, Any] = {"liczba_zmian": len(podglad), "produkty_ze_zmianami": len(roznice)}
    if bez_zmian:
        wynik["bez_zmian"] = bez_zmian
    if odrzucone:
        wynik["odrzucone"] = odrzucone

    if not zapisz_zmiany:
        wynik["tryb"] = "PODGLĄD – nic nie zapisano (użyj zapisz=true, aby zapisać)"
        wynik["roznice"] = podglad
        return wynik
    if not roznice:
        wynik["tryb"] = "ZAPIS – nie było nic do zmiany"
        return wynik

    # 3. kopia starego stanu (wszystkich produktów) PRZED pierwszym zapisem
    id_zmiany = id_zmiany or kopie.nowe_id_zmiany()
    zmiany_kopii = [
        {"zasob": P.Z_PRODUKTY, "id_produktu": idp, "kod": kod_produktu(stany[idp]),
         "sciezka": list(s), "jezyk": opis_sciezki(s)[0], "pole": opis_sciezki(s)[1],
         "wartosc": st, "nowa": nw}
        for idp, lst in roznice.items() for s, st, nw in lst
    ]
    stan_przed = {str(idp): {"translations": stan_tlumaczen(stany[idp]),
                             "attributes": splaszcz_atrybuty(stany[idp].get(P.P_ATRYBUTY)),
                             "price_buying": (stany[idp].get(P.P_MAGAZYN) or {}).get(P.P_CENA_ZAKUPU)}
                  for idp in roznice}
    plik = kopie.zapisz_kopie(ctx.konf, id_zmiany, narzedzie, zmiany_kopii, stan_przed)

    # 4. zapis + weryfikacja
    udane, nieudane, dziennik = [], [], []
    czas = kopie.teraz().isoformat(sep=" ")
    for idp, lst in roznice.items():
        dane: dict = {}
        for s, _, nw in lst:
            ustaw(dane, s, nw)
        try:
            zapisz(ctx.klient, "PUT", P.Z_PRODUKTY, idp, dane)
        except (BladApi, NiedozwolonyZapis) as e:
            nieudane.append({"id_produktu": idp, "blad": str(e)})
            dziennik += [_wiersz(czas, id_zmiany, narzedzie, idp, stany[idp], s, st, nw, f"BŁĄD: {e}")
                         for s, st, nw in lst]
            continue
        wer = weryfikuj(ctx, idp, lst, stany[idp])
        (udane if wer["status"] == "zapisano i potwierdzono" else nieudane).append({"id_produktu": idp, **wer})
        dziennik += [_wiersz(czas, id_zmiany, narzedzie, idp, stany[idp], s, st, nw, wer["status"])
                     for s, st, nw in lst]

    kopie.dopisz_dziennik(ctx.konf, dziennik)
    kopie.dopisz_wynik(ctx.konf, id_zmiany, {"udane": udane, "nieudane": nieudane})
    wynik.update({"tryb": "ZAPIS", "id_zmiany": id_zmiany, "kopia": str(plik),
                  "udane": udane, "nieudane": nieudane})
    return wynik


def weryfikuj(ctx: Kontekst, idp: int, lst: list[tuple[Sciezka, Any, Any]], przed: dict) -> dict:
    """Ponowny GET: czy nowe wartości są zapisane i czy inne tłumaczenia się nie zmieniły."""
    try:
        po = ctx.klient.get(P.Z_PRODUKTY, idp)
    except BladApi as e:
        return {"status": "zapisano, brak potwierdzenia", "blad": str(e)}
    rozn = [{"pole": ".".join(map(str, s)), "oczekiwano": _przytnij(nw), "jest": _przytnij(wartosc(po, s))}
            for s, _, nw in lst if not rowne(wartosc(po, s), nw, s)]
    zmienione = {tuple(map(str, s)) for s, _, _ in lst}
    uboczne = []
    tl_przed, tl_po = stan_tlumaczen(przed), stan_tlumaczen(po)
    for j, pola in tl_przed.items():
        for p, v in pola.items():
            if (P.P_TLUMACZENIA, j, p) in zmienione:
                continue
            v_po = (tl_po.get(j) or {}).get(p)
            if not rowne(v, v_po, (P.P_TLUMACZENIA, j, p)):
                uboczne.append({"pole": f"translations.{j}.{p}", "bylo": _przytnij(v), "jest": _przytnij(v_po)})
    if not rozn and not uboczne:
        return {"status": "zapisano i potwierdzono"}
    w: dict[str, Any] = {"status": "zapisano, ale wykryto różnicę"}
    if rozn:
        w["roznice"] = rozn
    if uboczne:
        w["zmiany_uboczne"] = uboczne
        w["uwaga"] = ("Zmieniły się pola, których nie zmieniano (np. inne języki). "
                      "Użyj cofnij_zmiane z id_zmiany i przywroc_migawke=true.")
    return w


def _wiersz(czas, id_zmiany, narzedzie, idp, prod, s, st, nw, wynik) -> dict:
    j, p = opis_sciezki(s)
    return {"data": czas, "id_zmiany": id_zmiany, "narzedzie": narzedzie, "id_produktu": idp,
            "kod": kod_produktu(prod), "obiekt": "produkt", "jezyk": j, "pole": p,
            "stara": st, "nowa": nw, "wynik": wynik}


# ------------------------------------------------------------------ budowanie zadań z parametrów narzędzi

def zadanie_tresci(jezyk: str, pola: dict[str, str]) -> dict[Sciezka, Any]:
    if not isinstance(pola, dict) or not pola:
        raise NiedozwolonyZapis("Podaj co najmniej jedno pole do zmiany")
    wynik: dict[Sciezka, Any] = {}
    for k, v in pola.items():
        if k not in POLA_TRESCI:
            raise NiedozwolonyZapis(f"Nieznane pole {k!r}. Dozwolone: {', '.join(POLA_TRESCI)}")
        wynik[(P.P_TLUMACZENIA, jezyk, POLA_TRESCI[k])] = v
    return wynik


def znajdz_po_kodzie(ctx: Kontekst, kod: str) -> int:
    elementy, _ = ctx.klient.lista(P.Z_PRODUKTY, filtry={P.P_KOD: kod}, maks=5)
    trafione = [e for e in elementy if kod_produktu(e) == kod] or elementy
    if len(trafione) != 1:
        raise ValueError(f"Kod {kod!r}: znaleziono {len(trafione)} produktów (oczekiwano 1)")
    return int(trafione[0][P.P_ID])
