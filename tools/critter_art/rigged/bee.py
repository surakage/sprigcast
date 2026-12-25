"""The bee family, on the raccoon's rig: Pollipuff (a fuzzy ball of pollen with a face, two tiny wings and a stub of
a tail), Hummbud (a young bee: stripes, a flower by its feeler, a little basket of flowers at its hip), Hiveheart
(the queen: a honeycomb crown, a white ruff, long wings, a full striped tail). The wings turn on the bones the
tools call ears (pose key "ear"), the striped tail on the tail bones; the feelers stand on the head."""
import math, os
import numpy as np
from model import *
import raccoon as RC
from raccoon import joint, SHAPES
from flower import petal

KIND = os.environ.get("BEE", "pollipuff")
NAME = KIND
KIT, MID, ELDER = KIND == "pollipuff", KIND == "hummbud", KIND == "hiveheart"
YEL, YEL2, FACE, DARK, PINK, WING, GOLD, WHITE = "#f7c948", "#eaa92c", "#fdf0c0", "#4a3426", "#f5a19a", "#eaf5fb", "#f0a830", "#fff9ec"
HC, HR = (0, -.02, 1.33), (.59, .55, .53)
ARM = {s: dict(S=np.array([s * .27, -.02, .74]), d=np.array([s * .766, 0, -.643]), L1=.24, L2=.23) for s in (-1, 1)}
HS = {"pollipuff": 1.0, "hummbud": .82, "hiveheart": .74}[KIND]
TALL = {"pollipuff": 1.30, "hummbud": 1.58, "hiveheart": 1.92}[KIND]
GAIT = "hover"
NECK = np.array([0, 0, .92], np.float32)
FUR = {"length": .050 if KIT else .034, "count": 17000, "kids": 16}


