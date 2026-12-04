# KreskoFix

[![Testy](https://github.com/PPCFT/KreskoFix/actions/workflows/testy.yml/badge.svg)](https://github.com/PPCFT/KreskoFix/actions/workflows/testy.yml)
[![Wydanie](https://img.shields.io/github/v/release/PPCFT/KreskoFix?label=wydanie)](https://github.com/PPCFT/KreskoFix/releases/latest)
[![Licencja: MIT](https://img.shields.io/badge/licencja-MIT-blue.svg)](LICENSE)

Program do odczytu kodów kreskowych i 2D ze zdjęć oraz do **odtwarzania uszkodzonych kodów
Code 39, Code 128 i Data Matrix**: porysowanych, zabrudzonych, przetartych, częściowo zerwanych etykiet.
Typowe zastosowanie to etykiety sterowników samochodowych, podzespołów i części, na których
zwykły czytnik nie radzi sobie z rysą przechodzącą przez środek kodu.

- **Autor:** Marcin Brzeziński
- **Licencja:** [MIT](LICENSE) (open source)
- **Platforma:** Windows 10/11 (wersja przenośna `.exe`), a ze źródeł także Linux i macOS
- **Wersja:** 2.1.0

## Możliwości

| | |
|---|---|
| **Trzy tryby** | **Szybki** – tylko czytelne kody, ok. 0,5 s na zdjęcie 2000×1500 px. **Auto** (domyślny) – najpierw szybkie wyniki wszystkich zdjęć, potem w tle naprawa. **Odzyskiwanie** – od razu pełna naprawa uszkodzonych kodów. |
| **Nowoczesne okno** | Motyw Windows 11 (jasny / ciemny wg systemu), kolorowe znaczniki statusów, duży podgląd, pasek stanu z postępem, liczbą kodów i czasem, skróty klawiszowe, odzyskiwanie kilku zaznaczonych zdjęć naraz. |
| **Szybkość** | Kilka zdjęć naraz na wszystkich rdzeniach procesora (folder 16 zdjęć: ok. 40 s zamiast 160 s). |
| **Odczyt** | Wszystkie popularne formaty: Code 39, Code 93, Code 128, EAN-8/13, UPC-A/E, ITF, Codabar, GS1 DataBar, QR Code, Micro QR, Data Matrix, Aztec, PDF417, MaxiCode i inne (silnik [zxing-cpp](https://github.com/zxing-cpp/zxing-cpp)). |
| **Naprawa 1D** | Code 39 i Code 128 z uszkodzeniami: rysy, brud, przetarcia, oderwane fragmenty etykiety. |
| **Naprawa Data Matrix** | Nieczytelne moduły są pomijane (wymazania), a brakujące bajty odtwarzane korekcją Reed–Solomona. Pomagają przewidywalne bajty dopełnienia i znane fragmenty treści (np. numer z nadruku). Gdy się nie da – odczyt częściowy z `?`. |
| **Kontrola** | Suma kontrolna Code 128 (mod 103), opcjonalna suma Code 39 (mod 43), cyfra kontrolna VIN (49 CFR 565 / ISO 3779), zapas korekcji Reed–Solomona w Data Matrix. |
| **Wejście** | Folder (opcjonalnie z podfolderami), jeden plik albo wiele plików. Formaty: JPG, PNG, WEBP, BMP, TIF. |
| **Wyniki** | Czyste kody PNG do druku, zdjęcie z wklejonym naprawionym kodem, podgląd z ramkami, raport CSV. |
| **Podgląd** | Zdjęcie widoczne w programie, z zaznaczonym wybranym kodem. |
| **Tryb wsadowy** | Wiersz poleceń (`--cli`) do skryptów i automatyzacji. |
| **Przenośność** | Jeden plik `.exe`, bez instalacji. |

## Jak to działa (w skrócie)

Kod kreskowy 1D zapisuje informację wyłącznie w **szerokościach** kresek i przerw. Ich wysokość
to tylko nadmiar, który ułatwia skanowanie. Jeśli rysa przecina środek kodu, ale u góry albo u dołu
kreski są widoczne, informacja nadal jest na zdjęciu.

Program prostuje kod i analizuje go wiersz po wierszu. Każdy znak odtwarza z tych wierszy, które
**w danym miejscu** są czyste. Mogą to być różne wiersze dla różnych znaków, np. górne końce kresek
na początku kodu i dolne na końcu. Wynik sprawdza sumami kontrolnymi. Znaki, których nie da się
ustalić jednoznacznie, oznacza jako niepewne i podaje dla nich alternatywy.

**Data Matrix** ma wbudowaną korekcję błędów: część bajtów symbolu to nadmiar, z którego da się
odtworzyć zniszczone dane. Program nakłada siatkę modułów na zdjęcie, ocenia pewność każdego modułu,
a bajty leżące pod brudem lub rysą traktuje jako **nieznane (wymazane)**. Korekcja odtwarza nawet
dwa razy więcej nieznanych bajtów niż błędnych. Wynik jest „naprawiony” tylko wtedy, gdy zostaje
nieużyty zapas korekcji, który potwierdza poprawność.

Szczegóły: [docs/ALGORYTM.md](docs/ALGORYTM.md).

## Szybki start

### Wersja przenośna (Windows)
1. Pobierz `KreskoFix-<wersja>-win64.zip` z zakładki [**Releases**](https://github.com/PPCFT/KreskoFix/releases/latest)
   i rozpakuj. Plik `.exe` jest budowany automatycznie przez GitHub Actions z kodu danego wydania,
   a sumy SHA-256 są podane przy wydaniu.
2. Uruchom plik i kliknij **Folder…** albo **Pliki…**.
3. Kliknij **▶ Start**.

Pełna instrukcja: [docs/INSTRUKCJA.md](docs/INSTRUKCJA.md).

### Ze źródeł (Python 3.10+)
```bash
pip install -r requirements.txt
python kreskofix.py                       # okno programu
python kreskofix.py --cli zdjecia/        # tryb wsadowy
```

### Wiersz poleceń
```
KreskoFix.exe --cli <folder|plik> [<plik> …] [--wyniki <folder>] [--podfoldery] [--znane "tekst1;tekst2"]
              [--tryb szybki|auto|odzyskiwanie] [--limit-czasu <sekundy>] [--procesy N]
KreskoFix.exe --version
```

## Wyniki

W folderze wyników (domyślnie `_naprawione_kody` obok zdjęć) powstają:

| Plik | Zawartość |
|---|---|
| `raport.csv` | Wszystkie kody: plik, format, treść, status, uwagi (UTF-8, separator `;`, otwiera się w Excelu). |
| `<zdjęcie>_kodN_<treść>.png` | Czysty, odtworzony kod gotowy do druku. Każdy plik jest sprawdzany zwykłym czytnikiem. |
| `<zdjęcie>_naprawione.jpg` | Zdjęcie z wklejonym naprawionym kodem, z zachowaniem obrotu. |
| `<zdjęcie>_podglad.jpg` | Zdjęcie z ramkami: 🟩 czytelny, 🟧 naprawiony, 🟥 częściowy. |

**Statusy:**
- **czytelny**: kod odczytany normalnie, ewentualnie po wyprostowaniu,
- **naprawiony**: kod uszkodzony, odtworzony w całości, wszystkie znaki pewne albo potwierdzone sumą kontrolną,
- **częściowy**: odtworzona tylko część kodu albo część znaków jest niepewna. Kolumna *Uwagi* podaje pozycje i alternatywy. **Wymaga sprawdzenia ręcznego.**

## Skuteczność

Pomiar na syntetycznych zdjęciach z uszkodzeniami, przy których **żaden wiersz nie jest czysty na
całej długości kodu** i zwykły czytnik (zxing-cpp) nie odczytuje żadnego z nich.
Wyniki: [docs/TESTY.md](docs/TESTY.md).

Najważniejsza właściwość, sprawdzana testami: **status „naprawiony” nie jest nadawany błędnej
treści**. Jeśli program nie ma pewności, zwraca status „częściowy” z alternatywami.

## Dokumentacja

- [Instrukcja użytkownika](docs/INSTRUKCJA.md)
- [Opis algorytmu](docs/ALGORYTM.md)
- [Testy i skuteczność](docs/TESTY.md)
- [Dane referencyjne i normy](docs/DANE_REFERENCYJNE.md)
- [Dla programistów: budowanie, struktura, wkład w projekt](docs/ROZWOJ.md)
- [Licencje bibliotek zewnętrznych](docs/LICENCJE_ZEWNETRZNE.md)
- [Historia zmian](CHANGELOG.md)

## Ograniczenia

- Naprawa dotyczy **Code 39, Code 128 i Data Matrix (ECC 200)**. Pozostałe formaty są tylko
  odczytywane, jeśli są czytelne.
- Data Matrix da się odtworzyć, gdy liczba zniszczonych bajtów nie przekracza pojemności korekcji
  danego rozmiaru (np. 16×48: 28 z 77 bajtów, z zapasem na potwierdzenie – ok. 26). Pomaga znajomość
  części treści. Przy większych zniszczeniach program podaje tylko pewne bajty (odczyt częściowy).
  Kody DMRE (rozszerzone prostokątne, ISO 21471) nie są jeszcze obsługiwane.
- Jeżeli w danym miejscu kodu nie zachował się żaden wiersz kresek, tego znaku nie da się odtworzyć.
  Program poda wtedy alternatywy albo status „częściowy”.
- Code 39 zwykle nie ma sumy kontrolnej, dlatego pewność znaków opiera się na zgodności dwóch
  niezależnych metod (głosowanie wierszy i dopasowanie wzorców). W kodach z numerem VIN dodatkowo
  pomaga cyfra kontrolna VIN.
- Jedno zdjęcie przetwarza się zwykle w 2–30 s, zależnie od rozdzielczości i liczby obszarów
  przypominających kody.

## Licencja

Copyright © 2026 Marcin Brzeziński. Program udostępniony na licencji [MIT](LICENSE).
Wykorzystane biblioteki i ich licencje: [docs/LICENCJE_ZEWNETRZNE.md](docs/LICENCJE_ZEWNETRZNE.md).
