# -*- coding: utf-8 -*-
"""Odtwarzanie uszkodzonych kodów Data Matrix ze zdjęć.

1. Szukanie czworokątów podobnych do symbolu (ciemne skupiska modułów).
2. Dopasowanie siatki: dla każdej orientacji i rozmiaru symbolu położenie narożników
   jest poprawiane tak, by wzorce stałe (ciągłe „L”, wzorce liczące, wewnętrzne
   wzorce obszarów, jasna strefa ciszy) zgadzały się z obrazem.
3. Odczyt modułów z pewnością: lokalne poziomy czerni/bieli z modułów stałych;
   moduły szare/niejednorodne (brud, smuga, rysa) dostają niską pewność.
4. Reed-Solomon z wymazaniami: niepewne bajty są „wymazywane”, czyli pomijane jako
   nieznane – korekcja odtwarza je, jeśli jest ich nie więcej niż bajtów korekcji.
5. Hipotezy znanej treści: dopełnienie (129 + pseudolosowe bajty) i fragmenty
   tekstu podane przez użytkownika jako pewne bajty – zmniejszają liczbę niewiadomych.
6. Wynik „naprawiony” tylko z zapasem korekcji (nieużyte bajty kontrolne
   potwierdzają wynik). Inaczej – częściowy odczyt pewnych bajtów z „?”.
"""
from dataclasses import dataclass, field

import cv2
import numpy as np

import dm_codec as dc

MIN_SPARE = 2          # zapas korekcji wymagany dla wyniku bez hipotez
MIN_SPARE_HYP = 3      # … z hipotezą (dopełnienie / znany fragment)
REL_OK = 0.55          # pewność bajtu uznawana za wystarczającą w odczycie częściowym


@dataclass
class DMResult:
    text: str
    status: str                 # 'naprawiony' | 'częściowy' | 'czytelny'
    size: dc.Size
    H: np.ndarray               # siatka (kolumna, wiersz) → obraz
    matrix: np.ndarray = None   # odtworzona macierz (gdy naprawiony)
    notes: list = field(default_factory=list)
    fit: float = 0.0
    stats: dict = field(default_factory=dict)

    @property
    def polygon(self):
        R, C = self.size.rows, self.size.cols
        pts = np.float32([[0, 0], [C, 0], [C, R], [0, R]]).reshape(-1, 1, 2)
        return cv2.perspectiveTransform(pts, self.H).reshape(-1, 2)


# ------------------------------------------------------- szukanie obszarów -----

