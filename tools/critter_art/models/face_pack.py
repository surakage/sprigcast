"""Packs Critter Faces' pictures for the plugin (src/sprigcast/store/critter_faces.py):

    ASSETS=1 python face_filters.py <rendered> sparkle
    python fruit_model.py <name> <rendered> yaw:nod ...            (every fruit, modelled)
    python face_paint.py canonical_face_model.obj <assets>
    python face_pack.py <rendered> <src/sprigcast/store/assets/critter_faces>
    python face_worn.py <pictures> <assets>          (hats, glasses, horns, ears, the mane, and the animals' faces)
    python face_person.py canonical_face_model.obj <person.png> <mesh.json> <assets>       (the Preview's person)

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
PROPS = ["sparkle"]
# name: (how far down the body the face sits, how much of its width the eyes and mouth take, height in faces)
FRUIT = {"banana": (0.48, 0.86, 2.2), "apple": (0.56, 0.50, 1.75), "lemon": (0.50, 0.58, 2.0), "lime": (0.50, 0.58, 1.95),
         "pear": (0.66, 0.58, 2.2), "pomegranate": (0.56, 0.52, 1.95), "kiwi": (0.50, 0.58, 1.95), "onion": (0.60, 0.52, 2.1),
         "tomato": (0.56, 0.50, 1.8), "strawberry": (0.50, 0.52, 2.0), "carrot": (0.50, 0.80, 2.3), "broccoli": (0.36, 0.42, 2.2),
         "pineapple": (0.66, 0.62, 2.4),
         "pumpkin": (0.60, 0.46, 1.75), "snowman": (0.56, 0.50, 2.4), "potato": (0.48, 0.62, 2.1), "egg": (0.54, 0.60, 2.1)}
PAINT = ["fox", "sloth", "bear", "bunny", "bunny@deep", "cat", "lion", "skull", "love", "butterfly",
         *(n + deep for n in ("glam", "rosy", "bold", "smoky", "sunkissed", "groomed", "stubble") for deep in ("", "@deep"))]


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


out = {"paint": {n: f"paint-{n}.webp" for n in PAINT}, "ears": {}, "props": {}, "fruit": {}}
for name in PROPS:
    info = json.load(open(os.path.join(SRC, name + ".json")))
    row = save(Image.open(os.path.join(SRC, name + ".png")).convert("RGBA"), f"prop-{name}")
    bx, by = row["box"][:2]
    ex, ey = half(info["eyes"])
    row.update(eyes=[round(ex - bx, 1), round(ey - by, 1)], gap=round(info["gap"] / HALF, 1))
    out["props"][name] = row
for name, (down, fit, tall) in FRUIT.items():
    # fruit_model.py's pictures: <name>+yaw+nod.png. "turns" are the level ones, "nods" the ones bent forward or back
    shots = {}
    for p in glob.glob(os.path.join(SRC, f"{name}[+-]??[+-]??.png")):
        tail = os.path.basename(p)[len(name):-4]
        shots[int(tail[:3]), int(tail[3:])] = Image.open(p).convert("RGBA")
    if (0, 0) not in shots:
        print("no pictures of", name)
        continue
    boxes = [im.getchannel("A").point(lambda v: 255 if v > 3 else 0).getbbox() for im in shots.values()]
    box = (min(b[0] for b in boxes) - 2, min(b[1] for b in boxes) - 2, max(b[2] for b in boxes) + 2, max(b[3] for b in boxes) + 2)
    row = {"turns": {}, "nods": {}, "box": [box[2] - box[0], box[3] - box[1]], "fit": fit, "tall": tall}
    for (yaw, nod), im in sorted(shots.items()):
        file = f"fruit-{name}{yaw:+03d}{nod:+03d}.webp"
        im.crop(box).save(os.path.join(OUT, file), "WEBP", quality=70, method=6)  # 14% smaller than 80, no change to see
        (row["nods"].setdefault(str(-nod), {}) if nod else row["turns"])[str(yaw)] = file  # "nods": degrees bent forward
    turns = {0: shots[0, 0]}
    ahead = np.asarray(turns[0].crop(box))
    solid = ahead[..., 3] > 128
    rows = np.where(solid.any(1))[0]
    y = int(rows[0] + (rows[-1] - rows[0]) * down)
    across = np.where(solid[y])[0]
    x, body = float(across[0] + across[-1]) / 2, float(across[-1] - across[0])
    near = ahead[int(y - body * .25):int(y + body * .25), int(x - body * .3):int(x + body * .3), :3].reshape(-1, 3)
    row.update(face=[round(x, 1), y], body=round(body, 1), skin="#%02x%02x%02x" % tuple(int(v) for v in np.median(near, 0)))
    out["fruit"][name] = row
json.dump(out, open(os.path.join(OUT, "faces.json"), "w"), indent=1)
print(sum(os.path.getsize(os.path.join(OUT, f)) for f in os.listdir(OUT)) // 1024, "KB in", OUT)
