"""The chili lizard family, on the raccoon's rig: Chilipip (a tiny lizard shaped like a chili, green stem on its head),
Salsalamander (pepper ridges down its back), Scovillisk (a crown of flames, a collar of leaves).
Skin like a ripe chili: smooth, waxy, deep red with a paler belly; a lizard's wide mouth and long tapering tail."""
import math, os
import numpy as np
from model import *
import raccoon as RC
from raccoon import joint, SHAPES

STAGE = os.environ.get("CHILI", "chilipip")
K = {"chilipip": 0, "salsalamander": 1, "scovillisk": 2}[STAGE]
FUR_ = ("#e64a30", "#c8341f", "#9a1c1e")[K]
PALE = ("#fba27e", "#f6ab45", "#f3c94c")[K]
DARK = ("#c0301f", "#9c2418", "#6e1216")[K]
NOSE, PINK = "#5a1210", ("#ff9a84", "#f57a5a", "#d8483e")[K]
BW = (.90, 1.0, 1.10)[K]  # how stout the body is
GREEN, GREEN2, G = "#4f9a3a", "#77c052", .22
HC, HR = (0, -.02, 1.32), ((.60, .56, .53), (.68, .56, .45), (.55, .56, .56))[K]
ARM = {s: dict(S=np.array([s * .31, -.02, .74]), d=np.array([s * .766, 0, -.643]), L1=.25, L2=.24) for s in (-1, 1)}
NAME = STAGE
ELDER = STAGE == "scovillisk"
HS = (1.0, .84, .74)[K]  # the head grows less than the body
TALL = (1.38, 1.72, 2.02)[K]
NECK = np.array([0, 0, .92], np.float32)
MID = STAGE == "salsalamander"


