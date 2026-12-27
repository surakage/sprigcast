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


bare = np.asarray(Image.open(os.path.join(SRC, "bare.png")).convert("RGB")).astype(np.float32)
bare_mesh = np.array(points["bare"], np.float32)
plain = flat(bare, bare_mesh)
info = json.load(open(os.path.join(OUT, "faces.json")))
for name in (*WHOLE, *PART, *HAIR):
    path = os.path.join(SRC, f"f-{name}.png")
    if os.environ.get("ONLY") and name not in os.environ["ONLY"].split(","):
        continue
    if not os.path.exists(path):
        print("no picture of", name)
        continue
    worn = flat(np.asarray(Image.open(path).convert("RGB")).astype(np.float32), np.array(points.get(f"f-{name}") or points["bare"], np.float32))
    alpha = shape(OVAL, .97, soft=7)
    alpha *= 1 - shape(LE, 1.3, 1.5) - shape(RE, 1.3, 1.5)  # the streamer's own eyes
    alpha *= 1 - shape(LIPS, 1.06, 1.1)                       # ...and lips
    if name in PART:
        changed = np.abs(worn - plain).max(2)
        alpha *= np.clip((cv2.GaussianBlur(changed, (0, 0), 2.5) - 22) / 26, 0, 1)
        # ...and only round the eyes, where the wings are: lower down, skin that merely changed its shade isn't paint
        alpha *= np.clip(shape(LE, 5.4, 9.0, soft=8) + shape(RE, 5.4, 9.0, soft=8), 0, 1)
    if name in HAIR:
        picture = np.asarray(Image.open(path).convert("RGB")).astype(np.float32)
        mesh = np.array(points.get(f"f-{name}") or points["bare"], np.float32)
        darker = cv2.GaussianBlur(plain.mean(2) - worn.mean(2), (0, 0), 1.5)
        alpha = shape(OVAL, 1.0, soft=3) * np.clip((darker - 18) / 30, 0, 1)
        alpha *= 1 - shape(LIPS, 0.98, 0.9, soft=1.5)  # the streamer's own lips, in the hair
        alpha[:int(on_map[1][1])] = 0  # nothing above the tip of the nose: a shadow there isn't hair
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
            yy, xx = np.mgrid[0:h, 0:w]
            hang *= np.clip((yy - (chin[1] - tall * 0.3)) / 12, 0, 1)                   # from the jaw down...
            hang *= np.clip(1 - (np.abs(xx - chin[0]) - jaw * 0.62) / 14, 0, 1)         # ...no wider than the jaw
            ys, xs = np.nonzero(hang > 0.04)
            x0, y0, x1, y1 = xs.min(), ys.min(), xs.max() + 1, ys.max() + 1
            cut = np.dstack([picture, hang * 255])[y0:y1, x0:x1].clip(0, 255).astype(np.uint8)
            Image.fromarray(cut, "RGBA").save(os.path.join(OUT, f"prop-{name}.webp"), "WEBP", quality=88, method=6)
            info["props"][name] = {"file": f"prop-{name}.webp", "box": [int(x0), int(y0), int(x1 - x0), int(y1 - y0)],
                                   "chin": [round(float(chin[0] - x0), 1), round(float(chin[1] - y0), 1)], "jaw": round(jaw, 1),
                                   "wide": round(float(np.linalg.norm(mesh[454] - mesh[234])), 1)}
    Image.fromarray(np.dstack([worn, np.clip(alpha, 0, 1) * 255]).clip(0, 255).astype(np.uint8), "RGBA").save(
        os.path.join(OUT, f"paint-{name}.webp"), "WEBP", quality=88, method=6)
    info["paint"][name] = f"paint-{name}.webp"
json.dump(info, open(os.path.join(OUT, "faces.json"), "w"), indent=1)
