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
import json, math, os, random, sys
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

OPEN = ("bunny", "love")  # a few marks on bare skin: nothing cut out round the eyes, no edge to fade
# ------------------------------------------------------------------ textures in UV space
TS = 1024
def uvp(i): return UV[i] * TS
def poly(d, ids, k=1.0, **kw):
    d.polygon([tuple(p) for p in grow([uvp(i) for i in ids], k)], **kw)
def ell(d, c, rx, ry, **kw):
    d.ellipse([c[0] - rx, c[1] - ry, c[0] + rx, c[1] + ry], **kw)

def smooth(pts, times=3):
    """A closed shape's corners rounded (Chaikin's corner cutting)."""
    for _ in range(times):
        nxt = np.roll(pts, -1, 0); pts = np.stack([pts * .75 + nxt * .25, pts * .25 + nxt * .75], 1).reshape(-1, 2)
    return pts
def heart(d, c, k, turn, fill, ink):
    t = np.linspace(0, math.tau, 40); x = np.sin(t) ** 3; y = -(13 * np.cos(t) - 5 * np.cos(2 * t) - 2 * np.cos(3 * t) - np.cos(4 * t)) / 16
    p = np.stack([x * math.cos(turn) - y * math.sin(turn), x * math.sin(turn) + y * math.cos(turn)], 1) * k + c
    d.polygon([tuple(q) for q in p], fill=fill); d.line([tuple(q) for q in p], fill=ink, width=5)

MAKEUP = ("glam", "rosy", "bold", "smoky", "sunkissed", "groomed", "stubble")
JAW = [234, 93, 132, 58, 172, 136, 150, 149, 176, 148, 152, 377, 400, 378, 379, 365, 397, 288, 361, 323, 454]
LBROW, RBROW = [70, 63, 105, 66, 107, 55, 65, 52, 53, 46], [300, 293, 334, 296, 336, 285, 295, 282, 283, 276]


