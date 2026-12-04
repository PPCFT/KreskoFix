# -*- coding: utf-8 -*-
"""Data Matrix ECC 200 (ISO/IEC 16022): tablice rozmiarów, Reed-Solomon GF(256)
z korekcją błędów i wymazań, rozmieszczenie bitów (algorytm „utah”),
kodowanie i dekodowanie treści.

Moduł jest czysto obliczeniowy (bez obrazu) – rozpoznawanie zdjęć jest w dm_repair.py.
Macierze symboli: True = moduł ciemny.
"""
from dataclasses import dataclass

import numpy as np

# ------------------------------------------------------------ rozmiary -----


@dataclass(frozen=True)
class Size:
    rows: int          # wymiary całego symbolu (z wzorcami)
    cols: int
    reg_rows: int      # wymiary jednego obszaru danych (bez wzorców)
    reg_cols: int
    data: int          # liczba bajtów danych
    ecc: int           # liczba bajtów korekcji
    blocks: int        # liczba przeplatanych bloków RS

    @property
    def regions_v(self):
        return self.rows // (self.reg_rows + 2)

    @property
    def regions_h(self):
        return self.cols // (self.reg_cols + 2)

    @property
    def map_rows(self):
        return self.regions_v * self.reg_rows

    @property
    def map_cols(self):
        return self.regions_h * self.reg_cols

    @property
    def total(self):
        return self.data + self.ecc

    @property
    def name(self):
        return f'{self.rows}×{self.cols}'


SIZES = [Size(*s) for s in [
    # kwadratowe
    (10, 10, 8, 8, 3, 5, 1), (12, 12, 10, 10, 5, 7, 1), (14, 14, 12, 12, 8, 10, 1),
    (16, 16, 14, 14, 12, 12, 1), (18, 18, 16, 16, 18, 14, 1), (20, 20, 18, 18, 22, 18, 1),
    (22, 22, 20, 20, 30, 20, 1), (24, 24, 22, 22, 36, 24, 1), (26, 26, 24, 24, 44, 28, 1),
    (32, 32, 14, 14, 62, 36, 1), (36, 36, 16, 16, 86, 42, 1), (40, 40, 18, 18, 114, 48, 1),
    (44, 44, 20, 20, 144, 56, 1), (48, 48, 22, 22, 174, 68, 1), (52, 52, 24, 24, 204, 84, 2),
    (64, 64, 14, 14, 280, 112, 2), (72, 72, 16, 16, 368, 144, 4), (80, 80, 18, 18, 456, 192, 4),
    (88, 88, 20, 20, 576, 224, 4), (96, 96, 22, 22, 696, 272, 4), (104, 104, 24, 24, 816, 336, 6),
    (120, 120, 18, 18, 1050, 408, 6), (132, 132, 20, 20, 1304, 496, 8),
    (144, 144, 22, 22, 1558, 620, 10),
    # prostokątne
    (8, 18, 6, 16, 5, 7, 1), (8, 32, 6, 14, 10, 11, 1), (12, 26, 10, 24, 16, 14, 1),
    (12, 36, 10, 16, 22, 18, 1), (16, 36, 14, 16, 32, 24, 1), (16, 48, 14, 22, 49, 28, 1),
]]
SIZE_BY_DIM = {(s.rows, s.cols): s for s in SIZES}

# ------------------------------------------------------------- GF(256) -----

PRIM = 0x12D
EXP = [0] * 512
LOG = [0] * 256
_x = 1
for _i in range(255):
    EXP[_i] = _x
    LOG[_x] = _i
    _x <<= 1
    if _x & 0x100:
        _x ^= PRIM
for _i in range(255, 512):
    EXP[_i] = EXP[_i - 255]


def gmul(a, b):
    if a == 0 or b == 0:
        return 0
    return EXP[LOG[a] + LOG[b]]


def gdiv(a, b):
    if b == 0:
        raise ZeroDivisionError
    if a == 0:
        return 0
    return EXP[(LOG[a] - LOG[b]) % 255]


def ginv(a):
    return EXP[255 - LOG[a]]


def gpow(a, n):
    if a == 0:
        return 0
    return EXP[(LOG[a] * n) % 255]


