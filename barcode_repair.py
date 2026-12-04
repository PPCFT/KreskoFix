# -*- coding: utf-8 -*-
"""
Silnik naprawy uszkodzonych kodów kreskowych 1D (Code 39, Code 128).

Zasada działania:
  1. Zwykły odczyt całego zdjęcia (zxing-cpp) – kody czytelne.
  2. Wykrycie obszarów wyglądających jak kody kreskowe (gradienty).
  3. Każdy obszar jest prostowany, a następnie analizowany wiersz po wierszu.
     Kod kreskowy 1D niesie informację tylko w szerokościach kresek, więc
     wystarczy, że w KAŻDYM miejscu kodu choć kilka wierszy (np. górne lub
     dolne końce kresek) jest czystych.
  4. Każdy znak jest dopasowywany do wzorców (głosowanie wierszy + dopasowanie
     szablonów), a wynik sprawdzany sumą kontrolną (Code 128, Code 39 mod 43,
     cyfra kontrolna VIN).
"""
from __future__ import annotations

import itertools
import math
import os
import time
from collections import Counter
from dataclasses import dataclass, field

import cv2
import numpy as np
import zxingcpp
from PIL import Image, ImageDraw, ImageFont, ImageOps

# ---------------------------------------------------------------- tablice ---

C39 = {
    '0': 'nnnwwnwnn', '1': 'wnnwnnnnw', '2': 'nnwwnnnnw', '3': 'wnwwnnnnn',
    '4': 'nnnwwnnnw', '5': 'wnnwwnnnn', '6': 'nnwwwnnnn', '7': 'nnnwnnwnw',
    '8': 'wnnwnnwnn', '9': 'nnwwnnwnn', 'A': 'wnnnnwnnw', 'B': 'nnwnnwnnw',
    'C': 'wnwnnwnnn', 'D': 'nnnnwwnnw', 'E': 'wnnnwwnnn', 'F': 'nnwnwwnnn',
    'G': 'nnnnnwwnw', 'H': 'wnnnnwwnn', 'I': 'nnwnnwwnn', 'J': 'nnnnwwwnn',
    'K': 'wnnnnnnww', 'L': 'nnwnnnnww', 'M': 'wnwnnnnwn', 'N': 'nnnnwnnww',
    'O': 'wnnnwnnwn', 'P': 'nnwnwnnwn', 'Q': 'nnnnnnwww', 'R': 'wnnnnnwwn',
    'S': 'nnwnnnwwn', 'T': 'nnnnwnwwn', 'U': 'wwnnnnnnw', 'V': 'nwwnnnnnw',
    'W': 'wwwnnnnnn', 'X': 'nwnnwnnnw', 'Y': 'wwnnwnnnn', 'Z': 'nwwnwnnnn',
    '-': 'nwnnnnwnw', '.': 'wwnnnnwnn', ' ': 'nwwnnnwnn', '$': 'nwnwnwnnn',
    '/': 'nwnwnnnwn', '+': 'nwnnnwnwn', '%': 'nnnwnwnwn', '*': 'nwnnwnwnn',
}
C39_CHARS = list(C39.keys())
C39_VALUE = {c: i for i, c in enumerate('0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ-. $/+%')}
C39_LOOKUP = {tuple(1 if c == 'w' else 0 for c in p): ch for ch, p in C39.items()}

C128 = [
    '212222', '222122', '222221', '121223', '121322', '131222', '122213', '122312', '132212', '221213',
    '221312', '231212', '112232', '122132', '122231', '113222', '123122', '123221', '223211', '221132',
    '221231', '213212', '223112', '312131', '311222', '321122', '321221', '312212', '322112', '322211',
    '212123', '212321', '232121', '111323', '131123', '131321', '112313', '132113', '132311', '211313',
    '231113', '231311', '112133', '112331', '132131', '113123', '113321', '133121', '313121', '211331',
    '231131', '213113', '213311', '213131', '311123', '311321', '331121', '312113', '312311', '332111',
    '314111', '221411', '431111', '111224', '111422', '121124', '121421', '141122', '141221', '112214',
    '112412', '122114', '122411', '142112', '142211', '241211', '221114', '413111', '241112', '134111',
    '111242', '121142', '121241', '114212', '124112', '124211', '411212', '421112', '421211', '212141',
    '214121', '412121', '111143', '111341', '131141', '114113', '114311', '411113', '411311', '113141',
    '114131', '311141', '411131', '211412', '211214', '211232', '2331112',
]
C128_STOP = 106
C128_MODS = [[int(c) for c in p] for p in C128]
C128_LOOKUP = {tuple(m): i for i, m in enumerate(C128_MODS[:106])}
C128_EDGE = {}
for _i, _m in enumerate(C128_MODS[:106]):
    C128_EDGE.setdefault(tuple(_m[j] + _m[j + 1] for j in range(4)), []).append((_i, np.array(_m, float)))
_TCACHE = {}  # wspólny bufor szablonów

VIN_TR = dict(zip('ABCDEFGHJKLMNPRSTUVWXYZ', [1, 2, 3, 4, 5, 6, 7, 8, 1, 2, 3, 4, 5, 7, 9, 2, 3, 4, 5, 6, 7, 8, 9]))
VIN_W = [8, 7, 6, 5, 4, 3, 2, 10, 0, 9, 8, 7, 6, 5, 4, 3, 2]
VIN_ALPHABET = set('0123456789ABCDEFGHJKLMNPRSTUVWXYZ')


def vin_ok(v: str) -> bool:
    if len(v) != 17 or any(c not in VIN_ALPHABET for c in v):
        return False
    s = sum((int(c) if c.isdigit() else VIN_TR[c]) * w for c, w in zip(v, VIN_W)) % 11
    return v[8] == ('X' if s == 10 else str(s))


# --------------------------------------------------------- pomocnicze ------

def render(widths, L, ss=8):
    """Profil (0=jasno, 1=ciemno) o długości L px dla naprzemiennych elementów
    zaczynających się od kreski. Szerokości są skalowane do L."""
    widths = np.asarray(widths, float)
    edges = np.concatenate(([0.0], np.cumsum(widths))) * (L / widths.sum())
    fine = (np.arange(L * ss) + 0.5) / ss
    idx = np.searchsorted(edges, fine, side='right') - 1
    dark = (idx % 2 == 0) & (idx < len(widths))
    return dark.reshape(L, ss).mean(1)


def _norm_rows(M):
    M = M - M.mean(axis=-1, keepdims=True)
    n = np.linalg.norm(M, axis=-1, keepdims=True)
    return M / np.maximum(n, 1e-6), n[..., 0]


def runs_of(b, valid):
    code = np.where(valid, b.astype(np.int8), -1)
    change = np.flatnonzero(np.diff(code)) + 1
    st = np.concatenate(([0], change))
    en = np.concatenate((change, [len(code)]))
    return code[st], st, en - st


def row_profiles(crop, band=3, step=1):
    """Profile jasności pasów `band` wierszy co `step` (0 = jasno, 1 = ciemno), tylko
    pasy o wystarczającym kontraście. Zwraca (V, y początków pasów)."""
    H, W = crop.shape
    ys = np.arange(0, H - band + 1, step)
    if len(ys) == 0:
        return np.zeros((0, W), np.float32), np.zeros(0, int)
    c = np.cumsum(np.vstack([np.zeros((1, W)), crop.astype(np.float64)]), axis=0)
    P = (c[ys + band] - c[ys]) / band
    lo, hi = np.percentile(P, [3, 97], axis=1)
    keep = hi - lo >= 18
    if not keep.any():
        return np.zeros((0, W), np.float32), np.zeros(0, int)
    P, lo, hi = P[keep], lo[keep, None], hi[keep, None]
    return np.clip((hi - P) / (hi - lo), 0, 1).astype(np.float32), ys[keep]


def binarize(V, win):
    win = max(5, int(win) | 1)
    k = np.ones((1, win), np.uint8)
    mx = cv2.dilate(V, k)
    mn = cv2.erode(V, k)
    B = V > (mx + mn) / 2
    contrast = (mx - mn) > 0.28
    light = mx < 0.35
    B[light] = False
    return B, contrast | light


def cluster_candidates(cands, tol):
    """cands: lista (row, x0, x1, sym, widths). Grupuje po x0."""
    cands = sorted(cands, key=lambda c: c[1])
    groups = []
    for c in cands:
        if groups and c[1] - groups[-1][0][1] <= tol:
            groups[-1].append(c)
        else:
            groups.append([c])
    out = []
    for g in groups:
        votes = Counter(c[3] for c in g)
        top, n = votes.most_common(1)[0]
        good = [c for c in g if c[3] == top]
        rows = len({c[0] for c in good})
        out.append(dict(sym=top, votes=rows, purity=n / len(g),
                        x0=float(np.median([c[1] for c in good])),
                        x1=float(np.median([c[2] for c in good])),
                        members=good))
    return out


def lin_model(points, default):
    """Model liniowy y(x) z punktów (x, y) – uwzględnia perspektywę."""
    if len(points) >= 3:
        xs = np.array([p[0] for p in points]); ys = np.array([p[1] for p in points])
        if xs.max() - xs.min() > 1e-3:
            a, b = np.polyfit(xs, ys, 1)
            # odporność: odrzuć odstające i dopasuj ponownie
            res = np.abs(ys - (a * xs + b))
            keep = res <= max(np.median(res) * 3, 0.5)
            if keep.sum() >= 3:
                a, b = np.polyfit(xs[keep], ys[keep], 1)
            return lambda x, a=a, b=b: float(a * x + b)
    if points:
        m = float(np.median([p[1] for p in points]))
        return lambda x, m=m: m
    return lambda x, d=default: d


