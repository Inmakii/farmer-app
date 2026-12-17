# Dokumentacja bazy danych – Farmer App

## 1. Cel bazy danych

Baza danych Farmer App służy do przechowywania informacji potrzebnych do zarządzania gospodarstwem rolnym. Głównymi użytkownikami systemu są właściciele i osoby zarządzające gospodarstwami. Każdy użytkownik może ewidencjonować własne pola, prowadzone na nich uprawy w kolejnych sezonach, wykonane prace polowe, opryski, zbiory, koszty oraz przychody. System przechowuje także słownik rodzajów upraw i zgłoszenia błędów użytkowników.

Model danych pozwala powiązać wszystkie zdarzenia produkcyjne z konkretną uprawą, polem i właścicielem. Stanowi to podstawę do późniejszego tworzenia zestawień kosztów, przychodów i rentowności gospodarstwa.

## 2. Zastosowane technologie

- Python 3.14.6;
- Django 6.0.7;
- MySQL Server 8.0.46;
- MySQL Workbench do modelowania, administracji, eksportu i importu danych;
- mysqlclient 2.2.8 jako sterownik MySQL dla Django;
- python-dotenv 1.2.3 do wczytywania konfiguracji z pliku `.env`.

Aplikacja obsługuje wyłącznie MySQL; ten sam silnik jest używany lokalnie, w testach i na środowisku wdrożeniowym.

Pozostałe przypięte zależności to: asgiref 3.12.1, sqlparse 0.6.0 i tzdata 2026.3. Dokładny zestaw znajduje się w pliku [`requirements.txt`](../requirements.txt).

## 3. Diagram ERD

![Diagram ERD](diagrams/erd_farmer_app.png)

Oznaczenia na diagramie:

- **PK (Primary Key)** – klucz główny jednoznacznie identyfikujący rekord; w tabelach aplikacji jest to automatycznie generowane pole `id`;
- **FK (Foreign Key)** – klucz obcy wskazujący rekord w innej tabeli, np. `owner_id` wskazuje `auth_user.id`;
- **UNIQUE** – wartość albo zestaw wartości nie może się powtarzać;
- **1:N** – jednemu rekordowi po stronie „1” może odpowiadać wiele rekordów po stronie „N”, natomiast każdy rekord po stronie „N” wskazuje dokładnie jeden rekord nadrzędny.

Diagram przedstawia tabele i relacje wynikające z modelu Django. Szczegółowe, nazwane ograniczenia `CHECK` i złożone ograniczenia `UNIQUE` są zdefiniowane w migracjach `0001_initial` i `0002_harvest_disposition_and_more` i opisane w dalszych sekcjach.

Diagram, model `diagrams/farmer_db_model.mwb` i eksport `database/farmer_db_schema.sql` są zgodne z aktualną strukturą bazy (migracje `core` 0001–0005). Wynik weryfikacji i procedurę aktualizacji w MySQL Workbench opisuje [raport weryfikacji](database/weryfikacja_mysql_workbench.md).

## 4. Opis tabel

W kolumnie „Wymagane” słowo „Nie” oznacza, że model dopuszcza `NULL` albo pustą wartość (`blank=True`). Pola tekstowe z `blank=True` są w bazie zwykle `NOT NULL`, ale mogą zawierać pusty ciąg znaków. Wszystkie niewymienione jako opcjonalne pola są wymagane przez model. Wartości opisane jako „domyślnie …” ustawia Django przy tworzeniu obiektu. Kolumny w MySQL nie mają klauzuli `DEFAULT`, poza `DEFAULT NULL` dla kolumn dopuszczających `NULL`.

### 4.1. Tabela `auth_user`

Standardowa tabela użytkowników Django. Projekt korzysta z `settings.AUTH_USER_MODEL` i nie definiuje własnego modelu użytkownika.

