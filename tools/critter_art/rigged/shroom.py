"""Mushmop, Capstool and Myceliath on the raccoon's rig (each stage has its own build, see KINDS) (the same bones, the same poses turn them): one mushroom
growing up. A soft cream stem with a round face, stub arms and feet, and a red cap with cream spots and pale gills
under it. Mushmop's cap is a small round button; Capstool's has opened broad and flat, the height of a stool;
Myceliath stands tall under a deep bell of a cap, small mushrooms grown on its shoulders and glowing threads climbing
its stem. Mushroom skin all over: smooth and matte, no fur.  SHROOM=mushmop|capstool|myceliath picks which."""
import math
import os
import numpy as np
from model import *
from raccoon import _eye, joint, pose, SHAPES  # noqa: F401

KINDS = {
    #            drawn height, stem lift, cap radius, cap height, cap colour, darker cap, head size
    # Mushmop: a tiny round button. Capstool: squat and broad as a stool, under a wide flat table of a cap, a frilled
    # skirt on its stem. Myceliath: a tall slim stalk under a pointed violet cap with glowing spots, a long lace veil.
    "mushmop": dict(tall=1.30, dz=0.0, stout=1.0, skirt=0, R=.62, H=.54, cap="#dc4a3c", cap2="#b5332d", head=1.0, kids=0, threads=0),
    "capstool": dict(tall=1.62, dz=.02, stout=1.42, skirt=1.0, R=1.04, H=.26, cap="#e2742c", cap2="#b9521c", head=1.16, kids=0, threads=0, frill=1),
    "myceliath": dict(tall=2.42, dz=.52, stout=.86, skirt=0, R=.66, H=.50, point=.62, cap="#7446ad", cap2="#4a2a80", spot="#9ff3e3", head=.92, kids=1, threads=1, veil=1),
}
NAME = os.environ.get("SHROOM", "mushmop")
K = KINDS[NAME]
TALL, GAIT = K["tall"], "upright"
STEM, STEM2, SPOT, GILL, GILL2, PINK, LINE, GLOW = "#f7ecd9", "#e6d3b6", "#fff6e4", "#f3dcc4", "#d9b99c", "#f4a3a6", "#4a2f2a", "#49d8c2"
FUR = None
HALF = {"mushmop": .50, "capstool": .98, "myceliath": .62}[NAME]  # half its width as drawn, for the games
DZ = K["dz"]
HC, HR = (0, -.02, 1.10 + DZ), tuple(np.array([.47, .44, .41]) * K["head"])
ARM = {s: dict(S=np.array([s * .28, -.02, .72 + DZ * .8]), d=np.array([s * .766, 0, -.643]), L1=.17, L2=.16) for s in (-1, 1)}
SPOTS = [(0, -1, .55, .17), (.75, -.55, .30, .13), (-.80, -.45, .40, .14), (.35, -.25, .92, .15), (-.40, .30, .88, .13), (.95, .25, .30, .14), (-.95, .35, .25, .12),
         (.15, .95, .40, .15), (-.55, .80, .25, .11), (.60, .70, .60, .10), (-.15, -.70, .20, .09), (.50, -.85, .12, .08)]


