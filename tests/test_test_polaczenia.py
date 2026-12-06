"""Skrypt test_polaczenia.py na atrapie: oba możliwe zachowania API przy PUT z jednym językiem."""
from atrapa import AtrapaShopera
from zemot_shoper_mcp.api import ShoperKlient
from zemot_shoper_mcp.konfiguracja import Konfiguracja

import test_polaczenia as tp


def _klient(tmp_path, tryb):
    a = AtrapaShopera(tryb_tlumaczen=tryb)
    konf = Konfiguracja(url="https://zemot.test", login=a.login, haslo=a.haslo, folder=tmp_path, tempo=1000)
    return a, ShoperKlient(konf, transport=a.transport(), czekaj=lambda s: None)


def test_scalanie(tmp_path, capsys):
    a, k = _klient(tmp_path, "scalanie")
    assert tp.sprawdz_tlumaczenia(k, 1) == 0
    assert "częściowa aktualizacja działa" in capsys.readouterr().out


def test_zastepowanie_wykryte_i_przywrocone(tmp_path, capsys):
    a, k = _klient(tmp_path, "zastepowanie")
    assert tp.sprawdz_tlumaczenia(k, 1) == 1
    out = capsys.readouterr().out
    assert "ZMIENIŁ" in out and "Przywrócono" in out
    assert a.produkty[1]["translations"]["de_DE"]["description"] == "<p>Alt DE</p>"


def test_sprawdz_pola(tmp_path, capsys):
    a, k = _klient(tmp_path, "scalanie")
    tp.sprawdz_pola(k, 1)
    out = capsys.readouterr().out
    assert "OK    stock.price_buying" in out and "OK    adres pliku zdjęcia" in out
