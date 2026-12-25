"""Cloverbit and Fortunouse (KIND=cloverbit|fortunouse): a small grey mouse with a four-leaf clover growing from its
head, and the lucky mouse it grows into, in a coat of clover leaves with a silver horseshoe charm."""
import os
from ckit import *

KIND = os.environ.get("KIND", "cloverbit")
NAME, GAIT = KIND, "gallop"
BIG = KIND == "fortunouse"
TALL = 1.88 if BIG else 1.52
GREY, DK, WHITE, PINK, EARPINK, NOSE, LEAF, LEAF2, LEAFHI, COAT, COAT2, SILVER = "#c9c3c4", "#8d8589", "#fbf8f4", "#f7a8b8", "#f9b9c6", "#f0708c", "#5fb04a", "#3f8f3c", "#a5e07a", "#6cc25a", "#3f9a45", "#cfd5e2"
DZ = .26 if BIG else 0.0
HC, HR = (0, -.02, 1.28 + DZ), ((.54, .51, .48) if BIG else (.57, .54, .51))
if BIG:
    ARM = {s: dict(S=np.array([s * .31, -.03, .94]), d=np.array([s * .766, 0, -.643]), L1=.32, L2=.30) for s in (-1, 1)}
else:
    ARM = {s: dict(S=np.array([s * .29, -.03, .76]), d=np.array([s * .766, 0, -.643]), L1=.25, L2=.24) for s in (-1, 1)}
FUR = {"length": .024, "count": 17000, "kids": 16}
TAILP = [(0, .30, .46), (.26, .60, .26), (.66, .62, .34), (.86, .44, .70), (.72, .30, 1.04)] if os.environ.get('KIND') == 'fortunouse' else [(0, .26, .34), (.22, .52, .22), (.56, .56, .30), (.74, .40, .58), (.62, .26, .86)]


def clover(m, at, k, tag="head", lean=0.0):
    """A stem and four heart leaflets, facing the viewer."""
    at = np.asarray(at, float)
    top = at + (math.sin(lean) * .30 * k + .03 * k * (lean == 0), 0, math.cos(lean) * .30 * k)
    st = spline([tuple(at - (0, 0, .05)), tuple(at + (.04 * k * (lean == 0) + math.sin(lean) * .12 * k, 0, .14 * k)), tuple(top)], 6)
    m.add(tag, lambda P: tube(P, st, np.linspace(.030, .024, 7), .02), flat(LEAF2, .05), k=.03)
    for q in range(4):
        ang = q * math.pi / 2 + math.pi / 4
        fr = Frame(tuple(top), rot(roll=ang))

        def lf_paint(P, fr=fr):
            ql = fr.local(P)
            return Paint(len(P), LEAF, .05).lay(.8 * edge(np.abs(ql[:, 0]) - .012 * k, .012), LEAFHI, .05).c
        for sx in (-1, 1):  # two lobes make the heart
            m.add(tag, lambda P, fr=fr, sx=sx: ellipsoid(P, (sx * .052 * k, 0, .13 * k), (.075 * k, .030, .105 * k), fr), lf_paint, k=.03, soft=.004)
    m.add(tag, lambda P: ellipsoid(P, top + (0, 0, .01), (.06 * k, .034, .06 * k), I), flat(LEAF, .05), k=.03, soft=.004)
    m.sc.short.append((top, .32 * k))