def build(cache=None):
    m = Model(NAME)
    I = Frame()
    hb = Ball(I, HC, HR)
    B, A = m.bone, m.add
    B("hips", None, (0, 0, .36))
    B("chest", "hips", (0, 0, .54 + DZ * .5))
    B("head", "chest", (0, 0, .80 + DZ))
    for s in (-1, 1):
        a = ARM[s]
        a["E"] = a["S"] + a["L1"] * a["d"]
        a["Wr"] = a["E"] + a["L2"] * a["d"]
        B(f"armU{s}", "chest", a["S"])
        B(f"armF{s}", f"armU{s}", a["E"])
        B(f"hand{s}", f"armF{s}", a["Wr"])
        B(f"legU{s}", "hips", (s * .17, 0, .26))
        B(f"foot{s}", f"legU{s}", (s * .18, -.01, .11))
    f = m.face
    f.update(look=(0, 0), blink=0, eyes="open", mouth="shut")
    mouth = curve2([(-.070, -.170), (-.036, -.198), (0, -.204), (.036, -.198), (.070, -.170)])

    def head_paint(P):
        a, b = hb.ab(P)
        x = np.abs(a)
        pt = Paint(len(P), STEM, .07)
        pt.lay(.8 * edge(ell2(x, b, .33, -.13, .085, .050), .035), PINK)
        if f["mouth"] == "open":
            d = np.maximum(ell2(a, b, 0, -.195, .052, .052), b + .170)
            pt.lay(edge(d), "#6a2530")
            pt.lay(edge(np.maximum(ell2(a, b, 0, -.230, .032, .022), d)), "#f08a96")
        else:
            pt.lay(edge(line2(a, b, mouth) - .010), LINE)
        return pt.c

    def body_paint(P):
        pt = Paint(len(P), STEM, .07)
        pt.lay(np.clip((.30 - P[:, 2]) / .30, 0, 1) * .7, STEM2)  # a little earthier at the foot of the stem
        if K["threads"]:  # glowing threads climbing the stem from the ground
            th = np.arctan2(P[:, 0], -P[:, 1])
            z = P[:, 2]
            for j, (t0, top, wob) in enumerate(((-.9, .95, 7.0), (-.25, .70, 9.0), (.45, 1.05, 6.0), (1.2, .78, 8.0), (2.3, .9, 7.5), (-2.0, .85, 8.5))):
                d = np.abs(((th - t0 - .22 * np.sin(z * wob + j) + math.pi) % math.tau) - math.pi) * .30
                pt.lay(edge(d - .017 * np.clip((top + DZ - z) / .5, .35, 1), .007) * (z < top + DZ), GLOW, .30)
        return pt.c

    ST = K["stout"]
    A("hips", lambda P: ellipsoid(P, (0, -.01, .38), (.36 * ST, .33 * ST, .32), I), body_paint)
    A("chest", lambda P: ellipsoid(P, (0, 0, .62 + DZ * .5), (.31 * ST, .29 * ST, .30 + DZ * .5), I), body_paint, k=.20)
    A("head", lambda P: ellipsoid(P, HC, HR, I), head_paint, k=.16)
    for s in (-1, 1):
        _eye(m, hb, s, .215 * K["head"], .030, .118 * K["head"], .140 * K["head"], lid_col=STEM2, iris=("#0d3a3a", "#39c6b4") if K["threads"] else ("#2a150b", "#8a5326"))
    # the cap: a dome with a soft rolled rim, flat underneath, where the gills run out from the stem
    R, H = K["R"], K["H"]
    cz = HC[2] + HR[2] * .50
    cc = np.array([0, .01, cz])

    def cap_paint(P):
        q = P - cc
        pt = Paint(len(P), K["cap"], .26)
        d = q / np.array([R, R * .96, H + K.get("point", 0) * .8])
        d = d / np.maximum(np.linalg.norm(d, axis=1), 1e-6)[:, None]
        pt.lay(np.clip(1 - d[:, 2] * 1.6, 0, 1) * .45, K["cap2"], .26)  # deeper towards the rim
        for sx, sy, sz, r in SPOTS:
            v = np.array([sx, sy, sz])
            v = v / np.linalg.norm(v)
            ang = np.arccos(np.clip(d @ v, -1, 1))
            wob = 1 + .12 * np.sin(np.arctan2(d[:, 0] - v[0], d[:, 1] - v[1]) * 5 + sx * 9)
            pt.lay(edge(ang - r * wob * (.66 / max(R, .66)) ** .5, .012), K.get("spot", SPOT), .12)
        under = np.clip((.012 - q[:, 2]) / .02, 0, 1) * np.clip((R * .92 - np.hypot(q[:, 0], q[:, 1])) / .03, 0, 1)
        th = np.arctan2(q[:, 0], q[:, 1])
        pt.lay(under, GILL, .05)
        pt.lay(under * np.clip((np.abs(np.sin(th * 22)) - .80) / .12, 0, 1) * .8, GILL2, .05)
        return pt.c
    A("head", lambda P: np.maximum(ellipsoid(P, cc, (R, R * .96, H), I), -(P[:, 2] - cz)), cap_paint, k=.02, soft=.004)
    A("head", lambda P: torus(P, tuple(cc + [0, 0, .035]), R * .93, .070, I, (1, .96, .75)), cap_paint, k=.05, soft=.004)
    PT = K.get("point", 0)
    if PT:  # the cap runs up to a soft point that nods a little forward
        p0, p1, p2 = cc + [0, 0, H * .35], cc + [0, -.03, H * .9 + PT * .55], cc + [0, -.10, H * .9 + PT]
        A("head", lambda P: np.maximum(tube(P, (p0, p1, p2), [R * .78, R * .36, .05], .10), -(P[:, 2] - cz - .02)), cap_paint, k=.10, soft=.004)
    if K.get("frill"):  # Capstool's rim is scalloped
        for j in range(12):
            a = j * math.tau / 12
            A("head", lambda P, c=cc + np.array([R * .97 * math.sin(a), R * .93 * math.cos(a), .02]): ellipsoid(P, c, (.13, .13, .075), I), cap_paint, k=.04, soft=.004)
    # stub arms: a short soft arm ending in a round nub (no fingers: it is a mushroom)
    for s in (-1, 1):
        a = ARM[s]
        S, E, Wr, d = a["S"], a["E"], a["Wr"], a["d"]
        A(f"armU{s}", lambda P, S=S, E=E: cone(P, S, E, .092, .082), flat(STEM, .07), k=joint(S, .09, .15))
        A(f"armF{s}", lambda P, E=E, Wr=Wr: cone(P, E, Wr, .082, .078), flat(STEM, .07), k=.045)
        palm = Wr + .04 * d
        A(f"hand{s}", lambda P, palm=palm: ellipsoid(P, palm, (.088, .080, .088)), flat(STEM, .07), k=.04)
        a["toes"] = []
        w = np.array([s * .643, 0, .766])
        for i in range(4):
            base = palm + .05 * d + (i - 1.5) * .02 * w
            B(f"toe{s}{i}", f"hand{s}", base)
            a["toes"].append((base, base + .05 * d))
    for s in (-1, 1):
        Hp, An = np.array([s * .17, 0, .26]), np.array([s * .18, -.01, .11])
        A(f"legU{s}", lambda P, Hp=Hp, An=An: cone(P, Hp, An, .135, .115), flat(STEM, .07), k=joint(Hp, .10, .2))
        A(f"foot{s}", lambda P, s=s: ellipsoid(P, (s * .18, -.075, .070), (.120, .165, .070), I), flat(STEM2, .07), k=.05)
    if K["skirt"]:  # the ring a grown mushroom keeps on its stem, under the cap: a soft frilled skirt
        sk = K["skirt"]
        sz_ = HC[2] - HR[2] * .88

        def skirt(P):
            r = np.hypot(P[:, 0], P[:, 1] * 1.05)
            th = np.arctan2(P[:, 0], P[:, 1])
            z = P[:, 2] - sz_ + (r - .24) * .55 + .012 * np.sin(th * 9)
            return np.maximum(np.maximum(np.abs(z) - .022, r - (.33 + .10 * sk)), .20 - r)
        A("chest", skirt, flat(GILL, .07), k=.03)
    if K.get("veil"):  # Myceliath: a long lace veil hangs from under its cap down past its knees, flaring like a bell
        v0, v1 = HC[2] - HR[2] * .70, .30

        def veil(P):
            t = np.clip((v0 - P[:, 2]) / (v0 - v1), 0, 1)
            th = np.arctan2(P[:, 0], P[:, 1])
            rr = .30 + .30 * t ** 1.3 + .012 * np.sin(th * 10) * t
            r = np.hypot(P[:, 0], P[:, 1] * 1.05)
            return np.maximum(np.maximum(np.abs(r - rr) - .016, P[:, 2] - v0), v1 + .03 * np.sin(th * 10) - P[:, 2])

        def veil_paint(P):
            th = np.arctan2(P[:, 0], P[:, 1])
            z = P[:, 2]
            u, v = th * 12 / math.tau, z * 5.5
            near = .5 - np.maximum(np.abs((u + v) % 1 - .5), np.abs((u - v) % 1 - .5))
            pt = Paint(len(P), "#fbf3e6", .07)
            pt.lay(np.clip((.10 - near) / .04, 0, 1) * .85, GLOW, .30)
            pt.lay(np.clip((v1 + .10 - z) / .06, 0, 1), GLOW, .30)
            return pt.c
        A(lambda P: {"chest": np.clip((P[:, 2] - .45) / .5, .25, 1), "hips": 1 - np.clip((P[:, 2] - .45) / .5, .25, 1)}, veil, veil_paint, k=.006, soft=.003)
    if K["kids"]:  # small mushrooms grown on its shoulders and its side: they ride the chest
        for sx, y, z, r, lean in ((1, .02, .86, .17, .75), (-1, .03, .80, .14, -.85), (-1, -.10, .52, .11, -1.15), (1, .10, .50, .095, 1.2)):
            z += DZ * .55
            root = np.array([sx * .20, y, z - .08])
            top = root + np.array([math.sin(lean) * .30, 0, math.cos(lean) * .30])
            ax = (top - root) / np.linalg.norm(top - root)
            A("chest", lambda P, root=root, top=top: cone(P, root, top, .050, .040), flat(STEM, .07), k=.04)

            def kid(P, top=top, ax=ax, r=r):
                q = P - top
                h = q @ ax
                side = np.linalg.norm(q - np.outer(h, ax), axis=1)
                return np.maximum((np.sqrt((side / r) ** 2 + (h / (r * .80)) ** 2) - 1) * r * .80, -h - .012)

            def kid_paint(P, top=top, ax=ax, r=r):
                q = P - top
                h = q @ ax
                d = q / np.maximum(np.linalg.norm(q, axis=1), 1e-6)[:, None]
                pt = Paint(len(P), K["cap"], .26)
                pt.lay(np.clip(1 - h / (r * .5), 0, 1) * .4, K["cap2"], .26)
                for v in ((.2, -.8, .55), (-.6, -.3, .75), (.7, .1, .7), (0, .6, .8)):
                    v = np.array(v) / np.linalg.norm(v)
                    pt.lay(edge(np.arccos(np.clip(d @ v, -1, 1)) - .30, .03) * (h > .01), SPOT, .12)
                pt.lay(np.clip((.004 - h) / .01, 0, 1), GILL, .05)
                return pt.c
            A("chest", kid, kid_paint, k=.012, soft=.003)
    top_z = cz + H + .05 + (K.get("point", 0) + H * -.1 if K.get("point") else 0)
    m.box = ((-max(1.0, R + .12), -max(.85, R + .12), -.03), (max(1.0, R + .12), max(.85, R + .12), top_z))
    m.arms, m.tall = ARM, top_z - .05
    return m.build(m.box, cache=cache)


