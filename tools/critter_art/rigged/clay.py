"""Claypip, Kilnling and Terracolossus: one clay critter growing up, on the raccoon's rig (the same bones, so the same
moves turn it). Claypip is a soft little pot of wet clay covered in fingerprints, with stub arms and feet; Kilnling has
been fired and glazed, a tall painted vase with two small handles; Terracolossus is the statue it becomes: the pot is
now its head, on a broad block body with heavy arms that end in block fists, old paint worn thin and cracks that glow.
CLAY=<name> picks which. Clay all through: no fur."""
import math, os
import numpy as np
from model import *
from sculpt import box
import raccoon as RC
from raccoon import _eye, joint, SHAPES  # noqa: F401

NAME = os.environ.get("CLAY", "claypip")
K = {"claypip": 0, "kilnling": 1, "terracolossus": 2}[NAME]
TALL = (1.74, 1.76, 1.98)[K]  # the family grows
GAIT = "upright"
FUR = None
CLAY = ("#e58a62", "#eda06a", "#d97a4e")[K]
DARK = ("#b85f3c", "#c46c40", "#a34f2e")[K]
DEEP, PINK, YEL, BLU, HOT, HOT2 = "#4a2214", "#ff8f86", "#ffd257", "#3aa7c9", "#ffd36a", "#ff8a3a"
GL = (.13, .32, .05)[K]  # wet clay, glaze, dry old terracotta
POT = K < 2  # the pot is the whole body: its "head" turns it all, arms and feet too
if K == 0:
    BC, BR = np.array([0, 0, .70]), np.array([.64, .60, .58])
    ARM = {s: dict(S=np.array([s * .60, -.04, .76]), d=np.array([s * .55, 0, -.835]), L1=.20, L2=.19) for s in (-1, 1)}
    HIP, ANK = (.26, 0, .26), (.27, -.01, .10)
elif K == 1:
    BC, BR = np.array([0, 0, 1.16]), np.array([.60, .57, .46])  # a beehive kiln: a brick dome on a plinth, a chimney, a fire door
    ARM = {s: dict(S=np.array([s * .60, -.03, 1.02]), d=np.array([s * .55, 0, -.835]), L1=.24, L2=.23) for s in (-1, 1)}
    HIP, ANK = (.29, 0, .48), (.30, -.01, .10)
else:
    BC, BR = np.array([0, -.02, 1.62]), np.array([.47, .43, .38])
    ARM = {s: dict(S=np.array([s * .56, -.02, 1.12]), d=np.array([s * .42, 0, -.907]), L1=.36, L2=.34) for s in (-1, 1)}
    HIP, ANK = (.23, 0, .56), (.24, -.01, .14)
for a in ARM.values():
    a["d"] = a["d"] / np.linalg.norm(a["d"])


def sm(x, a, b):
    t = np.clip((x - a) / (b - a), 0, 1)
    return t * t * (3 - 2 * t)


def seg2(x, y, pts):
    d = np.full(x.shape, 1e9, np.float32)
    for (ax, ay), (bx, by) in zip(pts[:-1], pts[1:]):
        vx, vy = bx - ax, by - ay
        t = np.clip(((x - ax) * vx + (y - ay) * vy) / (vx * vx + vy * vy + 1e-12), 0, 1)
        d = np.minimum(d, np.hypot(x - ax - t * vx, y - ay - t * vy))
    return d


