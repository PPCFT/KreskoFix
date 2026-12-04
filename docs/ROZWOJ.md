# Dla programistów

## Struktura repozytorium

```
├── kreskofix.py        aplikacja: okno (tkinter), tryb --cli, przetwarzanie wsadowe, raport
├── barcode_repair.py       silnik: odczyt, wykrywanie, prostowanie, naprawa 1D, generowanie kodów
├── dm_codec.py             Data Matrix: rozmiary, Reed–Solomon, rozmieszczenie bitów, (de)kodowanie treści
├── dm_repair.py            Data Matrix: wykrywanie na zdjęciu, siatka, pewność modułów, naprawa
├── app_info.py             nazwa, wersja, autor, licencja
├── tests/                  testy jednostkowe (pytest)
│   ├── helpers.py          generator syntetycznie uszkodzonych zdjęć
│   ├── test_tables.py      tablice Code 39/128 a implementacja referencyjna zxing-cpp
│   ├── test_checksums.py   VIN, mod 103, dekodowanie tekstu Code 128
│   ├── test_primitives.py  funkcje pomocnicze, generator kodów
│   ├── test_formats.py     odczyt 12 formatów (QR, Data Matrix, Aztec, PDF417, EAN…)
│   ├── test_repair.py      naprawa mocno uszkodzonych kodów, brak fałszywych „naprawionych”
│   ├── test_datamatrix.py  Data Matrix: RS, wszystkie rozmiary vs zxing, tryby treści, naprawa
│   └── test_app.py         wybór plików/folderów, raport CSV, --cli, podgląd
├── tools/benchmark.py      pomiar skuteczności 1D na N losowych uszkodzonych kodach
├── tools/benchmark_dm.py   pomiar skuteczności Data Matrix (smuga 10–40% wysokości)
├── tools/make_examples.py  generuje syntetyczne zdjęcia przykładowe (repozytorium nie zawiera zdjęć)
├── tools/check_version.py  kontrola spójności wersji (app_info, version_info, CHANGELOG, tag)
├── tools/release_notes.py  opis wydania i CZYTAJ_MNIE.txt do paczki ZIP
├── .github/workflows/      GitHub Actions: testy.yml (testy), wydanie.yml (budowa .exe i wydanie)
├── docs/                   dokumentacja
├── build.bat               budowanie przenośnego KreskoFix.exe
├── version_info.txt        metadane pliku .exe (autor, wersja)
├── requirements.txt        zależności programu
└── requirements-dev.txt    zależności do testów i budowania
```

## Środowisko

```bash
python -m venv .venv
.venv\Scripts\activate            # Linux/macOS: source .venv/bin/activate
pip install -r requirements-dev.txt
```

## Testy

```bash
python -m pytest -q               # wszystkie testy (ok. 2 min)
python -m pytest -q -k "not repair"   # szybkie testy (kilka sekund)
python tools/benchmark.py 100     # benchmark skuteczności (harsh)
python tools/benchmark.py 100 band
python tools/benchmark_dm.py 20   # benchmark Data Matrix
python tools/make_examples.py     # przykładowe zdjęcia do folderu przyklady/
```

Testy są deterministyczne (stałe ziarna losowania) i nie wymagają plików zewnętrznych.
Wyniki opisuje [TESTY.md](TESTY.md).

**Zasada, której pilnują testy:** status `naprawiony` nigdy nie może oznaczać błędnej treści
(`test_never_wrong_when_marked_repaired`). Zmiany progów w silniku należy zawsze sprawdzać tym
testem i benchmarkiem.

## Budowanie wersji przenośnej

```bat
build.bat
```
Wynik: `dist\KreskoFix.exe` (jeden plik, ok. 80 MB, Python i biblioteki w środku).
Metadane pliku (autor, wersja, opis) pochodzą z `version_info.txt`. Przy zmianie wersji zaktualizuj
`app_info.py`, `version_info.txt` i `CHANGELOG.md`.

## Ciągła integracja (GitHub Actions)

| Workflow | Kiedy | Co robi |
|---|---|---|
| `.github/workflows/testy.yml` | każdy push do `main`, pull request, ręcznie | `pytest` na Windows (Python 3.13) i Linux (3.13 oraz 3.10 – najstarsza obsługiwana), kontrola spójności wersji |
| `.github/workflows/wydanie.yml` | tag `v*`, ręcznie | testy → budowa `KreskoFix.exe` (PyInstaller) → test gotowego `.exe` na przykładach → ZIP + `SHA256SUMS.txt` → wydanie na GitHubie (przy tagu) albo artefakt do pobrania (ręcznie) |

### Jak wydać nową wersję
1. Zmień numer w `app_info.py` i `version_info.txt` (cztery miejsca), dopisz sekcję
   `## X.Y.Z – data` w `CHANGELOG.md`.
