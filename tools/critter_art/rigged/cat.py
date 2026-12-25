"""Dusklet, Gloamcat and Nocturnyx: one cat growing up, on the four-legged rig of quad.py (same bones and pose keys, so
quad_film's moves work: QUAD=cat). A round-headed kitten the colours of dusk; a sleek violet cat with a gold collar and
bell; a tall midnight-blue lynx with tufted ears, cheek ruffs, a crescent moon on its brow and a constellation on its
flank. Soft short fur, pointed ears pink inside, a small pink nose, whisker dots, pale muzzle, chest and toes, and a
long tail held up in a curl."""
import math
import numpy as np
from model import *
from seal import joint, R3, hsh, SHAPES

PINK = "#f2a0ae"
KELP = DARK = LIGHT = PALE = INNER = None  # set for each cat in build()
GOLD = "#f2c14e"
KINDS = {
    # up: how far the body is lifted on longer legs; long: body length; head, muzzle sizes; drawn size; its colours
    "dusklet": dict(up=0.0, long=.30, head=1.22, muz=.38, thin=1.0, mane=False, neck=.0, ear=.36, tail=.62, scale=1.16, fur={"length": .030, "count": 16000, "kids": 16},
                    coat="#d98fb4", dark="#8a62b8", light="#f0b4cc", pale="#fbe9f0", inner="#ffb86a", iris=("#3a2468", "#9a7ae0"), mark="#ffb347"),
    "gloamcat": dict(up=.32, long=.50, head=.84, muz=.44, thin=.80, mane=False, neck=.24, ear=.60, tail=1.12, scale=.90, fur={"length": .024, "count": 16000, "kids": 14},
                     coat="#8a66c4", dark="#5c3f9a", light="#a98ad8", pale="#e9defa", inner="#f0b0d8", iris=("#7a5a10", "#f2cf4a"), collar=True),
    "nocturnyx": dict(up=.20, long=.58, head=.98, muz=.50, thin=1.14, mane=True, neck=.10, ear=.36, tail=.90, scale=.98, ruff=True, twin=True, fur={"length": .024, "count": 16000, "kids": 14},
                      coat="#3d4c94", dark="#26306a", light="#5a6cb8", pale="#b9c6f2", inner="#6c80d4", iris=("#7a5a10", "#f6d44e"), moon="#ffe9a0", stars="#ffe9a0"),
}
OPEN = .50  # how far the mouth is open as sculpted
LEGS = [(g, s) for g in "fh" for s in (-1, 1)]


def strands(pt, a, along, n=9.0, amt=1.0):
    """A cat's coat: lighter down its sides, a touch darker along the back."""
    pt.lay(amt * .30 * np.clip(np.cos(a) ** 2 * 1.2 - .2, 0, 1), LIGHT)
    pt.lay(amt * .45 * np.clip(np.sin(a) * 1.6 - .8, 0, 1), DARK)
    return pt


