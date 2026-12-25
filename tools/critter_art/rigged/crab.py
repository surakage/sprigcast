"""Dewclaw (67), Shellskip (68) and Beaconclaw (69): a tiny hermit crab that carries an acorn cup full of dew instead
of a shell, the crab that wears a chipped teacup, and the big one whose shell is a working lighthouse. One critter
growing up: the same round coral body and pale belly, the same face with pink cheeks, the same two claws and four
little legs; only its home gets grander.

A rig of its own: body, shell (the home on its back), arm-1/arm1 with nip-1/nip1 (the claw's moving finger), and four
legs leg(s)(k) (k 0 front, 1 back), each one stiff piece swinging at the hip, as a crab's do.
pose(m, p) keys: root (x, y, z, yaw, pitch, roll) about the middle of the body; shell (yaw, pitch, roll) on the body;
  claws {s: (raise, swing, open)}; legs {(s, k): (swing, lift)}; ground (stand on the lowest point, default True);
  lamp 0..1 (Beaconclaw's light); look, blink, eyes, mouth."""
import math
import numpy as np
from model import *
from seal import _eye, R3, hsh, SHAPES

PINK, SHELL, SHELL2, PALE = "#ffb3b0", "#f0694a", "#d94f38", "#ffe1cf"
KINDS = {
    # a round baby with four legs and two small claws; a wide flat crab with points at its sides, eyes on stalks, six
    # legs and one big claw; a broad spiked crab, deep red, with eight banded legs and two great dark-tipped claws
    "dewclaw": dict(h=(.30, .25, .21), home="acorn", claws={-1: .78, 1: .78}, legs=4, stalk=0, points=0, spikes=0, col=("#f58a5e", "#e06e44", "#ffe6d2"), tip="#ffd9c4",
                    scale=1.55, face=1.25, fur=None, grain=(85, .22)),
    "shellskip": dict(h=(.45, .27, .185), home="cup", claws={-1: 1.40, 1: .80}, legs=6, stalk=1, points=1, spikes=0, spots=1, col=("#ee5a45", "#cf4232", "#ffe1cf"), tip="#ffd0b8",
                      scale=1.22, face=.80, fur=None, grain=(85, .22)),
    "beaconclaw": dict(h=(.50, .34, .25), home="tower", claws={-1: 1.42, 1: 1.42}, legs=8, stalk=1, points=1, spikes=1, bands=1, col=("#c23a3c", "#9c2a30", "#f6e2c8"), tip="#5e2030",
                       scale=.96, face=.78, fur=None, grain=(85, .22)),
}
REST = {}


