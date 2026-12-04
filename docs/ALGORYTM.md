# Opis algorytmu

Cały silnik jest w pliku `barcode_repair.py`. Przetwarzanie jednego zdjęcia (`process()`) składa się
z pięciu etapów. W trybie **szybkim** (`mode='szybki'`) wykonywany jest tylko odczyt
(`read_fast`, opis niżej), bez naprawy. Wiele zdjęć przetwarza warstwa aplikacji
(`kreskofix.run_batch`): kilka zdjęć naraz w osobnych procesach, a w trybie **Auto** najpierw
szybki odczyt wszystkich zdjęć, potem odzyskiwanie (opis w `docs/ROZWOJ.md`).

## 1. Zwykły odczyt (`read_standard`)

Biblioteka zxing-cpp czyta wszystkie formaty w kilku wariantach obrazu:
1. oryginał w skali szarości, z próbą odwróconych kolorów (`try_invert`),
2. obraz po wyrównaniu kontrastu CLAHE, z odszumianiem (`try_denoise`),
3. obraz powiększony 2× (małe kody 2D) albo pomniejszony (zdjęcia > 4000 px),
4. obraz obrócony o ±30° i ±60° (zxing-cpp czyta kody 1D tylko w pobliżu poziomu i pionu, ±15°),
5. powiększone wycinki wokół kandydatów (obszary z `detect_regions` i czworokąty Data Matrix,
   od najmniejszych, do 40 wycinków): skalowanie do ~700 px (najwyżej 6×), osobno z wyostrzeniem.
   Mały, rozmyty kod na dużym zdjęciu z tłem jest wtedy czytany tak samo jak ręcznie wycięty.

Położenie kodów z obrotów i wycinków jest przeliczane z powrotem na współrzędne zdjęcia.

Odczyty są deduplikowane po parze (format, treść). Kody odczytane tutaj dostają status **czytelny**.

### Tryb szybki (`read_fast`)

Odczyt czytelnych kodów w ułamku sekundy, schodkami:
1. całe zdjęcie: oryginał (z odwróconymi kolorami) i CLAHE z odszumianiem – równolegle z
   tanim wykrywaniem obszarów (`detect_regions` w skali ≤1000 px, 2 skale) i czworokątów 2D,
2. tylko obszary, których **nie pokrywa** już odczytany kod: obszar 1D jest obracany do poziomu
   (kąt z wykrywania), powiększany i czytany samymi formatami 1D; czworokąt 2D – powiększony wycinek,
   w razie potrzeby wyostrzony (do 20 obszarów i 20 czworokątów),
3. gdy nic nie znaleziono: obroty ±30°/±60° i powiększenie 2× całego zdjęcia.

Odczyty wycinków idą równolegle w puli wątków (`_pool`): zxing-cpp i OpenCV zwalniają GIL.
Wszystkie wyniki mają status **czytelny**.

## 2. Wykrywanie obszarów kodów (`detect_regions`)

Kod 1D to obszar o **silnych gradientach o jednym kierunku**. Dla każdego piksela obrazu
pomniejszonego do ≤1600 px liczony jest tensor struktury:

```
J = blur([gx², gx·gy; gx·gy, gy²]),
koherencja = √((Jxx−Jyy)² + 4Jxy²) / (Jxx+Jyy),  energia = √(Jxx+Jyy)
```

Analiza jest wykonywana w kilku skalach (1, ½, ¼ – dopóki obraz ma ≥350 px), bo kod
sfotografowany z bliska ma kreski zbyt grube dla jednej skali. Mniejsze skale tylko uzupełniają
obszary, które nie nakładają się na już znalezione.

Piksele z koherencją > 0,55 i wysoką energią są dzielone na 12 przedziałów kąta (co 15°). Dla każdego
przedziału maska jest obracana tak, by kreski były pionowe, domykana prostokątem 17×3 (łączenie
kresek) i otwierana 9×5 (usuwanie drobnych rys). Kontury dają obrócone prostokąty
(`minAreaRect`). Następnie obszary są łączone:
- fragmenty leżące w jednej linii (kod przerwany plamą),
- pasy równoległe nad sobą (kod przecięty poziomą rysą: osobno widać górne i dolne końce kresek).
  Wysokość połączonego obszaru jest porównywana z wysokością **pierwotnych** pasów (≤ 3,2×), dzięki
  czemu kilka różnych kodów jeden nad drugim nie skleja się w jeden duży blok.

## 3. Prostowanie (`rectify`)

