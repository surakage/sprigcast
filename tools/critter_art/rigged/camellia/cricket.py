"""Sparket and Bonfiricket (KIND=sparket|bonfiricket): a green cricket whose feelers end in sparks, and the dark
cricket it grows into, whose wings blaze like a campfire. A real cricket's build: big head, long body, four walking
legs and two big jumping legs, long feelers. Its own six-legged rig (the beetles' kind; BUG=cricket for beetle_film)."""
import os
import math
import numpy as np
from model import *
from raccoon import _eye, SHAPES  # noqa: F401
from ckit import mouth

KIND = os.environ.get("KIND", "sparket")
BIG = KIND == "bonfiricket"
NAME, GAIT = KIND, "six"
TALL = 1.90 if BIG else 1.46
if BIG:
    GREEN, PALE, DARK, FACE, WING, WING2 = "#51423c", "#ff9a4a", "#2c2321", "#75605a", "#ff6a2b", "#ffd257"
else:
    GREEN, PALE, DARK, FACE, WING, WING2 = "#7ab84a", "#c4e88a", "#4a7a2a", "#9fd468", "#a5e07a", "#6fb84e"
BLUSH, SPARK, SPARK2 = "#f29aa8", "#ffe14a", "#ff9a2b"
FUR = None
I = Frame()
HC, HR = (0, -.46, .86), (.45, .42, .43)
LEGS = {}
for s in (-1, 1):
    for i, (y, dy) in enumerate(((-.16, -.18), (.14, .04))):
        hip = np.array([s * .26, y, .56])
        knee = np.array([s * .56, y + dy * .6, .54])
        foot = np.array([s * .64, y + dy, .0])
        LEGS[(s, i)] = dict(H=hip, K=knee, F=foot, L1=float(np.linalg.norm(knee - hip)), L2=float(np.linalg.norm(foot - knee)))
    hip, knee, foot = np.array([s * .27, .40, .66]), np.array([s * .50, .74, 1.20]), np.array([s * .56, .92, .0])
    LEGS[(s, 2)] = dict(H=hip, K=knee, F=foot, L1=float(np.linalg.norm(knee - hip)), L2=float(np.linalg.norm(foot - knee)), up=True)
WING_AT = np.array([0, .02, 1.02])
VIEWS = ((0.0, 0), (.6, 0), (1.45, 0), (math.pi * .82, 0), (.45, 1))


