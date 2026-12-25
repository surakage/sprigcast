"""The bramble ferret family, on the raccoon's rig (same bones and pose keys, so every move works):
Bramblet (kit: a tan ferret with the ferret's dark mask and a thorny bramble vine for a tail, a berry at its tip),
Thornferret (grown: brambles and berries growing along its back), Hedgewyrm (elder: the same face, but its coat has
turned to clipped hedge, with roses along its back, leaf wings and a long hedge tail: a little hedge dragon)."""
import math, os
import numpy as np
from model import *
import raccoon as RC
from raccoon import joint, SHAPES
from flower import petal
from grow import grow

KIND = os.environ.get("FERRET", "bramblet")
NAME = KIND
KIT, MID, ELDER = KIND == "bramblet", KIND == "thornferret", KIND == "hedgewyrm"
TAN, CREAM, MASK, NOSE, PINK = "#b98f63", "#f7ecd6", "#5a3d2b", "#33201c", "#f0a59c"
VINE, VINE2, THORN, LEAF, BERRY, BERRY2, ROSE, ROSE2 = "#4f8a3a", "#3c6e2e", "#efe6c4", "#5fa644", "#c2344e", "#7a3f9e", "#f08aa6", "#d85a84"
HEDGE, HEDGE2, HBELLY, HMASK = "#58a14b", "#3f8040", "#a9d68a", "#2f5f38"
COAT = HEDGE if ELDER else "#8a5a3a" if MID else TAN
DARK = HMASK if ELDER else "#3a261c" if MID else MASK
HC, HR = (0, -.02, 1.33), (.59, .54, .51)
ARM = {s: dict(S=np.array([s * .29, -.02, .75]), d=np.array([s * .766, 0, -.643]), L1=.25, L2=.24) for s in (-1, 1)}
HS = {"bramblet": 1.0, "thornferret": .80, "hedgewyrm": .78}[KIND]
TALL = {"bramblet": 1.50, "thornferret": 1.98, "hedgewyrm": 2.25}[KIND]
GAIT = "bound"
NECK = np.array([0, 0, .92], np.float32)


def rose(m, bone, c, r, out):
    """A rose: a ball of petals wound in a spiral, facing `out`."""
    c, out = np.asarray(c, np.float32), np.asarray(out, np.float32) / np.linalg.norm(out)
    ux = np.cross(out, [0, 0, 1.0] if abs(out[2]) < .9 else [1.0, 0, 0])
    ux /= np.linalg.norm(ux)
    uy = np.cross(out, ux)

    def paint(P):
        q = P - c
        x, y = q @ ux, q @ uy
        rr, th = np.hypot(x, y) / r, np.arctan2(y, x)
        sp = np.sin(rr * 9.0 - th * 1.0)
        return Paint(len(P), ROSE, .06).lay(edge(.25 - sp, .5) * .8, ROSE2, .06).lay(edge(rr - .22, .1), "#b8436c", .06).c
    m.add(bone, lambda P: ellipsoid(P, c, (r, r, r * .85)), paint, k=.012, soft=.003)
    m.sc.short.append((c, r * 1.5))


def leaf(m, bone, a, b, w, col=LEAF, th=.022):
    """A leaf from a to b: flat, pointed, a pale mid rib."""
    a, b = np.asarray(a, np.float32), np.asarray(b, np.float32)
    d = b - a
    L = float(np.linalg.norm(d))
    d /= L
    side = np.cross(d, [0, 0, 1.0])
    if np.linalg.norm(side) < .2:
        side = np.cross(d, [1.0, 0, 0])
    side /= np.linalg.norm(side)
    nrm = np.cross(d, side)

    def f(P):
        q = P - (a + b) / 2
        x, y, z = q @ d, q @ side, q @ nrm
        t = np.clip(x / (L / 2), -1, 1)
        ww = w * (1 - t * t) ** .7 + 1e-3
        return (np.sqrt((np.maximum(np.abs(x) - L / 2, 0)) ** 2 + (np.maximum(np.abs(y) - ww, 0)) ** 2 + z * z) - th).astype(np.float32)

    def paint(P):
        q = P - (a + b) / 2
        return Paint(len(P), col, .06).lay(edge(np.abs(q @ side) - .008, .006) * .6, "#a8d27c", .06).c
    m.add(bone, f, paint, k=.012, soft=.003)
    m.sc.short.append(((a + b) / 2, L * .7))


