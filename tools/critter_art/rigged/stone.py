"""Pebblit (52), Cairnling (53) and Standstone (54): a living pebble with mossy eyebrows, the balanced stack of stones
it grows into, and the old standing stone carved with glowing runes, two small stones floating at its sides. One
critter growing up: the same smooth grey river stone, the same face with moss brows and pink cheeks, the same two
flat pebble feet; it gathers more stones, then becomes one tall one.

A rig of its own, all rigid pieces (stone does not bend): s0 is the root stone, s1.. are stacked on it, each turning and
lifting about the spot it rests on; two feet; two floating stones (Standstone); two moss brows.
pose(m, p) keys: root (x, y, z, yaw, pitch, roll) about the middle of its base; stack [(dx, dy, dz, yaw, pitch, roll)] for
  s1.. on the stone below; feet {s: (dx, dy, dz, pitch)} from where each stands (free=True: carried by the body);
  float {s: (dx, dy, dz, spin)} from where each hovers; brow {s: lift}; glow 0..1 (runes); ground; look, blink, eyes, mouth."""
import math
import numpy as np
from model import *
from seal import _eye, R3, hsh, SHAPES

PINK, MOSS, MOSS2, RUNE = "#f2a0ae", "#6fb84e", "#4f9a3a", "#4fe0c8"
STONE, STONE2, DARK = "#a9aeb8", "#858b97", "#747a86"
MOSSFUR = {"length": .030, "count": 9000, "kids": 12}
KINDS = {
    # stones: (centre x, half sizes, how boxy 0..1), bottom to top; face: which stone carries it and how high on it
    "pebblit": dict(stones=[(0, (.54, .45, .40), .30)], face=(0, -.02, 1.0), feet=.15, floaters=False, runes=False, scale=1.42, fur=MOSSFUR, grain=(95, .30)),
    "cairnling": dict(stones=[(0, (.58, .47, .215), .35), (-.05, (.45, .40, .275), .30), (.07, (.33, .30, .155), .35), (-.03, (.185, .175, .135), .25)], face=(1, -.01, 1.0),
                      feet=.15, floaters=False, runes=False, scale=1.12, fur=MOSSFUR, grain=(95, .30)),
    "standstone": dict(stones=[(0, (.45, .34, .84), .62)], face=(0, .30, 1.0), feet=.15, floaters=True, runes=True, scale=.98, fur=MOSSFUR, grain=(95, .30)),
}
GAP = .034  # between stones, so each stays its own piece
REST = {}


def rock(pt, P, amt=1.0):
    drift = hsh(P, 5.0)
    fine = hsh(P, 110.0) * hsh(P[:, [1, 2, 0]], 143.0)
    pt.c[:, :3] *= (1 + amt * (.05 * drift + .08 * fine))[:, None]
    pt.lay(amt * .40 * np.clip((hsh(P[:, [2, 0, 1]], 47.0) - .70) / .12, 0, 1), DARK)
    pt.lay(amt * .30 * np.clip((fine - .40) / .2, 0, 1), "#d3d7de")
    return pt


