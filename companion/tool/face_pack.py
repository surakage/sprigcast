#!/usr/bin/env python3
"""What Go Live's Face tab carries (user 2026-12-29: "beauty filters, and other face filters").

  python3 tool/face_pack.py          writes assets/face/ from the PC's Critter Faces art (src/sprigcast/store/assets/critter_faces)
  python3 tool/face_pack.py check    says if assets/face/faces.json is out of date (also checked by test/effects_test.dart)

faces.json: {"beauty": [{id, name, touch: {smooth, eyes, under, glow}, makeup?, makeupDeep?}],
             "filters": [{id, name, group, paint, deep?}], "from": a mark of the PC files used}.
The touch-ups and makeup are the PC's (store/critter_faces.py BEAUTY, TOUCH, MAKEUP, DEEP). The filters are those the
phone draws as the PC does: the critters (paint, ears and the lion's mane), pictures on the face map, and four fruit.
Hats and the moving extras come later.
Each one has a tile: the PC's own Preview person wearing it (stand-in.webp + stand-in-<id>.webp), 144 px."""

import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ART = ROOT.parent / 'src/sprigcast/store/assets/critter_faces'
OUT = ROOT / 'assets/face'

# store/critter_faces.py BEAUTY + TOUCH, in its order
BEAUTY = [('soft', 'Soft Skin'), ('fresh', 'Fresh'), ('glam', 'Glam'), ('rosy', 'Rosy'), ('bold', 'Bold Lip'),
          ('smoky', 'Smoky Eye'), ('sunkissed', 'Sunkissed'), ('groomed', 'Groomed'), ('stubble', 'Stubble')]
FRESH = {'smooth': 1.0, 'eyes': 1.0, 'under': 1.0, 'glow': 1.0}
TOUCH = {'soft': {'smooth': 1.0}, 'fresh': FRESH, 'glam': FRESH, 'rosy': FRESH, 'bold': FRESH, 'smoky': FRESH,
         'sunkissed': {'smooth': 0.8, 'eyes': 0.6, 'under': 0.8, 'glow': 1.0},
         'groomed': {'smooth': 0.7, 'eyes': 0.8, 'under': 1.0, 'glow': 0.3},
         'stubble': {'smooth': 0.5, 'eyes': 0.6, 'under': 0.8}}
MAKEUP = {'glam', 'rosy', 'bold', 'smoky', 'sunkissed', 'groomed', 'stubble'}
# Critters (user 2026-12-31: "fix the sloth and the others"): the PC's paint, ears (faces.json "ears") and the lion's
# mane (props.lion, SNUG 0.8), in the PC's GALLERY order; EAR_BOUNCE and the fox's flick are the PC's _ears
CRITTERS = [('sloth', 'Sloth Face'), ('bunny', 'Bunny'), ('bear', 'Bear Cub'), ('fox', 'Fox'), ('cat', 'Kitty'),
            ('lion', 'Lion')]
BOUNCE = {'bunny': 5}
SNUG = {'lion': 0.8}
# The PC's GALLERY names. Only face-map pictures for now (no ears, no picture hung from the jaw: the Big Beard waits)
FILTERS = [('skull', 'Sugar Skull', 'Face Paint'), ('butterfly', 'Butterfly', 'Face Paint'),
           ('love', 'Heart Freckles', 'Face Paint'), ('shades', 'Sunset Shades', 'Wear'),
           ('glasses', 'Round Specs', 'Wear'), ('hearts', 'Heart Eyes', 'Wear'), ('mask', 'Leaf Mask', 'Wear'),
           ('stache', 'Grand Mustache', 'Wear')]
# Fruit (user 2026-12-31: "add a few fruits as well banana and three others of your choice"): the PC's own pictures,
# a turn and nod each, and how it's laid out (store/critter_faces.py _fruit, TURN_MOST)
FRUIT = [('banana', 'Banana'), ('apple', 'Apple'), ('strawberry', 'Strawberry'), ('pineapple', 'Pineapple')]
TURN_MOST = {'banana': 20, 'carrot': 35}
TILE = 144
FACE = (775, 410, 200)  # the Preview person's face in stand-in.webp: middle and half the side kept


def _files() -> list[Path]:
    info = json.loads((ART / 'faces.json').read_text())
    paint = info['paint']
    out = [ART / 'faces.json', ART / info['stand_in']['file']]
    for key in [k for k, _ in BEAUTY if k in MAKEUP] + [k for k, _ in CRITTERS] + [k for k, _, _ in FILTERS]:
        out.append(ART / paint[key])
        if f'{key}@deep' in paint:
            out.append(ART / paint[f'{key}@deep'])
    out += [ART / info['stand_in']['wearing'][k]['file'] for k in [k for k, _ in BEAUTY] + [k for k, _, _ in FILTERS]]
    for key, _ in CRITTERS:
        out += [ART / e['file'] for e in info['ears'].get(key, ())]
        if key in info['props']:
            out.append(ART / info['props'][key]['file'])
    for key, _ in FRUIT:
        out += [ART / f for f in _fruit_files(info['fruit'][key])]
    return out


def _fruit_files(fruit: dict) -> list[str]:
    return list(fruit['turns'].values()) + [f for row in fruit['nods'].values() for f in row.values()]


