import os
"""The candle family, on the raccoon's rig: Wickling (a little candle, its flame a tuft of hair), Lanternkin (wears a
lantern that shields its flame), Chandelord (a chandelier: brass arms, little candles, crystal drops).
Wax: creamy, soft sheen, a melted rim with drips running down; the flame rides the ear bones so it flickers."""
import math, os
import numpy as np
from model import *
import raccoon as RC
from raccoon import joint, SHAPES

STAGE = os.environ.get("CANDLE", "wickling")
FUR_, PALE, DARK, NOSE, PINK = "#f3e6c4", "#fffaf0", "#ead9b0", "#3a2a20", "#f5a8a0"
G, BRASS, WOOD = .16, "#c99a3a", "#8a5a34"
K = {"wickling": 0, "lanternkin": 1, "chandelord": 2}[os.environ.get("CANDLE", "wickling")]
RAD, TOP = (.58, .50, .40)[K], (1.60, 1.80, 2.10)[K]  # a squat tea light, a pillar candle, a tall taper
HC, HR = (0, -.02, (TOP + .92) / 2), (RAD + .02, RAD + .02, (TOP - .92) / 2 + .02)  # a little wider and flatter than the raccoon's
ARM = {s: dict(S=np.array([s * .31, -.02, .74]), d=np.array([s * .766, 0, -.643]), L1=.25, L2=.24) for s in (-1, 1)}
NAME = STAGE
ELDER = STAGE == "chandelord"
HS = {"wickling": 1.0, "lanternkin": .93, "chandelord": .95}[STAGE]  # the head grows less than the body
TALL = {"wickling": 1.35, "lanternkin": 1.72, "chandelord": 1.85}[STAGE]
NECK = np.array([0, 0, .92], np.float32)
MID = STAGE == "lanternkin"


def flame_paint(b0, t0):
    b0, t0 = np.asarray(b0, np.float32), np.asarray(t0, np.float32)

    def paint(P):
        t = np.clip(((P - b0) @ (t0 - b0)) / ((t0 - b0) @ (t0 - b0)), 0, 1)
        r = np.linalg.norm(P - b0 - np.outer(t, t0 - b0), axis=1)
        return Paint(len(P), "#ff8a1e", .3).lay(np.clip(1.5 * t - .1, 0, 1), "#ffc93a", .3).lay(edge(r - .035 * (1 - t), .02) * (t < .7), "#fff3b0", .3).c
    return paint


