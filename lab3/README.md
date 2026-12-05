# ZTP — laboratorium 3 · Koszyk i zamówienia

Projekt realizuje wymagania programistyczne na 4,0 z [instrukcji do laboratorium](ZTP%20-%20Lab%203.pdf). Dodatkowy punkt wymaga 15-minutowej prezentacji oraz wcześniejszej akceptacji tematu u prowadzącego. Gotowe materiały są w pliku [Prezentacja.pptx](Prezentacja.pptx), z przebiegiem i poleceniami w notatkach dla prezentującego. Lista wymagań i stan realizacji znajdują się w [TODO.md](TODO.md).

## Uruchomienie

Wymagany Docker Desktop z uruchomionym silnikiem kontenerów Linux. Polecenia wykonuj w folderze `lab3`. Compose buduje także rzeczywisty serwis produktowy z sąsiedniego folderu `lab1`. Jednorazowy proces `seed-products` ładuje przykładowe produkty do osobnego wolumenu katalogu.

```powershell
docker compose up --build -d --wait
docker compose ps -a
```

- Swagger UI pierwszej instancji działa pod <http://127.0.0.1:8030/docs>.
- Swagger UI drugiej instancji działa pod <http://127.0.0.1:8031/docs>.
- Aby użyć własnego katalogu zgodnego z Lab 1, ustaw `PRODUCT_API_URL` na adres listy produktów osiągalny **z kontenera**. Przykład dla usługi na hoście to `http://host.docker.internal:3000/api/v1/products`.
- Porty hosta można zmienić zmiennymi `LAB3_PORT` i `LAB3_REPLICA_PORT`.
- Polecenie `docker compose down` zatrzymuje usługi. PostgreSQL i katalog zachowują dane w wolumenach.

## Przepływ zakupowy

1. W Swaggerze wykonaj `POST /users`. Skopiuj `token` i wklej go w **Authorize**. Żądania będą przesyłać nagłówek `Authorization: Bearer <token>`. Token można użyć na obu instancjach.
2. Wykonaj `POST /carts` i skopiuj `id` koszyka. W kontrolowanym katalogu przykładowe dostępne identyfikatory produktów to `1`, `2` i `3`.
3. Dodaj produkt przez `POST /carts/{cart_id}/items/{product_id}`. Odczytaj pozycje i sumę przez `GET /carts/{cart_id}`. Usuń pozycję przez `DELETE /carts/{cart_id}/items/{product_id}`. Dodanie i usunięcie zwracają HTTP 204. Kwoty `unit_price_cents` i `total_cents` są podawane w groszach.
4. Wykonaj `POST /carts/{cart_id}/checkout`. HTTP 202 zawiera identyfikator zlecenia `order_id`. Ponowienie zatwierdzenia zwróci ten sam identyfikator.
5. Po przetworzeniu zlecenia przez worker znajdziesz status `processing` w `GET /orders/{order_id}`. Powiadomienie „Rozpoczęto realizację zamówienia.” jest dostępne w skrzynce `GET /notifications`. W czasie oczekiwania na workera odczyt zamówienia zwraca HTTP 404.

Koszyk wygasa po 15 minutach bez zmian. Termin biegnie od utworzenia koszyka i jest odnawiany po każdym udanym dodaniu lub usunięciu produktu. Odczyty i odrzucone komendy go nie zmieniają. Produkt jest rezerwowany wyłącznie w jednym otwartym koszyku, po jednej sztuce na pozycję. Zatwierdzenie zamyka koszyk, zapisuje jego pozycje z cenami z chwili dodania i przekazuje zlecenie do realizacji. Rezerwacje zwalniają się przy usunięciu pozycji, wygaśnięciu lub zatwierdzeniu. Finalizacja kończy się na przekazaniu zlecenia. Aktualizacja stanów magazynowych oraz płatność pozostają poza zakresem procesu.

## CQRS i podział na warstwy

| Warstwa | Odpowiedzialność |
| --- | --- |
| Domena | `shop/carts/domain.py` i `shop/orders/domain.py` zawierają modele, reguły dostępności i obliczenie sumy. |
| Przypadki użycia | `shop/carts/commands.py` zawiera komendy, a `shop/carts/queries.py` odczyt. `shop/orders/application.py` obsługuje zlecenie i odczyty zamówień. Funkcje przyjmują porty jako zależności, więc można je uruchomić z atrapami. |
| Infrastruktura | `shop/adapters/` implementuje osobne adaptery zapisu i odczytu, klienta katalogu HTTP oraz PostgreSQL. |
| Punkty wejścia | `shop/http.py` mapuje żądania na przypadki użycia, a `shop/worker.py` uruchamia przetwarzanie zleceń i sprzątanie. |

Komendy i zapytania mają odrębne przypadki użycia i modele persystencji, współdzieląc serwer PostgreSQL. Każda instancja API jest bezstanowa. Koszyk korzysta ze schematu `carts`, zamówienia ze schematu `orders`, a kontrakt `OrderRequested` przechodzi przez tabelę w schemacie `messaging`. Proces zamówień dostaje migawkę pozycji w komunikacie i nie importuje logiki koszyka.

## Współbieżność, wygaśnięcie i ponowienia

