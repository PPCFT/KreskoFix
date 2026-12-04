# -*- coding: utf-8 -*-
"""Generuje syntetyczne zdjęcia przykładowe (repozytorium nie zawiera żadnych zdjęć).
Użycie: python tools/make_examples.py [folder]   (domyślnie: przyklady/)
Wszystkie treści są fikcyjne; VIN to publiczny przykład testowy."""
import os
import sys

ROOT = os.path.join(os.path.dirname(__file__), '..')
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, 'tests'))
import cv2  # noqa: E402

from helpers import c39_symbols, c128_values, damaged_photo, dm_photo, zxing_image  # noqa: E402

out = sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, 'przyklady')
os.makedirs(out, exist_ok=True)
items = {
    'etykieta_vin_code39.png': damaged_photo('Code 39', c39_symbols('I1HGBH41JXMN109186'), seed=3, mode='harsh'),
    'czesc_pn_code128.png': damaged_photo('Code 128', c128_values('PN-4711-0815-AB'), seed=5, mode='harsh'),
    'sterownik_dm_smuga.png': dm_photo('SN 2026-000123 PN AB1234567', seed=4, smear=0.15, rect=True)[0],
}
qr = zxing_image('https://example.com/kreskofix', 'QRCode', scale=6)
items['qr_czytelny.png'] = cv2.copyMakeBorder(qr, 60, 60, 60, 60, cv2.BORDER_CONSTANT, value=255)
for name, img in items.items():
    cv2.imwrite(os.path.join(out, name), img)
    print(os.path.join(out, name))
