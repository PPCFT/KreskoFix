# -*- coding: utf-8 -*-
"""
KreskoFix – program przenośny (portable).

Autor: Marcin Brzeziński · Licencja: MIT

Wskazujesz folder albo pojedyncze pliki ze zdjęciami, program:
  * odczytuje czytelne kody wszystkich popularnych formatów (1D, QR, Data Matrix, Aztec, PDF417…),
  * odtwarza uszkodzone kody Code 39 / Code 128 (rysy, brud, przetarcia),
  * zapisuje czyste kody PNG, zdjęcia z wklejonymi kodami, podgląd i raport CSV.

Tryb bez okna:  KreskoFix.exe --cli <folder|plik> [<plik> …] [--wyniki <folder>] [--podfoldery]
"""
from __future__ import annotations

import csv
import os
import queue
import sys
import threading
import time
import traceback

import numpy as np
from PIL import Image, ImageDraw

import barcode_repair as br
import dm_repair
from app_info import APP_NAME, AUTHOR, DESCRIPTION, LICENSE, VERSION, YEAR

EXTS = ('.jpg', '.jpeg', '.png', '.webp', '.bmp', '.tif', '.tiff')
OUT_DEFAULT = '_naprawione_kody'
TIME_LIMIT = 30          # domyślny limit czasu naprawy jednego zdjęcia [s] (0 = bez limitu)
COLORS = {'czytelny': (0, 160, 0), 'naprawiony': (255, 140, 0), 'częściowy': (220, 0, 0)}


# ------------------------------------------------------------- wejście ----

def list_images(folder, recursive, skip_dir=None):
    """Zdjęcia w folderze (opcjonalnie z podfolderami), z pominięciem folderu wyników."""
    out = []
    skip = os.path.normcase(os.path.abspath(skip_dir)) if skip_dir else None
    for root, dirs, files in os.walk(folder):
        dirs[:] = sorted(d for d in dirs
                         if not (skip and os.path.normcase(os.path.abspath(os.path.join(root, d))) == skip)
                         and d != OUT_DEFAULT)
        for f in sorted(files):
            if f.lower().endswith(EXTS):
                out.append(os.path.join(root, f))
        if not recursive:
            break
    return out


def collect_inputs(paths, recursive=False, out_root=None):
    """paths: lista folderów i/lub plików. Zwraca listę (plik, katalog_bazowy)."""
    items, seen = [], set()
    for p in paths:
        p = os.path.abspath(p)
        if os.path.isdir(p):
            pairs = [(f, p) for f in list_images(p, recursive, out_root)]
        elif os.path.isfile(p) and p.lower().endswith(EXTS):
            pairs = [(p, os.path.dirname(p))]
        else:
            pairs = []
        for f, base in pairs:
            key = os.path.normcase(f)
            if key not in seen:
                seen.add(key)
                items.append((f, base))
    return items


def default_out(paths):
    if not paths:
        return ''
    p = os.path.abspath(paths[0])
    base = p if os.path.isdir(p) else os.path.dirname(p)
    return os.path.join(base, OUT_DEFAULT)


# ------------------------------------------------------- przetwarzanie ----

def safe(s):
    return ''.join(c if c.isalnum() or c in '-_' else '_' for c in s)[:40]


def printable(s):
    return ''.join(c if c.isprintable() else f'<{ord(c):02X}>' for c in s)


def parse_known(s):
    """Znane fragmenty treści: tekst rozdzielony średnikami."""
    return tuple(p.strip() for p in (s or '').split(';') if p.strip())


def process_file(path, base, out_root, opts, log=lambda s: None):
    rel_dir = os.path.relpath(os.path.dirname(path), base)
    out_dir = os.path.normpath(os.path.join(out_root, rel_dir))
    os.makedirs(out_dir, exist_ok=True)
    stem = os.path.splitext(os.path.basename(path))[0]
    rel = os.path.relpath(path, base)
    mode = opts.get('tryb', 'odzyskiwanie')
    t0 = time.perf_counter()
    rgb = br.load_image(path)
    limit = opts.get('limit', TIME_LIMIT)
    info = {}
    found = br.process(rgb, log, known=opts.get('known', ()), mode=mode, time_limit=limit or None, info=info)
    if info.get('przerwano'):
        for f in found:
            f.notes.append(f'sprawdzanie przerwane po limicie czasu ({limit:g} s)')
    rows = []
    for n, f in enumerate(found, 1):
        png = ''
        if f.symbols is not None:
            img = br.generate(f.format, f.symbols, narrow=4, height=220, quiet=60, label=printable(f.text))
            png = os.path.join(out_dir, f'{stem}_kod{n}_{safe(f.text)}.png')
            img.save(png)
            if not br.verify(f.format, f.symbols, f.text):
                f.notes.append('UWAGA: wygenerowany kod nie przeszedł weryfikacji')
        elif f.matrix is not None:
            img = dm_repair.render(f.matrix, mod=12, quiet=2, label=printable(f.text)[:60])
            png = os.path.join(out_dir, f'{stem}_kod{n}_{safe(f.text)}.png')
            img.save(png)
            if f.text not in dm_repair.read_back(f.matrix):
                f.notes.append('UWAGA: odtworzony kod nie przeszedł weryfikacji')
        rows.append(dict(plik=rel, nr=n, format=f.format, tresc=printable(f.text), status=f.status,
                         uwagi='; '.join(f.notes), obraz=png, src=path,
                         polygon=None if f.polygon is None else np.asarray(f.polygon).tolist()))
    dt = round(time.perf_counter() - t0, 2)
    if found and opts.get('preview', True):
        Image.fromarray(br.annotate(rgb, found)).save(os.path.join(out_dir, f'{stem}_podglad.jpg'), quality=90)
    if opts.get('paste', True) and any((f.symbols is not None or f.matrix is not None) and f.status != 'czytelny' for f in found):
        fixed = br.paste_codes(rgb, [f for f in found if f.status != 'czytelny'])
        Image.fromarray(fixed).save(os.path.join(out_dir, f'{stem}_naprawione.jpg'), quality=95)
    if not found:
        hint = ' (tryb szybki – spróbuj trybu odzyskiwania)' if mode == 'szybki' else ''
        if info.get('przerwano'):
            hint += f' (przerwano po limicie czasu {limit:g} s)'
        rows.append(dict(plik=rel, nr='', format='', tresc='', status='brak kodów',
                         uwagi='nie znaleziono kodu' + hint, obraz='', src=path, polygon=None))
    for r in rows:
        r['tryb'], r['czas'] = mode, dt
    return rows


