# Lab 1 · Obrona REST API produktów

**Na początek, około 30 sekund**

> Aplikacja służy do zarządzania produktami. Panel w przeglądarce wysyła żądania HTTP do API w PHP. Przy zapisie aplikacja sprawdza dane, unikalność nazwy i listę zabronionych fraz. Produkty trafiają do SQLite, a wyzwalacze w bazie automatycznie zapisują historię. Pokażę zmianę ceny, odrzuconą edycję i historię po usunięciu produktu. Na końcu uruchomię testy integracyjne.

## Przygotowanie

W terminalu otwartym w folderze `lab1` wykonaj poniższe polecenia. Jeśli kontener już działa i ma status `healthy`, możesz od razu przejść do panelu.

```powershell
docker compose up -d --build
docker compose ps
```

Otwórz [panel](http://127.0.0.1:3000/) i [listę produktów w JSON](http://127.0.0.1:3000/api/v1/products). Odpowiedź `[]` oznacza pusty katalog. Opcjonalnie poniższe polecenie uzupełni brakujące dane demonstracyjne w bazie.

```powershell
docker compose exec -T --user www-data api php scripts/seed.php
```

## Pokaz w 4 minuty

W przeglądarce otwórz **F12 → Sieć / Network → Fetch/XHR**. Po kliknięciu żądania możesz pokazać metodę, przesłane dane i odpowiedź serwera. Użyj własnego produktu demonstracyjnego. Jeżeli nazwa lub fraza już istnieje, wybierz inny numer.

| Krok | Co zrobić | Co pokazać prowadzącemu |
|---|---|---|
| 1. Walidacja | Wpisz `AB`, kategorię Elektronika, cenę `49` i ilość `-1`. Spróbuj zapisać. | API zwraca `400` i wskazuje błędne pola. |
| 2. Utworzenie | Zmień dane na `Foto721`, Elektronika, `2500` zł, `4` sztuki. Zapisz i zanotuj ID. | `201 Created`, nagłówek `Location` i nowy produkt na liście. |
| 3. Unikalność | W formularzu dodawania spróbuj utworzyć `foto721` z tymi samymi danymi. | `409 Conflict`. Różna wielkość liter nie pozwala ominąć unikalności. |
| 4. Blokada | W zakładce **Zabronione frazy** dodaj `demo721`. Spróbuj dodać `MiniDemo721` i zmienić nazwę `Foto721` na `MiniDemo721`. | Obie operacje zwracają `400`. Fraza działa wewnątrz nazwy. Usuń dodaną frazę. |
| 5. Zmiana | Ustaw nazwę `MiniDemo721` i cenę `2200`. Zapisz. W osobnej edycji zmień ilość na `2`. | Dwa wpisy `UPDATE`. Pierwszy zawiera obie zmiany z jednego zapisu. |
| 6. Usunięcie | Usuń produkt demonstracyjny. W **Historii zmian** podaj zapamiętane ID. | Pozostają `CREATE → UPDATE → UPDATE → DELETE`. Odrzucone operacje nie utworzyły wpisów. |

**Jeśli masz tylko minutę**, otwórz historię przykładowego `Laptop123` po załadowaniu danych. W świeżym zestawie cena spada z 3499,99 do 3299,99 zł, potem ilość z 8 do 6. ID odczytaj z panelu.

## Jak wytłumaczyć jeden zapis w kodzie

Weź jako przykład zmianę ceny z 2500 na 2200 zł. Otwieraj pliki w kolejności z tabeli.

| Miejsce | Co się dzieje |
|---|---|
| [Panel w JavaScript](public/assets/app.js) | `fetch` wysyła `PUT /api/v1/products/{id}` z kompletem czterech pól. |
| [Router](src/http/Router.php) i [kontroler](src/http/ProductController.php) | Router dopasowuje metodę i ścieżkę, odczytuje ID i JSON. Kontroler przekazuje dane do serwisu i przygotowuje odpowiedź HTTP. |
| [ProductService](src/services/ProductService.php) | `update` sprawdza istnienie produktu. Wspólna metoda `validate` wywołuje walidator, sprawdza duplikaty z pominięciem bieżącego ID i odczytuje zabronione frazy. |
| [ProductValidator](src/domain/ProductValidator.php) | Sprawdza wartości i zwraca obiekt danych `ProductData`. Cena 2200 zł staje się liczbą całkowitą 220000 groszy. |
| [ProductRepository](src/data/ProductRepository.php) | Wykonuje parametryzowane zapytanie SQL przez PDO, czyli interfejs PHP do komunikacji z bazą. |
| [Schemat SQLite](src/data/schema.sql) | Wyzwalacz `products_update_history` korzysta z `OLD` i `NEW`. W tabeli `product_history` zapisuje stan przed zmianą i po niej oraz czas UTC. |

**N-Layer** oznacza podział odpowiedzialności między obsługę HTTP, logikę biznesową, domenę i dostęp do danych. W [Application.php](src/Application.php) widać, jak powstają obiekty i jak repozytoria trafiają do konstruktorów serwisów. To wstrzykiwanie zależności.

## Co trzeba znać z wymagań

| Reguła | Dokładne zachowanie |
|---|---|
| Nazwa | 3–20 znaków, litery i cyfry, także polskie litery. Spacje i znaki specjalne są odrzucane. |
| Cena | Elektronika 50–50 000 zł, Książki 5–500 zł, Odzież 10–5000 zł. Końce przedziałów są dozwolone. |
| Ilość | Nieujemna liczba całkowita. Zero jest prawidłowe. |
| Założenia projektu | Kwoty z dokładnością do grosza. Porównanie nazw po normalizacji Unicode i bez rozróżniania wielkości liter. |

Wszystkie poniższe ścieżki mają przedrostek `/api/v1`.

| Operacja | Metoda i ścieżka | Sukces |
|---|---|---|
| Lista i szczegóły | `GET /products` oraz `GET /products/{id}` | `200` |
| Utworzenie | `POST /products` | `201` |
| Zastąpienie danych | `PUT /products/{id}` | `200` |
| Usunięcie | `DELETE /products/{id}` | `204` bez treści |
| Historia | `GET /products/{id}/history` | `200` |
| Frazy | `GET` i `POST /forbidden-phrases`, `DELETE /forbidden-phrases/{id}` | `200`, `201`, `204` |

## Pytania prowadzącego

**Dlaczego walidacja jest na serwerze, skoro jest formularz?**  
Klient może wysłać JSON bezpośrednio do API. Reguły obowiązują każdego klienta. Panel pokazuje błędy otrzymane w obiekcie `errors` przy odpowiednich polach.

**Co będzie, gdy dwie osoby dodadzą tę samą nazwę jednocześnie?**  
Obie mogą przejść wstępne sprawdzenie. Ograniczenie `UNIQUE` na `name_key` w SQLite pozwoli zapisać tylko jeden rekord. Repozytorium zamieni konflikt na HTTP `409`.

**Co daje wyzwalacz zamiast ręcznego dopisywania historii?**  
Baza zapisuje zmianę i historię w ramach tej samej operacji. Błąd zapisu historii cofa zmianę. Warunek `WHEN` pomija aktualizację identycznymi wartościami. Historia nie ma klucza obcego wymuszającego istnienie usuniętego produktu.

**Czy po dodaniu frazy znikają pasujące produkty?**  
Pozostają dostępne do odczytu i usunięcia. Przy kolejnej edycji nazwa musi już spełniać aktualne zasady, nawet przy zmianie samej ceny.

**Gdzie widać SOLID, DRY i KISS?**  
Oddzielne klasy walidatora i repozytorium pokazują zasadę jednej odpowiedzialności. Serwis zależy od interfejsów `ProductStore` i `PhraseStore`. Dodawanie i edycja współdzielą walidację, co ogranicza powtórzenia. Prosty router i jedna plikowa baza wystarczają do zakresu zadania.

**Czy ponowne PUT utworzy nowy produkt?**  
Identyczne żądanie na ten sam zasób pozostawia ten sam stan. To idempotencja. Tutaj powtórzenie nie dodaje też pustego wpisu historii. Brak produktu daje `404`.

**Gdzie są dane i co przetrwa restart?**  
SQLite zapisuje dane w `/var/www/html/data/products.sqlite` w wolumenie `products-data`. Zwykłe `docker compose down` zachowuje wolumen. Lokalny serwer PHP może korzystać z osobnego pliku i pokazywać inny katalog.

## Testy na zakończenie

```powershell
docker compose exec -T --user www-data api php tests/run.php
```

W zweryfikowanej wersji przeszło **67 z 67 testów**. [Klient testowy](tests/ApiClient.php) uruchamia serwer PHP na wolnym porcie i wysyła rzeczywiste żądania HTTP przez cURL. Każdy test używa osobnego pliku SQLite. [Scenariusze](tests/run.php) sprawdzają m.in. obie granice cen, wartości o grosz poza zakresem, blokadę fraz i historię.

**Gdy prowadzący zapyta o zakres testów**, wyjaśnij, że sprawdzają współpracę warstw przez HTTP. Zachowanie formularza pokazujesz osobno w przeglądarce. Więcej poleceń znajdziesz w [README](README.md).
