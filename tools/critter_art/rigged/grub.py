import os
"""The ember grub family, on the raccoon's rig: Glowgrub (a plump grub that glows softly), Ashcoon (a charred cocoon,
glowing through its cracks), Embermoth (a furry moth, wings edged with little flames).
Grub: soft, ringed, creamy. Cocoon: matt charcoal with ember-orange cracks. Moth: plush fur, a pale ruff, feathered antennae."""
import math, os
import numpy as np
from model import *
import raccoon as RC
from raccoon import joint, SHAPES

STAGE = os.environ.get("GRUB", "glowgrub")
KIND = {"glowgrub": 0, "ashcoon": 1, "embermoth": 2}[STAGE]
FUR_ = ("#f4d79a", "#3d3638", "#c9643a")[KIND]
PALE = ("#ffc46a", "#4a4244", "#fff0d8")[KIND]
DARK = ("#9a6a3a", "#2a2527", "#7a3a24")[KIND]
NOSE, PINK = "#3a2418", ("#f59a8a", "#c8584a", "#f7a08a")[KIND]
G = (.10, .03, 0.0)[KIND]
EMBER, EMBER2 = "#ff8a22", "#ffd24a"
HC, HR = (0, -.02, 1.32), (.61, .55, .51)  # a little wider and flatter than the raccoon's
ARM = {s: dict(S=np.array([s * .31, -.02, .74]), d=np.array([s * .766, 0, -.643]), L1=.25, L2=.24) for s in (-1, 1)}
NAME = STAGE
ELDER = KIND == 2
HS = (1.0, .95, .86)[KIND]  # the head grows less than the body
TALL = (1.45, 1.65, 1.85)[KIND]
NECK = np.array([0, 0, .92], np.float32)
MID = KIND == 1


