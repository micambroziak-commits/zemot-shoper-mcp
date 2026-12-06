"""Test połączenia z API Shopera.

    python test_polaczenia.py
        – logowanie (POST /auth) i GET /languages; nic nie zapisuje.

    python test_polaczenia.py --sprawdz-pola ID_PRODUKTU
        – odczyt produktu i jego zdjęć; pokazuje, które pola z pola_api.py występują w odpowiedzi API.
          Nic nie zapisuje.

    python test_polaczenia.py --sprawdz-tlumaczenia ID_PRODUKTU --tak
        – sprawdza, czy PUT /products/{id} z JEDNYM językiem nie kasuje pozostałych.
          Wysyła do wybranego języka obcego TĘ SAMĄ wartość opisu skróconego, którą produkt już ma,
          a potem porównuje wszystkie tłumaczenia. Przed zapisem kopia całego stanu trafia do kopie\\.
          Jeśli coś się zmieni, skrypt od razu przywraca tłumaczenia z kopii.
          URUCHAMIAĆ NA PRODUKCIE TESTOWYM (np. ukrytym), nie na produkcie w sprzedaży.
"""

from __future__ import annotations

import argparse
import json
import sys

from zemot_shoper_mcp import kopie
from zemot_shoper_mcp import pola_api as P
from zemot_shoper_mcp.api import BladApi, ShoperKlient
from zemot_shoper_mcp.dozwolone import JEZYK_PL, zapisz
from zemot_shoper_mcp.konfiguracja import ukryj_sekrety, ustaw_log, zaladuj
from zemot_shoper_mcp.tresci import stan_tlumaczen


def podstawowy(k: ShoperKlient) -> None:
    jezyki, n = k.lista(P.Z_JEZYKI)
    print(f"OK – zalogowano, języki sklepu ({n}):")
    for j in jezyki:
        print(f"   {j.get('locale') or j.get('code')}  aktywny={j.get('active')}")


def sprawdz_pola(k: ShoperKlient, idp: int) -> None:
    p = k.get(P.Z_PRODUKTY, idp)
    print("Klucze produktu:", sorted(p))
    print("Klucze stock:", sorted(p.get(P.P_MAGAZYN) or {}))
    tl = p.get(P.P_TLUMACZENIA) or {}
    for j, t in tl.items():
        print(f"Tłumaczenie {j}:", sorted(t))
    print("attributes (surowo):", json.dumps(p.get(P.P_ATRYBUTY), ensure_ascii=False)[:500])
    oczekiwane = {"stock." + P.P_CENA_ZAKUPU: P.P_CENA_ZAKUPU in (p.get(P.P_MAGAZYN) or {}),
                  P.P_KOD: P.P_KOD in p, P.P_EAN: P.P_EAN in p}
    for pole in (P.T_SEO_TYTUL, P.T_SEO_OPIS, P.T_SEO_SLOWA, P.T_SEO_URL):
        oczekiwane[f"translations.*.{pole}"] = any(pole in t for t in tl.values())
    zdj, _ = k.lista(P.Z_ZDJECIA, filtry={P.Z_PRODUKT: idp})
    if zdj:
        print("Klucze zdjęcia:", sorted(zdj[0]))
        print("Tłumaczenia zdjęcia:", json.dumps(zdj[0].get(P.Z_TLUMACZENIA), ensure_ascii=False)[:300])
        for pole in (P.Z_GLOWNE, P.Z_KOLEJNOSC, P.Z_NAZWA, P.Z_NAZWA_UNIKALNA, P.Z_ROZSZERZENIE, P.Z_TLUMACZENIA):
            oczekiwane[f"product-images.{pole}"] = pole in zdj[0]
        url = P.WZOR_URL_ZDJECIA.format(sklep=k.konf.url.rstrip("/"), gfx_id=zdj[0].get(P.Z_ID),
                                        unic_name=zdj[0].get(P.Z_NAZWA_UNIKALNA), extension=zdj[0].get(P.Z_ROZSZERZENIE))
        try:
            b, typ = k.pobierz_plik(url)
            oczekiwane["adres pliku zdjęcia"] = len(b) > 0
            print(f"Plik zdjęcia: {url} → {len(b)} B, {typ}")
        except BladApi as e:
            oczekiwane["adres pliku zdjęcia"] = False
            print(f"Plik zdjęcia: {url} → {e}")
    print("\nPola z pola_api.py:")
    for pole, jest in oczekiwane.items():
        print(f"   {'OK   ' if jest else 'BRAK '} {pole}")


