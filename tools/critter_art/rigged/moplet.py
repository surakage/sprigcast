"""Moplet, built again from nothing: a baby sloth. A big round head with the sloth's pale face and the dark stripes
running down and out from its eyes, a sleepy little smile, a soft pear of a body, long arms that end in three pale
hooked claws, a cap of moss with one sprout growing from it, and moss in its fur."""
import math
import numpy as np
from model import *
from raccoon import _eye, joint, pose, SHAPES  # noqa: F401 (the same rig: the same poses turn it)

NAME, TALL, GAIT = "moplet", 1.62, "upright"
BR, DK, FACE, MOSS, MOSS2, PINK, CLAW, NOSE = "#a5845f", "#5b4030", "#f3e4c8", "#79b24c", "#5c9a3c", "#f2a0a0", "#efe3c8", "#3a2620"
HC, HR = (0, -.02, 1.30), (.60, .55, .52)
ARM = {s: dict(S=np.array([s * .31, -.02, .78]), d=np.array([s * .766, 0, -.643]), L1=.30, L2=.29) for s in (-1, 1)}
FUR = {"length": .040, "count": 17000, "kids": 16}


def build(cache=None):
    m = Model(NAME)
    I = Frame()
    hb = Ball(I, HC, HR)
    bb = Ball(I, (0, 0, .50), (.42, .38, .42))
    B = m.bone
    B("hips", None, (0, 0, .40))
    B("chest", "hips", (0, 0, .58))
    B("head", "chest", (0, 0, .92))
    sprout = np.array([.10, -.02, 1.86])
    for s in (-1, 1):
        a = ARM[s]
        a["E"] = a["S"] + a["L1"] * a["d"]
        a["Wr"] = a["E"] + a["L2"] * a["d"]
        B(f"ear{s}", "head", sprout if s > 0 else (s * .56, .02, 1.36))
        B(f"armU{s}", "chest", a["S"])
        B(f"armF{s}", f"armU{s}", a["E"])
        B(f"hand{s}", f"armF{s}", a["Wr"])
        B(f"legU{s}", "hips", (s * .20, 0, .30))
        B(f"foot{s}", f"legU{s}", (s * .21, -.01, .12))
    tp = spline([(0, .30, .34), (0, .40, .33), (0, .46, .36), (0, .50, .40), (0, .52, .44)], 12)
    for i in range(4):
        B(f"tail{i}", "hips" if i == 0 else f"tail{i - 1}", tp[i * 3])
    f = m.face
    f.update(look=(0, 0), blink=0, eyes="open", mouth="shut")
    mouth = curve2([(-.085, -.250), (-.045, -.285), (0, -.292), (.045, -.285), (.085, -.250)])
    m.sc.short.append((hb.at(0, -.10), .40))

    def head_paint(P):
        a, b = hb.ab(P)
        x = np.abs(a)
        pt = Paint(len(P), BR)
        pt.lay(edge(smin(ell2(x, b, 0, -.06, .40, .33), ell2(x, b, 0, -.26, .30, .16), .08), .03), FACE)  # the pale face
        pt.lay(edge(smin(ell2(x, b, .27, -.02, .17, .13, -.50), ell2(x, b, .44, -.17, .15, .065, -.62), .05), .018), DK)  # the stripes
        pt.lay(.8 * edge(ell2(x, b, .36, -.25, .085, .05), .035), PINK)
        if f["mouth"] == "open":
            d = np.maximum(ell2(a, b, 0, -.275, .060, .060), b + .248)
            pt.lay(edge(d), "#5b1f2b")
            pt.lay(edge(np.maximum(ell2(a, b, 0, -.315, .036, .024), d)), "#f08a96")
        else:
            pt.lay(edge(line2(a, b, mouth) - .011), NOSE)
        return pt.c

    def body_paint(P):
        a, b = bb.ab(P)
        pt = Paint(len(P), BR)
        pt.lay(.85 * edge(ell2(a, b, 0, -.06, .22, .26), .05), "#c9ad86")  # a paler belly
        n = np.sin(a * 23 + 1.3) * np.sin(b * 19 + a * 7)
        pt.lay(edge(ell2(a, b, .46, -.16, .17, .13, .5) - .03 * n, .03), MOSS)  # moss on one hip
        pt.lay(edge(ell2(a, b, -.62, .14, .10, .08, -.3) - .03 * n, .03), MOSS2)
        return pt.c

    A = m.add
    A("hips", lambda P: ellipsoid(P, (0, -.01, .42), (.44, .39, .33), I), body_paint)
    A("chest", lambda P: ellipsoid(P, (0, 0, .66), (.33, .30, .30), I), body_paint, k=.18)

    def tail_w(P):
        t = along(P, tp) * 4
        return {f"tail{i}": np.clip(1 - np.abs(t - (i + .9)) / 1.0, 0, 1) if i < 3 else np.clip(t - 2.9, 0, 1) for i in range(4)}
    A(tail_w, lambda P: tube(P, tp, np.linspace(.09, .055, 13), .04), flat(BR), k=.08)
    # the head: one ball, full cheeks, a short blunt muzzle with a broad dark nose
    A("head", lambda P: ellipsoid(P, HC, HR, I), head_paint, k=.05)
    for s in (-1, 1):
        A("head", lambda P, s=s: ellipsoid(P, (s * .26, -.10, 1.17), (.33, .31, .25), I), head_paint, k=.22)
    A("head", lambda P: ellipsoid(P, (0, -.49, 1.165), (.17, .11, .105), I), head_paint, k=.12)
    A("head", lambda P: ellipsoid(P, (0, -.605, 1.212), (.068, .036, .040), I), flat(NOSE, .7), k=.012, soft=.002, over=True)
    for s in (-1, 1):
        _eye(m, hb, s, .255, .025, .118, .138, lid_col=DK, iris=("#21110a", "#7a4a22"))
    # a small round ear on one side; on the other the moss cap covers it
    A("ear-1", lambda P: ellipsoid(P, (-.57, .04, 1.40), (.07, .08, .10), I), flat(BR), k=.06)
    # the cap of moss, bumpy at its edge, and the sprout: a bent stem and two leaves
    def moss_paint(P):
        n = np.sin(P[:, 0] * 31) * np.sin(P[:, 1] * 27 + 1.0) * np.sin(P[:, 2] * 35)
        return Paint(len(P), MOSS).lay(np.clip(.5 + 2.5 * n, 0, 1) * .55, MOSS2).c
    A("head", lambda P: ellipsoid(P, (.04, .02, 1.74), (.47, .44, .15), I), moss_paint, k=.03)
    for th in np.linspace(0, math.tau, 11, endpoint=False):
        c = (.04 + .43 * math.cos(th), .02 + .40 * math.sin(th), 1.70 - .045 * math.cos(th) + .02 * math.sin(3 * th))
        A("head", lambda P, c=c: ellipsoid(P, c, (.10, .10, .075), I), moss_paint, k=.05)
    sp = spline([tuple(sprout - (0, 0, .06)), tuple(sprout + (.02, 0, .12)), tuple(sprout + (.09, -.01, .25)), tuple(sprout + (.20, -.02, .33))], 8)
    A("ear1", lambda P: tube(P, sp, np.linspace(.034, .024, 9), .02), flat(MOSS2), k=.03)
    for tip, r in ((sprout + (.31, -.03, .37), (.14, .035, .07)), (sprout + (.13, -.01, .37), (.07, .03, .05))):
        A("ear1", lambda P, tip=tip, r=r: ellipsoid(P, (0, 0, 0), r, Frame(tuple(tip), rot(roll=-.25))), flat(MOSS), k=.03)
    m.sc.short.append((sprout + (.2, 0, .3), .40))
    m.sc.short.append((np.array([.04, .02, 1.76]), .34))
    # long arms; a paw is a small palm and three long hooked claws, side by side
    for s in (-1, 1):
        a = ARM[s]
        S, E, Wr, d = a["S"], a["E"], a["Wr"], a["d"]
        A(f"armU{s}", lambda P, S=S, E=E: cone(P, S, E, .112, .095), flat(BR), k=joint(S, .09, .15))
        A(f"armF{s}", lambda P, E=E, Wr=Wr: cone(P, E, Wr, .095, .085), flat(BR), k=.045)
        palm = Wr + .05 * d

        def pad_paint(P, palm=palm, d=d):
            q = P - palm
            lat = np.linalg.norm(q - np.outer(q @ d, d) - np.outer(q[:, 1], [0, 1, 0]), axis=1)
            return Paint(len(P), BR).lay(edge(np.hypot((q @ d) / .05, lat / .045) * .045 - .042, .008) * (q[:, 1] > .02), "#d9a79a", .05).c
        A(f"hand{s}", lambda P, palm=palm: ellipsoid(P, palm, (.090, .066, .090)), pad_paint, k=.04)
        a["toes"] = []
        m.sc.short.append((palm + .12 * d, .17))
        w = np.array([s * .643, 0, .766])
        for i in range(4):
            u = (min(i, 2) - 1.0)
            base = palm + (.055 - .010 * u * u) * d + u * .052 * w
            mid = base + .085 * (d + u * .18 * w)
            tip = mid + .075 * (d + u * .10 * w) + np.array([0, .045, 0])  # hooked: the tip curls toward the palm
            B(f"toe{s}{i}", f"hand{s}", base)
            a["toes"].append((base, tip))
            if i < 3:
                A(f"toe{s}{i}", lambda P, base=base, mid=mid, tip=tip: tube(P, np.array([base, mid, tip]), np.array([.036, .030, .012]), .0), flat(CLAW, .25), k=.012, soft=.003)
    # short legs, round feet with three small pale claws
    for s in (-1, 1):
        H, An = np.array([s * .20, 0, .30]), np.array([s * .21, -.01, .12])
        A(f"legU{s}", lambda P, H=H, An=An: cone(P, H, An, .155, .13), flat(BR), k=joint(H, .10, .2))
        A(f"foot{s}", lambda P, s=s: ellipsoid(P, (s * .21, -.09, .075), (.125, .18, .075), I), flat(BR), k=.05)
        m.sc.short.append((np.array([s * .21, -.24, .06]), .10))
        for dx in (-.07, 0, .07):
            A(f"foot{s}", lambda P, s=s, dx=dx: cone(P, np.array([s * .21 + dx, -.22, .055]), np.array([s * .21 + dx * 1.15, -.33, .030]), .034, .012), flat(CLAW, .25), k=.012, soft=.003)
    m.box = ((-1.15, -.85, -.03), (1.15, .85, 2.40))
    m.arms, m.tall = ARM, 2.0
    return m.build(m.box, cache=cache)
