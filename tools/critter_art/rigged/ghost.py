"""Sheetling, Quiltghost and Hearthaunt: one little cloth ghost growing up. A soft bell of cloth with a round top, a
wavy hem that never touches the ground, two stubby cloth arms, big glossy dark eyes, a tiny mouth and rosy cheeks.
It uses the owl's bones and owl.pose (the arms reach a target; the back of the hem is the "tail"; the legs are tiny and
hidden inside, carried along), so the owl film's machinery works on it.
Sheetling is a white bedsheet with a pink bow on top (its loops are the "tuft" bones, so they perk and droop);
Quiltghost is a patchwork quilt, pastel squares sewn with dark stitches; Hearthaunt wears wine-red curtains as a
cloak, their gold rod across its head like a crown, and a gold key on a cord."""
import math
import numpy as np
from model import *
import owl
from owl import _eye, pose

LOOKS = {
    "sheetling": dict(body="#f7f5fb", shade="#d9d6ea", disc="#f7f5fb", iris=("#15121c", "#2c2640"), blush="#f6a9bd", bow="#f29ac0", size=1.0, wing=1.0, mouth="o"),
    "quiltghost": dict(body="#f5efe2", shade="#d8cfc0", disc="#f5efe2", iris=("#15121c", "#2c2640"), blush="#f6a9bd", size=1.10, wing=1.0, mouth="line", wx=1.42, corners=True,
                       quilt=("#f7b6c8", "#a9d3f2", "#f6dc8c", "#f5efe2", "#bfe3c0")),
    "hearthaunt": dict(body="#f7f5fb", shade="#d9d6ea", disc="#f7f5fb", iris=("#15121c", "#2c2640"), blush="#f6a9bd", size=1.16, wing=1.0, mouth="smile", tz=.42, al=1.7, train=True,
                       cloak=("#8c2f45", "#6a1f33"), gold="#e7b53c"),
}
FUR = None