Obszar jest wycinany z marginesem (22% wzdłuż kodu, 60% w poprzek) i obracany tak, aby kreski były
pionowe. Kąt jest następnie dokładnie korygowany (±9° co 0,75°, potem co 0,15°) przez maksymalizację
ostrości profilu kolumn, liczonego tylko w wierszach z kreskami. Jeśli najwęższa kreska ma < 3,5 px,
wycinek jest powiększany (do 4×).

Przed naprawą wyprostowany pas jest jeszcze raz podawany do zwykłego czytnika.

## 4. Naprawa (`repair_crop`)

### 4.0 Przyspieszenia (tryb odzyskiwania)
- **Zamalowanie odczytanych kodów** (`_mask_codes`): kody 1D przeczytane już zwykłym czytnikiem są
  w wycinku zamalowywane na jasno, więc naprawa nie analizuje ich drugi raz.
- **Sito startu** (`_has_start`): co 4. wiersz jest sprawdzany pod kątem znaku startu Code 39 lub
  Code 128 (w obu kierunkach). Obszar bez żadnego startu (tekst, faktura, rysy) jest pomijany.
- **Próbka wierszy** w dopasowaniu szablonów (`slot_scores`): najwyżej 48 równomiernie wybranych
  wierszy, liczba najlepszych wierszy `k` proporcjonalnie mniejsza.
- Szukanie Data Matrix działa **równolegle** z naprawą kodów 1D.
- **Limit czasu** na zdjęcie (`time_limit`, w programie domyślnie 30 s): po jego przekroczeniu
  kolejne obszary i czworokąty nie są sprawdzane, a w uwagach pojawia się informacja o przerwaniu.
  Obszar, którego naprawa już trwa, jest kończony.

### 4.1 Profile wierszy
Każdy wiersz wycinka (średnia z 3 pikseli) jest normalizowany do zakresu 0 (jasne) … 1 (ciemne)
według percentyli 3% i 97%. Wiersze o zbyt małym kontraście są pomijane. Binaryzacja jest lokalna,
z progiem w połowie między lokalnym minimum a maksimum w oknie ~12 szerokości kreski. Miejsca bez
kontrastu są oznaczane jako „nieznane”, a nie jako jasne czy ciemne.

### 4.2 Kandydaci znaków (głosowanie wierszy)
W każdym wierszu szukane są ciągi pasów pasujące do znaku:
- **Code 39**: 9 elementów (5 kresek, 4 przerwy), w tym dokładnie 3 szerokie. Klasyfikacja przez
  podział na 3 najszersze i 6 najwęższych, z warunkiem stosunku ≥ 1,45.
- **Code 128**: 6 elementów o łącznej szerokości 11 modułów. Klasyfikacja po **odległościach
  krawędź–krawędź** (suma sąsiednich elementów), które są niewrażliwe na rozlanie farby. Zostaje
  wzorzec najbliższy zmierzonym szerokościom.

Kandydaci z różnych wierszy są grupowani po położeniu (klastry). Liczba różnych wierszy w klastrze
to liczba **głosów**.

### 4.3 Kotwica i pas wierszy
Klastry znaku startu (`*` dla Code 39, START A/B/C dla Code 128) wyznaczają początek kodu. Wiersze
klastra są dzielone na ciągłe pasy, bo nad sobą może być kilka kodów. Każdy pas jest rozszerzany
(×0,6, a gdy to nie wystarcza, ×2,0 wysokości). Sąsiednie pasy o tym samym położeniu startu są też
sprawdzane razem, dla kodu przeciętego poziomą rysą.

### 4.4 Model geometrii
Z dobrze odczytanych klastrów wyznaczane są:
- proporcje elementów (wąska/szeroka kreska, wąska/szeroka przerwa), które uwzględniają rozlanie
  lub wytarcie farby,
- **liniowy model szerokości znaku w funkcji położenia**, który kompensuje perspektywę,
- szerokość przerwy międzyznakowej (Code 39) albo moduł i rozlanie farby (Code 128).

### 4.5 Przejście znak po znaku
Od startu program przechodzi przez kolejne pozycje znaków. W każdej pozycji:
1. Liczy **dopasowanie szablonów** wszystkich znaków. Każdy szablon jest renderowany z
   podpikselową dokładnością przy zmierzonych proporcjach. Korelacja Pearsona jest liczona z
   każdym wierszem, z przesunięciem ±8% szerokości znaku i skalą 0,95–1,05. Wiersze o niskim
   kontraście (brud) mają mniejszą wagę. Wynik znaku to średnia z **k najlepszych wierszy**
   (k = 1/8 wierszy). Dzięki temu wystarczy kilka czystych wierszy w danym miejscu, a mogą to być
   inne wiersze niż w sąsiednich znakach.
