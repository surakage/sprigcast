"""The mole family, on the raccoon's rig (same bones, pose keys and arm lengths, so every move works):
Geodig (pup, a cracked geode for a nose), Amethole (studded with purple crystals), Cavernking (carries a crystal
cave on its back). A mole is a plump velvet barrel: short dark plush fur, a pointed pink snout, no outer ears to
speak of, a stub of a pink tail, and two great pink digging spades with long pale claws."""
import math, os
import numpy as np
from model import *
import raccoon as RC
from raccoon import joint, SHAPES

STAGE = os.environ.get("MOLE", "geodig")
FUR_, PALE, DARK, NOSE, PINK = "#5d4c58", "#7a6672", "#eba3ad", "#2a1a14", "#f08fa0"
CLAW, ROCK, GEM, GEM2 = "#f6ead8", "#8d8a8f", "#8f5fd6", "#c9a8f5"
K = {"geodig": 0, "amethole": 1, "cavernking": 2}[STAGE]
HC, HR = (0, -.02, 1.32), ((.61, .55, .51), (.54, .55, .57), (.68, .57, .50))[K]
BW = (1.0, 1.10, 1.30)[K]  # how broad the body is
SN = (0.0, .10, .16)[K]  # how much longer the snout is
ARM = {s: dict(S=np.array([s * .31, -.02, .74]), d=np.array([s * .766, 0, -.643]), L1=.25, L2=.24) for s in (-1, 1)}
NAME = STAGE
ELDER = STAGE == "cavernking"
HS = (1.0, .84, .74)[K]  # the head grows less than the body
TALL = (1.40, 1.72, 2.02)[K]
NECK = np.array([0, 0, .92], np.float32)
MID = STAGE == "amethole"


def crystal(P, base, tip, r):
    """A six-sided crystal from base to a pointed tip."""
    base, tip = np.asarray(base, np.float32), np.asarray(tip, np.float32)
    ax = tip - base
    L = np.linalg.norm(ax)
    ax = ax / L
    u = np.cross(ax, [0, 1, 0] if abs(ax[1]) < .9 else [1, 0, 0])
    u /= np.linalg.norm(u)
    v = np.cross(ax, u)
    q = P - base
    t, a, b = q @ ax, q @ u, q @ v
    side = np.max([np.abs(a * math.cos(k) + b * math.sin(k)) for k in (0, math.pi / 3, 2 * math.pi / 3)], axis=0)
    rad = r * np.clip((L - t) / (.30 * L), 0, 1)
    return np.maximum(np.maximum(side - rad, -t - .02), t - L).astype(np.float32) * .8


