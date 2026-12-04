# -*- coding: utf-8 -*-
"""Sprawdza, czy numer wersji jest spójny w app_info.py, version_info.txt i CHANGELOG.md
(oraz zgodny z tagiem, jeśli podano, np. v2.1.0).
Użycie: python tools/check_version.py [tag]"""
import os
import re
import sys

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
sys.path.insert(0, ROOT)
from app_info import VERSION  # noqa: E402


def read(name):
    with open(os.path.join(ROOT, name), encoding='utf-8') as f:
        return f.read()


def main(tag=None):
    errors = []
    if not re.fullmatch(r'\d+\.\d+\.\d+', VERSION):
        errors.append(f'app_info.VERSION ma zły format: {VERSION}')
    vi = read('version_info.txt')
    tup = '(' + ', '.join(VERSION.split('.') + ['0']) + ')'
    for key in ('FileVersion', 'ProductVersion'):
        if f"StringStruct('{key}', '{VERSION}')" not in vi:
            errors.append(f'version_info.txt: {key} różne od {VERSION}')
    if vi.count(tup) < 2:
        errors.append(f'version_info.txt: filevers/prodvers różne od {tup}')
    if not re.search(rf'^## {re.escape(VERSION)}\b', read('CHANGELOG.md'), re.M):
        errors.append(f'CHANGELOG.md: brak sekcji „## {VERSION}”')
    if tag and tag.lstrip('v') != VERSION:
        errors.append(f'tag {tag} różny od wersji programu {VERSION}')
    for e in errors:
        print('BŁĄD:', e)
    if not errors:
        print(f'Wersja {VERSION} spójna' + (f' z tagiem {tag}' if tag else ''))
    return 1 if errors else 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1] if len(sys.argv) > 1 and sys.argv[1] else None))
