"""Wspólny kontekst narzędzi: konfiguracja, klient API, pamięć podręczna słowników."""

from __future__ import annotations

import time
from typing import Any

from . import pola_api as P
from .api import ShoperKlient
from .konfiguracja import Konfiguracja


class Kontekst:
    TTL = 600  # s – słowniki (języki, statusy, waluty…) odświeżane co 10 min

    def __init__(self, konf: Konfiguracja, klient: ShoperKlient):
        self.konf = konf
        self.klient = klient
        self._pamiec: dict[str, tuple[float, Any]] = {}

    def slownik(self, zasob: str) -> list[dict]:
        wpis = self._pamiec.get(zasob)
        if wpis and time.monotonic() - wpis[0] < self.TTL:
            return wpis[1]
        elementy, _ = self.klient.lista(zasob)
        self._pamiec[zasob] = (time.monotonic(), elementy)
        return elementy

    def aktywne_jezyki(self) -> list[str]:
        return [j.get("locale") or j.get("code") for j in self.slownik(P.Z_JEZYKI)
                if str(j.get("active", 1)) in ("1", "True", "true")]


def nazwa_z_tlumaczen(obiekt: dict, jezyk: str = "pl_PL", pole: str = "name") -> str:
    tl = obiekt.get("translations") or {}
    if isinstance(tl, dict):
        if jezyk in tl and isinstance(tl[jezyk], dict):
            return tl[jezyk].get(pole) or ""
        for v in tl.values():
            if isinstance(v, dict) and v.get(pole):
                return v[pole]
    return obiekt.get(pole) or ""
