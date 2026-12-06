# zemot-shoper – łącznik MCP Claude ↔ Shoper (zemot.com.pl)

Serwer MCP, który pozwala Claude:
- **czytać** dane sklepu zemot.com.pl przez REST API Shopera: zamówienia, pozycje, produkty, atrybuty, kategorie, języki, waluty i statusy,
- **poprawiać treści produktów**: opisy, SEO, tłumaczenia, atrybuty, cenę zakupu, zdjęcia i ich alt. Każdy zapis ma podgląd, kopię, weryfikację, dziennik i możliwość cofnięcia.

Działa jak zemot-mag: lokalnie na Windows 11 (SERWERZEMOT i laptop), w Pythonie, transport stdio, podpięty w Claude Desktop.

## Czego łącznik NIE zapisuje

WAPRO Mag jest źródłem prawdy, a Multi Integrator synchronizuje Mag→Shoper. Łącznik **nigdy** nie zmienia:
- cen sprzedaży (także promocyjnych i w walutach) ani stanów,
- polskiej nazwy, kodu, EAN, producenta ani przypisania do kategorii,
- drzewa kategorii,
- zamówień, statusów, klientów, płatności ani dostaw,
- ustawień sklepu.

Nie zakłada ani nie usuwa produktów. Pilnuje tego jedna funkcja z jawną listą dozwolonych pól
(`zemot_shoper_mcp/dozwolone.py`). Wszystko spoza listy jest odrzucane, a testy to sprawdzają
(`tests/test_dozwolone.py`).

| Operacja API | Dozwolone pola |
|---|---|
| `PUT products/{id}` | `translations.<język>.description`, `short_description`, `seo_title`, `seo_description`, `seo_keywords`, `seo_url`; `translations.<język obcy>.name` (bez `pl_PL`); `attributes.<id_atrybutu>`; `stock.price_buying` |
| `POST product-images` | `product_id`, `content` (plik base64) lub `url`, `name`, `translations.<język>.name` (alt), `order`, `main` |
| `PUT product-images/{id}` | `translations.<język>.name` (alt), `name`, `order`, `main` |
| `DELETE product-images/{id}` | tylko przez `usun_zdjecie`, po udanej kopii pliku |

Klient API ma dodatkowy bezpiecznik. Zapytanie zapisu wyśle tylko z „przepustką” wydaną przez
`dozwolone.zatwierdz()`. Jeśli dane zmienią się po zatwierdzeniu, zapis zostaje odrzucony.

## Instalacja na Windows (SERWERZEMOT lub laptop)

Wymagany Python 3.11 lub nowszy (zalecany 3.12, jak w zemot-mag), z zaznaczoną opcją „Add python.exe to PATH”.

PowerShell:

```powershell
cd C:\
git clone https://github.com/micambroziak-commits/zemot-shoper-mcp.git
cd C:\zemot-shoper-mcp
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -e ".[test]"
```

### Plik .env

```powershell
copy .env.example .env
notepad .env
```

Uzupełnij `SHOPER_URL=https://zemot.com.pl`, `SHOPER_LOGIN` i `SHOPER_PASSWORD` (użytkownik API, patrz niżej).
Plik `C:\zemot-shoper-mcp\.env` jest w `.gitignore` i nie trafia do repozytorium. Łącznik szuka go kolejno w:
zmiennej `ZEMOT_SHOPER_ENV`, `C:\zemot-shoper-mcp\.env`, bieżącym folderze i folderze projektu.
Kopie, dziennik, logi i eksporty CSV powstają w folderze pliku `.env` (albo w `ZEMOT_SHOPER_DIR`):

```
C:\zemot-shoper-mcp\kopie\RRRR-MM-DD\<id_zmiany>.json        stary stan zmienianych pól
C:\zemot-shoper-mcp\kopie\RRRR-MM-DD\zdjecia\<id_produktu>\  oryginalne pliki zdjęć + dane (alt, nazwa, kolejność, główne)
C:\zemot-shoper-mcp\dziennik_zmian.csv                         dziennik każdej zmiany
C:\zemot-shoper-mcp\logi\zemot_shoper_mcp.log                  log działania (bez hasła i tokenu)
C:\zemot-shoper-mcp\eksport\*.csv                              eksporty list
```

### Test połączenia

```powershell
.\.venv\Scripts\python.exe test_polaczenia.py
```

Skrypt loguje się (`POST /auth`) i pobiera `GET /languages`. Niczego nie zapisuje.