def makeup(im, gap, skin, name="glam"):
    """The beauty looks' makeup and grooming, thin, so the skin shows. Each colour is one that shows on the skin it's
    for (deeper berries and bronzes on deep skin, never a lighter face). user 2026-12-24: "add a few more beauty related
    ones, also female looking ones along with males": Rosy, Bold Lip, Smoky Eye, Sunkissed, Groomed, Stubble."""
    deep = skin < .5
    rnd = np.random.default_rng(7)
    def layer(colour, share, blur, draw):
        m = Image.new("L", (TS, TS), 0); draw(ImageDraw.Draw(m)); m = m.filter(ImageFilter.GaussianBlur(float(blur))).point(lambda v: int(v * share))
        c = Image.new("RGBA", (TS, TS), colour); c.putalpha(m); im.alpha_composite(c)
        return m
    def cheeks(q, wide=.27, tall=.15, lift=-.02):
        for s, c in ((-1, 50), (1, 280)): ell(q, uvp(c) + (s * gap * .16, gap * lift), gap * wide, gap * tall, fill=255)
    INNER = [78,95,88,178,87,14,317,402,318,324,308,415,310,311,312,13,82,81,80,191]
    def mouth(q): poly(q, LIPS, 1.0, fill=255); poly(q, INNER, 1.0, fill=0)
    def shadow(q, high=.55):
        for up, brow in (((33, 160, 158, 133), (70, 105, 107)), ((263, 387, 385, 362), (300, 334, 336))):
            a = [uvp(i) for i in up]; b = [uvp(i) * high + a[j] * (1 - high) for j, i in zip((3, 1, 0), brow[::-1])]; q.polygon([tuple(p) for p in a + b], fill=255)
    def liner(q, wing=.24, thick=.035):
        for up, far in (((33, 246, 161, 160, 159, 158, 157, 173, 133), 133), ((263, 466, 388, 387, 386, 385, 384, 398, 362), 362)):
            p = [uvp(i) for i in up]; w = p[0] + (p[0] - uvp(far)) * wing + (0, -gap * .1 * wing / .24)
            q.line([tuple(v) for v in p], fill=255, width=max(2, int(gap * thick)), joint="curve")
            if wing: q.polygon([tuple(w), tuple(p[0] + (0, gap * .015)), tuple(p[1] + (0, -gap * .02))], fill=255)
    def under(q):                                                                         # smudged along the lower lashes
        for low in ((33, 7, 163, 144, 145, 153, 154, 155, 133), (263, 249, 390, 373, 374, 380, 381, 382, 362)):
            q.line([tuple(uvp(i) + (0, gap * .015)) for i in low], fill=255, width=int(gap * .05), joint="curve")
    def brows(q):
        for b in (LBROW, RBROW): poly(q, b, 1.06, fill=255)
    def hollows(q):                                                                       # the shade under the cheekbones and along the jaw
        for s, (ear, cheek, jaw) in ((-1, (234, 50, 172)), (1, (454, 280, 397))):
            a, b = uvp(ear) * .8 + uvp(cheek) * .2, uvp(cheek) + (s * gap * .1, gap * .28)
            q.line([tuple(a + (0, gap * .2)), tuple(b)], fill=255, width=int(gap * .14))
        q.line([tuple(uvp(i) * .97 + uvp(1) * .03) for i in JAW[3:-3]], fill=150, width=int(gap * .09), joint="curve")
    if name == "glam":                                                                    # lipstick, blush, shadow and a winged liner
        layer("#c23058" if deep else "#e0607a", .34, gap * .1, cheeks)
        layer("#a81848" if deep else "#b82850", .62, 3, mouth)
        layer("#6a3048", .4, gap * .035, shadow)
        layer("#140c10", .9, 1.5, liner)
    elif name == "rosy":                                                                  # a flush, a sheer lip, nothing drawn
        layer("#a02440" if deep else "#f07088", .3 if deep else .42, gap * .16, lambda q: cheeks(q, .3, .18))
        layer("#b02a50" if deep else "#e8748c", .16, gap * .1, lambda q: ell(q, uvp(4), gap * .12, gap * .08, fill=255))   # and the tip of the nose
        layer("#a8284e" if deep else "#d8587a", .4, 3, mouth)
        layer("#c06a70" if deep else "#f0a8a0", .22, gap * .04, lambda q: shadow(q, .4))
    elif name == "bold":                                                                  # the classic red lip
        layer("#9a0a1e" if deep else "#c2101e", .82, 2.5, mouth)
        layer("#140c10", .85, 1.5, lambda q: liner(q, .12, .028))
        layer("#b83a4a" if deep else "#e8848a", .2, gap * .12, cheeks)
    elif name == "smoky":                                                                 # dark, blended eyes; the lips stay quiet
        layer("#2a1c22", .62, gap * .06, lambda q: shadow(q, .62))
        layer("#120c0e", .75, gap * .02, lambda q: shadow(q, .3))
        layer("#1a1214", .5, gap * .025, under)
        layer("#0c0808", .95, 1.5, lambda q: liner(q, .2, .045))
        layer("#7a3a3a" if deep else "#b87068", .36, 3, mouth)
    elif name == "sunkissed":                                                             # bronze where the sun lands, and freckles
        def sun(q):
            cheeks(q, .34, .16, -.06); ell(q, uvp(6) * .5 + uvp(4) * .5, gap * .16, gap * .2, fill=255); ell(q, uvp(10) * .55 + uvp(9) * .45, gap * .5, gap * .12, fill=200)
        layer("#a8521c" if deep else "#c8783a", .34 if deep else .3, gap * .12, sun)
        def freckles(q):
            for _ in range(150):
                s = rnd.choice((-1, 1)); c = uvp(4) + (s * abs(rnd.normal(0, gap * .42)), rnd.normal(-gap * .04, gap * .13)); r = rnd.uniform(gap * .008, gap * .019)
                ell(q, c, r, r * rnd.uniform(.7, 1), fill=int(rnd.uniform(120, 255)))
        layer("#2a1408" if deep else "#8a4a22", .4 if deep else .55, 1.6, freckles)
        layer("#a04a3a" if deep else "#d8806a", .3, 3, mouth)
        layer("#ffe0b0", .2 if deep else .14, gap * .04, lambda q: [ell(q, uvp(c) + (s * gap * .2, -gap * .2), gap * .2, gap * .06, fill=255) for s, c in ((-1, 50), (1, 280))])   # a gleam on the cheekbones
    elif name == "groomed":                                                               # fuller brows and a little shape, no colour
        layer("#120c0a" if deep else "#2a1c14", .42, gap * .02, brows)
        layer("#1c0e08" if deep else "#5a3a28", .24, gap * .08, hollows)
        layer("#140c0c", .3, 1.5, lambda q: liner(q, 0, .02))                                # the lash line, barely
    elif name == "stubble":                                                               # a day or two of beard, and the brows with it
        m = Image.new("L", (TS, TS), 0); q = ImageDraw.Draw(m)
        q.polygon([tuple(uvp(i)) for i in JAW] + [tuple(uvp(i)) for i in (411, 427, 2, 207, 187)], fill=255)   # jaw, chin and upper lip
        poly(q, LIPS, 1.12, fill=0)
        for s, c in ((-1, 50), (1, 280)): ell(q, uvp(c) + (s * gap * .05, gap * .02), gap * .3, gap * .2, fill=0)   # the cheeks stay clear
        m = m.filter(ImageFilter.GaussianBlur(float(gap * .07)))
        hairs = Image.new("L", (TS, TS), 0); h = ImageDraw.Draw(hairs)
        for _ in range(26000):
            x, y = rnd.uniform(0, TS, 2); long = rnd.uniform(2, 5); a = rnd.normal(1.57, .5)
            h.line([(x, y), (x + np.cos(a) * long, y + np.sin(a) * long)], fill=int(rnd.uniform(110, 255)), width=1)
        grain = np.asarray(hairs.filter(ImageFilter.GaussianBlur(.6)), np.float32) / 255
        a = np.asarray(m, np.float32) / 255 * (.25 + .75 * grain) * .92
        c = Image.new("RGBA", (TS, TS), "#0c0808" if deep else "#2a1e18"); c.putalpha(Image.fromarray((a * 255).astype(np.uint8))); im.alpha_composite(c)
        layer("#120c0a" if deep else "#2a1c14", .32, gap * .02, brows)
    return im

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
    elif name == "cat":
        poly(d, OVAL, 1.0, fill="#4a4452")
        top, mid = uvp(10), uvp(9)                                                       # a white blaze down the nose
        d.polygon([tuple(p) for p in smooth(np.array([mid + (0, -gap * .42), mid + (gap * .13, gap * .1), nose + (gap * .22, 0), nose + (0, gap * .3), nose + (-gap * .22, 0), mid + (-gap * .13, gap * .1)]))], fill="#f6f1ec")
        mz = (uvp(1) + uvp(17)) / 2
        ell(d, mz + (0, gap * .12), gap * .52, gap * .5, fill="#f6f1ec")
        for s, c in ((-1, 50), (1, 280)): ell(d, uvp(c) + (s * gap * .06, gap * .1), gap * .13, gap * .085, fill="#ff9fb4")
        d.polygon([tuple(nose + (-gap * .13, -gap * .08)), tuple(nose + (gap * .13, -gap * .08)), tuple(nose + (0, gap * .08))], fill="#f0809c")
        d.line([tuple(nose + (0, gap * .06)), tuple(lip + (0, -gap * .02))], fill="#2a1a24", width=int(gap * .03))
        for s in (-1, 1):
            for dy in (-.06, .03, .12):
                a = nose + (s * gap * .24, gap * .2 + dy * gap); d.line([tuple(a), tuple(a + (s * gap * .8, dy * gap * 2.2))], fill="#fffaf0", width=int(gap * .024))
        for s in (-1, 0, 1): d.line([tuple(top + (s * gap * .3, gap * .1)), tuple(mid + (s * gap * .26, -gap * (.2 if s else .5)))], fill="#25212c", width=int(gap * .08))
    elif name == "lion":
        poly(d, OVAL, 1.0, fill="#e2a045")
        mz = (uvp(1) + uvp(17)) / 2
        d.polygon([tuple(uvp(i)) for i in (107, 336, 429, 209)], fill="#f0c070")          # a long lighter nose
        ell(d, mz + (0, gap * .1), gap * .6, gap * .5, fill="#fbeed6")
        for s, eye in ((-1, LEYE), (1, REYE)):                                           # pale under the eyes
            e = np.array([uvp(i) for i in eye]).mean(0); ell(d, e + (0, gap * .1), gap * .3, gap * .17, fill="#fbeed6")
        d.polygon([tuple(nose + (-gap * .2, -gap * .12)), tuple(nose + (gap * .2, -gap * .12)), tuple(nose + (gap * .07, gap * .1)), tuple(nose + (-gap * .07, gap * .1))], fill="#6a3420")
        d.line([tuple(nose + (0, gap * .08)), tuple(lip + (0, -gap * .02))], fill="#4a2414", width=int(gap * .04))
        for s in (-1, 1):
            for i, (dx, dy) in enumerate(((.26, .24), (.36, .32), (.25, .36), (.4, .2))): ell(d, nose + (s * gap * dx, gap * dy), gap * .022, gap * .022, fill="#6a3420")
        for s in (-1, 0, 1): d.line([tuple(uvp(10) + (s * gap * .2, gap * .08)), tuple(uvp(9) + (s * gap * .13, -gap * .3))], fill="#b8701e", width=int(gap * .05))
    elif name == "skull":
        poly(d, OVAL, 1.0, fill="#f4eee0")
        for s, eye in ((-1, LEYE), (1, REYE)):
            e = np.array([uvp(i) for i in eye]).mean(0); c = e + (0, -gap * .02)
            for i in range(12):                                                          # petals round the eyes
                q = i / 12 * math.tau; ell(d, c + (math.cos(q) * gap * .3, math.sin(q) * gap * .27), gap * .085, gap * .085, fill=("#e2335a", "#ff9a2e")[i % 2])
            ell(d, c, gap * .3, gap * .26, fill="#241a2a")
        d.polygon([tuple(nose + (0, -gap * .22)), tuple(nose + (gap * .13, gap * .08)), tuple(nose + (0, gap * .02)), tuple(nose + (-gap * .13, gap * .08))], fill="#241a2a")
        l, r = uvp(61), uvp(291); mid = (l + r) / 2                                       # stitches out from the mouth
        d.line([tuple(l + (-gap * .32, -gap * .06)), tuple(l)], fill="#241a2a", width=int(gap * .03)); d.line([tuple(r), tuple(r + (gap * .32, -gap * .06))], fill="#241a2a", width=int(gap * .03))
        for i in range(-6, 7):
            x = mid[0] + i * gap * .12; y = mid[1] - abs(i) * gap * .004; d.line([(x, y - gap * .17), (x, y + gap * .2)], fill="#241a2a", width=int(gap * .026))
        for dx, dy, c in ((0, 0, "#2fb8b0"), (-.14, .06, "#e2335a"), (.14, .06, "#e2335a"), (0, .14, "#ff9a2e"), (0, -.13, "#ff9a2e")):
            ell(d, uvp(151) + (dx * gap, dy * gap), gap * .06, gap * .06, fill=c)
        for s in (-1, 1):
            for i in range(3): ell(d, uvp(50 if s < 0 else 280) + (s * gap * (.05 + .1 * i), gap * (.14 - .05 * i)), gap * .035, gap * .035, fill=("#2fb8b0", "#ff9a2e", "#e2335a")[i])
        ell(d, chin + (0, -gap * .16), gap * .07, gap * .07, fill="#2fb8b0")
    elif name == "love":                                                                 # little hearts for freckles
        rnd = random.Random(5)
        for s in (-1, 1):
            for dx, dy, k in ((-.02, -.02, .13), (.24, -.14, .1), (.2, .15, .11), (-.26, -.1, .085), (-.2, .16, .08)):
                heart(d, uvp(50 if s < 0 else 280) + (s * gap * dx, gap * dy), gap * k, rnd.uniform(-.4, .4), "#ff4f86", "#8a1a44")
        heart(d, nose + (0, -gap * .2), gap * .085, 0, "#ff4f86", "#8a1a44")
    elif name == "butterfly":                                                            # wings round the eyes
        for s, eye in ((-1, LEYE), (1, REYE)):
            e = np.array([uvp(i) for i in eye]).mean(0)
            def wing(pts, k, c):
                pts = np.array([(s * x, y) for x, y in pts], np.float32) * gap; o = np.array((nose[0] + s * gap * .1, e[1] + gap * .04))
                d.polygon([tuple(p) for p in smooth(o + (pts - pts.mean(0)) * k + pts.mean(0))], fill=c)
            up = [(0, .0), (.12, -.42), (.55, -.72), (.95, -.62), (.98, -.2), (.7, .08), (.3, .1)]
            low = [(.05, .1), (.35, .12), (.72, .2), (.8, .5), (.55, .68), (.25, .45)]
            for pts in (low, up):
                wing(pts, 1.08, "#2a1a3c"); wing(pts, .92, "#7a4fd8" if pts is up else "#e2549c"); wing(pts, .62, "#4fb4f0" if pts is up else "#ff9ac8")
            for x, y in ((.8, -.58), (.9, -.4), (.88, -.22), (.7, .5), (.6, .56)): ell(d, np.array((nose[0] + s * gap * (.1 + x), e[1] + gap * (y + .04))), gap * .035, gap * .035, fill="#ffffff")
    elif name in MAKEUP:                                                                 # makeup: thin, the skin shows
        return makeup(im, gap, skin, name)
    # eyes and mouth stay clear, so the streamer's own show
    a = Image.new("L", (TS, TS), 255); ad = ImageDraw.Draw(a)
    if name not in OPEN:
        for eye in (LEYE, REYE):
            poly(ad, eye, 1.35, fill=0)
    poly(ad, LIPS, 1.08, fill=0)
    a = a.filter(ImageFilter.GaussianBlur(3))
    # the edge of the paint fades into the face (not a hard sticker edge)
    edge = Image.new("L", (TS, TS), 0); poly(ImageDraw.Draw(edge), OVAL, .97, fill=255); edge = edge.filter(ImageFilter.GaussianBlur(14))
    al = np.asarray(im.getchannel("A"), np.float32) * np.asarray(a, np.float32) / 255
    if name not in OPEN:
        al = al * np.asarray(edge, np.float32) / 255
    im.putalpha(Image.fromarray(al.astype(np.uint8)))
    # ink lines round the eyes and mouth, so they read on every skin
    d = ImageDraw.Draw(im)
    if name not in OPEN:
        for eye in (LEYE, REYE):
            pts = [tuple(p) for p in grow([uvp(i) for i in eye], 1.35)]; d.line(pts + [pts[0]], fill="#2a1a14", width=5, joint="curve")
    return im


PX = 512  # the map the plugin ships (a face on stream is rarely wider than this)
json.dump({"uv": [[round(float(u), 5), round(float(v), 5)] for u, v in UV], "triangles": TRI,
           "source": "MediaPipe canonical_face_model.obj (Apache License 2.0)"}, open(os.path.join(OUT, "mesh.json"), "w"))
for name, skin in (("fox", .6), ("sloth", .6), ("bear", .6), ("bunny", .6), ("bunny@deep", .3), ("cat", .6), ("lion", .6),
                   ("skull", .6), ("love", .6), ("butterfly", .6), *((n + deep, skin) for n in MAKEUP for deep, skin in (("", .6), ("@deep", .3)))):
    texture(name.split("@")[0], skin).resize((PX, PX), Image.LANCZOS).save(os.path.join(OUT, f"paint-{name}.webp"), "WEBP", quality=90, method=6)
print("face paint:", OUT)
