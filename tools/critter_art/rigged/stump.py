"""Stumpling (134) and Hollowlog (135): a little tree stump with a leafy sprout, and the tall hollow trunk it grows into,
mossy on top with mushrooms on its side. Real bark with deep furrows, pale cut wood with growth rings on top, a smooth
peeled patch for the face. Two root feet it waddles on, two twig arms with a leaf each.

Rig: "head" is the trunk (root); "leg-1"/"leg1" the root feet, "arm-1"/"arm1" the twig arms, "sprout" the shoot on top.
pose(m, p) keys: root (x, y, z, yaw, pitch, roll); legs {s: (swing, lift)} swing < 0 = foot forward; arms {s: (raise,
  forward)}; sprout (sway, bend); ground (True = lowest point on the floor); face: look, blink, eyes, mouth."""
import math
import numpy as np
from model import *
from seal import _eye, R3, hsh

BARK, BARK2, BARK3, WOOD, RING, PEEL, LEAF, LEAF2, MOSS, PINK = "#8a6240", "#5e4028", "#a47a52", "#e6c894", "#c79a5e", "#efd7a6", "#6fb24a", "#a5d86a", "#6ea23c", "#f2a0ae"
KINDS = {
    "stumpling": dict(H=.74, rb=.43, rt=.36, hollow=False, sprout=1.0, arm=.24, lift=0.0, scale=1.15, fur=None),
    "hollowlog": dict(H=1.30, rb=.40, rt=.37, hollow=True, sprout=0.0, arm=.50, lift=.34, scale=.92, fur={"length": .030, "count": 9000, "kids": 12}),
}
GAIT = "waddle"
tau = math.tau


