"""Tickcub and Hourbear, clock bears, on the four-legged rig of quad.py (same bones and pose keys): a round honey-brown
cub with a little brass pocket-watch face on its chest, and the big bear it grows into, whose clock has a brass bell on
top. Plush fur; the clock is brass and glass.

quad.py: four-legged critters on one rig. First: Kelpup (a puppy made of tangled seaweed) and Kelphound (the tall
hound it grows into, with a flowing kelp mane). Wet seaweed all over: glossy strands wrapped round the body, ruffled
kelp blades for ears and tail, little float bulbs, a shell.

Rig: hips (root) - chest - neck - head - jaw, ears; hips - tail1 - tail2; four legs of upper, lower and paw. The mouth is
sculpted open and closed by the pose, so it can really open (bark, bite, hold a fishing rod). Feet are placed by a
two-bone reach: each paw goes to its resting spot on the ground plus an offset, so planted feet stay planted while the
body moves over them.
pose(m, p) keys: root (x, y, z, yaw, pitch, roll); chest (yaw, up, roll); neck (yaw, up, roll); head (yaw, up, tilt);
  jaw 0 shut .. 1 wide; ears {s: (out, back)}; tail (yaw, up), tail2 (yaw, up);
  feet {("f"|"h", s): (dx, dy, dz, toe pitch)} from each paw's resting spot; free {leg key}: that paw hangs from the body
  instead (dx.. are then from where the body carries it); ground; look, blink, eyes, mouth."""
import math
import numpy as np
from model import *
from seal import _eye, joint, R3, hsh, SHAPES

PINK = "#f2a0ae"
KELP, DARK, LIGHT, PALE = "#c98f52", "#9a6532", "#dcab72", "#f6e6c8"  # honey-brown coat, shade, light, cream muzzle and belly
BRASS, BRASS2, DIAL, HAND = "#d9a93c", "#a8791f", "#fbf4dc", "#3a2f2a"
HOOF = "#6b4526"  # paws
INNER = "#f0bfc4"
KINDS = {
    # up: how far the body is lifted on longer legs; long: body length; head, muzzle sizes; mane; drawn size
    "tickcub": dict(up=0.0, long=.30, head=1.22, muz=.60, thin=1.12, mane=False, neck=.0, ear=1.0, tail=.10, scale=1.08, fur={"length": .036, "count": 16000, "kids": 16}),
    "hourbear": dict(up=.30, long=.62, head=.80, muz=1.25, thin=1.22, mane=True, neck=.04, ear=.8, tail=.12, scale=.98, fur={"length": .030, "count": 16000, "kids": 14}),
}
GAIT = "bear"
OPEN = .50  # how far the mouth is open as sculpted
LEGS = [(g, s) for g in "fh" for s in (-1, 1)]


def strands(pt, a, along, n=9.0, amt=1.0):
    """Soft dapples, like fog drifting over the coat."""
    w = np.sin(a * 2.0 + 3.0 * np.sin(along * 5.0)) * np.sin(along * 7.0 + a)
    pt.lay(amt * .30 * np.clip(w, 0, 1), LIGHT)
    pt.lay(amt * .22 * np.clip(-w - .3, 0, 1), DARK)
    return pt


