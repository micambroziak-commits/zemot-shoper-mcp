"""Klient REST API Shopera: token w pamięci, własne tempo, obsługa 429, stronicowanie, /bulk.

Zapis (PUT/POST/DELETE) jest możliwy WYŁĄCZNIE przez obiekt `Przepustka`, który tworzy tylko
`dozwolone.zatwierdz()` po sprawdzeniu listy dozwolonych zasobów i pól. Klient wysyła dokładnie
to, co jest w przepustce – nic więcej.
"""

from __future__ import annotations

import json
import logging
import time
from dataclasses import dataclass
from typing import Any, Callable, Iterable

import httpx

from . import pola_api as P
from .konfiguracja import Konfiguracja, ukryj_sekrety, zarejestruj_sekret

log = logging.getLogger("zemot_shoper_mcp.api")


class BladApi(Exception):
    def __init__(self, status: int, komunikat: str):
        self.status = status
        super().__init__(ukryj_sekrety(f"HTTP {status}: {komunikat}"))


@dataclass(frozen=True)
class Przepustka:
    """Zatwierdzona operacja zapisu. Tworzona wyłącznie w dozwolone.zatwierdz()."""

    metoda: str          # PUT / POST / DELETE
    zasob: str           # np. "products"
    id_obiektu: int | None
    dane: dict | None
    podpis: str          # kontrola, że dane nie zmieniły się po zatwierdzeniu

    @property
    def sciezka(self) -> str:
        return f"{self.zasob}/{self.id_obiektu}" if self.id_obiektu is not None else self.zasob


def podpis_danych(metoda: str, zasob: str, id_obiektu: Any, dane: Any) -> str:
    return json.dumps([metoda, zasob, id_obiektu, dane], sort_keys=True, ensure_ascii=False, default=str)


class Ogranicznik:
    """Własne ograniczenie tempa: najwyżej `tempo` zapytań na sekundę."""

    def __init__(self, tempo: float, zegar: Callable[[], float] = time.monotonic,
                 czekaj: Callable[[float], None] = time.sleep):
        self.odstep = 1.0 / max(tempo, 0.1)
        self.zegar = zegar
        self.czekaj = czekaj
        self._ostatnie = -1e9

    def przed_zapytaniem(self) -> None:
        teraz = self.zegar()
        brak = self._ostatnie + self.odstep - teraz
        if brak > 0:
            self.czekaj(brak)
        self._ostatnie = max(teraz, self._ostatnie + self.odstep)


