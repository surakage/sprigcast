"""The made-up person in Critter Faces' gallery and Preview while there's no camera (user 2026-12-24: "generate real
individual for the preview").

    python face_person.py canonical_face_model.obj <person.png> <mesh.json> <src/.../assets/critter_faces>

<person.png>: a webcam picture of somebody who doesn't exist, made on our own computers with FLUX.2 [klein] 4B (its
weights are Apache 2.0, its pictures may be used freely). <mesh.json>: their 468 face points in the picture's pixels.
Run it after face_paint.py and face_pack.py: it wears the paint they made, in the light on the person's own face.

faces.json's "stand_in": "size" and "file" (the picture), "wearing" (what each face paint and beauty look changes,
cut out, and where it goes: "at"), "parts" (their eyes, brows and mouth as they go on each fruit), and where the eyes,
mouth, chin and top of the forehead are."""
import json, os, sys
import cv2
import numpy as np
from PIL import Image

OBJ, PHOTO, MESH, OUT = sys.argv[1:5]
LE = [33, 7, 163, 144, 145, 153, 154, 155, 133, 173, 157, 158, 159, 160, 161, 246]
RE = [263, 249, 390, 373, 374, 380, 381, 382, 362, 398, 384, 385, 386, 387, 388, 466]
LB, RB = [70, 63, 105, 66, 107, 55, 65, 52, 53, 46], [300, 293, 334, 296, 336, 285, 295, 282, 283, 276]
LIPS = [61, 146, 91, 181, 84, 17, 314, 405, 321, 375, 291, 409, 270, 269, 267, 0, 37, 39, 40, 185]
OVAL = [10, 338, 297, 332, 284, 251, 389, 356, 454, 323, 361, 288, 397, 365, 379, 378, 400, 377, 152, 148, 176, 149, 150,
        136, 172, 58, 132, 93, 234, 127, 162, 21, 54, 103, 67, 109]
photo = np.asarray(Image.open(PHOTO).convert("RGB")).copy()
H, W = photo.shape[:2]
mesh = np.array(json.load(open(MESH)), np.float32)
p = mesh[:, :2]
eyes = np.array([p[LE].mean(0), p[RE].mean(0)])
gap = float(np.linalg.norm(eyes[1] - eyes[0]))
light = cv2.GaussianBlur(cv2.cvtColor(photo, cv2.COLOR_RGB2GRAY).astype(np.float32), (0, 0), gap * .03)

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


def mask(shapes, soft):
    a = np.zeros((H, W), np.uint8)
    for q in shapes:
        cv2.fillPoly(a, [np.round(np.asarray(q) * 16).astype(np.int32)], 255, cv2.LINE_AA, 4)
    return cv2.GaussianBlur(a, (0, 0), soft).astype(np.float32) / 255


def grow(q, k, ky=None):
    c = q.mean(0)
    return c + (q - c) * (k, ky or k)


def painted(file):
    """The face paint over the mesh, far triangles first, with the light and shadow of the face under it."""
    tex = np.asarray(Image.open(os.path.join(OUT, file)).convert("RGBA")).astype(np.float32)
    tex[..., :3] *= tex[..., 3:] / 255
    n, out = tex.shape[0], np.zeros((H, W, 4), np.float32)
    for tri in sorted(tris, key=lambda t: -mesh[t, 2].mean()):
        to, of = p[tri], uv[tri] * (n - 1)
        (ax, ay), (bx, by) = to[1] - to[0], to[2] - to[0]
        if ax * by - ay * bx >= 0:  # its back
            continue
        x0, y0 = np.floor(to.min(0)).astype(int) - 1
        x1, y1 = np.ceil(to.max(0)).astype(int) + 2
        m = cv2.getAffineTransform(of.astype(np.float32), (to - (x0, y0)).astype(np.float32))
        part = cv2.warpAffine(tex, m, (int(x1 - x0), int(y1 - y0)), flags=cv2.INTER_AREA)
        k = np.zeros(part.shape[:2], np.uint8)
        cv2.fillConvexPoly(k, np.round((to - (x0, y0)) * 16).astype(np.int32), 1, cv2.LINE_8, 4)
        k = cv2.dilate(k, np.ones((2, 2), np.uint8)).astype(bool)
        out[y0:y1, x0:x1][k] = part[k]
    alpha = out[..., 3:] / 255
    rgb = out[..., :3] / np.maximum(alpha, .004)
    face = mask([p[OVAL]], 1) > .5
    rgb *= (np.clip(light / np.median(light[face]), .55, 1.3) ** .55)[..., None]
    return np.dstack([rgb, alpha * 255])


