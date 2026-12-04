# -*- coding: utf-8 -*-
"""Naprawa uszkodzonych kodów na syntetycznych, deterministycznych zdjęciach.

Uszkodzenia są tak dobrane, że ŻADEN wiersz nie jest czysty na całej długości kodu,
więc zwykły czytnik (zxing) nie potrafi go odczytać – musi zadziałać naprawa."""
import numpy as np
import pytest

import barcode_repair as br
from helpers import c39_symbols, c128_values, damaged_photo, to_rgb

CASES_39 = [('0WM29Z61FC9ZA1M', 2), ('436BBYE56HPR5R9AL', 4), ('7GEXN6US', 10),
            ('BKU2GHU00W3P', 104), ('831ABHCACMSL', 108), ('1HGBH41JXMN109186', 7)]
CASES_128 = [('MLUMZAXRW7', 1), ('H1LYM7ZL-E', 3), ('P07EJ9JK1U', 5), ('WI6P37FJ6ES', 107)]


def _run(img):
    return br.process(to_rgb(img))


def consistent(f, text):
    """Odczyt zgodny z prawdą: identyczny, albo różni się tylko na pozycjach
    oznaczonych jako niepewne, a prawidłowy znak jest wśród podanych alternatyw."""
    if f.text == text:
        return True
    if f.status == 'naprawiony' or len(f.text) != len(text) or f.alts is None:
        return False
    return all(a == b or (i in f.unsure and b in f.alts[i]) for i, (a, b) in enumerate(zip(f.text, text)))


@pytest.mark.parametrize('text,seed', CASES_39)
def test_repair_code39_harsh(text, seed):
    img = damaged_photo('Code 39', c39_symbols(text), seed=seed)
    assert not any(b.text == text for b in br._zxing(img)), 'test za łatwy – zxing czyta sam'
    found = _run(img)
    hit = [f for f in found if consistent(f, text)]
    assert hit, [(f.text, f.status, f.unsure) for f in found]
    assert hit[0].status in ('naprawiony', 'częściowy')


@pytest.mark.parametrize('text,seed', CASES_128)
def test_repair_code128_harsh(text, seed):
    img = damaged_photo('Code 128', c128_values(text), seed=seed)
    found = _run(img)
    hit = [f for f in found if f.text == text]
    assert hit, [(f.text, f.status) for f in found]
    assert hit[0].status == 'naprawiony'


@pytest.mark.parametrize('seed', range(20, 32))
def test_never_wrong_when_marked_repaired(seed):
    """Najważniejsza właściwość: status „naprawiony” nigdy nie oznacza błędnej treści."""
    rng = np.random.default_rng(seed)
    if seed % 2:
        text = ''.join(rng.choice(list('ABCDEFGHJKLMNPRSTUVWXYZ0123456789-'), size=int(rng.integers(6, 13))))
        img = damaged_photo('Code 128', c128_values(text), seed=seed)
    else:
        text = ''.join(rng.choice(list('0123456789ABCDEFGHJKLMNPRSTUVWXYZ'), size=int(rng.integers(8, 18))))
        img = damaged_photo('Code 39', c39_symbols(text), seed=seed)
    for f in _run(img):
        if f.status == 'naprawiony':
            assert f.text == text


def test_vin_label_is_validated():
    img = damaged_photo('Code 39', c39_symbols('I1HGBH41JXMN109186'), seed=7, mode='band')
    f = [x for x in _run(img) if x.text == 'I1HGBH41JXMN109186']
    assert f
    assert any('VIN' in n and 'zgodna' in n for n in f[0].notes) or f[0].status == 'czytelny'


def test_clean_rotated_code_is_read():
    img = damaged_photo('Code 39', c39_symbols('ROT-45'), seed=1, angle=45, mode='none')
    assert any(f.text == 'ROT-45' for f in _run(img))


def test_blank_image_has_no_codes():
    img = np.full((600, 800), 200, np.uint8)
    assert _run(img) == []


def test_paste_and_annotate_shapes():
    text = '7GEXN6US'
    img = damaged_photo('Code 39', c39_symbols(text), seed=10)
    rgb = to_rgb(img)
    found = br.process(rgb)
    out = br.paste_codes(rgb, found)
    ann = br.annotate(rgb, found)
    assert out.shape == rgb.shape and ann.shape == rgb.shape
    assert not np.array_equal(out, rgb)            # kod został wklejony


@pytest.mark.parametrize('seed', [3, 7, 11])
def test_no_ghost_codes_inside_real_code(seed):
    """Fałszywy „start” w środku kodu (np. znak * powstały z fragmentu kresek)
    nie może dawać dodatkowego odczytu – wymagana strefa ciszy przed startem."""
    text = 'T00XK4815Q7MMW'
    img = damaged_photo('Code 39', c39_symbols(text), seed=seed, mode='band')
    found = _run(img)
    assert len(found) == 1, [(f.text, f.status) for f in found]


def test_quiet_zone_check():
    V = np.zeros((4, 100), np.float32)
    grp = [(r, 50, 70, '*', None) for r in range(4)]
    assert br._quiet_left(V, grp)
    V[:, 30:48] = 1.0                     # ciemne kreski tuż przed „startem”
    assert not br._quiet_left(V, grp)