def build(cache=None):
    m = Model(NAME)
    hb = Ball(I, HC, HR)
    B = m.bone
    B("body", None, (0, .1, .70))
    B("head", "body", (0, -.14, .80))
    B("fern", "body", WING_AT)
    B("fern2", "fern", WING_AT + (0, .30, .10))
    for s in (-1, 1):
        B(f"ant{s}", "head", (s * .16, -.52, 1.22))
        for i in range(3):
            L = LEGS[(s, i)]
            B(f"legU{s}{i}", "body", L["H"])
            B(f"legF{s}{i}", f"legU{s}{i}", L["K"])
    f = m.face
    f.update(look=(0, 0), blink=0, eyes="open", mouth="shut")
    A = m.add

    def body_paint(P):
        y, z = P[:, 1], P[:, 2]
        pt = Paint(len(P), GREEN, .25)
        pt.lay(.7 * edge(np.abs((y + .5) % .19 - .095) - .012, .008) * (y > .25), DARK, .25)  # the rings of its tail end
        pt.lay(edge(z - .60, .04), PALE, .2)  # a pale belly
        return pt.c

    def head_paint(P):
        a, b = hb.ab(P)
        xx = np.abs(a)
        pt = Paint(len(P), GREEN, .12)
        pt.lay(.75 * edge(ell2(xx, b, 0, -.10, .34, .26), .08), FACE, .12)
        pt.lay(.85 * edge(ell2(xx, b, .32, -.17, .085, .05), .035), BLUSH, .12)
        mouth(pt, f, a, b, -.185, w=.055, dip=.022, col="#1f1a10")
        return pt.c

    if BIG:  # the grown cricket: a heavy charred body like a burning log, a spiked shield over its shoulders, tail prongs
        def log_paint(P):
            x, y, z = P[:, 0], P[:, 1], P[:, 2] - .80
            ang = np.arctan2(z, x)
            pt = Paint(len(P), GREEN, .15)
            pt.lay(.8 * edge(np.abs((ang * 3 + np.sin(y * 9) * .5) % 1.0 - .5) - .10, .05), DARK, .15)  # bark
            pt.lay(.9 * edge(np.abs((y * 2.6 + np.sin(ang * 3) * .35) % 1.0 - .5) - .035, .02) * (y > .30), "#ff7a2b", .5)  # ember cracks
            pt.lay(edge(1.14 - y, .01), "#e8c08a", .1)  # the sawn end
            pt.lay(.7 * edge(np.abs(np.hypot(x, z) % .11 - .055) - .012, .008) * edge(1.14 - y, .01), "#b07a48", .1)
            pt.lay(.9 * edge(P[:, 2] - .58, .05) * (y < 1.1), PALE, .5)  # its belly glows
            return pt.c
        A("body", lambda P: np.maximum(np.hypot(P[:, 0], P[:, 2] - .80) - .33, np.abs(P[:, 1] - .66) - .52) - .03, log_paint, k=.02)
        A("body", lambda P: ellipsoid(P, (0, .00, .84), (.42, .40, .40), I), flat(DARK, .25), k=.06)
        for s in (-1, 1):
            A("body", lambda P, s=s: cone(P, (s * .30, -.02, 1.02), (s * .62, .06, 1.30), .12, .03), flat(DARK, .25), k=.05)  # shoulder spikes
            A("body", lambda P, s=s: cone(P, (s * .18, 1.12, .86), (s * .34, 1.50, 1.12), .07, .025), flat(DARK, .25), k=.04)  # tail prongs
            A("body", lambda P, s=s: ellipsoid(P, (s * .34, 1.50, 1.12), (.05, .05, .05), I), flat(SPARK2, .6), k=.01, soft=.003)
            mp = spline([(s * .30, -.70, .66), (s * .36, -.96, .60), (s * .20, -1.12, .58), (s * .06, -1.10, .60)], 8)  # ember-tipped jaws
            A("head", lambda P, mp=mp: tube(P, mp, np.linspace(.075, .03, 9), .0), flat(DARK, .3), k=.04)
            A("head", lambda P, mp=mp: ellipsoid(P, np.asarray(mp[-1]), (.045, .045, .045), I), flat(SPARK2, .6), k=.01, soft=.003)
    else:
        A("body", lambda P: ellipsoid(P, (0, .02, .78), (.34, .42, .33), I), body_paint, k=.05)
        A("body", lambda P: ellipsoid(P, (0, .52, .74), (.29, .54, .27), I), body_paint, k=.10)
    A("head", lambda P: ellipsoid(P, HC, HR, I), head_paint, k=.04)
    for s in (-1, 1):
        A("head", lambda P, s=s: ellipsoid(P, (s * .20, -.52, .76), (.25, .24, .20), I), head_paint, k=.18)
        _eye(m, hb, s, .22, .05, .118, .142, lid_col=DARK, iris=("#2a1c0c", "#b06a22") if BIG else ("#1f2a10", "#6a8a2a"))
        ap = spline([(s * .16, -.52, 1.20), (s * .26, -.56, 1.52), (s * .40, -.36, 1.80), (s * .52, -.02, 1.90)], 10)

        def ant_w(P, s=s):
            return {f"ant{s}": np.ones(len(P), F)}
        A(ant_w, lambda P, ap=ap: tube(P, ap, np.linspace(.034, .024, 11), .0), flat(DARK, .2), k=.02, soft=.004)
        A(ant_w, lambda P, ap=ap: ellipsoid(P, np.asarray(ap[-1]), (.062, .062, .062), I), flat(SPARK2 if BIG else SPARK, .6), k=.01, soft=.003)
        for i in range(3):
            L = LEGS[(s, i)]
            H, K, Ft = L["H"], L["K"], L["F"]
            if i < 2:
                A(f"legU{s}{i}", lambda P, H=H, K=K: cone(P, H, K, .075, .060), flat(DARK, .3), k=.04)
                A(f"legF{s}{i}", lambda P, K=K, Ft=Ft: cone(P, K, Ft + (0, 0, .05), .060, .046), flat(DARK, .3), k=.02)
            else:  # the jumping leg: a fat thigh up to a high knee, a long thin shin down to the ground
                A(f"legU{s}{i}", lambda P, H=H, K=K: cone(P, H, K, .185 if BIG else .150, .095 if BIG else .085), flat(GREEN, .25), k=.06)
                A(f"legF{s}{i}", lambda P, K=K, Ft=Ft: cone(P, K, Ft + (0, 0, .05), .070, .048), flat(DARK, .3), k=.02)
            A(f"legF{s}{i}", lambda P, Ft=Ft, s=s: ellipsoid(P, Ft + (s * .02, -.04, .04), (.07, .10, .045), I), flat(DARK, .3), k=.03)

    def wing_w(P):
        t = np.clip((P[:, 1] - .25) / .30 + (P[:, 2] - 1.25) / .4 * BIG, 0, 1)
        return {"fern": 1 - t, "fern2": t}
    if BIG:
        # wings of fire: three flames standing along its back, a pale core in each
        for (y, h, r, tag) in ((.10, .90, .26, wing_w), (.50, 1.18, .32, wing_w), (.90, .78, .24, wing_w), (-.38, .46, .15, 'head')):
            base = np.array([0, y, 1.06 if tag is wing_w else 1.20])

            def flame(P, base=base, h=h, r=r, kk=1.0):
                q = P - base
                t = np.clip(q[:, 2] / (h * kk), 0, 1)
                bend = .10 * np.sin(t * 2.6) * h  # the tip licks back
                rad = r * kk * (np.sin(np.pi * np.clip(t * .86 + .14, 0, 1)) ** .8) * (1 - .25 * t) + .012
                d = np.hypot(q[:, 0], (q[:, 1] - bend) * 1.5) - rad
                return np.maximum(np.maximum(d, -q[:, 2] - .02), q[:, 2] - h * kk) * .6

            def fl_paint(P, base=base, h=h, r=r):
                q = P - base
                t = np.clip(q[:, 2] / h, 0, 1)
                core = np.hypot(q[:, 0] / (r * .55), (q[:, 2] - h * .30) / (h * .34)) - 1
                return Paint(len(P), WING, .5).lay(.8 * t ** 1.5, "#ff9a3a", .5).lay(edge(core * .1, .03) * (P[:, 1] < base[1] + .2), WING2, .6).c
            A(tag, flame, fl_paint, k=.03, soft=.006)
    else:
        for s in (-1, 1):  # leaf-green wings folded along its back
            def wp(P, s=s):
                x, y = P[:, 0] - s * .13, P[:, 1] - .42
                pt = Paint(len(P), WING, .2)
                pt.lay(.8 * edge(np.abs((y + np.abs(x) * 1.2) % .17 - .085) - .012, .008), WING2, .2)
                pt.lay(.8 * edge(np.abs(x) - .012, .008), WING2, .2)
                return pt.c
            A(wing_w, lambda P, s=s: ellipsoid(P, (s * .14, .42, 1.02), (.19, .56, .06), Frame((0, 0, 0), rot())), wp, k=.02, soft=.004)
    m.box = ((-1.15, -1.25, -.03), (1.15, 1.70, 2.50))
    m.tall = 2.0
    return m.build(m.box, cache=cache)