2. Bierze pod uwagę **klaster głosów** w tym miejscu (jeśli istnieje).
3. Wybór: jeśli obie metody wskazują ten sam znak i wynik ≥ 0,6, znak jest **pewny**. Przy
   niezgodności wygrywa dopasowanie szablonów, a znak jest oznaczany jako **niepewny**. Tak samo
   oznaczany jest znak dopasowany wyraźnie gorzej niż pozostałe (mediana − 0,1).
4. **Koniec kodu (Code 39)** jest rozpoznawany tylko przez dopasowanie `*` razem z jasną
   **strefą ciszy** za nim. Zapobiega to przedwczesnemu zakończeniu na uszkodzonym znaku.
   **Code 128**: dopasowanie wzorca STOP (13 modułów) lepsze niż dowolnego znaku.

Przejście jest wykonywane w obu kierunkach (kod może być do góry nogami). Ranking wyników:
kompletność → zgodność sumy kontrolnej → liczba niepewnych znaków → długość → średnie dopasowanie.

### 4.6 Weryfikacja
- **Code 128**: suma kontrolna mod 103. Gdy się nie zgadza, sprawdzane są alternatywy w maksymalnie
  3 niepewnych pozycjach (1–2 zmiany). Wynik bez zgodnej sumy jest odrzucany.
- **Code 39**: opcjonalna suma mod 43, jeśli ostatni znak do niej pasuje.
- **VIN**: w treści szukany jest 17-znakowy VIN (np. z prefiksem `I`). Cyfra kontrolna
  (49 CFR 565.15): wagi `8 7 6 5 4 3 2 10 0 9 8 7 6 5 4 3 2`, transliteracja liter, suma mod 11,
  a reszta 10 = `X`. Przy niezgodności sprawdzane są alternatywy niepewnych pozycji.

### 4.7 Filtry wiarygodności
Wynik jest odrzucany, jeśli:
- średnie dopasowanie < 0,6,
- < 50% znaków ma potwierdzenie z głosowania wierszy (< 70% dla wyniku bez końca),
- > 25% znaków jest niepewnych,
- pokrywa się z lepszym odczytem (np. fałszywy „start” w środku innego kodu).

## 5. Wyniki
- **Status**: *naprawiony* = kompletny i (sumy zgodne albo brak niepewnych znaków), w przeciwnym razie *częściowy*.
- **Czysty kod** (`generate`) jest renderowany z odczytanych symboli (Code 39: stosunek 3:1, przerwa
  międzyznakowa = 1 moduł; Code 128: dokładne moduły) i **weryfikowany zwykłym czytnikiem** (`verify`).
- **Wklejenie w zdjęcie** (`paste_codes`): kod jest renderowany w układzie wyprostowanego wycinka i
  przekształcany z powrotem macierzą odwrotną, więc zachowuje obrót i położenie.

## 6. Data Matrix (`dm_codec.py`, `dm_repair.py`)

Data Matrix ECC 200 zapisuje dane w bajtach (po 8 modułów w kształcie litery L) i dodaje bajty
korekcji Reed–Solomona w GF(256) (wielomian 0x12D, pierwiastki generatora α¹…αⁿ). Korekcja
naprawia **b** błędnych i **w** wymazanych bajtów, jeśli `2b + w ≤ n` (n = liczba bajtów korekcji).
Wymazanie to bajt, o którym wiadomo, że jest nieczytelny – kosztuje dwa razy mniej niż błąd.
Na tym opiera się naprawa: zamiast zgadywać moduły pod brudem, program je **pomija**.

1. **Wykrywanie** (`find_quads`): progowanie adaptacyjne, domykanie morfologiczne w kilku skalach,
   otoczka wypukła → czworokąt (4 narożniki, także w perspektywie).
   **Sito „L”** (`l_hint`): przed kosztownym dopasowaniem siatki sprawdzane jest, czy dwa sąsiednie
   boki są ciemne (na którejś głębokości od −6% do +12% boku), a co najmniej jeden z pozostałych
   ma ≥ 6 zmian jasne/ciemne (wzorzec liczący). Odrzuca ok. połowę fałszywych czworokątów.
