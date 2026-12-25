"""tsnake.py: Sylvaroot, the forest Guardian: a serpent of roots and moss. Bark body with a moss back, two twig antlers
with a leaf each and a leaf sprout at its tail tip. Its own rig: a chain of ten ground bones behind a raised neck and head.
Pose keys: root (x, y, z, yaw, pitch, roll); coil 0..1 (0 = stretched out behind it, 1 = curled in a ring beside it);
wave (phase, radians) and amp (size) of the slither that runs down the body; neck (pitch forward, yaw, roll);
head (yaw, pitch, roll); rear (how far the front of the body lifts off the ground, radians); tail (yaw, up) for the tip;
look, blink, eyes, mouth ("shut", "open", "smile")."""
import math
import numpy as np
from model import *
from seal import _eye, R3
from tfloat import _mouth, PINK

A3 = lambda *v: np.array(v, np.float64)
FUR = {"length": .030, "count": 9000, "kids": 10}
KINDS = {"sylvaroot": dict(scale=1.0, fur=FUR)}
NB, SEG = 10, .21
RAD = [.185, .185, .18, .17, .16, .145, .13, .11, .09, .07, .045]
COIL = [.50, .62, .70, .76, .82, .88, .94, 1.00, 1.05]  # yaw of joints 1..9 at coil = 1


def build(kind="sylvaroot", cache=None):
    m = Model("sylvaroot")
    I = Frame()
    B, A = m.bone, m.add
    bark, dark, belly, moss, moss2, leaf, face = "#8a5f3c", "#5f3f28", "#e6cf9f", "#6fae4a", "#4f8f3a", "#8fd060", "#b98a5c"
    pts = [A3(0, j * SEG, RAD[j]) for j in range(NB + 1)]
    for j in range(NB):
        B(f"b{j}", None if j == 0 else f"b{j - 1}", pts[j])
    H = A3(0, -.20, .90)
    HR = A3(.37, .34, .33)
    N0 = pts[0] + A3(0, -.02, .02)
    N1 = A3(0, -.15, .46)
    B("neck", "b0", N0)
    B("neck1", "neck", N1)
    B("head", "neck1", H - A3(0, -.04, .22))
    hb = Ball(I, H, HR)
    f = m.face
    f.update(look=(0, 0), blink=0, eyes="open", mouth="shut")

    def skin_paint(P, front=None):
        z = P[:, 2]
        pt = Paint(len(P), bark, .06)
        grain = np.sin(P[:, 1] * 30 + 3 * np.sin(P[:, 0] * 9 + z * 7))
        pt.lay(edge(.55 - grain, .25) * .55, dark, .06)  # root grain rings
        return pt

    def body_paint(P):
        pt = skin_paint(P)
        j = np.clip(P[:, 1] / SEG, 0, NB)
        r = np.interp(j, np.arange(NB + 1), RAD)
        up = (P[:, 2] - r) / np.maximum(r, 1e-3)
        pt.lay(np.clip((-up - .35) / .3, 0, 1), belly, .06)
        wob = .12 * np.sin(P[:, 1] * 17)
        pt.lay(np.clip((up - .30 + wob) / .18, 0, 1) * (P[:, 1] < NB * SEG - .16), moss, .0)
        pt.lay(np.clip((up - .75) / .15, 0, 1) * edge(np.sin(P[:, 1] * 24) - .5, .3) * (P[:, 1] < NB * SEG - .2), moss2, .0)
        return pt.c

    def body_w(P):
        t = P[:, 1] / SEG
        return {f"b{j}": np.clip(1 - np.abs(t - (j + .5)), 0, 1) if 0 < j < NB - 1 else (np.clip(1.5 - t, 0, 1) if j == 0 else np.clip(t - (NB - 1.5), 0, 1)) for j in range(NB)}
    A(body_w, lambda P: tube(P, pts, RAD, .08), body_paint)
    # neck: rises from the first ground bone to the head

    def neck_paint(P):
        pt = skin_paint(P)
        pt.lay(np.clip((-(P[:, 1]) - .06 - .10 * (P[:, 2] - .5)) / .08, 0, 1) * .9, belly, .06)
        pt.lay(np.clip((P[:, 1] + .02 - .10 * (P[:, 2] - .5)) / .08, 0, 1), moss, .0)
        return pt.c
    A("neck", lambda P: cone(P, N0, N1, .20, .19), neck_paint, k=.10)
    A("neck1", lambda P: cone(P, N1, H - A3(0, -.02, .12), .19, .185), neck_paint, k=.10)

    def head_paint(P):
        a, b = hb.ab(P)
        x = np.abs(a)
        pt = skin_paint(P)
        frontm = np.clip((-(P[:, 1] - H[1]) + .02) / .06, 0, 1)
        pt.lay(frontm * edge(ell2(a, b, 0, -.06, .30, .26), .06), face, .06)
        pt.lay(frontm * edge(ell2(a, b, 0, -.15, .17, .12), .04), belly, .06)
        pt.lay(frontm * .8 * edge(ell2(x, b, .235, -.085, .062, .040), .03), PINK)
        for s in (-.035, .035):  # two small nostrils
            pt.lay(frontm * edge(ell2(a, b, s, -.055, .010, .013), .004), dark)
        _mouth(pt, a, b, f, -.125, "#4a2f1e")
        top = (P[:, 2] - H[2]) / HR[2]
        pt.lay(np.clip((top - .52 + .10 * np.sin(P[:, 0] * 22)) / .14, 0, 1) * np.clip((P[:, 1] - H[1] + .26) / .08, 0, 1), moss, .0)  # a moss cap
        return pt.c
    A("head", lambda P: ellipsoid(P, H, HR, I), head_paint, k=.08)
    for s in (-1, 1):
        _eye(m, hb, s, .160, .045, .098, .118, face)
        # twig antlers with a leaf
        a0 = H + A3(s * .17, .02, .26)
        a1 = a0 + A3(s * .08, .0, .16)
        a2 = a1 + A3(s * .10, .0, .10)
        a3 = a1 + A3(-s * .02, .0, .13)
        B(f"twig{s}", "head", a0)
        A(f"twig{s}", lambda P, a0=a0, a1=a1, a2=a2, a3=a3: np.minimum(tube(P, (a0 - A3(0, 0, .05), a1, a2), [.040, .032, .020], .02), cone(P, a1, a3, .028, .018)), flat(dark, .06), k=.03)
        lf = Frame(a2 + A3(s * .055, 0, .045), rot(roll=-s * .6))
        A(f"twig{s}", lambda P, lf=lf: ellipsoid(P, (0, 0, 0), (.085, .028, .048), lf), flat(leaf, .12), k=.01)
    # the sprout at its tail tip: two leaves
    T = pts[NB]
    B("sprout", f"b{NB - 1}", T)
    for s in (-1, 1):
        lf = Frame(T + A3(s * .06, .03, .10), rot(roll=s * .6))
        A("sprout", lambda P, lf=lf: ellipsoid(P, (0, 0, 0), (.045, .026, .095), lf), flat(leaf, .12), k=.03)
    m.pts, m.H = pts, H
    m.box = ((-.75, -.70, -.02), (.75, NB * SEG + .25, 1.75))
    m.tall = 1.36
    m.kind, m.K = kind, KINDS[kind]
    m.build(m.box, h=.010, cache=cache)
    m.mid_y = 0.0
    return m


