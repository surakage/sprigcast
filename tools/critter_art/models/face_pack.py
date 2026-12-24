"""Packs Critter Faces' pictures for the plugin (src/sprigcast/store/critter_faces.py):

    ASSETS=1 python face_filters.py <rendered> sloth bunny fox flowers glasses hearts mushroom mask sparkle
    ASSETS=1 BARE=1 REAL=1 python face_fruit.py <rendered> 0 tomato banana strawberry pineapple carrot broccoli
    python face_paint.py canonical_face_model.obj <assets>
    python face_pack.py <rendered> <src/sprigcast/store/assets/critter_faces>

Every picture is halved (512 px), cut to what's drawn and saved as webp. faces.json says where each sits:
    ears   the ears that grow from the top of the head (bunny, fox, sloth, bear): "pivot" where each grows from, in the
           picture's own pixels, and which side
    props  pictures worn at the eyes (glasses, hearts, the crown, the toadstool, the leaf mask, sparkles): where the
           stand-in's eyes were (their middle and gap), in the picture's own pixels
    fruit  the real-looking fruit and vegetables the streamer becomes (no eyes or mouth: theirs go on it), with the
           colour their skin takes round their own eyes and mouth
    paint  the face paint on the face map (face_paint.py)"""
import json, os, sys
from PIL import Image, ImageDraw

SRC, OUT = sys.argv[1], sys.argv[2]
os.makedirs(OUT, exist_ok=True)
HALF = 2
EARS = {"bunny": "bunny", "fox": "fox", "sloth": "sloth"}
PROPS = ["flowers", "glasses", "hearts", "mushroom", "mask", "sparkle"]
FRUIT = {"tomato": "#e2483a", "banana": "#f6d65c", "strawberry": "#e23646", "pineapple": "#ecb23c",
         "carrot": "#f08028", "broccoli": "#60a046"}
PAINT = ["fox", "sloth", "bear", "bunny", "bunny@deep"]


def save(im, name):
    """Halved and cut to what's drawn: {"file", "box": x, y, w, h in the halved picture before the cut}."""
    im = im.resize((im.width // HALF, im.height // HALF), Image.LANCZOS)
    box = im.getchannel("A").point(lambda v: 255 if v > 3 else 0).getbbox() or (0, 0, 1, 1)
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
        row = save(Image.open(os.path.join(SRC, f"{stem}-ear{i}.png")).convert("RGBA"), f"ear-{name}-{i}")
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
for name, colour in FRUIT.items():
    row = save(Image.open(os.path.join(SRC, name + ".png")).convert("RGBA"), f"fruit-{name}")
    row["skin"] = colour
    out["fruit"][name] = row
json.dump(out, open(os.path.join(OUT, "faces.json"), "w"), indent=1)
print(sum(os.path.getsize(os.path.join(OUT, f)) for f in os.listdir(OUT)) // 1024, "KB in", OUT)