def build(kind="dusklet", cache=None):
    global KELP, DARK, LIGHT, PALE, INNER
    K = KINDS[kind]
    KELP, DARK, LIGHT, PALE, INNER = K["coat"], K["dark"], K["light"], K["pale"], K["inner"]
    m = Model(kind)
    m.kind, m.K = kind, K
    I = Frame()
    up, L, hs, th = K["up"], K["long"], K["head"], K["thin"]
    CC, CR = np.array([0, 0, .52 + up]), np.array([.29, .31, .28]) * [th, 1, th]
    RC, RR = np.array([0, L, .50 + up]), np.array([.26, .27, .25]) * [th, 1, th]
    HR = np.array([.40, .37, .36]) * hs
    N0 = CC + np.array([0, -.16, .14])
    HC = N0 + np.array([0, -.20 - .10 * K["neck"], .34 * hs + K["neck"]])
    m.HC, m.CC, m.RC = HC, CC, RC
    ND = (HC - N0) / np.linalg.norm(HC - N0)
    nr = .17 * (hs * .5 + .5)
    B, A = m.bone, m.add
    B("hips", None, RC)
    B("chest", "hips", (CC + RC) / 2)
    B("neck", "chest", N0)
    B("head", "neck", HC + np.array([0, .10, -.20]) * hs)
    jp = HC + np.array([0, -.16, -.17]) * hs  # the jaw's hinge
    B("jaw", "head", jp)
    tail0 = RC + np.array([0, RR[1] * .80, .10])
    tl = K["tail"]
    tail1, tail2 = tail0 + np.array([0, .30, .42]) * tl, tail0 + np.array([0, .26, .98]) * tl
    B("tail1", "hips", tail0)
    B("tail2", "tail1", tail1)
    hb = Ball(I, HC, HR)
    f = m.face
    f.update(look=(0, 0), blink=0, eyes="open", mouth="shut")

    def body_paint(P):
        pt = Paint(len(P), KELP, 0.0)
        strands(pt, np.arctan2(P[:, 2] - CC[2], P[:, 0]), P[:, 1], amt=np.clip(np.hypot(P[:, 2] - CC[2], P[:, 0]) / .16 - .25, 0, 1))
        if kind == "dusklet":  # the colours of dusk: rose above, violet towards its feet and tail
            pt.lay(np.clip((CC[2] + .02 - P[:, 2]) / .30, 0, 1) * .85, DARK)
        low = np.clip((CC[2] - .10 - P[:, 2]) / .12, 0, 1) * np.clip(1 - np.abs(P[:, 0]) / .22, 0, 1)
        pt.lay(low * .85, PALE)
        bib = np.hypot(P[:, 0] / .15, (P[:, 2] - CC[2] + .02) / .19) - 1  # a pale bib on its chest
        pt.lay(edge(bib * .15, .03) * np.clip((CC[1] - .10 - P[:, 1]) / .06, 0, 1), PALE)
        if "stars" in K:  # a constellation along each flank: stars joined by a fine line
            pts = [(-.06, .10), (.06, .02), (.17, .09), (.29, .01), (.40, .08)]
            side = np.clip((np.abs(P[:, 0]) - .10) / .05, 0, 1)
            y, z = P[:, 1] - CC[1], P[:, 2] - CC[2]
            pt.lay(edge(line2(y, z, [(a_ * (L / .54), b_) for a_, b_ in pts]) - .006, .004) * side * .8, K["stars"], .1)
            for a_, b_ in pts:
                pt.lay(edge(np.hypot(y - a_ * (L / .54), z - b_) - .022, .006) * side, K["stars"], .1)
        if K.get("collar"):  # a gold collar round its neck
            t = (P - N0) @ ND
            near = np.clip((.36 - np.linalg.norm(P - N0, axis=1)) / .04, 0, 1)
            pt.lay(edge(np.abs(t - .07) - .028, .006) * near, GOLD, .35)
        return pt.c

    def head_paint(P):
        a, b = hb.ab(P)
        q = P - HC
        pt = Paint(len(P), KELP, 0.0)
        strands(pt, np.arctan2(q[:, 2], q[:, 0]), q[:, 1] * 1.3, n=8.0, amt=np.clip((q[:, 1] + .12 * hs) / (.16 * hs), 0, 1) * np.clip(np.hypot(q[:, 2], q[:, 0]) / .16 - .25, 0, 1))  # round the back of the head
        pt.lay(edge(smin(ell2(a, b, 0, -.26 * hs, .26 * hs, .16 * hs), ell2(a, b, 0, -.10 * hs, .15 * hs, .13 * hs), .06), .035), PALE)  # the pale muzzle
        for s in (-1, 1):
            pt.lay(edge(ell2(a, b, s * .30 * hs, -.13 * hs, .075 * hs, .048 * hs), .03) * .8, PINK)
            for dx, db in ((.085, -.215), (.125, -.200), (.105, -.245)):  # whisker dots
                pt.lay(edge(ell2(a, b, s * dx * hs, db * hs, .008 * hs, .008 * hs), .004), DARK)
        if "moon" in K:  # a crescent moon on its brow, horns up
            d1 = np.hypot(a, b - .235 * hs) - .085 * hs
            d2 = np.hypot(a, b - .285 * hs) - .090 * hs
            pt.lay(edge(np.maximum(d1, -d2), .006), K["moon"], .1)
        if "mark" in K:  # a little setting sun on its brow
            pt.lay(edge(np.maximum(np.hypot(a, b - .215 * hs) - .050 * hs, -(b - .215 * hs)), .006), K["mark"], .1)
        return pt.c

    def body_w(P):
        t = np.clip((P[:, 1] - CC[1]) / max(L, 1e-3), 0, 1)
        t = t * t * (3 - 2 * t)
        return {"chest": 1 - t, "hips": t}
    A(body_w, lambda P: smin(ellipsoid(P, CC, CR, I), ellipsoid(P, RC, RR, I), .22), body_paint)
    nr = .17 * (hs * .5 + .5)
    A("neck", lambda P: cone(P, N0 + np.array([0, .04, -.06]), HC + np.array([0, .10, -.14]) * hs, nr * 1.25, nr), body_paint, k=.14)
    A("head", lambda P: ellipsoid(P, HC, HR, I), head_paint, k=.10)
    for s in (-1, 1):  # soft cheeks
        A("head", lambda P, s=s: ellipsoid(P, HC + np.array([s * .20, -.13, -.13]) * hs, np.array([.20, .20, .17]) * hs, I), head_paint, k=.16)
    mz = K["muz"]
    MC = HC + np.array([0, -.30 - .07 * mz, -.085]) * hs
    MR = np.array([.165, .13 + .055 * mz, .095]) * hs
    inside, tongue = "#7b2f3c", "#f08a96"

    def muzzle_paint(P):
        c = head_paint(P)
        pt = Paint(len(P), c[:, :3], 0.0)
        pt.c[:, 3] = c[:, 3]
        pt.lay(edge(P[:, 2] - (MC[2] - MR[2] * .62), .012) * np.clip((P[:, 1] - (MC[1] - MR[1] * .62)) / .03, 0, 1) * np.clip((MR[0] * .62 - np.abs(P[:, 0])) / .02, 0, 1) * (1.0 if f.get("jawv", 0) > .15 else 0.0), inside, 0.0)  # the roof of the mouth
        if f.get("jawv", 0) <= .15:  # shut: a cat's little smile under the nose
            x, z = np.abs(P[:, 0]), P[:, 2] - nose[2]
            front = np.clip((MC[1] - P[:, 1]) / (MR[1] * .5), 0, 1)
            sm = line2(x, z, [(0, -.030 * hs), (0, -.062 * hs), (.030 * hs, -.080 * hs), (.062 * hs, -.052 * hs)])
            pt.lay(edge(sm - .0085 * hs, .004) * front, "#5a2a3c", 0.0)
        return pt.c
    nose = MC + np.array([0, -MR[1] * .93, MR[2] * .42])
    A("head", lambda P: ellipsoid(P, MC, MR, I), muzzle_paint, k=.07)
    A("head", lambda P: ellipsoid(P, nose, np.array([.046, .034, .032]) * hs, I), flat("#e58fa2", .6), k=.012, soft=.002, over=True)
    J = Frame(jp, rot(pitch=OPEN))
    jl = (MC[1] - jp[1]) * .96
    jc, jr = np.array([0, jl * .62, -.045 * hs]), np.array([.125 * hs, abs(jl) * .60, .050 * hs])

    def jaw_paint(P):
        q = J.local(P) - jc
        pt = Paint(len(P), PALE, 0.0)
        pt.lay(edge(-(q[:, 2] - jr[2] * .15), .012) * np.clip((q[:, 1] + jr[1] * .66) / .03, 0, 1) * np.clip((jr[0] * .70 - np.abs(q[:, 0])) / .02, 0, 1), inside, 0.0)
        pt.lay(edge(ell2(q[:, 0], q[:, 1], 0, -jr[1] * .10, jr[0] * .50, jr[1] * .50) + np.clip(-q[:, 2] * 40, 0, 1), .01), tongue, .2)
        return pt.c
    A("jaw", lambda P: ellipsoid(P, jc, jr, J), jaw_paint, k=.035)
    m.jaw_tip = J.to_world(jc + np.array([0, -jr[1] * .7, jr[2]]))
    m.mouth_at = (MC + np.array([0, -MR[1] * .55, -MR[2]]))  # between the teeth, near the front: where it holds things
    m.sc.short.append((MC, .2))
    for s in (-1, 1):
        _eye(m, hb, s, .21 * hs, .030 * hs, .112 * hs, .134 * hs, KELP, K["iris"])

    def ear_paint(root, tip, s):
        d = (tip - root) / np.linalg.norm(tip - root)
        n = np.linalg.norm(tip - root)

        def paint(P):
            q = P - root
            t = (q @ d) / n
            pt = Paint(len(P), KELP, 0.0)
            inner = np.clip((-q[:, 1] - .012) / .02, 0, 1) * np.clip(1 - np.abs(q[:, 0] - (t * n * d[0])) / (.115 * hs * (1 - t) + .01), 0, 1) * np.clip((t - .06) / .10, 0, 1) * np.clip((.82 - t) / .12, 0, 1)
            pt.lay(inner, INNER, .12)
            return pt.c
        return paint
    m.ears = {}
    el = K["ear"]
    for s in (-1, 1):  # long ears, standing a little apart
        er = HC + np.array([s * HR[0] * .42, .06 * hs, HR[2] * .80])
        er = HC + np.array([s * HR[0] * .56, .04 * hs, HR[2] * .62])
        e2 = er + np.array([s * .16, .04, .86]) * el
        B(f"ear{s}", "head", er)
        A(f"ear{s}", lambda P, er=er, e2=e2: cone(P, er, e2, .175 * hs, .028, (1, .42, 1)), ear_paint(er, e2, s), k=.06)
        if K["mane"]:  # a lynx's dark ear tufts
            A(f"ear{s}", lambda P, e2=e2, s=s: cone(P, e2, e2 + np.array([s * .03, 0, .12]), .028, .008), flat(DARK, 0.0), k=.012)
        m.ears[s] = (er, e2)
    # the tail: a white pom of mist
    tail3 = tail2 + np.array([0, -.16, .14]) * tl  # the tip curls forward

    def tail_paint(P):
        pt = Paint(len(P), KELP, 0.0)
        if kind == "dusklet":
            pt.lay(np.full(len(P), .85), DARK)
        pt.lay(np.clip((P[:, 2] - tail2[2] + .05) / .10, 0, 1) * (.9 if kind != "nocturnyx" else .0), PALE if kind == "dusklet" else DARK)
        return pt.c
    tw = .062 * (.6 + .4 / max(tl, .5))
    for off in ((-.13, .13) if K.get("twin") else (0.0,)):  # Nocturnyx has two tails, parting as they rise
        X = lambda f, off=off: np.array([off * f, 0, 0])
        A("tail1", lambda P, X=X: tube(P, [tail0 + np.array([0, -.06, -.02]) + X(.2), tail0 + (tail1 - tail0) * .5 + np.array([0, .05, -.03]) + X(.6), tail1 + X(1.0)], [tw * 1.15, tw * 1.05, tw], .03), tail_paint, k=.06)
        A("tail2", lambda P, X=X: tube(P, [tail1 + X(1.0), (tail1 + tail2) / 2 + np.array([0, .05, 0]) * tl + X(1.6), tail2 + X(2.2), tail3 + X(2.6)], [tw, tw, tw * .95, tw * .8], .03), tail_paint, k=.03)
    if K.get("ruff"):  # a thick mane round its neck and chest, paler at the tips
        def ruff_paint(P):
            pt = Paint(len(P), LIGHT, 0.0)
            pt.lay(np.clip((np.linalg.norm((P - N0 - ND * .10) / np.array([.38, .30, .38]), axis=1) - .80) * 4, 0, 1) * .9, PALE)
            return pt.c
        A("neck", lambda P: ellipsoid(P, N0 + ND * .10 + np.array([0, .02, -.03]), np.array([.40, .27, .40]), I), ruff_paint, k=.05)
        for i in range(7):  # and its tufts
            a = -2.2 + i * 4.4 / 6
            dv = np.array([math.sin(a), .25, -math.cos(a) * .9])
            c0 = N0 + ND * .10 + dv * np.array([.32, .1, .32])
            A("neck", lambda P, c0=c0, dv=dv: cone(P, c0, c0 + dv * .24, .12, .02, (1, .6, 1)), ruff_paint, k=.05)
    if K["mane"]:  # a lynx's cheek ruffs
        for s in (-1, 1):
            c0 = HC + np.array([s * .30, -.06, -.20]) * hs
            A("head", lambda P, c0=c0, s=s: cone(P, c0, c0 + np.array([s * .16, .0, -.12]) * hs, .11 * hs, .02, (1, .5, 1)), head_paint, k=.07)
    if K.get("collar"):  # the little bell on its collar (the collar itself is painted round the neck)
        bell = N0 + ND * .07 + np.array([0, -nr * 1.42, -.035])
        A("neck", lambda P: ellipsoid(P, bell, (.048, .048, .048), I), flat(GOLD, .55), k=.006, soft=.003)
        m.sc.short.append((bell, .16))
    # legs
    m.legs = {}
    lw = (.5 + .5 * th) * (1.12 if K["up"] else 1.0)

    def leg_paint(c):
        def paint(P):
            pt = Paint(len(P), KELP, 0.0)
            pt.lay(np.clip((.20 - P[:, 2]) / .10, 0, 1), PALE if kind != "dusklet" else DARK)
            return pt.c
        return paint
    for g, s in LEGS:
        if g == "f":
            S = CC + np.array([s * .165 * th, -.10, -.10])
            E = np.array([S[0] + s * .012, S[1] + .045, .075 + (S[2] - .075) * .52])
            Wp = np.array([S[0] + s * .012, S[1] + .0, .075])
            ra = (.105 * lw, .085 * lw, .072 * lw)
        else:
            S = RC + np.array([s * .165 * th, .0, -.08])
            E = np.array([S[0] + s * .02, S[1] - .075, .075 + (S[2] - .075) * .50])
            Wp = np.array([S[0] + s * .02, S[1] + .055, .075])
            ra = (.155 * lw, .095 * lw, .070 * lw)  # a strong thigh
        par = "chest" if g == "f" else "hips"
        n1, n2, n3 = f"{g}u{s}", f"{g}l{s}", f"{g}p{s}"
        B(n1, par, S)
        B(n2, n1, E)
        B(n3, n2, Wp)
        lp = leg_paint(S)
        A(n1, lambda P, S=S, E=E, ra=ra: cone(P, S, E, ra[0], ra[1]), lp, k=joint(S, .10, .15, .03))
        A(n2, lambda P, E=E, Wp=Wp, ra=ra: cone(P, E, Wp, ra[1], ra[2]), lp, k=.05)
        pc = Wp + np.array([0, -.052, -.012])
        A(n3, lambda P, pc=pc: ellipsoid(P, pc, np.array([.082, .11, .062]) * [lw, 1, 1], I), flat(PALE if kind != "dusklet" else DARK, 0.0), k=.035)
        m.legs[(g, s)] = (S, E, Wp, float(np.linalg.norm(E - S)), float(np.linalg.norm(Wp - E)))
    lo = np.array([-.80, HC[1] - HR[1] - MR[1] * 2 - .30, -.03])
    hi = np.array([.85, tail2[1] + .30, max(HC[2] + HR[2] + .95 * K["ear"] + .22, tail3[2] + .2)])
    m.box = (lo, hi)
    m.build(m.box, h=.010, cache=cache)
    m.floor = float(m.V[:, 2].min())
    m.mid_y = float((CC[1] + RC[1]) / 2)
    return m


