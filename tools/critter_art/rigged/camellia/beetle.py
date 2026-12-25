"""Fernbeetle and Frondrhino (KIND=fernbeetle|frondrhino): a round little beetle with a curled fern frond on its head,
and the rhino beetle it grows into, the frond unrolled into a tall crest behind a forked horn. A real beetle's build:
head, collar, two shut wing cases with a seam, and six jointed legs it walks on. Its own rig (not the raccoon's)."""
import os
import math
import numpy as np
from model import *
from raccoon import _eye, SHAPES  # noqa: F401
from ckit import mouth

KIND = os.environ.get("KIND", "fernbeetle")
BIG = KIND == "frondrhino"
NAME, GAIT = KIND, "six"
TALL = 1.78 if BIG else 1.50
GREEN, GREEN2, DARK, VEIN, HEAD, HEADLT, BLUSH, FERN, FERN2, HORN = "#3fa86f", "#2c8558", "#1f5a42", "#a5e07a", "#2f8a60", "#58b888", "#f29aa8", "#8bd45e", "#5fae48", "#17463a"
FUR = None
I = Frame()
HZ = .14 if BIG else 0.0  # the grown beetle stands taller
HC, HR = (0, -.44, .80 + HZ), ((.42, .40, .40) if BIG else (.47, .43, .43))
SC, SR = ((0, .40, .98), (.70, .86, .64)) if BIG else ((0, .30, .76), (.54, .62, .47))
LEGS = {}
for s in (-1, 1):
    for i, (y, dy) in enumerate(((-.16, -.20), (.18, .02), (.52, .22))):
        hip = np.array([s * .30, y, .52 + HZ])
        knee = np.array([s * (.74 if BIG else .62), y + dy * .6, .50 + 2.2 * HZ])
        foot = np.array([s * ((.70 if i != 1 else .76) + (.16 if BIG else 0)), y + dy * (1.25 if BIG else 1), .0])
        LEGS[(s, i)] = dict(H=hip, K=knee, F=foot, L1=float(np.linalg.norm(knee - hip)), L2=float(np.linalg.norm(foot - knee)))
FERN_AT = np.array([0, .66, 1.50]) if BIG else np.array([0, -.36, 1.18])  # the grown beetle fans its fronds from its back
KO_UP, KO_FOLD = (.50, 3.4) if BIG else (0.0, .8)  # on its back the grown beetle rests on its shoulder horn, fronds folded flat
VIEWS = ((0.0, 0), (.6, 0), (1.45, 0), (math.pi * .82, 0), (.45, 1))


