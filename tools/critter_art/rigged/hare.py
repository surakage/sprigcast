"""The bread hare family on the raccoon's rig (same bones and arm lengths, so every move works): Crumbun (a soft round
bread-roll bunny), Loafhare (a golden crusty hare), Hearthare (an oven in its belly, a chimney on its back).
They are bread, not fur: a matte baked crust, pale underneath and golden brown on top, score marks across the crown
like a roll's, a dusting of flour. Long loaf ears, long hare feet for kicking, a dough-ball tail."""
import math, os
import numpy as np
from model import *
import raccoon as RC
from raccoon import joint, SHAPES

STAGE = os.environ.get("HARE", "crumbun")
NAME = STAGE
MID, ELDER = STAGE == "loafhare", STAGE == "hearthare"
K = {"crumbun": 0, "loafhare": 1, "hearthare": 2}[STAGE]
PALE = ("#f6e3b8", "#f1d59c", "#edcc8e")[K]   # the soft underside
GOLD = ("#e6b872", "#d99a4a", "#cf8a3c")[K]   # the baked coat
DEEP = ("#cf9450", "#b46a28", "#9c5722")[K]   # where it browned most
TOAST = ("#c98a48", "#a8622a", "#8f4f20")[K]  # paws and feet
CRUMB, PINK, NOSE = "#fff3d6", "#f0a58f", "#7a3f2a"
FUR_ = GOLD
HS = (1.0, .86, .76)[K]
TALL = (1.38, 1.72, 2.02)[K]
BW = (1.0, .95, 1.30)[K]  # how broad the body is
EARL = (.34, .66, .84)[K]
NECK = np.array([0, 0, .92], np.float32)
HC, HR = (0, -.02, 1.33), ((.59, .55, .53), (.70, .54, .46), (.58, .56, .56))[K]  # a round bun, a wide tin loaf, a tall cottage loaf
ARM = {s: dict(S=np.array([s * .31, -.02, .74]), d=np.array([s * .766, 0, -.643]), L1=.25, L2=.24) for s in (-1, 1)}
GL = .05  # just glossy enough that no fur grows: a dry baked crust


def sm(x, a, b):
    t = np.clip((x - a) / (b - a), 0, 1)
    return t * t * (3 - 2 * t)


def flour(P, pt, amt=.5):
    q = P * 46
    n = np.sin(q[:, 0] * 1.3 + np.sin(q[:, 1] * 1.7) * 2) * np.sin(q[:, 1] * 1.1 + np.sin(q[:, 2] * 1.9) * 2) * np.sin(q[:, 2] * 1.5 + np.sin(q[:, 0]) * 2)
    pt.lay(amt * edge(.72 - n, .12) * sm(P[:, 2], .9, 1.7), CRUMB, GL)
    return pt


