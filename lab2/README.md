# Laboratorium 2 — symulator powiadomień

Aplikacja pozwala zaplanować powiadomienie e-mail lub push, śledzić kolejne próby i sprawdzić wynik w skrzynce odbiorczej. Dostarczenie jest symulowane przez zapis w PostgreSQL. Do uruchomienia wystarczy Docker z obsługą kontenerów Linux i Docker Compose.

## Uruchomienie

W katalogu z plikiem `compose.yaml` wykonaj poniższe polecenia.

```powershell
docker compose up -d --build
docker compose ps -a
```

Przy pierwszym uruchomieniu Alembic tworzy tabele w bazie. Kontener `migrate` kończy pracę po wykonaniu migracji. Status `Exited (0)` oznacza sukces.

| Usługa | Adres |
|---|---|
| Panel powiadomień | [localhost:8000](http://localhost:8000/) |
| Dokumentacja API | [localhost:8000/docs](http://localhost:8000/docs) |
| Stan API i połączenia z bazą | [localhost:8000/health](http://localhost:8000/health) |
| RabbitMQ | [localhost:15672](http://localhost:15672/) — lokalny login i hasło to `lab2` |

W panelu wybierz **Wypełnij przykład**, a następnie **Zaplanuj powiadomienie**. Po upływie terminu sprawdź **Historię prób** i **Skrzynkę odbiorczą**.

Polecenie `docker compose down` zatrzymuje usługi. Dane PostgreSQL i RabbitMQ pozostają w wolumenach.

## Zasady wysyłki

- Formularz przyjmuje datę i godzinę w strefie przeglądarki. System przechowuje terminy w UTC, a ciszę nocną wyznacza według strefy odbiorcy.
- Domyślna cisza nocna trwa od 22:00 do 07:00. Wiadomość zaplanowana na noc czeka do 07:00. Ta zasada obowiązuje również po wybraniu **Wyślij teraz**.
- Zadania o wysokim priorytecie mają pierwszeństwo wśród gotowych zleceń. Trwająca wysyłka nie jest przerywana.
- System podejmuje maksymalnie trzy próby łącznie. Po błędzie czeka co najmniej 5 sekund. Trzeci błąd kończy wysyłkę ze statusem `failed`.
- Zlecenie można anulować lub przyspieszyć w stanie `pending` albo `queued`. Dla zakończonych zleceń API zwraca `409 Conflict`.

## Architektura

```mermaid
flowchart LR
    A[Panel lub klient API] --> B[FastAPI]
    B --> C[(PostgreSQL)]
    C --> D[Harmonogram]
    D --> E[RabbitMQ — email]
    D --> F[RabbitMQ — push]
    E --> G[Celery — e-mail]
    F --> H[Celery — push]
    G --> C
    H --> C
```

FastAPI zapisuje zlecenie w PostgreSQL przez SQLAlchemy. [Harmonogram](app/scheduler.py) wybiera powiadomienia, których termin już nadszedł, i przekazuje ich identyfikatory oraz wersje do RabbitMQ. Każdy kanał ma osobną kolejkę i proces Celery w oddzielnym kontenerze.

### Ochrona przed duplikatami

Jeśli zadanie pozostaje w stanie `queued` przez co najmniej 30 sekund, harmonogram może je opublikować ponownie. [Proces wysyłki](app/service.py) blokuje wiersz zlecenia i sprawdza jego status, wersję oraz termin. Anulowanie lub przyspieszenie zwiększa wersję i unieważnia starsze zadania.

Przy udanej próbie system zapisuje wynik, dostarczenie i status `sent` w jednej transakcji. Unikalność `notification_id` w tabeli `deliveries` pozwala zapisać tylko jedno dostarczenie dla danego zlecenia. Gwarancja dotyczy symulacji w bazie.

## API

| Metoda | Ścieżka | Działanie |
|---|---|---|
| POST | `/notifications` | Zaplanowanie powiadomienia |
| GET | `/notifications` | Lista powiadomień |
| GET | `/notifications/{id}` | Szczegóły zlecenia |
| POST | `/notifications/{id}/cancel` | Anulowanie |
| POST | `/notifications/{id}/send-now` | Wysyłka w najbliższym dozwolonym terminie |
| GET | `/notifications/{id}/attempts` | Historia prób |
| GET | `/deliveries` | Dostarczone wiadomości |
| GET | `/settings` | Ustawienia aplikacji |
| GET | `/health` | Stan API i bazy |

### Przykład żądania `POST /notifications`

```json
{
  "recipient": "student@example.com",
  "content": "Przypomnienie o laboratorium",
  "channel": "email",
  "timezone": "Europe/Warsaw",
  "priority": "high",
  "scheduled_at": "2030-11-04T12:00:00+01:00",
  "simulate_failures": 2
}
```

Ustaw `scheduled_at` na przyszły termin z przesunięciem względem UTC lub oznaczeniem `Z`. Wartość `simulate_failures` określa liczbę początkowych błędów od 0 do 3. W tym przykładzie trzecia próba kończy się sukcesem. Dostarczenie można sprawdzić przez `GET /deliveries?notification_id={id}`, używając ID z odpowiedzi API.

## Testy

Po uruchomieniu usług wykonaj testy na PostgreSQL. Korzystają z osobnych schematów i obejmują m.in. równoczesne przetwarzanie, ponowienia, priorytety oraz zmiany czasu.

```powershell
docker compose exec -T -e TEST_DATABASE_URL=postgresql+psycopg://lab2:lab2@db:5432/lab2 api python -m pytest -q
```

[Skrypt demonstracyjny](scripts/demo.py) sprawdza oba kanały, ponowienia, anulowanie, przyspieszenie wysyłki i brak duplikatów. Każde uruchomienie dodaje sześć zleceń do działającej aplikacji.

```powershell
docker compose exec -T api python scripts/demo.py
```
