"""Nazwy zasobów i pól REST API Shopera – w JEDNYM miejscu.

Dokumentacja (https://developers.shoper.pl) jest za zabezpieczeniem Cloudflare i nie dała się
odczytać automatycznie w sesji, w której powstał ten kod. Nazwy poniżej pochodzą ze znajomości
API Shopera (dawna dokumentacja dreamcommerce / shop-appstore-lib). Każda stała ma znacznik:
  POTWIERDZONE  – pewne (np. sprawdzone w wielu publicznych klientach API),
  DO_SPRAWDZENIA – trzeba potwierdzić w dokumentacji lub skryptem test_polaczenia.py.
Lista DO_SPRAWDZENIA jest też w README (sekcja „Pola API do potwierdzenia”).
Jeśli dokumentacja mówi inaczej – poprawić TUTAJ, reszta kodu korzysta tylko z tych stałych.
"""

from __future__ import annotations

# --- ogólne -----------------------------------------------------------------
SCIEZKA_AUTH = "auth"                    # POTWIERDZONE: POST /webapi/rest/auth (Basic Auth)
POLE_TOKEN = "access_token"              # POTWIERDZONE
POLE_TOKEN_WAZNOSC = "expires_in"        # POTWIERDZONE (sekundy)
SCIEZKA_BULK = "bulk"                    # POTWIERDZONE: POST /webapi/rest/bulk
BULK_MAKS = 25                           # DO_SPRAWDZENIA: maks. liczba zapytań w jednym /bulk
LISTA_LIMIT_MAKS = 50                    # POTWIERDZONE: maks. limit na stronę
# odpowiedź listy: {"count": "..", "pages": .., "page": .., "list": [...]}  POTWIERDZONE
NAGLOWEK_WYWOLANIA = "X-Shop-Api-Calls"  # DO_SPRAWDZENIA: zużycie „wiadra” (leaky bucket)
NAGLOWEK_LIMIT = "X-Shop-Api-Limit"      # DO_SPRAWDZENIA: pojemność „wiadra”

# --- zasoby -----------------------------------------------------------------
Z_PRODUKTY = "products"
Z_ZDJECIA = "product-images"             # POTWIERDZONE (nazwa zasobu)
Z_ATRYBUTY = "attributes"
Z_GRUPY_ATRYBUTOW = "attribute-groups"
Z_KATEGORIE = "categories"
Z_PRODUCENCI = "producers"
Z_JEZYKI = "languages"
Z_WALUTY = "currencies"
Z_STATUSY = "statuses"
Z_ZAMOWIENIA = "orders"
Z_POZYCJE_ZAMOWIEN = "order-products"
Z_PLATNOSCI = "payments"
Z_DOSTAWY = "shippings"

# --- produkt ----------------------------------------------------------------
P_ID = "product_id"
P_KOD = "code"                           # DO_SPRAWDZENIA: kod na poziomie produktu (w liście także stock.code)
P_EAN = "ean"                            # DO_SPRAWDZENIA: ean na poziomie produktu czy w stock
P_PRODUCENT = "producer_id"
P_KATEGORIA = "category_id"
P_KATEGORIE = "categories"
P_TLUMACZENIA = "translations"
P_ATRYBUTY = "attributes"                # DO_SPRAWDZENIA: GET {grupa: {atrybut: wartość}}, PUT {atrybut: wartość}
P_MAGAZYN = "stock"
P_CENA_ZAKUPU = "price_buying"           # DO_SPRAWDZENIA: cena zakupu w stock.price_buying
P_ZDJECIE_GLOWNE = "main_image"          # DO_SPRAWDZENIA

# pola tłumaczenia produktu (translations.<jezyk>.<pole>)
T_NAZWA = "name"
T_OPIS = "description"
T_OPIS_KROTKI = "short_description"
T_SEO_TYTUL = "seo_title"                # DO_SPRAWDZENIA
T_SEO_OPIS = "seo_description"           # DO_SPRAWDZENIA
T_SEO_SLOWA = "seo_keywords"             # DO_SPRAWDZENIA
T_SEO_URL = "seo_url"                    # DO_SPRAWDZENIA (w odczycie bywa też "permalink" – tylko odczyt)
T_PERMALINK = "permalink"                # DO_SPRAWDZENIA (tylko odczyt)
T_AKTYWNY = "active"

