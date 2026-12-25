"""tquad.py: Tamarind's four-legged critters (136 to 151) on the bones and pose keys of Juno's quad.py, so quad_film.py
(QUAD=tquad) and quad_fish.py play them. One table row per critter: proportions, colours, ears, tail, feet, fur, and an
"extra" function that sculpts what makes it itself (umbrella mane, thimble, pumpkin, anvil horns, yarn thread ...).

pose(m, p) keys are quad.py's: root, chest, neck, head, jaw, ears, tail, tail2, feet, free, paw_at, ground, look, blink,
eyes, mouth."""
import math
import numpy as np
from model import *
from sculpt import box as sbox
from seal import _eye, joint, R3, hsh, SHAPES
import quad as _q

PINK = "#f2a0ae"
OPEN = _q.OPEN
LEGS = _q.LEGS
GAIT = "quad"
A3 = lambda *v: np.array(v, np.float64)


def _none(pt, P, where, X):
    return pt


# ---------------------------------------------------------------- coats
def yarn(pt, P, where, X):
    """Wound yarn: strands wrapped round each form."""
    c = X.HC if where == "head" else X.CC
    q = P - c
    a, al = (np.arctan2(q[:, 2], q[:, 0]), q[:, 1]) if where != "leg" else (np.arctan2(q[:, 1], q[:, 0]), q[:, 2] * 1.4)
    n = 13.0
    w1 = np.sin(a * n + 2.2 * np.sin(al * 8.0) + al * 5.0)
    w2 = np.sin(a * n * .6 - 2.6 * np.sin(al * 6.0 + 1.0) + 2.0 - al * 7.0)
    pt.lay(.45 * np.clip(w2 * 1.2, 0, 1), X.col["light"])
    pt.lay(.55 * np.clip(1 - np.abs(w1 + .2) / .25, 0, 1), X.col["shade"])
    pt.lay(.35 * np.clip(1 - np.abs(w2 + .3) / .16, 0, 1), X.col["shade"])
    return pt


def gazelle(pt, P, where, X):
    """A dark stripe along the flank over a white belly, pale rump."""
    if where == "body":
        z = P[:, 2] - X.CC[2]
        pt.lay(edge(np.abs(z + .075) - .045, .02) * np.clip(np.abs(P[:, 0]) / .12 - .6, 0, 1), X.col["shade"])
        pt.lay(np.clip((-.11 - z) / .03, 0, 1), X.col["pale"])
        pt.lay(np.clip((P[:, 1] - X.RC[1] - .12) / .08, 0, 1) * np.clip((z + .20) / .1, 0, 1), X.col["pale"])
    if where == "leg":
        pt.lay(np.clip((.34 - P[:, 2]) / .12, 0, 1) * .8, X.col["pale"])
    return pt


def pumpkin_legs(pt, P, where, X):
    return pt


def socks(pt, P, where, X):
    if where == "leg":
        pt.lay(np.clip((.22 - P[:, 2]) / .06, 0, 1), X.col["pale"])
    return pt


def dapple(pt, P, where, X):
    if where == "body":
        w = np.sin(P[:, 0] * 9 + 2 * np.sin(P[:, 1] * 7)) * np.sin(P[:, 1] * 8 + P[:, 2] * 5)
        pt.lay(.22 * np.clip(w, 0, 1), X.col["light"])
    return pt


# ---------------------------------------------------------------- extras
def x_umbrella(m, X):
    """The mane: an open umbrella of wool on the crown, scalloped at the rim, with a little knob."""
    HC, HR, I = X.HC, X.HR, X.I
    c = HC + A3(0, .10, HR[2] * .80)
    R, Hh = .60 * X.hs, .30 * X.hs
    red, rose, rib = "#ef6f7c", "#ff9aa2", "#c8485a"

    def dome(P):
        q = P - c
        ang = np.arctan2(q[:, 0], q[:, 1])
        rr = np.hypot(q[:, 0], q[:, 1])
        sc = 1 - .07 * np.abs(np.sin(ang * 4)) * np.clip(rr / R, 0, 1) ** 2  # scallops between the eight ribs
        d = ellipsoid(P / [sc, sc, 1] if False else np.c_[q[:, 0] / sc, q[:, 1] / sc, q[:, 2]], (0, 0, 0), (R, R, Hh))
        d = smax(d, -(q[:, 2] - .035 * np.abs(np.sin(ang * 4)) * (rr / R)), .02)  # open underneath, each panel arched
        return smax(d, -ellipsoid(np.c_[q[:, 0], q[:, 1], q[:, 2] + .03], (0, 0, 0), (R * .93, R * .93, Hh * .86)), .015)

    def paint(P):
        q = P - c
        ang = np.arctan2(q[:, 0], q[:, 1])
        pt = Paint(len(P), red, .10)
        pt.lay(np.clip(q[:, 2] / Hh - .35, 0, 1) * .7, rose)
        pt.lay(edge(np.abs(np.sin(ang * 4 + math.pi / 2)) * np.hypot(q[:, 0], q[:, 1]) - .012, .008) * .85, rib)
        under = ellipsoid(np.c_[q[:, 0], q[:, 1], q[:, 2] + .03], (0, 0, 0), (R * .96, R * .96, Hh * .9)) < 0
        pt.lay(under * .8, "#ffd9d2")
        return pt.c
    m.add("head", dome, paint, k=.012, soft=.004)
    m.add("head", lambda P: ellipsoid(P, c + A3(0, 0, Hh + .035), (.045, .045, .05), I), flat("#fff4dc", .0), k=.02)
    m.add("head", lambda P: cone(P, HC + A3(0, .08, HR[2] * .7), c + A3(0, 0, Hh * .9), .03, .02), flat("#b98452", .2), k=.01)
    for j in range(7):  # wool topknot under the canopy and down the back of the neck
        t = j / 6
        cc = HC + A3(.10 * math.sin(j * 2.1), -.05 + .30 * t, HR[2] * (.86 - .75 * t))
        m.add("head" if t < .55 else "neck", lambda P, cc=cc: ellipsoid(P, cc, A3(.13, .12, .12) * X.hs, I), X.coat_paint("head"), k=.06)
    X.top = c[2] + Hh + .09