def build(kind="dewclaw", cache=None):
    K = KINDS[kind]
    m = Model(kind)
    m.kind, m.K = kind, K
    I = Frame()
    B, A = m.bone, m.add
    hx, hy, hz = K["h"]
    SHELL, SHELL2, PALE = K["col"]
    nl = K["legs"] // 2
    c = np.array([0, 0, hz + .06])
    m.c = c
    hb = Ball(I, c, np.array([hx, hy, hz]))
    m.HC, m.hb = c, hb
    fs = hx / .50 * K["face"]
    f = m.face
    f.update(look=(0, 0), blink=0, eyes="open", mouth="shut", lamp=1.0)
    smile = curve2([(-.080 * fs, -.165 * fs), (-.042 * fs, -.198 * fs), (0, -.207 * fs), (.042 * fs, -.198 * fs), (.080 * fs, -.165 * fs)])

    def crust(P, gloss=.20):
        pt = Paint(len(P), SHELL, gloss)
        pt.lay(np.clip((c[2] - .30 * hz - P[:, 2]) / (.30 * hz), 0, 1), PALE)
        pt.c[:, :3] *= (1 + .05 * hsh(P, 6.0))[:, None]
        pt.lay(edge(.80 - hsh(P + 1.7, 16.0), .04) * (P[:, 2] > c[2]) * .5, SHELL2)  # freckles on its back
        if K.get("spots"):  # pale spots across the carapace
            pt.lay(edge(.74 - hsh(P + 5.3, 5.5), .03) * (P[:, 2] > c[2] + .25 * hz) * .85, PALE)
        if K.get("bands"):  # dark bands on legs and arms
            pt.lay(edge(np.abs((np.abs(P[:, 0]) * 9.0) % 1 - .5) - .22, .03) * (np.abs(P[:, 0]) > hx * .95) * .55, SHELL2)
        return pt

    def body_paint(P):
        pt = crust(P)
        a, b = hb.ab(P)
        front = P[:, 1] < c[1]
        for s in (-1, 1):
            pt.lay(edge(ell2(a, b, s * .33 * fs, -.11 * fs, .080 * fs, .052 * fs), .03) * .9 * front, PINK)
        if f["mouth"] == "open":
            d = np.maximum(ell2(a, b, 0, -.215 * fs, .058 * fs, .060 * fs), b + .175 * fs)
            pt.lay(edge(d) * front, "#4a2430", .0)
            pt.lay(edge(np.maximum(ell2(a, b, 0, -.255 * fs, .034 * fs, .024 * fs), d)) * front, "#f08a96", .0)
        else:
            pt.lay(edge(line2(a, b, smile) - .0095 * fs, .004) * front, "#6e2418")
        return pt.c
    B("body", None, c)
    A("body", lambda P: ellipsoid(P, c, (hx, hy, hz), I), body_paint, k=.01)
    if K["points"]:  # the carapace runs out to a point at each side
        for s in (-1, 1):
            A("body", lambda P, s=s: cone(P, c + np.array([s * hx * .70, -.02, .02]), c + np.array([s * (hx + .13), -.05, .05]), hz * .62, .018), lambda P: crust(P).c, k=.05)
    if K["spikes"]:  # and a row of spikes along its front edge
        for s in (-1, 1):
            for j, an in enumerate((.55, .95, 1.30)):
                p0 = c + np.array([s * hx * .92 * math.sin(an), -hy * .92 * math.cos(an), .04])
                p1 = c + np.array([s * (hx + .085) * math.sin(an), -(hy + .085) * math.cos(an), .09])
                A("body", lambda P, p0=p0, p1=p1: cone(P, p0, p1, .055, .012), lambda P: Paint(len(P), PALE, .2).c, k=.02)

    # the home on its back
    SJ = c + np.array([0, .05, hz * .80])
    B("shell", "body", SJ)
    m.SJ = SJ
    home = K["home"]
    if home == "acorn":
        R = .30
        cc = SJ + np.array([0, .03, R * .78])

        def cup(P):
            q = P - cc
            r = np.linalg.norm(q * [1, 1, 1.12], axis=1)
            return np.maximum(np.abs(r - R) - .030, q[:, 2] - .02)

        def cup_paint(P):
            q = P - cc
            pt = Paint(len(P), "#b5894a", .06)
            ang = np.arctan2(q[:, 0], q[:, 1])
            v = (q[:, 2] + .5) * 9 + .5 * np.floor(ang / math.tau * 14 + .5) * 0
            sc = np.abs((v + .5 * (np.floor((ang / math.tau * 14)) % 2)) % 1 - .5)
            col = np.abs((ang / math.tau * 14) % 1 - .5)
            pt.lay(np.clip((np.maximum(sc, col) - .38) / .08, 0, 1) * .55 * (np.linalg.norm(q * [1, 1, 1.12], axis=1) > R), "#8a6232")  # the cup's scales
            pt.lay(np.clip((q[:, 2] + .03) / .03, 0, 1) * .8, "#e9cf9a")  # the pale rim
            return pt.c
        A("shell", cup, cup_paint, k=.006)
        A("shell", lambda P: ellipsoid(P, cc + np.array([0, 0, -.035]), (R - .012, R - .012, .030), I), lambda P: Paint(len(P), "#9fdcff", .7).lay(np.clip(.5 + (P[:, 0] - cc[0]) / .4, 0, 1) * .6, "#e6f7ff").c, k=.004)
        A("shell", lambda P: ellipsoid(P, cc + np.array([.20, -.19, .075]), (.040, .040, .055), I), flat("#bfe8ff", .7), k=.004)  # a dew drop on the rim
        m.top = cc[2] + .14
    elif home == "cup":
        R, Hc = .37, .44
        fr = Frame(SJ + np.array([0, .15, .04]), rot(pitch=-.42))

        def cup(P):
            q = fr.local(P)
            rr = np.hypot(q[:, 0], q[:, 1])
            prof = R * (1.0 - .42 * np.clip(q[:, 2] / Hc, 0, 1) ** 2.2)  # mouth down, narrowing to the foot on top
            wall = np.maximum(np.abs(rr - prof) - .024, np.maximum(-q[:, 2], q[:, 2] - Hc))
            lid = np.maximum(np.abs(q[:, 2] - Hc + .02) - .022, rr - prof)
            foot = np.maximum(np.abs(rr - R * .34) - .020, np.abs(q[:, 2] - Hc - .025) - .028)
            return np.minimum(np.minimum(wall, lid), foot)

        def china(P):
            q = fr.local(P)
            pt = Paint(len(P), "#f7f8fc", .55)
            ang = np.arctan2(q[:, 0], q[:, 1])
            pt.lay(edge(np.abs(q[:, 2] - .055 - .014 * np.sin(ang * 8)) - .020, .006), "#3a7fd0")
            u = (ang * 10 / math.tau) % 1 - .5
            pt.lay(edge(np.hypot(u * .22, q[:, 2] - .24) - .036, .006), "#3a7fd0")
            pt.lay(edge(np.abs(q[:, 2] - Hc + .03) - .010, .005), "#3a7fd0")
            return pt.c
        A("shell", cup, china, k=.004)
        hf = Frame(fr.to_world((0, R * .86, Hc * .52)), fr.R @ rot(roll=math.pi / 2))
        A("shell", lambda P: torus(P, np.zeros(3), .115, .030, hf, squash=(1, 1, 1.25)), flat("#f7f8fc", .55), k=.01)
        chip = fr.to_world((R * .62, -R * .78, .0))
        m.cut(lambda P: np.minimum(ellipsoid(P, chip, (.075, .075, .085), I), ellipsoid(P, chip + np.array([.07, .03, .0]), (.05, .06, .11), I)), k=.004)
        m.top = float(fr.to_world((0, 0, Hc + .06))[2]) + .06
    else:
        Ht = .78
        base = SJ + np.array([0, .09, -.06])
        A("shell", lambda P: cone(P, base, base + np.array([0, 0, Ht]), .250, .170), lambda P: Paint(len(P), "#f6f3ee", .18).lay(np.clip((np.abs(((P[:, 2] - base[2]) / Ht * 2.5 + .25) % 1 - .5) - .25) / .02 + .5, 0, 1), "#d9382f").c, k=.004)
        gal = base + np.array([0, 0, Ht + .02])
        A("shell", lambda P: np.maximum(np.hypot(P[:, 0] - gal[0], P[:, 1] - gal[1]) - .235, np.abs(P[:, 2] - gal[2]) - .028) - .008, flat("#4a4f66", .2), k=.004)
        lamp = gal + np.array([0, 0, .15])

        def lamp_paint(P):
            pt = Paint(len(P), "#ffe27a", .5)
            ang = np.arctan2(P[:, 0] - lamp[0], P[:, 1] - lamp[1])
            pt.lay(edge(np.abs((ang / math.tau * 6) % 1 - .5) * .9 - .06, .01), "#4a4f66", .2)
            pt.lay((1 - f["lamp"]) * .55 * (np.abs((ang / math.tau * 6) % 1 - .5) * .9 > .07).astype(F), "#b39a5a")
            return pt.c
        A("shell", lambda P: np.maximum(np.hypot(P[:, 0] - lamp[0], P[:, 1] - lamp[1]) - .135, np.abs(P[:, 2] - lamp[2]) - .125) - .006, lamp_paint, k=.004)
        roof = lamp + np.array([0, 0, .13])
        A("shell", lambda P: np.maximum(cone(P, roof + np.array([0, 0, -.10]), roof + np.array([0, 0, .20]), .215, .012), roof[2] - P[:, 2]), flat("#d9382f", .25), k=.004)
        A("shell", lambda P: ellipsoid(P, roof + np.array([0, 0, .21]), (.036, .036, .036), I), flat("#4a4f66", .3), k=.004)
        # a little door
        m.top = float(roof[2] + .26)

    # two claws
    m.arms, m.nips = {}, {}
    TIP = K["tip"]
    for s in (-1, 1):
        ck = K["claws"][s]
        sh = c + np.array([s * hx * .80, -hy * .45, -.10 * hz])
        el = sh + np.array([s * .17 * ck, -.10, .02])
        cl_ = el + np.array([s * .05 * ck, -.14 * ck, .08 * ck])
        B(f"arm{s}", "body", sh)
        A(f"arm{s}", lambda P, sh=sh, el=el, cl_=cl_: tube(P, [sh, el, cl_], [.055, .050, .050]), lambda P: crust(P).c, k=.03)
        crs = np.array([.115, .135, .105]) * ck

        def claw_paint(P, cl_=cl_, ck=ck):
            pt = crust(P, .25)
            pt.c[:, :3] = hexc(SHELL)
            pt.lay(np.clip((cl_[1] - .05 * ck - P[:, 1]) / (.10 * ck), 0, 1) * .80, TIP)  # the tips
            return pt.c
        up = cl_ + np.array([0, -.03 * ck, .035 * ck])
        A(f"arm{s}", lambda P, up=up, crs=crs, ck=ck: np.maximum(ellipsoid(P, up, crs, I), -(P[:, 2] - up[2] + .028 * ck) + np.clip(up[1] - .01 - P[:, 1], -9, 0) * 9), claw_paint, k=.02)
        hinge = cl_ + np.array([0, .05 * ck, -.02 * ck])
        B(f"nip{s}", f"arm{s}", hinge)
        lo = cl_ + np.array([0, -.03 * ck, -.045 * ck])
        A(f"nip{s}", lambda P, lo=lo, crs=crs, ck=ck: np.maximum(ellipsoid(P, lo, crs * [.80, .92, .55], I), (P[:, 2] - lo[2] - .022 * ck)), claw_paint, k=.004)
        m.arms[s], m.nips[s] = sh, hinge
    # four legs, each one stiff piece
    m.hips = {}
    for s in (-1, 1):
        for k in range(nl):
            y0, out = -.06 + (.21 + .05 * nl) * k / (nl - 1), .26 - .02 * k + .03 * (nl - 2)
            hip = c + np.array([s * hx * .78, y0 + hy * .15, -.45 * hz])
            knee = hip + np.array([s * out * .75, .02 + .04 * k, .02])
            toe = np.array([hip[0] + s * out, hip[1] + .03 + .06 * k, .012])
            B(f"leg{s}{k}", "body", hip)
            A(f"leg{s}{k}", lambda P, hip=hip, knee=knee, toe=toe: tube(P, [hip, knee, toe], [.060, .052, .030]), lambda P: Paint(len(P), crust(P).c[:, :3], .20).lay(np.clip((.10 - P[:, 2]) / .10, 0, 1) * .8, TIP).c, k=.02)
            m.hips[(s, k)] = hip
    m.sc.short.append((hb.at(0, -.05 * fs), .40 * fs))
    ck = max(K["claws"].values())
    for s in (-1, 1):
        if K["stalk"]:  # eyes on stalks, as a grown crab's are
            er = .118 + .012 * K["spikes"]
            ec = c + np.array([s * (.135 + .03 * K["spikes"]), -hy * .62, hz + .17])
            A("body", lambda P, s=s, ec=ec: tube(P, [c + np.array([s * .12, -hy * .55, hz * .55]), ec], [.050, .045]), lambda P: crust(P).c, k=.03)
            A("body", lambda P, ec=ec, er=er: np.linalg.norm(P - ec, axis=1) - er, lambda P: crust(P).c, k=.02)
    for s in (-1, 1):
        if K["stalk"]:
            er = .118 + .012 * K["spikes"]
            ec = c + np.array([s * (.135 + .03 * K["spikes"]), -hy * .62, hz + .17])
            _eye(m, Ball(I, ec, np.array([er, er, er])), s, 0.0, 0.0, er * .80, er * .98, SHELL)
        else:
            _eye(m, hb, s, .200 * fs, .070 * fs, .112 * fs, .140 * fs, SHELL)
    wx = hx + .60 * ck + .14
    m.box = (np.array([-wx, -hy - .45 * ck - .14, -.03]), np.array([wx, hy + .62, m.top + .06]))
    m.build(m.box, h=.010, cache=cache)
    # stiff pieces: the body with its face, the home and each leg belong wholly to their own bone
    names = list(m.bones)
    ops = [(fn, tag) for (kind_, fn, _p, _k, _s), tag in zip(m.sc.ops, m.tags) if kind_ == "add"]
    own = np.argmin(np.stack([fn(m.V) for fn, _t in ops], 1), axis=1)
    W = m.W.copy()
    for q, (_fn, tag) in enumerate(ops):
        nm = tag if isinstance(tag, str) else "body"
        if q >= len(ops) - 2:
            nm = "body"  # the eyes
        if nm in ("body", "shell") or nm.startswith("leg") or nm.startswith("nip") or q >= len(ops) - 2:
            W[own == q] = 0
            W[own == q, names.index(nm)] = 1
    m.W = W
    m.floor = float(m.V[:, 2].min())
    m.mid_y = 0.0
    return m


