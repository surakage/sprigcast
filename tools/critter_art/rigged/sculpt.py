"""One continuous sculpted surface per critter (smooth-blended signed distance shapes), meshed for the light,
and PAINTED PER PIXEL: every marking, eye and mouth line is worked out at the exact spot each pixel sees, so edges are
crisp at any size. Real materials and lights do the shading (studio.py)."""
import numpy as np
from base import F, hexc, rot, Frame, smin, smax, ellipsoid, cone, tube, torus, spline

W = .0016  # half width of a painted edge, in critter units (about half a pixel at 960 px)


def edge(d, w=None):
    """1 inside (d < 0), 0 outside, over a crisp edge."""
    w = W if w is None else w
    return np.clip(.5 - d / (2 * w), 0, 1)


def ell2(x, y, cx, cy, rx, ry, th=0.0):
    """Signed distance (about) to an ellipse on a flat sheet."""
    x, y = x - cx, y - cy
    if th:
        c, s = np.cos(th), np.sin(th)
        x, y = x * c + y * s, -x * s + y * c
    return (np.hypot(x / rx, y / ry) - 1) * min(rx, ry)


def line2(x, y, pts):
    """Distance to a polyline on a flat sheet."""
    d = np.full(x.shape, 1e9, F)
    for (ax, ay), (bx, by) in zip(pts[:-1], pts[1:]):
        vx, vy = bx - ax, by - ay
        t = np.clip(((x - ax) * vx + (y - ay) * vy) / (vx * vx + vy * vy + 1e-12), 0, 1)
        d = np.minimum(d, np.hypot(x - ax - t * vx, y - ay - t * vy))
    return d


def curve2(pts, n=24):
    return [(float(p[0]), float(p[1])) for p in spline([(p[0], p[1], 0) for p in pts], n)]


def along(P, pts):
    """How far along a 3D polyline (0..1) the nearest point to each P is."""
    best = np.full(len(P), 1e9, F)
    t_out = np.zeros(len(P), F)
    n = len(pts) - 1
    for i in range(n):
        a, b = np.asarray(pts[i], F), np.asarray(pts[i + 1], F)
        v = b - a
        t = np.clip(((P - a) @ v) / float(v @ v), 0, 1)
        d = np.linalg.norm(P - a - t[:, None] * v, axis=1)
        m = d < best
        best[m] = d[m]
        t_out[m] = (i + t[m]) / n
    return t_out


def nearest(P, pts):
    """For each P: how far along the polyline (0..1) its nearest point is, and the offset from that point to P."""
    best = np.full(len(P), 1e9, F)
    t_out = np.zeros(len(P), F)
    off = np.zeros((len(P), 3), F)
    n = len(pts) - 1
    for i in range(n):
        a, b = np.asarray(pts[i], F), np.asarray(pts[i + 1], F)
        v = b - a
        t = np.clip(((P - a) @ v) / float(v @ v), 0, 1)
        w = P - a - t[:, None] * v
        d = np.linalg.norm(w, axis=1)
        m = d < best
        best[m] = d[m]
        t_out[m] = (i + t[m]) / n
        off[m] = w[m]
    return t_out, off


class Ball:
    """Map-like coordinates round a centre in a frame: a = round to the side (0 = front), b = up. Markings drawn in
    (a, b) wrap round the form the way a real pattern does. Lengths are in critter units (angle x radius)."""

    def __init__(self, fr, c, r):
        self.fr, self.c, self.r = fr, np.asarray(c, F), np.asarray(r, F)
        self.R = float(np.mean(r))

    def ab(self, P):
        q = (self.fr.local(P) - self.c) / self.r
        q = q / np.maximum(np.linalg.norm(q, axis=1), 1e-6)[:, None]
        return np.arctan2(q[:, 0], -q[:, 1]) * self.R, np.arcsin(np.clip(q[:, 2], -1, 1)) * self.R

    def at(self, a, b, k=1.0):
        a, b = a / self.R, b / self.R
        return self.fr.to_world(self.c + self.r * k * np.array([np.sin(a) * np.cos(b), -np.cos(a) * np.cos(b), np.sin(b)], F))

    def frame(self, a, b, k=1.0, face=.6):
        """A frame sitting on the ball at (a, b), its -y pointing out (turned only `face` of the way round)."""
        return Frame(self.c + self.r * k * np.array([np.sin(a / self.R) * np.cos(b / self.R), -np.cos(a / self.R) * np.cos(b / self.R), np.sin(b / self.R)], F),
                     rot(yaw=a / self.R * face, pitch=-b / self.R * face), self.fr)


class Paint:
    """Layers of colour: start with a base, lay(mask, colour, gloss) on top."""

    def __init__(self, n, base, gloss=0.0):
        self.c = np.empty((n, 4), F)
        self.c[:, :3] = hexc(base) if isinstance(base, str) else base
        self.c[:, 3] = gloss

    def lay(self, a, col, gloss=None):
        a = np.clip(a, 0, 1).astype(F)[:, None]
        col = hexc(col) if isinstance(col, str) else np.asarray(col, F)
        self.c[:, :3] = self.c[:, :3] * (1 - a) + col * a
        if gloss is not None:
            self.c[:, 3:] = self.c[:, 3:] * (1 - a) + gloss * a
        return self