def build(cache=None):
    m = Model(NAME)
    I = Frame()
    hb = Ball(I, HC, HR)
    bb = Ball(I, (0, 0, .52), (.38, .34, .40))
    B = m.bone
    B("hips", None, (0, 0, .40))
    B("chest", "hips", (0, 0, .56))
    B("head", "chest", (0, 0, .92))
    hp = lambda p: tuple(NECK + (np.asarray(p, np.float32) - NECK) * HS)
    hx = lambda P: (P - NECK) / HS + NECK
    EB = {s: np.array([s * (.25, .50, .24)[K], .04, (1.78, 1.66, 1.82)[K]]) for s in (-1, 1)}
    for s in (-1, 1):
        a = ARM[s]
        a["E"] = a["S"] + a["L1"] * a["d"]
        a["Wr"] = a["E"] + a["L2"] * a["d"]
        B(f"ear{s}", "head", hp(EB[s]))
        B(f"armU{s}", "chest", a["S"])
        B(f"armF{s}", f"armU{s}", a["E"])
        B(f"hand{s}", f"armF{s}", a["Wr"])
        B(f"legU{s}", "hips", (s * .19, 0, .32))
        B(f"foot{s}", f"legU{s}", (s * .20, -.01, .12))
    tp = spline([(0, .27, .40), (0, .30, .41), (0, .33, .43), (0, .36, .44), (0, .39, .45)], 12)
    for i in range(4):
        B(f"tail{i}", "hips" if i == 0 else f"tail{i - 1}", tp[i * 3])
    f = m.face
    f.update(look=(0, 0), blink=0, eyes="open", mouth="shut")
    mouth = curve2([(-.062, -.215), (-.032, -.238), (0, -.218), (.032, -.238), (.062, -.215)])
    m.sc.short.append((hb.at(0, -.16), .17))

    def head_paint(P):
        a, b = hb.ab(P)
        x = np.abs(a)
        pt = Paint(len(P), PALE, GL)
        pt.lay(sm(b, -.30, .22), GOLD, GL)
        pt.lay(sm(b, .28, .62) * .9, DEEP, GL)
        pt.lay(edge(ell2(x, b, 0, -.20, .40, .26), .10) * .85, PALE, GL)  # the face stays soft and pale
        for k_ in (-1, 0, 1):  # three scores across the crown, the pale crumb showing, as on a baked roll
            d = line2(a, b, [(k_ * .17 - .05, .40), (k_ * .17 + .05, .58)])
            pt.lay(edge(d - .020, .008), DEEP, GL)
            pt.lay(edge(d - .011, .006), CRUMB, GL)
        pt.lay(.75 * edge(ell2(x, b, .44, -.16, .09, .055), .035), PINK, GL)
        if f["mouth"] == "open":
            d = np.maximum(ell2(a, b, 0, -.255, .055, .06), b + .225)
            pt.lay(edge(d), "#5b1f2b", GL)
            pt.lay(edge(np.maximum(ell2(a, b, 0, -.295, .034, .024), d)), "#f08a96", GL)
        else:
            pt.lay(edge(line2(a, b, mouth) - .010), "#5a3020", GL)
        return flour(P, pt, .35).c

    def body_paint(P):
        a, b = bb.ab(P)
        pt = Paint(len(P), GOLD, GL)
        pt.lay(sm(-P[:, 1], -.30, .05) * 0 + edge(ell2(a, b, 0, -.04, .24, .32), .06), PALE, GL)
        pt.lay(sm(P[:, 1], .05, .34) * .7, DEEP, GL)  # browner down its back
        if ELDER:  # the oven: an arched mouth in its belly, the fire glowing inside, a ring of brick round it
            d = np.maximum(ell2(a, b, 0, -.02, .15, .19), -(b + .15))
            pt.lay(edge(d - .035, .006), "#9a4a34", GL)
            br = np.abs(((np.arctan2(b + .02, a) / .42) % 1) - .5)
            pt.lay(edge(d - .035, .006) * edge(.045 - br, .02) * (d > 0), "#6e3024", GL)
            pt.lay(edge(d, .006), "#3a1810", GL)
            pt.lay(edge(d, .006) * sm(-b, -.02, .15), "#ff8a2a", .12)
            pt.lay(edge(np.maximum(ell2(a, b, 0, -.115, .085, .05), d), .012), "#ffd45a", .12)
        return pt.c

    A = m.add

    def HA(bone, fn, paint, **kw):
        m.add(bone, lambda P: fn(hx(P)) * HS, lambda P: paint(hx(P)), **kw)
    m.HA = HA
    A("hips", lambda P: ellipsoid(P, (0, -.01, .42), (.40 * BW, .36 * BW, .32), I), body_paint)
    A("chest", lambda P: ellipsoid(P, (0, 0, .64), (.31 * BW, .28 * BW, .32 + .04 * K), I), body_paint, k=.16)
    tr = np.interp(np.linspace(0, 1, 13), [0, .5, 1], [.10, .125, .115])

    def tail_w(P):
        t = along(P, tp) * 4
        return {f"tail{i}": np.clip(1 - np.abs(t - (i + .9)) / 1.0, 0, 1) if i < 3 else np.clip(t - 2.9, 0, 1) for i in range(4)}
    A(tail_w, lambda P: tube(P, tp, tr, .06), lambda P: Paint(len(P), PALE, GL).lay(sm(P[:, 2], .44, .58) * .8, GOLD, GL).c, k=joint((0, .28, .40), .06, .14))
    # head: a round roll with full cheeks and a short soft muzzle
    HA("head", lambda P: ellipsoid(P, HC, HR, I), head_paint, k=.05)
    for s in (-1, 1):
        HA("head", lambda P, s=s: ellipsoid(P, (s * .27, -.10, 1.19), (.32, .31, .25), I), head_paint, k=.22)
    HA("head", lambda P: ellipsoid(P, (0, -.49, 1.20), (.16, .11, .10), I), head_paint, k=.12)
    HA("head", lambda P: ellipsoid(P, (0, -.605, 1.245), (.046, .030, .030), I), flat(NOSE, .5), k=.012, soft=.002, over=True)
    for s in (-1, 1):
        _eye(m, hb, s, .27, .04, .130, .155)
        # a long loaf of an ear, leaning out a little, a pale hollow down its front
        ear = Frame(EB[s], rot(roll=s * (.20, 2.25, .10)[K], pitch=(.10, .0, .16)[K]))  # the middle one is a lop: its ears hang

        def ear_paint(P, ear=ear):
            q = ear.local(P)
            pt = Paint(len(P), GOLD, GL).lay(sm(q[:, 2], EARL * .35, EARL) * .9, DEEP, GL)
            pt.lay(edge(ell2(q[:, 0], q[:, 2], 0, EARL * .52, .058, EARL * .40), .014) * (q[:, 1] < 0), CRUMB, GL)
            return pt.c
        HA(f"ear{s}", lambda P, ear=ear: cone(P, ear.to_world((0, 0, 0)), ear.to_world((0, 0, EARL)), .115, .095, (1, .55, 1)), ear_paint, k=.07)
    for s in (-1, 1):
        a = ARM[s]
        S, E, Wr, d = a["S"], a["E"], a["Wr"], a["d"]

        def arm_paint(P, Wr=Wr, d=d):
            return Paint(len(P), GOLD, GL).lay(edge(-((P - Wr) @ d) - .035, .03), TOAST, GL).c
        A(f"armU{s}", lambda P, S=S, E=E: cone(P, S, E, .104, .090), arm_paint, k=joint(S, .09, .15))
        A(f"armF{s}", lambda P, E=E, Wr=Wr: cone(P, E, Wr, .090, .080), arm_paint, k=.045)
        palm = Wr + .055 * d

        def pad_paint(P, palm=palm, d=d):
            q = P - palm
            lat = np.linalg.norm(q - np.outer(q @ d, d) - np.outer(q[:, 1], [0, 1, 0]), axis=1)
            return Paint(len(P), TOAST, GL).lay(edge(np.hypot((q @ d) / .05, lat / .045) * .045 - .045, .008) * (q[:, 1] > .02), CRUMB, GL).c
        A(f"hand{s}", lambda P, palm=palm: ellipsoid(P, palm, (.094, .066, .094)), pad_paint, k=.04)
        a["toes"] = []
        w = np.array([s * .643, 0, .766])
        for i in range(4):
            u = (i - 1.5) / 1.5
            base = palm + (.050 - .012 * u * u) * d + u * .060 * w
            tip = base + (.064 - .012 * u * u) * (d + u * .30 * w)
            B(f"toe{s}{i}", f"hand{s}", base)
            a["toes"].append((base, tip))
            A(f"toe{s}{i}", lambda P, base=base, tip=tip: cone(P, base, tip, .039, .035),
              (lambda P, tip=tip: Paint(len(P), TOAST, GL).lay(edge(np.linalg.norm(P - tip - np.array([0, .034, 0]), axis=1) - .022, .006), CRUMB, GL).c), k=.02)
    # short legs and a hare's long feet
    for s in (-1, 1):
        H, An = np.array([s * .19, 0, .32]), np.array([s * .20, -.01, .12])
        A(f"legU{s}", lambda P, H=H, An=An: cone(P, H, An, .15, .128), flat(GOLD, GL), k=joint(H, .10, .2))
        A(f"foot{s}", lambda P, s=s: ellipsoid(P, (s * .20, -.14, .072), (.125, .25, .072), I), flat(TOAST, GL), k=.05)
        for dx in (-.07, 0, .07):
            A(f"foot{s}", lambda P, s=s, dx=dx: ellipsoid(P, (s * .20 + dx, -.36, .058), (.046, .056, .044), I), flat(TOAST, GL), k=.03)
    if ELDER:  # the chimney on its back: a short brick stack with a dark rim
        c0, c1 = np.array([0, .24, .74]), np.array([0, .46, 1.00])

        def brick(P):
            t = (P - c0) @ (c1 - c0) / float((c1 - c0) @ (c1 - c0))
            row = np.floor(t * 5)
            th = np.arctan2(P[:, 0], P[:, 2] - .8) / .7 + row * .5
            g = np.minimum(np.abs((t * 5) % 1 - .5), np.abs(th % 1 - .5))
            return Paint(len(P), "#a2513a", GL).lay(edge(.42 - g, .03), "#e2c9a8", GL).lay(sm(t, .88, .96), "#4a2a22", GL).c
        A("chest", lambda P: cone(P, c0, c1, .085, .085), brick, k=.02, soft=.004)
        A("chest", lambda P: torus(P, (0, 0, 0), .085, .022, Frame(c1, rot(pitch=-.70))), flat("#4a2a22", GL), k=.008, soft=.003)
    m.box = ((-1.0, -.95, -.03), (1.0, .95, 2.05 + EARL * HS))
    m.arms, m.tall = ARM, 2.0
    return m.build(m.box, cache=cache)


