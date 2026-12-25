"""Moves shared by Camellia's critters that have no feet (kept apart from ckit.py so the sculpt caches stay valid)."""
import math
import numpy as np


def hop(FL, action, i, n, p, M, t, high_walk=.15, high_run=.28, wobble=.0):
    """Walk and run as springy hops, two to a loop: up, a long float, a squash on landing, a spring back."""
    if action not in ("walk", "run"):
        return p, M, t
    u = (i / 8) % 1.0
    air = math.sin(math.pi * (u - .15) / .6) if .15 < u < .75 else 0.0
    land = math.sin(math.pi * ((u - .75) % 1.0) / .4)
    high = high_run if action == "run" else high_walk
    sy, sx = 1 + .06 * air - .11 * land, 1 - .035 * air + .07 * land
    M = (np.diag([sx, sx, sy]).astype(np.float32) @ M).astype(np.float32)
    t = t + np.array([0, 0, high * air], np.float32)
    late = math.sin(math.pi * (((u - .28) % 1.0) - .15) / .6) if .15 < ((u - .28) % 1.0) < .75 else 0.0
    hands = {s: (s * (.24 + .10 * air), -.07, -.38 + .22 * air - .05 * land) for s in (-1, 1)}
    p = dict(p, hand=hands, hips=(0, 0, 0, 0, 0), chest=(wobble * math.sin(math.tau * i / 16), .08 * (land - air), 0),
             head=(p["head"][0], -.06 * air + .08 * land, wobble * math.sin(math.tau * i / 16 - .8)), ear={1: .10 * late - .06 * land, -1: 0},
             mouth="open" if air > .5 else "shut")
    return p, M, t