def build(cache=None):
    m = Model(NAME)
    I = Frame()
    hb = Ball(I, BC, BR)
    B, A = m.bone, m.add
    B("hips", None, (0, 0, .40) if POT else (0, 0, .62))
    B("chest", "hips", (0, 0, .56) if POT else (0, 0, .82))
    B("head", "chest", (0, 0, .60) if POT else (0, 0, 1.30))
    for s in (-1, 1):
        a = ARM[s]
        a["E"] = a["S"] + a["L1"] * a["d"]
        a["Wr"] = a["E"] + a["L2"] * a["d"]
        B(f"ear{s}", "head", (s * .3, 0, 1.4))
        B(f"armU{s}", "chest", a["S"])
        B(f"armF{s}", f"armU{s}", a["E"])
        B(f"hand{s}", f"armF{s}", a["Wr"])
        B(f"legU{s}", "hips", (s * HIP[0], HIP[1], HIP[2]))
        B(f"foot{s}", f"legU{s}", (s * ANK[0], ANK[1], ANK[2]))
    for i in range(4):
        B(f"tail{i}", "hips" if i == 0 else f"tail{i - 1}", (0, .3 + .05 * i, .4))
    f = m.face
    f.update(look=(0, 0), blink=0, eyes="open", mouth="shut")
    eb = (.06, .13, .04)[K]
    mb = eb - (.25, .20, .17)[K]
    DOOR = .76  # how high the fire door's middle is
    mw = (.075, .075, .055)[K]
    mouth = curve2([(-mw, mb + .025), (-mw * .5, mb), (0, mb + .016), (mw * .5, mb), (mw, mb + .025)])
    # fingerprints: little whorls pressed into the wet clay
    prints = [(.52, .22, .13), (-.60, -.14, .12), (.80, -.26, .10), (-.30, .40, .09), (1.25, .10, .13), (-1.20, .20, .12), (1.9, -.1, .13)]
    cracks_h = [[(-.36, .34), (-.27, .27), (-.33, .19)], [(.37, .41), (.30, .34), (.36, .26), (.32, .21)], [(.40, -.08), (.33, -.19), (.37, -.26)]]
    cracks_b = [[(-.30, 1.16), (-.16, 1.04), (-.24, .90), (-.12, .80)], [(.14, 1.10), (.26, .96), (.18, .84), (.24, .74)], [(-.05, .72), (.04, .62)]]

    def pot_paint(P):
        a, b = hb.ab(P)
        z = P[:, 2]
        th = np.arctan2(P[:, 0], -P[:, 1])
        pt = Paint(len(P), DARK, GL)
        pt.lay(sm(z, BC[2] - BR[2] * .9, BC[2] + .1) if K != 1 else sm(z, .50, .80), CLAY, GL)
        if K == 0:
            for (ca, cb, r) in prints:
                d = np.hypot(a - ca, (b - cb) * 1.15)
                ring = np.clip(1.6 - np.abs(np.sin(d * 105)) / .30, 0, 1) * np.clip((r - d) / .02, 0, 1)
                pt.lay(.55 * ring, DARK, GL)
        elif K == 1:  # a kiln: courses of brick, a smooth plastered face, and the fire door glowing in its belly
            row = np.floor(z / .15)
            course = np.abs((z / .15) % 1 - .5) * .15
            upright = np.abs(((th * 12 / math.tau + .5 * (row % 2)) % 1) - .5) * (math.tau / 12) * .55
            x_ = P[:, 0]
            back = 9 * (P[:, 1] > 0)
            face = ell2(a, b, 0, eb - .09, .56, .34) + back
            door = np.maximum(ell2(x_, z, 0, DOOR, .21, .25), -(z - DOOR + .17)) + back
            brick = np.clip(np.minimum(face, door - .05) / .04, 0, 1)
            pt.lay(.55 * brick * np.clip(1 - np.minimum(.075 - course, upright) / .012, 0, 1), DARK, GL)
            pt.lay(.9 * np.clip(1 - face / .04, 0, 1), "#f6b98a", GL)
            pt.lay(edge(np.abs(z - 1.50) - .022, .006) * (z > 1.4), YEL, GL)
            pt.lay(edge(door - .055, .008), DARK, GL)  # the arch of darker brick round it
            pt.lay(edge(door, .008), DEEP, .0)
            glow = np.hypot(x_, (z - DOOR + .13) * 1.1)
            pt.lay(edge(door + .02, .02) * np.clip(1.25 - glow / .24, 0, 1), HOT2, .0)
            pt.lay(edge(door + .03, .02) * np.clip(1.1 - glow / .14, 0, 1), HOT, .0)
        else:
            pt.lay(.8 * edge(np.abs(z - (BC[2] - BR[2] * .62)) - .020, .01), "#7fa8a8", GL)  # what is left of its paint
            g = np.minimum.reduce([seg2(a, b, c) for c in cracks_h]) + 9 * (P[:, 1] > BC[1] + .05)
            pt.lay(.6 * np.clip(1 - g / .06, 0, 1), HOT2, .0)
            pt.lay(edge(g - .013, .004), HOT, .0)
        x = np.abs(a)
        ck = (.42, .36, .30)[K]
        pt.lay(.8 * edge(ell2(x, b, ck, eb - .16, .085, .052), .035), PINK, GL)
        if f["mouth"] == "open":
            d = np.maximum(ell2(a, b, 0, mb - .02, mw * .8, .062), b - mb - .012)
            pt.lay(edge(d), "#5b1f2b", GL)
            pt.lay(edge(np.maximum(ell2(a, b, 0, mb - .058, mw * .5, .024), d)), "#f08a96", GL)
        else:
            pt.lay(edge(line2(a, b, mouth) - .011), DEEP, GL)
        return pt.c

    def inside(P):  # the dark inside of the pot's mouth
        return Paint(len(P), DEEP, .05).c

    def clay(P):
        return Paint(len(P), DARK, GL).lay(sm(P[:, 2], .0, .5), CLAY, GL).c

    if K == 0:
        A("head", lambda P: ellipsoid(P, BC, BR, I), pot_paint)
        A("head", lambda P: cone(P, (0, 0, 1.12), (0, 0, 1.38), .43, .36), pot_paint, k=.10)
        A("head", lambda P: torus(P, (0, 0, 1.42), .375, .072, I), pot_paint, k=.03)
        m.cut(lambda P: ellipsoid(P, (0, 0, 1.47), (.30, .30, .13), I), k=.02)
        A("head", lambda P: ellipsoid(P, (0, 0, 1.36), (.30, .30, .05), I), inside, k=.0, soft=.004)
        top = 1.52
    elif K == 1:
        A("head", lambda P: ellipsoid(P, BC, BR, I), pot_paint)
        A("head", lambda P: np.maximum(cone(P, (0, 0, .64), (0, 0, 1.16), .535, .535), .47 - P[:, 2]) - .03, pot_paint, k=.03)  # straight brick walls under the dome
        A("head", lambda P: box(P, np.array([0, -.56, .56], F), np.array([.25, .09, .035], F), None, .03), flat(DARK, GL), k=.02)  # the stoking shelf
        ch = np.array([.20, .12, 0])  # the chimney, off to one side, with a rolled rim
        A("head", lambda P: cone(P, ch + (0, 0, 1.42), ch + (0, 0, 1.94), .19, .15), pot_paint, k=.05)
        A("head", lambda P: torus(P, ch + (0, 0, 1.96), .155, .045, I), flat(DARK, GL), k=.02)
        m.cut(lambda P: ellipsoid(P, ch + (0, 0, 2.00), (.11, .11, .10), I), k=.02)
        A("head", lambda P: ellipsoid(P, ch + (0, 0, 1.92), (.11, .11, .04), I), inside, k=.0, soft=.004)
        top = 2.04
    else:
        # the body: two worn blocks, broad at the shoulders
        def body_paint(P):
            z = P[:, 2]
            th = np.arctan2(P[:, 0], -P[:, 1])
            pt = Paint(len(P), DARK, GL)
            pt.lay(sm(z, .45, 1.0), CLAY, GL)
            zig = .98 + .045 * (np.abs(((th * 9 / math.tau) % 1) - .5) * 4 - 1)
            pt.lay(.75 * edge(np.abs(z - zig) - .022, .008), "#7fa8a8", GL)
            g = np.minimum.reduce([seg2(P[:, 0], z, c) for c in cracks_b]) + 9 * (P[:, 1] > 0)
            pt.lay(.6 * np.clip(1 - g / .07, 0, 1), HOT2, .0)
            pt.lay(edge(g - .015, .004), HOT, .0)
            return pt.c
        A("hips", lambda P: box(P, np.array([0, 0, .64], F), np.array([.36, .28, .16], F), None, .09), body_paint)
        A("chest", lambda P: box(P, np.array([0, 0, 1.00], F), np.array([.44, .32, .27], F), None, .15), body_paint, k=.10)
        A("head", lambda P: cone(P, (0, 0, 1.24), (0, -.01, 1.36), .20, .19), body_paint, k=.05)
        A("head", lambda P: ellipsoid(P, BC, BR, I), pot_paint, k=.05)
        A("head", lambda P: cone(P, (0, -.02, 1.90), (0, -.02, 2.02), .28, .24), pot_paint, k=.08)
        A("head", lambda P: torus(P, (0, -.02, 2.05), .255, .052, I), pot_paint, k=.025)
        m.cut(lambda P: ellipsoid(P, (0, -.02, 2.09), (.20, .20, .10), I), k=.02)
        A("head", lambda P: ellipsoid(P, (0, -.02, 2.01), (.20, .20, .04), I), inside, k=.0, soft=.004)
        top = 2.14
    for s in (-1, 1):
        if K == 2:
            _eye(m, hb, s, .19, eb, .100, .118, lid_col=DARK, iris=("#c4470f", "#ffc14d"))
        else:
            _eye(m, hb, s, (.25, .22)[K], eb, (.128, .112)[K], (.152, .134)[K], lid_col=DARK, iris=("#2a150b", "#8a4a22"))
    # arms: stubs with round nub hands for the pots; heavy, with square cuffs and block fists for the statue
    for s in (-1, 1):
        a = ARM[s]
        S, E, Wr, d = a["S"], a["E"], a["Wr"], a["d"]
        a["toes"] = []
        if K < 2:
            r = (.098, .100)[K]
            A(f"armU{s}", lambda P, S=S, E=E, r=r: cone(P, S, E, r, r * .92), clay, k=joint(S, .08, .13))
            A(f"armF{s}", lambda P, E=E, Wr=Wr, r=r: cone(P, E, Wr, r * .92, r * .88), clay, k=.04)
            A(f"hand{s}", lambda P, Wr=Wr, d=d, r=r: ellipsoid(P, Wr + .05 * d, (r * 1.12, r * 1.12, r * 1.12)), flat(DARK, GL), k=.04)
            palm = Wr + .05 * d
        else:
            A(f"armU{s}", lambda P, S=S: ellipsoid(P, S + np.array([0, 0, .0]), (.155, .15, .15)), clay, k=.05)  # a round shoulder
            A(f"armU{s}", lambda P, S=S, E=E: cone(P, S, E, .135, .125), clay, k=.05)
            A(f"armF{s}", lambda P, E=E, Wr=Wr: cone(P, E, Wr, .135, .165), clay, k=.04)
            hf = Frame(Wr + .13 * d, between([0, 0, -1.0], d))
            A(f"hand{s}", lambda P, hf=hf: box(P, np.zeros(3, F), np.array([.165, .15, .165], F), hf, .05), flat(DARK, GL), k=.02, soft=.004)
            palm = Wr + .13 * d
        w = np.array([s * a["d"][2] * -1, 0, a["d"][0] * s])
        for i in range(4):
            base = palm + (i - 1.5) * .03 * w
            B(f"toe{s}{i}", f"hand{s}", base)
            a["toes"].append((base, base + .05 * d))
    # legs: short and sturdy, flat feet
    for s in (-1, 1):
        H, An = np.array([s * HIP[0], HIP[1], HIP[2]]), np.array([s * ANK[0], ANK[1], ANK[2]])
        if K < 2:
            lr = (.15, .115)[K]  # the kiln stands up on two legs you can see
            A(f"legU{s}", lambda P, H=H, An=An: cone(P, H, An, lr, lr * .9), flat(DARK, GL), k=joint(H, .08, .16) if K == 0 else .05)
            A(f"foot{s}", lambda P, s=s, An=An: ellipsoid(P, An + np.array([0, -.08, -.03]), (.155, .215, .072) if K == 0 else (.135, .20, .072), I), flat(DARK, GL), k=.04)
        else:
            A(f"legU{s}", lambda P, H=H, An=An: cone(P, H, An, .17, .16), flat(DARK, GL), k=joint(H, .06, .16))
            fr = Frame(An + np.array([0, -.06, -.05]))
            A(f"foot{s}", lambda P, fr=fr: box(P, np.zeros(3, F), np.array([.185, .25, .095], F), fr, .05), flat(DARK, GL), k=.03)
    wide = (1.15, 1.15, 1.35)[K]
    m.box = ((-wide, -.80, -.03), (wide, .80, top + .08))
    m.arms, m.tall = ARM, 2.0
    return m.build(m.box, cache=cache)


LONG = (ARM[1]["L1"] + ARM[1]["L2"]) / .49


def pose(m, p=None):
    """The raccoon's pose. A pot has no neck: what would turn its head turns the whole pot, arms and all."""
    p = dict(p or {})
    hands = dict(p.get("hand", {}))
    for s in (-1, 1):  # where a paw is asked to go, scaled to these arms
        if hands.get(s) is None:
            hands[s] = (s * .24, -.07, -.38) if POT else (s * .16, -.05, -.46)
        hands[s] = tuple(v * LONG for v in hands[s])
    p["hand"] = hands
    if POT:
        c, h = p.get("chest", (0, 0, 0)), p.get("head", (0, 0, 0))
        p["chest"] = tuple(a + b for a, b in zip(c, (h[0], h[1] * .6, h[2])))
        p["head"] = (0, 0, 0)
    return RC.pose(m, p)


import upright_moves as UM
MOVES = {"run": UM.stomp_run((.8, 1.0, 1.25)[K]), "punch": UM.slam()}  # a pounding run; both fists up and down for the attack
HOPS = (1.0, .8, .45)[K]  # the tall ones hop lower so their tops stay in the picture