def build(cache=None):
    m = Model(NAME)
    hb = Ball(I, HC, HR)
    bc, br = ((0, 0, .58), (.40, .37, .50)) if BIG else ((0, 0, .50), (.40, .37, .42))
    bb = Ball(I, bc, br)
    legs = {s: ((s * .21, 0, .44), (s * .23, -.02, .11)) if BIG else ((s * .19, 0, .30), (s * .20, -.01, .11)) for s in (-1, 1)}
    tp = spline(TAILP, 12)
    skeleton(m, ARM, hips=(0, 0, .40), chest=(0, 0, .58 + DZ * .6), head=(0, 0, .90 + DZ),
             ears={s: (s * .40, .03, 1.60 + DZ) for s in (-1, 1)}, legs=legs, tail=tp)
    f = m.face
    m.sc.short.append((hb.at(0, -.12), .34))
    fur = flat(GREY)

    def head_paint(P):
        a, b = hb.ab(P)
        x = np.abs(a)
        pt = Paint(len(P), GREY)
        pt.lay(edge(smin(ell2(x, b, 0, -.20, .27, .17), ell2(x, b, 0, -.08, .13, .17), .06), .03), WHITE)
        pt.lay(.8 * edge(ell2(x, b, .40, -.20, .09, .055), .035), PINK)
        mouth(pt, f, a, b, -.258, w=.055, col="#4a3038")
        return pt.c

    def coat_paint(P):
        a, b = bb.ab(P)
        pt = Paint(len(P), COAT, .04)
        u, v = (a / .30 + .5 * np.floor(b / .22)) % 1 - .5, (b / .22) % 1 - .5  # a scatter of small clovers
        d = np.minimum(np.hypot(np.abs(u * .30) - .035, np.abs(v * .22) - .035) - .040, 1e9)
        pt.lay(edge(d, .008), COAT2, .04)
        pt.lay(edge(np.abs(b + .30 + .03 * np.cos(a / .045)) - .022, .008), LEAFHI, .04)  # a scalloped hem
        return pt.c

    def belly_paint(P):
        a, b = bb.ab(P)
        pt = Paint(len(P), GREY).lay(.95 * edge(ell2(a, b, 0, -.05, .21, .26), .04), WHITE)
        if BIG:  # a golden horseshoe mark in its belly fur, open end down
            pt.lay(.95 * edge(np.maximum(np.abs(np.hypot(a, b + .02) - .105) - .032, -.05 - b), .012), "#e8b830")
        return pt.c

    A = m.add
    body = belly_paint
    if BIG:
        A("hips", lambda P: ellipsoid(P, (0, .02, .56), (.40, .40, .36), I), body)  # a jerboa's build: round haunches on long legs
        A("chest", lambda P: ellipsoid(P, (0, -.02, .86), (.29, .27, .30), I), body, k=.2)
        A("chest", lambda P: ellipsoid(P, (0, -.24, .98), (.20, .13, .17), I), flat(WHITE), k=.10)  # a fluffy bib
    else:
        A("hips", lambda P: ellipsoid(P, (0, -.01, .41), (.41, .37, .31), I), body)
        A("chest", lambda P: ellipsoid(P, (0, 0, .64), (.31, .28, .30), I), body, k=.18)
    A(tail_w(tp), lambda P: tube(P, tp, np.linspace(.062, .034, 13) if BIG else np.linspace(.050, .026, 13), .03), flat(PINK, .04), k=.05)
    A("head", lambda P: ellipsoid(P, HC, HR, I), head_paint, k=.05)
    for s in (-1, 1):
        A("head", lambda P, s=s: ellipsoid(P, (s * .25, -.10, 1.16 + DZ), (.31, .30, .24), I), head_paint, k=.22)
    A("head", lambda P: ellipsoid(P, (0, -.49, 1.155 + DZ), (.15, .13, .11), I), head_paint, k=.12)
    A("head", lambda P: ellipsoid(P, (0, -.625, 1.20 + DZ), (.048, .034, .036), I), flat(NOSE, .6), k=.012, soft=.002, over=True)
    for s in (-1, 1):
        _eye(m, hb, s, .262, .035, .118, .140, lid_col=DK, iris=("#1a1210", "#6a4630"))
        if BIG:  # its ears have grown into clover leaves: two heart-shaped leaflets each, four in all
            ec = np.array([s * .50, .06, 1.62 + DZ])
            for q, (lr, ex) in enumerate(((s * 1.05, .30), (s * .10, .34))):
                efr = Frame(tuple(ec), rot(yaw=-s * .20, roll=lr))

                def ear_paint(P, efr=efr, ex=ex):
                    q_ = efr.local(P)
                    pt = Paint(len(P), GREY)
                    inner = edge(np.hypot(q_[:, 0] / .19, (q_[:, 2] - ex) / .24) - .78, .05) * (q_[:, 1] < 0)
                    pt.lay(inner, LEAF, .05)
                    pt.lay(.8 * inner * edge(np.abs(q_[:, 0]) - .014, .010), LEAFHI, .05)
                    return pt.c
                for sx in (-1, 1):  # two lobes make the heart
                    A(f"ear{s}", lambda P, efr=efr, ex=ex, sx=sx: ellipsoid(P, (sx * .085, 0, ex + .05), (.155, .07, .24), efr), ear_paint, k=.06)
                A(f"ear{s}", lambda P, efr=efr, ex=ex: cone(P, efr.to_world((0, 0, -.02)), efr.to_world((0, 0, ex)), .09, .10, (1, .6, 1)), ear_paint, k=.06)
            m.sc.short.append((ec + (s * .15, -.08, .15), .40))
            A("head", lambda P, s=s: cone(P, (s * .46, -.12, 1.16 + DZ), (s * .74, -.10, 1.06 + DZ), .15, .03), flat(WHITE), k=.10)  # fluffy cheeks
            A("head", lambda P, s=s: cone(P, (s * .46, -.12, 1.26 + DZ), (s * .72, -.10, 1.30 + DZ), .12, .03), flat(WHITE), k=.10)
            continue
        ec = np.array([s * .50, .05, 1.64 + DZ])
        efr = Frame(tuple(ec), rot(yaw=-s * .25, roll=s * .35))

        def ear_paint(P, efr=efr):
            q = efr.local(P)
            return Paint(len(P), GREY).lay(edge(np.hypot(q[:, 0], q[:, 2]) - .18, .02) * (q[:, 1] < 0), EARPINK, .04).c
        A(f"ear{s}", lambda P, efr=efr: ellipsoid(P, (0, 0, 0), (.27, .075, .27), efr), ear_paint, k=.05)
        m.cut(lambda P, efr=efr: ellipsoid(P, (0, -.10, 0), (.20, .07, .20), efr), k=.04)
        m.sc.short.append((ec + (0, -.08, 0), .22))
    if BIG:
        clover(m, np.array(TAILP[-1]) + (0, 0, -.02), 1.25, tag="tail3")  # and a clover grows at the tip of its tail
    else:
        clover(m, (0, -.04, 1.76 + DZ), 1.0)
    sleeve = flat(COAT, .04)
    for s in (-1, 1):
        arm(m, s, fur, r=(.098, .084, .076) if BIG else (.090, .078, .072), palm=(.078, .058, .078), pad=None, hand_paint=flat(PINK, .04),
            toe=(.062, .030, .026))
        leg(m, s, *legs[s], fur, r=(.15, .105) if BIG else (.14, .115), foot=(.12, .27, .07) if BIG else (.105, .19, .065), foot_paint=flat(PINK, .04), toe_r=(.040, .052, .040))
    m.box = ((-1.25, -.9, -.03), (1.25, .9, 2.60))
    return m.build(m.box, cache=cache)


def TWEAK(FL, action, i, n, p, M, t):
    """Fortunouse's long tail carries a clover: in the all-fours run it streams out behind instead of curling over its back."""
    if BIG and action == "run" and "tail" in p:
        p = dict(p, tail=(p["tail"][0], float(os.environ.get("TLK", "-1.1")) * p["tail"][1]))
    return p, M, t
