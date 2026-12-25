"""Inchrose, Cocoonrose and Monarose: one rose caterpillar growing up, each on a small rig of its own.

Inchrose is an inchworm with a rosebud for a head: a chain of body segments placed along a curve (so it can arch up
and stretch out, measuring its way along), true legs in front, soft prolegs behind.
Cocoonrose is the same bud grown right round it: a pod wrapped in rose petals with its face looking out, a green stem
and one leaf on top, which it waves and holds things with.
Monarose is the butterfly: the rosebud is still its head, its four wings are rose petals with a swirl like an opening
bud on each, and it has two small front legs to hold things.

build(kind) and pose(m, p). pose keys, all kinds: look, blink, eyes, mouth, head (yaw, nod, tilt).
  inchrose:   spine = nine points from the neck to the tail tip (see chain()), or none to lie at rest.
  cocoonrose: root (x, y, z, yaw, pitch, roll), bend (pitch, roll of the upper half), stem (pitch, roll), leaf (pitch, roll).
  monarose:   root (x, y, z, yaw, pitch, roll), wings {(u|l, side): fold forward}, belly (pitch), feelers {side: (out, back)},
              arm {side: where its tip goes, from the shoulder}, feet (swing)."""
import math
import numpy as np
from model import *
from raccoon import _eye, SHAPES  # noqa: F401

ROSE, ROSE2, ROSE3, FACE, PINK, LINE = "#f28cab", "#d85c86", "#fbc3d2", "#fff0ea", "#f59bb0", "#6a2a40"
GREEN, GREEN2, GREEN3 = "#8fd05a", "#5fa83e", "#c2e98e"
KINDS = {"inchrose": dict(scale=1.0, fur=None), "cocoonrose": dict(scale=1.0, fur=None), "monarose": dict(scale=1.0, fur=None)}
NJ, SL = 8, .16  # the inchworm: eight segments this long
IRIS = ("#3a1522", "#b0506e")


def R3(yaw=0.0, pitch=0.0, roll=0.0):
    return rot(yaw=yaw, pitch=pitch, roll=roll).astype(np.float64)


def bud_paint(hb, f, face_b=-.04, mouth_b=-.175, sz=1.0, fr=(.245, .185)):
    """The rosebud head: petals wrapped round one another, their edges a deeper pink, and a pale face at the front."""
    mouth = curve2([(-.062 * sz, mouth_b + .028 * sz), (-.032 * sz, mouth_b + .004 * sz), (0, mouth_b), (.032 * sz, mouth_b + .004 * sz), (.062 * sz, mouth_b + .028 * sz)])

    def paint(P):
        a, b = hb.ab(P)
        R = hb.R
        pt = Paint(len(P), ROSE, .14)
        th = a / R
        for j, (off, tilt, hgt) in enumerate(((.9, .55, .05), (2.6, -.50, .16), (-1.6, .45, .26), (-2.9, -.40, .34))):  # the wrapped petal edges
            d = b - (hgt + tilt * .22 * np.sin(th - off)) * R * 1.6
            pt.lay(edge(np.abs(d) - .010 * sz, .008) * np.clip(1.2 - np.abs(((th - off + math.pi) % math.tau) - math.pi) / 2.2, 0, 1), ROSE2, .14)
            pt.lay(np.clip(-d / (.10 * sz), 0, 1) * np.clip(1 + d / (.20 * sz), 0, 1) * .35, ROSE3, .14)
        pt.lay(edge(smin(ell2(a, b, 0, face_b, fr[0] * sz, fr[1] * sz), ell2(a, b, 0, face_b - .11 * sz, .17 * sz, .12 * sz), .05), .02), FACE, .08)
        x = np.abs(a)
        pt.lay(.8 * edge(ell2(x, b, .185 * sz, face_b - .085 * sz, .060 * sz, .036 * sz), .03), PINK)
        if f["mouth"] == "open":
            d = np.maximum(ell2(a, b, 0, mouth_b - .005, .044 * sz, .046 * sz), b - mouth_b - .020 * sz)
            pt.lay(edge(d), "#6a2530")
            pt.lay(edge(np.maximum(ell2(a, b, 0, mouth_b - .034 * sz, .028 * sz, .020 * sz), d)), "#f08a96")
        else:
            pt.lay(edge(line2(a, b, mouth) - .009 * sz), LINE)
        return pt.c
    return paint