def pose(m, p=None):
    p = p or {}
    g = p.get
    c = m.c
    x, y, z, yaw, pitch, roll = g("root", (0, 0, 0, 0, 0, 0))
    R0 = R3(yaw, pitch, roll)
    t0 = np.array([x, y, z]) + c - R0 @ c
    G = {"body": (R0, t0)}

    def child(name, parent, J, R, d=(0, 0, 0)):
        Rp, tp = G[parent]
        Rn = Rp @ R
        G[name] = (Rn, Rp @ (J + np.asarray(d, float)) + tp - Rn @ J)
    child("shell", "body", m.SJ, R3(*g("shell", (0, 0, 0))))
    for s in (-1, 1):
        raise_, swing, open_ = g("claws", {}).get(s, (0, 0, 0))
        child(f"arm{s}", "body", m.arms[s], R3(yaw=s * swing, pitch=raise_))
        child(f"nip{s}", f"arm{s}", m.nips[s], R3(pitch=-.55 * open_))
        for k in range(m.K["legs"] // 2):
            sw, lift = g("legs", {}).get((s, k), g("legs", {}).get((s, k % 2), (0, 0)))
            child(f"leg{s}{k}", "body", m.hips[(s, k)], R3(yaw=sw, roll=-s * lift * 1.6), (0, 0, lift * .04))
    m.face.update(look=g("look", (0, 0)), blink=g("blink", 0), eyes=g("eyes", "open"), mouth=g("mouth", "shut"), lamp=g("lamp", 1.0))
    V, A = m.skin(G)
    m.G = G
    m.dz = 0.0
    if g("ground", True):
        m.dz = float(m.floor - V[:, 2].min())
        V[:, 2] += m.dz
    return V, A
