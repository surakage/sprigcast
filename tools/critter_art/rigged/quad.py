"""quad.py: four-legged critters on one rig. First: Kelpup (a puppy made of tangled seaweed) and Kelphound (the tall
hound it grows into, with a flowing kelp mane). Wet seaweed all over: glossy strands wrapped round the body, ruffled
kelp blades for ears and tail, little float bulbs, a shell.

Rig: hips (root) - chest - neck - head - jaw, ears; hips - tail1 - tail2; four legs of upper, lower and paw. The mouth is
sculpted open and closed by the pose, so it can really open (bark, bite, hold a fishing rod). Feet are placed by a
two-bone reach: each paw goes to its resting spot on the ground plus an offset, so planted feet stay planted while the
body moves over them.
pose(m, p) keys: root (x, y, z, yaw, pitch, roll); chest (yaw, up, roll); neck (yaw, up, roll); head (yaw, up, tilt);
  jaw 0 shut .. 1 wide; ears {s: (out, back)}; tail (yaw, up), tail2 (yaw, up);
  feet {("f"|"h", s): (dx, dy, dz, toe pitch)} from each paw's resting spot; free {leg key}: that paw hangs from the body; paw_at {leg key: point}: that paw reaches for a point
  instead (dx.. are then from where the body carries it); ground; look, blink, eyes, mouth."""
import math
import numpy as np
from model import *
from seal import _eye, joint, R3, hsh, SHAPES

PINK = "#f2a0ae"
KELP, DARK, LIGHT, PALE, GOLD, BULB = "#5a8438", "#31592c", "#8fb24c", "#d3e2a6", "#b3a03c", "#d2b84e"
KINDS = {
    # up: how far the body is lifted on longer legs; long: body length; head, muzzle sizes; mane; drawn size
    "kelpup": dict(up=0.0, long=.34, head=1.22, muz=1.0, thin=1.0, mane=False, neck=.0, ear=.50, tail=.40, scale=1.22, fur=None),
    "kelphound": dict(up=.30, long=.62, head=.95, muz=1.45, thin=.92, mane=True, neck=.22, ear=.50, tail=.56, scale=1.0, fur=None),
}
OPEN = .50  # how far the mouth is open as sculpted
LEGS = [(g, s) for g in "fh" for s in (-1, 1)]


def strands(pt, a, along, n=9.0, amt=1.0):
    """Wet seaweed wrapped round a form: a = the angle round it, along = the distance along it."""
    n = n * 2.4
    w1 = np.sin(a * n + 2.4 * np.sin(along * 9.0) + 1.1 * np.sin(along * 23.0 + a * 3))
    w2 = np.sin(a * n * .55 - 3.0 * np.sin(along * 6.0 + 1.0) + 2.0)  # a second layer of strands crossing the first
    pt.lay(amt * .38 * np.clip(w2 * 1.2, 0, 1), LIGHT)
    pt.lay(amt * .30 * np.clip(w1 * 1.5, 0, 1), LIGHT)
    pt.lay(amt * .55 * np.clip(1 - np.abs(w1 + .2) / .22, 0, 1), DARK)
    pt.lay(amt * .30 * np.clip(1 - np.abs(w2 + .3) / .14, 0, 1), DARK)
    return pt


