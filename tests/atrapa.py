"""Atrapa REST API Shopera (httpx.MockTransport) – bez prawdziwych danych i bez sieci."""

from __future__ import annotations

import base64
import copy
import json
import re
from urllib.parse import parse_qs, unquote, urlparse

import httpx

SKLEP = "https://zemot.test"
JPG = b"\xff\xd8\xff\xe0" + b"\x00\x10JFIF" + b"\x00" * 200 + b"\xff\xd9"
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 100


def _produkt(pid, kod, nazwa, opis_en="<p>Old EN</p>"):
    return {
        "product_id": pid, "code": kod, "ean": "590000000000" + str(pid)[-1], "producer_id": 1,
        "category_id": 10, "categories": [10],
        "stock": {"price": "100.00", "stock": "5", "price_buying": "40.00", "code": kod},
        "translations": {
            "pl_PL": {"name": nazwa, "description": "<p>Stary opis</p>", "short_description": "krótki",
                      "seo_title": "", "seo_description": "", "seo_keywords": "", "seo_url": "", "active": "1"},
            "en_GB": {"name": nazwa + " EN", "description": opis_en, "short_description": "short",
                      "seo_title": "T", "seo_description": "", "seo_keywords": "", "seo_url": "", "active": "1"},
            "de_DE": {"name": nazwa + " DE", "description": "<p>Alt DE</p>", "short_description": "kurz",
                      "seo_title": "", "seo_description": "", "seo_keywords": "", "seo_url": "", "active": "1"},
        },
        "attributes": {"3": {"31": "12V", "32": ""}},
    }


