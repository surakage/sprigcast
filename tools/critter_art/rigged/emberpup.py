"""The ember dog family on the shared rig: Cinderpup (a soot-grey pup with ember-tipped ears and tail), Bellowhound
(the grown hound, with a leather collar and a brass tag) and Forgemaw (the great forge dog, an anvil plate on its
brow and glowing seams). One sculpt with a table of sizes, so the three read as one critter growing up."""
import math
import numpy as np
from model import *
from raccoon import _eye, joint, pose, SHAPES  # noqa: F401 (the same rig: the same poses turn it)

CREAM, EMBER, HOT, PINK, NOSE = "#f4e6d0", "#f08a2c", "#ffd36a", "#f2a0a0", "#2a1d22"


def spec(name):
    S = dict(
        # the pup: a round baby, nearly all head, stub limbs, big floppy ears
        cinderpup=dict(fur="#8d8794", dark="#55505f", dz=0.0, head=(.59, .55, .53), body=(.37, .34, .30), chest=(.30, .28, .31), L=(.235, .225), arm=1.0, leg=1.0,
                       ear="flop", earsz=(.15, .30), snout=0.0, tail=.62, tall=1.70, eye=(.138, .164), furlen=.030),
        # the hound: lean and leggy, a small long-nosed head, tall pricked ears, a deep chest and a tucked waist, a mane of flame down its neck
        bellowhound=dict(fur="#9a6a4a", dark="#5e3b28", dz=.42, head=(.45, .44, .42), body=(.27, .26, .30), chest=(.36, .31, .36), L=(.36, .35), arm=.85, leg=.80,
                         ear="prick", earsz=(.13, .42), snout=.16, tail=1.25, tall=2.25, eye=(.116, .140), furlen=.022),
        # the forge beast: a wall of shoulders on short thick legs, huge forearms, a heavy jaw with two tusks, iron horns
        forgemaw=dict(fur="#5f5a69", dark="#3a3644", dz=.22, head=(.50, .48, .44), body=(.58, .50, .44), chest=(.62, .48, .46), L=(.36, .34), arm=1.65, leg=1.45,
                      ear="nub", earsz=(.10, .10), snout=.05, tail=.50, tall=2.20, eye=(.114, .136), furlen=.034))
    return S[name]


