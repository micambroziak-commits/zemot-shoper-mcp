"""Narzędzia tylko do odczytu: zamówienia, produkty, słowniki, raporty."""

from __future__ import annotations

import csv
import itertools
from collections import Counter
from typing import Any

from . import kopie
from . import pola_api as P
from .kontekst import Kontekst, nazwa_z_tlumaczen
from .tresci import kod_produktu, splaszcz_atrybuty
from .zdjecia import opis_zdjecia, zdjecia_produktu

DOMYSLNY_LIMIT = 50


# ------------------------------------------------------------------ pomocnicze

def wynik_listy(ctx: Kontekst, wiersze: list[dict], limit: int, nazwa: str, eksport_csv: bool,
                laczna: int | None = None, **dodatkowe) -> dict:
    w: dict[str, Any] = {"laczna_liczba": laczna if laczna is not None else len(wiersze),
                         "pokazano": min(limit, len(wiersze)), "wiersze": wiersze[:limit], **dodatkowe}
    if len(wiersze) > limit:
        w["uwaga"] = "Lista przycięta – pełna lista w eksporcie CSV (eksport_csv=true)."
    if eksport_csv and wiersze:
        w["plik_csv"] = eksportuj_csv(ctx, nazwa, wiersze)
    return w


def eksportuj_csv(ctx: Kontekst, nazwa: str, wiersze: list[dict]) -> str:
    ctx.konf.folder_eksportu.mkdir(parents=True, exist_ok=True)
    plik = ctx.konf.folder_eksportu / f"{nazwa}_{kopie.teraz().strftime('%Y%m%d-%H%M%S')}.csv"
    kolumny: list[str] = []
    for r in wiersze:
        for k in r:
            if k not in kolumny:
                kolumny.append(k)
    with plik.open("w", newline="", encoding="utf-8-sig") as f:
        wr = csv.DictWriter(f, fieldnames=kolumny, delimiter=";")
        wr.writeheader()
        for r in wiersze:
            wr.writerow({k: (v if not isinstance(v, (dict, list)) else str(v)) for k, v in r.items()})
    return str(plik)


def kwota(v: Any) -> float | None:
    try:
        return round(float(v), 2)
    except (TypeError, ValueError):
        return None


def _mapa(ctx: Kontekst, zasob: str, pole_id: str, pole_nazwy: str = "name") -> dict[str, str]:
    m = {}
    for e in ctx.slownik(zasob):
        n = nazwa_z_tlumaczen(e, pole=pole_nazwy) or nazwa_z_tlumaczen(e, pole="title") or e.get("name") or ""
        m[str(e.get(pole_id))] = n
    return m


def _waluty(ctx: Kontekst) -> dict[str, str]:
    return {str(w.get("currency_id")): w.get("name") or w.get("code") or "" for w in ctx.slownik(P.Z_WALUTY)}


def klient_zamowienia(z: dict) -> tuple[str, str]:
    a = z.get(P.O_ADRES_FAKTURY) or z.get(P.O_ADRES_DOSTAWY) or {}
    firma = (a.get("company") or "").strip()
    osoba = f"{a.get('firstname') or ''} {a.get('lastname') or ''}".strip()
    return firma or osoba, a.get("country_code") or a.get("country") or ""


def filtry_dat(od: str | None, do: str | None) -> dict:
    f: dict[str, str] = {}
    if od:
        f[">="] = f"{od} 00:00:00"
    if do:
        f["<="] = f"{do} 23:59:59"
    return {P.O_DATA: f} if f else {}


# ------------------------------------------------------------------ zamówienia

def zamowienia_surowe(ctx: Kontekst, od: str | None, do: str | None, status: str | int | None = None,
                      zrodlo: str | int | None = None, waluta: str | None = None,
                      maks: int | None = None) -> tuple[list[dict], int]:
    filtry = filtry_dat(od, do)
    if status not in (None, ""):
        if str(status).isdigit():
            filtry[P.O_STATUS] = int(status)
        else:
            ids = [k for k, v in _mapa(ctx, P.Z_STATUSY, "status_id").items() if v.lower() == str(status).lower()]
            if not ids:
                raise ValueError(f"Nieznany status {status!r} – zobacz statusy_zamowien")
            filtry[P.O_STATUS] = int(ids[0])
    if zrodlo not in (None, ""):
        filtry[P.O_ZRODLO] = zrodlo
    if waluta:
        ids = [k for k, v in _waluty(ctx).items() if v.upper() == waluta.upper()]
        if not ids:
            raise ValueError(f"Nieznana waluta {waluta!r}")
        filtry[P.O_WALUTA] = int(ids[0])
    return ctx.klient.lista(P.Z_ZAMOWIENIA, filtry=filtry or None, sortuj=f"{P.O_DATA} desc", maks=maks)