POLA_SEO = (T_SEO_TYTUL, T_SEO_OPIS, T_SEO_SLOWA, T_SEO_URL)
POLA_HTML = (T_OPIS, T_OPIS_KROTKI)

# --- zdjęcia produktu (product-images) ----------------------------------------
Z_ID = "gfx_id"                          # POTWIERDZONE
Z_PRODUKT = "product_id"
Z_GLOWNE = "main"                        # DO_SPRAWDZENIA: 1/0 – zdjęcie główne
Z_KOLEJNOSC = "order"                    # DO_SPRAWDZENIA
Z_NAZWA = "name"                         # DO_SPRAWDZENIA: nazwa zdjęcia (pole ogólne)
Z_NAZWA_UNIKALNA = "unic_name"           # DO_SPRAWDZENIA: nazwa pliku na serwerze (tylko odczyt)
Z_ROZSZERZENIE = "extension"             # DO_SPRAWDZENIA (tylko odczyt)
Z_UKRYTE = "hidden"                      # tylko odczyt
Z_TLUMACZENIA = "translations"           # DO_SPRAWDZENIA: translations.<jezyk>.name = tekst alternatywny (alt)
Z_ALT = "name"                           # DO_SPRAWDZENIA: pole alt w tłumaczeniu zdjęcia
Z_URL = "url"                            # DO_SPRAWDZENIA: dodanie zdjęcia z adresu URL
Z_ZAWARTOSC = "content"                  # DO_SPRAWDZENIA: dodanie zdjęcia jako base64
# adres pliku w pełnej rozdzielczości – DO_SPRAWDZENIA
WZOR_URL_ZDJECIA = "{sklep}/userdata/public/gfx/{gfx_id}/{unic_name}.{extension}"
ZDJECIE_FORMATY = {"jpg": "image/jpeg", "jpeg": "image/jpeg", "png": "image/png", "webp": "image/webp"}
ZDJECIE_MAKS_BAJTOW = 10 * 1024 * 1024   # DO_SPRAWDZENIA: limit rozmiaru pliku w API

# --- zamówienia ---------------------------------------------------------------
O_ID = "order_id"
O_DATA = "date"                          # "RRRR-MM-DD GG:MM:SS"
O_STATUS = "status_id"
O_SUMA = "sum"
O_WALUTA = "currency_id"
O_KURS = "currency_rate"
O_ZRODLO = "origin"                      # DO_SPRAWDZENIA: źródło zamówienia (sklep/allegro/…)
O_PLATNOSC = "payment_id"
O_DOSTAWA = "shipping_id"
O_KOSZT_DOSTAWY = "shipping_cost"
O_ADRES_FAKTURY = "billingAddress"
O_ADRES_DOSTAWY = "deliveryAddress"
OP_ZAMOWIENIE = "order_id"
OP_PRODUKT = "product_id"
OP_STOCK = "stock_id"
OP_NAZWA = "name"
OP_KOD = "code"
OP_ILOSC = "quantity"
OP_CENA = "price"
OP_WARIANT = "option"                    # DO_SPRAWDZENIA: opis wariantu w pozycji zamówienia


DO_SPRAWDZENIA = [
    "BULK_MAKS = 25 (maks. zapytań w /bulk)",
    "nagłówki X-Shop-Api-Calls / X-Shop-Api-Limit",
    "products: code, ean – na poziomie produktu czy stock",
    "products.translations.<jezyk>: seo_title, seo_description, seo_keywords, seo_url",
    "PUT products: czy translations z jednym językiem nie kasuje innych (test: test_polaczenia.py --sprawdz-tlumaczenia)",
    "products.attributes: kształt odczytu i zapisu",
    "products.stock.price_buying (cena zakupu)",
    "product-images: main, order, name, translations.<jezyk>.name jako alt, url/content przy dodawaniu",
    "adres pliku zdjęcia: /userdata/public/gfx/{gfx_id}/{unic_name}.{extension}",
    "limit rozmiaru i formaty zdjęć w API",
    "orders.origin (źródło), order-products.option (wariant)",
    "filtr LIKE z % w wyszukiwaniu po nazwie",
]
