"""Inkspin (128) and Scriptula (129): a spider made of ink. Inkspin is a round drop of wet ink on eight stubby legs,
with a paper-white face. Scriptula, grown, is a different animal in outline: a small head, a big raised abdomen like
an inkwell with a scroll of pale writing on it, eight long legs with knees arched high above its back, a quill
feather standing from the abdomen, and gold pen nibs on its two front feet.

Rig: "head" is the body (root); "abd" the abdomen behind it (on Inkspin just the drip on top); legs "u<s><i>" (hip to
knee) and "l<s><i>" (knee to foot), s = -1/1 side, i = 0 (front) .. 3 (back); "quill".
pose(m, p) keys: root (x, y, z, yaw, pitch, roll); legs {(s, i): (swing, lift, bend)}: swing > 0 = foot forward,
  lift > 0 = the whole leg raised, bend > 0 = foot tucked in under the knee; abd (pitch up, sway); quill (sway, bend);
  ground (True = lowest point on the floor); face: look, blink, eyes, mouth."""
import math
import numpy as np
from model import *
from seal import _eye, R3, hsh

INK, INK2, SHEEN, PAPER, PINK, GOLD, QUILL = "#2a2d5c", "#181a3a", "#5a62b8", "#f6efe0", "#f2a0ae", "#e8b64c", "#f4f0ea"
KINDS = {
    "inkspin": dict(grown=False, scale=1.30, fur=None),
    "scriptula": dict(grown=True, scale=.92, fur=None),
}
GAIT = "scuttle"
tau = math.tau
SIDES = [(s, i) for s in (-1, 1) for i in range(4)]
ANG = (-1.00, -.36, .30, .95)  # where each leg points, from the side axis: front legs forward, back legs back


