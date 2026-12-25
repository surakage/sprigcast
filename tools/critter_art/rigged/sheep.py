"""Drizzlet (70), Stormpuff (71) and Tempestram (72): a lamb made of raincloud fluff, the thundercloud sheep it grows
into, and the storm ram with curled, lightning-striped horns. One critter growing up: the same slate face with pink
cheeks, the same sideways ears and wool cap; the cloud wool darkens from white to storm grey, horn buds become full
curls, and lightning marks appear on the flank.

On the four-legged rig of quad.py (same bones and pose keys, so quad_film's machinery plays it): the wool is a cloud of
soft round puffs with short fuzz on top; legs end in small dark hooves."""
import math
import numpy as np
from model import *
from seal import _eye, joint, R3, hsh, SHAPES
from quad import pose, OPEN, LEGS  # noqa: F401  (the rig's own pose)

PINK = "#f2a0ae"
BOLT, HORN, HORN2 = "#ffd23f", "#f6e7c4", "#d9b46a"
KINDS = {
    "drizzlet": dict(up=0.0, long=.30, head=1.20, muz=.50, thin=1.0, neck=.0, ear=.85, tail=.22, scale=1.20, wool="#f1f5ff", shade="#b4c2e2", face="#5d6b86", pale="#8492ad", leg="#7a88a4",
                     horn=0.0, bolts=0, puff=1.0, fur={"length": .030, "count": 16000, "kids": 16}),
    "stormpuff": dict(up=.24, long=.50, head=.88, muz=.95, thin=.90, neck=.20, ear=1.25, tail=.24, scale=.98, tower=1, droop=1.0, wool="#a9b0c4", shade="#6c7590", face="#525c78", pale="#7a86a2", leg="#646f8b",
                      horn=.28, bolts=1, puff=1.0, fur={"length": .028, "count": 16000, "kids": 16}),
    "tempestram": dict(up=.20, long=.62, head=.98, muz=.80, thin=1.0, neck=.04, ear=.70, tail=.30, scale=.92, mane=1, chest=1.22, rump=.84, beard=1, bolt_tail=1, cuffs=1, wool="#8892b0", shade="#525b78", face="#454c63", pale="#6a7592", leg="#555e78",
                       horn=1.0, bolts=2, puff=1.0, fur={"length": .028, "count": 16000, "kids": 16}),
}
GAIT = "ram"


def _dirs(n, seed=0.0):
    """n directions spread evenly over a ball."""
    out = []
    for i in range(n):
        z = 1 - 2 * (i + .5) / n
        r = math.sqrt(max(0.0, 1 - z * z))
        a = i * 2.39996 + seed
        out.append(np.array([r * math.cos(a), r * math.sin(a), z]))
    return out


def _onto(f, c, d, hi=1.6):
    """Where the ray from c along d leaves the shape f."""
    lo = 0.0
    for _ in range(22):
        k = (lo + hi) / 2
        if f(np.asarray([c + d * k], F))[0] < 0:
            lo = k
        else:
            hi = k
    return c + d * lo


