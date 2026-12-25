"""The flower family, on the raccoon's rig (same bones and pose keys): Budling (a shy face inside a closed pink bud,
one petal peeled open, leaf hands), Petalskirt (the bud has opened into a ring of petals round its face, and it
wears a skirt of petals), Florabelle (in full bloom: two rings of petals, a long petal gown, petal wings on its
back, a little crown of golden stamens). Smooth velvety petals and waxy leaves, no fur."""
import math, os
import numpy as np
from model import *
import raccoon as RC
from raccoon import joint, SHAPES

KIND = os.environ.get("FLOWER", "budling")
NAME = KIND
KIT, MID, ELDER = KIND == "budling", KIND == "petalskirt", KIND == "florabelle"
PET, PET2, PETL, GREEN, GREEN2, FACE, YEL, PINK = "#f58fb0", "#e0608f", "#fcd0de", "#72b85a", "#4f9440", "#fdeee4", "#f6c945", "#f7a3a8"
HC, HR = (0, -.02, 1.33), (.56, .52, .50)
ARM = {s: dict(S=np.array([s * .24, -.02, .76]), d=np.array([s * .766, 0, -.643]), L1=.25, L2=.24) for s in (-1, 1)}
HS = {"budling": 1.0, "petalskirt": .92, "florabelle": .72}[KIND]
TALL = {"budling": 1.45, "petalskirt": 1.70, "florabelle": 1.98}[KIND]
GAIT = "upright"
NECK = np.array([0, 0, .92], np.float32)
FUR = None


def petal(m, bone, a, b, w, nrm, c1=PET, c2=PETL, th=.024, vein=PET2, cup=.0):
    """A petal or leaf from a to b, w half wide at its widest, lying flat to face `nrm`; c1 at the root, c2 at the tip."""
    a, b, nrm = np.asarray(a, np.float32), np.asarray(b, np.float32), np.asarray(nrm, np.float32)
    d = b - a
    L = float(np.linalg.norm(d))
    d /= L
    side = np.cross(nrm, d)
    side /= np.linalg.norm(side)
    n = np.cross(d, side)

    def f(P):
        q = P - a
        x, y, z = q @ d, q @ side, q @ n
        t = np.clip(x / L, 0, 1)
        ww = w * np.maximum(np.sin(np.pi * t ** .75), 0) ** .8 + 2e-3
        z = z - cup * (y / w) ** 2 * w  # cupped across
        return (np.sqrt(np.maximum(np.abs(x - L / 2) - L / 2, 0) ** 2 + np.maximum(np.abs(y) - ww, 0) ** 2 + z * z) - th).astype(np.float32)

    def paint(P):
        q = P - a
        t = np.clip((q @ d) / L, 0, 1)
        pt = Paint(len(P), c1, .04).lay(t ** 1.3, c2, .04)
        if vein:
            pt.lay(edge(np.abs(q @ side) - .007, .006) * .5 * (1 - t), vein, .04)
        return pt.c
    m.add(bone, f, paint, k=.014, soft=.004)