def build(kind="stumpling", cache=None):
    K = KINDS[kind]
    m = Model(kind)
    m.kind, m.K = kind, K
    I = Frame()
    H, rb, rt = K["H"], K["rb"], K["rt"]
    z0 = K["lift"]  # the grown one has risen off the ground on long root legs: a walking trunk, not a sitting stump
    H += z0
    C = np.array([0, 0, H * .5])
    m.C, m.HC = C, C
    B, A = m.bone, m.add
    B("head", None, np.array([0, 0, .10 + z0]))
    fz = min(H * .52, .52) if not z0 else z0 + .74  # the face's height
    FC = np.array([0, 0, fz])
    hb = Ball(I, FC, np.array([rb, rb, rb]) * .98)
    m.hb = hb
    f = m.face
    f.update(look=(0, 0), blink=0, eyes="open", mouth="shut")
    mouth = curve2([(-.050, -.150), (-.025, -.172), (0, -.154), (.025, -.172), (.050, -.150)])

    def bark(P, amt=1.0):
        ang = np.arctan2(P[:, 0], -P[:, 1])
        w = np.sin(ang * 17 + 2.2 * np.sin(P[:, 2] * 6.0 + ang * 3)) * .6 + .4 * hsh(P * [1, 1, .25], 22.0)
        pt = Paint(len(P), BARK, .06)
        pt.lay(amt * .85 * np.clip(-w * 1.6 - .1, 0, 1), BARK2, .06)
        pt.lay(amt * .55 * np.clip(w * 1.5 - .45, 0, 1), BARK3, .06)
        return pt

    def crown(P):
        """The height of the top: a flat saw cut on the stump, a jagged storm-broken crown on the grown trunk."""
        if not z0:
            return np.full(len(P), H)
        ang = np.arctan2(P[:, 0], -P[:, 1])
        return H - .10 + .20 * np.abs(((ang * 2.5 / math.pi + .3) % 1.0) - .5) * 2 + .10 * np.sin(ang + 2.0)

    def trunk_paint(P):
        a, b = hb.ab(P)
        x = np.abs(a)
        pt = bark(P)
        r = np.hypot(P[:, 0], P[:, 1])
        top = np.clip((P[:, 2] - (crown(P) - .035)) / .02, 0, 1) * np.clip((rt * 1.02 - r) / .03, 0, 1)
        rings = .5 + .5 * np.sin((r + .012 * hsh(P, 12.0)) * 95)
        pt.lay(top, WOOD, .10)
        pt.lay(top * .55 * rings ** 3, RING, .10)
        if K["hollow"]:
            pt.lay(np.clip((rt * .56 - r) / .02, 0, 1) * np.clip((P[:, 2] - (H - .50)) / .05, 0, 1), "#2e1d12", .05)
            q = (P - hole) / hr
            pt.lay(np.clip((1.12 - np.linalg.norm(q, axis=1)) / .12, 0, 1), "#2e1d12", .05)  # inside the hollow in its belly
            mo = np.clip((hsh(P, 7.0) + .15) * 3, 0, 1) * np.clip((P[:, 2] - (H - .20)) / .12, 0, 1) * np.clip((r - rt * .62) / .04, 0, 1)
            pt.lay(mo, MOSS, 0.0)  # moss on the rim and shoulders: it grows as short fur
        front = np.clip((-P[:, 1]) / .05, 0, 1)
        pt.lay(front * edge(ell2(a, b, 0, -.035, .40, .235), .03), PEEL, .12)  # the smooth peeled patch
        pt.lay(front * .8 * edge(ell2(x, b, .27, -.085, .070, .045), .035), PINK, .12)
        if f["mouth"] == "open":
            d = np.maximum(ell2(a, b, 0, -.178, .050, .050), b + .150)
            pt.lay(front * edge(d), "#5b2a1e", .12)
            pt.lay(front * edge(np.maximum(ell2(a, b, 0, -.212, .030, .022), d)), "#f08a96", .12)
        else:
            pt.lay(front * edge(line2(a, b, mouth) - .009), "#5b3a22", .12)
        return pt.c
    hole, hr = np.array([0, -rb * .92, z0 + .26]), np.array([.19, .20, .17])
    A("head", lambda P: np.maximum(cone(P, np.array([0, 0, .16 + z0]), np.array([0, 0, H + .5]), rb * .95, rt * .86), P[:, 2] - crown(P)), trunk_paint, k=.03)
    A("head", lambda P: ellipsoid(P, np.array([0, 0, .15 + z0]), (rb * 1.05, rb * 1.05, .17), I), trunk_paint, k=.10)  # the flare at the foot
    for a, ln in ((2.3, .26), (-2.4, .24), (3.14, .20)):  # roots spreading behind (the grown one's hang free)
        d = np.array([math.sin(a), -math.cos(a), 0])
        A("head", lambda P, d=d, ln=ln: cone(P, d * rb * .7 + [0, 0, .14 + z0], d * (rb + ln * (.6 if z0 else 1)) + [0, 0, .035 + z0 * .55], .11, .05), lambda P: bark(P).c, k=.09)
    if z0:
        m.cut(lambda P: ellipsoid(P, hole, hr, I), k=.03)
        for (dx, r) in ((-.06, .07), (.07, .055)):  # little pale mushrooms growing inside the hollow
            c = hole + np.array([dx, .06, -hr[2] * .75])
            A("head", lambda P, c=c, r=r: cone(P, c, c + [0, 0, r * 1.4], r * .30, r * .26), flat("#f6ecd2", .15), k=.015)
            A("head", lambda P, c=c, r=r: ellipsoid(P, c + [0, 0, r * 1.6], (r, r, r * .6), I), flat("#ffd98a", .35), k=.01)
    if K["hollow"]:
        m.cut(lambda P: cone(P, np.array([0, 0, H - .44]), np.array([0, 0, H + .4]), rt * .52, rt * .60), k=.02)
    for s in (-1, 1):
        _eye(m, hb, s, .175, .03, .090, .110, PEEL)
    m.legs, m.arms = {}, {}
    for s in (-1, 1):  # root feet
        hip = np.array([s * rb * .52, -rb * .40, .17 + z0])
        foot = np.array([s * rb * .80, -rb * 1.02, .055]) if not z0 else np.array([s * rb * .95, -rb * .62, .06])
        B(f"leg{s}", "head", hip)
        A(f"leg{s}", lambda P, hip=hip, foot=foot: cone(P, hip, foot, .135, .085), lambda P: bark(P, .7).c, k=.07)
        A(f"leg{s}", lambda P, foot=foot, s=s: cone(P, foot, foot + np.array([s * .05, -.10, -.015]), .085, .05), lambda P: bark(P, .5).c, k=.04)
        m.legs[s] = hip
        sh = np.array([s * rb * .86, -.03, fz + .06])
        tip = sh + np.array([s * K["arm"], -.05, K["arm"] * (.55 if not z0 else .95)])
        B(f"arm{s}", "head", sh)
        A(f"arm{s}", lambda P, sh=sh, tip=tip: cone(P, sh, tip, .060, .036), lambda P: bark(P, .6).c, k=.05)
        lf = Frame(tip + np.array([s * .07, -.01, .06]), rot(roll=-s * .7))
        A(f"arm{s}", lambda P, lf=lf: ellipsoid(P, (0, 0, 0), (.062, .020, .115), lf), flat(LEAF, .28), k=.012)
        m.arms[s] = sh
        if z0:  # the grown one's arms are forked boughs with a bunch of leaves
            fk = (sh + tip) / 2
            t2 = fk + np.array([s * .26, -.03, .06])
            A(f"arm{s}", lambda P, fk=fk, t2=t2: cone(P, fk, t2, .045, .028), lambda P: bark(P, .6).c, k=.04)
            for (o, ro) in (((s * .05, -.02, .09), .5), ((-s * .07, .0, .10), -.6), ((s * .0, -.04, .16), 0.0)):
                lf = Frame(tip + np.array(o), rot(roll=-s * ro))
                A(f"arm{s}", lambda P, lf=lf: ellipsoid(P, (0, 0, 0), (.060, .020, .11), lf), flat(LEAF2, .28), k=.012)
            lf = Frame(t2 + np.array([s * .06, 0, .04]), rot(roll=-s * 1.1))
            A(f"arm{s}", lambda P, lf=lf: ellipsoid(P, (0, 0, 0), (.058, .020, .105), lf), flat(LEAF, .28), k=.012)
    st = np.array([.05, .02, H - .01])
    B("sprout", "head", st)
    if K["sprout"]:
        s1 = st + np.array([.02, 0, .20])
        A("sprout", lambda P: cone(P, st, s1, .030, .020), flat("#7da24c", .2), k=.03)
        for s in (-1, 1):
            lf = Frame(s1 + np.array([s * .085, 0, .065]), rot(roll=-s * .95))
            A("sprout", lambda P, lf=lf: ellipsoid(P, (0, 0, 0), (.070, .022, .125), lf), flat(LEAF2 if s > 0 else LEAF, .28), k=.012)
    else:  # mushrooms on the side, and a fern leaf on the rim
        for (a, z, r) in ((.95, z0 + .62, .085), (1.25, z0 + .42, .06), (-1.3, z0 + .30, .07)):
            d = np.array([math.sin(a), -math.cos(a), 0])
            c = d * (rb * .93) + [0, 0, z]
            A("head", lambda P, c=c, d=d, r=r: cone(P, c - d * .03, c + d * r * .9 + [0, 0, r * .5], r * .32, r * .30), flat("#f3e6cc", .15), k=.02)
            A("head", lambda P, c=c, d=d, r=r: ellipsoid(P, c + d * r * .9 + [0, 0, r * .85], (r, r, r * .55), I), flat("#c9573f", .35), k=.012)
        s1 = st + np.array([-.30, .0, .16])
        A("sprout", lambda P: cone(P, st + [-.28, 0, -.02], s1, .026, .018), flat("#7da24c", .2), k=.03)
        for s in (-1, 1):
            lf = Frame(s1 + np.array([s * .075, 0, .06]), rot(roll=-s * .95))
            A("sprout", lambda P, lf=lf: ellipsoid(P, (0, 0, 0), (.062, .020, .11), lf), flat(LEAF2 if s > 0 else LEAF, .28), k=.012)
    lo = np.array([-rb - (1.1 if z0 else .75), -rb - .55, -.03])
    hi = np.array([rb + (1.1 if z0 else .75), rb + .55, H + .75])
    m.box = (lo, hi)
    m.build(m.box, h=.010, cache=cache)
    m.floor = float(m.V[:, 2].min())
    m.mid_y = 0.0
    return m