# wielomiany: listy współczynników od NAJNIŻSZEJ potęgi (p[0] = x^0)
def pmul(p, q):
    r = [0] * (len(p) + len(q) - 1)
    for i, a in enumerate(p):
        if a:
            for j, b in enumerate(q):
                if b:
                    r[i + j] ^= gmul(a, b)
    return r


def peval(p, x):
    y = 0
    for c in reversed(p):
        y = gmul(y, x) ^ c
    return y


_GEN = {}


def generator(n):
    """g(x) = (x - α¹)(x - α²)…(x - αⁿ), współczynniki od najwyższej potęgi."""
    if n not in _GEN:
        g = [1]
        for i in range(1, n + 1):
            g = pmul(g, [EXP[i], 1])       # (α^i + x) – w GF(2^m) minus = plus
        _GEN[n] = g[::-1]
    return _GEN[n]


def rs_encode(data, n_ecc):
    g = generator(n_ecc)
    rem = [0] * n_ecc
    for d in data:
        f = d ^ rem[0]
        rem = rem[1:] + [0]
        if f:
            for j in range(n_ecc):
                rem[j] ^= gmul(g[j + 1], f)
    return rem


def rs_decode(msg, n_ecc, erasures=()):
    """Dekoduje słowo kodowe RS (msg: dane+korekcja, pierwszy bajt = najwyższa potęga).
    erasures: indeksy bajtów o znanym położeniu uszkodzenia.
    Zwraca (poprawione, liczba_błędów, liczba_wymazań) albo None.
    Warunek poprawności: 2·błędy + wymazania ≤ n_ecc."""
    n = len(msg)
    msg = list(msg)
    erasures = sorted(set(erasures))
    if len(erasures) > n_ecc:
        return None
    synd = [peval(msg[::-1], EXP[j]) for j in range(1, n_ecc + 1)]
    if not any(synd):
        return msg, 0, 0
    # lokator wymazań Γ(x) = Π (1 + X_i x), X_i = α^(n-1-i)
    gamma = [1]
    for i in erasures:
        gamma = pmul(gamma, [1, EXP[n - 1 - i]])
    # syndromy Forneya: T(x) = S(x)·Γ(x) mod x^n_ecc
    S = synd[:]                        # S[0] = S_1
    T = pmul(S, gamma)[:n_ecc]
    s = len(erasures)
    # Berlekamp–Massey na T[s:]
    Tm = T[s:]
    L, C, B, m, b = 0, [1], [1], 1, 1
    for k in range(len(Tm)):
        d = Tm[k]
        for i in range(1, L + 1):
            if i < len(C):
                d ^= gmul(C[i], Tm[k - i])
        if d == 0:
            m += 1
            continue
        coef = gdiv(d, b)
        Cn = C + [0] * max(0, len(B) + m - len(C))
        for i, bb in enumerate(B):
            Cn[i + m] ^= gmul(coef, bb)
        if 2 * L <= k:
            B, L, b, m = C, k + 1 - L, d, 1
        else:
            m += 1
        C = Cn
    while len(C) > 1 and C[-1] == 0:
        C.pop()
    if 2 * L + s > n_ecc:
        return None
    lam = pmul(C, gamma)                # pełny lokator (błędy + wymazania)
    while len(lam) > 1 and lam[-1] == 0:
        lam.pop()
    deg = len(lam) - 1
    # przeszukiwanie Chiena
    pos = []
    for i in range(n):
        Xinv = EXP[(255 - (n - 1 - i)) % 255]
        if peval(lam, Xinv) == 0:
            pos.append(i)
    if len(pos) != deg:
        return None
    # Forney: Ω(x) = S(x)·Λ(x) mod x^n_ecc
    omega = pmul(S, lam)[:n_ecc]
    dlam = [lam[i] if i % 2 == 1 else 0 for i in range(1, len(lam))]   # pochodna formalna
    for i in pos:
        X = EXP[n - 1 - i]
        Xinv = ginv(X)
        den = peval(dlam, Xinv)
        if den == 0:
            return None
        # pierwiastki generatora od α¹:  e = Ω(X⁻¹) / Λ'(X⁻¹)
        msg[i] ^= gdiv(peval(omega, Xinv), den)
    if any(peval(msg[::-1], EXP[j]) for j in range(1, n_ecc + 1)):
        return None
    n_era = len(set(erasures) & set(pos))
    return msg, len(pos) - n_era, s


