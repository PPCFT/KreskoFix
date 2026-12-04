# -*- coding: utf-8 -*-
"""
Benchmark skuteczności naprawy na syntetycznie uszkodzonych kodach.

    python tools/benchmark.py [liczba_przypadków] [tryb: harsh|band]

Każdy przypadek: losowa treść, Code 39 lub Code 128, losowy obrót ±20°, szum, rysy,
uszkodzenia (harsh: żaden wiersz nie jest czysty na całej długości kodu).
"""
import os
import sys
import time

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.dirname(HERE), os.path.join(os.path.dirname(HERE), 'tests')]

import barcode_repair as br  # noqa: E402
from helpers import c39_symbols, c128_values, damaged_photo, to_rgb  # noqa: E402


def main(n=40, mode='harsh'):
    stats = dict(ok=0, partial_ok=0, wrong_repaired=0, wrong_partial=0, none=0, zxing=0)
    t0 = time.time()
    for seed in range(1000, 1000 + n):
        rng = np.random.default_rng(seed)
        if seed % 2:
            text = ''.join(rng.choice(list('ABCDEFGHJKLMNPRSTUVWXYZ0123456789-'), size=int(rng.integers(6, 14))))
            img = damaged_photo('Code 128', c128_values(text), seed=seed, mode=mode)
        else:
            text = ''.join(rng.choice(list('0123456789ABCDEFGHJKLMNPRSTUVWXYZ'), size=int(rng.integers(8, 18))))
            img = damaged_photo('Code 39', c39_symbols(text), seed=seed, mode=mode)
        if any(b.text == text for b in br._zxing(img)):
            stats['zxing'] += 1
        found = br.process(to_rgb(img))
        exact = [f for f in found if f.text == text]
        if exact and exact[0].status != 'częściowy':
            stats['ok'] += 1
            res = 'OK'
        elif exact:
            stats['partial_ok'] += 1
            res = 'częściowy (treść poprawna)'
        elif any(f.status == 'naprawiony' and len(f.text) >= len(text) - 1 for f in found):
            stats['wrong_repaired'] += 1
            res = 'BŁĘDNY „naprawiony”'
        elif found:
            stats['wrong_partial'] += 1
            res = 'częściowy (do sprawdzenia)'
        else:
            stats['none'] += 1
            res = 'nie znaleziono'
        print(f'{seed}  {text:<18} {res:<28} {[(f.text, f.status) for f in found]}')
    print('\nWYNIKI', mode, n, 'przypadków, czas', round(time.time() - t0), 's')
    for k, v in stats.items():
        print(f'  {k:<16} {v:>4}  ({100 * v / n:.0f}%)')
    return stats


if __name__ == '__main__':
    main(int(sys.argv[1]) if len(sys.argv) > 1 else 40, sys.argv[2] if len(sys.argv) > 2 else 'harsh')
