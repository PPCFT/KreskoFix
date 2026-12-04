# -*- coding: utf-8 -*-
"""Odczyt wszystkich popularnych formatów (kody czytelne)."""
import cv2
import numpy as np
import pytest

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
