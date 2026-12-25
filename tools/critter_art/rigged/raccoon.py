"""Pilfurr, built again from nothing: a round-headed raccoon kit. Big low eyes, a small soft body, short arms with
real paws (four toes that open), a fat ringed tail, a little red scarf."""
import math
import numpy as np
from model import *

G_, D_, W_, PINK, RED, CREAM = "#9a9cc0", "#3d3a57", "#fbf7f2", "#f2a0ae", "#d9404f", "#fbf0dc"
HC, HR = (0, -.02, 1.34), (.59, .55, .53)
ARM = {s: dict(S=np.array([s * .31, -.02, .74]), d=np.array([s * .766, 0, -.643]), L1=.25, L2=.24) for s in (-1, 1)}
SHAPES = {"shut": [(-.7, .05), (-.35, -.17), (0, -.24), (.35, -.17), (.7, .05)], "happy": [(-.7, -.22), (-.35, .10), (0, .20), (.35, .10), (.7, -.22)],
          "hurt": [(.62, .48), (-.5, 0), (.62, -.48)], "out": [(-.5, .5), (.5, -.5), (0, 0), (-.5, -.5), (.5, .5)]}


def build(cache=None):
    m = Model("pilfurr")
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
        B(f"ear{s}", "head", (s * .40, .02, 1.74))
        B(f"armU{s}", "chest", a["S"])
        B(f"armF{s}", f"armU{s}", a["E"])
        B(f"hand{s}", f"armF{s}", a["Wr"])
        B(f"legU{s}", "hips", (s * .19, 0, .32))
        B(f"foot{s}", f"legU{s}", (s * .20, -.01, .12))
    tp = spline([(0, .24, .38), (.30, .50, .32), (.64, .46, .56), (.76, .32, .92), (.62, .22, 1.22)], 12)
    for i in range(4):
        B(f"tail{i}", "hips" if i == 0 else f"tail{i - 1}", tp[i * 3])
    f = m.face
    f.update(look=(0, 0), blink=0, eyes="open", mouth="shut")
    mouth = curve2([(-.062, -.205), (-.032, -.228), (0, -.208), (.032, -.228), (.062, -.205)])
    m.sc.short.append((hb.at(0, -.16), .15))

    def head_paint(P):
        a, b = hb.ab(P)
        x = np.abs(a)
        pt = Paint(len(P), G_)
        pt.lay(edge(smin(ell2(x, b, 0, -.20, .30, .17), ell2(x, b, .44, -.20, .26, .10, .25), .06), .02), W_)
        pt.lay(edge(ell2(x, b, .27, .26, .15, .055, -.12), .02), W_)  # soft pale brows
        pt.lay(edge(smin(ell2(x, b, .29, .02, .22, .18, -.30), ell2(x, b, .54, -.09, .16, .09, -.55), .06), .016), D_)  # the mask
        pt.lay(.7 * edge(ell2(a, b, 0, .30, .030, .10), .02), D_)  # a stripe up the forehead
        pt.lay(.75 * edge(ell2(x, b, .47, -.17, .095, .058), .035), PINK)
        if f["mouth"] == "open":
            d = np.maximum(ell2(a, b, 0, -.235, .055, .06), b + .205)
            pt.lay(edge(d), "#5b1f2b")
            pt.lay(edge(np.maximum(ell2(a, b, 0, -.275, .034, .024), d)), "#f08a96")
        else:
            pt.lay(edge(line2(a, b, mouth) - .010), "#3a2430")
        return pt.c

    def body_paint(P):
        a, b = bb.ab(P)
        return Paint(len(P), G_).lay(edge(ell2(a, b, 0, -.06, .21, .27), .02), W_).c

    A = m.add
    A("hips", lambda P: ellipsoid(P, (0, -.02, .42), (.40, .36, .31), I), body_paint)
    A("chest", lambda P: ellipsoid(P, (0, 0, .64), (.32, .29, .32), I), body_paint, k=.16)
    # the tail: fat, ringed, curling up behind and to one side
    tr = np.interp(np.linspace(0, 1, 13), [0, .28, .55, .8, 1], [.11, .21, .26, .22, .10])

    def tail_paint(P):
        t = along(P, tp)
        pt = Paint(len(P), G_)
        pt.lay(edge(-np.sin(t * np.pi * 9 - .6) * .035, .012), D_)
        pt.lay(edge((.90 - t) * .9, .012), D_)
        return pt.c

    def tail_w(P):
        t = along(P, tp) * 4
        return {f"tail{i}": np.clip(1 - np.abs(t - (i + .9)) / 1.0, 0, 1) if i < 3 else np.clip(t - 2.9, 0, 1) for i in range(4)} | {"hips": np.clip(.9 - t, 0, 1) * .0}
    A(tail_w, lambda P: tube(P, tp, tr, .06), tail_paint, k=joint((0, .24, .38), .10, .18))
    # head: one ball with full cheeks and a short muzzle
    A("head", lambda P: ellipsoid(P, HC, HR, I), head_paint, k=.05)
    for s in (-1, 1):
        A("head", lambda P, s=s: ellipsoid(P, (s * .27, -.10, 1.20), (.32, .31, .25), I), head_paint, k=.22)
    A("head", lambda P: ellipsoid(P, (0, -.50, 1.215), (.17, .12, .105), I), head_paint, k=.11)
    A("head", lambda P: ellipsoid(P, (0, -.625, 1.262), (.052, .036, .036), I), flat("#241a26", .7), k=.012, soft=.002, over=True)
    for s in (-1, 1):
        _eye(m, hb, s, .27, .03, .132, .158)
        ear = Frame((s * .40, .02, 1.74), rot(roll=s * .42))

        def ear_paint(P, ear=ear):
            q = ear.local(P)
            pt = Paint(len(P), G_)
            inner = ell2(q[:, 0], q[:, 2], 0, .11, .10, .12)
            pt.lay(edge(inner + .035, .02) * (q[:, 1] < 0), D_)
            pt.lay(edge(inner, .012) * (q[:, 1] < 0), PINK)
            return pt.c
        A(f"ear{s}", lambda P, ear=ear: cone(P, ear.to_world((0, 0, 0)), ear.to_world((0, 0, .17)), .20, .14, (1, .42, 1)), ear_paint, k=.07)
        m.cut(lambda P, ear=ear: ellipsoid(P, (0, -.11, .11), (.085, .05, .10), ear), k=.04)
    # arms, held a little out at rest so there is room to swing; a paw is a round palm and four short toes
    for s in (-1, 1):
        a = ARM[s]
        S, E, Wr, d = a["S"], a["E"], a["Wr"], a["d"]

        def arm_paint(P, Wr=Wr, d=d):
            return Paint(len(P), G_).lay(edge(-((P - Wr) @ d) - .035, .02), D_).c
        A(f"armU{s}", lambda P, S=S, E=E: cone(P, S, E, .102, .088), arm_paint, k=joint(S, .09, .15))
        A(f"armF{s}", lambda P, E=E, Wr=Wr: cone(P, E, Wr, .088, .080), arm_paint, k=.045)
        palm = Wr + .055 * d
        def pad_paint(P, palm=palm, d=d):
            q = P - palm
            fr = q[:, 1]  # the palm faces back at rest, as a hanging paw's does; it shows when the paw is raised and turned
            lat = np.linalg.norm(q - np.outer(q @ d, d) - np.outer(q[:, 1], [0, 1, 0]), axis=1)
            return Paint(len(P), D_).lay(edge(np.hypot((q @ d - .0) / .05, lat / .045) * .045 - .045, .008) * (fr > .02), PINK, .05).c
        A(f"hand{s}", lambda P, palm=palm: ellipsoid(P, palm, (.092, .066, .092)), pad_paint, k=.04)
        a["toes"] = []
        m.sc.short.append((palm + .05 * d, .10))
        for i in range(4):
            u = (i - 1.5) / 1.5
            w = np.array([s * .643, 0, .766])  # across the paw: the toes sit side by side, seen from the front
            base = palm + (.050 - .012 * u * u) * d + u * .060 * w
            tip = base + (.072 - .012 * u * u) * (d + u * .35 * w)
            B(f"toe{s}{i}", f"hand{s}", base)
            a["toes"].append((base, tip))
            A(f"toe{s}{i}", lambda P, base=base, tip=tip: cone(P, base, tip, .038, .034), (lambda P, tip=tip: Paint(len(P), D_).lay(edge(np.linalg.norm(P - tip - np.array([0, .034, 0]), axis=1) - .024, .006), PINK, .05).c), k=.014)
    # short legs, flat feet with three round toes
    for s in (-1, 1):
        H, An = np.array([s * .19, 0, .32]), np.array([s * .20, -.01, .12])
        A(f"legU{s}", lambda P, H=H, An=An: cone(P, H, An, .15, .128), flat(G_), k=joint(H, .10, .2))
        A(f"foot{s}", lambda P, s=s: ellipsoid(P, (s * .20, -.10, .075), (.125, .19, .075), I), flat(D_), k=.05)
        m.sc.short.append((np.array([s * .20, -.20, .07]), .10))
        for dx in (-.075, 0, .075):
            A(f"foot{s}", lambda P, s=s, dx=dx: ellipsoid(P, (s * .20 + dx, -.265, .062), (.048, .058, .048), I), flat(D_), k=.02)
    # the scarf: a soft band, a knot to one side, two short tails
    def scarf_paint(P):
        th = np.arctan2(P[:, 0], -P[:, 1])
        st = 2 * np.pi / 9
        dth = ((th / st + .5) % 1 - .5) * st * .30
        return Paint(len(P), RED, .06).lay(edge(np.hypot(dth, P[:, 2] - .905) - .026), CREAM).c
    A("chest", lambda P: torus(P, (0, -.01, .895), .285, .078, I, (1, 1, .85)), scarf_paint, k=.012, soft=.003)
    kn = np.array([.20, -.285, .87])
    A("chest", lambda P: ellipsoid(P, kn, (.07, .06, .065)), flat(RED, .06), k=.012, soft=.003)
    m.sc.short.append((kn, .12))
    for end in ((.30, -.335, .71), (.15, -.40, .70)):
        e = np.array(end)
        m.sc.short.append(((kn + e) / 2, .11))
        m.sc.short.append((e, .12))
        A("chest", lambda P, e=e: cone(P, kn, e, .04, .068, (1, .62, 1)), flat(RED, .06), k=.006, soft=.001)
    m.box = ((-1.0, -.85, -.03), (1.10, .85, 2.10))
    m.arms, m.tall = ARM, 2.0
    return m.build(m.box, cache=cache)


