"""The otter family, built on the raccoon's rig (same bones, same pose keys, same arm lengths, so every move works):
Pebblotter (pup, hugs a pebble it wears on a cord), Raftotter (older, carries a little raft of reeds on its back),
Weirwarden (great otter, flat paddle tail for building dams, a stone on its cord).
An otter is sleek, not fluffy: short dense fur, a broad flat head with small round ears set low, a wide muzzle with
two puffy whisker pads, a pale face and chest, webbed paws, and a long thick tail that tapers to a point."""
import math, os
import numpy as np
from model import *
import raccoon as RC
from raccoon import joint, SHAPES

STAGE = os.environ.get("OTTER", "pebblotter")
FUR_, PALE, DARK, NOSE, PINK = "#8a5a3a", "#f1dcc0", "#5e3a26", "#2a1a14", "#e8a08f"
K = {"pebblotter": 0, "raftotter": 1, "weirwarden": 2}[os.environ.get("OTTER", "pebblotter")]
HC, HR = (0, -.02, 1.32), ((.61, .55, .51), (.68, .56, .43), (.58, .56, .56))[K]  # a round pup, a sleek flat-headed swimmer, a big-headed beaver
BW = (1.0, .90, 1.32)[K]
ARM = {s: dict(S=np.array([s * .31, -.02, .74]), d=np.array([s * .766, 0, -.643]), L1=.25, L2=.24) for s in (-1, 1)}
NAME = {"pebblotter": "pebblotter", "raftotter": "raftotter", "weirwarden": "weirwarden"}[STAGE]
ELDER = STAGE == "weirwarden"
HS = (1.0, .84, .76)[K]  # the head grows less than the body
TALL = (1.40, 1.75, 2.02)[K]
NECK = np.array([0, 0, .92], np.float32)
MID = STAGE == "raftotter"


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
        B(f"ear{s}", "head", tuple(NECK + (np.array([s * .49, .04, 1.60]) - NECK) * HS))
        B(f"armU{s}", "chest", a["S"])
        B(f"armF{s}", f"armU{s}", a["E"])
        B(f"hand{s}", f"armF{s}", a["Wr"])
        B(f"legU{s}", "hips", (s * .19, 0, .32))
        B(f"foot{s}", f"legU{s}", (s * .20, -.01, .12))
    # the tail: long and thick at the root, lying low behind and curling round to one side, the tip lifted
    if ELDER:  # a beaver's flat paddle on an otter's tail root
        tp = spline([(0, .26, .34), (.10, .48, .20), (.20, .66, .14), (.30, .82, .14), (.36, .96, .16)], 12)
    else:
        tp = spline([(0, .26, .34), (.22, .52, .20), (.50, .62, .16), (.74, .56, .26), (.86, .40, .44)], 12)
    for i in range(4):
        B(f"tail{i}", "hips" if i == 0 else f"tail{i - 1}", tp[i * 3])
    f = m.face
    f.update(look=(0, 0), blink=0, eyes="open", mouth="shut")
    mouth = curve2([(-.062, -.215), (-.032, -.238), (0, -.218), (.032, -.238), (.062, -.215)])
    m.sc.short.append((hb.at(0, -.16), .17))

    def head_paint(P):
        a, b = hb.ab(P)
        x = np.abs(a)
        pt = Paint(len(P), FUR_)
        # the pale lower face: muzzle, cheeks and chin, rising a little between the eyes
        pt.lay(edge(smin(ell2(x, b, 0, -.24, .36, .19), ell2(x, b, .40, -.16, .22, .12, .30), .08), .03), PALE)
        pt.lay(edge(ell2(x, b, .27, .25, .10, .045, -.10), .02), PALE)  # soft pale brows
        if ELDER:  # a little grey round the muzzle and stern brows
            pt.lay(.6 * edge(ell2(x, b, .10, -.30, .16, .10), .04), "#d8d2cc")
            pt.lay(edge(line2(x, b, [(.17, .245), (.27, .272), (.38, .258)]) - .012), DARK)
        pt.lay(.75 * edge(ell2(x, b, .46, -.15, .09, .055), .035), PINK)
        for dx, db in ((.10, -.205), (.15, -.215), (.125, -.24)):  # whisker spots on the pads
            pt.lay(edge(ell2(x, b, dx, db, .009, .009), .004), DARK)
        if f["mouth"] == "open":
            d = np.maximum(ell2(a, b, 0, -.255, .055, .06), b + .225)
            pt.lay(edge(d), "#5b1f2b")
            pt.lay(edge(np.maximum(ell2(a, b, 0, -.295, .034, .024), d)), "#f08a96")
        else:
            pt.lay(edge(line2(a, b, mouth) - .010), "#3a2430")
        return pt.c

    def body_paint(P):
        a, b = bb.ab(P)
        return Paint(len(P), FUR_).lay(edge(ell2(a, b, 0, -.02, .23, .32), .03), PALE).c

    A = m.add
    hx = lambda P: (P - NECK) / HS + NECK
    hp = lambda p: tuple(NECK + (np.asarray(p, np.float32) - NECK) * HS)

    def HA(bone, fn, paint, **kw):
        m.add(bone, lambda P: fn(hx(P)) * HS, lambda P: paint(hx(P)), **kw)
    m.HA = HA
    A("hips", lambda P: ellipsoid(P, (0, -.01, .42), (.39 * BW, .35 * BW, .32), I), body_paint)
    A("chest", lambda P: ellipsoid(P, (0, 0, .65), (.31 * BW, .28 * BW, .33 + .04 * K), I), body_paint, k=.16)
    tr = np.interp(np.linspace(0, 1, 13), [0, .3, .65, 1], [.15, .13, .085, .03])
    if ELDER:
        tr = np.interp(np.linspace(0, 1, 13), [0, .3, .45, 1], [.15, .12, .10, .10])

    def tail_paint(P):
        t = along(P, tp)
        return Paint(len(P), FUR_).lay(edge((.80 - t) * .6, .03), DARK).c

    def tail_w(P):
        t = along(P, tp) * 4
        return {f"tail{i}": np.clip(1 - np.abs(t - (i + .9)) / 1.0, 0, 1) if i < 3 else np.clip(t - 2.9, 0, 1) for i in range(4)}
    A(tail_w, lambda P: tube(P, tp, tr, .06), tail_paint, k=joint((0, .26, .34), .10, .18))
    if ELDER:  # the paddle: broad, flat, scaled, lying along the end of the tail
        pf = Frame(tp[8], rot(yaw=-.25))

        def paddle(P):
            q = pf.local(P)
            u, v = (q[:, 0] + q[:, 1]) * 14, (q[:, 0] - q[:, 1]) * 14
            g = np.minimum(np.abs(u % 1 - .5), np.abs(v % 1 - .5))
            return Paint(len(P), "#5a4034", .05).lay(edge(.06 - g, .03), "#3e2a22", .05).c
        A("tail3", lambda P: ellipsoid(P, (0, .14, 0), (.22, .34, .055), pf), paddle, k=.06)
    # head: one ball with full cheeks, a broad muzzle with two puffy whisker pads, a wide dark nose
    HA("head", lambda P: ellipsoid(P, HC, HR, I), head_paint, k=.05)
    for s in (-1, 1):
        HA("head", lambda P, s=s: ellipsoid(P, (s * .28, -.10, 1.18), (.33, .31, .25), I), head_paint, k=.22)
    HA("head", lambda P: ellipsoid(P, (0, -.47, 1.19), (.20, .13, .11), I), head_paint, k=.12)
    for s in (-1, 1):
        HA("head", lambda P, s=s: ellipsoid(P, (s * .075, -.555, 1.165), (.085, .065, .065), I), head_paint, k=.05)
    HA("head", lambda P: ellipsoid(P, (0, -.615, 1.245), (.068, .040, .040), I), flat(NOSE, .7), k=.012, soft=.002, over=True)
    if K == 1:  # long whiskers, and a slick tuft swept back over its head
        for s in (-1, 1):
            for dz, dy in ((.05, -.02), (0, .0), (-.05, -.02)):
                HA("head", lambda P, s=s, dz=dz, dy=dy: cone(P, (s * .13, -.55, 1.165), (s * .52, -.50 + dy, 1.165 + dz * 3), .010, .005), flat("#f1dcc0", .1), k=.004, soft=.002)
        tf = spline([(0, -.26, 1.72), (0, -.04, 1.81), (0, .22, 1.79), (0, .44, 1.64)], 8)
        HA("head", lambda P: tube(P, tf, np.linspace(.10, .03, 9), .0, (1.5, 1, .8)), flat(DARK), k=.06)
    if K == 2:  # a beaver's two big front teeth, and round cheeks
        for s in (-1, 1):
            HA("head", lambda P, s=s: ellipsoid(P, (s * .042, -.585, 1.085), (.040, .022, .060), I), flat("#fff6e0", .3), k=.006, soft=.002, over=True)
            HA("head", lambda P, s=s: ellipsoid(P, (s * .42, -.22, 1.12), (.22, .22, .20), I), head_paint, k=.12)
    for s in (-1, 1):
        _eye(m, hb, s, .27, .04, .130, .155)
        ear = Frame((s * .49, .04, 1.60), rot(roll=s * .85))

        def ear_paint(P, ear=ear):
            q = ear.local(P)
            pt = Paint(len(P), FUR_)
            pt.lay(edge(ell2(q[:, 0], q[:, 2], 0, .07, .07, .065), .012) * (q[:, 1] < 0), "#c98d78")
            return pt.c
        HA(f"ear{s}", lambda P, ear=ear: cone(P, ear.to_world((0, 0, 0)), ear.to_world((0, 0, (.09, .05, .12)[K])), (.125, .09, .15)[K], (.105, .075, .13)[K], (1, .55, 1)), ear_paint, k=.06)
        m.cut(lambda P, ear=ear: ellipsoid(hx(P), (0, -.085, .075), (.065, .05, .065), ear) * HS, k=.03)
    # arms as the raccoon's, so every move fits; the paws are webbed, dark, with soft pads on the palm
    for s in (-1, 1):
        a = ARM[s]
        S, E, Wr, d = a["S"], a["E"], a["Wr"], a["d"]

        def arm_paint(P, Wr=Wr, d=d):
            return Paint(len(P), FUR_).lay(edge(-((P - Wr) @ d) - .035, .02), DARK).c
        A(f"armU{s}", lambda P, S=S, E=E: cone(P, S, E, .104, .090), arm_paint, k=joint(S, .09, .15))
        A(f"armF{s}", lambda P, E=E, Wr=Wr: cone(P, E, Wr, .090, .080), arm_paint, k=.045)
        palm = Wr + .055 * d

        def pad_paint(P, palm=palm, d=d):
            q = P - palm
            fr = q[:, 1]
            lat = np.linalg.norm(q - np.outer(q @ d, d) - np.outer(q[:, 1], [0, 1, 0]), axis=1)
            return Paint(len(P), DARK).lay(edge(np.hypot((q @ d) / .05, lat / .045) * .045 - .045, .008) * (fr > .02), "#c9867a", .05).c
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
            A(f"toe{s}{i}", lambda P, base=base, tip=tip: cone(P, base, tip, .038, .033),
              (lambda P, tip=tip: Paint(len(P), DARK).lay(edge(np.linalg.norm(P - tip - np.array([0, .033, 0]), axis=1) - .022, .006), "#c9867a", .05).c), k=.022)
    # short legs, broad webbed feet
    for s in (-1, 1):
        H, An = np.array([s * .19, 0, .32]), np.array([s * .20, -.01, .12])
        A(f"legU{s}", lambda P, H=H, An=An: cone(P, H, An, .15, .128), flat(FUR_), k=joint(H, .10, .2))
        A(f"foot{s}", lambda P, s=s: ellipsoid(P, (s * .20, -.10, .072), (.135, .20, .072), I), flat(DARK), k=.05)
        m.sc.short.append((np.array([s * .20, -.20, .07]), .10))
        for dx in (-.08, 0, .08):
            A(f"foot{s}", lambda P, s=s, dx=dx: ellipsoid(P, (s * .20 + dx, -.27, .060), (.050, .058, .046), I), flat(DARK), k=.03)
    # what it wears: a cord round the neck with its favourite pebble (pup and elder); the middle one a reed raft
    cord = "#6b4b2e"
    A("chest", lambda P: torus(P, (0, -.01, .90), .275, .022, I, (1, 1, .85)), flat(cord), k=.008, soft=.002)
    m.sc.short.append(((0, -.29, .86), .12))
    if not MID:
        pc = np.array([0, -.345, .74]) if not ELDER else np.array([0, -.35, .73])
        pr = (.11, .055, .095) if not ELDER else (.12, .06, .10)

        def pebble(P, pc=pc):
            q = (P - pc) * 60
            sp = np.sin(q[:, 0] * 1.7 + np.sin(q[:, 2] * 1.3) * 2) * np.sin(q[:, 2] * 1.9 + np.sin(q[:, 0] * 1.1) * 2)
            return Paint(len(P), "#a7b4bd", .14).lay(edge(.55 - sp, .3) * .30, "#7f8f9b").lay(edge(np.abs(q[:, 2] / 60 - (P[:, 0] - pc[0]) * .25 - pc[2]) - .008, .004), "#e9eef0").c
        A("chest", lambda P: cone(P, (0, -.29, .875), pc + (0, 0, .05), .012, .012), flat(cord), k=.006, soft=.002)
        A("chest", lambda P: ellipsoid(P, pc, pr, I), pebble, k=.01, soft=.003)
        m.sc.short.append((pc, .14))
    else:  # a small bundle of reeds tied across its back, like a pack
        rf = Frame((0, .36, .66), rot(roll=.18))
        for k_ in range(4):
            z = -.11 + k_ * .072
            A("chest", lambda P, z=z: cone(P, rf.to_world((-.34, .0, z)), rf.to_world((.34, .0, z)), .036, .036), flat("#c7a75e", .03), k=.01, soft=.003)
        for x in (-.16, .16):
            A("chest", lambda P, x=x: cone(P, rf.to_world((x, -.05, -.16)), rf.to_world((x, -.05, .16)), .018, .018), flat(cord), k=.006, soft=.002)
        m.sc.short.append((rf.to_world((0, 0, 0)), .30))
    m.box = ((-1.1, -.9, -.03), (1.25, 1.35, 2.05))
    m.arms, m.tall = ARM, 2.0
    if ELDER:
        m.box = ((-1.1, -.9, -.03), (1.25, 1.55, 2.05))
    return m.build(m.box, cache=cache)


