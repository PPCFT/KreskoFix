# Dane referencyjne i normy

## Normy, na których opiera się implementacja

| Temat | Dokument | Wykorzystanie |
|---|---|---|
| Code 39 | ISO/IEC 16388 | Tablica 43 znaków + `*`, struktura 9 elementów / 3 szerokie, suma mod 43 |
| Code 128 | ISO/IEC 15417 | Tablica 107 wzorców, zestawy A/B/C, SHIFT, FNC1, suma mod 103 |
| Data Matrix | ISO/IEC 16022 (ECC 200) | Tablica 30 rozmiarów, Reed–Solomon GF(256) z wielomianem 0x12D, przeplot bloków, rozmieszczenie bitów, tryby ASCII/C40/Text/X12/EDIFACT/Base256, dopełnienie 253-stanowe, randomizacja 255-stanowa |
| ECI | AIM ECI | Numery kodowań znaków (np. 4 = ISO-8859-2, 26 = UTF-8) |
| VIN | ISO 3779; [49 CFR 565.15](https://www.ecfr.gov/current/title-49/subtitle-B/chapter-V/part-565/subpart-B/section-565.15) | Cyfra kontrolna: wagi, transliteracja, mod 11, reszta 10 → `X` |

## Implementacja referencyjna

Testy porównują tablice i odczyty z niezależną biblioteką **zxing-cpp**:
- wzorzec każdego znaku Code 39 jest porównywany z kodem wygenerowanym przez zxing-cpp
  (`tests/test_tables.py::test_code39_pattern_matches_zxing`),
- każdy z 106 wzorców Code 128 renderowany przez program jest odczytywany przez zxing-cpp
  (`test_code128_all_symbols_roundtrip_zxing`),
- program odczytuje kody Code 128 wygenerowane przez zxing-cpp (`test_code128_read_zxing_generated`),
- odczyt 12 formatów (QR, Data Matrix, Aztec, PDF417, EAN, UPC, ITF, Code 93, Codabar, Code 39/128)
  sprawdza się na kodach wygenerowanych przez zxing-cpp (`tests/test_formats.py`),
- **Data Matrix** (`tests/test_datamatrix.py`):
  - przykład z normy ISO/IEC 16022: treść `123456` w symbolu 10×10 daje bajty danych
    `142 164 186` i bajty korekcji `114 25 5 88 102` (`test_reference_codeword_example`),
  - symbole wszystkich 30 rozmiarów generowane przez program są odczytywane przez zxing-cpp
    (sprawdza tablicę rozmiarów, Reed–Solomona, przeplot i rozmieszczenie bitów),
  - symbole generowane przez zxing-cpp w trybach C40, Text, X12, EDIFACT, Base256 + ECI są
    dekodowane przez program z identyczną treścią.

## Przykładowe numery VIN użyte w testach

| VIN | Uwagi |
|---|---|
| `1M8GDM9AXKP042788` | Cyfra kontrolna `X` (reszta 10) |
| `11111111111111111` | Klasyczny przykład testowy |
| `1HGBH41JXMN109186` | Powszechnie używany przykład |

> Testy celowo nie zawierają numerów VIN z prawdziwych pojazdów ani zdjęć prawdziwych etykiet.

## Publiczne zbiory zdjęć kodów kreskowych

Do dalszej oceny na prawdziwych zdjęciach. Przed użyciem sprawdź licencję każdego zbioru. Część jest
tylko do celów niekomercyjnych, a część wymaga rejestracji.

| Zbiór | Zawartość | Uwagi |
|---|---|---|
| [ArTe-Lab Medium Barcode 1D](https://artelab.dista.uninsubria.it/downloads/datasets/barcode/medium_barcode_1d/medium_barcode_1d.html) | Zdjęcia z telefonów, z autofokusem i bez | Rozmyte kody 1D, dobre do testów odporności |
| [ArTe-Lab Hough Barcode 1D](https://artelab.dista.uninsubria.it/downloads/datasets/barcode/hough_barcode_1d/hough_barcode_1d.html) | Zdjęcia kodów 1D pod różnymi kątami | Test wykrywania i prostowania |
| WWU Muenster Barcode Database | ok. 1 055 zdjęć, EAN-13/UPC-A | Licencja CC BY-NC-SA 4.0 |
| [BarBeR](https://ditto.ing.unimore.it/barber) ([publikacja ICPR 2024](https://iris.unimore.it/bitstream/11380/1377708/1/2024icpr_barber.pdf)) | 8 748 zdjęć z 12 zbiorów, adnotacje wielokątami | Wymaga konta |
| [barcode-datasets (zestawienie)](https://github.com/BenSouchet/barcode-datasets) | Lista zbiorów z licencjami | Punkt wyjścia do wyszukiwania |
| Próbki testowe zxing-cpp (`test/samples`, [kod źródłowy w Debianie](https://sources.debian.org/src/zxing-cpp/2.3.0-4/test/blackbox)) | Zestawy `code39-*`, `code128-*`, `qrcode-*` … | Zbiory „blackbox” używane do testów zxing |
| [Dynamsoft barcode test sheet](https://www.dynamsoft.com/barcode-test-sheet) | Zdjęcia rozmyte, pogniecione, niekompletne | Materiał producenta, nie benchmark naukowy |

Większość tych zbiorów zawiera **czytelne** kody (EAN/UPC). Nie ma publicznego zbioru zdjęć
porysowanych etykiet Code 39/128 z prawdziwą treścią, dlatego program jest oceniany głównie na
**generowanych syntetycznie uszkodzeniach** (`tests/helpers.py::damaged_photo`, `tools/benchmark.py`).
Uszkodzenia są dobrane tak, by żaden wiersz nie był czysty na całej długości kodu.

## Jak dodać własne zdjęcia referencyjne

1. Utwórz folder `samples_private/` (jest w `.gitignore`, więc nie trafi do repozytorium).
2. Nazwij pliki według treści, np. `I1HGBH41JXMN109186.jpg`.
3. Uruchom `python kreskofix.py --cli samples_private` i porównaj `raport.csv` z nazwami plików.
