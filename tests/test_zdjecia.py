"""Zdjęcia: alt w wielu językach, kopia pliku przed usunięciem, dodawanie, kolejność, cofanie."""
import hashlib
from pathlib import Path

import pytest

from atrapa import JPG, PNG
from zemot_shoper_mcp import cofanie, zdjecia


def test_alt_w_wielu_jezykach_podglad_i_zapis(ctx, atrapa):
    zm = [{"gfx_id": 101, "jezyk": "en_GB", "alt": "Combination lamp LZD 2247"},
          {"gfx_id": 101, "jezyk": "de_DE", "alt": "Kombileuchte LZD 2247"},
          {"gfx_id": 102, "jezyk": "pl_PL", "alt": "Rysunek techniczny LZD 2247", "nazwa": "rysunek-lzd"}]
    p = zdjecia.zmien_alt(ctx, zm, False)
    assert p["liczba_zmian"] == 4 and atrapa.zapisy() == []
    w = zdjecia.zmien_alt(ctx, zm, True)
    assert {u["gfx_id"] for u in w["udane"]} == {101, 102}
    tl = atrapa.zdjecia[101]["translations"]
    assert tl["en_GB"]["name"] == "Combination lamp LZD 2247" and tl["de_DE"]["name"] == "Kombileuchte LZD 2247"
    assert tl["pl_PL"]["name"] == "Lampa LZD 2247"  # nie ruszany
    puty = [(s, c) for m, s, c in atrapa.zapytania if m == "PUT"]
    assert ("product-images/101", {"translations": {"en_GB": {"name": "Combination lamp LZD 2247"},
                                                    "de_DE": {"name": "Kombileuchte LZD 2247"}}}) in puty
    c = cofanie.cofnij(ctx, w["id_zmiany"], None, None, True)
    assert atrapa.zdjecia[101]["translations"]["en_GB"]["name"] == ""
    assert atrapa.zdjecia[102]["name"] == "rysunek" and len(c["zdjecia"]["udane"]) == 2


def test_usuniecie_najpierw_kopia_pliku(ctx, atrapa, konf):
    p = zdjecia.usun(ctx, 102, False)
    assert p["tryb"].startswith("PODGLĄD") and 102 in atrapa.zdjecia
    w = zdjecia.usun(ctx, 102, True)
    assert w["status"] == "usunięto i potwierdzono" and 102 not in atrapa.zdjecia
    plik = Path(w["kopia_pliku"])
    assert plik.read_bytes() == PNG
    assert plik.parent == konf.folder_kopii / plik.parent.parent.parent.name / "zdjecia" / "1"
    meta = plik.with_suffix(".json").read_text(encoding="utf-8")
    assert '"order": "2"' in meta and "Drawing" in meta and hashlib.sha256(PNG).hexdigest() in meta
    # kolejność: pobranie pliku (GET poza API), potem DELETE
    metody = [m for m, s, _ in atrapa.zapytania]
    assert metody.count("DELETE") == 1


def test_bez_kopii_nie_usuwa(ctx, atrapa):
    atrapa.blad_pobrania_pliku = True
    w = zdjecia.usun(ctx, 101, True)
    assert w["status"].startswith("NIE USUNIĘTO") and 101 in atrapa.zdjecia
    assert not any(m == "DELETE" for m, s, _ in atrapa.zapytania)


def test_cofniecie_usuniecia_wgrywa_plik_z_altem_i_pozycja(ctx, atrapa):
    w = zdjecia.usun(ctx, 102, True)
    c = cofanie.cofnij(ctx, w["id_zmiany"], None, None, True)
    nowe = c["przywrocenie_zdjecia"]
    assert nowe["status"] == "zapisano i potwierdzono"
    z = atrapa.zdjecia[nowe["gfx_id"]]
    assert z["translations"]["en_GB"]["name"] == "Drawing" and z["order"] == "2" and z["product_id"] == 1
    assert atrapa.pliki[f"https://zemot.test/userdata/public/gfx/{z['gfx_id']}/{z['unic_name']}.png"] == PNG


def test_dodaj_z_pliku_bez_zmian_i_z_url(ctx, atrapa, tmp_path):
    plik = tmp_path / "Rysunek LZD.jpg"
    plik.write_bytes(JPG)
    p = zdjecia.dodaj(ctx, 1, str(plik), None, {"pl_PL": "Rysunek", "en_GB": "Drawing"}, 3, False, False)
    assert p["nowe_zdjecie"]["format"] == "jpg" and atrapa.zapisy() == []
    w = zdjecia.dodaj(ctx, 1, str(plik), None, {"pl_PL": "Rysunek", "en_GB": "Drawing"}, 3, False, True)
    assert w["status"] == "zapisano i potwierdzono"
    post = [c for m, s, c in atrapa.zapytania if m == "POST" and s == "product-images"][0]
    import base64
    assert base64.b64decode(post["content"]) == JPG and post["name"] == "Rysunek LZD"
    w2 = zdjecia.dodaj(ctx, 1, None, "https://horpol.example/rys/lzd.png", {"pl_PL": "Rysunek"}, None, False, True)
    assert w2["status"] == "zapisano i potwierdzono"
    # cofnięcie dodania = usunięcie (z kopią)
    c = cofanie.cofnij(ctx, w["id_zmiany"], None, None, True)
    assert c["usuniecie_dodanego"]["status"] == "usunięto i potwierdzono" and w["gfx_id"] not in atrapa.zdjecia


def test_dodaj_odrzuca_zly_format_i_rozmiar(ctx, tmp_path, monkeypatch):
    with pytest.raises(ValueError, match="format"):
        zdjecia.dodaj(ctx, 1, None, "https://horpol.example/rys/zly.gif", None, None, False, False)
    duzy = tmp_path / "d.jpg"
    duzy.write_bytes(JPG)
    monkeypatch.setattr(zdjecia.P, "ZDJECIE_MAKS_BAJTOW", 10)
    with pytest.raises(ValueError, match="limit"):
        zdjecia.dodaj(ctx, 1, str(duzy), None, None, None, False, False)


def test_kolejnosc_i_glowne(ctx, atrapa):
    w = zdjecia.ustaw_kolejnosc(ctx, 1, [102, 101], 102, True)
    assert w["kolejnosc_docelowa"] == [102, 101] and w["nieudane"] == []
    assert atrapa.zdjecia[102]["order"] == "1" and atrapa.zdjecia[102]["main"] == "1"
    assert atrapa.zdjecia[101]["order"] == "2" and atrapa.zdjecia[101]["main"] == "0"
    with pytest.raises(ValueError):
        zdjecia.ustaw_kolejnosc(ctx, 2, [101], None, False)


def test_braki_alt(ctx):
    w = zdjecia.braki_alt(ctx, None, None, None)
    para = {(x["gfx_id"], x["jezyk"], x["problem"]) for x in w}
    assert (101, "en_GB", "brak alt") in para
    assert (102, "pl_PL", "alt = nazwa pliku") in para
    assert (101, "pl_PL", "brak alt") not in para
    assert all(x["jezyk"] != "cs_CZ" for x in w)  # język nieaktywny pominięty
    assert {x["gfx_id"] for x in zdjecia.braki_alt(ctx, "en_GB", 10, None)} == {101}
