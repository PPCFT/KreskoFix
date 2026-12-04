# Plan: szybki odczyt i osobny tryb odzyskiwania

Cele: kody czytelne mają być odczytane **w ułamku sekundy**, a kosztowna naprawa
(Code 39/128, Data Matrix) ma działać tylko tam, gdzie jest potrzebna.
Przy okazji okno programu dostaje nowy, czytelniejszy wygląd.

## Pomiar wyjściowy (wersja 2.0.0 + poprawki odczytu, zdjęcia 2000×1500 px)

| Zdjęcie | Razem | Odczyt zxing (`read_standard`) | Naprawa 1D (`repair_crop`) | Szukanie Data Matrix | Co znaleziono |
|---|---|---|---|---|---|
| A: 4 × Code 39 | 26,9 s | 2,8 s | 17,0 s (6 obszarów) | 4,2 s | 3 czytelne, 1 naprawiony |
| B: Data Matrix | 15,9 s | 2,8 s | 4,2 s | 6,3 s | częściowy |
| C: QR | 14,2 s | 3,2 s | 5,4 s (43 obszary) | 3,6 s | czytelny |
| D: Code 39 pod kątem | 11,2 s | 2,9 s | 3,2 s (51 obszarów) | 3,2 s | czytelny |

Wnioski:
- Na zdjęciach C i D kod był odczytany po ~3 s, a pozostałe 8–11 s to naprawa i szukanie
  Data Matrix, które nic nie dały.
- Jedno wywołanie zxing-cpp to ~15 ms. Pierwsze przejście (oryginał, bez obrotów i wycinków)
  trwa ~0,1–0,2 s.
- `detect_regions` (1,2 s) jest liczone dwa razy: raz w `_candidate_boxes`, raz w `process`.
- Szukanie Data Matrix zajmuje 3–6 s także wtedy, gdy na zdjęciu nie ma żadnego Data Matrix.

## 1. Tryby pracy

| Tryb | Co robi | Cel czasowy (2000 px) |
|---|---|---|
| **Szybki** | Tylko odczyt zxing, schodkowo, z wczesnym zakończeniem. Bez naprawy. | ≤ 0,3 s, gdy kod jest czytelny; ≤ 2 s w najgorszym razie |
| **Odzyskiwanie** | Pełny silnik: naprawa Code 39/128, Data Matrix, hipotezy, znane fragmenty. Tylko w miejscach, gdzie nie odczytano kodu. | jak dziś minus 30–50% |
| **Auto** (domyślny) | Najpierw tryb szybki dla wszystkich plików, wyniki od razu w tabeli. Potem odzyskiwanie w tle dla **wszystkich** plików (zrealizowane tak w etapie 3 – próba wybierania tylko „podejrzanych” zdjęć sitami okazała się nietrafna: sita są celowo pobłażliwe i oznaczały prawie każde zdjęcie). | pierwsze wyniki natychmiast |

Schodki trybu szybkiego (każdy następny tylko wtedy, gdy poprzednie nic nie dały albo zostały
obszary podobne do kodów bez odczytu):
1. oryginał + odwrócone kolory (~30 ms),
2. CLAHE + odszumianie, skala 2× albo pomniejszenie,
3. obroty ±30°/±60° (tylko formaty 1D, obraz ≤ 1500 px),
4. powiększone wycinki wokół kandydatów, które nie są pokryte odczytanym kodem.

„Pokrycie” sprawdza tania, pomniejszona wersja `detect_regions` (≤ 800 px, jedna skala). Kod
odczytany w schodku 1 kończy pracę dla swojego obszaru.

## 2. Optymalizacje silnika (oba tryby)

1. **Wyniki `detect_regions` liczone raz** i przekazywane dalej (−1,2 s na zdjęcie).
2. **Równoległość po plikach**: `ProcessPoolExecutor` (liczba rdzeni − 1). Przy folderze
   kilkudziesięciu zdjęć to przyspieszenie 4–8×. Wymaga przeniesienia pracy z wątku GUI do puli
   procesów (w PyInstaller: `multiprocessing.freeze_support()`).
3. **Mniej prób naprawy 1D**: obszary pokryte odczytanym kodem (cały wielokąt, nie tylko środek)
   są pomijane. Pozostałe są sortowane według „podobieństwa do kodu” (koherencja, liczba kresek,
   strefa ciszy), z limitem (np. 12) i budżetem czasu na zdjęcie.
4. **Szybkie odrzucanie przed szukaniem Data Matrix**: przed dopasowaniem siatki sprawdzenie
   wzorca L (dwie ciemne, proste krawędzie pod kątem prostym). Czworokąty bez wzorca L są
   odrzucane w kilka milisekund.