def build(kind="drizzlet", cache=None):
    K = KINDS[kind]
    m = Model(kind)
    m.kind, m.K = kind, K
    I = Frame()
    up, L, hs, th = K["up"], K["long"], K["head"], K["thin"]
    WOOL, SHADE, FACE, PALE, LEG = K["wool"], K["shade"], K["face"], K["pale"], K["leg"]
    CC, CR = np.array([0, 0, .54 + up + .04 * (K.get("chest", 1) - 1) / .22]), np.array([.31, .32, .30]) * [th, 1, th] * K.get("chest", 1)
    RC, RR = np.array([0, L, .53 + up - .03 * (1 - K.get("rump", 1)) / .16]), np.array([.30, .30, .29]) * [th, 1, th] * K.get("rump", 1)
    HR = np.array([.40, .36, .37]) * hs
    N0 = CC + np.array([0, -.16, .14])
    HC = N0 + np.array([0, -.21 - .10 * K["neck"], .30 * hs + K["neck"]])
    m.HC, m.CC, m.RC = HC, CC, RC
    B, A = m.bone, m.add
    B("hips", None, RC)
    B("chest", "hips", (CC + RC) / 2)
    B("neck", "chest", N0)
    B("head", "neck", HC + np.array([0, .10, -.20]) * hs)
    jp = HC + np.array([0, -.16, -.17]) * hs  # the jaw's hinge
    B("jaw", "head", jp)
    tail0 = RC + np.array([0, RR[1] * .86, .10])
    tl = K["tail"]
    tail1, tail2 = tail0 + np.array([0, .45, .30]) * tl, tail0 + np.array([0, .62, .70]) * tl
    B("tail1", "hips", tail0)
    B("tail2", "tail1", tail1)
    hb = Ball(I, HC, HR)
    f = m.face
    f.update(look=(0, 0), blink=0, eyes="open", mouth="shut")
    mid = (CC + RC) / 2

    def bolt(y, z, c, k):
        pts = [(c[0] + k * a, c[1] + k * b) for a, b in ((-.03, .15), (.07, .01), (.005, .02), (.04, -.15), (-.07, -.01), (-.005, -.02), (-.03, .15))]
        inside = np.zeros(len(y), bool)  # even-odd fill of the zigzag
        for (ax, ay), (bx, by) in zip(pts[:-1], pts[1:]):
            cross = ((ay > z) != (by > z)) & (y < (bx - ax) * (z - ay) / (by - ay + 1e-12) + ax)
            inside ^= cross
        return np.where(inside, -1.0, 1.0) * line2(y, z, pts)

    def wool_paint(P):
        pt = Paint(len(P), WOOL, 0.0)
        pt.lay(np.clip((mid[2] - .06 - P[:, 2]) / .30, 0, 1) * .85, SHADE)  # heavier with rain underneath
        pt.lay(.16 * np.clip(hsh(P, 9.0), 0, 1), SHADE)
        if K.get("mane"):  # the ram's hindquarters are shorn short and dark
            pt.lay(np.clip((P[:, 1] - (mid[1] + .04)) / .08, 0, 1) * np.clip((mid[2] + .20 - P[:, 2]) / .08, 0, 1) * .9, LEG)
        for j in range(K["bolts"]):
            c = (CC[1] + L * (.30 + .50 * j) - .02, mid[2] + .06 - .10 * j)
            pt.lay(edge(bolt(P[:, 1], P[:, 2], c, 1.0 - .12 * j), .008) * (np.abs(P[:, 0]) > .12), BOLT, .02)
        return pt.c

    smile = curve2([(-.085 * hs, -.118 * hs), (-.050 * hs, -.150 * hs), (0, -.160 * hs), (.050 * hs, -.150 * hs), (.085 * hs, -.118 * hs)])

    def head_paint(P):
        a, b = hb.ab(P)
        x = np.abs(a)
        pt = Paint(len(P), FACE, 0.0)
        pt.lay(edge(ell2(x, b, .215 * hs, .035 * hs, .175 * hs, .185 * hs), .05) * .55, PALE)  # a soft paler ring round each eye
        pt.lay(edge(smin(ell2(a, b, 0, -.25 * hs, .20 * hs, .13 * hs), ell2(a, b, 0, -.12 * hs, .11 * hs, .10 * hs), .06), .04) * .75, PALE)  # the muzzle
        for s in (-1, 1):
            pt.lay(edge(ell2(a, b, s * .30 * hs, -.14 * hs, .078 * hs, .050 * hs), .03) * .85, PINK)
        if f["mouth"] != "open":
            pt.lay(edge(line2(a, b, smile) - .0085 * hs, .004), "#2b3044")  # a small smile
        return pt.c

    def body_w(P):
        t = np.clip((P[:, 1] - CC[1]) / max(L, 1e-3), 0, 1)
        t = t * t * (3 - 2 * t)
        return {"chest": 1 - t, "hips": t}
    core = lambda P: smin(ellipsoid(P, CC, CR, I), ellipsoid(P, RC, RR, I), .24)
    A(body_w, core, wool_paint)
    # the cloud: round puffs all over the body, bigger along the back
    puffs = []
    n = 40 + int(26 * L / .30)
    for j, d in enumerate(_dirs(n, .7)):
        d = d * [1, 1 + L * 1.2, 1]
        d /= np.linalg.norm(d)
        if d[2] < -.72 or (d[1] < -.80 and d[2] < .2):  # not under the belly, not where the neck joins
            continue
        if K.get("mane") and d[1] > .12 and d[2] < .80:  # the ram wears its cloud as a mane and along its spine only
            continue
        c = _onto(core, mid, d)
        r = (.105 + .030 * math.sin(j * 5.1) + .030 * max(0.0, d[2])) * K["puff"]
        puffs.append((c - d * r * .30, r))

    if K.get("mane"):  # a thick ruff round the neck and chest
        for a in range(9):
            an = a / 9 * math.tau
            puffs.append((CC + np.array([.30 * math.cos(an) * th, -.20, .06 + .32 * math.sin(an)]), .155))
    if K.get("tower"):  # a thunderhead piled high on its back, flat on top like an anvil
        top = mid[2] + CR[2]
        for dx, dy, dz, r in ((0, -.12, .10, .21), (0, .14, .12, .22), (-.15, .0, .06, .18), (.15, .0, .06, .18), (0, .02, .32, .21), (-.11, .08, .46, .16), (.11, -.04, .46, .16),
                              (0, -.16, .50, .15), (0, .20, .52, .15), (-.20, .02, .56, .12), (.20, .02, .56, .12)):
            puffs.append((np.array([dx, mid[1] + dy, top + dz]), r))

    def cloud(P, puffs=puffs):
        d = None
        for c, r in puffs:
            e = np.linalg.norm(P - c, axis=1) - r
            d = e if d is None else smin(d, e, .035)
        return d
    A(body_w, cloud, wool_paint, k=.03)
    # a woolly bib under the chin and down the chest
    for j, (dx, dy, dz, r) in enumerate(((0, -.27, -.02, .14), (-.13, -.22, .04, .12), (.13, -.22, .04, .12), (0, -.20, .16, .12))):
        A("chest", lambda P, c=CC + np.array([dx, dy, dz]) * [th, 1, 1], r=r: np.linalg.norm(P - c, axis=1) - r, wool_paint, k=.04)
    nr = .16 * (hs * .5 + .5)
    A("neck", lambda P: cone(P, N0 + np.array([0, .04, -.06]), HC + np.array([0, .10, -.14]) * hs, nr * 1.25, nr), wool_paint, k=.14)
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
        pt.lay(edge(P[:, 2] - (MC[2] - MR[2] * .86), .008) * np.clip((P[:, 1] - (MC[1] - MR[1] * .35)) / .03, 0, 1) * np.clip((MR[0] * .50 - np.abs(P[:, 0])) / .02, 0, 1), inside, 0.0)
        return pt.c
    A("head", lambda P: ellipsoid(P, MC, MR, I), muzzle_paint, k=.07)
    nose = MC + np.array([0, -MR[1] * .93, MR[2] * .40])
    A("head", lambda P: ellipsoid(P, nose, np.array([.050, .034, .030]) * hs, I), flat("#e58fa2", .5), k=.012, soft=.002, over=True)
    J = Frame(jp, rot(pitch=OPEN))
    jl = (MC[1] - jp[1]) * .96
    jc, jr = np.array([0, jl * .60, -.040 * hs]), np.array([.105 * hs, abs(jl) * .56, .044 * hs])

    def jaw_paint(P):
        q = J.local(P) - jc
        pt = Paint(len(P), PALE, 0.0)
        pt.lay(edge(-(q[:, 2] - jr[2] * .15), .012) * np.clip((q[:, 1] + jr[1] * .66) / .03, 0, 1) * np.clip((jr[0] * .70 - np.abs(q[:, 0])) / .02, 0, 1), inside, 0.0)
        pt.lay(edge(ell2(q[:, 0], q[:, 1], 0, -jr[1] * .10, jr[0] * .50, jr[1] * .50) + np.clip(-q[:, 2] * 40, 0, 1), .01), tongue, .2)
        return pt.c
    A("jaw", lambda P: ellipsoid(P, jc, jr, J), jaw_paint, k=.035)
    m.jaw_tip = J.to_world(jc + np.array([0, -jr[1] * .7, jr[2]]))
    m.mouth_at = (MC + np.array([0, -MR[1] * .55, -MR[2]]))
    m.sc.short.append((MC, .22))
    m.sc.short.append((HC + np.array([0, -HR[1] * .7, 0]), .30 * hs))
    for s in (-1, 1):
        _eye(m, hb, s, .215 * hs, .035 * hs, .110 * hs, .134 * hs, FACE)
    # the wool cap: a few puffs on the crown and down the back of the head
    for j, (dx, dy, dz, r) in enumerate(((0, .00, .98, .15), (-.16, .03, .88, .125), (.16, .03, .88, .125), (0, .22, .78, .15), (-.15, .26, .60, .12), (.15, .26, .60, .12), (0, -.13, .97, .105), (0, .36, .50, .14), (-.20, .30, .30, .13), (.20, .30, .30, .13), (0, .42, .16, .15), (-.17, .36, -.10, .13), (.17, .36, -.10, .13), (0, .40, -.36, .14))):
        c = HC + np.array([dx, dy, dz * HR[2]]) * [hs, hs, 1]
        A("head", lambda P, c=c, r=r * hs: np.linalg.norm(P - c, axis=1) - r, wool_paint, k=.035)
    m.ears = {}
    el = K["ear"]
    EAR = K["face"]
    for s in (-1, 1):  # soft leaf ears held out to the sides, a little low
        er = HC + np.array([s * HR[0] * .84, .05 * hs, HR[2] * .30])
        dr = K.get("droop", 0.0)
        e1, e2 = er + np.array([s * (.17 - .04 * dr), .01, -.015 - .10 * dr]) * el * hs, er + np.array([s * (.36 - .17 * dr), .03, -.09 - .30 * dr]) * el * hs
        B(f"ear{s}", "head", er)

        def ear_paint(P, er=er, e2=e2, s=s):
            d = (e2 - er) / np.linalg.norm(e2 - er)
            q = P - er
            t = (q @ d) / np.linalg.norm(e2 - er)
            side = q[:, 2] - t * (e2 - er)[2]
            pt = Paint(len(P), EAR, 0.0)
            pt.lay(np.clip((-q[:, 1] - .004) / .012, 0, 1) * np.clip(1 - np.abs(side) / (.050 * hs), 0, 1) * np.clip((t - .18) / .15, 0, 1) * np.clip((.92 - t) / .15, 0, 1), "#e9a9b8", .08)
            return pt.c
        A(f"ear{s}", lambda P, pts=(er, e1, e2): tube(P, pts, [.055 * hs, .092 * hs, .040 * hs], .03, (1, .42, 1)), ear_paint, k=.04)
        m.ears[s] = (er, e2)
        m.sc.short.append(((er + e2) / 2, .16))
    # horns: buds on the sheep, full curls striped with lightning on the ram
    if K["horn"] > 0:
        hk = K["horn"]
        for s in (-1, 1):
            base = HC + np.array([s * .235 * hs, .10 * hs, HR[2] * .80])
            R0 = .215 * hs
            turns = 1.62 * math.pi * hk
            pts, rads = [], []
            nq = max(3, int(22 * hk))
            for q in range(nq + 1):
                t = q / nq
                a = turns * t
                Rr = R0 * (1 - .40 * t)
                pts.append(base + np.array([s * (.035 + .20 * t * hk), Rr * math.sin(a) + .02 * t, Rr * math.cos(a) - R0 + .05]))
                rads.append((.098 - .072 * t) * hs * (.72 + .28 * hk))

            def horn_paint(P, pts=pts):
                t = along(P, pts)
                pt = Paint(len(P), HORN, .30)
                pt.lay(.55 * np.clip(t * 1.2, 0, 1), HORN2)
                ridge = np.abs(((t * (15 * hk + 2)) % 1) - .5)
                pt.lay(edge(ridge - .13, .05) * .95, BOLT if hk > .5 else HORN2, .30)
                return pt.c
            A("head", lambda P, pts=pts, rads=rads: tube(P, pts, rads, .02), horn_paint, k=.02, soft=.004)
            m.sc.short.append((pts[len(pts) // 2], .20))
    if K.get("bolt_tail"):  # the ram's tail is a bolt of lightning
        z1 = [tail0 + np.array([0, -.03, -.02]), tail0 + np.array([0, .13, .10]), tail1 + np.array([0, -.06, .02])]
        z2 = [tail1 + np.array([0, -.06, .02]), tail1 + np.array([0, .12, .10]), tail2 + np.array([0, -.08, -.02]), tail2 + np.array([0, .08, .12])]
        A("tail1", lambda P: tube(P, z1, [.050, .046, .042], .0, (.55, 1, 1)), flat(BOLT, .25), k=.02)
        A("tail2", lambda P: tube(P, z2, [.042, .040, .034, .012], .0, (.55, 1, 1)), flat(BOLT, .25), k=.004)
    else:  # a small pom of cloud
        A("tail1", lambda P: ellipsoid(P, tail0 + np.array([0, .03, .02]), (.085, .085, .085), I), wool_paint, k=.06)
        A("tail2", lambda P: ellipsoid(P, tail1 + np.array([0, .0, -.02]), (.115, .115, .115), I), wool_paint, k=.07)
    if K.get("beard"):
        bp = jp + np.array([0, -.05, -.10]) * hs
        A("head", lambda P: cone(P, bp, bp + np.array([0, .02, -.17]), .075, .030), wool_paint, k=.03)
    # legs: woolly at the top, bare slate shins, a small dark hoof
    m.legs = {}
    lw = (.5 + .5 * th) * (1.10 if K["up"] else 1.0)
    HOOF = "#2b3044"

    def leg_paint(P):
        pt = Paint(len(P), LEG, 0.0)
        pt.lay(np.clip((P[:, 2] - (.26 + up * .6)) / .10, 0, 1), WOOL)
        pt.lay(np.clip((mid[2] - .06 - P[:, 2]) / .30, 0, 1) * np.clip((P[:, 2] - (.26 + up * .6)) / .10, 0, 1) * .85, SHADE)
        return pt.c
    for g, s in LEGS:
        if g == "f":
            S = CC + np.array([s * .170 * th, -.10, -.12])
            E = np.array([S[0] + s * .012, S[1] + .045, .080 + (S[2] - .080) * .52])
            Wp = np.array([S[0] + s * .012, S[1] + .0, .080])
            ra = (.110 * lw, .078 * lw, .064 * lw)
        else:
            S = RC + np.array([s * .170 * th, .0, -.10])
            E = np.array([S[0] + s * .02, S[1] - .070, .080 + (S[2] - .080) * .50])
            Wp = np.array([S[0] + s * .02, S[1] + .050, .080])
            ra = (.125 * lw, .082 * lw, .064 * lw)
        par = "chest" if g == "f" else "hips"
        n1, n2, n3 = f"{g}u{s}", f"{g}l{s}", f"{g}p{s}"
        B(n1, par, S)
        B(n2, n1, E)
        B(n3, n2, Wp)
        A(n1, lambda P, S=S, E=E, ra=ra: cone(P, S, E, ra[0], ra[1]), leg_paint, k=joint(S, .10, .15, .03))
        A(n2, lambda P, E=E, Wp=Wp, ra=ra: cone(P, E, Wp, ra[1], ra[2]), leg_paint, k=.05)
        pc = Wp + np.array([0, -.030, -.028])
        A(n3, lambda P, pc=pc: ellipsoid(P, pc, np.array([.076, .092, .056]) * [lw, 1, 1], I), flat(HOOF, .30), k=.022, soft=.004)
        if K.get("cuffs"):  # a puff of cloud round each ankle
            A(n2, lambda P, c=Wp + np.array([0, .005, .085]): np.linalg.norm(P - c, axis=1) - .090, wool_paint, k=.02)
        else:
            m.sc.short.append((Wp + np.array([0, 0, .06]), .10))
        m.legs[(g, s)] = (S, E, Wp, float(np.linalg.norm(E - S)), float(np.linalg.norm(Wp - E)))
    lo = np.array([-.95, HC[1] - HR[1] - MR[1] * 2 - .30, -.03])
    hi = np.array([.95, tail2[1] + .32, HC[2] + HR[2] + .34])
    m.box = (lo, hi)
    m.build(m.box, h=.010, cache=cache)
    m.floor = float(m.V[:, 2].min())
    m.mid_y = float((CC[1] + RC[1]) / 2)
    return m
