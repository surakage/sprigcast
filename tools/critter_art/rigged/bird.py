"""Echick, Chorusparrow and Harmonicrane: one small bird growing up, on the owl's bones (owl.py's pose and owlfilm.py's
machinery work on it; a "neck" bone is added, which the owl does not have, and pose() here bends it with the head).
Echick is a round yellow chick still wearing the top of its eggshell as a cap; Chorusparrow is a plump sparrow with a
chestnut cap, pale cheeks with a dark spot, a black bib and streaked brown wings with a white bar; Harmonicrane is a
tall white crane on long dark legs, with a long black neck, a red crown, a long beak and black flight feathers."""
import math
import numpy as np
from model import *
from frog import frame_of
import owl
from owl import _eye

LOOKS = {
    "echick": dict(body="#ffd95e", dark="#f2bb3a", pale="#fff1b0", disc="#ffe27a", iris=("#1a1208", "#4a3420"), beak="#ff9a3c", beak2="#ec8428", leg="#ff9a3c", size=1.0, head=1.0, wing=.62, slim=1.0,
                   lg=0.0, nk=0.0, bl=.085, bw=.058, eye=.118, tail=.5, tuft=.45, shell="#fbf7ea", blush="#ff9fa8", br=(.36, .34, .34)),
    "chorusparrow": dict(body="#b98a5e", dark="#7a5238", pale="#f4ead8", disc="#f4ead8", iris=("#1a1208", "#4a3420"), beak="#e9bd6c", beak2="#d6a552", leg="#d99a7a", size=1.16, head=.86, wing=1.0,
                         slim=.98, lg=.01, nk=0.0, bl=.12, bw=.075, eye=.125, tail=2.6, tuft=2.4, cap="#a5562f", bib="#2e2623", blush="#f2a0a0", br=(.37, .37, .36)),
    "harmonicrane": dict(body="#f7f6f2", dark="#26242c", pale="#ffffff", disc="#f7f6f2", iris=("#1a1208", "#5a3a20"), beak="#d9c078", leg="#4b4954", size=1.30, head=.50, wing=1.22,
                         slim=.86, lg=.36, nk=.40, bl=.30, bw=.040, eye=.20, tail=.8, tuft=.5, crown="#e23b3b", blush="#f2a0a0", br=(.36, .40, .30)),
}
FUR = {"length": .022, "count": 15000, "kids": 14}