2. Sprawdź: `python tools/check_version.py vX.Y.Z`.
3. Commit, potem tag i wysłanie:
   ```bash
   git tag -a vX.Y.Z -m "KreskoFix X.Y.Z"
   git push origin main vX.Y.Z
   ```
4. GitHub Actions zbuduje plik `.exe` i utworzy wydanie z opisem z `CHANGELOG.md`
   (`tools/release_notes.py`). Jeśli wydanie dla tagu już istnieje, pliki zostaną do niego dołączone.

Lokalnie plik `.exe` można zbudować przez `build.bat` (te same parametry PyInstallera).

## Publikacja na GitHubie

1. Utwórz repozytorium i wypchnij kod (`dist/`, `build/`, `przyklady/` i wszystkie obrazy są w
   `.gitignore` – repozytorium celowo nie zawiera zdjęć ani danych zewnętrznych).
2. Zbuduj `KreskoFix.exe` i dołącz go do wydania w zakładce **Releases** (tag np. `v2.1.0`).
3. Opcjonalnie: GitHub Actions z `pytest` na `windows-latest` przy każdym pull requeście.

## API silnika (użycie we własnym kodzie)

```python
import barcode_repair as br

rgb = br.load_image('etykieta.jpg')           # numpy RGB, z uwzględnieniem EXIF
found = br.process(rgb)                       # lista Found (tryb 'odzyskiwanie')
quick = br.process(rgb, mode='szybki')        # tylko czytelne kody, ok. 0,5 s
info = {}
found = br.process(rgb, time_limit=30, info=info)   # info['przerwano'] – czy limit przerwał pracę
for f in found:
    print(f.format, f.text, f.status, f.notes)
    if f.symbols:                             # odtworzony kod 1D
        br.generate(f.format, f.symbols, label=f.text).save('kod.png')

found = br.process(rgb, known=('AB1234567',)) # znane fragmenty treści pomagają w Data Matrix
fixed = br.paste_codes(rgb, found)            # zdjęcie z wklejonymi kodami
preview = br.annotate(rgb, found)             # zdjęcie z ramkami
```

Przetwarzanie wielu zdjęć (warstwa aplikacji, `kreskofix.py`):

```python
import kreskofix as app

rows = app.run_batch(['D:/Etykiety'], 'D:/Wyniki', dict(tryb='auto'),   # 'szybki' | 'auto' | 'odzyskiwanie'
                     workers=None,                                     # None = automatycznie, 1 = po kolei
                     on_rows=lambda plik, wiersze, ostateczne: ...)    # w trybie Auto dwa razy na zdjęcie
```

Zdjęcia są przetwarzane w osobnych procesach (`ProcessPoolExecutor`); każdy proces dostaje część
wątków odczytu (`br.set_threads`). Gdy procesów nie da się uruchomić, `run_batch` przechodzi na
przetwarzanie po kolei. W wersji `.exe` wymaga to `multiprocessing.freeze_support()` (jest w
`kreskofix.py`).

Pola `Found`: `format`, `text`, `status` (`czytelny`/`naprawiony`/`częściowy`), `notes`,
`unsure` (indeksy niepewnych znaków), `alts` (alternatywy dla każdej pozycji, Code 39),
`polygon` (4 punkty w układzie zdjęcia), `symbols` (symbole do wygenerowania kodu 1D),
`matrix` (odtworzona macierz Data Matrix, `True` = ciemny moduł), `homography` (siatka → zdjęcie).

Samodzielne użycie modułów Data Matrix:

```python
import dm_codec as dc, dm_repair as dr
matrix, size, codewords = dc.encode('SN 123456')        # generowanie symbolu
results = dr.find_and_repair(gray, known=('SN',))         # gray: numpy uint8
dr.render(results[0].matrix, label=results[0].text).save('dm.png')
```

## Jak dodać naprawę kolejnej symboliki

1. Utwórz klasę na wzór `Code39`/`Code128` z metodami `candidates`, `tol`, `decode`, `_walk`,
   `_finish` i atrybutem `start_syms`.
2. Dodaj ją do pętli w `repair_crop` i obsługę w `generate`.
3. Dodaj testy tablicy (porównanie z zxing-cpp) i naprawy (`helpers.damaged_photo`).

## Wkład w projekt

Zgłoszenia błędów i pull requesty są mile widziane. Przy zgłoszeniu błędnego odczytu dołącz zdjęcie
z zamazanymi danymi wrażliwymi (VIN, numery seryjne), jeśli to możliwe, albo opisz uszkodzenie.
Kod: PEP 8, maks. 120 znaków w linii, komentarze po polsku.
