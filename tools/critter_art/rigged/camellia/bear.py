"""Pinecub and Conifurr (KIND=pinecub|conifurr): a bear cub snug in a pine cone, and the young bear it grows into,
its cone split into scale shoulder guards, a crest of pine needles on its head. Same face, same fur, same needles."""
import os
from ckit import *

KIND = os.environ.get("KIND", "pinecub")
NAME, GAIT = KIND, "gallop"
BIG = KIND == "conifurr"
TALL = 2.0 if BIG else 1.60
FUR_, DK, CREAM, PINK, NOSE, CONE0, CONE1, CONE2, NEEDLE, NEEDLE2, PAD = "#a9764a", "#6e4526", "#f6e3c2", "#f2a0a0", "#2e1e18", "#9c6238", "#5e3519", "#c08a55", "#5fae48", "#3f8a3a", "#7a4a34"
DZ = .34 if BIG else 0.0
HC, HR = (0, -.02, 1.30 + DZ), ((.50, .47, .44) if BIG else (.59, .55, .52))
if BIG:
    ARM = {s: dict(S=np.array([s * .53, -.02, 1.08]), d=np.array([s * .766, 0, -.643]), L1=.44, L2=.42) for s in (-1, 1)}
else:
    ARM = {s: dict(S=np.array([s * .33, -.04, .80]), d=np.array([s * .766, 0, -.643]), L1=.27, L2=.25) for s in (-1, 1)}
FUR = {"length": .034, "count": 17000, "kids": 16}


