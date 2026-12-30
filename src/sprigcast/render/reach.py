"""How far a leaf or bloom transition grows, for the drawing of it in the Transitions panel (the engine works out its
own, native/core/src)."""

from __future__ import annotations

import numpy as np

LEAF_TURN, LEAF_SPIN, BLOOM_SPIN = 0.785, 0.5, 1.2  # as in native/core/src/shader_gl.h and compose_math.h


def _edge_points(aspect: float, count: int = 64) -> np.ndarray:
    """Points around the canvas edge, centred, height 1 (the shader's q space)."""
    t = np.linspace(0.0, 1.0, count, endpoint=False)
    hx, hy = aspect / 2, 0.5
    sides = [np.stack([hx * (2 * t - 1), np.full_like(t, -hy)], 1), np.stack([hx * (2 * t - 1), np.full_like(t, hy)], 1),
             np.stack([np.full_like(t, -hx), hy * (2 * t - 1)], 1), np.stack([np.full_like(t, hx), hy * (2 * t - 1)], 1)]
    return np.concatenate(sides)


def shape_reach(kind: str, size: tuple[int, int], progress: float) -> float:
    """How big the leaf or bloom must grow to cover the whole canvas (its level at the furthest edge)."""
    q = _edge_points(size[0] / max(1, size[1]))
    if kind == "leaf":
        angle = LEAF_TURN + LEAF_SPIN * progress
        c, s = np.cos(angle), np.sin(angle)
        u, v = c * q[:, 0] + s * q[:, 1], -s * q[:, 0] + c * q[:, 1]
        level = np.abs(v) + np.hypot(u, v)
    else:
        a = np.arctan2(q[:, 1], q[:, 0])
        level = np.hypot(q[:, 0], q[:, 1]) / (0.72 + 0.28 * np.cos(5 * a + BLOOM_SPIN * progress))
    return float(level.max()) * 1.02