2. **Przyciąganie krawędzi** (`snap_edges`): każdy bok jest przesuwany i obracany tak, by po
   wewnętrznej stronie było ciemno (moduły), a po zewnętrznej jasno i równo (strefa ciszy).
   Narożniki to przecięcia dopasowanych prostych.
3. **Dopasowanie siatki** (`fit_grid`): dla 4 orientacji i każdego z 30 rozmiarów o pasujących
   proporcjach liczona jest zgodność wzorców stałych: ciągłe „L”, przemienne wzorce liczące
   (waga ×3, bo to one rozróżniają rozmiary), wewnętrzne wzorce obszarów i jasna strefa ciszy.
   Narożniki są dostrajane metodą spadku po współrzędnych. Na koniec twarda kontrola
   (`check_pattern`): „L” ≥ 75% ciemnych, wzorce liczące ≥ 78% zgodnych, strefa ciszy ≥ 60% jasna.
4. **Odczyt modułów** (`read_modules`): 9 próbek na moduł; poziomy czerni i bieli z płaszczyzn
   dopasowanych do modułów stałych (kompensacja nierównego oświetlenia). Pewność modułu maleje,
   gdy jasność jest bliska progu (szara smuga) albo próbki w module się różnią (rysa, krawędź brudu).
5. **Bajty** (`matrix_to_codewords`): rozmieszczenie wg algorytmu z normy (tzw. „utah” i 4 przypadki
   narożnikowe); pewność bajtu = najmniejsza pewność jego 8 modułów.
6. **Naprawa** (`repair_codewords`): dla każdego bloku RS próby z rosnącą liczbą wymazań (od najmniej
   pewnych bajtów). Wynik przyjmowany tylko z **zapasem korekcji** ≥ 2 bajty (nieużyte bajty
   kontrolne potwierdzają poprawność; szansa przypadkowej zgodności ~1/65 000).
7. **Hipotezy** (gdy sama korekcja nie wystarcza): po danych następuje bajt 129 i pseudolosowe
   dopełnienie o znanej formule (`pad_value`), więc dla każdego możliwego końca treści bajty
   dopełnienia są znane. Podobnie znane fragmenty tekstu (pole „Znane fragmenty”) w każdym możliwym
   położeniu. Hipoteza wymaga zapasu ≥ 3 i nie może zostać „poprawiona” przez dekoder.
8. **Treść** (`decode_data`): tryby ASCII, C40, Text, X12, EDIFACT, Base256, ECI (kodowanie znaków),
   FNC1/GS1, Macro 05/06. Dopełnienie po treści musi być zgodne z formułą – dodatkowa kontrola.
9. **Odczyt częściowy** (`partial_text`): gdy naprawa się nie udaje, pewne bajty trybu ASCII są
   zamieniane na znaki, a niepewne na `?`.
10. **Wynik**: macierz jest kodowana od nowa z poprawionych bajtów, renderowana jako czysty PNG,
    weryfikowana zxing-cpp i wklejana w zdjęcie przez homografię siatki.

Kody lustrzane nie są rozważane (dla kwadratu odbicie względem przekątnej ma te same wzorce stałe,
co dawałoby dwuznaczność).

## Parametry, które można dostroić

| Miejsce | Parametr | Wartość |
|---|---|---|
| `detect_regions` | próg koherencji / energii | 0,55 / max(15, 0,8·P80) |
| `rectify` | margines wzdłuż / w poprzek | 0,22 / 0,6 |
| `binarize` | minimalny kontrast | 0,28 |
| `Code39.candidates` | stosunek szeroka/wąska | ≥ 1,45 |
| `slot_scores` | k najlepszych wierszy / próbka wierszy (`MAX_ROWS`) | max(3, wiersze/8) / 48 |
| `_walk` (39) | próg strefy ciszy dla `*` | 0,7 |
| `repair_crop` | min. dopasowanie / wsparcie głosów | 0,6 / 0,5 |
| `dm_repair` | `MIN_SPARE` / `MIN_SPARE_HYP` | 2 / 3 bajty zapasu korekcji |
| `dm_repair.analyze` | min. zgodność wzorców stałych | 0,78 |
| `dm_repair.L_HINT_MIN` | sito „L” (udział ciemnych na słabszym boku) | 0,55 |
| `kreskofix.TIME_LIMIT` | limit czasu naprawy zdjęcia | 30 s |
| `dm_repair.REL_OK` | pewność bajtu w odczycie częściowym | 0,55 |
