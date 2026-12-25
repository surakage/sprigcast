"""tfloat.py: Tamarind's two floaters. Auroray, a little manta ray that glides upright through the night sky like a kite,
its wings banded with the northern lights; and Lunatide, a moon jellyfish Guardian whose silver threads pull the tide.
Neither has legs: they hover. One set of pose keys turns both (tfloat_film.py plays them):
  root (x, y, z, yaw, pitch, roll); beat -1..1 (wings down..up / threads in..out); wave (phase of the ripple that runs
  out along the wings or down the threads, radians), amp (its size); arms {s: (forward, out)} (Auroray: that wing lifted
  as a whole; Lunatide: its two thicker arms); tail (yaw, up); look, blink, eyes, mouth ("shut", "open", "smile")."""
import math
import numpy as np
from model import *
from seal import _eye, R3

A3 = lambda *v: np.array(v, np.float64)
PINK = "#f2a0ae"
KINDS = {"auroray": dict(scale=1.0, fur=None), "lunatide": dict(scale=1.0, fur=None)}
MOUTHS = {"shut": [(-.060, .012), (-.03, -.012), (0, -.018), (.03, -.012), (.060, .012)], "smile": [(-.075, .022), (-.04, -.016), (0, -.028), (.04, -.016), (.075, .022)]}


def _mouth(pt, a, b, f, at, line):
    how = f["mouth"]
    if how == "open":
        d = ell2(a, b, 0, at - .012, .050, .044)
        pt.lay(edge(d, .005), "#3a2350")
        pt.lay(edge(np.maximum(ell2(a, b, 0, at - .038, .030, .018), d), .005), "#f08a96")
    else:
        pt.lay(edge(line2(a, b - at, curve2(MOUTHS.get(how, MOUTHS["shut"]))) - .010, .005), line)


def build(kind="auroray", cache=None):
    m = (ray if kind == "auroray" else jelly)()
    m.kind, m.K = kind, KINDS[kind]
    m.build(m.box, h=.010, cache=cache)
    m.mid_y = 0.0
    return m


def ray():
    m = Model("auroray")
    I = Frame()
    B, A = m.bone, m.add
    C = A3(0, 0, .98)
    R = A3(.40, .19, .40)
    m.C = C
    navy, deep, sky, belly, teal, green, violet = "#2f4488", "#1c2a60", "#a9d6ff", "#eaf4ff", "#3fd0b0", "#8ff0a0", "#9a78f5"
    B("body", None, C)
    hb = Ball(I, C, R)
    f = m.face
    f.update(look=(0, 0), blink=0, eyes="open", mouth="shut")

    def stars(pt, P):
        h = np.sin(P[:, 0] * 71.3 + P[:, 2] * 37.7) * np.sin(P[:, 2] * 53.1 - P[:, 0] * 29.9)
        pt.lay(edge(.965 - h, .012) * (P[:, 1] > .02), "#fff6c0", .4)

    def body_paint(P):
        a, b = hb.ab(P)
        x = np.abs(a)
        pt = Paint(len(P), navy, .22)
        front = np.clip((-(P[:, 1] - C[1]) + .03) / .05, 0, 1)
        pt.lay(front * edge(ell2(a, b, 0, -.05, .34, .40), .05), belly)
        pt.lay(front * .8 * edge(ell2(x, b, .245, .00, .070, .044), .03), PINK)
        _mouth(pt, a, b, f, -.045, "#1a2450")
        for j in range(3):  # gill lines low on the belly
            pt.lay(front * edge(np.maximum(np.abs(b + .21 + .045 * j) - .006, x - .11 + .02 * j), .004) * (x > .035), "#a9c8ee")
        stars(pt, P)
        return pt.c
    A("body", lambda P: ellipsoid(P, C, R, I), body_paint)
    A("body", lambda P: ellipsoid(P, C + A3(0, .0, .26), (.27, .17, .20), I), body_paint, k=.20)  # a rounder brow
    for s in (-1, 1):
        _eye(m, hb, s, .165, .135, .100, .120, belly)
    # wings: three joints a side, a flat tapering triangle
    m.wings = {}
    for s in (-1, 1):
        pts = [C + A3(s * .22, .02, .06), C + A3(s * .58, .04, .06), C + A3(s * .92, .06, .00), C + A3(s * 1.24, .08, -.12)]
        rad = [.33, .25, .15, .03]
        for j in range(3):
            B(f"w{s}{j}", "body" if j == 0 else f"w{s}{j - 1}", pts[j])

        def wing_paint(P, s=s):
            u = np.abs(P[:, 0] - C[0])
            z = P[:, 2] - C[2]
            pt = Paint(len(P), navy, .22)
            wv = .05 * np.sin(z * 13 + u * 4)
            for lo, col in ((.40, violet), (.60, teal), (.80, green)):
                pt.lay(edge(np.abs(u + wv - lo - .05) - .055, .03) * .92, col, .30)
            pt.lay(np.clip((u - 1.08) / .10, 0, 1), deep)
            pt.lay(np.clip((.34 - u) / .10, 0, 1) * np.clip((-(P[:, 1]) + .02) / .04, 0, 1) * .8, belly)
            stars(pt, P)
            return pt.c

        def wing_w(P, s=s, pts=pts):
            u = np.abs(P[:, 0]) - .22
            t = np.clip(u / 1.02, 0, 1) * 3
            return {"body": np.clip(.35 - t, 0, 1), f"w{s}0": np.clip(1 - np.abs(t - .75) / .75, 0, 1), f"w{s}1": np.clip(1 - np.abs(t - 1.6) / .8, 0, 1), f"w{s}2": np.clip((t - 1.8) / .8, 0, 1)}
        A(wing_w, lambda P, pts=pts, rad=rad: tube(P, pts, rad, .10, (1, .16, 1)), wing_paint, k=.12)
        m.wings[s] = pts
        # the lobes at its brow: a manta's head fins, curled like little horns
        l0 = C + A3(s * .15, -.10, .40)
        B(f"lobe{s}", "body", l0)
        A(f"lobe{s}", lambda P, l0=l0, s=s: tube(P, (l0 - A3(0, 0, .05), l0 + A3(s * .03, -.03, .13), l0 + A3(s * .09, -.07, .20)), [.070, .055, .030], .03), flat(navy, .22), k=.06)
    tp = [C + A3(0, .08, -.34), C + A3(.02, .16, -.52), C + A3(.08, .22, -.70), C + A3(.18, .24, -.86)]
    for j in range(3):
        B(f"tail{j}", "body" if j == 0 else f"tail{j - 1}", tp[j])
        A(f"tail{j}", lambda P, a=tp[j], b=tp[j + 1], ra=(.050, .034, .024)[j], rb=(.034, .024, .012)[j]: cone(P, a, b, ra, rb), flat(deep, .22), k=.04)
    A("tail2", lambda P: ellipsoid(P, tp[3], (.035, .035, .035), I), flat("#fff6c0", .5), k=.01)  # a star at its tail tip
    m.box = ((-1.40, -.45, .0), (1.40, .55, 1.72))
    m.tall = 1.62
    m.tp = tp
    return m


