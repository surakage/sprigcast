"""Dandelet, Puffpaw and Galefluff on the four-legged rig of quad.py (same bones and pose keys): one dandelion pup
growing up. Dandelet is a golden pup whose tail is a dandelion clock on a green stem; Puffpaw has grown seed tufts on its
ear tips and a soft white ruff; Galefluff is wrapped in seed fluff: a great ruff, a cloud of a tail, fluff at its heels."""
import math
import numpy as np
from model import *
from seal import _eye, joint, R3, hsh, SHAPES

PINK = "#f2a0ae"
KELP, DARK, LIGHT, PALE = "#f0b548", "#d08f2c", "#f8cf6e", "#fff6e2"  # dandelion-gold coat, shade, light, cream
FLUFF, STEM, STEM2, SEED = "#fdfdf8", "#7fc14e", "#4f9438", "#b98a4a"
INNER = "#f0bfc4"
KINDS = {
    # up: how far the body is lifted on longer legs; long: body length; head, muzzle sizes; mane; drawn size
    "dandelet": dict(up=0.0, long=.30, head=1.22, muz=.60, thin=1.0, mane=False, ruff=0.0, neck=.0, ear=.62, tail=.52, puff=.17, tuft=0.0, flower=1, scale=1.10, fur={"length": .034, "count": 17000, "kids": 16}),
    "puffpaw": dict(up=.10, long=.40, head=1.10, muz=.78, thin=1.06, mane=True, ruff=.75, neck=.06, ear=.74, tail=.66, puff=.27, tuft=.075, paws=1.55, scale=1.02, fur={"length": .036, "count": 17000, "kids": 16}),
    "galefluff": dict(up=.36, long=.60, head=.90, muz=1.05, thin=.88, mane=True, ruff=1.0, neck=.24, ear=1.05, tail=.84, puff=.25, tuft=.080, brush=1, scale=.98, fur={"length": .046, "count": 18000, "kids": 16}),
}
GAIT = "pup"
OPEN = .50  # how far the mouth is open as sculpted
LEGS = [(g, s) for g in "fh" for s in (-1, 1)]


def strands(pt, a, along, n=9.0, amt=1.0):
    """A plain golden coat, a little lighter along the back."""
    pt.lay(amt * .35 * np.clip((np.sin(a) - .55) / .35, 0, 1), LIGHT)
    return pt