def write_report(out_root, rows):
    p = os.path.join(out_root, 'raport.csv')
    with open(p, 'w', newline='', encoding='utf-8-sig') as fh:
        w = csv.writer(fh, delimiter=';')
        w.writerow(['Plik', 'Nr', 'Format', 'Treść', 'Status', 'Uwagi', 'Obraz kodu', 'Tryb', 'Czas [s]'])
        for r in rows:
            czas = r.get('czas', '')
            w.writerow([r['plik'], r['nr'], r['format'], r['tresc'], r['status'], r['uwagi'], r['obraz'],
                        r.get('tryb', ''), str(czas).replace('.', ',') if czas != '' else ''])
    return p


MODES = ('szybki', 'auto', 'odzyskiwanie')
MODE_LABEL = {'szybki': 'szybki', 'auto': 'auto', 'odzyskiwanie': 'odzyskiwanie'}


def default_workers(n_files):
    """Ile zdjęć przetwarzać naraz (osobne procesy). Każdy proces zajmuje ok. 300–500 MB RAM."""
    if n_files < 2:
        return 1
    return max(1, min(n_files, (os.cpu_count() or 2) // 2, 6))


def _worker_init(threads):
    br.set_threads(threads)


def _error_row(f, base, e):
    return dict(plik=os.path.relpath(f, base), nr='', format='', tresc='', status='błąd',
                uwagi=str(e), obraz='', src=f, polygon=None)


def _work(f, base, out_root, opts):
    """Przetworzenie jednego zdjęcia (także w osobnym procesie). Zwraca (plik, wiersze, dziennik)."""
    logs = []
    try:
        rows = process_file(f, base, out_root, opts, logs.append)
    except Exception as e:
        rows = [_error_row(f, base, e)]
        logs += ['  BŁĄD: ' + str(e), traceback.format_exc()]
    return f, rows, logs


def run_batch(paths, out_root, opts, log=print, on_row=None, on_progress=None, on_file=None, stop=None,
              on_rows=None, workers=None):
    """Przetwarza zdjęcia; tryb opts['tryb']: 'szybki', 'odzyskiwanie' albo 'auto'
    (najpierw szybki dla wszystkich zdjęć, potem odzyskiwanie – wiersze zdjęcia są zastępowane).
    Kilka zdjęć naraz w osobnych procesach (workers; None = automatycznie, 1 = po kolei).
    Zdarzenia: on_file(plik, etap) – start zdjęcia; on_rows(plik, wiersze, ostateczne);
    on_row(wiersz) – każdy ostateczny wiersz; on_progress(i, n)."""
    items = collect_inputs(paths, opts.get('recursive', False), out_root)
    mode = opts.get('tryb', 'odzyskiwanie')
    if mode not in MODES:
        raise ValueError(f'nieznany tryb: {mode}')
    phases = ['szybki', 'odzyskiwanie'] if mode == 'auto' else [mode]
    workers = default_workers(len(items)) if workers is None else max(1, int(workers))
    workers = min(workers, max(1, len(items)))
    log(f'Zdjęć do przetworzenia: {len(items)}' + (f' (naraz: {workers})' if workers > 1 else ''))
    os.makedirs(out_root, exist_ok=True)
    rel = {f: os.path.relpath(f, base) for f, base in items}
    final = {}
    t0 = time.time()
    total = len(items) * len(phases)
    done_n = [0]
    ex = None
    if workers > 1:
        from concurrent.futures import ProcessPoolExecutor
        threads = max(2, min(8, (os.cpu_count() or 2) // workers))
        ex = ProcessPoolExecutor(workers, initializer=_worker_init, initargs=(threads,))

    def finished(f, rows, logs, phase, last):
        log(f'[{done_n[0] + 1}/{total}] {rel[f]}' + (f'  ({phase})' if len(phases) > 1 else ''))
        for line in logs:
            log(line)
        for r in rows:
            if r['nr'] != '':
                log(f"  {r['nr']}. {r['format']}: {r['tresc']}  [{r['status']}] {r['uwagi']}")
        final[f] = rows
        if on_rows:
            on_rows(f, rows, last)
        if last and on_row:
            for r in rows:
                on_row(r)
        done_n[0] += 1
        if on_progress:
            on_progress(done_n[0], total)

    try:
        for pi, phase in enumerate(phases):
            last = pi == len(phases) - 1
            popts = dict(opts, tryb=phase)
            todo = list(items)
            if ex is None:
                for f, base in todo:
                    if stop is not None and stop.is_set():
                        break
                    if on_file:
                        on_file(f, phase)
                    finished(*_work(f, base, out_root, popts), phase, last)
            else:
                from concurrent.futures import FIRST_COMPLETED, wait
                from concurrent.futures.process import BrokenProcessPool
                pending = {}
                it = iter(todo)

                def submit_next():
                    if stop is not None and stop.is_set():
                        return
                    for f, base in it:
                        if on_file:
                            on_file(f, phase)
                        pending[ex.submit(_work, f, base, out_root, popts)] = (f, base)
                        return
                for _ in range(workers):
                    submit_next()
                broken = []
                while pending:
                    done, _ = wait(pending, return_when=FIRST_COMPLETED)
                    for fu in done:
                        f, base = pending.pop(fu)
                        try:
                            res = fu.result()
                        except BrokenProcessPool:
                            broken.append((f, base))
                            continue
                        except Exception as e:
                            res = (f, [_error_row(f, base, e)], ['  BŁĄD: ' + str(e)])
                        finished(*res, phase, last)
                        if not broken:
                            submit_next()
                if broken:
                    # procesy nie działają (np. zablokowane przez program antywirusowy) –
                    # reszta zdjęć po kolei w tym procesie
                    log('  Uwaga: przetwarzanie równoległe niedostępne, dalej po kolei.')
                    ex.shutdown(wait=False, cancel_futures=True)
                    ex = None
                    for f, base in broken + list(it):
                        if stop is not None and stop.is_set():
                            break
                        if on_file:
                            on_file(f, phase)
                        finished(*_work(f, base, out_root, popts), phase, last)
            if stop is not None and stop.is_set():
                log('Przerwano.')
                break
    finally:
        if ex is not None:
            ex.shutdown(wait=True, cancel_futures=True)
    all_rows = [r for f, _ in items if f in final for r in final[f]]
    rep = write_report(out_root, all_rows)
    log(f'Gotowe w {time.time() - t0:.0f} s. Raport: {rep}')
    return all_rows


def render_preview(src, rows, selected=None, max_side=1600):
    """Zdjęcie z ramkami kodów; zaznaczony kod pogrubiony. Zwraca obraz PIL."""
    im = Image.fromarray(br.load_image(src))
    scale = min(1.0, max_side / max(im.size))
    if scale < 1:
        im = im.resize((int(im.width * scale), int(im.height * scale)), Image.LANCZOS)
    d = ImageDraw.Draw(im)
    lw = max(2, im.width // 400)
    for r in rows:
        if not r.get('polygon'):
            continue
        pts = [(x * scale, y * scale) for x, y in r['polygon']]
        col = COLORS.get(r['status'], (0, 0, 255))
        w = lw * 3 if r is selected else lw
        d.line(pts + [pts[0]], fill=col, width=w)
        d.text((min(p[0] for p in pts), max(p[1] for p in pts) + 2), str(r['nr']), fill=col,
               font=br._font(max(14, im.width // 60)))
    return im


# ---------------------------------------------------------------------- GUI

def gui():
    import tkinter as tk
    from tkinter import filedialog, messagebox, ttk
    from PIL import ImageTk

    root = tk.Tk()
    root.title(f'{APP_NAME} {VERSION} – {AUTHOR}')
    root.geometry('1300x780')
    root.minsize(900, 560)
    q = queue.Queue()
    stop = threading.Event()
    st = dict(thread=None, row_of={}, items={}, base_of={}, final=set(), spin={}, inputs=[], files=[],
              photo=None, pimg=None, shown=None, mode='auto', nfiles=0, out='')

    v_in = tk.StringVar()
    v_out = tk.StringVar()
    v_rec = tk.BooleanVar(value=False)
    v_paste = tk.BooleanVar(value=True)
    v_prev = tk.BooleanVar(value=True)
    v_known = tk.StringVar()
    v_mode = tk.StringVar(value='auto')
    v_status = tk.StringVar(value='Wybierz folder albo pliki ze zdjęciami.')

    # ---- wybór wejścia
    def set_inputs(paths):
        st['inputs'] = [os.path.normpath(p) for p in paths]
        if len(paths) == 1:
            v_in.set(st['inputs'][0])
        else:
            names = ', '.join(os.path.basename(p) for p in st['inputs'][:4])
            v_in.set(f'{len(paths)} plików: {names}' + (' …' if len(paths) > 4 else ''))
        if not v_out.get() or v_out.get().endswith(OUT_DEFAULT):
            v_out.set(default_out(st['inputs']))
        refresh_pending()

    def pick_folder():
        d = filedialog.askdirectory(title='Folder ze zdjęciami')
        if d:
            set_inputs([d])

    def pick_files():
        fs = filedialog.askopenfilenames(
            title='Wybierz zdjęcia (jedno lub kilka)',
            filetypes=[('Zdjęcia', ' '.join('*' + e for e in EXTS)), ('Wszystkie pliki', '*.*')])
        if fs:
            set_inputs(list(fs))

    def pick_out():
        d = filedialog.askdirectory(title='Folder na wyniki')
        if d:
            v_out.set(os.path.normpath(d))

    def refresh_pending():
        """Lista zdjęć przed startem – można je obejrzeć w podglądzie."""
        if st['thread'] and st['thread'].is_alive():
            return
        items = collect_inputs(st['inputs'], v_rec.get(), v_out.get())
        tree.delete(*tree.get_children())
        st['row_of'], st['items'], st['base_of'], st['final'], st['spin'] = {}, {}, {}, set(), {}
        for f, base in items:
            r = dict(plik=os.path.relpath(f, base), nr='', format='', tresc='', status='oczekuje',
                     uwagi='', obraz='', src=f, polygon=None)
            it = tree.insert('', 'end', values=tuple(r[c] for c in cols), tags=('oczekuje',))
            st['row_of'][it] = r
            st['items'][f] = [it]
            st['base_of'][f] = base
        v_status.set(f'Zdjęć do przetworzenia: {len(items)}. Kliknij „Start”.')
        if items:
            tree.selection_set(tree.get_children()[0])
            tree.focus(tree.get_children()[0])
            show_preview()

    # ---- menu
    mb = tk.Menu(root)
    m_file = tk.Menu(mb, tearoff=0)
    m_file.add_command(label='Wybierz folder…', command=pick_folder, accelerator='Ctrl+O')
    m_file.add_command(label='Wybierz pliki…', command=pick_files, accelerator='Ctrl+Shift+O')
    m_file.add_separator()
    m_file.add_command(label='Otwórz folder wyników', command=lambda: open_out())
    m_file.add_separator()
    m_file.add_command(label='Zakończ', command=root.destroy)
    mb.add_cascade(label='Plik', menu=m_file)
    m_help = tk.Menu(mb, tearoff=0)

    def show_help():
        messagebox.showinfo('Instrukcja', (
            '1. Wybierz folder albo pliki ze zdjęciami (menu Plik lub przyciski).\n'
            '2. Wybierz tryb i kliknij „Start”:\n'
            '   Szybki – tylko czytelne kody, ułamek sekundy na zdjęcie,\n'
            '   Auto – najpierw szybki odczyt wszystkich zdjęć, potem w tle naprawa uszkodzonych,\n'
            '   Odzyskiwanie – od razu pełna naprawa (kilka–kilkanaście sekund na zdjęcie).\n'
            '   Kilka zdjęć jest przetwarzanych naraz (wszystkie rdzenie procesora).\n'
            '3. Kliknij wiersz w tabeli, aby zobaczyć zdjęcie z zaznaczonym kodem.\n'
            '   Dwuklik otwiera odtworzony kod (PNG), prawy klik – więcej opcji.\n\n'
            'Data Matrix: nieczytelne bajty są pomijane i odtwarzane korekcją błędów.\n'
            'Jeśli znasz część treści (np. numer z nadruku obok kodu), wpisz ją w polu\n'
            '„Znane fragmenty” – zwiększa to szansę odtworzenia.\n\n'
            'Statusy:\n'
            '  czytelny – kod odczytany normalnie,\n'
            '  naprawiony – kod uszkodzony, odtworzony w całości i sprawdzony,\n'
            '  częściowy – odtworzony częściowo lub z niepewnymi znakami (sprawdź ręcznie).\n\n'
            'Wyniki (raport.csv, kody PNG, zdjęcia) są zapisywane w folderze wyników.'))

    def show_about():
        messagebox.showinfo('O programie', (
            f'{APP_NAME}\nWersja {VERSION}\n\n{DESCRIPTION}\n\n'
            f'Autor: {AUTHOR}\n© {YEAR} {AUTHOR}\n'
            f'Licencja: {LICENSE} (oprogramowanie open source)\n\n'
            'Wykorzystane biblioteki: zxing-cpp (Apache 2.0), OpenCV (Apache 2.0),\n'
            'NumPy (BSD), Pillow (MIT-CMU), Python (PSF).'))
    m_help.add_command(label='Instrukcja', command=show_help, accelerator='F1')
    m_help.add_separator()
    m_help.add_command(label='O programie', command=show_about)
    mb.add_cascade(label='Pomoc', menu=m_help)
    root.config(menu=mb)
    root.bind('<Control-o>', lambda e: pick_folder())
    root.bind('<Control-O>', lambda e: pick_files())
    root.bind('<F1>', lambda e: show_help())

    # ---- górny panel
    frm = ttk.Frame(root, padding=8)
    frm.pack(fill='both', expand=True)
    ttk.Label(frm, text='Zdjęcia:').grid(row=0, column=0, sticky='w')
    e_in = ttk.Entry(frm, textvariable=v_in, state='readonly')
    e_in.grid(row=0, column=1, sticky='ew', padx=4)
    bx = ttk.Frame(frm)
    bx.grid(row=0, column=2, sticky='e')
    ttk.Button(bx, text='Folder…', command=pick_folder).pack(side='left')
    ttk.Button(bx, text='Pliki…', command=pick_files).pack(side='left', padx=(4, 0))
    ttk.Label(frm, text='Wyniki:').grid(row=1, column=0, sticky='w')
    ttk.Entry(frm, textvariable=v_out).grid(row=1, column=1, sticky='ew', padx=4)
    ttk.Button(frm, text='Wybierz…', command=pick_out).grid(row=1, column=2, sticky='ew')
    opt = ttk.Frame(frm)
    opt.grid(row=2, column=0, columnspan=3, sticky='w', pady=4)
    ttk.Checkbutton(opt, text='Także podfoldery', variable=v_rec, command=refresh_pending).pack(side='left', padx=(0, 12))
    ttk.Checkbutton(opt, text='Wklej naprawione kody w zdjęcie', variable=v_paste).pack(side='left', padx=(0, 12))
    ttk.Checkbutton(opt, text='Zapisz podgląd z ramkami', variable=v_prev).pack(side='left')
    ttk.Label(opt, text='   Znane fragmenty treści (Data Matrix, oddziel ;):').pack(side='left')
    ttk.Entry(opt, textvariable=v_known, width=34).pack(side='left', padx=4)

    bar = ttk.Frame(frm)
    bar.grid(row=3, column=0, columnspan=3, sticky='ew', pady=4)
    ttk.Label(bar, text='Tryb:').pack(side='left')
    for val, txt in (('szybki', 'Szybki'), ('auto', 'Auto (szybki, potem naprawa)'),
                     ('odzyskiwanie', 'Odzyskiwanie')):
        ttk.Radiobutton(bar, text=txt, value=val, variable=v_mode).pack(side='left', padx=(4, 4))
    ttk.Frame(bar, width=12).pack(side='left')
    b_start = ttk.Button(bar, text='▶  Start')
    b_start.pack(side='left')
    b_stop = ttk.Button(bar, text='■  Zatrzymaj', state='disabled', command=stop.set)
    b_stop.pack(side='left', padx=4)

    def open_out():
        d = v_out.get()
        if d and os.path.isdir(d):
            os.startfile(d)
        else:
            messagebox.showinfo(APP_NAME, 'Folder wyników jeszcze nie istnieje.')
    ttk.Button(bar, text='Otwórz folder wyników', command=open_out).pack(side='left', padx=4)
    pb = ttk.Progressbar(bar, mode='determinate')
    pb.pack(side='left', fill='x', expand=True, padx=8)
    ttk.Label(frm, textvariable=v_status).grid(row=4, column=0, columnspan=3, sticky='w')

    # ---- środek: tabela | podgląd
    hpan = ttk.PanedWindow(frm, orient='horizontal')
    hpan.grid(row=5, column=0, columnspan=3, sticky='nsew', pady=(4, 0))
    left = ttk.PanedWindow(hpan, orient='vertical')
    cols = ('plik', 'nr', 'format', 'tresc', 'status', 'uwagi')
    heads = ('Plik', 'Nr', 'Format', 'Treść kodu', 'Status', 'Uwagi')
    widths = (150, 32, 85, 220, 80, 300)
    tf = ttk.Frame(left)
    tree = ttk.Treeview(tf, columns=cols, show='headings', selectmode='browse')
    for c, h, w in zip(cols, heads, widths):
        tree.heading(c, text=h)
        tree.column(c, width=w, anchor='w', stretch=(c in ('tresc', 'uwagi')))
    sb = ttk.Scrollbar(tf, orient='vertical', command=tree.yview)
    tree.configure(yscrollcommand=sb.set)
    tree.pack(side='left', fill='both', expand=True)
    sb.pack(side='right', fill='y')
    for tag, col in (('czytelny', '#0a7d00'), ('naprawiony', '#c46a00'), ('częściowy', '#c00000'),
                     ('błąd', '#c00000'), ('brak kodów', '#777777'), ('oczekuje', '#555555'),
                     ('pominięty', '#999999')):
        tree.tag_configure(tag, foreground=col)
    tree.tag_configure('praca', foreground='#0b57d0', background='#fff4cc')
    tree.tag_configure('czeka', foreground='#0b57d0')
    left.add(tf, weight=3)
    log_box = tk.Text(left, height=7, wrap='none', font=('Consolas', 9))
    left.add(log_box, weight=1)
    hpan.add(left, weight=3)

    right = ttk.Frame(hpan)
    ttk.Label(right, text='Podgląd zdjęcia', font=('Segoe UI', 9, 'bold')).pack(anchor='w')
    canvas = tk.Canvas(right, background='#2b2b2b', highlightthickness=0)
    canvas.pack(fill='both', expand=True)
    code_lbl = ttk.Label(right)
    code_lbl.pack(fill='x', pady=(4, 0))
    v_cap = tk.StringVar()
    ttk.Label(right, textvariable=v_cap, wraplength=480).pack(anchor='w')
    hpan.add(right, weight=2)

    ttk.Label(frm, text=f'{APP_NAME} {VERSION}  ·  autor: {AUTHOR}  ·  licencja {LICENSE}',
              foreground='#777777').grid(row=6, column=0, columnspan=3, sticky='e', pady=(4, 0))
    frm.columnconfigure(1, weight=1)
    frm.rowconfigure(5, weight=1)

    # ---- podgląd
    def sel_row():
        it = tree.focus()
        return st['row_of'].get(it) if it else None

    def all_rows():
        return [st['row_of'][it] for it in tree.get_children() if it in st['row_of']]

    def draw_canvas(_e=None):
        canvas.delete('all')
        im = st['pimg']
        if im is None:
            canvas.create_text(canvas.winfo_width() // 2, canvas.winfo_height() // 2,
                               text='Wybierz zdjęcie z listy', fill='#bbbbbb')
            return
        cw, ch = max(canvas.winfo_width(), 50), max(canvas.winfo_height(), 50)
        s = min(cw / im.width, ch / im.height)
        disp = im.resize((max(1, int(im.width * s)), max(1, int(im.height * s))), Image.LANCZOS)
        st['photo'] = ImageTk.PhotoImage(disp)
        canvas.create_image(cw // 2, ch // 2, image=st['photo'])

    def show_preview(_e=None):
        r = sel_row()
        if not r:
            return
        same = [x for x in all_rows() if x['src'] == r['src']]
        try:
            st['pimg'] = render_preview(r['src'], same, selected=r)
        except Exception as e:
            st['pimg'] = None
            v_cap.set(f'Nie można wczytać zdjęcia: {e}')
            draw_canvas()
            return
        st['shown'] = r['src']
        draw_canvas()
        if r.get('obraz') and os.path.exists(r['obraz']):
            ci = Image.open(r['obraz'])
            ci.thumbnail((480, 110))
            st['code_photo'] = ImageTk.PhotoImage(ci)
            code_lbl.configure(image=st['code_photo'])
        else:
            code_lbl.configure(image='')
        cap = os.path.basename(r['src'])
        if r['tresc']:
            cap += f"  ·  kod {r['nr']}: {r['format']} „{r['tresc']}” [{r['status']}]"
        v_cap.set(cap)

    tree.bind('<<TreeviewSelect>>', show_preview)
    canvas.bind('<Configure>', draw_canvas)
    canvas.bind('<Double-1>', lambda e: sel_row() and os.startfile(sel_row()['src']))

    # ---- menu kontekstowe
    menu = tk.Menu(root, tearoff=0)

    def open_code(_e=None):
        r = sel_row()
        if r and r.get('obraz') and os.path.exists(r['obraz']):
            os.startfile(r['obraz'])

    def copy_text():
        r = sel_row()
        if r:
            root.clipboard_clear()
            root.clipboard_append(r['tresc'])

    def open_photo():
        r = sel_row()
        if r and os.path.exists(r['src']):
            os.startfile(r['src'])
    menu.add_command(label='Kopiuj treść kodu', command=copy_text)
    menu.add_command(label='Otwórz odtworzony kod (PNG)', command=open_code)
    menu.add_command(label='Otwórz oryginalne zdjęcie', command=open_photo)
    menu.add_separator()
    menu.add_command(label='Odzyskaj ten plik (pełna naprawa)', command=lambda: recover_one())
    tree.bind('<Double-1>', open_code)

    def popup(e):
        it = tree.identify_row(e.y)
        if it:
            tree.focus(it)
            tree.selection_set(it)
            menu.tk_popup(e.x_root, e.y_root)
    tree.bind('<Button-3>', popup)

    # ---- praca w tle
    def log(s):
        q.put(('log', s))

    def worker(paths, out, opts):
        try:
            run_batch(paths, out, opts, log,
                      on_progress=lambda i, n: q.put(('prog', (i, n))),
                      on_file=lambda f, ph: q.put(('file', (f, ph))),
                      on_rows=lambda f, rows, fin: q.put(('rows', (f, rows, fin))), stop=stop)
        except Exception as e:
            log('BŁĄD: ' + str(e))
            log(traceback.format_exc())
        q.put(('done', None))

    def busy():
        return bool(st['thread'] and st['thread'].is_alive())

    def opts_now(mode):
        return dict(recursive=v_rec.get(), paste=v_paste.get(), preview=v_prev.get(),
                    known=parse_known(v_known.get()), tryb=mode)

    def start():
        if not st['inputs']:
            messagebox.showwarning(APP_NAME, 'Wybierz folder albo pliki ze zdjęciami.')
            return
        out = v_out.get().strip() or default_out(st['inputs'])
        v_out.set(out)
        refresh_pending()     # lista zdjęć zostaje; wiersze są uzupełniane w trakcie pracy
        if not st['items']:
            messagebox.showwarning(APP_NAME, 'Brak zdjęć do przetworzenia.')
            return
        log_box.delete('1.0', 'end')
        stop.clear()
        b_start.configure(state='disabled')
        b_stop.configure(state='normal')
        pb['value'] = 0
        st['mode'], st['nfiles'], st['out'] = v_mode.get(), len(st['items']), out
        v_status.set('Przetwarzanie…')
        st['thread'] = threading.Thread(target=worker, args=(list(st['inputs']), out, opts_now(v_mode.get())),
                                        daemon=True)
        st['thread'].start()
    b_start.configure(command=start)

    def recover_one():
        """Pełna naprawa jednego zdjęcia (np. po trybie szybkim)."""
        r = sel_row()
        if not r:
            return
        if busy():
            messagebox.showinfo(APP_NAME, 'Poczekaj na zakończenie bieżącej pracy albo ją zatrzymaj.')
            return
        src = r['src']
        base = st['base_of'].get(src, os.path.dirname(src))
        out = v_out.get().strip() or default_out(st['inputs'])
        v_out.set(out)
        st['out'] = out

        def job():
            q.put(('file', (src, 'odzyskiwanie')))
            f, rows, logs = _work(src, base, out, opts_now('odzyskiwanie'))
            for line in [f'Odzyskiwanie: {os.path.relpath(src, base)}'] + logs:
                q.put(('log', line))
            q.put(('rows', (f, rows, True)))
            q.put(('one_done', None))
        b_start.configure(state='disabled')
        st['thread'] = threading.Thread(target=job, daemon=True)
        st['thread'].start()

    WAIT = 'czeka na odzyskiwanie'

    def set_file_rows(src, rows, final):
        """Zastępuje wiersze zdjęcia nowymi wynikami (w trybie Auto najpierw szybkimi)."""
        its = [it for it in st['items'].get(src, []) if tree.exists(it)]
        was_sel = tree.focus() in its
        disp = list(rows)
        if not final:
            disp.append(dict(disp[0] if disp else {}, nr='', format='', tresc='', status=WAIT, uwagi='',
                             obraz='', src=src, polygon=None, plik=(disp[0]['plik'] if disp else '')))
        if not its:
            its = [tree.insert('', 'end')]
        first = its[0]
        for it in its[1:]:
            tree.delete(it)
            st['row_of'].pop(it, None)
            st['spin'].pop(it, None)
        st['spin'].pop(first, None)
        new = []
        for k, r in enumerate(disp):
            tag = 'czeka' if r['status'] == WAIT else r['status']
            if k == 0:
                it = first
                tree.item(it, values=tuple(r[c] for c in cols), tags=(tag,))
            else:
                it = tree.insert('', tree.index(new[-1]) + 1, values=tuple(r[c] for c in cols), tags=(tag,))
            st['row_of'][it] = r
            new.append(it)
        st['items'][src] = new
        if final:
            st['final'].add(src)
        if was_sel or not tree.focus():
            tree.selection_set(first)
            tree.focus(first)
        if sel_row() and sel_row()['src'] == src:
            show_preview()                    # odśwież ramki na oglądanym zdjęciu

    def mark_skipped():
        for it in list(st['row_of']):
            r = st['row_of'][it]
            if tree.exists(it) and (r['status'] in ('oczekuje', WAIT) or it in st['spin']):
                r['status'] = 'pominięty'
                tree.set(it, 'status', 'pominięty')
                tree.item(it, tags=('pominięty',))
        st['spin'].clear()

    def summary():
        rows = all_rows()
        cnt = {s_: sum(1 for r in rows if r['status'] == s_) for s_ in ('czytelny', 'naprawiony', 'częściowy')}
        return (f"Czytelne: {cnt['czytelny']}, naprawione: {cnt['naprawiony']}, częściowe: {cnt['częściowy']}.")

    def poll():
        try:
            while True:
                kind, val = q.get_nowait()
                if kind == 'log':
                    log_box.insert('end', val + '\n')
                    log_box.see('end')
                elif kind == 'file':
                    f, phase = val
                    its = [it for it in st['items'].get(f, []) if tree.exists(it)]
                    if its:
                        last = its[-1]
                        it = last if st['row_of'].get(last, {}).get('status') == WAIT else its[0]
                        label = 'odzyskiwanie…' if phase == 'odzyskiwanie' else 'przetwarzanie…'
                        st['spin'][it] = (label, time.time())
                        tree.set(it, 'status', label)
                        tree.item(it, tags=('praca',))
                        tree.see(it)
                elif kind == 'rows':
                    set_file_rows(*val)
                elif kind == 'prog':
                    i, n = val
                    pb['maximum'] = max(n, 1)
                    pb['value'] = i
                    nf = max(1, st['nfiles'])
                    if st['mode'] == 'auto':
                        if i <= nf:
                            v_status.set(f'Etap 1 z 2 (szybki odczyt): {i} z {nf} zdjęć')
                        else:
                            v_status.set(f'Etap 2 z 2 (naprawa): {i - nf} z {nf} zdjęć.  '
                                         f'Wyniki szybkie są już w tabeli. ' + summary())
                    else:
                        v_status.set(f'Przetworzono {i} z {n} zdjęć')
                elif kind == 'done':
                    b_start.configure(state='normal')
                    b_stop.configure(state='disabled')
                    mark_skipped()
                    v_status.set('Gotowe. ' + summary() + '  Kliknij wiersz → podgląd, dwuklik → kod PNG, '
                                 'prawy klik → więcej (np. „Odzyskaj ten plik”).')
                    show_preview()
                elif kind == 'one_done':
                    b_start.configure(state='normal')
                    try:
                        write_report(st['out'], all_rows())
                    except OSError as e:
                        log_box.insert('end', f'Nie można zapisać raportu: {e}\n')
                    v_status.set('Gotowe (odzyskiwanie jednego zdjęcia). ' + summary())
        except queue.Empty:
            pass
        for it, (label, t) in list(st['spin'].items()):   # licznik czasu przy zdjęciach w pracy
            if tree.exists(it):
                tree.set(it, 'status', f'{label} {time.time() - t:.0f} s')
            else:
                st['spin'].pop(it, None)
        root.after(100, poll)
    poll()

    log_box.insert('end', f'{APP_NAME} {VERSION} – autor: {AUTHOR}, licencja {LICENSE}\n'
                          'Statusy: czytelny = odczytany normalnie, naprawiony = odtworzony z uszkodzonego kodu,\n'
                          'częściowy = odtworzony w części lub z niepewnymi znakami (sprawdź ręcznie).\n')
    # pliki/foldery podane jako argumenty (np. przeciągnięte na ikonę programu)
    args = [a for a in sys.argv[1:] if os.path.exists(a)]
    if args:
        root.after(200, lambda: set_inputs(args))
    root.mainloop()


# ---------------------------------------------------------------------- CLI

def cli(args):
    for stream in (sys.stdout, sys.stderr):    # konsola z inną stroną kodową (np. cp1252)
        if stream is not None and hasattr(stream, 'reconfigure'):
            try:
                stream.reconfigure(errors='replace')
            except (ValueError, OSError):
                pass
    if not args:
        print('Użycie: KreskoFix.exe --cli <folder|plik> [<plik> …] [--wyniki <folder>] [--podfoldery]\n'
              '                    [--znane "fragment1;fragment2"] [--tryb szybki|auto|odzyskiwanie]\n'
              '                    [--limit-czasu <sekundy na zdjęcie, 0 = bez limitu>] [--procesy N]')
        return 2
    rec = '--podfoldery' in args
    args = [a for a in args if a != '--podfoldery']
    out = None
    if '--wyniki' in args:
        i = args.index('--wyniki')
        out = args[i + 1]
        args = args[:i] + args[i + 2:]
    known = ()
    if '--znane' in args:
        i = args.index('--znane')
        known = parse_known(args[i + 1])
        args = args[:i] + args[i + 2:]
    mode = 'odzyskiwanie'
    if '--tryb' in args:
        i = args.index('--tryb')
        mode = args[i + 1] if i + 1 < len(args) else ''
        args = args[:i] + args[i + 2:]
        if mode not in MODES:
            print(f'Nieznany tryb: {mode!r}. Dostępne: ' + ', '.join(MODES))
            return 2
    limit = TIME_LIMIT
    if '--limit-czasu' in args:
        i = args.index('--limit-czasu')
        try:
            limit = float(args[i + 1])
            assert limit >= 0
        except (IndexError, ValueError, AssertionError):
            print('--limit-czasu: podaj liczbę sekund (0 = bez limitu)')
            return 2
        args = args[:i] + args[i + 2:]
    workers = None
    if '--procesy' in args:
        i = args.index('--procesy')
        try:
            workers = int(args[i + 1])
            assert workers >= 1
        except (IndexError, ValueError, AssertionError):
            print('--procesy: podaj liczbę ≥ 1')
            return 2
        args = args[:i] + args[i + 2:]
    out = out or default_out(args)
    rows = run_batch(args, out, dict(recursive=rec, paste=True, preview=True, known=known, tryb=mode,
                                     limit=limit), print, workers=workers)
    return 0 if rows else 1


if __name__ == '__main__':
    import multiprocessing
    multiprocessing.freeze_support()     # osobne procesy w wersji .exe
    if len(sys.argv) > 1 and sys.argv[1] in ('--cli', '-c'):
        sys.exit(cli(sys.argv[2:]))
    if len(sys.argv) > 1 and sys.argv[1] in ('--version', '-v'):
        print(f'{APP_NAME} {VERSION} – {AUTHOR}')
        sys.exit(0)
    gui()