def jelly():
    m = Model("lunatide")
    I = Frame()
    B, A = m.bone, m.add
    C = A3(0, 0, 1.22)
    R = A3(.56, .52, .46)
    m.C = C
    pale, rim, deepc, silver, moon = "#e3e6ff", "#a9aef0", "#7f86dc", "#eef1fb", "#ffe9a0"
    B("body", None, C)
    hb = Ball(I, C, R)
    f = m.face
    f.update(look=(0, 0), blink=0, eyes="open", mouth="shut")

    def bell_paint(P):
        a, b = hb.ab(P)
        x = np.abs(a)
        q = P - C
        pt = Paint(len(P), pale, .30)
        pt.lay(np.clip((-.06 - q[:, 2]) / .12, 0, 1) * .85, rim)
        pt.lay(np.clip((q[:, 2] - .30) / .16, 0, 1) * .35, "#ffffff")
        pt.lay(.8 * edge(ell2(x, b, .27, -.085, .075, .046), .03), "#ffb1d4")
        _mouth(pt, a, b, f, -.115, "#2d2a5a")
        # a crescent moon on its brow, horns up
        d = np.maximum(ell2(a, b, 0, .285, .105, .105), -ell2(a, b, 0, .335, .105, .100))
        pt.lay(edge(d, .005), moon, .45)
        for sx, sz in ((-.30, .30), (.30, .33), (-.42, .12), (.44, .14)):  # small stars
            pt.lay(edge(np.hypot(a - sx, b - sz) - .016, .005), "#fffbe0", .45)
        return pt.c

    def bell(P):
        q = P - C
        ang = np.arctan2(q[:, 0], q[:, 1])
        d = ellipsoid(P, C, R, I)
        d = smax(d, -(q[:, 2] + .16 - .022 * np.cos(ang * 10)), .05)  # open below, with a scalloped hem
        return d
    A("body", bell, bell_paint)
    A("body", lambda P: ellipsoid(P, C + A3(0, 0, -.14), (.36, .33, .14), I), flat(deepc, .30), k=.05)  # the underside
    for s in (-1, 1):
        _eye(m, hb, s, .175, .035, .108, .128, pale)
    # silver threads: six long thin ones round the hem; two thicker arms at the sides
    m.threads, m.arms = [], {}
    for j in range(6):
        an = (j + .5) / 6 * math.tau
        o = A3(math.sin(an) * .33, math.cos(an) * .30, -.20)
        p0 = C + o
        ln = .78 + .10 * math.cos(j * 2.1)
        pts = [p0, p0 + A3(o[0] * .10, o[1] * .10, -ln / 3), p0 + A3(o[0] * .06, o[1] * .06, -2 * ln / 3), p0 + A3(o[0] * .12, o[1] * .12, -ln)]
        for q_ in range(3):
            B(f"t{j}{q_}", "body" if q_ == 0 else f"t{j}{q_ - 1}", pts[q_])
            A(f"t{j}{q_}", lambda P, a=pts[q_], b=pts[q_ + 1], ra=(.030, .024, .020)[q_], rb=(.024, .020, .014)[q_]: cone(P, a, b, ra, rb), flat(silver, .62), k=.02)
        A(f"t{j}2", lambda P, c=pts[3]: ellipsoid(P, c, (.034, .034, .040), I), flat(moon, .5), k=.01)  # a bead of moonlight
        m.threads.append((an, pts))
    for s in (-1, 1):
        S = C + A3(s * .40, -.10, -.16)
        E = S + A3(s * .12, -.03, -.24)
        T = E + A3(s * .04, -.02, -.24)
        B(f"arm{s}", "body", S)
        B(f"fore{s}", f"arm{s}", E)
        A(f"arm{s}", lambda P, S=S, E=E: cone(P, S + A3(0, 0, .04), E, .060, .050), flat(rim, .30), k=.05)
        A(f"fore{s}", lambda P, E=E, T=T: cone(P, E, T, .050, .040), flat(rim, .30), k=.03)
        A(f"fore{s}", lambda P, T=T: ellipsoid(P, T, (.058, .058, .058), I), flat(pale, .30), k=.02)
        m.arms[s] = (S, E, T)
    m.box = ((-.95, -.80, .10), (.95, .80, 1.80))
    m.tall = 1.70
    return m