def build(cache=None):
    m = Model(NAME)
    I = Frame()
    hb = Ball(I, HC, HR)
    bb = Ball(I, (0, 0, .52), (.36, .33, .40))
    B = m.bone
    B("hips", None, (0, 0, .40))
    B("chest", "hips", (0, 0, .56))
    B("head", "chest", (0, 0, .92))
    for s in (-1, 1):
        a = ARM[s]
        a["E"] = a["S"] + a["L1"] * a["d"]
        a["Wr"] = a["E"] + a["L2"] * a["d"]
        if ELDER:  # the hedge dragon's leaf wings turn on these bones, so they can beat
            B(f"ear{s}", "chest", (s * .16, .26, .86))
        else:
            B(f"ear{s}", "head", tuple(NECK + (np.array([s * .46, .04, 1.66]) - NECK) * HS))
        B(f"armU{s}", "chest", a["S"])
        B(f"armF{s}", f"armU{s}", a["E"])
        B(f"hand{s}", f"armF{s}", a["Wr"])
        B(f"legU{s}", "hips", (s * .18, 0, .32))
        B(f"foot{s}", f"legU{s}", (s * .19, -.01, .12))
    # the tail: a bramble vine that curls up behind and to one side (a hedge tail on the elder)
    if KIT:
        tp = spline([(0, .16, .38), (.26, .50, .28), (.62, .56, .46), (.86, .44, .80), (.80, .36, 1.08)], 12)
        tr = np.interp(np.linspace(0, 1, 13), [0, .25, 1], [.075, .060, .040])
    elif MID:
        tp = spline([(0, .16, .38), (.30, .54, .26), (.70, .60, .48), (.95, .46, .90), (.86, .36, 1.28)], 12)
        tr = np.interp(np.linspace(0, 1, 13), [0, .25, 1], [.085, .068, .044])
    else:
        tp = spline([(0, .26, .36), (.32, .62, .24), (.74, .72, .40), (1.0, .56, .82), (.92, .40, 1.22)], 12)
        tr = np.interp(np.linspace(0, 1, 13), [0, .3, .7, 1], [.17, .16, .12, .075])
    for i in range(4):
        B(f"tail{i}", "hips" if i == 0 else f"tail{i - 1}", tp[i * 3])
    f = m.face
    f.update(look=(0, 0), blink=0, eyes="open", mouth="shut")
    mouth = curve2([(-.060, -.212), (-.031, -.236), (0, -.216), (.031, -.236), (.060, -.212)])
    m.sc.short.append((NECK + (hb.at(0, -.16) - NECK) * HS, .16))

    def mottle(P, k=1.0):
        q = P * 26
        return np.sin(q[:, 0] * 1.3 + np.sin(q[:, 1] * 1.7) * 2) * np.sin(q[:, 1] * 1.1 + np.sin(q[:, 2] * 1.9) * 2) * np.sin(q[:, 2] * 1.5 + np.sin(q[:, 0]) * 2) * k

    def coat(P):
        pt = Paint(len(P), COAT)
        if ELDER:
            pt.lay(np.clip(.5 + 2.2 * mottle(P), 0, 1) * .55, HEDGE2)
        return pt

    def head_paint(P):
        a, b = hb.ab(P)
        x = np.abs(a)
        pt = coat(P)
        pt.lay(edge(smin(ell2(x, b, 0, -.20, .31, .18), ell2(x, b, .42, -.19, .24, .10, .25), .06), .025), CREAM)  # muzzle and cheeks
        pt.lay(edge(ell2(x, b, 0, .29, .46, .06), .03), CREAM)  # the ferret's pale band over the mask
        pt.lay(edge(smin(ell2(x, b, .27, .03, .21, .15, -.22), ell2(x, b, .52, -.05, .15, .08, -.5), .06), .018), DARK)  # the mask
        pt.lay(edge(ell2(x, b, 0, .06, .09, .10), .03) * .0, DARK)
        pt.lay(.75 * edge(ell2(x, b, .46, -.17, .09, .055), .035), PINK)
        if f["mouth"] == "open":
            d = np.maximum(ell2(a, b, 0, -.245, .055, .06), b + .214)
            pt.lay(edge(d), "#5b1f2b")
            pt.lay(edge(np.maximum(ell2(a, b, 0, -.285, .034, .024), d)), "#f08a96")
        else:
            pt.lay(edge(line2(a, b, mouth) - .010), "#3a2430")
        return pt.c

    def body_paint(P):
        a, b = bb.ab(P)
        return coat(P).lay(edge(ell2(a, b, 0, -.04, .20, .30), .03), HBELLY if ELDER else CREAM).c

    A = m.add
    hx = lambda P: (P - NECK) / HS + NECK
    hp = lambda p: NECK + (np.asarray(p, np.float32) - NECK) * HS

    def HA(bone, fn, paint, **kw):
        m.add(bone, lambda P: fn(hx(P)) * HS, lambda P: paint(hx(P)), **kw)
    m.HA = HA
    A("hips", lambda P: ellipsoid(P, (0, -.01, .42), (.37, .34, .32), I), body_paint)
    A("chest", lambda P: ellipsoid(P, (0, 0, .66), (.29, .27, .33), I), body_paint, k=.16)

    def tail_w(P):
        t = along(P, tp) * 4
        return {f"tail{i}": np.clip(1 - np.abs(t - (i + .9)) / 1.0, 0, 1) if i < 3 else np.clip(t - 2.9, 0, 1) for i in range(4)}
    if ELDER:
        A(tail_w, lambda P: tube(P, tp, tr, .06), lambda P: coat(P).c, k=joint((0, .26, .36), .10, .18))
        for i in (4, 8):
            d = np.asarray(tp[i + 1]) - np.asarray(tp[i - 1])
            up = np.cross(d, [1.0, 0, 0])
            up = up / np.linalg.norm(up) * (1 if up[2] > 0 else -1)
            rose(m, tail_w, np.asarray(tp[i]) + up * tr[i] * .9, .085, up)
        rose(m, "tail3", np.asarray(tp[12]) + (np.asarray(tp[12]) - np.asarray(tp[11])) * .6, .11, np.asarray(tp[12]) - np.asarray(tp[11]))
    else:
        A(tail_w, lambda P: tube(P, tp, tr, .03), flat(VINE, .06), k=.05)
        n = 6 if KIT else 10
        for j in range(n):  # thorns, standing out from the vine, turn and turn about
            i = 2 + int(j * 9 / (n - 1))
            c = np.asarray(tp[i])
            d = np.asarray(tp[min(i + 1, 12)]) - np.asarray(tp[i - 1])
            d /= np.linalg.norm(d)
            o = np.cross(d, [0, 0, 1.0])
            o /= np.linalg.norm(o)
            o2 = np.cross(d, o)
            out = math.cos(j * 2.2) * o + math.sin(j * 2.2) * o2
            A(tail_w, lambda P, c=c, out=out, r=tr[i]: cone(P, c + out * r * .6, c + out * (r + .075), .030, .006), flat(THORN, .12), k=.008, soft=.002)
        tip = np.asarray(tp[12])
        td = tip - np.asarray(tp[11])
        td /= np.linalg.norm(td)
        leaf(m, "tail3", tip, tip + td * .16 + np.array([.10, 0, .04]), .055)
        leaf(m, "tail3", tip, tip + td * .14 + np.array([-.11, .02, .02]), .05)
        bc = tip + td * .09 + np.array([0, -.04, -.02])
        A("tail3", lambda P: ellipsoid(P, bc, (.075, .075, .07)), flat(BERRY, .35), k=.008, soft=.002)
        m.sc.short.append((bc, .2))
        for i in range(0, 13, 2):
            m.sc.short.append((np.asarray(tp[i]), .16))
    # head: one ball, full cheeks, a short muzzle, small round ears set low and wide
    HA("head", lambda P: ellipsoid(P, HC, HR, I), head_paint, k=.05)
    for s in (-1, 1):
        HA("head", lambda P, s=s: ellipsoid(P, (s * .27, -.10, 1.19), (.32, .31, .25), I), head_paint, k=.22)
    # the muzzle grows with the critter: a kit's button nose, a ferret's long snout, a dragon's jaw
    MZ = ((0, -.49, 1.205), (.165, .125, .105), -.615) if KIT else ((0, -.56, 1.19), (.17, .21, .115), -.765) if MID else ((0, -.60, 1.17), (.23, .29, .15), -.885)
    HA("head", lambda P: ellipsoid(P, MZ[0], MZ[1], I), head_paint, k=.11)
    HA("head", lambda P: ellipsoid(P, (0, MZ[2], 1.255 if KIT else 1.23), (.056, .038, .038), I), flat("#e58a92" if not ELDER else NOSE, .6), k=.012, soft=.002, over=True)
    if ELDER:  # branch horns, each with a twig and a leaf
        for s in (-1, 1):
            h0, h1, h2 = np.array([s * .24, .10, 1.78]), np.array([s * .36, .30, 2.02]), np.array([s * .30, .46, 2.22])
            HA("head", lambda P, h0=h0, h1=h1, h2=h2: tube(P, np.array([h0, h1, h2]), np.array([.075, .055, .022]), .02), flat("#7a5a3a", .08), k=.03, soft=.004)
            HA("head", lambda P, h1=h1, s=s: cone(P, h1, h1 + np.array([s * .16, -.04, .12]), .040, .012), flat("#7a5a3a", .08), k=.012, soft=.003)
            lc = hp(h1 + np.array([s * .16, -.04, .12]))
            leaf(m, "head", lc, lc + np.array([s * .12, -.02, .10]) * HS, .05 * HS)
            m.sc.short.append((hp(h1), .22))
    for s in (-1, 1):
        _eye(m, hb, s, .27, .03, .130, .155)
        ear = Frame((s * .46, .04, 1.66), rot(roll=s * .75))
        if ELDER:  # leaf ears
            e0, e1 = hp(ear.to_world((0, 0, -.02))), hp(ear.to_world((0, 0, .30)))
            petal(m, "head", e0, e1, .12 * HS, (0, -1, .15), c1=HEDGE2, c2=LEAF, vein="#a8d27c", th=.028, cup=.2)
        else:
            def ear_paint(P, ear=ear):
                q = ear.local(P)
                pt = Paint(len(P), COAT)
                pt.lay(edge(ell2(q[:, 0], q[:, 2], 0, .075, .075, .07), .012) * (q[:, 1] < 0), "#d99a8c")
                return pt.c
            HA(f"ear{s}", lambda P, ear=ear: cone(P, ear.to_world((0, 0, 0)), ear.to_world((0, 0, .10)), .135, .11, (1, .5, 1)), ear_paint, k=.06)
            m.cut(lambda P, ear=ear: ellipsoid(hx(P), (0, -.085, .08), (.07, .05, .07), ear) * HS, k=.03)
    # arms as the raccoon's; dark socks and paws, pads on the palm
    for s in (-1, 1):
        a = ARM[s]
        S, E, Wr, d = a["S"], a["E"], a["Wr"], a["d"]

        def arm_paint(P, Wr=Wr, d=d):
            return coat(P).lay(edge(-((P - Wr) @ d) - .06, .03), DARK).c
        A(f"armU{s}", lambda P, S=S, E=E: cone(P, S, E, .098, .086), arm_paint, k=joint(S, .09, .15))
        A(f"armF{s}", lambda P, E=E, Wr=Wr: cone(P, E, Wr, .086, .078), arm_paint, k=.045)
        palm = Wr + .055 * d

        def pad_paint(P, palm=palm, d=d):
            q = P - palm
            lat = np.linalg.norm(q - np.outer(q @ d, d) - np.outer(q[:, 1], [0, 1, 0]), axis=1)
            return Paint(len(P), DARK).lay(edge(np.hypot((q @ d) / .05, lat / .045) * .045 - .045, .008) * (q[:, 1] > .02), PINK, .05).c
        A(f"hand{s}", lambda P, palm=palm: ellipsoid(P, palm, (.090, .064, .090)), pad_paint, k=.04)
        a["toes"] = []
        m.sc.short.append((palm + .05 * d, .10))
        w = np.array([s * .643, 0, .766])
        for i in range(4):
            u = (i - 1.5) / 1.5
            base = palm + (.050 - .012 * u * u) * d + u * .058 * w
            tip = base + (.070 - .012 * u * u) * (d + u * .33 * w)
            B(f"toe{s}{i}", f"hand{s}", base)
            a["toes"].append((base, tip))
            A(f"toe{s}{i}", lambda P, base=base, tip=tip: cone(P, base, tip, .037, .032),
              (lambda P, tip=tip: Paint(len(P), DARK).lay(edge(np.linalg.norm(P - tip - np.array([0, .033, 0]), axis=1) - .022, .006), PINK, .05).c), k=.016)
    for s in (-1, 1):
        H, An = np.array([s * .18, 0, .32]), np.array([s * .19, -.01, .12])
        A(f"legU{s}", lambda P, H=H, An=An: cone(P, H, An, .145, .122), lambda P: coat(P).c, k=joint(H, .10, .2))
        A(f"foot{s}", lambda P, s=s: ellipsoid(P, (s * .19, -.10, .072), (.12, .185, .072), I), flat(DARK), k=.05)
        m.sc.short.append((np.array([s * .19, -.20, .07]), .10))
        for dx in (-.072, 0, .072):
            A(f"foot{s}", lambda P, s=s, dx=dx: ellipsoid(P, (s * .19 + dx, -.26, .060), (.046, .056, .046), I), flat(DARK), k=.02)
    # what grows on it
    if KIT:  # one leaf sprig behind an ear
        e = hp((.36, .06, 1.80))
        leaf(m, "head", e, e + np.array([.20, .02, .13]) * HS, .06 * HS)
        leaf(m, "head", e, e + np.array([.05, .02, .21]) * HS, .05 * HS)
    if MID:  # a bramble growing over its back and one shoulder, with leaves and berries
        vp = spline([(-.30, -.10, .50), (-.34, .16, .66), (-.16, .30, .86), (.10, .26, .96), (.30, .04, .93), (.26, -.20, .86)], 20)
        A("chest", lambda P: tube(P, vp, np.full(21, .036), .02), flat(VINE, .06), k=.012, soft=.003)
        for i in range(0, 21, 3):
            m.sc.short.append((np.asarray(vp[i]), .13))
        for i, (o, col) in ((6, ((-.6, .7, .3), BERRY)), (10, ((0, .8, .6), BERRY2)), (13, ((.5, .6, .6), BERRY)), (17, ((.8, -.3, .5), BERRY2))):
            c = np.asarray(vp[i]) + np.asarray(o, np.float32) / np.linalg.norm(o) * .075
            A("chest", lambda P, c=c: ellipsoid(P, c, (.066, .066, .062)), flat(col, .35), k=.008, soft=.002)
        for i, o in ((4, (-.20, .10, .10)), (8, (-.06, .16, .12)), (12, (.10, .16, .10)), (15, (.20, .02, .12))):
            c = np.asarray(vp[i])
            leaf(m, "chest", c, c + np.asarray(o, np.float32), .05)
        for j, i in enumerate((2, 7, 11, 16, 19)):
            c = np.asarray(vp[i])
            out = c - np.array([0, 0, .70])
            out /= np.linalg.norm(out)
            A("chest", lambda P, c=c, out=out: cone(P, c + out * .02, c + out * .10, .024, .005), flat(THORN, .12), k=.006, soft=.002)
        # a wreath of bramble round its brow: thorns standing out, leaves and berries woven in
        wc, wr = np.array([0, -.02, 1.70]), .43
        HA("head", lambda P: torus(P, tuple(wc), wr, .040, I), flat(VINE, .06), k=.012, soft=.003)
        for j in range(10):
            th = j * math.tau / 10 + .3
            o = np.array([math.sin(th), -math.cos(th), 0])
            c = wc + o * wr
            if j % 2 == 0:
                HA("head", lambda P, c=c, o=o: cone(P, c + o * .02 + (0, 0, .02), c + o * .13 + (0, 0, .15), .034, .006), flat(THORN, .12), k=.006, soft=.002)
            elif j in (1, 5, 9):
                bcol = BERRY if j != 5 else BERRY2
                HA("head", lambda P, c=c, o=o: ellipsoid(P, c + o * .06 + (0, 0, .03), (.070, .070, .066)), flat(bcol, .35), k=.008, soft=.002)
            else:
                cc = hp(c)
                leaf(m, "head", cc, cc + (o * .20 + np.array([0, 0, .12])) * HS, .06 * HS)
            m.sc.short.append((hp(c + o * .06), .16))
        # big thorns down its spine
        for bone, c, hgt in (("chest", (0, .27, .92), .20), ("chest", (0, .31, .74), .22), ("hips", (0, .33, .56), .20), ("hips", (0, .30, .40), .16)):
            c = np.asarray(c, np.float32)
            A(bone, lambda P, c=c, hgt=hgt: cone(P, c - (0, .05, 0), c + (0, hgt, hgt * .45), .060, .008), flat(THORN, .12), k=.008, soft=.002)
            m.sc.short.append((c + (0, .1, .05), .16))
    if ELDER:  # roses along the back and on the brow, two leaf wings, a ridge of clipped hedge down the spine
        for z, y in ((.98, .22), (.74, .34), (.50, .36)):
            A("chest" if z > .6 else "hips", lambda P, z=z, y=y: ellipsoid(P, (0, y, z), (.12, .10, .11), I), lambda P: coat(P).c, k=.05)
        rose(m, "chest", (0, .34, .88), .085, (0, 1, .5))
        rose(m, "hips", (0, .44, .60), .085, (0, 1, .2))
        rose(m, "head", hp((.30, -.20, 1.80)), .10 * HS, (.3, -.5, 1))
        for s in (-1, 1):
            r0 = np.array([s * .16, .26, .86])
            petal(m, f"ear{s}", r0, r0 + np.array([s * .62, .22, .46]), .20, (-s * .2, -1, .1), c1=HEDGE2, c2=LEAF, vein="#a8d27c", th=.024, cup=.15)
            petal(m, f"ear{s}", r0 - (0, 0, .08), r0 + np.array([s * .52, .22, -.02]), .14, (-s * .2, -1, -.1), c1=HEDGE2, c2=LEAF, vein="#a8d27c", th=.024, cup=.15)
    m.box = ((-1.15, -.9, -.03), (1.30, 1.15, 2.20))
    m.arms, m.tall = ARM, 2.0
    m.build(m.box, cache=cache)
    if MID:  # a grown ferret is long in the body and slim
        grow(m, .30, .30, .86, wide=.90, arms=ARM)
    if ELDER:  # the hedge dragon is long too, and broad
        grow(m, .18, .30, .86, wide=1.20, arms=ARM)
    return m


