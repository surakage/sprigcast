"""Signed distance shapes in numpy: critters built as one continuous smooth surface (blended joints, sculpted faces),
then turned into a mesh with marching cubes. A pose is just a different set of shapes, re-meshed, so nothing pinches."""
import numpy as np

F = np.float32


def hexc(h):
    h = h.lstrip("#")
    c = np.array([int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)], F)
    return np.where(c <= .04045, c / 12.92, ((c + .055) / 1.055) ** 2.4).astype(F)  # linear


def rot(yaw=0.0, pitch=0.0, roll=0.0):
    """z (turn), x (nod), y (tilt), applied roll, pitch, then yaw."""
    cz, sz, cx, sx, cy, sy = np.cos(yaw), np.sin(yaw), np.cos(pitch), np.sin(pitch), np.cos(roll), np.sin(roll)
    Z = np.array([[cz, -sz, 0], [sz, cz, 0], [0, 0, 1]], F)
    X = np.array([[1, 0, 0], [0, cx, -sx], [0, sx, cx]], F)
    Y = np.array([[cy, 0, sy], [0, 1, 0], [-sy, 0, cy]], F)
    return Z @ X @ Y


class Frame:
    """A joint: where it is and how it's turned, in the critter's space; parts are placed in its own space."""

    def __init__(self, at=(0, 0, 0), R=None, parent=None):
        self.R = np.eye(3, dtype=F) if R is None else np.asarray(R, F)
        self.at = np.asarray(at, F)
        if parent is not None:
            self.at = parent.at + parent.R @ self.at
            self.R = parent.R @ self.R

    def to_world(self, p):
        return self.at + self.R @ np.asarray(p, F)

    def local(self, P):  # world points (N,3) -> this frame
        return (P - self.at) @ self.R


def smin(a, b, k):
    if k <= 0:
        return np.minimum(a, b)
    h = np.maximum(k - np.abs(a - b), 0) / k
    return np.minimum(a, b) - h * h * k * .25


def smax(a, b, k):
    return -smin(-a, -b, k)


def ellipsoid(P, c, r, fr=None):
    q = (P - c) if fr is None else fr.local(P) - c
    q = q / r
    k0 = np.linalg.norm(q, axis=1)
    k1 = np.linalg.norm(q / r, axis=1)
    return (k0 * (k0 - 1) / np.maximum(k1, 1e-6)).astype(F)


def cone(P, a, b, ra, rb, squash=(1, 1, 1)):
    """A round cone from a (radius ra) to b (radius rb); squash scales space (flattens it) round its middle."""
    a, b = np.asarray(a, F), np.asarray(b, F)
    s = np.asarray(squash, F)
    m = (a + b) / 2
    P = (P - m) / s + m
    ba = b - a
    l2 = float(ba @ ba)
    rr = ra - rb
    a2 = l2 - rr * rr
    il2 = 1 / l2
    pa = P - a
    y = pa @ ba
    z = y - l2
    x2v = pa * l2 - y[:, None] * ba
    x2 = (x2v * x2v).sum(1)
    y2 = y * y * l2
    z2 = z * z * l2
    k = np.sign(rr) * rr * rr * x2
    out = np.empty(len(P), F)
    c1 = np.sign(z) * a2 * z2 > k
    c2 = np.sign(y) * a2 * y2 < k
    out[:] = (np.sqrt(x2 * a2 * il2) + y * rr) * il2 - ra
    out[c1] = (np.sqrt(x2[c1] + z2[c1]) * il2 - rb)
    out[c2] = (np.sqrt(x2[c2] + y2[c2]) * il2 - ra)
    return out * min(s)


def tube(P, pts, rads, k=.0, squash=(1, 1, 1)):
    """Round cones end to end through pts, blended by k at the joins."""
    d = None
    for i in range(len(pts) - 1):
        e = cone(P, pts[i], pts[i + 1], rads[i], rads[i + 1], squash)
        d = e if d is None else smin(d, e, k)
    return d


def torus(P, c, R, r, fr=None, squash=(1, 1, 1)):
    q = (P - c) if fr is None else fr.local(P) - c
    q = q / np.asarray(squash, F)
    xy = np.sqrt(q[:, 0] ** 2 + q[:, 1] ** 2) - R
    return (np.sqrt(xy * xy + q[:, 2] ** 2) - r) * min(squash)


def spline(pts, n):
    p = [np.asarray(x, F) for x in pts]
    e = [2 * p[0] - p[1]] + p + [2 * p[-1] - p[-2]]
    out = []
    for kk in range(n + 1):
        t = kk / n * (len(p) - 1)
        i = min(int(t), len(p) - 2)
        u = t - i
        a, b, c, d = e[i:i + 4]
        out.append(.5 * ((2 * b) + (c - a) * u + (2 * a - 5 * b + 4 * c - d) * u * u + (3 * b - a - 3 * c + d) * u ** 3))
    return out


