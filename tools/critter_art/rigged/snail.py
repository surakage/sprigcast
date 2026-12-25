"""The garden snail family: Lichenail (a little snail whose spiral shell wears a cap of moss with a clover on it),
Terrashell (its shell is a glass jar with a tiny garden inside, a cork in the top), Greenhaven (it carries a whole
greenhouse on its back). A snail has no arms or legs: a soft foot that ripples along the ground, a neck, a round
head with two feelers. It rides the raccoon's skeleton so the shared tools can turn it: hips = the foot, chest = the
neck, head, ears = the feelers, tail0-3 = the back of the foot, and the shell rocks on the bone the tools call legU1
(pose key "shell"). The arm and other leg bones are there but carry nothing."""
import math, os
import numpy as np
from model import *
from sculpt import box
import raccoon as RC
from raccoon import joint, SHAPES
from flower import petal
from grow import grow

KIND = os.environ.get("SNAIL", "lichenail")
NAME = KIND
KIT, MID, ELDER = KIND == "lichenail", KIND == "terrashell", KIND == "greenhaven"
SKIN, BELLY, TIP, PINK = "#f2d39b", "#fbf0d6", "#dfae6e", "#f3a19a"
SHELL, SHELL2, MOSS, MOSS2, CLOVER = "#c08556", "#8f5a3a", "#79b24c", "#5c9a3c", "#4fa04a"
GLASS, FRAME, SOIL, CORK = "#d3ecec", "#f4f6ef", "#7a5236", "#c49a62"
HS = {"lichenail": 1.0, "terrashell": .80, "greenhaven": .92}[KIND]
LONG = 1.32 if ELDER else 1.0  # the elder is a long, trailing snail
TALL = {"lichenail": 1.38, "terrashell": 1.62, "greenhaven": 1.90}[KIND]
GAIT = "glide"
NECK = np.array([0, -.42, .80], np.float32)
HC, HR = (0, -.46, 1.13), (.53, .49, .47)
ARM = {s: dict(S=np.array([s * .05, -.40, .60]), d=np.array([s * .766, 0, -.643]), L1=.05, L2=.05) for s in (-1, 1)}
SC = np.array({"lichenail": (0, .50, .80), "terrashell": (0, .52, .86), "greenhaven": (0, .58, .77)}[KIND], np.float32)  # the shell's middle
FUR = {"length": .030, "count": 9000, "kids": 14} if KIT else None


def sprouts(a, b, pt, R=1.0):
    """A little garden painted as seen through glass: soil, sprouts, two flowers. a: round, b: up (both in units)."""
    w = np.sin(a * 9) * .012
    pt.lay(edge(b + .20 * R + w, .01), SOIL, .5)
    pt.lay(edge(b + .27 * R + w, .01), "#5e3d28", .5)
    for x0, h, lean, fl in ((-.42, .30, .05, None), (-.26, .40, -.04, "#f58fb0"), (-.08, .26, .06, None), (.10, .44, .03, "#f6c945"), (.28, .30, -.06, None), (.44, .36, .04, "#f58fb0")):
        x0, h = x0 * R, h * R
        top = (x0 + lean, -.20 * R + h)
        pt.lay(edge(line2(a, b, [(x0, -.22 * R), (x0 + lean * .4, -.20 * R + h * .5), top]) - .011, .005), "#5aa046", .5)
        for sg in (-1, 1):
            pt.lay(edge(ell2(a, b, x0 + lean * .4 + sg * .045, -.20 * R + h * .52, .045, .022, sg * .6), .006), "#6fb557", .5)
        if fl:
            for k_ in range(5):
                pt.lay(edge(ell2(a, b, top[0] + .036 * math.cos(k_ * 1.257), top[1] + .036 * math.sin(k_ * 1.257), .028, .028), .006), fl, .5)
            pt.lay(edge(ell2(a, b, top[0], top[1], .018, .018), .005), "#fff3c4", .5)
    return pt