def leaf_shape(at, to, wide, thick=.024):
    at, to = np.asarray(at, float), np.asarray(to, float)
    d = to - at
    n = float(np.linalg.norm(d))
    d = d / n
    side = np.cross(d, [0, 1.0, 0])
    if np.linalg.norm(side) < 1e-3:
        side = np.array([1.0, 0, 0])
    side /= np.linalg.norm(side)
    up = np.cross(side, d)
    mid = (at + to) / 2

    def f(P):
        q = P - mid
        return (np.sqrt(((q @ d) / (n * .52)) ** 2 + ((q @ side) / wide) ** 2 + ((q @ up) / thick) ** 2) - 1) * thick

    def paint(P):
        q = P - mid
        pt = Paint(len(P), GREEN, .18)
        pt.lay(edge(np.abs(q @ side) - .008, .006) * .8, GREEN2, .18)
        return pt.c
    return f, paint


# ---------------------------------------------------------------- Inchrose
def build_worm(cache=None):
    m = Model("inchrose")
    m.kind, m.K = "inchrose", KINDS["inchrose"]
    I = Frame()
    B, A = m.bone, m.add
    Y0, Z0 = -.34, .155
    J = [np.array([0, Y0 + i * SL, Z0]) for i in range(NJ + 1)]
    m.J = J
    for i in range(NJ):
        B(f"s{i}", None, J[i])
    B("head", None, J[0])
    HC, HR = np.array([0, Y0 - .23, Z0 + .22]), np.array([.335, .315, .325])
    m.HC = HC
    hb = Ball(I, HC, HR)
    f = m.face
    f.update(look=(0, 0), blink=0, eyes="open", mouth="shut")
    rad = [.125, .140, .145, .145, .145, .140, .130, .112, .080]

    def seg_w(P):
        t = (P[:, 1] - Y0) / SL
        return {f"s{i}": np.clip(1 - np.abs(t - (i + .5)) * (1 if 0 < i < NJ - 1 else 0) - (np.clip((t - (i + .5)) if i == 0 else ((i + .5) - t), 0, 9) if i in (0, NJ - 1) else 0), 0, 1) for i in range(NJ)}

    def body_paint(P):
        t = (P[:, 1] - Y0) / SL
        pt = Paint(len(P), GREEN, .14)
        pt.lay(np.clip((Z0 - .045 - P[:, 2]) / .05, 0, 1) * .8, GREEN3, .14)  # a pale belly
        pt.lay(np.clip((np.cos(t * math.tau) - .55) / .3, 0, 1) * .55 * np.clip((P[:, 2] - Z0 + .06) / .05, 0, 1), GREEN2, .14)  # a darker ring at each joint
        for s in (-1, 1):  # a row of small pink dots along each side
            pt.lay(edge(np.hypot(((t + .5) % 1 - .5) * SL, P[:, 2] - Z0 - .045) - .020, .008) * (s * P[:, 0] > .05) * (t > .6) * (t < NJ - .6), ROSE3, .14)
        return pt.c
    A(seg_w, lambda P: tube(P, J, rad, .05), body_paint)
    for i in range(NJ):  # each segment a little rounded
        c = (J[i] + J[i + 1]) / 2
        r = (rad[i] + rad[i + 1]) / 2 + .012
        A(f"s{i}", lambda P, c=c, r=r: ellipsoid(P, c, (r, SL * .56, r), I), body_paint, k=.05)
    for i, y in ((0, .06), (0, .15), (1, .08)):  # three pairs of true legs under the front
        for s in (-1, 1):
            a0 = J[i] + np.array([s * .075, y, -.08])
            A(f"s{i}", lambda P, a0=a0, s=s: cone(P, a0, a0 + np.array([s * .035, -.02, -.085]), .034, .020), flat(GREEN2, .14), k=.02)
    for i in (6, 7):  # two pairs of soft prolegs under the tail end
        for s in (-1, 1):
            c = (J[i] + J[i + 1]) / 2 + np.array([s * .075, 0, -.105])
            A(f"s{i}", lambda P, c=c: ellipsoid(P, c, (.052, .058, .060), I), flat(GREEN2, .14), k=.03)
    m.floor_rest = float(Z0 - .165)
    # the neck and the bud
    A(lambda P: {"head": np.full(len(P), .6, F), "s0": np.full(len(P), .4, F)}, lambda P: cone(P, J[0] + [0, .03, 0], HC + [0, .10, -.20], .120, .110), body_paint, k=.06)
    hp = bud_paint(hb, f)
    A("head", lambda P: ellipsoid(P, HC, HR, I), hp, k=.04)
    A("head", lambda P: cone(P, HC + [0, .01, .17], HC + [.015, .03, .455], .205, .030), hp, k=.11)  # the bud's pointed top
    A("head", lambda P: ellipsoid(P, HC + [.03, .03, .47], (.040, .034, .030), I), flat(ROSE2, .14), k=.02)
    for j in range(5):  # the green cup of the bud
        a = j * math.tau / 5 + .6
        r0 = HC + np.array([.10 * math.sin(a), .10 + .08 * math.cos(a), -.25])
        r1 = HC + np.array([.30 * math.sin(a), .12 + .26 * math.cos(a), -.17 + .05 * math.cos(a)])
        lf, lp = leaf_shape(r0, r1, .070)
        A("head", lf, lp, k=.02, soft=.003)
    for s in (-1, 1):
        _eye(m, hb, s, .150, .005, .086, .104, lid_col=ROSE2, iris=IRIS)
    m.box = ((-.60, HC[1] - .45, -.05), (.60, J[-1][1] + .22, HC[2] + .62))
    m.build(m.box, h=.010, cache=cache)
    m.floor = float(m.V[:, 2].min())
    m.mid_y = float((J[0][1] + J[-1][1]) / 2)
    return m


