# Instrukcja użytkownika

## 1. Uruchomienie

**Wersja przenośna:** uruchom `KreskoFix.exe`. Nie trzeba niczego instalować, a plik można nosić na
pendrive. Pierwsze uruchomienie trwa kilka sekund, bo program rozpakowuje się do folderu tymczasowego.

> Plik nie jest podpisany cyfrowo, więc Windows SmartScreen może pokazać ostrzeżenie „System Windows
> ochronił ten komputer”. Kliknij **Więcej informacji → Uruchom mimo to**.

**Ze źródeł:** `python kreskofix.py` (wymagania w `requirements.txt`).

Zdjęcia albo folder można też **przeciągnąć na ikonę** `KreskoFix.exe`. Program otworzy się z
gotową listą zdjęć.

## 2. Okno programu

```
┌───────────────────────────────────────────────────────────────────────────────┐
│ Plik  Praca  Widok  Pomoc                                                     │
│ ┌ Zdjęcia i wyniki ─────────────────────────────────────────────────────────┐ │
│ │ Zdjęcia: [D:\Etykiety                          ] [Folder…] [Pliki…]       │ │
│ │ Wyniki:  [D:\Etykiety\_naprawione_kody         ] [Wybierz…] [Otwórz]     │ │
│ └───────────────────────────────────────────────────────────────────────────┘ │
│ ┌ Opcje ────────────────────────────────────────────────────────────────────┐ │
│ │ ☐ Także podfoldery ☑ Wklej kody ☑ Podgląd   Znane fragmenty: [AB12;XR42] │ │
│ └───────────────────────────────────────────────────────────────────────────┘ │
│ Tryb: ○ Szybki ● Auto ○ Odzyskiwanie  (opis trybu)     [▶ Start] [■ Zatrzymaj]│
├─────────────────────────────────────────────┬─────────────────────────────────┤
│   Plik │Nr│Format │Treść kodu  │Status │Uwagi│  Podgląd zdjęcia                │
│ ● a.jpg│1 │Code 39│I1HGBH41…   │napraw.│VIN …│  ┌───────────────────────────┐  │
│ ● a.jpg│2 │QR Code│https://…   │czytel.│     │  │  zdjęcie z ramkami kodów  │  │
│ …                                           │  └───────────────────────────┘  │
├─────────────────────────────────────────────┤  [odtworzony kod PNG]           │
│ dziennik działania                          │  a.jpg · kod 1: Code 39 …       │
├─────────────────────────────────────────────┴─────────────────────────────────┤
│ [██████░░░░] Etap 2 z 2 – naprawa: 3 z 8   Kody: 5 · czytelne 2 · … · czas 21 s│
└───────────────────────────────────────────────────────────────────────────────┘
```

### Wybór zdjęć
- **Folder…** (Ctrl+O): wszystkie zdjęcia z folderu. Zaznacz **Także podfoldery**, jeśli zdjęcia są w podfolderach.
- **Pliki…** (Ctrl+Shift+O): jedno albo kilka zdjęć. Kilka zaznaczysz z Ctrl lub Shift w oknie wyboru.
- Obsługiwane formaty: JPG, JPEG, PNG, WEBP, BMP, TIF, TIFF.
- Po wybraniu zdjęcia od razu pojawiają się na liście ze statusem *oczekuje*. Po kliknięciu wiersza
  widać zdjęcie w podglądzie.

### Folder wyników
Domyślnie jest to `_naprawione_kody` obok zdjęć. Ten folder jest pomijany przy przeszukiwaniu
podfolderów, więc wyniki nie są przetwarzane ponownie.

### Opcje
- **Wklej naprawione kody w zdjęcie**: zapisuje `<zdjęcie>_naprawione.jpg` z czystym kodem w miejscu uszkodzonego.
- **Zapisz podgląd z ramkami**: zapisuje `<zdjęcie>_podglad.jpg`.
- **Znane fragmenty treści (Data Matrix)**: tekst, który na pewno jest w kodzie, np. numer części
  albo seryjny wydrukowany obok kodu. Kilka fragmentów oddziel średnikiem. Program sprawdza, czy
  fragment pasuje w jakimkolwiek miejscu treści – jeśli tak, traktuje te bajty jako pewne, co
  zmniejsza liczbę niewiadomych. Wynik jest przyjęty tylko wtedy, gdy korekcja błędów go potwierdza,
  więc błędny fragment nie zepsuje odczytu (najwyżej nie pomoże).

