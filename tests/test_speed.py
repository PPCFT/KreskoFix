# -*- coding: utf-8 -*-
"""Przyspieszenia trybu odzyskiwania (etap 2): łączenie obszarów, sita, limit czasu."""
import cv2
import numpy as np

import barcode_repair as br
import dm_repair as dm
import kreskofix as app
from helpers import c39_symbols, damaged_photo, dm_photo, to_rgb, zxing_image


def _stacked_label(texts, gap=40):
    """Kilka kodów Code 39 jeden nad drugim (jak na etykiecie sterownika)."""
    imgs = [zxing_image(t, 'Code39', scale=3) for t in texts]
    imgs = [cv2.resize(i, (i.shape[1], 70), interpolation=cv2.INTER_NEAREST) for i in imgs]
    W = max(i.shape[1] for i in imgs) + 120
    H = sum(i.shape[0] + gap for i in imgs) + 80
    c = np.full((H, W), 255, np.uint8)
    y = 40
    for i in imgs:
        c[y:y + i.shape[0], 60:60 + i.shape[1]] = i
        y += i.shape[0] + gap
    return c


def test_stacked_codes_are_not_merged_into_one_region():
    img = _stacked_label(['AB12345', 'CD678901234', 'EF5678'])
    regs = br.detect_regions(img)
    # żaden obszar nie obejmuje wszystkich trzech kodów naraz
    assert regs and max(r[1][1] for r in regs) < 0.6 * img.shape[0]


def test_row_profiles_vectorized_matches_reference():
    rng = np.random.default_rng(3)
    crop = (rng.random((60, 120)) * 200).astype(np.float32)
    crop[:10] = 128                         # wiersze bez kontrastu są pomijane
    V, ys = br.row_profiles(crop, band=3, step=2)
    ref, rys = [], []
    for y in range(0, 60 - 3 + 1, 2):
        p = crop[y:y + 3].mean(0)
        lo, hi = np.percentile(p, [3, 97])
        if hi - lo >= 18:
            ref.append(np.clip((hi - p) / (hi - lo), 0, 1)); rys.append(y)
    assert np.allclose(V, np.asarray(ref), atol=1e-4) and list(ys) == rys


def test_start_filter_skips_texture_but_not_barcode():
    rng = np.random.default_rng(0)
    tex = cv2.GaussianBlur(rng.normal(128, 60, (120, 400)).astype(np.float32), (0, 0), 5)
    V, _ = br.row_profiles(np.clip(tex, 0, 255), band=3, step=1)
    assert not br._has_start(V)
    code = zxing_image('AB12345', 'Code39', scale=3).astype(np.float32)
    code = np.repeat(code[:1], 60, axis=0)
    V, _ = br.row_profiles(np.pad(code, ((0, 0), (40, 40)), constant_values=255), band=3, step=1)
    assert br._has_start(V)


def test_read_codes_are_masked_before_repair():
    img = _stacked_label(['AB12345', 'CD678901234'])
    found = br.read_standard(img)
    polys = [p for b, p in found if b.text == 'AB12345']
    M = np.float64([[1, 0, 0], [0, 1, 0]])
    masked = br._mask_codes(img, M, polys)
    assert not any(b.text == 'AB12345' for b in br._zxing(masked))
    assert any(b.text == 'CD678901234' for b in br._zxing(masked))
    assert br._mask_codes(img, M, []) is img


def test_l_hint_accepts_datamatrix_and_rejects_blob():
    g, _ = dm_photo('SN 2026-000123 PN AB1234567', seed=1, smear=0.18)
    S = dm.Sampler(g)
    assert max(dm.l_hint(S, q) for q in dm.find_quads(g)) >= dm.L_HINT_MIN
    blob = np.full((400, 400), 230, np.uint8)
    blob[100:300, 100:300] = 30
    S = dm.Sampler(blob)
    assert dm.l_hint(S, np.float32([[100, 100], [300, 100], [300, 300], [100, 300]])) < dm.L_HINT_MIN


def test_time_limit_stops_and_is_reported(tmp_path):
    img = to_rgb(damaged_photo('Code 39', c39_symbols('7GEXN6US'), seed=0))
    info = {}
    br.process(img, time_limit=1e-6, info=info)
    assert info['przerwano'] is True
    info = {}
    br.process(img, time_limit=None, info=info)
    assert info['przerwano'] is False
    from PIL import Image
    Image.fromarray(np.full((200, 300), 230, np.uint8)).save(tmp_path / 'a.png')
    assert app.cli([str(tmp_path / 'a.png'), '--limit-czasu', 'abc']) == 2
    assert app.cli([str(tmp_path / 'a.png'), '--limit-czasu', '5', '--wyniki', str(tmp_path / 'w')]) == 0