def build(kind="dandelet", cache=None):
    K = KINDS[kind]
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
    A("head", lambda P: ellipsoid(P, nose, np.array([.046, .034, .032]) * hs, I), flat("#3a2a22", .6), k=.012, soft=.002, over=True)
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
    tf = K["tuft"]
    for s in (-1, 1):  # pointed ears, standing up and a little out
        er = HC + np.array([s * HR[0] * .58, .06 * hs, HR[2] * .66])
        e1, e2 = er + np.array([s * .07, .02, .20]) * el, er + np.array([s * .13, .04, .43]) * el
        B(f"ear{s}", "head", er)
        A(f"ear{s}", lambda P, pts=(er, e1, e2): tube(P, pts, [.125, .100, .030], .03, (1, .45, 1)), ear_paint(er, e2, s), k=.05)
        if tf:  # a seed tuft on the tip
            A(f"ear{s}", lambda P, c=e2 + np.array([s * .01, 0, .03]): ellipsoid(P, c, (tf, tf, tf), I), flat(FLUFF, 0.0), k=.03)
        m.ears[s] = (er, e2)
    m.horn_top = float(e2[2] + tf * 2 + .05)
    # the tail: a green stem that ends in a dandelion clock; on the grown ones the stem is hidden in fluff
    pf, rf = K["puff"], K["ruff"]
    tip = tail2 + (tail2 - tail1) / np.linalg.norm(tail2 - tail1) * pf * .55

    def stem_paint(P):
        t = np.clip((P[:, 2] - tail0[2]) / max(tail2[2] - tail0[2], 1e-3), 0, 1)
        return Paint(len(P), KELP, 0.0).lay(np.clip((t - .10) / .16, 0, 1), STEM, .16).c
    A("tail1", lambda P: cone(P, tail0 - np.array([0, .10, .04]), tail1, .070, .040), stem_paint, k=.07)
    A("tail2", lambda P: cone(P, tail1, tail2, .040, .034), flat(STEM, .16), k=.03)
    for j in range(5):  # the little green cup under the clock
        a = j * math.tau / 5
        A("tail2", lambda P, c=tail2 + np.array([.05 * math.cos(a), .05 * math.sin(a), -.01]): ellipsoid(P, c, (.035, .035, .05), I), flat(STEM2, .16), k=.02)

    def clock_paint(P):
        q = P - tip
        r = np.linalg.norm(q, axis=1)
        d = q / np.maximum(r, 1e-6)[:, None]
        n = np.sin(d[:, 0] * 9 + 1) * np.sin(d[:, 1] * 9 + 2) * np.sin(d[:, 2] * 9)  # the seeds show through as small warm flecks
        if K.get("flower"):  # Dandelet's is still in flower: yellow petals, a deeper heart
            return Paint(len(P), "#ffd43a", .10).lay(np.clip((n - .2) / .3, 0, 1) * .6, "#f5a81e", .10).lay(np.clip((.5 - r / pf) / .3, 0, 1), "#e8901a", .10).c
        return Paint(len(P), FLUFF, 0.0).lay(np.clip((n - .55) / .2, 0, 1) * .55, "#e9dcc0").c
    A("tail2", lambda P: ellipsoid(P, tip, (pf, pf, pf), I), clock_paint, k=.02)
    for j in range(16):  # the clock is not a plain ball: seed heads stand out all round it
        v = np.array([math.sin(j * 2.4) * math.sqrt(1 - ((j + .5) / 8 - 1) ** 2), math.cos(j * 2.4) * math.sqrt(1 - ((j + .5) / 8 - 1) ** 2), (j + .5) / 8 - 1])
        if K.get("flower"):  # petals: flat tongues standing out all round
            A("tail2", lambda P, c=tip + v * pf * .80, v=v: ellipsoid(P, c + v * pf * .30, (pf * .26, pf * .26, pf * .26), I), clock_paint, k=.012, soft=.003)
        else:
            A("tail2", lambda P, c=tip + v * pf * .97: ellipsoid(P, c, (pf * .17, pf * .17, pf * .17), I), clock_paint, k=.03)
    m.back = float(tip[1] + pf)
    if K.get("brush"):  # grown: the stem is hidden in one long brush of fluff that swells into the clock
        pts = [tail0 + (tail2 - tail0) * t + np.array([0, .02, 0]) for t in (.05, .40, .75)] + [tip]
        rads = [.075 + .02 * rf, .105 + .05 * rf, .135 + .07 * rf, pf * (.95 + .12 * rf)]
        A(lambda P: {"tail1": np.clip(1 - (P[:, 2] - tail1[2] + .10) / .2, 0, 1), "tail2": np.clip((P[:, 2] - tail1[2] + .10) / .2, 0, 1)}, lambda P: tube(P, pts, rads, .10), clock_paint, k=.05)
        m.back = max(m.back, float(tip[1] + pf * 1.2))
    m.horn_top = max(m.horn_top, float(tip[2] + pf))
    if K["mane"]:  # the ruff: a soft collar of seed fluff, fullest on the chest
        n = 9
        for j in range(n):
            a = (j - (n - 1) / 2) / ((n - 1) / 2) * (2.0 if rf < 1 else 2.7)
            c = N0 + np.array([(.17 + .03 * rf) * math.sin(a), -.03 - .09 * math.cos(a), -.07 - .06 * math.cos(a)])
            r = .085 + .045 * rf + .02 * math.cos(a)
            A("chest" if abs(a) < 1.6 else "neck", lambda P, c=c, r=r: ellipsoid(P, c, (r, r * .9, r * 1.1), I), flat(FLUFF, 0.0), k=.12)
    if rf >= 1:  # Galefluff: a drift of fluff all down its back, and soft cheek tufts
        for j, t in enumerate(np.linspace(0, 1, 6)):
            c = N0 + np.array([0, .10, .10]) + (tail0 - N0 - np.array([0, .16, .0])) * t + np.array([0, 0, .07 + .03 * math.sin(j * 2.1)])
            r = .125 + .02 * math.sin(j * 1.7)
            A("chest" if t < .5 else "hips", lambda P, c=c, r=r: ellipsoid(P, c, (r * 1.15, r * 1.25, r), I), flat(FLUFF, 0.0), k=.10)
        for s in (-1, 1):
            c = HC + np.array([s * HR[0] * .86, .02, -HR[2] * .42])
            A("head", lambda P, c=c: ellipsoid(P, c, (.10, .09, .09), I), flat(FLUFF, 0.0), k=.08)
    # legs
    m.legs = {}
    lw = (.5 + .5 * th) * (1.12 if K["up"] else 1.0)

    def leg_paint(c):
        def paint(P):
            pt = Paint(len(P), KELP, 0.0)
            pt.lay(np.clip((.24 - P[:, 2]) / .10, 0, 1), PALE)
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
            ra = (.125 * lw, .088 * lw, .070 * lw)
        par = "chest" if g == "f" else "hips"
        n1, n2, n3 = f"{g}u{s}", f"{g}l{s}", f"{g}p{s}"
        B(n1, par, S)
        B(n2, n1, E)
        B(n3, n2, Wp)
        lp = leg_paint(S)
        A(n1, lambda P, S=S, E=E, ra=ra: cone(P, S, E, ra[0], ra[1]), lp, k=joint(S, .10, .15, .03))
        A(n2, lambda P, E=E, Wp=Wp, ra=ra: cone(P, E, Wp, ra[1], ra[2]), lp, k=.05)
        pc = Wp + np.array([0, -.052, -.012])
        A(n3, lambda P, pc=pc: ellipsoid(P, pc, np.array([.084, .112, .064]) * [lw, 1, 1] * K.get('paws', 1.0) + [0, 0, .02 * (K.get('paws', 1.0) - 1)], I), flat(FLUFF if K.get('paws') else PALE, 0.0), k=.035)
        if K["ruff"] >= 1:  # seed fluff at the heels
            A(n2, lambda P, c=Wp + np.array([0, .075, .10]): ellipsoid(P, c, (.075, .085, .11), I), flat(FLUFF, 0.0), k=.05)
        m.legs[(g, s)] = (S, E, Wp, float(np.linalg.norm(E - S)), float(np.linalg.norm(Wp - E)))
    lo = np.array([-.80, HC[1] - HR[1] - MR[1] * 2 - .30, -.03])
    hi = np.array([.85, m.back + .12, max(m.horn_top + .16, HC[2] + HR[2] + .2, tail2[2] + .2)])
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
