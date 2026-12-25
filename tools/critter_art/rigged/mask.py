"""Masquelet, Totemask and Ancestree: one mask spirit growing up, on the raccoon's rig (the same bones, so the same
moves turn it). Masquelet is a shy little mint-pale spirit hiding behind a carved wooden mask with two feathers; it
has no legs and drifts with a wisp of a tail. Totemask is taller and wears three masks, one above the other, each a
different mood, with strings of beads between them. Ancestree has put down roots: a bark trunk with the same smiling
mask for a face, a crown of leaves, and the other two masks hanging from its branches. MASK=<name> picks which.
Smooth spirit, carved wood, bark and leaves: no fur."""
import math, os
import numpy as np
from model import *
import raccoon as RC
from raccoon import _eye, joint, SHAPES  # noqa: F401

NAME = os.environ.get("MASK", "masquelet")
K = {"masquelet": 0, "totemask": 1, "ancestree": 2}[NAME]
TALL = (1.45, 1.80, 1.68)[K]  # the family grows
GAIT = "upright"
FUR = None
FLOATS = K < 2  # no legs: it hovers
GHOST, GHOST2, WOOD, WOOD2, RED, YEL, BLUE, INK = "#c6efe3", "#8ad2c0", "#dd9456", "#a8642f", "#e0475a", "#ffc93a", "#8fb5dd", "#2a1a14"
BARK, BARK2, LEAF, LEAF2 = "#8a5a36", "#63402a", "#84cf5c", "#43923a"
IRIS = ("#0c4a48", "#2fb5a8")
GG, GW = .14, .10  # the spirit's soft sheen; oiled wood
if K == 0:
    HC, HR = np.array([0, -.02, 1.22]), np.array([.52, .48, .47])
    ARM = {s: dict(S=np.array([s * .27, -.04, .80]), d=np.array([s * .64, 0, -.77]), L1=.19, L2=.18) for s in (-1, 1)}
elif K == 1:
    HC, HR = np.array([0, -.02, 1.66]), np.array([.40, .37, .34])
    ARM = {s: dict(S=np.array([s * .36, -.03, 1.16]), d=np.array([s * .64, 0, -.77]), L1=.24, L2=.23) for s in (-1, 1)}
else:
    HC, HR = np.array([0, -.02, 1.46]), np.array([.47, .43, .42])
    ARM = {s: dict(S=np.array([s * .34, 0, 1.12]), d=np.array([s * .90, 0, -.44]), L1=.36, L2=.34) for s in (-1, 1)}
for a in ARM.values():
    a["d"] = a["d"] / np.linalg.norm(a["d"])


def sm(x, a, b):
    t = np.clip((x - a) / (b - a), 0, 1)
    return t * t * (3 - 2 * t)


def shell(P, C, R, zc, hw, hh, th=.035):
    """A carved mask: a curved shell lying on the front of a ball (C, R), cut to an oval hw wide and hh tall."""
    q = P - C
    e = ellipsoid(P, C, R + th)
    o = (np.hypot(q[:, 0] / hw, (q[:, 2] - zc) / hh) - 1) * min(hw, hh)
    return smax(smax(e, o, .03), q[:, 1] + R[1] * .22, .02)