def pose(m, p=None):
    p = p or {}
    g = p.get
    x, y, z, yaw, pitch, roll = g("root", (0, 0, 0, 0, 0, 0))
    beat, wave, amp = g("beat", 0.0), g("wave", 0.0), g("amp", 0.0)
    local = {}
    if m.kind == "auroray":
        for s in (-1, 1):
            fw, out = g("arms", {}).get(s, (0, 0))
            for j in range(3):
                a = beat * (.42, .34, .30)[j] + amp * math.sin(wave - j * 1.1) * (.5, .8, 1.0)[j] + out * (.6, .3, .2)[j]
                local[f"w{s}{j}"] = R3(yaw=-s * fw * (.5 if j == 0 else .2)) @ R3(roll=-s * a)
            local[f"lobe{s}"] = R3(pitch=.25 * beat, roll=-s * (.2 * amp * math.sin(wave) + .3 * out))
        ty, tu = g("tail", (0, 0))
        for j in range(3):
            local[f"tail{j}"] = R3(yaw=0, pitch=-tu * .4, roll=ty * .4 + .25 * amp * math.sin(wave - 1 - j))
    else:
        for j, (an, _pts) in enumerate(m.threads):
            ax = A3(math.cos(an), -math.sin(an), 0)  # swings the thread outward from the middle
            ty, tu = g("tail", (0, 0))
            for q_ in range(3):
                a = beat * (.30, .10, -.12)[q_] + amp * math.sin(wave - q_ * 1.2 + j * .9) * (.25, .35, .45)[q_] + tu * .2
                local[f"t{j}{q_}"] = about(ax, -a).astype(np.float64) @ R3(roll=ty * .25)
        for s in (-1, 1):
            fw, out = g("arms", {}).get(s, (0, 0))
            local[f"arm{s}"] = R3(pitch=-fw) @ R3(roll=-s * (out + .25 * beat))
            local[f"fore{s}"] = R3(roll=-s * (.35 * out + .2 * amp * math.sin(wave + s)))
    Rr = R3(yaw, pitch, roll)
    G = m.fk(local, (Rr, np.array([x, y, z]) + m.C - Rr @ m.C))
    m.face.update(look=g("look", (0, 0)), blink=g("blink", 0), eyes=g("eyes", "open"), mouth=g("mouth", "shut"))
    V, A = m.skin(G)
    m.G = G
    return V, A