def build(kind="pebblit", cache=None):
    K = KINDS[kind]
    m = Model(kind)
    m.kind, m.K = kind, K
    I = Frame()
    B, A = m.bone, m.add
    fh = .085  # the feet's height
    z = fh + GAP
    m.stones, m.joints = [], []
    tall = len(K["stones"]) == 1 and K["stones"][0][1][2] > .6
    for j, (cx, h, sq) in enumerate(K["stones"]):
        c = np.array([cx, 0, z + h[2]])
        m.stones.append((c, np.array(h), sq))
        m.joints.append(np.array([cx if j else 0, 0, z - GAP / 2]))
        B(f"s{j}", f"s{j - 1}" if j else None, m.joints[j])
        z += 2 * h[2] + GAP
    m.top = z - GAP
    fj, fb, fk = K["face"]
    FC, FH = m.stones[fj][0], m.stones[fj][1]
    HC = FC + np.array([0, 0, fb * FH[2]])
    HR = np.array([FH[0], FH[1], min(FH[2], .50)])
    hb = Ball(I, HC, HR)
    m.HC, m.hb = HC, hb
    fs = min(HR[0], .50) / .50 * fk  # the face's size
    f = m.face
    f.update(look=(0, 0), blink=0, eyes="open", mouth="shut", glow=1.0)
    mouth = curve2([(-.075 * fs, -.165 * fs), (-.040 * fs, -.195 * fs), (0, -.203 * fs), (.040 * fs, -.195 * fs), (.075 * fs, -.165 * fs)])
    runes = []
    if K["runes"]:
        for x, zz, s in ((-.17, .78, 1), (.15, .86, -1), (-.10, .50, -1), (.17, .44, 1), (.02, .22, 1)):
            runes += [[(x, zz), (x + .075 * s, zz + .075), (x, zz + .15)], [(x + .075 * s, zz + .075), (x + .075 * s, zz - .03)]]

    def shape(j):
        c, h, sq = m.stones[j]
        r = min(h) * (.95 - .5 * sq)

        def fn(P):
            if tall:  # the standing stone narrows towards a leaning top
                t = np.clip((P[:, 2] - c[2]) / h[2], -1, 1)
                k = 1 + .20 * np.clip(t, 0, 1) ** 1.5
                Q = np.stack([(P[:, 0] - .05 * np.clip(t, 0, 1)) * k, P[:, 1] * k, P[:, 2] + .05 * P[:, 0] * np.clip(t, 0, 1)], 1)
                return ((1 - sq) * ellipsoid(Q, c, h, I) + sq * box(Q, c, h, None, r=r)) / 1.2
            return (1 - sq) * ellipsoid(P, c, h, I) + sq * box(P, c, h, None, r=r)
        return fn

    def stone_paint(j):
        c, h, sq = m.stones[j]

        def paint(P):
            q = P - c
            pt = Paint(len(P), STONE, .10)
            pt.lay(np.clip((-q[:, 2] / h[2] - .15) / .7, 0, 1) * .8, STONE2)  # darker towards its underside
            rock(pt, P)
            # moss: where stones rest on each other, on the crown, and a patch or two
            mo = np.zeros(len(P), F)
            if len(K["stones"]) > 1:
                mo = np.clip((np.abs(q[:, 2]) / h[2] - .80) / .10, 0, 1) * np.clip(hsh(P + j, 7.0) + .55, 0, 1)
                if j == 0:
                    mo = mo * (q[:, 2] > 0)
            pt.lay(mo, MOSS, 0.0)
            patch = edge(.64 - hsh(P + 2.3 + j, 3.6), .05)
            if j == fj:  # keep the face clear
                patch = patch * np.maximum(np.clip((np.hypot(P[:, 0] - HC[0], P[:, 2] - HC[2]) - .42 * fs) / .05, 0, 1), P[:, 1] > 0)
            pt.lay(patch, MOSS, 0.0)
            if tall:
                pt.lay(np.clip((q[:, 2] / h[2] - .86 + .06 * np.sin(P[:, 0] * 17) + .05 * np.sin(P[:, 1] * 23)) / .05, 0, 1), MOSS, 0.0)  # a cap of moss
                pt.lay(np.clip((-q[:, 2] / h[2] - .86 + .05 * np.sin(P[:, 0] * 19)) / .05, 0, 1), MOSS2, 0.0)
            if j == fj:
                a, b = hb.ab(P)
                front = P[:, 1] < c[1]
                for s in (-1, 1):
                    pt.lay(edge(ell2(a, b, s * .33 * fs, -.10 * fs, .085 * fs, .055 * fs), .03) * .8 * front, PINK)
                if f["mouth"] == "open":
                    d = np.maximum(ell2(a, b, 0, -.215 * fs, .060 * fs, .062 * fs), b + .175 * fs)
                    pt.lay(edge(d) * front, "#4a2430", .0)
                    pt.lay(edge(np.maximum(ell2(a, b, 0, -.255 * fs, .036 * fs, .026 * fs), d)) * front, "#f08a96", .0)
                else:
                    pt.lay(edge(line2(a, b, mouth) - .0095 * fs, .004) * front, "#3a3d48")
                if runes:
                    d = np.minimum.reduce([line2(P[:, 0], P[:, 2], r) for r in runes])
                    g = f["glow"]
                    pt.lay(edge(d - .020, .006) * front, "#2f8a7f", .2)
                    pt.lay(edge(d - .013, .006) * front * g, RUNE, .5)
            return pt.c
        return paint
    for j in range(len(K["stones"])):
        A(f"s{j}", shape(j), stone_paint(j), k=.004)
    m.sc.short.append((hb.at(0, -.05 * fs), .40 * fs))
    for s in (-1, 1):
        _eye(m, hb, s, .215 * fs, .045 * fs, .118 * fs, .144 * fs, "#9ea3ad")
        m.sc.ops[-1] = m.sc.ops[-1]
        m.tags = m.tags  # (the eye is painted over the face stone)
    # moss brows: two soft tufts above the eyes
    m.brows = {}
    for s in (-1, 1):
        lo, hi = .6, 1.6
        for _ in range(22):
            k = (lo + hi) / 2
            if m.sc.field(np.asarray([hb.at(s * .225 * fs, .245 * fs, k)], F))[0] < 0:
                lo = k
            else:
                hi = k
        bc = hb.at(s * .225 * fs, .245 * fs, lo)
        Bf = hb.frame(s * .225 * fs, .245 * fs, k=lo, face=.6)
        B(f"brow{s}", f"s{fj}", bc)
        A(f"brow{s}", lambda P, Bf=Bf, s=s: ellipsoid(Bf.local(P), (0, 0, 0), (.125 * fs, .038, .048 * fs), Frame((0, 0, 0), rot(roll=s * .16))), flat(MOSS, 0.0), k=.004)
        m.brows[s] = bc
    # the feet: two flat pebbles
    m.feet = {}
    fx = min(K["stones"][0][1][0] * .50, .27)
    for s in (-1, 1):
        fc = np.array([s * fx, -.06, fh / 2 + .004])
        B(f"foot{s}", "s0", fc)
        A(f"foot{s}", lambda P, fc=fc: ellipsoid(P, fc, (K["feet"], K["feet"] * 1.22, fh / 2 + .012), I), lambda P: rock(Paint(len(P), DARK, .10), P).c, k=.004)
        m.feet[s] = fc
    m.floats = {}
    if K["floaters"]:
        for s in (-1, 1):
            c = np.array([s * .78, -.04, .86 + .10 * s])
            B(f"float{s}", "s0", c)

            def fpaint(P, c=c, s=s):
                pt = rock(Paint(len(P), STONE, .10), P)
                q = P - c
                d = np.minimum(line2(q[:, 0], q[:, 2], [(-.05, -.06), (.03, .0), (-.05, .06)]), line2(q[:, 0], q[:, 2], [(.03, 0), (.03, -.08)]))
                pt.lay(edge(d - .016, .005) * (q[:, 1] < 0), "#2f8a7f", .2)
                pt.lay(edge(d - .010, .005) * (q[:, 1] < 0) * f["glow"], RUNE, .5)
                pt.lay(np.clip((q[:, 2] / .15 - .55 + .1 * np.sin(P[:, 0] * 21)) / .1, 0, 1), MOSS, 0.0)
                return pt.c
            A(f"float{s}", lambda P, c=c, s=s: .7 * ellipsoid(P, c, (.155, .135, .175), I) + .3 * box(P, c, (.15, .13, .17), None, r=.06), fpaint, k=.004)
            m.floats[s] = c
    wx = 1.05 if K["floaters"] else K["stones"][0][1][0] + .22
    m.box = (np.array([-wx, -.70, -.03]), np.array([wx, .70, m.top + .14]))
    m.build(m.box, h=.010, cache=cache)
    # every piece is rigid: each point belongs wholly to the piece it is part of
    names = list(m.bones)
    es = [(fn(m.V), tag) for (kind_, fn, _p, _k, _s), tag in zip(m.sc.ops, m.tags) if kind_ == "add"]
    own = np.argmin(np.stack([e for e, _t in es], 1), axis=1)
    W = np.zeros((len(m.V), len(names)), np.float32)
    for q, (_e, tag) in enumerate(es):
        W[own == q, names.index(tag)] = 1
    m.W = W
    m.floor = float(m.V[:, 2].min())
    m.mid_y = 0.0
    m.fj = fj
    return m


