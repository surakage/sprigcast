"""What Critter Faces puts on people, as realistic pictures: the hats, glasses, horns, ears and the mane (user
2026-12-24: the modelled ones "use too little geometry so they just look boxy").

    python face_worn.py <pictures> <src/sprigcast/store/assets/critter_faces>

<pictures>/<name>.png: each thing worn by a plain green or blue mannequin on the same colour, 768 px square, and
<pictures>/<name>-keep.png where the cut needs a hand,
and <pictures>/heads.json: the mannequin's face mesh in each (468 x, y, z in its pixels, MediaPipe's face landmarker).
Made on our own computers with FLUX.2 [klein] 4B, whose weights are Apache 2.0 and whose pictures may be used freely.
The prompt: "Photograph of a smooth featureless chroma key green mannequin head and neck, seen exactly from the front
at eye level, upright and level, wearing <thing>. The background is the same flat green. Soft even matte light".
Blue for what has green or gold in it.

Cuts each off its mannequin and says in faces.json where the mannequin's eyes were, which is where the streamer's go:
    props  "eyes" (their middle) and "gap"; what goes round the head also has "top" (the top of the forehead), "wide"
           (the head's width there) and "deep": how far behind the forehead its middle is, in eye gaps
    ears   one picture each side, with the "pivot" they grow from and "size": their height in face heights"""
import json, os, sys
import numpy as np
from PIL import Image, ImageDraw, ImageFilter
from scipy import ndimage

SRC, OUT = sys.argv[1], sys.argv[2]
BLUE = ("crown", "glasses", "flowers", "mask", "reindeer", "mushroom", "lion", "wigpink", "beard")
HATS = {"crown": .75, "santa": .75, "witch": .75, "flowers": .75, "mushroom": .75, "horns": .35, "reindeer": .6,
        "astronaut": .75, "wigpink": .75, "wigcurly": .75}
FLAT = ("shades", "glasses", "hearts", "stache", "mask", "lion", "beard")  # worn on the face: put on at the eyes
SHADED = ("crown", "santa", "witch", "flowers", "mushroom")  # hats that throw a soft shadow on the forehead
EARS = {"bunny": 1.0, "fox": .85, "cat": .95, "bear": .9, "sloth": .7}  # how big, of the size they were made
LEFT, RIGHT, TOP, CHIN = (33, 133, 159, 145), (263, 362, 386, 374), 10, 152
OVAL = (10, 338, 297, 332, 284, 251, 389, 356, 454, 323, 361, 288, 397, 365, 379, 378, 400, 377, 152, 148, 176, 149, 150,
        136, 172, 58, 132, 93, 234, 127, 162, 21, 54, 103, 67, 109)


# The green fur catches from its background, taken off: the most green there is for so much red.
GREEN = {"fox": .74, "bear": .78, "sloth": .9, "cat": .95, "santa": 1.0, "bunny": 1.0}


