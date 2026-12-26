#!/usr/bin/env python3
"""The critter guide a viewer's phone carries (user 2026-12-25): a viewer has no SprigCast to ask, so the 151, their
stats and moves and their pictures come with the app.

  python3 tool/critter_pack.py         writes assets/critters/ from SprigCast's own files
  python3 tool/critter_pack.py check   says what is out of date (also checked by test/viewer_test.dart)

guide.json: {"from": a mark of SprigCast's files, "critters": as crittercatch.guide sends them, each with "stats"
(base Health, Power, Guard, Speed) and "learns" ([level, move]), "moves": {name: [type, kind, power]}, "items":
critter_items.ITEMS (Baskets, healing items and remedies; what's on sale and its price come from the streamer)}.
Pictures: 192 px WebP, <number>.webp and <number>g.webp (its Glimmer)."""

import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT.parent / 'src'
ART = SRC / 'sprigcast/store/assets/critters'
OUT = ROOT / 'assets/critters'
SIZE, QUALITY = 192, 82


def guide() -> dict:
    sys.path.insert(0, str(SRC))
    from sprigcast import community

    community._account = lambda: ''  # nobody's own files, and no Qt needed to ask whose
    from sprigcast import critter_battle, critter_items, critter_phone

    rows = [{**row, 'stats': list(critter_battle.base_stats(row['number'])),
             'learns': [list(m) for m in critter_battle.learns(row['number'])]}
            for row in critter_phone.guide()['critters']]
    moves = {name: [m['type'], m['kind'], m['power']] for name, m in critter_battle.moves().items()}
    items = [{**{k: i[k] for k in ('id', 'name', 'kind', 'does')}, 'cures': list(i.get('cures', ()))}
             for i in critter_items.ITEMS]
    return {'critters': rows, 'moves': moves, 'items': items}


def pictures(rows: list) -> list:
    """(the app's file, SprigCast's file) for every critter and its Glimmer."""
    return [(OUT / f"{r['number']}{mark}.webp", ART / f"{r['name'].lower()}{tail}.webp")
            for r in rows for mark, tail in (('', ''), ('g', '-glimmer'))]


def mark(found: dict) -> str:
    h = hashlib.blake2s(json.dumps(found, sort_keys=True).encode(), digest_size=8)
    for _mine, theirs in pictures(found['critters']):
        h.update(theirs.read_bytes())
    return h.hexdigest()


def main() -> int:
    found = guide()
    now = mark(found)
    kept = OUT / 'guide.json'
    if 'check' in sys.argv[1:]:
        old = json.loads(kept.read_text('utf-8'))['from'] if kept.exists() else ''
        if old != now:
            print('assets/critters is older than SprigCast: run python3 tool/critter_pack.py')
        return int(old != now)
    from PIL import Image

    OUT.mkdir(parents=True, exist_ok=True)
    for mine, theirs in pictures(found['critters']):
        with Image.open(theirs) as im:
            im.convert('RGBA').resize((SIZE, SIZE), Image.LANCZOS).save(mine, 'WEBP', quality=QUALITY, method=6)
    kept.write_text(json.dumps({'from': now, **found}, ensure_ascii=False, separators=(',', ':')) + '\n', 'utf-8')
    return 0


if __name__ == '__main__':
    sys.exit(main())