def build(cache=None):
    m = Model(NAME)
    I = Frame()
    hb = Ball(I, HC, HR)
    bb = Ball(I, (0, 0, .52), (.38, .34, .40))
    B = m.bone
    B("hips", None, (0, 0, .40))
    B("chest", "hips", (0, 0, .56))
    B("head", "chest", (0, 0, .92))
    for s in (-1, 1):
        a = ARM[s]
        a["E"] = a["S"] + a["L1"] * a["d"]
        a["Wr"] = a["E"] + a["L2"] * a["d"]
        B(f"ear{s}", "head", tuple(NECK + (np.array([s * .30, .02, 1.74]) - NECK) * HS))
        B(f"armU{s}", "chest", a["S"])
        B(f"armF{s}", f"armU{s}", a["E"])
        B(f"hand{s}", f"armF{s}", a["Wr"])
        B(f"legU{s}", "hips", (s * .19, 0, .32))
        B(f"foot{s}", f"legU{s}", (s * .20, -.01, .12))
    # the tail: long and thick at the root, lying low behind and curling round to one side, the tip lifted
    tp = spline(([(0, .26, .34), (.06, .40, .26), (.12, .50, .24), (.17, .56, .28), (.20, .58, .34)],
                 [(0, .26, .34), (.22, .56, .20), (.52, .70, .15), (.80, .62, .20), (.96, .44, .34)],
                 [(0, .26, .36), (.20, .58, .22), (.48, .78, .18), (.78, .78, .30), (.90, .62, .52)])[K], 12)
    for i in range(4):
        B(f"tail{i}", "hips" if i == 0 else f"tail{i - 1}", tp[i * 3])
    f = m.face
    f.update(look=(0, 0), blink=0, eyes="open", mouth="shut")
    mouth = curve2([(-.20, -.165), (-.12, -.215), (0, -.232), (.12, -.215), (.20, -.165)])
    m.sc.short.append((hb.at(0, -.16), .17))

    def head_paint(P):
        a, b = hb.ab(P)
        x = np.abs(a)
        pt = Paint(len(P), FUR_, G)
        pt.lay(.85 * edge(ell2(x, b, 0, -.34, .30, .13), .06), PALE)  # paler chin and jaw
        pt.lay(.8 * edge(ell2(x, b, .45, -.13, .10, .06), .04), PINK)
        for sx in (-1, 1):  # nostrils
            pt.lay(edge(ell2(a, b, sx * .045, -.10, .012, .016), .004), NOSE)
        if f["mouth"] == "open":
            d = np.maximum(ell2(a, b, 0, -.235, .085, .075), b + .20)
            pt.lay(edge(d), "#5b1f2b")
            pt.lay(edge(np.maximum(ell2(a, b, 0, -.285, .050, .028), d)), "#f08a96")
        else:
            pt.lay(edge(line2(a, b, mouth) - .010), NOSE)
        return pt.c

    def body_paint(P):
        a, b = bb.ab(P)
        pt = Paint(len(P), FUR_, G).lay(edge(ell2(a, b, 0, -.02, .22 * BW, .31), .05), PALE)
        if K == 2:  # belly plates
            pt.lay(.6 * edge(np.abs((b * 9) % 1 - .5) - .07, .04) * edge(ell2(a, b, 0, -.02, .22 * BW, .31), .02), "#c98a1e")
        if K == 1:  # freckles of a darker red on its sides
            q = P * 16
            pt.lay(.6 * edge(.75 - np.sin(q[:, 0] + np.sin(q[:, 2] * 1.3)) * np.sin(q[:, 2] * 1.1 + q[:, 1]), .12) * (np.abs(a) > .25), DARK)
        return pt.c

    A = m.add
    hx = lambda P: (P - NECK) / HS + NECK
    hp = lambda p: tuple(NECK + (np.asarray(p, np.float32) - NECK) * HS)

    def HA(bone, fn, paint, **kw):
        m.add(bone, lambda P: fn(hx(P)) * HS, lambda P: paint(hx(P)), **kw)
    m.HA = HA
    A("hips", lambda P: ellipsoid(P, (0, -.01, .42), (.39 * BW, .35 * BW, .32), I), body_paint)
    A("chest", lambda P: ellipsoid(P, (0, 0, .65), (.31 * BW, .28 * BW, .33), I), body_paint, k=.16)
    tr = np.interp(np.linspace(0, 1, 13), [0, .3, .65, 1], ([.14, .11, .08, .04], [.16, .13, .08, .022], [.20, .17, .11, .05])[K])

    def tail_paint(P):
        t = along(P, tp)
        pt = Paint(len(P), FUR_, G).lay(edge((.85 - t) * .6, .05), DARK)
        if K >= 1:  # dark bands
            pt.lay(.55 * edge(np.abs((t * 5) % 1 - .5) - .16, .06), DARK)
        return pt.c

    def tail_w(P):
        t = along(P, tp) * 4
        return {f"tail{i}": np.clip(1 - np.abs(t - (i + .9)) / 1.0, 0, 1) if i < 3 else np.clip(t - 2.9, 0, 1) for i in range(4)}
    A(tail_w, lambda P: tube(P, tp, tr, .06), tail_paint, k=joint((0, .26, .34), .10, .18))
    # head: a plump chili of a head with a short, wide lizard muzzle; the green cap and stem sit on top
    HA("head", lambda P: ellipsoid(P, HC, HR, I), head_paint, k=.05)
    for s in (-1, 1):
        HA("head", lambda P, s=s: ellipsoid(P, (s * .26, -.10, 1.17), (.33, .31, .25), I), head_paint, k=.22)
    MZ = (((0, -.44, 1.17), (.27, .20, .14)), ((0, -.50, 1.15), (.36, .27, .14)), ((0, -.58, 1.20), (.25, .34, .17)))[K]
    HA("head", lambda P: ellipsoid(P, MZ[0], MZ[1], I), head_paint, k=.14)
    if K == 2:  # stern little brow ridges and two nostril bumps
        for s in (-1, 1):
            HA("head", lambda P, s=s: ellipsoid(P, (s * .29, -.40, 1.52), (.15, .08, .05), Frame((0, 0, 0), rot(roll=0))), flat(DARK, G), k=.04)
            HA("head", lambda P, s=s: ellipsoid(P, (s * .08, -.86, 1.27), (.05, .05, .04), I), flat(FUR_, G), k=.04)
    if K == 0:
        HA("head", lambda P: ellipsoid(P, (0, .0, 1.80), (.30, .28, .075), I), flat(GREEN, .12), k=.03)
        st = spline([(0, 0, 1.84), (0, .02, 1.98), (.05, .05, 2.08), (.13, .07, 2.14)], 8)
        HA("head", lambda P: tube(P, st, np.linspace(.055, .040, 9), .0), flat(GREEN, .12), k=.03)
    for s in (-1, 1):
        _eye(m, hb, s, .27, .04, .130, .155)
        ear = Frame((s * .30, .02, 1.74), rot(roll=s * 1.05))
        if K == 0:
            HA(f"ear{s}", lambda P, ear=ear: ellipsoid(P, (0, 0, .06), (.085, .10, .16), ear), flat(GREEN, .12), k=.05)
        elif K == 1:  # little green horn-peppers at the sides of its head
            HA(f"ear{s}", lambda P, ear=ear: cone(P, ear.to_world((0, 0, -.02)), ear.to_world((0, .04, .24)), .075, .025), flat(GREEN, .12), k=.04)
        else:  # a basilisk's frill: a fan of leaves at each side of the head
            fr = Frame((s * .50, .10, 1.40), rot(roll=s * 1.35))
            for j_, (tl, L) in enumerate(((-.7, .26), (-.2, .36), (.3, .40), (.8, .30))):
                lf = Frame((0, 0, 0), rot(roll=tl * s), parent=fr)
                HA(f"ear{s}", lambda P, lf=lf, L=L: ellipsoid(P, (0, 0, L * .55), (.10, .03, L * .55), lf), flat(GREEN2 if j_ % 2 else GREEN, .12), k=.02)
    # arms as the raccoon's, so every move fits; the paws are webbed, dark, with soft pads on the palm
    for s in (-1, 1):
        a = ARM[s]
        S, E, Wr, d = a["S"], a["E"], a["Wr"], a["d"]

        def arm_paint(P, Wr=Wr, d=d):
            return Paint(len(P), FUR_, G).lay(edge(-((P - Wr) @ d) - .035, .04), DARK).c
        A(f"armU{s}", lambda P, S=S, E=E: cone(P, S, E, .104, .090), arm_paint, k=joint(S, .09, .15))
        A(f"armF{s}", lambda P, E=E, Wr=Wr: cone(P, E, Wr, .090, .080), arm_paint, k=.045)
        palm = Wr + .055 * d

        def pad_paint(P, palm=palm, d=d):
            q = P - palm
            fr = q[:, 1]
            lat = np.linalg.norm(q - np.outer(q @ d, d) - np.outer(q[:, 1], [0, 1, 0]), axis=1)
            return Paint(len(P), DARK, G).lay(edge(np.hypot((q @ d) / .05, lat / .045) * .045 - .045, .008) * (fr > .02), PALE, .1).c
        A(f"hand{s}", lambda P, palm=palm: ellipsoid(P, palm, (.088, .060, .088)), pad_paint, k=.04)
        a["toes"] = []
        m.sc.short.append((palm + .05 * d, .10))
        w = np.array([s * .643, 0, .766])
        for i in range(4):
            u = (i - 1.5) / 1.5
            base = palm + (.050 - .012 * u * u) * d + u * .060 * w
            tip = base + (.068 - .012 * u * u) * (d + u * .30 * w)
            B(f"toe{s}{i}", f"hand{s}", base)
            a["toes"].append((base, tip))
            A(f"toe{s}{i}", lambda P, base=base, tip=tip: cone(P, base, tip, .034, .020),
              (lambda P, tip=tip: Paint(len(P), DARK, G).lay(edge(np.linalg.norm(P - tip, axis=1) - .026, .006), "#fbe9d2", .2).c), k=.02)
    # short legs, broad webbed feet
    for s in (-1, 1):
        H, An = np.array([s * .19, 0, .32]), np.array([s * .20, -.01, .12])
        A(f"legU{s}", lambda P, H=H, An=An: cone(P, H, An, .15, .128), flat(FUR_, G), k=joint(H, .10, .2))
        A(f"foot{s}", lambda P, s=s: ellipsoid(P, (s * .20, -.10, .072), (.135, .20, .072), I), flat(DARK, G), k=.05)
        m.sc.short.append((np.array([s * .20, -.20, .07]), .10))
        for dx in (-.08, 0, .08):
            A(f"foot{s}", lambda P, s=s, dx=dx: ellipsoid(P, (s * .20 + dx, -.27, .060), (.046, .060, .040), I), (lambda P: Paint(len(P), DARK, G).lay(edge(P[:, 1] + .30, .01), "#fbe9d2", .2).c), k=.03)
    # what grows on it
    m.box = ((-1.1, -.9, -.03), (1.25, 1.35, 2.30))
    if MID:  # pepper ridges: a crest over the head, down the back and along the tail
        for y, z, r, bone in ((.30, .86, .11, "chest"), (.345, .68, .13, "chest"), (.36, .50, .11, "hips"), (.33, .34, .08, "hips")):
            A(bone, lambda P, y=y, z=z, r=r: ellipsoid(P, (0, y + r * .7, z), (r * .55, r * 1.3, r), I), flat(GREEN, .12), k=.03)
        for y, z, r in ((-.30, 1.78, .09), (-.08, 1.84, .12), (.16, 1.80, .13), (.36, 1.66, .12), (.48, 1.46, .10)):
            HA("head", lambda P, y=y, z=z, r=r: ellipsoid(P, (0, y, z), (r * .5, r, r * 1.25), I), flat(GREEN, .12), k=.03)
        for i_ in (2, 4, 6, 8):
            c0 = tp[i_] + np.array([0, 0, tr[i_] + .02])
            A(f"tail{min(3, i_ // 3)}", lambda P, c0=c0, i_=i_: ellipsoid(P, c0, (.035, .06 - .003 * i_, .075 - .004 * i_), I), flat(GREEN, .12), k=.02)
    if ELDER:  # a crown of flames, a collar of leaves
        for a_, L, r in ((-1.1, .26, .085), (-.55, .40, .10), (0, .56, .125), (.55, .40, .10), (1.1, .26, .085)):
            b0 = np.array([math.sin(a_) * .30, .02, 1.70 + math.cos(a_) * .12])
            t0 = b0 + L * np.array([math.sin(a_) * .7, 0, 1.0])

            def flame(P, b0=b0, t0=t0):
                t = np.clip(((P - b0) @ (t0 - b0)) / ((t0 - b0) @ (t0 - b0)), 0, 1)
                return Paint(len(P), "#ff7a1a", .3).lay(np.clip(1.6 * t - .2, 0, 1), "#ffd23a", .3).c
            HA("head", lambda P, b0=b0, t0=t0, r=r: cone(P, b0, t0, r, .012), flame, k=.03)
        for a_ in np.linspace(0, 2 * math.pi, 7)[:-1]:
            c0 = np.array([math.sin(a_) * .30, -math.cos(a_) * .27, .90])
            lf = Frame(c0, rot(yaw=-a_))
            A("chest", lambda P, lf=lf: ellipsoid(P, (0, -.05, -.02), (.085, .13, .03), lf), flat(GREEN2, .12), k=.02)
    if K == 2:  # a flame at the tip of its tail
        f0 = tp[-1] + np.array([0, 0, -.02])
        t0 = f0 + np.array([.05, -.04, .30])
        A("tail3", lambda P: smin(ellipsoid(P, f0 + (0, 0, .07), (.10, .10, .10)), cone(P, f0 + (0, 0, .07), t0, .085, .01), .03), (lambda P: flame(P, f0, t0)), k=.02)
    m.arms, m.tall = ARM, 2.0
    return m.build(m.box, cache=cache)