def cut(path, blue, most_green=None, low=.10, high=.45):
    """The picture without its mannequin: how much more of the key colour than of the others says what's clear, and
    the edges lose the key colour they caught."""
    a = np.asarray(Image.open(path).convert("RGB")).astype(np.float32)
    i = 2 if blue else 1
    rest = [x for x in (0, 1, 2) if x != i]
    most = np.maximum(a[..., 0], a[..., 1] * .4) if blue else a[..., rest].max(2)  # (the blue made is a sky blue)
    share = (a[..., i] - most) / np.maximum(a[..., i], 1)
    alpha = 1 - np.clip((share - low) / (high - low), 0, 1)
    alpha[(a[..., i] < 14) & (most < 14)] = 1
    parts, n = ndimage.label(alpha > .5)
    if n:  # specks in the background go
        sizes = ndimage.sum(alpha > .5, parts, range(1, n + 1))
        kept = np.isin(parts, [k + 1 for k, s in enumerate(sizes) if s > max(sizes) * .01])
        alpha *= ndimage.binary_dilation(kept, iterations=6)
    clear = alpha < .05
    near = ndimage.distance_transform_edt(~clear, return_indices=True)[1]
    behind = a[near[0], near[1]]
    out = np.clip((a - (1 - alpha[..., None]) * behind) / np.maximum(alpha[..., None], .05), 0, 255)
    out[..., i] = np.minimum(out[..., i], out[..., rest].max(2))
    if most_green:
        out[..., 1] = np.minimum(out[..., 1], np.maximum(out[..., 0] * most_green, (out[..., 0] + out[..., 2]) / 2))
    keep = path[:-4] + "-keep.png"
    if os.path.exists(keep):  # polished gold mirrors the room: red says what's gold there all the same, green what's a gem
        k = np.asarray(Image.open(keep).convert("RGB")).astype(np.float32) / 255
        gold = a.mean(2, keepdims=True) / 150 * np.array([214, 170, 92], np.float32)
        for part, colour in ((k[..., :1], gold), (k[..., 1:2], a)):
            part = np.where(part > alpha[..., None] * 1.0, part, 0) if colour is gold else part
            out = out * (1 - part) + np.clip(colour, 0, 255) * part
            alpha = np.maximum(alpha, part[..., 0])
    return np.dstack([out, alpha * 255])


def shadow(a, mesh, gap):
    """The soft shadow a hat throws on the forehead, inside the face only."""
    solid = Image.fromarray(a[..., 3].astype(np.uint8))
    under = np.asarray(solid.transform(solid.size, Image.AFFINE, (1, 0, 0, 0, 1, -gap * .16)).filter(
        ImageFilter.GaussianBlur(gap * .09)), np.float32) / 255
    face = Image.new("L", solid.size, 0)
    ImageDraw.Draw(face).polygon([tuple(p[:2]) for p in mesh[list(OVAL)]], fill=255)
    face = np.asarray(face.filter(ImageFilter.GaussianBlur(gap * .04)), np.float32) / 255
    dark, top = under * face * .5, a[..., 3] / 255
    alpha = top + dark * (1 - top)
    a[..., :3] *= (top / np.maximum(alpha, .001))[..., None]
    a[..., 3] = alpha * 255
    return a


def save(a, file, box=None, quality=86):
    im = Image.fromarray(np.clip(a, 0, 255).astype(np.uint8), "RGBA")
    box = box or im.getchannel("A").point(lambda v: 255 if v > 6 else 0).getbbox()
    box = (box[0] - 2, box[1] - 2, box[2] + 2, box[3] + 2)  # a clear edge: stretched, a picture drawn to its edge smears
    im.crop(box).save(os.path.join(OUT, file), "WEBP", quality=quality, method=6)
    return {"file": file, "box": [box[0], box[1], box[2] - box[0], box[3] - box[1]]}


