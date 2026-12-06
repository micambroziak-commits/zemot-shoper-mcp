"""Zdjęcia produktów (zasób product-images): dodawanie, alt i nazwa, kolejność, usuwanie z kopią, raport braków alt."""

from __future__ import annotations

import base64
import logging
from pathlib import Path
from typing import Any

from . import kopie
from . import pola_api as P
from .api import BladApi
from .dozwolone import NiedozwolonyZapis, zapisz, zatwierdz
from .kontekst import Kontekst
from .tresci import MAKS_PRODUKTOW, Sciezka, _przytnij, rowne, ustaw, wartosc

log = logging.getLogger("zemot_shoper_mcp.zdjecia")


# ------------------------------------------------------------------ pliki

def rozpoznaj_format(bajty: bytes) -> str | None:
    """Format po sygnaturze pliku (nie po nazwie): jpg / png / webp."""
    if bajty[:3] == b"\xff\xd8\xff":
        return "jpg"
    if bajty[:8] == b"\x89PNG\r\n\x1a\n":
        return "png"
    if bajty[:4] == b"RIFF" and bajty[8:12] == b"WEBP":
        return "webp"
    return None


def sprawdz_plik(bajty: bytes, zrodlo: str) -> str:
    if not bajty:
        raise ValueError(f"{zrodlo}: pusty plik")
    if len(bajty) > P.ZDJECIE_MAKS_BAJTOW:
        raise ValueError(f"{zrodlo}: {len(bajty)} B – więcej niż limit {P.ZDJECIE_MAKS_BAJTOW} B")
    fmt = rozpoznaj_format(bajty)
    if fmt is None:
        raise ValueError(f"{zrodlo}: nieobsługiwany format (dozwolone: JPG, PNG, WEBP)")
    return fmt


def wczytaj_zrodlo(ctx: Kontekst, plik: str | None, url: str | None) -> tuple[bytes, str, str]:
    """Zwraca (bajty, format, nazwa bez rozszerzenia). Plik NIE jest zmieniany."""
    if bool(plik) == bool(url):
        raise ValueError("Podaj dokładnie jedno: plik albo url")
    if plik:
        sciezka = Path(plik)
        bajty = sciezka.read_bytes()
        nazwa = sciezka.stem
        zrodlo = str(sciezka)
    else:
        bajty, _ = ctx.klient.pobierz_plik(url, maks_bajtow=P.ZDJECIE_MAKS_BAJTOW)  # type: ignore[arg-type]
        nazwa = Path(url.split("?")[0].rstrip("/")).stem or "zdjecie"  # type: ignore[union-attr]
        zrodlo = url  # type: ignore[assignment]
    return bajty, sprawdz_plik(bajty, zrodlo), nazwa


def url_pliku(ctx: Kontekst, zdj: dict) -> str:
    return P.WZOR_URL_ZDJECIA.format(sklep=ctx.konf.url.rstrip("/"), gfx_id=zdj.get(P.Z_ID),
                                     unic_name=zdj.get(P.Z_NAZWA_UNIKALNA) or zdj.get(P.Z_NAZWA),
                                     extension=zdj.get(P.Z_ROZSZERZENIE) or "jpg")


def zdjecia_produktu(ctx: Kontekst, id_produktu: int) -> list[dict]:
    el, _ = ctx.klient.lista(P.Z_ZDJECIA, filtry={P.Z_PRODUKT: id_produktu})
    return sorted(el, key=lambda z: int(z.get(P.Z_KOLEJNOSC) or 0))


def alt(zdj: dict, jezyk: str) -> str:
    tl = zdj.get(P.Z_TLUMACZENIA) or {}
    return ((tl.get(jezyk) or {}).get(P.Z_ALT) or "") if isinstance(tl, dict) else ""


def opis_zdjecia(ctx: Kontekst, zdj: dict) -> dict:
    tl = zdj.get(P.Z_TLUMACZENIA) or {}
    return {"gfx_id": zdj.get(P.Z_ID), "kolejnosc": zdj.get(P.Z_KOLEJNOSC), "glowne": str(zdj.get(P.Z_GLOWNE)) == "1",
            "nazwa": zdj.get(P.Z_NAZWA), "plik": url_pliku(ctx, zdj),
            "alt": {j: (v or {}).get(P.Z_ALT) for j, v in tl.items()} if isinstance(tl, dict) else {}}