def _eye(m, hb, s, a, b, rx, rz):
    E = hb.frame(s * a, b, k=.985, face=.5)
    ry = rx * .6
    f = m.face
    m.sc.short.append((NECK + (E.to_world((0, 0, 0)) - NECK) * HS, rz * 1.5))
    top, bot, lid = hexc("#1e120c"), hexc("#7a4a24"), hexc(DARK)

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
            pt.lay(edge((np.hypot(u, v) - 1.3) * rx), lid, 0.0)
            pt.lay(edge((line2(u * s, v, SHAPES[how]) - .09) * rx), "#f7ecd6", 0.0)
        else:
            blink = max(f["blink"], .5 if how == "half" else 0)
            if blink > 0:
                d = (1 - 2 * blink) - v - .22 * u * u
                pt.lay(edge(d * rz), lid, 0.0)
                pt.lay(edge(np.abs(d * rz) - .010), "#17121d", 0.0)
        return pt.c
    m.HA("head", lambda P: ellipsoid(P, (0, ry * .5, 0), (rx, ry, rz), E), paint, k=.006, soft=.002, over=True)


pose = RC.pose
FUR = {"length": .030 if ELDER else .022, "count": 18000, "kids": 16}
TAIL_RUN = [.6, .5]


def _F():
    import sys
    main = sys.modules["__main__"]
    return main if hasattr(main, "slash") else sys.modules["film_s"]


