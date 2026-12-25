"""Shared parts for Camellia's critters on the raccoon's rig (same bones, same pose keys, so film.py plays them)."""
import math
import numpy as np
from model import *
from raccoon import _eye, joint, pose, SHAPES  # noqa: F401
__all__ = [n for n in dir() if not n.startswith("__")] + ["_eye", "I", "skeleton", "tail_w", "mouth", "arm", "leg", "scales"]

I = Frame()


def skeleton(m, ARM, hips=(0, 0, .40), chest=(0, 0, .58), head=(0, 0, .92), ears=None, legs=None, tail=None):
    """The raccoon's bones, placed for this critter. ears {s: at}; legs {s: (hip, ankle)}; tail: 13 points."""
    B = m.bone
    B("hips", None, hips)
    B("chest", "hips", chest)
    B("head", "chest", head)
    for s in (-1, 1):
        a = ARM[s]
        a["E"] = a["S"] + a["L1"] * a["d"]
        a["Wr"] = a["E"] + a["L2"] * a["d"]
        B(f"ear{s}", "head", ears[s])
        B(f"armU{s}", "chest", a["S"])
        B(f"armF{s}", f"armU{s}", a["E"])
        B(f"hand{s}", f"armF{s}", a["Wr"])
        B(f"legU{s}", "hips", legs[s][0])
        B(f"foot{s}", f"legU{s}", legs[s][1])
    for i in range(4):
        B(f"tail{i}", "hips" if i == 0 else f"tail{i - 1}", tail[i * 3])
    m.face.update(look=(0, 0), blink=0, eyes="open", mouth="shut")
    m.arms, m.tall = ARM, 2.0


def tail_w(tp):
    def w(P):
        t = along(P, tp) * 4
        return {f"tail{i}": np.clip(1 - np.abs(t - (i + .9)) / 1.0, 0, 1) if i < 3 else np.clip(t - 2.9, 0, 1) for i in range(4)}
    return w


def mouth(pt, f, a, b, y, w=.062, dip=.022, col="#3a2430", open_r=(.055, .06)):
    """A small cat smile at height y on the face map, or an open happy mouth."""
    if f["mouth"] == "open":
        d = np.maximum(ell2(a, b, 0, y - .03, open_r[0], open_r[1]), b - y)
        pt.lay(edge(d), "#5b1f2b")
        pt.lay(edge(np.maximum(ell2(a, b, 0, y - .07, open_r[0] * .62, open_r[1] * .4), d)), "#f08a96")
    else:
        c = curve2([(-w, y + .003), (-w / 2, y - dip), (0, y), (w / 2, y - dip), (w, y + .003)])
        pt.lay(edge(line2(a, b, c) - .010), col)


def arm(m, s, paint, r=(.10, .088, .08), palm=(.09, .066, .09), pad="#f2a0ae", toe=(.072, .038, .034), toe_paint=None, hand_paint=None, ntoe=4, kS=None, claw=None):
    """Upper arm, forearm, a round palm with a pad on its back-facing side, and toes side by side."""
    a = m.arms[s]
    S, E, Wr, d = a["S"], a["E"], a["Wr"], a["d"]
    A = m.add
    A(f"armU{s}", lambda P: cone(P, S, E, r[0], r[1]), paint, k=kS or joint(S, .09, .15))
    A(f"armF{s}", lambda P: cone(P, E, Wr, r[1], r[2]), paint, k=.045)
    pc = Wr + .055 * d
    base_col = hand_paint or paint

    def pad_paint(P):
        q = P - pc
        lat = np.linalg.norm(q - np.outer(q @ d, d) - np.outer(q[:, 1], [0, 1, 0]), axis=1)
        c = base_col(P).copy()
        if pad:
            al = (edge(np.hypot((q @ d) / .05, lat / .045) * .045 - .042, .008) * (q[:, 1] > .02))[:, None]
            c[:, :3] = c[:, :3] * (1 - al) + hexc(pad) * al
        return c
    A(f"hand{s}", lambda P: ellipsoid(P, pc, palm), pad_paint, k=.04)
    m.sc.short.append((pc + .05 * d, .10))
    w = np.array([s * abs(d[2]), 0, abs(d[0])]) if abs(d[0]) > 1e-3 else np.array([1.0, 0, 0])
    a["toes"] = []
    for i in range(4):
        j = min(i, ntoe - 1)
        u = (j - (ntoe - 1) / 2) / max((ntoe - 1) / 2, 1)
        base = pc + (palm[0] * .55 - .012 * u * u) * d + u * palm[0] * .66 * w
        tip = base + (toe[0] - .012 * u * u) * (d + u * .35 * w)
        m.bone(f"toe{s}{i}", f"hand{s}", base)
        a["toes"].append((base, tip))
        if i < ntoe:
            tp_ = toe_paint or base_col
            A(f"toe{s}{i}", lambda P, base=base, tip=tip: cone(P, base, tip, toe[1], toe[2]), tp_, k=.014)
            if claw:
                ct = tip + .05 * d + np.array([0, .02, 0])
                A(f"toe{s}{i}", lambda P, tip=tip, ct=ct: cone(P, tip, ct, toe[2] * .55, .008), flat(claw, .25), k=.006, soft=.003)


def leg(m, s, H, An, paint, r=(.15, .128), foot=(.125, .19, .075), foot_paint=None, toes=3, toe_r=(.048, .058, .048), toe_paint=None, fy=-.09, claw=None):
    H, An = np.asarray(H, float), np.asarray(An, float)
    A = m.add
    fp = foot_paint or paint
    A(f"legU{s}", lambda P: cone(P, H, An, r[0], r[1]), paint, k=joint(H, .10, .2))
    fc = (An[0], An[1] + fy, foot[2])
    A(f"foot{s}", lambda P: ellipsoid(P, fc, foot, I), fp, k=.05)
    m.sc.short.append((np.array([An[0], An[1] + fy - .10, .07]), .10))
    for j in range(toes):
        dx = (j - (toes - 1) / 2) * foot[0] * .6
        c = (An[0] + dx, An[1] + fy - foot[1] * .87, toe_r[2] * 1.3)
        A(f"foot{s}", lambda P, c=c: ellipsoid(P, c, toe_r, I), toe_paint or fp, k=.02)
        if claw:
            A(f"foot{s}", lambda P, c=c: cone(P, np.array(c), np.array(c) + (0, -.075, -.02), toe_r[0] * .55, .008), flat(claw, .25), k=.006, soft=.003)


def pflat(col, gloss=0.0):
    return flat(col, gloss)


def scales(a, b, ca=.11, cb=.09):
    """A pine cone's overlapping scales on a map (a round, b up): returns t (0 at a scale's lower lip, rising up it)."""
    v = b / cb
    row = np.floor(v)
    u = (a / ca + .5 * (row % 2)) % 1 - .5
    fz = v - row
    lip = .55 * 4 * u * u
    t = fz - lip
    return np.where(t < 0, t + 1 - .0, t)
__all__ = [n for n in dir() if not n.startswith("__")]
