"""The brook family on the shared rig: Puddlepip (a tadpole pup, its head a round drop with a curl on top), Rillnewt
(a young newt with feathery gills and a finned tail) and Cascadrake (the river dragon: pale antlers, long whiskers,
a mane of spray, and it flies). Smooth wet skin, no fur. One sculpt with a table of sizes."""
import math
import numpy as np
from model import *
from raccoon import _eye, joint, pose, SHAPES  # noqa: F401 (the same rig: the same poses turn it)

BLUE, DEEP, PALE, FIN, PINK, SUN, FOAM, HORN = "#5aa9e6", "#2f6fb8", "#e6f4ff", "#a9dcff", "#f4a6b4", "#ffd76a", "#f7fbff", "#eaf6ff"
WET = .45  # how shiny its skin is (anything past .04 grows no fur)


def spec(name):
    S = dict(
        # the tadpole pup: a round drop of a head with a curl on top, a tiny body, stub arms, one frond of gill a side
        puddlepip=dict(dz=0.0, neck=0.0, snout=0.0, head=(.60, .56, .55), body=(.34, .31, .28), chest=(.27, .25, .28), L=(.17, .16), tail=.55, tall=1.66, eye=(.142, .170), kind="pip"),
        # the newt: a wide flat salamander head, a squat body, a tall sail of fin over head and back, a paddle tail
        rillnewt=dict(dz=.02, neck=0.0, snout=.03, head=(.70, .54, .43), body=(.44, .38, .30), chest=(.36, .32, .30), L=(.23, .22), tail=1.0, tall=1.72, eye=(.120, .140), kind="newt"),
        # the river dragon: a small long-snouted head on a long neck, a slim body, antlers, whiskers, a mane of spray down its back, a tail longer than itself
        cascadrake=dict(dz=.26, neck=.36, snout=.15, head=(.43, .45, .39), body=(.30, .29, .34), chest=(.27, .26, .34), L=(.27, .26), tail=1.75, tall=2.35, eye=(.112, .134), kind="drake"))
    return S[name]


