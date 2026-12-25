"""Seedlet, Saplimb and Oakenhart on the four-legged rig of quad.py (same bones and pose keys): one acorn deer growing
up. Seedlet is a round little fawn under an acorn cap; Saplimb is the young deer whose cap has split for two sapling
twigs; Oakenhart is the stag, each antler carrying a small oak crown with acorns hanging from it. All three keep the
acorn-brown coat, the cream fawn spots, the cream muzzle and the little acorn cap."""
import math
import numpy as np
from model import *
from seal import _eye, joint, R3, hsh, SHAPES

PINK = "#f2a0ae"
KELP, DARK, LIGHT, PALE = "#c08247", "#8f5a2b", "#d9a066", "#f8e8cc"  # acorn-brown coat, shade, light, cream
BARK, BARK2, HOOF, CAP, CAP2, LEAF, LEAF2, NUT = "#7d5733", "#5a3b20", "#4a2f1a", "#93602f", "#6b411d", "#7fc14e", "#4f9438", "#d9974e"
INNER = "#f0bfc4"
KINDS = {
    # up: how far the body is lifted on longer legs; long: body length; head, muzzle sizes; mane; drawn size
    "seedlet": dict(up=0.0, long=.26, head=1.22, muz=.55, thin=1.0, mane=False, neck=.0, ear=.50, tail=.12, cap=1.0, antler=0.0, scale=1.15, fur={"length": .026, "count": 16000, "kids": 16}),
    "saplimb": dict(up=.24, long=.40, head=1.0, muz=.80, thin=.84, mane=False, neck=.18, ear=.66, tail=.13, cap=0.0, antler=.5, leafy=1, coat=("#cf9a56", "#a87536", "#e3b877"), scale=1.0, fur={"length": .024, "count": 16000, "kids": 14}),
    "oakenhart": dict(up=.30, long=.62, head=.90, muz=1.08, thin=1.22, mane=True, neck=.26, ear=.60, tail=.14, cap=0.0, antler=1.0, moss=1, coat=("#7c5230", "#573620", "#99693f"), scale=1.0, fur={"length": .022, "count": 16000, "kids": 14}),
}
GAIT = "deer"
OPEN = .50  # how far the mouth is open as sculpted
LEGS = [(g, s) for g in "fh" for s in (-1, 1)]


def strands(pt, a, along, n=9.0, amt=1.0):
    """Fawn spots: two rows of cream dots along the back, each side of a darker line down the spine."""
    top = np.clip((np.sin(a) - .30) / .25, 0, 1)
    pt.lay(amt * .45 * np.clip((np.sin(a) - .86) / .10, 0, 1), DARK)
    row = np.cos(a)  # 0 on the spine, to each side of it
    d = np.minimum(np.hypot((np.abs(row) - .42) * .30, ((along * 6.5) % 1 - .5) / 6.5), np.hypot((np.abs(row) - .74) * .30, ((along * 6.5 + .5) % 1 - .5) / 6.5))
    pt.lay(amt * top * edge(d - .030, .012), PALE)
    return pt