| Nazwa pola | Typ danych | Wymagane | Klucz lub ograniczenie | Opis |
|---|---|---:|---|---|
| `id` | INT, auto increment | Tak | PK | Identyfikator użytkownika. |
| `password` | VARCHAR(128) | Tak | — | Skrót hasła wraz z informacją o algorytmie; nie jest to hasło jawne. |
| `last_login` | DATETIME(6) | Nie | NULL | Data i czas ostatniego logowania. |
| `is_superuser` | BOOLEAN / TINYINT(1) | Tak | — | Informacja o pełnych uprawnieniach użytkownika. |
| `username` | VARCHAR(150) | Tak | UNIQUE | Unikalna nazwa użytkownika. |
| `first_name` | VARCHAR(150) | Nie | pusty ciąg dozwolony | Imię. |
| `last_name` | VARCHAR(150) | Nie | pusty ciąg dozwolony | Nazwisko. |
| `email` | VARCHAR(254) | Nie | pusty ciąg dozwolony | Adres e-mail. |
| `is_staff` | BOOLEAN / TINYINT(1) | Tak | — | Dostęp do panelu administracyjnego. |
| `is_active` | BOOLEAN / TINYINT(1) | Tak | — | Aktywność konta. |
| `date_joined` | DATETIME(6) | Tak | — | Data i czas utworzenia konta. |

Tabela `auth_user` ma również standardowe relacje Django z tabelami grup i uprawnień, które nie są częścią domenowego diagramu Farmer App.

### 4.2. Tabela `core_crop`

Słownik rodzajów upraw.

| Nazwa pola | Typ danych | Wymagane | Klucz lub ograniczenie | Opis |
|---|---|---:|---|---|
| `id` | BIGINT, auto increment | Tak | PK | Identyfikator rodzaju uprawy. |
| `name` | VARCHAR(100) | Tak | UNIQUE | Unikalna nazwa, np. „Pszenica”. |
| `category` | VARCHAR(10) | Tak | wybór Django, indeks; domyślnie `OTHER` | Grupa uprawy: `CEREALS`, `OILSEEDS`, `LEGUMES`, `ROOT`, `FODDER`, `VEGETABLES`, `FRUIT` lub `OTHER`; filtr list i raportów (migracja 0009). |
| `description` | LONGTEXT | Nie | pusty ciąg dozwolony | Opcjonalny opis rodzaju uprawy. |
| `created_at` | DATETIME(6) | Tak | `auto_now_add` | Data i czas utworzenia rekordu. |

Domyślne sortowanie: rosnąco według `name`.

### 4.3. Tabela `core_field`

Rejestr pól rolnych należących do użytkowników.

| Nazwa pola | Typ danych | Wymagane | Klucz lub ograniczenie | Opis |
|---|---|---:|---|---|
| `id` | BIGINT, auto increment | Tak | PK | Identyfikator pola. |
| `owner_id` | INT | Tak | FK → `auth_user.id`, CASCADE; UNIQUE z `name` | Właściciel pola. |
| `name` | VARCHAR(150) | Tak | UNIQUE z `owner_id` | Nazwa pola w ramach konta właściciela. |
| `area_ha` | DECIMAL(10,2) | Tak | CHECK `area_ha > 0` | Powierzchnia pola w hektarach. |
| `soil_type` | VARCHAR(10) | Tak | wybór Django | Kod gleby: `SANDY`, `CLAY`, `LOAMY`, `SILT`, `PEAT` lub `OTHER`. |
| `parcel_identifier` | VARCHAR(100) | Nie | pusty ciąg dozwolony | Identyfikator działki ewidencyjnej. |
| `location_method` | VARCHAR(10) | Tak | wybór Django | Metoda lokalizacji: `MAP` (punkt na mapie, współrzędne) albo `PARCEL`. Dawne `GPS` zamienia na `MAP` migracja 0008; dawne `ADDRESS` migracja 0009 zamienia na `MAP` lub `PARCEL`, a kolumnę `address` usuwa (dokładnego adresu pola nie przechowujemy). |
| `boundary` | JSON | Nie | NULL | Obrys pola na mapie: lista punktów `[szerokość, długość]` (działka z ULDK albo obrys narysowany ręcznie). |
| `latitude` | DECIMAL(9,6) | Nie | NULL; walidator −90…90 | Szerokość geograficzna. |
| `longitude` | DECIMAL(9,6) | Nie | NULL; walidator −180…180 | Długość geograficzna. |
| `description` | LONGTEXT | Nie | pusty ciąg dozwolony | Dodatkowy opis pola. |
| `created_at` | DATETIME(6) | Tak | `auto_now_add` | Data i czas utworzenia. |
| `updated_at` | DATETIME(6) | Tak | `auto_now` | Data i czas ostatniej aktualizacji. |

Ograniczenie `core_field_unique_owner_name` zapewnia unikalność pary (`owner_id`, `name`), a `core_field_area_ha_gt_zero` wymusza dodatnią powierzchnię. Domyślne sortowanie: według `name`.

