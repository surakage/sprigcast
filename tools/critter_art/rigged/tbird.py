"""tbird.py: Tamarind's birds on the bones and pose keys of Clementine's owl.py (owlfilm.py plays them): Letterwing the
post pigeon, Wayfinch the compass finch, and later Pyrelark. Round feathered body on short legs, a round head with
big side-set eyes, a real beak with a lower half that opens, wings of upper wing, forearm and a feather hand."""
import math
import numpy as np
from model import *
from sculpt import box as sbox
from frog import frame_of
import owl as _o

pose = _o.pose
A3 = lambda *v: np.array(v, np.float64)
FUR = {"length": .018, "count": 15000, "kids": 14}


def x_post(m, X):
    """Post cap with a gold badge, a satchel on a strap with a letter peeking out."""
    k, HC, HR, BC, BR, I = X.k, X.HC, X.HR, X.BC, X.BR, X.I
    blue, navy, gold = "#3f62c9", "#2a4599", "#ffc93a"
    top = HC + A3(0, .02, HR[2] * .72)
    m.add("head", lambda P: smax(ellipsoid(P, top + A3(0, 0, .02) * k, A3(.27, .26, .17) * k, I), -(P[:, 2] - top[2] + .02 * k), .015), flat(blue, .08), k=.012, soft=.003)
    m.add("head", lambda P: ellipsoid(P, top + A3(0, -.23, -.005) * k, A3(.17, .12, .022) * k, Frame((0, 0, 0), rot(pitch=.0))), flat(navy, .35), k=.012, soft=.003)
    m.add("head", lambda P: torus(P, (0, 0, 0), .245 * k, .026 * k, Frame(top + A3(0, 0, .0) * k)), flat(navy, .1), k=.01, soft=.003)
    m.add("head", lambda P: ellipsoid(P, top + A3(0, -.245, .075) * k, A3(.045, .022, .040) * k, I), flat(gold, .6), k=.006, soft=.002)
    # the strap runs from the right shoulder to the left hip; the bag hangs at the left hip
    bag = BC + A3(BR[0] * .60, -BR[1] * .86, -.13 * k)
    fr = Frame(BC + A3(0, 0, .05 * k), between((0, 0, 1), (.62, 0, .78)))
    m.add("chest", lambda P: torus(P, (0, 0, 0), BR[0] * 1.02, .034 * k, fr, (1, BR[1] / BR[0], 1)), flat("#7a4a26", .15), k=.008, soft=.003)
    bf = Frame(bag, rot(yaw=-.98, roll=.10))

    def bag_paint(P):
        q = bf.local(P)
        pt = Paint(len(P), "#a9672f", .15)
        pt.lay(edge(q[:, 2] - .035 * k + .06 * k * (np.abs(q[:, 1]) / (.15 * k)) ** 2 * -1, .006) * (q[:, 0] > 0), "#8a5226")  # the flap
        pt.lay(edge(np.hypot(q[:, 1], q[:, 2] - .0) - .022 * k, .004) * (q[:, 0] > .05 * k), gold, .6)
        return pt.c
    m.add("chest", lambda P: sbox(P, (0, 0, 0), A3(.065, .15, .115) * k, bf, r=.035 * k), bag_paint, k=.012, soft=.003)
    ef = Frame(bag + A3(-.01, .0, .12) * k, rot(yaw=-.98 - math.pi / 2))

    def env_paint(P):
        q = ef.local(P)
        pt = Paint(len(P), "#fffaf0", .1)
        pt.lay(edge(np.abs(q[:, 2] - .035 * k + np.abs(q[:, 0]) * .55) - .007 * k, .004), "#c9b9a0")
        pt.lay(edge(np.hypot(q[:, 0], q[:, 2] - .03 * k) - .020 * k, .004), "#e0353f", .4)
        return pt.c
    m.add("chest", lambda P: sbox(P, (0, 0, 0), A3(.10, .016, .075) * k, ef, r=.010 * k), env_paint, k=.004, soft=.002)