def pose(m, p=None):
    p = p or {}
    g = p.get
    x, y, z, yaw, pitch, roll = g("root", (0, 0, 0, 0, 0, 0))
    R = R3(yaw, pitch, roll)
    pv = np.array([0, 0, .10 + m.K["lift"]])
    t = np.array([x, y, z]) + pv - R @ pv
    G = {"head": (R, t)}
    for s in (-1, 1):
        sw, lf = g("legs", {}).get(s, (0, 0))
        Rl = R @ R3(0, sw, -s * lf)
        J = m.legs[s]
        G[f"leg{s}"] = (Rl, R @ J + t - Rl @ J)
        up, fw = g("arms", {}).get(s, (0, 0))
        Ra = R @ R3(-s * fw, 0, -s * up)
        J = m.arms[s]
        G[f"arm{s}"] = (Ra, R @ J + t - Ra @ J)
    sway, bend = g("sprout", (0, 0))
    Rs = R @ R3(0, bend, sway)
    J = m.bones["sprout"][1]
    G["sprout"] = (Rs, R @ J + t - Rs @ J)
    m.face.update(look=g("look", (0, 0)), blink=g("blink", 0), eyes=g("eyes", "open"), mouth=g("mouth", "shut"))
    V, A = m.skin(G)
    m.G = G
    m.dz = 0.0
    if g("ground", True):
        m.dz = float(m.floor - V[:, 2].min())
        V[:, 2] += m.dz
    return V, A