def wiersz_zamowienia(ctx: Kontekst, z: dict) -> dict:
    statusy = _mapa(ctx, P.Z_STATUSY, "status_id")
    klient, kraj = klient_zamowienia(z)
    return {
        "numer": z.get(P.O_ID), "data": z.get(P.O_DATA), "klient": klient, "kraj": kraj,
        "kwota": kwota(z.get(P.O_SUMA)), "waluta": _waluty(ctx).get(str(z.get(P.O_WALUTA)), ""),
        "status": statusy.get(str(z.get(P.O_STATUS)), z.get(P.O_STATUS)),
        "dostawa": _mapa(ctx, P.Z_DOSTAWY, "shipping_id").get(str(z.get(P.O_DOSTAWA)), z.get(P.O_DOSTAWA)),
        "platnosc": _mapa(ctx, P.Z_PLATNOSCI, "payment_id", "title").get(str(z.get(P.O_PLATNOSC)), z.get(P.O_PLATNOSC)),
        "zrodlo": z.get(P.O_ZRODLO),
    }


def zamowienia(ctx: Kontekst, od: str | None, do: str | None, status=None, zrodlo=None, waluta=None,
               limit: int = DOMYSLNY_LIMIT, eksport_csv: bool = False) -> dict:
    maks = None if eksport_csv else limit
    el, laczna = zamowienia_surowe(ctx, od, do, status, zrodlo, waluta, maks=maks)
    return wynik_listy(ctx, [wiersz_zamowienia(ctx, z) for z in el], limit, "zamowienia", eksport_csv, laczna)


def wiersz_pozycji(p: dict) -> dict:
    return {"numer_zamowienia": p.get(P.OP_ZAMOWIENIE), "id_produktu": p.get(P.OP_PRODUKT),
            "kod": p.get(P.OP_KOD), "nazwa": p.get(P.OP_NAZWA), "ilosc": kwota(p.get(P.OP_ILOSC)),
            "cena": kwota(p.get(P.OP_CENA)), "wariant": p.get(P.OP_WARIANT) or ""}


def pozycje_dla(ctx: Kontekst, numery: list[int]) -> list[dict]:
    wynik = []
    for i in range(0, len(numery), 50):
        paczka = numery[i:i + 50]
        f = {P.OP_ZAMOWIENIE: paczka[0]} if len(paczka) == 1 else {P.OP_ZAMOWIENIE: {"IN": paczka}}
        el, _ = ctx.klient.lista(P.Z_POZYCJE_ZAMOWIEN, filtry=f)
        wynik += el
    return wynik


def zamowienie(ctx: Kontekst, numer: int) -> dict:
    z = ctx.klient.get(P.Z_ZAMOWIENIA, int(numer))
    w = wiersz_zamowienia(ctx, z)
    w["koszt_dostawy"] = kwota(z.get(P.O_KOSZT_DOSTAWY))
    w["pozycje"] = [wiersz_pozycji(p) for p in pozycje_dla(ctx, [int(numer)])]
    return w


def pozycje_zamowien(ctx: Kontekst, od: str, do: str, limit: int = DOMYSLNY_LIMIT, eksport_csv: bool = False) -> dict:
    el, _ = zamowienia_surowe(ctx, od, do)
    daty = {z[P.O_ID]: z.get(P.O_DATA) for z in el}
    wiersze = [{"data": daty.get(p.get(P.OP_ZAMOWIENIE)), **wiersz_pozycji(p)}
               for p in pozycje_dla(ctx, [int(z[P.O_ID]) for z in el])]
    return wynik_listy(ctx, wiersze, limit, "pozycje_zamowien", eksport_csv, liczba_zamowien=len(el))


