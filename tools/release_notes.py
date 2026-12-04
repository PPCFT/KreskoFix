# -*- coding: utf-8 -*-
"""Opis wydania na GitHubie (z CHANGELOG.md) i plik CZYTAJ_MNIE.txt do paczki ZIP.
Użycie:
  python tools/release_notes.py <wersja> [SHA256SUMS.txt]   → opis wydania (Markdown)
  python tools/release_notes.py --czytaj-mnie <wersja>       → CZYTAJ_MNIE.txt"""
import os
import re
import sys

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
sys.path.insert(0, ROOT)
from app_info import AUTHOR, LICENSE  # noqa: E402

REPO = 'https://github.com/PPCFT/KreskoFix'


def changelog_section(version):
    with open(os.path.join(ROOT, 'CHANGELOG.md'), encoding='utf-8') as f:
        text = f.read()
    m = re.search(rf'^## {re.escape(version)}\b.*?$(.*?)(?=^## |\Z)', text, re.M | re.S)
    return m.group(1).strip() if m else ''


def notes(version, sums=None):
    out = [f'## KreskoFix {version}', '',
           'Odczyt kodów kreskowych i 2D ze zdjęć oraz odtwarzanie uszkodzonych kodów '
           'Code 39, Code 128 i Data Matrix. Wersja przenośna dla Windows 10/11 – bez instalacji.', '']
    sec = changelog_section(version)
    if sec:
        out += ['### Zmiany', '', sec.replace('### ', '#### '), '']
    out += ['### Instalacja', '',
            f'1. Pobierz `KreskoFix-{version}-win64.zip` i rozpakuj.',
            '2. Uruchom `KreskoFix.exe`.', '',
            'Plik nie jest podpisany cyfrowo, więc Windows SmartScreen może pokazać ostrzeżenie – '
            'kliknij **Więcej informacji → Uruchom mimo to**. '
            'Plik `.exe` został zbudowany automatycznie przez GitHub Actions z kodu tego wydania.', '']
    if sums and os.path.exists(sums):
        with open(sums, encoding='ascii') as f:
            out += ['### Sumy kontrolne SHA-256', '', '```', f.read().strip(), '```',
                    'Sprawdzenie w PowerShell: `Get-FileHash .\\KreskoFix-' + version + '-win64.zip`', '']
    out += ['### Dokumentacja', '',
            f'[README]({REPO}/blob/main/README.md) · [Instrukcja]({REPO}/blob/main/docs/INSTRUKCJA.md) · '
            f'[Algorytm]({REPO}/blob/main/docs/ALGORYTM.md) · [Testy]({REPO}/blob/main/docs/TESTY.md) · '
            f'[Historia zmian]({REPO}/blob/main/CHANGELOG.md)', '',
            f'Autor: {AUTHOR} · Licencja: {LICENSE}']
    return '\n'.join(out)


def czytaj_mnie(version):
    return f'''KreskoFix {version} – wersja przenośna
Autor: {AUTHOR} · Licencja: {LICENSE} (open source)
=====================================================

KreskoFix.exe działa bez instalacji (Windows 10/11).

1. Uruchom KreskoFix.exe (albo przeciągnij na niego zdjęcia lub folder).
2. Kliknij „Folder…” (cały folder) albo „Pliki…” (jedno lub kilka zdjęć).
3. Opcjonalnie wpisz „Znane fragmenty treści” (np. numer z nadruku obok kodu
   Data Matrix, kilka oddziel średnikiem) – pomaga odtworzyć mocno zniszczony kod.
4. Wybierz tryb i kliknij „Start”:
     Szybki        tylko czytelne kody, ok. 0,5 s na zdjęcie
     Auto          najpierw szybkie wyniki wszystkich zdjęć, potem w tle naprawa (domyślny)
     Odzyskiwanie  od razu pełna naprawa uszkodzonych kodów
5. Kliknij wiersz, żeby zobaczyć podgląd zdjęcia z zaznaczonym kodem.
   Dwuklik otwiera odtworzony kod, prawy klik daje więcej opcji
   (np. „Odzyskaj ten plik” – pełna naprawa zdjęcia; Ctrl/Shift + klik
   zaznacza kilka zdjęć). Menu Widok: motyw jasny / ciemny.

Program odczytuje wszystkie popularne kody (1D, QR, Data Matrix, Aztec, PDF417…)
i odtwarza uszkodzone kody Code 39, Code 128 i Data Matrix (rysy, brud, przetarcia).

Wyniki trafiają do folderu _naprawione_kody: raport.csv, czyste kody PNG,
zdjęcia z wklejonymi kodami i podglądy.

Statusy:
  czytelny    odczytany normalnie
  naprawiony  odtworzony w całości i sprawdzony (suma kontrolna / korekcja błędów)
  częściowy   sprawdź ręcznie (niepewne pozycje i alternatywy w kolumnie Uwagi;
              w Data Matrix nieczytelne bajty oznaczone jako ?)

Dokumentacja: {REPO}
Licencje bibliotek: LICENCJE_ZEWNETRZNE.md
'''


if __name__ == '__main__':
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8')
    a = sys.argv[1:]
    if a and a[0] == '--czytaj-mnie':
        print(czytaj_mnie(a[1]), end='')
    else:
        print(notes(a[0], a[1] if len(a) > 1 else None))
