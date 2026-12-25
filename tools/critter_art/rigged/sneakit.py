"""Sneakit: the raccoon kit, before it has a scarf. A bigger head for its body, shorter arms and a short fat tail,
rounder eyes, and the first thing it ever took: a gold coin on a cord round its neck."""
import math
import numpy as np
from model import *

G_, D_, W_, PINK, RED, CREAM = "#9a9cc0", "#3d3a57", "#fbf7f2", "#f2a0ae", "#d9404f", "#fbf0dc"
HC, HR = (0, -.02, 1.30), (.64, .59, .57)
ARM = {s: dict(S=np.array([s * .31, -.02, .74]), d=np.array([s * .766, 0, -.643]), L1=.17, L2=.16) for s in (-1, 1)}
SHAPES = {"shut": [(-.7, .05), (-.35, -.17), (0, -.24), (.35, -.17), (.7, .05)], "happy": [(-.7, -.22), (-.35, .10), (0, .20), (.35, .10), (.7, -.22)],
          "hurt": [(.62, .48), (-.5, 0), (.62, -.48)], "out": [(-.5, .5), (.5, -.5), (0, 0), (-.5, -.5), (.5, .5)]}


HALF = .50
NAME, TALL, GAIT = "sneakit", 1.55, "gallop"
GOLD = "#f2c33d"
from raccoon import _eye, joint, pose, SHAPES  # noqa: E402,F401 (the same rig)


def build(cache=None):
    m = Model(NAME)
    I = Frame()
    hb = Ball(I, HC, HR)
    bb = Ball(I, (0, 0, .48), (.31, .29, .34))
    B = m.bone
    B("hips", None, (0, 0, .40))
    B("chest", "hips", (0, 0, .56))
    B("head", "chest", (0, 0, .92))
    for s in (-1, 1):
        a = ARM[s]
        a["E"] = a["S"] + a["L1"] * a["d"]
        a["Wr"] = a["E"] + a["L2"] * a["d"]
        B(f"ear{s}", "head", (s * .50, .02, 1.72))
        B(f"armU{s}", "chest", a["S"])
        B(f"armF{s}", f"armU{s}", a["E"])
        B(f"hand{s}", f"armF{s}", a["Wr"])
        B(f"legU{s}", "hips", (s * .19, 0, .32))
        B(f"foot{s}", f"legU{s}", (s * .20, -.01, .12))
    tp = spline([(0, .24, .36), (.12, .36, .32), (.24, .42, .36), (.32, .40, .46), (.34, .34, .58)], 12)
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
        pt.lay(edge(ell2(x, b, .28, .02, .19, .19), .02), D_)  # only two round patches yet: the mask comes later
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
    A("hips", lambda P: ellipsoid(P, (0, -.02, .42), (.32, .30, .27), I), body_paint)
    A("chest", lambda P: ellipsoid(P, (0, 0, .64), (.25, .24, .27), I), body_paint, k=.16)
    # the tail: fat, ringed, curling up behind and to one side
    tr = np.interp(np.linspace(0, 1, 13), [0, .28, .55, .8, 1], [.10, .15, .17, .15, .08])

    def tail_paint(P):
        t = along(P, tp)
        pt = Paint(len(P), G_)
        pt.lay(edge(-np.sin(t * np.pi * 3 - .6) * .035, .012), D_)
        pt.lay(edge((.90 - t) * .9, .012), D_)
        return pt.c

    def tail_w(P):
        t = along(P, tp) * 4
        return {f"tail{i}": np.clip(1 - np.abs(t - (i + .9)) / 1.0, 0, 1) if i < 3 else np.clip(t - 2.9, 0, 1) for i in range(4)} | {"hips": np.clip(.9 - t, 0, 1) * .0}
    A(tail_w, lambda P: tube(P, tp, tr, .06), tail_paint, k=joint((0, .24, .38), .10, .18))
    # head: one ball with full cheeks and a short muzzle
    A("head", lambda P: ellipsoid(P, HC, HR, I), head_paint, k=.05)
    for s in (-1, 1):
        A("head", lambda P, s=s: ellipsoid(P, (s * .27, -.10, 1.20), (.32, .31, .25), I), head_paint, k=.22)
    A("head", lambda P: ellipsoid(P, (0, -.50, 1.215), (.17, .12, .105), I), head_paint, k=.11)
    A("head", lambda P: ellipsoid(P, (0, -.625, 1.262), (.052, .036, .036), I), flat("#241a26", .7), k=.012, soft=.002, over=True)
    for s in (-1, 1):
        _eye(m, hb, s, .27, .025, .140, .166)
        ear = Frame((s * .50, .02, 1.72), rot(roll=s * .62))

        def ear_paint(P, ear=ear):
            q = ear.local(P)
            pt = Paint(len(P), G_)
            inner = ell2(q[:, 0], q[:, 2], 0, .11, .15, .15)
            pt.lay(edge(inner + .035, .02) * (q[:, 1] < 0), D_)
            pt.lay(edge(inner, .012) * (q[:, 1] < 0), PINK)
            return pt.c
        A(f"ear{s}", lambda P, ear=ear: ellipsoid(P, ear.to_world((0, 0, .10)), (.25, .10, .25)), ear_paint, k=.07)
        m.cut(lambda P, ear=ear: ellipsoid(P, (0, -.12, .11), (.14, .05, .14), ear), k=.04)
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
        H, An = np.array([s * .19, 0, .32]), np.array([s * .20, -.01, .12])
        A(f"legU{s}", lambda P, H=H, An=An: cone(P, H, An, .15, .128), flat(G_), k=joint(H, .10, .2))
        A(f"foot{s}", lambda P, s=s: ellipsoid(P, (s * .20, -.10, .075), (.125, .19, .075), I), flat(D_), k=.05)
        m.sc.short.append((np.array([s * .20, -.20, .07]), .10))
        for dx in (-.075, 0, .075):
            A(f"foot{s}", lambda P, s=s, dx=dx: ellipsoid(P, (s * .20 + dx, -.265, .062), (.048, .058, .048), I), flat(D_), k=.02)
    # its trinket: a gold coin on a thin cord round its neck
    A("chest", lambda P: torus(P, (0, -.01, .885), .262, .018, I, (1, 1, .85)), flat("#6b4a3a", .2), k=.006, soft=.002)
    cn = np.array([0, -.335, .74])
    A("chest", lambda P: ellipsoid(P, cn, (.075, .028, .075)), (lambda P: Paint(len(P), GOLD, .8).lay(edge(np.abs(np.hypot(P[:, 0] - cn[0], P[:, 2] - cn[2]) - .045) - .008, .006), "#c98a1e", .8).c), k=.008, soft=.002, over=True)
    m.sc.short.append((cn, .14))
    m.box = ((-1.0, -.85, -.03), (1.10, .85, 2.10))
    m.arms, m.tall = ARM, 2.0
    return m.build(m.box, cache=cache)


FUR = {"length": .030, "count": 16000, "kids": 16}