def build(cache=None):
    m = Model(NAME)
    I = Frame()
    hb = Ball(I, HC, HR)
    B = m.bone
    B("hips", None, (0, 0, .40))
    B("chest", "hips", (0, 0, .56))
    B("head", "chest", (0, 0, .92))
    hp = lambda p: NECK + (np.asarray(p, np.float32) - NECK) * HS
    hx = lambda P: (P - NECK) / HS + NECK
    for s in (-1, 1):
        a = ARM[s]
        a["E"] = a["S"] + a["L1"] * a["d"]
        a["Wr"] = a["E"] + a["L2"] * a["d"]
        if ELDER:  # the wings turn at the back
            B(f"ear{s}", "chest", (s * .10, .22, .80))
        else:
            B(f"ear{s}", "head", tuple(hp((s * .30, -.05, 1.80))))
        B(f"armU{s}", "chest", a["S"])
        B(f"armF{s}", f"armU{s}", a["E"])
        B(f"hand{s}", f"armF{s}", a["Wr"])
        B(f"legU{s}", "hips", (s * .13, 0, .30))
        B(f"foot{s}", f"legU{s}", (s * .14, -.01, .11))
    for i in range(4):
        B(f"tail{i}", "hips" if i == 0 else f"tail{i - 1}", (0, .18 + .03 * i, .36))
    f = m.face
    f.update(look=(0, 0), blink=0, eyes="open", mouth="shut")
    mouth = curve2([(-.060, -.205), (-.031, -.232), (0, -.214), (.031, -.232), (.060, -.205)])

    def HA(bone, fn, paint, **kw):
        m.add(bone, lambda P: fn(hx(P)) * HS, lambda P: paint(hx(P)), **kw)
    m.HA = HA

    def head_paint(P):
        a, b = hb.ab(P)
        x = np.abs(a)
        pt = Paint(len(P), PET, .04)
        if KIT:  # the closed bud: petals wrapped over each other, their edges running up to the tip
            th = np.arctan2(P[:, 0], P[:, 1] + .02)
            z = P[:, 2]
            for k_ in range(5):
                g = ((th + k_ * 1.2566 + .5 * (z - 1.3)) + np.pi) % (2 * np.pi) - np.pi
                pt.lay(edge(np.abs(g) * .5 - .012, .012) * .55, PET2, .04)
            pt.lay(np.clip((z - 1.55) / .6, 0, 1) * .35, PET2, .04)
        face = ell2(a, b, 0, -.06, .50, .41)
        pt.lay(edge(face - .035, .012), PET2, .04)  # the lip of the bud round its face
        pt.lay(edge(face, .012), FACE, .0)
        pt.lay(.8 * edge(ell2(x, b, .37, -.16, .095, .058), .035), PINK)
        if f["mouth"] == "open":
            d = np.maximum(ell2(a, b, 0, -.240, .055, .06), b + .208)
            pt.lay(edge(d), "#7a2438")
            pt.lay(edge(np.maximum(ell2(a, b, 0, -.280, .034, .024), d)), "#f08a96")
        else:
            pt.lay(edge(line2(a, b, mouth) - .010), "#8a3a52")
        return pt.c

    def stem(P):
        return Paint(len(P), GREEN, .04).lay(np.clip((.62 - P[:, 2]) / .5, 0, 1) * .35, GREEN2, .04).c

    A = m.add
    A("hips", lambda P: ellipsoid(P, (0, -.01, .44), (.29, .27, .27), I), stem)
    A("chest", lambda P: ellipsoid(P, (0, 0, .68), (.23, .21, .27), I), stem, k=.14)
    # head
    HA("head", lambda P: ellipsoid(P, HC, HR, I), head_paint, k=.05)
    for s in (-1, 1):
        HA("head", lambda P, s=s: ellipsoid(P, (s * .24, -.09, 1.20), (.31, .30, .25), I), head_paint, k=.22)
    if KIT:
        HA("head", lambda P: cone(P, np.array([0, 0, 1.62]), np.array([.03, -.02, 2.06]), .36, .035), head_paint, k=.16)
        # one petal has peeled open
        petal(m, "ear1", hp((.30, -.20, 1.74)), hp((.86, -.30, 1.86)), .17 * HS, (.25, -.6, .75), c1=PET2, c2=PETL, cup=.25)
    else:
        n = 7 if MID else 9
        for j in range(n):  # the opened flower: petals standing round behind its face
            th = math.pi / 2 + (j - (n - 1) / 2) * (math.tau / (n + 1.6))
            c, s_ = math.cos(th), math.sin(th)
            r1 = .98 if MID else 1.02
            petal(m, "head", hp((HC[0] + .30 * c, .10, HC[2] + .28 * s_)), hp((HC[0] + r1 * c, .26, HC[2] - .04 + r1 * .92 * s_)), (.19 if MID else .17) * HS, (.25 * c, -1, .25 * s_), cup=.2)
        if ELDER:
            for j in range(8):
                th = math.pi / 2 + (j - 3.5) * (math.tau / 10.5)
                c, s_ = math.cos(th), math.sin(th)
                petal(m, "head", hp((HC[0] + .28 * c, .02, HC[2] + .26 * s_)), hp((HC[0] + .80 * c, .10, HC[2] - .02 + .76 * s_)), .14 * HS, (.35 * c, -1, .35 * s_), c1=PETL, c2="#fff1f5", vein=PET, cup=.2)
            for j in range(5):  # a crown of golden stamens
                x = (j - 2) * .085
                top = hp((x * 1.5, -.16, 1.98 - .035 * abs(j - 2)))
                A("head", lambda P, x=x, top=top: cone(P, hp((x, -.12, 1.78)), top, .016, .016), flat(GREEN2, .04), k=.006, soft=.002)
                A("head", lambda P, top=top: ellipsoid(P, top, (.042, .042, .042)), flat(YEL, .25), k=.006, soft=.002)
    for s in (-1, 1):
        _eye(m, hb, s, .255, .03, .128, .153)
    # the collar of sepals under its chin
    for j in range(6):
        th = j * math.tau / 6 + .52
        c, s_ = math.cos(th), math.sin(th)
        petal(m, "chest", (.10 * c, .10 * s_, .93), (.40 * c, .36 * s_ - .02, .80), .11, (.35 * c, .35 * s_, 1), c1=GREEN2, c2=GREEN, vein=None, th=.022)
    # thin stem arms; each hand is a leaf
    for s in (-1, 1):
        a = ARM[s]
        S, E, Wr, d = a["S"], a["E"], a["Wr"], a["d"]
        A(f"armU{s}", lambda P, S=S, E=E: cone(P, S, E, .058, .050), stem, k=joint(S, .06, .12))
        A(f"armF{s}", lambda P, E=E, Wr=Wr: cone(P, E, Wr, .050, .046), stem, k=.03)
        petal(m, f"hand{s}", Wr - .03 * d, Wr + .27 * d, .105, (0, 1, 0), c1=GREEN, c2="#8fcf6c", vein="#b9e39a", th=.022, cup=.15)
        a["toes"] = []
        for i in range(4):
            base = Wr + .10 * d
            B(f"toe{s}{i}", f"hand{s}", base)
            a["toes"].append((base, base + .1 * d))
    # stem legs and little round root feet
    for s in (-1, 1):
        H, An = np.array([s * .13, 0, .30]), np.array([s * .14, -.01, .11])
        A(f"legU{s}", lambda P, H=H, An=An: cone(P, H, An, .085, .066), stem, k=joint(H, .08, .16))
        A(f"foot{s}", lambda P, s=s: ellipsoid(P, (s * .14, -.07, .062), (.095, .145, .062), I), flat(GREEN2, .04), k=.04)
    if not KIT:  # the skirt of petals
        rows = ((9, .20, .60, .56, .24, .17, PET, PETL),) if MID else ((10, .22, .58, .70, .10, .19, PET, PETL), (9, .20, .62, .52, .30, .16, PETL, "#fff1f5"))
        for n, r0, z0, r1, z1, w, c1, c2 in rows:
            for j in range(n):
                th = j * math.tau / n + (.2 if c1 == PET else .55)
                c, s_ = math.cos(th), math.sin(th)
                petal(m, "hips", (r0 * c, r0 * s_ * .9, z0), (r1 * c, r1 * s_ * .9, z1), w, (c, s_, .7), c1=c1, c2=c2, cup=.2)
        A("hips", lambda P: torus(P, (0, 0, .60), .225, .035, I), flat(GREEN2, .04), k=.01, soft=.003)
    if ELDER:  # petal wings
        for s in (-1, 1):
            r0 = np.array([s * .10, .22, .80])
            petal(m, f"ear{s}", r0, r0 + np.array([s * .92, .26, .58]), .27, (-s * .2, -1, .1), c1=PET, c2=PETL, th=.022, cup=.12)
            petal(m, f"ear{s}", r0 - (0, 0, .04), r0 + np.array([s * .78, .22, -.30]), .20, (-s * .2, -1, -.1), c1=PET, c2=PETL, th=.022, cup=.12)
    m.box = ((-1.25, -.85, -.03), (1.25, .95, 2.30))
    m.arms, m.tall = ARM, 2.0
    m.build(m.box, cache=cache)
    if KIND == "florabelle":  # the elder stands tall and slender on a long stem of a body
        from grow import grow
        grow(m, .36, .34, .86, wide=.86, arms=ARM)
    return m


