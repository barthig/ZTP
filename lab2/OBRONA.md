# Lab 2 · Obrona symulatora powiadomień

**Na początek, około 30 sekund**

> Aplikacja pozwala zaplanować e-mail lub push na wybraną godzinę. FastAPI zapisuje zlecenie w PostgreSQL. Gdy nadejdzie termin, harmonogram kieruje zadanie do odpowiedniej kolejki RabbitMQ. Każdy kanał ma osobny proces Celery w osobnym kontenerze. Dostarczenie symuluję wpisem do bazy. Pokażę wiadomość, która po dwóch błędach dociera za trzecim razem, a odbiorca widzi ją tylko raz.

## Przygotowanie

Polecenia wykonuj w folderze `lab2`. Jeśli aplikacja już działa, wystarczy sprawdzić jej stan drugim poleceniem.

```powershell
docker compose up -d --build
docker compose ps -a
```

Otwórz [panel](http://127.0.0.1:8000/), [Swagger](http://127.0.0.1:8000/docs) i [RabbitMQ](http://127.0.0.1:15672/). W lokalnym RabbitMQ login i hasło to `lab2`. W zakładce **Queues and Streams** pokaż kolejki `email` i `push`.

Kontener `migrate` wykonuje migracje Alembic i kończy pracę. `Exited (0)` oznacza sukces. [Health](http://127.0.0.1:8000/health) sprawdza API i bazę. Oba procesy Celery sprawdzisz osobno.

```powershell
docker compose exec -T api celery -A app.tasks:celery inspect ping --timeout=3
```

Oczekuj odpowiedzi `pong` od `email` i `push`. Jeżeli kolejka jest pusta, worker mógł już odebrać zadanie.

## Pokaz w 4 minuty

1. W panelu kliknij **Wypełnij przykład**. Formularz dobierze strefę, w której jest dzień, i ustawi termin za około 15 sekund. Wybierz e-mail oraz **2 symulowane błędy**. Kliknij **Zaplanuj powiadomienie**. Zapamiętaj ID.
2. W czasie oczekiwania pokaż dwa kontenery workerów i wyjaśnij różnicę między zapisaniem zlecenia a jego dostarczeniem. `201 Created` potwierdza przyjęcie do systemu.
3. Po około 25–35 sekundach otwórz **Historię prób**. Powinny być widoczne kolejno `failed`, `failed`, `sent`. W **Skrzynce odbiorczej** szukaj tego samego ID. Powinien istnieć jeden wpis. Panel odświeża się co 3 sekundy.
4. Zaplanuj push z wysokim priorytetem na kilka minut później, z zerem błędów i dzienną strefą odbiorcy. Kliknij **Wyślij teraz**. Powtórz z nowym zleceniem i wybierz **Anuluj**. Anulowane zlecenie nie powinno pojawić się w skrzynce.
5. Zaplanuj wiadomość na godzinę 23:00 czasu odbiorcy, ustawiając tę samą strefę co w przeglądarce. Wybierz przyszłą datę. W Swaggerze pobierz szczegóły po ID i porównaj `requested_at` z `scheduled_at`. Termin wykonania powinien odpowiadać 07:00 następnego dnia w strefie odbiorcy.

### Wariant automatyczny

```powershell
docker compose exec -T api python scripts/demo.py
```

[Skrypt](scripts/demo.py) zapisuje sześć nowych zleceń w działającej aplikacji. Każde uruchomienie tworzy kolejne dane pokazowe. Wyniki sprawdza po ID.

| Scenariusz | Stan końcowy | Liczba prób | Wpisy w skrzynce |
|---|---|---:|---:|
| E-mail | `sent` | 1 | 1 |
| Push | `sent` | 1 | 1 |
| Dwa błędy i sukces | `sent` | 3 | 1 |
| Trzy błędy | `failed` | 3 | 0 |
| Anulowanie przed wykonaniem | `cancelled` | 0 | 0 |
| Wysłanie teraz w ciągu dnia | `sent` | 1 | 1 |

**Wynik do wyjaśnienia** to sześć zleceń, dziewięć prób i cztery dostarczenia. Każda liczba opisuje inne zdarzenie.

### Jak udowodnić niezależność kanałów

W lokalnym środowisku zatrzymaj na chwilę tylko proces e-mail. Opóźni to wszystkie oczekujące e-maile w tym środowisku.

```powershell
docker compose stop email-worker
```

Zaplanuj e-mail i push z terminem za kilkanaście sekund oraz bez symulowanych błędów. Po upływie obu terminów push powinien dotrzeć, a e-mail czekać w kolejce. **Zawsze uruchom proces ponownie**, także po przerwanym pokazie.

```powershell
docker compose start email-worker
docker compose logs --tail 30 email-worker push-worker scheduler
```

Sprawdź, czy e-mail dotarł raz. Kanały mają osobne procesy i kolejki. Nadal współdzielą bazę, brokera i maszynę z Dockerem.

## Co się dzieje od kliknięcia do dostarczenia

| Etap i plik | Co wyjaśnić |
|---|---|
| 1. [FastAPI](app/main.py) i [walidacja Pydantic](app/schemas.py) | `POST /notifications` przyjmuje odbiorcę, treść, kanał, termin z informacją o przesunięciu względem UTC, strefę i priorytet. Błędne dane lub termin w przeszłości powodują `422`. |
| 2. [Serwis](app/service.py) | `create_notification` nadaje UUID, zachowuje żądany termin i wylicza dozwolony termin. Po zatwierdzeniu transakcji zlecenie jest trwałe. |
| 3. [Harmonogram](app/scheduler.py) | `dispatch_due` wybiera z bazy zadania, których termin już nadszedł. Obsługuje maksymalnie 100 w jednym przebiegu, po którym proces czeka sekundę. Do brokera wysyła ID i wersję zlecenia. |
| 4. [RabbitMQ i Celery](app/tasks.py) | RabbitMQ przechowuje zadania w kolejkach. Worker Celery odbiera zadanie własnego kanału i otwiera transakcję. Przydział kanałów widać w [Compose](compose.yaml) w argumentach `-Q email` oraz `-Q push`. |
| 5. [Wykonanie próby](app/service.py) | `deliver` blokuje wiersz, sprawdza wersję, status, termin i ciszę nocną. Zapisuje wynik próby. Po sukcesie dopisuje dostarczenie, po błędzie wyznacza kolejny termin albo kończy pracę. |

### Trzy tabele, które warto pokazać

Otwórz [models.py](app/models.py). SQLAlchemy odwzorowuje klasy Pythona na tabele PostgreSQL.

- `notifications` przechowuje bieżący stan zlecenia, termin, wersję i licznik prób.
- `attempts` zawiera historię prób. Para `notification_id` i `number` musi być unikalna.
- `deliveries` reprezentuje skrzynkę odbiorczą. Unikalne `notification_id` dopuszcza najwyżej jeden wpis dla danego zlecenia.

### Jak czytać statusy

| Stan | Znaczenie |
|---|---|
| `pending` | Zlecenie czeka na termin, ponowienie lub koniec ciszy nocnej. |
| `queued` | Harmonogram przekazał zadanie do kolejki. Wykonanie nadal może czekać. |
| `sent` | Transakcja z wpisem dostarczenia zakończyła się sukcesem. |
| `failed` | Trzy próby zakończyły się błędem. |
| `cancelled` | Zlecenie anulowano przed dostarczeniem. |

Po pierwszym lub drugim błędzie następuje powrót do `pending`. Termin kolejnej próby przypada co najmniej 5 sekund później. Oczekiwanie na worker lub koniec ciszy nocnej może wydłużyć ten czas.

## Najważniejsze pytanie o „dokładnie raz”

**Co się stanie, jeżeli RabbitMQ przekaże to samo zadanie dwa razy?**

> Pierwszy worker blokuje rekord przez SELECT FOR UPDATE. Drugi czeka. Pierwszy w jednej transakcji zapisuje próbę, dostarczenie i status sent. Po zwolnieniu blokady drugi widzi zakończone zlecenie i je pomija. Dodatkowo baza wymusza unikalność identyfikatora zlecenia w tabeli dostarczeń.

| Sytuacja | Mechanizm ochrony |
|---|---|
| Broker jest niedostępny przy publikacji | Zapisane zlecenie pozostaje w PostgreSQL. Harmonogram spróbuje ponownie. |
| Publikacja się udała, ale harmonogram nie zatwierdził zmiany stanu | Możliwa jest kolejna publikacja. Worker sprawdzi wersję i stan pod blokadą. |
| Worker przerwał pracę przed zatwierdzeniem transakcji | Baza wycofa niepełny zapis. Zadanie pozostające w `queued` przez co najmniej 30 sekund kwalifikuje się do ponownej publikacji. |
| Worker zapisał sukces i przerwał pracę przed potwierdzeniem odbioru | Przy ponownym odebraniu zadania worker zobaczy `sent` i pominie zapis. |

**Granica gwarancji.** Dla danego ID pomyślna symulacja daje jeden wpis. Po trzech błędach użytkownik widzi `failed` i zero dostarczeń. Dwa identyczne żądania `POST` tworzą dwa osobne ID. Przy prawdziwym wysyłaniu e-maili potrzebna byłaby dodatkowa współpraca z dostawcą, np. obsługa klucza idempotencji. Transakcja PostgreSQL obejmuje tylko lokalny zapis.

## Inne pytania prowadzącego

**Kto odpowiada za ponowienia?**  
Serwis zapisuje następny termin w PostgreSQL, harmonogram ponownie publikuje zadanie, a Celery je wykonuje. Limit to trzy próby łącznie, czyli pierwsza i najwyżej dwie kolejne. Powtórne odebranie nieaktualnego zadania nie zużywa próby.

**Po co wersja, skoro mamy status?**  
Po kliknięciu „Wyślij teraz” zlecenie może ponownie mieć stan `pending`. W kolejce nadal może znajdować się starsze zadanie. Zmiana wersji pozwala je rozpoznać i pominąć. Anulowanie również zwiększa wersję. Jeżeli worker zdążył zatwierdzić wysyłkę, późniejsze anulowanie zwróci `409`.

**Czy wysoki priorytet zawsze wygrywa?**  
Harmonogram wybiera najpierw gotowe zadania o wysokim priorytecie. RabbitMQ dostaje odpowiednio `9` lub `1`. Ustawienie `worker_prefetch_multiplier=1` ogranicza pobieranie z wyprzedzeniem. Zadanie już wykonywane nie zostanie przerwane, a różne kanały działają niezależnie.

**Po co przesunięcie UTC i nazwa strefy jednocześnie?**  
Przesunięcie określa konkretną chwilę, nawet gdy jesienią lokalna godzina występuje dwa razy. Strefa, np. `Europe/Warsaw`, określa lokalną godzinę odbiorcy w danym dniu. [Reguły czasu](app/time_rules.py) uwzględniają zmianę czasu. Formularz interpretuje wpisaną datę według strefy przeglądarki.

**Dlaczego „Wyślij teraz” może czekać?**  
Projekt przyznaje pierwszeństwo ciszy nocnej od 22:00 do 07:00. O 22:00 blokada już działa, o 07:00 wolno dostarczyć wiadomość. Worker sprawdza godzinę ponownie po uzyskaniu blokady, ponieważ zadanie mogło czekać w kolejce.

**Po co baza, skoro RabbitMQ ma trwałe kolejki?**  
W bazie są także przyszłe terminy, statusy, wersje, próby i wyniki. Broker rozdziela gotowe zadania między procesy. `FOR UPDATE SKIP LOCKED` pozwala harmonogramowi ominąć zajęty rekord i obsłużyć inne gotowe zlecenie.

## Testy i miejsca do pokazania w Swaggerze

```powershell
docker compose exec -T -e TEST_DATABASE_URL=postgresql+psycopg://lab2:lab2@db:5432/lab2 api python -m pytest -q
```

W zweryfikowanej wersji na PostgreSQL przeszło **31 z 31 testów**. [Konfiguracja](tests/conftest.py) tworzy oddzielne schematy testowe. [Testy](tests/test_notifications.py) obejmują m.in. blokady, duplikaty, awarie publikacji i zmianę czasu. W wariancie SQLite trzy testy współbieżności są pomijane. Pełny przepływ z działającym brokerem pokaż skryptem demonstracyjnym.

| Co sprawdzić | Żądanie |
|---|---|
| Lista i szczegóły | `GET /notifications` oraz `GET /notifications/{id}` |
| Wymuszenie i anulowanie | `POST /notifications/{id}/send-now` oraz `POST /notifications/{id}/cancel` |
| Przebieg prób | `GET /notifications/{id}/attempts` |
| Liczba dostarczeń dla wskazanego ID | `GET /deliveries?notification_id={id}` |

W miejsce `{id}` wstaw UUID zwrócony przy utworzeniu zlecenia. Dodatkowe polecenia i konfigurację znajdziesz w [README](README.md).