def build(kind="seedlet", cache=None):
    K = KINDS[kind]
    global KELP, DARK, LIGHT
    KELP, DARK, LIGHT = K.get("coat", ("#c08247", "#8f5a2b", "#d9a066"))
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
    B, A = m.bone, m.add
    B("hips", None, RC)
    B("chest", "hips", (CC + RC) / 2)
    B("neck", "chest", N0)
    B("head", "neck", HC + np.array([0, .10, -.20]) * hs)
    jp = HC + np.array([0, -.16, -.17]) * hs  # the jaw's hinge
    B("jaw", "head", jp)
    tail0 = RC + np.array([0, RR[1] * .80, .10])
    tl = K["tail"]
    tail1, tail2 = tail0 + np.array([0, .45, .55]) * tl, tail0 + np.array([0, .62, 1.18]) * tl
    B("tail1", "hips", tail0)
    B("tail2", "tail1", tail1)
    hb = Ball(I, HC, HR)
    f = m.face
    f.update(look=(0, 0), blink=0, eyes="open", mouth="shut")

    def body_paint(P):
        pt = Paint(len(P), KELP, 0.0)
        strands(pt, np.arctan2(P[:, 2] - CC[2], P[:, 0]), P[:, 1], amt=np.clip(np.hypot(P[:, 2] - CC[2], P[:, 0]) / .16 - .25, 0, 1))
        low = np.clip((CC[2] - .10 - P[:, 2]) / .12, 0, 1) * np.clip(1 - np.abs(P[:, 0]) / .22, 0, 1)
        pt.lay(low * .85, PALE)
        return pt.c

    def head_paint(P):
        a, b = hb.ab(P)
        q = P - HC
        pt = Paint(len(P), KELP, 0.0)
        strands(pt, np.arctan2(q[:, 2], q[:, 0]), q[:, 1] * 1.3, n=8.0, amt=np.clip((q[:, 1] + .12 * hs) / (.16 * hs), 0, 1) * np.clip(np.hypot(q[:, 2], q[:, 0]) / .16 - .25, 0, 1))  # round the back of the head
        pt.lay(edge(smin(ell2(a, b, 0, -.26 * hs, .26 * hs, .16 * hs), ell2(a, b, 0, -.10 * hs, .15 * hs, .13 * hs), .06), .035), PALE)  # the pale muzzle
        for s in (-1, 1):
            pt.lay(edge(ell2(a, b, s * .30 * hs, -.13 * hs, .075 * hs, .048 * hs), .03) * .8, PINK)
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
        pt.lay(edge(P[:, 2] - (MC[2] - MR[2] * .62), .012) * np.clip((P[:, 1] - (MC[1] - MR[1] * .62)) / .03, 0, 1) * np.clip((MR[0] * .62 - np.abs(P[:, 0])) / .02, 0, 1), inside, 0.0)  # the roof of the mouth
        return pt.c
    A("head", lambda P: ellipsoid(P, MC, MR, I), muzzle_paint, k=.07)
    nose = MC + np.array([0, -MR[1] * .93, MR[2] * .42])
    A("head", lambda P: ellipsoid(P, nose, np.array([.046, .034, .032]) * hs, I), flat("#3a2418", .6), k=.012, soft=.002, over=True)
    J = Frame(jp, rot(pitch=OPEN))
    jl = (MC[1] - jp[1]) * .96
    jc, jr = np.array([0, jl * .66, -.040 * hs]), np.array([.082 * hs, abs(jl) * .50, .040 * hs])  # a small rabbit chin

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
        _eye(m, hb, s, .21 * hs, .030 * hs, .108 * hs, .130 * hs, KELP)

    def ear_paint(root, tip, s):
        d = (tip - root) / np.linalg.norm(tip - root)
        n = np.linalg.norm(tip - root)

        def paint(P):
            q = P - root
            t = (q @ d) / n
            pt = Paint(len(P), KELP, 0.0)
            inner = np.clip((-q[:, 1] - .012) / .02, 0, 1) * np.clip(1 - np.abs(q[:, 0] - (t * n * d[0])) / .055, 0, 1) * np.clip((t - .10) / .12, 0, 1) * np.clip((.90 - t) / .15, 0, 1)
            pt.lay(inner, INNER, .12)
            return pt.c
        return paint
    m.ears = {}
    el = K["ear"]
    for s in (-1, 1):  # long ears, standing a little apart
        er = HC + np.array([s * HR[0] * .80, .08 * hs, HR[2] * .42])
        e1, e2 = er + np.array([s * .22, .03, .10]) * el, er + np.array([s * .46, .06, .16]) * el
        B(f"ear{s}", "head", er)
        A(f"ear{s}", lambda P, pts=(er, e1, e2): tube(P, pts, [.060, .095, .045], .03, (1, .45, 1)), ear_paint(er, e2, s), k=.05)
        m.ears[s] = (er, e2)
    # a short tail, held up
    A("tail1", lambda P: ellipsoid(P, tail0 + np.array([0, .03, .03]), (.060, .060, .070), I), flat(KELP, 0.0), k=.06)
    A("tail2", lambda P: ellipsoid(P, tail1 + np.array([0, .0, .0]), (.055, .050, .080), I), flat(LIGHT, 0.0), k=.05)
    # the acorn cap: a scaled dome with a rim and a short stalk. It covers Seedlet's whole crown; later it sits small between the antlers
    cs = K["cap"]
    cc = HC + np.array([0, .02 * hs, HR[2] * (.50 + .42 * (1 - cs))])
    cr = np.array([HR[0] * (.80 * cs + .14), HR[1] * (.80 * cs + .14), HR[2] * (.56 * cs + .10)])

    def cap_paint(P):
        q = (P - cc) / cr
        a, th = np.arctan2(q[:, 0], q[:, 1]), np.arccos(np.clip(q[:, 2] / np.maximum(np.linalg.norm(q, axis=1), 1e-6), -1, 1))
        u, v = a * 9 / math.tau, th * 2.6
        near = .5 - np.maximum(np.abs((u + v) % 1 - .5), np.abs((u - v) % 1 - .5))
        pt = Paint(len(P), CAP, .10)
        pt.lay(np.clip((.085 - near) / .03, 0, 1) * np.clip((th - .12) / .2, 0, 1) * .9, CAP2, .10)
        return pt.c
    if cs:
        A("head", lambda P: np.maximum(ellipsoid(P, cc, cr, I), -(P[:, 2] - cc[2] + cr[2] * .05)), cap_paint, k=.012, soft=.003)
        A("head", lambda P: torus(P, tuple(cc), float(cr[0] * .97), .045 * (cs * .6 + .4) * hs, I, (1, float(cr[1] / cr[0]), .8)), flat(CAP2, .10), k=.015, soft=.003)
        st0 = cc + np.array([0, 0, cr[2] * .95])
        st1 = st0 + np.array([.03, 0, .13]) * (cs * .5 + .5) * hs
        A("head", lambda P: cone(P, st0, st1, .040 * hs * (cs * .5 + .5), .050 * hs * (cs * .5 + .5)), flat(CAP2, .10), k=.02, soft=.003)
    st0 = cc + np.array([0, 0, cr[2] * .95])
    st1 = st0 + np.array([.03, 0, .13]) * (cs * .5 + .5) * hs
    m.horn_top = float(st1[2] + .06) if cs else float(HC[2] + HR[2])

    def leaf(tag, at, to, wide, col=LEAF, k=.012):
        """A small flat leaf from `at` to `to`, with a darker midrib."""
        at, to = np.asarray(at, float), np.asarray(to, float)
        d = to - at
        n = float(np.linalg.norm(d))
        d = d / n
        side = np.cross(d, [0, 1.0, 0])
        side /= max(np.linalg.norm(side), 1e-6)
        up = np.cross(side, d)
        mid = (at + to) / 2

        def f(P):
            q = P - mid
            return (np.sqrt(((q @ d) / (n * .52)) ** 2 + ((q @ side) / wide) ** 2 + ((q @ up) / .022) ** 2) - 1) * .022

        def paint(P):
            q = P - mid
            pt = Paint(len(P), col, .18)
            pt.lay(edge(np.abs(q @ side) - .008, .006) * .8, LEAF2, .18)
            return pt.c
        A(tag, f, paint, k=k, soft=.003)
    if cs >= 1:  # Seedlet: one small leaf on the stalk
        leaf("head", st1 - [0, 0, .02], st1 + np.array([.17, -.02, .09]) * hs, .055)
        m.horn_top = float(st1[2] + .16)
    an = K["antler"]

    def bark_paint(root, tip):
        d = tip - root
        n = np.linalg.norm(d)

        def paint(P):
            t = ((P - root) @ d) / (n * n)
            pt = Paint(len(P), BARK, .09)
            pt.lay(.5 * (.5 + .5 * np.sin(t * 38 + 3 * np.sin(P[:, 0] * 40))) ** 3, BARK2, .09)
            return pt.c
        return paint

    def crown_paint(c):
        def paint(P):
            pt = Paint(len(P), LEAF, .12)
            pt.lay(np.clip((c[2] + .02 - P[:, 2]) / .20, 0, 1) * .65, LEAF2, .12)
            pt.lay(np.clip((P[:, 2] - c[2] - .04) / .16, 0, 1) * .35, "#a6dc6a", .12)
            return pt.c
        return paint
    if an:
        for s in (-1, 1):
            h0 = HC + np.array([s * HR[0] * .46, .03 * hs, HR[2] * .82])
            if an < 1:  # Saplimb: two sapling twigs, a side shoot each, a few leaves
                h1 = h0 + np.array([s * .05, .02, .20])
                h2 = h1 + np.array([s * .09, .02, .20])
                b1 = h1 + np.array([s * .15, -.02, .09])
                A("head", lambda P, pts=(h0, h1, h2): tube(P, pts, [.040, .032, .022], .02), bark_paint(h0, h2), k=.02)
                A("head", lambda P, pts=(h1, b1): cone(P, pts[0], pts[1], .024, .016), bark_paint(h1, b1), k=.012)
                leaf("head", h2, h2 + np.array([s * .05, -.02, .17]), .060)
                leaf("head", h2, h2 + np.array([s * .16, -.01, .06]), .052)
                leaf("head", b1, b1 + np.array([s * .14, -.02, .08]), .050)
                m.horn_top = max(m.horn_top, float(h2[2] + .20))
            else:  # Oakenhart: a branching antler with a small oak crown at its top and acorns hanging from it
                h1 = h0 + np.array([s * .10, .03, .15])
                h2 = h1 + np.array([s * .18, .03, .13])
                h3 = h2 + np.array([s * .06, .0, .09])
                t1, t2 = h1 + np.array([s * -.02, -.12, .13]), h2 + np.array([s * .17, -.03, .04])
                A("head", lambda P, pts=(h0, h1, h2, h3): tube(P, pts, [.052, .044, .036, .028], .02), bark_paint(h0, h3), k=.02)
                for a0, a1 in ((h1, t1), (h2, t2)):
                    A("head", lambda P, a0=a0, a1=a1: cone(P, a0, a1, .030, .014), bark_paint(a0, a1), k=.012)
                c0 = h3 + np.array([s * .03, 0, .08])
                for dx, dy, dz, r in ((0, 0, 0, .21), (.19, .02, -.04, .15), (-.20, -.02, -.03, .16), (.03, -.12, .09, .13), (-.02, .13, .08, .13), (.06, .0, .16, .13), (-.30 * s, .0, .0, .15)):
                    c = c0 + np.array([dx, dy, dz])
                    m.horn_top = max(m.horn_top, float(c[2] + r))
                    A("head", lambda P, c=c, r=r: ellipsoid(P, c, (r, r * .9, r * .82), I), crown_paint(c0), k=.05, soft=.004)
                for dx, dy in ((s * .13, -.07), (s * -.11, -.03)):  # acorns
                    a0 = c0 + np.array([dx, dy, -.13])
                    a1 = a0 + np.array([0, 0, -.10])
                    A("head", lambda P, a0=a0, a1=a1: cone(P, a0, a1, .010, .010), flat(BARK2, .09), k=.004, soft=.002)
                    A("head", lambda P, a1=a1: ellipsoid(P, a1 - [0, 0, .045], (.040, .040, .052), I), flat(NUT, .30), k=.004, soft=.002)
                    A("head", lambda P, a1=a1: np.maximum(ellipsoid(P, a1 - [0, 0, .030], (.047, .047, .040), I), -(P[:, 2] - a1[2] + .030)), flat(CAP2, .10), k=.004, soft=.002)
                m.horn_top = max(m.horn_top, float(c0[2] + .25))
    if K["mane"]:  # the stag: a cream bib on the chest
        for j in range(5):
            a = (j - 2) / 2 * 1.3
            c = N0 + np.array([.15 * math.sin(a), -.10 - .06 * math.cos(a), -.12 - .05 * math.cos(a)])
            A("chest", lambda P, c=c: ellipsoid(P, c, (.13, .12, .17), I), flat(PALE, 0.0), k=.07)
    if K.get("leafy"):  # Saplimb: a collar of young leaves, a leaf for a tail, shoots down its neck
        for j in range(7):
            a = (j - 3) / 3 * 2.3
            c = N0 + np.array([.13 * math.sin(a), -.03 - .07 * math.cos(a), -.02 - .04 * math.cos(a)])
            leaf("chest" if abs(a) < 1.5 else "neck", c, c + np.array([.20 * math.sin(a), -.06 - .10 * math.cos(a), -.13]), .060, k=.015)
        leaf("tail2", tail1, tail2 + (tail2 - tail1) * 1.6 + np.array([0, .05, .05]), .075, k=.02)
    if K.get("moss"):  # Oakenhart: moss and small leaves grown along its back, like an old oak bough
        for j, t in enumerate(np.linspace(.05, .95, 7)):
            c = N0 + np.array([0, .12, .08]) + (tail0 - N0 - np.array([0, .14, .0])) * t + np.array([.03 * math.sin(j * 2.3), 0, .03])
            r = .115 + .02 * math.sin(j * 1.7)
            A("chest" if t < .5 else "hips", lambda P, c=c, r=r: ellipsoid(P, c, (r * 1.25, r * 1.2, r * .62), I), crown_paint(c - [0, 0, .05]), k=.05, soft=.004)
        for j in range(4):
            c = N0 + np.array([0, .14, .16]) + (tail0 - N0 - np.array([0, .2, 0])) * (.12 + .25 * j)
            leaf("chest" if j < 2 else "hips", c, c + np.array([.13 * (-1) ** j, .05, .10]), .05, col="#a6dc6a", k=.012)
    # legs
    m.legs = {}
    lw = (.5 + .5 * th) * (1.12 if K["up"] else 1.0)

    def leg_paint(c):
        def paint(P):
            pt = Paint(len(P), KELP, 0.0)
            pt.lay(np.clip((.34 - P[:, 2]) / .2, 0, 1) * .85, BARK2 if K["antler"] else DARK)
            return pt.c
        return paint
    for g, s in LEGS:
        if g == "f":
            S = CC + np.array([s * .165 * th, -.10, -.10])
            E = np.array([S[0] + s * .012, S[1] + .045, .075 + (S[2] - .075) * .52])
            Wp = np.array([S[0] + s * .012, S[1] + .0, .075])
            ra = (.100 * lw, .074 * lw, .060 * lw)
        else:
            S = RC + np.array([s * .165 * th, .0, -.08])
            E = np.array([S[0] + s * .02, S[1] - .075, .075 + (S[2] - .075) * .50])
            Wp = np.array([S[0] + s * .02, S[1] + .055, .075])
            ra = (.120 * lw, .078 * lw, .060 * lw)
        par = "chest" if g == "f" else "hips"
        n1, n2, n3 = f"{g}u{s}", f"{g}l{s}", f"{g}p{s}"
        B(n1, par, S)
        B(n2, n1, E)
        B(n3, n2, Wp)
        lp = leg_paint(S)
        A(n1, lambda P, S=S, E=E, ra=ra: cone(P, S, E, ra[0], ra[1]), lp, k=joint(S, .10, .15, .03))
        A(n2, lambda P, E=E, Wp=Wp, ra=ra: cone(P, E, Wp, ra[1], ra[2]), lp, k=.05)
        pc = Wp + np.array([0, -.052, -.012])
        pc = Wp + np.array([0, -.035, -.010])  # a stone hoof
        A(n3, lambda P, pc=pc: ellipsoid(P, pc, np.array([.070, .090, .066]) * [lw, 1, 1], I), flat(HOOF, .35), k=.012)
        m.legs[(g, s)] = (S, E, Wp, float(np.linalg.norm(E - S)), float(np.linalg.norm(Wp - E)))
    lo = np.array([-1.15, HC[1] - HR[1] - MR[1] * 2 - .30, -.03])
    hi = np.array([1.15, tail2[1] + .30, max(m.horn_top + .16, HC[2] + HR[2] + .2, tail2[2] + .2)])
    m.box = (lo, hi)
    m.build(m.box, h=.010, cache=cache)
    m.floor = float(m.V[:, 2].min())
    m.mid_y = float((CC[1] + RC[1]) / 2)
    return m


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
    m.face.update(look=g("look", (0, 0)), blink=g("blink", 0), eyes=g("eyes", "open"), mouth=g("mouth", "shut"))
    V, A = m.skin(G)
    m.G = G
    m.dz = 0.0
    if g("ground", True):
        m.dz = float(m.floor - V[:, 2].min())
        V[:, 2] += m.dz
    return V, A
