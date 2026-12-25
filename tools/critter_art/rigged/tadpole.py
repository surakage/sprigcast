"""Glowpole: Lumipad as a baby. A round tadpole, nearly all head, with the family's big eyes, a glowing dot on its
forehead (the lantern it will grow into), a fat tail with a soft fin, and two tiny back legs just starting to bud.
No arms yet: it does everything with its tail."""
import math
import numpy as np
from model import *
from frog import _eye, frame_of

F32 = np.float32
L = dict(skin="#6cc47a", back="#479f5c", spot="#37864c", belly="#e8f2cc", pad="#aee39a", lamp="#fff2a0", glow="#ffd23f", blush="#f2a0ae", iris=("#3a2208", "#c08a2c"),
         fin="#a9e2b0", size=1.0)
NT = 5


def build(kind="glowpole", cache=None):
    m = Model("glowpole")
    m.kind, m.L = "glowpole", L
    I = Frame()
    BC, BR = np.array([0, -.02, .43]), np.array([.46, .47, .41])
    hb = Ball(I, BC, BR)
    B = m.bone
    B("hips", None, (0, .10, .30))
    f = m.face
    f.update(look=(0, 0), blink=0, eyes="open", mouth="shut", glow=1.0)
    mouth = curve2([(-.20, -.10), (-.15, -.135), (-.07, -.16), (0, -.168), (.07, -.16), (.15, -.135), (.20, -.10)])
    SPOTS = [(.0, .10, .84, .06), (.20, .22, .76, .05), (-.22, .20, .77, .055), (.0, .36, .70, .05), (.34, .10, .66, .04), (-.35, .08, .67, .04)]
    cache_ = {}

    def tone(pt, P):
        y, z = P[:, 1], P[:, 2]
        line = .56 - .7 * np.maximum(y + .10, 0)
        d = np.clip((z - line) / .16 + .5, 0, 1)
        pt.lay(d * d * (3 - 2 * d) * .7, L["back"])
        if "pts" not in cache_:
            from base import project
            cache_["pts"] = project(m.sc, np.array([c[:3] for c in SPOTS], np.float32))
        for c, (_x, _y, _z, r) in zip(cache_["pts"], SPOTS):
            pt.lay(.85 * edge(np.linalg.norm(P - c, axis=1) - r, .012), L["spot"])

    def body_paint(P):
        a, b = hb.ab(P)
        x = np.abs(a)
        pt = Paint(len(P), L["skin"], .36)
        tone(pt, P)
        pt.lay(edge(ell2(a, b, 0, -.36, .34, .22), .06), L["belly"])
        pt.lay(.65 * edge(ell2(x, b, .33, -.04, .07, .045), .03), L["blush"])
        pt.lay(.8 * edge(ell2(x, b, .045, -.03, .011, .008), .004), "#2c5a32")
        if f["mouth"] == "open":
            d = np.maximum(ell2(a, b, 0, -.185, .12, .075), b + .125)
            pt.lay(edge(d), "#5b1f2b", .1)
            pt.lay(edge(np.maximum(ell2(a, b, 0, -.235, .07, .03), d)), "#f08a96", .1)
        else:
            pt.lay(edge(line2(a, b, mouth) - .008), "#24301e")
        return pt.c

    A = m.add
    A("hips", lambda P: ellipsoid(P, BC, BR, I), body_paint)
    for s in (-1, 1):
        ec = np.array([s * .235, -.26, .70])
        er = .165
        A("hips", lambda P, ec=ec, er=er: ellipsoid(P, ec, (er, er, er * .96), I), body_paint, k=.12)
        _eye(m, ec, er, np.array([s * .40, -.82, .40]), s, L)
    # the glowing dot on its forehead: a little bump
    lc, lr = np.array([0, -.41, .66]), .054
    A("hips", lambda P: ellipsoid(P, lc, (lr, lr * .8, lr)), flat(L["lamp"], .3), k=.03)
    # the tail: fat where it leaves the body, tapering, with a soft fin above and below
    tp = spline([(0, .30, .30), (0, .58, .27), (0, .86, .25), (0, 1.12, .25), (0, 1.36, .27)], NT * 3)
    m.tp = tp
    tr = np.interp(np.linspace(0, 1, NT * 3 + 1), [0, .3, .7, 1], [.20, .13, .075, .035])
    for i in range(NT):
        B(f"tail{i}", "hips" if i == 0 else f"tail{i - 1}", tp[i * 3])

    def tail_w(P):
        t = along(P, tp) * NT
        return {f"tail{i}": np.clip(1 - np.abs(t - (i + .9)) / 1.0, 0, 1) if i < NT - 1 else np.clip(t - (NT - 1.1), 0, 1) for i in range(NT)}

    def tail_paint(P):
        t, off = nearest(P, tp)
        pt = Paint(len(P), L["skin"], .36)
        pt.lay(np.clip(off[:, 2] / .06 + .3, 0, 1) * .6, L["back"])
        pt.lay(edge(np.interp(t, [0, .3, .7, 1], [.20, .13, .075, .035]) * .85 - np.abs(off[:, 2]), .02) * (t > .10), L["fin"])
        return pt.c
    A(tail_w, lambda P: tube(P, tp, tr, .05), tail_paint, k=.10)

    def fin(P):
        t, off = nearest(P, tp)
        h = .025 + .115 * np.clip(np.sin(np.pi * np.clip(t, 0, 1) ** .75), 0, 1) ** .8
        return (np.sqrt((off[:, 0] / .034) ** 2 + (off[:, 1] / .05) ** 2 + (off[:, 2] / h) ** 2) - 1) * .034
    A(tail_w, fin, tail_paint, k=.03)
    # two tiny back legs, just budding: a stub and a little webbed foot each
    m.legs = {}
    for s in (-1, 1):
        H = np.array([s * .30, .22, .16])
        An = np.array([s * .42, .20, .05])
        B(f"leg{s}", "hips", H)
        A(f"leg{s}", lambda P, H=H, An=An: cone(P, H, An, .075, .050), flat(L["skin"], .36), k=.06)
        toe = An + np.array([s * .05, -.12, -.01])
        A(f"leg{s}", lambda P, An=An, toe=toe: cone(P, An, toe, .045, .055, (1, 1, .5)), flat(L["pad"], .36), k=.03)
        m.legs[s] = H
    m.lamp = (lc, lr)
    m.box = ((-.75, -.70, -.04), (.75, 1.50, 1.0))
    m.tall = .90
    m.build(m.box, cache=cache)
    gc = hexc(L["glow"])

    def glow(P):
        d = np.linalg.norm(P - lc, axis=1) / lr
        return (np.clip(1.5 - d, 0, 1) * f["glow"] * 2.2)[:, None] * gc
    m.glow = glow
    return m


