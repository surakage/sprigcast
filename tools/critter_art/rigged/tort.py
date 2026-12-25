"""Cobbletort (58), Bridgetort (59) and Castletort (60): a little tortoise whose shell is a dome of cobblestones, the
tortoise it grows into, whose shell has grown into a small humpback stone bridge, and the old one that carries a toy
fortress with towers and flags. One critter growing up: the same soft green skin, pale chin and pink cheeks, the same
grey stone with moss; the stonework gets grander.

On the four-legged rig of quad.py (same bones and pose keys), with a rigid shell on the hips and one more pose key:
  tuck 0..1 draws the head and neck back under the front of the shell."""
import math
import numpy as np
from model import *
from seal import _eye, joint, R3, hsh, SHAPES
import quad
from quad import OPEN, LEGS  # noqa: F401

PINK = "#f2a0ae"
SKIN, SKIN2, PALE, NAIL = "#8fc662", "#6aa648", "#dcefb0", "#f3ecd2"
STONE, STONE2, STONE3, MORTAR, MOSS = "#b4b8b6", "#9da2a3", "#c9cbc4", "#6e726f", "#6fb84e"
KINDS = {
    "cobbletort": dict(up=0.0, long=.34, head=1.10, muz=.42, thin=1.0, neck=.0, tail=.30, scale=1.36, dome=.52, top="cobbles", fur=None, grain=(95, .32)),
    "bridgetort": dict(up=.24, long=.62, head=.80, muz=.80, thin=1.0, neck=.34, tail=.62, scale=1.10, dome=.27, top="bridge", leg=.86, stripes=1, skin=("#6fc08e", "#4a9c70", "#dff2d0"), fur=None, grain=(95, .32)),
    "castletort": dict(up=.04, long=.60, head=.98, muz=.60, thin=1.0, neck=.02, tail=.50, scale=1.0, dome=.25, top="castle", wide=1.30, leg=1.38, helm=1, club=1, skin=("#7d9a52", "#5c7a3a", "#e2e6b4"), fur=None, grain=(95, .32)),
}
GAIT = "tortoise"


def stone_paint(pt, P, amt=1.0):
    """Weathered stone: slow drift of tone, fine speckle, a few darker pits."""
    drift = hsh(P, 7.0)
    fine = hsh(P, 120.0) * hsh(P[:, [1, 2, 0]], 151.0)
    pt.c[:, :3] *= (1 + amt * (.06 * drift + .09 * fine))[:, None]
    pt.lay(amt * .35 * np.clip((hsh(P[:, [2, 0, 1]], 53.0) - .74) / .12, 0, 1), MORTAR)
    return pt


