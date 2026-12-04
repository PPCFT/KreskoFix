# -*- coding: utf-8 -*-
"""Pomiar szybkości trybów szybkiego i odzyskiwania na stałym zestawie syntetycznych zdjęć 2000×1500 px.
Użycie: python tools/benchmark_speed.py [powtórzenia]"""
import os
import sys
import time

import cv2
import numpy as np

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, 'tests'))
import barcode_repair as br  # noqa: E402
from helpers import c39_symbols, damaged_photo, zxing_image  # noqa: E402
from test_formats import _clutter, blurred_qr_photo, thick_barcode_photo  # noqa: E402


def _on_clutter(img, seed, x=700, y=500):
    bg = _clutter(1500, 2000, seed)
    h, w = img.shape
    bg[y - 20:y + h + 20, x - 30:x + w + 30] = 235
    bg[y:y + h, x:x + w] = img
    return np.clip(bg, 0, 255).astype(np.uint8)


def cases():
    qr = np.pad(zxing_image('https://example.com/kreskofix', 'QRCode', 6), 30, constant_values=255)
    c128 = np.pad(zxing_image('PN-4711-0815-AB', 'Code128', 3), 30, constant_values=255)
    dmg = damaged_photo('Code 39', c39_symbols('7GEXN6US'), seed=0)
    dmg = cv2.resize(dmg, None, fx=900 / dmg.shape[1], fy=900 / dmg.shape[1])
    return [
        ('czytelny QR', _on_clutter(qr, 3), 'https://example.com/kreskofix'),
        ('czytelny Code 128', _on_clutter(c128, 4), 'PN-4711-0815-AB'),
        ('Code 39 pod kątem 50°', thick_barcode_photo(), '352'),
        ('mały rozmyty QR', blurred_qr_photo(), '1234567890ABCDEF      000000'),
        ('uszkodzony Code 39', _on_clutter(dmg, 5, 500, 400), '7GEXN6US'),
        ('bez kodów', np.clip(_clutter(1500, 2000, 6), 0, 255).astype(np.uint8), None),
    ]


def main(reps=3):
    rows = []
    br.process(np.full((300, 300, 3), 255, np.uint8), mode='szybki')     # rozgrzewka
    for name, img, text in cases():
        rgb = cv2.cvtColor(img, cv2.COLOR_GRAY2RGB)
        line = [name]
        for mode in br.MODES:
            ts, hit = [], None
            for _ in range(reps if mode == 'szybki' else 1):
                t = time.perf_counter()
                found = br.process(rgb, mode=mode)
                ts.append(time.perf_counter() - t)
                hit = next((f.status for f in found if f.text == text), None) if text else \
                    ('—' if not found else 'fałszywy!')
            line.append(f'{min(ts):.2f} s ({hit or "nie znaleziono"})')
        rows.append(line)
    print('| Zdjęcie | Szybki | Odzyskiwanie |')
    print('|---|---|---|')
    for r in rows:
        print('| ' + ' | '.join(r) + ' |')


if __name__ == '__main__':
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8')
    main(int(sys.argv[1]) if len(sys.argv) > 1 else 3)
