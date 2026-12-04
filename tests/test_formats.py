# -*- coding: utf-8 -*-
"""Odczyt wszystkich popularnych formatów (kody czytelne)."""
import cv2
import numpy as np
import pytest
import zxingcpp

import barcode_repair as br
from helpers import to_rgb, zxing_image

FORMATS = [
    ('QRCode', 'https://example.org/test?id=42', 'QR Code'),
    ('DataMatrix', 'DM-0123456789', 'Data Matrix'),
    ('Aztec', 'Aztec sample', 'Aztec'),
    ('PDF417', 'PDF417 sample text', 'PDF417'),
    ('EAN13', '5901234123457', 'EAN-13'),
    ('EAN8', '96385074', 'EAN-8'),
    ('UPCA', '036000291452', 'UPC-A'),
    ('ITF', '00012345678905', 'ITF'),
    ('Code93', 'CODE93 TEST', 'Code 93'),
    ('Codabar', 'A40156B', 'Codabar'),
    ('Code128', 'Code 128 test', 'Code 128'),
    ('Code39', 'CODE39 TEST', 'Code 39'),
]


def _photo(img, angle=0.0, pad=120):
    h, w = img.shape
    c = np.full((h + 2 * pad, w + 2 * pad), 255, np.uint8)
    c[pad:pad + h, pad:pad + w] = img
    if angle:
        M = cv2.getRotationMatrix2D((c.shape[1] / 2, c.shape[0] / 2), angle, 1.0)
        c = cv2.warpAffine(c, M, (c.shape[1], c.shape[0]), borderValue=255)
    return c


@pytest.mark.parametrize('fmt,text,name', FORMATS)
def test_reads_format(fmt, text, name):
    img = _photo(zxing_image(text, fmt, scale=4), angle=8)
    found = br.process(to_rgb(img))
    hit = [f for f in found if f.text.endswith(text) or text.endswith(f.text)]
    assert hit, [(f.format, f.text) for f in found]
    if name == 'UPC-A':
        assert hit[0].format in ('UPC-A', 'EAN-13')   # UPC-A jest podzbiorem EAN-13
    else:
        assert name.split()[0] in hit[0].format
    assert hit[0].status == 'czytelny'


def test_many_codes_in_one_photo():
    tiles = [zxing_image(t, f, scale=3) for f, t, _ in FORMATS[:5]]
    H = max(t.shape[0] for t in tiles) + 40
    W = sum(t.shape[1] + 60 for t in tiles)
    canvas = np.full((H, W), 255, np.uint8)
    x = 30
    for t in tiles:
        canvas[20:20 + t.shape[0], x:x + t.shape[1]] = t
        x += t.shape[1] + 60
    found = br.process(to_rgb(_photo(canvas, pad=60)))
    texts = {f.text for f in found}
    for f, t, _ in FORMATS[:5]:
        assert t in texts, (f, texts)


def test_inverted_qr_is_read():
    img = 255 - _photo(zxing_image('INVERTED', 'QRCode', scale=5))
    assert any(f.text == 'INVERTED' for f in br.process(to_rgb(img)))


def _clutter(h, w, seed):
    """Tło przypominające komorę silnika: szum, plamy i włókna."""
    rng = np.random.default_rng(seed)
    bg = cv2.GaussianBlur(rng.normal(110, 40, (h, w)).astype(np.float32), (0, 0), 6)
    for _ in range(120):
        p = rng.integers(0, [w, h])
        q = p + rng.integers(-80, 80, 2)
        cv2.line(bg, tuple(int(v) for v in p), tuple(int(v) for v in q), float(rng.integers(30, 230)), 1)
    return bg


def thick_barcode_photo():
    """Duży kod 1D „352” (grube kreski, zdjęcie z bliska) pod kątem 50° na tle."""
    img = np.asarray(br.generate('Code 39', list('*352*'), narrow=16, height=450, quiet=60))
    bg = _clutter(1500, 2000, 1)
    lab = np.full((img.shape[0] + 40, img.shape[1] + 40), 235, np.float32)
    lab[20:-20, 20:-20] = img
    R = cv2.getRotationMatrix2D((lab.shape[1] / 2, lab.shape[0] / 2), 50, 1.0)
    R[:, 2] += [1000 - lab.shape[1] / 2, 750 - lab.shape[0] / 2]
    m = cv2.warpAffine(np.ones_like(lab), R, (2000, 1500))
    w = cv2.warpAffine(lab, R, (2000, 1500))
    return np.clip(np.where(m > 0.5, w, bg), 0, 255).astype(np.uint8)


BLURRED_QR_TEXT = '1234567890ABCDEF      000000'


def blurred_qr_photo():
    """Mały, rozmyty QR (≈4 px na moduł) na dużym zdjęciu z tłem."""
    qr = zxing_image(BLURRED_QR_TEXT, 'QRCode', scale=4).astype(np.float32)
    qr = np.pad(qr, 24, constant_values=255)
    photo = _clutter(1500, 2000, 2)
    photo[900:900 + qr.shape[0] + 40, 1200:1200 + qr.shape[1] + 60] = 225
    photo[920:920 + qr.shape[0], 1230:1230 + qr.shape[1]] = qr * 0.6 + 72
    photo = cv2.GaussianBlur(photo, (0, 0), 2.0)
    return np.clip(photo + np.random.default_rng(3).normal(0, 6, photo.shape), 0, 255).astype(np.uint8)


def test_thick_barcode_at_45_degrees():
    """Duży kod 1D pod kątem ~50° – zxing czyta tylko ±15°."""
    photo = thick_barcode_photo()
    assert not [b for b in zxingcpp.read_barcodes(photo) if b.text == '352']
    found = br.process(cv2.cvtColor(photo, cv2.COLOR_GRAY2RGB))
    assert any(f.text == '352' for f in found)


def test_small_blurred_qr_in_large_photo():
    """Mały, rozmyty QR na dużym zdjęciu z tłem – czytany z powiększonego wycinka."""
    found = br.process(cv2.cvtColor(blurred_qr_photo(), cv2.COLOR_GRAY2RGB))
    assert any(f.format == 'QR Code' and f.text == BLURRED_QR_TEXT for f in found)