# ------------------------------------------------------ przeplot bloków -----

def block_slices(size: Size):
    """Indeksy bajtów (w kolejności rozmieszczenia) należących do kolejnych bloków RS:
    lista (indeksy_danych, indeksy_korekcji)."""
    B = size.blocks
    out = []
    for b in range(B):
        d = list(range(b, size.data, B))
        e = [size.data + i for i in range(b, size.ecc, B)]
        out.append((d, e))
    return out


def add_ecc(data, size: Size):
    data = list(data)
    assert len(data) == size.data
    cw = data + [0] * size.ecc
    for d_idx, e_idx in block_slices(size):
        ecc = rs_encode([data[i] for i in d_idx], len(e_idx))
        for i, v in zip(e_idx, ecc):
            cw[i] = v
    return cw


# ------------------------------------------------- rozmieszczenie bitów -----

_PLACE = {}


def placement(size: Size):
    """Dla macierzy mapowania (bez wzorców) zwraca tablicę [map_rows, map_cols]
    z numerem bajtu*8 + bit (bit 0 = najstarszy), albo -1 / -2 dla modułów
    stałych w prawym dolnym rogu (-2 = ciemny, -1 = jasny)."""
    key = (size.rows, size.cols)
    if key in _PLACE:
        return _PLACE[key]
    nr, nc = size.map_rows, size.map_cols
    M = np.full((nr, nc), -3, np.int32)

    def module(r, c, pos, bit):
        if r < 0:
            r += nr
            c += 4 - ((nr + 4) % 8)
        if c < 0:
            c += nc
            r += 4 - ((nc + 4) % 8)
        M[r, c] = pos * 8 + (bit - 1)

    def utah(r, c, pos):
        module(r - 2, c - 2, pos, 1); module(r - 2, c - 1, pos, 2)
        module(r - 1, c - 2, pos, 3); module(r - 1, c - 1, pos, 4)
        module(r - 1, c, pos, 5); module(r, c - 2, pos, 6)
        module(r, c - 1, pos, 7); module(r, c, pos, 8)

    def corner1(pos):
        module(nr - 1, 0, pos, 1); module(nr - 1, 1, pos, 2); module(nr - 1, 2, pos, 3)
        module(0, nc - 2, pos, 4); module(0, nc - 1, pos, 5); module(1, nc - 1, pos, 6)
        module(2, nc - 1, pos, 7); module(3, nc - 1, pos, 8)

    def corner2(pos):
        module(nr - 3, 0, pos, 1); module(nr - 2, 0, pos, 2); module(nr - 1, 0, pos, 3)
        module(0, nc - 4, pos, 4); module(0, nc - 3, pos, 5); module(0, nc - 2, pos, 6)
        module(0, nc - 1, pos, 7); module(1, nc - 1, pos, 8)

    def corner3(pos):
        module(nr - 3, 0, pos, 1); module(nr - 2, 0, pos, 2); module(nr - 1, 0, pos, 3)
        module(0, nc - 2, pos, 4); module(0, nc - 1, pos, 5); module(1, nc - 1, pos, 6)
        module(2, nc - 1, pos, 7); module(3, nc - 1, pos, 8)

    def corner4(pos):
        module(nr - 1, 0, pos, 1); module(nr - 1, nc - 1, pos, 2); module(0, nc - 3, pos, 3)
        module(0, nc - 2, pos, 4); module(0, nc - 1, pos, 5); module(1, nc - 3, pos, 6)
        module(1, nc - 2, pos, 7); module(1, nc - 1, pos, 8)

    pos, r, c = 0, 4, 0
    while True:
        if r == nr and c == 0:
            corner1(pos); pos += 1
        if r == nr - 2 and c == 0 and nc % 4 != 0:
            corner2(pos); pos += 1
        if r == nr - 2 and c == 0 and nc % 8 == 4:
            corner3(pos); pos += 1
        if r == nr + 4 and c == 2 and nc % 8 == 0:
            corner4(pos); pos += 1
        while True:
            if r < nr and c >= 0 and M[r, c] == -3:
                utah(r, c, pos); pos += 1
            r -= 2; c += 2
            if not (r >= 0 and c < nc):
                break
        r += 1; c += 3
        while True:
            if r >= 0 and c < nc and M[r, c] == -3:
                utah(r, c, pos); pos += 1
            r += 2; c -= 2
            if not (r < nr and c >= 0):
                break
        r += 3; c += 1
        if not (r < nr or c < nc):
            break
    if M[nr - 1, nc - 1] == -3:
        M[nr - 1, nc - 1] = -2; M[nr - 2, nc - 2] = -2
        M[nr - 1, nc - 2] = -1; M[nr - 2, nc - 1] = -1
    assert pos == size.total, (size.name, pos)
    _PLACE[key] = M
    return M