def x_hippo(m, X):
    HC, MC, MR, I = X.HC, X.MC, X.MR, X.I
    for s in (-1, 1):  # nostril bumps and two little teeth
        n = MC + A3(s * MR[0] * .42, -MR[1] * .62, MR[2] * .80)
        m.add("head", lambda P, n=n: ellipsoid(P, n, (.052, .05, .04), I), X.coat_paint("head"), k=.04)
        m.add("head", lambda P, n=n: ellipsoid(P, n + A3(0, -.022, .022), (.022, .018, .016), I), flat("#6d4a80", .3), k=.004, soft=.002, over=True)
        t = MC + A3(s * MR[0] * .40, -MR[1] * .78, -MR[2] * .80)
        m.add("head", lambda P, t=t: ellipsoid(P, t, (.030, .026, .045), I), flat("#fffaf0", .5), k=.008, soft=.002)
    # a little sleeping cap, tip flopped to one side
    top = HC + A3(0, .10, X.HR[2] * .90)
    cap, band = "#7fd0c8", "#fff4dc"
    tip = top + A3(.30, .10, .10)
    m.add("head", lambda P: tube(P, (top + A3(0, 0, -.02), top + A3(.06, .03, .20), tip), [.17, .11, .04], .05), flat(cap, .0), k=.03)
    m.add("head", lambda P: torus(P, (0, 0, 0), .155, .042, Frame(top + A3(0, 0, -.01), rot(roll=.12))), flat(band, .0), k=.012)
    m.add("head", lambda P: ellipsoid(P, tip + A3(.03, 0, -.03), (.065, .065, .065), I), flat(band, .0), k=.015)
    X.top = top[2] + .30


def x_thimble(m, X):
    HC, HR, I = X.HC, X.HR, X.I
    b0, b1 = HC + A3(0, .03, HR[2] * .56), HC + A3(0, .05, HR[2] * .56 + .20 * X.hs)
    r0, r1 = .25 * X.hs, .19 * X.hs
    ax = (b1 - b0) / np.linalg.norm(b1 - b0)

    def paint(P):
        q = P - b0
        t = q @ ax
        ang = np.arctan2(q[:, 0], q[:, 1])
        pt = Paint(len(P), "#c9cfd9", .62)
        dots = np.hypot(((ang * 9 / math.pi + np.floor(t / .05) * .5) % 1 - .5) * .09, (t / .05 % 1 - .5) * .05)
        pt.lay(edge(dots - .014, .006) * np.clip((t - .07) / .02, 0, 1) * .7, "#8f97a6")
        pt.lay(edge(np.abs(t - .035) - .022, .006), "#e9edf3")
        return pt.c
    m.add("head", lambda P: cone(P, b0, b1, r0, r1), paint, k=.012, soft=.003)
    m.add("head", lambda P: torus(P, (0, 0, 0), r0 * 1.0, .028, Frame(b0 + ax * .02, between((0, 0, 1), ax))), flat("#e9edf3", .62), k=.01, soft=.003)
    # the needle on its back, threaded, held by a loop of thread round the chest
    n0, n1 = X.CC + A3(-.16, .30, .22), X.CC + A3(.30, .02, .74)
    m.add("chest", lambda P: cone(P, n0, n1, .026, .010), flat("#eef1f6", .75), k=.004, soft=.002)
    m.add("chest", lambda P: torus(P, (0, 0, 0), .030, .011, Frame(n0, between((0, 0, 1), (n1 - n0) / np.linalg.norm(n1 - n0)) @ rot(pitch=math.pi / 2))), flat("#dfe4ec", .75), k=.004, soft=.002)
    th = "#e0455a"
    m.add("chest", lambda P: torus(P, (0, 0, 0), X.CR[0] * .98, .020, Frame(X.CC + A3(0, .02, 0), rot(pitch=math.pi / 2 + .25)), (1, X.CR[2] / X.CR[0], 1)), flat(th, .05), k=.008, soft=.003)
    m.add("chest", lambda P: tube(P, (n0, n0 + A3(-.06, .10, -.10), n0 + A3(.02, .16, -.22)), [.012, .012, .012], .01), flat(th, .05), k=.004, soft=.002)
    X.top = b1[2] + r1 + .06


