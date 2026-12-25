"""Hootlet, Moonhoot and Eclipsowl: one owl growing up. A round feathered body standing upright on short legs with
taloned feet, a big round head with a pale face disc and huge eyes, a small hooked beak with a lower half that opens,
ear tufts, a little tail fan, and two real wings: upper wing, forearm and a hand of long flight feathers, folded down
its sides at rest. The wings are its arms: they reach a target, and the feather hand is turned on purpose.
Hootlet is a fluffy owlet with half-moon brows; Moonhoot wears a crescent moon across its face; Eclipsowl is tall and
slim with the night sky and its stars on its wings."""
import math
import numpy as np
from model import *
from frog import frame_of

F32 = np.float32
LOOKS = {
    "hootlet": dict(body="#8f7cc9", dark="#5a4a94", pale="#e3dbf8", disc="#f1ecfd", rim="#6c5aa8", iris=("#3b2d86", "#8f79e0"), beak="#ffc14d", size=1.0, head=1.0, wing=1.0, slim=1.0,
                    tuft=.75, brow="#f6f1ff", blush="#f2a0ae"),
    # Moonhoot: a tall slim barn owl: long legs, long narrow wings, a small head with a white heart-shaped face and no tufts
    "moonhoot": dict(body="#8d7fd0", dark="#54459a", pale="#efeafc", disc="#fbf8ff", rim="#6a59b0", iris=("#1c1440", "#5a48a8"), beak="#ffc14d", size=1.12, head=.80, wing=1.34, slim=.80,
                     tuft=0.0, moon="#fff3b8", blush="#f2a0ae", lg=.20, bz=1.22, tailk=1.5, heart=True, eye=.125),
    # Eclipsowl: a great broad eagle owl: wide shoulders, huge wings, long swept tufts, a long tail, and a corona of gold-tipped feathers round its head
    "eclipsowl": dict(body="#6a5ab0", dark="#332b66", pale="#cfc4f2", disc="#e6dff9", rim="#4a3d8a", iris=("#2c2270", "#806ad6"), beak="#ffc14d", size=1.30, head=.84, wing=1.50, slim=1.10,
                      tuft=2.1, star="#fff3b0", blush="#eda0b4", lg=.03, bz=1.10, tailk=2.2, corona="#ffd966", fat=1.25),
}
FUR = {"length": .020, "count": 15000, "kids": 14}
SHUT = curve = None