def build(cache=None):
    m = Model(NAME)
    I = Frame()
    hb = Ball(I, HC, HR)
    B = m.bone
    B("hips", None, (0, .10, .20))
    B("chest", "hips", (0, -.36, .30))
    B("head", "chest", tuple(NECK))
    hp = lambda p: NECK + (np.asarray(p, np.float32) - NECK) * HS
    hx = lambda P: (P - NECK) / HS + NECK

    def HA(bone, fn, paint, **kw):
        m.add(bone, lambda P: fn(hx(P)) * HS, lambda P: paint(hx(P)), **kw)
    m.HA = HA
    fb = {s: hp((s * .24, -.44, 1.52)) for s in (-1, 1)}
    ft = {s: hp((s * (.40 if KIT else .50), -.47, 1.90 if KIT else 2.12)) for s in (-1, 1)}
    for s in (-1, 1):
        a = ARM[s]
        a["E"] = a["S"] + a["L1"] * a["d"]
        a["Wr"] = a["E"] + a["L2"] * a["d"]
        a["toes"] = []
        B(f"ear{s}", "head", tuple(fb[s]))
        B(f"armU{s}", "chest", a["S"])
        B(f"armF{s}", f"armU{s}", a["E"])
        B(f"hand{s}", f"armF{s}", a["Wr"])
        for i in range(4):
            B(f"toe{s}{i}", f"hand{s}", a["Wr"])
            a["toes"].append((a["Wr"], a["Wr"] + .01))
        B(f"legU{s}", "hips", (0, .40, .34) if s > 0 else (0, .1, .2))
        B(f"foot{s}", f"legU{s}", (0, .40, .30) if s > 0 else (0, .1, .15))
    tp = spline([(0, .50, .15), (0, .50 + .28 * LONG, .14), (0, .50 + .52 * LONG, .11), (0, .50 + .72 * LONG, .08), (0, .50 + .88 * LONG, .05)], 12)
    for i in range(4):
        B(f"tail{i}", "hips" if i == 0 else f"tail{i - 1}", tp[i * 3])
    f = m.face
    f.update(look=(0, 0), blink=0, eyes="open", mouth="shut")
    mouth = curve2([(-.062, -.215), (-.032, -.242), (0, -.224), (.032, -.242), (.062, -.215)])

    def skin(P):
        pt = Paint(len(P), SKIN, .10)
        pt.lay(np.clip((.16 - P[:, 2]) / .10, 0, 1) * .8, BELLY, .10)  # the pale edge of the foot
        q = P * 34
        sp = np.sin(q[:, 0] * 1.3 + np.sin(q[:, 1] * 1.7) * 2) * np.sin(q[:, 1] * 1.1 + np.sin(q[:, 2] * 1.9) * 2)
        pt.lay(np.clip(sp - .55, 0, 1) * .5, TIP, .10)  # a few soft freckles
        return pt

    def head_paint(P):
        a, b = hb.ab(P)
        x = np.abs(a)
        pt = Paint(len(P), SKIN, .10)
        pt.lay(.8 * edge(ell2(x, b, .40, -.17, .10, .06), .035), PINK)
        if f["mouth"] == "open":
            d = np.maximum(ell2(a, b, 0, -.250, .055, .06), b + .218)
            pt.lay(edge(d), "#6b2530")
            pt.lay(edge(np.maximum(ell2(a, b, 0, -.290, .034, .024), d)), "#f08a96")
        else:
            pt.lay(edge(line2(a, b, mouth) - .010), "#8a5238")
        return pt.c

    A = m.add
    # the foot: long, low and soft, wider at the front, tapering to a tail that lies on the ground
    fp = spline([(0, -.66, .11), (0, -.36, .15), (0, .05, .17), (0, .50, .15)], 9)
    A("hips", lambda P: tube(P, fp, np.interp(np.linspace(0, 1, 10), [0, .35, 1], [.17, .30, .29]), .05, (1.15, 1, .62)), lambda P: skin(P).c)

    def tail_w(P):
        t = along(P, tp) * 4
        return {f"tail{i}": np.clip(1 - np.abs(t - (i + .9)) / 1.0, 0, 1) if i < 3 else np.clip(t - 2.9, 0, 1) for i in range(4)}
    A(tail_w, lambda P: tube(P, tp, np.interp(np.linspace(0, 1, 13), [0, .5, 1], [.29, .19, .06]), .05, (1.15, 1, .62)), lambda P: skin(P).c, k=.10)
    # the neck rises from the front of the foot
    A("chest", lambda P: cone(P, np.array([0, -.34, .26]), NECK + (0, 0, .02), .27, .24), lambda P: skin(P).c, k=.14)
    # head: a round ball with full cheeks, the big eyes on the face, two feelers with round tips on top
    HA("head", lambda P: ellipsoid(P, HC, HR, I), head_paint, k=.08)
    for s in (-1, 1):
        HA("head", lambda P, s=s: ellipsoid(P, (s * .24, -.55, 1.01), (.30, .29, .24), I), head_paint, k=.22)
        _eye(m, hb, s, .255, .03, .128, .153)
        fm = (fb[s] + ft[s]) / 2 + np.array([s * .03, 0, 0])
        A(f"ear{s}", lambda P, s=s, fm=fm: tube(P, np.array([fb[s] - (0, 0, .08), fm, ft[s]]), np.array([.060, .050, .046]) * HS, .02), flat(SKIN, .10), k=.04)
        A(f"ear{s}", lambda P, s=s: ellipsoid(P, ft[s], np.array((.085, .085, .085)) * HS), flat(TIP, .14), k=.02, soft=.01)
    if not KIT:  # a grown snail shows its second, shorter pair of feelers, low on the face
        for s in (-1, 1):
            l0, l1 = (s * .17, -.86, .98), (s * .26, -1.04, .90)
            HA("head", lambda P, l0=l0, l1=l1: cone(P, np.array(l0), np.array(l1), .050, .040), flat(SKIN, .10), k=.03)
            HA("head", lambda P, l1=l1: ellipsoid(P, l1, (.060, .060, .060)), flat(TIP, .14), k=.015, soft=.008)
    if ELDER:  # the elder's foot has a soft frilled edge, and a leaf grows at the tip of each feeler
        for j in range(9):
            y = -.50 + j * (.50 + .80 * LONG + .40) / 8
            for s in (-1, 1):
                w = .36 if y < .5 else .36 * max(.25, 1 - (y - .5) / (.95 * LONG))
                bone = "hips" if y < .5 else tail_w
                A(bone, lambda P, s=s, y=y, w=w: ellipsoid(P, (s * (w + .05), y, .06), (.15, .13, .055)), lambda P: skin(P).c, k=.05)
        for s in (-1, 1):
            petal(m, f"ear{s}", ft[s], ft[s] + np.array([s * .16, -.02, .24]) * HS, .11 * HS, (0, -1, .1), c1="#5c9a3c", c2="#8fcb5e", vein="#cfe8a8", th=.022, cup=.15)
    # the shell
    SB = "legU1"
    if KIT:
        r = np.array([.34, .54, .54], np.float32)

        def shell_paint(P):
            q = P - SC
            y, z = q[:, 1] + .04, q[:, 2] + .06
            rr, th = np.hypot(y, z), np.arctan2(z, -y)
            turns = (np.log(np.maximum(rr, .02) / .06) / .55 - th / math.tau)
            g = np.abs((turns % 1) - .5)
            pt = Paint(len(P), SHELL, .22)
            pt.lay(edge(.07 - g, .05) * np.clip((np.abs(q[:, 0]) - .05) / .1, 0, 1), SHELL2, .22)
            pt.lay(np.clip(1 - rr / .5, 0, 1) * .25, "#e2b386", .22)
            return pt.c
        A(SB, lambda P: ellipsoid(P, SC, r), shell_paint, k=.03)

        def moss_paint(P):
            n = np.sin(P[:, 0] * 31) * np.sin(P[:, 1] * 27 + 1.0) * np.sin(P[:, 2] * 35)
            return Paint(len(P), MOSS).lay(np.clip(.5 + 2.5 * n, 0, 1) * .55, MOSS2).c
        A(SB, lambda P: ellipsoid(P, SC + (0, .02, .44), (.27, .38, .15)), moss_paint, k=.04)
        for th in np.linspace(0, math.tau, 9, endpoint=False):
            c = SC + (.24 * math.cos(th), .02 + .36 * math.sin(th), .37 - .10 * abs(math.sin(th)))
            A(SB, lambda P, c=c: ellipsoid(P, c, (.09, .10, .075)), moss_paint, k=.05)
        # a clover: a stem and three round leaves, and a tiny white flower beside it
        c0 = SC + (.04, .10, .58)
        ct = c0 + (.03, -.02, .24)
        A(SB, lambda P: cone(P, c0, ct, .022, .018), flat(MOSS2, .06), k=.01, soft=.003)
        for k_ in range(3):
            d = np.array([math.cos(k_ * 2.094 + .5), -.25, math.sin(k_ * 2.094 + .5)]) * .085
            A(SB, lambda P, d=d: ellipsoid(P, ct + d, (.085, .03, .085)), flat(CLOVER, .06), k=.012, soft=.003)
        m.sc.short.append((ct, .22))
        f0 = SC + (-.12, -.18, .52)
        for k_ in range(5):
            d = np.array([math.cos(k_ * 1.257), math.sin(k_ * 1.257), 0]) * .05
            A(SB, lambda P, d=d: ellipsoid(P, f0 + d + (0, 0, .06), (.04, .04, .018)), flat("#ffffff", .06), k=.008, soft=.002)
        A(SB, lambda P: ellipsoid(P, f0 + (0, 0, .07), (.028, .028, .022)), flat("#f6c945", .1), k=.006, soft=.002)
        m.sc.short.append((f0, .14))
    elif MID:
        r = np.array([.50, .56, .56], np.float32)
        jb = Ball(I, tuple(SC), tuple(r))

        def jar_paint(P):
            a, b = jb.ab(P)
            a = ((a / .54 + math.pi / 2) % math.pi - math.pi / 2) * .54  # the same little garden on each side
            pt = Paint(len(P), GLASS, .55)
            sprouts(a, b, pt, 1.05)
            pt.lay(edge(ell2(a, b, -.30, .26, .030, .15, .5), .01) * .8, "#ffffff", .6)  # a streak of light on the glass
            return pt.c
        A(SB, lambda P: ellipsoid(P, SC, r), jar_paint, k=.03)
        A(SB, lambda P: cone(P, SC + (0, 0, .46), SC + (0, 0, .64), .27, .27), flat(GLASS, .55), k=.04)
        A(SB, lambda P: torus(P, SC + (0, 0, .64), .27, .035, I), flat("#bfe0e2", .55), k=.01, soft=.003)
        A(SB, lambda P: cone(P, SC + (0, 0, .62), SC + (0, 0, .78), .235, .26), flat(CORK, .03), k=.008, soft=.003)
    else:
        hw, hl, hh = .44, .54, .40
        gc = SC

        def gh_paint(P):
            q = P - gc
            x, y, z = q[:, 0], q[:, 1], q[:, 2]
            pt = Paint(len(P), GLASS, .55)
            a = np.where(np.abs(x) > hw - .04, y, x)  # along whichever wall this is
            sprouts(a * .9, z + .05, pt, .85)
            endw = np.abs(y) > hl - .04
            lines = np.minimum.reduce([np.where(endw, 9, np.abs(((y + hl) / (2 * hl / 3) + .5) % 1 - .5) * (2 * hl / 3)), np.abs(z - hh), np.hypot(np.abs(x) - hw, np.abs(y) - hl),
                                       np.abs(x) + np.where((z > hh) | endw, 0, 9), np.where(endw & (z > hh - .02), np.abs(np.abs(x) + (z - hh) - hw) * .707, 9)])
            pt.lay(edge(lines - .024, .006), FRAME, .12)
            pt.lay(edge(z + hh - .07, .006), "#8b6a4a", .08)  # the wooden base
            return pt.c
        A(SB, lambda P: box(P, gc, (hw, hl, hh), None, .03), gh_paint, k=.02)
        A(SB, lambda P: box(P, (0, 0, 0), (hw * .7071, hl, hw * .7071), Frame(tuple(gc + (0, 0, hh)), rot(roll=math.pi / 4)), .03), gh_paint, k=.01)
        A(SB, lambda P: box(P, gc + (0, 0, -hh - .02), (hw + .04, hl + .04, .05), None, .02), flat("#8b6a4a", .08), k=.01, soft=.004)
        A(SB, lambda P: ellipsoid(P, gc + (0, -hl - .01, hh + hw + .02), (.05, .05, .07)), flat("#f6c945", .3), k=.01, soft=.003)  # a little finial
    m.box = ((-.95, -1.25, -.03), (.95, 1.90, 2.30))
    m.arms, m.tall = ARM, 2.0
    m.build(m.box, cache=cache)
    if MID:  # Terrashell carries its head high on a long neck
        grow(m, .36, .30, .84, up=("head", "ear"))
    # a shell is hard: every point of its surface rides the shell bone alone, so glass and brick never stretch
    es = [(f(m.V), tag) for (kind, f, _p, _k, _s), tag in zip(m.sc.ops, m.tags) if kind == "add"]
    emin = np.minimum.reduce([e for e, _ in es])
    esh = np.minimum.reduce([e for e, tag in es if tag == SB])
    hard = esh <= emin + .012
    m.W[hard] = 0
    m.W[hard, list(m.bones).index(SB)] = 1
    return m