def _eye(m, hb, s, a, b, rx, rz):
    E = hb.frame(s * a, b, k=.985, face=.5)
    ry = rx * .6
    f = m.face
    m.sc.short.append((NECK + (E.to_world((0, 0, 0)) - NECK) * HS, rz * 1.5))
    top, bot, lid = hexc("#1e120c"), hexc("#7a4a24"), hexc(FUR_)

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
            pt.lay(edge((line2(u * s, v, SHAPES[how]) - .09) * rx), "#2a1a14", 0.0)
        else:
            blink = max(f["blink"], .5 if how == "half" else 0)
            if blink > 0:
                d = (1 - 2 * blink) - v - .22 * u * u
                pt.lay(edge(d * rz), lid, 0.0)
                pt.lay(edge(np.abs(d * rz) - .010), "#17121d", 0.0)
        return pt.c
    m.HA("head", lambda P: ellipsoid(P, (0, ry * .5, 0), (rx, ry, rz), E), paint, k=.006, soft=.002, over=True)


pose = RC.pose
FUR = None  # chili skin: smooth and waxy

TAIL_RUN = [.3, .3]


def FISH_TAIL(name, sw, lf):
    """Fishing, seen from behind: heaving or drooping, the long tail is carried higher so it stays in the picture."""
    low = name[:4] in ("pull", "droo", "thro", "stri")
    if name[:4] == "pull":
        return (.6 + .25 * sw, 6.0 + .3 * lf)
    return (1.3 + .25 * sw, (.35 if low else -.5) + .3 * lf)