def x_compass(m, X):
    """A little brass compass worn on its chest."""
    k, BC, BR, I = X.k, X.BC, X.BR, X.I
    c = BC + A3(0, -BR[1] * .93, .03 * k)
    fr = Frame(c, rot(pitch=.28))
    R = .125 * k

    def paint(P):
        q = fr.local(P)
        x, z = q[:, 0], q[:, 2]
        r = np.hypot(x, z)
        pt = Paint(len(P), "#e7b84a", .6)
        pt.lay(edge(r - R * .80, .004), "#fffaf0", .45)
        for a in range(8):  # tick marks
            an = a * math.pi / 4
            u, v = x * math.cos(an) + z * math.sin(an), -x * math.sin(an) + z * math.cos(an)
            pt.lay(edge(np.maximum(np.abs(v) - .006 * k, np.abs(u - R * .66) - .018 * k), .003), "#5a6ad0")
        d = np.abs(x) / (.030 * k) + np.abs(z) / (R * .62) - 1
        pt.lay(edge(d * .02 * k, .004) * (z > 0), "#e0353f", .5)
        pt.lay(edge(d * .02 * k, .004) * (z <= 0), "#4f66c9", .5)
        pt.lay(edge(r - .016 * k, .003), "#e7b84a", .7)
        return pt.c
    m.add("chest", lambda P: ellipsoid(P, (0, 0, 0), (R, .040 * k, R), fr), paint, k=.003, soft=.002)
    m.add("chest", lambda P: torus(P, (0, 0, 0), R * .30, .012 * k, Frame((0, .0, R * 1.08), rot(pitch=math.pi / 2), fr)), flat("#e7b84a", .6), k=.004, soft=.002)
    top = X.HC + A3(0, .02, X.HR[2] * .92)
    for j_, (dx, dy, h) in enumerate(((0, -.05, .15), (.0, .03, .19), (0, .11, .14))):
        m.add("tuft1", lambda P, a0=top + A3(dx, dy, -.04) * k, a1=top + A3(dx, dy + .09, h) * k: cone(P, a0, a1, .050 * k, .018 * k, (.6, 1, 1)), flat(X.L["crest"]), k=.03)


def x_sun(m, X):
    """Pyrelark: a crest of flame, long tail plumes that end in warm petals, a sun on its breast."""
    k, HC, HR, BC, BR, I = X.k, X.HC, X.HR, X.BC, X.BR, X.I
    top = HC + A3(0, .0, HR[2] * .90)
    flame = lambda lo, hi: (lambda P: Paint(len(P), lo, .10).lay(np.clip((P[:, 2] - top[2]) / (.30 * k), 0, 1), hi).c)
    for dx, dy, h, r in ((0, -.06, .26, .06), (0, .04, .36, .065), (0, .14, .24, .055)):
        m.add("tuft1", lambda P, a0=top + A3(dx, dy, -.05) * k, a1=top + A3(dx, dy + .12, h) * k, r=r: cone(P, a0, a1, r * k, .012 * k, (.55, 1, 1)), flame("#ff8a3a", "#ffe07a"), k=.03)
    tb = np.array([0, .27, .28]) * k
    for j, (dx, up, ln) in enumerate(((-.20, .10, .62), (0, .22, .78), (.20, .10, .62))):
        p1 = tb + A3(dx * .5, ln * .5, up + .10) * k
        p2 = tb + A3(dx, ln, up) * k

        def paint(P, p2=p2):
            pt = Paint(len(P), "#ff7a3a", .10)
            pt.lay(np.clip(1 - np.linalg.norm(P - p2, axis=1) / (.20 * k), 0, 1) * 1.3, "#ff9fb4")
            return pt.c
        m.add("tail", lambda P, p1=p1, p2=p2: tube(P, (tb, p1, p2), [.085 * k, .075 * k, .06 * k], .03, (1, 1, .40)), paint, k=.03)
        m.add("tail", lambda P, p2=p2: ellipsoid(P, p2 + A3(0, .05, 0) * k, A3(.12, .15, .035) * k, I), paint, k=.02)
    c = BC + A3(0, -BR[1] * .95, .06 * k)

    def sun(P):
        q = P - c
        r = np.hypot(q[:, 0], q[:, 2])
        a = np.arctan2(q[:, 2], q[:, 0])
        pt = Paint(len(P), X.L["pale"], 0.0)
        pt.lay(edge(r - (.085 + .035 * np.clip(np.cos(a * 8), 0, 1)) * k, .006), "#ffb52e", 0.0)
        pt.lay(edge(r - .060 * k, .005), "#ffe07a", 0.0)
        return pt.c
    m.add("chest", lambda P: ellipsoid(P, c + A3(0, .03, 0) * k, A3(.15, .05, .15) * k, I), sun, k=.03)