def carve(pt, u, v, k, wood, paint, mood, live, f=None, ex=.19, ey=.05):
    """The mask's carving and paint, on its own flat sheet (u across, v up), k its size."""
    u, v = u / k, v / k
    x = np.abs(u)
    grain = np.sin(u * 95 + 2.2 * np.sin(v * 6.0)) * np.sin(u * 37 + 1.0)
    pt.lay(.30 * np.clip(grain * 1.5, 0, 1), WOOD2, GW)
    # painted marks: a diamond on the brow, three dots over each eye, a slanted bar on each cheek
    pt.lay(edge((np.abs(u) * 1.5 + np.abs(v - .34)) * k - .055 * k, .004), paint, GW)
    for j in range(3):
        pt.lay(edge((np.hypot(x - (ex - .07 + .07 * j), v - (ey + .205 - .02 * abs(j - 1) * 2)) - .020) * k, .004), paint, GW)
    c, s_ = math.cos(.55), math.sin(.55)
    bu, bv = (x - (ex + .11)) * c + (v - (ey - .21)) * s_, -(x - (ex + .11)) * s_ + (v - (ey - .21)) * c
    pt.lay(edge((np.maximum(np.abs(bu) - .075, np.abs(bv) - .018)) * k, .004), paint, GW)
    if live:  # the eye holes: dark carved rings round its real eyes
        pt.lay(edge((np.hypot((x - ex) / .100, (v - ey) / .116) - 1) * .100 * k, .004), INK, GW)
        mw = .10
        if f and f["mouth"] == "open":
            d = np.maximum(ell2(u, v, 0, -.27, mw * .85, .085), v + .245)
            pt.lay(edge(d * k), INK, GW)
            pt.lay(edge(np.maximum(ell2(u, v, 0, -.325, mw * .5, .03), d) * k), "#f08a96", GW)
        else:
            pt.lay(edge((line2(u, v, [(-mw, -.235), (-mw * .55, -.275), (0, -.288), (mw * .55, -.275), (mw, -.235)]) - .016) * k), INK, GW)
    elif mood == "wow":
        pt.lay(edge((np.hypot(x - ex, v - ey) - .085) * k, .004), INK, GW)
        pt.lay(edge((np.hypot(u / .06, (v + .27) / .075) - 1) * .06 * k, .004), INK, GW)
    elif mood == "sad":
        pt.lay(edge((line2(x, v, [(ex - .09, ey + .035), (ex, ey - .01), (ex + .09, ey - .055)]) - .020) * k, .004), INK, GW)
        pt.lay(edge((line2(u, v, [(-.09, -.30), (-.045, -.262), (0, -.25), (.045, -.262), (.09, -.30)]) - .016) * k, .004), INK, GW)
        pt.lay(edge((np.hypot((x - ex - .05) / .022, (v - ey + .13) / .04) - 1) * .022 * k, .004), "#bfe6ff", GW)  # one carved tear
    else:
        pt.lay(edge((line2(x, v, [(ex - .09, ey - .02), (ex, ey + .045), (ex + .09, ey - .02)]) - .020) * k, .004), INK, GW)
        pt.lay(edge((line2(u, v, [(-.10, -.235), (-.05, -.275), (0, -.288), (.05, -.275), (.10, -.235)]) - .016) * k, .004), INK, GW)
    return pt


