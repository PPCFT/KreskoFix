# -*- coding: utf-8 -*-
"""Sumy kontrolne: VIN (49 CFR 565.15 / ISO 3779), Code 128 (mod 103), tekst Code 128."""
import pytest

import barcode_repair as br
from barcode_repair import Slot


@pytest.mark.parametrize('vin', [
    '1M8GDM9AXKP042788',      # cyfra kontrolna „X” (reszta 10)
    '11111111111111111',      # klasyczny przykład testowy
    '1HGBH41JXMN109186',      # powszechnie używany przykład VIN
])
def test_vin_valid(vin):
    assert br.vin_ok(vin)


@pytest.mark.parametrize('vin', [
    '1M8GDM9A1KP042788',      # zła cyfra kontrolna
    '1HGBH41JXMN109187',      # zmieniony ostatni znak
    'IOQ11111111111111',      # litery niedozwolone w VIN
    '1HGBH41JXMN10918',       # 16 znaków
])
def test_vin_invalid(vin):
    assert not br.vin_ok(vin)


def _slots(text, unsure=(), alts=None):
    alts = alts or {}
    return [Slot(c, 0.9, alts.get(i, [(c, 0.9)]), 0, 0, i not in unsure) for i, c in enumerate(text)]


def test_vin_fix_resolves_uncertain_character():
    # znak o indeksie 16 odczytany jako '0' (niepewny); alternatywa '8' daje poprawny VIN
    bad = 'I1HGBH41JXMN109106'
    slots = _slots(bad, unsure={16}, alts={16: [('0', 0.6), ('8', 0.58), ('Z', 0.4)]})
    text, note, ok, _ = br._vin_fix(bad, slots)
    assert ok and text == 'I1HGBH41JXMN109186'
    assert 'dopasowany' in note


def test_vin_fix_reports_mismatch_when_no_alternative():
    bad = 'I1HGBH41JXMN109187'
    text, note, ok, _ = br._vin_fix(bad, _slots(bad))
    assert not ok and 'NIEZGODNA' in note


def test_vin_fix_ignores_short_text():
    assert br._vin_fix('ABC', _slots('ABC'))[2] is False


def test_code128_checksum():
    vals = [104, 33, 34, 35]            # START B, A, B, C
    chk = (104 + 33 * 1 + 34 * 2 + 35 * 3) % 103
    assert br._c128_check(vals + [chk])
    assert not br._c128_check(vals + [(chk + 1) % 103])


@pytest.mark.parametrize('vals,text', [
    ([104, 33, 34, 35], 'ABC'),                     # zestaw B
    ([105, 12, 34, 56], '123456'),                  # zestaw C
    ([104, 33, 99, 12, 100, 34], 'A12B'),           # B -> C -> B
    ([103, 33, 65], 'A\x01'),                       # zestaw A: znak sterujący
    ([104, 65, 98, 65, 65], 'a\x01a'),              # SHIFT w zestawie B
    ([105, 102, 12, 34], '1234'),                   # FNC1 na początku (GS1) pomijany
])
def test_code128_text(vals, text):
    assert br._c128_text(vals) == text


def test_code128_text_rejects_bad_start():
    assert br._c128_text([1, 2, 3]) is None