5. **zxing z ograniczoną listą formatów** w obrotach (tylko 1D) i wycinkach (format kandydata),
   co skraca każde wywołanie.
6. **Budżet czasu** na zdjęcie w trybie odzyskiwania (ustawiany, domyślnie np. 20 s), z
   uwagą „przerwano po limicie czasu” w raporcie.

## 3. Program i interfejs

- GUI: przełącznik **Szybki / Auto / Odzyskiwanie**. Pliki czekające na odzyskiwanie mają
  status „sprawdzanie…”.
- ✅ Zrobione: lista zdjęć zostaje po kliknięciu Start, a każde zdjęcie ma swój status
  (oczekuje → przetwarzanie… z licznikiem czasu → wynik; pominięty po Zatrzymaj). Przy
  przetwarzaniu kilku zdjęć naraz (pula procesów) podświetlonych będzie kilka wierszy.
- Menu prawego przycisku: **„Odzyskaj ten plik”**, czyli ręczne uruchomienie pełnej naprawy
  dla wybranego zdjęcia lub kilku wybranych zdjęć po trybie szybkim.
- CLI: `--tryb szybki|auto|odzyskiwanie`, `--limit-czasu S`, `--procesy N`.
- Raport CSV: nowe kolumny **Tryb** i **Czas [s]**.

## 4. Wygląd okna

Okno jest zbudowane na tkinter/ttk z domyślnym motywem. Plan zmian:
1. Zrzut obecnego okna i ocena projektu: układ, odstępy, hierarchia, dostępność
   (kontrast, rozmiar czcionek, obsługa klawiaturą) i polskie teksty przycisków oraz komunikatów.
2. Motyw **sv-ttk** (licencja MIT, kilkaset KB): wygląd Windows 11, tryb jasny i ciemny
   (domyślnie wg ustawień systemu). Działa z obecnymi kontrolkami, łącznie z tabelą wyników.
3. Poprawki wynikające z oceny:
   - kolorowe znaczniki statusów (czytelny / naprawiony / częściowy / sprawdzanie…),
   - większy podgląd zdjęcia o zmiennym rozmiarze,
   - pasek z trybem pracy i postępem (pliki, czas, liczba kodów),
   - czytelniejsze odstępy i grupowanie opcji.
4. Zrzuty „przed/po” do akceptacji. Licencja sv-ttk dopisana do `docs/LICENCJE_ZEWNETRZNE.md`.

## 5. Pomiar i testy

- `tools/benchmark_speed.py`: stały zestaw syntetycznych zdjęć (czytelne, pod kątem, małe,
  uszkodzone, bez kodów), czas na zdjęcie dla każdego trybu, tabela w `docs/TESTY.md`.
- Testy: tryb szybki czyta wszystkie czytelne przypadki z `test_formats.py`. Tryb szybki
  nigdy nie zwraca statusu „naprawiony”. Auto daje te same wyniki co odzyskiwanie. Zdjęcie bez
  kodów w trybie szybkim trwa < 1 s.
- Wszystkie dotychczasowe testy naprawy uruchamiane w trybie odzyskiwania (bez zmian wyników).

## Kolejność prac

| Etap | Zakres | Efekt |
|---|---|---|
| 1 ✅ | `detect_regions` raz, schodkowy tryb szybki, `--tryb` w CLI, testy, benchmark | szybki odczyt czytelnych kodów: **0,4–0,7 s** na zdjęcie (było 10–27 s) |
| 2 ✅ | Pokrycie obszarów, limit i kolejność prób naprawy, odrzucanie Data Matrix, budżet czasu | odzyskiwanie **25–50% szybsze** (zdjęcie z Data Matrix bez zmian), wyniki i skuteczność bez zmian |
| 3 ✅ | Pula procesów, tryb Auto, przełącznik w GUI, „Odzyskaj ten plik”, kolumny w CSV | folder 16 zdjęć: **39 s zamiast 157 s**; wyniki szybkie po kilku sekundach |
| 4 ✅ | Nowy wygląd okna: ocena projektu, motyw sv-ttk, kolorowe statusy, większy podgląd, pasek postępu, zrzuty przed/po, odzyskiwanie kilku zaznaczonych zdjęć | okno w stylu Windows 11 (jasne/ciemne), skróty klawiszowe |
| 5 ✅ | Dokumentacja (README, INSTRUKCJA, ALGORYTM, TESTY), CHANGELOG, wersja **2.1.0** | wydanie |