def save(a, file, quality=84):
    im = Image.fromarray(np.clip(a, 0, 255).astype(np.uint8), "RGBA")
    box = im.getchannel("A").point(lambda v: 255 if v > 3 else 0).getbbox()
    im.crop(box).save(os.path.join(OUT, file), "WEBP", quality=quality, method=6)
    return {"file": file, "at": [box[0], box[1]]}


def touched(look):
    """The beauty looks as the engine does them: even skin that keeps its own colour and pores, clearer eyes, less shade
    under them and a little glow (Glam's makeup is face paint, over this)."""
    a = photo.astype(np.float32)
    keep = [grow(p[LE], 1.25, 1.7), grow(p[RE], 1.25, 1.7), grow(p[LB], 1.1, 1.4), grow(p[RB], 1.1, 1.4), grow(p[LIPS], 1.08, 1.15)]
    skin = mask([p[OVAL]], gap * .05) * (1 - mask(keep, gap * .03))
    r = gap * .055
    even = cv2.bilateralFilter(cv2.bilateralFilter(photo, 0, 26, r * 1.3), 0, 20, r).astype(np.float32)
    even += (a - cv2.GaussianBlur(a, (0, 0), max(.8, gap * .008))) * .6
    out = a + (even - a) * (skin * .85)[..., None]
    if look != "soft":
        e = mask([p[LE], p[RE]], gap * .012)[..., None]
        out = out * (1 - e) + np.clip(out * 1.25 + 5, 0, 255) * e
        under = mask([p[LE] + (0, gap * .17), p[RE] + (0, gap * .17)], gap * .05) * skin
        out *= 1 + .1 * under[..., None]
        yy, xx = np.mgrid[:H, :W]
        for i, wide in ((50, .17), (280, .17), (4, .07), (151, .07)):
            out *= 1 + (.12 * np.exp(-((xx - p[i, 0]) / (gap * wide)) ** 2 - ((yy - p[i, 1]) / (gap * .09)) ** 2) * skin)[..., None]
    return np.dstack([out, mask([grow(p[OVAL], .99)], gap * .03) * 255])


info = json.load(open(os.path.join(OUT, "faces.json")))
for old in os.listdir(OUT):
    if old.startswith("stand-in"):
        os.remove(os.path.join(OUT, old))
Image.fromarray(photo).save(os.path.join(OUT, "stand-in.webp"), "WEBP", quality=82, method=6)
stand = {"size": [W, H], "file": "stand-in.webp", "wearing": {}, "parts": {}}
skin = float(np.median(light[mask([p[OVAL]], 1) > .5])) / 255
for name, file in info["paint"].items():
    if "@" not in name:
        stand["wearing"][name] = save(painted(info["paint"].get(name + "@deep", file) if skin < .36 else file), f"stand-in-{name}.webp")
for look in ("soft", "fresh"):
    stand["wearing"][look] = save(touched(look), f"stand-in-{look}.webp")