def build(kind="echick", cache=None):
    L = LOOKS[kind]
    k, hk, wk, sl, lg, nk = (L[n] for n in ("size", "head", "wing", "slim", "lg", "nk"))
    m = Model(kind)
    m.kind, m.L = kind, L
    I = Frame()
    BC, BR = np.array([0, .02, .45 + lg]) * k, np.array(L["br"]) * np.array([sl, sl, 1]) * k
    HC = np.array([0, -.03 - .30 * nk, .52 + lg + nk + .41 * hk]) * k
    HR = np.array([.46, .42, .40]) * k * hk
    NB = np.array([0, -.10 if nk else 0, (.66 if nk else .68) + lg]) * k   # where the neck leaves the body
    HB = HC + np.array([0, .04, -.22]) * k * hk if nk else np.array([0, 0, .68 + lg]) * k  # where the head sits on it
    B, A = m.bone, m.add
    B("hips", None, np.array([0, .02, .24 + lg]) * k)
    B("chest", "hips", np.array([0, .02, .46 + lg]) * k)
    B("neck", "chest", NB)
    B("head", "neck", HB)
    bk = HC + np.array([0, -.40, -.06]) * k * hk
    B("jaw", "head", bk + np.array([0, .02, -.02]) * k * hk)
    B("tail", "hips", np.array([0, .30, .30 + lg]) * k)
    f = m.face
    f.update(look=(0, 0), blink=0, eyes="open", mouth="shut")
    m.arms, m.legs = {}, {}
    body, dark, pale = (hexc(L[n]) for n in ("body", "dark", "pale"))

    def streaks(P, pt, amt):  # a sparrow's back: dark streaks along the feathers
        z, x = P[:, 2] / k, P[:, 0] / k
        v = np.abs(((x * 7.0 + np.sin(z * 9) * .25) % 1.0) - .5) - .16
        pt.lay(edge(v * .08, .012) * (.5 + .5 * np.sin(z * 23 + x * 5)).clip(0, 1) * amt, dark)

    def body_paint(P):
        pt = Paint(len(P), L["body"], 0.0)
        q = (P - BC) / BR
        front = np.clip(-q[:, 1] * 3 + .8, 0, 1)
        if kind == "harmonicrane":
            pt.lay(np.clip(-q[:, 2] * .5 - .2, 0, 1) * .25, "#dcdae2")
            return pt.c
        bib = np.hypot(q[:, 0] * 1.15, (q[:, 2] + .15) * .95) - .86
        pt.lay(edge(bib * .3) * front, pale)
        if kind == "chorusparrow":
            back = np.clip(q[:, 1] * 2.0 + .1, 0, 1)
            streaks(P, pt, back * .8)
        else:
            pt.lay(np.clip(q[:, 1] * 1.6 - .1, 0, 1) * .45, dark)
        return pt.c

    def head_paint(P):
        pt = Paint(len(P), L["body"], 0.0)
        q = (P - HC) / HR
        front = np.clip(-q[:, 1] * 3 + .3, 0, 1)
        if kind == "echick":
            pt.lay(edge((np.hypot(q[:, 0] * .9, (q[:, 2] + .25) * 1.1) - .62) * .3) * front * .6, pale)
        elif kind == "chorusparrow":
            pt.lay(np.ones(len(P)), pale)
            pt.lay(edge((.26 - q[:, 2] + .12 * q[:, 0] ** 2 - .35 * np.clip(q[:, 1], 0, 1)) * .3), L["cap"])   # chestnut cap, running down the nape
        else:
            pt.lay(edge((q[:, 2] + .12 + .5 * q[:, 1]) * -.3), dark)                                  # black face and throat
            pt.lay(edge((.52 - q[:, 2] - .25 * q[:, 1]) * .3), L["crown"], .05)                       # the red crown
        for s in (-1, 1):
            pt.lay(edge((np.hypot(q[:, 0] - s * .66, (q[:, 2] + .34) * 1.3) - .13) * .3) * front * (.55 if kind != "harmonicrane" else 0), L["blush"])
        return pt.c

    def wing_paint(s):
        def paint(P):
            pt = Paint(len(P), L["dark"] if kind != "harmonicrane" else L["body"], 0.0)
            z, y = P[:, 2] / k, P[:, 1] / k
            row = (z * 9.0) % 1.0
            colp = ((y * 9.0 + np.floor(z * 9.0) * .5) % 1.0) - .5
            v = np.hypot(colp, (row - .25) * 1.2) - .30
            if kind == "harmonicrane":
                pt.lay(edge((np.abs(v) - .03) * .05, .008) * .22, "#cfccd6")
                pt.lay(edge((m.arms[s]["Wr"][1] / k - .02 - y) * k * .6), dark)  # black flight feathers
                return pt.c
            if kind == "echick":
                pt.lay(np.clip(.5 + (z - m.arms[s]["E"][2] / k) * 4, 0, 1) * .5, body)   # soft down, lighter at the shoulder
                return pt.c
            streaks(P[:, [1, 0, 2]], pt, .8)
            pt.lay(edge((row - .82) * .05, .01) * .30, body)
            if kind == "chorusparrow":
                bar = np.abs(z - (m.arms[s]["E"][2] / k - .02)) - .022
                pt.lay(edge(bar * k * .6), pale)   # the white wing bar
            return pt.c
        return paint

    A("hips", lambda P: ellipsoid(P, BC + np.array([0, .01, -.10]) * k, BR * np.array([.92, .95, .78]), I), body_paint)
    A("chest", lambda P: ellipsoid(P, BC + np.array([0, 0, .06]) * k, BR * np.array([1, 1, .88]), I), body_paint, k=.20)
    if nk:
        A("neck", lambda P: cone(P, NB + np.array([0, .03, -.06]) * k, HC + np.array([0, .03, -.05]) * k * hk, .105 * k, .070 * k), flat(L["dark"]), k=.07)
    A("head", lambda P: ellipsoid(P, HC, HR, I), head_paint, k=.10 if not nk else .05)
    # crown feathers on the tuft bones (the chick's poke out from under its shell)
    for s in (-1, 1):
        t0 = HC + np.array([s * .10, .10, .30]) * k * hk
        t1 = t0 + np.array([s * .06, .14 + .06 * max(0, L["tuft"] - 1), .12 * L["tuft"]]) * k * hk
        B(f"tuft{s}", "head", t0)
        A(f"tuft{s}", lambda P, t0=t0, t1=t1: cone(P, t0, t1, .07 * k * hk, .025 * k * hk, (1, .55, 1)), flat(L.get("crown", L.get("cap", L["dark"]))), k=.05)
    if "shell" in L:  # the top of its eggshell, broken off in a zigzag, worn as a cap
        sc_, sr = HC + np.array([0, .02, .10]) * k, HR * np.array([.93, .95, .96])

        def shell(P):
            a = np.arctan2(P[:, 0] - sc_[0], -(P[:, 1] - sc_[1]))
            zig = np.abs(((a / (2 * math.pi) * 9) % 1.0) - .5) * 2
            cut = sc_[2] + (.085 + .085 * zig) * k
            return np.maximum(ellipsoid(P, sc_, sr, I), (cut - P[:, 2]) * .7)

        def shell_paint(P):
            pt = Paint(len(P), L["shell"], .22)
            h = np.sin(P[:, 0] * 61 / k) * np.sin(P[:, 1] * 47 / k + 1) * np.sin(P[:, 2] * 53 / k + 2)
            pt.lay(edge((.62 - h) * .02, .004) * .5, "#d9c9a8", .22)   # a few speckles
            return pt.c
        A("head", shell, shell_paint, k=.006, soft=.004)
    # beak: upper half on the head, lower half on its own bone
    bl, bw = L["bl"], L["bw"]
    A("head", lambda P: cone(P, bk + np.array([0, .03, .012]) * k, bk + np.array([0, -bl, -.012]) * k, bw * k, .010 * k, (1, 1, .62)), flat(L["beak"], .30), k=.012, soft=.003)
    A("jaw", lambda P: cone(P, bk + np.array([0, .03, -.022]) * k, bk + np.array([0, -bl * .86, -.024]) * k, bw * .86 * k, .008 * k, (1, 1, .45)),
      flat(L.get("beak2", L["beak"]), .25), k=.006, soft=.003)
    m.beak = bk
    for s in (-1, 1):
        ec = HC + np.array([s * .235, -.335, .04]) * k * hk
        _eye(m, ec, L["eye"] * k * (hk if not nk else 1) * (1 if not nk else .50), np.array([s * .55, -1.0, .02]), s, L)
    # wings, as the owl's: shoulder, elbow, wrist and a hand of flight feathers, folded down the sides
    for s in (-1, 1):
        S = np.array([s * (L["br"][0] - (.08 if nk else .03)) * sl, .04, .62 + lg - (.03 if nk else 0)]) * k
        E = S + (np.array([s * .03, .10, -.22 * wk]) if nk else np.array([s * .10, .05, -.23 * wk])) * k
        Wr = E + (np.array([-s * .03, .12, -.16 * wk]) if nk else np.array([-s * .02, -.03, -.20 * wk])) * k
        T0 = np.array([0, .85, -.53]) if nk else np.array([0, 0, -1.0])   # the crane's flight feathers trail behind it as a bustle
        B(f"armU{s}", "chest", S)
        B(f"armF{s}", f"armU{s}", E)
        B(f"hand{s}", f"armF{s}", Wr)
        m.arms[s] = dict(S=S, E=E, Wr=Wr, L1=float(np.linalg.norm(E - S)), L2=float(np.linalg.norm(Wr - E)), T0=T0, N0=np.array([-s * 1.0, 0, 0]))
        wp = wing_paint(s)
        fat = .8 + .2 * wk
        A(f"armU{s}", lambda P, S=S, E=E: cone(P, S + np.array([0, 0, .02]) * k, E, .105 * k * fat, .115 * k * fat, (.42, 1.25, 1)), wp, k=.05)
        A(f"armF{s}", lambda P, E=E, Wr=Wr: cone(P, E, Wr, .112 * k * fat, .090 * k * fat, (.40, 1.30, 1)), wp, k=.03)
        tips = []
        for i in range(3):
            if nk:
                b0 = Wr + np.array([0, -.03, (i - 1) * .04]) * k
                tip = Wr + np.array([-s * .03, .20 - .02 * abs(i - 1), -(.11 + (1 - i) * .075) * wk]) * k
            else:
                b0 = Wr + np.array([0, (i - 1) * .045, .03]) * k
                tip = Wr + np.array([-s * .01, (i - 1) * .070 + .01, -(.17 - .03 * abs(i - 1) - .02 * (i == 0)) * wk]) * k
            tips.append(tip)
            A(f"hand{s}", lambda P, b0=b0, tip=tip: cone(P, b0, tip, .062 * k * fat, .040 * k * fat, (.40, 1, 1)), wp, k=.016)
        m.arms[s]["tips"] = tips
    # legs: a feathered thigh, a bare shank, three toes ahead and one behind
    for s in (-1, 1):
        H = np.array([s * .15 * sl, .02, .24 + lg]) * k
        An = np.array([s * .16 * sl, .02, .045]) * k
        K = np.array([s * .16 * sl, -.03 - .10 * lg, .045 + (.195 + lg) * .47]) * k
        B(f"legU{s}", "hips", H)
        B(f"shin{s}", f"legU{s}", K)
        B(f"foot{s}", f"shin{s}", An)
        if lg:
            A(f"legU{s}", lambda P, H=H, K=K: cone(P, H + np.array([0, 0, .06]) * k, K, .085 * k, .030 * k), flat(L["leg"], .2), k=.03)
            A(f"shin{s}", lambda P, K=K, An=An: cone(P, K, An, .030 * k, .026 * k), flat(L["leg"], .2), k=.008)
        else:
            A(f"legU{s}", lambda P, H=H, K=K: cone(P, H, K, .100 * k, .065 * k), flat(L["body"]), k=.08)
            A(f"shin{s}", lambda P, K=K, An=An: cone(P, K, An, .036 * k, .030 * k), flat(L["leg"], .30), k=.012)
        A(f"foot{s}", lambda P, An=An: ellipsoid(P, An + np.array([0, -.01, -.012]) * k, np.array([.040, .045, .028]) * k), flat(L["leg"], .30), k=.01)
        for ang, ln in ((-.5, .115), (0, .135), (.5, .115), (math.pi, .065)):
            dv = np.array([math.sin(ang + s * .08), -math.cos(ang), 0])
            tip = An + dv * ln * k + np.array([0, 0, -.022 * k])
            A(f"foot{s}", lambda P, An=An, tip=tip: cone(P, An + np.array([0, 0, -.015]) * k, tip, .024 * k, .017 * k, (1, 1, .8)), flat(L["leg"], .30), k=.012)
        m.legs[s] = dict(H=H, K=K, An=An, L1=float(np.linalg.norm(K - H)), L2=float(np.linalg.norm(An - K)), T0=np.array([0, -1.0, 0]), N0=np.array([0, 0, 1.0]))
    # tail
    tb = np.array([0, .27, .30 + lg]) * k
    tl = L["tail"]
    for i in range(3):
        tip = tb + np.array([(i - 1) * .10, .13 * tl, (.07 if kind == "chorusparrow" else -.12) * tl]) * k
        A("tail", lambda P, tip=tip: cone(P, tb, tip, .08 * k, .055 * k, (1, .5, 1)), flat(L["dark"] if kind != "echick" else L["body"]), k=.03)
    m.sc.short = [(HC + np.array([s * .235, -.34, .04]) * k * hk, .22 * k * max(hk, .7)) for s in (-1, 1)] + [(bk + np.array([0, -bl / 2, 0]) * k, (.08 + bl / 2) * k)]
    m.tall = float(HC[2] + HR[2] + (.05 * k if "shell" in L else 0))
    top = m.tall / k + .30
    m.box = ((-.80 * k, -(.62 + bl + .3 * nk) * k, -.05), (.80 * k, (.66 + .08 * tl) * k, (top + .05 * L["tuft"]) * k))
    m.build(m.box, cache=cache)
    names = list(m.bones)
    face = (np.linalg.norm((m.V - HC) / HR, axis=1) < 1.15) & (m.W.argmax(1) == names.index("head"))
    wing = [i for i, n in enumerate(names) if n.startswith(("armU", "armF", "hand"))]
    W = m.W.copy()
    W[np.ix_(np.nonzero(face)[0], wing)] = 0
    m.W = (W / np.maximum(W.sum(1, keepdims=True), 1e-9)).astype(m.W.dtype)
    return m


def pose(m, p=None):
    """The owl's pose, with the neck sharing the head's turn (and its own bend, p["neck"] = pitch, forward is +)."""
    p = dict(p or {})
    hy, hn, ht = p.get("head", (0, 0, 0))
    share = .5 if m.L["nk"] else 0.0
    bend = float(p.get("neck", 0.0))
    p["head"] = (hy * (1 - share), hn * (1 - share) - bend * .8, ht * (1 - share))
    fk = m.fk

    def fk2(local, root=(np.eye(3), np.zeros(3))):
        local["neck"] = rot(hy * share, hn * share + bend, ht * share)
        return fk(local, root)
    m.fk = fk2
    try:
        return owl.pose(m, p)
    finally:
        del m.fk