def flame(P, b0, L, r):
    """A teardrop: round at the bottom, drawn up to a point."""
    b0 = np.asarray(b0, np.float32)
    return smin(ellipsoid(P, b0 + (0, 0, r), (r, r, r)), cone(P, b0 + (0, 0, r), b0 + (0, 0, L), r * .82, .008), .03)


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
        B(f"ear{s}", "head", tuple(NECK + (np.array([0, 0, TOP + .04 + .02 * s]) - NECK) * HS))
        B(f"armU{s}", "chest", a["S"])
        B(f"armF{s}", f"armU{s}", a["E"])
        B(f"hand{s}", f"armF{s}", a["Wr"])
        B(f"legU{s}", "hips", (s * .19, 0, .32))
        B(f"foot{s}", f"legU{s}", (s * .20, -.01, .12))
    # the tail: long and thick at the root, lying low behind and curling round to one side, the tip lifted
    tp = spline([(0, .10, .40), (0, .14, .40), (0, .18, .40), (0, .22, .40), (0, .25, .40)], 12)  # no tail: the bones stay inside
    for i in range(4):
        B(f"tail{i}", "hips" if i == 0 else f"tail{i - 1}", tp[i * 3])
    f = m.face
    f.update(look=(0, 0), blink=0, eyes="open", mouth="shut")
    mouth = curve2([(-.07, -.170), (-.035, -.198), (0, -.206), (.035, -.198), (.07, -.170)])
    m.sc.short.append((hb.at(0, -.16), .17))


    def head_paint(P):
        a, b = hb.ab(P)
        x = np.abs(a)
        pt = Paint(len(P), FUR_, G)
        ang = np.arctan2(P[:, 0], -P[:, 1])
        drip = TOP - .14 - (.6, 1, 1.5)[K] * (.10 * np.sin(ang * 5 + .6) + .07 * np.sin(ang * 9 + 2.0) + .04 * np.sin(ang * 13))
        pt.lay(edge(drip - P[:, 2], .012), PALE, .22)  # the melted rim, running down in drips
        pt.lay(.8 * edge(ell2(x, b, .40, -.15, .09, .055), .04), PINK)
        if f["mouth"] == "open":
            d = np.maximum(ell2(a, b, 0, -.215, .050, .055), b + .185)
            pt.lay(edge(d), "#5b1f2b")
            pt.lay(edge(np.maximum(ell2(a, b, 0, -.250, .030, .022), d)), "#f08a96")
        else:
            pt.lay(edge(line2(a, b, mouth) - .010), "#6a4030")
        return pt.c

    def body_paint(P):
        a, b = bb.ab(P)
        return Paint(len(P), BRASS, .4).c if K == 2 else Paint(len(P), FUR_, G).c

    A = m.add
    hx = lambda P: (P - NECK) / HS + NECK
    hp = lambda p: tuple(NECK + (np.asarray(p, np.float32) - NECK) * HS)

    def HA(bone, fn, paint, **kw):
        m.add(bone, lambda P: fn(hx(P)) * HS, lambda P: paint(hx(P)), **kw)
    m.HA = HA
    A("hips", lambda P: ellipsoid(P, (0, -.01, .42), (.36, .33, .32), I), body_paint)
    A("chest", lambda P: ellipsoid(P, (0, 0, .65), (.31, .28, .33), I), body_paint, k=.16)
    tr = np.full(13, .05)

    def tail_paint(P):
        t = along(P, tp)
        return Paint(len(P), FUR_, G).c

    def tail_w(P):
        t = along(P, tp) * 4
        return {f"tail{i}": np.clip(1 - np.abs(t - (i + .9)) / 1.0, 0, 1) if i < 3 else np.clip(t - 2.9, 0, 1) for i in range(4)}
    A(tail_w, lambda P: tube(P, tp, tr, .06), tail_paint, k=joint((0, .26, .34), .10, .18))
    # head: a stout candle, flat on top with a melted rim, drips down its sides, a wick and the flame
    HA("head", lambda P: np.maximum(cone(P, (0, 0, .92 + RAD), (0, 0, TOP - .2), RAD, RAD - .02), P[:, 2] - TOP).astype(np.float32), head_paint, k=.05)
    HA("head", lambda P: torus(P, (0, 0, TOP - .03), RAD - .08, .055, I), flat(PALE, .22), k=.05)
    for a_, dz, r in ((.5, .30, .06), (1.9, .22, .05), (2.9, .36, .06), (4.1, .26, .055), (5.3, .20, .05)):
        HA("head", lambda P, a_=a_, dz=dz, r=r: cone(P, (math.sin(a_) * (RAD - .03), -math.cos(a_) * (RAD - .03), TOP - .08), (math.sin(a_) * (RAD - .01), -math.cos(a_) * (RAD - .01), TOP - .08 - dz * (.6, 1, 1.6)[K]), r * .8, r), flat(PALE, .22), k=.04)
    HA("head", lambda P: cone(P, (0, 0, TOP - .04), (0, 0, TOP + .07), .018, .016), flat(NOSE), k=.01, soft=.002)
    F0 = np.array([0, 0, TOP + .03], np.float32)
    HA("ear1", lambda P: flame(P, F0, (.36, .50, .60)[K], (.10, .13, .14)[K]), flame_paint(F0, F0 + (0, 0, (.36, .50, .60)[K])), k=.01, soft=.004)
    for s in (-1, 1):
        _eye(m, hb, s, (.27, .25, .22)[K], (.0, .02, -.06)[K], (.125, .115, .10)[K], (.150, .138, .125)[K])
    # arms as the raccoon's, so every move fits; the paws are webbed, dark, with soft pads on the palm
    for s in (-1, 1):
        a = ARM[s]
        S, E, Wr, d = a["S"], a["E"], a["Wr"], a["d"]

        def arm_paint(P, Wr=Wr, d=d):
            return Paint(len(P), FUR_, G).c
        A(f"armU{s}", lambda P, S=S, E=E: cone(P, S, E, .104, .090), arm_paint, k=joint(S, .09, .15))
        A(f"armF{s}", lambda P, E=E, Wr=Wr: cone(P, E, Wr, .090, .080), arm_paint, k=.045)
        palm = Wr + .055 * d

        def pad_paint(P, palm=palm, d=d):
            q = P - palm
            fr = q[:, 1]
            lat = np.linalg.norm(q - np.outer(q @ d, d) - np.outer(q[:, 1], [0, 1, 0]), axis=1)
            return Paint(len(P), FUR_, G).c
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
            A(f"toe{s}{i}", lambda P, base=base, tip=tip: cone(P, base, tip, .040, .036), flat(FUR_, G), k=.04)
    # short legs, broad webbed feet
    for s in (-1, 1):
        H, An = np.array([s * .19, 0, .32]), np.array([s * .20, -.01, .12])
        A(f"legU{s}", lambda P, H=H, An=An: cone(P, H, An, .15, .128), flat(FUR_, G), k=joint(H, .10, .2))
        A(f"foot{s}", lambda P, s=s: ellipsoid(P, (s * .20, -.10, .072), (.135, .20, .072), I), flat(DARK, G), k=.05)
        m.sc.short.append((np.array([s * .20, -.20, .07]), .10))
    m.box = ((-1.1, -.9, -.03), (1.25, 1.0, 2.35))
    if MID:  # the lantern: a wooden base ring at the neck, four posts, a roof with a carrying ring
        LR, Z0, Z1 = .66, 1.00, 2.30
        HA("head", lambda P: torus(P, (0, 0, Z0), LR, .05, I), flat(WOOD, .08), k=.01, soft=.003)
        HA("head", lambda P: ellipsoid(P, (0, 0, Z0), (LR, LR, .035), I), flat("#7a4c2a", .08), k=.01, soft=.003)
        for a_ in (.79, 2.36, 3.93, 5.50):
            HA("head", lambda P, a_=a_: cone(P, (math.sin(a_) * LR, -math.cos(a_) * LR, Z0), (math.sin(a_) * LR * .92, -math.cos(a_) * LR * .92, Z1), .028, .028), flat(WOOD, .08), k=.01, soft=.003)
        HA("head", lambda P: ellipsoid(P, (0, 0, Z1 + .03), (LR + .06, LR + .06, .075), I), flat(WOOD, .08), k=.01, soft=.003)
        HA("head", lambda P: ellipsoid(P, (0, 0, Z1 + .10), (.30, .30, .07), I), flat("#7a4c2a", .08), k=.01, soft=.003)
        hf = Frame((0, 0, Z1 + .22), rot(pitch=math.pi / 2))
        HA("head", lambda P: torus(P, (0, 0, 0), .10, .024, hf), flat(BRASS, .4), k=.008, soft=.002)
        m.box = ((-1.1, -.9, -.03), (1.25, 1.0, 2.75))
    if ELDER:  # the chandelier: a brass ring, four arms curling up, each with a cup, a little candle, a crystal drop
        A("chest", lambda P: torus(P, (0, 0, .90), .30, .035, I), flat(BRASS, .4), k=.01, soft=.003)
        for a_ in (.62, 1.57, 2.52, 3.76, 4.71, 5.66):
            ux, uy = math.sin(a_), -math.cos(a_)
            pts = spline([(ux * .30, uy * .30, .92), (ux * .58, uy * .58, .84), (ux * .86, uy * .86, .98), (ux * .90, uy * .90, 1.20)], 8)
            cup = np.array([ux * .90, uy * .90, 1.22], np.float32)
            A("chest", lambda P, pts=pts: tube(P, pts, np.full(9, .028), .0), flat(BRASS, .4), k=.01, soft=.003)
            A("chest", lambda P, cup=cup: ellipsoid(P, cup, (.085, .085, .035), I), flat(BRASS, .4), k=.01, soft=.003)
            A("chest", lambda P, cup=cup: np.maximum(cone(P, cup, cup + (0, 0, .24), .058, .055), P[:, 2] - cup[2] - .27).astype(np.float32), flat(FUR_, G), k=.01, soft=.003)
            f0 = cup + (0, 0, .27)
            A("chest", lambda P, f0=f0: flame(P, f0, .22, .055), flame_paint(f0, f0 + (0, 0, .22)), k=.006, soft=.003)
            dr = np.array([ux * .72, uy * .72, .70], np.float32)
            A("chest", lambda P, dr=dr: smin(ellipsoid(P, dr, (.040, .040, .050)), cone(P, dr, dr + (0, 0, .11), .030, .006), .02), flat("#bfe6f5", .5), k=.006, soft=.003)
            A("chest", lambda P, dr=dr, ux=ux, uy=uy: cone(P, dr + (0, 0, .10), (ux * .70, uy * .70, .88), .006, .006), flat(BRASS, .4), k=.004, soft=.002)
        m.box = ((-1.3, -1.2, -.03), (1.3, 1.2, 2.55))
    m.arms, m.tall = ARM, 2.0
    return m.build(m.box, cache=cache)


def _eye(m, hb, s, a, b, rx, rz):
    E = hb.frame(s * a, b, k=.985, face=.5)
    ry = rx * .6
    f = m.face
    m.sc.short.append((NECK + (E.to_world((0, 0, 0)) - NECK) * HS, rz * 1.5))
    top, bot, lid = hexc("#1e120c"), hexc("#8a5a2a"), hexc(FUR_)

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


pose = RC.pose
FUR = None  # wax

TAIL_RUN = [.0, .0]


def _drift(lean):
    def move(m, i, n):
        f = 2 * math.pi * i / n
        return {"hips": (0, 0, 0, 0, lean), "chest": (0, .03 * math.sin(f), .04 * math.sin(f)), "head": (0, -lean * .7, .04 * math.sin(f + .6)),
                "leg": {1: .18 + .05 * math.sin(f), -1: .18 - .05 * math.sin(f)}, "ear": {1: .22 * math.sin(f * 2), -1: 0}}, {}
    return move


if K >= 1:  # the lantern and the chandelier float: a slow drift up and down, the flame trailing
    HOVER, FLAP = float(os.environ.get("HOV", (.0, .30, .24)[K])), 8
    MOVES = {"walk": _drift(.08), "run": _drift(.24)}