def _dane_do_kopii(zdj: dict) -> dict:
    return {k: zdj.get(k) for k in (P.Z_ID, P.Z_PRODUKT, P.Z_NAZWA, P.Z_NAZWA_UNIKALNA, P.Z_ROZSZERZENIE,
                                    P.Z_KOLEJNOSC, P.Z_GLOWNE, P.Z_UKRYTE, P.Z_TLUMACZENIA)}


# ------------------------------------------------------------------ silnik zmian istniejących zdjęć

def _opis(s: Sciezka) -> tuple[str, str]:
    if s[0] == P.Z_TLUMACZENIA:
        return s[1], "alt"
    return "", {P.Z_NAZWA: "nazwa", P.Z_KOLEJNOSC: "kolejnosc", P.Z_GLOWNE: "glowne"}.get(s[0], s[0])


def wykonaj_zmiany_zdjec(ctx: Kontekst, narzedzie: str, zadania: dict[int, dict[Sciezka, Any]],
                         zapisz_zmiany: bool, id_zmiany: str | None = None) -> dict:
    """zadania: {gfx_id: {ścieżka: nowa wartość}}"""
    if not zadania:
        return {"wynik": "brak zmian do wykonania"}
    odrzucone: list[dict] = []
    dobre = {}
    for gfx, sc in zadania.items():
        dane: dict = {}
        for s, v in sc.items():
            ustaw(dane, s, v)
        try:
            zatwierdz("PUT", P.Z_ZDJECIA, gfx, dane)
            dobre[gfx] = sc
        except NiedozwolonyZapis as e:
            odrzucone.append({"gfx_id": gfx, "blad": str(e)})

    odp = ctx.klient.bulk_odczyt((str(g), f"{P.Z_ZDJECIA}/{g}", None) for g in dobre) if dobre else {}
    stany = {g: odp.get(str(g), BladApi(404, "brak odpowiedzi")) for g in dobre}
    produkty = {s.get(P.Z_PRODUKT) for s in stany.values() if isinstance(s, dict)}
    if len(produkty) > MAKS_PRODUKTOW:
        return {"blad": f"Jedno wywołanie zmienia zdjęcia najwyżej {MAKS_PRODUKTOW} produktów (jest {len(produkty)})."}

    roznice: dict[int, list] = {}
    for g, sc in dobre.items():
        z = stany[g]
        if isinstance(z, Exception):
            odrzucone.append({"gfx_id": g, "blad": f"nie udało się odczytać zdjęcia: {z}"})
            continue
        r = [(s, wartosc(z, s), v) for s, v in sc.items() if not rowne(wartosc(z, s), v, s)]
        if r:
            roznice[g] = r
    podglad = [{"gfx_id": g, "id_produktu": stany[g].get(P.Z_PRODUKT), "jezyk": _opis(s)[0], "pole": _opis(s)[1],
                "stara": _przytnij(st), "nowa": _przytnij(nw)} for g, l in roznice.items() for s, st, nw in l]
    wynik: dict[str, Any] = {"liczba_zmian": len(podglad), "zdjecia_ze_zmianami": len(roznice)}
    if odrzucone:
        wynik["odrzucone"] = odrzucone
    if not zapisz_zmiany:
        wynik.update(tryb="PODGLĄD – nic nie zapisano (użyj zapisz=true, aby zapisać)", roznice=podglad)
        return wynik
    if not roznice:
        wynik["tryb"] = "ZAPIS – nie było nic do zmiany"
        return wynik

    id_zmiany = id_zmiany or kopie.nowe_id_zmiany()
    zm = [{"zasob": P.Z_ZDJECIA, "gfx_id": g, "id_produktu": stany[g].get(P.Z_PRODUKT), "sciezka": list(s),
           "jezyk": _opis(s)[0], "pole": _opis(s)[1], "wartosc": st, "nowa": nw}
          for g, l in roznice.items() for s, st, nw in l]
    plik = kopie.zapisz_kopie(ctx.konf, id_zmiany, narzedzie, zm,
                              {str(g): _dane_do_kopii(stany[g]) for g in roznice})
    udane, nieudane, dziennik = [], [], []
    czas = kopie.teraz().isoformat(sep=" ")
    for g, l in roznice.items():
        dane: dict = {}
        for s, _, nw in l:
            ustaw(dane, s, nw)
        try:
            zapisz(ctx.klient, "PUT", P.Z_ZDJECIA, g, dane)
            po = ctx.klient.get(P.Z_ZDJECIA, g)
            rozn = [{"pole": ".".join(map(str, s)), "oczekiwano": nw, "jest": wartosc(po, s)}
                    for s, _, nw in l if not rowne(wartosc(po, s), nw, s)]
            status = "zapisano i potwierdzono" if not rozn else "zapisano, ale wykryto różnicę"
            (udane if not rozn else nieudane).append({"gfx_id": g, "status": status, **({"roznice": rozn} if rozn else {})})
        except (BladApi, NiedozwolonyZapis) as e:
            status = f"BŁĄD: {e}"
            nieudane.append({"gfx_id": g, "blad": str(e)})
        for s, st, nw in l:
            j, p = _opis(s)
            dziennik.append({"data": czas, "id_zmiany": id_zmiany, "narzedzie": narzedzie,
                             "id_produktu": stany[g].get(P.Z_PRODUKT), "kod": "", "obiekt": f"zdjęcie {g}",
                             "jezyk": j, "pole": p, "stara": st, "nowa": nw, "wynik": status})
    kopie.dopisz_dziennik(ctx.konf, dziennik)
    kopie.dopisz_wynik(ctx.konf, id_zmiany, {"udane": udane, "nieudane": nieudane})
    wynik.update(tryb="ZAPIS", id_zmiany=id_zmiany, kopia=str(plik), udane=udane, nieudane=nieudane)
    return wynik


