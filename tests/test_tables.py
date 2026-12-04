# -*- coding: utf-8 -*-
"""Tablice symboli porównane z niezależną implementacją referencyjną (zxing-cpp)."""
import numpy as np
import pytest
import zxingcpp

import barcode_repair as br
from helpers import c128_values, runs, zxing_image

C39_DATA = [c for c in br.C39 if c != '*']


def test_code39_table_structure():
    assert len(br.C39) == 44                      # 43 znaki + start/stop
    for ch, p in br.C39.items():
        assert len(p) == 9, ch                    # 5 kresek + 4 przerwy
        assert p.count('w') == 3, ch              # „3 z 9” – stąd nazwa Code 39
    assert len(set(br.C39.values())) == 44        # wzorce unikalne


@pytest.mark.parametrize('ch', C39_DATA)
def test_code39_pattern_matches_zxing(ch):
    """Wzorzec znaku == wzorzec wygenerowany przez zxing-cpp (wąska=1, szeroka=2 moduły)."""
    if ch in '$/+%':
        pytest.skip('znaki sterujące trybu Full ASCII – zxing koduje je inaczej')
    w = runs(zxing_image(ch, 'Code39')[0])
    # * ch * – 3 znaki po 9 elementów + 2 przerwy międzyznakowe
    assert len(w) == 29
    seg = w[10:19]
    pat = ''.join('w' if x > 1 else 'n' for x in seg)
    assert pat == br.C39[ch]
    assert ''.join('w' if x > 1 else 'n' for x in w[:9]) == br.C39['*']


def test_code128_table_structure():
    assert len(br.C128) == 107
    for i, m in enumerate(br.C128_MODS):
        assert sum(m) == (13 if i == br.C128_STOP else 11), i
        assert all(1 <= k <= 4 for k in m), i
    assert len(set(br.C128[:106])) == 106


def test_code128_edge_index_covers_all():
    vals = [v for lst in br.C128_EDGE.values() for v, _ in lst]
    assert sorted(vals) == list(range(106))


@pytest.mark.parametrize('start,vals', [
    (104, list(range(0, 96))),                     # zestaw B: wszystkie wartości 0..95
    (105, list(range(0, 100))),                    # zestaw C: pary cyfr 00..99
])
def test_code128_all_symbols_roundtrip_zxing(start, vals):
    """Każdy wzorzec Code 128 renderowany przez nas jest poprawnie czytany przez zxing."""
    for v in vals:
        seq = [start, v]
        chk = (seq[0] + v) % 103
        img = br.generate('Code 128', seq + [chk, br.C128_STOP], narrow=3, height=80)
        res = zxingcpp.read_barcodes(img)
        assert res, v
        assert res[0].text == br._c128_text(seq), v


@pytest.mark.parametrize('text', ['HELLO-123', 'AB', '1234567890', 'abc xyz 09'])
def test_code128_read_zxing_generated(text):
    """Nasz dekoder (szablony) czyta kod wygenerowany przez zxing."""
    im = zxing_image(text, 'Code128', scale=4)
    band = np.repeat(im[:1], 40, axis=0).astype(np.uint8)
    band = np.pad(band, ((20, 20), (60, 60)), constant_values=255)
    res = br.repair_crop(band)
    assert res and res[0]['format'] == 'Code 128'
    assert res[0]['text'] == text
    assert res[0]['valid']