def build(kind="hootlet", cache=None):
    L = LOOKS[kind]
    k, hk, wk, sl = L["size"], L["head"], L["wing"], L["slim"]
    lg, bz, tailk = L.get("lg", 0.0), L.get("bz", 1.0), L.get("tailk", 1.0)   # longer legs, a taller body, a longer tail
    mid, hup = lg + (bz - 1) * .17, lg + (bz - 1) * .34
    m = Model(kind)
    m.kind, m.L = kind, L
    I = Frame()
    BC, BR = np.array([0, .02, .45 + mid]) * k, np.array([.38 * sl, .35 * sl, .37 * bz]) * k
    HC = np.array([0, -.03, .53 + hup + .40 * hk]) * k
    HR = np.array([.48, .41, .40]) * k * hk
    B, A = m.bone, m.add
    B("hips", None, np.array([0, .02, .24 + lg]) * k)
    B("chest", "hips", np.array([0, .02, .46 + mid]) * k)
    B("head", "chest", np.array([0, 0, .68 + hup]) * k)
    B("jaw", "head", HC + np.array([0, -.385, -.085]) * k * hk)
    B("tail", "hips", np.array([0, .30, .26 + lg]) * k)
    f = m.face
    f.update(look=(0, 0), blink=0, eyes="open", mouth="shut")
    m.arms, m.legs = {}, {}
    body, dark, pale, disc, rim = (hexc(L[n]) for n in ("body", "dark", "pale", "disc", "rim"))

    def body_paint(P):
        pt = Paint(len(P), L["body"], 0.0)
        q = (P - BC) / BR
        # the pale bib down its front, with rows of little dark feather tips
        bib = np.hypot(q[:, 0] * 1.25, (q[:, 2] + .12) * 1.0) - .80
        front = np.clip(-q[:, 1] * 3 + .6, 0, 1)
        pt.lay(edge(bib * .3) * front, pale)
        row = (q[:, 2] * 4.2) % 1.0
        col = ((q[:, 0] * 4.0 + np.floor(q[:, 2] * 4.2) * .5) % 1.0) - .5
        v = np.hypot(col * .9, (row - .30) * 1.15) - .20
        pt.lay(edge(v * .12, .012) * edge(bib * .3 + .03) * front * .75, body * .82 + pale * .18)
        # darker back
        pt.lay(np.clip(q[:, 1] * 1.6 - .1, 0, 1) * .55, dark)
        return pt.c

    def head_paint(P):
        pt = Paint(len(P), L["body"], 0.0)
        q = (P - HC) / HR
        front = np.clip(-q[:, 1] * 3 + .3, 0, 1)
        pt.lay(np.clip(q[:, 1] * 1.6 + .1, 0, 1) * .45, dark)
        # the face disc: two big pale rounds meeting over the beak, a darker rim round them
        d = np.minimum(np.hypot((q[:, 0] - .40) * 1.0, (q[:, 2] - .02) * 1.05), np.hypot((q[:, 0] + .40) * 1.0, (q[:, 2] - .02) * 1.05)) - .46
        if L.get("heart"):  # a barn owl's heart: two lobes above, drawn down to a point at the chin
            lobes = np.minimum(np.hypot(q[:, 0] - .36, q[:, 2] - .16), np.hypot(q[:, 0] + .36, q[:, 2] - .16)) - .46
            d = np.minimum(lobes, np.maximum(np.abs(q[:, 0]) - (q[:, 2] + 1.02) * .66, q[:, 2] - .16))
        pt.lay(edge((d - .07) * .3) * front, rim)
        pt.lay(edge(d * .3) * front, disc)
        if "brow" in L:  # half-moon brows
            for s in (-1, 1):
                a = np.hypot(q[:, 0] - s * .42, (q[:, 2] - .58) * 1.5) - .27
                b_ = np.hypot(q[:, 0] - s * .42, (q[:, 2] - .47) * 1.5) - .31
                pt.lay(edge(np.maximum(a, -b_) * .3) * front, L["brow"])
        if "moon" in L:  # a crescent moon lying across its brow, horns up
            a = np.hypot(q[:, 0], (q[:, 2] - .78) * 1.0) - .46
            b_ = np.hypot(q[:, 0], (q[:, 2] - .98) * 1.0) - .50
            pt.lay(edge(np.maximum(a, -b_) * .3) * front, L["moon"], .15)
        if "star" in L:  # a ring of light on its brow: the eclipse
            r = np.hypot(q[:, 0], q[:, 2] - .66)
            pt.lay(edge((np.abs(r - .15) - .035) * .3) * front, L["star"], .15)
            pt.lay(edge((r - .115) * .3) * front, "#1d173f")
        for s in (-1, 1):
            pt.lay(edge((np.hypot(q[:, 0] - s * .70, (q[:, 2] + .30) * 1.3) - .13) * .3) * front * .55, L["blush"])
        return pt.c

    def wing_paint(s):
        def paint(P):
            pt = Paint(len(P), L["dark"], 0.0)
            z = P[:, 2] / k
            y = P[:, 1] / k
            row = (z * 9.0) % 1.0  # rows of feathers, each a soft scallop
            colp = ((y * 9.0 + np.floor(z * 9.0) * .5) % 1.0) - .5
            v = np.hypot(colp, (row - .25) * 1.2) - .30
            pt.lay(edge(-v * .05, .010) * .40, dark * .74)
            pt.lay(edge(v * .05, .012) * edge((.10 - np.abs(row - .25)) * -.05, .01) * .0, body)
            pt.lay(edge((np.abs(v) - .035) * .05, .008) * .30, body)
            if "star" in L:
                for i in range(11):
                    sy, sz = .12 * math.sin(i * 2.3 + s), .72 - .058 * i
                    pt.lay(edge((np.hypot(y - .03 - sy, z - sz) - (.016 + .008 * (i % 3 == 0))) * k), L["star"], .1)
            return pt.c
        return paint

    A("hips", lambda P: ellipsoid(P, BC + np.array([0, .01, -.10]) * k, BR * np.array([.92, .95, .78]), I), body_paint)
    A("chest", lambda P: ellipsoid(P, BC + np.array([0, 0, .06]) * k, BR * np.array([1, 1, .88]), I), body_paint, k=.20)
    A("head", lambda P: ellipsoid(P, HC, HR, I), head_paint, k=.10)
    if L.get("heart"):  # its face runs down to a narrow chin
        A("head", lambda P: ellipsoid(P, HC + np.array([0, -.04, -.20]) * k * hk, np.array([.30, .34, .30]) * k * hk, I), head_paint, k=.10)
    if "corona" in L:  # the eclipse's corona: long gold-tipped feathers fanned out behind its face
        gold = hexc(L["corona"])

        def corona_paint(P):
            pt = Paint(len(P), L["dark"], 0.0)
            r = np.hypot((P[:, 0] - HC[0]) / HR[0], (P[:, 2] - HC[2]) / HR[2])
            pt.lay(np.clip((r - 1.18) * 5, 0, 1), gold)
            return pt.c
        for a in (0, -.40, .40, -1.22, 1.22, -1.62, 1.62):
            dv = np.array([math.sin(a), .0, math.cos(a)])
            c0 = HC + np.array([dv[0] * .40, .10, dv[2] * .33]) * k * hk
            c1 = HC + np.array([dv[0] * (.74 if a else .66), .22, dv[2] * (.66 if a else .62)]) * k * hk
            A("head", lambda P, c0=c0, c1=c1: cone(P, c0, c1, .075 * k * hk, .020 * k, (1, .5, 1)), corona_paint, k=.03)
    # ear tufts
    for s in (-1, 1):
        t0 = HC + np.array([s * .31, .02, .26]) * k * hk
        t1 = t0 + (np.array([s * (.15 + .07 * max(0, L["tuft"] - 1)), .05 + .06 * max(0, L["tuft"] - 1), .17 * L["tuft"]]) if L["tuft"] else np.array([0, 0, .02])) * k * hk
        B(f"tuft{s}", "head", t0)
        A(f"tuft{s}", lambda P, t0=t0, t1=t1: cone(P, t0, t1, (.11 if L["tuft"] else .03) * k * hk, (.035 if L["tuft"] else .02) * k, (1, .55, 1)), flat(L["dark"]), k=.07 if L["tuft"] else .01)
        m.__dict__.setdefault("tufts", {})[s] = (t0, t1)
    # beak: a small hooked upper half on the head, a lower half on its own bone
    bk = HC + np.array([0, -.395, -.055]) * k * hk
    A("head", lambda P: cone(P, bk + np.array([0, .03, .035]) * k, bk + np.array([0, -.045, -.05]) * k, .050 * k, .014 * k, (1, 1, 1)), flat(L["beak"], .30), k=.012, soft=.003)
    A("jaw", lambda P: ellipsoid(P, bk + np.array([0, .012, -.052]) * k, np.array([.030, .032, .020]) * k), flat("#e9a63a", .25), k=.006, soft=.003)
    m.beak = bk
    # eyes: huge, set flat on the face
    for s in (-1, 1):
        ec = HC + np.array([s * .19, -.372, .01]) * k * hk
        _eye(m, ec, L.get("eye", .155) * k * hk, np.array([s * .30, -1.0, .02]), s, L)
    # wings: shoulder, elbow, wrist, then the hand of flight feathers; folded down the sides
    for s in (-1, 1):
        S = np.array([s * .34 * sl, .04, .62 + hup]) * k
        E = S + np.array([s * .10, .05, -.23 * wk]) * k
        Wr = E + np.array([-s * .02, -.03, -.20 * wk]) * k
        B(f"armU{s}", "chest", S)
        B(f"armF{s}", f"armU{s}", E)
        B(f"hand{s}", f"armF{s}", Wr)
        wp = wing_paint(s)
        fat = L.get("fat", 1.0)
        A(f"armU{s}", lambda P, S=S, E=E: cone(P, S + np.array([0, 0, .02]) * k, E, .105 * k * fat, .115 * k * fat, (.42 / fat, 1.25, 1)), wp, k=.05)
        A(f"armF{s}", lambda P, E=E, Wr=Wr: cone(P, E, Wr, .112 * k * fat, .090 * k * fat, (.40 / fat, 1.30, 1)), wp, k=.03)
        tips = []
        for i in range(3):  # three long flight feathers, fanned a little: its "fingers"
            b0 = Wr + np.array([0, (i - 1) * .045 * fat, .03]) * k
            tip = Wr + np.array([-s * .01, ((i - 1) * .070 + .01) * fat, -(.17 - .03 * abs(i - 1) - .02 * (i == 0)) * wk]) * k
            tips.append(tip)
            A(f"hand{s}", lambda P, b0=b0, tip=tip: cone(P, b0, tip, .062 * k, .040 * k, (.40, 1, 1)), wp, k=.016)
        m.arms[s] = dict(S=S, E=E, Wr=Wr, L1=float(np.linalg.norm(E - S)), L2=float(np.linalg.norm(Wr - E)), T0=np.array([0, 0, -1.0]), N0=np.array([-s * 1.0, 0, 0]), tips=tips)
    # legs: feathered thigh inside the body, a short bare shank, a foot with three toes ahead and one behind
    for s in (-1, 1):
        H = np.array([s * .17 * sl, .0, .24 + lg]) * k
        K = np.array([s * .18 * sl, -.05, .135 + lg * .55]) * k
        An = np.array([s * .18 * sl, .0, .045]) * k
        B(f"legU{s}", "hips", H)
        B(f"shin{s}", f"legU{s}", K)
        B(f"foot{s}", f"shin{s}", An)
        A(f"legU{s}", lambda P, H=H, K=K: cone(P, H, K, .105 * k, .070 * k), flat(L["body"]), k=.08)
        A(f"shin{s}", lambda P, K=K, An=An: cone(P, K, An, .040 * k, .034 * k), flat(L["beak"], .30), k=.012)
        A(f"foot{s}", lambda P, An=An: ellipsoid(P, An + np.array([0, -.01, -.012]) * k, np.array([.045, .05, .030]) * k), flat(L["beak"], .30), k=.01)
        for ang, ln in ((-.5, .125), (0, .145), (.5, .125), (math.pi, .075)):
            dv = np.array([math.sin(ang + s * .08), -math.cos(ang), 0])
            tip = An + dv * ln * k + np.array([0, 0, -.022 * k])
            A(f"foot{s}", lambda P, An=An, tip=tip: cone(P, An + np.array([0, 0, -.015]) * k, tip, .026 * k, .019 * k, (1, 1, .8)), flat(L["beak"], .30), k=.012)
            A(f"foot{s}", lambda P, tip=tip, dv=dv: cone(P, tip, tip + dv * .035 * k + np.array([0, 0, -.006 * k]), .014 * k, .005 * k), flat("#3a2a3a", .4), k=.004, soft=.003)
        m.legs[s] = dict(H=H, K=K, An=An, L1=float(np.linalg.norm(K - H)), L2=float(np.linalg.norm(An - K)), T0=np.array([0, -1.0, 0]), N0=np.array([0, 0, 1.0]))
    # tail fan
    tb = np.array([0, .27, .26 + lg]) * k
    for i in range(3):
        tip = tb + np.array([(i - 1) * .11 * (.7 + .3 * tailk), .10 * tailk, -.15 * tailk]) * k
        A("tail", lambda P, tip=tip: cone(P, tb, tip, .08 * k, .060 * k, (1, .5, 1)), flat(L["dark"]), k=.03)
    m.sc.short = [(HC + np.array([s * .19, -.38, .01]) * k * hk, .27 * k * hk) for s in (-1, 1)] + [(bk, .10 * k)]
    m.tall = float(HC[2] + HR[2])
    m.box = ((-.86 * k, -.62 * k, -.05), (.86 * k, (.62 + .12 * tailk) * k, (1.50 + hup + .40 * hk + .12 * L["tuft"]) * k))
    m.build(m.box, cache=cache)
    # the face is the head's alone: a wing's sculpt is a flattened shape, whose "distance" reaches too far, and without
    # this the eyes and cheeks would be pulled about a little whenever a wing moves
    names = list(m.bones)
    face = (np.linalg.norm((m.V - HC) / HR, axis=1) < 1.15) & (m.W.argmax(1) == names.index("head"))
    wing = [i for i, n in enumerate(names) if n.startswith(("armU", "armF", "hand"))]
    W = m.W.copy()
    W[np.ix_(np.nonzero(face)[0], wing)] = 0
    m.W = (W / np.maximum(W.sum(1, keepdims=True), 1e-9)).astype(m.W.dtype)
    return m