def build(cache=None):
    m = Model(NAME)
    I = Frame()
    hb = Ball(I, HC, HR)
    B = m.bone
    B("hips", None, (0, 0, .40))
    B("chest", "hips", (0, 0, .56))
    B("head", "chest", (0, 0, .92))
    hp = lambda p: NECK + (np.asarray(p, np.float32) - NECK) * HS
    hx = lambda P: (P - NECK) / HS + NECK

    def HA(bone, fn, paint, **kw):
        m.add(bone, lambda P: fn(hx(P)) * HS, lambda P: paint(hx(P)), **kw)
    m.HA = HA
    for s in (-1, 1):
        a = ARM[s]
        a["E"] = a["S"] + a["L1"] * a["d"]
        a["Wr"] = a["E"] + a["L2"] * a["d"]
        B(f"ear{s}", "chest", (s * .12, .24, .84))
        B(f"armU{s}", "chest", a["S"])
        B(f"armF{s}", f"armU{s}", a["E"])
        B(f"hand{s}", f"armF{s}", a["Wr"])
        B(f"legU{s}", "hips", (s * .16, 0, .30))
        B(f"foot{s}", f"legU{s}", (s * .17, -.01, .11))
    k = {"pollipuff": .55, "hummbud": .85, "hiveheart": 1.3}[KIND]
    tp = spline([(0, .20, .42), (0, .20 + .26 * k, .38), (0, .20 + .46 * k, .30), (0, .20 + .60 * k, .20), (0, .20 + .68 * k, .10)], 12)
    tr = np.interp(np.linspace(0, 1, 13), [0, .3, .65, .92, 1], [.20, .26, .21, .07, .02]) * (.75 + .25 * k) * (1.15 if ELDER else 1)
    for i in range(4):
        B(f"tail{i}", "hips" if i == 0 else f"tail{i - 1}", tp[i * 3])
    f = m.face
    f.update(look=(0, 0), blink=0, eyes="open", mouth="shut")
    mouth = curve2([(-.060, -.212), (-.031, -.238), (0, -.220), (.031, -.238), (.060, -.212)])
    m.sc.short.append((NECK + (hb.at(0, -.10) - NECK) * HS, .34))

    def head_paint(P):
        a, b = hb.ab(P)
        x = np.abs(a)
        pt = Paint(len(P), YEL)
        pt.lay(edge(smin(ell2(x, b, 0, -.06, .40, .30), ell2(x, b, 0, -.22, .30, .16), .08), .04), FACE)
        pt.lay(.8 * edge(ell2(x, b, .40, -.19, .095, .058), .035), PINK)
        if f["mouth"] == "open":
            d = np.maximum(ell2(a, b, 0, -.245, .055, .06), b + .214)
            pt.lay(edge(d), "#6b2530")
            pt.lay(edge(np.maximum(ell2(a, b, 0, -.285, .034, .024), d)), "#f08a96")
        else:
            pt.lay(edge(line2(a, b, mouth) - .010), "#6a4028")
        return pt.c

    def body_paint(P):
        pt = Paint(len(P), YEL)
        if ELDER:  # the queen's coat is deep honey, patterned in honeycomb
            pt = Paint(len(P), "#f0a02c")
            hs = .115
            a2 = np.stack([np.arctan2(P[:, 0], -P[:, 1]) * .30, P[:, 2]], 1)
            hh = np.array([hs, hs * 1.732])
            ga, gb = (a2 % hh) - hh / 2, ((a2 - hh / 2) % hh) - hh / 2
            g = np.where((np.linalg.norm(ga, axis=1) < np.linalg.norm(gb, axis=1))[:, None], ga, gb)
            hd = np.maximum(np.abs(g[:, 0]), np.abs(g[:, 0]) * .5 + np.abs(g[:, 1]) * .866)
            pt.lay(edge(hs * .5 - .014 - hd, .006), "#ffd76a")
            return pt.c
        if not KIT:
            z = P[:, 2]
            pt.lay(edge(np.abs(z - .44) - .055, .012), DARK)
            pt.lay(edge(np.abs(z - .68) - .05, .012), DARK)
        return pt.c

    def tail_paint(P):
        t = along(P, tp)
        pt = Paint(len(P), YEL2 if not KIT else YEL)
        if not KIT:
            pt.lay(edge(np.abs(((t * (3.2 if ELDER else 2.4) + .25) % 1) - .5) - .25, .03) * (t > .12), DARK)
        pt.lay(edge(.93 - t, .01), DARK, .3)  # the sting, small and blunt
        return pt.c

    A = m.add
    A("hips", lambda P: ellipsoid(P, (0, -.01, .43), (.34, .32, .30), I), body_paint)
    A("chest", lambda P: ellipsoid(P, (0, 0, .67), (.28, .26, .30), I), body_paint, k=.16)

    def tail_w(P):
        t = along(P, tp) * 4
        return {f"tail{i}": np.clip(1 - np.abs(t - (i + .9)) / 1.0, 0, 1) if i < 3 else np.clip(t - 2.9, 0, 1) for i in range(4)}
    A(tail_w, lambda P: tube(P, tp, tr, .05), tail_paint, k=joint((0, .20, .42), .10, .2))
    HA("head", lambda P: ellipsoid(P, HC, HR, I), head_paint, k=.05)
    for s in (-1, 1):
        HA("head", lambda P, s=s: ellipsoid(P, (s * .26, -.10, 1.19), (.32, .31, .25), I), head_paint, k=.22)
        _eye(m, hb, s, .26, .03, .130, .155)
        # feelers: a thin dark stalk bent forward, a round tip
        f0, f1, f2 = hp((s * .20, -.10, 1.80)), hp((s * .30, -.16, 2.02)), hp((s * .38, -.30, 2.10))
        A("head", lambda P, f0=f0, f1=f1, f2=f2: tube(P, np.array([f0, f1, f2]), np.full(3, .026 * HS), .01), flat(DARK, .12), k=.012, soft=.003)
        A("head", lambda P, f2=f2: ellipsoid(P, f2, np.full(3, .062 * HS)), flat(DARK, .2), k=.008, soft=.003)
        m.sc.short.append((f1, .22))
        # wings
        r0 = np.array([s * .12, .24, .84])
        L = {"pollipuff": .40, "hummbud": .74, "hiveheart": .98}[KIND]
        petal(m, f"ear{s}", r0, r0 + np.array([s * .78, .30, .62]) * (L / .78), .24 * L / .78 + .05, (-s * .15, -1, .1), c1=WING, c2="#ffffff", vein="#b9d6e8", th=.014, cup=.1)
        if not KIT:
            petal(m, f"ear{s}", r0 - (0, 0, .05), r0 + np.array([s * .66, .26, .06]) * (L / .78), .15 * L / .78 + .03, (-s * .15, -1, -.05), c1=WING, c2="#ffffff", vein="#b9d6e8", th=.014, cup=.1)
        m.sc.short.append((r0 + np.array([s * .4, .2, .3]), .7))
    # thin dark arms and legs with small round ends
    for s in (-1, 1):
        a = ARM[s]
        S, E, Wr, d = a["S"], a["E"], a["Wr"], a["d"]
        A(f"armU{s}", lambda P, S=S, E=E: cone(P, S, E, .060, .052), flat(DARK, .06), k=joint(S, .05, .10))
        A(f"armF{s}", lambda P, E=E, Wr=Wr: cone(P, E, Wr, .052, .050), flat(DARK, .06), k=.03)
        A(f"hand{s}", lambda P, Wr=Wr, d=d: ellipsoid(P, Wr + .045 * d, (.070, .060, .075)), flat(DARK, .06), k=.03)
        a["toes"] = []
        for i in range(4):
            B(f"toe{s}{i}", f"hand{s}", Wr + .06 * d)
            a["toes"].append((Wr + .06 * d, Wr + .12 * d))
        H, An = np.array([s * .16, 0, .30]), np.array([s * .17, -.01, .11])
        A(f"legU{s}", lambda P, H=H, An=An: cone(P, H, An, .075, .058), flat(DARK, .06), k=joint(H, .06, .14))
        A(f"foot{s}", lambda P, s=s: ellipsoid(P, (s * .17, -.07, .060), (.085, .135, .060), I), flat(DARK, .06), k=.04)
    if MID:  # a flower by one feeler, a basket of flowers at its hip
        fc = hp((-.34, -.28, 1.74))
        for k_ in range(5):
            dd = np.array([math.cos(k_ * 1.257), -.2, math.sin(k_ * 1.257)]) * .075 * HS
            A("head", lambda P, dd=dd: ellipsoid(P, fc + dd, np.array((.062, .028, .062)) * HS), flat("#f58fb0", .06), k=.008, soft=.002)
        A("head", lambda P: ellipsoid(P, fc + (0, -.03, 0), np.full(3, .042 * HS)), flat("#fff3c4", .1), k=.006, soft=.002)
        m.sc.short.append((fc, .2))
        bc = np.array([.36, -.16, .36])

        def weave(P):
            q = (P - bc) * 40
            return Paint(len(P), "#c79a5c", .05).lay(edge(np.sin(q[:, 2] * 1.6) * np.sin(np.arctan2(q[:, 0], q[:, 1]) * 9) - .1, .3) * .6, "#9c7140", .05).c
        A("hips", lambda P: cone(P, bc - (0, 0, .10), bc + (0, 0, .09), .105, .135), weave, k=.01, soft=.003)
        A("hips", lambda P: torus(P, bc + (0, 0, .09), .135, .022, I), flat("#9c7140", .05), k=.006, soft=.002)
        A("hips", lambda P: torus(P, (0, 0, 0), .125, .016, Frame(tuple(bc + (0, 0, .11)), rot(pitch=math.pi / 2))), flat("#9c7140", .05), k=.006, soft=.002)
        for dx, dy, col in ((-.06, -.03, "#f58fb0"), (.05, -.04, "#ffffff"), (0, .05, "#c9a0f0")):
            c = bc + (dx, dy, .13)
            A("hips", lambda P, c=c: ellipsoid(P, c, (.06, .06, .045)), flat(col, .06), k=.008, soft=.002)
            A("hips", lambda P, c=c: ellipsoid(P, c + (0, -.02, .035), (.025, .025, .02)), flat("#f6c945", .1), k=.004, soft=.002)
        m.sc.short.append((bc + (0, 0, .05), .26))
    if ELDER:  # the queen shows her middle pair of legs, folded at her waist
        for s in (-1, 1):
            q0, q1, q2 = np.array([s * .26, -.04, .60]), np.array([s * .40, -.12, .46]), np.array([s * .30, -.26, .40])
            A("chest", lambda P, q0=q0, q1=q1, q2=q2: tube(P, np.array([q0, q1, q2]), np.full(3, .050), .01), flat(DARK, .06), k=.02)
            A("chest", lambda P, q2=q2: ellipsoid(P, q2, (.062, .062, .062)), flat(DARK, .06), k=.02)
    if ELDER:  # a white ruff, and a crown of honeycomb cells
        A("chest", lambda P: torus(P, (0, -.01, .90), .30, .15, I, (1, 1, .8)), flat(WHITE), k=.03)
        for j in range(5):
            th = (j - 2) * .36
            c = hp((.36 * math.sin(th), -.16 - .30 * math.cos(th) + .30, 1.86 - .03 * abs(j - 2)))
            hgt = (.34 - .07 * abs(j - 2)) * HS

            def cell(P, c=c, hgt=hgt, th=th):
                q = P - c
                x, y = q[:, 0] * math.cos(th) + q[:, 1] * math.sin(th), -q[:, 0] * math.sin(th) + q[:, 1] * math.cos(th)
                hexd = np.maximum(np.abs(x), np.abs(x) * .5 + np.abs(y) * .866) - .075 * HS
                return np.maximum(hexd, np.abs(q[:, 2] - hgt / 2) - hgt / 2) - .012

            def cell_paint(P, c=c, hgt=hgt):
                return Paint(len(P), GOLD, .3).lay(edge(np.linalg.norm((P - c - (0, 0, hgt))[:, :2], axis=1) - .045 * HS, .006) * (P[:, 2] > c[2] + hgt - .004), "#ffd76a", .5).c
            A("head", cell, cell_paint, k=.01, soft=.003)
            m.sc.short.append((c + (0, 0, .08), .14))
    m.box = ((-1.35, -.9, -.03), (1.35, 1.35, 2.40))
    m.arms, m.tall = ARM, 2.0
    m.build(m.box, cache=cache)
    from grow import grow
    if MID:  # a young worker: slimmer, with a waist, its wings grown
        grow(m, .12, .34, .86, wide=.84, arms=ARM)
    if ELDER:  # the queen is tall and long-waisted
        grow(m, .26, .34, .86, wide=.92, arms=ARM)
    return m