def make(name, cache=None):
    c = spec(name)
    G_, D_, dz = c["fur"], c["dark"], c["dz"]
    hs = c["head"][0] / .59  # how big its head is beside the pup's
    hz = .81 + dz + c["head"][2]
    HC, HR = (0, -.02, hz), c["head"]
    sw = c["chest"][0]
    ARM = {s: dict(S=np.array([s * (sw + .0), -.02, .74 + dz]), d=np.array([s * .766, 0, -.643]), L1=c["L"][0], L2=c["L"][1]) for s in (-1, 1)}
    m = Model(name)
    I = Frame()
    hb = Ball(I, HC, HR)
    bz = .42 + dz * .5
    bb = Ball(I, (0, 0, bz + .10), (c["body"][0], c["body"][1], c["body"][2] + .12 + dz * .4))
    B = m.bone
    B("hips", None, (0, 0, .40 + dz * .5))
    B("chest", "hips", (0, 0, .56 + dz))
    B("head", "chest", (0, 0, .92 + dz))
    hipz = .32 + dz * .6
    lw, lt, at_ = max(.19, c["body"][0] * .55), c["leg"], c["arm"]
    ew, el = c["earsz"]
    for s in (-1, 1):
        a = ARM[s]
        a["E"] = a["S"] + a["L1"] * a["d"]
        a["Wr"] = a["E"] + a["L2"] * a["d"]
        B(f"ear{s}", "head", (s * .43 * hs, .02, hz + .36 * hs))
        B(f"armU{s}", "chest", a["S"])
        B(f"armF{s}", f"armU{s}", a["E"])
        B(f"hand{s}", f"armF{s}", a["Wr"])
        B(f"legU{s}", "hips", (s * lw, 0, hipz))
        B(f"foot{s}", f"legU{s}", (s * lw, -.01, .12))
    tl = c["tail"]
    t0 = np.array([0, .26, .40 + dz * .5])
    tp = spline([t0, t0 + (.10 * tl, .30 * tl, .06 * tl), t0 + (.26 * tl, .44 * tl, .34 * tl), t0 + (.34 * tl, .40 * tl, .70 * tl), t0 + (.30 * tl, .30 * tl, 1.0 * tl)], 12)
    for i in range(4):
        B(f"tail{i}", "hips" if i == 0 else f"tail{i - 1}", tp[i * 3])
    f = m.face
    f.update(look=(0, 0), blink=0, eyes="open", mouth="shut")
    mouth = curve2([(-.070, -.215), (-.036, -.242), (0, -.220), (.036, -.242), (.070, -.215)])
    m.sc.short.append((hb.at(0, -.16), .15))

    def head_paint(P):
        a, b = hb.ab(P)
        x = np.abs(a)
        pt = Paint(len(P), G_)
        pt.lay(edge(smin(ell2(x, b, 0, -.20, .25, .16), ell2(a, b, 0, .06, .075, .26), .06), .025), CREAM)  # muzzle and a blaze up the brow
        pt.lay(.9 * edge(ell2(x, b, .27, .235, .075, .045, -.25), .02), CREAM)  # two pale brow dots
        pt.lay(.75 * edge(ell2(x, b, .46, -.17, .095, .058), .035), PINK)
        if name == "forgemaw":
            pt.lay(.9 * edge(np.abs(line2(x, b, curve2([(.50, .02), (.58, -.10), (.52, -.22)]))) - .012, .008), EMBER, .3)  # a glowing seam on each cheek
        if f["mouth"] == "open":
            d = np.maximum(ell2(a, b, 0, -.245, .062, .065), b + .215)
            pt.lay(edge(d), "#5b1f2b")
            pt.lay(edge(np.maximum(ell2(a, b, 0, -.292, .040, .028), d)), "#f08a96")
        else:
            pt.lay(edge(line2(a, b, mouth) - .010), "#3a2430")
        return pt.c

    def body_paint(P):
        a, b = bb.ab(P)
        pt = Paint(len(P), G_).lay(edge(ell2(a, b, 0, -.02, .20, .30), .02), CREAM)
        if name == "forgemaw":
            for sy in (-.10, .02, .14):
                pt.lay(edge(ell2(a, b, 0, sy, .10, .022), .006), EMBER, .3)  # the forge's grate glowing in its chest
        return pt.c

    A = m.add
    bx, by, bh = c["body"]
    cx, cy, ch = c["chest"]
    A("hips", lambda P: ellipsoid(P, (0, -.02, bz), (bx, by, bh), I), body_paint)
    A("chest", lambda P: ellipsoid(P, (0, 0, .64 + dz * .9), (cx, cy, ch), I), body_paint, k=.16)
    # the tail: thin at the root, carried up in a curve, an ember burning at its tip
    tr = np.interp(np.linspace(0, 1, 13), [0, .5, .85, 1], [.075, .062, .058, .05])

    def tail_paint(P):
        t = along(P, tp)
        return Paint(len(P), G_).lay(edge((.80 - t) * .5, .03), D_).c

    def tail_w(P):
        t = along(P, tp) * 4
        return {f"tail{i}": np.clip(1 - np.abs(t - (i + .9)) / 1.0, 0, 1) if i < 3 else np.clip(t - 2.9, 0, 1) for i in range(4)} | {"hips": np.clip(.9 - t, 0, 1) * .0}
    A(tail_w, lambda P: tube(P, tp, tr, .04), tail_paint, k=joint(t0, .08, .16))
    tip = tp[-1]

    def ember_paint(P):
        r = np.linalg.norm(P - tip, axis=1)
        return Paint(len(P), EMBER, .3).lay(edge(r - .075, .03), HOT, .3).c
    A("tail3", lambda P: ellipsoid(P, tip + (0, 0, .02), (.115, .115, .135)), ember_paint, k=.03, soft=.004)
    m.sc.short.append((tip, .22))
    # head: one ball with full cheeks and a soft square puppy muzzle
    A("head", lambda P: ellipsoid(P, HC, HR, I), head_paint, k=.05)
    for s in (-1, 1):
        A("head", lambda P, s=s: ellipsoid(P, (s * .27 * hs, -.10 * hs, hz - .14 * hs), (.32 * hs, .31 * hs, .25 * hs), I), head_paint, k=.22)
    sn = c["snout"]
    A("head", lambda P: ellipsoid(P, (0, -.50 * hs - sn * .5, hz - .130 * hs), (.20 * hs, .14 * hs + sn * .6, .125 * hs), I), head_paint, k=.11)
    A("head", lambda P: ellipsoid(P, (0, -.650 * hs - sn * 1.05, hz - .070 * hs), (.070 * hs + .01, .044, .048), I), flat(NOSE, .5), k=.012, soft=.002, over=True)
    for s in (-1, 1):
        _eye(m, hb, s, .27, .03, c["eye"][0], c["eye"][1], lid_col=G_)
        if c["ear"] == "flop":  # it leaves the head high on the side and hangs beside the cheek, its tip burnt to ember
            pts = [(s * .40, .02, hz + .38), (s * .68, .0, hz + .26), (s * .72, -.05, hz + .16 - el)]
            rad = [ew * .55, ew * .85, ew * .95]
        elif c["ear"] == "prick":  # tall and pointed, standing straight up, the tips alight
            pts = [(s * .24, .04, hz + .30), (s * .30, .05, hz + .30 + el * .55), (s * .33, .03, hz + .30 + el)]
            rad = [ew, ew * .75, ew * .22]
        else:  # cropped to a nub
            pts = [(s * .34, .04, hz + .30), (s * .40, .04, hz + .38), (s * .43, .04, hz + .43)]
            rad = [ew, ew * .9, ew * .6]
        ep = spline([np.array(p_) for p_ in pts], 8)

        def ear_paint(P, ep=ep):
            t = along(P, ep)
            pt = Paint(len(P), D_)
            if c["ear"] != "nub":
                pt.lay(edge((.72 - t) * .3, .03), EMBER, .3)
                pt.lay(edge((.92 - t) * .3, .02), HOT, .3)
            return pt.c
        er = np.interp(np.linspace(0, 1, len(ep)), [0, .55, 1], rad)
        A(f"ear{s}", lambda P, ep=ep, er=er: tube(P, ep, er, .05), ear_paint, k=.05)
        m.sc.short.append((ep[-1], .2))
    # arms and paws, as the raccoon's: a round palm and four short toes, in cream socks
    for s in (-1, 1):
        a = ARM[s]
        S, E, Wr, d = a["S"], a["E"], a["Wr"], a["d"]

        def arm_paint(P, Wr=Wr, d=d):
            return Paint(len(P), G_).lay(edge(-((P - Wr) @ d) - .035, .02), CREAM).c
        A(f"armU{s}", lambda P, S=S, E=E: cone(P, S, E, .108 * at_, .094 * at_ * (1.15 if at_ > 1.3 else 1)), arm_paint, k=joint(S, .09, .15))
        A(f"armF{s}", lambda P, E=E, Wr=Wr: cone(P, E, Wr, .094 * at_ * (1.25 if at_ > 1.3 else 1), .086 * at_ * (1.3 if at_ > 1.3 else 1)), arm_paint, k=.045)
        palm = Wr + .055 * d

        def pad_paint(P, palm=palm, d=d):
            q = P - palm
            fr = q[:, 1]
            lat = np.linalg.norm(q - np.outer(q @ d, d) - np.outer(q[:, 1], [0, 1, 0]), axis=1)
            return Paint(len(P), CREAM).lay(edge(np.hypot((q @ d - .0) / .05, lat / .045) * .045 - .045, .008) * (fr > .02), PINK, .05).c
        A(f"hand{s}", lambda P, palm=palm: ellipsoid(P, palm, (.098 * min(1.3, max(1, at_ * .9)), .075 * min(1.3, max(1, at_ * .9)), .098 * min(1.3, max(1, at_ * .9)))), pad_paint, k=.04)
        a["toes"] = []
        m.sc.short.append((palm + .05 * d, .10))
        for i in range(4):
            u = (i - 1.5) / 1.5
            w = np.array([s * .643, 0, .766])
            ps = min(1.25, max(1, at_ * .9))
            base = palm + ps * ((.050 - .012 * u * u) * d + u * .062 * w)
            tipt = base + ps * (.062 - .012 * u * u) * (d + u * .30 * w)
            B(f"toe{s}{i}", f"hand{s}", base)
            a["toes"].append((base, tipt))
            A(f"toe{s}{i}", lambda P, base=base, tipt=tipt: cone(P, base, tipt, .042 * ps, .038 * ps), (lambda P, tipt=tipt: Paint(len(P), CREAM).lay(edge(np.linalg.norm(P - tipt - np.array([0, .036, 0]), axis=1) - .024, .006), PINK, .05).c), k=.014)
    for s in (-1, 1):
        H, An = np.array([s * lw, 0, hipz]), np.array([s * lw, -.01, .12])
        A(f"legU{s}", lambda P, H=H, An=An: cone(P, H, An, .15 * lt, .13 * lt), flat(G_), k=joint(H, .10, .2))
        A(f"foot{s}", lambda P, s=s: ellipsoid(P, (s * lw, -.10, .075), (.13 * max(1, lt * .85), .19 * max(1, lt * .8), .078), I), flat(CREAM), k=.05)
        m.sc.short.append((np.array([s * lw, -.20, .07]), .10))
        for dx in (-.078, 0, .078):
            A(f"foot{s}", lambda P, s=s, dx=dx: ellipsoid(P, (s * lw + dx * max(1, lt * .85), -.265 - (.04 if lt > 1.2 else 0), .064), (.050, .060, .050), I), flat(CREAM), k=.02)
    nz = .86 + dz
    top = hz + HR[2] + .12
    if name == "bellowhound":
        top = hz + .30 + el + .05
        for j, zz in enumerate(np.linspace(nz + .10, nz - .42, 5)):  # a mane of flame down the back of its neck and spine
            q = np.array([0, cy * (1.0 - .04 * j) + .02, zz])
            A("chest" if j < 3 else "hips", lambda P, q=q: cone(P, q, q + (0, .16, .15), .085, .02), flat(EMBER if j % 2 else HOT, .3), k=.03, soft=.004)
            m.sc.short.append((q + (0, .1, .1), .2))
        A("chest", lambda P: torus(P, (0, -.01, nz), cx * .62, .045, I, (1, 1, .8)), flat("#7a3f22", .4), k=.010, soft=.003)
        tag = np.array([0, -(cx * .62 + .06), nz - .07])
        A("chest", lambda P: ellipsoid(P, tag, (.05, .026, .05)), flat("#f2c33d", .8), k=.008, soft=.002, over=True)
        m.sc.short.append((np.array([0, -.01, nz]), cx))
    if name == "forgemaw":
        for s in (-1, 1):
            h0 = np.array([s * .30, .02, hz + .30])  # iron horns, grown from its brow, sweeping out and up
            hp = spline([h0, h0 + (s * .26, 0, .10), h0 + (s * .40, 0, .30), h0 + (s * .36, 0, .50)], 8)
            A("head", lambda P, hp=hp: tube(P, hp, np.interp(np.linspace(0, 1, len(hp)), [0, 1], [.095, .03]), .02), flat("#3b3944", .45), k=.03, soft=.004)
            m.sc.short.append((hp[-1], .25))
            m.sc.short.append((hp[3], .25))
            tk = np.array([s * .12, -.50 * hs - sn - .05, hz - .20 * hs])  # two tusks standing up from a heavy jaw
            A("head", lambda P, tk=tk: cone(P, tk, tk + (0, -.02, .13), .034, .012), flat("#fff6e6", .5), k=.01, soft=.002, over=True)
            sh = ARM[s]["S"] + np.array([s * .08, 0, .10])  # a hot iron plate on each shoulder
            A("chest", lambda P, sh=sh: ellipsoid(P, sh, (.17, .19, .085)), (lambda P, sh=sh: Paint(len(P), "#45424f", .4).lay(edge(np.abs(np.linalg.norm((P - sh)[:, :2], axis=1) - .12) - .015, .008), EMBER, .3).c), k=.03, soft=.004)
            m.sc.short.append((sh, .3))
        A("head", lambda P: ellipsoid(P, (0, -.46 * hs - sn * .5, hz - .27 * hs), (.24 * hs, .15 * hs + sn * .5, .10 * hs), I), head_paint, k=.08)  # the jaw
        top = hz + .30 + .52
    m.box = ((-1.35, -1.05, -.03), (1.45, 1.10, max(2.10, top + .15)))
    m.arms, m.tall = ARM, max(1.9, top)
    m.HC, m.HR = HC, HR
    return m.build(m.box, cache=cache)
