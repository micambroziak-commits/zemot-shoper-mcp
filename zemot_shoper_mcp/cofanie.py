"""Cofanie zmian z plików kopii (także zdjęć). Domyślnie podgląd; cofnięcie samo tworzy nową kopię."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from . import kopie
from . import pola_api as P
from . import tresci, zdjecia
from .dozwolone import JEZYK_PL
from .kontekst import Kontekst


def _zadania_produktow(kopia: dict, przywroc_migawke: bool) -> dict[int, dict[tuple, Any]]:
    zadania: dict[int, dict[tuple, Any]] = {}
    for z in kopia.get("zmiany", []):
        if z.get("zasob") == P.Z_PRODUKTY and z.get("sciezka"):
            zadania.setdefault(int(z["id_produktu"]), {})[tuple(z["sciezka"])] = z.get("wartosc")
    if przywroc_migawke:
        for idp, stan in (kopia.get("stan_przed") or {}).items():
            for j, pola in (stan.get("translations") or {}).items():
                for pole, v in pola.items():
                    if pole == P.T_NAZWA and j == JEZYK_PL:
                        continue  # polska nazwa – nigdy nie zapisujemy
                    if pole in tresci.POLA_TRESCI.values():
                        zadania.setdefault(int(idp), {})[(P.P_TLUMACZENIA, j, pole)] = v if v is not None else ""
    return zadania


def cofnij(ctx: Kontekst, id_zmiany: str | None, id_produktu: int | None, dzien: str | None,
           zapisz_zmiany: bool, przywroc_migawke: bool = False) -> dict:
    if not id_zmiany and id_produktu is None:
        raise ValueError("Podaj id_zmiany albo id_produktu (opcjonalnie z datą RRRR-MM-DD)")
    kopie_lista = kopie.wczytaj_kopie(ctx.konf, id_zmiany=id_zmiany, id_produktu=id_produktu, dzien=dzien)
    if not kopie_lista:
        return {"blad": "Nie znaleziono kopii dla podanych parametrów"}
    if id_zmiany is None and len(kopie_lista) > 1:
        return {"blad": "Pasuje kilka zmian – wskaż jedną przez id_zmiany",
                "zmiany": [{"id_zmiany": k["id_zmiany"], "narzedzie": k["narzedzie"], "czas": k["czas"],
                            "liczba_pol": len(k.get("zmiany", []))} for k in kopie_lista[:20]]}
    kopia = kopie_lista[0]
    narz = f"cofnij_zmiane:{kopia['id_zmiany']}"
    wynik: dict[str, Any] = {"cofana_zmiana": kopia["id_zmiany"], "narzedzie_pierwotne": kopia["narzedzie"]}

    # treści produktów
    zad = _zadania_produktow(kopia, przywroc_migawke)
    if id_produktu is not None:
        zad = {k: v for k, v in zad.items() if k == id_produktu}
    if zad:
        wynik["produkty"] = tresci.wykonaj(ctx, narz, zad, zapisz_zmiany)

    # zmiany istniejących zdjęć (alt, nazwa, kolejność, główne)
    zad_z: dict[int, dict[tuple, Any]] = {}
    for z in kopia.get("zmiany", []):
        if z.get("zasob") == P.Z_ZDJECIA and z.get("sciezka") and z.get("gfx_id"):
            v = z.get("wartosc")
            zad_z.setdefault(int(z["gfx_id"]), {})[tuple(z["sciezka"])] = "" if v is None else v
    if zad_z:
        wynik["zdjecia"] = zdjecia.wykonaj_zmiany_zdjec(ctx, narz, zad_z, zapisz_zmiany)

    # usunięte zdjęcie → ponowne wgranie pliku z danymi i pozycją
    meta = kopia.get("usuniete_zdjecie")
    if meta:
        d = meta.get("dane") or {}
        tl = d.get(P.Z_TLUMACZENIA) or {}
        alty = {j: (v or {}).get(P.Z_ALT) for j, v in tl.items() if (v or {}).get(P.Z_ALT)} if isinstance(tl, dict) else {}
        plik = Path(meta["plik"])
        wynik["przywrocenie_zdjecia"] = zdjecia.dodaj(
            ctx, int(meta["id_produktu"]), str(plik), None, alty,
            int(d[P.Z_KOLEJNOSC]) if d.get(P.Z_KOLEJNOSC) is not None else None,
            str(d.get(P.Z_GLOWNE)) == "1", zapisz_zmiany,
            nazwa=d.get(P.Z_NAZWA) or plik.stem, narzedzie=narz)
        wynik["uwaga"] = "Przywrócone zdjęcie dostanie nowy gfx_id."

    # dodane zdjęcie → usunięcie (z kopią pliku)
    dodane = (kopia.get("wynik") or {}).get("dodane_zdjecie")
    if dodane:
        wynik["usuniecie_dodanego"] = zdjecia.usun(ctx, int(dodane), zapisz_zmiany, narzedzie=narz)

    if len(wynik) == 2:
        wynik["wynik"] = "W kopii nie ma nic do przywrócenia"
    return wynik

