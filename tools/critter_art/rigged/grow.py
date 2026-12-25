"""grow.py: change a built critter's own build, so each stage of a family has its own body. grow() lengthens the
trunk (or a snail's neck): everything carried above the trunk rides up by dz, the trunk between z0 and z1 stretches
smoothly, and it can be made broader or slimmer. Bones, arms, the short-fur marks and the paint follow."""
import numpy as np
from scipy.spatial import cKDTree

UP = ("head", "ear", "arm", "hand", "toe")


def grow(m, dz, z0, z1, wide=1.0, up=UP, arms=None, tall=True, mid=("chest",)):
    names = list(m.bones)
    V0 = m.V.copy()
    wu = m.W[:, [i for i, n in enumerate(names) if n.startswith(up)]].sum(1)
    sm = lambda z: (lambda t: t * t * (3 - 2 * t))(np.clip((np.asarray(z, np.float32) - z0) / (z1 - z0), 0, 1))
    wc = m.W[:, [i for i, n in enumerate(names) if n.startswith(mid)]].sum(1)
    s = wu + wc * sm(V0[:, 2])
    D = np.zeros_like(V0)
    D[:, 2] = dz * s
    bump = m.W[:, [i for i, n in enumerate(names) if n in ("chest", "hips")]].sum(1) * np.sin(np.pi * np.clip((V0[:, 2] - z0 + .15) / (z1 - z0 + .30), 0, 1)) ** 2
    D[:, :2] = V0[:, :2] * ((wide - 1) * bump)[:, None]
    m.V = (V0 + D).astype(np.float32)
    for n, (par, at) in list(m.bones.items()):
        at = np.array(at, np.float64)
        at[2] += dz * (1.0 if n.startswith(up) else float(sm(at[2])) if n.startswith(mid) else 0.0)
        m.bones[n] = (par, at)
    for a in (arms or {}).values():
        for k in ("S", "E", "Wr"):
            a[k] = np.asarray(a[k], np.float32) + np.array([0, 0, dz], np.float32)
        a["toes"] = [(b + np.array([0, 0, dz], np.float32), t + np.array([0, 0, dz], np.float32)) for b, t in a.get("toes", [])]
    tree = cKDTree(m.V)
    col0 = m.sc.colour
    m.sc.colour = lambda P: col0(np.asarray(P, np.float32) - D[tree.query(np.asarray(P, np.float32))[1]])
    t0 = cKDTree(V0)
    m.sc.short = [(np.asarray(c, np.float32) + D[t0.query(np.asarray(c, np.float32))[1]], r) for c, r in m.sc.short]
    m.head_dz = getattr(m, 'head_dz', 0.0) + dz
    if tall:
        m.tall = m.tall + dz
    return m
