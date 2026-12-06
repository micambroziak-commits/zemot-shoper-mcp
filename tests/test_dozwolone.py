"""Lista dozwolonych pól: wszystko spoza listy jest odrzucane."""
import re
from pathlib import Path

import pytest

from zemot_shoper_mcp.api import Przepustka
from zemot_shoper_mcp.dozwolone import NiedozwolonyZapis, zatwierdz

PAKIET = Path(__file__).resolve().parent.parent / "zemot_shoper_mcp"


@pytest.mark.parametrize("dane", [
    {"translations": {"pl_PL": {"description": "<p>a</p>", "short_description": "b"}}},
    {"translations": {"en_GB": {"name": "Lamp", "seo_title": "t", "seo_description": "d",
                                "seo_keywords": "k", "seo_url": "lamp"}}},
    {"attributes": {"31": "24V"}},
    {"stock": {"price_buying": 41.5}},
])
def test_dozwolone_pola_produktu(dane):
    p = zatwierdz("PUT", "products", 1, dane)
    assert p.dane == dane


@pytest.mark.parametrize("dane, fragment", [
    ({"translations": {"pl_PL": {"name": "Nowa"}}}, "Polska nazwa"),
    ({"stock": {"price": 10}}, "stock.price"),
    ({"stock": {"stock": 3}}, "stock.stock"),
    ({"stock": {"price_buying": -1}}, "≥ 0"),
    ({"code": "X"}, "'code'"),
    ({"ean": "1"}, "'ean'"),
    ({"producer_id": 2}, "'producer_id'"),
    ({"category_id": 2}, "'category_id'"),
    ({"categories": [2]}, "'categories'"),
    ({"translations": {"en_GB": {"active": "0"}}}, "active"),
    ({"translations": {"english": {"description": "x"}}}, "języka"),
    ({"translations": {"en_GB": {"description": "<p><b>x</p>"}}}, "HTML"),
    ({"attributes": {"napiecie": "12V"}}, "identyfikatorem"),
    ({}, "niepustego"),
])
def test_niedozwolone_pola_produktu(dane, fragment):
    with pytest.raises(NiedozwolonyZapis, match=re.escape(fragment)):
        zatwierdz("PUT", "products", 1, dane)


@pytest.mark.parametrize("metoda, zasob", [
    ("POST", "products"), ("DELETE", "products"), ("PUT", "orders"), ("PUT", "categories"),
    ("POST", "categories"), ("DELETE", "categories"), ("PUT", "attribute-groups"), ("PUT", "users"),
    ("PUT", "statuses"), ("POST", "bulk"), ("PUT", "product-stocks"),
])
def test_niedozwolone_operacje(metoda, zasob):
    with pytest.raises(NiedozwolonyZapis):
        zatwierdz(metoda, zasob, 1 if metoda != "POST" else None, {"x": 1})


def test_zdjecia_dozwolone_i_nie():
    zatwierdz("PUT", "product-images", 5, {"translations": {"en_GB": {"name": "alt"}}, "order": 2, "main": 1, "name": "n"})
    zatwierdz("POST", "product-images", None, {"product_id": 1, "content": "AAA", "translations": {"pl_PL": {"name": "a"}}})
    zatwierdz("DELETE", "product-images", 5, None)
    for zle in ({"product_id": 2}, {"hidden": 1}, {"translations": {"pl_PL": {"description": "x"}}}, {"main": 3}):
        with pytest.raises(NiedozwolonyZapis):
            zatwierdz("PUT", "product-images", 5, zle)
    with pytest.raises(NiedozwolonyZapis):
        zatwierdz("POST", "product-images", None, {"product_id": 1, "content": "A", "url": "http://x"})
    with pytest.raises(NiedozwolonyZapis):
        zatwierdz("DELETE", "product-images", 5, {"x": 1})


def test_klient_nie_zapisze_bez_przepustki(ctx):
    with pytest.raises(PermissionError):
        ctx.klient.wyslij(("PUT", "products/1", {"stock": {"price": 1}}))


def test_przepustka_po_zmianie_danych_odrzucona(ctx):
    p = zatwierdz("PUT", "products", 1, {"translations": {"en_GB": {"description": "x"}}})
    p.dane["stock"] = {"price": 1}  # próba dopisania pola po zatwierdzeniu
    with pytest.raises(PermissionError):
        ctx.klient.wyslij(p)


def test_przepustki_tworzy_tylko_modul_dozwolone():
    """Statyczna kontrola: Przepustka(...) powstaje tylko w dozwolone.py, a zapytania PUT/POST/DELETE
    idą tylko przez ShoperKlient.wyslij (oraz POST /auth i POST /bulk z samymi GET-ami w api.py)."""
    for plik in PAKIET.glob("*.py"):
        t = plik.read_text(encoding="utf-8")
        if plik.name not in ("dozwolone.py", "api.py"):
            assert "Przepustka(" not in t, plik.name
            assert "_zadanie(" not in t, plik.name
            assert "_http" not in t, plik.name
    api = (PAKIET / "api.py").read_text(encoding="utf-8")
    assert re.findall(r'_zadanie\("(PUT|DELETE)"', api) == []
    assert isinstance(zatwierdz("DELETE", "product-images", 1, None), Przepustka)
