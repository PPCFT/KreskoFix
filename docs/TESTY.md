# Testy i skuteczność

## Testy jednostkowe

```bash
python -m pytest -q
```

Wynik po etapie 4 (nowy wygląd okna): **229 testów zaliczonych**, 4 pominięte (razem 233),
czas ok. 2,5 min.
Pominięte są porównania znaków `$ / + %` Code 39 z zxing-cpp, bo zxing koduje je w trybie Full ASCII.

| Plik | Liczba | Co sprawdza |
|---|---|---|
| `test_tables.py` | 52 | Tablice Code 39/128: struktura, unikalność, zgodność z implementacją referencyjną zxing-cpp (każdy znak Code 39, wszystkie 106 wzorców Code 128), odczyt kodów wygenerowanych przez zxing |
| `test_checksums.py` | 18 | Cyfra kontrolna VIN (przykłady poprawne i błędne), naprawa niepewnego znaku VIN-em, suma mod 103, dekodowanie zestawów A/B/C, SHIFT, FNC1 |
| `test_primitives.py` | 10 | Renderowanie szablonów, binaryzacja, ciągi pasów, model liniowy, grupowanie, generator kodów (+ weryfikacja zxing), nazwy formatów |
| `test_formats.py` | 16 | Odczyt 12 formatów (QR, Data Matrix, Aztec, PDF417, EAN-13/8, UPC-A, ITF, Code 93, Codabar, Code 128/39) na obróconych zdjęciach, kilka kodów na jednym zdjęciu, odwrócone kolory, gruby kod 1D pod kątem 50° i mały rozmyty QR na dużym zdjęciu z tłem |
| `test_repair.py` | 30 | Naprawa mocno uszkodzonych Code 39 i Code 128, **brak błędnych „naprawionych”** (12 losowych przypadków), VIN, obrót 45°, puste zdjęcie, wklejanie, brak „widm” w środku kodu, strefa ciszy |
| `test_datamatrix.py` | 60 | Data Matrix: ciało GF(256), Reed–Solomon z błędami i wymazaniami (200 losowych przypadków), przykład z ISO/IEC 16022, wszystkie 30 rozmiarów a zxing-cpp, tryby treści, ECI, GS1, dopełnienie, naprawa z wymazaniami, hipotezy dopełnienia i znanego fragmentu, odczyt częściowy, zdjęcia czyste i ze smugą, **brak błędnych „naprawionych”**, wklejanie |
| `test_modes.py` | 23 | Tryb szybki: wszystkie 12 formatów, gruby kod 1D pod kątem, mały rozmyty QR, kilka kodów na zdjęciu, **nigdy „naprawiony”** (4 przypadki), uszkodzony kod czytany dopiero w trybie odzyskiwania, czas na dużym zdjęciu bez kodów, `--tryb` i kolumny Tryb/Czas w raporcie |
| `test_speed.py` | 6 | Kody jeden nad drugim nie są sklejane w jeden obszar, profile wierszy (wersja wektorowa = wzorcowa), sito startu, zamalowanie odczytanych kodów, sito „L” Data Matrix, limit czasu (także `--limit-czasu`) |
| `test_gui.py` | 3 | Okno: lista zdjęć ze znacznikami statusów, zaznaczanie kilku wierszy, przełączanie motywu jasny/ciemny, odzyskiwanie kilku zaznaczonych zdjęć po trybie szybkim (wyniki i `raport.csv` ze wszystkich zdjęć), `run_batch` z gotową listą bez raportu. Pomijane bez ekranu (Linux w CI). |
| `test_batch.py` | 5 | Równolegle = po kolei (te same wyniki), tryb Auto (najpierw wszystkie wyniki szybkie, potem naprawa, raport z wynikami naprawy), przejście na pracę po kolei, gdy procesy nie działają, `--tryb auto`, `--procesy` |
| `test_app.py` | 10 | Wybór folderu, podfolderów, jednego i wielu plików (bez duplikatów, z pominięciem folderu wyników), raport CSV, pliki wynikowe, zatrzymanie, podgląd, `--cli`, dane autora |

## Szybkość trybów

```bash
python tools/benchmark_speed.py
```

Syntetyczne zdjęcia 2000×1500 px z tłem (bez prawdziwych danych), najlepszy z 3 pomiarów
(tryb szybki), komputer 32-wątkowy:

| Zdjęcie | Szybki | Odzyskiwanie |
|---|---|---|
| czytelny QR | 0,38 s (czytelny) | 1,47 s (czytelny) |
| czytelny Code 128 | 0,41 s (czytelny) | 1,47 s (czytelny) |
| Code 39 pod kątem 50° | 0,40 s (czytelny) | 1,52 s (czytelny) |
| mały rozmyty QR | 0,50 s (czytelny) | 2,26 s (czytelny) |
| uszkodzony Code 39 | 0,71 s (nie znaleziono) | 2,81 s (naprawiony) |
| bez kodów | 0,55 s | 1,46 s |

