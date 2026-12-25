"""Starmite (126) and Wishburst (127): a little puffy five-pointed star that floats, and the wishing star it grows into,
with pale shining tips and three tiny stars circling it. Satin gold like a soft toy star: warm in the middle, paler to
the points, a fine sparkle. The face is in the middle; the two side points are its arms, the two lower ones its feet.

Rig: "head" is the whole body (root); each point bends where it joins the body ("pt0" top, then clockwise from the
front: pt1 its left arm, pt2 left foot, pt3 right foot, pt4 right arm); Wishburst's little stars are "orb0".."orb2".
pose(m, p) keys: tail (sway, bend) for Wishburst's comet tail; root (x, y, z, yaw, pitch, roll) - roll is the cartwheel turn; pts {i: (fold, wag)} fold = towards the
  viewer, wag = swing in the star's own plane; orbs (phase 0..1 round the ring, radius scale, lift); settle (0 = it
  floats where root puts it .. 1 = lowest point on the floor; ground=True is settle 1); face: look, blink, eyes, mouth."""
import math
import numpy as np
from model import *
from seal import _eye, R3, hsh

GOLD, CORE, TIP, PINK = "#ffd257", "#ffbf3f", "#fff0b4", "#f59aa6"
KINDS = {
    "starmite": dict(tip=.62, core=(.34, .24, .34), fat=.19, orbs=0, pale=0.0, scale=1.25, fur=None),
    "wishburst": dict(tip=.66, core=(.44, .30, .44), fat=.20, orbs=3, pale=1.0, scale=1.0, fur=None),
}
GAIT = "float"
ANG = [math.pi / 2 - i * math.tau / 5 for i in range(5)]  # top, then round by its left (+x)
tau = math.tau


def sparkle(pt, P, amt=1.0):
    fine = hsh(P, 120.0) * hsh(P[:, [1, 2, 0]], 151.0)
    pt.lay(amt * .55 * np.clip((fine - .45) / .2, 0, 1), "#fffbe6")
    pt.c[:, :3] *= (1 + .04 * hsh(P, 9.0))[:, None]
    return pt


def build(kind="starmite", cache=None):
    K = KINDS[kind]
    m = Model(kind)
    m.kind, m.K = kind, K
    I = Frame()
    Rt, CRr, fat = K["tip"], np.array(K["core"]), K["fat"]
    C = np.array([0, 0, Rt * .81 + .42 + (.24 if K["pale"] else 0)])  # it hovers well clear of the ground
    m.C, m.HC = C, C
    B, A = m.bone, m.add
    B("head", None, C)
    dirs = [np.array([math.cos(a), 0, math.sin(a)]) for a in ANG]
    m.dirs, m.joints = dirs, [C + d * CRr[0] * .62 for d in dirs]
    hb = Ball(I, C, CRr)
    m.hb = hb
    f = m.face
    f.update(look=(0, 0), blink=0, eyes="open", mouth="shut")
    mouth = curve2([(-.050, -.150), (-.025, -.172), (0, -.154), (.025, -.172), (.050, -.150)])

    def base(P):
        r = np.hypot(P[:, 0] - C[0], P[:, 2] - C[2]) / Rt
        pt = Paint(len(P), CORE, .30)
        pt.lay(np.clip((r - .15) / .5, 0, 1), GOLD)
        pt.lay(np.clip((r - .62) / .38, 0, 1) * (.55 + .45 * K["pale"]), TIP if not K["pale"] else "#fffbea")
        return sparkle(pt, P)

    def body_paint(P):
        a, b = hb.ab(P)
        x = np.abs(a)
        pt = base(P)
        front = np.clip((C[1] - P[:, 1]) / .05, 0, 1)
        pt.lay(front * .80 * edge(ell2(x, b, .285, -.085, .075, .048), .035), PINK)
        if f["mouth"] == "open":
            d = np.maximum(ell2(a, b, 0, -.178, .050, .050), b + .150)
            pt.lay(front * edge(d), "#7b2f3c")
            pt.lay(front * edge(np.maximum(ell2(a, b, 0, -.212, .030, .022), d)), "#f08a96")
        else:
            pt.lay(front * edge(line2(a, b, mouth) - .009), "#8a4a2a")
        return pt.c
    A("head", lambda P: ellipsoid(P, C, CRr, I), body_paint, k=.10)
    for i, d in enumerate(dirs):
        B(f"pt{i}", "head", m.joints[i])
        A(f"pt{i}", lambda P, d=d: cone(P, C + d * CRr[0] * .35, C + d * (Rt - .07), fat, .07), lambda P: base(P).c, k=.09)
    for s in (-1, 1):
        _eye(m, hb, s, .165, .035, .088, .108, GOLD)
    m.tails = []
    if K["pale"]:  # the wishing star: a ring of long thin rays behind it (a sunburst), and a comet's tail of three ribbons
        for j in range(10):
            a = math.pi / 2 + (j + .5) * tau / 10
            d = np.array([math.cos(a), 0, math.sin(a)])
            ln = Rt * (1.28 if j % 2 else 1.05)
            A("head", lambda P, d=d, ln=ln: cone(P, C + d * .2 + [0, .10, 0], C + d * ln + [0, .12, 0], .11, .02), flat("#fff6d2", .5), k=.04)
        t0 = C + np.array([-.20, .16, .22])
        B("tail", "head", t0)
        for j, (col, w) in enumerate((("#ffd0e0", .13), ("#fff3b0", .16), ("#bfe6ff", .12))):
            sw = (j - 1) * .55
            pts = [t0 + np.array([-(.32 * q) * math.cos(.75 + sw) - .10 * q * q * (j - 1), .05 * q, (.32 * q) * math.sin(.75 + sw) + .05 * math.sin(q * 2.2 + j)]) for q in np.linspace(0, 2.5, 8)]
            A("tail", lambda P, pts=pts, w=w: tube(P, pts, list(w * np.linspace(1, .12, 8)), .02, (1, .5, 1)), flat(col, .45), k=.05)
            m.tails.append(pts[-1])
    m.orbs = []
    for j in range(K["orbs"]):  # the little stars that circle it
        oc = C + np.array([(j - 1) * .5, .0, Rt + .25])
        B(f"orb{j}", "head", oc)
        col = ("#fff6c8", "#ffe07a", "#ffd0dc")[j]
        r = (.15, .12, .10)[j]
        A(f"orb{j}", lambda P, oc=oc, r=r: ellipsoid(P, oc, (r * .55, r * .42, r * .55), I), flat(col, .45), k=.02)
        for a in ANG:
            dd = np.array([math.cos(a), 0, math.sin(a)])
            A(f"orb{j}", lambda P, oc=oc, dd=dd, r=r: cone(P, oc + dd * r * .2, oc + dd * r, r * .36, r * .12), flat(col, .45), k=.03)
        m.orbs.append(oc)
    lo = np.array([-Rt - (1.35 if K["pale"] else .75), -.75, -.03])
    hi = np.array([Rt + .75, .75, C[2] + Rt + (1.0 if K["pale"] else .55)])
    m.box = (lo, hi)
    m.build(m.box, h=.010, cache=cache)
    m.floor = 0.0
    m.rest_low = float(m.V[:, 2].min())
    m.mid_y = 0.0
    return m


