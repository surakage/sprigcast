"""A critter as ONE sculpted skin on a skeleton. It is sculpted once, standing with its arms out; every pose after that
only turns its bones (shoulder, elbow, wrist, each toe, hips, ankles, neck, ears, tail), so limbs keep their shape and
the paint, worked out where each point was at rest, moves with the skin."""
import os
import numpy as np
from sculpt import *

F = np.float32


def between(a, b):
    """The smallest turn that takes direction a to direction b."""
    a, b = np.asarray(a, np.float64), np.asarray(b, np.float64)
    a, b = a / np.linalg.norm(a), b / np.linalg.norm(b)
    v, c = np.cross(a, b), float(a @ b)
    if c < -.99999:
        p = np.cross(a, [1, 0, 0] if abs(a[0]) < .9 else [0, 1, 0])
        p /= np.linalg.norm(p)
        return 2 * np.outer(p, p) - np.eye(3)
    K = np.array([[0, -v[2], v[1]], [v[2], 0, -v[0]], [-v[1], v[0], 0]])
    return np.eye(3) + K + K @ K / (1 + c)


def about(axis, ang):
    axis = np.asarray(axis, np.float64) / np.linalg.norm(axis)
    K = np.array([[0, -axis[2], axis[1]], [axis[2], 0, -axis[0]], [-axis[1], axis[0], 0]])
    return np.eye(3) + np.sin(ang) * K + (1 - np.cos(ang)) * K @ K


class Model:
    def __init__(self, name):
        self.name, self.sc, self.tags = name, Sculpt(), []
        self.bones, self.face = {}, {}  # name: (parent, where it turns);  face: what the paint reads (eyes, mouth)

    def bone(self, name, parent, at):
        self.bones[name] = (parent, np.asarray(at, np.float64))

    def add(self, bone, f, paint, **kw):
        self.sc.add(f, paint, **kw)
        self.tags.append(bone)

    def cut(self, f, **kw):
        self.sc.cut(f, **kw)
        self.tags.append(None)

    def weights(self, V, soft=.045):
        names = list(self.bones)
        W = np.zeros((len(V), len(names)), F)
        es = [(f(V), tag) for (kind, f, _p, _k, _s), tag in zip(self.sc.ops, self.tags) if kind == "add"]
        emin = np.maximum(np.minimum.reduce([e for e, _ in es]), 0)
        for e, tag in es:
            w = np.exp(-np.maximum(e - emin, 0) / soft).astype(F)
            if callable(tag):
                for b, wb in tag(V).items():
                    W[:, names.index(b)] += w * wb
            else:
                W[:, names.index(tag)] += w
        return W / np.maximum(W.sum(1, keepdims=True), 1e-9)

    def build(self, box, h=.011, cache=None):
        if cache and os.path.exists(cache):
            d = np.load(cache)
            self.V, self.Fc, self.W, self.gloss = d["V"], d["F"], d["W"], d["g"]
            return self
        V, Fc = self.sc.mesh(*box, h=h)
        V = laplace(V, Fc, 2)
        W = self.weights(V)
        Fc = np.asarray(Fc, np.int64)
        E = np.concatenate([Fc[:, [0, 1]], Fc[:, [1, 2]], Fc[:, [2, 0]]])
        for _ in range(6):  # soften the weights across the skin, so a joint bends over a little width
            acc, cnt = np.zeros_like(W), np.zeros(len(V), F)
            np.add.at(acc, E[:, 0], W[E[:, 1]])
            np.add.at(acc, E[:, 1], W[E[:, 0]])
            np.add.at(cnt, E[:, 0], 1)
            np.add.at(cnt, E[:, 1], 1)
            W = .5 * W + .5 * acc / np.maximum(cnt, 1)[:, None]
        self.V, self.Fc, self.W, self.gloss = V.astype(F), Fc.astype(np.int32), W.astype(F), self.sc.colour(V)[:, 3].astype(F)
        if cache:
            np.savez(cache, V=self.V, F=self.Fc, W=self.W, g=self.gloss)
        return self

    def skin(self, G):
        """G: bone -> (R, t), a point x of that bone goes to R x + t. Returns the posed skin and each point's own turn."""
        names = list(self.bones)
        Rs = np.stack([G[n][0] for n in names]).astype(F)
        ts = np.stack([G[n][1] for n in names]).astype(F)
        A = np.einsum("vb,bij->vij", self.W, Rs)
        t = self.W @ ts
        return (np.einsum("vij,vj->vi", A, self.V) + t).astype(F), A

    def fk(self, local, root=(np.eye(3), np.zeros(3))):
        """local: bone -> its own turn (3x3) from rest; bones not named keep still on their parent."""
        G = {}
        for n, (par, at) in self.bones.items():
            Rp, tp = root if par is None else G[par]
            R = Rp @ local.get(n, np.eye(3))
            G[n] = (R, Rp @ at + tp - R @ at)
        return G

    def rehang(self, G, n, R, children=()):
        """Give bone n the turn R (in the world) about its own joint, and carry the bones that hang from it along."""
        par, at = self.bones[n]
        Rp, tp = G[par]
        old = G[n][0]
        G[n] = (R, Rp @ at + tp - R @ at)
        for c in children:
            cp, cat = self.bones[c]
            Rc = R @ old.T @ G[c][0]
            G[c] = (Rc, G[cp][0] @ cat + G[cp][1] - Rc @ cat)
        return G


def reach(S, T, L1, L2, pole):
    """Two-bone reach: where the elbow goes for a hand at T (pulled in if too far)."""
    S, T = np.asarray(S, np.float64), np.asarray(T, np.float64)
    v = T - S
    D = np.linalg.norm(v)
    Dc = min(max(D, abs(L1 - L2) + 1e-3), (L1 + L2) * .985)
    u = v / max(D, 1e-9)
    T = S + u * Dc
    a = (L1 * L1 - L2 * L2 + Dc * Dc) / (2 * Dc)
    hgt = np.sqrt(max(L1 * L1 - a * a, 0))
    p = np.asarray(pole, np.float64)
    p = p - (p @ u) * u
    p /= max(np.linalg.norm(p), 1e-9)
    return S + a * u + hgt * p, T