### 4.4. Tabela `core_cultivation`

Uprawa konkretnego rodzaju prowadzona na konkretnym polu w danym sezonie.

| Nazwa pola | Typ danych | Wymagane | Klucz lub ograniczenie | Opis |
|---|---|---:|---|---|
| `id` | BIGINT, auto increment | Tak | PK | Identyfikator uprawy sezonowej. |
| `field_id` | BIGINT | Tak | FK → `core_field.id`, CASCADE; część UNIQUE | Pole, na którym prowadzona jest uprawa. |
| `crop_id` | BIGINT | Tak | FK → `core_crop.id`, PROTECT; część UNIQUE | Rodzaj uprawy. |
| `season_year` | SMALLINT UNSIGNED | Tak | walidatory 1980…2100; część UNIQUE | Rok sezonu. |
| `status` | VARCHAR(10) | Tak | wybór Django | `PLANNED`, `ACTIVE` albo `COMPLETED`. |
| `sowing_date` | DATE | Nie | NULL | Data siewu. |
| `planned_harvest_date` | DATE | Nie | NULL; walidacja względem `sowing_date` | Planowana data zbioru. |
| `notes` | LONGTEXT | Nie | pusty ciąg dozwolony | Notatki dotyczące uprawy. |
| `created_at` | DATETIME(6) | Tak | `auto_now_add` | Data i czas utworzenia. |

Ograniczenie `core_cultivation_unique_field_crop_season` zapewnia unikalność trójki (`field_id`, `crop_id`, `season_year`). Domyślne sortowanie: malejąco po sezonie, następnie po nazwie pola i rodzaju uprawy.

### 4.5. Tabela `core_fieldwork`

Ewidencja prac wykonanych w ramach uprawy.

| Nazwa pola | Typ danych | Wymagane | Klucz lub ograniczenie | Opis |
|---|---|---:|---|---|
| `id` | BIGINT, auto increment | Tak | PK | Identyfikator pracy. |
| `cultivation_id` | BIGINT | Tak | FK → `core_cultivation.id`, CASCADE | Uprawa, której dotyczy praca. |
| `work_type` | VARCHAR(12) | Tak | wybór Django | `PLOWING`, `SOWING`, `FERTILIZING`, `WATERING`, `WEEDING` lub `OTHER`. |
| `work_date` | DATE | Tak | — | Data wykonania pracy. |
| `cost` | DECIMAL(12,2) | Tak | domyślnie 0; CHECK `cost >= 0` | Koszt pracy. |
| `description` | LONGTEXT | Nie | pusty ciąg dozwolony | Opis wykonanej pracy. |
| `created_at` | DATETIME(6) | Tak | `auto_now_add` | Data i czas utworzenia. |

Constraint bazodanowy ma nazwę `core_fieldwork_cost_gte_zero`. Domyślne sortowanie: od najnowszej daty pracy i utworzenia.

### 4.6. Tabela `core_spraying`

Ewidencja oprysków wykonanych dla uprawy.

| Nazwa pola | Typ danych | Wymagane | Klucz lub ograniczenie | Opis |
|---|---|---:|---|---|
| `id` | BIGINT, auto increment | Tak | PK | Identyfikator oprysku. |
| `cultivation_id` | BIGINT | Tak | FK → `core_cultivation.id`, CASCADE | Uprawa, której dotyczy oprysk. |
| `spraying_date` | DATE | Tak | — | Data wykonania oprysku. |
| `product_name` | VARCHAR(150) | Tak | — | Nazwa zastosowanego preparatu. |
| `quantity` | DECIMAL(10,2) | Tak | CHECK `quantity > 0` | Ilość preparatu. |
| `unit` | VARCHAR(2) | Tak | wybór Django | Jednostka: `L`, `ML`, `KG` albo `G`. |
| `cost` | DECIMAL(12,2) | Tak | domyślnie 0; CHECK `cost >= 0` | Koszt oprysku. |
| `description` | LONGTEXT | Nie | pusty ciąg dozwolony | Dodatkowy opis. |
| `created_at` | DATETIME(6) | Tak | `auto_now_add` | Data i czas utworzenia. |

Constrainty bazodanowe: `core_spraying_quantity_gt_zero` i `core_spraying_cost_gte_zero`. Domyślne sortowanie: od najnowszej daty oprysku i utworzenia.

