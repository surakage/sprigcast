"""Burrbit, Burrguard and Boulderhog: one hedgehog growing up, on the four-legged rig of quad.py (same bones and
pose keys). A round little hoglet with a cream face, a brown coat and a back full of quills, wearing an acorn cap;
then its quills harden into stone spikes and the cap becomes a helmet; then the spikes grow into a hill of mossy
boulders with the old cap still on top. Short soft fur on the face, belly and legs; quills, stone and the cap are bare.

pose(m, p): quad.py's (root, chest, neck, head, jaw, ears, tail, feet, free, paw_at, ground, look, blink, eyes, mouth)."""
import math
import numpy as np
from model import *
from seal import _eye, joint, R3, hsh, SHAPES
from sculpt import box
import quad
from quad import LEGS, OPEN  # noqa: F401 (the same rig: the same poses turn it)

PINK, CREAM, COAT, SHADE, NOSE = "#f2a0ae", "#ffe9c6", "#a8693e", "#7c4a2a", "#3a2220"
CAP, CAP2, CAP3 = "#8f5a30", "#5f3920", "#b27a44"
QUILL, QTIP = "#6b4126", "#f3ddb2"
STONE, STONE2, MOSS, MOSS2 = "#a9a5a6", "#77737a", "#79b24c", "#5c9a3c"
KINDS = {
    # up: legs longer; long: body length; fat: body girth; head, muzzle sizes; back: what grows on it; drawn size
    "burrbit": dict(up=0.0, long=.26, fat=1.10, head=1.20, muz=.80, thin=1.0, neck=.0, back="quills", cap=1.0, tail=.10, scale=1.05, fur={"length": .020, "count": 15000, "kids": 12}),
    # the guard: long in the body and the snout, armoured like an armadillo in bands of stone, a ridge of spikes down its spine, a horn on its helmet, a spiked club on its tail
    "burrguard": dict(up=.06, long=.52, fat=1.10, head=.92, muz=1.35, thin=1.0, neck=.03, back="plates", cap=.80, tail=.34, scale=1.15, coat=("#96684c", "#6c4732"), fur={"length": .018, "count": 15000, "kids": 12}),
    # the mountain: huge and heavy, tusked, on stone-shod pillars of legs, a hill of boulders on its back where the acorn has sprouted into an oak sapling
    "boulderhog": dict(up=.12, long=.66, fat=1.48, head=1.06, muz=1.10, thin=1.0, neck=.04, back="boulders", cap=.55, tail=.20, scale=1.0, coat=("#80664f", "#5c4636"), fur={"length": .024, "count": 17000, "kids": 12}),
}
GAIT = "hog"


def _dots(n, seed=0.0):
    """n directions spread evenly over a ball."""
    i = np.arange(n) + .5
    z = 1 - 2 * i / n
    th = i * math.pi * (3 - math.sqrt(5)) + seed
    r = np.sqrt(1 - z * z)
    return np.stack([r * np.cos(th), r * np.sin(th), z], 1)


def spikes(P, A, B, r0, r1):
    """Distance to the nearest of many straight tapering spikes (A: roots, B: tips)."""
    out = np.full(len(P), 1e9, F)
    for a, b, ra in zip(A, B, r0):
        v = b - a
        q = P - a.astype(F)
        t = np.clip((q @ v.astype(F)) / float(v @ v), 0, 1)
        d = np.linalg.norm(q - t[:, None] * v.astype(F), axis=1) - (ra * (1 - t) + r1 * t)
        np.minimum(out, d, out=out)
    return out