def _eye(m, hb, s, a, b, rx, rz):
    E = hb.frame(s * a, b, k=.985, face=.5)
    ry = rx * .6
    f = m.face
    top, bot, lid = hexc("#1c3a16"), hexc("#74b34e"), hexc(SKIN)

    def paint(P):
        q = E.local(P)
        u, v = q[:, 0] / rx, q[:, 2] / rz
        pt = Paint(len(P), "#17100f", .45)
        lx, lz = f["look"]
        cu, cv = lx * .13 - s * .03, -.02 + lz * .13
        r = np.hypot(u - cu, v - cv)
        t = np.clip((v - cv + .85) / 1.4, 0, 1)[:, None]
        t = t * t * (3 - 2 * t)
        pt.lay(edge((r - .86) * rx), top * t + bot * (1 - t))
        pt.lay(edge((r - .52) * rx), "#070405")
        pt.lay(edge((np.hypot(u - cu + .30, (v - cv - .34) * .9) - .25) * rx), "#ffffff", .2)
        pt.lay(edge((np.hypot(u - cu - .30, v - cv + .34) - .10) * rx), "#fff4e6", .2)
        how = f["eyes"]
        if how in SHAPES:
            pt.lay(edge((np.hypot(u, v) - 1.3) * rx), lid, .10)
            pt.lay(edge((line2(u * s, v, SHAPES[how]) - .09) * rx), "#7a4a30", .10)
        else:
            blink = max(f["blink"], .5 if how == "half" else 0)
            if blink > 0:
                d = (1 - 2 * blink) - v - .22 * u * u
                pt.lay(edge(d * rz), lid, .10)
                pt.lay(edge(np.abs(d * rz) - .010), "#7a4a30", .10)
        return pt.c
    m.HA("head", lambda P: ellipsoid(P, (0, ry * .5, 0), (rx, ry, rz), E), paint, k=.006, soft=.002, over=True)