def kupowane_razem(ctx: Kontekst, od: str, do: str, min_wystapien: int = 2, limit: int = 30) -> dict:
    el, _ = zamowienia_surowe(ctx, od, do)
    pozycje = pozycje_dla(ctx, [int(z[P.O_ID]) for z in el])
    koszyki: dict[Any, set] = {}
    nazwy: dict[str, str] = {}
    for p in pozycje:
        klucz = str(p.get(P.OP_KOD) or p.get(P.OP_PRODUKT))
        nazwy.setdefault(klucz, p.get(P.OP_NAZWA) or "")
        koszyki.setdefault(p.get(P.OP_ZAMOWIENIE), set()).add(klucz)
    pary: Counter = Counter()
    for k in koszyki.values():
        for a, b in itertools.combinations(sorted(k), 2):
            pary[(a, b)] += 1
    n = len(koszyki) or 1
    wiersze = [{"produkt_a": a, "nazwa_a": nazwy[a], "produkt_b": b, "nazwa_b": nazwy[b],
                "liczba_zamowien": c, "udzial_proc": round(100 * c / n, 2)}
               for (a, b), c in pary.most_common() if c >= min_wystapien]
    return wynik_listy(ctx, wiersze, limit, "kupowane_razem", False, liczba_zamowien=len(koszyki))


# ------------------------------------------------------------------ produkty

def produkty(ctx: Kontekst, kod=None, ean=None, nazwa=None, id_kategorii=None, id_producenta=None,
             limit: int = DOMYSLNY_LIMIT, eksport_csv: bool = False) -> dict:
    f: dict[str, Any] = {}
    if kod:
        f[P.P_KOD] = {"LIKE": f"%{kod}%"}
    if ean:
        f[P.P_EAN] = ean
    if nazwa:
        f[f"{P.P_TLUMACZENIA}.pl_PL.{P.T_NAZWA}"] = {"LIKE": f"%{nazwa}%"}
    if id_kategorii is not None:
        f[P.P_KATEGORIA] = int(id_kategorii)
    if id_producenta is not None:
        f[P.P_PRODUCENT] = int(id_producenta)
    el, laczna = ctx.klient.lista(P.Z_PRODUKTY, filtry=f or None, maks=None if eksport_csv else limit)
    producenci = {str(p.get("producer_id")): p.get("name") for p in ctx.slownik(P.Z_PRODUCENCI)}
    wiersze = [{"id_produktu": p.get(P.P_ID), "kod": kod_produktu(p), "ean": p.get(P.P_EAN) or "",
                "nazwa": nazwa_z_tlumaczen(p), "producent": producenci.get(str(p.get(P.P_PRODUCENT)), ""),
                "id_kategorii": p.get(P.P_KATEGORIA)} for p in el]
    return wynik_listy(ctx, wiersze, limit, "produkty", eksport_csv, laczna)


def produkt(ctx: Kontekst, id_produktu: int, pelne_opisy: bool = False) -> dict:
    p = ctx.klient.get(P.Z_PRODUKTY, int(id_produktu))
    tl = {}
    for j, t in (p.get(P.P_TLUMACZENIA) or {}).items():
        if not isinstance(t, dict):
            continue
        opis = t.get(P.T_OPIS) or ""
        tl[j] = {"nazwa": t.get(P.T_NAZWA), "opis_krotki": t.get(P.T_OPIS_KROTKI),
                 "opis": opis if pelne_opisy or len(opis) <= 1500 else opis[:1500] + f"… [+{len(opis) - 1500} znaków, pelne_opisy=true]",
                 "seo_tytul": t.get(P.T_SEO_TYTUL), "seo_opis": t.get(P.T_SEO_OPIS),
                 "seo_slowa_kluczowe": t.get(P.T_SEO_SLOWA), "seo_url": t.get(P.T_SEO_URL),
                 "adres": t.get(P.T_PERMALINK), "aktywny": t.get(P.T_AKTYWNY)}
    zdj = [opis_zdjecia(ctx, z) for z in zdjecia_produktu(ctx, int(id_produktu))]
    stock = p.get(P.P_MAGAZYN) or {}
    return {"id_produktu": p.get(P.P_ID), "kod": kod_produktu(p), "ean": p.get(P.P_EAN) or stock.get("ean"),
            "id_producenta": p.get(P.P_PRODUCENT), "id_kategorii": p.get(P.P_KATEGORIA),
            "kategorie": p.get(P.P_KATEGORIE), "cena_zakupu": stock.get(P.P_CENA_ZAKUPU),
            "tlumaczenia": tl, "atrybuty": splaszcz_atrybuty(p.get(P.P_ATRYBUTY)),
            "zdjecia": {"liczba": len(zdj), "lista": zdj}}