class Sculpt:
    """Parts added in order: 'add' (smooth union, blend k), 'cut' (smooth subtraction). Each part keeps its paint:
    a colour, or paint(local points) -> (N,3) linear colour. Paint is blended where parts meet, like the shape."""

    def __init__(self):
        self.ops = []
        self.lines = []

    def add(self, f, paint, k=.06, soft=None, over=False):
        """over: its paint sits on top of what it grows from (a nose, brows, claws), with a soft edge `soft` wide."""
        self.ops.append(("over" if over else "add", f, paint, k, soft if soft is not None else max(k * .6, .012)))
        return self

    def cut(self, f, k=.03, paint=None):
        self.ops.append(("cut", f, paint, k, max(k, .01)))
        return self

    def field(self, P):
        d = None
        for kind, f, _p, k, _s in self.ops:
            e = f(P)
            if d is None:
                d = e
            elif kind in ("add", "over"):
                d = smin(d, e, k)
            else:
                d = smax(d, -e, k)
        return d

    def colour(self, V):
        col = np.zeros((len(V), 3), F)
        wsum = np.zeros(len(V), F)
        cuts, overs = [], []
        for kind, f, paint, k, soft in self.ops:
            e = f(V)
            if kind == "over":
                overs.append((e, paint, soft))
                continue
            if kind == "cut":
                if paint is not None:
                    cuts.append((e, paint, soft))
                continue
            w = np.exp(-np.maximum(e, 0) / soft).astype(F)
            c = paint(V) if callable(paint) else np.broadcast_to(hexc(paint) if isinstance(paint, str) else np.asarray(paint, F), (len(V), 3))
            col += c * w[:, None]
            wsum += w
        col /= np.maximum(wsum, 1e-6)[:, None]
        for e, paint, soft in overs:
            a = np.clip(1 - e / soft, 0, 1)[:, None]
            c = paint(V) if callable(paint) else hexc(paint)
            col = col * (1 - a) + c * a
        for e, paint, soft in cuts:  # inside a cut (a mouth): its own colour
            a = np.clip(1 - np.abs(e) / soft, 0, 1)[:, None] ** 2
            c = hexc(paint) if isinstance(paint, str) else paint
            col = col * (1 - a) + c * a
        return col

    def mesh(self, lo, hi, h=.01):
        from skimage import measure
        lo, hi = np.asarray(lo, F), np.asarray(hi, F)
        n = np.ceil((hi - lo) / h).astype(int) + 1
        xs, ys, zs = (np.linspace(lo[i], lo[i] + (n[i] - 1) * h, n[i], dtype=F) for i in range(3))
        vol = np.empty(n, F)
        for i in range(n[0]):  # slab by slab: little memory
            Y, Z = np.meshgrid(ys, zs, indexing="ij")
            P = np.stack([np.full(Y.size, xs[i], F), Y.ravel(), Z.ravel()], 1)
            vol[i] = self.field(P).reshape(Y.shape)
        v, f, nrm, _ = measure.marching_cubes(vol, 0.0, spacing=(h, h, h))
        return (v + lo).astype(F), f, self.colour((v + lo).astype(F))


def blend_paint(base, *layers):
    """base colour, then (mask(P) -> 0..1, colour) layers on top, as a paint for local points."""
    def paint(P):
        c = np.broadcast_to(hexc(base), (len(P), 3)).copy()
        for mask, col in layers:
            a = np.clip(mask(P), 0, 1)[:, None]
            c = c * (1 - a) + hexc(col) * a
        return c
    return paint


def edge(d, w=.006):
    """A crisp but clean painted edge from a signed distance (negative inside): 1 inside, 0 outside."""
    return np.clip(.5 - d / (2 * w), 0, 1)


def subdivide(V, Fc):
    """Each triangle into four (midpoints), so painted edges come out crisp."""
    Fc = np.asarray(Fc, np.int64)
    e = np.concatenate([Fc[:, [0, 1]], Fc[:, [1, 2]], Fc[:, [2, 0]]])
    e.sort(1)
    uniq, inv = np.unique(e, axis=0, return_inverse=True)
    mids = (V[uniq[:, 0]] + V[uniq[:, 1]]) * .5
    n = len(V)
    m = inv.reshape(3, -1).T + n  # (faces, 3): mid of edge 01, 12, 20
    a, b, c = Fc[:, 0], Fc[:, 1], Fc[:, 2]
    ab, bc, ca = m[:, 0], m[:, 1], m[:, 2]
    F2 = np.concatenate([np.stack([a, ab, ca], 1), np.stack([ab, b, bc], 1), np.stack([ca, bc, c], 1), np.stack([ab, bc, ca], 1)])
    return np.concatenate([V, mids.astype(V.dtype)]), F2


def project(sc, pts, lift=.0, steps=6):
    """Points moved onto the surface (then lifted off it by `lift`), for lines drawn on the face."""
    P = np.asarray(pts, F).copy()
    e = 1e-3
    for _ in range(steps):
        d = sc.field(P)
        g = np.stack([(sc.field(P + np.array(v, F) * e) - sc.field(P - np.array(v, F) * e)) / (2 * e) for v in np.eye(3)], 1)
        g /= np.maximum(np.linalg.norm(g, axis=1), 1e-6)[:, None]
        P -= (d - lift)[:, None] * g
    return P