- **Jeden koszyk.** Każda komenda na istniejącym koszyku pobiera wiersz właściciela przez `SELECT … FOR UPDATE`. Blokada działa wspólnie dla wszystkich replik. Komendy na tym samym koszyku wykonują się w kolejności uzyskania blokady. Dodanie i usunięcie zapisują pojedyncze pozycje w transakcji, więc zmiana na jednym urządzeniu nie nadpisuje zmian z drugiego. Odczyt zwraca jedną migawkę SQL. Pobranie danych z katalogu odbywa się przed transakcją zapisującą. [Dokumentacja blokad PostgreSQL](https://www.postgresql.org/docs/16/explicit-locking.html#LOCKING-ROWS)
- **Jeden produkt.** Klucz główny `carts.items.product_id` chroni przed podwójną rezerwacją. Warunkowy `ON CONFLICT DO UPDATE` przejmuje wiersz wyłącznie po jego wygaśnięciu. Konflikt aktywnej rezerwacji zwraca HTTP 409. [Dokumentacja INSERT](https://www.postgresql.org/docs/16/sql-insert.html#SQL-ON-CONFLICT)
- **Wygaśnięcie.** Czas liczy PostgreSQL. Udana zmiana pozycji odnawia termin koszyka i wszystkich pozostających rezerwacji w tej samej transakcji. Gdy termin minie, odczyty i komendy traktują otwarty koszyk jako niedostępny, a inny koszyk może od razu przejąć rezerwację. Worker cyklicznie usuwa do 100 wygasłych koszyków na przebieg. Klucz obcy z `ON DELETE CASCADE` usuwa pozostawione rezerwacje.
- **Finalizacja.** Zamknięcie koszyka, zwolnienie blokad i zapis zlecenia w outboxie są jedną transakcją. Worker pobiera jeden komunikat przez `FOR UPDATE SKIP LOCKED`, rozpoczyna realizację, zapisuje powiadomienie i usuwa komunikat w jednej transakcji. Przy awarii po zapisie zamówienia i przed zatwierdzeniem transakcja cofa wszystkie efekty. Kolejna próba odczyta zachowany komunikat. Klucze unikalne ograniczają efekt do jednego zamówienia i jednego powiadomienia na identyfikator. [Dokumentacja SELECT](https://www.postgresql.org/docs/16/sql-select.html#SQL-FOR-UPDATE-SHARE)
- **Izolacja.** Losowy token identyfikuje konto z UUID. W bazie znajduje się skrót tokenu. Odczyty i komendy filtrują po identyfikatorze właściciela, także po zatwierdzeniu koszyka.

## Gdzie trzymać rezerwacje

| Domena | Zalety | Koszty |
| --- | --- | --- |
| Koszyk | Jedna transakcja na dodanie, zdjęcie blokady i finalizację. Proste wygaśnięcie dzięki powiązaniu z koszykiem. Dotychczasowe API katalogu pozostaje zgodne. | Blokada obejmuje konsumentów tej samej domeny koszyka. Inny kanał sprzedaży wymagający wspólnego stanu musiałby korzystać z tego mechanizmu. |
| Produkty | Jedno źródło dostępności i stanu dla wielu kanałów. Rezerwacje można atomowo powiązać ze zmianą stanu magazynowego. | Potrzebne nowe operacje HTTP w katalogu, obsługa ponowień i uzgadnianie stanu w przypadku awarii między zapisem koszyka a zapisem rezerwacji. |

Wybrano domenę koszyka, ponieważ wszystkie rezerwacje w tym zadaniu przechodzą przez jej repliki, a wymagane API produktowe z Lab 1 daje odczyt katalogu przez HTTP. Stan `quantity` z katalogu służy do odrzucenia produktów niedostępnych w chwili dodania.

## Testy i pokaz techniczny

Wystartuj usługi przed wykonaniem testów integracyjnych. Ich przygotowanie tworzy osobną, tymczasową bazę PostgreSQL dla każdego scenariusza.

```powershell
docker compose run --rm --no-deps api python -m pytest -q tests/test_use_cases.py
docker compose run --rm --no-deps -e TEST_DATABASE_URL=postgresql://shop:shop@db:5432/shop api python -m pytest -q
uv run --no-project python scripts/demo.py
```

Jeśli Python jest dostępny bezpośrednio na hoście, możesz wykonać `python scripts/demo.py`. Skrypt demonstruje izolację, równoczesny zapis przez dwie instancje, wyścig o ten sam produkt, ponowienie zatwierdzenia i powiadomienie. Przejęcie wygasłej rezerwacji można pokazać w osobnym teście z symulowaną zmianą czasu, bez czekania 15 minut.

```powershell
docker compose run --rm --no-deps -e TEST_DATABASE_URL=postgresql://shop:shop@db:5432/shop api python -m pytest -v -k expired_reservation
```

**Temat do akceptacji u prowadzącego**  
„CQRS i blokady wierszy w PostgreSQL — demo współbieżnej rezerwacji produktów”. Prezentacja obejmuje równoczesne żądania na dwóch instancjach API, atomowe przejęcie wygasłej rezerwacji oraz realizację zlecenia z transactional outbox.
