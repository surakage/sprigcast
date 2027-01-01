#!/usr/bin/env python3
"""The phone app's Spanish and French (user 2026-12-18).

lang/es.json and lang/fr.json hold every line, keyed by its English. This tool:
  python3 tool/i18n_build.py           writes lib/l10n/{es,fr}.dart and the Android TrCatalog.kt from them
  python3 tool/i18n_build.py keys      lists every English key the code uses (Dart t() and Kotlin Tr.t())
  python3 tool/i18n_build.py missing   lists keys a language lacks (also checked by test/i18n_test.dart)
Wording follows the desktop app's catalogs (src/sprigcast/data/lang): Spanish uses tú, French uses vous, and
SprigCast's own words (bloom, sprig, leaf, Build) stay as they are.
"""
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LANGS = ('es', 'fr')
KT_DIR = ROOT / 'android/app/src/main/kotlin/com/slothbloom/sprigcast_companion'

# t('...') or t("...") as a call (not part of a longer name); first argument is one plain literal
DART_T = re.compile(r"""(?<![\w.$])t\(\s*(?:'((?:[^'\\\n]|\\.)*)'|"((?:[^"\\\n]|\\.)*)")\s*[,)]""")
KT_T = re.compile(r'''Tr\.t\(\s*"((?:[^"\\\n]|\\.)*)"\s*[,)]''')


def _dart_unescape(s):
    return re.sub(r"\\(.)", lambda m: {'n': '\n', 't': '\t'}.get(m.group(1), m.group(1)), s)


# keys the code passes through t() as a variable (bot_tab's part names)
EXTRA = {'Modes': 'lib/ui/bot_tab.dart', 'Auto Mod': 'lib/ui/bot_tab.dart', 'Chatters': 'lib/ui/bot_tab.dart',
         'Unfollows': 'lib/ui/bot_tab.dart'}


def dart_keys():
    keys = dict(EXTRA)
    for f in sorted((ROOT / 'lib').rglob('*.dart')):
        if 'l10n' in f.parts:
            continue
        for m in DART_T.finditer(f.read_text(encoding='utf-8')):
            raw = m.group(1) if m.group(1) is not None else m.group(2)
            keys.setdefault(_dart_unescape(raw), str(f.relative_to(ROOT)))
    # the Deck's job keys (lib/deck/deck.dart deckJobs): their words go through t() as a variable
    deck = (ROOT / 'lib/deck/deck.dart').read_text(encoding='utf-8')
    for m in re.finditer(r"DeckJob\('[^']*', '[^']*', '([^']*)'", deck):
        keys.setdefault(m.group(1), 'lib/deck/deck.dart')
    names = deck[deck.index('const gameNames'):]
    for m in re.finditer(r"  '[a-z]+': '([^']*)',", names[:names.index('};')]):
        keys.setdefault(m.group(1), 'lib/deck/deck.dart')
    for m in re.finditer(r"job[A-Z][a-z]+ = '([^']*)'", deck):
        keys.setdefault(m.group(1), 'lib/deck/deck.dart')
    guide = ROOT / 'assets/critters/guide.json'  # the critter games' items, named by SprigCast (lib/viewer/items.dart)
    for item in json.loads(guide.read_text(encoding='utf-8')).get('items', []):
        for key in (item['name'], item['does']):
            keys.setdefault(key, 'assets/critters/guide.json')
    # Go Live Effects: voice and sound names (tool/fun_pack.py), through t() as a variable
    for name, field in (('voices.json', 'voices'), ('sounds.json', 'sounds')):
        pack = ROOT / 'assets/fun' / name
        if pack.exists():
            for row in json.loads(pack.read_text(encoding='utf-8')).get(field, []):
                keys.setdefault(row['name'], f'assets/fun/{name}')
    # the Face tab's filters and makeup (tool/face_pack.py)
    faces = ROOT / 'assets/face/faces.json'
    if faces.exists():
        pack = json.loads(faces.read_text(encoding='utf-8'))
        for row in pack.get('filters', []) + [b for b in pack.get('beauty', []) if b.get('makeup')]:
            keys.setdefault(row['name'], 'assets/face/faces.json')
    return keys


def kotlin_keys():
    keys = {}
    for f in sorted(KT_DIR.glob('*.kt')):
        for m in KT_T.finditer(f.read_text(encoding='utf-8')):
            keys.setdefault(_dart_unescape(m.group(1)), str(f.relative_to(ROOT)))
    return keys


def load(code):
    p = ROOT / 'lang' / f'{code}.json'
    return json.loads(p.read_text(encoding='utf-8')) if p.exists() else {}


def _dart_lit(s):
    return "'" + s.replace('\\', '\\\\').replace("'", "\\'").replace('$', '\\$').replace('\n', '\\n') + "'"


DART_WIDTH = 120  # the phone app's line width: a longer entry puts its value on a second line, as dart format does


def _dart_entry(key, value):
    one = f'  {key}: {value},'
    return one if len(one) <= DART_WIDTH else f'  {key}:\n      {value},'


def _kt_lit(s):
    return '"' + s.replace('\\', '\\\\').replace('"', '\\"').replace('$', '\\$').replace('\n', '\\n') + '"'


def build():
    used = {**dart_keys(), **kotlin_keys()}
    kt = kotlin_keys()
    for code in LANGS:
        cat = load(code)
        lines = [f'// {code}: written by tool/i18n_build.py from lang/{code}.json. Edit the json, not this file.',
                 f'const {code} = <String, String>{{']
        for k in sorted(cat):
            if k in used and cat[k]:
                lines.append(_dart_entry(_dart_lit(k), _dart_lit(cat[k])))
        lines.append('};')
        (ROOT / 'lib/l10n' / f'{code}.dart').write_text('\n'.join(lines) + '\n', encoding='utf-8')
    out = ['// Written by tool/i18n_build.py from lang/{es,fr}.json (only the lines Kotlin uses). Edit the json.',
           'package com.slothbloom.sprigcast_companion', '']
    for code in LANGS:
        cat = load(code)
        out.append(f'internal val tr{code.capitalize()}: Map<String, String> = mapOf(')
        for k in sorted(kt):
            if cat.get(k):
                out.append(f'    {_kt_lit(k)} to {_kt_lit(cat[k])},')
        out.append(')')
        out.append('')
    (KT_DIR / 'TrCatalog.kt').write_text('\n'.join(out), encoding='utf-8')


def main():
    cmd = sys.argv[1] if len(sys.argv) > 1 else 'build'
    if cmd == 'keys':
        for k, f in sorted({**dart_keys(), **kotlin_keys()}.items()):
            print(json.dumps(k, ensure_ascii=False), f)
    elif cmd == 'missing':
        used = {**dart_keys(), **kotlin_keys()}
        bad = 0
        for code in sys.argv[2:] or LANGS:
            cat = load(code)
            for k in sorted(used):
                if not cat.get(k):
                    bad += 1
                    print(code, json.dumps(k, ensure_ascii=False), used[k])
        sys.exit(1 if bad else 0)
    else:
        build()


if __name__ == '__main__':
    main()