```powershell
.\.venv\Scripts\python.exe test_polaczenia.py --sprawdz-pola 123
```

Ta wersja odczytuje produkt 123 i jego zdjęcia i pokazuje, które pola z `pola_api.py` występują w odpowiedzi API.
Też niczego nie zapisuje. **Uruchom go przed pierwszym zapisem**: potwierdza pola, których nie dało się sprawdzić w dokumentacji (lista niżej).

```powershell
.\.venv\Scripts\python.exe test_polaczenia.py --sprawdz-tlumaczenia 123 --tak
```

Ta wersja sprawdza częściową aktualizację tłumaczeń (opis w sekcji niżej). **Uruchamiaj ją na produkcie testowym**, np. ukrytym.

### Wpis do Claude Desktop

Plik `%APPDATA%\Claude\claude_desktop_config.json`. Dopisz w `mcpServers` obok zemot-mag:

```json
{
  "mcpServers": {
    "zemot-shoper": {
      "command": "C:\\zemot-shoper-mcp\\.venv\\Scripts\\python.exe",
      "args": ["-m", "zemot_shoper_mcp"],
      "env": { "ZEMOT_SHOPER_ENV": "C:\\zemot-shoper-mcp\\.env" }
    }
  }
}
```

Potem zamknij Claude Desktop całkowicie (także ikonę w zasobniku) i uruchom go ponownie.

### Testy

```powershell
.\.venv\Scripts\python.exe -m pytest
```

Testy działają na atrapie API (`tests/atrapa.py`) bez sieci i bez prawdziwych danych.

## Narzędzia