def gem(base, tip):
    base, tip = np.asarray(base, np.float32), np.asarray(tip, np.float32)

    def paint(P):
        t = np.clip(((P - base) @ (tip - base)) / ((tip - base) @ (tip - base)), 0, 1)
        return Paint(len(P), GEM, .45).lay(np.clip((t - .2) / .8, 0, 1) * .85, GEM2, .45).c
    return paint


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
        B(f"ear{s}", "head", tuple(NECK + (np.array([s * .47, .06, 1.58]) - NECK) * HS))
        B(f"armU{s}", "chest", a["S"])
        B(f"armF{s}", f"armU{s}", a["E"])
        B(f"hand{s}", f"armF{s}", a["Wr"])
        B(f"legU{s}", "hips", (s * .19, 0, .32))
        B(f"foot{s}", f"legU{s}", (s * .20, -.01, .12))
    # the tail: long and thick at the root, lying low behind and curling round to one side, the tip lifted
    tp = spline([(0, .28, .30), (.03, .40, .27), (.06, .50, .27), (.08, .58, .30), (.09, .64, .35)], 12)
    for i in range(4):
        B(f"tail{i}", "hips" if i == 0 else f"tail{i - 1}", tp[i * 3])
    f = m.face
    f.update(look=(0, 0), blink=0, eyes="open", mouth="shut")
    mouth = curve2([(-.058, -.226), (-.030, -.248), (0, -.230), (.030, -.248), (.058, -.226)])
    m.sc.short.append((hb.at(0, -.16), .17))

    def head_paint(P, base=FUR_, gl=0.0):
        a, b = hb.ab(P)
        x = np.abs(a)
        pt = Paint(len(P), base, gl)
        pt.lay(.8 * edge(ell2(x, b, .44, -.13, .10, .06), .04), PINK)  # blush
        if f["mouth"] == "open":
            d = np.maximum(ell2(a, b, 0, -.262, .050, .055), b + .232)
            pt.lay(edge(d), "#5b1f2b")
            pt.lay(edge(np.maximum(ell2(a, b, 0, -.298, .030, .022), d)), "#f08a96")
        else:
            pt.lay(edge(line2(a, b, mouth) - .010), "#6a3040")
        return pt.c

    def snout_paint(P):
        return head_paint(P, DARK, .05)

    def body_paint(P):
        a, b = bb.ab(P)
        return Paint(len(P), FUR_).lay(.7 * edge(ell2(a, b, 0, -.02, .22, .30), .08), PALE).c

    A = m.add
    hx = lambda P: (P - NECK) / HS + NECK
    hp = lambda p: tuple(NECK + (np.asarray(p, np.float32) - NECK) * HS)

    def HA(bone, fn, paint, **kw):
        m.add(bone, lambda P: fn(hx(P)) * HS, lambda P: paint(hx(P)), **kw)
    m.HA = HA
    A("hips", lambda P: ellipsoid(P, (0, -.01, .42), (.42 * BW, .38 * BW, .34), I), body_paint)
    A("chest", lambda P: ellipsoid(P, (0, 0, .65), (.34 * BW, .31 * BW, .33 + .03 * K), I), body_paint, k=.16)
    tr = np.interp(np.linspace(0, 1, 13), [0, .5, 1], [.075, .055, .028])

    def tail_paint(P):
        t = along(P, tp)
        return Paint(len(P), FUR_).lay(edge((.22 - t) * .3, .03), DARK, .05).c

    def tail_w(P):
        t = along(P, tp) * 4
        return {f"tail{i}": np.clip(1 - np.abs(t - (i + .9)) / 1.0, 0, 1) if i < 3 else np.clip(t - 2.9, 0, 1) for i in range(4)}
    A(tail_w, lambda P: tube(P, tp, tr, .06), tail_paint, k=joint((0, .26, .34), .10, .18))
    # head: one ball, soft cheeks, a pointed pink snout that ends in the cracked geode
    HA("head", lambda P: ellipsoid(P, HC, HR, I), head_paint, k=.05)
    for s in (-1, 1):
        HA("head", lambda P, s=s: ellipsoid(P, (s * .26, -.10, 1.17), (.33, .31, .25), I), head_paint, k=.22)
    HA("head", lambda P: cone(P, (0, -.40, 1.19), (0, -.60 - SN, 1.215), .17 + .03 * K, .105), snout_paint, k=.10)
    NZ = np.array([0, -.675 - SN, 1.225], np.float32)

    def geode(P):
        q = P - NZ
        r, ang = np.hypot(q[:, 0], q[:, 2]), np.arctan2(q[:, 2], q[:, 0])
        pt = Paint(len(P), ROCK, .10)
        pt.lay(edge(r - .074, .004), "#f1e9fa", .3)
        pt.lay(edge(r - .060, .004), GEM, .45)
        pt.lay(edge(np.abs(np.sin(3 * ang)) * r - .008, .004) * edge(r - .052, .004), GEM2, .45)
        pt.lay(edge(r - .014, .004), "#f1e9fa", .45)
        return pt.c
    HA("head", lambda P: ellipsoid(P, NZ, (.098, .048, .098), I), geode, k=.012, soft=.002, over=True)
    for s in (-1, 1):
        _eye(m, hb, s, .26, .05, .108, .130)
        ear = Frame((s * .47, .06, 1.58), rot(roll=s * .85))

        def ear_paint(P, ear=ear):
            q = ear.local(P)
            pt = Paint(len(P), FUR_)
            pt.lay(edge(ell2(q[:, 0], q[:, 2], 0, .03, .035, .03), .012) * (q[:, 1] < 0), DARK)
            return pt.c
        HA(f"ear{s}", lambda P, ear=ear: cone(P, ear.to_world((0, 0, -.03)), ear.to_world((0, 0, .035)), .075, .060, (1, .6, 1)), ear_paint, k=.06)
    # arms as the raccoon's, so every move fits; the paws are webbed, dark, with soft pads on the palm
    for s in (-1, 1):
        a = ARM[s]
        S, E, Wr, d = a["S"], a["E"], a["Wr"], a["d"]

        def arm_paint(P, Wr=Wr, d=d):
            return Paint(len(P), FUR_).lay(edge(-((P - Wr) @ d) - .035, .02), DARK, .05).c
        A(f"armU{s}", lambda P, S=S, E=E: cone(P, S, E, .104 + .018 * K, .090 + .018 * K), arm_paint, k=joint(S, .09, .15))
        A(f"armF{s}", lambda P, E=E, Wr=Wr: cone(P, E, Wr, .090 + .018 * K, .080 + .014 * K), arm_paint, k=.045)
        palm = Wr + .055 * d

        def pad_paint(P, palm=palm, d=d):
            q = P - palm
            fr = q[:, 1]
            lat = np.linalg.norm(q - np.outer(q @ d, d) - np.outer(q[:, 1], [0, 1, 0]), axis=1)
            return Paint(len(P), DARK, .05).lay(edge(np.hypot((q @ d) / .06, lat / .06) * .06 - .06, .008) * (fr > .02), "#e58a9a", .05).c
        A(f"hand{s}", lambda P, palm=palm: ellipsoid(P, palm, (.118, .062, .118)), pad_paint, k=.04)
        a["toes"] = []
        m.sc.short.append((palm + .05 * d, .10))
        w = np.array([s * .643, 0, .766])
        for i in range(4):
            u = (i - 1.5) / 1.5
            base = palm + (.070 - .016 * u * u) * d + u * .074 * w
            tip = base + (.120 - .018 * u * u) * (d + u * .22 * w)
            B(f"toe{s}{i}", f"hand{s}", base)
            a["toes"].append((base, tip))
            A(f"toe{s}{i}", lambda P, base=base, tip=tip: cone(P, base, tip, .038, .015),
              (gem(base, tip) if K else (lambda P, base=base, d=d: Paint(len(P), CLAW, .15).lay(edge((P - base) @ d - .012, .012), DARK, .05).c)), k=.018)
    # short legs, broad webbed feet
    for s in (-1, 1):
        H, An = np.array([s * .19, 0, .32]), np.array([s * .20, -.01, .12])
        A(f"legU{s}", lambda P, H=H, An=An: cone(P, H, An, .15, .128), flat(FUR_), k=joint(H, .10, .2))
        A(f"foot{s}", lambda P, s=s: ellipsoid(P, (s * .20, -.10, .072), (.135, .20, .072), I), flat(DARK, .05), k=.05)
        m.sc.short.append((np.array([s * .20, -.20, .07]), .10))
        for dx in (-.08, 0, .08):
            A(f"foot{s}", lambda P, s=s, dx=dx: ellipsoid(P, (s * .20 + dx, -.27, .060), (.046, .060, .040), I), flat(CLAW, .15), k=.02)
    # what grows on it: purple crystals on the middle one's crown and back; the elder carries a whole crystal cave
    m.box = ((-1.1, -.9, -.03), (1.25, 1.0, 2.05))
    if K == 1:  # a row of crystals down its back, and one at the end of its tail
        for z, L, r, bone in ((.92, .22, .060, "chest"), (.74, .30, .075, "chest"), (.54, .26, .065, "hips"), (.38, .18, .05, "hips")):
            b0 = np.array([0, .26 * BW + .04, z])
            t0 = b0 + L * np.array([0, .85, .55])
            A(bone, lambda P, b0=b0, t0=t0, r=r: crystal(P, b0, t0, r), gem(b0, t0), k=.012, soft=.002)
        b0 = tp[-2]
        t0 = b0 + np.array([.03, .22, .12])
        A("tail3", lambda P: crystal(P, b0, t0, .07), gem(b0, t0), k=.012, soft=.002)
    if K == 2:  # a king: a crown of crystals, heavy pale brows, a whiskery muzzle
        for a_, L, r in ((-.5, .20, .050), (0, .28, .060), (.5, .20, .050)):
            b0 = np.array([math.sin(a_) * .30, -.10, 1.32 + math.cos(a_) * .47])
            t0 = b0 + L * np.array([math.sin(a_), -.05, math.cos(a_)])
            HA("head", lambda P, b0=b0, t0=t0, r=r: crystal(P, b0, t0, r), gem(b0, t0), k=.012, soft=.002)
        HA("head", lambda P: torus(P, (0, -.06, 1.74), .30, .035, I, (1, 1, .8)), flat("#d9b24a", .4), k=.01, soft=.003)
        for s in (-1, 1):
            HA("head", lambda P, s=s: ellipsoid(P, (s * .31, -.44, 1.56), (.16, .07, .055), I), flat("#cfc6cf"), k=.04)
            HA("head", lambda P, s=s: ellipsoid(P, (s * .24, -.62, 1.10), (.15, .10, .09), I), flat("#cfc6cf"), k=.05)
    if MID:
        for a_, L, r in ((-.95, .26, .060), (-.48, .34, .070), (0, .42, .080), (.48, .34, .070), (.95, .26, .060)):
            b0 = np.array([math.sin(a_) * .40, .14, 1.32 + math.cos(a_) * .46])
            t0 = b0 + L * np.array([math.sin(a_ * 1.05), .10, math.cos(a_ * 1.05)])
            HA("head", lambda P, b0=b0, t0=t0, r=r: crystal(P, b0, t0, r), gem(b0, t0), k=.012, soft=.002)
        for x, z, L, r in ((-.16, .78, .16, .042), (.10, .66, .19, .048), (.22, .84, .13, .036)):
            b0 = np.array([x, .24, z])
            t0 = b0 + L * np.array([x * .8, .9, .45])
            A("chest", lambda P, b0=b0, t0=t0, r=r: crystal(P, b0, t0, r), gem(b0, t0), k=.012, soft=.002)
        m.box = ((-1.1, -.9, -.03), (1.25, 1.0, 2.25))
    if ELDER:
        AY, AZ, AR, Ar = .66, 1.42, .56, .125

        def rock(P):
            q = P * 9
            n = np.sin(q[:, 0] * 1.3 + np.sin(q[:, 2] * 1.7) * 1.5) * np.sin(q[:, 2] * 1.1 + np.sin(q[:, 1] * 2.3 + q[:, 0]) * 1.5)
            pt = Paint(len(P), ROCK, .06).lay(.35 * edge(.2 - n, .4), "#737076", .06)
            top = P[:, 2] - AZ - AR * .78 + .10 * np.sin(P[:, 0] * 9)
            return pt.lay(edge(-top, .05) * (P[:, 1] > AY - .30), "#86b85a", .06).c
        lump = lambda P: .022 * np.sin(P[:, 0] * 8 + np.sin(P[:, 2] * 6) * 1.5) * np.sin(P[:, 2] * 7 + P[:, 1] * 5)
        A("chest", lambda P: (np.sqrt((np.hypot(P[:, 0], P[:, 2] - AZ) - AR) ** 2 + ((P[:, 1] - AY - .04) / 1.9) ** 2) - Ar + lump(P)).astype(np.float32), rock, k=.02)
        A("chest", lambda P: ellipsoid(P, (0, AY + .17, AZ), (AR + .04, .11, AR + .04), I) + lump(P), (lambda P: rock(P) * (.55 + .45 * np.clip((P[:, 1] - AY - .12) / .08, 0, 1))[:, None]), k=.03)
        A("chest", lambda P: ellipsoid(P, (0, .52, .74), (.46, .26, .40), I), rock, k=.06)
        A("chest", lambda P: ellipsoid(P, (0, AY, 1.06), (.50, .17, .20), I), rock, k=.04)
        for x, L, r in ((-.27, .52, .060), (-.10, .78, .074), (.09, .92, .082), (.27, .60, .064)):
            b0 = np.array([x, AY - .03, 1.12])
            t0 = b0 + L * np.array([x * .55, 0, 1.0])
            A("chest", lambda P, b0=b0, t0=t0, r=r: crystal(P, b0, t0, r), gem(b0, t0), k=.012, soft=.002)
        m.box = ((-1.1, -.9, -.03), (1.25, 1.25, 2.25))
    m.arms, m.tall = ARM, 2.0
    return m.build(m.box, cache=cache)


def _eye(m, hb, s, a, b, rx, rz):
    E = hb.frame(s * a, b, k=.985, face=.5)
    ry = rx * .6
    f = m.face
    m.sc.short.append((NECK + (E.to_world((0, 0, 0)) - NECK) * HS, rz * 1.5))
    top, bot, lid = hexc("#1a1020"), hexc("#6a4a9a"), hexc(FUR_)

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
FUR = {"length": .013, "count": 24000, "kids": 14, "width": .0040}  # mole velvet: very short, very dense

TAIL_RUN = [.2, .2]