class AtrapaShopera:
    def __init__(self, tryb_tlumaczen: str = "scalanie"):
        # tryb_tlumaczen: "scalanie" – PUT z jednym językiem zostawia inne;
        #                 "zastepowanie" – PUT translations zastępuje cały słownik (kasuje inne języki)
        self.tryb_tlumaczen = tryb_tlumaczen
        self.login, self.haslo, self.token = "api_user", "tajne-haslo-123", "TOKEN-abc-999"
        self.zapytania: list[tuple[str, str, object]] = []
        self.wymus_429 = 0
        self.bledy_put: dict[int, int] = {}       # id produktu → kod błędu przy PUT
        self.ignoruj_put_pola: set[str] = set()   # pola, które „API” po cichu ignoruje
        self.blad_pobrania_pliku = False
        self.nastepny_gfx = 500
        self.produkty = {1: _produkt(1, "LZD-2247", "Lampa zespolona"), 2: _produkt(2, "WES-100", "Lampa obrysowa"),
                         **{i: _produkt(i, f"KOD-{i}", f"Produkt {i}") for i in range(100, 160)}}
        self.zdjecia = {
            101: {"gfx_id": 101, "product_id": 1, "main": "1", "order": "1", "name": "lzd2247",
                  "unic_name": "lzd2247_ab", "extension": "jpg", "hidden": "0",
                  "translations": {"pl_PL": {"name": "Lampa LZD 2247"}, "en_GB": {"name": ""}}},
            102: {"gfx_id": 102, "product_id": 1, "main": "0", "order": "2", "name": "rysunek",
                  "unic_name": "rysunek_cd", "extension": "png", "hidden": "0",
                  "translations": {"pl_PL": {"name": "rysunek"}, "en_GB": {"name": "Drawing"}}},
        }
        self.pliki = {f"{SKLEP}/userdata/public/gfx/101/lzd2247_ab.jpg": JPG,
                      f"{SKLEP}/userdata/public/gfx/102/rysunek_cd.png": PNG,
                      "https://horpol.example/rys/lzd.png": PNG,
                      "https://horpol.example/rys/zly.gif": b"GIF89a" + b"\x00" * 10}
        self.jezyki = [{"lang_id": 1, "locale": "pl_PL", "active": "1"}, {"lang_id": 2, "locale": "en_GB", "active": "1"},
                       {"lang_id": 3, "locale": "de_DE", "active": "1"}, {"lang_id": 4, "locale": "cs_CZ", "active": "0"}]
        self.waluty = [{"currency_id": 1, "name": "PLN", "rate": "1", "default": "1"},
                       {"currency_id": 2, "name": "EUR", "rate": "4.3", "default": "0"}]
        self.statusy = [{"status_id": 1, "type": 1, "active": "1", "translations": {"pl_PL": {"name": "nowe"}}},
                        {"status_id": 2, "type": 3, "active": "1", "translations": {"pl_PL": {"name": "wysłane"}}}]
        self.dostawy = [{"shipping_id": 1, "translations": {"pl_PL": {"name": "InPost Paczkomat"}}}]
        self.platnosci = [{"payment_id": 1, "translations": {"pl_PL": {"title": "Przelewy24"}}}]
        self.producenci = [{"producer_id": 1, "name": "Horpol"}]
        self.kategorie = [{"category_id": 10, "translations": {"pl_PL": {"name": "Lampy"}}}]
        self.grupy_atr = [{"attribute_group_id": 3, "name": "Parametry"}]
        self.atrybuty = [{"attribute_id": 31, "attribute_group_id": 3, "name": "Napięcie", "type": 2,
                          "options": [{"value": "12V"}, {"value": "24V"}]},
                         {"attribute_id": 32, "attribute_group_id": 3, "name": "Homologacja", "type": 0, "options": []}]
        adr = lambda f, l, c="", k="PL": {"firstname": f, "lastname": l, "company": c, "country_code": k}
        self.zamowienia = [
            {"order_id": 5820, "date": "2026-11-02 10:00:00", "status_id": 2, "sum": "135.60", "currency_id": 1,
             "shipping_id": 1, "payment_id": 1, "shipping_cost": "12.99", "origin": 0,
             "billingAddress": adr("Jan", "Kowalski")},
            {"order_id": 5821, "date": "2026-11-03 11:00:00", "status_id": 1, "sum": "316.00", "currency_id": 2,
             "shipping_id": 1, "payment_id": 1, "shipping_cost": "0", "origin": 3,
             "billingAddress": adr("", "", "Auto-Serwis s.c.", "CZ")},
            {"order_id": 5822, "date": "2026-11-05 09:00:00", "status_id": 2, "sum": "50.00", "currency_id": 1,
             "shipping_id": 1, "payment_id": 1, "shipping_cost": "0", "origin": 0,
             "billingAddress": adr("Anna", "Nowak")},
        ]
        poz = lambda oid, pid, kod, ilosc, cena: {"order_id": oid, "product_id": pid, "code": kod, "name": kod,
                                                    "quantity": ilosc, "price": cena, "option": ""}
        self.pozycje = [poz(5820, 1, "LZD-2247", 1, "42.70"), poz(5820, 2, "WES-100", 2, "46.45"),
                        poz(5821, 1, "LZD-2247", 2, "158.00"), poz(5821, 2, "WES-100", 1, "0"),
                        poz(5822, 1, "LZD-2247", 1, "50.00")]

    # ---------------------------------------------------------------- transport
    def transport(self) -> httpx.MockTransport:
        return httpx.MockTransport(self.obsluz)

    def obsluz(self, req: httpx.Request) -> httpx.Response:
        url = str(req.url).split("?")[0]
        if not url.startswith(f"{SKLEP}/webapi/rest/"):
            dane = self.pliki.get(unquote(url))
            if dane is None or self.blad_pobrania_pliku:
                return httpx.Response(404)
            return httpx.Response(200, content=dane)
        sciezka = url[len(f"{SKLEP}/webapi/rest/"):]
        cialo = json.loads(req.content) if req.content else None
        self.zapytania.append((req.method, sciezka, cialo))
        if sciezka == "auth":
            oczek = "Basic " + base64.b64encode(f"{self.login}:{self.haslo}".encode()).decode()
            if req.headers.get("Authorization") != oczek:
                return httpx.Response(401, json={"error": "unauthorized_client"})
            return httpx.Response(200, json={"access_token": self.token, "expires_in": 2592000, "token_type": "bearer"})
        if req.headers.get("Authorization") != f"Bearer {self.token}":
            return httpx.Response(401, json={"error": "invalid_token"})
        if self.wymus_429 > 0:
            self.wymus_429 -= 1
            return httpx.Response(429, headers={"Retry-After": "1"}, json={"error": "limit"})
        params = {k: v[0] for k, v in parse_qs(urlparse(str(req.url)).query).items()}
        if sciezka == "bulk":
            items = []
            for z in cialo:
                odp = self._wykonaj(z["method"], z["path"].replace("/webapi/rest/", ""), z.get("body"), z.get("params") or {})
                items.append({"id": z["id"], "code": odp[0], "body": odp[1]})
            return httpx.Response(207 if any(i["code"] >= 400 for i in items) else 200,
                                  json={"errors": any(i["code"] >= 400 for i in items), "items": items})
        kod, body = self._wykonaj(req.method, sciezka, cialo, params)
        return httpx.Response(kod, json=body)

    # ---------------------------------------------------------------- logika zasobów
    def _kolekcja(self, zasob):
        return {"products": list(self.produkty.values()), "product-images": list(self.zdjecia.values()),
                "languages": self.jezyki, "currencies": self.waluty, "statuses": self.statusy,
                "shippings": self.dostawy, "payments": self.platnosci, "producers": self.producenci,
                "categories": self.kategorie, "attribute-groups": self.grupy_atr, "attributes": self.atrybuty,
                "orders": self.zamowienia, "order-products": self.pozycje}.get(zasob)

    @staticmethod
    def _pobierz(obj, pole):
        for k in pole.split("."):
            obj = obj.get(k) if isinstance(obj, dict) else None
        return obj

    def _pasuje(self, el, filtry):
        for pole, war in filtry.items():
            v = self._pobierz(el, pole)
            if isinstance(war, dict):
                for op, x in war.items():
                    if op == "IN" and str(v) not in map(str, x):
                        return False
                    if op == "LIKE" and not re.fullmatch(re.escape(x).replace("%", ".*"), str(v or ""), re.I):
                        return False
                    if op == ">=" and not str(v) >= str(x):
                        return False
                    if op == "<=" and not str(v) <= str(x):
                        return False
            elif str(v) != str(war):
                return False
        return True

    def _wykonaj(self, metoda, sciezka, cialo, params):
        czesci = sciezka.strip("/").split("/")
        zasob = czesci[0]
        ident = int(czesci[1]) if len(czesci) > 1 else None
        if metoda == "GET":
            if ident is None:
                el = [e for e in self._kolekcja(zasob) or []
                      if self._pasuje(e, json.loads(params["filters"]) if "filters" in params else {})]
                limit, strona = int(params.get("limit", 10)), int(params.get("page", 1))
                stron = max(1, -(-len(el) // limit))
                return 200, {"count": str(len(el)), "pages": stron, "page": strona,
                             "list": copy.deepcopy(el[(strona - 1) * limit: strona * limit])}
            src = {"products": self.produkty, "product-images": self.zdjecia}.get(zasob)
            if src is None:
                src = {e.get("order_id"): e for e in self.zamowienia} if zasob == "orders" else {}
            if ident not in src:
                return 404, {"error": "not found"}
            return 200, copy.deepcopy(src[ident])
        if metoda == "PUT" and zasob == "products":
            if ident in self.bledy_put:
                return self.bledy_put[ident], {"error": "błąd atrapy"}
            p = self.produkty.get(ident)
            if p is None:
                return 404, {"error": "not found"}
            for k, v in cialo.items():
                if k == "translations":
                    if self.tryb_tlumaczen == "zastepowanie":
                        p["translations"] = copy.deepcopy(v)
                    else:
                        for j, pola in v.items():
                            p["translations"].setdefault(j, {}).update(
                                {a: b for a, b in pola.items() if a not in self.ignoruj_put_pola})
                elif k == "attributes":
                    for a, w in v.items():
                        for g in p["attributes"].values():
                            if a in g:
                                g[a] = w
                                break
                        else:
                            p["attributes"].setdefault("3", {})[a] = w
                elif k == "stock":
                    p["stock"].update({a: (f"{b:.2f}" if isinstance(b, float) else b) for a, b in v.items()})
                else:
                    p[k] = v
            return 200, True
        if zasob == "product-images":
            if metoda == "POST":
                g = self.nastepny_gfx
                self.nastepny_gfx += 1
                bajty = base64.b64decode(cialo["content"])
                ext = "png" if bajty.startswith(b"\x89PNG") else "jpg"
                z = {"gfx_id": g, "product_id": cialo["product_id"], "main": str(cialo.get("main", 0)),
                     "order": str(cialo.get("order", len([x for x in self.zdjecia.values()
                                                          if x["product_id"] == cialo["product_id"]]) + 1)),
                     "name": cialo.get("name", ""), "unic_name": f"{cialo.get('name', 'x')}_{g}", "extension": ext,
                     "hidden": "0", "translations": copy.deepcopy(cialo.get("translations") or {})}
                self.zdjecia[g] = z
                self.pliki[f"{SKLEP}/userdata/public/gfx/{g}/{z['unic_name']}.{ext}"] = bajty
                return 200, g
            if ident not in self.zdjecia:
                return 404, {"error": "not found"}
            if metoda == "PUT":
                z = self.zdjecia[ident]
                for k, v in cialo.items():
                    if k == "translations":
                        for j, pola in v.items():
                            z["translations"].setdefault(j, {}).update(pola)
                    else:
                        z[k] = str(v) if k in ("order", "main") else v
                return 200, True
            if metoda == "DELETE":
                del self.zdjecia[ident]
                return 200, True
        return 405, {"error": f"atrapa nie obsługuje {metoda} {sciezka}"}

    def zapisy(self):
        return [z for z in self.zapytania if z[0] in ("PUT", "POST", "DELETE") and z[1] not in ("auth", "bulk")] + \
               [("BULK-" + i["method"], i["path"], i.get("body")) for m, s, c in self.zapytania if s == "bulk"
                for i in c if i["method"] != "GET"]
