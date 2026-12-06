"""Konfiguracja: plik .env poza repozytorium, folder roboczy łącznika, log bez danych dostępowych."""

from __future__ import annotations

import logging
import os
import re
from dataclasses import dataclass, field
from pathlib import Path

DOMYSLNE_MIEJSCA_ENV = [
    Path(r"C:\zemot-shoper-mcp\.env"),
    Path.cwd() / ".env",
    Path(__file__).resolve().parent.parent / ".env",
]


def wczytaj_env(sciezka: Path) -> dict[str, str]:
    """Prosty parser pliku .env (KLUCZ=wartość, # komentarze, opcjonalne cudzysłowy)."""
    wynik: dict[str, str] = {}
    for linia in sciezka.read_text(encoding="utf-8-sig").splitlines():
        linia = linia.strip()
        if not linia or linia.startswith("#") or "=" not in linia:
            continue
        klucz, wartosc = linia.split("=", 1)
        wartosc = wartosc.strip()
        if len(wartosc) >= 2 and wartosc[0] == wartosc[-1] and wartosc[0] in "\"'":
            wartosc = wartosc[1:-1]
        wynik[klucz.strip()] = wartosc
    return wynik


@dataclass
class Konfiguracja:
    url: str
    login: str
    haslo: str = field(repr=False)
    folder: Path
    tempo: float = 2.0  # własne ograniczenie: zapytań na sekundę

    @property
    def api(self) -> str:
        return self.url.rstrip("/") + "/webapi/rest"

    @property
    def folder_kopii(self) -> Path:
        return self.folder / "kopie"

    @property
    def folder_eksportu(self) -> Path:
        return self.folder / "eksport"

    @property
    def plik_dziennika(self) -> Path:
        return self.folder / "dziennik_zmian.csv"

    @property
    def plik_logu(self) -> Path:
        return self.folder / "logi" / "zemot_shoper_mcp.log"


def znajdz_env() -> Path | None:
    jawny = os.environ.get("ZEMOT_SHOPER_ENV")
    if jawny:
        return Path(jawny)
    for p in DOMYSLNE_MIEJSCA_ENV:
        if p.is_file():
            return p
    return None


def zaladuj() -> Konfiguracja:
    plik = znajdz_env()
    wartosci: dict[str, str] = {}
    if plik and plik.is_file():
        wartosci = wczytaj_env(plik)
    # zmienne środowiskowe mają pierwszeństwo przed plikiem
    for k in ("SHOPER_URL", "SHOPER_LOGIN", "SHOPER_PASSWORD", "ZEMOT_SHOPER_DIR", "SHOPER_TEMPO"):
        if os.environ.get(k):
            wartosci[k] = os.environ[k]
    brak = [k for k in ("SHOPER_URL", "SHOPER_LOGIN", "SHOPER_PASSWORD") if not wartosci.get(k)]
    if brak:
        raise RuntimeError(
            "Brak ustawień w .env: " + ", ".join(brak)
            + f". Szukano pliku: {plik or ', '.join(map(str, DOMYSLNE_MIEJSCA_ENV))}"
        )
    folder = Path(wartosci.get("ZEMOT_SHOPER_DIR") or (plik.parent if plik else Path.cwd()))
    return Konfiguracja(
        url=wartosci["SHOPER_URL"],
        login=wartosci["SHOPER_LOGIN"],
        haslo=wartosci["SHOPER_PASSWORD"],
        folder=folder,
        tempo=float(wartosci.get("SHOPER_TEMPO") or 2.0),
    )


# ---------------------------------------------------------------- log bez sekretów

_SEKRETY: set[str] = set()
_WZORY = [
    re.compile(r"(Bearer\s+)[A-Za-z0-9._\-]+", re.I),
    re.compile(r"(Basic\s+)[A-Za-z0-9+/=]+", re.I),
    re.compile(r'("?access_token"?\s*[:=]\s*"?)[^",\s}]+', re.I),
    re.compile(r'("?password"?\s*[:=]\s*"?)[^",\s}]+', re.I),
]


def zarejestruj_sekret(wartosc: str | None) -> None:
    if wartosc and len(wartosc) >= 4:
        _SEKRETY.add(wartosc)


def ukryj_sekrety(tekst: str) -> str:
    for s in _SEKRETY:
        tekst = tekst.replace(s, "***")
    for w in _WZORY:
        tekst = w.sub(r"\1***", tekst)
    return tekst


class FiltrSekretow(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        record.msg = ukryj_sekrety(record.getMessage())
        record.args = None
        return True


def ustaw_log(plik: Path) -> logging.Logger:
    log = logging.getLogger("zemot_shoper_mcp")
    if any(getattr(h, "_zemot", False) for h in log.handlers):
        return log
    plik.parent.mkdir(parents=True, exist_ok=True)
    h = logging.FileHandler(plik, encoding="utf-8")
    h._zemot = True  # type: ignore[attr-defined]
    h.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    h.addFilter(FiltrSekretow())
    log.addHandler(h)
    log.setLevel(logging.INFO)
    # httpx loguje adresy zapytań na poziomie INFO – wyciszamy
    logging.getLogger("httpx").setLevel(logging.WARNING)
    return log