def build(kind="cobbletort", cache=None):
    K = KINDS[kind]
    m = Model(kind)
    m.kind, m.K = kind, K
    I = Frame()
    up, L, hs = K["up"], K["long"], K["head"]
    SKIN, SKIN2, PALE = K.get("skin", (globals()["SKIN"], globals()["SKIN2"], globals()["PALE"]))
    wide, lk = K.get("wide", 1.0), K.get("leg", 1.0)
    zr = .37 + up  # the shell's rim
    CC, RC = np.array([0, 0, zr - .06]), np.array([0, L, zr - .06])
    mid = (CC + RC) / 2
    HR = np.array([.38, .36, .35]) * hs
    N0 = CC + np.array([0, -.26, .02])
    HC = N0 + np.array([0, -.34 - .10 * K["neck"], .26 * hs + K["neck"]])
    m.HC, m.CC, m.RC = HC, CC, RC
    B, A = m.bone, m.add
    B("hips", None, RC)
    B("chest", "hips", mid)
    B("neck", "chest", N0)
    B("head", "neck", HC + np.array([0, .10, -.20]) * hs)
    jp = HC + np.array([0, -.16, -.17]) * hs
    B("jaw", "head", jp)
    tail0 = RC + np.array([0, .30, -.02])
    tl = K["tail"]
    tail1, tail2 = tail0 + np.array([0, .40, -.06]) * tl, tail0 + np.array([0, .85, -.16]) * tl
    B("tail1", "hips", tail0)
    B("tail2", "tail1", tail1)
    for s in (-1, 1):
        B(f"ear{s}", "head", HC + np.array([s * HR[0] * .8, 0, 0]))  # no ears: the bones are only there for the shared moves
    hb = Ball(I, HC, HR)
    f = m.face
    f.update(look=(0, 0), blink=0, eyes="open", mouth="shut")

    def skin_paint(P):
        pt = Paint(len(P), SKIN, .10)
        pt.lay(np.clip((zr - .10 - P[:, 2]) / .10, 0, 1) * np.clip(1 - np.abs(P[:, 0]) / .30, 0, 1) * (P[:, 1] > -.20) * (P[:, 1] < L + .2) * .9, PALE)  # the belly plate
        sp = hsh(P, 26.0)
        pt.lay(.30 * np.clip((sp - .45) / .2, 0, 1), SKIN2)  # soft darker freckles
        if K.get("stripes"):  # pale rings up the long neck and round the legs
            pt.lay(edge(np.abs((P[:, 2] * 7.0) % 1 - .5) - .16, .03) * ((P[:, 1] < N0[1] + .02) | (P[:, 2] < zr - .16)) * .55, PALE)
        return pt.c

    smile = curve2([(-.10 * hs, -.125 * hs), (-.055 * hs, -.158 * hs), (0, -.168 * hs), (.055 * hs, -.158 * hs), (.10 * hs, -.125 * hs)])

    def head_paint(P):
        a, b = hb.ab(P)
        pt = Paint(len(P), SKIN, .10)
        q = P - HC
        pt.lay(.28 * np.clip((hsh(P, 26.0) - .45) / .2, 0, 1) * np.clip((q[:, 1] + .05) / .15, 0, 1), SKIN2)
        pt.lay(edge(smin(ell2(a, b, 0, -.30 * hs, .27 * hs, .15 * hs), ell2(a, b, 0, -.15 * hs, .13 * hs, .10 * hs), .06), .04), PALE)  # the pale chin and beak
        for s in (-1, 1):
            pt.lay(edge(ell2(a, b, s * .30 * hs, -.13 * hs, .078 * hs, .050 * hs), .03) * .85, PINK)
            pt.lay(edge(ell2(a, b, s * .035 * hs, -.045 * hs, .011 * hs, .016 * hs), .006) * .8, SKIN2)  # nostrils
        if f["mouth"] != "open":
            pt.lay(edge(line2(a, b, smile) - .0085 * hs, .004), "#3f5a2a")  # a small smile
        return pt.c
    # the soft body under the shell
    BR = np.array([.33 * wide, L / 2 + .30, .17])
    A("hips", lambda P: ellipsoid(P, mid + np.array([0, 0, -.02]), BR, I), skin_paint)
    # the shell: a rim, a dome, and its stonework
    SC, SR = np.array([0, L / 2 + .03, zr]), np.array([.46 * wide, L / 2 + .45, K["dome"]])
    m.SC, m.SR, m.zr = SC, SR, zr

    def rim_paint(P):
        a = np.arctan2(P[:, 0] - SC[0], (P[:, 1] - SC[1]) * SR[0] / SR[1])
        n = 22 + int(L * 14)
        u = np.abs((a / math.tau * n) % 1 - .5)
        pt = Paint(len(P), STONE2, .10)
        stone_paint(pt, P)
        pt.lay(edge(.5 - u - .06, .03), MORTAR)
        pt.lay(np.clip((zr - .045 - P[:, 2]) / .02, 0, 1), "#7b7f7c")
        return pt.c
    A("hips", lambda P: ellipsoid(P, SC + np.array([0, 0, -.005]), (SR[0] + .035, SR[1] + .035, .062), I), rim_paint, k=.02, soft=.004)
    dome = lambda P: smax(ellipsoid(P, SC, SR, I), (zr - .03) - P[:, 2], .02)
    cob = []
    n = 26 + int(L * 26)
    for j in range(n):
        z = 1 - (j + .5) / n * .93
        r = math.sqrt(max(0.0, 1 - z * z))
        a = j * 2.39996 + .5
        d = np.array([r * math.cos(a), r * math.sin(a), z])
        rad = .105 + .022 * math.sin(j * 3.7)
        cob.append((SC + d * SR - d * rad * .52, rad, j))
    cc = np.array([c for c, _r, _j in cob], F)
    cr = np.array([r for _c, r, _j in cob], F)
    tones = ["#c4c7c2", "#8f9596", "#d6d4c8", "#a3a9b0", "#b8b09e"]

    def cobbles(P):
        d = None
        for c, r, _j in cob:
            e = np.linalg.norm(P - c, axis=1) - r
            d = e if d is None else smin(d, e, .012)
        return d

    def cobble_paint(P):
        D = np.linalg.norm(P[:, None, :] - cc[None], axis=2) - cr[None]
        o = np.argsort(D, axis=1)[:, :2]
        d1, d2 = np.take_along_axis(D, o[:, :1], 1)[:, 0], np.take_along_axis(D, o[:, 1:2], 1)[:, 0]
        pt = Paint(len(P), STONE, .10)
        for t, col in enumerate(tones):
            pt.lay((o[:, 0] % len(tones)) == t, col)
        stone_paint(pt, P)
        pt.lay(edge((d2 - d1) - .020, .010) * .9, MORTAR)
        pt.lay(edge(.48 - hsh(P + 3.1, 4.2), .06) * .9, MOSS, .0)  # a patch or two of moss
        return pt.c
    A("hips", dome, lambda P: stone_paint(Paint(len(P), MORTAR, .08), P).c, k=.02, soft=.004)
    A("hips", cobbles, cobble_paint, k=.010, soft=.004)
    top = float(zr + SR[2])
    if K["top"] == "bridge":
        # a humpback bridge from the front of the shell to the back: an arch of cut stones with a low wall each side
        y0, y1 = SC[1] - SR[1] * .86, SC[1] + SR[1] * .86
        hgt = .50
        arc = [np.array([0, y0 + (y1 - y0) * t, zr + .04 + hgt * math.sin(math.pi * t) ** .8]) for t in np.linspace(0, 1, 13)]

        def bridge_paint(P):
            t = along(P, arc)
            n = 13
            u = np.abs((t * n) % 1 - .5)
            idx = np.floor(t * n).astype(int)
            pt = Paint(len(P), STONE, .10)
            for k_, col in enumerate(tones):
                pt.lay((idx % len(tones)) == k_, col)
            pt.lay(idx == n // 2, "#d6d3c4")  # the keystone
            stone_paint(pt, P)
            pt.lay(edge(.5 - u - .045, .02) * .9, MORTAR)
            near_top = np.clip((np.abs(P[:, 0]) - .18) / .03, 0, 1)
            pt.lay(edge(.40 - hsh(P + 1.7, 4.6), .06) * .9, MOSS, 0.0)
            return pt.c
        A("hips", lambda P: tube(P, arc, [.095] * len(arc), .02, (2.9, 1, 1)), bridge_paint, k=.02, soft=.004)
        for s in (-1, 1):
            wall = [p + np.array([s * .255, 0, .085]) for p in arc]
            A("hips", lambda P, wall=wall: tube(P, wall, [.055] * len(wall), .02), bridge_paint, k=.02, soft=.004)
            for e in (wall[0], wall[-1]):  # a round post at each end
                A("hips", lambda P, e=e: ellipsoid(P, e + np.array([0, 0, .05]), (.075, .075, .095), I), lambda P: stone_paint(Paint(len(P), STONE3, .10), P).c, k=.02, soft=.004)
        top = zr + .04 + hgt + .20
    if K["top"] == "castle":
        base = np.array([0, SC[1], zr + SR[2] * .70])
        hw, hl = .27, min(SR[1] * .52, .34)

        def wall_paint(P):
            q = P - base
            row = q[:, 2] / .085
            rd = np.abs((row % 1) - .5) * .085
            col = (q[:, 0] + q[:, 1]) / .15 + np.floor(row) * .5
            cd = np.abs((col % 1) - .5) * .15
            pt = Paint(len(P), "#c2c6cc", .10)
            stone_paint(pt, P)
            pt.lay(edge(np.minimum(rd, cd) - .007, .006) * .75, "#8d93a1")
            return pt.c
        towers = [(-hw, -hl, .44, .115), (hw, -hl, .44, .115), (-hw, hl, .44, .115), (hw, hl, .44, .115), (0, .04, .74, .16)]
        A("hips", lambda P: box(P, base + np.array([0, 0, .12]), (hw, hl, .20), None, r=.03), wall_paint, k=.03, soft=.004)
        for x, y, h, r in towers:
            c0 = base + np.array([x, y, -.06])

            def tower(P, c0=c0, h=h, r=r):
                q = P - c0
                rho = np.hypot(q[:, 0], q[:, 1])
                body = np.maximum(rho - r, np.abs(q[:, 2] - h / 2) - h / 2)
                th = np.arctan2(q[:, 0], q[:, 1])
                mer = np.maximum(np.maximum(np.abs(rho - r * .86) - r * .22, np.abs(q[:, 2] - h - .035) - .045), (.10 - np.cos(th * 6)) * r * .16)
                return np.minimum(body, mer) - .012

            def tower_paint(P, c0=c0, h=h, r=r, x=x, y=y):
                c = wall_paint(P)
                pt = Paint(len(P), c[:, :3], .10)
                q = P - c0
                pt.lay(edge(ell2(q[:, 0] if y <= .05 else q[:, 0], q[:, 2], 0, h * .68, .026, .055), .006) * (q[:, 1] < 0), "#3a4152")  # a window slit
                pt.lay(np.clip((q[:, 2] - h - .078) / .004, 0, 1) * 0, "#d5d9e0")
                return pt.c
            A("hips", tower, tower_paint, k=.02, soft=.004)
        gate = base + np.array([0, -hl - .028, .07])
        A("hips", lambda P: ellipsoid(P, gate, (.075, .022, .115), I), flat("#6a4026", .12), k=.006, soft=.002, over=True)
        for (x, y, h, r), fc in zip((towers[4], towers[0], towers[1]), ("#e2504f", "#e2504f", "#e2504f")):
            p0 = base + np.array([x, y, -.06 + h + .02])
            p1 = p0 + np.array([0, 0, .25])
            A("hips", lambda P, p0=p0, p1=p1: cone(P, p0, p1, .017, .015), flat("#6b5a48", .15), k=.008, soft=.003)
            fl = p1 + np.array([.075, 0, -.055])
            A("hips", lambda P, fl=fl: box(P, fl, (.070, .016, .046), None, r=.012) + np.clip((P[:, 0] - fl[0]) * .45, 0, 1) * 0, flat(fc, .10), k=.006, soft=.003)
        top = base[2] + .74 + .32
    # neck, head, beak
    nr = .135 * (hs * .5 + .5)
    A("neck", lambda P: cone(P, N0 + np.array([0, .16, -.02]), HC + np.array([0, .12, -.14]) * hs, nr * 1.15, nr), skin_paint, k=.08)
    A("head", lambda P: ellipsoid(P, HC, HR, I), head_paint, k=.08)
    for s in (-1, 1):
        A("head", lambda P, s=s: ellipsoid(P, HC + np.array([s * .19, -.13, -.13]) * hs, np.array([.20, .20, .17]) * hs, I), head_paint, k=.16)
    mz = K["muz"]
    MC = HC + np.array([0, -.30 - .07 * mz, -.085]) * hs
    MR = np.array([.175, .13 + .055 * mz, .095]) * hs
    inside, tongue = "#7b2f3c", "#f08a96"

    def muzzle_paint(P):
        c = head_paint(P)
        pt = Paint(len(P), c[:, :3], 0.0)
        pt.c[:, 3] = c[:, 3]
        pt.lay(edge(P[:, 2] - (MC[2] - MR[2] * .86), .008) * np.clip((P[:, 1] - (MC[1] - MR[1] * .35)) / .03, 0, 1) * np.clip((MR[0] * .50 - np.abs(P[:, 0])) / .02, 0, 1), inside, 0.0)
        return pt.c
    A("head", lambda P: ellipsoid(P, MC, MR, I), muzzle_paint, k=.07)
    J = Frame(jp, rot(pitch=OPEN))
    jl = (MC[1] - jp[1]) * .96
    jc, jr = np.array([0, jl * .60, -.040 * hs]), np.array([.110 * hs, abs(jl) * .56, .044 * hs])

    def jaw_paint(P):
        q = J.local(P) - jc
        pt = Paint(len(P), PALE, .10)
        pt.lay(edge(-(q[:, 2] - jr[2] * .15), .012) * np.clip((q[:, 1] + jr[1] * .66) / .03, 0, 1) * np.clip((jr[0] * .70 - np.abs(q[:, 0])) / .02, 0, 1), inside, 0.0)
        pt.lay(edge(ell2(q[:, 0], q[:, 1], 0, -jr[1] * .10, jr[0] * .50, jr[1] * .50) + np.clip(-q[:, 2] * 40, 0, 1), .01), tongue, .2)
        return pt.c
    A("jaw", lambda P: ellipsoid(P, jc, jr, J), jaw_paint, k=.035)
    m.jaw_tip = J.to_world(jc + np.array([0, -jr[1] * .7, jr[2]]))
    m.mouth_at = (MC + np.array([0, -MR[1] * .55, -MR[2]]))
    for s in (-1, 1):
        _eye(m, hb, s, .215 * hs, .040 * hs, .112 * hs, .136 * hs, SKIN)
    if K.get("helm"):  # the old one wears a stone crown, battlements and all
        hc = HC + np.array([0, .05, HR[2] * .86])
        def helm_paint(P):
            return stone_paint(Paint(len(P), STONE, .10), P).c
        A("head", lambda P: ellipsoid(P, hc, np.array([.25, .25, .085]) * hs, I), helm_paint, k=.012, soft=.003)
        for a in range(6):
            an = a / 6 * math.tau + .52
            A("head", lambda P, c=hc + np.array([.185 * math.cos(an), .185 * math.sin(an), .085]) * hs: box(P, c, (.050, .050, .055), None, r=.012), helm_paint, k=.006, soft=.003)
    if K.get("club"):  # and a stone club on the end of its tail
        A("tail2", lambda P: ellipsoid(P, tail2 + np.array([0, .04, .0]), (.125, .125, .115), I), lambda P: stone_paint(Paint(len(P), STONE2, .10), P).c, k=.012, soft=.003)
        for a in range(5):
            an = a / 5 * math.tau
            A("tail2", lambda P, c=tail2 + np.array([.115 * math.cos(an), .04 + .05 * math.sin(an * 2), .105 * math.sin(an)]): np.linalg.norm(P - c, axis=1) - .045, lambda P: stone_paint(Paint(len(P), STONE3, .10), P).c, k=.008, soft=.003)
    # a short pointed tail
    A("tail1", lambda P: cone(P, tail0 - np.array([0, .10, 0]), tail1, .075, .050), skin_paint, k=.06)
    A("tail2", lambda P: cone(P, tail1, tail2, .050, .018), skin_paint, k=.03)
    # legs: short and sturdy, a flat round foot with three pale nails
    m.legs = {}
    for g, s in LEGS:
        if g == "f":
            S = CC + np.array([s * .255 * wide, -.04, -.03])
            E = np.array([S[0] + s * .035, S[1] - .035, .085 + (S[2] - .085) * .50])
            Wp = np.array([S[0] + s * .045, S[1] - .075, .085])
        else:
            S = RC + np.array([s * .255 * wide, .04, -.03])
            E = np.array([S[0] + s * .035, S[1] - .045, .085 + (S[2] - .085) * .50])
            Wp = np.array([S[0] + s * .045, S[1] + .035, .085])
        ra = (.118 * lk, .105 * lk, .098 * lk)
        par = "chest" if g == "f" else "hips"
        n1, n2, n3 = f"{g}u{s}", f"{g}l{s}", f"{g}p{s}"
        B(n1, par, S)
        B(n2, n1, E)
        B(n3, n2, Wp)
        A(n1, lambda P, S=S, E=E, ra=ra: cone(P, S, E, ra[0], ra[1]), skin_paint, k=joint(S, .08, .13, .03))
        A(n2, lambda P, E=E, Wp=Wp, ra=ra: cone(P, E, Wp, ra[1], ra[2]), skin_paint, k=.05)
        pc = Wp + np.array([0, -.035, -.030])
        A(n3, lambda P, pc=pc: ellipsoid(P, pc, np.array([.108, .125, .058]), I), flat(SKIN2, .10), k=.035)
        for dx in (-.060, 0, .060):
            nc = pc + np.array([dx, -.105 + abs(dx) * .35, -.012])
            A(n3, lambda P, nc=nc: ellipsoid(P, nc, (.027, .030, .026), I), flat(NAIL, .35), k=.008, soft=.003)
        m.legs[(g, s)] = (S, E, Wp, float(np.linalg.norm(E - S)), float(np.linalg.norm(Wp - E)))
    lo = np.array([-.72 * wide, HC[1] - HR[1] - MR[1] * 2 - .25, -.03])
    hi = np.array([.72 * wide, tail2[1] + .40, max(HC[2] + HR[2] + .30, top + .08)])
    m.box = (lo, hi)
    m.build(m.box, h=.010, cache=cache)
    m.floor = float(m.V[:, 2].min())
    m.mid_y = float((CC[1] + RC[1]) / 2)
    return m


def pose(m, p=None):
    """quad.pose, with the shell kept rigid (the chest never turns) and `tuck` drawing head and neck back under it."""
    p = dict(p or {})
    p["chest"] = (0, 0, 0)
    tuck = p.pop("tuck", 0.0)
    ground = p.get("ground", True)
    if not tuck:
        return quad.pose(m, p)
    p["ground"] = False
    quad.pose(m, p)
    G = m.G
    Rr = G["hips"][0]
    d = Rr @ np.array([0, .30 * tuck, -.05 * tuck])
    for n in ("neck", "head", "jaw", "ear1", "ear-1"):
        G[n] = (G[n][0], G[n][1] + d)
    V, A = m.skin(G)
    m.dz = 0.0
    if ground:
        m.dz = float(m.floor - V[:, 2].min())
        V[:, 2] += m.dz
    return V, A