def sprawdz_tlumaczenia(k: ShoperKlient, idp: int) -> int:
    przed = k.get(P.Z_PRODUKTY, idp)
    tl_przed = stan_tlumaczen(przed)
    obce = [j for j in tl_przed if j != JEZYK_PL]
    if not obce or len(tl_przed) < 2:
        print("Produkt musi mieć co najmniej dwa tłumaczenia, w tym obce.")
        return 2
    jezyk = obce[0]
    wartosc = (przed[P.P_TLUMACZENIA][jezyk].get(P.T_OPIS_KROTKI) or "")
    id_zmiany = kopie.nowe_id_zmiany()
    plik = kopie.zapisz_kopie(k.konf, id_zmiany, "test_polaczenia --sprawdz-tlumaczenia",
                              [{"zasob": P.Z_PRODUKTY, "id_produktu": idp, "jezyk": jezyk,
                                "pole": P.T_OPIS_KROTKI, "wartosc": wartosc, "nowa": wartosc}],
                              {str(idp): {"translations": tl_przed}})
    print(f"Kopia stanu: {plik}")
    zapisz(k, "PUT", P.Z_PRODUKTY, idp, {P.P_TLUMACZENIA: {jezyk: {P.T_OPIS_KROTKI: wartosc}}})
    tl_po = stan_tlumaczen(k.get(P.Z_PRODUKTY, idp))
    rozn = [(j, p, v, (tl_po.get(j) or {}).get(p)) for j, pola in tl_przed.items() for p, v in pola.items()
            if (v or "") != ((tl_po.get(j) or {}).get(p) or "")]
    if not rozn:
        print(f"WYNIK: PUT z jednym językiem ({jezyk}) NIE zmienił innych tłumaczeń – częściowa aktualizacja działa.")
        return 0
    print("WYNIK: PUT z jednym językiem ZMIENIŁ inne pola:")
    for j, p, a, b in rozn:
        print(f"   {j}.{p}: {kopie.skrot(a)!r} → {kopie.skrot(b)!r}")
    print("Przywracam tłumaczenia z kopii (bez polskiej nazwy – tej łącznik nie zapisuje)…")
    dane = {j: {p: (v or "") for p, v in pola.items() if not (j == JEZYK_PL and p == P.T_NAZWA)}
            for j, pola in tl_przed.items()}
    zapisz(k, "PUT", P.Z_PRODUKTY, idp, {P.P_TLUMACZENIA: dane})
    print("Przywrócono. Zgłoś wynik – zapis tłumaczeń wymaga zmiany w kodzie (wysyłanie wszystkich języków).")
    return 1


def main() -> int:
    a = argparse.ArgumentParser(description="Test połączenia z API Shopera")
    a.add_argument("--sprawdz-pola", type=int, metavar="ID_PRODUKTU")
    a.add_argument("--sprawdz-tlumaczenia", type=int, metavar="ID_PRODUKTU")
    a.add_argument("--tak", action="store_true", help="potwierdzenie zapisu dla --sprawdz-tlumaczenia")
    arg = a.parse_args()
    try:
        konf = zaladuj()
        ustaw_log(konf.plik_logu)
        k = ShoperKlient(konf)
        print(f"Sklep: {konf.url}  (login: {konf.login})")
        podstawowy(k)
        if arg.sprawdz_pola:
            sprawdz_pola(k, arg.sprawdz_pola)
        if arg.sprawdz_tlumaczenia:
            if not arg.tak:
                print("Ten test zapisuje (tę samą wartość) – dodaj --tak, aby potwierdzić. Użyj produktu testowego.")
                return 2
            return sprawdz_tlumaczenia(k, arg.sprawdz_tlumaczenia)
        return 0
    except Exception as e:  # noqa: BLE001
        print("BŁĄD:", ukryj_sekrety(str(e)))
        return 1


if __name__ == "__main__":
    sys.exit(main())
