# Jaka będzie pogoda? · ZTP, laboratorium 4

Aplikacja pobiera prognozy NOAA GFS i ECMWF IFS, czyta pola GRIB2 przez ecCodes i udostępnia ich wartości przez REST API. Mapa Leaflet nakłada obraz PNG w Web Mercatorze (EPSG:3857) na podkład OpenStreetMap. Dla prognozy wiązkowej IFS można wyświetlić człon, średnią lub odchylenie standardowe.

## Uruchomienie przez Docker

W folderze `lab4` uruchom poniższe polecenia. Pierwsze budowanie obrazu kompiluje ecCodes 2.44.0 ze źródeł z obsługą JPEG2000 i CCSDS.

```sh
docker compose up --build -d
docker compose exec weather python -m weather.download
```

- [Mapa](http://127.0.0.1:8040/) udostępnia wybór modelu, startu i terminu prognozy, parametru oraz członu lub statystyki. Podkład i Leaflet są ładowane przez internet.
- [Swagger UI](http://127.0.0.1:8040/docs) pozwala wypróbować API. Najpierw pobierz katalog pól i skopiuj identyfikator wybranego pola.

Pobrane pliki zostają w `data/`. API wykrywa nowe pliki przy kolejnym odczycie katalogu. Aby skorzystać z własnych plików, umieść pliki `*.grib2` o regularnej siatce szerokość–długość geograficzna w `data/gfs/` lub `data/ifs/`. Katalog nadrzędny można zmienić przez `WEATHER_DATA_DIR`.

## Kompilacja natywna

W obu systemach skrypt `scripts/build-eccodes.sh` weryfikuje sumę archiwum źródłowego, buduje bibliotekę przez CMake i Ninja oraz instaluje ją w `.build/install`. Polecenia zakładają Python 3.12.

### Linux

Przykład dla systemu z pakietami Debiana.

```sh
sudo apt-get install build-essential cmake ninja-build git curl libaec-dev libopenjp2-7-dev python3-venv
sh scripts/build-eccodes.sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt

export ECCODES_DIR="$PWD/.build/install"
export LD_LIBRARY_PATH="$ECCODES_DIR/lib${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
export ECCODES_PYTHON_USE_FINDLIBS=1
export FINDLIBS_DISABLE_PACKAGE=1

.venv/bin/python -m eccodes selfcheck
.venv/bin/python -m weather.download
.venv/bin/python -m uvicorn weather.api:app --port 8040
```

### Windows

Otwórz terminal [MSYS2 UCRT64](https://www.msys2.org/) i przejdź do folderu `lab4`. W poniższych poleceniach `python.exe` oznacza dostępny w terminalu 64-bitowy CPython 3.12. Można też podać pełną ścieżkę do niego.

Kompilacja pod Windows instaluje bibliotekę DLL oraz definicje i próbki GRIB. Sprawdzenie biblioteki wykonuje polecenie `python -m eccodes selfcheck`. Pliki GRIB2 o rozmiarze 2 GiB lub większym importuj na Linuksie lub podziel na mniejsze pliki na granicach komunikatów, ponieważ ecCodes skompilowany przez MinGW używa 32-bitowego typu przesunięcia w pliku.

```sh
pacman -Syu
pacman -S --needed git curl mingw-w64-ucrt-x86_64-{gcc,cmake,ninja,openjpeg2,libaec}
python.exe -m venv .venv
.venv/Scripts/python.exe -m pip install -r requirements.txt
PYTHON=.venv/Scripts/python.exe sh scripts/build-eccodes.sh

export PATH="$PWD/.build/install/bin:$PATH"
export ECCODES_PYTHON_USE_FINDLIBS=1
export FINDLIBS_DISABLE_PACKAGE=1
export ECCODES_DEFINITION_PATH="$(cygpath -w "$PWD/.build/install/share/eccodes/definitions")"

.venv/Scripts/python.exe -m eccodes selfcheck
.venv/Scripts/python.exe -m weather.download
.venv/Scripts/python.exe -m uvicorn weather.api:app --port 8040
```

## Dane demonstracyjne

Pobieranie domyślnie szuka wspólnego przebiegu GFS, IFS i IFS ENS w ostatnich ośmiu cyklach UTC. Dla kroku +24 h pobiera temperaturę na 2 m i ciśnienie na poziomie morza z obu prognoz deterministycznych oraz temperaturę na 2 m dla członów ENS 1–3. NOAA zwraca podzbiór dla Europy Środkowej, a ECMWF zwraca pola globalne 0,25° wybrane z plików indeksu za pomocą żądań HTTP Range. Lista `--members` może zawierać dowolne numery od 1 do 50. Pusta lista pomija wiązkę.

```sh
docker compose exec weather python -m weather.download --help
docker compose exec weather python -m weather.download --step 48 --members 1 2 3 4 5
```

Na mapie wybierz **ECMWF IFS → Temperatura na 2 m** i zmień człon na **Średnia** lub **Odchylenie standardowe**. Wynik jest liczony z dostępnych członów dla danego modelu, cyklu, terminu, parametru, poziomu i przedziału prognozy. Dla średniej wystarczy jedna obecna wartość w punkcie siatki, a odchylenie populacyjne wymaga co najmniej dwóch. Przyciskiem **Pokaż prognozę w widoku mapy** można pobrać obraz dla aktualnego obszaru mapy.

## API

| Metoda i ścieżka | Wynik |
| --- | --- |
| `GET /api/fields?model=ifs&parameter=2t` | Katalog pól z identyfikatorem, startem i terminem prognozy, parametrem, poziomem, jednostką i numerem członu. Oba filtry są opcjonalne. |
| `GET /api/fields/{id}/values` | Współrzędne i macierz wartości w jednostce GRIB. Wiersze biegną z północy na południe, kolumny z zachodu na wschód. Braki mają wartość `null`. |
| `GET /api/fields/{id}/map.png` | PNG w EPSG:3857. Nagłówki `X-Scale-Min`, `X-Scale-Max` i `X-Scale-Unit` opisują legendę. Parametr `size` steruje długością dłuższego boku. |

Odczyt wartości i PNG przyjmują `product=member|mean|spread` oraz granice `west`, `south`, `east`, `north` w stopniach. Przy braku granic używają obszaru 8–28°E, 45–58°N. PNG odtwarza wartość najbliższego punktu siatki po odwrotnym przeliczeniu szerokości geograficznej każdego wiersza obrazu. Poza zasięgiem prognozy piksele są przezroczyste. Dla temperatury obraz używa stopni Celsjusza, a dla ciśnienia hektopaskali. PNG przyjmuje szerokości do ±85,05112878°. Dla obszaru po obu stronach południka 180° wyślij dwa żądania.

## Kod i testy

- `domain.py` modeluje przebieg, parametr, pole, siatkę i wiązkę. `grib.py` indeksuje komunikaty i dekoduje wybrane pola.
- `download.py` pobiera dane. `mercator.py` odpowiada za próbkowanie i PNG. `api.py` udostępnia operacje obu warstw odczytu, a `static/` zawiera interfejs mapowy.
- `python -m unittest discover -s tests -v` sprawdza odczyt wielu pól z jednego komunikatu GRIB2, statystyki z brakami, odwrotną transformację Mercatora i przezroczystość przy południku 180°.

## Źródła danych i dokumentacja

[NOAA NOMADS](https://nomads.ncep.noaa.gov/gribfilter.php?ds=gfs_0p25), [ECMWF Open Data](https://www.ecmwf.int/en/forecasts/datasets/open-data), [ecCodes](https://sites.ecmwf.int/docs/eccodes/), [PROJ](https://proj.org/en/stable/operations/projections/merc.html), [Leaflet](https://leafletjs.com/reference.html).