def x_pumpkin(m, X):
    """The kitten wears its carved pumpkin: the body IS the pumpkin (see body bump and paint); here the stalk hat."""
    HC, HR, I = X.HC, X.HR, X.I
    top = HC + A3(0, .02, HR[2] * .90)
    org, grn = "#f08a2c", "#5f8f3a"

    def cap(P):
        q = P - top
        ang = np.arctan2(q[:, 0], q[:, 1])
        return ellipsoid(np.c_[q[:, 0], q[:, 1], q[:, 2]], (0, 0, 0), A3(.25, .25, .10) * X.hs) - .012 * np.cos(ang * 8)
    m.add("head", cap, flat(org, .22), k=.015, soft=.004)
    s1, s2 = top + A3(0, 0, .07), top + A3(.07, .03, .25)
    m.add("head", lambda P: tube(P, (s1, top + A3(.0, .0, .17), s2), [.055, .042, .034], .03), flat(grn, .12), k=.02)
    l0 = top + A3(-.03, .0, .09)
    m.add("head", lambda P: ellipsoid(P, (.0, .0, .0), (.11, .07, .014), Frame(l0 + A3(-.11, .02, .03), rot(yaw=.2, roll=-.35))), flat("#7fb04a", .12), k=.012)
    X.top = s2[2] + .05


def x_anvil(m, X):
    HC, HR, I = X.HC, X.HR, X.I
    iron, face = "#555b6b", "#aab2c2"
    for s in (-1, 1):
        b = HC + A3(s * HR[0] * .34, .08, HR[2] * .82)
        t = b + A3(s * .09, .05, .26)
        m.add("head", lambda P, b=b, t=t: cone(P, b, t, .085, .060), flat(iron, .5), k=.03)
        c = t + A3(s * .045, 0, .075)
        fr = Frame(c, rot(roll=-s * .22))

        def paint(P, fr=fr):
            q = fr.local(P)
            pt = Paint(len(P), iron, .55)
            pt.lay(np.clip((q[:, 2] - .048) / .012, 0, 1), face, .8)
            return pt.c
        m.add("head", lambda P, fr=fr: sbox(P, (0, 0, 0), (.15, .085, .075), fr, r=.020), paint, k=.02, soft=.003)
        m.add("head", lambda P, fr=fr, s=s: cone(fr.local(P), (s * .13, 0, .010), (s * .33, 0, .040), .062, .014), paint, k=.02, soft=.003)  # the anvil's horn
        m.add("head", lambda P, fr=fr, s=s: sbox(P, (-s * .165, 0, .022), (.04, .07, .05), fr, r=.014), paint, k=.015, soft=.003)  # its heel
    X.top = HC[2] + HR[2] * .82 + .50


def x_yarn(m, X):
    """A loose end of thread: the tail. A tuft on the crown, like a wound ball's end."""
    I = X.I
    t0 = X.tail0
    pts1 = [t0 - A3(0, .06, .02), t0 + A3(.05, .14, .16), X.tail1]
    pts2 = [X.tail1, X.tail1 + A3(-.16, .10, .14), X.tail1 + A3(-.12, .20, .36), X.tail2, X.tail2 + A3(.12, .02, .10), X.tail2 + A3(.10, .06, .24)]
    pts2 = spline(pts2, 12)
    m.add("tail1", lambda P: tube(P, pts1, [.040, .030, .026], .02), flat(X.col["shade"], .02), k=.03)
    m.add("tail2", lambda P: tube(P, pts2, [.026] * 13, .01), flat(X.col["shade"], .02), k=.02)
    top = X.HC + A3(.04, .0, X.HR[2] * .96)
    m.add("head", lambda P: tube(P, spline([top, top + A3(.02, .02, .10), top + A3(.10, .03, .13), top + A3(.12, .02, .06)], 6), [.022] * 7, .01), flat(X.col["shade"], .02), k=.02)
    X.top = X.tail2[2] + .30


def x_key(m, X):
    """The tail is a golden key: bow ring at the rump, a straight shaft rising, the bit with its teeth at the tip."""
    I = X.I
    gold, deep = "#f2c24a", "#c9922a"
    t0, t1, t2 = X.tail0, X.tail1, X.tail2
    g = flat(gold, .62)
    m.add("tail1", lambda P: torus(P, (0, 0, 0), .115, .036, Frame(t0 + A3(0, .11, .09), rot(yaw=math.pi / 2) @ rot(pitch=.0))), g, k=.012, soft=.003)
    m.add("tail1", lambda P: cone(P, t0 + A3(0, .13, .19), t1, .036, .034), g, k=.012, soft=.003)
    m.add("tail2", lambda P: cone(P, t1, t2 + A3(0, 0, .06), .032, .030), g, k=.012, soft=.003)
    m.add("tail2", lambda P: torus(P, (0, 0, 0), .034, .014, Frame((t1 + t2) / 2, between((0, 0, 1), t2 - t1))), flat(deep, .62), k=.006, soft=.003)
    d = (t2 - t1) / np.linalg.norm(t2 - t1)
    for j, (h, ln) in enumerate(((.0, .15), (-.10, .11))):
        c = t2 + d * h + A3(0, .03 + ln / 2, 0)
        m.add("tail2", lambda P, c=c, ln=ln: sbox(P, c, (.026, ln / 2 + .02, .038), None, r=.010), g, k=.008, soft=.003)
    # a keyhole on its chest, and a ribbon collar
    cc = X.CC + A3(0, -X.CR[1] * 1.10, .03)

    def hole(P):
        q = P - cc
        dd = np.minimum(np.hypot(q[:, 0], q[:, 2] - .03) - .034, np.maximum(np.abs(q[:, 0]) - (.016 + (.03 - q[:, 2]) * .22), np.abs(q[:, 2] + .015) - .045))
        pt = Paint(len(P), gold, .62)
        pt.lay(edge(dd, .004), "#4a3566", .2)
        return pt.c
    m.add("chest", lambda P: ellipsoid(P, cc, (.095, .045, .11), I), hole, k=.006, soft=.003)
    m.add("neck", lambda P: torus(P, (0, 0, 0), .20 * (X.hs * .5 + .5), .030, Frame(X.N0 + A3(0, -.03, .06), rot(pitch=-.45)), (1, 1, 1)), flat("#8f6fd0", .08), k=.008, soft=.003)
    X.top = max(X.top, t2[2] + .16)