@dataclass
class Slot:
    sym: object
    score: float
    alts: list            # [(sym, score), ...] najlepsze alternatywy
    x0: float
    x1: float
    sure: bool
    from_votes: int = 0


MAX_ROWS = 48     # wierszy na dopasowanie szablonu (szybkość)


def slot_scores(V, x, L, margin, tmpl_fn, shifts, scales, k):
    if len(_TCACHE) > 4000:
        _TCACHE.clear()
    """Dopasowanie szablonów wszystkich symboli w danym miejscu.
    Zwraca (wyniki_per_symbol, najlepsze (shift, scale) per symbol)."""
    H, W = V.shape
    if H > MAX_ROWS:     # wysokie wycinki: równomierna próbka wierszy (k proporcjonalnie)
        V = V[np.linspace(0, H - 1, MAX_ROWS).round().astype(int)]
        k = max(2, int(round(k * MAX_ROWS / H)))
        H = MAX_ROWS
    best = None
    best_sf = None
    for f in scales:
        Lf = max(6, int(round(L * f)))
        T = tmpl_fn(Lf, margin)
        for s in shifts:
            xs = int(round(x + s)) - margin
            xe = xs + Lf + 2 * margin
            if xs < 0 or xe > W:
                continue
            S, n = _norm_rows(V[:, xs:xe])
            S[n < 0.6] = 0
            # wiersze o niskim kontraście (brud, rozmycie) mają mniejszą wagę
            wgt = np.clip(n / max(1e-6, float(np.percentile(n, 90))), 0, 1) ** 0.5
            C = (S @ T.T) * wgt[:, None]
            kk = min(k, C.shape[0])
            agg = np.sort(C, axis=0)[-kk:].mean(0)
            # kara za przesunięcie / skalę – preferuj pozycję oczekiwaną
            agg = agg - 0.03 * abs(s) / max(1.0, float(np.max(np.abs(shifts)))) - 0.4 * abs(f - 1.0)
            if best is None:
                best = agg.copy()
                best_sf = np.tile([[s, f]], (len(agg), 1)).astype(float)
            else:
                upd = agg > best
                best[upd] = agg[upd]
                best_sf[upd] = [s, f]
    return best, best_sf


# ------------------------------------------------------------- Code 39 -----