def _eye(m, hb, s, a, b, rx, rz, lid_col=None, iris=("#2a150b", "#9a5f2a")):
    """A big dark eye set in the head: a warm brown iris, a wide pupil, one clear highlight and a small second one."""
    E = hb.frame(s * a, b, k=.985, face=.5)
    ry = rx * .6
    f = m.face
    m.sc.short.append((E.to_world((0, 0, 0)), rz * 1.5))
    top, bot, lid = hexc(iris[0]), hexc(iris[1]), hexc(lid_col or D_)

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
        pt.lay(edge((np.hypot(u - cu + .30, (v - cv - .34) * .9) - .25) * rx), "#ffffff", .2)  # the highlight, up on the lit side
        pt.lay(edge((np.hypot(u - cu - .30, v - cv + .34) - .10) * rx), "#fff4e6", .2)
        how = f["eyes"]
        if how in SHAPES:
            pt.lay(edge((np.hypot(u, v) - 1.3) * rx), lid, 0.0)
            pt.lay(edge((line2(u * s, v, SHAPES[how]) - .09) * rx), "#17121d", 0.0)
        else:
            blink = max(f["blink"], .5 if how == "half" else 0)
            if blink > 0:
                d = (1 - 2 * blink) - v - .22 * u * u
                pt.lay(edge(d * rz), lid, 0.0)
                pt.lay(edge(np.abs(d * rz) - .010), "#17121d", 0.0)
        return pt.c
    m.add("head", lambda P: ellipsoid(P, (0, ry * .5, 0), (rx, ry, rz), E), paint, k=.006, soft=.002, over=True)


