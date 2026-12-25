"""Chimeling (130) and Chimecaller (131): wind chimes, and they float. Chimeling is a little glass wind bell: a round
dome with a face, a bead for a clapper on a cord and a paper strip that catches the wind. Chimecaller, grown, is a
different thing in outline: a wide lacquered roof with upturned corners over a small round head, and a ring of five
long brass tubes hanging round a wooden striker and a paper sail.

Rig: "head" is the root; "clap" the hanging cord (bead / striker); "strip" the paper below it (child of clap);
"t0".."t4" the tubes (Chimecaller). They hover: the sculpt is built above the floor.
pose(m, p) keys: root (x, y, z, yaw, pitch, roll); clap (side, fore) swing of the cord; strip (side, fore) extra swing
  of the paper; tubes {j: (side, fore)}; if clap / strip / tubes are left out they hang plumb, trailing the body's
  lean; settle (0 = it floats where root puts it .. 1 = lowest point on the floor; ground=True is settle 1);
  face: look, blink, eyes, mouth."""
import math
import numpy as np
from model import *
from seal import _eye, R3, hsh

GLASS, GLASS2, WAVE, PINK, CORD, PAPER, RED, ROOF, ROOF2, GOLD, BRASS, WOODC = "#a9e2ea", "#7fcfdc", "#ffffff", "#f6a6b8", "#c9584a", "#fbf3df", "#e0604e", "#2f8f96", "#1f6e78", "#efc65a", "#e3c878", "#b98a58"
KINDS = {
    "chimeling": dict(grown=False, scale=1.18, fur=None),
    "chimecaller": dict(grown=True, scale=.90, fur=None),
}
GAIT = "float"
tau = math.tau