# ------------------------------------------------------------------ narzędzia

def zmien_alt(ctx: Kontekst, zmiany: list[dict], zapisz_zmiany: bool) -> dict:
    zadania: dict[int, dict[Sciezka, Any]] = {}
    for z in zmiany:
        g = int(z["gfx_id"])
        if z.get("alt") is not None:
            if not z.get("jezyk"):
                raise ValueError(f"Zdjęcie {g}: alt wymaga podania języka")
            zadania.setdefault(g, {})[(P.Z_TLUMACZENIA, z["jezyk"], P.Z_ALT)] = z["alt"]
        if z.get("nazwa") is not None:
            zadania.setdefault(g, {})[(P.Z_NAZWA,)] = z["nazwa"]
    return wykonaj_zmiany_zdjec(ctx, "zmien_alt_zdjec", zadania, zapisz_zmiany)


def ustaw_kolejnosc(ctx: Kontekst, id_produktu: int, kolejnosc: list[int] | None, glowne: int | None,
                    zapisz_zmiany: bool) -> dict:
    obecne = zdjecia_produktu(ctx, id_produktu)
    ids = [int(z[P.Z_ID]) for z in obecne]
    kolejnosc = [int(x) for x in (kolejnosc or [])]
    obce = [g for g in kolejnosc if g not in ids]
    if obce:
        raise ValueError(f"Zdjęcia {obce} nie należą do produktu {id_produktu} (jego zdjęcia: {ids})")
    if len(set(kolejnosc)) != len(kolejnosc):
        raise ValueError("Powtórzone zdjęcie w kolejności")
    nowa = kolejnosc + [g for g in ids if g not in kolejnosc]
    if glowne is not None and int(glowne) not in ids:
        raise ValueError(f"Zdjęcie {glowne} nie należy do produktu {id_produktu}")
    zadania: dict[int, dict[Sciezka, Any]] = {}
    for poz, g in enumerate(nowa, start=1):
        if kolejnosc:
            zadania.setdefault(g, {})[(P.Z_KOLEJNOSC,)] = poz
        if glowne is not None:
            zadania.setdefault(g, {})[(P.Z_GLOWNE,)] = 1 if g == int(glowne) else 0
    w = wykonaj_zmiany_zdjec(ctx, "ustaw_kolejnosc_zdjec", zadania, zapisz_zmiany)
    w["kolejnosc_docelowa"] = nowa
    return w