def chain(curve, head_at=None, n=400):
    """Nine joints, a segment apart, along a curve t -> (x, y, z) with t from 0 (neck) to 1; a curve longer than the
    body is used from its start."""
    ts = np.linspace(0, 1, n)
    pts = np.array([curve(t) for t in ts], np.float64)
    seg = np.linalg.norm(np.diff(pts, axis=0), axis=1)
    s = np.concatenate([[0], np.cumsum(seg)])
    out = [np.array([np.interp(min(i * SL, s[-1]), s, pts[:, k]) for k in range(3)]) for i in range(NJ + 1)]
    return out


def pose_worm(m, p):
    g = p.get
    Jp = g("spine")
    Jp = [np.asarray(v, np.float64) for v in (Jp if Jp is not None else m.J)]
    G = {}
    zprev = np.array([0, 0, 1.0])
    for i in range(NJ):
        d = Jp[i + 1] - Jp[i]
        d = d / max(np.linalg.norm(d), 1e-9)
        z = zprev - (zprev @ d) * d
        if np.linalg.norm(z) < 1e-3:
            z = np.array([0, -1.0, 0]) - (-d[1]) * d
        z /= np.linalg.norm(z)
        x = np.cross(d, z)
        R = np.stack([x, d, z], 1)
        G[f"s{i}"] = (R, Jp[i] - R @ m.J[i])
        zprev = z
    Rh = R3(*g("head", (0, 0, 0)))
    G["head"] = (Rh, Jp[0] - Rh @ m.J[0])
    return G