def _eye(m, hb, s, a, b, rx, rz):
    E = hb.frame(s * a, b, k=.985, face=.5)
    ry = rx * .6
    f = m.face
    m.sc.short.append((NECK + (E.to_world((0, 0, 0)) - NECK) * HS, rz * 1.5))
    top, bot, lid = hexc("#1a0e0a"), hexc("#6a3a1c"), hexc(GOLD)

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
FUR = None  # bread has a crust, not a coat
TAIL_RUN = [.2, .2]


# ---- how a hare moves: it hops instead of walking, bounds on all fours to run (the shared bound), and kicks with
# both long hind feet instead of slashing
DOWN = lambda t: (t, (0, -t[2], t[1]))
_ez = lambda x: x * x * (3 - 2 * x)
_cl = lambda x: max(0.0, min(1.0, x))


def _tucked(k=0.0):
    """Front paws held in front of the chest, toes hanging: palms back. k swings them a little."""
    return ({s: (s * .15, -.25 - .04 * k, -.10 + .05 * k) for s in (-1, 1)}, {s: DOWN((0, -.45, -.89)) for s in (-1, 1)},
            {s: (s * .9, .5, -.2) for s in (-1, 1)})


def hop(m, i, n):
    """Two hops a cycle: it sinks and squashes, springs off both feet, stretches in the air with the feet trailing,
    brings them forward to land, and squashes again. Ears part as it lands and close as it rises."""
    v = (2 * i / n) % 1.0
    air = math.sin(math.pi * _cl((v - .22) / .56)) if .22 < v < .78 else 0.0
    crouch = (1 - _ez(_cl(v / .22))) * .0 + (math.sin(math.pi * _cl(v / .22)) if v < .22 else 0.0) + (math.sin(math.pi * _cl((v - .78) / .22)) if v >= .78 else 0.0)
    w = _cl((v - .22) / .56)  # through the air: 0 leaving .. 1 landing
    lean = .10 + .16 * air - .06 * crouch
    sw = lean + (-.80 * math.sin(math.pi * w) * (1 - w) * 2 + .50 * _ez(w)) * (1 if .22 < v < .78 else 0)
    hands, paws, poles = _tucked(air - crouch)
    p = {"hips": (0, 0, -.05 * crouch, 0, lean), "chest": (0, -.05 * air + .06 * crouch, 0), "head": (0, -lean * .7 + .05 * crouch, 0),
         "hand": hands, "paw": paws, "pole": poles, "open": {1: .4, -1: .4}, "leg": {1: sw, -1: sw + .06}, "tail": (0, .5 * air),
         "ear": {1: .16 * crouch - .08 * air, -1: -.16 * crouch + .08 * air}, "eyes": "open", "mouth": "shut", "look": (.25, 0)}
    return p, {"sx": 1 + .05 * crouch - .03 * air, "sy": 1 - .07 * crouch + .05 * air, "lift": 22 * air}