### Tryb pracy
Przełącznik obok przycisku **Start**:

| Tryb | Co robi | Czas na zdjęcie (2000×1500 px) |
|---|---|---|
| **Szybki** | Odczytuje tylko czytelne kody (także pod kątem, małe i lekko rozmyte). Nie naprawia uszkodzonych. | ok. 0,5 s |
| **Auto** (domyślny) | Najpierw szybki odczyt **wszystkich** zdjęć – wyniki od razu w tabeli. Potem w tle pełna naprawa każdego zdjęcia; jego wiersze są zastępowane wynikami naprawy. | wyniki szybkie po kilku sekundach, pełne jak w trybie odzyskiwania |
| **Odzyskiwanie** | Od razu pełny odczyt i naprawa uszkodzonych Code 39, Code 128 i Data Matrix. | kilka–kilkanaście sekund |

Kilka zdjęć jest przetwarzanych **naraz** (osobne procesy, wszystkie rdzenie procesora – do 6 zdjęć
jednocześnie). Na komputerze z 16 rdzeniami folder 16 zdjęć 2000×1500 px w trybie odzyskiwania
zajmuje ok. 40 s zamiast 160 s.

W trybie **Auto** możesz kliknąć **Zatrzymaj**, gdy wyniki szybkie Ci wystarczą – zostaną w tabeli
i w raporcie. W trybie **szybkim** zdjęcie, na którym kodu nie znaleziono (uwaga *„spróbuj trybu
odzyskiwania”*), napraw prawym klikiem → **Odzyskaj ten plik**. Możesz zaznaczyć kilka takich
zdjęć naraz (Ctrl lub Shift + klik) i odzyskać je jednym poleceniem.

### Start i praca
**▶ Start** uruchamia przetwarzanie. Lista zdjęć zostaje na ekranie i jest uzupełniana na bieżąco:
- *oczekuje* – zdjęcie czeka w kolejce,
- *przetwarzanie… 3 s* – zdjęcie jest właśnie sprawdzane (wiersz podświetlony, z licznikiem czasu;
  przy kilku zdjęciach naraz podświetlonych jest kilka wierszy),
- po zakończeniu wiersz dostaje wynik. Jeśli na zdjęciu jest kilka kodów, pod nim pojawiają się
  kolejne wiersze,
- w trybie **Auto** pod wynikami szybkimi jest wiersz *czeka na odzyskiwanie*, a potem
  *odzyskiwanie… 5 s*. Po naprawie wiersze zdjęcia są zastępowane pełnymi wynikami.

W trakcie pracy można klikać wiersze i oglądać zdjęcia; podgląd sam się odświeża, gdy pojawi się
wynik dla oglądanego zdjęcia. Pasek stanu na dole pokazuje postęp, etap (w trybie Auto), liczbę
znalezionych kodów według statusu i czas pracy; dziennik pod tabelą – szczegóły.
**■ Zatrzymaj** kończy pracę po zdjęciach, które są właśnie sprawdzane. Pozostałe dostają status
*pominięty*, a raport obejmuje już przetworzone (w trybie Auto – co najmniej wyniki szybkie).

### Tabela wyników i podgląd
- **Kliknięcie wiersza**: podgląd zdjęcia po prawej. Wybrany kod ma pogrubioną ramkę, a pod
  zdjęciem widać odtworzony kod.
- **Dwuklik na wierszu**: otwiera odtworzony kod PNG w domyślnej przeglądarce obrazów.
- **Dwuklik na podglądzie**: otwiera oryginalne zdjęcie.
- **Zaznaczanie kilku wierszy**: Ctrl + klik albo Shift + klik, Ctrl+A – wszystkie.
- **Prawy klik**: kopiowanie treści kodu do schowka (kilku zaznaczonych – każdy w osobnej linii),
  otwarcie kodu PNG albo oryginalnego zdjęcia oraz **Odzyskaj ten plik** / **Odzyskaj zaznaczone
  pliki** – pełna naprawa wybranych zdjęć (np. po trybie szybkim), kilka naraz. Wyniki zastępują
  wiersze tych zdjęć, a `raport.csv` jest zapisywany ponownie ze wszystkimi wynikami.
  **Zatrzymaj** przerywa także to odzyskiwanie.