def build(cache=None):
    m = Model(NAME)
    hb = Ball(I, HC, HR)
    B = m.bone
    B("body", None, (0, .1, .70 + HZ))
    B("head", "body", (0, -.14, .78 + HZ))
    B("fern", "body" if BIG else "head", FERN_AT)
    B("fern2", "fern", FERN_AT + (0, 0, .34))
    for s in (-1, 1):
        B(f"ant{s}", "head", (s * .20, -.56, 1.16 + HZ))
        for i in range(3):
            L = LEGS[(s, i)]
            B(f"legU{s}{i}", "body", L["H"])
            B(f"legF{s}{i}", f"legU{s}{i}", L["K"])
    f = m.face
    f.update(look=(0, 0), blink=0, eyes="open", mouth="shut")
    A = m.add

    def shell_paint(P):
        x, y, z = P[:, 0], P[:, 1] - SC[1], P[:, 2]
        pt = Paint(len(P), GREEN, .45)
        pt.lay(np.clip((.70 + HZ - z) / .35, 0, 1) * .8, GREEN2, .45)
        u = (y + .55 * np.abs(x) + 2) % .22 - .11  # veins, as on a fern
        pt.lay(.9 * edge(np.abs(u) - .014, .008) * edge(.07 - np.abs(x), .02) * edge(.60 + HZ - z, .05) * edge(np.abs(x) - (SR[0] - .12), .05) * edge(y - SR[1] * .50, .06), VEIN, .45)
        pt.lay(edge(np.abs(x) - .013, .006), DARK, .3)  # the seam between the wing cases
        pt.lay(edge(z - .50 - HZ, .02), DARK, .2)  # its underside
        return pt.c

    def head_paint(P):
        a, b = hb.ab(P)
        xx = np.abs(a)
        pt = Paint(len(P), HEAD, .10)
        pt.lay(.75 * edge(ell2(xx, b, 0, -.10, .34, .26), .08), HEADLT, .10)
        pt.lay(.85 * edge(ell2(xx, b, .33, -.17, .085, .05), .035), BLUSH, .10)
        mouth(pt, f, a, b, -.185, w=.055, dip=.022, col="#0f3024")
        return pt.c

    A("body", lambda P: np.maximum(ellipsoid(P, SC, SR, I), .44 + HZ - P[:, 2]), shell_paint, k=.03)
    A("body", lambda P: ellipsoid(P, (0, -.10, .76 + HZ * 1.6), (.50, .34, .50) if BIG else (.44, .30, .38), I), flat(DARK, .35), k=.05)  # the collar
    A("head", lambda P: ellipsoid(P, HC, HR, I), head_paint, k=.03)
    for s in (-1, 1):
        A("head", lambda P, s=s: ellipsoid(P, (s * .21, -.50, .70 + HZ), (.26, .25, .21), I), head_paint, k=.18)
        _eye(m, hb, s, .225, .05, .118, .142, lid_col=HEAD, iris=("#123a2a", "#3fa878"))
        base, tip = np.array([s * .20, -.56, 1.16 + HZ]), np.array([s * .34, -.70, 1.42 + HZ])
        A(f"ant{s}", lambda P, base=base, tip=tip: cone(P, base - (0, 0, .05), tip, .030, .024), flat(DARK, .2), k=.03)
        A(f"ant{s}", lambda P, tip=tip: ellipsoid(P, tip, (.05, .05, .05), I), flat(DARK, .2), k=.02)
        for i in range(3):
            L = LEGS[(s, i)]
            H, K, Ft = L["H"], L["K"], L["F"]
            A(f"legU{s}{i}", lambda P, H=H, K=K: cone(P, H, K, .082 + HZ * .25, .068 + HZ * .2), flat(DARK, .3), k=.04)
            A(f"legF{s}{i}", lambda P, K=K, Ft=Ft: cone(P, K, Ft + (0, 0, .05), .068 + HZ * .2, .052 + HZ * .15), flat(DARK, .3), k=.02)
            A(f"legF{s}{i}", lambda P, Ft=Ft, s=s: ellipsoid(P, Ft + (s * .03, -.03, .04), (.085, .095, .05), I), flat(HORN, .3), k=.03)
    if BIG:
        # a rhinoceros beetle's two horns: a short one up from the nose, a long one arching forward from its shoulders
        hp = spline([(0, -.58, 1.02 + HZ), (0, -.84, 1.04 + HZ), (0, -1.02, 1.22 + HZ), (0, -1.04, 1.44 + HZ)], 8)
        A("head", lambda P: tube(P, hp, np.linspace(.12, .055, 9), .0), flat(HORN, .35), k=.06)
        tp_ = spline([(0, -.02, 1.38), (0, -.30, 1.86), (0, -.78, 2.02), (0, -1.12, 1.84)], 10)
        A("body", lambda P: tube(P, tp_, np.linspace(.15, .06, 11), .0), flat(HORN, .35), k=.08)
        for s in (-1, 1):
            A("body", lambda P, s=s: cone(P, np.asarray(tp_[-1]), np.asarray(tp_[-1]) + (s * .14, -.10, -.06), .065, .03), flat(HORN, .35), k=.03)
            A("body", lambda P, s=s: cone(P, (s * .40, .05, 1.36), (s * .62, -.02, 1.62), .10, .03), flat(HORN, .35), k=.05)  # shoulder spikes
        # the fern, unrolled: three tall fronds fanned from its back like a tail
        def fern_w(P):
            t = np.clip((P[:, 2] - FERN_AT[2] - .25) / .3, 0, 1)
            return {"fern": 1 - t, "fern2": t}
        for q, (lean, hgt) in enumerate(((-.62, .78), (0, 1.0), (.62, .78))):
            dirv = np.array([math.sin(lean), .30, math.cos(lean)])
            top = FERN_AT + dirv * hgt
            st = spline([tuple(FERN_AT - (0, .05, .16)), tuple(FERN_AT + dirv * hgt * .45), tuple(top)], 8)
            A(fern_w, lambda P, st=st: tube(P, st, np.linspace(.050, .026, 9), .0), flat(FERN2, .08), k=.03)
            for j in range(6):
                t = .18 + j * .14
                c = FERN_AT + dirv * hgt * t
                ln = .30 * (1 - .62 * t) + .04
                for s in (-1, 1):
                    fr = Frame(tuple(c), rot(roll=lean + s * (.95 - .25 * t)))
                    A(fern_w, lambda P, fr=fr, ln=ln: ellipsoid(P, (0, 0, ln * .55), (.062, .028, ln * .55), fr), flat(FERN if j % 2 else "#74c458", .08), k=.02, soft=.004)
            A(fern_w, lambda P, top=top, lean=lean: ellipsoid(P, (0, 0, .05), (.05, .028, .10), Frame(tuple(top), rot(roll=lean))), flat(FERN, .08), k=.02, soft=.004)
    else:
        A("head", lambda P: ellipsoid(P, (0, -.70, 1.14), (.075, .08, .085), I), flat(HORN, .35), k=.04)  # a nub where the horn will grow
        # the fern, still curled: a stalk and a fiddlehead spiral
        pts = [tuple(FERN_AT - (0, 0, .08)), tuple(FERN_AT + (.0, 0, .22))]
        for q in range(15):
            ang = -math.pi / 2 + q * .52
            r = .22 * (1 - q / 19)
            pts.append((FERN_AT[0] + .22 + r * math.cos(ang + math.pi / 2 + .0) - .0, FERN_AT[1], FERN_AT[2] + .42 + r * math.sin(ang + math.pi / 2)))
        pts = [pts[0], pts[1]] + [(FERN_AT[0] + .21 - r_ * math.cos(a_), FERN_AT[1], FERN_AT[2] + .42 + r_ * math.sin(a_)) for a_, r_ in ((q * .50, .21 * (1 - q / 17)) for q in range(15))]
        sp = spline(pts, 40)

        def fern_w(P):
            t = np.clip((P[:, 2] - FERN_AT[2] - .12) / .2, 0, 1)
            return {"fern": 1 - t, "fern2": t}
        A(fern_w, lambda P: tube(P, sp, np.linspace(.062, .034, 41), .0), flat(FERN, .08), k=.012, soft=.004)
    m.box = ((-1.25, -1.30, -.03), (1.25, 1.40, 2.75))
    m.tall = 2.0
    return m.build(m.box, cache=cache)


