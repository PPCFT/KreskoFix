# -*- coding: utf-8 -*-
"""Data Matrix: kodek (RS, rozmieszczenie, treść) i odtwarzanie ze zdjęć."""
import random

import cv2
import numpy as np
import pytest
import zxingcpp

import dm_codec as dc
import dm_repair as dr
from helpers import dm_photo


def zx_symbol(text):
    """Symbol wygenerowany przez zxing-cpp → macierz bez strefy ciszy."""
    b = zxingcpp.create_barcode(text, zxingcpp.BarcodeFormat.DataMatrix)
    im = np.asarray(b.to_image(scale=1))
    im = im if im.ndim == 2 else im[..., 0]
    m = im < 128
    ys, xs = np.nonzero(m)
    return m[ys.min():ys.max() + 1, xs.min():xs.max() + 1]


# ------------------------------------------------------------------ kodek

def test_size_table_consistent():
    for s in dc.SIZES:
        assert s.rows % (s.reg_rows + 2) == 0 and s.cols % (s.reg_cols + 2) == 0
        assert s.ecc % s.blocks == 0
        # liczba modułów danych = 8 × liczba bajtów (+ ewentualnie 4 moduły stałe w rogu)
        assert s.map_rows * s.map_cols - 8 * s.total in (0, 4), s.name


def test_gf_tables():
    assert len(set(dc.EXP[:255])) == 255
    for a in range(1, 256):
        assert dc.gmul(a, dc.ginv(a)) == 1


