"""Dozebat, Lullaflap and Dreamwing: one little bat growing up. A big round fuzzy head with tall ears (pink inside), a
tiny nose and two little fangs, a small round body on short legs with toes that grip, a stub of a tail, and two real
wings: upper arm, forearm and a hand of three long fingers with skin stretched between them, folded down its sides at
rest like a cloak. The wings are its arms: they reach a target, and the finger hand is turned on purpose (owl.pose).
Dozebat is a sleepy pup wrapped in wings too big for it; Lullaflap has grown into them; Dreamwing's wings carry the
colours of a dream: bands of teal, lilac and blue."""
import math
import numpy as np
from model import *
import owl
from owl import _eye, pose

F32 = np.float32
LOOKS = {
    "dozebat": dict(body="#8468bd", dark="#5b4494", pale="#cdbcf0", disc="#8468bd", ear="#f4a9c6", skin="#44307c", rib="#2c1e5c", iris=("#33246e", "#8c74d8"), nose="#3a2a5c",
                    size=1.0, head=1.0, wing=.96, ear_k=1.0, blush="#f2a0b4"),
    "lullaflap": dict(body="#7c60b8", dark="#533d8e", pale="#c6b4ee", disc="#7c60b8", ear="#f4a9c6", skin="#3e2a76", rib="#281a56", iris=("#2f2068", "#8870d6"), nose="#3a2a5c",
                      size=1.12, head=.84, wing=1.16, ear_k=1.95, blush="#f2a0b4", lg=.05, bz=1.35, ear_dir=(.30, .06), ruff=(.31, .28, .13), span=1.1),
    "dreamwing": dict(body="#6f55b0", dark="#473488", pale="#8fe0d2", disc="#6f55b0", ear="#c4a6f6", skin="#382470", rib="#221650", iris=("#2a1c62", "#7fd8d0"), nose="#3a2a5c",
                      size=1.26, head=.74, wing=1.42, ear_k=1.25, blush="#f0a0c0", dream=("#63dcc8", "#c09af4", "#5ea6ee"), lg=.10, bz=1.70, ear_dir=(.08, .17), ear_w=.72,
                      ruff=(.33, .30, .14), span=1.35, snout=.11, muz="#a590dc", star="#ffd966"),
}
FUR = {"length": .026, "count": 15000, "kids": 14}