def x_flame(m, X):
    """Wispurr's tail is a flame that never goes out: a tall teardrop of spirit fire with licking tongues; a wisp
    burns on its brow."""
    I = X.I
    t0, t1, t2 = X.tail0, X.tail1, X.tail2
    core, mid, tip = "#fffbe6", "#8fe3ff", "#7a6cf0"

    def fire(P):
        h = np.clip((P[:, 2] - t0[2]) / max(t2[2] + .42 - t0[2], 1e-3), 0, 1)
        r = np.hypot(P[:, 0], P[:, 1] - (t0[1] + (t2[1] - t0[1]) * h))
        pt = Paint(len(P), mid, .22)
        pt.lay(np.clip(1.15 - r / .13 - h * .5, 0, 1), core)
        pt.lay(np.clip((h - .52) / .40, 0, 1) * .9, tip)
        return pt.c
    m.add("tail1", lambda P: cone(P, t0 - A3(0, .05, .02), t1, .075, .20), fire, k=.07)
    m.add("tail2", lambda P: tube(P, (t1, t2, t2 + A3(.05, .02, .40)), [.20, .15, .012], .08), fire, k=.06)
    for dx, dy, h, r in ((-.15, .04, .26, .085), (.16, -.02, .16, .075), (-.02, .16, .34, .07)):
        a0 = t1 + A3(dx * .7, dy * .7, .16)
        m.add("tail2", lambda P, a0=a0, a1=a0 + A3(dx * .9, dy, h + .22), r=r: cone(P, a0, a1, r, .010), fire, k=.06)
    for g_, s in LEGS:  # wisps at its ankles
        S, E, Wp, _l1, _l2 = m.legs[(g_, s)]
        m.add(f"{g_}l{s}", lambda P, Wp=Wp, s=s: cone(P, Wp + A3(s * .05, .05, .06), Wp + A3(s * .13, .13, .26), .050, .008), flat(mid, .25), k=.03)
    X.top = max(X.top, t2[2] + .50)


def fox(pt, P, where, X):
    if where == "leg":
        pt.lay(np.clip((.30 + X.K["up"] * .5 - P[:, 2]) / .10, 0, 1), X.col["shade"])
    return pt


def pumpkin_bump(P, X):
    c = (X.CC + X.RC) / 2
    q = P - c
    ang = np.arctan2(q[:, 0], q[:, 1])
    return -.022 * np.cos(ang * 10) * np.clip(np.hypot(q[:, 0], q[:, 1]) / .2, 0, 1)


def pumpkin_body(P, X):
    c = (X.CC + X.RC) / 2
    q = P - c
    ang = np.arctan2(q[:, 0], q[:, 1])
    pt = Paint(len(P), "#f08a2c", .22)
    pt.lay(.55 * np.clip(-np.cos(ang * 10), 0, 1) ** 2, "#d96a1c")
    pt.lay(.35 * np.clip(np.cos(ang * 10), 0, 1) ** 3, "#ffb04a")
    glow, dark = "#ffe27a", "#6b2a10"
    for s in (-1, 1):  # the carved face glows on each flank
        on = np.clip(s * q[:, 0] / .10 - .8, 0, 1)
        y, z = q[:, 1] * s, q[:, 2]
        d = np.full(len(P), 1e9, F)
        for ey in (-.095, .095):  # triangle eyes
            u, v = y - ey, z - .075
            d = np.minimum(d, np.maximum(np.abs(u) * 1.5 + v - .050, -v - .030))
        u = y / .17
        smile = np.abs(z + .075 - .055 * u * u + .010 * np.sign(np.sin(u * 9.5))) - .030 * np.clip(1 - u * u, 0, 1) ** .5
        d = np.minimum(d, np.where(np.abs(u) < 1, smile, 1e9))
        pt.lay(edge(d - .010, .006) * on, dark, .1)
        pt.lay(edge(d, .006) * on, glow, .35)
    return pt.c