def _eye(m, hb, s, a, b, rx, rz):
    E = hb.frame(s * a, b, k=.985, face=.5)
    ry = rx * .6
    f = m.face
    m.sc.short.append((NECK + (E.to_world((0, 0, 0)) - NECK) * HS, rz * 1.5))
    top, bot, lid = hexc("#1e120c"), hexc("#7a4a24"), hexc(FUR_)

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
FUR = {"length": .016, "count": 22000, "kids": 14, "width": .0040}  # an otter's coat is short and dense

TAIL_RUN = [-2.0, -.6] if ELDER else [.3, .3]  # the tail streams out level behind it  # an otter's tail streams out low behind it


def FISH_TAIL(name, sw, lf):
    """Fishing, seen from behind: heaving or drooping, the long tail is carried higher so it stays in the picture."""
    low = name[:4] in ("pull", "droo", "thro", "stri")
    if name[:4] == "pull":
        return (1.9 + .25 * sw, 3.0 + .3 * lf) if ELDER else (.6 + .25 * sw, 6.0 + .3 * lf)
    return (1.3 + .25 * sw, (.35 if low else -.5) + .3 * lf)

KO_TAIL = (0.0, float(os.environ.get("KOT", "-3.6"))) if ELDER else None  # the paddle lies flat on the floor when it is knocked out