def pose(m, p=None):
    p = p or {}
    g = p.get
    x, y, z, yaw, pitch, roll = g("root", (0, 0, 0, 0, 0, 0))
    coil, wave, amp, rear = g("coil", 1.0), g("wave", 0.0), g("amp", 0.0), g("rear", 0.0)
    side = g("side", 1)
    local = {}
    for j in range(1, NB):
        a = side * coil * COIL[j - 1] + amp * math.sin(wave - j * .95) * min(1.0, .45 + j * .12)
        local[f"b{j}"] = R3(yaw=a)
    ty, tu = g("tail", (0, 0))
    for j in (NB - 3, NB - 2):
        local[f"b{j}"] = local[f"b{j}"] @ R3(pitch=tu * .45)
    local[f"b{NB - 1}"] = local[f"b{NB - 1}"] @ R3(yaw=ty, pitch=tu)
    local["sprout"] = R3(yaw=ty * .5, pitch=tu * .6)
    np_, ny, nr = g("neck", (0, 0, 0))
    local["neck"] = R3(yaw=ny * .5, pitch=np_ * .5 - rear * .3, roll=nr * .5)
    local["neck1"] = R3(yaw=ny * .5, pitch=np_ * .5, roll=nr * .5)
    hy, hp, hr = g("head", (0, 0, 0))
    local["head"] = R3(yaw=hy, pitch=hp - np_ * .8 + rear * .2, roll=hr)
    for s in (-1, 1):
        local[f"twig{s}"] = R3(roll=-s * g("twigs", 0.0))
    Rr = R3(yaw, pitch, roll)
    G = m.fk(local, (Rr, np.array([x, y, z])))
    m.face.update(look=g("look", (0, 0)), blink=g("blink", 0), eyes=g("eyes", "open"), mouth=g("mouth", "shut"))
    V, A = m.skin(G)
    m.G = G
    return V, A
