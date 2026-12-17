# Farmer App

Farmer App to studencka aplikacja internetowa dla właścicieli i osób zarządzających gospodarstwami rolnymi. Pozwala prowadzić ewidencję pól i sezonowych upraw, zapisywać wykonane zabiegi oraz zbiory, a następnie obliczać koszty, przychody i wynik finansowy. Wspólny katalog rodzajów upraw może uzupełniać każdy zalogowany użytkownik, a administrator edytuje i usuwa jego pozycje oraz obsługuje statusy zgłoszeń przez panel Django Admin.

## Funkcje

- rejestracja, logowanie i bezpieczne wylogowanie przez POST;
- profil użytkownika, edycja danych i zmiana hasła z zachowaniem sesji;
- usunięcie konta ze wszystkimi danymi (prawo do bycia zapomnianym, RODO art. 17) po podaniu hasła (strona wyjaśnia, co zostanie usunięte, a co zostaje);
- ulotka „O aplikacji” (`/about/`, PL/UK/EN): czym jest aplikacja i do czego służy, na jednej kartce A4 z przyciskiem „Drukuj lub zapisz jako PDF”; dostępna dla wszystkich, w menu po zalogowaniu i w stopce;
- RODO: polityka prywatności (`/privacy/`, PL/UK/EN), wymagana akceptacja przy rejestracji (zapisywana z wersją i datą), pobranie wszystkich swoich danych w pliku JSON (RODO art. 15 i 20), czcionki serwowane lokalnie bez Google Fonts;
- wybór położenia pola na mapie (OpenStreetMap i ortofotomapa GUGiK, Leaflet): wyszukiwanie adresu lub miejscowości, „Moja lokalizacja”, przeciągany znacznik; podgląd punktu na stronie pola i link do Map Google;
- CRUD własnych pól, upraw sezonowych, prac, oprysków i zbiorów;
- wspólny katalog „Rodzaje upraw” z możliwością dodawania nowych pozycji przez zalogowanych użytkowników;
- sezony upraw z zakresu lat 1980–2100;
- wyszukiwanie, filtry oraz paginacja list;
- raport gospodarstwa, pola i uprawy z ilością zbiorów, stratami, kosztami, przychodami i zyskiem;
- raport pola do pobrania jako PDF albo arkusz Excel (.xlsx) za wybrany sezon; w Excelu zysk, plon i sumy są formułami, a PDF ma wbudowany font Noto Sans (`core/fonts/`, licencja OFL) z polskimi i ukraińskimi literami;
- rozróżnienie zbiorów sprzedanych, magazynowanych oraz zutylizowanych;
- zgłaszanie błędów i podgląd własnych zgłoszeń;
- edycja i usuwanie rodzajów upraw oraz obsługa statusów zgłoszeń w Django Admin;
- uwierzytelnianie JWT dla klientów API z tokenami access i refresh (z limitem żądań);
- blokada logowania po 5 nieudanych próbach (15 minut, per IP i nazwa użytkownika);
- jasny i ciemny motyw z przełącznikiem w nagłówku;
- idempotentna komenda przygotowująca dane demonstracyjne;
- izolacja danych każdego właściciela oraz testy bezpieczeństwa.

## Technologie

- Python 3.14.6;
- Django 6.0.7;
- Django REST Framework 3.18.1 i SimpleJWT 5.5.1;
- MySQL Server 8.0.46 i MySQL Workbench;
- mysqlclient 2.2.8;
- python-dotenv 1.2.3.

Dokładne wersje zależności są zapisane w [`requirements.txt`](requirements.txt).

## Baza danych MySQL

Aplikacja obsługuje wyłącznie MySQL — zarówno podczas lokalnego uruchamiania, jak i w testach oraz na środowisku wdrożeniowym. Inne silniki baz danych nie są obsługiwane:

- połączenie konfigurują zmienne `DB_NAME`, `DB_USER`, `DB_PASSWORD`, `DB_HOST` (domyślnie `localhost`) i `DB_PORT` (domyślnie `3306`);
- brak `DB_NAME`, `DB_USER` lub `DB_PASSWORD` kończy start Django błędem `ImproperlyConfigured`;
- połączenie korzysta z kodowania `utf8mb4`;
- testy automatyczne działają na tymczasowej bazie `test_farmer_db` na tym samym serwerze MySQL (szczegóły w sekcji [Testy](#testy)).

## Struktura repozytorium

```text
farmer-app-main/
├── config/                       # ustawienia projektu i główne trasy
├── core/
│   ├── management/commands/      # seed_demo_data, seed_crops
│   ├── migrations/               # migracje aplikacji
│   ├── services/                 # agregacje raportów finansowych
│   ├── static/core/              # style CSS i skrypty motywu
│   ├── templates/core/           # proste szablony Django
│   ├── tests/                    # testy modeli, widoków, API i bezpieczeństwa
│   ├── forms.py, views.py        # formularze i widoki
│   └── api_views.py              # chronione endpointy API
├── docs/
│   ├── database/                 # eksport schematu SQL
│   ├── diagrams/                 # ERD i model Workbench
│   └── dokumentacja_bazy_danych.md
├── .env.example
├── manage.py
└── requirements.txt
```

## Dokumentacja i diagramy

- [Dokumentacja bazy danych](docs/dokumentacja_bazy_danych.md)
- [Diagram ERD](docs/diagrams/erd_farmer_app.png)
- [Model MySQL Workbench](docs/diagrams/farmer_db_model.mwb)
- [Eksport schematu SQL](docs/database/farmer_db_schema.sql)
- [Weryfikacja materiałów MySQL Workbench](docs/database/weryfikacja_mysql_workbench.md)
- [Hosting i wdrożenie (Render + TiDB Cloud)](docs/hosting.md)
- [Bezpieczeństwo aplikacji](docs/bezpieczenstwo_aplikacji.md)

![Diagram ERD](docs/diagrams/erd_farmer_app.png)

## Sezony upraw

- rok sezonu musi mieścić się w zakresie 1980–2100 (walidacja w modelu i formularzu);
- rok daty siewu musi odpowiadać rokowi sezonu;
- planowana data zbioru nie może być wcześniejsza od daty siewu, ale może przypadać na następny rok (np. uprawy ozime);
- filtry roku sezonu na listach i w raportach bezpiecznie obsługują nieprawidłowe wartości — nie powodują błędu serwera; lista upraw pomija taki filtr, a raporty wyświetlają komunikat o nieprawidłowym filtrze.

## Historia pola według lat

- na liście pól przy każdym polu widać unikalne lata sezonów (od najnowszego); kliknięcie roku otwiera kartę tego roku na stronie pola, a pole bez upraw pokazuje komunikat „Brak zarejestrowanych sezonów”;
- strona pola zawiera sekcję „Historia pola według lat” z osobną kartą dla każdego roku (`#season-<rok>`), w której są wszystkie uprawy z danego sezonu: rodzaj, status, data siewu i planowana data zbioru oraz link do szczegółów uprawy;
- każda karta ma link „Raport za ten rok” do raportu pola z parametrem `season_year`;
- dane pochodzą z istniejącej relacji pole → uprawa → `season_year` (bez nowych tabel); użytkownik widzi wyłącznie własne pola i uprawy.

## Rodzaje upraw

| Ścieżka | Nazwa trasy | Opis |
| --- | --- | --- |
| `/crops/` | `core:crop_list` | lista rodzajów upraw, dostępna po zalogowaniu |
| `/crops/add/` | `core:crop_create` | dodawanie nowego rodzaju uprawy |

- katalog jest wspólny dla wszystkich użytkowników i nie należy do konkretnego właściciela;
- zwykły użytkownik może dodawać pozycje, ale nie może ich edytować ani usuwać;
- edycja i usuwanie rodzajów upraw pozostają w panelu Django Admin;
- duplikaty nazw są wykrywane bez uwzględniania wielkości liter, również dla polskich znaków (np. „Łubin” i „łubin”);
- `python manage.py seed_crops` dodaje ok. 60 popularnych upraw (zboża, oleiste, strączkowe, okopowe, pastewne, warzywa, owoce) z `core/crop_catalog.py`; istniejących pozycji nie zmienia. Na Renderze komenda uruchamia się przy każdym starcie (`docker-entrypoint.sh`).

## Jasny i ciemny motyw

- przełącznik motywu znajduje się w nagłówku i działa na wszystkich stronach aplikacji korzystających z `base.html`, również bez logowania;
- przy pierwszej wizycie motyw jest zgodny z ustawieniem systemowym `prefers-color-scheme`;
- ręczny wybór jest zapisywany w `localStorage`; gdy pamięć przeglądarki jest niedostępna, używany jest motyw systemowy;
- motyw jest ustawiany przed załadowaniem arkusza stylów, co zapobiega mignięciu niewłaściwych kolorów;
- uwzględniono dostępność: etykiety przycisku i komunikat dla czytników ekranu, kontrast kolorów w obu motywach, widoczny focus klawiatury (`:focus-visible`) oraz ograniczenie animacji przy `prefers-reduced-motion`;
- wygląd panelu Django Admin nie jest zmieniany.

## Instalacja na Windows PowerShell

```powershell
python --version
python -m venv .venv
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
Copy-Item .env.example .env
```

Jeśli nie chcesz aktywować środowiska, używaj `.\.venv\Scripts\python.exe` zamiast `python`. Lokalny `.env` trzeba uzupełnić przed uruchomieniem Django; plik jest ignorowany przez Git.

## Konfiguracja `.env`

Ustaw własny, długi i losowy `DJANGO_SECRET_KEY`. Nie kopiuj przykładowych haseł do środowiska produkcyjnego.

```dotenv
DJANGO_SECRET_KEY=change-me-to-a-long-random-value
DJANGO_DEBUG=True
DJANGO_ALLOWED_HOSTS=localhost,127.0.0.1,[::1]
DB_NAME=farmer_db
DB_USER=farmer_app_user
DB_PASSWORD=change-me
DB_HOST=localhost
DB_PORT=3306
```

Domyślnie (bez zmiennej) `DJANGO_DEBUG` ma wartość `False`; lokalnie ustaw `DJANGO_DEBUG=True` w `.env`. `DJANGO_DEBUG=False` należy stosować poza środowiskiem deweloperskim. `DJANGO_ALLOWED_HOSTS` jest listą nazw oddzielonych przecinkami. `DB_NAME`, `DB_USER` i `DB_PASSWORD` są wymagane.

Zmienne bezpieczeństwa produkcji (`DJANGO_CSRF_TRUSTED_ORIGINS`, `DJANGO_SECURE_SSL_REDIRECT`, `DJANGO_SESSION_COOKIE_SECURE`, `DJANGO_CSRF_COOKIE_SECURE`, `DJANGO_SECURE_HSTS_*`) są opisane w `.env.example` i w [dokumentacji bezpieczeństwa](docs/bezpieczenstwo_aplikacji.md). Lokalnie mogą pozostać puste albo `False`. Wartości logiczne muszą mieć postać `true/false`, `1/0`, `yes/no` lub `on/off`, inaczej aplikacja nie wystartuje.

## Przygotowanie MySQL

Poniższe polecenia wykonaj jako administrator MySQL, zastępując przykładowe hasło:

```sql
CREATE DATABASE farmer_db CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
CREATE USER 'farmer_app_user'@'localhost' IDENTIFIED BY 'change-me-strong-password';
GRANT ALL PRIVILEGES ON farmer_db.* TO 'farmer_app_user'@'localhost';
GRANT ALL PRIVILEGES ON test_farmer_db.* TO 'farmer_app_user'@'localhost';
FLUSH PRIVILEGES;
```

Aplikacja powinna używać dedykowanego konta `farmer_app_user`, a nie `root`. Uprawnienia do `test_farmer_db` są potrzebne do uruchamiania testów (patrz [Testy](#testy)).

## Migracje i pierwsze uruchomienie

```powershell
python manage.py check
python manage.py migrate
python manage.py seed_crops
python manage.py createsuperuser
python manage.py runserver --noreload
```

Aplikacja działa pod `http://127.0.0.1:8000/`, a panel administratora pod `http://127.0.0.1:8000/admin/`.

```powershell
python manage.py makemigrations --check --dry-run
python manage.py showmigrations
python manage.py sqlmigrate core 0001
```

Aplikacja `core` ma obecnie cztery migracje:

- `0001_initial` — początkowa struktura tabel;
- `0002_harvest_disposition_and_more` — pole przeznaczenia zbioru (`disposition`) oraz ograniczenie zerowego przychodu dla zbiorów niesprzedanych;
- `0003_alter_cultivation_season_year` — aktualizacja walidatorów roku sezonu do zakresu 1980–2100; zmienia jedynie walidację na poziomie Django, a nie strukturę tabel;
- `0004_english_verbose_names` — zmiana nazw modeli i pól (`verbose_name`) oraz etykiet wyborów na angielskie teksty źródłowe tłumaczone przez `locale/`. Zapisywane wartości wyborów (np. `PLANNED`, `SOLD`) się nie zmieniają, a migracja nie generuje żadnego SQL (`sqlmigrate core 0004` jest pusty), więc struktura tabel pozostaje bez zmian.

## Dane demonstracyjne

Komenda zasila bazę przykładowym scenariuszem dla istniejącego użytkownika. Nie tworzy konta ani hasła:

```powershell
python manage.py seed_demo_data --username admin
python manage.py seed_demo_data --username admin --dry-run
```

- `--username` (wymagany) to nazwa istniejącego użytkownika, do którego trafią dane. Dla nieznanej nazwy komenda kończy się błędem i niczego nie zapisuje.
- `--dry-run` sprawdza cały scenariusz i wypisuje, co zostałoby utworzone albo wykorzystane ponownie. Na końcu wycofuje transakcję, więc w bazie nie zostają żadne dane. Jedynym śladem może być przesunięty licznik `AUTO_INCREMENT` w MySQL.

Scenariusz obejmuje wszystkie modele: wspólne rodzaje upraw, trzy pola, uprawy z sezonów 2025–2027, prace, opryski, zbiory i zgłoszenia błędów. Nazwy pól, środków i opisy zgłoszeń mają oznaczenie `[DEMO]`. Każdy nowy obiekt przechodzi `full_clean()`, a cały zapis odbywa się w jednej transakcji. Błąd w trakcie nie zostawia więc części danych.

Komenda jest idempotentna. Ponowne uruchomienie dla tego samego użytkownika nie tworzy duplikatów, tylko wykorzystuje istniejące rekordy demonstracyjne. Dla innego użytkownika powstaje jego własny zestaw pól, upraw i zdarzeń, a rodzaje upraw z katalogu są wspólne.

Komenda nie zmienia istniejących rekordów. Jeśli rekord o tych samych danych identyfikujących (np. pole `[DEMO] Pole Północne`) istnieje, ale ma inne wartości, zostaje bez zmian. Komenda wypisuje wtedy ostrzeżenie i pomija go razem z zależnymi danymi demonstracyjnymi. Podsumowanie pokazuje dla każdego modelu faktyczną liczbę rekordów utworzonych, wykorzystanych ponownie i pominiętych.

## Logi i aktywność użytkowników

Każde żądanie dostaje krótki **kod żądania** (nagłówek `X-Request-ID`). Na Renderze (zakładka *Logs*) każde żądanie to jedna linia:

```
2026-11-24 20:23:46 INFO [req=c41d83cee3 user=42:jan] farmer.requests: POST /fields/add/ (core:field_create) 200 in 54 ms; form errors: area_ha; ip 203.0.113.5
```

- wyszukiwanie w logach: `user=42:` (wszystko danego użytkownika) albo `req=c41d83cee3` (jedno żądanie, także traceback błędu 500);
- strona błędu 500 pokazuje kod, a przycisk „Zgłoś problem” dołącza go do zgłoszenia;
- błędy JavaScript z przeglądarki trafiają do logu jako `Browser error on ...` (`core/static/core/client-log.js`);
- działania zalogowanych użytkowników zapisują się też w bazie (**Admin → Aktywność użytkowników**, wyszukiwanie po loginie, `#numer`, kodzie lub adresie); na stronie zgłoszenia błędu w adminie widać ostatnie 40 działań autora przed wysłaniem zgłoszenia;
- nie zapisujemy wartości formularzy ani haseł, tylko nazwy pól z błędami; przy logowaniu zapisywany jest wpisany login;
- aktywność starsza niż `ACTIVITY_RETENTION_DAYS` (domyślnie 30 dni) jest usuwana przez `python manage.py prune_activity` (uruchamiane przy każdym starcie), a po usunięciu konta zostaje zanonimizowana (bez loginu, tylko dawny numer konta w `deleted_user_id`) do końca tego okresu; `prune_activity --deleted-accounts` usuwa ją od razu;
- poziom logów: `DJANGO_LOG_LEVEL` (domyślnie `INFO`).

## RODO

- **Polityka prywatności** – `/privacy/`, link w stopce i w profilu. Treść jest w szablonach `core/templates/core/privacy/{pl,uk,en}.html` (trzymaj je zgodne). Okres przechowywania aktywności pochodzi z `ACTIVITY_RETENTION_DAYS`.
- **Administrator i kontakt** – zmienne `PRIVACY_CONTROLLER` (np. imię i nazwisko lub nazwa szkoły) i `PRIVACY_CONTACT_EMAIL`. Bez nich polityka kieruje do formularza „Zgłoś problem”.
- **Akceptacja przy rejestracji** – checkbox jest wymagany; wersja polityki (`PRIVACY_POLICY_VERSION` w `config/settings.py`) i data trafiają do modelu `PrivacyAcceptance` (podgląd w adminie). Po zmianie treści polityki zmień też wersję.
- **Pobranie danych** – `/accounts/export/` (profil → „Pobierz moje dane”): konto, pola z uprawami, pracami, opryskami i zbiorami, zgłoszenia, aktywność; bez hasła (`core/data_export.py`).
- **Usunięcie konta** – usuwa wszystko, także akceptację i aktywność.
- **Czcionki** – pliki w `core/static/core/vendor/fonts/`, więc przeglądarki nie łączą się z Google; CSP pozwala na style i czcionki tylko z `'self'`.

## Uwierzytelnianie JWT

JWT działa równolegle ze zwykłymi sesjami używanymi przez strony HTML i panel
administracyjny. Dostępne endpointy:

- `POST /api/auth/token/` — wydanie tokenów `access` i `refresh` na podstawie nazwy użytkownika i hasła;
- `POST /api/auth/token/refresh/` — wydanie nowego tokenu `access`;
- `POST /api/auth/token/verify/` — sprawdzenie poprawności tokenu;
- `GET /api/auth/me/` — dane aktualnego użytkownika, wymagany nagłówek `Authorization: Bearer <access>`.

Token `access` jest ważny 15 minut, a `refresh` jeden dzień. Przykładowe pobranie
tokenów w PowerShell:

```powershell
$body = @{username = "admin"; password = "twoje-haslo"} | ConvertTo-Json
$tokens = Invoke-RestMethod -Method Post `
    -Uri http://127.0.0.1:8000/api/auth/token/ `
    -ContentType "application/json" -Body $body
```

## Testy

Testy działają wyłącznie na MySQL, z tą samą konfiguracją `.env` co aplikacja:

```powershell
python manage.py check
python manage.py makemigrations --check --dry-run
python manage.py test
```

Wszystkie testy znajdują się w osobnym pakiecie `core/tests/`. Wyłącznie testy
JWT można uruchomić poleceniem:

```powershell
python manage.py test core.tests.test_jwt_auth
```

Podczas testów Django tworzy na tym samym serwerze MySQL tymczasową bazę `test_farmer_db` (prefiks `test_` + `DB_NAME`), wykonuje na niej migracje i usuwa ją po zakończeniu testów. Zwykła baza `farmer_db` nie jest przy tym modyfikowana.

Konto `farmer_app_user` musi mieć uprawnienia do tworzenia, używania i usuwania bazy `test_farmer_db`. Administrator MySQL nadaje je jednorazowo:

```sql
GRANT ALL PRIVILEGES ON farmer_db.* TO 'farmer_app_user'@'localhost';
GRANT ALL PRIVILEGES ON test_farmer_db.* TO 'farmer_app_user'@'localhost';
FLUSH PRIVILEGES;
```

Bez tych uprawnień `python manage.py test` zakończy się błędem tworzenia bazy testowej (np. `Access denied for user 'farmer_app_user'@'localhost' to database 'test_farmer_db'`).

## Workflow Git

```powershell
git switch -c feature/nazwa-zadania
git status
git add <sprawdzone-pliki>
git commit -m "Krótki opis zmiany"
git push -u origin feature/nazwa-zadania
```

Przed scaleniem uruchom pełne testy, `git diff --check` i sprawdź konflikty. `.env`, `.venv` i dane uwierzytelniające nie mogą trafić do commita. Nazwa gałęzi bazowej i sposób tworzenia pull requestu powinny być zgodne z zasadami zespołu.

## Bezpieczeństwo

- dane gospodarstwa są filtrowane według zalogowanego właściciela;
- cudze obiekty zwracają 404, a relacje w formularzach mają ograniczone querysety;
- formularze POST korzystają z CSRF, wylogowanie i właściwe usuwanie nie odbywają się przez GET;
- hasła są walidowane i hashowane przez Django, a nie przechowywane jawnie;
- `SECRET_KEY`, ustawienia MySQL, `DEBUG` i `ALLOWED_HOSTS` pochodzą ze środowiska;
- logowanie jest blokowane po pięciu nieudanych próbach, a endpointy tokenów JWT mają limity zapytań;
- Content Security Policy (wbudowane w Django 6.0) dopuszcza skrypty i style tylko z aplikacji oraz fonty Google Fonts, bez `unsafe-inline` i `unsafe-eval`. Przy `DJANGO_DEBUG=False` polityka jest wymuszana, a przy `DJANGO_DEBUG=True` tylko raportuje naruszenia w konsoli przeglądarki, żeby strony diagnostyczne Django i przeglądarka API DRF działały lokalnie. Na produkcji API zwraca wyłącznie JSON;
- nagłówki `X-Frame-Options: DENY`, `X-Content-Type-Options: nosniff`, `Referrer-Policy: same-origin` i `Cross-Origin-Opener-Policy: same-origin` oraz cookie sesji `HttpOnly` i `SameSite=Lax`;
- przekierowanie na HTTPS, cookie `Secure`, HSTS i `CSRF_TRUSTED_ORIGINS` są włączane zmiennymi środowiskowymi. Domyślnie są wyłączone, żeby lokalny HTTP działał. Błędne wartości tych zmiennych zatrzymują start aplikacji;
- na produkcji należy uruchomić także `python manage.py check --deploy` i skonfigurować HTTPS.

Szczegóły, model zagrożeń, sposób weryfikacji i etapowe włączanie HSTS: [docs/bezpieczenstwo_aplikacji.md](docs/bezpieczenstwo_aplikacji.md).

## Hosting

Aplikacja jest przygotowana do bezpłatnego wdrożenia: **Render** (Docker, Gunicorn,
WhiteNoise, HTTPS) + **TiDB Cloud Starter** (baza zgodna z MySQL, połączenie TLS).
Konfiguracja jest w plikach `Dockerfile`, `docker-entrypoint.sh` i `render.yaml`.
Porównanie dostawców, instrukcja krok po kroku i ograniczenia darmowych planów:
[docs/hosting.md](docs/hosting.md).

## Autorzy

- Daniil Stavytskyi / numer albumu: 102342;
- Tsimafei Zelianeuski / numer albumu: 102338;
- Dzmitry Marchuk / numer albumu: 102340;
- Prowadzący: Fabian Bogusławski.