def _eye(m, hb, s, a, b, rx, rz):
    E = hb.frame(s * a, b, k=.985, face=.5)
    ry = rx * .6
    f = m.face
    m.sc.short.append((NECK + (E.to_world((0, 0, 0)) - NECK) * HS, rz * 1.5))
    top, bot, lid = hexc("#1e120c"), hexc("#7a4a24"), hexc(FACE)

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
            pt.lay(edge((line2(u * s, v, SHAPES[how]) - .09) * rx), DARK, 0.0)
        else:
            blink = max(f["blink"], .5 if how == "half" else 0)
            if blink > 0:
                d = (1 - 2 * blink) - v - .22 * u * u
                pt.lay(edge(d * rz), lid, 0.0)
                pt.lay(edge(np.abs(d * rz) - .010), DARK, 0.0)
        return pt.c
    m.HA("head", lambda P: ellipsoid(P, (0, ry * .5, 0), (rx, ry, rz), E), paint, k=.006, soft=.002, over=True)


pose = RC.pose
TAIL_RUN = [0, .4]


def after(action, i, n, p, P):
    """A bee has legs and wings: it stands and walks on its legs with its wings folded back, and flies when it runs.
    Its wings beat whenever it is off the ground (the run, the sting dive, a jump, the turn into a bolt)."""
    air = action == "run"
    if action == "punch":
        hop = min(1.0, 1.6 * math.sin(math.pi * i / (n - 1)))
        P["lift"] = max(0.0, P.get("lift", 0) + TALL * .32 / .0112 * hop)
        air = hop > .08
    if action == "look" and os.environ.get("POSES"):
        air = i >= 9
    if action in ("jump", "cheer", "spawn", "burst", "flail"):
        air = True
    if air:
        p["ear"] = {s: (.50 if i % 2 == 0 else -.42) for s in (-1, 1)}
    else:
        p["ear"] = {s: .34 + .03 * math.sin(math.tau * i / n) for s in (-1, 1)}
    return p, P