# ---------------------------------------------------------------- Cocoonrose
def build_pod(cache=None):
    m = Model("cocoonrose")
    m.kind, m.K = "cocoonrose", KINDS["cocoonrose"]
    I = Frame()
    B, A = m.bone, m.add
    BC, BR = np.array([0, 0, .66]), np.array([.43, .41, .62])
    HC, HR = np.array([0, -.03, .80]), np.array([.42, .40, .44])
    m.HC = HC
    B("root", None, (0, 0, .04))
    B("head", "root", (0, 0, .50))
    top = np.array([0, 0, 1.24])
    s1, s2, tip = top + [.03, 0, .16], top + [.13, 0, .27], top + [.40, -.02, .30]
    B("st0", "head", top)
    B("st1", "st0", s1)
    B("leaf", "st1", s2)
    m.stem, m.leaf_tip = (top, s1, s2), tip
    hb = Ball(I, HC, HR)
    f = m.face
    f.update(look=(0, 0), blink=0, eyes="open", mouth="shut")
    fp = bud_paint(hb, f, face_b=.035, mouth_b=-.165, sz=1.06, fr=(.30, .265))

    def pod_paint(P):
        q = (P - BC) / BR
        th = np.arctan2(q[:, 0], -q[:, 1])
        z = q[:, 2]
        pt = Paint(len(P), ROSE, .14)
        for j, (off, slope, z0) in enumerate(((.4, .22, -.62), (2.2, -.20, -.30), (-1.2, .24, -.02), (3.0, -.22, .30), (-.3, .20, .58), (1.8, -.18, .80))):  # petals wrapped round it, one over the next
            d = z - (z0 + slope * np.sin(th - off))
            pt.lay(np.clip(-d / .22, 0, 1) * np.clip(1 + d / .30, 0, 1) * (.30 if j % 2 else .45), ROSE3 if j % 2 else ROSE2, .14)
            pt.lay(edge(np.abs(d) - .014, .010), ROSE2, .14)
        pt.lay(np.clip((-.80 - z) / .15, 0, 1), GREEN, .16)  # the green cup it stands on
        front = fp(P)
        a, b = hb.ab(P)
        w = edge(smin(ell2(a, b, 0, .035, .34, .30), ell2(a, b, 0, -.14, .20, .14), .05), .02)[:, None] * (q[:, 1] < .2)[:, None]
        pt.c[:] = pt.c * (1 - w) + front * w
        return pt.c

    def body_w(P):
        t = np.clip((P[:, 2] - .30) / .40, 0, 1)
        t = t * t * (3 - 2 * t)
        return {"root": 1 - t, "head": t}
    A(body_w, lambda P: ellipsoid(P, BC, BR, I), pod_paint)
    A(body_w, lambda P: cone(P, BC + [0, 0, .30], BC + [0, 0, .60], .30, .07), pod_paint, k=.12)  # drawn in to a point at the top
    A(body_w, lambda P: cone(P, BC - [0, 0, .34], (0, 0, .07), .30, .12), pod_paint, k=.12)  # and to a rounded foot
    for sgn, z, r in ((1, .50, .25), (-1, .58, .23)):  # two petals folded back like a collar under the face
        c = np.array([sgn * .30, -.20, z])
        fr = Frame(tuple(c), rot(yaw=sgn * .75, pitch=.25, roll=sgn * .55))
        A(body_w, lambda P, fr=fr, r=r: ellipsoid(P, (0, 0, 0), (r, .050, r * .62), fr), flat(ROSE3, .14), k=.04)
    for s in (-1, 1):
        _eye(m, hb, s, .170, .020, .100, .120, lid_col=ROSE2, iris=IRIS)
    # the stem and its leaf
    A(lambda P: {"st0": np.clip(1 - (P[:, 2] - top[2]) / .16, 0, 1), "st1": np.clip((P[:, 2] - top[2]) / .16, 0, 1)}, lambda P: tube(P, [top - [0, 0, .05], s1, s2], [.045, .036, .030], .02), flat(GREEN2, .18), k=.04)
    lf, lp = leaf_shape(s2 - [.02, 0, .0], tip, .105, .026)
    A("leaf", lf, lp, k=.02, soft=.003)
    for j in range(5):  # sepals at the top of the pod
        a = j * math.tau / 5 + .3
        r0 = top + np.array([.04 * math.sin(a), .04 * math.cos(a), -.03])
        r1 = top + np.array([.21 * math.sin(a), .20 * math.cos(a), -.15])
        f_, p_ = leaf_shape(r0, r1, .060)
        A("head", f_, p_, k=.02, soft=.003)
    m.box = ((-.75, -.72, -.05), (.85, .72, 1.75))
    m.build(m.box, h=.010, cache=cache)
    m.floor = float(m.V[:, 2].min())
    m.mid_y = 0.0
    return m


