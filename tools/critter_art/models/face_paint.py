"""Critter Faces' face paint, drawn on the face map (user 2026-12-23: "this need a deep dive rework and research on
face filters"; the paint must line up with the streamer's real face and move with it).

    python face_paint.py <canonical_face_model.obj> <src/sprigcast/store/assets/critter_faces>

The face finder tracks 468 points on the face (MediaPipe's face mesh). Each point has a fixed spot on a flat face
map: canonical_face_model.obj from MediaPipe (mediapipe/modules/face_geometry/data, Apache License 2.0). This writes
mesh.json (each point's spot on the map, and the 898 triangles that join them) and paint-<filter>.webp: each
filter's paint on that map. The engine stretches each triangle of the map onto the same triangle of the real face,
so the paint sits on the streamer's own eyes, nose and mouth and bends when they talk.

Eyes and mouth stay clear (the streamer's own show), with an ink ring round the eyes so they read on every skin;
the paint's edge fades into the face. Lines on the skin (the Bunny's whiskers) come in two copies: dark for light
skin and cream for deep skin ("@deep"), picked from the skin the camera sees."""
import json, math, os, sys
import numpy as np
from PIL import Image, ImageDraw, ImageFilter

OBJ, OUT = sys.argv[1], sys.argv[2]
os.makedirs(OUT, exist_ok=True)
vt, tris = [], []
for row in open(OBJ):
    if row.startswith("vt "):
        u, v = map(float, row.split()[1:3]); vt.append((u, 1 - v))
    elif row.startswith("f "):
        tris.append([tuple(int(x) - 1 for x in p.split("/")[:2]) for p in row.split()[1:4]])
UV = np.zeros((468, 2), np.float32)
for t in tris:
    for vi, ti in t:
        UV[vi] = vt[ti]
TRI = [[p[0] for p in t] for t in tris]

OVAL = [10,338,297,332,284,251,389,356,454,323,361,288,397,365,379,378,400,377,152,148,176,149,150,136,172,58,132,93,234,127,162,21,54,103,67,109]
LEYE = [33,7,163,144,145,153,154,155,133,173,157,158,159,160,161,246]
REYE = [263,249,390,373,374,380,381,382,362,398,384,385,386,387,388,466]
LIPS = [61,146,91,181,84,17,314,405,321,375,291,409,270,269,267,0,37,39,40,185]
LBROW = [70,63,105,66,107,55,65,52,53,46]
RBROW = [300,293,334,296,336,285,295,282,283,276]

def grow(pts, k, about=None):
    pts = np.asarray(pts, np.float32); c = pts.mean(0) if about is None else np.asarray(about, np.float32)
    return c + (pts - c) * k

# ------------------------------------------------------------------ textures in UV space
TS = 1024
def uvp(i): return UV[i] * TS
def poly(d, ids, k=1.0, **kw):
    d.polygon([tuple(p) for p in grow([uvp(i) for i in ids], k)], **kw)
def ell(d, c, rx, ry, **kw):
    d.ellipse([c[0] - rx, c[1] - ry, c[0] + rx, c[1] + ry], **kw)