**Odczyt:** `zamowienia`, `zamowienie`, `pozycje_zamowien`, `kupowane_razem`, `produkty`, `produkt`,
`braki_w_produktach`, `atrybuty`, `kategorie`, `jezyki_i_waluty`, `statusy_zamowien`, `braki_alt`, `dziennik_zmian`.
Duże listy są przycinane (`limit`, domyślnie 50). Wynik podaje łączną liczbę, a `eksport_csv=true` zapisuje całość do `eksport\`.

**Zapis** (domyślnie podgląd, `zapisz=false`):

| Narzędzie | Co robi |
|---|---|
| `zmien_tresc_produktu` | id, język, pola: `opis`, `opis_krotki`, `seo_tytul`, `seo_opis`, `seo_slowa_kluczowe`, `seo_url`, `nazwa` (tylko języki obce) |
| `zmien_tresci_zbiorczo` | lista zmian jak wyżej, najwyżej 50 produktów; wynik: udane i nieudane |
| `ustaw_atrybuty` | id produktu, lista `{id_atrybutu, wartosc}` |
| `ustaw_cene_zakupu` | lista `{id_produktu lub kod, cena}` – wartości z WAPRO Mag |
| `dodaj_zdjecie` | plik lokalny lub URL, alt w wielu językach, pozycja, zdjęcie główne |
| `zmien_alt_zdjec` | lista `{gfx_id, jezyk, alt, nazwa}`, zbiorczo do 50 produktów |
| `ustaw_kolejnosc_zdjec` | kolejność galerii i zdjęcie główne |
| `usun_zdjecie` | usuwa dopiero po kopii pliku |
| `cofnij_zmiane` | przywraca z kopii po `id_zmiany` albo po id produktu i dacie; także zdjęcia |

## Zabezpieczenia zapisu

1. **Podgląd domyślnie.** Bez `zapisz=true` narzędzie zwraca tylko różnice: pole, starą i nową wartość.
   Pola bez zmian są pomijane i nic nie jest wysyłane.
2. **Lista dozwolonych pól** jest sprawdzana przed odczytem i przed zapisem. W partii odrzucone pozycje są wypisane, a reszta idzie dalej.
3. **Kopia przed zmianą.** Stary stan każdego zmienianego pola (id produktu, język, pole, wartość, znacznik czasu)
   trafia do `kopie\RRRR-MM-DD\<id_zmiany>.json`, zanim cokolwiek zostanie wysłane. W kopii jest też migawka
   wszystkich tłumaczeń produktu.
4. **Kopia zdjęć.** Przed usunięciem łącznik pobiera oryginalny plik w pełnej rozdzielczości (sprawdza sygnaturę JPG/PNG/WEBP i SHA-256)
   razem z altem, nazwą, kolejnością i informacją, czy zdjęcie jest główne. Bez udanej kopii nie usuwa.
5. **Weryfikacja po zapisie.** Po każdym zapisie wykonuje ponowny GET i porównanie. Wynik to „zapisano i potwierdzono” albo różnica.
   Łącznik sprawdza też, czy **nie zmieniły się inne pola**, np. inne języki. Wtedy zgłasza `zmiany_uboczne` i podpowiada
   `cofnij_zmiane(..., przywroc_migawke=true)`.
6. **Limit partii:** najwyżej 50 produktów na wywołanie. Odczyt przed zmianą i tak idzie w paczkach przez `/bulk`.
7. **Dziennik** `dziennik_zmian.csv` (średnik, UTF-8): data, id zmiany, narzędzie, id produktu, kod, obiekt, język, pole,
   skrót starej i nowej wartości, wynik.
8. **HTML** jest zapisywany dokładnie tak, jak został przekazany. Łącznik sprawdza tylko domknięcie znaczników, a przy błędzie odrzuca zapis.
9. **Zdjęcia** są wysyłane bez zmian: bez kompresji, kadrowania i zmiany nazwy. Nazwa zdjęcia w Shoperze to nazwa pliku bez rozszerzenia.
   Zdjęcie z URL jest najpierw pobierane i sprawdzane (format, rozmiar), potem wysyłane bajt w bajt.
   Jeśli Shoper zapisze je w innym formacie, wynik to pokaże (`roznice` → `format`).
10. **Cofanie** samo przechodzi przez podgląd, kopię i weryfikację, więc cofnięcie też da się cofnąć.
    Cofnięcie usunięcia ponownie wgrywa plik z altem i pozycją (zdjęcie dostaje nowy `gfx_id`).
    Cofnięcie dodania usuwa dodane zdjęcie, wcześniej robiąc jego kopię.
11. **Limity API.** Łącznik ma własne tempo (domyślnie 2 zapytania/s, `SHOPER_TEMPO` w `.env`) i dodatkowo zwalnia,
    gdy nagłówki limitu pokazują zapełnienie ≥ 80%. HTTP 429 ponawia do 6 razy z czekaniem `Retry-After` lub rosnącym odstępem.
    Token trzyma w pamięci i odnawia go przed wygaśnięciem albo po 401.
12. **Hasło i token** nie trafiają do logów, komunikatów ani odpowiedzi narzędzi. Log i błędy przechodzą przez filtr, który je maskuje.

## Częściowa aktualizacja tłumaczeń (PUT /products/{id} z jednym językiem)

Łącznik wysyła **tylko zmienione pola tylko zmienianego języka**, np.
`{"translations": {"en_GB": {"description": "…"}}}`. Testy na atrapie (`tests/test_tresci.py`,
`tests/test_test_polaczenia.py`) sprawdzają oba możliwe zachowania API:

- **API scala języki** (oczekiwane): pozostałe języki i pola zostają nietknięte, wynik „zapisano i potwierdzono”.
- **API zastępuje cały słownik `translations`**: weryfikacja po zapisie wykrywa zmiany w innych językach
  (`zmiany_uboczne`), a `cofnij_zmiane(id_zmiany, przywroc_migawke=true)` przywraca wszystkie tłumaczenia z migawki
  jednym zapisem. Polskiej nazwy łącznik nie zapisuje nigdy, więc przy takim zachowaniu API trzeba by ją odtworzyć z Maga
  przez Multi Integrator.

**Nie udało się tego potwierdzić w dokumentacji** (patrz niżej). Rozstrzygnie to
`test_polaczenia.py --sprawdz-tlumaczenia <id produktu testowego> --tak`. Skrypt wysyła do jednego języka obcego tę samą
wartość opisu skróconego i porównuje wszystkie tłumaczenia. Jeśli coś się zmieni, od razu przywraca je z kopii.
**Zalecenie: przed pierwszymi zmianami tłumaczeń uruchom ten test na ukrytym produkcie testowym.**

## Pola API do potwierdzenia

Dokumentacja https://developers.shoper.pl jest za zabezpieczeniem Cloudflare, które odrzuca pobieranie automatyczne.
W sesji, w której powstał ten kod, nie dało się jej odczytać. Nazwy pól pochodzą ze znajomości API Shopera
i są zebrane w jednym pliku `zemot_shoper_mcp/pola_api.py` (znaczniki `DO_SPRAWDZENIA`). Poprawka to zmiana jednej stałej.
`test_polaczenia.py --sprawdz-pola <id>` pokazuje, które pola występują w odpowiedzi prawdziwego API.

Niepotwierdzone:
- maksymalna liczba zapytań w jednym `/bulk` (przyjęto 25),
- nagłówki limitu `X-Shop-Api-Calls` / `X-Shop-Api-Limit` i dokładne parametry „leaky bucket”,
- `products`: czy `code` i `ean` są na poziomie produktu, czy w `stock`; filtrowanie po kodzie,
- `products.translations.<język>`: `seo_title`, `seo_description`, `seo_keywords`, `seo_url` (adres URL; `permalink` tylko do odczytu),
- `PUT products` z jednym językiem – czy nie kasuje innych (sekcja wyżej),
- `products.attributes`: kształt przy odczycie (`{grupa: {atrybut: wartość}}`) i zapisie (`{atrybut: wartość}`),
- `products.stock.price_buying` jako cena zakupu,
- `product-images`: `main`, `order`, `name`, `unic_name`, `extension`, `translations.<język>.name` jako alt
  (API może nie mieć osobnego pola „alt”), dodawanie przez `content` (base64) lub `url`, odpowiedź POST = nowy `gfx_id`,
- adres pliku w pełnej rozdzielczości: `/userdata/public/gfx/{gfx_id}/{unic_name}.{extension}`,
- limit rozmiaru zdjęcia w API (przyjęto 10 MB) i lista formatów (przyjęto JPG, PNG, WEBP),
- `orders.origin` (źródło zamówienia), `order-products.option` (wariant), filtr dat po `orders.date`,
- operatory filtrów `LIKE` z `%`, `IN`, `>=`, `<=`.

## Uprawnienia użytkownika API w panelu Shopera

W panelu: *Konfiguracja → Administracja, system → Administratorzy*. Utwórz osobną **grupę administratorów z dostępem
do WebAPI**, a w niej użytkownika (np. `claude_api`). Jego login i hasło wpisz do `.env`. Minimalny zestaw uprawnień grupy
(nazwy sekcji w panelu mogą się nieco różnić):

| Obszar | Uprawnienie | Po co |
|---|---|---|
| Produkty | odczyt **i edycja** | treści, SEO, tłumaczenia, atrybuty, cena zakupu, zdjęcia produktów |
| Zamówienia | tylko odczyt | `zamowienia`, `zamowienie`, `pozycje_zamowien`, `kupowane_razem` |
| Kategorie | tylko odczyt | `kategorie`, filtry raportów |
| Atrybuty (grupy atrybutów) | tylko odczyt | `atrybuty`, `braki_w_produktach` |
| Producenci | tylko odczyt | nazwy producentów w wynikach |
| Konfiguracja: języki, waluty, statusy zamówień, sposoby płatności i dostawy | tylko odczyt | słowniki w wynikach |

Bez uprawnień do: klientów (edycja), ustawień sklepu, płatności, dostaw (edycja), stron informacyjnych i aplikacji.
Edycja produktów w Shoperze daje technicznie dostęp także do cen i stanów, dlatego łącznik blokuje te pola w kodzie
(lista dozwolonych pól).

## Struktura

```
zemot_shoper_mcp/
  serwer.py          narzędzia MCP (FastMCP, stdio)
  api.py             klient REST: token, tempo, 429, stronicowanie, /bulk, zapis tylko z przepustką
  dozwolone.py       LISTA DOZWOLONYCH PÓL – jedyna droga do zapisu
  pola_api.py        nazwy zasobów i pól API (jedno miejsce do poprawek)
  tresci.py          zapis treści, atrybutów i ceny zakupu: podgląd → kopia → zapis → weryfikacja → dziennik
  zdjecia.py         zdjęcia: dodawanie, alt, kolejność, usuwanie z kopią, raport braków alt
  cofanie.py         cofanie zmian z kopii
  odczyt.py          narzędzia tylko do odczytu
  kopie.py           kopie JSON, kopie plików zdjęć, dziennik CSV
  html_walidacja.py  sprawdzanie domknięcia znaczników
  konfiguracja.py    .env, folder roboczy, log z maskowaniem sekretów
test_polaczenia.py   test połączenia i pól API
tests/               pytest na atrapie API
```

Wersja `mcp`: `>=1.26,<2` (FastMCP; w `mcp` 2.x zmieniło nazwę na MCPServer). Repozytorium zemot-mag-mcp
nie ma jeszcze kodu, więc wersji nie dało się z niego przejąć. Przy podpinaniu obu łączników warto użyć tej samej linii 1.x.
