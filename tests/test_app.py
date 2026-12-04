# -*- coding: utf-8 -*-
"""Warstwa aplikacji: wybór plików/folderów, raport, tryb wiersza poleceń."""
import csv
import os

import numpy as np
import pytest
from PIL import Image

import kreskofix as app
from app_info import AUTHOR, LICENSE, VERSION
from helpers import c39_symbols, damaged_photo, zxing_image


@pytest.fixture
def photos(tmp_path):
    (tmp_path / 'sub').mkdir()
    Image.fromarray(np.pad(zxing_image('QR-1', 'QRCode', 6), 60, constant_values=255)).save(tmp_path / 'qr.png')
    Image.fromarray(damaged_photo('Code 39', c39_symbols('7GEXN6US'), seed=10, mode='band')).save(tmp_path / 'sub' / 'damaged.jpg', quality=95)
    Image.fromarray(np.full((200, 300), 230, np.uint8)).save(tmp_path / 'empty.webp')
    (tmp_path / 'notes.txt').write_text('to nie jest zdjęcie', encoding='utf-8')
    return tmp_path


def test_app_info():
    assert AUTHOR == 'Marcin Brzeziński'
    assert LICENSE == 'MIT'
    assert VERSION.count('.') == 2


def test_collect_folder_non_recursive(photos):
    items = app.collect_inputs([str(photos)])
    names = sorted(os.path.basename(f) for f, _ in items)
    assert names == ['empty.webp', 'qr.png']


def test_collect_folder_recursive_skips_output(photos):
    out = photos / app.OUT_DEFAULT
    out.mkdir()
    Image.new('L', (10, 10)).save(out / 'old_result.png')
    items = app.collect_inputs([str(photos)], recursive=True, out_root=str(out))
    names = sorted(os.path.basename(f) for f, _ in items)
    assert names == ['damaged.jpg', 'empty.webp', 'qr.png']


def test_collect_single_and_multiple_files(photos):
    one = app.collect_inputs([str(photos / 'qr.png')])
    assert len(one) == 1 and one[0][1] == str(photos)
    many = app.collect_inputs([str(photos / 'qr.png'), str(photos / 'sub' / 'damaged.jpg'),
                               str(photos / 'qr.png'), str(photos / 'notes.txt')])
    assert [os.path.basename(f) for f, _ in many] == ['qr.png', 'damaged.jpg']   # bez duplikatów i nie-zdjęć


def test_default_out(photos):
    assert app.default_out([str(photos)]) == os.path.join(str(photos), app.OUT_DEFAULT)
    assert app.default_out([str(photos / 'qr.png')]) == os.path.join(str(photos), app.OUT_DEFAULT)
    assert app.default_out([]) == ''


def test_run_batch_outputs(photos):
    out = photos / 'wyniki'
    rows = app.run_batch([str(photos)], str(out), dict(recursive=True, paste=True, preview=True), log=lambda s: None)
    by = {(r['plik'], r['tresc']): r for r in rows}
    assert ('qr.png', 'QR-1') in by
    dmg = [r for r in rows if r['plik'] == os.path.join('sub', 'damaged.jpg')]
    assert dmg and dmg[0]['format'] == 'Code 39' and len(dmg[0]['tresc']) == 8
    assert any(r['status'] == 'brak kodów' for r in rows)
    # pliki wynikowe
    assert (out / 'raport.csv').exists()
    assert (out / 'qr_podglad.jpg').exists()
    assert (out / 'sub' / 'damaged_podglad.jpg').exists()
    with open(out / 'raport.csv', encoding='utf-8-sig') as fh:
        rep = list(csv.reader(fh, delimiter=';'))
    assert rep[0][:5] == ['Plik', 'Nr', 'Format', 'Treść', 'Status']
    assert len(rep) == len(rows) + 1


def test_run_batch_stop_event(photos):
    import threading
    ev = threading.Event()
    ev.set()
    rows = app.run_batch([str(photos)], str(photos / 'w'), {}, log=lambda s: None, stop=ev)
    assert rows == []


def test_render_preview_marks_selected(photos):
    rows = app.run_batch([str(photos / 'qr.png')], str(photos / 'w2'), {}, log=lambda s: None)
    im = app.render_preview(str(photos / 'qr.png'), rows, selected=rows[0])
    assert im.size[0] > 0
    assert np.asarray(im).reshape(-1, 3).tolist().count([0, 160, 0]) > 0   # zielona ramka „czytelny”


def test_cli(photos, capsys):
    out = photos / 'cli_out'
    rc = app.cli([str(photos / 'qr.png'), '--wyniki', str(out)])
    assert rc == 0
    assert (out / 'raport.csv').exists()
    assert 'QR-1' in capsys.readouterr().out
    assert app.cli([]) == 2


def test_printable_and_safe():
    assert app.printable('A\x1dB') == 'A<1D>B'
    assert app.safe('a/b:c*d') == 'a_b_c_d'
