# -*- coding: utf-8 -*-
"""Tryb szybki (tylko czytelne kody) i tryb odzyskiwania (pełna naprawa)."""
import csv
import time

import cv2
import numpy as np
import pytest

import barcode_repair as br
import kreskofix as app
from helpers import c39_symbols, damaged_photo, to_rgb, zxing_image
from test_formats import (BLURRED_QR_TEXT, FORMATS, _photo, blurred_qr_photo,
                          thick_barcode_photo)


@pytest.mark.parametrize('fmt,text,name', FORMATS)
def test_fast_mode_reads_every_readable_format(fmt, text, name):
    img = _photo(zxing_image(text, fmt, scale=4), angle=8)
    found = br.process(to_rgb(img), mode='szybki')
    assert any(f.text.endswith(text) or text.endswith(f.text) for f in found), \
        [(f.format, f.text) for f in found]


def test_fast_mode_thick_barcode_at_angle():
    found = br.process(cv2.cvtColor(thick_barcode_photo(), cv2.COLOR_GRAY2RGB), mode='szybki')
    assert any(f.text == '352' for f in found)


def test_fast_mode_small_blurred_qr():
    found = br.process(cv2.cvtColor(blurred_qr_photo(), cv2.COLOR_GRAY2RGB), mode='szybki')
    assert any(f.text == BLURRED_QR_TEXT for f in found)


def test_fast_mode_many_codes_in_one_photo():
    tiles = [zxing_image(t, f, scale=3) for f, t, _ in FORMATS[:6]]
    H = max(t.shape[0] for t in tiles) + 40
    W = sum(t.shape[1] + 60 for t in tiles)
    canvas = np.full((H, W), 255, np.uint8)
    x = 30
    for t in tiles:
        canvas[20:20 + t.shape[0], x:x + t.shape[1]] = t
        x += t.shape[1] + 60
    texts = {f.text for f in br.process(to_rgb(_photo(canvas, pad=60)), mode='szybki')}
    for _, t, _ in FORMATS[:6]:
        assert t in texts


@pytest.mark.parametrize('seed', range(4))
def test_fast_mode_never_repairs(seed):
    """Tryb szybki zwraca tylko kody odczytane normalnie – nigdy „naprawiony” ani „częściowy”."""
    img = damaged_photo('Code 39', c39_symbols('7GEXN6US'), seed=seed)
    for f in br.process(to_rgb(img), mode='szybki'):
        assert f.status == 'czytelny'


def test_damaged_code_needs_recovery_mode():
    img = to_rgb(damaged_photo('Code 39', c39_symbols('7GEXN6US'), seed=0))
    assert not any(f.text == '7GEXN6US' for f in br.process(img, mode='szybki'))
    assert any(f.text == '7GEXN6US' for f in br.process(img, mode='odzyskiwanie'))


def test_fast_mode_is_fast_on_large_photo_without_codes():
    rng = np.random.default_rng(0)
    bg = cv2.GaussianBlur(rng.normal(120, 40, (1500, 2000)).astype(np.float32), (0, 0), 5)
    img = to_rgb(np.clip(bg, 0, 255).astype(np.uint8))
    br.process(img, mode='szybki')                 # rozgrzewka (pula wątków, import)
    t = time.perf_counter()
    assert br.process(img, mode='szybki') == []
    assert time.perf_counter() - t < 3.0           # z zapasem na wolne maszyny CI


def test_unknown_mode_is_rejected():
    with pytest.raises(ValueError):
        br.process(np.zeros((50, 50, 3), np.uint8), mode='turbo')


def test_cli_mode_and_report_columns(tmp_path):
    from PIL import Image
    Image.fromarray(np.pad(zxing_image('QR-FAST', 'QRCode', 6), 60, constant_values=255)).save(tmp_path / 'qr.png')
    Image.fromarray(np.full((200, 300), 230, np.uint8)).save(tmp_path / 'empty.png')
    out = tmp_path / 'wyniki'
    assert app.cli([str(tmp_path), '--wyniki', str(out), '--tryb', 'szybki']) == 0
    with open(out / 'raport.csv', encoding='utf-8-sig') as fh:
        rep = list(csv.DictReader(fh, delimiter=';'))
    qr = [r for r in rep if r['Treść'] == 'QR-FAST']
    assert qr and qr[0]['Tryb'] == 'szybki' and qr[0]['Status'] == 'czytelny'
    assert float(qr[0]['Czas [s]'].replace(',', '.')) >= 0
    empty = [r for r in rep if r['Plik'] == 'empty.png']
    assert empty and 'trybu odzyskiwania' in empty[0]['Uwagi']
    assert app.cli([str(tmp_path), '--tryb', 'turbo']) == 2