Na prawdziwych zdjęciach (2000×1500 px) tryb szybki zajmuje ok. 0,6 s. Tryb odzyskiwania po etapie 2:

| Zdjęcie | Przed | Po etapie 2 |
|---|---|---|
| 4 kody Code 39 (1 uszkodzony, naprawiony) | 26,4 s | 13,6 s |
| uszkodzony Data Matrix (odczyt częściowy) | 14,2 s | 14,1 s |
| QR | 11,9 s | 8,4 s |
| Code 39 pod kątem | 9,3 s | 6,8 s |

Folder 16 zdjęć (4 przykłady syntetyczne + po 4 kopie trzech zdjęć 2000×1500 px), komputer
32-wątkowy, z wiersza poleceń:

| Tryb | Po kolei (`--procesy 1`) | Naraz (`--procesy 6`) |
|---|---|---|
| odzyskiwanie | 157 s | **39 s** |
| szybki | 11,2 s | **4,3 s** |
| auto | – | **43 s** (wyniki szybkie po ok. 4 s) |

We wszystkich wariantach te same kody (28, w tym 7 naprawionych). Wersja `.exe` (tryb auto,
4 procesy): 56 s, te same wyniki.

Wyniki odczytu są identyczne. Skuteczność naprawy bez zmian: benchmark *harsh* 82% naprawionych
(40 przypadków, czas 107 s → 90 s), *band* 100% (56 s → 40 s), Data Matrix jak w tabeli niżej,
w żadnym wariancie błędny „naprawiony”.

## Benchmark skuteczności

```bash
python tools/benchmark.py 100 harsh
python tools/benchmark.py 50 band
```

Losowe treści (Code 39 i Code 128 po połowie), obrót ±20°, szum, 15 rys, rozmycie.

| Wariant uszkodzeń | Przypadki | Zwykły czytnik (zxing-cpp) | **Naprawione w pełni** | Treść poprawna, status „częściowy” | „Częściowy” z błędem (oznaczony do sprawdzenia) | Nie znaleziono | **Błędny „naprawiony”** |
|---|---|---|---|---|---|---|---|
| **band**: pas brudu przez środek kodu | 50 | 10% | **100%** | 0% | 0% | 0% | **0** |
| **harsh**: pas przez środek + brud u góry w jednym miejscu i u dołu w innym (żaden wiersz nie jest czysty na całej długości) | 100 | 0% | **85%** | 8% | 3% | 4% | **0** |

Wnioski:
- Gdy choć część wierszy kodu jest czysta na całej długości (*band*), program odtwarza wszystkie kody.
  Zwykły czytnik radzi sobie tylko z 1 na 10.
- W najcięższym wariancie 93% przypadków ma poprawną treść. Pozostałe są uczciwie oznaczone do
  sprawdzenia albo pominięte.
- W żadnym przypadku program nie nadał statusu „naprawiony” błędnej treści.

## Benchmark Data Matrix

```bash
python tools/benchmark_dm.py 20
```

Losowe treści (20 znaków), symbole kwadratowe i prostokątne, perspektywa, szum, rozmycie i
szara, niejednorodna smuga brudu przez środek symbolu (procent wysokości symbolu).

| Smuga | Przypadki | Zwykły czytnik (zxing-cpp) | **Naprawione** | Częściowe / brak | **Błędny „naprawiony”** |
|---|---|---|---|---|---|
| 10% | 20 | 20% | **100%** | 0% | **0** |
| 20% | 20 | 0% | **75%** | 25% | **0** |
| 30% | 20 | 0% | 15% | 85% | **0** |
| 40% | 20 | 0% | 0% | 100% | **0** |

Przy smudze 30–40% wysokości zniszczonych jest więcej bajtów, niż wynosi korekcja (dla tych
rozmiarów ok. 40% bajtów) – to granica matematyczna, nie słabość dopasowania. Wtedy pomagają
znane fragmenty treści, a w każdym razie program nie podaje błędnej treści jako pewnej.

## Prawdziwe zdjęcia

Program sprawdzano także na prawdziwych zdjęciach porysowanych etykiet (Code 39, Code 128,
Data Matrix). Te zdjęcia nie są i nie będą dołączane do repozytorium. W przypadkach, w których
zniszczenia przekraczały możliwości korekcji, program zwracał odczyt częściowy i nie podawał
żadnej treści jako pewnej.

## Przykłady do samodzielnego sprawdzenia

Repozytorium nie zawiera zdjęć. Syntetyczne przykłady (uszkodzony Code 39 z VIN, Code 128,
QR, Data Matrix ze smugą) generuje skrypt:
```
python tools/make_examples.py
python kreskofix.py --cli przyklady
```