def mapping_to_symbol(size: Size):
    """Tablica (map_rows×map_cols) → współrzędne w pełnym symbolu: (wiersz, kolumna)."""
    rr = np.arange(size.map_rows)
    cc = np.arange(size.map_cols)
    rs = rr // size.reg_rows * (size.reg_rows + 2) + rr % size.reg_rows + 1
    cs = cc // size.reg_cols * (size.reg_cols + 2) + cc % size.reg_cols + 1
    return rs, cs


def fixed_pattern(size: Size):
    """Wzorce stałe całego symbolu: tablica int8 (1 ciemny, 0 jasny, -1 dane)."""
    F = np.full((size.rows, size.cols), -1, np.int8)
    hR, hC = size.reg_rows + 2, size.reg_cols + 2
    for rv in range(size.regions_v):
        for rh in range(size.regions_h):
            r0, c0 = rv * hR, rh * hC
            F[r0, c0:c0 + hC] = (np.arange(hC) % 2 == 0)           # górny: wzorzec liczący
            F[r0:r0 + hR, c0 + hC - 1] = (np.arange(hR) % 2 == 1)  # prawy: wzorzec liczący
            F[r0:r0 + hR, c0] = 1                                   # lewy: ciągły
            F[r0 + hR - 1, c0:c0 + hC] = 1                          # dolny: ciągły
    return F


def codewords_to_matrix(cw, size: Size):
    P = placement(size)
    bits = np.zeros(P.shape, bool)
    for idx, v in np.ndenumerate(P):
        if v >= 0:
            bits[idx] = (cw[v >> 3] >> (7 - (v & 7))) & 1
        else:
            bits[idx] = (v == -2)
    F = fixed_pattern(size)
    out = F == 1
    rs, cs = mapping_to_symbol(size)
    out[np.ix_(rs, cs)] = bits
    return out


def matrix_to_codewords(mat, size: Size, conf=None):
    """Odczyt bajtów z macierzy symbolu. conf (opcjonalnie): pewność modułów 0..1.
    Zwraca (bajty, pewność_bajtów = minimum pewności 8 bitów)."""
    rs, cs = mapping_to_symbol(size)
    bits = np.asarray(mat)[np.ix_(rs, cs)]
    cf = np.asarray(conf)[np.ix_(rs, cs)] if conf is not None else np.ones(bits.shape)
    P = placement(size)
    cw = [0] * size.total
    rel = [1.0] * size.total
    for idx, v in np.ndenumerate(P):
        if v >= 0:
            k, b = v >> 3, v & 7
            if bits[idx]:
                cw[k] |= 1 << (7 - b)
            rel[k] = min(rel[k], float(cf[idx]))
    return cw, rel


# ----------------------------------------------------- treść (kodowanie) -----

def pad_value(pos1):
    """Bajt dopełnienia na pozycji pos1 (numeracja od 1), dla pozycji po pierwszym 129."""
    r = ((149 * pos1) % 253) + 1
    v = 129 + r
    return v - 254 if v > 254 else v


def encode_ascii(text):
    """Kodowanie ASCII (pary cyfr, rozszerzone znaki przez Upper Shift).
    Znak '\\x1d' na początku = FNC1 (GS1)."""
    out, i = [], 0
    data = text.encode('latin-1')
    while i < len(data):
        c = data[i]
        if i + 1 < len(data) and 48 <= c <= 57 and 48 <= data[i + 1] <= 57:
            out.append(130 + (c - 48) * 10 + data[i + 1] - 48)
            i += 2
            continue
        if c == 29 and i == 0:
            out.append(232)
        elif c > 127:
            out += [235, c - 127]
        else:
            out.append(c + 1)
        i += 1
    return out