def _eye(m, hb, s, a, b, rx, rz, lidc, iris):
    """A cat's big eye, seated on the real surface: a bright iris lighter below, a round pupil, one clear highlight and a small one."""
    lo, hi = .6, 1.6
    for _ in range(24):
        k = (lo + hi) / 2
        if m.sc.field(np.asarray([hb.at(s * a, b, k)], F))[0] < 0:
            lo = k
        else:
            hi = k
    E = hb.frame(s * a, b, k=lo * .985, face=.5)
    ry = rx * .6
    f = m.face
    m.sc.short.append((E.to_world((0, 0, 0)), rz * 1.5))
    top, bot, lid = hexc(iris[0]), hexc(iris[1]), hexc(lidc)

    def paint(P):
        q = E.local(P)
        u, v = q[:, 0] / rx, q[:, 2] / rz
        pt = Paint(len(P), "#100d12", .45)
        lx, lz = f["look"]
        cu, cv = lx * .13 - s * .03, -.02 + lz * .13
        r = np.hypot(u - cu, v - cv)
        t = np.clip((v - cv + .85) / 1.4, 0, 1)[:, None]
        t = t * t * (3 - 2 * t)
        pt.lay(edge((r - .88) * rx), top * t + bot * (1 - t))
        pt.lay(edge((r - .50) * rx), "#050406")
        pt.lay(edge((np.hypot(u - cu + .30, (v - cv - .34) * .9) - .26) * rx), "#ffffff", .2)
        pt.lay(edge((np.hypot(u - cu - .30, v - cv + .34) - .11) * rx), "#f2f6ff", .2)
        how = f["eyes"]
        if how in SHAPES:
            pt.lay(edge((np.hypot(u, v) - 1.3) * rx, .012), lid, 0.0)
            pt.lay(edge((line2(u * s, v, SHAPES[how]) - .09) * rx), "#2a2a36", 0.0)
        else:
            blink = max(f["blink"], .5 if how == "half" else 0)
            if blink > 0:
                d = (1 - 2 * blink) - v - .22 * u * u
                pt.lay(edge(d * rz), lid, 0.0)
                pt.lay(edge(np.abs(d * rz) - .010), "#2a2a36", 0.0)
        return pt.c
    m.add("head", lambda P: ellipsoid(P, (0, ry * .5, 0), (rx, ry, rz), E), paint, k=.006, soft=.002, over=True)