def build(kind="inkspin", cache=None):
    K = KINDS[kind]
    m = Model(kind)
    m.kind, m.K = kind, K
    I = Frame()
    G = K["grown"]
    C = np.array([0, 0, .40]) if not G else np.array([0, -.10, .62])
    HR = np.array([.40, .38, .36]) if not G else np.array([.34, .32, .31])
    m.C, m.HC = C, C
    B, A = m.bone, m.add
    B("head", None, C)
    hb = Ball(I, C, HR)
    m.hb = hb
    f = m.face
    f.update(look=(0, 0), blink=0, eyes="open", mouth="shut")
    fs = 1.0 if not G else .84
    mouth = curve2([(-.050 * fs, -.150 * fs), (-.025 * fs, -.172 * fs), (0, -.154 * fs), (.025 * fs, -.172 * fs), (.050 * fs, -.150 * fs)])

    def ink(P, n=len):
        pt = Paint(len(P), INK, .55)
        pt.lay(.5 * np.clip(hsh(P, 5.0) * 1.4, 0, 1), INK2, .55)
        pt.lay(.35 * np.clip((P[:, 2] - C[2]) / .3, 0, 1) * np.clip(-P[:, 1] * 3 + .3, 0, 1), SHEEN, .6)  # a wet sheen on top
        return pt

    def body_paint(P):
        a, b = hb.ab(P)
        x = np.abs(a)
        pt = ink(P)
        front = np.clip((-(P[:, 1] - C[1])) / .05, 0, 1)
        pt.lay(front * edge(ell2(a, b, 0, -.03 * fs, .30 * fs, .215 * fs), .03), PAPER, .12)  # the paper-white face
        pt.lay(front * .8 * edge(ell2(x, b, .215 * fs, -.085 * fs, .060 * fs, .040 * fs), .03), PINK, .12)
        for sx in (-1, 1):  # two small extra eyes above, like a spider's
            pt.lay(front * edge(ell2(a, b, sx * .085 * fs, .165 * fs, .022 * fs, .022 * fs), .012), "#141018", .6)
        if f["mouth"] == "open":
            d = np.maximum(ell2(a, b, 0, -.178 * fs, .046 * fs, .046 * fs), b + .150 * fs)
            pt.lay(front * edge(d), "#5b2a1e", .12)
            pt.lay(front * edge(np.maximum(ell2(a, b, 0, -.208 * fs, .028 * fs, .020 * fs), d)), "#f08a96", .12)
        else:
            pt.lay(front * edge(line2(a, b, mouth) - .008 * fs), "#3a2a3a", .12)
        return pt.c

    def abd_paint(P):
        pt = ink(P)
        if G:  # a scroll of pale writing: a spiral on each flank and a line of script along the back
            q = P - AC
            for sx in (-1, 1):
                u, v = q[:, 1] - .02, q[:, 2] - .02
                r = np.hypot(u, v)
                th = np.arctan2(v, u)
                sp = np.abs(((r - .028 * (th / tau)) / .085) % 1.0 - .5) * .085
                pt.lay(np.clip(sx * q[:, 0] / .05, 0, 1) * edge(sp - .011, .008) * np.clip((.25 - r) / .03, 0, 1), PAPER, .3)
        return pt.c
    A("head", lambda P: ellipsoid(P, C, HR, I), body_paint, k=.03)
    if not G:
        AC = C + np.array([0, .06, HR[2] * .80])
        B("abd", "head", AC)
        # the drip: a curl of ink standing on top, like the tip of a drop
        pts = [AC + np.array([0, 0, -.04]), AC + np.array([0, .03, .16]), AC + np.array([0, .10, .25]), AC + np.array([0, .17, .23])]
        A("abd", lambda P: tube(P, pts, [.15, .085, .05, .022], .02), lambda P: ink(P).c, k=.09)
        B("quill", "abd", pts[2])
    else:
        AC = C + np.array([0, .58, .22])
        AR = np.array([.36, .42, .40])
        B("abd", "head", C + np.array([0, .20, .02]))
        A("abd", lambda P: ellipsoid(P, C + [0, .22, .04], (.15, .16, .14), I), lambda P: ink(P).c, k=.06)  # the waist
        A("abd", lambda P: ellipsoid(P, AC, AR, Frame(AC * 0, rot(pitch=-.35))) if False else ellipsoid(P, AC, AR, I), abd_paint, k=.07)
        A("abd", lambda P: cone(P, AC + [0, .30, .22], AC + [0, .52, .40], .16, .03), lambda P: ink(P).c, k=.10)  # a drop-tip at the back
        q0 = AC + np.array([0, .04, AR[2] * .90])
        B("quill", "abd", q0)
        q1, q2 = q0 + np.array([0, .10, .34]), q0 + np.array([0, .30, .66])
        A("quill", lambda P: tube(P, [q0 - [0, 0, .05], q1, q2], [.022, .017, .010], .005), flat("#e9dcc0", .3), k=.02)  # the shaft
        qf = Frame((q1 + q2) / 2 + np.array([0, .02, .03]), rot(pitch=-.55))
        A("quill", lambda P: ellipsoid(P, (0, 0, 0), (.034, .14, .30), qf), flat(QUILL, .18), k=.015)  # the feather's vane
    m.AC = AC
    es = (.150, .02, .080, .098) if not G else (.128, .018, .070, .086)
    for s in (-1, 1):
        _eye(m, hb, s, es[0], es[1], es[2], es[3], PAPER)
    m.legs = {}
    for s, i in SIDES:
        a = ANG[i]
        d = np.array([s * math.cos(a), math.sin(a), 0.0])
        if not G:  # stubby legs
            hip = C + d * HR[:2].mean() * .78 + [0, 0, -.16]
            knee = hip + d * .17 + [0, 0, .04]
            foot = np.array([*(hip + d * .30)[:2], .045])
            r0, r1, r2 = .075, .062, .050
        else:  # long legs with knees high above the back
            hip = C + d * .24 + [0, .10, -.10]
            ln = (.50, .44, .46, .52)[i]
            knee = hip + d * ln * .62 + [0, 0, (.52, .44, .46, .56)[i]]
            foot = np.array([*(hip + d * ln * 1.42)[:2], .040])
            r0, r1, r2 = .066, .054, .038
        B(f"u{s}{i}", "head", hip)
        B(f"l{s}{i}", f"u{s}{i}", knee)
        A(f"u{s}{i}", lambda P, hip=hip, knee=knee, r0=r0, r1=r1: cone(P, hip, knee, r0, r1), lambda P: ink(P).c, k=.05)
        A(f"l{s}{i}", lambda P, knee=knee, foot=foot, r1=r1, r2=r2: cone(P, knee, foot, r1, r2), lambda P: ink(P).c, k=.04)
        if G and i == 0:  # a gold pen nib on each front foot
            A(f"l{s}{i}", lambda P, knee=knee, foot=foot: cone(P, foot + (knee - foot) * .22, foot + (foot - knee) * .04, .052, .008), flat(GOLD, .7), k=.008)
        else:
            A(f"l{s}{i}", lambda P, foot=foot, r2=r2: ellipsoid(P, foot, (r2 * 1.15, r2 * 1.15, r2 * .95), I), flat(INK2, .5), k=.02)
        m.legs[(s, i)] = (hip, knee, foot, d)
    ext = 1.35 if G else .95
    lo = np.array([-ext, C[1] - ext, -.03])
    hi = np.array([ext, C[1] + (1.5 if G else .95), 2.0 if G else 1.25])
    m.box = (lo, hi)
    m.build(m.box, h=.010, cache=cache)
    m.floor = float(m.V[:, 2].min())
    m.mid_y = 0.0 if not G else .10
    return m


def pose(m, p=None):
    p = p or {}
    g = p.get
    x, y, z, yaw, pitch, roll = g("root", (0, 0, 0, 0, 0, 0))
    R = R3(yaw, pitch, roll)
    pv = m.C
    t = np.array([x, y, z]) + pv - R @ pv
    G = {"head": (R, t)}
    ap, asw = g("abd", (0, 0))
    Ra = R @ R3(asw, -ap, 0)
    J = m.bones["abd"][1]
    ta = R @ J + t - Ra @ J
    G["abd"] = (Ra, ta)
    qs, qb = g("quill", (0, 0))
    Rq = Ra @ R3(0, qb, qs)
    J = m.bones["quill"][1]
    G["quill"] = (Rq, Ra @ J + ta - Rq @ J)
    up = np.array([0, 0, 1.0])
    for (s, i), (hip, knee, foot, d) in m.legs.items():
        sw, lf, bd = g("legs", {}).get((s, i), (0, 0, 0))
        ax = np.cross(d, up)
        Ru = R @ about(up, -s * sw) @ about(ax, lf)
        tu = R @ hip + t - Ru @ hip
        G[f"u{s}{i}"] = (Ru, tu)
        Rl = Ru @ about(ax, -bd)
        G[f"l{s}{i}"] = (Rl, Ru @ knee + tu - Rl @ knee)
    m.face.update(look=g("look", (0, 0)), blink=g("blink", 0), eyes=g("eyes", "open"), mouth=g("mouth", "shut"))
    V, A = m.skin(G)
    m.G = G
    m.dz = 0.0
    if g("ground", True):
        m.dz = float(m.floor - V[:, 2].min())
        V[:, 2] += m.dz
    return V, A