def build(cache=None):
    m = Model(NAME)
    hb = Ball(I, HC, HR)
    bc, br = ((0, 0, .62), (.44, .40, .52)) if BIG else ((0, 0, .50), (.47, .43, .46))
    bb = Ball(I, bc, br)
    hipz = .34 if BIG else .28
    legs = {s: ((s * .21, 0, hipz), (s * .22, -.01, .12)) for s in (-1, 1)}
    tp = spline([(0, .30, .40), (0, .40, .40), (0, .47, .43), (0, .51, .47), (0, .53, .50)], 12)
    skeleton(m, ARM, hips=(0, 0, .40), chest=(0, 0, .62 + DZ * .6), head=(0, 0, .92 + DZ),
             ears={s: (s * .36, .02, 1.68 + DZ) for s in (-1, 1)}, legs=legs, tail=tp)
    f = m.face
    m.sc.short.append((hb.at(0, -.12), .36))
    fur = flat(FUR_)

    def head_paint(P):
        a, b = hb.ab(P)
        x = np.abs(a)
        pt = Paint(len(P), FUR_)
        pt.lay(edge(smin(ell2(x, b, 0, -.20, .25, .19), ell2(x, b, 0, -.10, .15, .16), .06), .03), CREAM)  # the pale muzzle
        pt.lay(.55 * edge(ell2(x, b, .26, .25, .10, .04, -.2), .03), "#c79a6c")  # soft brows
        pt.lay(.8 * edge(ell2(x, b, .40, -.22, .09, .055), .035), PINK)
        mouth(pt, f, a, b, -.262, col=NOSE)
        return pt.c

    def cone_paint(P):
        a, b = bb.ab(P)
        t = scales(a, b)
        pt = Paint(len(P), CONE0, .06)
        pt.lay(np.clip((t - .45) / .5, 0, 1) * .9, CONE1, .06)
        pt.lay(np.clip(1 - t / .22, 0, 1) * .8, CONE2, .06)
        return pt.c

    def belly_paint(P):
        a, b = bb.ab(P)
        return Paint(len(P), FUR_).lay(.9 * edge(ell2(a, b, 0, -.04, .24, .30), .05), CREAM).c

    A = m.add
    if BIG:
        A("hips", lambda P: ellipsoid(P, (0, -.01, .48), (.47, .43, .40), I), belly_paint)
        A("chest", lambda P: ellipsoid(P, (0, .02, .96), (.56, .42, .42), I), belly_paint, k=.2)  # a great barrel chest and a hump of shoulders
        A("chest", lambda P: ellipsoid(P, (0, .20, 1.22), (.40, .30, .26), I), fur, k=.15)
    else:  # the cone: a fat egg of scales, open at the top where the cub's shoulders come out
        def cone_f(P):
            a, b = bb.ab(P)
            return ellipsoid(P, bc, br, I) - .016 * (1 - np.clip(scales(a, b), 0, 1))
        A("hips", cone_f, cone_paint, k=.02)
        A("chest", lambda P: ellipsoid(P, (0, -.01, .84), (.33, .30, .20), I), fur, k=.05)
        A("chest", lambda P: torus(P, (0, 0, .86), .345, .055, I), flat(CONE1, .06), k=.02, soft=.004)
    A(tail_w(tp), lambda P: tube(P, tp, np.linspace(.10, .07, 13), .04), fur, k=.08)
    A("head", lambda P: ellipsoid(P, HC, HR, I), head_paint, k=.05)
    for s in (-1, 1):
        A("head", lambda P, s=s: ellipsoid(P, (s * (.22 if BIG else .26), -.10, 1.17 + DZ), (.28, .28, .22) if BIG else (.32, .31, .25), I), head_paint, k=.22)
    A("head", lambda P: ellipsoid(P, (0, -.50 if BIG else -.47, 1.155 + DZ), (.21, .19, .14) if BIG else (.20, .13, .125), I), head_paint, k=.12)
    A("head", lambda P: ellipsoid(P, (0, -.685 if BIG else -.598, 1.215 + DZ), (.080, .042, .052) if BIG else (.070, .038, .046), I), flat(NOSE, .7), k=.012, soft=.002, over=True)
    for s in (-1, 1):
        _eye(m, hb, s, .262, .035, .120, .142, lid_col=DK, iris=("#21110a", "#8a5526"))
        ec = np.array([s * (.37 if BIG else .43), .03, (1.66 if BIG else 1.71) + DZ])

        def ear_paint(P, ec=ec):
            q = P - ec
            return Paint(len(P), FUR_).lay(edge(np.hypot(q[:, 0], q[:, 2]) - .085, .02) * (q[:, 1] < 0), "#d9a58a").c
        A(f"ear{s}", lambda P, ec=ec: ellipsoid(P, ec, (.155, .085, .15), I), ear_paint, k=.06)
        m.cut(lambda P, ec=ec: ellipsoid(P, ec + (0, -.10, 0), (.09, .06, .09), I), k=.04)
    # pine needles: a little sprig on the cub; the grown bear carries a whole little fir tree on its head and a pine cone for a tail
    top = np.array([0, -.02, 1.80 + DZ])
    if BIG:
        top = np.array([0, -.02, 1.70 + DZ])
        for j, (ang, ln) in enumerate([(-.75, .26), (-.38, .32), (0, .36), (.38, .32), (.75, .26)]):
            for dy in (-.05, .05):
                tip = top + (math.sin(ang) * ln, dy, math.cos(ang) * ln)
                A("head", lambda P, tip=tip, dy=dy: cone(P, top + (0, dy, -.05), tip, .030, .012), flat(NEEDLE if (j + (dy > 0)) % 2 == 0 else NEEDLE2, .05), k=.012, soft=.003)
        TF = Frame((0, .58, .46), rot(pitch=-1.1))
        tb = Ball(TF, (0, 0, 0), (.17, .17, .24))

        def tail_f(P):
            return ellipsoid(P, (0, 0, 0), (.17, .17, .24), TF) - .014 * (1 - np.clip(scales(*tb.ab(P), .10, .08), 0, 1))

        def tail_paint(P):
            t = scales(*tb.ab(P), .10, .08)
            return Paint(len(P), CONE0, .06).lay(np.clip((t - .45) / .5, 0, 1) * .9, CONE1, .06).lay(np.clip(1 - t / .22, 0, 1) * .8, CONE2, .06).c
        A("tail1", tail_f, tail_paint, k=.02, soft=.004)
    else:
        fans = [(-.5, .24), (0, .30), (.5, .24)]
        for j, (ang, ln) in enumerate(fans):
            tip = top + (math.sin(ang) * ln, 0, math.cos(ang) * ln)
            A("head", lambda P, tip=tip: cone(P, top + (0, 0, -.05), tip, .030, .012), flat(NEEDLE if j % 2 == 0 else NEEDLE2, .05), k=.012, soft=.003)
    m.sc.short.append((top + (0, 0, .15), .30))
    for s in (-1, 1):
        arm(m, s, fur, r=(.165, .14, .125) if BIG else (.105, .092, .085), palm=(.125, .085, .125) if BIG else (.088, .064, .088), pad=PAD,
            toe=(.060, .040, .036), claw="#efe3c8" if BIG else None)
        leg(m, s, *legs[s], fur, r=(.17, .14) if BIG else (.15, .13), foot=(.14, .20, .08) if BIG else (.125, .18, .075), claw="#efe3c8" if BIG else None)
        if BIG:  # shoulder guards of cone scales, with a tuft of needles
            a = ARM[s]
            sc_ = a["S"] + np.array([s * .05, 0, .06])
            sb = Ball(Frame(tuple(sc_), rot(roll=s * .6)), (0, 0, 0), (.23, .23, .20))

            def guard_f(P, sc_=sc_, sb=sb):
                a_, b_ = sb.ab(P)
                return ellipsoid(P, sc_, (.235, .24, .20), I) - .014 * (1 - np.clip(scales(a_, b_, .10, .08), 0, 1))

            def guard_paint(P, sb=sb):
                t = scales(*sb.ab(P), .10, .08)
                return Paint(len(P), CONE0, .06).lay(np.clip((t - .45) / .5, 0, 1) * .9, CONE1, .06).lay(np.clip(1 - t / .22, 0, 1) * .8, CONE2, .06).c
            A(f"armU{s}", guard_f, guard_paint, k=.02, soft=.004)
            base = np.array([s * .56, .24, 1.20])  # a little fir tree grows from the back of each shoulder, leaning back so
            up = np.array([s * .14, .56, .82]); up /= np.linalg.norm(up)  # it stands up from its back when it runs on all fours
            ex = np.cross(up, [0, 1.0, 0]); ex /= np.linalg.norm(ex)
            ey = np.cross(up, ex)
            for j, (z0, z1, r) in enumerate(((.0, .36, .21), (.24, .58, .165), (.46, .84, .115))):
                def tier(P, z0=z0, z1=z1, r=r, base=base, up=up, ex=ex, ey=ey):
                    q = P - base
                    h = q @ up
                    ang = np.arctan2(q @ ey, q @ ex)
                    return cone(P, base + up * z0, base + up * z1, r, .02) - .016 * np.cos(ang * 7) * np.clip((z1 - h) / (z1 - z0), 0, 1)
                A("chest", tier, flat(NEEDLE if j % 2 == 0 else NEEDLE2, .05), k=.015, soft=.004)
    m.box = ((-1.45, -.95, -.03), (1.45, .95, 2.75))
    return m.build(m.box, cache=cache)