### 4.7. Tabela `core_harvest`

Ewidencja zbiorów, przychodów i kosztów zbioru.

| Nazwa pola | Typ danych | Wymagane | Klucz lub ograniczenie | Opis |
|---|---|---:|---|---|
| `id` | BIGINT, auto increment | Tak | PK | Identyfikator zbioru. |
| `cultivation_id` | BIGINT | Tak | FK → `core_cultivation.id`, CASCADE | Uprawa, z której pochodzi zbiór. |
| `harvest_date` | DATE | Tak | — | Data zbioru. |
| `quantity` | DECIMAL(12,2) | Tak | CHECK `quantity > 0` | Zebrana ilość. |
| `unit` | VARCHAR(2) | Tak | wybór Django | Jednostka: `KG` albo `T`. |
| `disposition` | VARCHAR(10) | Tak | domyślnie `SOLD`; wybór Django | Przeznaczenie zbioru: sprzedaż (`SOLD`), magazyn (`STORED`) albo strata/utylizacja (`DISCARDED`). |
| `revenue` | DECIMAL(12,2) | Tak | domyślnie 0; CHECK `revenue >= 0` | Przychód ze zbioru. |
| `harvest_cost` | DECIMAL(12,2) | Tak | domyślnie 0; CHECK `harvest_cost >= 0` | Koszt przeprowadzenia zbioru. |
| `notes` | LONGTEXT | Nie | pusty ciąg dozwolony | Notatki dotyczące zbioru. |
| `created_at` | DATETIME(6) | Tak | `auto_now_add` | Data i czas utworzenia. |

Constrainty bazodanowe: `core_harvest_quantity_gt_zero`, `core_harvest_revenue_gte_zero`, `core_harvest_cost_gte_zero` oraz `core_harvest_unsold_revenue_zero`. Ostatni z nich wymusza zerowy przychód dla zbioru pozostawionego w magazynie albo zutylizowanego. Właściwość modelu `profit` oblicza `revenue - harvest_cost`; nie jest osobną kolumną. Domyślne sortowanie: od najnowszej daty zbioru i utworzenia.

### 4.8. Tabela `core_errorreport`

Zgłoszenia problemów przekazywane przez użytkowników.

| Nazwa pola | Typ danych | Wymagane | Klucz lub ograniczenie | Opis |
|---|---|---:|---|---|
| `id` | BIGINT, auto increment | Tak | PK | Identyfikator zgłoszenia. |
| `user_id` | INT | Tak | FK → `auth_user.id`, CASCADE | Autor zgłoszenia. |
| `category` | VARCHAR(10) | Tak | wybór Django | `TECHNICAL`, `DATA`, `INTERFACE` albo `OTHER`. |
| `description` | LONGTEXT | Tak | — | Treść zgłoszenia. |
| `page` | VARCHAR(500) | Tak, może być pusty | — | Adres strony, z której wysłano zgłoszenie; uzupełniany przez aplikację. |
| `status` | VARCHAR(11) | Tak | wybór Django | `NEW`, `IN_PROGRESS` albo `RESOLVED`. |
| `created_at` | DATETIME(6) | Tak | `auto_now_add` | Data i czas utworzenia. |
| `updated_at` | DATETIME(6) | Tak | `auto_now` | Data i czas ostatniej aktualizacji. |

Domyślne sortowanie: od najnowszego zgłoszenia.

### 4.9. Tabela `core_errorreportattachment`

Zrzuty ekranu i pliki PDF dołączone do zgłoszeń błędów. Sam plik leży na dysku serwera
w katalogu `media/error_reports/<id zgłoszenia>/` pod losową nazwą; w bazie jest tylko ścieżka
i metadane. Plik otrzymuje wyłącznie autor zgłoszenia albo administrator z prawem podglądu zgłoszeń.

| Nazwa pola | Typ danych | Wymagane | Klucz lub ograniczenie | Opis |
|---|---|---:|---|---|
| `id` | BIGINT, auto increment | Tak | PK | Identyfikator załącznika. |
| `report_id` | BIGINT | Tak | FK → `core_errorreport.id`, CASCADE | Zgłoszenie, do którego należy plik. |
| `file` | VARCHAR(255) | Tak | — | Ścieżka pliku względem `MEDIA_ROOT` (losowa nazwa). |
| `original_name` | VARCHAR(255) | Tak | — | Nazwa pliku podana przez użytkownika, używana przy pobieraniu. |
| `content_type` | VARCHAR(50) | Tak | — | Typ pliku: PNG, JPEG, WebP, GIF albo PDF. |
| `size` | INT UNSIGNED | Tak | `CHECK (size >= 0)` | Rozmiar w bajtach. |
| `created_at` | DATETIME(6) | Tak | `auto_now_add` | Data dodania. |