def _eye(m, ec, er, d, s, L):
    """A huge round eye: violet iris lighter below, wide pupil, one big highlight and a small one."""
    d = np.asarray(d, np.float64)
    d /= np.linalg.norm(d)
    ny = -d
    up = np.array([0, 0, 1.0]) - d * d[2]
    up /= np.linalg.norm(up)
    R = np.stack([np.cross(ny, up), ny, up], 1)
    E = Frame(ec, R.astype(np.float32))
    rx = rz = er
    ry = er * .42
    f = m.face
    top, bot, lid = hexc(L["iris"][0]), hexc(L["iris"][1]), hexc(L["disc"])

    def paint(P):
        q = E.local(P)
        u, v = q[:, 0] / rx, q[:, 2] / rz
        pt = Paint(len(P), "#14101e", .5)
        lx, lz = f["look"]
        cu, cv = lx * .14, -.02 + lz * .14
        r = np.hypot(u - cu, v - cv)
        t = np.clip((v - cv + .85) / 1.4, 0, 1)[:, None]
        t = t * t * (3 - 2 * t)
        pt.lay(edge((r - .84) * rx), top * t + bot * (1 - t))
        pt.lay(edge((r - .50) * rx), "#07040c")
        pt.lay(edge((np.hypot(u - cu + .30, (v - cv - .34) * .9) - .25) * rx), "#ffffff", .2)
        pt.lay(edge((np.hypot(u - cu - .30, v - cv + .36) - .10) * rx), "#f4ecff", .2)
        how = f["eyes"]
        from raccoon import SHAPES
        if how in SHAPES:
            pt.lay(edge((np.hypot(u, v) - 1.3) * rx), lid, .1)
            pt.lay(edge((line2(u * s, v, SHAPES[how]) - .10) * rx), "#2a2142", 0.0)
        else:
            blink = max(f["blink"], .5 if how == "half" else 0)
            if blink > 0:
                dd = (1 - 2 * blink) - v - .18 * u * u
                pt.lay(edge(dd * rz), lid, .1)
                pt.lay(edge(np.abs(dd * rz) - .012), "#2a2142", 0.0)
        return pt.c
    m.add("head", lambda P: ellipsoid(P, (0, ry * .35, 0), (rx, ry, rz), E), paint, k=.008, soft=.002, over=True)


