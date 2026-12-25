"""Steamacaque: a little snow monkey fresh from its hot spring. Thick fluffy grey-beige fur, a bare rosy heart-shaped
face warm from the steam, round ears, long arms with real monkey paws, a short stub tail, and a folded towel on its head.
Same bones and pose keys as the raccoon (raccoon.pose turns it; film.py CRITTER=tmonk plays it)."""
import math
import numpy as np
from model import *
from sculpt import box as sbox
from raccoon import _eye, joint, pose, SHAPES  # noqa: F401

NAME, TALL, GAIT = "steamacaque", 1.78, "gallop"
FURC, DK, FACE, ROSE, PALM, TOWEL, STRIPE = "#c2b2a2", "#8f7d6e", "#f6a79c", "#ee7f86", "#e58a84", "#fffdf6", "#7fc4dc"
HC, HR = (0, -.02, 1.30), (.58, .54, .52)
ARM = {s: dict(S=np.array([s * .31, -.02, .78]), d=np.array([s * .766, 0, -.643]), L1=.30, L2=.29) for s in (-1, 1)}
FUR = {"length": .052, "count": 17000, "kids": 18}


def build(kind=None, cache=None):
    m = Model(NAME)
    m.K = {"fur": FUR}
    I = Frame()
    hb = Ball(I, HC, HR)
    bb = Ball(I, (0, 0, .50), (.40, .36, .42))
    B = m.bone
    B("hips", None, (0, 0, .40))
    B("chest", "hips", (0, 0, .58))
    B("head", "chest", (0, 0, .92))
    for s in (-1, 1):
        a = ARM[s]
        a["E"] = a["S"] + a["L1"] * a["d"]
        a["Wr"] = a["E"] + a["L2"] * a["d"]
        B(f"ear{s}", "head", (s * .55, .04, 1.36))
        B(f"armU{s}", "chest", a["S"])
        B(f"armF{s}", f"armU{s}", a["E"])
        B(f"hand{s}", f"armF{s}", a["Wr"])
        B(f"legU{s}", "hips", (s * .20, 0, .30))
        B(f"foot{s}", f"legU{s}", (s * .21, -.01, .12))
    tp = spline([(0, .30, .36), (0, .40, .38), (0, .47, .43), (0, .51, .50), (0, .52, .57)], 12)
    for i in range(4):
        B(f"tail{i}", "hips" if i == 0 else f"tail{i - 1}", tp[i * 3])
    f = m.face
    f.update(look=(0, 0), blink=0, eyes="open", mouth="shut")
    mouth = curve2([(-.085, -.265), (-.045, -.292), (0, -.272), (.045, -.292), (.085, -.265)])
    m.sc.short.append((hb.at(0, -.16), .30))

    def face_d(a, b):
        """The bare face: a heart, two lobes round the eyes meeting in a point at the chin."""
        x = np.abs(a)
        return smin(smin(ell2(x, b, .22, .06, .25, .23), ell2(x, b, 0, -.16, .30, .20), .10), ell2(x, b, 0, -.02, .20, .22), .08)

    def head_paint(P):
        a, b = hb.ab(P)
        x = np.abs(a)
        pt = Paint(len(P), FURC)
        d = face_d(a, b)
        pt.lay(edge(d - .03, .03) * .5, DK)
        pt.lay(edge(d, .014), FACE, .06)
        pt.lay(.8 * edge(ell2(x, b, .33, -.13, .10, .062), .035), ROSE, .06)
        pt.lay(.35 * edge(ell2(a, b, 0, -.17, .13, .06), .04), ROSE, .06)  # a warm nose bridge
        for s in (-1, 1):
            pt.lay(edge(ell2(a, b, s * .028, -.185, .012, .018), .004), "#8a3f4a", .06)
        if f["mouth"] == "open":
            dd = np.maximum(ell2(a, b, 0, -.295, .062, .060), b + .262)
            pt.lay(edge(dd), "#5b1f2b")
            pt.lay(edge(np.maximum(ell2(a, b, 0, -.335, .038, .024), dd)), "#f08a96")
        else:
            pt.lay(edge(line2(a, b, mouth) - .010), "#7a3040")
        return pt.c

    def body_paint(P):
        a, b = bb.ab(P)
        return Paint(len(P), FURC).lay(edge(ell2(a, b, 0, -.08, .20, .26), .06) * .7, "#e6dacb").c

    A = m.add
    A("hips", lambda P: ellipsoid(P, (0, -.02, .42), (.41, .37, .32), I), body_paint)
    A("chest", lambda P: ellipsoid(P, (0, 0, .66), (.33, .30, .32), I), body_paint, k=.16)
    tr = np.interp(np.linspace(0, 1, 13), [0, .5, 1], [.085, .075, .055])

    def tail_w(P):
        t = along(P, tp) * 4
        return {f"tail{i}": np.clip(1 - np.abs(t - (i + .9)) / 1.0, 0, 1) if i < 3 else np.clip(t - 2.9, 0, 1) for i in range(4)}
    A(tail_w, lambda P: tube(P, tp, tr, .04), flat(FURC), k=joint((0, .30, .36), .08, .14))
    A("head", lambda P: ellipsoid(P, HC, HR, I), head_paint, k=.05)
    for s in (-1, 1):
        A("head", lambda P, s=s: ellipsoid(P, (s * .27, -.08, 1.17), (.32, .31, .25), I), head_paint, k=.22)
    A("head", lambda P: ellipsoid(P, (0, -.47, 1.14), (.20, .13, .13), I), head_paint, k=.13)  # a short soft muzzle
    for s in (-1, 1):
        _eye(m, hb, s, .225, .075, .122, .146, lid_col=FACE, iris=("#2a150b", "#8a5a2a"))
        ear = Frame((s * .55, .04, 1.36), rot(roll=s * 1.05))

        def ear_paint(P, ear=ear):
            q = ear.local(P)
            pt = Paint(len(P), FACE, .06)
            pt.lay(edge(ell2(q[:, 0], q[:, 2], 0, .10, .055, .06), .012) * (q[:, 1] < 0), ROSE, .06)
            return pt.c
        A(f"ear{s}", lambda P, ear=ear: ellipsoid(P, (0, 0, .10), (.105, .045, .115), ear), ear_paint, k=.05)
    for s in (-1, 1):
        a = ARM[s]
        S, E, Wr, d = a["S"], a["E"], a["Wr"], a["d"]
        A(f"armU{s}", lambda P, S=S, E=E: cone(P, S, E, .100, .086), flat(FURC), k=joint(S, .09, .15))
        A(f"armF{s}", lambda P, E=E, Wr=Wr: cone(P, E, Wr, .086, .074), flat(FURC), k=.045)
        palm = Wr + .055 * d

        def pad_paint(P, palm=palm, d=d):
            return Paint(len(P), PALM, .06).c
        A(f"hand{s}", lambda P, palm=palm: ellipsoid(P, palm, (.088, .062, .088)), pad_paint, k=.04)
        a["toes"] = []
        m.sc.short.append((palm + .05 * d, .10))
        for i in range(4):
            u = (i - 1.5) / 1.5
            w = np.array([s * .643, 0, .766])
            base = palm + (.050 - .012 * u * u) * d + u * .058 * w
            tip = base + (.080 - .012 * u * u) * (d + u * .35 * w)
            B(f"toe{s}{i}", f"hand{s}", base)
            a["toes"].append((base, tip))
            A(f"toe{s}{i}", lambda P, base=base, tip=tip: cone(P, base, tip, .034, .030), flat(PALM, .06), k=.014)
    for s in (-1, 1):
        H, An = np.array([s * .20, 0, .30]), np.array([s * .21, -.01, .12])
        A(f"legU{s}", lambda P, H=H, An=An: cone(P, H, An, .15, .120), flat(FURC), k=joint(H, .10, .2))
        A(f"foot{s}", lambda P, s=s: ellipsoid(P, (s * .21, -.10, .072), (.118, .185, .072), I), flat(PALM, .06), k=.05)
        for dx in (-.07, 0, .07):
            A(f"foot{s}", lambda P, s=s, dx=dx: ellipsoid(P, (s * .21 + dx, -.262, .058), (.044, .056, .044), I), flat(PALM, .06), k=.02)
    # the towel: folded in three, laid on its head, blue stripes at each end
    tf = Frame((0, .02, HC[2] + HR[2] * .93), rot(roll=.06, pitch=-.06))

    def towel_paint(P):
        q = tf.local(P)
        pt = Paint(len(P), TOWEL, .05)
        for xx in (.20, .255):
            pt.lay(edge(np.abs(np.abs(q[:, 0]) - xx) - .014, .006), STRIPE, .05)
        pt.lay(edge(np.abs(q[:, 2] - .012) - .004, .004) * .25, "#d9d4c6", .05)
        return pt.c
    A("head", lambda P: sbox(P, (0, 0, .03), (.33, .215, .050), tf, r=.045) + .006 * np.sin(tf.local(P)[:, 0] * 60) * np.sin(tf.local(P)[:, 1] * 60), towel_paint, k=.014, soft=.004)
    A("head", lambda P: sbox(P, (0, 0, .105), (.31, .195, .040), tf, r=.038), towel_paint, k=.010, soft=.004)
    m.box = ((-1.0, -.85, -.03), (1.0, .85, 2.10))
    m.arms, m.tall = ARM, 2.0
    return m.build(m.box, cache=cache)