def pose(m, p=None):
    p = p or {}
    g = p.get
    x, y, z, yaw, pitch, roll = g("root", (0, 0, 0, 0, 0, 0))
    C = m.C
    R = R3(yaw, pitch, roll)
    t = np.array([x, y, z]) + C - R @ C
    G = {"head": (R, t)}
    pts = g("pts", {})
    for i, d in enumerate(m.dirs):
        fold, wag = pts.get(i, (0, 0))
        perp = np.array([d[2], 0, -d[0]])
        Rl = about(perp, -fold) @ about(np.array([0, 1.0, 0]), wag)
        Rp = R @ Rl
        J = m.joints[i]
        G[f"pt{i}"] = (Rp, R @ J + t - Rp @ J)
    if "tail" in m.bones:  # the comet's tail streams behind: sway turns it in the star's plane, bend towards the viewer
        sway, bend = g("tail", (-.9 * roll - .5 * g("settle", 0.0), .7 * pitch))  # left alone, the tail trails after the body's lean
        Rtl = R @ about(np.array([0, 1.0, 0]), sway) @ about(np.array([1.0, 0, 0]), bend)
        J = m.bones["tail"][1]
        G["tail"] = (Rtl, R @ J + t - Rtl @ J)
    ph, rk, lift = g("orbs", (0, 1, 0))
    Cw = R @ C + t
    for j, oc in enumerate(m.orbs):
        a = tau * (ph + j / 3)
        rr = (m.K["tip"] + .40) * rk
        off = np.array([rr * math.cos(a), rr * .55 * math.sin(a), .16 * math.sin(a) + .10 + lift + .12 * math.cos(a * 2 + j)])
        Ro = R3(0, 0, a * 2 + j)
        G[f"orb{j}"] = (Ro, Cw + off - Ro @ oc)
    m.face.update(look=g("look", (0, 0)), blink=g("blink", 0), eyes=g("eyes", "open"), mouth=g("mouth", "shut"))
    V, A = m.skin(G)
    m.G = G
    m.dz = 0.0
    settle = 1.0 if g("ground", False) else g("settle", 0.0)  # 0 hovering .. 1 lowest point on the floor
    if settle:
        m.dz = float(m.floor - V[:, 2].min()) * settle
        V[:, 2] += m.dz
    return V, A