Domyślne sortowanie: od najstarszego załącznika. Usunięcie rekordu (także kaskadowe, razem
ze zgłoszeniem lub użytkownikiem) usuwa również plik z dysku.

## 5. Relacje

| Model i pole | Relacja | Usuwanie | `related_name` | Znaczenie |
|---|---|---|---|---|
| `Field.owner` | `auth_user` 1:N `core_field` | CASCADE | `fields` | Usunięcie użytkownika usuwa jego pola. |
| `ErrorReport.user` | `auth_user` 1:N `core_errorreport` | CASCADE | `error_reports` | Usunięcie użytkownika usuwa jego zgłoszenia. |
| `ErrorReportAttachment.report` | `core_errorreport` 1:N `core_errorreportattachment` | CASCADE | `attachments` | Usunięcie zgłoszenia usuwa jego załączniki i pliki. |
| `Cultivation.field` | `core_field` 1:N `core_cultivation` | CASCADE | `cultivations` | Usunięcie pola usuwa prowadzone na nim uprawy. |
| `Cultivation.crop` | `core_crop` 1:N `core_cultivation` | PROTECT | `cultivations` | Nie można usunąć rodzaju uprawy używanego przez uprawę sezonową. |
| `FieldWork.cultivation` | `core_cultivation` 1:N `core_fieldwork` | CASCADE | `works` | Usunięcie uprawy usuwa jej prace. |
| `Spraying.cultivation` | `core_cultivation` 1:N `core_spraying` | CASCADE | `sprayings` | Usunięcie uprawy usuwa jej opryski. |
| `Harvest.cultivation` | `core_cultivation` 1:N `core_harvest` | CASCADE | `harvests` | Usunięcie uprawy usuwa jej zbiory. |

## 6. Integralność i walidacja danych

Integralność jest realizowana na dwóch poziomach:

1. **Walidacja Django** działa m.in. podczas obsługi formularzy oraz po jawnym wywołaniu `full_clean()`. Zwykłe `save()` nie uruchamia automatycznie pełnej walidacji modelu.
2. **Ograniczenia bazy danych** są zapisane w migracjach `0001_initial` i `0002_harvest_disposition_and_more` i egzekwowane bezpośrednio przez MySQL, niezależnie od sposobu zapisu rekordu.

Zastosowane reguły:

- `Field.area_ha` ma walidator minimum `0.01` oraz bazodanowy CHECK `area_ha > 0`;
- koszty `FieldWork.cost`, `Spraying.cost`, `Harvest.harvest_cost` i przychód `Harvest.revenue` mają walidatory minimum `0` oraz odpowiednie constrainty `>= 0`;
- ilości `Spraying.quantity` i `Harvest.quantity` mają walidatory minimum `0.01` oraz constrainty `> 0`;
- `Harvest.revenue` musi wynosić `0`, gdy przeznaczeniem zbioru jest magazyn albo strata/utylizacja;
- `latitude` ma walidatory od −90 do 90, a `longitude` od −180 do 180; migracje nie definiują dla nich osobnych constraintów CHECK, dlatego jest to walidacja warstwy Django;
- para (`owner`, `name`) w `Field` jest unikalna dzięki `core_field_unique_owner_name`;
- trójka (`field`, `crop`, `season_year`) w `Cultivation` jest unikalna dzięki `core_cultivation_unique_field_crop_season`;
- rok sezonu ma walidatory od 1980 do 2100;
- `Cultivation.clean()` odrzuca planowaną datę zbioru wcześniejszą od daty siewu; migracje nie zawierają constraintu dat, więc zapis omijający walidację Django nie jest przez bazę chroniony przed taką kolejnością;
- wartości `TextChoices` są sprawdzane przez Django, ale w migracjach nie ma dla nich osobnych constraintów CHECK;
- `Crop` używany przez `Cultivation` jest chroniony przez `on_delete=PROTECT`.

MySQL 8.0.46 egzekwuje nazwane ograniczenia CHECK utworzone przez migracje. Klucze obce i ograniczenia UNIQUE są także wykonywane bezpośrednio przez silnik bazy.

