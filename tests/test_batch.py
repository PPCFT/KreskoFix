# -*- coding: utf-8 -*-
"""Przetwarzanie wielu zdjęć: równolegle w osobnych procesach, tryb Auto, awaryjnie po kolei."""
import concurrent.futures as cf
import csv
import os
from concurrent.futures.process import BrokenProcessPool

import numpy as np
import pytest
from PIL import Image

import kreskofix as app
from helpers import c39_symbols, damaged_photo, zxing_image


@pytest.fixture
def photos(tmp_path):
    Image.fromarray(np.pad(zxing_image('QR-1', 'QRCode', 6), 60, constant_values=255)).save(tmp_path / 'qr.png')
    Image.fromarray(damaged_photo('Code 39', c39_symbols('7GEXN6US'), seed=0)).save(tmp_path / 'damaged.png')
    Image.fromarray(np.pad(zxing_image('C128-OK', 'Code128', 3), 40, constant_values=255)).save(tmp_path / 'c128.png')
    Image.fromarray(np.full((200, 300), 230, np.uint8)).save(tmp_path / 'empty.png')
    return tmp_path


def _key(rows):
    return sorted((r['plik'], r['tresc'], r['status']) for r in rows)


def test_parallel_gives_same_results_as_sequential(photos):
    seq = app.run_batch([str(photos)], str(photos / 'w1'), dict(tryb='odzyskiwanie'), log=lambda s: None, workers=1)
    par = app.run_batch([str(photos)], str(photos / 'w2'), dict(tryb='odzyskiwanie'), log=lambda s: None, workers=2)
    assert _key(seq) == _key(par)
    assert ('damaged.png', '7GEXN6US', 'naprawiony') in _key(par)


def test_auto_mode_quick_first_then_recovery(photos):
    events, started = [], []
    rows = app.run_batch([str(photos)], str(photos / 'w'), dict(tryb='auto'), log=lambda s: None, workers=2,
                         on_rows=lambda f, r, fin: events.append((os.path.basename(f), fin, _key(r))),
                         on_file=lambda f, ph: started.append(ph))
    assert started.count('szybki') == 4 and started.count('odzyskiwanie') == 4
    quick = [e for e in events if not e[1]]
    final = [e for e in events if e[1]]
    assert len(quick) == 4 and len(final) == 4
    # wszystkie wyniki szybkie przychodzą przed naprawą
    assert events.index(final[0]) >= 4
    assert not any(t[2] == 'naprawiony' for e in quick for t in e[2])
    assert ('damaged.png', '7GEXN6US', 'naprawiony') in _key(rows)
    with open(photos / 'w' / 'raport.csv', encoding='utf-8-sig') as fh:
        rep = list(csv.DictReader(fh, delimiter=';'))
    assert {r['Tryb'] for r in rep} == {'odzyskiwanie'}


class _BrokenPool:
    """Pula procesów, która nie może uruchomić procesów (np. blokada antywirusa)."""

    def __init__(self, *a, **k):
        pass

    def submit(self, *a, **k):
        fu = cf.Future()
        fu.set_exception(BrokenProcessPool('test'))
        return fu

    def shutdown(self, *a, **k):
        pass


def test_falls_back_to_sequential_when_processes_fail(photos, monkeypatch):
    monkeypatch.setattr(cf, 'ProcessPoolExecutor', _BrokenPool)
    logs = []
    rows = app.run_batch([str(photos)], str(photos / 'w'), dict(tryb='szybki'), log=logs.append, workers=3)
    assert any('po kolei' in s for s in logs)
    assert ('qr.png', 'QR-1', 'czytelny') in _key(rows)
    assert len({r['plik'] for r in rows}) == 4


def test_default_workers():
    assert app.default_workers(1) == 1
    assert 1 <= app.default_workers(50) <= 6
    assert app.default_workers(2) <= 2


def test_cli_auto_and_processes(photos):
    out = photos / 'cli'
    assert app.cli([str(photos), '--wyniki', str(out), '--tryb', 'auto', '--procesy', '2']) == 0
    with open(out / 'raport.csv', encoding='utf-8-sig') as fh:
        rep = list(csv.DictReader(fh, delimiter=';'))
    assert any(r['Treść'] == '7GEXN6US' and r['Status'] == 'naprawiony' for r in rep)
    assert app.cli([str(photos), '--procesy', '0']) == 2
    assert app.cli([str(photos), '--tryb', 'turbo']) == 2
