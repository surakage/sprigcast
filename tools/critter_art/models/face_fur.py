"""Critter Faces' animal faces and painted faces, from pictures: real fur and real face paint in place of flat
colour (user 2026-12-24: the drawn ones don't look like the actual thing).

    python face_fur.py canonical_face_model.obj <pictures> <src/sprigcast/store/assets/critter_faces>

<pictures>/bare.png: a made-up person's face, close up (768 px); <pictures>/f-<name>.png: the same face in fur or
paint, same place and size (FLUX.2 [klein] 4B on our own computers, given bare.png to change; Apache 2.0 weights, its
pictures may be used freely); <pictures>/faces.json: the 468 face points of each ({"bare": [...], "f-fox": [...]}; a
picture the finder can't read uses bare's). Each is pulled off the face onto the face map (the other way round from
how the engine puts it on), so it fits every face. The eyes and lips stay clear for the streamer's own, and the edge
fades into the face. PART: paint that covers only some of the face keeps only what it changed."""
import json, os, sys
import cv2
import numpy as np
from PIL import Image

OBJ, SRC, OUT = sys.argv[1:4]
PX = 512
WHOLE = ("fox", "bear", "sloth", "cat", "lion", "skull")
PART = ("butterfly",)
# hair on the face (user 2026-12-27, the first real camera test: "the beard is just a pic placed over my face it does not
# lock to my mouth and move with it"): only the hair is kept, wherever it darkened the bare face; what hangs below the
# chin is cut out as a picture of its own, hung from the chin (prop "<name>": chin, jaw, wide)
HAIR = ("beard", "stache")
HANGS = ("beard",)
LE = [33, 7, 163, 144, 145, 153, 154, 155, 133, 173, 157, 158, 159, 160, 161, 246]
RE = [263, 249, 390, 373, 374, 380, 381, 382, 362, 398, 384, 385, 386, 387, 388, 466]
LIPS = [61, 146, 91, 181, 84, 17, 314, 405, 321, 375, 291, 409, 270, 269, 267, 0, 37, 39, 40, 185]
OVAL = [10, 338, 297, 332, 284, 251, 389, 356, 454, 323, 361, 288, 397, 365, 379, 378, 400, 377, 152, 148, 176, 149, 150,
        136, 172, 58, 132, 93, 234, 127, 162, 21, 54, 103, 67, 109]
uv, tris, seen = np.zeros((468, 2), np.float32), [], []
for line in open(OBJ):
    if line.startswith("vt "):
        u, v = map(float, line.split()[1:3])
        seen.append((u, 1 - v))
    elif line.startswith("f "):
        corners = [tuple(int(x) - 1 for x in c.split("/")[:2]) for c in line.split()[1:4]]
        tris.append([c[0] for c in corners])
        for at, t in corners:
            uv[at] = seen[t]
on_map = uv * (PX - 1)
points = json.load(open(os.path.join(SRC, "faces.json")))


def flat(picture, mesh):
    """The face in a picture, laid out on the face map."""
    out = np.zeros((PX, PX, 3), np.float32)
    for tri in tris:
        to, of = on_map[tri], mesh[tri, :2].astype(np.float32)
        x0, y0 = np.floor(to.min(0)).astype(int) - 1
        x1, y1 = np.ceil(to.max(0)).astype(int) + 2
        x0, y0 = max(x0, 0), max(y0, 0)
        m = cv2.getAffineTransform(of, (to - (x0, y0)).astype(np.float32))
        part = cv2.warpAffine(picture, m, (int(x1 - x0), int(y1 - y0)), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)
        k = np.zeros(part.shape[:2], np.uint8)
        cv2.fillConvexPoly(k, np.round((to - (x0, y0)) * 16).astype(np.int32), 1, cv2.LINE_8, 4)
        k = cv2.dilate(k, np.ones((2, 2), np.uint8)).astype(bool)
        out[y0:y0 + part.shape[0], x0:x0 + part.shape[1]][k[:PX - y0, :PX - x0]] = part[:PX - y0, :PX - x0][k[:PX - y0, :PX - x0]]
    return out


def shape(ids, k=1.0, ky=None, soft=2.0):
    q = on_map[ids]
    q = q.mean(0) + (q - q.mean(0)) * (k, ky or k)
    a = np.zeros((PX, PX), np.uint8)
    cv2.fillPoly(a, [np.round(q * 16).astype(np.int32)], 255, cv2.LINE_AA, 4)
    return cv2.GaussianBlur(a, (0, 0), soft).astype(np.float32) / 255