def joint(S, k0=.12, r=.17, k1=.004):
    S = np.asarray(S, F)
    return lambda P: k1 + k0 * np.exp(-(np.linalg.norm(P - S, axis=1) / r) ** 2)


def pose(m, p=None):
    """p: hips (x, y, z, yaw, lean), chest (yaw, pitch, roll), head (yaw, nod, tilt), hand {side: where the paw goes,
    from its shoulder, or None to hang}, roll {side: wrist turn}, open {side: toes 0 shut .. 1 spread wide},
    leg {side: swing}, tail (sway, lift), ear {side: tip}, and the face."""
    p = p or {}
    g = p.get
    hx, hy, hz, hyaw, hlean = g("hips", (0, 0, 0, 0, 0))
    local = {"hips": rot(yaw=hyaw, pitch=hlean), "chest": rot(*g("chest", (0, 0, 0))), "head": rot(*g("head", (0, 0, 0)))}
    sway, lift = g("tail", (0, 0))
    for i in range(4):
        local[f"tail{i}"] = rot(yaw=sway * .22, pitch=lift * .12, roll=sway * .10)
    for s in (-1, 1):
        local[f"ear{s}"] = rot(roll=s * g("ear", {}).get(s, 0))
        sw = g("leg", {}).get(s, 0)
        local[f"legU{s}"] = rot(pitch=-sw)
        local[f"foot{s}"] = rot(pitch=sw * .55)
    G = m.fk(local, (np.eye(3), np.array([hx, hy, hz], np.float64)))
    twists = []
    Rc, tc = G["chest"]
    for s in (-1, 1):
        a = m.arms[s]
        S = Rc @ a["S"] + tc
        want = g("hand", {}).get(s)
        if want is None:  # hanging loose: a little out and forward, the elbow soft
            want = (s * .24, -.07, -.38)
        T = S + Rc @ np.asarray(want, np.float64)
        if s in g("hand_at", {}):  # a point in the world (before it is turned to the camera), not from the shoulder
            T = np.asarray(g("hand_at")[s], np.float64)
        pole = Rc @ np.asarray(g("pole", {}).get(s, (s * .9, .5, -.3)), np.float64)
        El, T = reach(S, T, a["L1"], a["L2"], pole)
        Ru = between(Rc @ a["d"], El - S) @ Rc
        Rf = between(Ru @ a["d"], T - El) @ Ru
        fwd = (T - El) / np.linalg.norm(T - El)
        roll = g("roll", {}).get(s, 0)
        Rh = about(fwd, roll) @ Rf
        if s in g("paw", {}):  # which way the toes point and which way the palm faces, said outright
            td, pn = g("paw")[s]
            td = fwd if td is None else np.asarray(td, np.float64) / np.linalg.norm(td)
            pn = np.asarray(pn, np.float64)
            pn = pn - (pn @ td) * td
            pn /= np.linalg.norm(pn)
            rest = np.stack([a["d"], [0, 1.0, 0], np.cross(a["d"], [0, 1.0, 0])], 1)
            Rh = np.stack([td, pn, np.cross(td, pn)], 1) @ rest.T
            n0 = Rf @ np.array([0, 1.0, 0])
            n0, n1 = n0 - (n0 @ fwd) * fwd, pn - (pn @ fwd) * fwd
            if np.linalg.norm(n1) > .2:  # the part of that turn that is a roll of the forearm is shared along it
                roll = math.atan2(float(np.cross(n0, n1) @ fwd), float(n0 @ n1))
            else:
                roll = 0.0
        twists.append((s, fwd, roll, Rf, El))
        kids = [f"armF{s}", f"hand{s}"] + [f"toe{s}{i}" for i in range(4)]
        m.rehang(G, f"armU{s}", Ru, kids)
        m.rehang(G, f"armF{s}", Rf, kids[1:])
        m.rehang(G, f"hand{s}", Rh, kids[2:])
        op = g("open", {}).get(s, .6)
        for i in range(4):
            u = (i - 1.5) / 1.5
            ax = Rh @ np.array([0, 1.0, 0])  # spreads the toes apart, about the palm's own facing
            cur = Rh @ np.array([0, -1.0, 0])
            Rt = about(ax, u * (op - .3) * .55 * s) @ about(np.cross(Rh @ a["d"], cur), 0) @ Rh
            m.rehang(G, f"toe{s}{i}", Rt)
    m.face.update(look=g("look", (0, 0)), blink=g("blink", 0), eyes=g("eyes", "open"), mouth=g("mouth", "shut"))
    V, A = m.skin(G)
    # a wrist's turn is shared along the whole forearm, as a real one's is (two bones rolling over each other), so
    # the skin never wrings thin at the wrist and the paw keeps its size
    names = list(m.bones)
    for s, fwd, roll, Rf, El in twists:
        if abs(roll) < 1e-4:
            continue
        a = m.arms[s]
        w = m.W[:, names.index(f"armF{s}")]
        sel = np.nonzero(w > 1e-4)[0]
        x = m.V[sel].astype(np.float64) - a["E"]
        tt = np.clip((x @ a["d"]) / a["L2"], 0, 1)
        tt = tt * tt * (3 - 2 * tt)
        ang = roll * tt
        y = x @ Rf.T  # where the plain forearm puts it, from the elbow
        c, sn = np.cos(ang)[:, None], np.sin(ang)[:, None]
        yr = y * c + np.cross(fwd, y) * sn + np.outer(y @ fwd, fwd) * (1 - c)
        V[sel] += (w[sel, None] * (yr - y)).astype(np.float32)
    return V, A


FUR = {"length": .026, "count": 16000, "kids": 16}