def find_quads(gray, max_side=1100):
    h, w = gray.shape
    f = min(1.0, max_side / max(h, w))
    g = cv2.resize(gray, None, fx=f, fy=f, interpolation=cv2.INTER_AREA) if f < 1 else gray
    gh, gw = g.shape
    side = max(gh, gw)
    blk = max(15, (side // 25) | 1)
    dark = cv2.adaptiveThreshold(cv2.GaussianBlur(g, (3, 3), 0), 255, cv2.ADAPTIVE_THRESH_MEAN_C,
                                 cv2.THRESH_BINARY_INV, blk, 8)
    quads = []
    for kf in (0.006, 0.012, 0.022, 0.035):
        k = max(3, int(side * kf))
        m = cv2.morphologyEx(dark, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_RECT, (k, k)))
        m = cv2.morphologyEx(m, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (k, k)))
        cnts, _ = cv2.findContours(m, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        for c in cnts:
            a = cv2.contourArea(c)
            if a < 0.0015 * gh * gw or a > 0.8 * gh * gw:
                continue
            hull = cv2.convexHull(c)
            if a < 0.6 * cv2.contourArea(hull):
                continue
            (cx, cy), (rw, rh), _ = cv2.minAreaRect(hull)
            if min(rw, rh) < 12 or max(rw, rh) / max(1, min(rw, rh)) > 8:
                continue
            q = None
            peri = cv2.arcLength(hull, True)
            for eps in (0.02, 0.04, 0.06, 0.09):
                ap = cv2.approxPolyDP(hull, eps * peri, True)
                if len(ap) == 4:
                    q = ap.reshape(4, 2).astype(np.float32)
                    break
            box = cv2.boxPoints(cv2.minAreaRect(hull)).astype(np.float32)
            for qq in ([q] if q is not None else []) + [box]:
                quads.append(_order(qq) / f)
    # usuwanie duplikatów (wszystkie narożniki prawie w tym samym miejscu)
    out = []
    for q in quads:
        d = np.linalg.norm(q[0] - q[2])
        if all(np.abs(q - o).max() > 0.03 * d for o in out):
            out.append(q)
    return out


def _order(q):
    """Kolejność zgodnie z ruchem wskazówek zegara, start od lewego górnego."""
    c = q.mean(0)
    ang = np.arctan2(q[:, 1] - c[1], q[:, 0] - c[0])
    q = q[np.argsort(ang)]
    i = np.argmin(q.sum(1))
    return np.roll(q, -i, axis=0)


def _line_isect(p1, p2, p3, p4):
    d1, d2 = p2 - p1, p4 - p3
    den = d1[0] * d2[1] - d1[1] * d2[0]
    if abs(den) < 1e-6:
        return (p2 + p3) / 2
    t = ((p3[0] - p1[0]) * d2[1] - (p3[1] - p1[1]) * d2[0]) / den
    return p1 + t * d1


def snap_edges(S, quad):
    """Dosuwa każdy bok do zewnętrznej krawędzi symbolu (ciemno w środku, jasno na zewnątrz)."""
    q = quad.astype(np.float32)
    c = q.mean(0)
    g = S.img(3.0)
    diag = np.linalg.norm(q[0] - q[2])
    r = max(4.0, 0.12 * diag)
    steps = np.linspace(-r, r, int(2 * r / max(1.0, diag / 300)) + 1)
    lines = []
    for i in range(4):
        a, b = q[i], q[(i + 1) % 4]
        t = b - a
        L = np.linalg.norm(t)
        n = np.float32([t[1], -t[0]]) / max(L, 1e-6)
        if np.dot((a + b) / 2 - c, n) < 0:
            n = -n
        u = np.linspace(0.08, 0.92, 40, dtype=np.float32)
        dl = max(1.5, diag / 250)
        best = (-1e9, a, b)
        D = np.array([(da, db) for da in steps for db in steps], np.float32)
        pa = a[None] + n[None] * D[:, :1]
        pb = b[None] + n[None] * D[:, 1:]
        pts = pa[:, None, :] + (pb - pa)[:, None, :] * u[None, :, None]     # [K, 40, 2]
        outs = np.concatenate([pts + n * dl * k for k in (1, 2.5)], 1)
        ins = np.concatenate([pts - n * dl * k for k in (1, 2.5)], 1)

        def smp(P):
            return remap_pts(g, P).reshape(len(D), -1)
        vo, vi = smp(outs), smp(ins)
        # zewnątrz jasno i równo (strefa ciszy), wewnątrz ciemniej
        score = vo.mean(1) - vi.mean(1) - 0.5 * vo.std(1)
        k = int(np.argmax(score))
        lines.append((pa[k], pb[k]))
    out = []
    for i in range(4):
        p1, p2 = lines[(i - 1) % 4]
        p3, p4 = lines[i]
        out.append(_line_isect(p1, p2, p3, p4))
    out = np.float32(out)
    if not np.isfinite(out).all() or np.abs(out - q).max() > 0.5 * diag:
        return q
    return out


# ------------------------------------------------------- dopasowanie siatki -----

def remap_pts(img, P):
    """Próbkowanie dwuliniowe w dowolnej liczbie punktów (bez limitu rozmiaru remap)."""
    P = np.asarray(P, np.float32).reshape(-1, 2)
    n = len(P)
    w = 512
    rows = (n + w - 1) // w
    pad = np.zeros((rows * w, 2), np.float32)
    pad[:n] = P
    mx = pad[:, 0].reshape(rows, w)
    my = pad[:, 1].reshape(rows, w)
    v = cv2.remap(img, mx, my, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
    return v.ravel()[:n]


class Sampler:
    def __init__(self, gray):
        self.g = gray.astype(np.float32)
        self.cache = {}

    def img(self, mod_px):
        s = round(max(0.0, mod_px / 6), 1)
        if s not in self.cache:
            self.cache[s] = self.g if s < 0.4 else cv2.GaussianBlur(self.g, (0, 0), s)
        return self.cache[s]

    def sample(self, H, pts, mod_px):
        p = cv2.perspectiveTransform(pts.reshape(-1, 1, 2).astype(np.float32), H).reshape(-1, 2)
        return remap_pts(self.img(mod_px), p)


_FIXED = {}


def fixed_points(size: dc.Size):
    """Środki modułów stałych + pierścień strefy ciszy: (punkty (x=kol, y=wiersz), oczekiwane 1/0, wagi)."""
    key = (size.rows, size.cols)
    if key not in _FIXED:
        F = dc.fixed_pattern(size)
        r, c = np.nonzero(F >= 0)
        pts = [np.stack([c + 0.5, r + 0.5], 1)]
        exp = [F[r, c].astype(np.float32)]
        # wzorce liczące (przemienne) rozróżniają rozmiary – większa waga
        hR, hC = size.reg_rows + 2, size.reg_cols + 2
        timing = (r % hR == 0) | (c % hC == hC - 1)
        timing &= ~((r % hR == hR - 1) | (c % hC == 0))
        wts = [np.where(timing, 3.0, 1.0).astype(np.float32)]
        R, C = size.rows, size.cols
        ring = [(x + 0.5, -0.6) for x in range(C)] + [(x + 0.5, R + 0.6) for x in range(C)] + \
               [(-0.6, y + 0.5) for y in range(R)] + [(C + 0.6, y + 0.5) for y in range(R)]
        pts.append(np.float32(ring))
        exp.append(np.zeros(len(ring), np.float32))
        wts.append(np.full(len(ring), 0.7, np.float32))
        _FIXED[key] = (np.concatenate(pts).astype(np.float32), np.concatenate(exp), np.concatenate(wts))
    return _FIXED[key]


def _H(corners, size):
    R, C = size.rows, size.cols
    src = np.float32([[0, 0], [C, 0], [C, R], [0, R]])
    return cv2.getPerspectiveTransform(src, corners.astype(np.float32))


def _fit_score(S, corners, size, t, span, mod_px):
    pts, exp, w = fixed_points(size)
    v = S.sample(_H(corners, size), pts, mod_px)
    darkness = np.clip(0.5 + (t - v) / span, 0, 1)
    agree = np.where(exp > 0.5, darkness, 1 - darkness)
    return float((agree * w).sum() / w.sum())


def _all_centers(size):
    R, C = size.rows, size.cols
    yy, xx = np.mgrid[0:R, 0:C]
    return np.stack([xx.ravel() + 0.5, yy.ravel() + 0.5], 1).astype(np.float32)


def fit_grid(S, quad, sizes=None, top=4):
    """Najlepsze dopasowania (wynik, rozmiar, narożniki) dla czworokąta."""
    sizes = sizes or dc.SIZES
    quad = snap_edges(S, quad)
    cands = []
    for mirror in (False,):          # kody lustrzane nie występują na etykietach
        q0 = quad
        for rot in range(4):
            q = np.roll(q0, rot, axis=0)        # q[0]=lewy górny, q[3]=lewy dolny (narożnik „L”)
            top_len = (np.linalg.norm(q[1] - q[0]) + np.linalg.norm(q[2] - q[3])) / 2
            left_len = (np.linalg.norm(q[3] - q[0]) + np.linalg.norm(q[2] - q[1])) / 2
            ratio = top_len / max(1.0, left_len)
            for s in sizes:
                if abs(np.log(s.cols / s.rows) - np.log(ratio)) > 0.45:
                    continue
                mod_px = min(top_len / s.cols, left_len / s.rows)
                if mod_px < 1.6:
                    continue
                cands.append((q.copy(), s, mod_px))
    scored = []
    for q, s, mod_px in cands:
        allv = S.sample(_H(q, s), _all_centers(s), mod_px)
        lo, hi = np.percentile(allv, 8), np.percentile(allv, 92)
        if hi - lo < 15:
            continue
        t, span = (lo + hi) / 2, (hi - lo)
        scored.append((_fit_score(S, q, s, t, span, mod_px), q, s, mod_px, t, span))
    # dla każdego rozmiaru dwie najlepsze orientacje → dokładne dopasowanie narożników
    best_per = {}
    for z in sorted(scored, key=lambda z: -z[0]):
        lst = best_per.setdefault(z[2].name, [])
        if len(lst) < 2:
            lst.append(z)
    pre = sorted((z for l in best_per.values() for z in l), key=lambda z: -z[0])[:top * 3]
    if not pre or pre[0][0] < 0.62:       # nic podobnego do Data Matrix
        return []
    out = []
    for sc, q, s, mod_px, t, span in pre:
        q, sc = _refine(S, q, s, t, span, mod_px, sc)
        out.append((sc, s, q))
    out.sort(key=lambda z: (-round(z[0], 2), z[1].rows * z[1].cols))
    return out[:top]


def check_pattern(S, corners, size):
    """Twarde sprawdzenie wzorców: (udział ciemnych w „L”, zgodność wzorców liczących, jasność strefy ciszy)."""
    R, C = size.rows, size.cols
    mod_px = min(np.linalg.norm(corners[1] - corners[0]) / C, np.linalg.norm(corners[3] - corners[0]) / R)
    H = _H(corners, size)
    allv = S.sample(H, _all_centers(size), mod_px)
    t = (np.percentile(allv, 8) + np.percentile(allv, 92)) / 2
    L = [(x + 0.5, R - 0.5) for x in range(C)] + [(0.5, y + 0.5) for y in range(R - 1)]
    tim = [(x + 0.5, 0.5, x % 2 == 0) for x in range(C)] + [(C - 0.5, y + 0.5, y % 2 == 1) for y in range(R)]
    ring = [(x + 0.5, -0.6) for x in range(C)] + [(C + 0.6, y + 0.5) for y in range(R)] +            [(x + 0.5, R + 0.6) for x in range(C)] + [(-0.6, y + 0.5) for y in range(R)]
    vl = S.sample(H, np.float32(L), mod_px)
    vt = S.sample(H, np.float32([p[:2] for p in tim]), mod_px)
    vr = S.sample(H, np.float32(ring), mod_px)
    exp_t = np.array([p[2] for p in tim])
    return float((vl < t).mean()), float(((vt < t) == exp_t).mean()), float((vr > t).mean())


def _refine(S, q, s, t, span, mod_px, sc):
    q = q.copy()
    step = 0.6 * mod_px
    while step > 0.08 * mod_px:
        improved = True
        while improved:
            improved = False
            for i in range(4):
                for d in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                    q2 = q.copy()
                    q2[i] += np.float32(d) * step
                    s2 = _fit_score(S, q2, s, t, span, mod_px)
                    if s2 > sc + 1e-4:
                        q, sc, improved = q2, s2, True
        step /= 2
    return q, sc


# ---------------------------------------------------------- odczyt modułów -----

def read_modules(S, corners, size):
    """Zwraca (ciemny: bool[R,C], pewność: float[R,C])."""
    R, C = size.rows, size.cols
    H = _H(corners, size)
    mod_px = min(np.linalg.norm(corners[1] - corners[0]) / C, np.linalg.norm(corners[3] - corners[0]) / R)
    offs = np.float32([(dx, dy) for dx in (-0.22, 0, 0.22) for dy in (-0.22, 0, 0.22)])
    cen = _all_centers(size)
    pts = (cen[:, None, :] + offs[None]).reshape(-1, 2)
    v = S.sample(H, pts, max(1.0, mod_px / 2.5)).reshape(-1, 9)
    mean = v.mean(1).reshape(R, C)
    spread = (np.percentile(v, 90, axis=1) - np.percentile(v, 10, axis=1)).reshape(R, C)
    # lokalne poziomy czerni i bieli: płaszczyzny dopasowane do modułów stałych
    F = dc.fixed_pattern(size)
    yy, xx = np.mgrid[0:R, 0:C]
    A_all = np.stack([np.ones(R * C), xx.ravel() / C, yy.ravel() / R], 1)

    def plane(mask):
        idx = np.flatnonzero(mask.ravel())
        vals = mean.ravel()[idx]
        # odporność: odrzucenie skrajnych wartości (uszkodzone moduły stałe)
        lo, hi = np.percentile(vals, 15), np.percentile(vals, 85)
        keep = idx[(vals >= lo) & (vals <= hi)]
        if len(keep) < 6:
            return np.full(R * C, np.median(vals))
        coef, *_ = np.linalg.lstsq(A_all[keep], mean.ravel()[keep], rcond=None)
        return A_all @ coef

    d = plane(F == 1).reshape(R, C)
    l_ = plane(F == 0).reshape(R, C)
    span = np.maximum(l_ - d, 10)
    vn = (mean - d) / span
    dark = vn < 0.5
    conf = np.clip(np.abs(vn - 0.5) * 2.4, 0, 1)
    conf *= np.clip(1.25 - spread / span, 0, 1)
    return dark, conf


# ------------------------------------------------------------ naprawa RS -----

def _try_blocks(cw, rel, size, fixed, min_spare):
    """RS z wymazaniami dla wszystkich bloków. fixed: {indeks: wartość} – pewne bajty.
    Zwraca (bajty, info) albo None."""
    cw = list(cw)
    for i, v in fixed.items():
        cw[i] = v
    out = list(cw)
    tot_e = tot_s = 0
    min_left = 999
    for d_idx, e_idx in dc.block_slices(size):
        idx = d_idx + e_idx
        k = len(e_idx)
        msg = [cw[i] for i in idx]
        free = [j for j, i in enumerate(idx) if i not in fixed]
        order = sorted(free, key=lambda j: rel[idx[j]])
        must = sum(1 for j in free if rel[idx[j]] < 0.12)   # na pewno nieczytelne
        if must > k - min_spare:
            return None
        ok = None
        for s in range(must, k - min_spare + 1):
            r = dc.rs_decode(msg, k, order[:s])
            if r is None:
                continue
            fixed_changed = any(r[0][j] != msg[j] for j, i in enumerate(idx) if i in fixed)
            if fixed_changed:
                continue
            left = k - (2 * r[1] + r[2])
            if left >= min_spare:
                ok = (r, left)
                break
        if ok is None:
            return None
        (dec, e, s_), left = ok
        tot_e += e
        tot_s += s_
        min_left = min(min_left, left)
        for j, i in enumerate(idx):
            out[i] = dec[j]
    return out, dict(errors=tot_e, erasures=tot_s, spare=min_left)


def _hypotheses(size, rel, known):
    """Zbiory pewnych bajtów wynikające z założeń o treści."""
    n = size.data
    pads = []
    for p in range(1, n):
        fx = {p: 129}
        for k in range(p + 1, n):
            fx[k] = dc.pad_value(k + 1)
        pads.append((f'dopełnienie od bajtu {p + 1}', fx, p))
    frags = []
    for t in known:
        t = t.strip()
        if not t:
            continue
        variants = {tuple(dc.encode_ascii(t))}
        if len(t) > 1:
            variants.add(tuple(dc.encode_ascii(t[1:])))
            variants.add(tuple(dc.encode_ascii(t[:-1])))
        for v in variants:
            for o in range(0, n - len(v) + 1):
                frags.append((f'„{t}” od bajtu {o + 1}', {o + i: x for i, x in enumerate(v)}, o + len(v)))
    out = []
    for name, fx, end in frags:
        out.append((name, fx))
        for pname, pfx, p in pads:
            if p >= end:
                out.append((name + ', ' + pname, {**fx, **pfx}))
    out += [(name, fx) for name, fx, _ in pads]
    return out


def _needed(rel, size, fixed):
    """Szacowana liczba wymazań na blok (bajty o niskiej pewności) – do szybkiego odrzucania."""
    worst = -10 ** 6
    for d_idx, e_idx in dc.block_slices(size):
        worst = max(worst, sum(1 for i in d_idx + e_idx if i not in fixed and rel[i] < 0.12)
                    - len(e_idx))
    return worst


def repair_codewords(cw, rel, size, known=()):
    """Zwraca (bajty, info, opis_hipotezy) albo None."""
    r = _try_blocks(cw, rel, size, {}, MIN_SPARE)
    if r:
        return r[0], r[1], None
    for name, fx in _hypotheses(size, rel, known):
        if _needed(rel, size, fx) > -MIN_SPARE_HYP:
            continue
        r = _try_blocks(cw, rel, size, fx, MIN_SPARE_HYP)
        if r:
            return r[0], r[1], name
    return None


def partial_text(cw, rel, size):
    """Odczyt częściowy (tryb ASCII): pewne bajty → znaki, niepewne → '?'."""
    out, ok = [], 0
    for i in range(size.data):
        c, rl = cw[i], rel[i]
        if rl < REL_OK:
            out.append('?')
            continue
        ok += 1
        if 1 <= c <= 128:
            ch = chr(c - 1)
            out.append(ch if ch.isprintable() else f'<{c - 1:02X}>')
        elif c == 129:
            break
        elif 130 <= c <= 229:
            out.append(f'{c - 130:02d}')
        elif c == 232:
            out.append('<GS>')
        else:
            out.append('…')        # przełączenie trybu – dalszej treści nie da się czytać po bajcie
            break
    return ''.join(out), ok


def _fix_charset(text):
    if any(ord(c) > 127 for c in text):
        try:
            return text.encode('latin-1').decode('utf-8')
        except (UnicodeEncodeError, UnicodeDecodeError):
            pass
    return text


def l_hint(S, quad):
    """Szybkie sito przed dopasowaniem siatki: Data Matrix ma „L” – dwa sąsiednie boki
    w całości ciemne. Dla każdego boku szuka głębokości (od −6% do +12% boku, bo czworokąt
    bywa przesunięty o kilka modułów), na której linia równoległa do boku jest najciemniejsza.
    Zwraca udział ciemnych pikseli na słabszym z dwóch najlepszych sąsiednich boków."""
    q = np.asarray(quad, np.float32)
    c = q.mean(0)
    side = float(np.mean([np.linalg.norm(q[(i + 1) % 4] - q[i]) for i in range(4)]))
    g = S.img(max(1.0, side / 150))
    # próg jasności z wnętrza czworokąta
    uu, vv = np.meshgrid(np.linspace(0.05, 0.95, 16), np.linspace(0.05, 0.95, 16))
    uu, vv = uu.ravel()[:, None], vv.ravel()[:, None]
    inner = (1 - uu) * (1 - vv) * q[0] + uu * (1 - vv) * q[1] + uu * vv * q[2] + (1 - uu) * vv * q[3]
    iv = remap_pts(g, inner)
    lo, hi = np.percentile(iv, 8), np.percentile(iv, 92)
    if hi - lo < 15:
        return 0.0
    t = (lo + hi) / 2
    depths = np.linspace(-0.06, 0.12, 25, dtype=np.float32)[:, None, None] * side
    u = np.linspace(0.1, 0.9, 48, dtype=np.float32)[None, :, None]
    best, alt = [], []
    for i in range(4):
        a, b = q[i], q[(i + 1) % 4]
        tv = b - a
        n = np.float32([tv[1], -tv[0]]) / max(float(np.linalg.norm(tv)), 1e-6)
        if np.dot((a + b) / 2 - c, n) > 0:          # normalna do środka
            n = -n
        pts = a[None, None] + tv[None, None] * u + n[None, None] * depths
        d = remap_pts(g, pts.reshape(-1, 2)).reshape(len(depths), -1) < t
        best.append(float(d.mean(1).max()))
        alt.append(int(np.abs(np.diff(d.astype(np.int8), axis=1)).sum(1).max()))   # wzorzec liczący
    # „L” na bokach i, i+1, wzorzec liczący (przemienny) na co najmniej jednym z pozostałych
    # (drugi może zasłaniać brud)
    return max(min(best[i], best[(i + 1) % 4]) if max(alt[(i + 2) % 4], alt[(i + 3) % 4]) >= 6 else 0.0
               for i in range(4))


L_HINT_MIN = 0.55


def analyze(S, quad, known=(), min_fit=0.78):
    if l_hint(S, quad) < L_HINT_MIN:
        return None
    fits = fit_grid(S, quad)
    best = None
    for sc, size, corners in fits:
        if sc < min_fit:
            continue
        l_ok, t_ok, q_ok = check_pattern(S, corners, size)
        if l_ok < 0.75 or t_ok < 0.78 or q_ok < 0.6:
            continue
        dark, conf = read_modules(S, corners, size)
        cw, rel = dc.matrix_to_codewords(dark, size, conf)
        H = _H(corners, size)
        bad = sum(1 for x in rel if x < REL_OK)
        stats = dict(bad=bad, total=size.total, ecc=size.ecc,
                     bad_modules=float((conf < 0.3).mean()))
        rep = repair_codewords(cw, rel, size, known)
        if rep:
            full, info, hyp = rep
            try:
                text, dinfo = dc.decode_data(full[:size.data])
            except dc.DecodeError:
                text = None
            if text is not None and dinfo['pad_ok']:
                notes = [f'Data Matrix {size.name}', ]
                if info['errors'] or info['erasures']:
                    notes.append(f"odtworzono {info['erasures']} nieczytelnych i poprawiono "
                                 f"{info['errors']} błędnych bajtów z {size.total}; zapas korekcji: {info['spare']}")
                if hyp:
                    notes.append(f'założenie: {hyp} (potwierdzone korekcją)')
                st = 'naprawiony' if (info['errors'] or info['erasures'] or hyp) else 'czytelny'
                return DMResult(_fix_charset(text), st, size, H, dc.codewords_to_matrix(full, size),
                                notes, sc, stats)
        ptxt, ok = partial_text(cw, rel, size)
        res = DMResult(ptxt, 'częściowy', size, H, None,
                       [f'Data Matrix {size.name}',
                        f'nieczytelnych bajtów: {bad} z {size.total}; korekcja odtwarza najwyżej {size.ecc} '
                        f'(bez pewności wyniku – wymaga zapasu)',
                        '? = nieczytelny bajt (znak lub para cyfr)'], sc, stats)
        if best is None or ok > best[0]:
            best = (ok, res)
    return best[1] if best else None


class _Results(list):
    interrupted = False


def find_and_repair(gray, skip_polys=(), known=(), log=lambda s: None, deadline=None):
    """deadline – time.perf_counter(), po którym kolejne czworokąty nie są już sprawdzane."""
    import time
    S = Sampler(gray)
    results = _Results()
    quads = sorted(find_quads(gray), key=lambda q: -abs(cv2.contourArea(q)))[:30]
    for q in quads:
        if deadline and time.perf_counter() > deadline:
            results.interrupted = True
            log('  Data Matrix: przerwano po limicie czasu')
            break
        c = q.mean(0)
        if any(cv2.pointPolygonTest(np.asarray(p, np.float32).reshape(-1, 1, 2), (float(c[0]), float(c[1])), False) >= 0
               for p in list(skip_polys) + [r.polygon for r in results]):
            continue
        r = analyze(S, q, known)
        if r is None:
            continue
        if r.status == 'częściowy' and sum(ch != '?' for ch in r.text) < 2:
            continue
        log(f'  Data Matrix {r.size.name}: {r.status} (dopasowanie {r.fit:.2f})')
        results.append(r)
    return results


def render(matrix, mod=10, quiet=2, label=None):
    from PIL import Image, ImageDraw
    m = np.pad(np.asarray(matrix, bool), quiet, constant_values=False)
    img = np.where(m, 0, 255).astype(np.uint8)
    img = cv2.resize(img, None, fx=mod, fy=mod, interpolation=cv2.INTER_NEAREST)
    im = Image.fromarray(img)
    if label:
        from barcode_repair import _font
        font = _font(max(14, min(28, im.width // max(8, len(label)))))
        tb = ImageDraw.Draw(im).textbbox((0, 0), label, font=font)
        out = Image.new('L', (max(im.width, tb[2] + 20), im.height + tb[3] + 16), 255)
        out.paste(im, ((out.width - im.width) // 2, 0))
        ImageDraw.Draw(out).text(((out.width - tb[2]) // 2, im.height + 4), label, fill=0, font=font)
        im = out
    return im


def read_back(matrix):
    """Weryfikacja odtworzonej macierzy zwykłym czytnikiem."""
    import zxingcpp
    img = np.asarray(render(matrix, mod=6, quiet=3))
    return [b.text for b in zxingcpp.read_barcodes(img, formats=zxingcpp.BarcodeFormat.DataMatrix)]