def grown(picture, mesh):
    """A full beard laid out on the face map itself: the same on both sides, and as dense at the ears as on the chin.
    Pulled off a picture taken from the front, the cheeks (seen edge-on there) came out as smeared streaks, with holes
    and a straight edge at the side of the face (the user, 2026-12-27: "still not sitting neatly"). So only the hair
    is taken from the picture, from under the chin where it's thick and seen straight on, and the beard's shape is
    drawn: from the sideburns down under the cheeks to the corners of the mouth, the mustache, the jaw and the chin,
    with a wispy edge. -> (colour, alpha) on the face map."""
    rng = np.random.default_rng(7)
    chin, tall = mesh[152, :2], float(np.linalg.norm(mesh[152, :2] - mesh[10, :2]))
    x0, x1 = int(chin[0] - tall * 0.13), int(chin[0] + tall * 0.13)
    y0, y1 = int(chin[1] + tall * 0.02), int(chin[1] + tall * 0.15)
    patch = picture[y0:y1, x0:x1]
    dark = float(np.median(patch.mean(2)))
    patch = patch * np.minimum(1.0, dark * 2.3 / np.maximum(patch.mean(2), 1.0))[..., None]  # no skin between the hairs
    patch = cv2.resize(patch, None, fx=0.62, fy=0.62, interpolation=cv2.INTER_AREA)  # (the map is smaller than the picture's face)
    level = cv2.GaussianBlur(patch, (0, 0), 14)
    patch = np.clip(patch - level + level.mean((0, 1)), 0, 255)  # evenly lit, so the tiles don't show
    row = np.hstack([patch, patch[:, ::-1]])
    tile = np.vstack([row, row[::-1]])
    reps = (PX // tile.shape[0] + 2, PX // tile.shape[1] + 2)
    hair = np.tile(tile, (*reps, 1))[:PX, :PX]
    left = hair[:, :PX // 2]
    hair = np.hstack([left, left[:, ::-1]])  # the same on both sides
    # the shape, left half then mirrored: under the line from the sideburn (by the ear) down under the cheek and up to
    # the nose's base, inside the face's edge
    m = on_map
    ear, cheek, corner, base, nostril = m[234], m[205], m[61], m[2], m[98]
    line = np.array([(ear[0] - 6, (ear[1] + m[132][1]) / 2 - 8), (ear[0] + 16, (ear[1] + m[132][1]) / 2 + 4),
                     (cheek[0] - 10, cheek[1] + (corner[1] - cheek[1]) * 0.55), (cheek[0] + 22, corner[1] - 20),
                     (nostril[0] - 16, base[1] + 9), (nostril[0], base[1] - 1), (PX / 2, base[1] - 2)], np.float32)
    xs = np.arange(PX // 2 + 1, dtype=np.float32)
    top = np.interp(xs, line[:, 0], line[:, 1])
    top = cv2.GaussianBlur(top[None, :], (0, 0), 5)[0]
    rows = np.arange(PX, dtype=np.float32)[:, None]
    grain = cv2.GaussianBlur(rng.normal(0, 1, (PX, PX)).astype(np.float32), (0, 0), sigmaX=1.0, sigmaY=2.2)  # wisps along the edge
    grain *= 4.5 / max(1e-6, float(grain.std()))
    half = np.clip((rows - top[None, :PX // 2] + grain[:, :PX // 2]) / 11, 0, 1)
    alpha = np.hstack([half, half[:, ::-1]])
    alpha *= shape(OVAL, 0.985, soft=5)
    alpha *= 1 - shape(LIPS, 1.0, 0.96, soft=1.5)
    return hair, np.clip(alpha, 0, 1)


def hair_only(picture, alpha):
    """The picture with everything that isn't solid hair given the colour of the hair near it."""
    solid = (alpha > 0.8).astype(np.float32)
    if solid.sum() < 16:
        return picture
    near = cv2.GaussianBlur(picture * solid[..., None], (0, 0), 6) / np.maximum(cv2.GaussianBlur(solid, (0, 0), 6), 1e-3)[..., None]
    far = cv2.GaussianBlur(solid, (0, 0), 6) < 0.02
    near[far] = (picture * solid[..., None]).sum((0, 1)) / solid.sum()
    # (hair is darker than what shows between it: never lighter than the hair near it)
    keep = np.clip((alpha - 0.55) / 0.3, 0, 1)[..., None]
    return np.minimum(picture, near * 1.25) * keep + np.minimum(picture, near) * (1 - keep)


bare = np.asarray(Image.open(os.path.join(SRC, "bare.png")).convert("RGB")).astype(np.float32)
bare_mesh = np.array(points["bare"], np.float32)
plain = flat(bare, bare_mesh)
def wings_only(colour, alpha):
    """1 on the two painted wings, 0 on what else changed: the made-up person's skin and nostrils came along between
    them, a tan patch on light skin and a pale one on dark. Skin is yellower than it is blue; the wings never are."""
    rgb = cv2.GaussianBlur(colour.astype(np.float32), (0, 0), 1.0)
    skin = np.clip((rgb[..., 1] - rgb[..., 2] - 2) / 8, 0, 1) * np.clip((rgb.max(2) - 45) / 30, 0, 1)
    paint = alpha * (1 - skin)
    # thin leftovers go (an opening), then only the two biggest pieces stay
    solid = cv2.morphologyEx((paint > 0.35).astype(np.uint8), cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (9, 9)))
    count, pieces, stats, _ = cv2.connectedComponentsWithStats(solid)
    big = sorted(range(1, count), key=lambda i: -stats[i, cv2.CC_STAT_AREA])[:2]
    near = cv2.dilate(np.isin(pieces, big).astype(np.uint8), np.ones((5, 5), np.uint8)).astype(np.float32)
    return cv2.GaussianBlur(near, (0, 0), 1.0) * (1 - skin)


info = json.load(open(os.path.join(OUT, "faces.json")))
FURRY = ("sloth", "bear", "fox", "cat", "lion")
for name in (*WHOLE, *PART, *HAIR):
    path = os.path.join(SRC, f"f-{name}.png")
    if os.environ.get("ONLY") and name not in os.environ["ONLY"].split(","):
        continue
    if not os.path.exists(path):
        print("no picture of", name)
        continue
    worn = flat(np.asarray(Image.open(path).convert("RGB")).astype(np.float32), np.array(points.get(f"f-{name}") or points["bare"], np.float32))
    alpha = shape(OVAL, .97, soft=7)
    if name in FURRY:  # fur ends in wisps that thin out into the skin: a clean oval edge read as a mask stuck on (user
        # 2026-12-27: "sit weird on my face and does not wrap or form to the face")
        wisps = cv2.GaussianBlur(np.random.default_rng(11).normal(0, 1, (PX, PX)).astype(np.float32), (0, 0), 1.3)
        wisps /= max(1e-6, float(wisps.std()))
        inside = shape(OVAL, .9, soft=13)  # 1 well inside, falling to 0 at the face's edge
        alpha = np.minimum(alpha, np.clip((inside - 0.3 + wisps * 0.16) / 0.3, 0, 1))
    alpha *= 1 - shape(LE, 1.3, 1.5) - shape(RE, 1.3, 1.5)  # the streamer's own eyes
    alpha *= 1 - shape(LIPS, 1.06, 1.1)                       # ...and lips
    if name in PART:
        changed = np.abs(worn - plain).max(2)
        alpha *= np.clip((cv2.GaussianBlur(changed, (0, 0), 2.5) - 22) / 26, 0, 1)
        # ...and only round the eyes, where the wings are: lower down, skin that merely changed its shade isn't paint
        alpha *= np.clip(shape(LE, 5.4, 9.0, soft=8) + shape(RE, 5.4, 9.0, soft=8), 0, 1)
        alpha *= wings_only(worn, alpha)
    if name in HAIR:
        picture = np.asarray(Image.open(path).convert("RGB")).astype(np.float32)
        mesh = np.array(points.get(f"f-{name}") or points["bare"], np.float32)
        darker = cv2.GaussianBlur(plain.mean(2) - worn.mean(2), (0, 0), 1.5)
        alpha = shape(OVAL, 0.98, soft=6) * np.clip((darker - 18) / 30, 0, 1)
        alpha *= 1 - shape(LIPS, 0.98, 0.9, soft=1.5)  # the streamer's own lips, in the hair
        # nothing above the eyes' lower lids, fading in below them: a shadow up there isn't hair (never a straight cut:
        # one at the nose's tip left a flat-topped block across the cheeks)
        rows = np.arange(PX, dtype=np.float32)[:, None]
        alpha *= np.clip((rows - on_map[[145, 374], 1].mean() - 14) / 26, 0, 1)
        # Only hair's own colour is kept. Between the hairs at its edge the picture shows the made-up person's skin,
        # which on a darker face was a pale speckled fringe (the user, 2026-12-27: "still not sitting neatly"): there
        # the colour of the hair nearby is used, and the edge fades out softly instead of ending in a line.
        worn = hair_only(worn, alpha)
        solid = alpha > 0.8
        if solid.any():  # ...and only what is as dark as the hair: a nostril's shadow or a shifted lip isn't
            dark = float(np.median(worn.mean(2)[solid]))
            alpha *= np.clip((dark * 1.9 + 25 - cv2.GaussianBlur(worn.mean(2), (0, 0), 1.0)) / 30, 0, 1)
        alpha = np.minimum(alpha, cv2.GaussianBlur(alpha, (0, 0), 2.2) * 1.15)
        if name in HANGS:
            worn, alpha = grown(picture, mesh)
        info["props"].pop(name, None)
        info["props"].pop(f"{name}-nose", None)
        if name in HANGS:
            h, w = picture.shape[:2]
            off = np.abs(picture - bare).max(2)
            face = np.zeros((h, w), np.uint8)
            oval = mesh[OVAL, :2]
            cv2.fillPoly(face, [np.round((oval.mean(0) + (oval - oval.mean(0)) * 0.93) * 16).astype(np.int32)], 255, cv2.LINE_AA, 4)
            chin, tall = mesh[152, :2], float(np.linalg.norm(mesh[152, :2] - mesh[10, :2]))
            jaw = float(np.linalg.norm(mesh[397, :2] - mesh[172, :2]))
            hang = np.clip((cv2.GaussianBlur(off, (0, 0), 2) - 26) / 30, 0, 1) * (1 - cv2.GaussianBlur(face, (0, 0), 6) / 255.0)
            # ...and only what is as dark as hair: the neck and collar behind it changed a little too, and came along
            # as a pale fringe round the beard
            core = np.clip((cv2.GaussianBlur(off, (0, 0), 2) - 60) / 30, 0, 1) * (1 - face / 255.0) > 0.9
            dark = float(np.median(picture.mean(2)[core])) if core.any() else 70.0
            hang *= np.clip((dark * 1.9 + 25 - cv2.GaussianBlur(picture.mean(2), (0, 0), 1.2)) / 30, 0, 1)
            hang = np.minimum(hang, cv2.GaussianBlur(hang, (0, 0), 2.0) * 1.2)
            yy, xx = np.mgrid[0:h, 0:w]
            hang *= np.clip((yy - (chin[1] - tall * 0.3)) / 12, 0, 1)                   # from the jaw down...
            hang *= np.clip(1 - (np.abs(xx - chin[0]) - jaw * 0.62) / 14, 0, 1)         # ...no wider than the jaw
            ys, xs = np.nonzero(hang > 0.04)
            x0, y0, x1, y1 = xs.min(), ys.min(), xs.max() + 1, ys.max() + 1
            cut = np.dstack([hair_only(picture, hang), hang * 255])[y0:y1, x0:x1].clip(0, 255).astype(np.uint8)
            Image.fromarray(cut, "RGBA").save(os.path.join(OUT, f"prop-{name}.webp"), "WEBP", quality=88, method=6)
            info["props"][name] = {"file": f"prop-{name}.webp", "box": [int(x0), int(y0), int(x1 - x0), int(y1 - y0)],
                                   "chin": [round(float(chin[0] - x0), 1), round(float(chin[1] - y0), 1)], "jaw": round(jaw, 1),
                                   "wide": round(float(np.linalg.norm(mesh[454] - mesh[234])), 1)}
    Image.fromarray(np.dstack([worn, np.clip(alpha, 0, 1) * 255]).clip(0, 255).astype(np.uint8), "RGBA").save(
        os.path.join(OUT, f"paint-{name}.webp"), "WEBP", quality=88, method=6)
    info["paint"][name] = f"paint-{name}.webp"
# What's worn on the face (user 2026-12-27: "a lot of the filters sit weird on my face and does not wrap or form to the
# face"): glasses and a mask were flat pictures put on at the eyes, so on a turned or tilted head they stayed flat. Laid
# out on the face map instead they are stretched over the face like the paint: they turn, tilt and nod with it.
ON_FACE = ("shades", "glasses", "hearts", "mask")
ONLY = [n for n in os.environ.get("ONLY", "").split(",") if n]
eye_a, eye_b = (on_map[33] + on_map[133]) / 2, (on_map[263] + on_map[362]) / 2
for name in ON_FACE:
    prop = info["props"].get(name)
    if (ONLY and name not in ONLY) or not prop or not os.path.exists(os.path.join(OUT, prop["file"])):
        continue
    worn = Image.open(os.path.join(OUT, prop["file"])).convert("RGBA")
    k = float(np.linalg.norm(eye_b - eye_a)) / prop["gap"]
    worn = worn.resize((max(1, round(worn.width * k)), max(1, round(worn.height * k))), Image.LANCZOS)
    laid = Image.new("RGBA", (PX, PX))
    at = (eye_a + eye_b) / 2 - np.array(prop["eyes"]) * k
    laid.alpha_composite(worn, (round(float(at[0])), round(float(at[1]))))
    laid.save(os.path.join(OUT, f"paint-{name}.webp"), "WEBP", quality=90, method=6)
    info["paint"][name] = f"paint-{name}.webp"  # (the flat picture stays: an engine that can't paint faces shows that)
json.dump(info, open(os.path.join(OUT, "faces.json"), "w"), indent=1)