def pose(m, p=None):
    """The raccoon's pose keys, less the limbs a snail has not got; "shell": how far the shell rocks forward."""
    p = dict(p or {})
    for k in ("hand", "hand_at", "paw", "pole", "roll", "open"):
        p.pop(k, None)
    p["leg"] = {1: -p.pop("shell", 0.0), -1: 0.0}
    return RC.pose(m, p)


TAIL_RUN = [0, 0]


def glide(m, i, n, fast=False):
    """A snail glides: a ripple runs along its foot, its neck stretches out ahead and draws back, the shell rocks a
    little after it and the feelers sway. In a hurry the ripple is quicker and the neck stays stretched: never fast."""
    a = i / n * math.tau * (2 if fast else 1)
    s_ = math.sin(a)
    f = .16 if fast else 0.0
    p = {"hips": (0, 0, 0, 0, 0), "chest": (0, .12 * s_ + f, 0), "head": (0, -.10 * s_ - f * .8, 0), "tail": (.18 * math.sin(a - 1.0), .55 * math.sin(a - 1.6)),
         "ear": {1: .10 * math.sin(a - .8) + f, -1: .10 * math.sin(a - .8) + f}, "shell": .06 * math.sin(a - .6) - f * .3,
         "eyes": "open", "mouth": "shut", "look": (.2, 0), "blink": 1 if (i == n - 3 and not fast) else 0}
    return p, {"sx": 1 + .045 * s_, "sy": 1 - .03 * s_}