def pose(m, p=None):
    """p: body (x, y, z, yaw, pitch, roll) - pitch > 0 rears its front up; head (yaw, nod, tilt); fern (sway, nod);
    ant {side: tip}; feet {(side, i): where that foot is, in the world before the camera turn} (default: planted
    where it stands); and the face (look, blink, eyes, mouth)."""
    p = p or {}
    g = p.get
    bx, by, bz, yaw, pitch, roll = g("body", (0, 0, 0, 0, 0, 0))
    sway, fnod = g("fern", (0, 0))
    local = {"body": rot(yaw=yaw, pitch=-pitch, roll=roll), "head": rot(*g("head", (0, 0, 0))), "fern": rot(roll=sway * .6, pitch=fnod * .38), "fern2": rot(roll=sway * .6, pitch=fnod * .38)}
    for s in (-1, 1):
        local[f"ant{s}"] = rot(roll=s * g("ant", {}).get(s, 0), pitch=-abs(g("ant", {}).get(s, 0)) * .5)
    G = m.fk(local, (np.eye(3), np.array([bx, by, bz], np.float64)))
    Rb, tb = G["body"]
    feet = g("feet", {})
    for key, L in LEGS.items():
        s, i = key
        Hw = Rb @ L["H"] + tb
        T = np.asarray(feet.get(key, L["F"]), np.float64)
        if key in g("feet_rel", {}):  # carried with the body (in the air, on its back): an offset from where it stands
            T = Rb @ (L["F"] + np.asarray(g("feet_rel")[key], np.float64)) + tb
        pole = Rb @ np.array([s * 1.0, 0, 1.2])
        Kn, T = reach(Hw, T, L["L1"], L["L2"], pole)
        Ru = between(Rb @ (L["K"] - L["H"]), Kn - Hw) @ Rb
        Rf = between(Ru @ (L["F"] - L["K"]), T - Kn) @ Ru
        m.rehang(G, f"legU{s}{i}", Ru, [f"legF{s}{i}"])
        m.rehang(G, f"legF{s}{i}", Rf)
    m.face.update(look=g("look", (0, 0)), blink=g("blink", 0), eyes=g("eyes", "open"), mouth=g("mouth", "shut"))
    return m.skin(G)


def HELLO(m):
    """Reared up a little, a front foot waving."""
    L = LEGS[(-1, 0)]
    return {"body": (0, 0, .05, 0, .22, 0), "head": (0, -.1, .08), "fern": (.3, 0), "ant": {-1: .3, 1: .2},
            "feet": {(-1, 0): tuple(L["H"] + (-.50, -.26, .56)), (1, 0): tuple(LEGS[(1, 0)]["F"] + (0, .02, 0))}, "eyes": "happy", "mouth": "open"}