def dodaj(ctx: Kontekst, id_produktu: int, plik: str | None, url: str | None, alty: dict[str, str] | None,
          pozycja: int | None, glowne: bool, zapisz_zmiany: bool, id_zmiany: str | None = None,
          nazwa: str | None = None, narzedzie: str = "dodaj_zdjecie") -> dict:
    bajty, fmt, nazwa_pliku = wczytaj_zrodlo(ctx, plik, url)
    nazwa = nazwa or nazwa_pliku
    dane: dict[str, Any] = {P.Z_PRODUKT: int(id_produktu), P.Z_ZAWARTOSC: base64.b64encode(bajty).decode("ascii"),
                            P.Z_NAZWA: nazwa}
    if alty:
        dane[P.Z_TLUMACZENIA] = {j: {P.Z_ALT: t} for j, t in alty.items()}
    if pozycja is not None:
        dane[P.Z_KOLEJNOSC] = int(pozycja)
    if glowne:
        dane[P.Z_GLOWNE] = 1
    przepustka = zatwierdz("POST", P.Z_ZDJECIA, None, dane)  # lista dozwolonych przed czymkolwiek
    opis = {"id_produktu": id_produktu, "zrodlo": plik or url, "format": fmt, "rozmiar_bajtow": len(bajty),
            "nazwa": nazwa, "alt": alty or {}, "pozycja": pozycja, "glowne": glowne,
            "uwaga": "plik wysyłany bez zmian (bez kompresji, kadrowania i zmiany nazwy)"}
    if not zapisz_zmiany:
        return {"tryb": "PODGLĄD – nic nie zapisano (użyj zapisz=true, aby zapisać)", "nowe_zdjecie": opis}

    id_zmiany = id_zmiany or kopie.nowe_id_zmiany()
    plik_kopii = kopie.zapisz_kopie(ctx.konf, id_zmiany, narzedzie,
                                    [{"zasob": P.Z_ZDJECIA, "id_produktu": id_produktu, "pole": "nowe zdjęcie",
                                      "wartosc": None, "nowa": opis}])
    czas = kopie.teraz().isoformat(sep=" ")
    try:
        odp = ctx.klient.wyslij(przepustka)
    except BladApi as e:
        kopie.dopisz_dziennik(ctx.konf, [{"data": czas, "id_zmiany": id_zmiany, "narzedzie": narzedzie,
                                          "id_produktu": id_produktu, "obiekt": "zdjęcie", "pole": "dodanie",
                                          "nowa": nazwa, "wynik": f"BŁĄD: {e}"}])
        return {"tryb": "ZAPIS", "id_zmiany": id_zmiany, "blad": str(e)}
    gfx = int(odp if isinstance(odp, (int, str)) else (odp or {}).get(P.Z_ID))
    kopie.dopisz_wynik(ctx.konf, id_zmiany, {"dodane_zdjecie": gfx})
    # weryfikacja
    try:
        po = ctx.klient.get(P.Z_ZDJECIA, gfx)
        rozn = []
        for j, t in (alty or {}).items():
            if alt(po, j) != t:
                rozn.append({"pole": f"alt {j}", "oczekiwano": t, "jest": alt(po, j)})
        if pozycja is not None and not rowne(po.get(P.Z_KOLEJNOSC), pozycja, (P.Z_KOLEJNOSC,)):
            rozn.append({"pole": "kolejnosc", "oczekiwano": pozycja, "jest": po.get(P.Z_KOLEJNOSC)})
        if glowne and str(po.get(P.Z_GLOWNE)) != "1":
            rozn.append({"pole": "glowne", "oczekiwano": 1, "jest": po.get(P.Z_GLOWNE)})
        if po.get(P.Z_ROZSZERZENIE) and str(po.get(P.Z_ROZSZERZENIE)).lower().replace("jpeg", "jpg") != fmt:
            rozn.append({"pole": "format", "oczekiwano": fmt, "jest": po.get(P.Z_ROZSZERZENIE),
                         "uwaga": "API zapisało zdjęcie w innym formacie (konwersja po stronie Shopera)"})
        status = "zapisano i potwierdzono" if not rozn else "zapisano, ale wykryto różnicę"
    except BladApi as e:
        rozn, status = [{"blad": str(e)}], "zapisano, brak potwierdzenia"
    kopie.dopisz_dziennik(ctx.konf, [{"data": czas, "id_zmiany": id_zmiany, "narzedzie": narzedzie,
                                      "id_produktu": id_produktu, "obiekt": f"zdjęcie {gfx}", "pole": "dodanie",
                                      "nowa": f"{nazwa}.{fmt} ({len(bajty)} B)", "wynik": status}])
    w = {"tryb": "ZAPIS", "id_zmiany": id_zmiany, "kopia": str(plik_kopii), "gfx_id": gfx, "status": status,
         "nowe_zdjecie": opis}
    if rozn:
        w["roznice"] = rozn
    return w


