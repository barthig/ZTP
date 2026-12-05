# Laboratorium 3 — TODO na 5,0

Źródło wymagań stanowi [ZTP – Lab 3.pdf](ZTP%20-%20Lab%203.pdf), strony 1–3.

## 3,0 — koszyk i CQRS

- [x] Utworzyć koszyk, dodawać i usuwać produkty, pokazywać zawartość oraz łączną wartość, finalizować z nadaniem identyfikatora zamówienia.
- [x] Rozdzielić komendy i zapytania. Pobierać dane produktu z istniejącego API `lab1` przez HTTP.
- [x] Identyfikować użytkownika po unikalnym identyfikatorze i izolować dostęp do koszyków, zamówień oraz powiadomień.
- [x] Uruchamiać wiele instancji API ze wspólnym PostgreSQL. Udokumentować w kodzie transakcyjne blokowanie koszyka przy równoczesnym dodawaniu i usuwaniu.

## +0,5 — wyłączna rezerwacja

- [x] Zapewnić wyłączną blokadę produktu, zwalnianą po usunięciu produktu, zamówieniu lub wygaśnięciu koszyka.
- [x] Ustalić 15-minutowy termin od utworzenia lub ostatniej udanej zmiany zawartości, usuwać wygasłe koszyki i uwalniać ich produkty.
- [x] Porównać rezerwację w domenie koszyka i produktów oraz uzasadnić wybór w [README.md](README.md).

## +0,25 — zamówienia

- [x] Oddzielić domenę zamówień od koszyka i przekazywać zlecenia przez trwały outbox.
- [x] Udostępnić użytkownikowi powiadomienie o rozpoczęciu realizacji zamówienia w jego skrzynce.

## +0,25 — czysta architektura

- [x] Wydzielić domenę, przypadki użycia, adaptery infrastruktury i HTTP. Zachować SOLID, DRY i KISS.
- [x] Zweryfikować przypadki użycia bez serwera oraz transakcje, izolację, timeout, ponowienia i współbieżność dwóch instancji.
- [x] Opisać uruchomienie i kroki demonstracji.

## +1,0 — prezentacja

- [x] Przygotować [slajdy z notatkami](Prezentacja.pptx) i [demo technologiczne](scripts/demo.py) na 15 minut o CQRS i współbieżnych rezerwacjach w PostgreSQL.
- [ ] Uzyskać akceptację tematu u prowadzącego przed prezentacją.
- [ ] Przeprowadzić prezentację na zajęciach.

## Oddanie

- [ ] Przesłać rozwiązanie prowadzącemu zgodnie z ustalonym sposobem oddania.
- [ ] Przygotować się do wyjaśnienia kodu, w tym blokad, CQRS i przekazania zlecenia.

## Weryfikacja

- 8 testów zakończonych powodzeniem, w tym 5 testów integracyjnych na PostgreSQL z rzeczywistym katalogiem Lab 1. Testy potwierdzają odnowienie wszystkich rezerwacji po udanej zmianie tuż przed upływem terminu oraz brak odnowienia po odczycie lub odrzuconej operacji.
- Demo przez HTTP na dwóch kontenerach API potwierdziło izolację, równoczesne dodawanie i usuwanie, wyłączną rezerwację, ponowienie zatwierdzenia i powiadomienie.
- W uruchomionym systemie potwierdzono automatyczne usunięcie wygasłego koszyka po ustawieniu terminu testowego w przeszłości. Po zatrzymaniu i ponownym uruchomieniu workera oczekujące zlecenie zostało podjęte i wygenerowało jedno powiadomienie.