def pose(m, p=None):
    p = p or {}
    g = p.get
    x, y, z, yaw, pitch, roll = g("root", (0, 0, 0, 0, 0, 0))
    R0 = R3(yaw, pitch, roll)
    piv = m.joints[0]
    G = {"s0": (R0, np.array([x, y, z]) + piv - R0 @ piv)}
    stack = g("stack", [])
    for j in range(1, len(m.stones)):
        dx, dy, dz, a, b, c = stack[j - 1] if j - 1 < len(stack) else (0, 0, 0, 0, 0, 0)
        Rp, tp = G[f"s{j - 1}"]
        R = Rp @ R3(a, b, c)
        J = m.joints[j]
        G[f"s{j}"] = (R, Rp @ (J + np.array([dx, dy, dz])) + tp - R @ J)
    Ry = R3(yaw=yaw)
    for s in (-1, 1):
        fc = m.feet[s]
        dx, dy, dz, tp_ = g("feet", {}).get(s, (0, 0, 0, 0))
        if g("free"):
            R = R0 @ R3(pitch=tp_)
            G[f"foot{s}"] = (R, R0 @ (fc + np.array([dx, dy, dz])) + G["s0"][1] - R @ fc)
        else:
            R = Ry @ R3(pitch=tp_)
            G[f"foot{s}"] = (R, Ry @ fc + np.array([x, y, 0]) * 0 + np.array([dx, dy, dz]) - R @ fc)
        Rf, tf = G[f"s{m.fj}"]
        bc = m.brows[s]
        Rb = Rf @ R3(roll=-s * g("brow", {}).get(s, 0.0) * .5)
        G[f"brow{s}"] = (Rb, Rf @ (bc + np.array([0, 0, .035 * g("brow", {}).get(s, 0.0)])) + tf - Rb @ bc)
        if s in m.floats:
            c = m.floats[s]
            dx, dy, dz, spin = g("float", {}).get(s, (0, 0, 0, 0))
            R = R0 @ R3(yaw=spin, roll=spin * .3)
            G[f"float{s}"] = (R, R0 @ (c + np.array([dx, dy, dz])) + G["s0"][1] - R @ c)
    m.face.update(look=g("look", (0, 0)), blink=g("blink", 0), eyes=g("eyes", "open"), mouth=g("mouth", "shut"), glow=g("glow", 1.0))
    V, A = m.skin(G)
    m.G = G
    m.dz = 0.0
    if g("ground", True):
        m.dz = float(m.floor - V[:, 2].min())
        V[:, 2] += m.dz
    return V, A