class Code39:
    name = 'Code 39'

    def __init__(self):
        self._cache = {}
        self.ratios = (1.0, 1.0, 2.5, 2.5)   # nb, ns, wb, ws

    def candidates(self, B, valid):
        cands = []
        ar = np.arange(9)
        for r in range(B.shape[0]):
            cols, st, ln = runs_of(B[r], valid[r])
            n = len(cols)
            if n < 11:
                continue
            idx = np.arange(1, n - 9)
            idx = idx[(cols[idx] == 1) & (cols[idx - 1] == 0) & (cols[idx + 9] == 0)]
            if not len(idx):
                continue
            ok = np.all(cols[idx[:, None] + ar] >= 0, axis=1)
            idx = idx[ok]
            if not len(idx):
                continue
            Wn = ln[idx[:, None] + ar].astype(float)
            Ws = np.sort(Wn, axis=1)
            nmax, wmin, wmax, nmin = Ws[:, 5], Ws[:, 6], Ws[:, 8], np.maximum(Ws[:, 0], 1)
            good = (wmin >= 1.45 * nmax) & (wmax <= 2.6 * wmin) & (nmax <= 3.5 * nmin)
            for i, w, wm in zip(idx[good], Wn[good], wmin[good]):
                ch = C39_LOOKUP.get(tuple((w >= wm).astype(int)))
                if ch is None:
                    continue
                gap = ln[i + 9]
                cands.append((r, int(st[i]), int(st[i + 8] + ln[i + 8]), ch, (w, gap)))
        return cands

    def estimate(self, clusters):
        nb, ns, wb, ws, gaps, cw_pts = [], [], [], [], [], []
        for cl in clusters:
            if cl['votes'] < 2 or cl['purity'] < 0.6:
                continue
            pat = [c == 'w' for c in C39[cl['sym']]]
            cws = []
            for (_, x0, x1, _, (w, gap)) in cl['members']:
                cw = w.sum(); cws.append(cw)
                for j, wide in enumerate(pat):
                    lst = (wb if wide else nb) if j % 2 == 0 else (ws if wide else ns)
                    lst.append(w[j] / cw)
                if 0 < gap < 0.25 * cw:
                    gaps.append(gap / cw)
            cw_pts.append((cl['x0'], float(np.median(cws))))
        if nb and ns and wb and ws:
            self.ratios = tuple(float(np.median(a)) for a in (nb, ns, wb, ws))
        gap_ratio = float(np.median(gaps)) if gaps else self.ratios[1]
        return cw_pts, gap_ratio

    def templates(self, L, m):
        key = ('39', L, m, tuple(round(r, 3) for r in self.ratios))
        if key not in _TCACHE:
            rnb, rns, rwb, rws = self.ratios
            T = []
            for ch in C39_CHARS:
                ws = [(rwb if c == 'w' else rnb) if j % 2 == 0 else (rws if c == 'w' else rns)
                      for j, c in enumerate(C39[ch])]
                T.append(np.pad(render(ws, L), m))
            _TCACHE[key] = _norm_rows(np.asarray(T))[0]
        return _TCACHE[key]

    start_syms = ('*',)

    def tol(self, cands):
        return max(3.0, 1.5 * float(np.median([min(c[4][0]) for c in cands])))

    def decode(self, V, cands, sx):
        clusters = cluster_candidates(cands, self.tol(cands))
        starts = [c for c in clusters if c['sym'] == '*' and c['votes'] >= 2]
        if not starts:
            return None
        st = min(starts, key=lambda c: abs(c['x0'] - sx))
        cw_pts, gap_ratio = self.estimate(clusters)
        cw_of = lin_model(cw_pts, float(np.median([c[4][0].sum() for c in cands])))
        good = [c for c in clusters if c['votes'] >= 3 and c['purity'] >= 0.7]
        return self._walk(V, st, good, cw_of, gap_ratio, max(3, len(V) // 8))

    def _walk(self, V, start, good, cw_of, gap_ratio, k):
        H, W = V.shape
        slots = [Slot('*', 1.0, [('*', 1.0)], start['x0'], start['x1'], True, start['votes'])]
        x = start['x1'] + gap_ratio * cw_of(start['x0'])
        complete = False
        for _ in range(80):
            L = cw_of(x)
            gap = gap_ratio * L
            if x + 0.6 * L > W:
                break
            tol = max(2.0, 0.08 * L)
            near = [c for c in good if abs(c['x0'] - x) <= tol + 1]
            cl = min(near, key=lambda c: (abs(c['x0'] - x), -c['votes'])) if near else None
            margin = max(1, int(round(gap / 2)))
            shifts = np.arange(-math.ceil(tol), math.ceil(tol) + 1)
            sc, sf = slot_scores(V, x, L, margin, self.templates, shifts, (0.95, 1.0, 1.05), k)
            if sc is None:
                break
            order = np.argsort(-sc)
            alts = [(C39_CHARS[i], float(sc[i])) for i in order[:4]]
            # hipoteza końca kodu: '*' + jasna strefa ciszy za nim
            if len(slots) >= 2:
                stop_sc, stop_s = self._stop_score(V, x, L, margin, shifts, k)
                istar = C39_CHARS.index('*')
                if stop_sc >= 0.7 and (sc[istar] >= sc[order[0]] - 0.08 or stop_sc >= sc[order[0]]):
                    s0 = x + stop_s
                    slots.append(Slot('*', float(stop_sc), alts, s0, s0 + L, True, 0))
                    complete = True
                    break
            if cl is not None and sc[C39_CHARS.index(cl['sym'])] >= sc[order[0]] - 1e-9:
                sym = cl['sym']
                x0, x1 = cl['x0'], cl['x1']
                score = float(sc[C39_CHARS.index(sym)])
                # pewny tylko, gdy głosowanie wierszy i dopasowanie szablonów wskazują to samo
                sure = C39_CHARS[order[0]] == sym and score >= 0.6
                votes = cl['votes']
            else:
                i = order[0]
                if C39_CHARS[i] == '*':      # koniec tylko przez test strefy ciszy
                    i = order[1]
                sym = C39_CHARS[i]
                s, f = sf[i]
                x0 = x + s
                x1 = x0 + L * f
                score = float(sc[i])
                margin_sc = sc[order[0]] - sc[order[1]]
                sure = score >= 0.6 and margin_sc >= 0.06 and i == order[0]
                votes = 0
                if score < 0.25:   # koniec kodu / brak danych
                    break
            slots.append(Slot(sym, score, alts, x0, x1, sure, votes))
            if sym == '*' and len(slots) > 1:
                complete = True
                break
            x = x1 + gap
        if len(slots) < 2:
            return None
        return self._finish(slots, complete)

    def _stop_score(self, V, x, L, margin, shifts, k):
        """Dopasowanie '*' razem ze strefą ciszy (jasne tło) za kodem."""
        H, W = V.shape
        q = int(round(0.5 * L))
        Lf = max(6, int(round(L)))
        rnb, rns, rwb, rws = self.ratios
        ws = [(rwb if c == 'w' else rnb) if j % 2 == 0 else (rws if c == 'w' else rns)
              for j, c in enumerate(C39['*'])]
        t = np.pad(render(ws, Lf), (margin, margin + q))
        T, _ = _norm_rows(t[None])
        best, bs = -1.0, 0
        for s in shifts:
            xs = int(round(x + s)) - margin
            xe = xs + len(t)
            if xs < 0 or xe > W:
                continue
            S, n = _norm_rows(V[:, xs:xe])
            S[n < 0.6] = 0
            c = S @ T[0]
            kk = min(k, len(c))
            v = float(np.sort(c)[-kk:].mean())
            if v > best:
                best, bs = v, s
        return best, bs

    def _finish(self, slots, complete):
        _mark_outliers(slots)
        data_slots = slots[1:-1] if complete else slots[1:]
        text = ''.join(s.sym for s in data_slots)
        notes = []
        valid = False
        # VIN – cyfra kontrolna
        text, vin_note, vin_valid, data_slots = _vin_fix(text, data_slots)
        if vin_note:
            notes.append(vin_note)
        valid = vin_valid
        # Code 39 mod 43 (opcjonalna)
        if complete and len(text) >= 2 and all(c in C39_VALUE for c in text):
            chk = sum(C39_VALUE[c] for c in text[:-1]) % 43
            if C39_VALUE[text[-1]] == chk and len(text) > 3:
                notes.append('suma kontrolna mod 43 zgodna')
                valid = True
        unsure = [i for i, s in enumerate(data_slots) if not s.sure]
        return dict(format=self.name, text=text, complete=complete, valid=valid,
                    slots=[slots[0]] + data_slots + ([slots[-1]] if complete else []),
                    unsure=unsure, notes=notes,
                    x0=slots[0].x0, x1=slots[-1].x1,
                    score=float(np.mean([s.score for s in data_slots])) if data_slots else 0.0,
                    symbols=['*'] + [s.sym for s in data_slots] + (['*'] if complete else []))


def _mark_outliers(slots):
    """Znak dopasowany wyraźnie gorzej niż pozostałe = prawdopodobnie uszkodzony → niepewny."""
    sc = [s.score for s in slots[1:]]
    if len(sc) < 3:
        return
    med = float(np.median(sc))
    for i, s in enumerate(slots):
        if i and s.sure and s.score < med - 0.1:
            s.sure = False


def _vin_fix(text, data_slots):
    """Szuka VIN (17 znaków) w treści, sprawdza cyfrę kontrolną,
    w razie potrzeby próbuje alternatyw w niepewnych pozycjach."""
    if len(text) < 17:
        return text, None, False, data_slots
    offs = list(range(len(text) - 16))
    # najpierw pozycje, gdzie VIN już się zgadza, potem te złożone wyłącznie z dozwolonych znaków
    offs.sort(key=lambda o: (not vin_ok(text[o:o + 17]),
                             sum(c not in VIN_ALPHABET for c in text[o:o + 17]),
                             o not in (0, len(text) - 17), o))
    mismatch = None
    for off in offs[:3]:
        vin = text[off:off + 17]
        if sum(c in VIN_ALPHABET for c in vin) < 16:
            continue
        if vin_ok(vin):
            return text, f'VIN {vin}: cyfra kontrolna zgodna', True, data_slots
        # próba naprawy niepewnych pozycji
        idx = [off + i for i in range(17) if not data_slots[off + i].sure or vin[i] not in VIN_ALPHABET]
        idx = sorted(idx, key=lambda i: data_slots[i].score)[:4]
        best = None
        for combo in itertools.product(*[[a for a in data_slots[i].alts[:3] if a[0] in VIN_ALPHABET] for i in idx]):
            t = list(text)
            for i, (sym, _) in zip(idx, combo):
                t[i] = sym
            cand = ''.join(t)
            if vin_ok(cand[off:off + 17]):
                sc = sum(a[1] for a in combo)
                if best is None or sc > best[0]:
                    best = (sc, cand, combo)
        if best:
            _, cand, combo = best
            new_slots = list(data_slots)
            for i, (sym, sc) in zip(idx, combo):
                s = new_slots[i]
                if s.sym != sym:
                    new_slots[i] = Slot(sym, sc, s.alts, s.x0, s.x1, False, s.from_votes)
            return cand, f'VIN {cand[off:off + 17]}: dopasowany cyfrą kontrolną', True, new_slots
        if mismatch is None and all(c in VIN_ALPHABET for c in vin):
            mismatch = f'VIN {vin}: cyfra kontrolna NIEZGODNA (sprawdź ręcznie)'
    if mismatch:
        return text, mismatch, False, data_slots
    return text, None, False, data_slots


# ------------------------------------------------------------ Code 128 -----

def _c128_text(vals):
    cur = {103: 'A', 104: 'B', 105: 'C'}.get(vals[0])
    if cur is None:
        return None
    out = []
    shift = False
    for v in vals[1:]:
        cs = cur
        if shift:
            cs = 'A' if cur == 'B' else 'B'
            shift = False
        if cs == 'C':
            if v < 100:
                out.append(f'{v:02d}')
            elif v == 100:
                cur = 'B'
            elif v == 101:
                cur = 'A'
            elif v == 102:
                out.append('\x1d' if out else '')
        else:
            if v < 64:
                out.append(chr(v + 32))
            elif v < 96:
                out.append(chr(v - 64) if cs == 'A' else chr(v + 32))
            elif v == 98:
                shift = True
            elif v == 99:
                cur = 'C'
            elif v == 100:
                cur = 'B' if cs == 'A' else cur
            elif v == 101:
                cur = 'A' if cs == 'B' else cur
            elif v == 102:
                out.append('\x1d' if out else '')
    return ''.join(out)


def _c128_check(vals):
    return (vals[0] + sum(i * v for i, v in enumerate(vals[1:-1], 1))) % 103 == vals[-1]


class Code128:
    name = 'Code 128'

    def __init__(self):
        self._cache = {}
        self.spread = 0.0   # rozlanie farby w modułach (kreski grubsze o +spread)

    def candidates(self, B, valid):
        cands = []
        ar = np.arange(6)
        for r in range(B.shape[0]):
            cols, st, ln = runs_of(B[r], valid[r])
            n = len(cols)
            if n < 8:
                continue
            idx = np.arange(1, n - 6)
            idx = idx[(cols[idx] == 1) & (cols[idx - 1] >= 0)]
            if not len(idx):
                continue
            idx = idx[np.all(cols[idx[:, None] + ar] >= 0, axis=1)]
            if not len(idx):
                continue
            Wn = ln[idx[:, None] + ar].astype(float)
            m = Wn.sum(1) / 11.0
            E = (Wn[:, :4] + Wn[:, 1:5]) / m[:, None]
            Er = np.round(E)
            good = (m >= 1.0) & np.all(np.abs(E - Er) <= 0.42, axis=1) & np.all((Er >= 2) & (Er <= 7), axis=1)
            for i, w, mm, er in zip(idx[good], Wn[good], m[good], Er[good].astype(int)):
                opts = C128_EDGE.get(tuple(er))
                if not opts:
                    continue
                d = [np.abs(w / mm - mods).sum() for _, mods in opts]
                b = int(np.argmin(d))
                if d[b] > 3.0:
                    continue
                cands.append((r, int(st[i]), int(st[i + 5] + ln[i + 5]), opts[b][0], (w, mm)))
        return cands

    def templates(self, L, m, stop=False):
        key = ('128', L, m, round(self.spread, 2), stop)
        if key not in _TCACHE:
            g = self.spread
            pats = [C128_MODS[C128_STOP]] if stop else C128_MODS[:106]
            T = []
            for mods in pats:
                ws = [max(0.3, k + g) if j % 2 == 0 else max(0.3, k - g) for j, k in enumerate(mods)]
                T.append(np.pad(render(ws, L), m))
            _TCACHE[key] = _norm_rows(np.asarray(T))[0]
        return _TCACHE[key]

    start_syms = (103, 104, 105)

    def tol(self, cands):
        return max(2.0, 1.2 * float(np.median([c[4][1] for c in cands])))

    def decode(self, V, cands, sx):
        mod = np.median([c[4][1] for c in cands])
        clusters = cluster_candidates(cands, self.tol(cands))
        starts = [c for c in clusters if c['sym'] in self.start_syms and c['votes'] >= 2]
        if not starts:
            return None
        st = min(starts, key=lambda c: abs(c['x0'] - sx))
        good = [c for c in clusters if c['votes'] >= 3 and c['purity'] >= 0.7]
        pts, sp = [], []
        for cl in clusters:
            if cl['votes'] < 2 or cl['purity'] < 0.6:
                continue
            ms = []
            for (_, _, _, v, (w, m)) in cl['members']:
                ms.append(m)
                mods = C128_MODS[v]
                sp.extend((w[j] / m - mods[j]) * (1 if j % 2 == 0 else -1) for j in range(6))
            pts.append((cl['x0'], float(np.median(ms))))
        self.spread = round(float(np.clip(np.median(sp) if sp else 0.0, -0.6, 0.6)) * 10) / 10
        mod_of = lin_model(pts, float(mod))
        return self._walk(V, st, good, mod_of, max(3, len(V) // 8))

    def _walk(self, V, start, good, mod_of, k):
        H, W = V.shape
        slots = [Slot(start['sym'], 1.0, [(start['sym'], 1.0)], start['x0'], start['x1'], True, start['votes'])]
        x = start['x0'] + 11 * mod_of(start['x0'])
        complete = False
        for _ in range(120):
            m = mod_of(x)
            L = 11 * m
            if x + 0.6 * L > W:
                break
            tol = max(1.5, 0.6 * m)
            shifts = np.arange(-math.ceil(tol), math.ceil(tol) + 1)
            sc, sf = slot_scores(V, x, L, 0, self.templates, shifts, (0.97, 1.0, 1.03), k)
            if sc is None:
                break
            if len(slots) >= 3:
                ssc, ssf = slot_scores(V, x, 13 * m, 0, lambda Lf, mm: self.templates(Lf, mm, True),
                                       shifts, (0.97, 1.0, 1.03), k)
                if ssc is not None and ssc[0] > sc.max() and ssc[0] > 0.4:
                    slots.append(Slot(C128_STOP, float(ssc[0]), [(C128_STOP, float(ssc[0]))],
                                      x + ssf[0][0], x + ssf[0][0] + 13 * m * ssf[0][1], True))
                    complete = True
                    break
            order = np.argsort(-sc)
            alts = [(int(i), float(sc[i])) for i in order[:4]]
            near = [c for c in good if abs(c['x0'] - x) <= tol + 1]
            cl = min(near, key=lambda c: (abs(c['x0'] - x), -c['votes'])) if near else None
            if cl is not None and sc[cl['sym']] >= sc[order[0]] - 1e-9:
                v, x0, x1, votes = cl['sym'], cl['x0'], cl['x0'] + L, cl['votes']
                score = float(sc[v])
                sure = int(order[0]) == v and score >= 0.6
            else:
                v = int(order[0]); s, f = sf[v]
                x0 = x + s; x1 = x0 + L * f
                score = float(sc[v])
                sure = score >= 0.6 and sc[order[0]] - sc[order[1]] >= 0.06
                votes = 0
                if score < 0.25:
                    break
            slots.append(Slot(v, score, alts, x0, x1, sure, votes))
            x = x1
        if not complete or len(slots) < 3:
            return None
        return self._finish(slots)

    def _finish(self, slots):
        vals = [s.sym for s in slots[:-1]]
        notes = []
        valid = _c128_check(vals)
        if not valid:
            # spróbuj alternatyw w najmniej pewnych pozycjach
            idx = sorted([i for i in range(1, len(vals)) if not slots[i].sure],
                         key=lambda i: slots[i].score)[:3]
            best = None
            for nchg in ((1, 2) if len(idx) <= 2 else (1,)):
                for pos in itertools.combinations(idx, nchg):
                    for combo in itertools.product(*[slots[i].alts[1:3] for i in pos]):
                        t = list(vals)
                        for i, (v, _) in zip(pos, combo):
                            t[i] = v
                        if _c128_check(t):
                            sc = sum(a[1] for a in combo) - sum(slots[i].score for i in pos)
                            if best is None or sc > best[0]:
                                best = (sc, t, pos)
                if best:
                    break
            if best:
                _, vals, pos = best
                for i in pos:
                    s = slots[i]
                    slots[i] = Slot(vals[i], s.score, s.alts, s.x0, s.x1, False, s.from_votes)
                valid = True
                notes.append('poprawiono wg sumy kontrolnej')
        notes.append('suma kontrolna zgodna' if valid else 'suma kontrolna NIEZGODNA')
        text = _c128_text(vals[:-1])
        if text is None:
            return None
        data_slots = slots[1:-2]
        unsure = [i for i, s in enumerate(data_slots) if not s.sure]
        return dict(format=self.name, text=text, complete=True, valid=valid,
                    slots=slots, unsure=unsure, notes=notes,
                    x0=slots[0].x0, x1=slots[-1].x1,
                    score=float(np.mean([s.score for s in slots[1:-1]])),
                    symbols=vals + [C128_STOP])


def _rank(r):
    return (r['complete'], r['valid'], -len(r['unsure']), not r.get('merged', False), len(r['text']), r['score'])


# ------------------------------------------------------------ generator ----

def generate(fmt, symbols, narrow=4, height=200, quiet=40, label=None):
    """Czysty obraz kodu (PIL, L) z listy symboli."""
    widths = []
    if fmt == 'Code 39':
        for i, ch in enumerate(symbols):
            widths += [3 * narrow if c == 'w' else narrow for c in C39[ch]]
            if i < len(symbols) - 1:
                widths.append(narrow)
    else:
        for v in symbols:
            widths += [k * narrow for k in C128_MODS[v]]
    total = sum(widths) + 2 * quiet
    extra = 50 if label else 0
    img = Image.new('L', (total, height + 2 * 10 + extra), 255)
    d = ImageDraw.Draw(img)
    x = quiet
    for j, w in enumerate(widths):
        if j % 2 == 0:
            d.rectangle([x, 10, x + w - 1, 10 + height], fill=0)
        x += w
    if label:
        d.text((total // 2, height + 10 + extra // 2 + 5), label, fill=0, font=_font(30), anchor='mm')
    return img


def _font(size):
    for name in ('arial.ttf', 'DejaVuSans.ttf', 'segoeui.ttf'):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            pass
    return ImageFont.load_default()


# ----------------------------------------------------- wykrywanie obszarów -

def detect_regions(gray, max_side=1600, scales=(1.0, 0.5, 0.25)):
    """Zwraca listę obróconych prostokątów ((cx,cy),(dł,wys),kąt_osi_stopnie)
    w układzie oryginalnego obrazu. Oś = kierunek prostopadły do kresek.
    Analiza w kilku skalach: w pomniejszeniu grube kreski (duże kody blisko obiektywu)
    stają się cienkie i dają spójny obszar."""
    H, W = gray.shape
    sc0 = min(1.0, float(max_side) / max(H, W))
    final = []
    for f in scales:
        sc = sc0 * f
        if max(H, W) * sc < 350:
            break
        small = cv2.resize(gray, None, fx=sc, fy=sc, interpolation=cv2.INTER_AREA) if sc < 1 else gray
        # grubsze skale tylko uzupełniają: obszar dodawany, jeśli nie nachodzi na już znaleziony
        for r in _finish_regions(_detect_rects(small, sc)):
            if all(not _overlap(r, o) for o in final):
                final.append(r)
    return final


def _detect_rects(small, sc):
    rects = []
    g = cv2.GaussianBlur(small.astype(np.float32), (3, 3), 0)
    gx = cv2.Sobel(g, cv2.CV_32F, 1, 0, ksize=3)
    gy = cv2.Sobel(g, cv2.CV_32F, 0, 1, ksize=3)
    # tensor struktury: kreski = silne gradienty o jednym kierunku
    k = (7, 7)
    jxx = cv2.blur(gx * gx, k); jyy = cv2.blur(gy * gy, k); jxy = cv2.blur(gx * gy, k)
    tr = jxx + jyy
    coh = np.sqrt((jxx - jyy) ** 2 + 4 * jxy ** 2) / (tr + 1e-6)
    theta = 0.5 * np.degrees(np.arctan2(2 * jxy, jxx - jyy))       # kierunek gradientu
    energy = np.sqrt(tr)
    # dodatkowo: wiele zmian znaku gradientu (naprzemienne kreski)
    e_thr = max(15.0, float(np.percentile(energy, 80)) * 0.8)
    mask = (coh > 0.55) & (energy > e_thr)
    hs = small.shape
    for a in range(0, 180, 15):
        d = ((theta - a + 90) % 180) - 90
        m = (mask & (np.abs(d) <= 11)).astype(np.uint8) * 255
        if m.sum() < 255 * 200:
            continue
        R = cv2.getRotationMatrix2D((hs[1] / 2, hs[0] / 2), a, 1.0)   # gradient -> poziomo
        cos, sin = abs(R[0, 0]), abs(R[0, 1])
        nw, nh = int(hs[0] * sin + hs[1] * cos), int(hs[0] * cos + hs[1] * sin)
        R[0, 2] += nw / 2 - hs[1] / 2; R[1, 2] += nh / 2 - hs[0] / 2
        mr = cv2.warpAffine(m, R, (nw, nh), flags=cv2.INTER_NEAREST)
        mr = cv2.morphologyEx(mr, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_RECT, (17, 3)))
        mr = cv2.morphologyEx(mr, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (9, 5)))
        Ri = cv2.invertAffineTransform(R)
        cnts, _ = cv2.findContours(mr, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        for c in cnts:
            if cv2.contourArea(c) < 150:
                continue
            x, y, w, h = cv2.boundingRect(c)
            if w < 25 or w < 1.2 * h:
                continue
            pts = c.reshape(-1, 2).astype(np.float32)
            pts = cv2.transform(pts.reshape(-1, 1, 2), Ri).reshape(-1, 2) / sc
            rects.append(pts)
    return rects


def _finish_regions(rects):
    regions = []
    for pts in rects:
        r = _axis_rect(pts)
        if r is None:
            continue
        regions.append(r)
    regions = _merge_regions(regions)
    out = []
    for r in regions:
        (cx, cy), (L, S), ang = r
        if L < 60 or S < 10 or L / S < 1.5:
            continue
        out.append(r)
    # usuń duplikaty
    out.sort(key=lambda r: -r[1][0] * r[1][1])
    final = []
    for r in out:
        if all(not _overlap(r, f) for f in final):
            final.append(r)
    return final


def _axis_rect(pts):
    if len(pts) < 4:
        return None
    (cx, cy), (w, h), a = cv2.minAreaRect(pts)
    if w < h:
        w, h = h, w
        a += 90
    a = ((a + 90) % 180) - 90
    return ((cx, cy), (w, h), a)


def _rect_pts(r):
    return cv2.boxPoints(((r[0][0], r[0][1]), (r[1][0], r[1][1]), r[2]))


def _overlap(a, b):
    pa, pb = _rect_pts(a), _rect_pts(b)
    inter, _ = cv2.intersectConvexConvex(pa.astype(np.float32), pb.astype(np.float32))
    small = min(a[1][0] * a[1][1], b[1][0] * b[1][1])
    return inter > 0.5 * small


def _merge_regions(regs):
    regs = list(regs)
    base = [r[1][1] for r in regs]       # wysokość pierwotnych pasów (bez łańcuchowego rozrostu)
    changed = True
    while changed:
        changed = False
        for i in range(len(regs)):
            for j in range(i + 1, len(regs)):
                a, b = regs[i], regs[j]
                da = abs(((a[2] - b[2]) + 90) % 180 - 90)
                if da > 8:
                    continue
                ang = math.radians(a[2])
                ux, uy = math.cos(ang), math.sin(ang)
                dx, dy = b[0][0] - a[0][0], b[0][1] - a[0][1]
                along = abs(dx * ux + dy * uy) - (a[1][0] + b[1][0]) / 2
                perp = abs(-dx * uy + dy * ux)
                S = max(a[1][1], b[1][1])
                # fragmenty tego samego pasa (kod przerwany uszkodzeniem)
                ok = perp < 0.6 * S and along < 1.2 * S
                # pasy równoległe nad sobą (kod przecięty poziomą rysą/brudem)
                ok = ok or (perp < 2.2 * S and along < -0.3 * min(a[1][0], b[1][0]))
                if ok:
                    r = _axis_rect(np.vstack([_rect_pts(a), _rect_pts(b)]).astype(np.float32))
                    # łączenie nie może skleić kilku kodów jeden nad drugim w jeden blok
                    if r[1][1] > 3.2 * max(base[i], base[j]):
                        continue
                    regs[i] = r
                    base[i] = max(base[i], base[j])
                    regs.pop(j)
                    base.pop(j)
                    changed = True
                    break
            if changed:
                break
    return regs


def rectify(gray, region, ext_x=0.22, ext_y=0.6):
    """Prostuje obszar: kreski pionowo. Zwraca (wycinek, M 2x3 oryg->wycinek, (y0,y1) pasa kodu)."""
    (cx, cy), (L, S), ang = region
    Wc = int(L * (1 + 2 * ext_x)) + 20
    Hc = int(S * (1 + 2 * ext_y)) + 10
    M = cv2.getRotationMatrix2D((cx, cy), ang, 1.0)
    M[0, 2] += Wc / 2 - cx
    M[1, 2] += Hc / 2 - cy
    crop = cv2.warpAffine(gray, M, (Wc, Hc), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)
    # dokładne prostowanie: maksymalizacja ostrości profilu kolumn
    full = crop.astype(np.float32)
    # wiersze z kreskami: duża energia gradientu poziomego
    ge = np.abs(np.diff(full, axis=1)).mean(1)
    rows_bar = ge >= np.percentile(ge, 60)

    def sharp(a):
        R = cv2.getRotationMatrix2D((Wc / 2, Hc / 2), a, 1.0)
        r = cv2.warpAffine(full, R, (Wc, Hc), borderMode=cv2.BORDER_REPLICATE) if a else full
        sub = r[int(Hc * 0.08):int(Hc * 0.92)]
        g = np.abs(np.diff(sub, axis=1)).mean(1)
        sub = sub[g >= np.percentile(g, 50)]
        p = sub.mean(0)
        return float(np.sum(np.diff(p) ** 2))
    best_a = max(np.arange(-9, 9.01, 0.75), key=sharp)
    best_a = max(np.arange(best_a - 0.6, best_a + 0.61, 0.15), key=sharp)
    best_a = float(round(best_a, 2))
    if best_a:
        R = cv2.getRotationMatrix2D((Wc / 2, Hc / 2), best_a, 1.0)
        M = _compose(R, M)
        crop = cv2.warpAffine(gray, M, (Wc, Hc), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)
    yb = [Hc / 2 - S / 2, Hc / 2 + S / 2]
    # powiększenie, gdy kreski są bardzo cienkie
    V, _ = row_profiles(crop.astype(np.float32), step=4)
    if len(V):
        B, valid = binarize(V, max(9, Wc // 30))
        lens = []
        for r in range(len(B)):
            cols, st, ln = runs_of(B[r], valid[r])
            lens.extend(ln[cols == 1])
        if lens:
            narrow = np.percentile(lens, 20)
            if narrow < 3.5:
                f = min(4.0, 4.0 / max(narrow, 1.0))
                Sm = np.array([[f, 0, 0], [0, f, 0]], float)
                M = _compose(Sm, M)
                Wc, Hc = int(Wc * f), int(Hc * f)
                yb = [yb[0] * f, yb[1] * f]
                crop = cv2.warpAffine(gray, M, (Wc, Hc), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)
    return crop, M, tuple(yb)


def _compose(A, B):
    A3 = np.vstack([A, [0, 0, 1]]); B3 = np.vstack([B, [0, 0, 1]])
    return (A3 @ B3)[:2]


# ---------------------------------------------------- naprawa wycinka ------

def _quiet_left(V, grp):
    """Prawdziwy znak startu ma przed sobą jasną strefę ciszy (norma: ≥ 10 modułów).
    Odrzuca fałszywe „starty” znalezione w środku innego kodu."""
    x0 = int(np.median([g[1] for g in grp]))
    cw = float(np.median([g[2] - g[1] for g in grp]))
    q = max(4, int(0.5 * cw))
    a, b = max(0, x0 - q), max(0, x0 - 2)
    if b - a < 3:
        return True                      # start przy krawędzi wycinka – nie da się sprawdzić
    rows = sorted({g[0] for g in grp})
    dark = [float(V[r, a:b].mean()) for r in rows]
    return float(np.median(dark)) < 0.3


def _has_start(V, step=4):
    """Szybkie sito: czy w co `step`-tym wierszu widać znak startu Code 39 lub Code 128
    (w którymkolwiek kierunku). Obszary bez niego (tekst, faktura, rysy) są pomijane."""
    Vs = np.ascontiguousarray(V[::step]) if len(V) >= 3 * step else V
    W = Vs.shape[1]
    for flip in (False, True):
        Vf = np.ascontiguousarray(Vs[:, ::-1]) if flip else Vs
        B, valid = binarize(Vf, max(9, W // 30))
        lens = []
        for r in range(len(B)):
            cols, st, ln = runs_of(B[r], valid[r])
            lens.extend(ln[cols == 1])
        if lens:
            B, valid = binarize(Vf, int(12 * max(1.0, float(np.percentile(lens, 25)))))
        for dec in (Code39(), Code128()):
            if any(c[3] in dec.start_syms for c in dec.candidates(B, valid)):
                return True
    return False


def repair_crop(crop, raw=False):
    """Analiza wyprostowanego wycinka (kreski pionowo).
    Zwraca listę wyników – po jednym na każdy pas wierszy (kod)."""
    cropf = crop.astype(np.float32)
    V, ys = row_profiles(cropf, band=3, step=1)
    if len(V) < 3 or not _has_start(V):
        return []
    results = []
    W = V.shape[1]
    for flip in (False, True):
        Vf = np.ascontiguousarray(V[:, ::-1]) if flip else V
        # 1. przebieg – wstępne okno binaryzacji, 2. – dopasowane do szerokości kresek
        B, valid = binarize(Vf, max(9, W // 30))
        lens = []
        for r in range(0, len(B), 3):
            cols, st, ln = runs_of(B[r], valid[r])
            lens.extend(ln[cols == 1])
        if lens:
            narrow = max(1.0, float(np.percentile(lens, 25)))
            B, valid = binarize(Vf, int(12 * narrow))
        for dec in (Code39(), Code128()):
            cands = dec.candidates(B, valid)
            if len(cands) < 3:
                continue
            clusters = cluster_candidates(cands, dec.tol(cands))
            # znaki startu – rozdzielone na pasy wierszy (kilka kodów jeden nad drugim)
            starts = []
            for c in clusters:
                if c['sym'] not in dec.start_syms or c['votes'] < 2:
                    continue
                mem = sorted(c['members'], key=lambda m: m[0])
                grp = [mem[0]]
                for m in mem[1:] + [None]:
                    if m is not None and m[0] - grp[-1][0] <= 12:
                        grp.append(m)
                        continue
                    if len({g[0] for g in grp}) >= 2 and _quiet_left(Vf, grp):
                        starts.append(dict(x0=float(np.median([g[1] for g in grp])),
                                           rows=[g[0] for g in grp], merged=False))
                    if m is not None:
                        grp = [m]
            # ten sam kod przecięty uszkodzeniem: połącz sąsiednie pasy o tym samym x
            extra = []
            for a in starts:
                for b in starts:
                    if a is b or min(b['rows']) <= max(a['rows']) or abs(a['x0'] - b['x0']) > dec.tol(cands):
                        continue
                    span = max(max(a['rows']) - min(a['rows']), max(b['rows']) - min(b['rows']), 4)
                    if min(b['rows']) - max(a['rows']) <= 3 * span:
                        extra.append(dict(x0=(a['x0'] + b['x0']) / 2, rows=a['rows'] + b['rows'], merged=True))
            starts += extra
            for st in sorted(starts, key=lambda c: -len(c['rows']))[:10]:
                rows = st['rows']
                r0, r1 = min(rows), max(rows)
                span = max(r1 - r0, 4)
                for ext in (0.6, 2.0):   # 2.0: start widoczny tylko w części wierszy
                    lo = max(0, int(r0 - ext * span) - 3)
                    hi = min(len(V) - 1, int(r1 + ext * span) + 3)
                    sub = [(c[0] - lo,) + c[1:] for c in cands if lo <= c[0] <= hi]
                    if len(sub) < 3:
                        continue
                    try:
                        res = dec.decode(Vf[lo:hi + 1], sub, st['x0'])
                    except Exception:
                        res = None
                    if res is None:
                        continue
                    if flip:
                        res['x0'], res['x1'] = W - res['x1'], W - res['x0']
                    res['flip'] = flip
                    res['merged'] = st['merged'] or ext > 1
                    res['y0'], res['y1'] = float(ys[r0]), float(ys[r1] + 3)
                    res['band'] = (float(ys[lo]), float(ys[hi] + 3))
                    data = res['slots'][1:-1] if res['complete'] else res['slots'][1:]
                    res['support'] = (sum(1 for s_ in data if s_.from_votes >= 3) / len(data)) if data else 0.0
                    results.append(res)
                    if res['complete'] and not res['unsure']:
                        break
    if raw:
        return results
    # odrzuć słabe wyniki i nakładające się na lepsze
    results = [r for r in results if r['score'] >= 0.6 and len(r['text']) >= 1 and
               r['support'] >= (0.5 if r['complete'] else 0.7) and (r['complete'] or len(r['text']) >= 4)]
    results.sort(key=_rank, reverse=True)
    kept = []
    for r in results:
        area = max(1.0, (r['x1'] - r['x0']) * (r['band'][1] - r['band'][0]))
        if all(max(0.0, min(r['x1'], k['x1']) - max(r['x0'], k['x0'])) *
               max(0.0, min(r['band'][1], k['band'][1]) - max(r['band'][0], k['band'][0])) < 0.3 * area
               for k in kept):
            kept.append(r)
    return kept


# ------------------------------------------------------- całe zdjęcie -----

@dataclass
class Found:
    format: str
    text: str
    status: str               # 'czytelny' | 'naprawiony' | 'częściowy'
    notes: list = field(default_factory=list)
    unsure: list = field(default_factory=list)
    polygon: np.ndarray = None
    symbols: list = None
    paste: tuple = None       # (M, x0, x1, y0, y1) do wklejenia w zdjęcie
    alts: list = None
    matrix: np.ndarray = None  # Data Matrix: odtworzona macierz modułów
    homography: np.ndarray = None  # Data Matrix: siatka (kolumna, wiersz) → zdjęcie


def load_image(path):
    im = Image.open(path)
    im = ImageOps.exif_transpose(im).convert('RGB')
    return np.asarray(im)


def _zxing(img, invert=False, denoise=False, linear=False):
    """linear=True – tylko kody 1D (kilka razy szybciej; do wycinków z wykrytym kodem 1D)."""
    kw = dict(formats=zxingcpp.BarcodeFormat.AllLinear) if linear and hasattr(zxingcpp.BarcodeFormat, 'AllLinear') else {}
    img = np.ascontiguousarray(img)
    try:
        return zxingcpp.read_barcodes(img, try_rotate=True, try_downscale=True, try_invert=invert,
                                      try_denoise=denoise, **kw)
    except TypeError:          # starsze wersje zxing-cpp bez try_denoise
        try:
            return zxingcpp.read_barcodes(img, try_rotate=True, try_downscale=True, try_invert=invert, **kw)
        except Exception:
            return []
    except Exception:
        return []


_POOL = None
_THREADS = None


def set_threads(n):
    """Liczba wątków odczytu w tym procesie (przy przetwarzaniu kilku zdjęć naraz
    w osobnych procesach każdy dostaje część rdzeni)."""
    global _POOL, _THREADS
    _THREADS = max(1, int(n))
    if _POOL is not None:
        _POOL.shutdown(wait=False)
        _POOL = None


def _pool():
    """Wspólna pula wątków: zxing-cpp i OpenCV zwalniają GIL, więc odczyty wielu
    wycinków naprawdę idą równolegle."""
    global _POOL
    if _POOL is None:
        from concurrent.futures import ThreadPoolExecutor
        _POOL = ThreadPoolExecutor(max_workers=_THREADS or max(2, min(8, (os.cpu_count() or 2))))
    return _POOL


# nazwy formatów (starsze wersje zxing-cpp zwracają nazwy techniczne)
FORMAT_NAMES = {
    'Code39': 'Code 39', 'Code39Ext': 'Code 39', 'Code39Std': 'Code 39', 'Code128': 'Code 128',
    'Code93': 'Code 93', 'Code32': 'Code 32', 'ITF14': 'ITF-14', 'EAN13': 'EAN-13', 'EAN8': 'EAN-8',
    'UPCA': 'UPC-A', 'UPCE': 'UPC-E', 'QRCode': 'QR Code', 'MicroQRCode': 'Micro QR Code',
    'RMQRCode': 'rMQR Code', 'DataMatrix': 'Data Matrix', 'CompactPDF417': 'PDF417',
}
MATRIX_WORDS = ('QR', 'Matrix', 'Aztec', 'Maxi')


def format_name(bc):
    raw = str(bc.format).split('.')[-1]
    return FORMAT_NAMES.get(raw, raw)


def is_matrix(name):
    return any(w in name for w in MATRIX_WORDS)


class _Reads:
    """Zbiera odczyty zxing z różnych wariantów obrazu (bez powtórzeń), z wielokątami
    przeliczonymi na układ oryginalnego zdjęcia."""

    def __init__(self):
        self.out, self.seen = [], set()

    def add(self, res, scale=1.0):
        self.add_t(res, np.float64([[scale, 0, 0], [0, scale, 0]]))

    def add_t(self, res, A):
        """Wyniki z obrazu przekształconego macierzą afiniczną A (oryginał → obraz)."""
        Ai = cv2.invertAffineTransform(np.float64(A))
        n = 0
        for b in res:
            key = (format_name(b), b.text)
            if not b.text or key in self.seen:
                continue
            self.seen.add(key)
            poly = _poly_of(b, not is_matrix(format_name(b)))
            self.out.append((b, cv2.transform(poly.reshape(-1, 1, 2), Ai).reshape(-1, 2)))
            n += 1
        return n

    def covers(self, pt):
        return any(cv2.pointPolygonTest(p.reshape(-1, 1, 2).astype(np.float32),
                                        (float(pt[0]), float(pt[1])), False) >= 0 for _, p in self.out)


def _read_crop(gray, box, both=False):
    """Odczyt powiększonego (i wyostrzonego) wycinka (x0, y0, x1, y1).
    Zwraca listę (wyniki, A oryginał → wycinek). both – zawsze oba warianty."""
    x0, y0, x1, y1 = box
    crop = gray[y0:y1, x0:x1]
    k = float(np.clip(700 / max(crop.shape), 1.0, 6.0))
    up = cv2.resize(crop, None, fx=k, fy=k, interpolation=cv2.INTER_CUBIC) if k > 1 else crop
    A = np.float64([[k, 0, -k * x0], [0, k, -k * y0]])
    res = _zxing(up, invert=True)
    out = [(res, A)]
    if both or not res:
        sharp = cv2.addWeighted(up, 3.0, cv2.GaussianBlur(up, (0, 0), max(1.0, 0.8 * k)), -2.0, 0)
        out.append((_zxing(sharp), A))
    return out


def _read_region(gray, region):
    """Szybki odczyt obszaru 1D: obrót do poziomu, powiększenie cienkich kresek, zxing (tylko 1D).
    Zwraca listę (wyniki, M oryginał → wycinek)."""
    (cx, cy), (L, S), ang = region
    Wc, Hc = int(L * 1.5) + 20, int(S * 2.2) + 10
    k = float(np.clip(900 / max(Wc, 1), 1.0, 4.0))
    M = cv2.getRotationMatrix2D((cx, cy), ang, k)
    M[0, 2] += k * Wc / 2 - cx
    M[1, 2] += k * Hc / 2 - cy
    crop = cv2.warpAffine(gray, M, (int(k * Wc), int(k * Hc)), flags=cv2.INTER_CUBIC,
                          borderMode=cv2.BORDER_REPLICATE)
    res = _zxing(crop, invert=True, linear=True)
    if res:
        return [(res, M)]
    sharp = cv2.addWeighted(crop, 3.0, cv2.GaussianBlur(crop, (0, 0), max(1.0, 0.8 * k)), -2.0, 0)
    return [(_zxing(sharp, linear=True), M)]


def read_fast(gray, log=lambda s: None):
    """Tryb szybki: tylko odczyt czytelnych kodów, schodkami, bez naprawy.
    1) całe zdjęcie (oryginał, CLAHE), 2) tani podział na obszary podobne do kodów i odczyt
    tylko tych, których nie pokrywa już odczytany kod, 3) gdy nic nie znaleziono – obroty
    i powiększenie całego zdjęcia."""
    import dm_repair
    pool = _pool()
    r = _Reads()
    H, W = gray.shape
    f_plain = pool.submit(_zxing, gray, True)
    f_clahe = pool.submit(lambda: _zxing(cv2.createCLAHE(clipLimit=3.0, tileGridSize=(8, 8)).apply(gray),
                                         denoise=True))
    f_reg = pool.submit(detect_regions, gray, 1000, (1.0, 0.5))
    f_quad = pool.submit(dm_repair.find_quads, gray)
    r.add(f_plain.result())
    r.add(f_clahe.result())
    regions, quads = f_reg.result(), f_quad.result()
    log(f'  obszarów podobnych do kodów: {len(regions) + len(quads)}')
    jobs = [pool.submit(_read_region, gray, reg)
            for reg in sorted(regions, key=lambda g: g[1][0] * g[1][1])[:20] if not r.covers(reg[0])]
    for q in quads[:20]:
        x, y, w, h = cv2.boundingRect(q.astype(np.float32))
        if r.covers((x + w / 2, y + h / 2)) or max(w, h) < 20 or w * h > 0.25 * W * H:
            continue
        m = int(0.35 * max(w, h)) + 10
        jobs.append(pool.submit(_read_crop, gray, (max(0, x - m), max(0, y - m),
                                                   min(W, x + w + m), min(H, y + h + m))))
    for j in jobs:
        for res, A in j.result():
            r.add_t(res, A)
    if not r.out:
        f = min(1.0, 2000 / max(H, W))
        base = cv2.resize(gray, None, fx=f, fy=f, interpolation=cv2.INTER_AREA) if f < 1 else gray
        S = np.float64([[f, 0, 0], [0, f, 0]])
        jobs = [pool.submit(lambda a: (lambda im, A: (_zxing(im), _compose(A, S)))(*_rotated(base, a)), ang)
                for ang in (30, -30, 60, -60)]
        if max(H, W) <= 2500:
            jobs.append(pool.submit(lambda: (_zxing(cv2.resize(gray, None, fx=2, fy=2, interpolation=cv2.INTER_CUBIC)),
                                             np.float64([[2, 0, 0], [0, 2, 0]]))))
        for j in jobs:
            r.add_t(*j.result())
    return r.out


def read_standard(gray, regions=None):
    """Zwykły odczyt WSZYSTKICH formatów (1D, QR, Data Matrix, Aztec, PDF417, …)
    w kilku wariantach obrazu. Zwraca listę (barcode, wielokąt w układzie gray).
    regions – wynik detect_regions(gray), jeśli już policzony."""
    r = _Reads()
    add, add_t = r.add, r.add_t
    add(_zxing(gray, invert=True))
    clahe = cv2.createCLAHE(clipLimit=3.0, tileGridSize=(8, 8)).apply(gray)
    add(_zxing(clahe, denoise=True))
    h, w = gray.shape
    if max(h, w) <= 2500:      # małe kody 2D – powiększenie
        add(_zxing(cv2.resize(gray, None, fx=2, fy=2, interpolation=cv2.INTER_CUBIC)), 2.0)
    elif max(h, w) > 4000:     # bardzo duże zdjęcia – pomniejszenie
        f = 3000 / max(h, w)
        add(_zxing(cv2.resize(gray, None, fx=f, fy=f, interpolation=cv2.INTER_AREA)), f)
    # kody 1D pod dowolnym kątem: zxing czyta je tylko blisko poziomu/pionu (±15°)
    f = min(1.0, 2000 / max(h, w))
    base = cv2.resize(gray, None, fx=f, fy=f, interpolation=cv2.INTER_AREA) if f < 1 else gray
    S = np.float64([[f, 0, 0], [0, f, 0]])        # oryginał → pomniejszenie → obrót
    pool = _pool()
    jobs = [pool.submit(lambda a: [(lambda im, A: (_zxing(im), _compose(A, S)))(*_rotated(base, a))], ang)
            for ang in (30, -30, 60, -60)]
    # małe lub rozmyte kody: wycinki wokół kandydatów, powiększone i wyostrzone
    jobs += [pool.submit(_read_crop, gray, box, True) for box in _candidate_boxes(gray, regions=regions)]
    for j in jobs:
        for res, A in j.result():
            add_t(res, A)
    return r.out


def _rotated(img, ang):
    """Obrót bez przycinania; zwraca (obraz, macierz oryginał → obraz)."""
    h, w = img.shape[:2]
    R = cv2.getRotationMatrix2D((w / 2, h / 2), ang, 1.0)
    c, s_ = abs(R[0, 0]), abs(R[0, 1])
    nw, nh = int(h * s_ + w * c), int(h * c + w * s_)
    R[0, 2] += nw / 2 - w / 2
    R[1, 2] += nh / 2 - h / 2
    return cv2.warpAffine(img, R, (nw, nh), flags=cv2.INTER_LINEAR, borderValue=255), R


def _candidate_boxes(gray, limit=40, regions=None):
    """Prostokąty (x0, y0, x1, y1) wokół obszarów podobnych do kodów 1D i 2D, z marginesem."""
    import dm_repair
    H, W = gray.shape
    boxes = []
    for q in dm_repair.find_quads(gray):
        boxes.append(cv2.boundingRect(q.astype(np.float32)))
    for reg in (detect_regions(gray) if regions is None else regions):
        boxes.append(cv2.boundingRect(_rect_pts(reg).astype(np.float32)))
    def iou(a, b):
        ix = max(0, min(a[2], b[2]) - max(a[0], b[0]))
        iy = max(0, min(a[3], b[3]) - max(a[1], b[1]))
        inter = ix * iy
        ua = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
        return inter / max(1, ua)

    out = []
    # od najmniejszych: małe kody najbardziej zyskują na powiększeniu wycinka
    boxes.sort(key=lambda b: b[2] * b[3])
    for x, y, w, h in boxes:
        if w * h > 0.25 * W * H or max(w, h) < 20:
            continue
        m = int(0.35 * max(w, h)) + 10
        b = (max(0, x - m), max(0, y - m), min(W, x + w + m), min(H, y + h + m))
        if any(iou(b, o) > 0.5 for o in out):
            continue
        out.append(b)
        if len(out) >= limit:
            break
    return out


def _poly_of(bc, fat=False):
    p = bc.position
    pts = np.array([[p.top_left.x, p.top_left.y], [p.top_right.x, p.top_right.y],
                    [p.bottom_right.x, p.bottom_right.y], [p.bottom_left.x, p.bottom_left.y]], np.float32)
    if fat:   # kody 1D: zxing zwraca często samą linię – pogrubienie do prostokąta
        (cx, cy), (w, h), a = cv2.minAreaRect(pts)
        if w < h:
            w, h, a = h, w, a + 90
        pts = cv2.boxPoints(((cx, cy), (w, max(h, 0.12 * w)), a)).astype(np.float32)
    return pts


MODES = ('szybki', 'odzyskiwanie')


def process(rgb, log=lambda s: None, known=(), datamatrix=True, mode='odzyskiwanie',
            time_limit=None, info=None):
    """known – znane fragmenty treści (pomagają odtworzyć Data Matrix).
    mode: 'szybki' – tylko odczyt czytelnych kodów (ułamek sekundy, bez naprawy);
          'odzyskiwanie' – pełny odczyt i naprawa uszkodzonych kodów.
    time_limit – limit czasu naprawy [s] (None = bez limitu). Po jego przekroczeniu kolejne
          obszary nie są już sprawdzane; info['przerwano'] = True (info – opcjonalny słownik)."""
    if mode not in MODES:
        raise ValueError(f'nieznany tryb: {mode}')
    deadline = time.perf_counter() + time_limit if time_limit else None
    if info is not None:
        info['przerwano'] = False
    gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
    found: list[Found] = []
    fast = mode == 'szybki'
    regions = None if fast else detect_regions(gray)
    for bc, poly in (read_fast(gray, log) if fast else read_standard(gray, regions)):
        fmt = format_name(bc)
        if (not is_matrix(fmt) and len(bc.text) < 2) or any(f.text == bc.text for f in found):
            continue
        found.append(Found(fmt, bc.text, 'czytelny', polygon=poly))
    if fast:
        return _suppress(found)
    dm_job = None
    if datamatrix:      # szukanie Data Matrix równolegle z naprawą kodów 1D
        import dm_repair
        skip = [f.polygon for f in found if f.polygon is not None]
        dm_job = _pool().submit(dm_repair.find_and_repair, gray, skip, known, log, deadline)
    log(f'  obszarów podobnych do kodów: {len(regions)}')
    for reg in regions:
        if deadline and time.perf_counter() > deadline:
            if info is not None:
                info['przerwano'] = True
            log(f'  przerwano po limicie czasu ({time_limit:g} s)')
            break
        poly = _rect_pts(reg).astype(np.float32)
        c = np.array(reg[0], np.float32)
        if any(f.polygon is not None and cv2.pointPolygonTest(f.polygon.reshape(-1, 1, 2), (float(c[0]), float(c[1])), False) >= 0
               for f in found):
            continue
        crop, M, (yb0, yb1) = rectify(gray, reg)
        # najpierw zwykły odczyt wyprostowanego wycinka (tylko pas samego obszaru)
        ya, yb_ = max(0, int(yb0) - 4), min(crop.shape[0], int(yb1) + 4)
        zx = [b for b in _zxing(np.ascontiguousarray(crop[ya:yb_])) if not is_matrix(format_name(b))]
        Minv = cv2.invertAffineTransform(M)
        for b in zx:
            if len(b.text) < 2:
                continue
            same = [f for f in found if f.text == b.text]
            if same:
                if same[0].status != 'czytelny':
                    same[0].status = 'czytelny'
                    same[0].notes.append('potwierdzony zwykłym odczytem')
                continue
            pz = _poly_of(b, True) + np.array([0, ya], np.float32)
            pz = cv2.transform(pz.reshape(-1, 1, 2), Minv).reshape(-1, 2)
            found.append(Found(format_name(b), b.text, 'czytelny',
                               notes=['odczytany po wyprostowaniu'], polygon=pz))
        read1d = [f.polygon for f in found if f.status == 'czytelny' and f.polygon is not None
                  and not is_matrix(f.format)]
        results = repair_crop(_mask_codes(crop, M, read1d))
        if results and not any(r['complete'] for r in results):
            # kod może wychodzić poza wykryty obszar (uszkodzony koniec) – poszerz wycinek
            crop2, M2, yb2 = rectify(gray, reg, ext_x=0.9)
            r2 = repair_crop(_mask_codes(crop2, M2, read1d))
            if any(r['complete'] for r in r2):
                crop, M, (yb0, yb1), results = crop2, M2, yb2, r2
        for res in results:
            if len(res['text']) < 3 or res['score'] < 0.55:
                continue
            nd = max(1, len(res['symbols']) - 2)
            if len(res['unsure']) > max(2, 0.25 * nd):
                continue
            if res['format'] == 'Code 128' and not res['valid']:
                continue
            if any(f.text == res['text'] for f in found):
                continue
            status = 'naprawiony' if res['complete'] and (res['valid'] or not res['unsure']) else 'częściowy'
            notes = list(res['notes'])
            if res['unsure']:
                if res['format'] == 'Code 39':
                    pos = ', '.join(f"{i + 1} ('{res['text'][i]}', alt. {'/'.join(a[0] for a in res['slots'][i + 1].alts[1:3])})"
                                    for i in res['unsure'] if i < len(res['text']))
                else:
                    pos = ', '.join(str(i + 1) for i in res['unsure'])
                notes.append(f'niepewne pozycje: {pos}')
            if not res['complete']:
                notes.append('nie znaleziono końca kodu')
            Minv = cv2.invertAffineTransform(M)
            xs0, xs1, y0, y1 = res['x0'], res['x1'], res['y0'], res['y1']
            corners = np.array([[xs0, y0], [xs1, y0], [xs1, y1], [xs0, y1]], np.float32)
            polyo = cv2.transform(corners.reshape(-1, 1, 2), Minv).reshape(-1, 2)
            alts = None
            if res['format'] == 'Code 39':
                alts = [[a[0] for a in s_.alts[:3]] for s_ in res['slots'][1:1 + len(res['text'])]]
            found.append(Found(res['format'], res['text'], status, notes, res['unsure'], polyo,
                               res['symbols'] if res['complete'] else None,
                               (M, xs0, xs1, y0, y1, crop.shape), alts))
    if dm_job is not None:
        dm_res = dm_job.result()
        if info is not None and getattr(dm_res, 'interrupted', False):
            info['przerwano'] = True
        for r in dm_res:
            c = np.asarray(r.polygon, np.float32).mean(0)
            if any(f.text == r.text for f in found) or any(
                    f.polygon is not None and cv2.pointPolygonTest(
                        np.asarray(f.polygon, np.float32).reshape(-1, 1, 2), (float(c[0]), float(c[1])), False) >= 0
                    for f in found):
                continue
            found.append(Found('Data Matrix', r.text, r.status, list(r.notes), polygon=r.polygon,
                               matrix=r.matrix, homography=r.H))
    return _suppress(found)


def _mask_codes(crop, M, polys):
    """Zamalowuje (na jasno) kody 1D już odczytane zwykłym czytnikiem, które leżą w wycinku:
    naprawa nie analizuje ich drugi raz (oszczędność czasu przy kilku kodach jeden nad drugim)."""
    out = None
    H, W = crop.shape[:2]
    for p in polys:
        (cx, cy), (w, h), a = cv2.minAreaRect(np.asarray(p, np.float32))
        if w < h:
            w, h, a = h, w, a + 90
        box = cv2.boxPoints(((cx, cy), (w * 1.04, max(h, 0.18 * w)), a)).astype(np.float32)
        q = cv2.transform(box.reshape(-1, 1, 2), np.float64(M)).reshape(-1, 2)
        if q[:, 0].max() < 0 or q[:, 1].max() < 0 or q[:, 0].min() > W or q[:, 1].min() > H:
            continue
        if out is None:
            out = crop.copy()
        cv2.fillConvexPoly(out, np.round(q).astype(np.int32), 255)
    return crop if out is None else out


def _suppress(found):
    """Usuwa słabsze odczyty nakładające się na lepsze (np. fałszywy start w środku kodu)."""
    prio = {'czytelny': 0, 'naprawiony': 1, 'częściowy': 2}
    order = sorted(found, key=lambda f: (prio.get(f.status, 3), len(f.unsure or []), -len(f.text)))
    kept = []
    for f in order:
        if f.polygon is None:
            kept.append(f)
            continue
        pa = f.polygon.astype(np.float32)
        area = max(1.0, abs(cv2.contourArea(pa)))
        clash = False
        for k in kept:
            if k.polygon is None:
                continue
            try:
                inter, _ = cv2.intersectConvexConvex(pa, k.polygon.astype(np.float32))
            except cv2.error:
                inter = 0
            if inter > 0.3 * area:
                clash = True
                break
        if not clash:
            kept.append(f)
    return [f for f in found if any(f is k for k in kept)]


def paste_codes(rgb, found):
    """Wkleja czyste kody w miejsce naprawionych (z zachowaniem perspektywy/obrotu)."""
    out = rgb.copy()
    H, W = out.shape[:2]
    for f in found:
        if f.matrix is not None and f.homography is not None:
            out = _paste_matrix(out, f.matrix, f.homography)
            continue
        if f.paste is None or f.symbols is None:
            continue
        M, x0, x1, y0, y1, shape = f.paste
        bw = int(round(x1 - x0)); bh = int(round(y1 - y0))
        if bw < 10 or bh < 5:
            continue
        img = generate(f.format, f.symbols, narrow=4, height=200, quiet=0)
        bar = np.asarray(img.crop((0, 10, img.width, 210)).resize((bw, bh), Image.LANCZOS))
        pad = max(4, bw // 60)
        canvas = np.full((shape[0], shape[1]), 0, np.uint8)
        mask = np.zeros_like(canvas)
        xa, ya = int(round(x0)), int(round(y0))
        ya0, ya1 = max(0, ya - 3), min(shape[0], ya + bh + 3)
        xa0, xa1 = max(0, xa - pad), min(shape[1], xa + bw + pad)
        canvas[ya0:ya1, xa0:xa1] = 245
        mask[ya0:ya1, xa0:xa1] = 255
        hh = min(bh, shape[0] - ya); ww = min(bw, shape[1] - xa)
        if hh <= 0 or ww <= 0:
            continue
        canvas[ya:ya + hh, xa:xa + ww] = np.minimum(bar[:hh, :ww], 245)
        Minv = cv2.invertAffineTransform(M)
        wimg = cv2.warpAffine(canvas, Minv, (W, H), flags=cv2.INTER_LINEAR)
        wm = cv2.warpAffine(mask, Minv, (W, H), flags=cv2.INTER_LINEAR).astype(np.float32)[..., None] / 255
        out = (out * (1 - wm) + wimg[..., None] * wm).astype(np.uint8)
    return out


def _paste_matrix(out, matrix, Hg, mod=16):
    """Wkleja odtworzoną macierz Data Matrix w perspektywie zdjęcia."""
    H, W = out.shape[:2]
    R, C = matrix.shape
    q = 1                                   # moduł marginesu (strefa ciszy)
    img = np.where(np.pad(matrix, q, constant_values=False), 20, 245).astype(np.uint8)
    img = cv2.resize(img, None, fx=mod, fy=mod, interpolation=cv2.INTER_NEAREST)
    S = np.array([[1 / mod, 0, -q], [0, 1 / mod, -q], [0, 0, 1]], np.float64)
    Hm = Hg.astype(np.float64) @ S
    wimg = cv2.warpPerspective(img, Hm, (W, H), flags=cv2.INTER_LINEAR)
    wm = cv2.warpPerspective(np.full(img.shape, 255, np.uint8), Hm, (W, H)).astype(np.float32)[..., None] / 255
    return (out * (1 - wm) + wimg[..., None] * wm).astype(np.uint8)


def annotate(rgb, found):
    im = Image.fromarray(rgb.copy())
    d = ImageDraw.Draw(im)
    font = _font(max(14, rgb.shape[1] // 90))
    colors = {'czytelny': (0, 170, 0), 'naprawiony': (255, 140, 0), 'częściowy': (220, 0, 0)}
    for n, f in enumerate(found, 1):
        if f.polygon is None:
            continue
        pts = [tuple(map(float, p)) for p in f.polygon]
        col = colors.get(f.status, (0, 0, 255))
        d.line(pts + [pts[0]], fill=col, width=max(2, rgb.shape[1] // 600))
        x = min(p[0] for p in pts); y = max(p[1] for p in pts) + 2
        label = f'{n}. {f.text}'
        tb = d.textbbox((x, y), label, font=font)
        d.rectangle(tb, fill=(255, 255, 255))
        d.text((x, y), label, fill=col, font=font)
    return np.asarray(im)


def verify(fmt, symbols, text):
    """Sprawdza wygenerowany kod zwykłym czytnikiem."""
    img = generate(fmt, symbols, narrow=3, height=120, quiet=40)
    r = zxingcpp.read_barcodes(img)
    return any(b.text == text for b in r)
