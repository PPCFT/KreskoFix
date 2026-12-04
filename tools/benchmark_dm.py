# -*- coding: utf-8 -*-
"""Benchmark odtwarzania Data Matrix na syntetycznych zdjęciach ze smugą brudu.
Użycie: python tools/benchmark_dm.py [liczba_na_poziom]"""
import os
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'tests'))
import zxingcpp  # noqa: E402

import dm_repair as dr  # noqa: E402
from helpers import dm_photo  # noqa: E402

N = int(sys.argv[1]) if len(sys.argv) > 1 else 10
t0 = time.time()
print('smuga  przypadki  zxing  naprawione  błędne  częściowe/brak')
for smear in (0.1, 0.2, 0.3, 0.4):
    st = dict(zx=0, ok=0, wrong=0, rest=0)
    for i in range(N):
        text = f'SN{i:03d}-{int(smear * 100)}-PNAB1234567'
        g, s = dm_photo(text, 100 + i, smear, i % 2 == 1)
        st['zx'] += any(b.text == text for b in zxingcpp.read_barcodes(g))
        res = [r for r in dr.find_and_repair(g) if r.status != 'częściowy']
        if any(r.text == text for r in res):
            st['ok'] += 1
        elif res:
            st['wrong'] += 1
        else:
            st['rest'] += 1
    print(f"{smear:4.0%}   {N:6d}   {st['zx']:5d}   {st['ok']:8d}   {st['wrong']:6d}   {st['rest']:8d}")
print(f'czas {time.time() - t0:.0f} s')