def build(kind="burrbit", cache=None):
    K = KINDS[kind]
    COAT, SHADE = K.get("coat", (globals()["COAT"], globals()["SHADE"]))
    m = Model(kind)
    m.kind, m.K = kind, K
    I = Frame()
    up, L, hs, th, fat = K["up"], K["long"], K["head"], K["thin"], K["fat"]
    CC, CR = np.array([0, 0, .50 + up]), np.array([.30, .31, .28]) * fat
    RC, RR = np.array([0, L, .50 + up]), np.array([.31, .31, .29]) * fat
    HR = np.array([.40, .37, .36]) * hs
    N0 = CC + np.array([0, -.16, .10])
    HC = N0 + np.array([0, -.22 - .10 * K["neck"], .26 * hs + K["neck"]])
    m.HC, m.CC, m.RC = HC, CC, RC
    B, A = m.bone, m.add
    B("hips", None, RC)
    B("chest", "hips", (CC + RC) / 2)
    B("neck", "chest", N0)
    B("head", "neck", HC + np.array([0, .10, -.20]) * hs)
    jp = HC + np.array([0, -.16, -.17]) * hs  # the jaw's hinge
    B("jaw", "head", jp)
    tail0 = RC + np.array([0, RR[1] * .86, -.04])
    tl = K["tail"]
    tail1, tail2 = tail0 + np.array([0, .9, .25]) * tl, tail0 + np.array([0, 1.7, .55]) * tl
    B("tail1", "hips", tail0)
    B("tail2", "tail1", tail1)
    hb = Ball(I, HC, HR)
    f = m.face
    f.update(look=(0, 0), blink=0, eyes="open", mouth="shut")

    SMILE = curve2([(0, -.150 * hs), (.045 * hs, -.158 * hs), (.085 * hs, -.140 * hs), (.110 * hs, -.105 * hs)])

    def body_d(P):
        return smin(ellipsoid(P, CC, CR, I), ellipsoid(P, RC, RR, I), .22)

    def body_paint(P):
        pt = Paint(len(P), COAT, 0.0)
        low = np.clip((CC[2] - .06 - P[:, 2]) / .12, 0, 1) * np.clip(1 - np.abs(P[:, 0]) / (.27 * fat), 0, 1)
        pt.lay(low * .9, CREAM)
        chest = np.clip((CC[1] - .10 - P[:, 1]) / .12, 0, 1) * np.clip((CC[2] + .10 - P[:, 2]) / .14, 0, 1)
        pt.lay(chest * .9, CREAM)
        if K["back"] == "plates":
            pt.lay(np.clip((P[:, 2] - CC[2] + .02) / .08, 0, 1), STONE2, .06)
        elif K["back"] != "quills":  # the skin under stone is the stone's own grey
            pt.lay(np.clip((P[:, 2] - CC[2] - .06) / .10, 0, 1), STONE2, .06)
        else:
            pt.lay(np.clip((P[:, 2] - CC[2] - .06) / .10, 0, 1), SHADE, .06)
        return pt.c

    def head_paint(P):
        a, b = hb.ab(P)
        pt = Paint(len(P), COAT, 0.0)
        # the cream face: a heart of pale fur round the eyes and muzzle, coming to a small point on the brow
        face = smin(smin(ell2(np.abs(a), b, .17 * hs, -.02 * hs, .26 * hs, .27 * hs, -.25), ell2(a, b, 0, -.22 * hs, .34 * hs, .20 * hs), .08), ell2(np.abs(a), b, .36 * hs, -.17 * hs, .16 * hs, .12 * hs), .06)
        pt.lay(edge(face, .03), CREAM)
        for s in (-1, 1):
            pt.lay(edge(ell2(a, b, s * .33 * hs, -.15 * hs, .080 * hs, .050 * hs), .03) * .85, PINK)
        pt.lay(edge(line2(np.abs(a), b, SMILE) - .008 * hs), "#6a3a2a")  # the corners of a small smile
        return pt.c

    def body_w(P):
        t = np.clip((P[:, 1] - CC[1]) / max(L, 1e-3), 0, 1)
        t = t * t * (3 - 2 * t)
        return {"chest": 1 - t, "hips": t}
    A(body_w, body_d, body_paint)
    nr = .19 * (hs * .5 + .5)
    A("neck", lambda P: cone(P, N0 + np.array([0, .04, -.06]), HC + np.array([0, .10, -.14]) * hs, nr * 1.25, nr), body_paint, k=.14)
    A("head", lambda P: ellipsoid(P, HC, HR, I), head_paint, k=.10)
    for s in (-1, 1):  # full cheeks
        A("head", lambda P, s=s: ellipsoid(P, HC + np.array([s * .21, -.12, -.13]) * hs, np.array([.21, .21, .18]) * hs, I), head_paint, k=.18)
    mz = K["muz"]
    MC = HC + np.array([0, -.30 - .07 * mz, -.070]) * hs
    MR = np.array([.125, .12 + .055 * mz, .085]) * hs
    inside, tongue = "#7b2f3c", "#f08a96"

    def muzzle_paint(P):
        c = head_paint(P)
        pt = Paint(len(P), c[:, :3], 0.0)
        pt.c[:, 3] = c[:, 3]
        if f.get("jaw", 0) > .08:
            pt.lay(edge(P[:, 2] - (MC[2] - MR[2] * .62), .012) * np.clip((P[:, 1] - (MC[1] - MR[1] * .62)) / .03, 0, 1) * np.clip((MR[0] * .62 - np.abs(P[:, 0])) / .02, 0, 1), inside, 0.0)
        return pt.c
    A("head", lambda P: cone(P, MC + np.array([0, MR[1] * .7, 0]), MC + np.array([0, -MR[1] * .80, .030 * hs]), MR[0], MR[0] * .52, (1, 1, .80)), muzzle_paint, k=.09)  # a pointed, upturned snout
    nose = MC + np.array([0, -MR[1] * 1.12, .048 * hs])
    A("head", lambda P: ellipsoid(P, nose, np.array([.052, .042, .042]) * hs, I), flat(NOSE, .7), k=.012, soft=.002, over=True)
    J = Frame(jp, rot(pitch=OPEN))
    jl = (MC[1] - jp[1]) * .96
    jc, jr = np.array([0, jl * .52, -.030 * hs]), np.array([.060 * hs, abs(jl) * .46, .032 * hs])

    def jaw_paint(P):
        q = J.local(P) - jc
        pt = Paint(len(P), CREAM, 0.0)
        if f.get("jaw", 0) > .08:
            pt.lay(edge(-(q[:, 2] - jr[2] * .15), .012) * np.clip((q[:, 1] + jr[1] * .66) / .03, 0, 1) * np.clip((jr[0] * .70 - np.abs(q[:, 0])) / .02, 0, 1), inside, 0.0)
            pt.lay(edge(ell2(q[:, 0], q[:, 1], 0, -jr[1] * .10, jr[0] * .50, jr[1] * .50) + np.clip(-q[:, 2] * 40, 0, 1), .01), tongue, .2)
        return pt.c
    A("jaw", lambda P: ellipsoid(P, jc, jr, J), jaw_paint, k=.035)
    m.jaw_tip = J.to_world(jc + np.array([0, -jr[1] * .7, jr[2]]))
    m.mouth_at = (MC + np.array([0, -MR[1] * .55, -MR[2]]))
    m.sc.short.append((MC, .2))
    for s in (-1, 1):
        _eye(m, hb, s, .215 * hs, .020 * hs, .112 * hs, .134 * hs, CREAM)
    # small round ears, low on the sides of the head
    m.ears = {}
    for s in (-1, 1):
        er = HC + np.array([s * HR[0] * .90, .06 * hs, HR[2] * .30])
        ef = Frame(er, rot(roll=s * .55))

        def ear_paint(P, ef=ef):
            q = ef.local(P)
            return Paint(len(P), COAT, 0.0).lay(edge(ell2(q[:, 0], q[:, 2], 0, .03, .060 * hs, .070 * hs), .012) * (q[:, 1] < 0), PINK, .0).c
        B(f"ear{s}", "head", er)
        A(f"ear{s}", lambda P, ef=ef: ellipsoid(P, (0, 0, .03), np.array([.105, .045, .115]) * hs, ef), ear_paint, k=.05)
        m.ears[s] = (er, ef.to_world((0, 0, .13 * hs)))
    # a stub of a tail
    A("tail1", lambda P: cone(P, tail0 - np.array([0, .06, 0]), tail1, .060, .045), flat(COAT), k=.07)
    A("tail2", lambda P: cone(P, tail1, tail2, .045, .020), flat(COAT), k=.03)
    # the back
    mid = (CC + RC) / 2
    if K["back"] == "plates":
        # bands of stone armour over the back, each lapping the next, and a ridge of big spikes down the spine
        SR = 1.13
        nb = 5
        y0, y1 = CC[1] - CR[1] * .55, RC[1] + RR[1] * .95

        def shell(P):
            u = np.clip((P[:, 1] - y0) / (y1 - y0), 0, 1) * nb
            step = (u % 1) * .045  # each band rises towards its back edge, then drops to the next
            d = smin(ellipsoid(P, CC, CR * SR, I), ellipsoid(P, RC, RR * SR, I), .22) - step
            return np.maximum(np.maximum(d, (CC[2] - .04) - P[:, 2]), y0 - .02 - P[:, 1])

        def shell_paint(P):
            u = np.clip((P[:, 1] - y0) / (y1 - y0), 0, 1) * nb
            pt = Paint(len(P), STONE, .09)
            pt.lay(np.clip(1 - (u % 1) / .30, 0, 1) * .8, STONE2, .09)
            pt.lay(.35 * np.clip(hsh(P, 21.0) * 1.5, 0, 1), "#c9c5c2", .09)
            pt.lay(np.clip((CC[2] + .05 - P[:, 2]) / .06, 0, 1) * .7, STONE2, .09)  # the rim
            return pt.c
        A(body_w, shell, shell_paint, k=.012, soft=.006)
        A_, B_, r0 = [], [], []
        for j in range(6):
            t = j / 5
            c = CC * (1 - t) + RC * t
            r = (CR * (1 - t) + RR * t) * SR
            yy = y0 + (y1 - y0) * (.10 + .80 * t)
            zz = c[2] + r[2] * math.sqrt(max(0.0, 1 - ((yy - c[1]) / (r[1] * 1.6)) ** 2)) - .03
            ln = (.20, .28, .32, .30, .25, .18)[j]
            A_.append(np.array([0, yy, zz]))
            B_.append(np.array([0, yy + .10, zz + ln]))
            r0.append(.10)
        A_, B_, r0 = np.array(A_), np.array(B_), np.array(r0)
        A(body_w, lambda P: spikes(P, A_, B_, r0, .014), lambda P: Paint(len(P), STONE2, .07).lay(np.clip((P[:, 2] - CC[2] - CR[2] * SR - .04) / .14, 0, 1), "#c9c5c2", .07).c, k=.03, soft=.006)
        # the tail's club: a ball of stone with stubby spikes
        club = tail2 + np.array([0, .05, .02])
        A("tail2", lambda P: ellipsoid(P, club, (.115, .115, .105), I), flat(STONE, .07), k=.03)
        cd = _dots(9, .7)
        A("tail2", lambda P: spikes(P, club + cd * .08, club + cd * .20, np.full(9, .045), .010), flat(STONE2, .07), k=.02)
        m.sc.short.append((mid + np.array([0, .05, .25]), .60))
        cap_at, cap_tag = HC + np.array([0, .05 * hs, HR[2] * .62]), "head"
        cap_tilt = rot(pitch=.10)
    elif K["back"] in ("quills", "spikes"):
        stone = K["back"] == "spikes"
        n = 210 if not stone else 84
        A_, B_, r0 = [], [], []
        rnd = np.random.RandomState(4)
        for d in _dots(n, .3):
            t = float(np.clip(.5 + d[1] * .62, 0, 1))
            c = CC * (1 - t) + RC * t
            r = CR * (1 - t) + RR * t
            p = c + d * r * .93
            if d[2] < (-.22 if not stone else -.10) or (d[1] < -.45 and d[2] < .55) or d[1] < -.80:
                continue  # none on the belly, the chest or where the head sits
            aim = d + np.array([0, .30, .25]) if not stone else d + np.array([0, .22, .25])
            aim /= np.linalg.norm(aim)
            ln = (.30 + .06 * rnd.rand()) * (.80 + .20 * d[2]) if not stone else (.27 + .07 * rnd.rand()) * (.75 + .25 * d[2])
            A_.append(p)
            B_.append(p + aim * ln * fat)
            r0.append((.056 if not stone else .112) * (1 + .15 * rnd.rand()))
        A_, B_, r0 = np.array(A_), np.array(B_), np.array(r0)
        r1 = .006 if not stone else .014

        def back_paint(P):
            e = body_d(P)
            if stone:
                pt = Paint(len(P), STONE2, .07)
                pt.lay(np.clip(e / .18, 0, 1), STONE, .07)
                pt.lay(.35 * np.clip(hsh(P, 21.0) * 1.5, 0, 1), "#c9c5c2", .07)
            else:
                pt = Paint(len(P), QUILL, .10)
                pt.lay(np.clip((e - .16) / .08, 0, 1), QTIP, .10)
            return pt.c
        A(body_w, lambda P: spikes(P, A_, B_, r0, r1), back_paint, k=.035 if not stone else .05, soft=.01)
        m.sc.short.append((mid + np.array([0, .05, .25]), .50))
        cap_at, cap_tag = HC + np.array([0, .05 * hs, HR[2] * .62]), "head"
        cap_tilt = rot(pitch=.10)
    else:
        # a hill of boulders: big rounded blocks leaning on each other, moss on their tops
        rocks = [((0, .04, .34), (.32, .30, .27), (.10, .2, .05)), ((-.29, .08, .08), (.22, .27, .24), (.3, -.1, .2)), ((.29, .10, .08), (.22, .27, .24), (-.3, .1, -.2)),
                 ((0, .40, .26), (.30, .25, .25), (.2, .1, -.1)), ((-.26, .46, .02), (.21, .24, .22), (-.2, .3, .1)), ((.26, .48, .02), (.21, .24, .22), (.1, -.3, .2)),
                 ((0, -.20, .22), (.25, .20, .20), (.0, .15, .0)), ((0, .62, .06), (.24, .16, .22), (.15, .0, .1)), ((0, .22, .64), (.23, .23, .19), (.3, .1, .15))]
        base = CC + np.array([0, 0, CR[2] * .50])
        top = None
        for j, (c, r, tw) in enumerate(rocks):
            c = base + np.array(c) * [fat, L / .52, 1]
            fr = Frame(c, rot(*tw))
            r = np.array(r) * fat

            def rock_paint(P, fr=fr, r=r, j=j):
                q = fr.local(P)
                pt = Paint(len(P), STONE2, .07)
                pt.lay(np.clip((P[:, 2] - fr.at[2] + r[2] * .6) / (r[2] * 1.2), 0, 1), STONE, .07)
                pt.lay(.4 * np.clip(hsh(P, 17.0) * 1.6, 0, 1), "#c9c5c2", .07)
                n = hsh(P, 29.0)
                pt.lay(edge(-(P[:, 2] - fr.at[2] - r[2] * (.52 + .10 * math.sin(j * 2.1))) + .05 * n, .02), MOSS, .0)  # moss lies on the tops
                pt.lay(.5 * np.clip(n * 2, 0, 1) * edge(-(P[:, 2] - fr.at[2] - r[2] * .60), .02), MOSS2, .0)
                return pt.c
            A(body_w, lambda P, fr=fr, r=r: box(P, np.zeros(3, F), r, fr, r=float(min(r)) * .62), rock_paint, k=.03, soft=.008)
            if j == len(rocks) - 1:
                top = c + np.array([0, 0, r[2] * .92])
        m.sc.short.append((base + np.array([0, .2, .3]), .75))
        cap_at, cap_tag = top, body_w
        cap_tilt = rot(pitch=-.12, roll=.14)
    # the acorn cap: a scaly dome with a rolled rim and a bent stalk
    ck = K["cap"] * hs
    cf = Frame(cap_at, cap_tilt)
    cr = np.array([.40, .38, .27]) * ck

    def cap_paint(P):
        q = cf.local(P)
        th_ = np.arctan2(q[:, 0], q[:, 1])
        v = q[:, 2] / cr[2]
        w1, w2 = np.sin(th_ * 7 + v * 5.5), np.sin(th_ * 7 - v * 5.5)
        pt = Paint(len(P), CAP, .12)
        pt.lay(.55 * np.clip(w1 * w2 * 1.6, 0, 1), CAP3, .12)  # the scales catch the light
        pt.lay(.85 * np.clip(1 - np.minimum(np.abs(w1), np.abs(w2)) / .16, 0, 1), CAP2, .12)  # and the lines between them
        return pt.c
    A(cap_tag, lambda P: np.maximum(ellipsoid(P, (0, 0, 0), cr, cf), -(cf.local(P)[:, 2] + .01)), cap_paint, k=.012, soft=.004)
    A(cap_tag, lambda P: torus(P, (0, 0, .0), float(cr[0]) * .985, .042 * ck, cf, (1, cr[1] / cr[0], 1)), flat(CAP2, .12), k=.02, soft=.004)
    st = [cf.to_world(p) for p in ((0, 0, cr[2] * .92), (.01 * ck, .01, cr[2] + .09 * ck), (.07 * ck, .03 * ck, cr[2] + .17 * ck))]
    A(cap_tag, lambda P: tube(P, st, [.050 * ck, .040 * ck, .046 * ck], .02), flat(CAP2, .12), k=.03, soft=.004)
    if K["back"] == "boulders":  # the acorn has sprouted: a young oak, two leaves and a bud
        s0 = cf.to_world((0, 0, cr[2] * .9))
        stem = [s0, s0 + np.array([.02, .0, .22]), s0 + np.array([-.02, .02, .42])]
        A(cap_tag, lambda P: tube(P, stem, [.034, .028, .022], .02), flat("#6f8f3a", .15), k=.02, soft=.004)
        for sd, zz, yw in ((1, .30, .5), (-1, .40, -.6)):
            lf = Frame(s0 + np.array([sd * .13, 0, zz + .04]), rot(roll=sd * .55, yaw=yw))
            A(cap_tag, lambda P, lf=lf: ellipsoid(P, (0, 0, 0), (.15, .075, .022), lf), flat(MOSS, .12), k=.012, soft=.004)
        A(cap_tag, lambda P: ellipsoid(P, stem[2] + np.array([0, 0, .03]), (.04, .04, .055), I), flat(MOSS2, .12), k=.012, soft=.004)
    if K["back"] in ("spikes", "plates"):  # the cap is a helmet now: a brow guard and a stone stud on each side
        A("head", lambda P: torus(P, (0, 0, .045 * ck), float(cr[0]) * .99, .030 * ck, cf, (1, cr[1] / cr[0], 1)), flat(STONE, .07), k=.012, soft=.004)
        for s in (-1, 1):
            A("head", lambda P, s=s: ellipsoid(P, cf.to_world((s * cr[0] * .98, -.04, .02)), np.array([.055, .07, .07]) * ck, I), flat(STONE, .07), k=.012, soft=.004)
    if K["back"] == "plates":  # a stone horn on the helmet's brow
        h0 = cf.to_world((0, -cr[1] * .78, cr[2] * .42))
        A("head", lambda P: cone(P, h0, h0 + np.array([0, -.16, .20]) * ck, .060 * ck, .012), flat("#c9c5c2", .09), k=.02, soft=.004)
    if K["back"] == "boulders":  # two short tusks
        for s in (-1, 1):
            t0 = MC + np.array([s * MR[0] * .80, -MR[1] * .10, -MR[2] * .35])
            A("head", lambda P, t0=t0, s=s: cone(P, t0, t0 + np.array([s * .035, -.085, .13]) * hs, .036 * hs, .010), flat("#fff6e2", .25), k=.012, soft=.004)
    m.sc.short.append((cap_at, float(cr[0]) * 1.2))
    # legs: short, sturdy, pale little feet
    m.legs = {}
    lw = (1.06 + .5 * up) * (1.22 if K["back"] == "boulders" else 1.0)
    FOOT = flat(STONE, .07) if K["back"] == "boulders" else flat(CREAM, 0.0)

    def leg_paint(P):
        if K["back"] == "boulders":  # shod in stone to the knee
            return Paint(len(P), COAT, 0.0).lay(edge(P[:, 2] - .30, .012), STONE2, .07).c
        return Paint(len(P), COAT, 0.0).lay(np.clip((.20 - P[:, 2]) / .10, 0, 1), CREAM).c
    for g, s in LEGS:
        if g == "f":
            S = CC + np.array([s * .175 * fat, -.10, -.10])
            E = np.array([S[0] + s * .012, S[1] + .045, .075 + (S[2] - .075) * .52])
            Wp = np.array([S[0] + s * .012, S[1] + .0, .075])
            ra = (.105 * lw, .088 * lw, .076 * lw)
        else:
            S = RC + np.array([s * .175 * fat, .0, -.08])
            E = np.array([S[0] + s * .02, S[1] - .075, .075 + (S[2] - .075) * .50])
            Wp = np.array([S[0] + s * .02, S[1] + .055, .075])
            ra = (.125 * lw, .092 * lw, .076 * lw)
        par = "chest" if g == "f" else "hips"
        n1, n2, n3 = f"{g}u{s}", f"{g}l{s}", f"{g}p{s}"
        B(n1, par, S)
        B(n2, n1, E)
        B(n3, n2, Wp)
        A(n1, lambda P, S=S, E=E, ra=ra: cone(P, S, E, ra[0], ra[1]), leg_paint, k=joint(S, .10, .15, .03))
        A(n2, lambda P, E=E, Wp=Wp, ra=ra: cone(P, E, Wp, ra[1], ra[2]), leg_paint, k=.05)
        pc = Wp + np.array([0, -.050, -.012])
        A(n3, lambda P, pc=pc: ellipsoid(P, pc, np.array([.090, .120, .064]) * [lw, 1, 1], I), FOOT, k=.035)
        for dx in (-.05, 0, .05):  # three small toes
            A(n3, lambda P, pc=pc, dx=dx: ellipsoid(P, pc + np.array([dx * lw, -.105, -.012]), (.034, .040, .034), I), FOOT, k=.015)
        m.legs[(g, s)] = (S, E, Wp, float(np.linalg.norm(E - S)), float(np.linalg.norm(Wp - E)))
    hi_z = HC[2] + HR[2] + .45 * ck
    if K["back"] == "boulders":
        hi_z = max(hi_z, cap_at[2] + .40 + .40)
    lo = np.array([-.90 * fat, HC[1] - HR[1] - MR[1] * 2 - .30, -.03])
    hi = np.array([.90 * fat, tail2[1] + .45, hi_z + .12])
    m.box = (lo, hi)
    m.build(m.box, h=.010, cache=cache)
    m.floor = float(m.V[:, 2].min())
    m.mid_y = float((CC[1] + RC[1]) / 2)
    return m


def pose(m, p=None):
    """quad.py's pose; the paint is told how far the mouth is open, so its inside only shows when it is."""
    p = p or {}
    jaw = p.get("jaw")
    m.face["jaw"] = (.55 if p.get("mouth", "shut") == "open" else 0.0) if jaw is None else jaw
    return quad.pose(m, p)
