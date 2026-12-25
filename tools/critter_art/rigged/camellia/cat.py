"""Kettlekit and Steamtabby (KIND=kettlekit|steamtabby): an orange tabby kitten that lives in a copper kettle, its
lid for a hat, and the cat it grows into, whose tail ends in the kettle's spout. Same face, stripes and copper."""
import os
from ckit import *

KIND = os.environ.get("KIND", "kettlekit")
BIG = KIND == "steamtabby"
NAME, GAIT = KIND, ("gallop" if BIG else "upright")
TALL = 1.86 if BIG else 1.62
OR, DK, CREAM, PINK, NOSE, COP, COP2, COPHI, GOLD, PADC = "#f0a050", "#b8652f", "#fff0d6", "#f7a8a8", "#e8788a", "#c96a3c", "#8a4322", "#eaa070", "#ffc93a", "#f2a0ae"
DZ = .22 if BIG else .10
HC, HR = (0, -.02, 1.30 + DZ), ((.55, .51, .47) if BIG else (.56, .53, .49))
if BIG:
    ARM = {s: dict(S=np.array([s * .31, -.03, .94]), d=np.array([s * .766, 0, -.643]), L1=.33, L2=.31) for s in (-1, 1)}
    TAILP = [(0, .26, .36), (.30, .52, .30), (.62, .50, .50), (.74, .36, .84), (.66, .26, 1.16)]
else:
    ARM = {s: dict(S=np.array([s * .27, -.20, .95]), d=np.array([s * .766, 0, -.643]), L1=.25, L2=.24) for s in (-1, 1)}
    TAILP = [(0, .1, .40), (0, .12, .42), (0, .14, .44), (0, .16, .46), (0, .18, .48)]
FUR = {"length": .026, "count": 17000, "kids": 16}