KINDS = {
    "umbrellama": dict(attack="butt", up=.24, long=.50, head=.90, muz=.95, muzw=.92, muzh=1.0, thin=.98, neck=.34, ear="leaf", eard=(.24, .22), earl=.80, eye=(.21, .02, 1.22), tail="tuft", taill=.5, foot="hoof", leg=1.05, scale=.80,
                       fur={"length": .055, "count": 15000, "kids": 18, "width": .006}, coat=socks, extra=x_umbrella, mask=True, blush=.8,
                       col=dict(coat="#fbeed6", shade="#e3cfa8", light="#fffaf0", pale="#fffaf0", paw="#8a6a50", nose="#8a5a4a", inner="#f6b9bd", lid="#fbeed6", tail="#fffaf0")),
    "napapotamus": dict(up=-.03, long=.42, head=1.18, muz=1.35, muzw=1.55, muzh=1.45, thin=1.22, neck=.0, ear="round", earl=.75, tail="stub", taill=.5, foot="nub", leg=1.45, scale=1.02,
                        fur=None, gloss=.10, coat=dapple, extra=x_hippo, mask=False, blush=.9, nose=False, smile=False, sleepy=True, eye=(.24, .12, 1.15),
                        col=dict(coat="#b98bd0", shade="#9a6cb8", light="#d2aee4", pale="#f1d6f2", paw="#f1d6f2", nose="#6d4a80", inner="#ffc3dc", lid="#b98bd0", tail="#b98bd0")),
    "thimbleshrew": dict(up=-.02, long=.30, head=1.16, muz=2.3, muzw=.62, muzh=.80, thin=1.0, neck=.0, ear="round", earl=1.15, tail="thin", taill=.75, foot="paw", leg=.82, scale=1.12,
                         fur={"length": .030, "count": 16000, "kids": 16}, coat=_none, extra=x_thimble, mask=True, blush=.8,
                         col=dict(coat="#a9805e", shade="#7f5c42", light="#c9a380", pale="#f6e6cf", paw="#f0b4b0", nose="#f08a9a", inner="#f6b9bd", lid="#a9805e", tail="#f0b4b0")),
    "pumpkit": dict(attack="swat", up=.02, long=.24, head=1.20, muz=.80, muzw=1.0, muzh=1.0, thin=1.36, neck=.0, ear="cat", earl=1.0, tail="cat", taill=.62, foot="paw", leg=1.0, scale=1.10,
                    fur={"length": .028, "count": 15000, "kids": 16}, coat=_none, extra=x_pumpkin, mask=True, blush=.8, body_paint=pumpkin_body, bump=pumpkin_bump,
                    col=dict(coat="#4a3f66", shade="#352c4c", light="#66588a", pale="#fff0d6", paw="#fff0d6", nose="#f08a9a", inner="#ffb04a", lid="#4a3f66", tail="#4a3f66", tip="#f08a2c")),
    "anvilope": dict(attack="butt", up=.36, long=.52, head=.90, muz=1.25, muzw=.85, muzh=.95, thin=.86, neck=.26, ear="leaf", eard=(.30, .14), earl=.80, eye=(.21, .02, 1.2), tail="tuft", taill=.45, foot="hoof", leg=.80, scale=.86,
                     fur={"length": .016, "count": 15000, "kids": 14}, coat=gazelle, extra=x_anvil, mask=True, blush=.7,
                     col=dict(coat="#dba56a", shade="#6e4a36", light="#efc48f", pale="#fff6e6", paw="#3c3a44", nose="#3c3a44", inner="#f6c9b0", lid="#dba56a", tail="#6e4a36")),
    "yarnling": dict(attack="swat", up=.0, long=.28, head=1.22, muz=.75, muzw=1.0, muzh=1.0, thin=1.05, neck=.0, ear="cat", earl=.95, tail="none", taill=.62, foot="paw", leg=1.05, scale=1.12,
                     fur={"length": .010, "count": 22000, "kids": 12, "width": .004}, coat=yarn, extra=x_yarn, mask=False, blush=.9,
                     col=dict(coat="#f58fa8", shade="#d9607f", light="#ffc0cf", pale="#ffe3ea", paw="#ffe3ea", nose="#b8405e", inner="#ffe3ea", lid="#f58fa8", tail="#d9607f")),
    "keykit": dict(attack="swat", up=.02, long=.30, head=1.18, muz=.78, muzw=1.0, muzh=1.0, thin=1.0, neck=.0, ear="cat", earl=1.0, tail="none", taill=.60, foot="paw", leg=1.0, scale=1.10,
                   fur={"length": .030, "count": 15000, "kids": 16}, coat=socks, extra=x_key, mask=True, blush=.8,
                   col=dict(coat="#cdbcf2", shade="#9f88d8", light="#e6dcff", pale="#fff8ec", paw="#fff8ec", nose="#f08a9a", inner="#ffd7e4", lid="#cdbcf2", tail="#f2c24a")),
    "wispurr": dict(attack="swat", hover=.30, up=.24, long=.52, head=.98, muz=1.45, muzw=.80, muzh=.90, thin=.90, neck=.16, ear="cat", earl=1.30, tail="none", taill=.72, foot="paw", leg=.92, scale=.88,
                    fur={"length": .034, "count": 16000, "kids": 16}, coat=fox, extra=x_flame, mask=True, blush=.7, eye=(.21, .03, 1.1),
                    col=dict(coat="#f6f3ff", shade="#7f8ff0", light="#ffffff", pale="#ffffff", paw="#7f8ff0", nose="#4a4a7a", inner="#8fe3ff", lid="#f6f3ff", tail="#8fe3ff")),
}


class Ctx:
    pass