def shaped(name):
    """The face shapes (Big Eyes, Tiny Face, Wide Grin) as the engine's face warp makes them: the same moves as
    critter_faces.shaped, and the picture round the face stretched to join up."""
    from scipy.spatial import Delaunay
    moved = p.copy()

    def swell(middle, reach, by):
        away = p - middle
        near = np.clip(1 - (np.linalg.norm(away, axis=1) / reach) ** 2, 0, 1) ** 2
        moved[:] = moved + away * (by * near)[:, None]

    if name == "bigeyes":
        for eye in (LE, RE):
            swell(p[eye].mean(0), gap * .62, .42)
    elif name == "tiny":
        middle = p[[4, 168, 0]].mean(0)
        moved[:] = middle + (p - middle) * .8
    elif name == "grin":
        up = (p[10] - p[152]) / np.linalg.norm(p[10] - p[152])
        for corner, other in ((61, 291), (291, 61)):
            out = (p[corner] - p[other]) / np.linalg.norm(p[corner] - p[other])
            near = np.clip(1 - (np.linalg.norm(p - p[corner], axis=1) / (gap * .62)) ** 2, 0, 1) ** 2
            moved[:] = moved + (out * gap * .2 + up * gap * .11) * near[:, None]
    ring = grow(p[OVAL], 1.45)  # what stays put round the face
    was, now = np.vstack([p, ring]).astype(np.float32), np.vstack([moved, ring]).astype(np.float32)
    out = photo.astype(np.float32).copy()
    for tri in Delaunay(now).simplices:
        to, of = now[tri], was[tri]
        x0, y0 = np.maximum(np.floor(to.min(0)).astype(int) - 1, 0)
        x1, y1 = np.minimum(np.ceil(to.max(0)).astype(int) + 2, (W, H))
        if x1 <= x0 or y1 <= y0:
            continue
        m = cv2.getAffineTransform(of.astype(np.float32), (to - (x0, y0)).astype(np.float32))
        part = cv2.warpAffine(photo, m, (int(x1 - x0), int(y1 - y0)), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)
        k = np.zeros(part.shape[:2], np.uint8)
        cv2.fillConvexPoly(k, np.round((to - (x0, y0)) * 16).astype(np.int32), 1, cv2.LINE_8, 4)
        out[y0:y1, x0:x1][k > 0] = part[k > 0]
    return np.dstack([out, mask([grow(ring, .97)], gap * .04) * 255])


for name in ("bigeyes", "tiny", "grin"):
    stand["wearing"][name] = save(shaped(name), f"stand-in-{name}.webp")

# their eyes, brows and mouth on each fruit: the skin round them in the fruit's colour, with soft edges
mid = (eyes.mean(0) + p[LIPS].mean(0)) / 2
shapes = [grow(np.concatenate([p[LE], p[LB]])[cv2.convexHull(np.concatenate([p[LE], p[LB]]), returnPoints=False)[:, 0]], 1.12),
          grow(np.concatenate([p[RE], p[RB]])[cv2.convexHull(np.concatenate([p[RE], p[RB]]), returnPoints=False)[:, 0]], 1.12),
          grow(p[LIPS], 1.15, 1.3)]
edge = mask(shapes, gap * .05)
own = np.clip(mask([grow(p[LE], 1.1), grow(p[RE], 1.1), p[LIPS]], gap * .03) + mask([p[LB], p[RB]], gap * .02), 0, 1)[..., None]
shade = np.clip(light / np.median(light[edge > .5]), .55, 1.2)[..., None] ** .5
for fruit, row in info["fruit"].items():
    tint = np.array([int(row["skin"][i:i + 2], 16) for i in (1, 3, 5)], np.float32)
    got = save(np.dstack([photo * own + tint * shade * (1 - own), edge * 255]), f"stand-in-on-{fruit}.webp")
    stand["parts"][fruit] = {"file": got["file"], "middle": [round(float(mid[i]) - got["at"][i], 1) for i in (0, 1)]}


def spot(q):
    return [round(float(q[0]), 1), round(float(q[1]), 1)]


stand.update(gap=round(gap, 1), eyes=[spot(eyes[0]), spot(eyes[1])], top=spot(p[10]), chin=spot(p[152]), mouth=spot(p[LIPS].mean(0)),
             skin=round(skin, 2))
info["stand_in"] = stand
json.dump(info, open(os.path.join(OUT, "faces.json"), "w"), indent=1)