def ram(m, i, n):
    """Its attack is a ram: it draws its neck back, then drives forward head down, the shell rocking over behind it."""
    u = i / (n - 1)
    coil = math.sin(math.pi * min(1.0, u / .30)) ** 2 if u < .30 else 0.0
    w = min(1.0, max(0.0, (u - .26) / .22))
    back = min(1.0, max(0.0, (u - .62) / .38))
    lunge = w * w * (3 - 2 * w) * (1 - back * back * (3 - 2 * back))
    p = {"hips": (0, 0, 0, 0, .10 * lunge - .05 * coil), "chest": (0, -.22 * coil + .50 * lunge, 0), "head": (0, .10 * coil + .30 * lunge, 0),
         "tail": (0, .5 * lunge - .3 * coil), "ear": {1: -.25 * lunge, -1: -.25 * lunge}, "shell": .30 * lunge - .12 * coil,
         "eyes": "open", "mouth": "shut", "look": (.25, 0)}
    return p, {"along": 17 * lunge - 6 * coil, "sx": 1 + .09 * lunge - .05 * coil, "sy": 1 - .05 * lunge + .04 * coil}


def feeler_wave(m, i, n):
    """A snail waves with a feeler: it tips its head and waggles one."""
    k = min(1.0, (i + 1) / 4)
    k = k * k * (3 - 2 * k)
    ph = math.tau * (i - 4) / 12 if i >= 4 else 0.0
    wg = math.sin(2 * ph) if i >= 4 else 0.0
    p = {"hips": (0, 0, .01 * k, 0, 0), "chest": (0, -.06 * k, .05 * k), "head": (-.08 * k, -.05 * k, .14 * k + .04 * math.sin(ph) * k), "tail": (.5 * math.sin(ph) * k, .2 * k),
         "ear": {1: (-.30 + .38 * wg) * k, -1: .08 * k}, "shell": .03 * math.sin(ph) * k, "eyes": "happy" if i >= 4 else "open", "mouth": "open" if i >= 3 else "shut"}
    return p, {}


def ko(m, i, n):
    """Knocked out, a snail is bowled back, its neck gives way and its head sinks to the ground in front of it,
    feelers drooping, the shell rocked back: then it lies still."""
    e = min(1.0, i / 5)
    k = e * e * (3 - 2 * e)
    hop = math.sin(math.pi * e)
    p = {"hips": (0, 0, 0, 0, 0), "chest": (0, 1.25 * k - .25 * hop, .10 * k), "head": (.15 * k, -.50 * k, .18 * k), "tail": (.3 * k, -.3 * k + .8 * hop),
         "ear": {1: .55 * k, -1: .30 * k}, "shell": -.22 * k + .15 * hop, "eyes": "hurt" if i < 4 else "out", "mouth": "open"}
    return p, {"along": -34 * k, "lift": 9 * hop, "tilt": -16 * hop, "sx": 1 + .06 * k, "sy": 1 - .08 * k}


MOVES = {"ko": ko, "walk": glide, "run": lambda m, i, n: glide(m, i, n, True), "punch": ram, "wave": feeler_wave}
STAGE_MOVES = {"run": lambda m, i, n: glide(m, i, n, True)}