def build(kind="kelpup", cache=None):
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
        pt = Paint(len(P), KELP, .30)
        strands(pt, np.arctan2(P[:, 2] - CC[2], P[:, 0]), P[:, 1], amt=np.clip(np.hypot(P[:, 2] - CC[2], P[:, 0]) / .16 - .25, 0, 1))
        low = np.clip((CC[2] - .10 - P[:, 2]) / .12, 0, 1) * np.clip(1 - np.abs(P[:, 0]) / .22, 0, 1)
        pt.lay(low * .85, PALE)
        return pt.c

    def head_paint(P):
        a, b = hb.ab(P)
        q = P - HC
        pt = Paint(len(P), KELP, .30)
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
    A("head", lambda P: ellipsoid(P, nose, np.array([.060, .042, .040]) * hs, I), flat("#22242b", .7), k=.012, soft=.002, over=True)
    J = Frame(jp, rot(pitch=OPEN))
    jl = (MC[1] - jp[1]) * .96
    jc, jr = np.array([0, jl * .62, -.045 * hs]), np.array([.125 * hs, abs(jl) * .60, .050 * hs])

    def jaw_paint(P):
        q = J.local(P) - jc
        pt = Paint(len(P), PALE, .25)
        pt.lay(edge(-(q[:, 2] - jr[2] * .15), .012) * np.clip((q[:, 1] + jr[1] * .66) / .03, 0, 1) * np.clip((jr[0] * .70 - np.abs(q[:, 0])) / .02, 0, 1), inside, 0.0)
        pt.lay(edge(ell2(q[:, 0], q[:, 1], 0, -jr[1] * .10, jr[0] * .50, jr[1] * .50) + np.clip(-q[:, 2] * 40, 0, 1), .01), tongue, .2)
        return pt.c
    A("jaw", lambda P: ellipsoid(P, jc, jr, J), jaw_paint, k=.035)
    m.jaw_tip = J.to_world(jc + np.array([0, -jr[1] * .7, jr[2]]))
    m.mouth_at = (MC + np.array([0, -MR[1] * .55, -MR[2]]))  # between the teeth, near the front: where it holds things
    m.sc.short.append((MC, .2))
    for s in (-1, 1):
        _eye(m, hb, s, .21 * hs, .030 * hs, .108 * hs, .130 * hs, KELP)

    def blade_paint(root, tip, col=KELP, rib=DARK, gloss=.38):
        d = (tip - root) / np.linalg.norm(tip - root)

        def paint(P):
            q = P - root
            t = q @ d
            side = np.linalg.norm(q - t[:, None] * d, axis=1)
            pt = Paint(len(P), col, gloss)
            pt.lay(.5 * np.clip(t / max(np.linalg.norm(tip - root), 1e-3), 0, 1), LIGHT if col == KELP else "#d8c66a")
            pt.lay(edge(side - .016, .010) * .8, rib)  # the midrib
            return pt.c
        return paint

    def blade(P, pts, rads, squash, ruffle=.012, fq=38.0):
        d = tube(P, pts, rads, .03, squash)
        return d + ruffle * np.sin(P[:, 2] * fq + P[:, 1] * fq * .6) * np.sin(P[:, 0] * fq * .7 + 1.3)
    m.ears = {}
    for s in (-1, 1):  # ears: two hanging kelp blades
        er = HC + np.array([s * HR[0] * .86, .04 * hs, HR[2] * .42])
        el = K["ear"]
        e1, e2 = er + np.array([s * .30, .03, -.30]) * el, er + np.array([s * .36, .05, -1.0]) * el
        B(f"ear{s}", "head", er)
        A(f"ear{s}", lambda P, pts=(er, e1, e2): blade(P, pts, [.09, .15, .085], (.40, 1, 1)), blade_paint(er, e2), k=.035)
        m.ears[s] = (er, e2)
    # the tail: a kelp blade with a float bulb at its tip
    A("tail1", lambda P: blade(P, (tail0 - np.array([0, .10, .04]), tail1), [.10, .085], (.5, 1, 1), .006), blade_paint(tail0, tail2), k=.09)
    A("tail2", lambda P: blade(P, (tail1, tail2), [.085, .06], (.5, 1, 1), .008), blade_paint(tail0, tail2), k=.05)
    A("tail2", lambda P: ellipsoid(P, tail2, (.062, .062, .072), I), flat(BULB, .5), k=.02)
    # a tuft of small fronds on the crown, and a shell
    top = HC + np.array([0, .02, HR[2] * .96])
    for j, (dx, dy, h) in enumerate(((-.07, .0, .17), (.02, .03, .22), (.09, -.01, .15))):
        a0, a1 = top + np.array([dx, dy, -.03]), top + np.array([dx * 2.0, dy + .05, h * hs])
        A("head", lambda P, a0=a0, a1=a1: cone(P, a0, a1, .034, .018, (1, .5, 1)), blade_paint(a0, a1), k=.03)
    if not K["mane"]:
        sh = HC + np.array([-.21, -.06, HR[2] * .84]) * [hs, hs, 1]

        def shell_paint(P):
            q = P - sh
            pt = Paint(len(P), "#f4dfd3", .45)
            pt.lay(edge(np.abs(np.sin(np.arctan2(q[:, 0], q[:, 2] + .05) * 7)) - .25, .1) * .6, "#e2a9a0")
            return pt.c
        A("head", lambda P: ellipsoid(P, sh, (.085, .06, .07), I), shell_paint, k=.012, soft=.003)
    else:
        # the mane: kelp blades from the crown down the neck to the shoulders, falling to both sides
        nv = N0 - (HC + np.array([0, .10, .0]))
        for j in range(11):
            t = j / 10
            s = -1 if j % 2 else 1
            r0 = HC + np.array([0, .16 * hs, HR[2] * .55]) + nv * t * .95 + np.array([0, .10 * t, .16 + .05 * t])
            r1 = r0 + np.array([s * .19, .13, -.14])
            r2 = r0 + np.array([s * (.27 + .05 * math.sin(j * 2.3)), .30, -.60 - .12 * math.sin(j * 1.7)])
            tag = "head" if t < .15 else "neck" if t < .7 else "chest"
            A(tag, lambda P, pts=(r0, r1, r2): blade(P, pts, [.07, .105, .05], (.42, 1, 1), .013), blade_paint(r0, r2, GOLD, "#8a7a2a"), k=.03)
        sp = CC + np.array([0, -CR[1] * .93, -.02])  # a shell worn on the chest
        A("chest", lambda P: ellipsoid(P, sp, (.075, .045, .075), I), flat("#f4dfd3", .45), k=.012, soft=.003)
    # legs
    m.legs = {}
    lw = (.5 + .5 * th) * (1.12 if K["up"] else 1.0)

    def leg_paint(c):
        def paint(P):
            pt = Paint(len(P), KELP, .30)
            strands(pt, np.arctan2(P[:, 1] - c[1], P[:, 0] - c[0]), P[:, 2] * 1.2, n=5.0)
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
        A(n3, lambda P, pc=pc: ellipsoid(P, pc, np.array([.092, .125, .066]) * [lw, 1, 1], I), flat(DARK, .3), k=.035)
        m.legs[(g, s)] = (S, E, Wp, float(np.linalg.norm(E - S)), float(np.linalg.norm(Wp - E)))
    lo = np.array([-.85, HC[1] - HR[1] - MR[1] * 2 - .30, -.03])
    hi = np.array([.85, tail2[1] + .30, max(HC[2] + HR[2] + .32, tail2[2] + .2)])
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
        if key in g("paw_at", {}):  # a paw sent to a point in the world (onto a rod, say)
            T = np.asarray(g("paw_at")[key], float)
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