def pose(m, p=None):
    """p: hips (x, y, z, yaw, lean), roll (about its length), tail (sway, phase, lift, curl): sway = how far the wave
    swings, phase = where the wave is, lift = the whole tail raised (+) and curl = bent round to one side;
    legs {side: kick}; glow, look, blink, eyes, mouth."""
    p = p or {}
    g = p.get
    hx, hy, hz, hyaw, hlean = g("hips", (0, 0, 0, 0, 0))
    roll = g("roll", 0.0)
    local = {"hips": np.asarray(rot(yaw=hyaw, pitch=hlean), np.float64) @ np.asarray(rot(roll=roll), np.float64)}
    sway, phase, lift, curl = g("tail", (0, 0, 0, 0))
    for i in range(NT):
        local[f"tail{i}"] = rot(yaw=sway * math.sin(phase - i * .85) * (.25 + .08 * i) + curl * .42, pitch=lift * (.30 if i else .45))
    for s in (-1, 1):
        local[f"leg{s}"] = rot(pitch=g("legs", {}).get(s, 0.0))
    G = m.fk(local, (np.eye(3), np.array([hx, hy, hz], np.float64)))
    m.face.update(look=g("look", (0, 0)), blink=g("blink", 0), eyes=g("eyes", "open"), mouth=g("mouth", "shut"), glow=g("glow", 1.0))
    return m.skin(G)
