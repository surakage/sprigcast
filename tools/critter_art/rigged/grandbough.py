"""Grandbough: the sloth full grown, a slow old giant. The same face on a broad heavy body, arms that reach the
ground, the moss collar grown into a mantle over its shoulders and back, and where the sprout once was a small tree
with a round crown and a lantern hanging from its branch. The fern-leaf ears are still there beside the trunk."""
import math
import numpy as np
from model import *
from raccoon import _eye, joint, pose, SHAPES  # noqa: F401 (the same rig: the same poses turn it)

NAME, TALL, GAIT = "grandbough", 2.12, "upright"
HALF = .80
LAMP = "#ffd76a"
BR, DK, FACE, MOSS, MOSS2, PINK, CLAW, NOSE = "#a5845f", "#5b4030", "#f3e4c8", "#79b24c", "#5c9a3c", "#f2a0a0", "#efe3c8", "#3a2620"
DZ = .30  # how much higher its head sits than Moplet's
HC, HR = (0, -.02, 1.30 + DZ), (.60, .55, .50)
ARM = {s: dict(S=np.array([s * .43, -.02, 1.06]), d=np.array([s * .64, 0, -.768]), L1=.47, L2=.45) for s in (-1, 1)}
FUR = {"length": .040, "count": 17000, "kids": 16}