Znacznik w pierwszej kolumnie: ● zielony = czytelny, ● pomarańczowy = naprawiony, ● czerwony =
częściowy, ■ czerwony = błąd, ● niebieski = w pracy, ○ szary = oczekuje / pominięty / brak kodów,
○ niebieski = czeka na odzyskiwanie. Tekst w tabeli ma zawsze pełny kontrast – kolor niesie tylko
znacznik, a nazwa statusu jest w kolumnie *Status*.

### Klawiatura
| Klawisz | Działanie |
|---|---|
| Ctrl+O / Ctrl+Shift+O | wybór folderu / plików |
| F5 | Start |
| Esc | Zatrzymaj |
| Ctrl+R | odzyskaj zaznaczone zdjęcia |
| Enter | otwórz odtworzony kod PNG |
| Ctrl+C | kopiuj treść zaznaczonych kodów |
| Shift+F10 / klawisz menu | menu wiersza |
| F1 | instrukcja |

### Wygląd
Okno ma motyw w stylu Windows 11 (jasny lub ciemny). Domyślnie wygląd zgadza się z ustawieniem
systemu (*Ustawienia → Personalizacja → Kolory → Tryb aplikacji*); zmienisz go w menu
**Widok → Motyw jasny / ciemny / systemowy**.

## 3. Statusy i jak je rozumieć

| Status | Znaczenie | Co zrobić |
|---|---|---|
| czytelny | Kod odczytany zwykłym czytnikiem | Nic. Wynik jest wiarygodny. |
| naprawiony | Kod był uszkodzony, wszystkie znaki odtworzono i potwierdzono | Wynik wiarygodny. W *Uwagach* może być potwierdzenie sumą kontrolną lub VIN. |
| częściowy | Brakuje końca kodu albo niektóre znaki są niepewne | Sprawdź ręcznie. *Uwagi* podają pozycje, np. `17 ('4', alt. 0/W)`: na 17. pozycji odczytano `4`, ale może to być `0` albo `W`. |
| brak kodów | Na zdjęciu nie znaleziono kodu | Zrób lepsze zdjęcie (patrz niżej). |
| błąd | Nie udało się wczytać pliku | Sprawdź, czy plik nie jest uszkodzony. |

### Odczyt częściowy – co program robi z nieczytelnymi znakami

Program **pomija nieczytelne fragmenty i odczytuje resztę**:

- **Code 39 / Code 128**: każdy znak jest odtwarzany z tych wierszy kresek, które w jego miejscu są
  czyste. Jeśli w jakimś miejscu nie zachował się żaden wiersz (kreski zniknęły na całej wysokości),
  pozostałe znaki są i tak odczytane, a pozycja jest oznaczona jako niepewna z najbardziej
  prawdopodobnymi alternatywami. Jeden brakujący znak może zostać ustalony z sumy kontrolnej
  (Code 128, VIN). Gdy brakuje końca kodu, zwracany jest odczytany początek.
- **Data Matrix**: moduły pod brudem lub rysą są pomijane jako „wymazane”, a korekcja odtwarza
  brakujące bajty. Jeśli zniszczeń jest więcej niż wynosi korekcja, program podaje **odczyt
  częściowy**: pewne bajty jako znaki, nieczytelne jako `?` (jeden `?` = jeden znak albo para cyfr).
  W *Uwagach* jest liczba nieczytelnych bajtów i pojemność korekcji danego rozmiaru.

## 4. Pliki wynikowe

| Plik | Opis |
|---|---|
| `raport.csv` | Lista wszystkich kodów. Kodowanie UTF-8, separator `;`, otwiera się dwuklikiem w Excelu. Kolumny: Plik, Nr, Format, Treść, Status, Uwagi, Obraz kodu, Tryb, Czas [s] (czas przetwarzania zdjęcia). |
| `<zdjęcie>_kodN_<treść>.png` | Czysty, odtworzony kod z opisem, gotowy do druku na etykiecie. |
| `<zdjęcie>_naprawione.jpg` | Zdjęcie z wklejonym czystym kodem. |
| `<zdjęcie>_podglad.jpg` | Zdjęcie z ponumerowanymi ramkami kodów. |