def flat(col, gloss=0.0):
    c = np.array([*hexc(col), gloss], F)
    return lambda P: np.broadcast_to(c, (len(P), 4))


class Sculpt:
    def __init__(self):
        self.ops = []
        self.short = []  # (centre, radius): fur is kept short near these

    def add(self, f, paint, k=.06, soft=.006, over=False):
        """Smooth union. paint: '#hex' or paint(P) -> (N,4) colour + gloss. over: painted on top of what it grows from."""
        if isinstance(paint, str):
            paint = flat(paint)
        self.ops.append(("over" if over else "add", f, paint, k, soft))
        return self

    def cut(self, f, k=.03):
        self.ops.append(("cut", f, None, k, 0))
        return self

    def field(self, P):
        d = None
        for kind, f, _p, k, _s in self.ops:
            e = f(P)
            if d is None:
                d = e
            elif kind == "cut":
                d = smax(d, -e, k)
            elif callable(k):  # a blend that changes over the join (wide at a shoulder, none further down the arm)
                kk = np.maximum(k(P), 1e-4)
                h = np.maximum(kk - np.abs(d - e), 0) / kk
                d = np.minimum(d, e) - h * h * kk * .25
            else:
                d = smin(d, e, k)
        return d

    def colour(self, V, chunk=400000):
        if len(V) > chunk:
            return np.concatenate([self.colour(V[i:i + chunk]) for i in range(0, len(V), chunk)])
        col = np.zeros((len(V), 4), F)
        wsum = np.zeros(len(V), F)
        overs, adds = [], []
        for kind, f, paint, k, soft in self.ops:
            if kind == "cut":
                continue
            e = f(V)
            (overs if kind == "over" else adds).append((e, paint, soft))
        emin = np.minimum.reduce([e for e, _p, _s in adds])  # in a blended crease no part is quite at the surface
        for e, paint, soft in adds:
            w = np.exp(-np.maximum(e - np.maximum(emin, 0), 0) / soft).astype(F)
            m = w > 1e-3
            if m.any():
                col[m] += paint(V[m]) * w[m, None]
                wsum[m] += w[m]
        col /= np.maximum(wsum, 1e-6)[:, None]
        for e, paint, soft in overs:
            a = np.clip(1 - e / soft, 0, 1)
            m = a > 0
            if m.any():
                col[m] = col[m] * (1 - a[m, None]) + paint(V[m]) * a[m, None]
        return col

    def mesh(self, lo, hi, h=.01, coarse=4):
        """Marching cubes; the fine grid is only worked out near the surface."""
        from skimage import measure
        lo, hi = np.asarray(lo, F), np.asarray(hi, F)
        H = h * coarse
        nc = np.ceil((hi - lo) / H).astype(int) + 1
        ax = [lo[i] + np.arange(nc[i], dtype=F) * H for i in range(3)]
        G = np.stack(np.meshgrid(*ax, indexing="ij"), -1).reshape(-1, 3)
        dc = self.field(G).reshape(nc)
        n = (nc - 1) * coarse + 1
        vol = np.repeat(np.repeat(np.repeat(dc, coarse, 0), coarse, 1), coarse, 2)[:n[0], :n[1], :n[2]].copy()
        # blocks whose corner values come near the surface
        near = np.abs(dc) < H * 2.2
        blk = np.zeros(nc - 1, bool)
        for dx in (0, 1):
            for dy in (0, 1):
                for dz in (0, 1):
                    blk |= near[dx:nc[0] - 1 + dx, dy:nc[1] - 1 + dy, dz:nc[2] - 1 + dz]
        idx = np.argwhere(blk)
        o = np.arange(coarse + 1)
        off = np.stack(np.meshgrid(o, o, o, indexing="ij"), -1).reshape(-1, 3)
        for i in range(0, len(idx), 600):
            b = idx[i:i + 600]
            ijk = (b[:, None, :] * coarse + off[None]).reshape(-1, 3)
            P = (lo + ijk * h).astype(F)
            vol[ijk[:, 0], ijk[:, 1], ijk[:, 2]] = self.field(P)
        v, f, _n, _ = measure.marching_cubes(vol, 0.0, spacing=(h, h, h))
        return (v + lo).astype(F), f


def laplace(V, Fc, it=2, lam=.5):
    V = np.asarray(V, np.float64).copy()
    Fc = np.asarray(Fc, np.int64)
    e = np.concatenate([Fc[:, [0, 1]], Fc[:, [1, 2]], Fc[:, [2, 0]]])
    e = np.concatenate([e, e[:, ::-1]])
    deg = np.bincount(e[:, 0], minlength=len(V)).astype(np.float64)
    for _ in range(it):
        for k in (lam, -lam * 1.04):
            acc = np.zeros_like(V)
            np.add.at(acc, e[:, 0], V[e[:, 1]])
            V += k * (acc / np.maximum(deg, 1)[:, None] - V)
    return V.astype(np.float32)


def box(P, c, half, fr=None, r=.02):
    """A box with rounded edges."""
    q = np.abs((P - c) if fr is None else fr.local(P) - c) - (np.asarray(half, F) - r)
    return np.linalg.norm(np.maximum(q, 0), axis=1) + np.minimum(q.max(1), 0) - r