def build(cache=None):
    m = Model(NAME)
    I = Frame()
    hb = Ball(I, HC, HR)
    bb = Ball(I, (0, 0, .66), (.58, .50, .56))
    B = m.bone
    B("hips", None, (0, 0, .46))
    B("chest", "hips", (0, 0, .74))
    B("head", "chest", (0, 0, .92 + DZ))
    ears = {s: np.array([s * .36, .02, 1.68 + DZ]) for s in (-1, 1)}
    tree = np.array([0, .04, 1.78 + DZ])  # where the trunk leaves the crown of its head (the ear1 bone sways it)
    for s in (-1, 1):
        a = ARM[s]
        a["E"] = a["S"] + a["L1"] * a["d"]
        a["Wr"] = a["E"] + a["L2"] * a["d"]
        B(f"ear{s}", "head", ears[s] if s < 0 else tree)
        B(f"armU{s}", "chest", a["S"])
        B(f"armF{s}", f"armU{s}", a["E"])
        B(f"hand{s}", f"armF{s}", a["Wr"])
        B(f"legU{s}", "hips", (s * .27, 0, .36))
        B(f"foot{s}", f"legU{s}", (s * .27, -.01, .12))
    tp = spline([(0, .42, .44), (0, .52, .43), (0, .58, .46), (0, .62, .50), (0, .64, .54)], 12)
    for i in range(4):
        B(f"tail{i}", "hips" if i == 0 else f"tail{i - 1}", tp[i * 3])
    f = m.face
    f.update(look=(0, 0), blink=0, eyes="open", mouth="shut")
    mouth = curve2([(-.085, -.250), (-.045, -.285), (0, -.292), (.045, -.285), (.085, -.250)])
    m.sc.short.append((hb.at(0, -.10), .40))

    def head_paint(P):
        a, b = hb.ab(P)
        x = np.abs(a)
        pt = Paint(len(P), BR)
        pt.lay(edge(smin(ell2(x, b, 0, -.06, .40, .33), ell2(x, b, 0, -.26, .30, .16), .08), .03), FACE)  # the pale face
        pt.lay(edge(smin(ell2(x, b, .27, -.02, .17, .13, -.50), ell2(x, b, .44, -.17, .15, .065, -.62), .05), .018), DK)  # the stripes
        pt.lay(.8 * edge(ell2(x, b, .36, -.25, .085, .05), .035), PINK)
        if f["mouth"] == "open":
            d = np.maximum(ell2(a, b, 0, -.275, .060, .060), b + .248)
            pt.lay(edge(d), "#5b1f2b")
            pt.lay(edge(np.maximum(ell2(a, b, 0, -.315, .036, .024), d)), "#f08a96")
        else:
            pt.lay(edge(line2(a, b, mouth) - .011), NOSE)
        return pt.c

    def body_paint(P):
        a, b = bb.ab(P)
        pt = Paint(len(P), BR)
        pt.lay(.85 * edge(ell2(a, b, 0, -.06, .26, .30), .05), "#c9ad86")  # a paler belly
        n = np.sin(a * 23 + 1.3) * np.sin(b * 19 + a * 7)
        pt.lay(edge(ell2(a, b, .46, -.16, .17, .13, .5) - .03 * n, .03), MOSS)  # moss on one hip
        pt.lay(edge(ell2(a, b, -.62, .14, .10, .08, -.3) - .03 * n, .03), MOSS2)
        return pt.c

    A = m.add
    A("hips", lambda P: ellipsoid(P, (0, -.01, .52), (.60, .50, .42), I), body_paint)
    A("chest", lambda P: ellipsoid(P, (0, 0, .90), (.48, .41, .36), I), body_paint, k=.22)

    def tail_w(P):
        t = along(P, tp) * 4
        return {f"tail{i}": np.clip(1 - np.abs(t - (i + .9)) / 1.0, 0, 1) if i < 3 else np.clip(t - 2.9, 0, 1) for i in range(4)}
    A(tail_w, lambda P: tube(P, tp, np.linspace(.09, .055, 13), .04), flat(BR), k=.08)
    # the head: one ball, full cheeks, a short blunt muzzle with a broad dark nose
    A("head", lambda P: ellipsoid(P, HC, HR, I), head_paint, k=.05)
    for s in (-1, 1):
        A("head", lambda P, s=s: ellipsoid(P, (s * .25, -.10, 1.17 + DZ), (.32, .30, .24), I), head_paint, k=.22)
    A("head", lambda P: ellipsoid(P, (0, -.47, 1.165 + DZ), (.17, .11, .105), I), head_paint, k=.12)
    A("head", lambda P: ellipsoid(P, (0, -.585, 1.212 + DZ), (.068, .036, .040), I), flat(NOSE, .7), k=.012, soft=.002, over=True)
    for s in (-1, 1):
        _eye(m, hb, s, .255, .03, .110, .128, lid_col=DK, iris=("#21110a", "#7a4a22"))
    def moss_paint(P):
        n = np.sin(P[:, 0] * 31) * np.sin(P[:, 1] * 27 + 1.0) * np.sin(P[:, 2] * 35)
        return Paint(len(P), MOSS).lay(np.clip(.5 + 2.5 * n, 0, 1) * .55, MOSS2).c
    # two fern-leaf ears: a pointed blade each, leaning out, brown where it leaves the fur and green to its tip
    for s in (-1, 1):
        fr = Frame(tuple(ears[s] + (s * .075, 0, .20)), rot(roll=-s * .36))

        def leaf(P, fr=fr):
            return ellipsoid(P, (0, 0, 0), (.095, .038, .22), fr)

        def leaf_paint(P, s=s):
            h = np.clip((P[:, 2] - ears[s][2]) / .16, 0, 1)
            return Paint(len(P), BR).lay(h, MOSS).lay(.6 * edge(np.abs(P[:, 0] - (ears[s][0] + s * .36 * (P[:, 2] - ears[s][2]))) - .010, .008) * h, MOSS2).c
        A("head" if s > 0 else f"ear{s}", leaf, leaf_paint, k=.05)
        m.sc.short.append((ears[s] + (s * .08, 0, .22), .36))
    # the tree: a short trunk from the crown of its head, a branch to one side with a lantern, and a round crown of leaves
    tr = spline([tuple(tree - (0, 0, .08)), tuple(tree + (.02, 0, .14)), tuple(tree + (-.01, 0, .30)), tuple(tree + (0, 0, .44))], 8)
    A("ear1", lambda P: tube(P, tr, np.linspace(.105, .075, 9), .02), flat(DK, .3), k=.05)
    br = spline([tuple(tree + (0, 0, .20)), tuple(tree + (.20, -.04, .27)), tuple(tree + (.36, -.08, .25))], 6)
    A("ear1", lambda P: tube(P, br, np.linspace(.045, .028, 7), .01), flat(DK, .3), k=.03)
    lamp = tree + (.37, -.09, .11)
    A("ear1", lambda P: cone(P, tree + (.36, -.08, .25), lamp + (0, 0, .07), .010, .010), flat(DK, .4), k=.005, soft=.002)
    A("ear1", lambda P: ellipsoid(P, tuple(lamp), (.070, .070, .085), I), flat(LAMP, .9), k=.01, soft=.003, over=True)
    A("ear1", lambda P: ellipsoid(P, tuple(lamp + (0, 0, .085)), (.060, .060, .022), I), flat(DK, .5), k=.008, soft=.002)
    A("ear1", lambda P: ellipsoid(P, tuple(lamp - (0, 0, .085)), (.045, .045, .016), I), flat(DK, .5), k=.008, soft=.002)
    top = tree + (0, 0, .60)
    A("ear1", lambda P: ellipsoid(P, tuple(top), (.50, .44, .20), I), moss_paint, k=.03)
    for th in np.linspace(0, math.tau, 12, endpoint=False):
        c = top + (.44 * math.cos(th), .38 * math.sin(th), -.04 + .03 * math.sin(3 * th))
        A("ear1", lambda P, c=c: ellipsoid(P, tuple(c), (.13, .13, .10), I), moss_paint, k=.05)
    for dx, dy in ((-.16, -.06), (.14, .08), (0, -.02)):
        A("ear1", lambda P, c=top + (dx, dy, .15): ellipsoid(P, tuple(c), (.20, .18, .10), I), moss_paint, k=.06)
    m.sc.short.append((top, .66))
    m.sc.short.append((tree + (0, 0, .2), .30))
    m.sc.short.append((lamp, .16))
    # the mantle the collar grew into: a thick ring round the shoulders and a second, lower row down its back
    A("chest", lambda P: ellipsoid(P, (0, 0, 1.15), (.61, .53, .15), I), moss_paint, k=.03)
    for th in np.linspace(0, math.tau, 15, endpoint=False):
        c = (.58 * math.cos(th), .50 * math.sin(th), 1.09 + .03 * math.sin(3 * th))
        A("chest", lambda P, c=c: ellipsoid(P, c, (.13, .13, .11), I), moss_paint, k=.05)
    for th in np.linspace(.35, math.pi - .35, 6):
        c = (.50 * math.cos(th), .12 + .36 * math.sin(th), .93 + .02 * math.sin(4 * th))
        A("chest", lambda P, c=c: ellipsoid(P, c, (.14, .12, .12), I), moss_paint, k=.06)
    m.sc.short.append((np.array([0, 0, 1.12]), .74))
    # long arms; a paw is a small palm and three long hooked claws, side by side
    for s in (-1, 1):
        a = ARM[s]
        S, E, Wr, d = a["S"], a["E"], a["Wr"], a["d"]
        A(f"armU{s}", lambda P, S=S, E=E: cone(P, S, E, .150, .125), flat(BR), k=joint(S, .09, .15))
        A(f"armF{s}", lambda P, E=E, Wr=Wr: cone(P, E, Wr, .125, .105), flat(BR), k=.045)
        palm = Wr + .05 * d

        def pad_paint(P, palm=palm, d=d):
            q = P - palm
            lat = np.linalg.norm(q - np.outer(q @ d, d) - np.outer(q[:, 1], [0, 1, 0]), axis=1)
            return Paint(len(P), BR).lay(edge(np.hypot((q @ d) / .05, lat / .045) * .045 - .042, .008) * (q[:, 1] > .02), "#d9a79a", .05).c
        A(f"hand{s}", lambda P, palm=palm: ellipsoid(P, palm, (.105, .075, .105)), pad_paint, k=.04)
        a["toes"] = []
        m.sc.short.append((palm + .12 * d, .17))
        w = np.array([s * .643, 0, .766])
        for i in range(4):
            u = (min(i, 2) - 1.0)
            base = palm + (.055 - .010 * u * u) * d + u * .052 * w
            mid = base + .085 * (d + u * .18 * w)
            tip = mid + .075 * (d + u * .10 * w) + np.array([0, .045, 0])  # hooked: the tip curls toward the palm
            B(f"toe{s}{i}", f"hand{s}", base)
            a["toes"].append((base, tip))
            if i < 3:
                A(f"toe{s}{i}", lambda P, base=base, mid=mid, tip=tip: tube(P, np.array([base, mid, tip]), np.array([.036, .030, .012]), .0), flat(CLAW, .25), k=.012, soft=.003)
    # short legs, round feet with three small pale claws
    for s in (-1, 1):
        H, An = np.array([s * .27, 0, .36]), np.array([s * .27, -.01, .12])
        A(f"legU{s}", lambda P, H=H, An=An: cone(P, H, An, .19, .16), flat(BR), k=joint(H, .10, .2))
        A(f"foot{s}", lambda P, s=s: ellipsoid(P, (s * .27, -.10, .08), (.15, .21, .08), I), flat(BR), k=.05)
        m.sc.short.append((np.array([s * .27, -.28, .06]), .10))
        for dx in (-.07, 0, .07):
            A(f"foot{s}", lambda P, s=s, dx=dx: cone(P, np.array([s * .27 + dx, -.26, .058]), np.array([s * .27 + dx * 1.15, -.38, .030]), .038, .013), flat(CLAW, .25), k=.012, soft=.003)
    m.box = ((-1.60, -.95, -.03), (1.60, .95, 3.05))
    m.arms, m.tall = ARM, 2.8
    return m.build(m.box, cache=cache)