def pose_pod(m, p):
    g = p.get
    x, y, z, yaw, pitch, roll = g("root", (0, 0, 0, 0, 0, 0))
    bp, br = g("bend", (0, 0))
    hy, hn, ht = g("head", (0, 0, 0))
    sp, sr = g("stem", (0, 0))
    lp, lr = g("leaf", (0, 0))
    local = {"head": R3(hy, bp + hn, br + ht), "st0": R3(0, sp * .5, sr * .5), "st1": R3(0, sp * .5, sr * .5), "leaf": R3(0, lp, lr)}
    return m.fk(local, (R3(yaw, pitch, roll), np.array([x, y, z], np.float64)))


# ---------------------------------------------------------------- Monarose
WINGS = [(w, s) for w in "ul" for s in (-1, 1)]


def build_fly(cache=None):
    m = Model("monarose")
    m.kind, m.K = "monarose", KINDS["monarose"]
    I = Frame()
    B, A = m.bone, m.add
    TC = np.array([0, 0, .86])  # thorax
    HC, HR = np.array([0, -.04, 1.30]), np.array([.36, .34, .34])
    m.HC, m.TC = HC, TC
    B("root", None, TC)
    B("belly", "root", TC + [0, .02, -.14])
    B("head", "root", TC + [0, 0, .20])
    hb = Ball(I, HC, HR)
    f = m.face
    f.update(look=(0, 0), blink=0, eyes="open", mouth="shut")

    def thorax_paint(P):
        pt = Paint(len(P), ROSE2, .14)
        pt.lay(edge(ell2(P[:, 0], P[:, 2], 0, TC[2] - .02, .10, .14), .03) * (P[:, 1] < 0), FACE, .10)  # a pale front
        return pt.c

    def belly_paint(P):
        z = P[:, 2]
        pt = Paint(len(P), ROSE2, .14)
        pt.lay(np.clip((np.sin((z - .2) * 34) - .1) / .3, 0, 1) * .85, "#b8446e", .14)  # rings
        pt.lay(np.clip((.34 - z) / .08, 0, 1), GREEN2, .16)  # a green tip, the last of the caterpillar
        return pt.c
    A("root", lambda P: ellipsoid(P, TC, (.165, .155, .215), I), thorax_paint)
    A(lambda P: {"belly": np.clip((TC[2] - .10 - P[:, 2]) / .14, 0, 1), "root": 1 - np.clip((TC[2] - .10 - P[:, 2]) / .14, 0, 1)},
      lambda P: tube(P, [TC + [0, .02, -.12], TC + [0, .05, -.36], TC + [0, .07, -.58]], [.135, .120, .060], .04), belly_paint, k=.07)
    # the head: the same rosebud
    hp = bud_paint(hb, f, face_b=-.03, mouth_b=-.172, sz=1.02)
    A("head", lambda P: ellipsoid(P, HC, HR, I), hp, k=.05)
    A("head", lambda P: cone(P, HC + [0, .01, .18], HC + [.015, .03, .455], .215, .030), hp, k=.11)
    A("head", lambda P: ellipsoid(P, HC + [.03, .03, .47], (.040, .034, .030), I), flat(ROSE2, .14), k=.02)
    for j in range(5):
        a = j * math.tau / 5 + .6
        r0 = HC + np.array([.10 * math.sin(a), .10 + .08 * math.cos(a), -.27])
        r1 = HC + np.array([.29 * math.sin(a), .12 + .25 * math.cos(a), -.20 + .04 * math.cos(a)])
        lf, lp = leaf_shape(r0, r1, .066)
        A("head", lf, lp, k=.02, soft=.003)
    for s in (-1, 1):
        _eye(m, hb, s, .165, .010, .094, .114, lid_col=ROSE2, iris=IRIS)
    m.feelers = {}
    for s in (-1, 1):  # feelers: two curled green stalks, a small bud at each tip
        a0 = HC + np.array([s * .16, .02, .27])
        a1, a2 = a0 + np.array([s * .10, .0, .20]), a0 + np.array([s * .25, -.02, .28])
        B(f"feel{s}", "head", a0)
        A(f"feel{s}", lambda P, pts=(a0, a1, a2): tube(P, pts, [.026, .022, .020], .02), flat(GREEN2, .18), k=.02)
        A(f"feel{s}", lambda P, a2=a2: ellipsoid(P, a2, (.050, .046, .054), I), flat(ROSE2, .14), k=.015)
        m.feelers[s] = (a0, a2)
    # wings: four rose petals, hinged on the back. Sculpted spread flat behind the body, facing the viewer
    m.wings = {}
    TH = .030

    def petal(P, c, rx, rz, th, notch):
        q = P - c
        cs, sn = math.cos(th), math.sin(th)
        u, v = q[:, 0] * cs + q[:, 2] * sn, -q[:, 0] * sn + q[:, 2] * cs
        w = rz * (1 - .25 * np.clip(u / rx, -1, 1))  # broader at its outer end, like a petal
        d2 = (np.hypot(u / rx, v / np.maximum(w, 1e-3)) - 1) * min(rx, rz)
        if notch:  # a soft notch in the outer edge, as a rose petal has
            d2 = np.maximum(d2, -(np.hypot(u - rx * 1.06, v) - rx * .16))
        return np.maximum(d2, np.abs(q[:, 1]) - TH) + 0 * u

    def wing_paint(c, rx, rz, th, s, upper):
        def paint(P):
            q = P - c
            cs, sn = math.cos(th), math.sin(th)
            u, v = (q[:, 0] * cs + q[:, 2] * sn) / rx, (-q[:, 0] * sn + q[:, 2] * cs) / rz
            r = np.hypot(u, v)
            pt = Paint(len(P), ROSE, .16)
            pt.lay(np.clip((r - .45) / .5, 0, 1) * .55, ROSE2, .16)  # deeper towards the edge
            pt.lay(np.clip(.9 - (u + 1) / .7, 0, 1) * .6, ROSE3, .16)  # pale where it joins the body
            ang = np.arctan2(v, u - .18)
            rr = np.hypot(u - .18, v)
            for k in range(-5, 6):  # veins fanning from the root
                pt.lay(edge(np.abs(v - k * .17 * (u + 1.0)) * rz - .006, .005) * np.clip(u + .9, 0, 1) * (1 - np.clip((.42 - rr) / .1, 0, 1)) * .35, ROSE2, .16)
            if upper:  # the swirl like an opening bud, which looks like a big eye
                pt.lay(edge((rr - .40) * rz, .010), FACE, .12)
                sp = np.abs(((ang - rr * 11.0) + math.pi) % math.tau - math.pi) / math.pi
                pt.lay(edge((rr - .36) * rz, .008) * np.clip((.42 - sp) / .12, 0, 1), ROSE2, .14)
                pt.lay(edge((rr - .10) * rz, .008), "#b8446e", .14)
            else:
                pt.lay(edge((np.hypot(u - .25, v) - .20) * rz, .010), FACE, .12)
                pt.lay(edge((np.hypot(u - .25, v) - .10) * rz, .008), ROSE2, .14)
            return pt.c
        return paint
    for w, s in WINGS:
        up = w == "u"
        hinge = TC + np.array([s * .09, .10, .08 if up else -.06])
        rx, rz = (.50, .40) if up else (.36, .31)
        th = (.52 if up else -.62)
        cs, sn = math.cos(th), math.sin(th)
        c = hinge + np.array([s * cs * rx * .92, 0, sn * rx * .92])
        tha = th if s > 0 else math.pi - th
        B(f"w{w}{s}", "root", hinge)
        A(f"w{w}{s}", lambda P, c=c, rx=rx, rz=rz, tha=tha, up=up: petal(P, c, rx, rz, tha, False), wing_paint(c, rx, rz, tha, s, up), k=.015, soft=.004)
        m.wings[(w, s)] = (hinge, c)
    # two small front legs to hold things with, and two feet that dangle
    m.arms = {}
    for s in (-1, 1):
        S = TC + np.array([s * .13, -.07, .05])
        d = np.array([s * .60, -.25, -.76])
        d = d / np.linalg.norm(d)
        L1 = L2 = .14
        E, Wr = S + L1 * d, S + (L1 + L2) * d
        B(f"armU{s}", "root", S)
        B(f"armF{s}", f"armU{s}", E)
        A(f"armU{s}", lambda P, S=S, E=E: cone(P, S, E, .050, .042), flat(ROSE2, .14), k=.03)
        A(f"armF{s}", lambda P, E=E, Wr=Wr: cone(P, E, Wr, .042, .040), flat(ROSE2, .14), k=.02)
        A(f"armF{s}", lambda P, Wr=Wr: ellipsoid(P, Wr, (.052, .050, .052), I), flat("#b8446e", .14), k=.02)
        m.arms[s] = dict(S=S, d=d, L1=L1, L2=L2, E=E, Wr=Wr)
        Fh = TC + np.array([s * .09, -.03, -.17])
        B(f"foot{s}", "root", Fh)
        A(f"foot{s}", lambda P, Fh=Fh, s=s: cone(P, Fh, Fh + np.array([s * .05, -.05, -.17]), .042, .034), flat(ROSE2, .14), k=.03)
        A(f"foot{s}", lambda P, Fh=Fh, s=s: ellipsoid(P, Fh + np.array([s * .055, -.08, -.19]), (.050, .066, .042), I), flat("#b8446e", .14), k=.02)
    m.box = ((-1.20, -.50, .18), (1.20, .50, HC[2] + .66))
    m.build(m.box, h=.010, cache=cache)
    # a flattened wing's weights leak onto the face next to it: the head keeps its own
    names = list(m.bones)
    q = (m.V - HC) / (HR * 1.08)
    inside = (np.linalg.norm(q, axis=1) < 1) | (np.abs(m.V[:, 0]) < .20) & (np.abs(m.V[:, 1] - .0) < .09) & (m.V[:, 2] < TC[2] + .2) & (m.V[:, 1] < .06)
    for w, s in WINGS:
        m.W[inside, names.index(f"w{w}{s}")] = 0
    m.W /= np.maximum(m.W.sum(1, keepdims=True), 1e-9)
    m.floor = 0.0
    m.mid_y = 0.0
    return m


