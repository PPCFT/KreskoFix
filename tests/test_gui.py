# -*- coding: utf-8 -*-
"""Okno programu: lista zdjęć ze znacznikami statusów, motywy, odzyskiwanie kilku zaznaczonych zdjęć.
Testy są pomijane, gdy nie ma ekranu (np. Linux bez X)."""
import csv
import sys
import time

import numpy as np
import pytest
from PIL import Image

import kreskofix as app
from helpers import c39_symbols, damaged_photo, zxing_image

tk = pytest.importorskip('tkinter')
from tkinter import ttk  # noqa: E402


@pytest.fixture
def photos(tmp_path):
    Image.fromarray(np.pad(zxing_image('QR-1', 'QRCode', 6), 60, constant_values=255)).save(tmp_path / 'qr.png')
    Image.fromarray(damaged_photo('Code 39', c39_symbols('7GEXN6US'), seed=0)).save(tmp_path / 'damaged.png')
    Image.fromarray(np.full((200, 300), 230, np.uint8)).save(tmp_path / 'empty.png')
    return tmp_path


def _walk(w):
    yield w
    for c in w.winfo_children():
        yield from _walk(c)


def _pump(root, cond, timeout=120, info=lambda: ''):
    t = time.time()
    while not cond():
        root.update()
        time.sleep(0.02)
        assert time.time() - t < timeout, f'przekroczono czas oczekiwania {info()}'


class Win:
    def __init__(self, root):
        self.root = root
        self.tree = next(w for w in _walk(root) if isinstance(w, ttk.Treeview))

    def button(self, text):
        return next(w for w in _walk(self.root) if isinstance(w, ttk.Button) and text in str(w.cget('text')))

    def radio(self, text):
        return next(w for w in _walk(self.root) if isinstance(w, ttk.Radiobutton) and w.cget('text') == text)

    def menu(self, name):
        mb = self.root.nametowidget(self.root['menu'])
        for i in range(mb.index('end') + 1):
            if mb.type(i) == 'cascade' and mb.entrycget(i, 'label') == name:
                return self.root.nametowidget(mb.entrycget(i, 'menu'))
        raise KeyError(name)

    def invoke(self, menu, label):
        m = self.menu(menu)
        for i in range(m.index('end') + 1):
            if m.type(i) not in ('separator', 'tearoff') and m.entrycget(i, 'label').startswith(label):
                return m.invoke(i)
        raise KeyError(label)

    def rows(self):
        return [self.tree.item(i, 'values') for i in self.tree.get_children()]

    def idle(self):
        return str(self.button('Start').cget('state')) == 'normal'


def run_gui(monkeypatch, args, script):
    try:
        tk.Tk().destroy()
    except tk.TclError:
        pytest.skip('brak ekranu')
    err = []

    def mainloop(root, *_a):
        try:
            script(Win(root))
        except BaseException as e:      # błąd testu przekazany dalej po zamknięciu okna
            err.append(e)
        finally:
            root.destroy()
    monkeypatch.setattr(tk.Tk, 'mainloop', mainloop)
    monkeypatch.setattr(sys, 'argv', ['kreskofix'] + [str(a) for a in args])
    app.gui()
    if err:
        raise err[0]


def test_window_lists_photos_with_markers_and_switches_theme(monkeypatch, photos):
    def script(w):
        _pump(w.root, lambda: len(w.tree.get_children()) == 3)
        assert str(w.tree.cget('selectmode')) == 'extended'
        for it in w.tree.get_children():
            assert w.tree.item(it, 'values')[4] == 'oczekuje'
            assert w.tree.item(it, 'image')               # znacznik statusu
        w.invoke('Widok', 'Motyw ciemny')
        w.root.update()
        if _has_sv_ttk():
            assert ttk.Style(w.root).theme_use() == 'sun-valley-dark'
        w.invoke('Widok', 'Motyw jasny')
        w.root.update()
        if _has_sv_ttk():
            assert ttk.Style(w.root).theme_use() == 'sun-valley-light'
    run_gui(monkeypatch, [photos], script)


def _has_sv_ttk():
    try:
        import sv_ttk  # noqa: F401
        return True
    except ImportError:
        return False


def test_recover_several_selected_photos(monkeypatch, photos):
    def script(w):
        _pump(w.root, lambda: len(w.tree.get_children()) == 3)
        w.radio('Szybki').invoke()
        w.button('Start').invoke()
        _pump(w.root, lambda: w.idle() and all(r[4] not in ('oczekuje',) and not r[4].startswith('przetw')
                                               for r in w.rows()), info=lambda: (w.rows(), w.idle()))
        assert not any(r[3] == '7GEXN6US' for r in w.rows())          # szybki nie naprawia
        # zaznacz dwa zdjęcia: uszkodzone i puste
        sel = [it for it in w.tree.get_children() if w.tree.item(it, 'values')[0] in ('damaged.png', 'empty.png')]
        assert len(sel) == 2
        w.tree.selection_set(sel)
        w.tree.focus(sel[0])
        w.invoke('Praca', 'Odzyskaj zaznaczone')
        w.root.update()
        assert not w.idle()
        _pump(w.root, lambda: w.idle() and any(r[3] == '7GEXN6US' for r in w.rows()),
              info=lambda: (w.rows(), w.idle()))
        rows = w.rows()
        assert ('damaged.png', '1', 'Code 39', '7GEXN6US', 'naprawiony') == tuple(
            next(r for r in rows if r[3] == '7GEXN6US')[:5])
        assert any(r[0] == 'qr.png' and r[3] == 'QR-1' for r in rows)    # wynik szybki zostaje
        with open(photos / app.OUT_DEFAULT / 'raport.csv', encoding='utf-8-sig') as f:
            rep = list(csv.reader(f, delimiter=';'))
        flat = [c for r in rep for c in r]
        assert '7GEXN6US' in flat and 'QR-1' in flat                   # raport ze wszystkich zdjęć
    run_gui(monkeypatch, [photos], script)


def test_run_batch_with_given_items_without_report(photos):
    items = [(str(photos / 'damaged.png'), str(photos))]
    rows = app.run_batch([], str(photos / 'w'), dict(tryb='odzyskiwanie'), log=lambda s: None, workers=1,
                         items=items, report=False)
    assert [(r['plik'], r['tresc'], r['status']) for r in rows] == [('damaged.png', '7GEXN6US', 'naprawiony')]
    assert not (photos / 'w' / 'raport.csv').exists()