def build(kind="sheetling", cache=None):
    L = LOOKS[kind]
    k = L["size"]
    wx, tz, al = L.get("wx", 1.0), L.get("tz", 0.0), L.get("al", 1.0)   # a wider body; a taller one; longer sleeves
    WX = np.array([wx, 1, 1])
    m = Model(kind)
    m.kind, m.L = kind, L
    I = Frame()
    B, A = m.bone, m.add
    TOP = np.array([0, 0, .74 + tz]) * k          # the middle of its round top
    TR = np.array([.36 * wx, .34, .34]) * k
    HEM, HR_ = .16 * k, .40 * k              # how high the hem hangs, how wide
    B("hips", None, np.array([0, 0, .30]) * k)
    B("chest", "hips", np.array([0, 0, .48 + tz * .6]) * k)
    B("head", "chest", np.array([0, 0, .62 + tz]) * k)
    B("jaw", "head", TOP + np.array([0, -.33, -.14]) * k)
    B("tail", "hips", np.array([0, .26, .30]) * k)
    f = m.face
    f.update(look=(0, 0), blink=0, eyes="open", mouth="shut")
    m.arms, m.legs = {}, {}
    white, shade = hexc(L["body"]), hexc(L["shade"])

    def cloth(P):
        pt = Paint(len(P), L["body"], 0.02)
        ang = np.arctan2(P[:, 0], -P[:, 1])  # 0 at the front
        z = P[:, 2] / k
        fold = np.sin(ang * 7 + 1.5 * np.sin(z * 6)) * np.clip((.55 - z) / .35, 0, 1)  # soft folds towards the hem
        pt.lay(np.clip(fold, 0, 1) * .30, shade)
        if "quilt" in L:  # squares of pastel cloth, each sewn to the next with a row of dark stitches
            u, v = ang / (math.tau / 10), z / .155
            iu, iv = np.floor(u), np.floor(v)
            h = (np.sin(iu * 12.9898 + iv * 78.233) * 43758.5453) % 1.0
            cols = [hexc(c) for c in L["quilt"]]
            idx = np.floor(h * len(cols)).astype(int) % len(cols)
            pt.c[:, :3] = np.stack(cols)[idx]
            pt.lay(np.clip(fold, 0, 1) * .18, shade)
            fu, fv = np.abs(u - iu - .5), np.abs(v - iv - .5)
            seam = np.maximum(fu, fv)
            dash = (np.where(fu > fv, v, u) * 5.0) % 1.0 < .55
            pt.lay(edge((.035 - np.abs(seam - .455)) * -.05, .004) * dash, "#5b4a5a")
        if "cloak" in L:  # the curtains: wine red with deep folds, round its back and sides, open at the front
            a_ = np.abs(ang)
            open_ = .62 + .30 * np.clip((z - .25) / .5, 0, 1) ** 2 * 0 + .22 * np.clip((.30 - z) / .2, 0, 1)
            red, deep = hexc(L["cloak"][0]), hexc(L["cloak"][1])
            on = edge((open_ - a_) * .2, .012) * (z < .93 + tz)
            pt.lay(on, red, .04)
            pt.lay(on * np.clip(np.sin(ang * 11 + 1.2 * np.sin(z * 5)) * .9, 0, 1) * .7, deep, .04)
            pt.lay(edge((np.abs(a_ - open_) - .045) * .2, .008) * (z < .93 + tz), L["gold"], .35)  # gold braid down each edge
            tie = edge((np.abs(z - .50 - tz * .6) - .028) * k, .006) * on  # the tie-backs
            pt.lay(tie, L["gold"], .35)
        return pt.c

    def face_paint(P):
        c = cloth(P)
        pt = Paint(len(P), c[:, :3], 0.0)
        pt.c[:, 3] = c[:, 3]
        q = (P - TOP) / TR
        front = np.clip(-q[:, 1] * 3 + .3, 0, 1)
        for s in (-1, 1):
            pt.lay(edge((np.hypot(q[:, 0] - s * .62, (q[:, 2] + .30) * 1.3) - .13) * .3) * front * .7, L["blush"])
        u, v = q[:, 0], q[:, 2] + .30
        if f["mouth"] == "open" or L["mouth"] == "o":
            r = .105 if f["mouth"] == "open" else .075
            pt.lay(edge((np.hypot(u, v * .85) - r) * .3, .006) * front, "#3a2638")
        elif L["mouth"] == "smile":
            pt.lay(edge((np.abs(np.hypot(u, v - .10) - .13) - .020) * .3, .006) * (v < .05) * (np.abs(u) < .125) * front, "#3a2638")
        else:
            pt.lay(edge((np.hypot(u / 2.2, v) - .018) * .3, .006) * front, "#3a2638")
        return pt.c

    # the cloth: a round top over a bell that widens to the hem, with a wavy edge of hanging lobes
    A("hips", lambda P: cone(P, np.array([0, 0, .50 + tz]) * k, np.array([0, 0, HEM + .11 * k]), (.345 - .25 * tz) * k, HR_ * .93, (wx, 1, 1)), cloth)
    A("hips", lambda P: ellipsoid(P, np.array([0, 0, HEM / k + .10]) * k, np.array([.33 * wx, .32, .10]) * k, I), cloth, k=.03)  # the underside, softly rounded
    A("chest", lambda P: ellipsoid(P, np.array([0, 0, .56 + tz]) * k, np.array([.355 * wx - .20 * tz, .335 - .20 * tz, .22]) * k, I), cloth, k=.10)
    A("head", lambda P: ellipsoid(P, TOP, TR, I), face_paint, k=.10)
    NL = 9 if wx == 1 else 11
    if L.get("corners"):  # a quilt held up by two corners: they stand out at the top like soft horns, a tassel on each
        for s in (-1, 1):
            c0, c1 = TOP + np.array([s * .25 * wx, 0, .20]) * k, TOP + np.array([s * .47 * wx, .02, .40]) * k
            A("head", lambda P, c0=c0, c1=c1: cone(P, c0, c1, .14 * k, .045 * k), cloth, k=.08)
            A("head", lambda P, c1=c1: ellipsoid(P, c1 + np.array([0, 0, .03]) * k, np.array([.05, .05, .05]) * k, I), flat("#f6dc8c", .2), k=.01, soft=.004)
    if L.get("train"):  # a long train of curtain trailing out behind it and curling up at its end
        p0, p1, p2 = np.array([0, .26, .30]) * k, np.array([0, .60, .16]) * k, np.array([0, .84, .34]) * k
        A("tail", lambda P: cone(P, p0, p1, .17 * k, .10 * k), cloth, k=.10)
        A("tail", lambda P: cone(P, p1, p2, .10 * k, .035 * k), cloth, k=.06)
    for i in range(NL):
        a = math.tau * (i + .5) / NL
        c = np.array([math.sin(a) * HR_ * .80 * wx, math.cos(a) * HR_ * .78, HEM + .035 * k])
        A("tail" if math.cos(a) > .45 else "hips", lambda P, c=c: ellipsoid(P, c, np.array([.105, .105, .150]) * k, I), cloth, k=.035)
    # arms: two stubby sleeves of cloth with rounded ends
    for s in (-1, 1):
        S = np.array([s * (.30 * wx - .22 * tz), -.02, .50 + tz * .9]) * k
        E = S + np.array([s * .13, 0, -.07]) * k * al
        Wr = E + np.array([s * .10, -.01, -.08]) * k * al
        B(f"armU{s}", "chest", S)
        B(f"armF{s}", f"armU{s}", E)
        B(f"hand{s}", f"armF{s}", Wr)
        A(f"armU{s}", lambda P, S=S, E=E: cone(P, S, E, .105 * k, .092 * k), cloth, k=.07)
        A(f"armF{s}", lambda P, E=E, Wr=Wr: cone(P, E, Wr, .092 * k, .082 * k), cloth, k=.04)
        tip = Wr + np.array([s * .03, 0, -.035]) * k
        A(f"hand{s}", lambda P, Wr=Wr, tip=tip: cone(P, Wr, tip, .082 * k, (.070 if al == 1 else .115) * k), cloth, k=.04)
        d = (tip - Wr) / np.linalg.norm(tip - Wr)
        m.arms[s] = dict(S=S, E=E, Wr=Wr, L1=float(np.linalg.norm(E - S)), L2=float(np.linalg.norm(Wr - E)), T0=d, N0=np.cross(d, [0, -1.0, 0]) * -s, tips=[tip])
    # legs: none to see; tiny ones inside for the rig
    for s in (-1, 1):
        H, K_, An = np.array([s * .10, 0, .40]) * k, np.array([s * .10, -.03, .34]) * k, np.array([s * .10, 0, .28]) * k
        B(f"legU{s}", "hips", H)
        B(f"shin{s}", f"legU{s}", K_)
        B(f"foot{s}", f"shin{s}", An)
        m.legs[s] = dict(H=H, K=K_, An=An, L1=float(np.linalg.norm(K_ - H)), L2=float(np.linalg.norm(An - K_)), T0=np.array([0, -1.0, 0]), N0=np.array([0, 0, 1.0]))
    # eyes: tall glossy dark ovals
    for s in (-1, 1):
        ec = TOP + np.array([s * .135 * (wx * .5 + .5) * (1 if wx == 1 else 1.25), -.315, .02]) * k
        _eye(m, ec, .098 * k, np.array([s * .36, -1.0, .06]), s, L)
    top = TOP + np.array([0, 0, TR[2]])
    for s in (-1, 1):
        B(f"tuft{s}", "head", top + np.array([s * .02, 0, 0]) * k)
    if "bow" in L:  # a pink bow on top: two loops and a knot
        for s in (-1, 1):
            c = top + np.array([s * .12, 0, .035]) * k
            A(f"tuft{s}", lambda P, c=c: ellipsoid(P, c, np.array([.105, .045, .070]) * k, I), flat(L["bow"], .12), k=.015, soft=.004)
        A("head", lambda P: ellipsoid(P, top + np.array([0, 0, .03]) * k, np.array([.045, .05, .045]) * k, I), flat("#e07aa6", .12), k=.01, soft=.004)
    if "gold" in L:  # the curtain rod across its head, a ball on each end; and its key on a cord
        r0, r1 = top + np.array([-.40, .02, -.085]) * k, top + np.array([.40, .02, -.085]) * k
        A("head", lambda P: cone(P, r0, r1, .028 * k, .028 * k), flat(L["gold"], .45), k=.006, soft=.003)
        for e in (r0, r1):
            A("head", lambda P, e=e: ellipsoid(P, e, np.array([.055, .055, .055]) * k, I), flat(L["gold"], .45), k=.006, soft=.003)
        kc = np.array([0, -.365 + .16 * tz, .43 + tz * .75]) * k
        kf = Frame(kc + np.array([0, 0, .055]) * k, rot(pitch=math.pi / 2))
        A("chest", lambda P: torus(P, (0, 0, 0), .034 * k, .013 * k, kf), flat(L["gold"], .5), k=.004, soft=.002)
        A("chest", lambda P: cone(P, kc + np.array([0, 0, .02]) * k, kc + np.array([0, 0, -.085]) * k, .013 * k, .013 * k), flat(L["gold"], .5), k=.004, soft=.002)
        for dz in (-.05, -.08):
            A("chest", lambda P, dz=dz: cone(P, kc + np.array([0, 0, dz]) * k, kc + np.array([.035, 0, dz]) * k, .011 * k, .011 * k), flat(L["gold"], .5), k=.004, soft=.002)
    m.tall = float(top[2])
    m.box = ((-.80 * wx * k, -.62 * k, -.02), (.80 * wx * k, (1.0 if L.get("train") else .62) * k, (1.28 + tz + (.25 if L.get("corners") else 0)) * k))
    m.build(m.box, cache=cache)
    names = list(m.bones)
    face = (np.linalg.norm((m.V - TOP) / TR, axis=1) < 1.15) & (m.W.argmax(1) == names.index("head"))
    arm = [i for i, n in enumerate(names) if n.startswith(("armU", "armF", "hand"))]
    W = m.W.copy()
    W[np.ix_(np.nonzero(face)[0], arm)] = 0
    m.W = (W / np.maximum(W.sum(1, keepdims=True), 1e-9)).astype(m.W.dtype)
    return m
