"""Trinketking: the raccoon grown and crowned. Taller, with longer arms and legs and a longer tail; the scarf has
become a string of bright beads, and it wears a short red cape and a gold crown between its ears."""
import math
import numpy as np
from model import *

G_, D_, W_, PINK, RED, CREAM = "#9a9cc0", "#3d3a57", "#fbf7f2", "#f2a0ae", "#d9404f", "#fbf0dc"
HC, HR = (0, -.02, 1.48), (.57, .53, .51)
ARM = {s: dict(S=np.array([s * .39, -.02, 0.88]), d=np.array([s * .766, 0, -.643]), L1=.33, L2=.31) for s in (-1, 1)}
SHAPES = {"shut": [(-.7, .05), (-.35, -.17), (0, -.24), (.35, -.17), (.7, .05)], "happy": [(-.7, -.22), (-.35, .10), (0, .20), (.35, .10), (.7, -.22)],
          "hurt": [(.62, .48), (-.5, 0), (.62, -.48)], "out": [(-.5, .5), (.5, -.5), (0, 0), (-.5, -.5), (.5, .5)]}


HALF = .85
NAME, TALL, GAIT = "trinketking", 2.15, "gallop"
GOLD = "#f2c33d"
BEADS = ("#e8574f", "#f2c33d", "#4fb46a", "#4f8fe8", "#b46ad9")
from raccoon import _eye, joint, pose, SHAPES  # noqa: E402,F401 (the same rig)