def mark() -> str:
    h = hashlib.sha256(Path(__file__).read_bytes())
    for f in _files():
        h.update(f.name.encode())
        h.update(f.read_bytes())
    return h.hexdigest()[:16]


def build() -> dict:
    from PIL import Image  # (only to make the pack: the check needs nothing beyond Python)

    info = json.loads((ART / 'faces.json').read_text())
    paint, stand = info['paint'], info['stand_in']
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / 'tiles').mkdir(exist_ok=True)
    (OUT / 'fruit').mkdir(exist_ok=True)
    (OUT / 'critter').mkdir(exist_ok=True)
    # (the fruit and critter tiles are drawn by the phone's own code on the Preview person, with ears: kept)
    kept = {f'{k}.webp' for k, _ in FRUIT + CRITTERS}
    for old in list(OUT.glob('*.webp')) + list((OUT / 'fruit').glob('*.webp')) + list((OUT / 'tiles').glob('*.webp')) + \
            list((OUT / 'critter').glob('*.webp')):
        if not (old.parent.name == 'tiles' and old.name in kept):
            old.unlink()

    def copy(key: str) -> str:
        name = paint[key]
        (OUT / name).write_bytes((ART / name).read_bytes())
        return f'assets/face/{name}'

    base = Image.open(ART / stand['file']).convert('RGBA')
    x, y, r = FACE

    def tile(key: str) -> None:
        im = base.copy()
        w = stand['wearing'][key]
        im.alpha_composite(Image.open(ART / w['file']).convert('RGBA'), tuple(int(v) for v in w['at']))
        im.crop((x - r, y - r, x + r, y + r)).resize((TILE, TILE), Image.LANCZOS).convert('RGB').save(
            OUT / 'tiles' / f'{key}.webp', quality=82, method=6)

    beauty = []
    for key, name in BEAUTY:
        one = {'id': key, 'name': name, 'touch': TOUCH[key]}
        if key in MAKEUP:
            one['makeup'] = copy(key)
            if f'{key}@deep' in paint:
                one['makeupDeep'] = copy(f'{key}@deep')
        tile(key)
        beauty.append(one)
    def picture(name: str) -> dict:
        (OUT / 'critter' / name).write_bytes((ART / name).read_bytes())
        with Image.open(ART / name) as im:
            return {'file': f'assets/face/critter/{name}', 'w': im.width, 'h': im.height}

    filters = []
    for key, name in CRITTERS:
        one = {'id': key, 'name': name, 'group': 'Critters', 'paint': copy(key)}
        if f'{key}@deep' in paint:
            one['deep'] = copy(f'{key}@deep')
        critter = {'id': key, 'ears': [], 'bounce': BOUNCE.get(key, 3), 'flick': key == 'fox'}
        for e in info['ears'].get(key, ()):
            critter['ears'].append(picture(e['file']) | {'pivot': e['pivot'], 'boxH': e['box'][3], 'side': e['side'],
                                                        'size': e['size'], 'spread': e['spread'], 'lift': e['lift']})
        if key in info['props']:
            pr = info['props'][key]
            critter['mane'] = picture(pr['file']) | {'eyes': pr['eyes'], 'gap': pr['gap'], 'snug': SNUG.get(key, 1)}
        one['critter'] = critter
        filters.append(one)
    for key, name, group in FILTERS:
        one = {'id': key, 'name': name, 'group': group, 'paint': copy(key)}
        if f'{key}@deep' in paint:
            one['deep'] = copy(f'{key}@deep')
        tile(key)
        filters.append(one)
    for key, name in FRUIT:
        fr = info['fruit'][key]
        pictures = []
        for nod, row in [(0, fr['turns'])] + [(int(k), v) for k, v in fr['nods'].items()]:
            for yaw, file in row.items():
                (OUT / 'fruit' / file).write_bytes((ART / file).read_bytes())
                one = {'file': f'assets/face/fruit/{file}', 'yaw': int(yaw), 'nod': nod}
                if file in fr.get('rows', {}):
                    one['row'] = fr['rows'][file]
                pictures.append(one)
        filters.append({'id': key, 'name': name, 'group': 'Fruit', 'fruit': {
            'id': key, 'box': fr['box'], 'fit': fr['fit'], 'tall': fr['tall'], 'face': fr['face'], 'body': fr['body'],
            'skin': fr['skin'], 'turnMost': TURN_MOST.get(key, 90), 'pictures': pictures}})
    out = {'from': mark(), 'beauty': beauty, 'filters': filters}
    (OUT / 'faces.json').write_text(json.dumps(out, indent=1) + '\n')
    return out


if __name__ == '__main__':
    if sys.argv[1:] == ['check']:
        have = json.loads((OUT / 'faces.json').read_text()).get('from')
        if have != mark():
            sys.exit('assets/face is out of date: run python3 tool/face_pack.py')
        print('assets/face is up to date')
    else:
        b = build()
        missing = [k for k, _ in FRUIT + CRITTERS if not (OUT / 'tiles' / f'{k}.webp').exists()]
        print(f"{len(b['beauty'])} beauty looks, {len(b['filters'])} filters" +
              (f"; fruit and critter tiles still to draw: {', '.join(missing)}" if missing else ''))