def build(cache=None):
    m = Model(NAME)
    I = Frame()
    hb = Ball(I, HC, HR + .035)
    B, A = m.bone, m.add
    hz, cz, nz = ((.56, .74, .98), (.50, .92, 1.38), (.44, .80, 1.20))[K]
    B("hips", None, (0, 0, hz))
    B("chest", "hips", (0, 0, cz))
    B("head", "chest", (0, 0, nz))
    plume = HC + np.array([0, -HR[1] * .62, HR[2] * (.80, .86, .9)[K]])
    for s in (-1, 1):
        a = ARM[s]
        a["E"] = a["S"] + a["L1"] * a["d"]
        a["Wr"] = a["E"] + a["L2"] * a["d"]
        B(f"ear{s}", "head", plume + np.array([s * .05, 0, 0]))
        B(f"armU{s}", "chest", a["S"])
        B(f"armF{s}", f"armU{s}", a["E"])
        B(f"hand{s}", f"armF{s}", a["Wr"])
        B(f"legU{s}", "hips", (s * .20, 0, .34))
        B(f"foot{s}", f"legU{s}", (s * .23, -.01, .12))
    if FLOATS:
        z0 = (.60, .46)[K]
        tp = spline([(0, .02, z0), (0, .06, z0 - .16), (.03, .14, z0 - .30), (.10, .20, z0 - .38), (.19, .19, z0 - .36)], 12)
    else:
        tp = spline([(0, .3, .5), (0, .35, .5), (0, .4, .5), (0, .45, .5), (0, .5, .5)], 12)
    for i in range(4):
        B(f"tail{i}", "hips" if i == 0 else f"tail{i - 1}", tp[i * 3])
    f = m.face
    f.update(look=(0, 0), blink=0, eyes="open", mouth="shut")

    def ghost(P):
        return Paint(len(P), GHOST2, GG).lay(sm(P[:, 2], .2, HC[2] - .2), GHOST, GG).c

    def face_paint(P):  # the live mask
        a, b = hb.ab(P)
        k = float(HR[0]) / .40
        return carve(Paint(len(P), WOOD, GW), a, b + .02 * k, k, WOOD, RED, "smile", True, f).c

    def feather(tag, root, tip, col, wide=.10):
        d = tip - root
        ln = float(np.linalg.norm(d))
        fr = Frame(root, between([0, 0, 1.0], d / ln))

        def paint(P):
            q = fr.local(P)
            pt = Paint(len(P), col, GW)
            pt.lay(.5 * np.clip(1.4 - np.abs(np.sin((q[:, 2] + np.abs(q[:, 0]) * .9) * 55)) / .35, 0, 1) * (np.abs(q[:, 0]) > .012), "#ffffff", GW)
            pt.lay(edge(np.abs(q[:, 0]) - .009, .003), "#fff4d6", GW)
            return pt.c
        A(tag, lambda P: ellipsoid(P, (0, 0, ln * .55), (wide, .028, ln * .52), fr), paint, k=.012, soft=.004)

    def tail_w(P):
        t = along(P, tp) * 4
        return {f"tail{i}": np.clip(1 - np.abs(t - (i + .9)) / 1.0, 0, 1) if i < 3 else np.clip(t - 2.9, 0, 1) for i in range(4)}

    if K == 0:
        A("chest", lambda P: ellipsoid(P, (0, 0, .78), (.33, .30, .30), I), ghost)
        A("hips", lambda P: ellipsoid(P, (0, .01, .60), (.27, .25, .22), I), ghost, k=.12)
        A(tail_w, lambda P: tube(P, tp, np.interp(np.linspace(0, 1, 13), [0, .5, 1], [.20, .10, .035]), .05), ghost, k=.10)
        A("head", lambda P: ellipsoid(P, HC, HR, I), ghost, k=.10)
        A("head", lambda P: shell(P, HC, HR, .0, .44, .43), face_paint, k=.012, soft=.004)
        for s in (-1, 1):
            _eye(m, hb, s, .215, .045, .108, .126, lid_col=WOOD2, iris=IRIS)
        for s, col in ((-1, RED), (1, YEL)):
            feather(f"ear{s}", plume + np.array([s * .05, .01, -.04]), plume + np.array([s * .22, .06, .40]), col, .095)
        top = 2.05
    elif K == 1:
        # a tall column of spirit, and three masks: sad at the bottom, startled in the middle, its own smiling face on top
        A("hips", lambda P: ellipsoid(P, (0, 0, .70), (.40, .36, .32), I), ghost)
        A("chest", lambda P: ellipsoid(P, (0, 0, 1.18), (.42, .38, .32), I), ghost, k=.12)
        A(tail_w, lambda P: tube(P, tp, np.interp(np.linspace(0, 1, 13), [0, .5, 1], [.26, .12, .04]), .05), ghost, k=.12)
        A("head", lambda P: ellipsoid(P, HC, HR, I), ghost, k=.10)
        A("head", lambda P: shell(P, HC, HR, .0, .365, .325), face_paint, k=.012, soft=.004)
        for tag, C, R, wood, paint, mood in (("chest", np.array([0, 0, 1.18]), np.array([.42, .38, .32]), "#e8694e", YEL, "wow"), ("hips", np.array([0, 0, .70]), np.array([.40, .36, .32]), BLUE, "#3a5f9a", "sad")):
            bl = Ball(I, C, R + .035)

            def mp(P, bl=bl, wood=wood, paint=paint, mood=mood, R=R):
                a, b = bl.ab(P)
                k = float(R[0]) / .40
                return carve(Paint(len(P), wood, GW), a, b + .02 * k, k * .95, wood, paint, mood, False).c
            A(tag, lambda P, C=C, R=R: shell(P, C, R, .0, .375, .30), mp, k=.012, soft=.004)
        for s in (-1, 1):
            _eye(m, hb, s, .17, .035, .086, .100, lid_col=WOOD2, iris=IRIS)
        for z, R_, tag in ((.955, .36, "hips"), (1.44, .345, "chest")):  # strings of beads between the masks
            def beads(P, z=z):
                th = np.arctan2(P[:, 0], -P[:, 1])
                i = np.floor(th * 18 / math.tau).astype(int) % 4
                cols = np.stack([hexc(c) for c in ("#ff7a9a", "#ffd257", "#5fb0e6", "#7ccf58")])
                pt = Paint(len(P), cols[i], .35)
                return pt.c

            def bead_d(P, z=z, R_=R_):
                th = np.arctan2(P[:, 0], -P[:, 1])
                ph = ((th * 18 / math.tau) % 1 - .5) * (math.tau / 18) * R_
                rr = np.hypot(P[:, 0], P[:, 1] / .92) - R_
                return np.sqrt(ph * ph + rr * rr + (P[:, 2] - z) ** 2) - .052
            A(tag, bead_d, beads, k=.0, soft=.004)
        for s, col, dx in ((-1, RED, -.20), (1, YEL, .20)):
            feather(f"ear{s}", plume + np.array([s * .04, .01, -.04]), plume + np.array([dx, .06, .36]), col, .085)
        feather("ear1", plume + np.array([0, .03, -.04]), plume + np.array([0, .10, .46]), "#e0353f", .085)
        top = 2.50
    else:
        def bark(P):
            th = np.arctan2(P[:, 0], P[:, 1])
            pt = Paint(len(P), BARK, .05)
            g = np.sin(th * 13 + 1.6 * np.sin(P[:, 2] * 5.0) + P[:, 2] * 1.5)
            pt.lay(.75 * np.clip((g - .35) / .25, 0, 1), BARK2, .05)
            pt.lay(.25 * np.clip((-g - .5) / .3, 0, 1), "#a8744a", .05)
            return pt.c
        A("hips", lambda P: cone(P, (0, 0, .50), (0, 0, .80), .37, .34), bark)
        A("chest", lambda P: cone(P, (0, 0, .78), (0, 0, 1.22), .34, .33), bark, k=.08)
        A("head", lambda P: ellipsoid(P, HC, HR, I), bark, k=.12)
        A("head", lambda P: shell(P, HC, HR, -.02, .395, .385), face_paint, k=.012, soft=.004)
        for s in (-1, 1):
            _eye(m, hb, s, .195, .03, .100, .116, lid_col=WOOD2, iris=IRIS)

        def leaves(P):
            n = np.sin(P[:, 0] * 23 + 1.0) * np.sin(P[:, 1] * 19 + P[:, 0] * 5) * np.sin(P[:, 2] * 27)
            pt = Paint(len(P), LEAF2, .06)
            pt.lay(sm(P[:, 2], HC[2] + .25, HC[2] + .85), LEAF, .06)
            pt.lay(.6 * np.clip(n * 2.2, 0, 1), "#a6e07a", .06)
            pt.lay(.9 * np.clip((-n - .62) / .08, 0, 1) * (np.sin(P[:, 0] * 7 + P[:, 1] * 5) > 0), RED, .06)  # a few leaves have turned
            pt.lay(.9 * np.clip((-n - .62) / .08, 0, 1) * (np.sin(P[:, 0] * 7 + P[:, 1] * 5) <= 0), YEL, .06)
            return pt.c
        cz_ = HC[2] + HR[2] * .78
        for (x, y, z, r) in ((0, .04, .30, .46), (-.36, .02, .12, .34), (.36, .02, .12, .34), (-.20, -.14, .40, .30), (.22, .16, .44, .30), (0, .26, .14, .34), (0, -.26, .20, .30), (.02, .02, .62, .28)):
            A("head", lambda P, x=x, y=y, z=z, r=r: ellipsoid(P, (x, y, cz_ + z), (r, r * .92, r * .78), I) + .028 * np.sin(P[:, 0] * 21) * np.sin(P[:, 1] * 19 + 1) * np.sin(P[:, 2] * 23), leaves, k=.07)
        top = cz_ + 1.0
    # arms: soft nubs for the spirits; branches for the tree, a small mask hanging from each
    for s in (-1, 1):
        a = ARM[s]
        S, E, Wr, d = a["S"], a["E"], a["Wr"], a["d"]
        a["toes"] = []
        palm = Wr + .05 * d
        if K < 2:
            r = (.092, .098)[K]
            A(f"armU{s}", lambda P, S=S, E=E, r=r: cone(P, S, E, r, r * .9), ghost, k=joint(S, .08, .13))
            A(f"armF{s}", lambda P, E=E, Wr=Wr, r=r: cone(P, E, Wr, r * .9, r * .85), ghost, k=.04)
            A(f"hand{s}", lambda P, palm=palm, r=r: ellipsoid(P, palm, (r * 1.05, r * 1.05, r * 1.05)), ghost, k=.04)
        else:
            A(f"armU{s}", lambda P, S=S, E=E: cone(P, S - .10 * d, E, .13, .095), bark, k=joint(S, .08, .16))
            A(f"armF{s}", lambda P, E=E, Wr=Wr: cone(P, E, Wr, .095, .070), bark, k=.04)
            A(f"hand{s}", lambda P, palm=palm: ellipsoid(P, palm, (.085, .075, .085)), bark, k=.04)
            for j, (dx, dz) in enumerate(((.10, .10), (.13, -.03))):  # two twigs with a leaf each
                tip = palm + np.array([s * dx, 0, dz])
                A(f"hand{s}", lambda P, palm=palm, tip=tip: cone(P, palm, tip, .035, .020), bark, k=.02)
                A(f"hand{s}", lambda P, tip=tip, s=s: ellipsoid(P, tip + np.array([s * .05, 0, .03]), (.075, .025, .05), I), flat(LEAF, .06), k=.015)
            # the hanging mask
            hang = E + .55 * a["L2"] * d
            mc = hang + np.array([0, -.03, -.30])
            wood, paint, mood = (("#e8694e", YEL, "wow") if s < 0 else (BLUE, "#3a5f9a", "sad"))
            A(f"armF{s}", lambda P, hang=hang, mc=mc: cone(P, hang, mc + np.array([0, 0, .16]), .014, .014), flat("#5a3a22", .05), k=.01, soft=.004)

            def hp(P, mc=mc, wood=wood, paint=paint, mood=mood):
                q = P - mc
                pt = Paint(len(P), wood, GW)
                front = q[:, 1] < .0
                c = carve(Paint(len(P), wood, GW), q[:, 0], q[:, 2], .45, wood, paint, mood, False).c
                pt.c[front] = c[front]
                return pt.c
            A(f"armF{s}", lambda P, mc=mc: ellipsoid(P, mc, (.17, .055, .185), I), hp, k=.008, soft=.004)
        w = np.array([-s * d[2], 0, s * d[0]])
        for i in range(4):
            base = palm + (i - 1.5) * .03 * w
            B(f"toe{s}{i}", f"hand{s}", base)
            a["toes"].append((base, base + .05 * d))
    if K == 2:  # roots for feet: three thick toes of root spreading over the ground
        for s in (-1, 1):
            H, An = np.array([s * .20, 0, .34]), np.array([s * .23, -.01, .13])
            A(f"legU{s}", lambda P, H=H, An=An: cone(P, H, An, .17, .15), bark, k=joint(H, .10, .2))
            for (dx, dy) in ((s * .30, -.14), (s * .02, -.36), (s * .22, .24)):
                pts = [An, An + np.array([dx * .55, dy * .55, -.04]), An + np.array([dx, dy, -.085])]
                A(f"foot{s}", lambda P, pts=pts: tube(P, pts, [.14, .10, .05], .03), bark, k=.05)
    wide = (1.05, 1.10, 1.45)[K]
    m.box = ((-wide, -.85, -.03 if K == 2 else .05), (wide, .85, top + .08))
    m.arms, m.tall = ARM, 2.0
    return m.build(m.box, cache=cache)