def _eye(m, hb, s, a, b, rx, rz):
    E = hb.frame(s * a, b, k=.985, face=.5)
    ry = rx * .6
    f = m.face
    top, bot, lid = hexc("#2a1220"), hexc("#a4487a"), hexc(FACE)

    def paint(P):
        q = E.local(P)
        u, v = q[:, 0] / rx, q[:, 2] / rz
        pt = Paint(len(P), "#17100f", .45)
        lx, lz = f["look"]
        cu, cv = lx * .13 - s * .03, -.02 + lz * .13
        r = np.hypot(u - cu, v - cv)
        t = np.clip((v - cv + .85) / 1.4, 0, 1)[:, None]
        t = t * t * (3 - 2 * t)
        pt.lay(edge((r - .86) * rx), top * t + bot * (1 - t))
        pt.lay(edge((r - .52) * rx), "#070405")
        pt.lay(edge((np.hypot(u - cu + .30, (v - cv - .34) * .9) - .25) * rx), "#ffffff", .2)
        pt.lay(edge((np.hypot(u - cu - .30, v - cv + .34) - .10) * rx), "#fff4e6", .2)
        how = f["eyes"]
        if how in SHAPES:
            pt.lay(edge((np.hypot(u, v) - 1.3) * rx), lid, 0.0)
            pt.lay(edge((line2(u * s, v, SHAPES[how]) - .09) * rx), "#6a2a44", 0.0)
        else:
            blink = max(f["blink"], .5 if how == "half" else 0)
            if blink > 0:
                d = (1 - 2 * blink) - v - .22 * u * u
                pt.lay(edge(d * rz), lid, 0.0)
                pt.lay(edge(np.abs(d * rz) - .010), "#6a2a44", 0.0)
        return pt.c
    m.HA("head", lambda P: ellipsoid(P, (0, ry * .5, 0), (rx, ry, rz), E), paint, k=.006, soft=.002, over=True)