info = json.load(open(os.path.join(OUT, "faces.json")))
heads = json.load(open(os.path.join(SRC, "heads.json")))
for name in (*HATS, *FLAT, *EARS):
    path = os.path.join(SRC, name + ".png")
    if not os.path.exists(path):
        print("no picture of", name)
        continue
    mesh = np.array(heads[name])
    eyes = np.array([mesh[list(LEFT), :2].mean(0), mesh[list(RIGHT), :2].mean(0)])
    mid, gap = eyes.mean(0), float(np.linalg.norm(eyes[1] - eyes[0]))
    top, tall = mesh[TOP, :2], float(np.linalg.norm(mesh[TOP, :2] - mesh[CHIN, :2]))
    a = cut(path, name in BLUE, GREEN.get(name))
    if name == "lion":  # nor is the tip of a hair
        dull = np.clip((a[..., 2] / np.maximum(a[..., 0], 1) - .55) / .25, 0, 1)[..., None]
        a[..., :3] = a[..., :3] * (1 - dull) + a[..., :3].mean(2, keepdims=True) * np.array([1.12, .84, .5]) * dull
    if name in ("beard", "wigpink"):  # hair's fine tips keep the blue behind them: brown stays brown, pink stays pink
        most = a[..., 1] * .72 if name == "beard" else a[..., 0] * .93
        a[..., 2] = np.minimum(a[..., 2], most)
    if name == "mushroom":  # its gills are cream, not sky blue
        pale = a[..., 1] > a[..., 0] * .8
        a[..., 0] = np.where(pale, np.maximum(a[..., 0], a[..., 1] * 1.02), a[..., 0])
        a[..., 2] = np.where(pale, np.minimum(a[..., 2], a[..., 1] * .9), a[..., 2])
    if name in EARS:
        rows = []
        for side, part in ((-1, slice(0, int(mid[0]))), (1, slice(int(mid[0]), a.shape[1]))):
            one = np.zeros_like(a)
            one[:, part] = a[:, part]
            parts, n = ndimage.label(one[..., 3] > 60)  # the ear alone, not the edge of the mannequin's foot
            most = 1 + int(np.argmax(ndimage.sum(one[..., 3] > 60, parts, range(1, n + 1))))
            one[..., 3] *= ndimage.binary_dilation(parts == most, iterations=5)
            ys, xs = np.where(one[..., 3] > 60)
            foot = float(ys.max())
            root = float(np.median(xs[ys > foot - (foot - ys.min()) * .18]))
            up = (foot + 2 - np.arange(a.shape[0])) / ((foot - ys.min()) * .16)  # the root fades into the hair
            one[..., 3] *= np.clip(up, 0, 1)[:, None]
            row = save(one, f"ear-{name}-{(side + 1) // 2}.webp")
            row.update(pivot=[round(root - row["box"][0], 1), round(foot - row["box"][1], 1)], side=side,
                       size=round(row["box"][3] / tall * EARS[name], 3), spread=round(abs(root - top[0]) / tall, 3),
                       lift=round(float(top[1] - foot) / tall, 3))
            rows.append(row)
        for key in ("spread", "lift", "size"):  # a pair, either side of the middle alike
            for row in rows:
                row[key] = round(sum(r[key] for r in rows) / 2, 3) if row is rows[0] else rows[0][key]
        info["ears"][name] = rows
        continue
    if name in SHADED:
        a = shadow(a, mesh, gap)
    if name == "reindeer":  # the red nose stays on the face; the antlers go with the head
        nose = a.copy()
        a[int(mid[1]):, :, 3] = 0
        nose[:int(mid[1]), :, 3] = 0
        row = save(nose, "prop-reindeer-nose.webp")
        row.update(eyes=[round(float(mid[0]) - row["box"][0], 1), round(float(mid[1]) - row["box"][1], 1)], gap=round(gap, 1))
        info["props"]["reindeer-nose"] = row
    row = save(a, f"prop-{name}.webp")
    row.update(eyes=[round(float(mid[0]) - row["box"][0], 1), round(float(mid[1]) - row["box"][1], 1)], gap=round(gap, 1))
    if name in HATS:  # what goes round the head is put on from the top of the forehead, sized to the head's width
        row.update(deep=HATS[name], top=[round(float(top[0]) - row["box"][0], 1), round(float(top[1]) - row["box"][1], 1)],
                   wide=round(float(np.linalg.norm(mesh[454] - mesh[234])), 1))
    if name == "beard":  # a beard hangs from the mouth, not the eyes: put on there, sized to the head (the mouth by hand)
        row.update(mouth=[round(386 - row["box"][0], 1), round(428 - row["box"][1], 1)],
                   wide=round(float(np.linalg.norm(mesh[454] - mesh[234])), 1))
    info["props"][name] = row
json.dump(info, open(os.path.join(OUT, "faces.json"), "w"), indent=1)
