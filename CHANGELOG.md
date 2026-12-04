# Historia zmian

## 2.1.0 – 2026-12-04
Najważniejsze: **szybkość** (czytelne kody w ok. 0,5 s na zdjęcie, kilka zdjęć naraz), **tryb Auto** i **nowy wygląd okna**.

### Dodane
- **Tryb szybki**: tylko odczyt czytelnych kodów, ok. 0,5 s na zdjęcie 2000×1500 px zamiast
  10–27 s. Przełącznik w oknie (Szybki / Auto / Odzyskiwanie), w wierszu poleceń `--tryb szybki`.
  W wierszu poleceń domyślny pozostaje tryb odzyskiwania (jak w 2.0.0).
- Raport CSV: kolumny **Tryb** i **Czas [s]**.
- Równoległe odczyty wycinków (pula wątków) także w trybie odzyskiwania.
- `tools/benchmark_speed.py` – pomiar szybkości trybów szybkiego i odzyskiwania.
- **Szybszy tryb odzyskiwania** (o 25–50% na zdjęciach z kilkoma kodami), bez zmiany wyników:
  kody jeden nad drugim nie są sklejane w jeden obszar, odczytane kody są pomijane przy naprawie,
  szybkie sita odrzucają obszary bez znaku startu i czworokąty bez wzorca „L” Data Matrix,
  Data Matrix szukany równolegle z naprawą 1D.
- **Tryb Auto** (domyślny w oknie): najpierw szybki odczyt wszystkich zdjęć, potem w tle pełna
  naprawa – wiersze zdjęcia są zastępowane jej wynikami. `--tryb auto` w wierszu poleceń.
- **Kilka zdjęć naraz** w osobnych procesach (do 6, wszystkie rdzenie): folder 16 zdjęć w trybie
  odzyskiwania 39 s zamiast 157 s. `--procesy N`. Gdy procesów nie da się uruchomić – praca po kolei.
- Menu prawego przycisku: **Odzyskaj ten plik** – pełna naprawa jednego zdjęcia albo kilku
  zaznaczonych naraz (Ctrl/Shift + klik, Ctrl+R).
- **Nowy wygląd okna**: motyw sv-ttk w stylu Windows 11, jasny lub ciemny według ustawień systemu
  (menu Widok), kolorowe znaczniki statusów przy wierszach (tekst w pełnym kontraście), opcje
  zgrupowane w ramkach, większy podgląd, pasek stanu z postępem, liczbą kodów i czasem, opis
  wybranego trybu, ostre czcionki przy skalowaniu ekranu.
- Skróty klawiszowe: F5 Start, Esc Zatrzymaj, Ctrl+R odzyskaj zaznaczone, Enter kod PNG,
  Ctrl+C kopiuj, Shift+F10 menu wiersza. Nowe menu **Praca** i **Widok**.
- **Limit czasu** naprawy jednego zdjęcia (domyślnie 30 s, `--limit-czasu`), z uwagą w raporcie.
- GitHub Actions: testy na Windows i Linux przy każdej zmianie oraz automatyczna budowa
  `KreskoFix.exe` z testem gotowego pliku i publikacją wydania (ZIP + SHA-256) po nadaniu tagu.
- Kontrola spójności numeru wersji (`tools/check_version.py`).

### Zmienione
- Po kliknięciu **Start** lista zdjęć nie znika. Każde zdjęcie ma swój status: *oczekuje*,
  *przetwarzanie…* z licznikiem czasu (wiersz podświetlony), a potem wynik. Po **Zatrzymaj**
  niesprawdzone zdjęcia mają status *pominięty*.

### Poprawione
- Kody nieznajdowane na całym zdjęciu, a czytane po ręcznym wycięciu:
  - kody 1D pod kątem (np. 45°) – dodatkowy odczyt obrazu obróconego o ±30° i ±60°,
  - kody z bardzo grubymi kreskami (zdjęcie z bliska) – wykrywanie obszarów w kilku skalach,
  - małe lub rozmyte kody (np. QR) na dużym zdjęciu z tłem – odczyt z powiększonych
    i wyostrzonych wycinków wokół kandydatów.

## 2.0.0 – 2026-12-04
### Zmienione
- Nowa nazwa programu: **KreskoFix** (plik `KreskoFix.exe`, skrypt `kreskofix.py`).
- Repozytorium nie zawiera żadnych zdjęć ani danych zewnętrznych. Przykłady generuje skrypt
  `tools/make_examples.py`.

### Dodane
- **Odtwarzanie uszkodzonych kodów Data Matrix (ECC 200)**, wszystkie 30 rozmiarów kwadratowych
  i prostokątnych:
  - wykrywanie symbolu i dopasowanie siatki modułów (perspektywa) do wzorców stałych,
  - ocena pewności każdego modułu; nieczytelne bajty traktowane jako wymazania,
  - dekoder Reed–Solomona GF(256) z błędami i wymazaniami, przeplot bloków,
  - hipotezy: przewidywalne dopełnienie oraz znane fragmenty treści podane przez użytkownika,
  - dekodowanie treści: ASCII, C40, Text, X12, EDIFACT, Base256, ECI, GS1 (FNC1), Macro 05/06,
  - status „naprawiony” tylko z zapasem korekcji; w innym razie odczyt częściowy z `?`,
  - czysty kod PNG (weryfikowany zwykłym czytnikiem) i wklejenie go w zdjęcie w perspektywie.
- Pole „Znane fragmenty treści” w oknie programu i opcja `--znane` w trybie wiersza poleceń.
- Testy Data Matrix (60 testów, m.in. przykład referencyjny z ISO/IEC 16022 i zgodność
  wszystkich rozmiarów z zxing-cpp) oraz benchmark `tools/benchmark_dm.py`.

## 1.1.0 – 2026-12-04 (jako „Naprawa Kodów Kreskowych”)
### Dodane
- Odczyt wszystkich popularnych formatów, także 2D: QR, Micro QR, Data Matrix, Aztec, PDF417,
  MaxiCode, EAN/UPC, ITF, Code 93, Codabar, GS1 DataBar. Odczyt w kilku wariantach obrazu:
  CLAHE, odszumianie, odwrócone kolory, skalowanie.
- Wybór jednego lub kilku plików (przycisk **Pliki…**, Ctrl+Shift+O), a nie tylko folderu.
  Pliki można też przeciągnąć na ikonę programu.
- Podgląd zdjęcia w oknie programu, z zaznaczeniem wybranego kodu i miniaturą odtworzonego kodu.
- Menu **Plik** i **Pomoc** (instrukcja, „O programie”), informacje o autorze i licencji.
- Tryb `--cli` przyjmuje pliki i foldery, opcję `--wyniki`; dodano `--version`.
- Testy jednostkowe (pytest), benchmark skuteczności, pełna dokumentacja, licencja MIT.
- Metadane pliku `.exe` (autor, wersja).

### Zmienione
- Ostrzejsze zasady pewności znaków. Przy niezgodności głosowania wierszy i dopasowania szablonów
  znak jest oznaczany jako niepewny, a wybierany jest wynik szablonów. Znak dopasowany wyraźnie
  gorzej niż pozostałe jest oznaczany jako niepewny. Dzięki temu status „naprawiony” nie jest
  nadawany błędnej treści.
- Wyszukiwanie VIN sprawdza wszystkie przesunięcia w treści (np. prefiks `I`).

## 1.0.0 – 2026-12-03
- Pierwsza wersja: naprawa Code 39 / Code 128, okno z wyborem folderu, raport CSV,
  czyste kody PNG, zdjęcia z wklejonymi kodami.