pose = RC.pose
TAIL_RUN = [0, 0]


def run(m, i, n):
    """A flower runs upright on its little root feet, leaning into it, leaf hands streaming behind."""
    a = i / n * math.tau
    s_, c_ = math.sin(a), math.cos(a)
    p = {"hips": (0, 0, .03 * abs(c_) - .01, .10 * s_, .24), "chest": (-.14 * s_, .08, 0), "head": (0, -.24 + .02 * math.cos(2 * a), 0),
         "hand": {s: (s * .30, .20 + .05 * math.sin(a + s), -.24 + .04 * math.cos(2 * a)) for s in (-1, 1)}, "open": {-1: .5, 1: .5},
         "leg": {1: .85 * s_, -1: -.85 * s_}, "tail": (0, 0), "ear": {s: (.30 * math.sin(2 * a) if ELDER else .08 * math.sin(2 * a - .8)) for s in (-1, 1)},
         "eyes": "open", "mouth": "open", "look": (.25, 0)}
    if ELDER:  # Florabelle has wings: in a hurry it lifts off and flies, petal wings beating, feet trailing
        p["ear"] = {s: (.50 if i % 2 == 0 else -.40) for s in (-1, 1)}
        p["leg"] = {1: -.40 + .06 * s_, -1: -.40 - .06 * s_}
        p["hips"] = (0, 0, 0, 0, .42)
        p["head"] = (0, -.42, 0)
        return p, {"lift": TALL * .24 / .0112 + 2.2 * math.sin(2 * a), "sx": 1.02, "sy": .99}
    return p, {"lift": 5 * abs(s_), "sx": 1 - .02 * abs(s_), "sy": 1 + .03 * abs(s_)}


def spin(m, i, n):
    """Its attack is a twirl: a little wind-up, then it spins right round with its leaf hands flung out wide."""
    u = i / (n - 1)
    w = min(1.0, max(0.0, (u - .16) / .62))
    w = w * w * (3 - 2 * w)
    k = math.sin(math.pi * w)
    coil = math.sin(math.pi * min(1.0, u / .22)) if u < .22 else 0.0
    p = {"hips": (0, 0, .05 * k - .04 * coil, 0, .06 * k), "chest": (.25 * coil, 0, 0), "head": (.15 * coil, -.05 * k, 0),
         "hand": {s: (s * (.24 + .22 * k), -.06, -.36 + .40 * k) for s in (-1, 1)}, "pole": {s: (s * .5, .8, -.3) for s in (-1, 1)}, "open": {-1: 1.0, 1: 1.0},
         "leg": {1: .25 * k, -1: -.25 * k}, "tail": (0, 0), "ear": {s: (-.5 * k if ELDER else .15 * k) for s in (-1, 1)},
         "eyes": "happy" if .2 < u < .8 else "open", "mouth": "open" if .15 < u < .85 else "shut"}
    return p, {"face": 1.0 - coil * .5 + w * math.tau, "sy": 1 + .04 * k - .03 * coil, "sx": 1 - .02 * k + .02 * coil, "along": 12 * math.sin(math.pi * u) ** 2, "lift": 3 * k}


MOVES = {"run": run, "punch": spin}
STAGE_MOVES = {"run": run}