def pose(m, p=None):
    p = p or {}
    g = p.get
    x, y, z, yaw, pitch, roll = g("root", (0, 0, 0, 0, 0, 0))
    cy, cu, cr = g("chest", (0, 0, 0))
    ny, nu, nr = g("neck", (0, 0, 0))
    hy, hu, ht = g("head", (0, 0, 0))
    jaw = g("jaw", None)
    if jaw is None:
        jaw = .55 if g("mouth", "shut") == "open" else 0.0
    ty, tu = g("tail", (0, 0))
    t2y, t2u = g("tail2", (0, 0))
    local = {"chest": R3(cy, -cu, cr), "neck": R3(ny, -nu, nr), "head": R3(hy, -hu, ht), "jaw": R3(pitch=(jaw - 1.16) * OPEN),
             "tail1": R3(ty, tu, 0), "tail2": R3(t2y, t2u, 0)}
    for s in (-1, 1):
        out, back = g("ears", {}).get(s, (0, 0))
        local[f"ear{s}"] = R3(pitch=back, roll=-s * out)
    Rr = R3(yaw, pitch, roll)
    c = (m.CC + m.RC) / 2  # it turns about the middle of its body
    G = m.fk(local, (Rr, np.array([x, y, z]) + c - Rr @ c))
    feet, free = g("feet", {}), g("free", ())
    for key in LEGS:
        gk, s = key
        S, E, Wp, L1, L2 = m.legs[key]
        n1, n2, n3 = f"{gk}u{s}", f"{gk}l{s}", f"{gk}p{s}"
        par = m.bones[n1][0]
        Rp, tp = G[par]
        Sw = Rp @ S + tp
        dx, dy, dz, toe = feet.get(key, (0, 0, 0, 0))
        T = (Rp @ Wp + tp if key in free else Wp) + np.array([dx, dy, dz])
        pole = Rr @ np.array([0, 1.0 if gk == "f" else -1.0, .15])  # elbows point back, knees forward
        El, T = reach(Sw, T, L1, L2, pole)
        Ru = between(E - S, El - Sw) if key not in free else between(Rp @ (E - S), El - Sw) @ Rp
        Rl = between(Wp - E, T - El) if key not in free else between(Rp @ (Wp - E), T - El) @ Rp
        if key not in free:  # keep the leg's own facing with the body's turn
            Ry = R3(yaw=yaw)
            Ru, Rl = between(Ry @ (E - S), El - Sw) @ Ry, between(Ry @ (Wp - E), T - El) @ Ry
        Rt = (Rp if key in free else R3(yaw=yaw)) @ R3(pitch=toe)
        m.rehang(G, n1, Ru, (n2, n3))
        m.rehang(G, n2, Rl, (n3,))
        m.rehang(G, n3, Rt)
    m.face.update(look=g("look", (0, 0)), blink=g("blink", 0), eyes=g("eyes", "open"), mouth=g("mouth", "shut"), jawv=jaw)
    V, A = m.skin(G)
    m.G = G
    m.dz = 0.0
    if g("ground", True):
        m.dz = float(m.floor - V[:, 2].min())
        V[:, 2] += m.dz
    return V, A