def build(kind="chimeling", cache=None):
    K = KINDS[kind]
    m = Model(kind)
    m.kind, m.K = kind, K
    I = Frame()
    G = K["grown"]
    C = np.array([0, 0, 1.02]) if not G else np.array([0, 0, 1.42])
    HR = np.array([.40, .38, .36]) if not G else np.array([.31, .30, .29])
    m.C, m.HC = C, C
    B, A = m.bone, m.add
    B("head", None, C)
    hb = Ball(I, C, HR)
    m.hb = hb
    f = m.face
    f.update(look=(0, 0), blink=0, eyes="open", mouth="shut")
    fs = 1.0 if not G else .80
    mouth = curve2([(-.050 * fs, -.130 * fs), (-.025 * fs, -.152 * fs), (0, -.134 * fs), (.025 * fs, -.152 * fs), (.050 * fs, -.130 * fs)])

    def glass(P):
        a, b = hb.ab(P)
        x = np.abs(a)
        pt = Paint(len(P), GLASS, .75)
        pt.lay(.6 * np.clip((C[2] - P[:, 2]) / HR[2], 0, 1), GLASS2, .75)
        ang = np.arctan2(P[:, 0], -P[:, 1])
        back = np.clip((P[:, 1] - C[1]) / .08 + .6, 0, 1)
        wv = np.abs(P[:, 2] - (C[2] - HR[2] * .40) - .035 * np.sin(ang * 5)) - .022
        pt.lay(back * edge(wv, .012), WAVE, .6)  # a painted wave round the back, as on a glass wind bell
        front = np.clip((-(P[:, 1] - C[1])) / .05, 0, 1)
        pt.lay(front * .85 * edge(ell2(x, b, .235 * fs, -.065 * fs, .062 * fs, .040 * fs), .03), PINK, .5)
        if f["mouth"] == "open":
            d = np.maximum(ell2(a, b, 0, -.158 * fs, .046 * fs, .046 * fs), b + .130 * fs)
            pt.lay(front * edge(d), "#5b2a1e", .3)
            pt.lay(front * edge(np.maximum(ell2(a, b, 0, -.188 * fs, .028 * fs, .020 * fs), d)), "#f08a96", .3)
        else:
            pt.lay(front * edge(line2(a, b, mouth) - .008 * fs), "#3f5a68", .3)
        return pt.c
    A("head", lambda P: ellipsoid(P, C, HR, I), glass, k=.03)
    m.tubes = []
    if not G:
        # the bell's open mouth: a flared rim, and a loop of cord on top
        A("head", lambda P: np.maximum(cone(P, C + [0, 0, -HR[2] * .55], C + [0, 0, -HR[2] * 1.02], .33, .30), -(P[:, 2] - (C[2] - HR[2] * 1.04))), lambda P: Paint(len(P), GLASS2, .75).c, k=.06)
        top = C + np.array([0, 0, HR[2] * .96])
        A("head", lambda P: tube(P, [top + [-.05, 0, -.02], top + [-.05, 0, .07], top + [0, 0, .11], top + [.05, 0, .07], top + [.05, 0, -.02]], [.020] * 5, .01), flat(CORD, .3), k=.015)
        c0 = C + np.array([0, 0, -HR[2] * .70])
        B("clap", "head", c0)
        bead = c0 + np.array([0, 0, -.30])
        A("clap", lambda P: cone(P, c0 + [0, 0, .10], bead, .013, .013), flat(CORD, .3), k=.01)
        A("clap", lambda P: ellipsoid(P, bead, (.062, .062, .062), I), flat("#ffd97a", .7), k=.012)
        s0 = bead + np.array([0, 0, -.06])
        B("strip", "clap", s0)
        s1 = s0 + np.array([0, 0, -.30])
        A("strip", lambda P: cone(P, bead, s0 + [0, 0, -.02], .010, .010), flat(CORD, .3), k=.01)

        def strip_paint(P):
            pt = Paint(len(P), PAPER, .12)
            pt.lay(edge(ell2(P[:, 0], P[:, 2], 0, s1[2] + .07, .030, .030), .01), RED, .15)  # a red seal on the paper
            return pt.c
        A("strip", lambda P: box(P, (s0 + s1) / 2 + [0, 0, -.01], (.070, .008, .15), I) - .006, strip_paint, k=.006)
        low = s1[2] - .17
    else:
        # the roof: a wide lacquered cap with four upturned corners and a gold knob
        rc = C + np.array([0, 0, HR[2] * .62])

        def roof(P):
            q = P - rc
            r = np.hypot(q[:, 0], q[:, 1])
            ang = np.arctan2(q[:, 0], -q[:, 1])
            R0 = .62 + .10 * np.cos(ang * 4) ** 8  # four corners reach out
            zc = .30 * (1 - np.clip(r / R0, 0, 1)) ** 1.6 + .13 * np.clip((r - .34) / .30, 0, 1) ** 2 * (.4 + np.cos(ang * 4) ** 8)  # sweeps down, then the corners curl up
            return np.maximum(np.abs(q[:, 2] - zc) - .040, r - R0) * .6

        def roof_paint(P):
            q = P - rc
            r = np.hypot(q[:, 0], q[:, 1])
            ang = np.arctan2(q[:, 0], -q[:, 1])
            pt = Paint(len(P), ROOF, .55)
            pt.lay(.6 * (np.sin(ang * 16) > .55), ROOF2, .55)  # the roof's tile ridges
            pt.lay(np.clip((r - (.55 + .10 * np.cos(ang * 4) ** 8)) / .02, 0, 1), GOLD, .7)  # a gold rim
            return pt.c
        A("head", roof, roof_paint, k=.02)
        A("head", lambda P: ellipsoid(P, rc + [0, 0, .34], (.075, .075, .085), I), flat(GOLD, .75), k=.02)
        c0 = C + np.array([0, 0, -HR[2] * .92])
        B("clap", "head", c0)
        disc = c0 + np.array([0, 0, -.36])
        A("clap", lambda P: cone(P, c0 + [0, 0, .06], disc, .013, .013), flat(CORD, .3), k=.01)
        A("clap", lambda P: ellipsoid(P, disc, (.105, .105, .045), I), flat(WOODC, .25), k=.012)  # the wooden striker
        s0 = disc + np.array([0, 0, -.05])
        B("strip", "clap", s0)
        s1 = s0 + np.array([0, 0, -.42])
        A("strip", lambda P: cone(P, disc, s0 + [0, 0, -.14], .010, .010), flat(CORD, .3), k=.01)

        def sail_paint(P):
            pt = Paint(len(P), PAPER, .12)
            pt.lay(edge(ell2(P[:, 0], P[:, 2], 0, s1[2] + .10, .040, .040), .01), RED, .15)
            return pt.c
        A("strip", lambda P: np.maximum(box(P, (s0 + s1) / 2 + [0, 0, -.08], (.11, .008, .15), I) - .006, (np.abs(P[:, 0]) + (s1[2] - .02 - P[:, 2]) * -1.0 - .26) * .7), sail_paint, k=.006)
        for j in range(5):  # five brass tubes of different lengths, hung in a ring from under the roof
            a = .95 + j * (tau - 1.9) / 4  # none hangs in front of the face
            d = np.array([math.sin(a), -math.cos(a), 0])
            h0 = rc + d * .47 + [0, 0, .02]
            ln = (.62, .78, .70, .86, .66)[j]
            B(f"t{j}", "head", h0)
            A(f"t{j}", lambda P, h0=h0: cone(P, h0 + [0, 0, .05], h0 + [0, 0, -.12], .009, .009), flat(CORD, .3), k=.008)
            A(f"t{j}", lambda P, h0=h0, ln=ln: cone(P, h0 + [0, 0, -.11], h0 + [0, 0, -.11 - ln], .052, .052), flat(BRASS, .8), k=.006)
            m.tubes.append((h0, ln))
        low = min(s1[2] - .25, min(h[2] - .11 - ln for h, ln in m.tubes))
    es = (.165, .035, .084, .102) if not G else (.135, .03, .068, .084)
    for s in (-1, 1):
        _eye(m, hb, s, es[0], es[1], es[2], es[3], GLASS)
    ext = .80 if not G else 1.0
    lo = np.array([-ext, -ext, low - .06])
    hi = np.array([ext, ext, C[2] + HR[2] + (.30 if not G else .75)])
    m.box = (lo, hi)
    m.build(m.box, h=.010, cache=cache)
    m.floor = -.02
    m.mid_y = 0.0
    return m


