"""Walidacja HTML: tylko sprawdzenie, czy znaczniki są domknięte. Tekst NIE jest przeformatowywany."""

from __future__ import annotations

from html.parser import HTMLParser

PUSTE = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta",
         "param", "source", "track", "wbr"}
# znaczniki, których zamknięcie HTML dopuszcza pominąć – i tak wymagamy domknięcia,
# żeby opis był jednoznaczny; wyjątek tylko dla elementów pustych.


class _Sprawdzacz(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.stos: list[tuple[str, tuple[int, int]]] = []
        self.bledy: list[str] = []

    def handle_starttag(self, tag, attrs):
        if tag not in PUSTE:
            self.stos.append((tag, self.getpos()))

    def handle_startendtag(self, tag, attrs):
        pass  # <br/>, <img .../> – samozamykające

    def handle_endtag(self, tag):
        if tag in PUSTE:
            return
        if not self.stos:
            self.bledy.append(f"zamknięcie </{tag}> bez otwarcia (wiersz {self.getpos()[0]})")
            return
        if self.stos[-1][0] == tag:
            self.stos.pop()
            return
        otwarte = [t for t, _ in self.stos]
        if tag in otwarte:
            while self.stos and self.stos[-1][0] != tag:
                t, poz = self.stos.pop()
                self.bledy.append(f"niedomknięty <{t}> (wiersz {poz[0]}), zamknięty przez </{tag}>")
            self.stos.pop()
        else:
            self.bledy.append(f"zamknięcie </{tag}> bez otwarcia (wiersz {self.getpos()[0]})")


def bledy_html(tekst: str) -> list[str]:
    """Lista błędów domknięcia znaczników (pusta = OK)."""
    if not tekst or "<" not in tekst:
        return []
    p = _Sprawdzacz()
    p.feed(tekst)
    p.close()
    bledy = list(p.bledy)
    for t, poz in p.stos:
        bledy.append(f"niedomknięty <{t}> (wiersz {poz[0]})")
    return bledy