def pose(m, p=None):
    """The beetles' pose keys: body (x, y, z, yaw, pitch, roll), head (yaw, nod, tilt), fern (sway, nod) which here
    lifts and shivers the wings (or the fire), ant {side: tip}, feet / feet_rel {(side, i): ...}, and the face."""
    p = p or {}
    g = p.get
    bx, by, bz, yaw, pitch, roll = g("body", (0, 0, 0, 0, 0, 0))
    sway, fnod = g("fern", (0, 0))
    lift = .35 * abs(sway) + .5 * max(0.0, -fnod)
    local = {"body": rot(yaw=yaw, pitch=-pitch, roll=roll), "head": rot(*g("head", (0, 0, 0))), "fern": rot(pitch=lift * .5, roll=sway * (.5 if BIG else .12)),
             "fern2": rot(pitch=lift * .5, roll=sway * (.5 if BIG else .12))}
    for s in (-1, 1):
        a = g("ant", {}).get(s, 0)
        local[f"ant{s}"] = rot(roll=s * a * .6, pitch=a * .5)
    G = m.fk(local, (np.eye(3), np.array([bx, by, bz], np.float64)))
    Rb, tb = G["body"]
    feet = g("feet", {})
    for key, L in LEGS.items():
        s, i = key
        Hw = Rb @ L["H"] + tb
        T = np.asarray(feet.get(key, L["F"]), np.float64)
        if key in g("feet_rel", {}):
            T = Rb @ (L["F"] + np.asarray(g("feet_rel")[key], np.float64)) + tb
        pole = Rb @ (np.array([s * .5, .6, 2.0]) if L.get("up") else np.array([s * 1.0, 0, 1.2]))
        Kn, T = reach(Hw, T, L["L1"], L["L2"], pole)
        Ru = between(Rb @ (L["K"] - L["H"]), Kn - Hw) @ Rb
        Rf = between(Ru @ (L["F"] - L["K"]), T - Kn) @ Ru
        m.rehang(G, f"legU{s}{i}", Ru, [f"legF{s}{i}"])
        m.rehang(G, f"legF{s}{i}", Rf)
    m.face.update(look=g("look", (0, 0)), blink=g("blink", 0), eyes=g("eyes", "open"), mouth=g("mouth", "shut"))
    return m.skin(G)


