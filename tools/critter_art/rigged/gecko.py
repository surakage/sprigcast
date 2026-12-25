"""Gemko and Prismander, a gem gecko and the prism salamander it grows into, on the four-legged rig of quad.py (same
bones and pose keys) but low and sprawled: legs out to the sides, a long fat tail, smooth glossy skin with soft spots,
and cut crystals growing from the forehead and along the back.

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
KELP, DARK, LIGHT, PALE = "#73d2c0", "#3fa59c", "#aeeedd", "#f6f8e2"  # skin, spots, light, belly
GEMS = [("#b48cf2", "#e3d2ff"), ("#6fb4ff", "#d2e8ff"), ("#ff9ecb", "#ffe0ee"), ("#ffd76a", "#fff3c4")]  # crystal, its bright facets
SKIN = .32  # how glossy the skin is
INNER = "#f0c2cf"
KINDS = {
    # up: how far the body is lifted on longer legs; long: body length; head, muzzle sizes; mane; drawn size
    "gemko": dict(up=-.22, long=.44, head=1.12, muz=.60, thin=1.05, mane=False, neck=.0, ear=0, tail=.85, scale=1.12, fur=None),
    "prismander": dict(up=-.10, long=.62, head=1.0, muz=.85, thin=1.14, mane=True, neck=.0, ear=0, tail=1.05, scale=1.10, fur=None),
}
GAIT = "lizard"
OPEN = .50  # how far the mouth is open as sculpted
LEGS = [(g, s) for g in "fh" for s in (-1, 1)]


def strands(pt, a, along, n=9.0, amt=1.0):
    """Soft dapples, like fog drifting over the coat."""
    w = np.sin(a * 2.0 + 3.0 * np.sin(along * 5.0)) * np.sin(along * 7.0 + a)
    pt.lay(amt * .45 * np.clip(w * 1.6, 0, 1), LIGHT)
    pt.lay(amt * .50 * np.clip(-w * 1.8 - .5, 0, 1), DARK)
    return pt


def build(kind="gemko", cache=None):
    global KELP, DARK, LIGHT
    K = KINDS[kind]
    # the grown salamander is a deeper lake blue with indigo spots: a different animal at a glance, not a bigger gecko
    KELP, DARK, LIGHT = ("#58aede", "#5566cf", "#c4ecf6") if K["mane"] else ("#73d2c0", "#3fa59c", "#aeeedd")
    m = Model(kind)
    m.kind, m.K = kind, K
    I = Frame()
    up, L, hs, th = K["up"], K["long"], K["head"], K["thin"]
    CC, CR = np.array([0, 0, .52 + up]), np.array([.29, .31, .28]) * [th, 1, th]
    RC, RR = np.array([0, L, .50 + up]), np.array([.26, .27, .25]) * [th, 1, th]
    HR = np.array([.40, .37, .36]) * hs
    N0 = CC + np.array([0, -.20, .05])
    HC = CC + np.array([0, -.30 - .20 * hs, .17])  # the head out in front, carried low
    m.HC, m.CC, m.RC = HC, CC, RC
    B, A = m.bone, m.add
    B("hips", None, RC)
    B("chest", "hips", (CC + RC) / 2)
    B("neck", "chest", N0)
    B("head", "neck", HC + np.array([0, .10, -.20]) * hs)
    jp = HC + np.array([0, -.16, -.17]) * hs  # the jaw's hinge
    B("jaw", "head", jp)
    tail0 = RC + np.array([0, RR[1] * .70, -.03])
    tl = K["tail"]
    tail1, tail2 = tail0 + np.array([0, .34, -.05]) * tl, tail0 + np.array([0, .70, -.10]) * tl
    B("tail1", "hips", tail0)
    B("tail2", "tail1", tail1)
    hb = Ball(I, HC, HR)
    f = m.face
    f.update(look=(0, 0), blink=0, eyes="open", mouth="shut")

    def body_paint(P):
        pt = Paint(len(P), KELP, SKIN)
        strands(pt, np.arctan2(P[:, 2] - CC[2], P[:, 0]), P[:, 1], amt=np.clip(np.hypot(P[:, 2] - CC[2], P[:, 0]) / .16 - .25, 0, 1))
        low = np.clip((CC[2] - .10 - P[:, 2]) / .12, 0, 1) * np.clip(1 - np.abs(P[:, 0]) / .22, 0, 1)
        pt.lay(low * .85, PALE)
        return pt.c

    def head_paint(P):
        a, b = hb.ab(P)
        q = P - HC
        pt = Paint(len(P), KELP, SKIN)
        strands(pt, np.arctan2(q[:, 2], q[:, 0]), q[:, 1] * 1.3, n=8.0, amt=np.clip((q[:, 1] + .12 * hs) / (.16 * hs), 0, 1) * np.clip(np.hypot(q[:, 2], q[:, 0]) / .16 - .25, 0, 1))  # round the back of the head
        pt.lay(edge(smin(ell2(a, b, 0, -.26 * hs, .26 * hs, .16 * hs), ell2(a, b, 0, -.10 * hs, .15 * hs, .13 * hs), .06), .035), PALE)  # the pale muzzle
        for s in (-1, 1):
            pt.lay(edge(ell2(a, b, s * .30 * hs, -.13 * hs, .075 * hs, .048 * hs), .03) * .8, PINK)
        return pt.c

    def body_w(P):
        t = np.clip((P[:, 1] - CC[1]) / max(L, 1e-3), 0, 1)
        t = t * t * (3 - 2 * t)
        return {"chest": 1 - t, "hips": t}
    A(body_w, lambda P: smin(smin(ellipsoid(P, CC, CR, I), ellipsoid(P, RC, RR, I), .22), cone(P, CC, RC, CR[0] * .88, RR[0] * .88), .10), body_paint)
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
    A("head", lambda P: ellipsoid(P, nose, np.array([.046, .034, .032]) * hs, I), flat("#3fa59c", .5), k=.012, soft=.002, over=True)
    J = Frame(jp, rot(pitch=OPEN))
    jl = (MC[1] - jp[1]) * .96
    jc, jr = np.array([0, jl * .66, -.040 * hs]), np.array([.082 * hs, abs(jl) * .50, .040 * hs])  # a small rabbit chin

    def jaw_paint(P):
        q = J.local(P) - jc
        pt = Paint(len(P), PALE, SKIN)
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
            pt = Paint(len(P), KELP, SKIN)
            pt.lay(np.clip((t - .62) / .30, 0, 1), PALE)  # the tip fades to mist
            inner = np.clip((-q[:, 1] - .012) / .02, 0, 1) * np.clip(1 - np.abs(q[:, 0] - (t * n * d[0])) / .055, 0, 1) * np.clip((t - .10) / .12, 0, 1) * np.clip((.90 - t) / .15, 0, 1)
            pt.lay(inner, INNER, .12)
            return pt.c
        return paint
    m.ears = {}
    el = K["ear"]
    for s in (-1, 1):  # long ears, standing a little apart
        er = HC + np.array([s * HR[0] * .42, .06 * hs, HR[2] * .80])
        e1, e2 = er + np.array([s * .07, .03, .40]) * el, er + np.array([s * .13, .08, .86]) * el
        B(f"ear{s}", "head", er)
        m.ears[s] = (er, e2)
    # a long fat tail, tapering
    tend = tail2 + (tail2 - tail1) * .9

    def tail_paint(P):
        pt = Paint(len(P), KELP, SKIN)
        strands(pt, np.arctan2(P[:, 2] - tail0[2], P[:, 0]), P[:, 1], amt=.8)
        zax = tail0[2] + np.clip((P[:, 1] - tail0[1]) / (tend[1] - tail0[1]), 0, 1) * (tend[2] - tail0[2])
        pt.lay(np.clip((zax - .035 - P[:, 2]) / .03, 0, 1) * .8, PALE)
        return pt.c
    A("tail1", lambda P: cone(P, tail0 + np.array([0, -.10, .02]), tail1, .185 * tl ** .5, .125 * tl ** .5), tail_paint, k=.10)
    A("tail2", lambda P: cone(P, tail1, tail2, .125 * tl ** .5, .075 * tl ** .5), tail_paint, k=.06)
    A("tail2", lambda P: cone(P, tail2, tend, .075 * tl ** .5, .022), tail_paint, k=.04)

    def gem(bone, c, r, tilt, col):
        """A cut crystal: a stretched eight-sided stone, half sunk in the skin."""
        Rg = rot(pitch=tilt[0], roll=tilt[1])
        r = np.asarray(r, float)

        def f(P):
            q = np.abs((P - c) @ Rg)
            return ((q / r).sum(1) - 1) * r.min() * .577

        def paint(P):
            q = (P - c) @ Rg
            pt = Paint(len(P), col[0], .85)
            pt.lay(.75 * ((q[:, 0] > 0) ^ (q[:, 1] > 0)), col[1], .85)
            return pt.c
        A(bone, f, paint, k=.006, soft=.002)
    top = HC + np.array([0, -.10 * hs, HR[2] * .90])
    gem("head", top, np.array([.095, .095, .17]) * hs * (1.25 if K["mane"] else 1), (-.25, 0), GEMS[0])
    if K["mane"]:  # crystal gills: three long prisms fanning out from each side of the head, like an axolotl's
        for s in (-1, 1):
            for j in range(3):
                gem("head", HC + np.array([s * HR[0] * .80, .10 + .03 * j, -.06 + .12 * j]) * hs, np.array([.050, .050, .30 - .04 * j]) * hs, (.35 + .15 * j, -s * (1.25 - .30 * j)), GEMS[(j + 1) % 4])
    back = [(.10, .070, .16, 1), (.52, .062, .14, 2), (.92, .05, .11, 3)] if not K["mane"] else [(.02, .085, .30, 1), (.28, .10, .44, 0), (.56, .10, .40, 2), (.84, .085, .30, 3), (1.08, .065, .20, 1)]
    for t, w, hgt, ci in back:  # crystals down the spine
        y = CC[1] + t * L
        zc = (CC[2] + CR[2]) * (1 - min(t, 1)) + (RC[2] + RR[2]) * min(t, 1) - .035
        gem("chest" if t < .5 else "hips", np.array([0, y, zc]), (w, w, hgt), (.20, 0), GEMS[ci])
    if K["mane"]:
        gem("tail1", (tail0 + tail1) / 2 + np.array([0, 0, .13 * tl ** .5]), (.045, .045, .12), (.3, 0), GEMS[2])
        gem("tail2", (tail1 + tail2) / 2 + np.array([0, 0, .095 * tl ** .5]), (.036, .036, .09), (.3, 0), GEMS[3])
        for j, (dx, dz, r) in enumerate(((0, .04, .16), (.10, -.02, .11), (-.10, -.01, .12), (0, .16, .10))):  # the tail ends in a cluster of crystals
            gem("tail2", tend + np.array([dx, .02, dz]), (r * .55, r * .55, r), (.5 + .2 * j, dx * 6), GEMS[j % 4])
    # legs
    m.legs = {}
    lw = (.5 + .5 * th) * (1.12 if K["up"] else 1.0)

    def leg_paint(c):
        def paint(P):
            pt = Paint(len(P), KELP, SKIN)
            return pt.c
        return paint
    for g, s in LEGS:
        if g == "f":
            S = CC + np.array([s * .20 * th, -.10, -.05])
            E = np.array([S[0] + s * .15, S[1] + .05, S[2] + .05])
            Wp = np.array([S[0] + s * .23, S[1] - .05, .05])
            ra = (.080 * lw, .066 * lw, .055 * lw)
        else:
            S = RC + np.array([s * .19 * th, .02, -.05])
            E = np.array([S[0] + s * .15, S[1] - .07, S[2] + .05])
            Wp = np.array([S[0] + s * .23, S[1] + .04, .05])
            ra = (.088 * lw, .070 * lw, .055 * lw)
        par = "chest" if g == "f" else "hips"
        n1, n2, n3 = f"{g}u{s}", f"{g}l{s}", f"{g}p{s}"
        B(n1, par, S)
        B(n2, n1, E)
        B(n3, n2, Wp)
        lp = leg_paint(S)
        A(n1, lambda P, S=S, E=E, ra=ra: cone(P, S, E, ra[0], ra[1]), lp, k=joint(S, .10, .15, .03))
        A(n2, lambda P, E=E, Wp=Wp, ra=ra: cone(P, E, Wp, ra[1], ra[2]), lp, k=.05)
        pc = Wp + np.array([s * .01, -.03, -.022])  # a flat foot with round toe pads
        A(n3, lambda P, pc=pc: ellipsoid(P, pc, np.array([.070, .075, .030]), I), flat(KELP, SKIN), k=.03)
        for a in (-.9, -.3, .3, .9):
            tc = pc + np.array([.075 * math.sin(a) + s * .02, -.085 * math.cos(a) - .01, .0])
            A(n3, lambda P, tc=tc: ellipsoid(P, tc, (.034, .034, .026), I), flat(LIGHT, SKIN), k=.025)
        m.legs[(g, s)] = (S, E, Wp, float(np.linalg.norm(E - S)), float(np.linalg.norm(Wp - E)))
    lo = np.array([-.80, HC[1] - HR[1] - MR[1] * 2 - .30, -.03])
    hi = np.array([.95, tend[1] + .30, HC[2] + HR[2] + .60])
    lo[0] = -.95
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
    if abs(pitch) < .3:  # flat on the ground its tail cannot bend down through the floor
        tu, t2u = max(tu, -.04), max(t2u, -.04)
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
        pole = Rr @ np.array([s * .5, .5 if gk == "f" else -.5, 1.0])  # sprawled: elbows and knees up and out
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