def test_rs_random_errors_and_erasures():
    rnd = random.Random(7)
    for _ in range(200):
        k = rnd.randint(4, 40)
        data = [rnd.randrange(256) for _ in range(rnd.randint(3, 60))]
        cw = data + dc.rs_encode(data, k)
        e = rnd.randint(0, k // 2)
        s = rnd.randint(0, k - 2 * e)
        pos = rnd.sample(range(len(cw)), e + s)
        bad = cw[:]
        for p in pos:
            bad[p] ^= rnd.randrange(1, 256)
        res = dc.rs_decode(bad, k, pos[e:])
        assert res is not None and res[0] == cw


def test_rs_too_many_errors_not_silently_accepted():
    """Przy przekroczeniu pojemności dekoder zwraca None albo inne słowo kodowe – nigdy wyjątek."""
    rnd = random.Random(3)
    data = [rnd.randrange(256) for _ in range(20)]
    cw = data + dc.rs_encode(data, 10)
    bad = cw[:]
    for p in range(8):
        bad[p] ^= 0x55
    res = dc.rs_decode(bad, 10)
    assert res is None or res[0] != cw


def test_reference_codeword_example():
    """Przykład z ISO/IEC 16022 (załącznik O): „123456” w symbolu 10×10."""
    data = dc.pad_codewords(dc.encode_ascii('123456'), 3)
    assert data == [142, 164, 186]
    assert dc.rs_encode(data, 5) == [114, 25, 5, 88, 102]


@pytest.mark.parametrize('size', dc.SIZES, ids=lambda s: s.name)
def test_placement_roundtrip_with_zxing(size):
    """Każdy rozmiar: nasz symbol czyta zxing-cpp, a odczyt bajtów z macierzy jest odwrotny."""
    rnd = random.Random(size.rows * 1000 + size.cols)
    text = ''.join(rnd.choice('ABCDEFGHIJKLMNOPQRSTUVWXYZ-./ ') for _ in range(max(1, size.data - 2)))
    m, s, full = dc.encode(text, size)
    back, _ = dc.matrix_to_codewords(m, s)
    assert back == full
    img = np.pad(np.where(m, 0, 255).astype(np.uint8), 2, constant_values=255)
    img = cv2.resize(img, None, fx=5, fy=5, interpolation=cv2.INTER_NEAREST)
    r = zxingcpp.read_barcodes(img, formats=zxingcpp.BarcodeFormat.DataMatrix)
    assert r and r[0].text == text


@pytest.mark.parametrize('text', [
    'HELLO WORLD 123456 ABCDEFGH',          # C40
    'abc def ghi jkl mno',                  # Text
    'A*B>C 1234*XYZ*ABC>DEF',               # X12
    'ABC^DEF@GHI^JKL@MNO',                  # EDIFACT
    '12345678901234567890',                 # ASCII – pary cyfr
    'http://example.com/a?b=c',
])
def test_decode_modes_from_zxing_symbols(text):
    m = zx_symbol(text)
    s = dc.SIZE_BY_DIM[m.shape]
    cw, _ = dc.matrix_to_codewords(m, s)
    out, info = dc.decode_data(cw[:s.data])
    assert out == text and info['pad_ok']


def test_decode_base256_utf8():
    m = zx_symbol('ŁÓDŹ test ěščř')
    s = dc.SIZE_BY_DIM[m.shape]
    cw, _ = dc.matrix_to_codewords(m, s)
    out, info = dc.decode_data(cw[:s.data])
    assert dr._fix_charset(out) == 'ŁÓDŹ test ěščř'


def test_gs1_fnc1():
    cw = dc.pad_codewords(dc.encode_ascii('\x1d0104012345012345'), 12)
    out, info = dc.decode_data(cw)
    assert info['gs1'] and out == '\x1d0104012345012345'


def test_pad_sequence():
    cw = dc.pad_codewords(dc.encode_ascii('A'), 8)
    assert cw[1] == 129
    _, info = dc.decode_data(cw)
    assert info['pad_start'] == 1 and info['pad_ok']
    cw[5] ^= 1
    assert not dc.decode_data(cw)[1]['pad_ok']


# ------------------------------------------------------- naprawa bajtów

def _damaged(text, size, idx, seed=0):
    m, s, full = dc.encode(text, size)
    cw, rel = list(full), [1.0] * s.total
    rnd = random.Random(seed)
    for i in idx:
        cw[i] = rnd.randrange(256)
        rel[i] = 0.0
    return full, cw, rel, s


def test_erasures_within_capacity_repaired():
    s = dc.SIZE_BY_DIM[(16, 48)]
    full, cw, rel, s = _damaged('PX1234567AB SN 1234567890 ABCDEFGH 2026', s, range(10, 36))
    out, info, hyp = dr.repair_codewords(cw, rel, s)
    assert out == full and info['erasures'] == 26 and hyp is None


def test_beyond_capacity_not_repaired_without_hypothesis():
    s = dc.SIZE_BY_DIM[(16, 48)]
    full, cw, rel, s = _damaged('PX1234567AB SN 1234567890 ABCDEFGH 2026 XYZ', s, range(0, 40))
    assert dr.repair_codewords(cw, rel, s) is None


def test_padding_hypothesis_extends_capacity():
    """Krótka treść w dużym symbolu: bajty dopełnienia są przewidywalne, więc
    zniszczenie większe niż korekcja da się odtworzyć – i jest to potwierdzone zapasem."""
    s = dc.SIZE_BY_DIM[(16, 48)]
    text = 'SN 0123456789'
    n = len(dc.encode_ascii(text))
    full, cw, rel, s = _damaged(text, s, list(range(n + 1, 49)) + list(range(49, 52)))
    assert sum(1 for r in rel if r == 0) > s.ecc
    out, info, hyp = dr.repair_codewords(cw, rel, s)
    assert out == full and 'dopełnienie' in hyp and info['spare'] >= dr.MIN_SPARE_HYP


def test_known_fragment_hypothesis():
    s = dc.SIZE_BY_DIM[(16, 48)]
    text = 'PN AB1234567C SN 12345678 XR42 2026 X'
    enc = dc.encode_ascii(text)
    frag_start = len(dc.encode_ascii('PN AB1234567C SN 12345678 '))
    lost = list(range(0, frag_start + 4)) + list(range(49, 53))
    full, cw, rel, s = _damaged(text, s, lost)
    assert len(lost) > s.ecc - dr.MIN_SPARE_HYP
    assert dr.repair_codewords(cw, rel, s) is None
    got = dr.repair_codewords(cw, rel, s, known=('PN AB1234567C SN 12345678',))
    assert got is not None and got[0] == full and got[2]
    assert enc


def test_partial_text_marks_unknown():
    s = dc.SIZE_BY_DIM[(12, 26)]
    full, cw, rel, s = _damaged('ABCDEFGHIJ', s, [2, 3])
    txt, ok = dr.partial_text(cw, rel, s)
    assert txt.startswith('AB??EFGHIJ') and ok >= 8


# ------------------------------------------------------- zdjęcia

@pytest.mark.parametrize('seed,rect', [(0, False), (1, False), (2, True), (3, True)])
def test_clean_photo_read(seed, rect):
    text = f'P{seed}-SN12345678-ABC'
    g, s = dm_photo(text, seed, 0.0, rect)
    res = dr.find_and_repair(g)
    assert any(r.text == text for r in res)


@pytest.mark.parametrize('seed,rect', [(0, False), (2, False), (0, True), (3, True)])
def test_smeared_photo_repaired(seed, rect):
    text = f'P{seed}N15-SN12345678-ABC'
    g, s = dm_photo(text, seed, 0.15, rect)
    assert not [b for b in zxingcpp.read_barcodes(g) if b.text == text], 'zwykły czytnik nie powinien czytać'
    res = dr.find_and_repair(g)
    assert any(r.text == text and r.status == 'naprawiony' for r in res)


def test_never_wrong_when_marked_repaired():
    for seed in range(6):
        text = f'Q{seed}-SN98765432-XYZ'
        g, s = dm_photo(text, seed + 10, 0.3 + 0.05 * (seed % 3), seed % 2 == 1)
        for r in dr.find_and_repair(g):
            if r.status != 'częściowy':
                assert r.text == text


def test_found_code_can_be_pasted_and_verified():
    import barcode_repair as br
    text = 'PASTE-TEST-0042'
    g, s = dm_photo(text, 5, 0.2, True)
    rgb = cv2.cvtColor(g, cv2.COLOR_GRAY2RGB)
    found = [br.Found('Data Matrix', r.text, r.status, polygon=r.polygon, matrix=r.matrix, homography=r.H)
             for r in dr.find_and_repair(g) if r.text == text]
    assert found and found[0].matrix is not None
    assert text in dr.read_back(found[0].matrix)
    fixed = br.paste_codes(rgb, found)
    assert any(b.text == text for b in zxingcpp.read_barcodes(fixed))


def test_no_datamatrix_on_blank():
    g = np.full((400, 500), 200, np.uint8)
    assert dr.find_and_repair(g) == []