### Indeksy

Migracja `0001_initial` tworzy indeksy wynikające z kluczy głównych, kluczy obcych i ograniczeń unikalności. Obejmuje to m.in. unikalny indeks `core_crop.name`, unikalną parę (`owner_id`, `name`) pola oraz unikalną trójkę (`field_id`, `crop_id`, `season_year`) uprawy. Django/MySQL indeksuje także kolumny ForeignKey: `owner_id`, `user_id`, `field_id`, `crop_id` i `cultivation_id`. Modele nie deklarują dodatkowych indeksów przez `Meta.indexes`.

## 7. Bezpieczeństwo

- Django przechowuje hasła jako bezpieczne skróty utworzone przez skonfigurowane mechanizmy haszowania, a nie jako tekst jawny.
- Aplikacja powinna łączyć się z MySQL jako dedykowany użytkownik `farmer_app_user`, nie jako administracyjne konto `root`.
- `SECRET_KEY`, tryb debugowania, `ALLOWED_HOSTS` i dane dostępowe do MySQL są pobierane ze zmiennych środowiskowych ładowanych przez `python-dotenv`. Brak `DJANGO_SECRET_KEY` zatrzymuje uruchomienie czytelnym błędem konfiguracyjnym.
- Lokalny `.env` jest ignorowany przez Git. Repozytorium zawiera wyłącznie `.env.example` z wartościami przykładowymi.
- Prywatne widoki wymagają logowania. Querysety pól, upraw, prac, oprysków, zbiorów, raportów i zgłoszeń są ograniczone do `request.user`; próba otwarcia cudzego obiektu zwraca 404. Querysety relacji w formularzach również obejmują tylko dane właściciela.
- Formularze modyfikujące dane używają ochrony CSRF. Wylogowanie i właściwe usuwanie rekordów następuje przez POST; GET wyświetla co najwyżej stronę potwierdzenia usunięcia.
- Rejestracja i zmiana hasła korzystają z walidatorów Django, a po zmianie hasła sesja jest bezpiecznie aktualizowana.
- W repozytorium nie należy umieszczać prawdziwych haseł, kluczy ani kopii produkcyjnego `.env`.
- W środowisku produkcyjnym `DJANGO_DEBUG` powinno mieć wartość `False`, a `DJANGO_SECRET_KEY` powinien być długą, losową wartością.

## 8. Konfiguracja MySQL

Poniższe polecenia należy wykonać z konta administratora MySQL. Hasło jest wyłącznie przykładem i przed użyciem musi zostać zastąpione silnym hasłem, zapisanym tylko w lokalnym `.env`.

```sql
CREATE DATABASE farmer_db
    CHARACTER SET utf8mb4
    COLLATE utf8mb4_unicode_ci;

CREATE USER 'farmer_app_user'@'localhost'
    IDENTIFIED BY 'change-me-strong-password';

GRANT ALL PRIVILEGES ON farmer_db.*
    TO 'farmer_app_user'@'localhost';

FLUSH PRIVILEGES;
```

Konfiguracja Django ustawia dla połączenia `OPTIONS = {"charset": "utf8mb4"}`. Jeżeli aplikacja i MySQL działają na różnych hostach, należy świadomie zmienić host konta i ograniczyć dostęp regułami sieciowymi.

## 9. Konfiguracja projektu