def bite(m, i, n):
    """A ferret fights with its teeth: it coils back, darts its whole body forward with its mouth open and snaps,
    and its thorny tail whips over after it."""
    F = _F()
    p, lunge, coil = F.slash(m, i, n)
    u = i / (n - 1)
    p["hand"] = {s: (s * .20, -.30 - .06 * lunge, .04 - .12 * lunge + .08 * coil) for s in (-1, 1)}
    p["paw"] = {s: F.DOWN((0, -.75, .65)) for s in (-1, 1)}
    p["open"] = {-1: .5, 1: .5}
    h = p["head"]
    p["head"] = (h[0] * .5, h[1] + .10 * coil - .06 * lunge, 0)
    p["tail"] = (1.6 * (coil - lunge), .6 + 1.5 * lunge)
    p["mouth"] = "open" if .22 < u < .56 else "shut"
    p["eyes"] = "open"
    return p, {"sx": 1 + .08 * lunge - .03 * coil, "sy": 1 - .05 * lunge + .03 * coil, "along": 16 * lunge - 6 * coil}


def fly(m, i, n):
    """The hedge dragon has legs and wings: it walks, and in a hurry it flies, tipped forward, leaf wings beating,
    legs tucked, its long tail streaming."""
    a = i / n * math.tau * 2
    p = {"hips": (0, 0, 0, 0, .70), "chest": (0, .12, 0), "head": (0, -.72, 0), "hand": {s: (s * .18, -.22, -.24 + .02 * math.sin(a + s)) for s in (-1, 1)},
         "open": {-1: .4, 1: .4}, "leg": {1: -.55 + .06 * math.sin(a), -1: -.55 + .06 * math.sin(a + 1)}, "tail": (.15 * math.sin(a / 2), .45 + .15 * math.sin(a)),
         "ear": {s: (.50 if i % 2 == 0 else -.40) for s in (-1, 1)}, "eyes": "open", "mouth": "open", "look": (.2, 0)}
    return p, {"lift": TALL * .24 / .0112 + 2.2 * math.sin(a), "sx": 1.03, "sy": .98}


def after(action, i, n, p, P):
    if ELDER and action != "run" and not (action == "look" and i >= 9):
        p["ear"] = {s: .10 + .04 * math.sin(math.tau * i / n) for s in (-1, 1)}  # wings held open, breathing
    return p, P


MOVES = {"punch": bite, **({"run": fly} if ELDER else {})}
STAGE_MOVES = {"run": fly} if ELDER else {}