def build(kind="yarnling", cache=None):
    K = KINDS[kind]
    col = K["col"]
    m = Model(kind)
    m.kind, m.K = kind, K
    I = Frame()
    X = Ctx()
    up, L, hs, th = K["up"], K["long"], K["head"], K["thin"]
    g0 = K.get("gloss", 0.0)
    CC, CR = np.array([0, 0, .52 + up]), np.array([.29, .31, .28]) * [th, 1, th]
    RC, RR = np.array([0, L, .50 + up]), np.array([.26, .27, .25]) * [th, 1, th]
    HR = np.array([.40, .37, .36]) * hs
    N0 = CC + np.array([0, -.16, .14])
    HC = N0 + np.array([0, -.20 - .10 * K["neck"], .34 * hs + K["neck"]])
    m.HC, m.CC, m.RC = HC, CC, RC
    B, A = m.bone, m.add
    B("hips", None, RC)
    B("chest", "hips", (CC + RC) / 2)
    B("neck", "chest", N0)
    B("head", "neck", HC + np.array([0, .10, -.20]) * hs)
    jp = HC + np.array([0, -.16, -.17]) * hs
    B("jaw", "head", jp)
    tail0 = RC + np.array([0, RR[1] * .80, .10])
    tl = K["taill"]
    style = K["tail"]
    if style in ("cat", "none"):
        tail1, tail2, ttip = tail0 + A3(0, .26, .36) * tl, tail0 + A3(0, .34, .92) * tl, tail0 + A3(0, .16, 1.36) * tl
    elif style == "thin":
        tail1, tail2, ttip = tail0 + A3(0, .40, .0) * tl, tail0 + A3(.10, .80, .12) * tl, tail0 + A3(.30, 1.05, .40) * tl
    else:
        tail1, tail2, ttip = tail0 + A3(0, .45, .55) * tl * .4, tail0 + A3(0, .62, 1.18) * tl * .4, None
    B("tail1", "hips", tail0)
    B("tail2", "tail1", tail1)
    hb = Ball(I, HC, HR)
    m.face.update(look=(0, 0), blink=0, eyes="open", mouth="shut")
    mz = K["muz"]
    MC = HC + np.array([0, -.30 - .07 * mz, -.085]) * hs
    MR = np.array([.165 * K["muzw"], .13 + .055 * mz, .095 * K["muzh"]]) * hs
    X.__dict__.update(K=K, col=col, I=I, CC=CC, CR=CR, RC=RC, RR=RR, HC=HC, HR=HR, N0=N0, MC=MC, MR=MR, hs=hs, th=th, tail0=tail0, tail1=tail1, tail2=tail2, top=HC[2] + HR[2] + .3)
    coat = K["coat"]

    def coat_paint(where):
        def paint(P):
            pt = Paint(len(P), col["coat"], g0)
            coat(pt, P, where, X)
            return pt.c
        return paint
    X.coat_paint = coat_paint

    def body_paint(P):
        if "body_paint" in K:
            return K["body_paint"](P, X)
        pt = Paint(len(P), col["coat"], g0)
        low = np.clip((CC[2] - .10 - P[:, 2]) / .12, 0, 1) * np.clip(1 - np.abs(P[:, 0]) / (.22 * th), 0, 1)
        pt.lay(low * .85, col["pale"])
        coat(pt, P, "body", X)
        return pt.c

    def head_paint(P):
        a, b = hb.ab(P)
        pt = Paint(len(P), col["coat"], g0)
        coat(pt, P, "head", X)
        if K["mask"]:
            pt.lay(edge(smin(ell2(a, b, 0, -.26 * hs, .26 * hs * K["muzw"] ** .5, .16 * hs), ell2(a, b, 0, -.10 * hs, .15 * hs, .13 * hs), .06), .035), col["pale"])
        for s in (-1, 1):
            pt.lay(edge(ell2(a, b, s * (.30 + .05 * (K["muzw"] - 1)) * hs, -.13 * hs, .075 * hs, .048 * hs), .03) * K["blush"], PINK)
        return pt.c

    def body_w(P):
        t = np.clip((P[:, 1] - CC[1]) / max(L, 1e-3), 0, 1)
        t = t * t * (3 - 2 * t)
        return {"chest": 1 - t, "hips": t}
    bump = K.get("bump")
    A(body_w, lambda P: smin(ellipsoid(P, CC, CR, I), ellipsoid(P, RC, RR, I), .22) + (bump(P, X) if bump else 0), body_paint)
    nr = .17 * (hs * .5 + .5)
    A("neck", lambda P: cone(P, N0 + np.array([0, .04, -.06]), HC + np.array([0, .10, -.14]) * hs, nr * 1.25, nr), coat_paint("neck"), k=.14)
    A("head", lambda P: ellipsoid(P, HC, HR, I), head_paint, k=.10)
    for s in (-1, 1):
        A("head", lambda P, s=s: ellipsoid(P, HC + np.array([s * .20, -.13, -.13]) * hs, np.array([.20, .20, .17]) * hs, I), head_paint, k=.16)
    inside, tongue = "#7b2f3c", "#f08a96"

    def muzzle_paint(P):
        c = head_paint(P)
        pt = Paint(len(P), c[:, :3], 0.0)
        pt.c[:, 3] = c[:, 3]
        pt.lay(edge(P[:, 2] - (MC[2] - MR[2] * .62), .012) * np.clip((P[:, 1] - (MC[1] - MR[1] * .62)) / .03, 0, 1) * np.clip((MR[0] * .62 - np.abs(P[:, 0])) / .02, 0, 1), inside, 0.0)
        if K.get("smile", True) and mz <= 1.8:  # a tiny cat smile under the nose
            w = MR[0] * .50
            u, v = P[:, 0], P[:, 2] - (MC[2] - MR[2] * .30)
            d = line2(u, v, curve2([(-w, .020), (-w * .55, -.022), (0, .012), (w * .55, -.022), (w, .020)]))
            d = np.minimum(d, line2(u, v, [(0, .012), (0, MR[2] * .55)]))
            pt.lay(edge(d - .0075, .004) * (P[:, 1] < MC[1] - MR[1] * .25), K.get("line", "#3a2430"), 0.0)
        return pt.c
    if mz > 1.8:  # a long pointed snout
        A("head", lambda P: cone(P, HC + A3(0, -.20, -.07) * hs, MC + A3(0, -MR[1] * .85, .01), MR[0] * 1.25, MR[0] * .42, (1, 1, K["muzh"])), muzzle_paint, k=.09)
    else:
        A("head", lambda P: ellipsoid(P, MC, MR, I), muzzle_paint, k=.07)
    nose = MC + np.array([0, -MR[1] * .93, MR[2] * .42])
    if mz > 1.8:
        nose = MC + A3(0, -MR[1] * .92, .012)
    if K.get("nose", True):
        nsz = np.array([.050, .036, .034]) * hs * (1.25 if mz > 1.8 else 1)
        A("head", lambda P: ellipsoid(P, nose, nsz, I), flat(col["nose"], .6), k=.012, soft=.002, over=True)
    J = Frame(jp, rot(pitch=OPEN))
    jl = (MC[1] - jp[1]) * .96
    jw = .095 * hs * K["muzw"] * (.55 if mz > 1.8 else 1)
    jc, jr = np.array([0, jl * .60, -.026 * hs]), np.array([jw * (.8 if mz < 1 else 1), abs(jl) * .52, .034 * hs])

    def jaw_paint(P):
        q = J.local(P) - jc
        pt = Paint(len(P), col["pale"] if K["mask"] else col["coat"], g0)
        pt.lay(edge(-(q[:, 2] - jr[2] * .15), .012) * np.clip((q[:, 1] + jr[1] * .66) / .03, 0, 1) * np.clip((jr[0] * .70 - np.abs(q[:, 0])) / .02, 0, 1), inside, 0.0)
        pt.lay(edge(ell2(q[:, 0], q[:, 1], 0, -jr[1] * .10, jr[0] * .50, jr[1] * .50) + np.clip(-q[:, 2] * 40, 0, 1), .01), tongue, .2)
        return pt.c
    A("jaw", lambda P: ellipsoid(P, jc, jr, J), jaw_paint, k=.035)
    m.jaw_tip = J.to_world(jc + np.array([0, -jr[1] * .7, jr[2]]))
    m.mouth_at = MC + np.array([0, -MR[1] * .55, -MR[2]])
    m.sc.short.append((MC, .2))
    ea, eb, ek = K.get("eye", (.21, .030, 1.0))
    for s in (-1, 1):
        _eye(m, hb, s, ea * hs, eb * hs, .108 * hs * ek, .130 * hs * ek, col["lid"])
    # ears
    m.ears = {}
    el = K["earl"]
    for s in (-1, 1):
        if K["ear"] == "cat":
            er = HC + A3(s * HR[0] * .56, .03 * hs, HR[2] * .62)
            tip = er + A3(s * .10, .03, .36) * el * hs
            f_ = lambda P, er=er, tip=tip: cone(P, er, tip, .155 * el * hs, .028, (1, .42, 1))
        elif K["ear"] == "round":
            er = HC + A3(s * HR[0] * .70, .05 * hs, HR[2] * .62)
            tip = er + A3(s * .07, 0, .11) * el * hs
            f_ = lambda P, tip=tip: ellipsoid(P, tip - A3(0, 0, .02), A3(.105, .045, .105) * el * hs, I)
        else:
            dx, dz = K["eard"]
            er = HC + A3(s * HR[0] * .66, .06 * hs, HR[2] * .56)
            tip = er + A3(s * dx, .04, dz) * el
            mid = er + A3(s * dx * .5, .0, dz * .5) * el
            f_ = lambda P, er=er, mid=mid, tip=tip: tube(P, (er, mid, tip), [.05, .085, .03], .03, (1, .45, 1))

        def ear_paint(P, er=er, tip=tip):
            d = (tip - er) / np.linalg.norm(tip - er)
            n = np.linalg.norm(tip - er)
            q = P - er
            t = (q @ d) / n
            side = np.linalg.norm(q - (q @ d)[:, None] * d, axis=1)
            pt = Paint(len(P), col["coat"], g0)
            coat(pt, P, "head", X)
            wide = .09 * el * hs * (1 - .75 * np.clip(t, 0, 1)) if K["ear"] == "cat" else .055 * el
            inner = np.clip((-q[:, 1] + t * n * d[1] - .006) / .012, 0, 1) * edge(side - wide, .012) * np.clip((t - .12) / .1, 0, 1)
            pt.lay(inner, col["inner"], .06)
            return pt.c
        B(f"ear{s}", "head", er)
        A(f"ear{s}", f_, ear_paint, k=.045)
        m.ears[s] = (er, tip)
    # tail
    tc = flat(col["tail"], g0)
    if style == "cat":
        def tail_paint(P):
            pt = Paint(len(P), col["tail"], g0)
            if "tip" in col:
                pt.lay(np.clip((P[:, 2] - tail2[2] - .08) / .06, 0, 1), col["tip"])
            return pt.c
        A("tail1", lambda P: cone(P, tail0 - A3(0, .08, .03), tail1, .070, .062), tail_paint, k=.08)
        A("tail2", lambda P: tube(P, (tail1, tail2, ttip), [.062, .060, .052], .04), tail_paint, k=.05)
    elif style == "thin":
        tc = flat(col["tail"], .06)
        A("tail1", lambda P: cone(P, tail0 - A3(0, .08, .03), tail1, .042, .032), tc, k=.06)
        A("tail2", lambda P: tube(P, (tail1, tail2, ttip), [.032, .024, .012], .03), tc, k=.03)
    elif style == "tuft":
        A("tail1", lambda P: ellipsoid(P, tail0 + A3(0, .04, .03), (.085, .085, .095), I), tc, k=.06)
        A("tail2", lambda P: ellipsoid(P, tail1 + A3(0, .03, .03), (.075, .075, .085), I), tc, k=.06)
    elif style == "stub":
        A("tail1", lambda P: cone(P, tail0 - A3(0, .05, 0), tail1, .05, .035), tc, k=.05)
        A("tail2", lambda P: ellipsoid(P, tail1, (.04, .04, .04), I), tc, k=.03)
    # legs
    m.legs = {}
    lw = (.5 + .5 * min(th, 1.0)) * (1.12 if up > .1 else 1.0) * K["leg"]
    lp0 = coat_paint("leg")
    for g, s in LEGS:
        if g == "f":
            S = CC + np.array([s * .165 * th, -.10, -.10])
            E = np.array([S[0] + s * .012, S[1] + .045, .075 + (S[2] - .075) * .52])
            Wp = np.array([S[0] + s * .012, S[1] + .0, .075])
            ra = (.105 * lw, .085 * lw, .072 * lw)
        else:
            S = RC + np.array([s * .165 * th, .0, -.08])
            E = np.array([S[0] + s * .02, S[1] - .075, .075 + (S[2] - .075) * .50])
            Wp = np.array([S[0] + s * .02, S[1] + .055, .075])
            ra = (.125 * lw, .088 * lw, .070 * lw)
        par = "chest" if g == "f" else "hips"
        n1, n2, n3 = f"{g}u{s}", f"{g}l{s}", f"{g}p{s}"
        B(n1, par, S)
        B(n2, n1, E)
        B(n3, n2, Wp)
        A(n1, lambda P, S=S, E=E, ra=ra: cone(P, S, E, ra[0], ra[1]), lp0, k=joint(S, .10, .15, .03))
        A(n2, lambda P, E=E, Wp=Wp, ra=ra: cone(P, E, Wp, ra[1], ra[2]), lp0, k=.05)
        if K["foot"] == "hoof":
            pc = Wp + np.array([0, -.030, -.022])
            A(n3, lambda P, pc=pc: ellipsoid(P, pc, np.array([.068, .085, .056]), I), flat(col["paw"], .45), k=.02)
        elif K["foot"] == "nub":
            pc = Wp + np.array([0, -.030, -.012])
            A(n3, lambda P, pc=pc: ellipsoid(P, pc, np.array([.125, .135, .070]), I), lp0, k=.05)
            for j in (-1, 0, 1):
                A(n3, lambda P, c=pc + A3(j * .062, -.108 + .02 * abs(j), -.012): ellipsoid(P, c, (.030, .026, .034), I), flat(col["paw"], .4), k=.006, soft=.002)
        else:
            pc = Wp + np.array([0, -.052, -.012])
            A(n3, lambda P, pc=pc: ellipsoid(P, pc, np.array([.092, .125, .066]) * [lw, 1, 1], I), flat(col["paw"], g0), k=.035)
        m.legs[(g, s)] = (S, E, Wp, float(np.linalg.norm(E - S)), float(np.linalg.norm(Wp - E)))
    X.top = max(X.top, 0)
    if K.get("extra"):
        K["extra"](m, X)
    lo = np.array([-.95, HC[1] - HR[1] - MR[1] * 2 - .30, -.03])
    eartop = HC[2] + HR[2] * .62 + (.42 * el * hs if K["ear"] == "cat" else .2)
    hi = np.array([.95, max(tail2[1], RC[1] + RR[1]) + .45, max(X.top, tail2[2] + .2, eartop) + .08])
    m.box = (lo, hi)
    m.build(m.box, h=.010, cache=cache)
    m.floor = float(m.V[:, 2].min())
    m.mid_y = float((CC[1] + RC[1]) / 2)
    return m


def pose(m, p=None):
    p = dict(p or {})
    if m.K.get("sleepy") and p.get("eyes", "open") == "open":
        p["eyes"] = "shut"  # it sleep-walks: eyes closed in a peaceful arc unless something startles it
    return _q.pose(m, p)
