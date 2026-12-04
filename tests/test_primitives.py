# -*- coding: utf-8 -*-
"""Funkcje pomocnicze silnika."""
import numpy as np
import pytest
import zxingcpp

import barcode_repair as br
from helpers import c39_symbols, c128_values


def test_render_coverage_and_length():
    t = br.render([1, 1, 1], 30)
    assert t.shape == (30,)
    assert np.allclose(t[:10], 1) and np.allclose(t[10:20], 0) and np.allclose(t[20:], 1)
    t = br.render([1, 2], 3)                 # kreska 1/3, przerwa 2/3
    assert t[0] == pytest.approx(1.0) and t[2] == pytest.approx(0.0)


def test_runs_of_marks_invalid():
    b = np.array([0, 1, 1, 0, 0, 1], bool)
    valid = np.array([1, 1, 1, 1, 0, 1], bool)
    cols, st, ln = br.runs_of(b, valid)
    assert list(cols) == [0, 1, 0, -1, 1]
    assert list(ln) == [1, 2, 1, 1, 1]


def test_binarize_simple_profile():
    v = np.zeros((1, 60), np.float32)
    v[0, 10:14] = 1
    v[0, 30:40] = 1
    B, valid = br.binarize(v, 15)
    assert B[0, 11] and B[0, 35] and not B[0, 20]


def test_lin_model():
    f = br.lin_model([(0, 10), (100, 20), (200, 30)], 5)
    assert f(50) == pytest.approx(15)
    assert br.lin_model([], 7)(123) == 7


def test_cluster_candidates_groups_by_position():
    c = [(r, 100 + (r % 2), 140, 'A', None) for r in range(5)] + [(9, 200, 240, 'B', None)]
    cl = br.cluster_candidates(c, 3)
    assert len(cl) == 2
    assert cl[0]['sym'] == 'A' and cl[0]['votes'] == 5


@pytest.mark.parametrize('fmt,symbols,text', [
    ('Code 39', c39_symbols('ABC-123'), 'ABC-123'),
    ('Code 39', c39_symbols('I1HGBH41JXMN109186'), 'I1HGBH41JXMN109186'),
    ('Code 128', c128_values('Hello 128'), 'Hello 128'),
    ('Code 128', c128_values('', 105)[:1] + [12, 34] + [((105 + 12 + 68) % 103), br.C128_STOP], '1234'),
])
def test_generate_is_readable(fmt, symbols, text):
    img = br.generate(fmt, symbols, narrow=3, height=100, label=text)
    assert any(r.text == text for r in zxingcpp.read_barcodes(img))
    assert br.verify(fmt, symbols, text)


def test_format_names():
    class F:
        def __init__(s, f):
            s.format = f
    assert br.format_name(F('BarcodeFormat.QRCode')) == 'QR Code'
    assert br.format_name(F('Code 128')) == 'Code 128'
    assert br.is_matrix('Data Matrix') and br.is_matrix('QR Code') and not br.is_matrix('EAN-13')