def build(cache=None):
    m = Model(NAME)
    I = Frame()
    hb = Ball(I, HC, HR)
    bb = Ball(I, (0, 0, .52), (.38, .34, .40))
    B = m.bone
    B("hips", None, (0, 0, .40))
    B("chest", "hips", (0, 0, .56))
    B("head", "chest", (0, 0, .92))
    for s in (-1, 1):
        a = ARM[s]
        a["E"] = a["S"] + a["L1"] * a["d"]
        a["Wr"] = a["E"] + a["L2"] * a["d"]
        B(f"ear{s}", "head", tuple(NECK + (np.array([s * .22, -.06, 1.76]) - NECK) * HS))
        B(f"armU{s}", "chest", a["S"])
        B(f"armF{s}", f"armU{s}", a["E"])
        B(f"hand{s}", f"armF{s}", a["Wr"])
        B(f"wing{s}", "chest", (s * .22, .30, .86))
        B(f"legU{s}", "hips", (s * .19, 0, .32))
        B(f"foot{s}", f"legU{s}", (s * .20, -.01, .12))
    # the tail: long and thick at the root, lying low behind and curling round to one side, the tip lifted
    if KIND == 0:  # the grub's tail end: two more plump rings trailing behind
        tp = spline([(0, .24, .30), (0, .40, .20), (0, .56, .15), (0, .70, .13), (0, .80, .13)], 12)
    else:
        tp = spline([(0, .10, .40), (0, .14, .40), (0, .18, .40), (0, .22, .40), (0, .25, .40)], 12)
    for i in range(4):
        B(f"tail{i}", "hips" if i == 0 else f"tail{i - 1}", tp[i * 3])
    f = m.face
    f.update(look=(0, 0), blink=0, eyes="open", mouth="shut")
    mouth = curve2([(-.07, -.170), (-.035, -.198), (0, -.206), (.035, -.198), (.07, -.170)])
    m.sc.short.append((hb.at(0, -.16), .17))

    def cracks(P, pt):
        q = P * 7
        n = np.sin(q[:, 0] * 1.9 + np.sin(q[:, 2] * 2.3 + q[:, 1]) * 1.8) + np.sin(q[:, 2] * 2.1 + np.sin(q[:, 0] * 1.7 - q[:, 1] * 1.3) * 1.8)
        pt.lay(edge(np.abs(n) - .16, .10), EMBER, .3)
        pt.lay(edge(np.abs(n) - .05, .04), EMBER2, .3)
        return pt

    def head_paint(P):
        a, b = hb.ab(P)
        x = np.abs(a)
        pt = Paint(len(P), FUR_, G)
        if KIND == 1:
            cracks(P, pt)
            pt.lay(edge(ell2(a, b, 0, -.05, .46, .26), .06), FUR_, G)  # the face stays clear
        if KIND == 2:
            pt.lay(edge(ell2(x, b, 0, -.26, .30, .15), .05), PALE)
        pt.lay(.8 * edge(ell2(x, b, .43, -.14, .09, .055), .04), PINK)
        if f["mouth"] == "open":
            d = np.maximum(ell2(a, b, 0, -.215, .050, .055), b + .185)
            pt.lay(edge(d), "#5b1f2b")
            pt.lay(edge(np.maximum(ell2(a, b, 0, -.250, .030, .022), d)), "#f08a96")
        else:
            pt.lay(edge(line2(a, b, mouth) - .010), NOSE if KIND != 1 else EMBER)
        return pt.c

    def body_paint(P):
        a, b = bb.ab(P)
        pt = Paint(len(P), FUR_, G)
        if KIND == 0:  # rings, and the glow in its belly
            pt.lay(.5 * edge(np.abs((P[:, 2] * 5.2) % 1 - .5) - .06, .05), DARK)
            pt.lay(.85 * edge(ell2(a, b, 0, -.04, .22, .30), .12), PALE)
        elif KIND == 1:
            cracks(P, pt)
        else:
            pt.lay(.5 * edge(np.abs((P[:, 2] * 6.5) % 1 - .5) - .12, .05), DARK)
        return pt.c

    A = m.add
    hx = lambda P: (P - NECK) / HS + NECK
    hp = lambda p: tuple(NECK + (np.asarray(p, np.float32) - NECK) * HS)

    def HA(bone, fn, paint, **kw):
        m.add(bone, lambda P: fn(hx(P)) * HS, lambda P: paint(hx(P)), **kw)
    m.HA = HA
    A("hips", lambda P: ellipsoid(P, (0, -.01, .42), (.39, .35, .32), I), body_paint)
    A("chest", lambda P: ellipsoid(P, (0, 0, .65), (.31, .28, .33), I), body_paint, k=.16)
    tr = np.interp(np.linspace(0, 1, 13), [0, .5, 1], [.22, .17, .11]) if KIND == 0 else np.full(13, .05)

    def tail_paint(P):
        t = along(P, tp)
        return Paint(len(P), FUR_, G).lay(.5 * edge(np.abs((t * 3.2) % 1 - .5) - .06, .05), DARK).lay(.6 * edge(.5 - t, .5), PALE).c

    def tail_w(P):
        t = along(P, tp) * 4
        return {f"tail{i}": np.clip(1 - np.abs(t - (i + .9)) / 1.0, 0, 1) if i < 3 else np.clip(t - 2.9, 0, 1) for i in range(4)}
    A(tail_w, lambda P: tube(P, tp, tr, .06), tail_paint, k=joint((0, .26, .34), .10, .18))
    HA("head", lambda P: ellipsoid(P, HC, HR, I), head_paint, k=.05)
    for s in (-1, 1):
        HA("head", lambda P, s=s: ellipsoid(P, (s * .26, -.10, 1.18), (.33, .31, .25), I), head_paint, k=.22)
    if KIND == 1:  # the cocoon's stalk
        st = spline([(0, 0, 1.80), (0, .02, 1.94), (.04, .04, 2.04), (.10, .05, 2.10)], 8)
        HA("head", lambda P: tube(P, st, np.linspace(.06, .04, 9), .0), flat(DARK, .03), k=.04)
    if KIND == 2:  # a little nose
        HA("head", lambda P: ellipsoid(P, (0, -.565, 1.25), (.05, .035, .035), I), flat(NOSE, .5), k=.012, soft=.002, over=True)
    for s in (-1, 1):
        _eye(m, hb, s, .26, .03, .125, .150)
        if KIND == 1:
            continue
        ear = Frame((s * .22, -.06, 1.76), rot(roll=s * .45))
        if KIND == 0:  # antennae with round tips
            HA(f"ear{s}", lambda P, ear=ear: cone(P, ear.to_world((0, 0, -.04)), ear.to_world((0, 0, .30)), .030, .024), flat(DARK, .1), k=.03)
            HA(f"ear{s}", lambda P, ear=ear: ellipsoid(P, ear.to_world((0, 0, .33)), (.065, .065, .065)), flat("#e08a3a", .2), k=.02)
        else:  # feathered antennae
            HA(f"ear{s}", lambda P, ear=ear: cone(P, ear.to_world((0, 0, -.04)), ear.to_world((0, 0, .40)), .026, .016), flat(DARK), k=.03)
            for j_ in range(5):
                z = .08 + j_ * .07
                for sd in (-1, 1):
                    HA(f"ear{s}", lambda P, ear=ear, z=z, sd=sd, j_=j_: cone(P, ear.to_world((0, 0, z)), ear.to_world((sd * (.11 - .012 * j_), 0, z + .06)), .018, .012), flat(DARK), k=.02)
    # arms as the raccoon's, so every move fits; the paws are webbed, dark, with soft pads on the palm
    for s in (-1, 1):
        a = ARM[s]
        S, E, Wr, d = a["S"], a["E"], a["Wr"], a["d"]

        def arm_paint(P, Wr=Wr, d=d):
            return Paint(len(P), FUR_, G).lay(edge(-((P - Wr) @ d) - .035, .04), DARK).c
        A(f"armU{s}", lambda P, S=S, E=E: cone(P, S, E, .104, .090), arm_paint, k=joint(S, .09, .15))
        A(f"armF{s}", lambda P, E=E, Wr=Wr: cone(P, E, Wr, .090, .080), arm_paint, k=.045)
        palm = Wr + .055 * d

        def pad_paint(P, palm=palm, d=d):
            q = P - palm
            fr = q[:, 1]
            lat = np.linalg.norm(q - np.outer(q @ d, d) - np.outer(q[:, 1], [0, 1, 0]), axis=1)
            return Paint(len(P), DARK, G).c
        A(f"hand{s}", lambda P, palm=palm: ellipsoid(P, palm, (.094, .066, .094)), pad_paint, k=.04)
        a["toes"] = []
        m.sc.short.append((palm + .05 * d, .10))
        w = np.array([s * .643, 0, .766])
        for i in range(4):
            u = (i - 1.5) / 1.5
            base = palm + (.050 - .012 * u * u) * d + u * .060 * w
            tip = base + (.068 - .012 * u * u) * (d + u * .30 * w)
            B(f"toe{s}{i}", f"hand{s}", base)
            a["toes"].append((base, tip))
            A(f"toe{s}{i}", lambda P, base=base, tip=tip: cone(P, base, tip, .038, .032), flat(DARK, G), k=.035)
    # short legs, broad webbed feet
    for s in (-1, 1):
        H, An = np.array([s * .19, 0, .32]), np.array([s * .20, -.01, .12])
        A(f"legU{s}", lambda P, H=H, An=An: cone(P, H, An, .15, .128), flat(FUR_, G), k=joint(H, .10, .2))
        A(f"foot{s}", lambda P, s=s: ellipsoid(P, (s * .20, -.10, .072), (.135, .20, .072), I), flat(DARK, G), k=.05)
        m.sc.short.append((np.array([s * .20, -.20, .07]), .10))
    m.box = ((-1.1, -.9, -.03), (1.25, 1.2, 2.35))
    if KIND == 2:  # a pale ruff, and four wings edged with little flames
        A("chest", lambda P: torus(P, (0, -.01, .90), .25, .09, I, (1, 1, .8)), flat(PALE), k=.03)
        for s in (-1, 1):
            for up, (cx, cz, rx, rz, tl) in enumerate(((.62, .62, .34, .26, -.25), (.70, 1.10, .46, .36, .30))):
                wf = Frame((s * cx, .30, cz), rot(yaw=-s * .35, roll=-s * tl))

                def wing(P, wf=wf, rx=rx, rz=rz):
                    q = wf.local(P)
                    r = np.hypot(q[:, 0] / rx, q[:, 2] / rz)
                    ang = np.arctan2(q[:, 2], q[:, 0])
                    pt = Paint(len(P), "#e8873a", .05)
                    pt.lay(edge(np.hypot((q[:, 0]) / rx - .1, q[:, 2] / rz) - .35, .15), "#f6b24a", .05)
                    pt.lay(edge(.80 + .06 * np.sin(ang * 9) - r, .04), EMBER2, .25)
                    pt.lay(edge(.93 + .05 * np.sin(ang * 9) - r, .03), "#ff6a1a", .25)
                    return pt.c
                A(f"wing{s}", lambda P, wf=wf, rx=rx, rz=rz: (ellipsoid(P, (0, 0, 0), (rx, .035, rz), wf) + .012 * np.sin(np.arctan2(wf.local(P)[:, 2], wf.local(P)[:, 0]) * 9) * np.clip(np.hypot(wf.local(P)[:, 0] / rx, wf.local(P)[:, 2] / rz), 0, 1)).astype(np.float32), wing, k=.02, soft=.003)
        m.box = ((-1.3, -.9, -.03), (1.3, 1.2, 2.35))
    m.arms, m.tall = ARM, 2.0
    return m.build(m.box, cache=cache)