def kick(m, i, n):
    """A hare fights with its hind feet: it gathers low, springs up leaning right back, and drives both long feet
    forward together, front paws thrown out behind for balance; then lands and comes back up to guard."""
    u = i / (n - 1)
    coil = math.sin(math.pi * _cl(u / .30)) if u < .30 else 0.0
    strike = _ez(_cl((u - .24) / .22)) * (1 - _ez(_cl((u - .62) / .26)))
    lean = .16 * coil - .62 * strike
    sw = lean + 1.30 * strike + .10 * coil
    g = {s: np.array((s * .20, -.30, .04)) for s in (-1, 1)}
    b = {s: np.array((s * .36, .16, -.16)) for s in (-1, 1)}
    hands = {s: tuple(g[s] * (1 - strike) + b[s] * strike) for s in (-1, 1)}
    paws = {s: DOWN((0, -.75, .65)) if strike < .5 else (None, (-s * .5, .85, 0)) for s in (-1, 1)}
    p = {"hips": (0, .05 * coil - .06 * strike, -.07 * coil, 0, lean), "chest": (0, .08 * coil - .10 * strike, 0), "head": (0, -lean * .75, 0),
         "hand": hands, "paw": paws, "pole": {s: (s * .9, .6, -.2) for s in (-1, 1)}, "open": {1: .6, -1: .6}, "leg": {1: sw, -1: sw - .10 * strike},
         "tail": (0, .4 * strike), "ear": {1: .22 * strike - .08 * coil, -1: -.22 * strike + .08 * coil}, "eyes": "open",
         "mouth": "open" if strike > .4 else "shut", "look": (.25, 0)}
    return p, {"sx": 1 + .05 * coil - .02 * strike, "sy": 1 - .07 * coil + .04 * strike, "lift": 12 * strike, "along": 12 * strike - 4 * coil}


MOVES = {"walk": hop, "punch": kick}