def usun(ctx: Kontekst, gfx_id: int, zapisz_zmiany: bool, id_zmiany: str | None = None,
         narzedzie: str = "usun_zdjecie") -> dict:
    zatwierdz("DELETE", P.Z_ZDJECIA, int(gfx_id), None)
    zdj = ctx.klient.get(P.Z_ZDJECIA, int(gfx_id))
    opis = opis_zdjecia(ctx, zdj)
    idp = int(zdj.get(P.Z_PRODUKT))
    if not zapisz_zmiany:
        return {"tryb": "PODGLĄD – nic nie usunięto (użyj zapisz=true; przed usunięciem plik zostanie skopiowany)",
                "id_produktu": idp, "zdjecie": opis}
    id_zmiany = id_zmiany or kopie.nowe_id_zmiany()
    # 1. kopia pliku w pełnej rozdzielczości – bez udanej kopii NIE usuwamy
    try:
        bajty, _ = ctx.klient.pobierz_plik(opis["plik"])
        fmt = rozpoznaj_format(bajty)
        if fmt is None:
            raise IOError("pobrany plik nie jest zdjęciem JPG/PNG/WEBP")
        meta = kopie.kopia_pliku_zdjecia(ctx.konf, idp, int(gfx_id), bajty, fmt, _dane_do_kopii(zdj), id_zmiany)
    except Exception as e:  # noqa: BLE001 – każda porażka kopii blokuje usunięcie
        return {"tryb": "ZAPIS", "status": "NIE USUNIĘTO – kopia pliku nieudana", "blad": str(e), "zdjecie": opis}
    plik_kopii = kopie.zapisz_kopie(ctx.konf, id_zmiany, narzedzie,
                                    [{"zasob": P.Z_ZDJECIA, "gfx_id": int(gfx_id), "id_produktu": idp,
                                      "pole": "usunięcie zdjęcia", "wartosc": opis, "nowa": None}],
                                    dodatkowe={"usuniete_zdjecie": meta})
    czas = kopie.teraz().isoformat(sep=" ")
    try:
        zapisz(ctx.klient, "DELETE", P.Z_ZDJECIA, int(gfx_id), None)
    except BladApi as e:
        status = f"BŁĄD: {e}"
    else:
        try:
            ctx.klient.get(P.Z_ZDJECIA, int(gfx_id))
            status = "usunięcie niepotwierdzone – zdjęcie nadal istnieje"
        except BladApi as e:
            status = "usunięto i potwierdzono" if e.status == 404 else f"brak potwierdzenia: {e}"
    kopie.dopisz_dziennik(ctx.konf, [{"data": czas, "id_zmiany": id_zmiany, "narzedzie": narzedzie,
                                      "id_produktu": idp, "obiekt": f"zdjęcie {gfx_id}", "pole": "usunięcie",
                                      "stara": opis["plik"], "wynik": status}])
    kopie.dopisz_wynik(ctx.konf, id_zmiany, {"status": status})
    return {"tryb": "ZAPIS", "id_zmiany": id_zmiany, "status": status, "kopia_pliku": meta["plik"],
            "kopia": str(plik_kopii), "zdjecie": opis}


def braki_alt(ctx: Kontekst, jezyk: str | None, id_kategorii: int | None, id_producenta: int | None) -> list[dict]:
    jezyki = [jezyk] if jezyk else ctx.aktywne_jezyki()
    filtry_prod: dict[str, Any] = {}
    if id_kategorii is not None:
        filtry_prod[P.P_KATEGORIA] = id_kategorii
    if id_producenta is not None:
        filtry_prod[P.P_PRODUCENT] = id_producenta
    if filtry_prod:
        prod, _ = ctx.klient.lista(P.Z_PRODUKTY, filtry=filtry_prod)
        ids = [int(p[P.P_ID]) for p in prod]
        zdj: list[dict] = []
        for i in range(0, len(ids), 50):
            el, _ = ctx.klient.lista(P.Z_ZDJECIA, filtry={P.Z_PRODUKT: {"IN": ids[i:i + 50]}})
            zdj += el
    else:
        zdj, _ = ctx.klient.lista(P.Z_ZDJECIA)
    wynik = []
    for z in zdj:
        nazwy = {str(z.get(P.Z_NAZWA) or ""), str(z.get(P.Z_NAZWA_UNIKALNA) or "")}
        nazwy |= {f"{n}.{z.get(P.Z_ROZSZERZENIE)}" for n in list(nazwy) if n}
        nazwy = {n.lower() for n in nazwy if n}
        for j in jezyki:
            a = alt(z, j).strip()
            if not a or a.lower() in nazwy:
                wynik.append({"id_produktu": z.get(P.Z_PRODUKT), "gfx_id": z.get(P.Z_ID), "jezyk": j,
                              "alt": a, "problem": "brak alt" if not a else "alt = nazwa pliku",
                              "nazwa": z.get(P.Z_NAZWA)})
    return wynik