LONG = (ARM[1]["L1"] + ARM[1]["L2"]) / .49


def pose(m, p=None):
    """The raccoon's pose, with where a paw is asked to go scaled to these arms."""
    p = dict(p or {})
    hands = dict(p.get("hand", {}))
    for s in (-1, 1):
        if hands.get(s) is None:
            hands[s] = (s * .24, -.07, -.38)
        if K == 2:  # a tree holds its branches out: "hanging" is its branch at rest, and it moves from there
            rest = m.arms[s]["d"] * (m.arms[s]["L1"] + m.arms[s]["L2"]) * .97 + np.array([0, -.04, 0])
            hands[s] = tuple(rest + (np.asarray(hands[s]) - np.array([s * .22, -.07, -.37])) * LONG)
        else:
            hands[s] = tuple(v * LONG for v in hands[s])
    p["hand"] = hands
    return RC.pose(m, p)


import upright_moves as UM
# the two spirits have no legs: they drift, dash and ram with the mask; the tree pounds along on its roots and slams its branches down
MOVES = {"walk": UM.drift, "run": UM.dash, "punch": UM.butt} if FLOATS else {"run": UM.stomp_run(1.2), "punch": UM.slam()}
HOVER = float(os.environ.get("HOV") or (24.0, 26.0, 0.0)[K])  # the spirits float off the ground in every move (user rule: what should fly, flies)
HOPS = float(os.environ.get("HOPS") or (1.0, .45, .4)[K])  # the tall ones hop lower so their tops stay in the picture