def texture(name, skin=0.4):
    """The face paint, drawn on the canonical face map (eyes and mouth left clear)."""
    im = Image.new("RGBA", (TS, TS), (0, 0, 0, 0)); d = ImageDraw.Draw(im)
    gap = np.linalg.norm(grow([uvp(i) for i in LEYE], 1).mean(0) - grow([uvp(i) for i in REYE], 1).mean(0))
    nose = uvp(1); lip = uvp(0); chin = uvp(152)
    if name == "fox":
        poly(d, OVAL, 1.0, fill="#e8742c")
        mz = (uvp(0) + uvp(17)) / 2
        ell(d, mz + (0, gap * .05), gap * .55, gap * .5, fill="#fbf6ee")                 # white muzzle
        for s, ch in ((-1, 50), (1, 280)):                                               # white cheek fans
            c = uvp(ch); d.polygon([tuple(c + (s * gap * .5, gap * .05)), tuple(mz + (s * gap * .15, -gap * .1)), tuple(mz + (s * gap * .3, gap * .45))], fill="#fbf6ee")
        for s, eye in ((-1, LEYE), (1, REYE)):                                           # dark wings out from the eyes
            e = np.array([uvp(i) for i in eye]); out = e[np.argmin(e[:, 0])] if s < 0 else e[np.argmax(e[:, 0])]
            d.polygon([tuple(out + (0, -gap * .06)), tuple(out + (s * gap * .28, -gap * .14)), tuple(out + (0, gap * .05))], fill="#2a1a1a")
        ell(d, nose + (0, -gap * .02), gap * .22, gap * .15, fill="#1e1416")             # black nose
        ell(d, nose + (-gap * .07, -gap * .08), gap * .05, gap * .03, fill="#ffffff80")
        d.line([tuple(nose + (0, gap * .1)), tuple(lip + (0, -gap * .02))], fill="#2a1a1a", width=int(gap * .04))
        for s in (-1, 1):
            for dy in (-.04, .06):
                a = nose + (s * gap * .25, gap * .18 + dy * gap); d.line([tuple(a), tuple(a + (s * gap * .55, dy * gap * 2 - gap * .04))], fill="#2a1a1a", width=int(gap * .025))
    elif name == "sloth":
        poly(d, OVAL, 1.0, fill="#a37650")
        poly(d, OVAL, .82, fill="#f3dfbf")
        for s, eye in ((-1, LEYE), (1, REYE)):                                           # the sloth's dark eye bands
            e = np.array([uvp(i) for i in eye]).mean(0); c = e + np.array((s * gap * .07, gap * .1)); a = math.radians(-s * 28)
            pts = [c + (math.cos(q) * gap * .3 * math.cos(a) - math.sin(q) * gap * .22 * math.sin(a), math.cos(q) * gap * .3 * math.sin(a) + math.sin(q) * gap * .22 * math.cos(a)) for q in np.linspace(0, math.tau, 40)]
            d.polygon([tuple(p) for p in pts], fill="#6e4a30")
            ell(d, uvp(50 if s < 0 else 280) + (s * gap * .06, gap * .14), gap * .14, gap * .09, fill="#ff9f95")
        ell(d, nose, gap * .17, gap * .12, fill="#3a2214")
        ell(d, nose + (-gap * .05, -gap * .05), gap * .04, gap * .025, fill="#ffffff70")
    elif name == "bear":
        poly(d, OVAL, 1.0, fill="#b07a48")
        mz = (uvp(1) + uvp(17)) / 2
        ell(d, mz, gap * .62, gap * .55, fill="#ddb58a")
        ell(d, nose, gap * .26, gap * .17, fill="#141418")
        ell(d, nose + (-gap * .08, -gap * .07), gap * .06, gap * .03, fill="#ffffff80")
        d.line([tuple(nose + (0, gap * .12)), tuple(lip + (0, -gap * .02))], fill="#2a1a14", width=int(gap * .04))
    elif name == "bunny":
        line = (246, 239, 228, 255) if skin < .5 else (58, 42, 48, 255)                  # whiskers stand out from the skin
        for s in (-1, 1):
            c = nose + (s * gap * .2, gap * .22); ell(d, c, gap * .2, gap * .14, fill="#ffffff")
            for dy in (-.06, .02, .1):
                a = c + (s * gap * .12, dy * gap); d.line([tuple(a), tuple(a + (s * gap * .75, dy * gap * 2.5))], fill=line, width=max(3, int(gap * .022)))
        d.polygon([tuple(nose + (-gap * .14, -gap * .06)), tuple(nose + (gap * .14, -gap * .06)), tuple(nose + (0, gap * .1))], fill="#f48aa6")
    # eyes and mouth stay clear, so the streamer's own show
    a = Image.new("L", (TS, TS), 255); ad = ImageDraw.Draw(a)
    if name != "bunny":
        for eye in (LEYE, REYE):
            poly(ad, eye, 1.35, fill=0)
    poly(ad, LIPS, 1.08, fill=0)
    a = a.filter(ImageFilter.GaussianBlur(3))
    # the edge of the paint fades into the face (not a hard sticker edge)
    edge = Image.new("L", (TS, TS), 0); poly(ImageDraw.Draw(edge), OVAL, .97, fill=255); edge = edge.filter(ImageFilter.GaussianBlur(14))
    al = np.asarray(im.getchannel("A"), np.float32) * np.asarray(a, np.float32) / 255
    if name != "bunny":
        al = al * np.asarray(edge, np.float32) / 255
    im.putalpha(Image.fromarray(al.astype(np.uint8)))
    # ink lines round the eyes and mouth, so they read on every skin
    d = ImageDraw.Draw(im)
    if name != "bunny":
        for eye in (LEYE, REYE):
            pts = [tuple(p) for p in grow([uvp(i) for i in eye], 1.35)]; d.line(pts + [pts[0]], fill="#2a1a14", width=5, joint="curve")
    return im


PX = 512  # the map the plugin ships (a face on stream is rarely wider than this)
json.dump({"uv": [[round(float(u), 5), round(float(v), 5)] for u, v in UV], "triangles": TRI,
           "source": "MediaPipe canonical_face_model.obj (Apache License 2.0)"}, open(os.path.join(OUT, "mesh.json"), "w"))
for name, skin in (("fox", .6), ("sloth", .6), ("bear", .6), ("bunny", .6), ("bunny@deep", .3)):
    texture(name.split("@")[0], skin).resize((PX, PX), Image.LANCZOS).save(os.path.join(OUT, f"paint-{name}.webp"), "WEBP", quality=90, method=6)
print("face paint:", OUT)
