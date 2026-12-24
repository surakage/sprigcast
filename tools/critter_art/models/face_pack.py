"""Packs Critter Faces' pictures for the plugin (src/sprigcast/store/critter_faces.py):

    ASSETS=1 python face_filters.py <rendered> sloth bunny fox flowers glasses hearts mushroom mask sparkle \
        shades stache crown horns santa reindeer witch cat lion
    python fruit_scan.py <scan.gltf> <rendered>/fruit-<name> ...   (the CC0 scans it lists)
    python face_paint.py canonical_face_model.obj <assets>
    python face_pack.py <rendered> <src/sprigcast/store/assets/critter_faces>

Every picture is halved (512 px), cut to what's drawn and saved as webp. faces.json says where each sits:
    ears   the ears that grow from the top of the head (bunny, fox, sloth, bear): "pivot" where each grows from, in the
           picture's own pixels, and which side
    props  pictures worn at the eyes (glasses, hearts, the crown, the toadstool, the leaf mask, sparkles, sunglasses, hats...): where the
           stand-in's eyes were (their middle and gap), in the picture's own pixels
    fruit  the scanned fruit the streamer becomes, a picture for every few degrees of a turn ("turns"), all cut alike;
           "face": where the streamer's own eyes and mouth go, "body": how wide the fruit is there, "fit": how much of
           that they take, "tall": the fruit's height in faces, "skin": the colour their skin takes round them
    paint  the face paint on the face map (face_paint.py)"""
import glob, json, os, sys
import numpy as np
from PIL import Image, ImageDraw

SRC, OUT = sys.argv[1], sys.argv[2]
os.makedirs(OUT, exist_ok=True)
HALF = 2
EARS = {"bunny": "bunny", "fox": "fox", "sloth": "sloth", "cat": "cat"}
PROPS = ["flowers", "glasses", "hearts", "mushroom", "mask", "sparkle", "shades", "stache", "crown", "horns",
         "santa", "reindeer", "witch", "lion"]
# name: (how far down the body the face sits, how much of its width the eyes and mouth take, height in faces)
FRUIT = {"banana": (0.44, 0.70, 2.2), "apple": (0.56, 0.50, 1.75), "lemon": (0.50, 0.58, 2.0), "lime": (0.50, 0.58, 1.95),
         "pear": (0.68, 0.58, 2.2), "pomegranate": (0.55, 0.52, 1.95), "kiwi": (0.50, 0.58, 1.95), "onion": (0.62, 0.52, 2.1)}
PAINT = ["fox", "sloth", "bear", "bunny", "bunny@deep", "cat", "lion", "skull", "love", "butterfly", "glam", "glam@deep"]


def save(im, name, root=None):
    """Halved and cut to what's drawn: {"file", "box": x, y, w, h in the halved picture before the cut}, with a clear
    edge all round (stretched, a picture drawn to its edge smears). root: an ear's, how far up it fades into the hair."""
    im = im.resize((im.width // HALF, im.height // HALF), Image.LANCZOS)
    box = im.getchannel("A").point(lambda v: 255 if v > 3 else 0).getbbox() or (0, 0, 1, 1)
    if root:
        a = np.asarray(im.getchannel("A"), np.float32)
        up = (box[3] - np.arange(im.height)) / ((box[3] - box[1]) * root)
        im.putalpha(Image.fromarray((a * np.clip(up, 0, 1)[:, None]).astype(np.uint8)))
    box = (box[0] - 2, box[1] - 2, box[2] + 2, box[3] + 2)
    im.crop(box).save(os.path.join(OUT, name + ".webp"), "WEBP", quality=88, method=6)
    return {"file": name + ".webp", "box": [box[0], box[1], box[2] - box[0], box[3] - box[1]]}


def half(p):
    return [round(p[0] / HALF, 1), round(p[1] / HALF, 1)]


def bear_ear(px=200):
    """A bear cub's round ear, darker inside, with the ink line the other pictures have."""
    im = Image.new("RGBA", (px, px), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.ellipse((10, 10, px - 10, px - 10), fill="#a8703f", outline="#2a1a14", width=8)
    d.ellipse((50, 50, px - 50, px - 50), fill="#5a3820")
    return im


out = {"paint": {n: f"paint-{n}.webp" for n in PAINT}, "ears": {}, "props": {}, "fruit": {}}
for name, stem in EARS.items():
    info = json.load(open(os.path.join(SRC, stem + ".json")))
    rows = []
    for i, ear in enumerate(info.get("ears", [])):
        row = save(Image.open(os.path.join(SRC, f"{stem}-ear{i}.png")).convert("RGBA"), f"ear-{name}-{i}", root=0.14)
        bx, by = row["box"][:2]
        px, py = half(ear["pivot"])
        row.update(pivot=[round(px - bx, 1), round(py - by, 1)], side=ear["side"])
        rows.append(row)
    out["ears"][name] = rows
ear = bear_ear()
ear.save(os.path.join(OUT, "ear-bear.webp"), "WEBP", quality=90, method=6)
out["ears"]["bear"] = [{"file": "ear-bear.webp", "box": [0, 0, ear.width, ear.height], "pivot": [100, 130], "side": s}
                       for s in (-1, 1)]
for name in PROPS:
    info = json.load(open(os.path.join(SRC, name + ".json")))
    row = save(Image.open(os.path.join(SRC, name + ".png")).convert("RGBA"), f"prop-{name}")
    bx, by = row["box"][:2]
    ex, ey = half(info["eyes"])
    row.update(eyes=[round(ex - bx, 1), round(ey - by, 1)], gap=round(info["gap"] / HALF, 1))
    out["props"][name] = row
for name, (down, fit, tall) in FRUIT.items():
    turns = {int(os.path.basename(p)[len(f"fruit-{name}"):-4]): Image.open(p).convert("RGBA")
             for p in glob.glob(os.path.join(SRC, f"fruit-{name}[+-]*.png"))}
    boxes = [im.getchannel("A").point(lambda v: 255 if v > 3 else 0).getbbox() for im in turns.values()]
    box = (min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes), max(b[3] for b in boxes))
    row = {"turns": {}, "box": [box[2] - box[0], box[3] - box[1]], "fit": fit, "tall": tall}
    for a in sorted(turns):
        row["turns"][str(a)] = f"fruit-{name}{a:+03d}.webp"
        turns[a].crop(box).save(os.path.join(OUT, row["turns"][str(a)]), "WEBP", quality=80, method=6)
    ahead = np.asarray(turns[0].crop(box))
    solid = ahead[..., 3] > 128
    rows = np.where(solid.any(1))[0]
    y = int(rows[0] + (rows[-1] - rows[0]) * down)
    across = np.where(solid[y])[0]
    x, body = float(across[0] + across[-1]) / 2, float(across[-1] - across[0])
    near = ahead[int(y - body * .25):int(y + body * .25), int(x - body * .3):int(x + body * .3), :3].reshape(-1, 3)
    row.update(face=[round(x, 1), y], body=round(body, 1), skin="#%02x%02x%02x" % tuple(int(v) for v in np.median(near, 0)))
    out["fruit"][name] = row
if os.path.exists(os.path.join(SRC, "stand.json")):  # the Preview's cartoon person, already painted
    out["stand_in"] = json.load(open(os.path.join(SRC, "stand.json")))
json.dump(out, open(os.path.join(OUT, "faces.json"), "w"), indent=1)
print(sum(os.path.getsize(os.path.join(OUT, f)) for f in os.listdir(OUT)) // 1024, "KB in", OUT)
