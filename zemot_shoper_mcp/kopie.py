"""Kopie przed zmianą (JSON), kopie plików zdjęć i dziennik zmian (CSV)."""

from __future__ import annotations

import csv
import hashlib
import json
import secrets
from datetime import date, datetime
from pathlib import Path
from typing import Any, Iterable

from .konfiguracja import Konfiguracja

KOLUMNY_DZIENNIKA = ["data", "id_zmiany", "narzedzie", "id_produktu", "kod", "obiekt", "jezyk",
                     "pole", "stara", "nowa", "wynik"]


def teraz() -> datetime:
    return datetime.now().replace(microsecond=0)


def nowe_id_zmiany() -> str:
    return teraz().strftime("%Y%m%d-%H%M%S-") + secrets.token_hex(2)


def data_z_id(id_zmiany: str) -> str:
    d = id_zmiany[:8]
    return f"{d[:4]}-{d[4:6]}-{d[6:8]}"


def folder_dnia(konf: Konfiguracja, dzien: str | None = None) -> Path:
    return konf.folder_kopii / (dzien or date.today().isoformat())


def skrot(wartosc: Any, n: int = 80) -> str:
    if wartosc is None:
        return ""
    t = wartosc if isinstance(wartosc, str) else json.dumps(wartosc, ensure_ascii=False)
    t = " ".join(t.split())
    return t if len(t) <= n else t[: n - 1] + "…"


def _zapisz_json(sciezka: Path, dane: Any) -> None:
    sciezka.parent.mkdir(parents=True, exist_ok=True)
    tmp = sciezka.with_suffix(sciezka.suffix + ".tmp")
    tmp.write_text(json.dumps(dane, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(sciezka)


def zapisz_kopie(konf: Konfiguracja, id_zmiany: str, narzedzie: str, zmiany: list[dict],
                 stan_przed: dict | None = None, dodatkowe: dict | None = None) -> Path:
    """Zapisuje stary stan zmienianych pól PRZED wysłaniem zmiany. Zwraca ścieżkę pliku."""
    sciezka = folder_dnia(konf, data_z_id(id_zmiany)) / f"{id_zmiany}.json"
    czas = teraz().isoformat()
    _zapisz_json(sciezka, {
        "id_zmiany": id_zmiany,
        "narzedzie": narzedzie,
        "czas": czas,
        "zmiany": [{**z, "czas": czas} for z in zmiany],
        "stan_przed": stan_przed or {},
        **(dodatkowe or {}),
    })
    # kontrola: plik musi dać się odczytać
    json.loads(sciezka.read_text(encoding="utf-8"))
    return sciezka


def dopisz_wynik(konf: Konfiguracja, id_zmiany: str, wynik: dict) -> None:
    sciezka = folder_dnia(konf, data_z_id(id_zmiany)) / f"{id_zmiany}.json"
    if sciezka.exists():
        dane = json.loads(sciezka.read_text(encoding="utf-8"))
        dane["wynik"] = wynik
        _zapisz_json(sciezka, dane)


def wczytaj_kopie(konf: Konfiguracja, id_zmiany: str | None = None, id_produktu: int | None = None,
                  dzien: str | None = None) -> list[dict]:
    """Kopie według identyfikatora zmiany albo produktu (i opcjonalnie dnia RRRR-MM-DD), od najnowszej."""
    if id_zmiany:
        p = folder_dnia(konf, data_z_id(id_zmiany)) / f"{id_zmiany}.json"
        return [json.loads(p.read_text(encoding="utf-8"))] if p.exists() else []
    foldery = [folder_dnia(konf, dzien)] if dzien else sorted(konf.folder_kopii.glob("????-??-??"))
    wynik = []
    for f in foldery:
        for p in sorted(f.glob("*.json")):
            d = json.loads(p.read_text(encoding="utf-8"))
            if id_produktu is None or any(z.get("id_produktu") == id_produktu for z in d.get("zmiany", [])):
                wynik.append(d)
    return sorted(wynik, key=lambda d: d["id_zmiany"], reverse=True)


def kopia_pliku_zdjecia(konf: Konfiguracja, id_produktu: int, gfx_id: int, bajty: bytes,
                        rozszerzenie: str, dane: dict, id_zmiany: str) -> dict:
    """Zapisuje oryginalny plik zdjęcia + jego dane. Weryfikuje zapis (rozmiar i SHA-256)."""
    if not bajty:
        raise IOError("Pusty plik zdjęcia – kopia nieudana")
    folder = folder_dnia(konf, data_z_id(id_zmiany)) / "zdjecia" / str(id_produktu)
    folder.mkdir(parents=True, exist_ok=True)
    plik = folder / f"{gfx_id}_{id_zmiany}.{rozszerzenie}"
    plik.write_bytes(bajty)
    sha = hashlib.sha256(bajty).hexdigest()
    if hashlib.sha256(plik.read_bytes()).hexdigest() != sha:
        raise IOError("Kopia pliku zdjęcia uszkodzona")
    meta = {"gfx_id": gfx_id, "id_produktu": id_produktu, "plik": str(plik), "sha256": sha,
            "rozmiar": len(bajty), "dane": dane, "czas": teraz().isoformat()}
    _zapisz_json(plik.with_suffix(".json"), meta)
    return meta


# ------------------------------------------------------------------ dziennik CSV

def dopisz_dziennik(konf: Konfiguracja, wiersze: Iterable[dict]) -> None:
    plik = konf.plik_dziennika
    plik.parent.mkdir(parents=True, exist_ok=True)
    nowy = not plik.exists()
    with plik.open("a", newline="", encoding="utf-8-sig" if nowy else "utf-8") as f:
        w = csv.DictWriter(f, fieldnames=KOLUMNY_DZIENNIKA, delimiter=";", extrasaction="ignore")
        if nowy:
            w.writeheader()
        for r in wiersze:
            w.writerow({**r, "stara": skrot(r.get("stara")), "nowa": skrot(r.get("nowa"))})


def czytaj_dziennik(konf: Konfiguracja, od: str | None = None, do: str | None = None,
                    id_produktu: int | None = None, limit: int = 50) -> tuple[list[dict], int]:
    plik = konf.plik_dziennika
    if not plik.exists():
        return [], 0
    with plik.open(encoding="utf-8-sig", newline="") as f:
        wiersze = list(csv.DictReader(f, delimiter=";"))
    if od:
        wiersze = [w for w in wiersze if w["data"][:10] >= od]
    if do:
        wiersze = [w for w in wiersze if w["data"][:10] <= do]
    if id_produktu is not None:
        wiersze = [w for w in wiersze if w["id_produktu"] == str(id_produktu)]
    wiersze.reverse()
    return wiersze[:limit], len(wiersze)