def braki_w_produktach(ctx: Kontekst, id_kategorii=None, id_producenta=None, jezyk=None,
                       id_grupy_atrybutow=None, limit: int = DOMYSLNY_LIMIT, eksport_csv: bool = False) -> dict:
    f: dict[str, Any] = {}
    if id_kategorii is not None:
        f[P.P_KATEGORIA] = int(id_kategorii)
    if id_producenta is not None:
        f[P.P_PRODUCENT] = int(id_producenta)
    el, _ = ctx.klient.lista(P.Z_PRODUKTY, filtry=f or None)
    jezyki = [jezyk] if jezyk else ctx.aktywne_jezyki()
    atr_grupy: list[str] = []
    if id_grupy_atrybutow is not None:
        a, _ = ctx.klient.lista(P.Z_ATRYBUTY, filtry={"attribute_group_id": int(id_grupy_atrybutow)})
        atr_grupy = [str(x.get("attribute_id")) for x in a]
    wiersze = []
    for p in el:
        braki = []
        tl = p.get(P.P_TLUMACZENIA) or {}
        for j in jezyki:
            t = tl.get(j) if isinstance(tl, dict) else None
            if not t or not t.get(P.T_NAZWA):
                braki.append(f"tłumaczenie {j}")
                continue
            for pole, opis in ((P.T_OPIS, "opis"), (P.T_OPIS_KROTKI, "opis krótki"),
                               (P.T_SEO_TYTUL, "SEO tytuł"), (P.T_SEO_OPIS, "SEO opis")):
                if not (t.get(pole) or "").strip():
                    braki.append(f"{opis} {j}")
        stock = p.get(P.P_MAGAZYN) or {}
        if not (p.get(P.P_EAN) or stock.get("ean")):
            braki.append("EAN")
        try:
            if not float(stock.get(P.P_CENA_ZAKUPU) or 0):
                braki.append("cena zakupu")
        except (TypeError, ValueError):
            braki.append("cena zakupu")
        if atr_grupy:
            atr = splaszcz_atrybuty(p.get(P.P_ATRYBUTY))
            puste = [a for a in atr_grupy if str(atr.get(a) or "").strip() == ""]
            if puste:
                braki.append(f"atrybuty {','.join(puste)}")
        if braki:
            wiersze.append({"id_produktu": p.get(P.P_ID), "kod": kod_produktu(p), "nazwa": nazwa_z_tlumaczen(p),
                            "braki": "; ".join(braki)})
    return wynik_listy(ctx, wiersze, limit, "braki_w_produktach", eksport_csv,
                       sprawdzono_produktow=len(el), jezyki=jezyki)


# ------------------------------------------------------------------ słowniki

def atrybuty(ctx: Kontekst, id_grupy: int | None = None) -> dict:
    grupy = {str(g.get("attribute_group_id")): g.get("name") for g in ctx.slownik(P.Z_GRUPY_ATRYBUTOW)}
    a, _ = ctx.klient.lista(P.Z_ATRYBUTY, filtry={"attribute_group_id": int(id_grupy)} if id_grupy else None)
    return {"grupy": [{"id_grupy": k, "nazwa": v} for k, v in grupy.items()],
            "atrybuty": [{"id_atrybutu": x.get("attribute_id"), "nazwa": x.get("name"),
                          "id_grupy": x.get("attribute_group_id"), "grupa": grupy.get(str(x.get("attribute_group_id"))),
                          "typ": x.get("type"), "opcje": [o.get("value") if isinstance(o, dict) else o
                                                          for o in (x.get("options") or [])]} for x in a]}


def kategorie(ctx: Kontekst) -> dict:
    k = ctx.slownik(P.Z_KATEGORIE)
    return {"liczba": len(k), "kategorie": [{"id_kategorii": c.get("category_id"), "nazwa": nazwa_z_tlumaczen(c),
                                             "nadrzedna": c.get("parent_id") or c.get("root")} for c in k]}


def jezyki_i_waluty(ctx: Kontekst) -> dict:
    return {"jezyki": [{"id": j.get("lang_id"), "kod": j.get("locale") or j.get("code"), "aktywny": j.get("active")}
                       for j in ctx.slownik(P.Z_JEZYKI)],
            "waluty": [{"id": w.get("currency_id"), "kod": w.get("name"), "kurs": w.get("rate"),
                        "domyslna": w.get("default")} for w in ctx.slownik(P.Z_WALUTY)]}


def statusy_zamowien(ctx: Kontekst) -> dict:
    return {"statusy": [{"id_statusu": s.get("status_id"), "nazwa": nazwa_z_tlumaczen(s), "typ": s.get("type"),
                         "aktywny": s.get("active")} for s in ctx.slownik(P.Z_STATUSY)]}