def fly(m, i, n):
    """In a hurry a bee tips forward and flies: head up, front legs tucked, back legs and striped tail trailing."""
    a = i / n * math.tau * 2
    p = {"hips": (0, 0, 0, 0, .72), "chest": (0, .12, 0), "head": (0, -.74, 0), "hand": {s: (s * .18, -.20, -.26 + .02 * math.sin(a + s)) for s in (-1, 1)},
         "open": {-1: .4, 1: .4}, "leg": {1: -.55 + .06 * math.sin(a), -1: -.55 + .06 * math.sin(a + 1)}, "tail": (.15 * math.sin(a / 2), .5 + .2 * math.sin(a)),
         "eyes": "open", "mouth": "open", "look": (.2, 0)}
    return p, {"lift": TALL * .30 / .0112 + 2.2 * math.sin(a), "sx": 1.03, "sy": .98}


def sting(m, i, n):
    """A bee's attack is a sting dive: it rears up and back, then darts down and forward with its tail swung under."""
    u = i / (n - 1)
    coil = math.sin(math.pi * min(1.0, u / .32)) ** 2 if u < .32 else 0.0
    w = min(1.0, max(0.0, (u - .28) / .22))
    back = min(1.0, max(0.0, (u - .64) / .36))
    lunge = w * w * (3 - 2 * w) * (1 - back * back * (3 - 2 * back))
    p = {"hips": (0, 0, 0, 0, -.30 * coil - .55 * lunge), "chest": (0, -.10 * coil + .10 * lunge, 0), "head": (0, .10 * coil + .45 * lunge, 0),
         "hand": {s: (s * .22, -.22 - .05 * lunge, -.20 + .12 * coil) for s in (-1, 1)}, "open": {-1: .5, 1: .5}, "leg": {1: .2 + .5 * lunge, -1: .2 + .5 * lunge},
         "tail": (0, STING * lunge + .4 * coil), "eyes": "open", "mouth": "open" if lunge > .3 else "shut", "look": (.25, 0)}
    return p, {"along": 16 * lunge - 5 * coil, "lift": 5 * coil - 5 * lunge, "sx": 1 + .05 * lunge, "sy": 1 - .03 * lunge}


STING = float(os.environ.get("STING", "-6"))
MOVES = {"run": fly, "punch": sting}
STAGE_MOVES = {"run": fly}