def HELLO(m):
    L = LEGS[(-1, 0)]
    return {"body": (0, 0, .05, 0, .22, 0), "head": (0, -.1, .08), "fern": (.5, 0), "ant": {-1: .3, 1: .2},
            "feet_rel": {(-1, 0): tuple(L["H"] + (-.44, -.20, .58) - L["F"])}, "eyes": "happy", "mouth": "open"}


def MOVE(F, action, i, n):
    """What a cricket does its own way: it runs in long leaps off its jumping legs, and it fights by spinning round
    and kicking out with both of them. Everything else is the six-legged moves it shares with the beetles."""
    if action == "run":
        c = F.base()
        b = c["body"]
        u = i / n
        crouch = F.keyed([(0, .6), (.12, 1), (.22, 0), (.80, 0), (.90, .8), (1, .6)], u)
        fly = math.sin(math.pi * F.cl((u - .16) / .68)) if .16 < u < .84 else 0.0
        b[2] = -.14 * crouch
        b[4] = .10 * fly - .10 * crouch + .16 * F.keyed([(0, 0), (.2, 1), (.5, 0), (.8, -1), (1, 0)], u)
        c["lift"] = 20 * fly
        c["sx"], c["sy"] = 1 + .05 * fly - .03 * crouch, 1 - .03 * fly + .03 * crouch
        for key, L in LEGS.items():
            if key[1] == 2:  # the jumping legs shoot out straight behind, then swing in again to land
                c["feet_rel"][key] = tuple(np.array([-key[0] * .10, .42, .50]) * fly)
            else:
                c["feet_rel"][key] = tuple(np.array([-key[0] * .12, -.10, .26]) * fly)
        c["fern"] = [.3 * fly, -.5 * fly]
        c["ant"] = {s: .35 * fly for s in (-1, 1)}
        c["mouth"] = "open" if fly > .3 else "shut"
        c["look"] = (.2, 0)
        return c
    if action == "ko" and BIG:  # with a fire on its back it cannot land upside down: it topples onto its side
        c = F.chat("ko", i, n)
        b = c["body"]
        w = b[4] / math.pi
        b[5], b[4] = float(os.environ.get("KOROLL", "1")) * math.pi / 2 * w, 0.0
        b[2] = .22 * math.sin(math.pi * w) - .40 * w
        c["fern"] = [0, 0]
        return c
    if action == "punch":
        c = F.base()
        b, h = c["body"], c["head"]
        u = i / (n - 1)
        spin = F.keyed([(0, 0), (.30, 1), (.66, 1), (1, 0)], u)
        kick = F.keyed([(0, 0), (.30, 0), (.48, 1), (.60, .85), (.78, 0), (1, 0)], u)
        c["yaw"] = 1.0 + math.pi * spin
        b[4] = -.30 * kick  # head down, tail up, both jumping legs out behind
        b[2] = .05 * kick - .05 * math.sin(math.pi * spin) * (1 - kick)
        h[1] = -.25 * kick
        for s in (-1, 1):
            c["feet_rel"][(s, 2)] = tuple(np.array([-s * .12, .46, .78]) * kick)
        c["along"] = 12 * kick
        c["fern"] = [.4 * kick, -.6 * kick]
        c["ant"] = {s: .3 * kick for s in (-1, 1)}
        c["mouth"] = "open" if kick > .3 else "shut"
        c["sx"] = 1 + .04 * kick
        return c
    return None