def pose_fly(m, p):
    g = p.get
    x, y, z, yaw, pitch, roll = g("root", (0, 0, 0, 0, 0, 0))
    local = {"head": R3(*g("head", (0, 0, 0))), "belly": R3(0, g("belly", 0), 0)}
    for w, s in WINGS:
        local[f"w{w}{s}"] = R3(yaw=-s * g("wings", {}).get((w, s), 0.0))
    for s in (-1, 1):
        out, back = g("feelers", {}).get(s, (0, 0))
        local[f"feel{s}"] = R3(pitch=back, roll=s * out)
        local[f"foot{s}"] = R3(pitch=g("feet", 0.0) * (1 if s > 0 else .8))
    Rr = R3(yaw, pitch, roll)
    G = m.fk(local, (Rr, np.array([x, y, z], np.float64)))
    Rc, tc = G["root"]
    for s in (-1, 1):
        a = m.arms[s]
        want = g("arm", {}).get(s)
        if want is None:
            continue
        S = Rc @ a["S"] + tc
        T = S + Rc @ np.asarray(want, np.float64)
        if s in g("arm_at", {}):
            T = np.asarray(g("arm_at")[s], np.float64)
        El, T = reach(S, T, a["L1"], a["L2"], Rc @ np.array([s * .8, .3, -.5]))
        Ru = between(Rc @ a["d"], El - S) @ Rc
        Rf = between(Ru @ a["d"], T - El) @ Ru
        m.rehang(G, f"armU{s}", Ru, (f"armF{s}",))
        m.rehang(G, f"armF{s}", Rf)
    return G


BUILD = {"inchrose": build_worm, "cocoonrose": build_pod, "monarose": build_fly}
POSE = {"inchrose": pose_worm, "cocoonrose": pose_pod, "monarose": pose_fly}


def build(kind="inchrose", cache=None):
    return BUILD[kind](cache)


def pose(m, p=None):
    p = p or {}
    G = POSE[m.kind](m, p)
    g = p.get
    m.face.update(look=g("look", (0, 0)), blink=g("blink", 0), eyes=g("eyes", "open"), mouth=g("mouth", "shut"))
    V, A = m.skin(G)
    m.G = G
    m.dz = 0.0
    if g("ground", m.kind != "monarose"):
        m.dz = float(m.floor - V[:, 2].min())
        V[:, 2] += m.dz
    return V, A