def build(kind="dozebat", cache=None):
    L = LOOKS[kind]
    k, hk, wk = L["size"], L["head"], L["wing"]
    lg, bz, sn = L.get("lg", 0.0), L.get("bz", 1.0), L.get("snout", 0.0)   # longer legs, a taller body, a fox's muzzle
    mid, hup = lg + (bz - 1) * .14, lg + (bz - 1) * .27
    m = Model(kind)
    m.kind, m.L = kind, L
    I = Frame()
    BC, BR = np.array([0, .02, .36 + mid]) * k, np.array([.27, .25, .27 * bz]) * k
    HC = np.array([0, -.02, .42 + hup + .38 * hk]) * k
    HR = np.array([.44, .39, .38]) * k * hk
    B, A = m.bone, m.add
    B("hips", None, np.array([0, .02, .22 + lg]) * k)
    B("chest", "hips", np.array([0, .02, .38 + mid]) * k)
    B("head", "chest", np.array([0, 0, .56 + hup]) * k)
    B("jaw", "head", HC + np.array([0, -.36, -.13]) * k * hk)
    B("tail", "hips", np.array([0, .24, .22 + lg]) * k)
    f = m.face
    f.update(look=(0, 0), blink=0, eyes="open", mouth="shut")
    m.arms, m.legs = {}, {}
    body, dark, pale, skin, rib = (hexc(L[n]) for n in ("body", "dark", "pale", "skin", "rib"))

    def body_paint(P):
        pt = Paint(len(P), L["body"], 0.0)
        q = (P - BC) / BR
        front = np.clip(-q[:, 1] * 3 + .6, 0, 1)
        pt.lay(edge((np.hypot(q[:, 0] * 1.3, q[:, 2] + .05) - .72) * .25, .05) * front, pale)  # a soft pale tummy
        pt.lay(np.clip(q[:, 1] * 1.6 - .1, 0, 1) * .5, dark)
        return pt.c

    def head_paint(P):
        pt = Paint(len(P), L["body"], 0.0)
        q = (P - HC) / HR
        front = np.clip(-q[:, 1] * 3 + .3, 0, 1)
        pt.lay(np.clip(q[:, 1] * 1.6 + .1, 0, 1) * .45, dark)
        pt.lay(edge((np.hypot(q[:, 0] * .9, (q[:, 2] + .50) * 1.5) - .30) * .3, .04) * front * .55, pale)  # a paler muzzle
        for s in (-1, 1):
            pt.lay(edge((np.hypot(q[:, 0] - s * .66, (q[:, 2] + .34) * 1.3) - .13) * .3) * front * .6, L["blush"])
        # a little smile under the nose
        u, v = q[:, 0], q[:, 2] + .50
        sm = np.abs(np.hypot(u, v - .10) - .13)
        pt.lay(edge((sm - .022) * .3, .006) * (v < .06) * (np.abs(u) < .13) * front, "#2a2142")
        return pt.c

    def wing_paint(s):
        def paint(P):
            pt = Paint(len(P), L["skin"], .12)
            z = P[:, 2] / k
            y = P[:, 1] / k
            if "dream" in L:  # bands of dream colours down the wing
                c0, c1, c2 = (hexc(c) for c in L["dream"])
                t = np.clip((.70 - z) / (.58 * wk), 0, 1)
                for lo, col in ((.22, c2), (.42, c1), (.66, c0)):
                    w = np.clip((t - lo) / .16, 0, 1)
                    pt.lay((w * w * (3 - 2 * w)) * .92, col, .15)
            return pt.c
        return paint

    A("hips", lambda P: ellipsoid(P, BC + np.array([0, .01, -.06]) * k, BR * np.array([.92, .95, .80]), I), body_paint)
    A("chest", lambda P: ellipsoid(P, BC + np.array([0, 0, .05]) * k, BR * np.array([1, 1, .85]), I), body_paint, k=.16)
    A("head", lambda P: ellipsoid(P, HC, HR, I), head_paint, k=.08)
    if "ruff" in L:  # a thick fluffy ruff round its neck
        A("chest", lambda P: ellipsoid(P, np.array([0, -.01, .52 + hup - (.03 if sn else 0)]) * k, np.array(L["ruff"]) * k, I), flat(L["pale"]), k=.05)
    if sn:  # a flying fox's muzzle
        A("head", lambda P: cone(P, HC + np.array([0, -.26, -.10]) * k * hk, HC + np.array([0, -.385 - sn * .85, -.125]) * k * hk, .16 * k * hk, .085 * k * hk), flat(L.get("muz", L["pale"])), k=.06)
    # ears: tall, cupped, pink inside (the "tuft" bones, so they perk and droop)
    ek = L["ear_k"]
    for s in (-1, 1):
        t0 = HC + np.array([s * .25, .03, .25]) * k * hk
        eo, eb = L.get("ear_dir", (.15, .03))
        ew = L.get("ear_w", 1.0)
        t1 = t0 + np.array([s * eo, eb, .27 * ek]) * k * hk
        B(f"tuft{s}", "head", t0)

        def ear_paint(P, t0=t0, t1=t1, s=s):
            pt = Paint(len(P), L["body"], 0.0)
            ax = (t1 - t0) / np.linalg.norm(t1 - t0)
            x = P - t0
            h = x @ ax / np.linalg.norm(t1 - t0)
            side = x - np.outer(x @ ax, ax)
            w = np.hypot(side[:, 0], side[:, 2]) / (.16 * ew * k * hk * (1.0 - .45 * h))
            front = np.clip(-(P[:, 1] - t0[1]) / (.02 * k) + .2, 0, 1)
            pt.lay(edge((np.maximum(w - .60, h - .95)) * .05, .012) * front * (h > .08), L["ear"])
            return pt.c
        A(f"tuft{s}", lambda P, t0=t0, t1=t1: cone(P, t0, t1, .16 * ew * k * hk, .085 * ew * k * hk, (1, .38, 1)), ear_paint, k=.06)
        m.__dict__.setdefault("tufts", {})[s] = (t0, t1)
    # a tiny nose, two little fangs, a small chin on the jaw bone
    bk = HC + np.array([0, -.385 - sn, -.115]) * k * hk
    A("head", lambda P: ellipsoid(P, bk, np.array([.040, .028, .028]) * k), flat(L["nose"], .35), k=.008, soft=.003)
    for s in (-1, 1):
        fb = HC + np.array([s * .060, -.360 - sn * .75, -.200]) * k * hk
        A("head", lambda P, fb=fb: cone(P, fb, fb + np.array([0, -.004, -.030]) * k, .012 * k, .004 * k), flat("#ffffff", .3), k=.003, soft=.002)
    A("jaw", lambda P: ellipsoid(P, HC + np.array([0, -.30 - sn * .45, -.27 + sn * .2]) * k * hk, np.array([.09, .06 + sn * .5, .045]) * k), flat(L.get("muz", L["body"])), k=.05)
    m.beak = bk
    for s in (-1, 1):
        ec = HC + np.array([s * .185, -.350, .03]) * k * hk
        _eye(m, ec, .135 * k * hk, np.array([s * .32, -1.0, .04]), s, L)
    # wings: shoulder, elbow, wrist, then three long fingers with skin between; folded down the sides like a cloak
    for s in (-1, 1):
        S = np.array([s * .27, .05, .55 + hup]) * k
        E = S + np.array([s * .13, .05, -.19 * wk]) * k
        Wr = E + np.array([s * .0, -.03, -.17 * wk]) * k
        B(f"armU{s}", "chest", S)
        B(f"armF{s}", f"armU{s}", E)
        B(f"hand{s}", f"armF{s}", Wr)
        wp = wing_paint(s)
        A(f"armU{s}", lambda P, S=S, E=E: cone(P, S + np.array([0, 0, .02]) * k, E, .085 * k, .125 * k, (.26, 1.45, 1)), wp, k=.012, soft=.007)
        A(f"armF{s}", lambda P, E=E, Wr=Wr: cone(P, E, Wr, .125 * k, .120 * k, (.24, 1.55, 1)), wp, k=.03, soft=.007)
        tips = []
        for i in range(3):  # three long fingers, fanned, the skin between them scalloped at its edge
            b0 = Wr + np.array([0, (i - 1) * .07, .04]) * k
            tip = Wr + np.array([-s * .01, (i - 1) * .17 * L.get("span", 1.0) + .02, -(.20 - .045 * abs(i - 1) - .02 * (i == 0)) * wk]) * k
            tips.append(tip)
            A(f"hand{s}", lambda P, b0=b0, tip=tip: cone(P, b0, tip, .095 * k, .062 * k, (.22, 1, 1)), wp, k=.030, soft=.007)
            A(f"hand{s}", lambda P, b0=b0, tip=tip: cone(P, b0, tip + (tip - b0) * .05, .030 * k, .022 * k), flat(L["rib"], .2), k=.006, soft=.003)
        # the thumb claw at the wrist
        A(f"armF{s}", lambda P, Wr=Wr: cone(P, Wr + np.array([0, -.06, .03]) * k, Wr + np.array([0, -.12, .07]) * k, .020 * k, .006 * k), flat(L["rib"], .3), k=.006, soft=.003)
        m.arms[s] = dict(S=S, E=E, Wr=Wr, L1=float(np.linalg.norm(E - S)), L2=float(np.linalg.norm(Wr - E)), T0=np.array([0, 0, -1.0]), N0=np.array([-s * 1.0, 0, 0]), tips=tips)
    # legs: short, with little gripping feet
    for s in (-1, 1):
        H = np.array([s * .12, .0, .20 + lg]) * k
        K = np.array([s * .13, -.05, .115 + lg * .55]) * k
        An = np.array([s * .13, .0, .040]) * k
        B(f"legU{s}", "hips", H)
        B(f"shin{s}", f"legU{s}", K)
        B(f"foot{s}", f"shin{s}", An)
        A(f"legU{s}", lambda P, H=H, K=K: cone(P, H, K, .085 * k, .055 * k), flat(L["body"]), k=.07)
        A(f"shin{s}", lambda P, K=K, An=An: cone(P, K, An, .045 * k, .036 * k), flat(L["rib"], .15), k=.012)
        A(f"foot{s}", lambda P, An=An: ellipsoid(P, An + np.array([0, -.02, -.010]) * k, np.array([.048, .065, .030]) * k), flat(L["rib"], .15), k=.01)
        for ang in (-.45, 0, .45):
            dv = np.array([math.sin(ang + s * .08), -math.cos(ang), 0])
            tip = An + dv * .105 * k + np.array([0, 0, -.020 * k])
            A(f"foot{s}", lambda P, An=An, tip=tip: cone(P, An + np.array([0, -.02, -.012]) * k, tip, .024 * k, .018 * k, (1, 1, .8)), flat(L["rib"], .15), k=.012)
        m.legs[s] = dict(H=H, K=K, An=An, L1=float(np.linalg.norm(K - H)), L2=float(np.linalg.norm(An - K)), T0=np.array([0, -1.0, 0]), N0=np.array([0, 0, 1.0]))
    # a stub of a tail
    tb = np.array([0, .22, .22 + lg]) * k
    if "star" in L:  # a long tail curling up behind it, with a gold star at its tip
        t1_, t2_ = tb + np.array([0, .20, -.04]) * k, tb + np.array([0, .36, .16]) * k
        A("tail", lambda P: cone(P, tb, t1_, .05 * k, .034 * k), flat(L["dark"]), k=.03)
        A("tail", lambda P: cone(P, t1_, t2_, .034 * k, .024 * k), flat(L["dark"]), k=.02)
        for a in range(5):
            dv = np.array([0, math.sin(a * math.tau / 5), math.cos(a * math.tau / 5)])
            A("tail", lambda P, dv=dv: cone(P, t2_ + np.array([0, .03, .05]) * k, t2_ + np.array([0, .03, .05]) * k + dv * .125 * k, .062 * k, .012 * k, (.45, 1, 1)), flat(L["star"], .3), k=.012, soft=.004)
    else:
        A("tail", lambda P: cone(P, tb, tb + np.array([0, .09, -.05]) * k, .05 * k, .028 * k), flat(L["dark"]), k=.03)
    m.sc.short = [(HC + np.array([s * .185, -.36, .03]) * k * hk, .24 * k * hk) for s in (-1, 1)] + [(bk + np.array([0, 0, -.05]) * k, .12 * k)]
    m.tall = float(HC[2] + HR[2])
    m.box = ((-.90 * k, -(.62 + sn) * k, -.05), (.90 * k, (.80 if "star" in L else .62) * k, (.42 + hup + .76 * hk + (.25 + .27 * ek + .14) * hk) * k))
    m.build(m.box, cache=cache)
    # the face is the head's alone: a wing's sculpt is a flattened shape, whose "distance" reaches too far, and without
    # this the eyes and cheeks would be pulled about a little whenever a wing moves
    names = list(m.bones)
    face = (np.linalg.norm((m.V - HC) / HR, axis=1) < 1.15) & (m.W.argmax(1) == names.index("head"))
    wing = [i for i, n in enumerate(names) if n.startswith(("armU", "armF", "hand"))]
    W = m.W.copy()
    W[np.ix_(np.nonzero(face)[0], wing)] = 0
    m.W = (W / np.maximum(W.sum(1, keepdims=True), 1e-9)).astype(m.W.dtype)
    return m