LOOKS = {
    "letterwing": dict(body="#aab4cc", dark="#7f8aa6", pale="#eef1f8", disc="#aab4cc", rim="#7f8aa6", iris=("#b8501c", "#f0a040"), beak="#f6b9a8", legs="#f08a7a", size=1.0, head=.80, wing=1.0, slim=1.04,
                       tuft=0, blush="#f2a0ae", beakl=1.0, eye=.118, neck=("#8f6fd0", "#5fb8a0"), bars="#5d6784", cere="#fffaf0", extra=x_post),
    "wayfinch": dict(body="#5570d6", dark="#3a4ba0", pale="#fff3d9", disc="#5570d6", rim="#3a4ba0", iris=("#1e2a66", "#6f8ae6"), beak="#e0353f", jaw="#f4f6fa", legs="#e9a63a", size=.96, head=.84, wing=1.0, slim=1.0,
                     tuft=0, blush="#f2a0ae", beakl=2.3, eye=.122, mask="#fff3d9", crest="#3a4ba0", bars="#b9c6f4", extra=x_compass),
    "pyrelark": dict(body="#ffa23a", dark="#e8553a", pale="#fff1c9", disc="#ffa23a", rim="#e8553a", iris=("#7a2a12", "#f0a040"), beak="#ffd84a", legs="#e9a63a", size=1.22, head=.80, wing=1.18, slim=.96,
                     tuft=0, blush="#ff8f9a", beakl=1.25, eye=.105, mask="#fff1c9", crest="#e8553a", bars="#ffd84a", extra=x_sun),
}


class Ctx:
    pass