def _k(keys, u):
    for (u0, v0), (u1, v1) in zip(keys[:-1], keys[1:]):
        if u <= u1:
            w = (u - u0) / (u1 - u0)
            return v0 + (v1 - v0) * w * w * (3 - 2 * w)
    return keys[-1][1]


def bash(m, i, n):
    """A mushroom fights with its cap: it rocks back on its heels, then throws itself forward head down, cap first,
    its stub arms flung out behind, and rocks back upright."""
    u = i / (n - 1)
    coil = _k([(0, 0), (.24, 1), (.38, .2), (.5, 0), (1, 0)], u)
    lunge = _k([(0, 0), (.26, 0), (.48, 1), (.66, 1), (1, 0)], u)
    lean = .42 * lunge - .20 * coil
    p = {"hips": (0, -.10 * lunge + .05 * coil, -.04 * lunge - .02 * coil, 0, lean), "chest": (0, .22 * lunge - .10 * coil, 0), "head": (0, .42 * lunge - .16 * coil, 0),
         "hand": {s: (s * (.22 + .08 * lunge), -.05 + .26 * lunge - .10 * coil, -.26 + .12 * lunge + .08 * coil) for s in (-1, 1)},
         "open": {-1: .5, 1: .5}, "leg": {1: lean + .40 * lunge - .12 * coil, -1: lean - .32 * lunge + .10 * coil},
         "eyes": "shut" if .40 < u < .70 else "open", "mouth": "open" if .30 < u < .75 else "shut", "look": (.25, 0)}
    return p, {"sx": 1 + .06 * lunge - .03 * coil, "sy": 1 - .05 * lunge + .04 * coil, "along": 15 * lunge - 5 * coil}


MOVES = {"punch": bash}