def _eye(m, hb, s, a, b, rx, rz):
    E = hb.frame(s * a, b, k=.985, face=.5)
    ry = rx * .6
    f = m.face
    m.sc.short.append((NECK + (E.to_world((0, 0, 0)) - NECK) * HS, rz * 1.5))
    top, bot, lid = hexc("#1e120c"), hexc(("#8a5a2a", "#ff9a2a", "#8a4a2a")[KIND]), hexc(FUR_)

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
            pt.lay(edge((line2(u * s, v, SHAPES[how]) - .09) * rx), "#2a1a14", 0.0)
        else:
            blink = max(f["blink"], .5 if how == "half" else 0)
            if blink > 0:
                d = (1 - 2 * blink) - v - .22 * u * u
                pt.lay(edge(d * rz), lid, 0.0)
                pt.lay(edge(np.abs(d * rz) - .010), "#17121d", 0.0)
        return pt.c
    m.HA("head", lambda P: ellipsoid(P, (0, ry * .5, 0), (rx, ry, rz), E), paint, k=.006, soft=.002, over=True)


FOLD = float(os.environ.get('FOLD', '.5'))


def pose(m, p):
    """The raccoon's pose, plus the moth's wings: they beat forward and back through p["flap"], and fold when it is down."""
    p = p or {}
    if KIND != 2:
        return RC.pose(m, p)
    beat, air = math.sin(p.get("flap", .25) * 2 * math.pi), p.get("air", 1.0)
    extra = {f"wing{s}": rot(yaw=s * (air * (.35 + .40 * beat) + (1 - air) * (FOLD * (1 - p.get('flat', 0)) + .06 * beat * (1 - p.get('flat', 0))))) for s in (-1, 1)}
    fk = m.fk
    m.fk = lambda local, root=(np.eye(3), np.zeros(3)): fk({**local, **extra}, root)
    try:
        return RC.pose(m, p)
    finally:
        m.fk = fk


def _glide(lean, kick):
    def move(m, i, n):
        f = 2 * math.pi * i / n
        return {"hips": (0, 0, 0, 0, lean), "chest": (0, .04 * math.sin(f), 0), "head": (0, -lean * .7, .03 * math.sin(f)),
                "leg": {1: .25 + kick * math.sin(f), -1: .25 - kick * math.sin(f)}, "ear": {1: .12 * math.sin(f), -1: -.12 * math.sin(f)}}, {}
    return move


if KIND == 2:  # it flies: hovering on beating wings, leaning into the air to go somewhere
    HOVER, FLAP = .38, 4
    FLY = {"run"}  # legs and wings: it walks, and takes off to run
    MOVES = {"run": _glide(.30, .10)}

FUR = {"length": .030, "count": 20000, "kids": 14, "width": .0045} if KIND == 2 else None

TAIL_RUN = [.0, .0]