def build(kind="letterwing", cache=None):
    L = LOOKS[kind]
    k, hk, wk, sl = L["size"], L["head"], L["wing"], L["slim"]
    m = Model(kind)
    m.kind, m.L = kind, L
    m.K = {"fur": FUR}
    I = Frame()
    BC, BR = np.array([0, .02, .45]) * k, np.array([.38 * sl, .37 * sl, .37]) * k
    HC = np.array([0, -.05, .90]) * k
    HR = np.array([.46, .43, .42]) * k * hk
    B, A = m.bone, m.add
    B("hips", None, np.array([0, .02, .24]) * k)
    B("chest", "hips", np.array([0, .02, .46]) * k)
    B("head", "chest", np.array([0, 0, .68]) * k)
    bk = HC + np.array([0, -.42, -.07]) * k * hk
    B("jaw", "head", bk + np.array([0, .04, -.03]) * k)
    B("tail", "hips", np.array([0, .30, .26]) * k)
    m.face.update(look=(0, 0), blink=0, eyes="open", mouth="shut")
    m.arms, m.legs = {}, {}
    body, dark, pale = (hexc(L[n]) for n in ("body", "dark", "pale"))

    def body_paint(P):
        pt = Paint(len(P), L["body"], 0.0)
        q = (P - BC) / BR
        bib = np.hypot(q[:, 0] * 1.2, (q[:, 2] + .15) * .95) - .82
        front = np.clip(-q[:, 1] * 3 + .6, 0, 1)
        pt.lay(edge(bib * .3, .03) * front, pale)
        pt.lay(np.clip(q[:, 1] * 1.6 - .1, 0, 1) * .45, dark)
        if "neck" in L:  # a pigeon's shimmering collar
            band = np.clip(1 - np.abs(q[:, 2] - .62) / .26, 0, 1)
            t = (.5 + .5 * np.sin(q[:, 0] * 4.0 + q[:, 2] * 3))[:, None]
            pt.lay(band * .9, hexc(L["neck"][0]) * t + hexc(L["neck"][1]) * (1 - t), .12)
        return pt.c

    def head_paint(P):
        pt = Paint(len(P), L["body"], 0.0)
        q = (P - HC) / HR
        front = np.clip(-q[:, 1] * 3 + .3, 0, 1)
        if "mask" in L:  # pale cheeks and throat under a dark cap
            d = np.hypot(q[:, 0] * .85, (q[:, 2] + .50) * 1.0) - .62
            pt.lay(edge(d * .3, .03) * front, L["mask"])
            pt.lay(np.clip((q[:, 2] - .42) / .18, 0, 1) * .8, L["crest"])
        for s in (-1, 1):
            pt.lay(edge((np.hypot(q[:, 0] - s * .66, (q[:, 2] + .30) * 1.3) - .14) * .3, .03) * front * .7, L["blush"])
        return pt.c

    def wing_paint(s):
        def paint(P):
            pt = Paint(len(P), L["dark"], 0.0)
            z, y = P[:, 2] / k, P[:, 1] / k
            row = (z * 9.0) % 1.0
            colp = ((y * 9.0 + np.floor(z * 9.0) * .5) % 1.0) - .5
            v = np.hypot(colp, (row - .25) * 1.2) - .30
            pt.lay(edge(-v * .05, .010) * .35, dark * .74)
            pt.lay(edge((np.abs(v) - .035) * .05, .008) * .30, body)
            if "bars" in L:  # two dark wing bars
                for zz in (.36, .25):
                    pt.lay(edge(np.abs(z - zz) - .028, .01) * .9, L["bars"])
            return pt.c
        return paint

    A("hips", lambda P: ellipsoid(P, BC + np.array([0, .01, -.10]) * k, BR * np.array([.92, .95, .78]), I), body_paint)
    A("chest", lambda P: ellipsoid(P, BC + np.array([0, 0, .06]) * k, BR * np.array([1, 1, .88]), I), body_paint, k=.20)
    A("head", lambda P: ellipsoid(P, HC, HR, I), head_paint, k=.12)
    m.tufts = {}
    for s in (-1, 1):
        t0 = HC + np.array([s * .0, .02, .36]) * k * hk
        B(f"tuft{s}", "head", t0)
        m.tufts[s] = (t0, t0 + A3(s * .05, .03, .1) * k)
    # beak
    bl = L["beakl"]
    jawc = L.get("jaw", L["beak"])
    tipu = bk + np.array([0, -.075 * bl, -.012]) * k
    A("head", lambda P: cone(P, bk + np.array([0, .04, .022]) * k, tipu, .052 * k, .012 * k, (1, 1, .75)), flat(L["beak"], .35), k=.012, soft=.003)
    A("jaw", lambda P: cone(P, bk + np.array([0, .04, -.022]) * k, tipu + A3(0, .012 * bl, -.012) * k, .040 * k, .010 * k, (1, 1, .6)), flat(jawc, .35), k=.008, soft=.003)
    if "cere" in L:
        for s in (-1, 1):
            A("head", lambda P, s=s: ellipsoid(P, bk + A3(s * .022, .012, .048) * k, A3(.028, .030, .020) * k, I), flat(L["cere"], .2), k=.008, soft=.003)
    m.beak = bk
    for s in (-1, 1):
        ec = HC + np.array([s * .275, -.345, .03]) * k * hk
        _o._eye(m, ec, L["eye"] * k, np.array([s * .62, -1.0, .04]), s, L)
    for s in (-1, 1):
        S = np.array([s * .34 * sl, .04, .62]) * k
        E = S + np.array([s * .10, .05, -.23 * wk]) * k
        Wr = E + np.array([-s * .02, -.03, -.20 * wk]) * k
        B(f"armU{s}", "chest", S)
        B(f"armF{s}", f"armU{s}", E)
        B(f"hand{s}", f"armF{s}", Wr)
        wp = wing_paint(s)
        A(f"armU{s}", lambda P, S=S, E=E: cone(P, S + np.array([0, 0, .02]) * k, E, .105 * k, .115 * k, (.42, 1.25, 1)), wp, k=.05)
        A(f"armF{s}", lambda P, E=E, Wr=Wr: cone(P, E, Wr, .112 * k, .090 * k, (.40, 1.30, 1)), wp, k=.03)
        tips = []
        for i in range(3):
            b0 = Wr + np.array([0, (i - 1) * .045, .03]) * k
            tip = Wr + np.array([-s * .01, (i - 1) * .070 + .01, -(.17 - .03 * abs(i - 1) - .02 * (i == 0)) * wk]) * k
            tips.append(tip)
            A(f"hand{s}", lambda P, b0=b0, tip=tip: cone(P, b0, tip, .062 * k, .040 * k, (.40, 1, 1)), wp, k=.016)
        m.arms[s] = dict(S=S, E=E, Wr=Wr, L1=float(np.linalg.norm(E - S)), L2=float(np.linalg.norm(Wr - E)), T0=np.array([0, 0, -1.0]), N0=np.array([-s * 1.0, 0, 0]), tips=tips)
    lc = L["legs"]
    for s in (-1, 1):
        H = np.array([s * .17 * sl, .0, .24]) * k
        Kn = np.array([s * .18 * sl, -.05, .135]) * k
        An = np.array([s * .18 * sl, .0, .045]) * k
        B(f"legU{s}", "hips", H)
        B(f"shin{s}", f"legU{s}", Kn)
        B(f"foot{s}", f"shin{s}", An)
        A(f"legU{s}", lambda P, H=H, Kn=Kn: cone(P, H, Kn, .105 * k, .070 * k), flat(L["body"]), k=.08)
        A(f"shin{s}", lambda P, Kn=Kn, An=An: cone(P, Kn, An, .040 * k, .034 * k), flat(lc, .30), k=.012)
        A(f"foot{s}", lambda P, An=An: ellipsoid(P, An + np.array([0, -.01, -.012]) * k, np.array([.045, .05, .030]) * k), flat(lc, .30), k=.01)
        for ang, ln in ((-.5, .125), (0, .145), (.5, .125), (math.pi, .075)):
            dv = np.array([math.sin(ang + s * .08), -math.cos(ang), 0])
            tip = An + dv * ln * k + np.array([0, 0, -.022 * k])
            A(f"foot{s}", lambda P, An=An, tip=tip: cone(P, An + np.array([0, 0, -.015]) * k, tip, .026 * k, .019 * k, (1, 1, .8)), flat(lc, .30), k=.012)
        m.legs[s] = dict(H=H, K=Kn, An=An, L1=float(np.linalg.norm(Kn - H)), L2=float(np.linalg.norm(An - Kn)), T0=np.array([0, -1.0, 0]), N0=np.array([0, 0, 1.0]))
    tb = np.array([0, .27, .26]) * k
    for i in range(3):
        tip = tb + np.array([(i - 1) * .10, .22, -.10]) * k
        A("tail", lambda P, tip=tip: cone(P, tb, tip, .08 * k, .055 * k, (1, .5, 1)), flat(L["dark"]), k=.03)
    X = Ctx()
    X.__dict__.update(k=k, HC=HC, HR=HR, BC=BC, BR=BR, I=I, L=L)
    if L.get("extra"):
        L["extra"](m, X)
    m.sc.short = [(HC + np.array([s * .275, -.345, .03]) * k * hk, .20 * k * hk) for s in (-1, 1)] + [(bk, .10 * k)]
    m.tall = float(HC[2] + HR[2])
    m.box = ((-.85 * k, -.80 * k, -.05), (.85 * k, (1.25 if kind == "pyrelark" else .70) * k, (1.85 if kind == "pyrelark" else 1.62) * k))
    m.build(m.box, cache=cache)
    names = list(m.bones)
    face = (np.linalg.norm((m.V - HC) / HR, axis=1) < 1.15) & (m.W.argmax(1) == names.index("head"))
    wing = [i for i, n in enumerate(names) if n.startswith(("armU", "armF", "hand"))]
    W = m.W.copy()
    W[np.ix_(np.nonzero(face)[0], wing)] = 0
    m.W = (W / np.maximum(W.sum(1, keepdims=True), 1e-9)).astype(m.W.dtype)
    return m