def build(cache=None):
    m = Model(NAME)
    I = Frame()
    hb = Ball(I, HC, HR)
    bb = Ball(I, (0, 0, .62), (.52, .46, .52))
    B = m.bone
    B("hips", None, (0, 0, .48))
    B("chest", "hips", (0, 0, 0.7))
    B("head", "chest", (0, 0, 1.06))
    for s in (-1, 1):
        a = ARM[s]
        a["E"] = a["S"] + a["L1"] * a["d"]
        a["Wr"] = a["E"] + a["L2"] * a["d"]
        B(f"ear{s}", "head", (s * .40, .02, 1.86))
        B(f"armU{s}", "chest", a["S"])
        B(f"armF{s}", f"armU{s}", a["E"])
        B(f"hand{s}", f"armF{s}", a["Wr"])
        B(f"legU{s}", "hips", (s * .27, 0, .40))
        B(f"foot{s}", f"legU{s}", (s * .27, -.01, .12))
    tp = spline([(0, .34, .50), (.36, .70, .46), (.80, .66, .86), (.92, .44, 1.44), (.66, .30, 1.96)], 12)
    for i in range(4):
        B(f"tail{i}", "hips" if i == 0 else f"tail{i - 1}", tp[i * 3])
    f = m.face
    f.update(look=(0, 0), blink=0, eyes="open", mouth="shut")
    mouth = curve2([(-.062, -.205), (-.032, -.228), (0, -.208), (.032, -.228), (.062, -.205)])
    m.sc.short.append((hb.at(0, -.16), .15))

    def head_paint(P):
        a, b = hb.ab(P)
        x = np.abs(a)
        pt = Paint(len(P), G_)
        pt.lay(edge(smin(ell2(x, b, 0, -.20, .30, .17), ell2(x, b, .44, -.20, .26, .10, .25), .06), .02), W_)
        pt.lay(edge(ell2(x, b, .27, .26, .15, .055, -.12), .02), W_)  # soft pale brows
        pt.lay(edge(smin(ell2(x, b, .29, .02, .22, .18, -.30), ell2(x, b, .54, -.09, .16, .09, -.55), .06), .016), D_)  # the mask
        pt.lay(.7 * edge(ell2(a, b, 0, .30, .030, .10), .02), D_)  # a stripe up the forehead
        pt.lay(.75 * edge(ell2(x, b, .47, -.17, .095, .058), .035), PINK)
        if f["mouth"] == "open":
            d = np.maximum(ell2(a, b, 0, -.235, .055, .06), b + .205)
            pt.lay(edge(d), "#5b1f2b")
            pt.lay(edge(np.maximum(ell2(a, b, 0, -.275, .034, .024), d)), "#f08a96")
        else:
            pt.lay(edge(line2(a, b, mouth) - .010), "#3a2430")
        return pt.c

    def body_paint(P):
        a, b = bb.ab(P)
        return Paint(len(P), G_).lay(edge(ell2(a, b, 0, -.06, .21, .27), .02), W_).c

    A = m.add
    A("hips", lambda P: ellipsoid(P, (0, -.04, .50), (.56, .50, .40), I), body_paint)
    A("chest", lambda P: ellipsoid(P, (0, 0, 0.8), (.40, .36, .36), I), body_paint, k=.20)
    # the tail: fat, ringed, curling up behind and to one side
    tr = np.interp(np.linspace(0, 1, 13), [0, .28, .55, .8, 1], [.16, .30, .38, .34, .14])

    def tail_paint(P):
        t = along(P, tp)
        pt = Paint(len(P), G_)
        pt.lay(edge(-np.sin(t * np.pi * 11 - .6) * .035, .012), D_)
        pt.lay(edge((.90 - t) * .9, .012), D_)
        return pt.c

    def tail_w(P):
        t = along(P, tp) * 4
        return {f"tail{i}": np.clip(1 - np.abs(t - (i + .9)) / 1.0, 0, 1) if i < 3 else np.clip(t - 2.9, 0, 1) for i in range(4)} | {"hips": np.clip(.9 - t, 0, 1) * .0}
    A(tail_w, lambda P: tube(P, tp, tr, .06), tail_paint, k=joint((0, .34, .50), .12, .22))
    # head: one ball with full cheeks and a short muzzle
    A("head", lambda P: ellipsoid(P, HC, HR, I), head_paint, k=.05)
    for s in (-1, 1):
        A("head", lambda P, s=s: ellipsoid(P, (s * .26, -.10, 1.34), (.31, .30, .24), I), head_paint, k=.22)
    A("head", lambda P: ellipsoid(P, (0, -.49, 1.355), (.17, .12, .105), I), head_paint, k=.11)
    A("head", lambda P: ellipsoid(P, (0, -.615, 1.402), (.052, .036, .036), I), flat("#241a26", .7), k=.012, soft=.002, over=True)
    for s in (-1, 1):
        _eye(m, hb, s, .27, .04, .124, .146)
        ear = Frame((s * .40, .02, 1.86), rot(roll=s * .42))

        def ear_paint(P, ear=ear):
            q = ear.local(P)
            pt = Paint(len(P), G_)
            inner = ell2(q[:, 0], q[:, 2], 0, .11, .10, .12)
            pt.lay(edge(inner + .035, .02) * (q[:, 1] < 0), D_)
            pt.lay(edge(inner, .012) * (q[:, 1] < 0), PINK)
            return pt.c
        A(f"ear{s}", lambda P, ear=ear: cone(P, ear.to_world((0, 0, 0)), ear.to_world((0, 0, .17)), .20, .14, (1, .42, 1)), ear_paint, k=.07)
        m.cut(lambda P, ear=ear: ellipsoid(P, (0, -.11, .11), (.085, .05, .10), ear), k=.04)
    # arms, held a little out at rest so there is room to swing; a paw is a round palm and four short toes
    for s in (-1, 1):
        a = ARM[s]
        S, E, Wr, d = a["S"], a["E"], a["Wr"], a["d"]

        def arm_paint(P, Wr=Wr, d=d):
            return Paint(len(P), G_).lay(edge(-((P - Wr) @ d) - .035, .02), D_).c
        A(f"armU{s}", lambda P, S=S, E=E: cone(P, S, E, .102, .088), arm_paint, k=joint(S, .09, .15))
        A(f"armF{s}", lambda P, E=E, Wr=Wr: cone(P, E, Wr, .088, .080), arm_paint, k=.045)
        palm = Wr + .055 * d
        def pad_paint(P, palm=palm, d=d):
            q = P - palm
            fr = q[:, 1]  # the palm faces back at rest, as a hanging paw's does; it shows when the paw is raised and turned
            lat = np.linalg.norm(q - np.outer(q @ d, d) - np.outer(q[:, 1], [0, 1, 0]), axis=1)
            return Paint(len(P), D_).lay(edge(np.hypot((q @ d - .0) / .05, lat / .045) * .045 - .045, .008) * (fr > .02), PINK, .05).c
        A(f"hand{s}", lambda P, palm=palm: ellipsoid(P, palm, (.092, .066, .092)), pad_paint, k=.04)
        a["toes"] = []
        m.sc.short.append((palm + .05 * d, .10))
        for i in range(4):
            u = (i - 1.5) / 1.5
            w = np.array([s * .643, 0, .766])  # across the paw: the toes sit side by side, seen from the front
            base = palm + (.050 - .012 * u * u) * d + u * .060 * w
            tip = base + (.072 - .012 * u * u) * (d + u * .35 * w)
            B(f"toe{s}{i}", f"hand{s}", base)
            a["toes"].append((base, tip))
            A(f"toe{s}{i}", lambda P, base=base, tip=tip: cone(P, base, tip, .038, .034), (lambda P, tip=tip: Paint(len(P), D_).lay(edge(np.linalg.norm(P - tip - np.array([0, .034, 0]), axis=1) - .024, .006), PINK, .05).c), k=.014)
    # short legs, flat feet with three round toes
    for s in (-1, 1):
        H, An = np.array([s * .27, 0, .40]), np.array([s * .27, -.01, .12])
        A(f"legU{s}", lambda P, H=H, An=An: cone(P, H, An, .19, .15), flat(G_), k=joint(H, .10, .2))
        A(f"foot{s}", lambda P, s=s: ellipsoid(P, (s * .27, -.10, .075), (.125, .19, .075), I), flat(D_), k=.05)
        m.sc.short.append((np.array([s * .27, -.20, .07]), .10))
        for dx in (-.075, 0, .075):
            A(f"foot{s}", lambda P, s=s, dx=dx: ellipsoid(P, (s * .27 + dx, -.265, .062), (.048, .058, .048), I), flat(D_), k=.02)
    # the king's things: a string of bright beads where the scarf was, a short red cape, and a gold crown
    for i, th in enumerate(np.linspace(0, math.tau, 14, endpoint=False)):
        c = np.array([.335 * math.sin(th), -.01 - .325 * math.cos(th), 1.00 + .045 * math.cos(th)])
        A("chest", lambda P, c=c: ellipsoid(P, c, (.062, .062, .062)), flat(BEADS[i % len(BEADS)], .7), k=.004, soft=.002, over=True)
    m.sc.short.append((np.array([0, -.01, 1.0]), .46))

    for s in (-1, 1):  # grown-in cheek ruffs: three soft spikes of fur sweeping out from each cheek
        for j, (dx, dzz) in enumerate(((.34, .06), (.38, -.10), (.28, -.24))):
            r0 = np.array([s * .44, -.06, 1.34 + dzz * .6])
            A("head", lambda P, r0=r0, s=s, dx=dx, dzz=dzz: cone(P, r0, r0 + (s * dx, .02, dzz), .15, .03), flat(W_ if j else G_), k=.06)
            m.sc.short.append((r0 + (s * dx, 0, dzz), .22))
        et = np.array([s * .50, .02, 2.02])  # a dark tuft on each ear tip
        A(f"ear{s}", lambda P, et=et, s=s: cone(P, et - (s * .04, 0, .08), et + (s * .07, 0, .14), .05, .012), flat(D_), k=.03)
    for th in np.linspace(-1.2, 1.2, 7):  # a thick white ruff across its chest
        q = np.array([.36 * math.sin(th), -.02 - .33 * math.cos(th), .92 - .05 * math.cos(2 * th)])
        A("chest", lambda P, q=q: cone(P, q, q + (q[0] * .25, -.10, -.20), .13, .03), flat(W_), k=.06)
        m.sc.short.append((q, .25))
    cz = 1.98
    A("head", lambda P: torus(P, (0, 0, cz), .20, .040, I, (1, 1, 1.5)), flat(GOLD, .85), k=.006, soft=.002, over=True)
    for th in np.linspace(0, math.tau, 7, endpoint=False):
        b = np.array([.20 * math.sin(th), -.20 * math.cos(th), cz + .04])
        A("head", lambda P, b=b: cone(P, b, b + (0, 0, .13), .042, .012), flat(GOLD, .85), k=.006, soft=.002, over=True)
        A("head", lambda P, b=b: ellipsoid(P, b + (0, 0, .15), (.026, .026, .026)), flat(W_, .8), k=.003, soft=.002, over=True)
    m.sc.short.append((np.array([0, 0, cz + .08]), .34))
    m.box = ((-1.35, -1.0, -.03), (1.45, 1.15, 2.55))
    m.arms, m.tall = ARM, 2.35
    return m.build(m.box, cache=cache)


FUR = {"length": .026, "count": 17000, "kids": 16}