Przy przetwarzaniu podfolderów ich struktura jest odwzorowana w folderze wyników.

## 5. Jak zrobić dobre zdjęcie

- Fotografuj **prostopadle** do etykiety. Obrót jest korygowany automatycznie, ale perspektywa utrudnia odczyt.
- Kod powinien mieć na zdjęciu co najmniej **~500 px szerokości**, czyli ok. 3–4 px na najwęższą kreskę.
- Unikaj odblasków na kodzie. Przy metalowych obudowach pomaga światło padające z boku.
- Zdjęcie musi być **ostre**. Rozmycie łączy wąskie kreski.
- Jeśli kod jest porysowany, nie czyść go na siłę, żeby nie zetrzeć resztek nadruku. Ostrożnie usuń
  tylko luźny brud.

## 6. Tryb wiersza poleceń

```
KreskoFix.exe --cli <folder|plik> [<plik> …] [--wyniki <folder>] [--podfoldery] [--znane "tekst1;tekst2"]
              [--tryb szybki|auto|odzyskiwanie] [--limit-czasu <sekundy>] [--procesy N]
```

`--tryb` – w wierszu poleceń domyślny jest tryb **odzyskiwania** (pełny wynik w jednym przebiegu;
w oknie programu domyślny jest Auto).

`--procesy` – ile zdjęć przetwarzać naraz (domyślnie automatycznie, `1` = po kolei).

`--limit-czasu` ogranicza czas naprawy jednego zdjęcia (domyślnie 30 s, `0` = bez limitu). Gdy limit
zostanie przekroczony, w kolumnie Uwagi pojawia się *„sprawdzanie przerwane po limicie czasu”*.

Przykłady:
```
KreskoFix.exe --cli D:\Etykiety
KreskoFix.exe --cli D:\Etykiety --tryb szybki
KreskoFix.exe --cli D:\Etykiety --podfoldery --wyniki D:\Wyniki
KreskoFix.exe --cli D:\a.jpg D:\b.png
KreskoFix.exe --cli D:\etykieta.jpg --znane "AB1234567;XR42"
```
Domyślny tryb w wierszu poleceń to `odzyskiwanie`.
Kod wyjścia: `0` = przetworzono zdjęcia, `1` = brak zdjęć do przetworzenia, `2` = złe argumenty.

> W wersji `.exe` komunikaty trybu `--cli` nie są wypisywane w konsoli, bo program jest aplikacją
> okienkową. Wynik znajdziesz w `raport.csv`. Ze źródeł (`python kreskofix.py --cli …`)
> komunikaty są widoczne.

## 7. Najczęstsze pytania

**Program znalazł kod, ale treść jest inna niż na etykiecie.**
Jeśli status to *częściowy*, porównaj alternatywy w kolumnie *Uwagi*. Przy statusie *naprawiony*
zgłoś zdjęcie jako błąd (zgłoszenie na GitHubie). To sytuacja, której testy mają zapobiegać.

**Data Matrix ma status „częściowy”.**
Zniszczonych bajtów jest więcej, niż wynosi korekcja. Co można zrobić:
1. Wpisz w **Znane fragmenty** tekst z nadruku obok kodu (numer części, seryjny, data).
2. Zrób kilka zdjęć z różnym oświetleniem (światło z boku wydobywa przetarty nadruk). Program
   przetwarza każde osobno – jeśli brud zasłania różne miejsca, jedno ze zdjęć może wystarczyć.
3. Zdjęcie z kamery (np. inspekcyjnej): ustaw kamerę jak najbardziej prostopadle i możliwie blisko,
   bez cyfrowego powiększenia.

**Kod QR / Aztec / PDF417 nie jest odczytany.**
Te kody są tylko odczytywane (z ich własną korekcją błędów), nie naprawiane. Spróbuj zrobić
zdjęcie bliżej i ostrzej.

**Dlaczego przetwarzanie trwa kilkanaście sekund?**
Program sprawdza każdy obszar przypominający kod, wiersz po wierszu i przy wielu przesunięciach.
Zdjęcia z dużą liczbą rys i napisów mają więcej takich obszarów.