def pose(m, p=None):
    p = p or {}
    g = p.get
    x, y, z, yaw, pitch, roll = g("root", (0, 0, 0, 0, 0, 0))
    R = R3(yaw, pitch, roll)
    pv = m.C
    t = np.array([x, y, z]) + pv - R @ pv
    G = {"head": (R, t)}
    st = g("settle", 0.0)
    hang = (-.85 * roll, .85 * pitch)  # hanging things stay nearly plumb when the body leans
    cs, cf = g("clap", hang)
    Rc = R @ R3(0, cf, cs)
    J = m.bones["clap"][1]
    tc = R @ J + t - Rc @ J
    G["clap"] = (Rc, tc)
    ss, sf = g("strip", (.5 * cs, .5 * cf))
    Rs = Rc @ R3(0, sf, ss)
    J = m.bones["strip"][1]
    G["strip"] = (Rs, Rc @ J + tc - Rs @ J)
    for j, (h0, ln) in enumerate(m.tubes):
        a, b = g("tubes", {}).get(j, hang)
        Rt = R @ R3(0, b, a)
        G[f"t{j}"] = (Rt, R @ h0 + t - Rt @ h0)
    m.face.update(look=g("look", (0, 0)), blink=g("blink", 0), eyes=g("eyes", "open"), mouth=g("mouth", "shut"))
    V, A = m.skin(G)
    m.G = G
    m.dz = 0.0
    settle = 1.0 if g("ground", False) else st
    if settle:
        m.dz = float(m.floor - V[:, 2].min()) * settle
        V[:, 2] += m.dz
    return V, A
