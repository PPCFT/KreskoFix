# -*- coding: utf-8 -*-
"""Wspólne narzędzia testów: generowanie syntetycznie uszkodzonych zdjęć kodów."""
import cv2
import numpy as np
import zxingcpp

import barcode_repair as br


def c128_values(text, start=104):
    vals = [start] + [ord(c) - 32 for c in text]
    chk = (vals[0] + sum(i * v for i, v in enumerate(vals[1:], 1))) % 103
    return vals + [chk, br.C128_STOP]


def c39_symbols(text):
    return ['*'] + list(text) + ['*']


def runs(row):
    """Szerokości naprzemiennych pasów (zaczynając od pierwszej kreski)."""
    dark = np.asarray(row) < 128
    idx = np.flatnonzero(dark)
    dark = dark[idx[0]:idx[-1] + 1]
    ch = np.flatnonzero(np.diff(dark.astype(int))) + 1
    edges = np.concatenate(([0], ch, [len(dark)]))
    return np.diff(edges)


def zxing_image(text, fmt, scale=1):
    b = zxingcpp.create_barcode(text, getattr(zxingcpp.BarcodeFormat, fmt))
    im = np.asarray(b.to_image(scale=scale))
    return im if im.ndim == 2 else im[..., 0]


def damaged_photo(fmt, symbols, seed=0, angle=None, mode='harsh'):
    """Zdjęcie kodu na tle z szumem, z uszkodzeniami.
    mode='band'  – pas brudu przez środek (czyste górne/dolne końce kresek),
    mode='harsh' – pas przez środek + brud u góry w jednym miejscu i u dołu w innym
                   (żaden wiersz nie jest czysty na całej długości)."""
    rng = np.random.default_rng(seed)
    img = np.asarray(br.generate(fmt, symbols, narrow=3, height=70, quiet=30)).copy()
    h, w = img.shape
    canvas = np.full((h + 300, w + 300), 120, np.uint8)
    canvas += rng.integers(0, 40, canvas.shape).astype(np.uint8)
    canvas[150:150 + h, 150:150 + w] = img
    top, H = 160, 70

    def dirt(y0, y1, x0, x1):
        d = rng.integers(40, 230, (y1 - y0, x1 - x0)).astype(np.uint8)
        canvas[y0:y1, x0:x1] = cv2.GaussianBlur(d, (9, 9), 0)

    if mode != 'none':
        dirt(top + int(H * 0.3), top + int(H * 0.7), 170, 150 + w - 20)
    if mode == 'harsh':
        xa = 180 + int(w * rng.uniform(0.0, 0.3))
        dirt(top - 5, top + int(H * 0.32), xa, xa + int(w * 0.3))
        xb = xa + int(w * 0.32)
        dirt(top + int(H * 0.68), top + H + 5, xb, min(150 + w - 5, xb + int(w * 0.3)))
    for _ in range(15 if mode != 'none' else 0):
        a = (int(rng.integers(150, 150 + w)), int(rng.integers(150, 150 + h)))
        b = (a[0] + int(rng.integers(-80, 80)), a[1] + int(rng.integers(-15, 15)))
        cv2.line(canvas, a, b, int(rng.integers(90, 220)), 2)
    ang = float(rng.uniform(-20, 20)) if angle is None else angle
    M = cv2.getRotationMatrix2D((canvas.shape[1] / 2, canvas.shape[0] / 2), ang, 1.0)
    canvas = cv2.warpAffine(canvas, M, (canvas.shape[1], canvas.shape[0]), borderValue=120)
    return cv2.GaussianBlur(canvas, (3, 3), 0)


def to_rgb(gray):
    return cv2.cvtColor(gray, cv2.COLOR_GRAY2RGB)


def dm_photo(text, seed=0, smear=0.25, rect=False, mod=14, size=None):
    """Zdjęcie Data Matrix: perspektywa, szum, rozmycie i smuga brudu przez środek
    (smear = udział wysokości symbolu zakryty szarą, niejednorodną smugą)."""
    import dm_codec as dc
    rng = np.random.default_rng(seed)
    m, s, _ = dc.encode(text, size, rect=rect)
    img = np.where(np.pad(m, 3, constant_values=False), 30, 225).astype(np.float32)
    img = cv2.resize(img, None, fx=mod, fy=mod, interpolation=cv2.INTER_NEAREST)
    h, w = img.shape
    if smear > 0:
        yy, xx = np.mgrid[0:h, 0:w]
        c = h / 2 + (xx - w / 2) * rng.uniform(-0.15, 0.15)
        band = np.abs(yy - c) < smear * (h - 6 * mod) / 2
        tex = cv2.GaussianBlur(rng.normal(0, 1, (h, w)).astype(np.float32), (0, 0), mod / 2)
        gray = 110 + 60 * tex / (tex.std() + 1e-6)
        img = np.where(band, 0.25 * img + 0.75 * gray, img)
    H0, W0 = int(h * 1.8), int(w * 1.6)
    bg = np.full((H0, W0), 120, np.float32) + rng.normal(0, 6, (H0, W0))
    jit = rng.uniform(-0.06, 0.06, (4, 2)) * [w, h]
    src = np.float32([[0, 0], [w, 0], [w, h], [0, h]])
    dst = (src + [(W0 - w) / 2, (H0 - h) / 2] + jit).astype(np.float32)
    P = cv2.getPerspectiveTransform(src, dst)
    warped = cv2.warpPerspective(img, P, (W0, H0), borderValue=-1)
    out = np.where(warped < 0, bg, warped)
    out = cv2.GaussianBlur(out, (0, 0), 1.0) + rng.normal(0, 5, out.shape)
    q = 3 * mod
    sym = np.float32([[q, q], [w - q, q], [w - q, h - q], [q, h - q]]).reshape(-1, 1, 2)
    dm_photo.corners = cv2.perspectiveTransform(sym, P).reshape(-1, 2)
    return np.clip(out, 0, 255).astype(np.uint8), s