def make(name, cache=None):
    c = spec(name)
    kind, dz = c["kind"], c["dz"]
    hs, nk, sn = c["head"][0] / .60, c["neck"], c["snout"]
    hz = .81 + dz + nk + c["head"][2]
    HC, HR = (0, -.02, hz), c["head"]
    sw = c["chest"][0]
    ARM = {s: dict(S=np.array([s * sw, -.02, .74 + dz]), d=np.array([s * .766, 0, -.643]), L1=c["L"][0], L2=c["L"][1]) for s in (-1, 1)}
    m = Model(name)
    I = Frame()
    hb = Ball(I, HC, HR)
    bz = .42 + dz * .5
    bb = Ball(I, (0, 0, bz + .10), (c["body"][0], c["body"][1], c["body"][2] + .12 + dz * .4))
    B = m.bone
    B("hips", None, (0, 0, .40 + dz * .5))
    B("chest", "hips", (0, 0, .56 + dz))
    B("head", "chest", (0, 0, .92 + dz + nk * .75))
    hipz = .32 + dz * .6
    for s in (-1, 1):
        a = ARM[s]
        a["E"] = a["S"] + a["L1"] * a["d"]
        a["Wr"] = a["E"] + a["L2"] * a["d"]
        B(f"ear{s}", "head", (s * .52 * hs, .06, hz + .02))
        B(f"armU{s}", "chest", a["S"])
        B(f"armF{s}", f"armU{s}", a["E"])
        B(f"hand{s}", f"armF{s}", a["Wr"])
        B(f"legU{s}", "hips", (s * .18, 0, hipz))
        B(f"foot{s}", f"legU{s}", (s * .19, -.01, .12))
    tl = c["tail"]
    t0 = np.array([0, .24, .38 + dz * .5])
    tp = spline([t0, t0 + (.16 * tl, .34 * tl, -.10 * tl), t0 + (.44 * tl, .46 * tl, .02 * tl), t0 + (.62 * tl, .36 * tl, .34 * tl), t0 + (.56 * tl, .24 * tl, .66 * tl)], 12)
    for i in range(4):
        B(f"tail{i}", "hips" if i == 0 else f"tail{i - 1}", tp[i * 3])
    f = m.face
    f.update(look=(0, 0), blink=0, eyes="open", mouth="shut")
    mouth = curve2([(-.085, -.225), (-.045, -.252), (0, -.258), (.045, -.252), (.085, -.225)])
    m.sc.short.append((hb.at(0, -.16), .15))
    skin = lambda n: Paint(n, BLUE, WET)

    def head_paint(P):
        a, b = hb.ab(P)
        x = np.abs(a)
        pt = skin(len(P))
        pt.lay(edge(ell2(a, b, 0, -.30, .36, .17), .04), PALE, WET)  # a pale chin and throat
        pt.lay(.6 * edge(ell2(a, b, -.16, .30, .13, .07, .5), .05), FIN, WET)  # a wet shine on its brow
        pt.lay(.75 * edge(ell2(x, b, .47, -.17, .095, .058), .035), PINK, WET)
        if kind != "pip":
            for (u, v) in ((.42, .22), (.52, .10), (.30, .32)):
                pt.lay(edge(ell2(x, b, u, v, .030, .030), .008), SUN, WET)  # sun-yellow spots
        if f["mouth"] == "open":
            d = np.maximum(ell2(a, b, 0, -.250, .070, .068), b + .222)
            pt.lay(edge(d), "#5b1f2b", WET)
            pt.lay(edge(np.maximum(ell2(a, b, 0, -.298, .044, .028), d)), "#f08a96", WET)
        else:
            pt.lay(edge(line2(a, b, mouth) - .010), "#1f3d66", WET)
        return pt.c

    def body_paint(P):
        a, b = bb.ab(P)
        return skin(len(P)).lay(edge(ell2(a, b, 0, -.02, .22, .34), .03), PALE, WET).c

    A = m.add
    bx, by, bh = c["body"]
    cx, cy, ch = c["chest"]
    A("hips", lambda P: ellipsoid(P, (0, -.02, bz), (bx, by, bh), I), body_paint)
    A("chest", lambda P: ellipsoid(P, (0, 0, .64 + dz * .9), (cx, cy, ch), I), body_paint, k=.16)
    # the tail: thick at the root, tapering, with a see-through fin standing along its top
    tr = np.interp(np.linspace(0, 1, 13), [0, .4, 1], [.15, .11, .035])

    def tail_paint(P):
        t = along(P, tp)
        pt = skin(len(P))
        if kind != "pip":
            pt.lay(edge(-np.sin(t * np.pi * 7) * .03 + .018, .01), DEEP, WET)
        return pt.c

    def tail_w(P):
        t = along(P, tp) * 4
        return {f"tail{i}": np.clip(1 - np.abs(t - (i + .9)) / 1.0, 0, 1) if i < 3 else np.clip(t - 2.9, 0, 1) for i in range(4)} | {"hips": np.clip(.9 - t, 0, 1) * .0}
    A(tail_w, lambda P: tube(P, tp, tr, .05), tail_paint, k=joint(t0, .10, .18))
    for j in (5, 8, 11):  # the fin: three soft lobes, each riding its tail bone
        q = tp[j] + np.array([0, 0, tr[j] + .05])
        A(f"tail{min(3, j // 3)}", lambda P, q=q: ellipsoid(P, q, (.10, .035, .12 if kind != "newt" else .20)), flat(FIN, WET), k=.05, soft=.004)
        m.sc.short.append((q, .18))
    end = tp[-1]
    pad = 2.0 if kind == "newt" else 1.0
    A("tail3", lambda P: ellipsoid(P, end + (0, 0, .04), (.12 * pad, .04, .15 * pad)), flat(FIN, WET), k=.04, soft=.004)
    m.sc.short.append((end, .22))
    # head
    A("head", lambda P: ellipsoid(P, HC, HR, I), head_paint, k=.05)
    for s in (-1, 1):
        A("head", lambda P, s=s: ellipsoid(P, (s * .27 * hs, -.10, hz - .14 * min(1, hs)), (.32 * hs, .31 * min(1, hs), .25 * min(1, hs)), I), head_paint, k=.22)
    A("head", lambda P: ellipsoid(P, (0, -.47 * min(1, hs) - sn * .5, hz - .150 * min(1, hs)), (.22 * hs, .12 + sn * .6, .11 * min(1, hs)), I), head_paint, k=.12)
    if nk:  # the long neck, pale down its front
        A("chest", lambda P: cone(P, (0, 0, .74 + dz), (0, -.02, hz - c["head"][2] * .6), .20, .16), body_paint, k=.10)
    top = hz + HR[2]
    if kind == "pip":  # the drop's tip: a soft point that curls over
        cp = spline([(0, 0, top - .12), (0, 0, top + .12), (.07, 0, top + .24), (.17, 0, top + .26), (.21, 0, top + .19)], 8)
        A("head", lambda P: tube(P, cp, np.interp(np.linspace(0, 1, len(cp)), [0, .4, 1], [.20, .09, .045]), .05), flat(BLUE, WET), k=.10)
        m.sc.short.append((np.array([.1, 0, top + .2]), .3))
        top += .30
    for s in (-1, 1):
        _eye(m, hb, s, .27, .03, c["eye"][0], c["eye"][1], lid_col=BLUE, iris=("#0d2a55", "#3f8fe0"))
        # gills: feathery fronds behind each cheek (they ride the ear bones, so they flick as ears would)
        root = np.array([s * .50 * hs, .08, hz - .02])
        fronds = {"pip": ((.26, .14),), "newt": ((.34, .30), (.42, .08), (.34, -.14)), "drake": ((.16, .34),)}[kind]
        for (out, up) in fronds:
            tipg = root + np.array([s * out, .10, up])
            A(f"ear{s}", lambda P, root=root, tipg=tipg: cone(P, root, tipg, .075, .040, (1, .6, 1)), (lambda P, root=root, tipg=tipg: Paint(len(P), PINK, WET).lay(edge(np.linalg.norm(P - root, axis=1) - .16, .05), BLUE, WET).c), k=.05)
            m.sc.short.append((tipg, .16))
    if kind == "drake":
        for s in (-1, 1):  # pale antlers, one fork each
            b0 = np.array([s * .18, .04, top - .08])
            b1 = b0 + np.array([s * .10, .04, .30])
            A("head", lambda P, b0=b0, b1=b1: cone(P, b0, b1, .050, .030), flat(HORN, .3), k=.03)
            A("head", lambda P, b1=b1, s=s: cone(P, b1 - (0, 0, .12), b1 + (s * .14, 0, .02), .030, .020), flat(HORN, .3), k=.02)
            m.sc.short.append((b1, .30))
            w0 = np.array([s * .14, -.50 * hs - sn, hz - .12])  # a long whisker from each side of the muzzle
            wp = spline([w0, w0 + (s * .22, -.06, .05), w0 + (s * .40, .0, -.06), w0 + (s * .50, .06, .04)], 8)
            A("head", lambda P, wp=wp: tube(P, wp, np.full(len(wp), .016), .01), flat(HORN, .3), k=.008, soft=.002)
            m.sc.short.append((w0 + (s * .3, 0, 0), .34))
        zs = np.linspace(hz + .30, .50 + dz, 8)
        for j, zz in enumerate(zs):  # a mane of spray from the crown down the neck and back
            yy = .30 if j == 0 else (.17 if zz > .95 + dz else c["chest"][1] - .02)
            q = np.array([0, yy, zz])
            A("head" if j == 0 else ("chest" if zz > .6 + dz else "hips"), lambda P, q=q: ellipsoid(P, q + (0, .08, 0), (.11, .13, .11)), flat(FOAM, .1), k=.05, soft=.004)
            m.sc.short.append((q + (0, .1, 0), .26))
        top += .30
    if kind == "newt":
        for j, (yy, zz, r) in enumerate(((-.18, top + .02, .15), (.06, top + .10, .20), (.30, top + .02, .19))):  # the sail over its head
            A("head", lambda P, yy=yy, zz=zz, r=r: ellipsoid(P, (0, yy, zz), (.035, r, r * 1.15), I), flat(FIN, WET), k=.05, soft=.004)
            m.sc.short.append((np.array([0, yy, zz]), r + .1))
        for j, zz in enumerate((.86 + dz, .58 + dz)):  # ... and on down its back
            A("chest" if j == 0 else "hips", lambda P, zz=zz: ellipsoid(P, (0, c["chest"][1] + .06, zz), (.035, .17, .19), I), flat(FIN, WET), k=.05, soft=.004)
        top += .30
    # arms and paws: a round palm and four short toes with round tips
    for s in (-1, 1):
        a = ARM[s]
        S, E, Wr, d = a["S"], a["E"], a["Wr"], a["d"]
        A(f"armU{s}", lambda P, S=S, E=E: cone(P, S, E, .098, .086), flat(BLUE, WET), k=joint(S, .09, .15))
        A(f"armF{s}", lambda P, E=E, Wr=Wr: cone(P, E, Wr, .086, .080), flat(BLUE, WET), k=.045)
        palm = Wr + .055 * d

        def pad_paint(P, palm=palm, d=d):
            q = P - palm
            lat = np.linalg.norm(q - np.outer(q @ d, d) - np.outer(q[:, 1], [0, 1, 0]), axis=1)
            return Paint(len(P), BLUE, WET).lay(edge(np.hypot((q @ d) / .05, lat / .045) * .045 - .045, .008) * (q[:, 1] > .02), PALE, WET).c
        A(f"hand{s}", lambda P, palm=palm: ellipsoid(P, palm, (.090, .064, .090)), pad_paint, k=.04)
        a["toes"] = []
        m.sc.short.append((palm + .05 * d, .10))
        for i in range(4):
            u = (i - 1.5) / 1.5
            w = np.array([s * .643, 0, .766])
            base = palm + (.050 - .012 * u * u) * d + u * .064 * w
            tipt = base + (.070 - .012 * u * u) * (d + u * .45 * w)
            B(f"toe{s}{i}", f"hand{s}", base)
            a["toes"].append((base, tipt))
            A(f"toe{s}{i}", lambda P, base=base, tipt=tipt: cone(P, base, tipt, .030, .040), flat(BLUE, WET), k=.014)
    for s in (-1, 1):
        H, An = np.array([s * .18, 0, hipz]), np.array([s * .19, -.01, .12])
        A(f"legU{s}", lambda P, H=H, An=An: cone(P, H, An, .14, .12), flat(BLUE, WET), k=joint(H, .10, .2))
        A(f"foot{s}", lambda P, s=s: ellipsoid(P, (s * .19, -.10, .07), (.12, .18, .07), I), flat(BLUE, WET), k=.05)
        m.sc.short.append((np.array([s * .19, -.20, .07]), .10))
        for dx in (-.085, 0, .085):
            A(f"foot{s}", lambda P, s=s, dx=dx: ellipsoid(P, (s * .19 + dx * 1.1, -.275, .055), (.050, .060, .045), I), flat(BLUE, WET), k=.02)
    m.box = ((-1.45, -1.05, -.25), (1.75, 1.35, max(2.10, top + .15)))
    m.arms, m.tall = ARM, max(1.9, top)
    return m.build(m.box, cache=cache)