Polecenia dla PowerShell w systemie Windows:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
Copy-Item .env.example .env
```

Następnie należy uzupełnić lokalny `.env` właściwymi wartościami:

```dotenv
DJANGO_SECRET_KEY=change-me
DJANGO_DEBUG=True
DJANGO_ALLOWED_HOSTS=localhost,127.0.0.1,[::1]
DB_NAME=farmer_db
DB_USER=farmer_app_user
DB_PASSWORD=change-me
DB_HOST=localhost
DB_PORT=3306
```

Po utworzeniu bazy i użytkownika MySQL:

```powershell
python manage.py migrate
python manage.py createsuperuser
python manage.py seed_demo_data --username admin
python manage.py runserver --noreload
```

`seed_demo_data` wymaga, aby użytkownik wskazany przez `--username` już istniał. Komenda nie tworzy użytkownika ani hasła.

`DB_NAME`, `DB_USER` i `DB_PASSWORD` są wymagane — ich brak kończy start Django błędem `ImproperlyConfigured`. `DB_HOST` domyślnie ma wartość `localhost`, a `DB_PORT` — `3306`. `DJANGO_ALLOWED_HOSTS` zawiera nazwy hostów oddzielone przecinkami. W środowisku innym niż deweloperskie należy ustawić `DJANGO_DEBUG=False`, właściwe hosty oraz unikalny, losowy sekret.

## 10. Migracje

- `python manage.py makemigrations` analizuje zmiany modeli i tworzy nowe pliki migracji; nie zmienia jeszcze schematu bazy;
- `python manage.py migrate` wykonuje niewykonane migracje na aktualnie skonfigurowanej bazie;
- `python manage.py showmigrations` pokazuje listę migracji oraz oznacza wykonane pozycje symbolem `[X]`;
- `python manage.py sqlmigrate core 0001` wyświetla SQL, który Django planuje wykonać dla wskazanej migracji i bieżącego silnika bazy.

Aplikacja `core` ma pięć migracji, wykonywanych kolejno:

- `0001_initial` — tabele, klucze obce, indeksy oraz nazwane ograniczenia `CHECK` i `UNIQUE`;
- `0002_harvest_disposition_and_more` — kolumna `disposition` w `core_harvest` i ograniczenie `core_harvest_unsold_revenue_zero`;
- `0003_alter_cultivation_season_year` — walidatory roku sezonu 1980–2100, tylko na poziomie Django;
- `0004_english_verbose_names` — angielskie nazwy modeli i pól (`verbose_name`) oraz etykiety wyborów, tłumaczone przez `locale/`; nie generuje SQL i nie zmienia struktury tabel ani zapisanych wartości;
- `0005_error_report_page_and_attachments` — kolumna `page` w `core_errorreport` i tabela `core_errorreportattachment`.

Plików zastosowanych migracji (`core/migrations/0001_initial.py` – `0005_error_report_page_and_attachments.py`) nie należy edytować po zastosowaniu na współdzielonych bazach. Kolejne zmiany schematu powinny powstawać jako nowe migracje.

## 11. Dane demonstracyjne

Komenda:

```powershell
python manage.py seed_demo_data --username admin
```

pobiera istniejącego użytkownika (parametr `--username`, wymagany) i w jednej transakcji przygotowuje dane demonstracyjne dla wszystkich modeli:

- rodzaje upraw ze wspólnego katalogu: Pszenica, Kukurydza, Rzepak i Ziemniaki (istniejące są wykorzystywane bez zmian);
- trzy pola: `[DEMO] Pole Północne` (12,50 ha, gleba ilasta, punkt na mapie), `[DEMO] Pole Południowe` (8,75 ha, gleba piaszczysta, identyfikator działki) i `[DEMO] Pole przy lesie` (5,20 ha, gleba gliniasta, identyfikator działki);
- cztery uprawy: zakończone ziemniaki (2025) i pszenica (2026), aktywna kukurydza (2026) i planowany rzepak (2027);
- prace wszystkich rodzajów, opryski we wszystkich jednostkach (l, ml, kg, g) oraz zbiory sprzedane, pozostawione w magazynie i stracone;
- trzy zgłoszenia błędów o statusach: nowe, w trakcie, rozwiązane.

Zasady działania:

- każdy nowy obiekt przechodzi `full_clean()` przed zapisem. Błąd walidacji albo bazy wycofuje całą transakcję;
- rekord jest wyszukiwany po danych identyfikujących (np. pole: właściciel i nazwa; uprawa: pole, rodzaj i sezon; zbiór: uprawa, data i przeznaczenie). Jeśli istnieje i ma takie same wartości, zostaje wykorzystany ponownie. Jeśli ma inne wartości, komenda go nie zmienia, wypisuje ostrzeżenie i pomija go razem z zależnymi rekordami;
- komenda nie używa `update_or_create`, więc nie nadpisuje danych użytkownika;
- ponowne uruchomienie dla tego samego użytkownika nie tworzy duplikatów. Dla innego użytkownika powstaje jego własny zestaw danych;
- `--dry-run` wykonuje cały scenariusz z walidacją, wypisuje, co zostałoby utworzone lub wykorzystane, i wycofuje transakcję. Jedynym śladem w MySQL może być przesunięty licznik `AUTO_INCREMENT`;
- podsumowanie podaje dla każdego modelu faktyczne liczby rekordów utworzonych, wykorzystanych ponownie i pominiętych;
- dla nieistniejącego użytkownika komenda kończy się czytelnym błędem, nie tworzy konta ani żadnych danych.

## 12. Testowanie

Zestaw testów obejmuje modele i constrainty, rejestrację i uwierzytelnianie, profil i zmianę hasła, CRUD pól, upraw, prac, oprysków i zbiorów, raporty finansowe, zgłoszenia błędów oraz komendę demonstracyjną. Testy bezpieczeństwa sprawdzają wymaganie logowania, CSRF, odpowiedzi 404 dla cudzych danych, ograniczenie relacji przesyłanych przez POST, brak usuwania przez GET oraz izolację pełnego scenariusza gospodarstwa pomiędzy dwoma użytkownikami.

Testy są zebrane w osobnym pakiecie `core/tests/`. Obejmują również wydawanie,
odświeżanie i weryfikację tokenów JWT oraz dostęp do chronionego endpointu
`/api/auth/me/` za pomocą nagłówka `Authorization: Bearer <access>`.

Testy `seed_demo_data` sprawdzają poprawne wartości i liczby rekordów, brak duplikatów po dwukrotnym uruchomieniu oraz błąd dla nieistniejącego użytkownika.

Testy działają wyłącznie na MySQL, z tą samą konfiguracją `.env` co aplikacja:

```powershell
python manage.py check
python manage.py test
```

Django tworzy na tym samym serwerze MySQL tymczasową bazę `test_farmer_db` (kodowanie `utf8mb4`, porównywanie `utf8mb4_unicode_ci`), wykonuje na niej migracje i usuwa ją po zakończeniu testów. Zwykła baza `farmer_db` nie jest przy tym modyfikowana. Konto `farmer_app_user` musi mieć uprawnienia do bazy testowej:

```sql
GRANT ALL PRIVILEGES ON test_farmer_db.* TO 'farmer_app_user'@'localhost';
FLUSH PRIVILEGES;
```

## 13. Kopie zapasowe

W MySQL Workbench kopię logiczną można wykonać przez **Server → Data Export**:

1. wybrać schemat `farmer_db`;
2. zaznaczyć wymagane tabele lub cały schemat;
3. wybrać eksport do pojedynczego pliku SQL albo katalogu projektu eksportu;
4. zaznaczyć eksport struktury i danych;
5. uruchomić **Start Export** i bezpiecznie przechować wynik poza repozytorium.

Przywracanie wykonuje się przez **Server → Data Import/Restore**, wskazując plik lub katalog kopii, docelowy schemat i uruchamiając **Start Import**. Kopie należy regularnie testować, szyfrować i przechowywać w więcej niż jednej lokalizacji. Pliki backupu mogą zawierać dane wrażliwe i nie powinny trafiać do Git.

## 14. Raporty

Raporty nie są osobną tabelą. Serwis `core/services/reports.py` wylicza je przez Django ORM na podstawie rekordów prac, oprysków i zbiorów przypisanych do upraw:

```text
Koszty całkowite = koszty prac + koszty oprysków + koszty zbiorów
Zysk = przychody ze zbiorów - koszty całkowite
```

Właściwość `Harvest.profit` oblicza wyłącznie wynik pojedynczego zbioru jako `revenue - harvest_cost`. Raport gospodarstwa, pola lub uprawy uwzględnia koszty prac i oprysków. Każda kategoria jest agregowana osobnym zapytaniem, co zapobiega zwielokrotnianiu sum przez złączenia 1:N. Ilości zbiorów są normalizowane do kilogramów (`1 t = 1000 kg`) i raportowane łącznie oraz osobno jako sprzedane, przechowywane i zutylizowane. Ilości oprysków w różnych jednostkach nie są ze sobą sumowane.

## 15. Skalowalność

Skalowanie pionowe polega na zwiększeniu zasobów jednego serwera aplikacji lub MySQL, np. CPU, pamięci RAM i wydajności dysku. Jest proste operacyjnie, ale ma fizyczny i kosztowy limit.

Skalowanie poziome polega na uruchomieniu wielu instancji aplikacji za load balancerem oraz, w warstwie danych, stosowaniu replik odczytowych, podziału obciążenia i odpowiednio zaprojektowanej infrastruktury MySQL. Wymaga bezstanowej aplikacji, zewnętrznego przechowywania sesji/plików, monitoringu oraz planu spójności danych i kopii zapasowych.