class ShoperKlient:
    MAKS_PONOWIEN_429 = 6

    def __init__(self, konf: Konfiguracja, transport: httpx.BaseTransport | None = None,
                 czekaj: Callable[[float], None] = time.sleep,
                 zegar: Callable[[], float] = time.monotonic):
        self.konf = konf
        zarejestruj_sekret(konf.haslo)
        self._http = httpx.Client(transport=transport, timeout=60.0,
                                  headers={"User-Agent": "zemot-shoper-mcp/0.1"})
        # osobny klient do pobierania plików (bez nagłówka autoryzacji)
        self._pliki = httpx.Client(transport=transport, timeout=120.0, follow_redirects=True,
                                   headers={"User-Agent": "zemot-shoper-mcp/0.1"})
        self._czekaj = czekaj
        self._zegar = zegar
        self._ogr = Ogranicznik(konf.tempo, zegar=zegar, czekaj=czekaj)
        self._token: str | None = None
        self._token_do: float = 0.0
        self.licznik_zapytan = 0

    # ------------------------------------------------------------------ autoryzacja
    def _autoryzuj(self) -> None:
        self._ogr.przed_zapytaniem()
        odp = self._http.post(f"{self.konf.api}/{P.SCIEZKA_AUTH}",
                              auth=(self.konf.login, self.konf.haslo))
        self.licznik_zapytan += 1
        if odp.status_code != 200:
            raise BladApi(odp.status_code, "nieudane logowanie do API (sprawdź login/hasło i uprawnienia)")
        dane = odp.json()
        self._token = dane[P.POLE_TOKEN]
        zarejestruj_sekret(self._token)
        wazny = float(dane.get(P.POLE_TOKEN_WAZNOSC) or 3600)
        self._token_do = self._zegar() + wazny - 60  # odświeżamy minutę przed końcem
        log.info("Uzyskano token API (ważny %.0f s)", wazny)

    def _naglowki(self) -> dict[str, str]:
        if not self._token or self._zegar() >= self._token_do:
            self._autoryzuj()
        return {"Authorization": f"Bearer {self._token}"}

    # ------------------------------------------------------------------ zapytanie
    def _zadanie(self, metoda: str, sciezka: str, params: dict | None = None,
                 dane: Any = None) -> Any:
        proba_auth = 0
        proba_429 = 0
        proba_5xx = 0
        while True:
            naglowki = self._naglowki()
            self._ogr.przed_zapytaniem()
            odp = self._http.request(metoda, f"{self.konf.api}/{sciezka}", params=params,
                                     json=dane, headers=naglowki)
            self.licznik_zapytan += 1
            self._reaguj_na_limit(odp)
            if odp.status_code == 401 and proba_auth == 0:
                proba_auth += 1
                self._token = None
                continue
            if odp.status_code == 429 and proba_429 < self.MAKS_PONOWIEN_429:
                proba_429 += 1
                czas = self._retry_after(odp) or min(2 ** proba_429, 30)
                log.warning("HTTP 429 – czekam %.1f s (próba %d)", czas, proba_429)
                self._czekaj(czas)
                continue
            if odp.status_code >= 500 and metoda == "GET" and proba_5xx < 3:
                proba_5xx += 1
                self._czekaj(2 ** proba_5xx)
                continue
            if odp.status_code >= 400:
                raise BladApi(odp.status_code, self._opis_bledu(odp))
            if not odp.content:
                return None
            try:
                return odp.json()
            except ValueError:
                return odp.text

    @staticmethod
    def _retry_after(odp: httpx.Response) -> float | None:
        w = odp.headers.get("Retry-After")
        try:
            return float(w) if w is not None else None
        except ValueError:
            return None

    def _reaguj_na_limit(self, odp: httpx.Response) -> None:
        """Gdy „wiadro” Shopera jest prawie pełne – dodatkowo zwalniamy."""
        try:
            zuzyte = float(odp.headers.get(P.NAGLOWEK_WYWOLANIA, ""))
            limit = float(odp.headers.get(P.NAGLOWEK_LIMIT, ""))
        except ValueError:
            return
        if limit > 0 and zuzyte / limit >= 0.8:
            self._czekaj(1.0)

    @staticmethod
    def _opis_bledu(odp: httpx.Response) -> str:
        try:
            j = odp.json()
            if isinstance(j, dict):
                return str(j.get("error_description") or j.get("error") or j)[:500]
            return str(j)[:500]
        except ValueError:
            return odp.text[:500]

    # ------------------------------------------------------------------ odczyt
    def get(self, zasob: str, id_obiektu: Any = None, params: dict | None = None) -> Any:
        sciezka = f"{zasob}/{id_obiektu}" if id_obiektu is not None else zasob
        return self._zadanie("GET", sciezka, params=params)

    def strona(self, zasob: str, filtry: dict | None = None, sortuj: str | list | None = None,
               limit: int = P.LISTA_LIMIT_MAKS, strona: int = 1) -> dict:
        params: dict[str, Any] = {"limit": min(limit, P.LISTA_LIMIT_MAKS), "page": strona}
        if filtry:
            params["filters"] = json.dumps(filtry, ensure_ascii=False)
        if sortuj:
            params["order"] = json.dumps(sortuj) if isinstance(sortuj, list) else sortuj
        return self._zadanie("GET", zasob, params=params) or {}

    def lista(self, zasob: str, filtry: dict | None = None, sortuj: str | list | None = None,
              maks: int | None = None) -> tuple[list[dict], int]:
        """Wszystkie elementy (strona po stronie). Zwraca (elementy, łączna liczba w sklepie)."""
        wynik: list[dict] = []
        nr = 1
        laczna = 0
        while True:
            s = self.strona(zasob, filtry, sortuj, strona=nr)
            elementy = s.get("list") or []
            laczna = int(s.get("count") or len(elementy))
            wynik.extend(elementy)
            stron = int(s.get("pages") or 1)
            if maks is not None and len(wynik) >= maks:
                return wynik[:maks], laczna
            if nr >= stron or not elementy:
                return wynik, laczna
            nr += 1

    def bulk_odczyt(self, zapytania: Iterable[tuple[str, str, dict | None]]) -> dict[str, Any]:
        """Wiele GET-ów w jednym /bulk. zapytania: (id, ścieżka np. 'products/5', params)."""
        lista = list(zapytania)
        wynik: dict[str, Any] = {}
        for i in range(0, len(lista), P.BULK_MAKS):
            paczka = [{"id": z[0], "path": f"/webapi/rest/{z[1]}", "method": "GET",
                       **({"params": z[2]} if z[2] else {})} for z in lista[i:i + P.BULK_MAKS]]
            odp = self._zadanie("POST", P.SCIEZKA_BULK, dane=paczka) or {}
            for el in odp.get("items") or []:
                if el is None:
                    continue
                kod = int(el.get("code") or 0)
                wynik[str(el.get("id"))] = el.get("body") if 200 <= kod < 300 else BladApi(kod, str(el.get("body"))[:300])
        return wynik

    # ------------------------------------------------------------------ zapis (tylko z przepustką)
    def wyslij(self, przepustka: Przepustka) -> Any:
        if not isinstance(przepustka, Przepustka):
            raise PermissionError("Zapis do API możliwy tylko przez dozwolone.zatwierdz()")
        if przepustka.podpis != podpis_danych(przepustka.metoda, przepustka.zasob,
                                               przepustka.id_obiektu, przepustka.dane):
            raise PermissionError("Dane zapisu zmieniły się po zatwierdzeniu")
        log.info("ZAPIS %s %s pola=%s", przepustka.metoda, przepustka.sciezka,
                 sorted((przepustka.dane or {}).keys()))
        return self._zadanie(przepustka.metoda, przepustka.sciezka, dane=przepustka.dane)

    # ------------------------------------------------------------------ pliki
    def pobierz_plik(self, url: str, maks_bajtow: int | None = None) -> tuple[bytes, str]:
        """Pobiera plik (np. zdjęcie). Zwraca (bajty, content-type). Bez nagłówka autoryzacji."""
        odp = self._pliki.get(url)
        if odp.status_code != 200:
            raise BladApi(odp.status_code, f"nie udało się pobrać pliku {url}")
        if maks_bajtow is not None and len(odp.content) > maks_bajtow:
            raise ValueError(f"Plik {url} ma {len(odp.content)} B – więcej niż limit {maks_bajtow} B")
        return odp.content, odp.headers.get("Content-Type", "")

    def zamknij(self) -> None:
        self._http.close()
        self._pliki.close()