def pose(m, p=None):
    """p: hips (x, y, z, yaw, lean); chest (yaw, pitch, roll); head (yaw, nod, tilt); jaw (0 shut .. 1 open);
    tuft {side: lift}; tail (yaw, pitch); hand {side: wrist target from the shoulder, in the chest's space} or
    hand_at {side: world point}; pole {side}; paw {side: (feather direction, inner-face normal)} in the world, else
    the feather hand rides the forearm; fan {side: 0..1} spreads the flight feathers;
    foot_at {side: ankle in the world}, knee {side}, sole {side: (toe direction, sole normal)}; look, blink, eyes."""
    p = p or {}
    g = p.get
    hx, hy, hz, hyaw, hlean = g("hips", (0, 0, 0, 0, 0))
    ty, tp_ = g("tail", (0, 0))
    local = {"hips": rot(yaw=hyaw, pitch=hlean), "chest": rot(*g("chest", (0, 0, 0))), "head": rot(*g("head", (0, 0, 0))),
             "jaw": rot(pitch=-.55 * g("jaw", 0.0)), "tail": rot(yaw=ty, pitch=tp_)}
    for s in (-1, 1):
        local[f"tuft{s}"] = rot(roll=-s * g("tuft", {}).get(s, 0.0))
    G = m.fk(local, (np.eye(3), np.array([hx, hy, hz], np.float64)))
    Rc, tc = G["chest"]
    twists = []
    for s in (-1, 1):
        a = m.arms[s]
        S = Rc @ a["S"] + tc
        if s in g("hand_at", {}):
            T = np.asarray(g("hand_at")[s], np.float64)
        else:
            T = S + Rc @ np.asarray(g("hand", {}).get(s, a["Wr"] - a["S"]), np.float64)
        rest_n = np.cross(a["E"] - a["S"], a["Wr"] - a["E"])
        pole = Rc @ np.asarray(g("pole", {}).get(s, a["E"] - (a["S"] + a["Wr"]) / 2), np.float64)
        El, T = reach(S, T, a["L1"], a["L2"], pole)
        n_new = np.cross(El - S, T - El)
        if np.linalg.norm(n_new) < 1e-6:
            n_new = Rc @ rest_n
        Ru = frame_of(El - S, n_new) @ frame_of(a["E"] - a["S"], rest_n).T
        Rf = frame_of(T - El, n_new) @ frame_of(a["Wr"] - a["E"], rest_n).T
        fwd = (T - El) / np.linalg.norm(T - El)
        Rh, roll = Rf, 0.0
        if s in g("paw", {}):
            td, pn = g("paw")[s]
            Rh = frame_of(td, pn) @ frame_of(a["T0"], a["N0"]).T
            n0, n1 = Rf @ a["N0"], Rh @ a["N0"]
            n0, n1 = n0 - (n0 @ fwd) * fwd, n1 - (n1 @ fwd) * fwd
            if np.linalg.norm(n1) > .2 and np.linalg.norm(n0) > .2:
                roll = math.atan2(float(np.cross(n0, n1) @ fwd), float(n0 @ n1))
        twists.append((s, fwd, roll, Rf))
        m.rehang(G, f"armU{s}", Ru, [f"armF{s}", f"hand{s}"])
        m.rehang(G, f"armF{s}", Rf, [f"hand{s}"])
        m.rehang(G, f"hand{s}", Rh)
    Rp, tp = G["hips"]
    for s in (-1, 1):
        a = m.legs[s]
        Hh = Rp @ a["H"] + tp
        T = np.asarray(g("foot_at", {}).get(s, Rp @ a["An"] + tp), np.float64)
        rest_n = np.cross(a["K"] - a["H"], a["An"] - a["K"])
        pole = np.asarray(g("knee", {}).get(s, Rp @ (a["K"] - (a["H"] + a["An"]) / 2)), np.float64)
        Kn, T = reach(Hh, T, a["L1"], a["L2"], pole)
        n_new = np.cross(Kn - Hh, T - Kn)
        if np.linalg.norm(n_new) < 1e-6:
            n_new = Rp @ rest_n
        Rt = frame_of(Kn - Hh, n_new) @ frame_of(a["K"] - a["H"], rest_n).T
        Rs = frame_of(T - Kn, n_new) @ frame_of(a["An"] - a["K"], rest_n).T
        if s in g("sole", {}):
            td, pn = g("sole")[s]
            Rf_ = frame_of(td, pn) @ frame_of(a["T0"], a["N0"]).T
        else:
            Rf_ = frame_of(Rp @ a["T0"] * np.array([1, 1, 0]) + np.array([0, 0, 1e-6]), [0, 0, 1]) @ frame_of(a["T0"], a["N0"]).T
        m.rehang(G, f"legU{s}", Rt, [f"shin{s}", f"foot{s}"])
        m.rehang(G, f"shin{s}", Rs, [f"foot{s}"])
        m.rehang(G, f"foot{s}", Rf_)
    m.face.update(look=g("look", (0, 0)), blink=g("blink", 0), eyes=g("eyes", "open"), mouth=g("mouth", "shut"))
    V, A = m.skin(G)
    names = list(m.bones)
    for s, fwd, roll, Rf in twists:  # the wrist's turn is shared along the forearm, so the skin is never wrung
        if abs(roll) < 1e-4:
            continue
        a = m.arms[s]
        w = m.W[:, names.index(f"armF{s}")]
        sel = np.nonzero(w > 1e-4)[0]
        x = m.V[sel].astype(np.float64) - a["E"]
        dd = (a["Wr"] - a["E"]) / a["L2"]
        tt = np.clip((x @ dd) / a["L2"], 0, 1)
        tt = tt * tt * (3 - 2 * tt)
        ang = roll * tt
        y = x @ Rf.T
        c, sn = np.cos(ang)[:, None], np.sin(ang)[:, None]
        yr = y * c + np.cross(fwd, y) * sn + np.outer(y @ fwd, fwd) * (1 - c)
        V[sel] += (w[sel, None] * (yr - y)).astype(np.float32)
    return V, A