def build(cache=None):
    m = Model(NAME)
    hb = Ball(I, HC, HR)
    bc, br = ((0, 0, .58), (.40, .37, .50)) if BIG else ((0, 0, .47), (.52, .48, .41))
    bb = Ball(I, bc, br)
    if BIG:
        legs = {s: ((s * .19, 0, .30), (s * .20, -.01, .11)) for s in (-1, 1)}
    else:
        legs = {s: ((s * .20, -.16, .22), (s * .21, -.22, .10)) for s in (-1, 1)}
    tp = spline(TAILP, 12)
    skeleton(m, ARM, hips=(0, 0, .40), chest=(0, 0, .58 + DZ * .6), head=(0, 0, .92 + DZ),
             ears={s: (s * .36, .02, 1.70 + DZ) for s in (-1, 1)}, legs=legs, tail=tp)
    f = m.face
    m.sc.short.append((hb.at(0, -.12), .34))
    fur = flat(OR)

    def head_paint(P):
        a, b = hb.ab(P)
        x = np.abs(a)
        pt = Paint(len(P), OR)
        pt.lay(edge(smin(ell2(x, b, 0, -.21, .26, .16), ell2(x, b, 0, -.08, .12, .16), .06), .03), CREAM)
        for cx, ln in ((0, .13), (.11, .10)):  # the tabby's forehead stripes
            pt.lay(.9 * edge(ell2(x, b, cx, .40 - cx * .3, .026, ln, -.25 * (cx > 0)), .012), DK)
        for cb in (-.02, -.13):  # cheek stripes
            pt.lay(.9 * edge(ell2(x, b, .60, cb, .10, .022, -.25), .012), DK)
        pt.lay(.8 * edge(ell2(x, b, .40, -.21, .085, .05), .035), PINK)
        mouth(pt, f, a, b, -.262, w=.058, col="#4a2410")
        return pt.c

    def body_paint(P):
        a, b = bb.ab(P)
        pt = Paint(len(P), OR)
        pt.lay(.95 * edge(ell2(a, b, 0, -.02, .20, .30), .04), CREAM)
        pt.lay(.9 * edge(np.abs((b + .12) % .19 - .095) - .020, .010) * edge(.26 - np.abs(a), .03), DK)
        return pt.c

    def copper(P):
        a, b = bb.ab(P)
        z = P[:, 2]
        pt = Paint(len(P), COP, .5)
        pt.lay(np.clip((.30 - z) / .35, 0, 1) * .6, COP2, .5)
        pt.lay(.5 * edge(ell2(a, b, -.22, .12, .06, .16, .3), .05), COPHI, .5)  # a soft shine on one shoulder
        pt.lay(edge(np.abs(z - .31) - .020, .006), COP2, .4)
        th = np.arctan2(P[:, 0], -P[:, 1])
        st = math.tau / 12
        pt.lay(edge(np.hypot(((th / st + .5) % 1 - .5) * st * .5, z - .40) - .024, .006), COP2, .6)  # rivets
        return pt.c

    A = m.add
    if BIG:
        A("hips", lambda P: ellipsoid(P, (0, -.01, .44), (.41, .37, .34), I), body_paint)
        A("chest", lambda P: ellipsoid(P, (0, 0, .78), (.32, .29, .33), I), body_paint, k=.2)
        A("chest", lambda P: torus(P, (0, -.01, 1.03), .245, .055, I, (1, 1, .8)), flat(COP, .5), k=.012, soft=.003)  # copper collar
        A("chest", lambda P: ellipsoid(P, (0, -.30, .98), (.060, .055, .060), I), flat(GOLD, .6), k=.008, soft=.002)  # its bell
        m.sc.short.append((np.array([0, -.30, .98]), .13))

        def tail_paint(P):
            t = along(P, tp)
            pt = Paint(len(P), OR)
            pt.lay(.9 * edge(np.abs((t * 7.5) % 1 - .5) - .16, .04) * (t < .68), DK)
            pt.lay(edge((.70 - t) * 1.2, .01), COP, .5)
            pt.lay(edge(np.abs(t - .715) * 1.2 - .018, .006), GOLD, .6)
            pt.lay(edge((.955 - t) * 1.2, .006), COP2, .5)
            return pt.c
        tr = np.interp(np.linspace(0, 1, 13), [0, .3, .68, .72, .88, 1], [.085, .11, .105, .12, .075, .105])
        A(tail_w(tp), lambda P: tube(P, tp, tr, .05), tail_paint, k=joint((0, .26, .36), .08, .16))
        m.sc.short.append((np.asarray(tp[-1]), .30))
    else:
        A("hips", lambda P: np.maximum(ellipsoid(P, bc, br, I), .055 - P[:, 2]), copper, k=.02)
        A("hips", lambda P: torus(P, (0, 0, .835), .315, .050, I), flat(COP2, .5), k=.015, soft=.004)  # the rim
        sp = spline([(.40, -.02, .46), (.62, -.02, .52), (.74, -.02, .74), (.90, -.02, .88)], 8)
        A("hips", lambda P: tube(P, sp, np.linspace(.125, .065, 9), .03), copper, k=.06)
        A("hips", lambda P: ellipsoid(P, (.915, -.02, .895), (.075, .075, .05), Frame((0, 0, 0), rot(roll=0))), flat(COP2, .5), k=.02, soft=.004)
        hd = spline([(-.40, 0, .72), (-.66, 0, .78), (-.82, 0, .56), (-.68, 0, .32), (-.44, 0, .28)], 10)
        A("hips", lambda P: tube(P, hd, np.full(11, .052), .0), flat(COP2, .5), k=.03, soft=.004)
        A("chest", lambda P: ellipsoid(P, (0, -.03, .90), (.30, .27, .16), I), fur, k=.04)
    A("head", lambda P: ellipsoid(P, HC, HR, I), head_paint, k=.05)
    for s in (-1, 1):
        A("head", lambda P, s=s: ellipsoid(P, (s * .25, -.10, 1.17 + DZ), (.31, .30, .24), I), head_paint, k=.22)
    A("head", lambda P: ellipsoid(P, (0, -.47, 1.155 + DZ), (.15, .11, .10), I), head_paint, k=.11)
    A("head", lambda P: ellipsoid(P, (0, -.578, 1.205 + DZ), (.046, .032, .034), I), flat(NOSE, .6), k=.012, soft=.002, over=True)
    for s in (-1, 1):
        _eye(m, hb, s, .262, .035, .120, .145, lid_col=DK, iris=("#2a5a22", "#8fd05a"))
        ear = Frame((s * .37, .02, 1.66 + DZ), rot(roll=s * .40))

        def ear_paint(P, ear=ear):
            q = ear.local(P)
            pt = Paint(len(P), OR)
            pt.lay(edge(ell2(q[:, 0], q[:, 2], 0, .12, .105, .13), .012) * (q[:, 1] < 0), PINK)
            return pt.c
        A(f"ear{s}", lambda P, ear=ear: cone(P, ear.to_world((0, 0, 0)), ear.to_world((0, 0, .24)), .21, .07, (1, .42, 1)), ear_paint, k=.07)
        m.cut(lambda P, ear=ear: ellipsoid(P, (0, -.11, .12), (.09, .05, .11), ear), k=.04)
    if not BIG:  # the kettle's lid, worn as a hat between its ears
        tz = HC[2] + HR[2]
        A("head", lambda P: np.maximum(ellipsoid(P, (0, -.02, tz - .03), (.25, .24, .11), I), (tz - .05) - P[:, 2]), flat(COP, .5), k=.015, soft=.004)
        A("head", lambda P: torus(P, (0, -.02, tz - .045), .235, .030, I), flat(COP2, .5), k=.01, soft=.003)
        A("head", lambda P: ellipsoid(P, (0, -.02, tz + .11), (.055, .055, .05), I), flat(COP2, .5), k=.03, soft=.004)
        m.sc.short.append((np.array([0, -.02, tz]), .34))
    cream = flat(CREAM)
    for s in (-1, 1):
        if BIG:
            def arm_paint(P, a=ARM[s]):
                t = (P - a["S"]) @ a["d"]
                return Paint(len(P), OR).lay(.9 * edge(np.abs((t + .03) % .15 - .075) - .018, .010) * (t < .50), DK).lay(edge(.56 - t, .02), CREAM).c
            arm(m, s, arm_paint, r=(.10, .086, .078), palm=(.084, .062, .084), pad=PADC, hand_paint=cream, toe=(.050, .036, .032))
            leg(m, s, *legs[s], fur, r=(.145, .12), foot=(.115, .19, .07), foot_paint=cream, toe_r=(.044, .052, .044))
        else:
            arm(m, s, fur, r=(.088, .078, .072), palm=(.078, .058, .078), pad=PADC, hand_paint=cream, toe=(.044, .032, .028), kS=.05)
            leg(m, s, *legs[s], fur, r=(.10, .09), foot=(.105, .15, .065), foot_paint=cream, toe_r=(.040, .048, .040), fy=-.06)
    m.box = ((-1.25, -.9, -.03), (1.25, .9, 2.60))
    return m.build(m.box, cache=cache)