def pad_codewords(cws, n):
    cws = list(cws)
    if len(cws) > n:
        raise ValueError('za dużo danych')
    if len(cws) < n:
        cws.append(129)
        while len(cws) < n:
            cws.append(pad_value(len(cws) + 1))
    return cws


def choose_size(n_data, rect=False):
    cands = [s for s in SIZES if s.data >= n_data and (s.rows != s.cols) == rect]
    if not cands:
        cands = [s for s in SIZES if s.data >= n_data]
    return min(cands, key=lambda s: (s.data, s.rows * s.cols))


def encode(text, size: Size = None, rect=False):
    """Tekst → (macierz symbolu, rozmiar, bajty z korekcją)."""
    cws = encode_ascii(text)
    size = size or choose_size(len(cws), rect)
    full = add_ecc(pad_codewords(cws, size.data), size)
    return codewords_to_matrix(full, size), size, full


# --------------------------------------------------- treść (dekodowanie) -----

C40_BASIC = ' 0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ'
TEXT_BASIC = ' 0123456789abcdefghijklmnopqrstuvwxyz'
SHIFT2 = '!"#$%&\'()*+,-./:;<=>?@[\\]^_'
X12_SET = '\r*> 0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ'


class DecodeError(Exception):
    pass


def decode_data(cws):
    """Bajty danych → (tekst, informacje). Rzuca DecodeError dla nieprawidłowych danych.
    info: {'pad_start': indeks pierwszego 129 lub None, 'pad_ok': czy dopełnienie zgodne,
           'gs1': bool, 'modes': set}"""
    out = []
    info = {'pad_start': None, 'pad_ok': True, 'gs1': False, 'modes': {'ASCII'}}
    i, n, upper = 0, len(cws), False
    mode = 'ASCII'
    while i < n:
        if mode == 'ASCII':
            c = cws[i]
            i += 1
            if c == 0:
                raise DecodeError('bajt 0')
            if c <= 128:
                out.append(chr(c - 1 + (128 if upper else 0)))
                upper = False
            elif c == 129:
                info['pad_start'] = i - 1
                for k in range(i, n):
                    if cws[k] != pad_value(k + 1):
                        info['pad_ok'] = False
                break
            elif c <= 229:
                out.append(f'{c - 130:02d}')
            elif c == 230:
                mode = 'C40'
            elif c == 231:
                mode = 'B256'
            elif c == 232:
                if i == 1:
                    info['gs1'] = True
                out.append('\x1d')
            elif c == 233:
                i += 3                      # Structured Append – pomijane
            elif c == 234:
                pass                        # programowanie czytnika
            elif c == 235:
                upper = True
            elif c == 236:
                out.append('[)>\x1e05\x1d')
                info['trailer'] = '\x1e\x04'
            elif c == 237:
                out.append('[)>\x1e06\x1d')
                info['trailer'] = '\x1e\x04'
            elif c == 238:
                mode = 'X12'
            elif c == 239:
                mode = 'TEXT'
            elif c == 240:
                mode = 'EDIFACT'
            elif c == 241:
                if i >= n:
                    raise DecodeError('ECI')
                c1 = cws[i]
                if c1 <= 127:
                    eci, i = c1 - 1, i + 1
                elif c1 <= 191 and i + 1 < n:
                    eci, i = (c1 - 128) * 254 + cws[i + 1] - 1 + 127, i + 2
                elif i + 2 < n:
                    eci, i = (c1 - 192) * 64516 + (cws[i + 1] - 1) * 254 + cws[i + 2] - 1 + 16383, i + 3
                else:
                    raise DecodeError('ECI')
                info['eci'] = eci
            else:
                raise DecodeError(f'bajt {c}')
            info['modes'].add(mode)
        elif mode in ('C40', 'TEXT'):
            shift = 0
            while mode in ('C40', 'TEXT'):
                if i >= n:
                    break
                if cws[i] == 254:
                    i += 1
                    mode = 'ASCII'
                    break
                if i + 1 >= n:
                    raise DecodeError('C40 niepełna para')
                v = cws[i] * 256 + cws[i + 1] - 1
                i += 2
                for val in (v // 1600, (v // 40) % 40, v % 40):
                    if shift == 0:
                        if val < 3:
                            shift = val + 1
                            continue
                        ch = (C40_BASIC if mode == 'C40' else TEXT_BASIC)[val - 3]
                    elif shift == 1:
                        ch = chr(val)
                        shift = 0
                    elif shift == 2:
                        shift = 0
                        if val < 27:
                            ch = SHIFT2[val]
                        elif val == 27:
                            ch = '\x1d'
                        elif val == 30:
                            upper = True
                            continue
                        else:
                            raise DecodeError('C40 shift2')
                    else:
                        shift = 0
                        if mode == 'C40':
                            ch = chr(96 + val)
                        else:
                            ch = '`' if val == 0 else (chr(64 + val) if val <= 26 else chr(96 + val))
                    if upper:
                        ch = chr(ord(ch) + 128)
                        upper = False
                    out.append(ch)
        elif mode == 'X12':
            while True:
                if i >= n:
                    break
                if cws[i] == 254:
                    i += 1
                    mode = 'ASCII'
                    break
                if i + 1 >= n:
                    # pojedynczy bajt na końcu – w trybie ASCII
                    mode = 'ASCII'
                    break
                v = cws[i] * 256 + cws[i + 1] - 1
                i += 2
                for val in (v // 1600, (v // 40) % 40, v % 40):
                    if val >= 40:
                        raise DecodeError('X12')
                    out.append(X12_SET[val])
        elif mode == 'EDIFACT':
            while mode == 'EDIFACT':
                if i >= n:
                    break
                chunk = cws[i:i + 3]
                i += len(chunk)
                bits = 0
                for b in chunk:
                    bits = (bits << 8) | b
                nb = 8 * len(chunk)
                for k in range(nb // 6):
                    val = (bits >> (nb - 6 * (k + 1))) & 0x3F
                    if val == 31:
                        mode = 'ASCII'
                        # pozostałe bity bieżącej grupy są wypełnieniem – reszta danych od następnego bajtu
                        i -= len(chunk) - ((6 * (k + 1) + 7) // 8)
                        break
                    out.append(chr(val + 64 if val < 32 else val))
        elif mode == 'B256':
            def unr(pos1, v):
                return (v - ((149 * pos1) % 255 + 1)) % 256
            if i >= n:
                raise DecodeError('Base256')
            d1 = unr(i + 1, cws[i]); i += 1
            if d1 == 0:
                length = n - i
            elif d1 < 250:
                length = d1
            else:
                if i >= n:
                    raise DecodeError('Base256')
                length = 250 * (d1 - 249) + unr(i + 1, cws[i]); i += 1
            if i + length > n:
                raise DecodeError('Base256 długość')
            for k in range(length):
                out.append(chr(unr(i + 1, cws[i])))
                i += 1
            mode = 'ASCII'
    text = ''.join(out) + info.get('trailer', '')
    cs = eci_charset(info.get('eci'))
    if cs:
        try:
            text = text.encode('latin-1').decode(cs)
        except (UnicodeEncodeError, UnicodeDecodeError, LookupError):
            pass
    return text, info


def eci_charset(eci):
    """Numer ECI → nazwa kodowania Pythona (None = domyślne ISO-8859-1)."""
    if eci is None or eci in (1, 3):
        return None
    if 4 <= eci <= 18 and eci != 14:
        return f'iso-8859-{eci - 2}'
    return {2: 'cp437', 0: 'cp437', 20: 'shift_jis', 21: 'cp1250', 22: 'cp1251', 23: 'cp1252',
            24: 'cp1256', 25: 'utf-16-be', 26: 'utf-8', 27: 'ascii', 28: 'big5', 29: 'gb18030',
            30: 'euc-kr'}.get(eci)


def printable(text):
    return (text.replace('\x1d', '<GS>').replace('\x1e', '<RS>').replace('\x04', '<EOT>')
            .replace('\r', '<CR>'))