def build(kind="tickcub", cache=None):
    global KELP, DARK, LIGHT
    K = KINDS[kind]
    # the grown bear is a dark, shaggy grizzly: deep brown, heavy shoulders, a cream ruff, and a wind-up key in its back
    KELP, DARK, LIGHT = ("#8a5631", "#5a361c", "#a9753f") if K["mane"] else ("#c98f52", "#9a6532", "#dcab72")
    m = Model(kind)
    m.kind, m.K = kind, K
    I = Frame()
    up, L, hs, th = K["up"], K["long"], K["head"], K["thin"]
    fr = 1.30 if K["mane"] else 1.0  # the grown bear is all shoulders
    CC, CR = np.array([0, 0, .52 + up + (.06 if K["mane"] else 0)]), np.array([.29, .31, .28]) * [th * fr, 1, th * fr]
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
    A("head", lambda P: ellipsoid(P, nose, np.array([.046, .034, .032]) * hs, I), flat("#4a342c", .55), k=.012, soft=.002, over=True)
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
        er = HC + np.array([s * HR[0] * .66, .06 * hs, HR[2] * .70])
        e1, e2 = er + np.array([s * .05, .0, .07]) * hs, er + np.array([s * .08, .0, .12]) * hs
        B(f"ear{s}", "head", er)
        A(f"ear{s}", lambda P, pts=(er, e1, e2): tube(P, pts, [.10 * hs, .115 * hs, .085 * hs], .03, (1, .5, 1)), ear_paint(er, e2, s), k=.05)
        m.ears[s] = (er, e2)
    # a round bear tail
    A("tail1", lambda P: ellipsoid(P, tail0 + np.array([0, .02, .02]), (.075, .07, .075), I), flat(KELP, 0.0), k=.06)
    A("tail2", lambda P: ellipsoid(P, tail1, (.05, .05, .05), I), flat(KELP, 0.0), k=.05)
    m.horn_top = float(HC[2] + HR[2] + .2)
    # the clock: a brass pocket watch on the chest, facing forward
    cr = .165 * (1.0 if K["mane"] else .92)
    cc = CC + np.array([0, -CR[1] * 1.0 - .02, -.03])
    m.sc.short.append((cc, .24))
    cn = np.array([0, -1.0, 0.0])

    def clock_paint(P):
        q = P - cc
        rho = np.hypot(q[:, 0], q[:, 2]) / cr
        ang = np.arctan2(q[:, 0], q[:, 2])
        pt = Paint(len(P), BRASS, .75)
        pt.lay(.5 * (np.sin(ang * 20) > 0) * (rho > .86), BRASS2, .75)
        face = edge((rho - .80) * cr, .008) * (q[:, 1] < .01)
        pt.lay(face, DIAL, .9)
        pt.lay(face * (rho > .60) * (rho < .74) * (np.abs(np.sin(ang * 6)) < .16), HAND, .9)  # twelve ticks
        for a0, ln, w in ((.9, .50, .055), (-2.2, .36, .07)):  # ten past ten, near enough: the two hands
            u, v = q[:, 0] * math.sin(a0) + q[:, 2] * math.cos(a0), q[:, 0] * math.cos(a0) - q[:, 2] * math.sin(a0)
            pt.lay(face * (u > -.04 * cr) * (u < ln * cr) * (np.abs(v) < w * cr * .5), HAND, .9)
        pt.lay(face * (rho < .09), BRASS2, .8)
        return pt.c
    A("chest", lambda P: ellipsoid(P, cc, (cr, .055, cr), I), clock_paint, k=.008, soft=.002)
    A("chest", lambda P: ellipsoid(P, cc + np.array([0, .0, cr + .025]), (.035, .03, .04), I), flat(BRASS, .75), k=.01)  # the winder
    if K["mane"]:
        A("chest", lambda P: ellipsoid(P, CC + np.array([0, .06, CR[2] * .78]), (.30 * th, .30, .24), I), body_paint, k=.14)  # the great shoulder hump
        for j in range(7):  # a shaggy dark mane down the back of the neck, and cheek tufts
            c = HC + np.array([0, .16 + .075 * j, HR[2] * .55 - .045 * j])
            A("neck" if j > 1 else "head", lambda P, c=c: ellipsoid(P, c, (.17 - .008 * j, .10, .12), I), flat(DARK, 0.0), k=.06)
        kb = np.array([0, CC[1] + L * .55, (CC[2] + CR[2] + RC[2] + RR[2]) / 2 - .02])  # the wind-up key
        A("hips", lambda P: cone(P, kb, kb + [0, 0, .20], .035, .03), flat(BRASS2, .75), k=.01)
        for s in (-1, 1):
            A("hips", lambda P, c=kb + np.array([s * .105, 0, .30]): np.maximum(ellipsoid(P, c, (.115, .034, .105), I), -ellipsoid(P, c, (.055, .1, .05), I)), flat(BRASS, .8), k=.008, soft=.002)
        m.horn_top = float(kb[2] + .45)
        for s in (-1, 1):
            A("chest", lambda P, c=cc + np.array([s * cr * .62, .0, cr * .86]): ellipsoid(P, c, (.058, .045, .05), I), flat(BRASS, .8), k=.008)
    # legs
    m.legs = {}
    lw = (.5 + .5 * th) * 1.22

    def leg_paint(c):
        def paint(P):
            pt = Paint(len(P), KELP, 0.0)
            pt.lay(np.clip((.30 - P[:, 2]) / .2, 0, 1) * .7, DARK)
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
        pc = Wp + np.array([0, -.045, -.010])  # a big soft paw
        A(n3, lambda P, pc=pc: ellipsoid(P, pc, np.array([.098, .125, .068]) * [lw, 1, 1], I), flat(HOOF, 0.0), k=.035)
        m.legs[(g, s)] = (S, E, Wp, float(np.linalg.norm(E - S)), float(np.linalg.norm(Wp - E)))
    lo = np.array([-.80, HC[1] - HR[1] - MR[1] * 2 - .30, -.03])
    hi = np.array([.85, tail2[1] + .30, max(m.horn_top + .14, HC[2] + HR[2] + .2, tail2[2] + .2)])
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
