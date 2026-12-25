"""hog_film.py <kind> <out> [moves]: the hedgehog family's films (Burrbit, Burrguard, Boulderhog): quad_film's moves
on hog.py, with their own: the walk is a quick low scurry. Burrbit runs rolled up into a ball and attacks with a spiny
roll; Burrguard charges head down and swings its tail club round; Boulderhog pounds along and charges tusks first.
All sleep curled up."""
import math, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.environ["QUAD"] = "hog"
import numpy as np
import quad_film
from quad_film import *  # noqa: F401,F403
from quad_film import keyed, ez, cl, N, ART, LEGS, roty, step, NEAR

tau, pi = math.tau, math.pi
_base_move, _base_shape = quad_film.move, quad_film.shape
ROLL = dict(spin=0.0, curl=0.0, hop=0.0)


def curl(p, c, m):
    """Rolled up by c (0 to 1): the chin goes to the chest, the back rounds, all four paws tuck in under the belly."""
    big = 1 + m.K["up"] * 1.6
    p["free"] = list(LEGS) if c > .05 else []
    p["feet"] = {(g, s): ((s * .02 * c, .13 * c * big, .11 * c * big, .7 * c) if g == "f" else (s * .02 * c, -.13 * c * big, .11 * c * big, -.7 * c)) for g, s in LEGS}
    p["chest"] = (0, -.30 * c, 0)
    p["neck"] = (0, -.34 * c, 0)
    p["head"] = (0, -.42 * c, 0)
    p["tail"] = (0, -.8 * c)
    p["ears"] = {s: (.2 * c, .3 * c) for s in (-1, 1)}
    return p


def move(m, a, i):
    ROLL.update(spin=0.0, curl=0.0, hop=0.0)
    n = N[a]
    u = i / n
    if a == "walk":
        # a scurry: short quick steps (two strides to the loop), the body low and level, the nose twitching
        p, X = _base_move(m, a, i)
        big = 1 + m.K["up"] * 1.6
        for (g, s) in LEGS:
            ph = 2 * u + (0 if (g == "f") == (s == NEAR) else .5)
            p["feet"][(g, s)] = step(ph, .075 * big, .055 * big)
        bob = math.cos(tau * 4 * u)
        p["root"] = (0, 0, -.012 + .006 * bob, 0, .015 * math.sin(tau * 4 * u), .02 * math.sin(tau * 2 * u))
        p["neck"] = (0, -.06 + .02 * bob, 0)
        p["head"] = (0, .08 + .03 * math.sin(tau * 4 * u), 0)
        p["jaw"] = 0.0
        return p, X
    if a == "run" and m.K["back"] != "quills":
        # the bigger two are too long and heavy to roll: Burrguard charges head down, horn first; Boulderhog pounds along, barely leaving the ground
        p, X = _base_move(m, a, i)
        heavy = m.K["back"] == "boulders"
        p["neck"] = (0, p["neck"][1] - (.10 if heavy else .22), 0)
        p["head"] = (0, p["head"][1] + (.04 if heavy else .12), 0)
        p["jaw"] = 0.0
        if heavy:
            X["lift"] *= .45
            X["sx"], X["sy"] = 1 + (X["sx"] - 1) * 1.4, 1 + (X["sy"] - 1) * 1.4
        return p, X
    if a == "punch" and m.K["back"] == "boulders":
        # the tusk charge: it draws back, then drives its whole weight forward, tusks first
        p, X = _base_move(m, a, i)
        p["jaw"] = 0.0
        p["head"] = (0, p["head"][1] - .10 * keyed([(0, 0), (.24, 0), (.42, 1), (.62, 1), (1, 0)], u), 0)
        return p, X
    if a == "run":
        p, X = _base_move(m, "idle", 0.0)
        p["look"] = (.25, 0)
        curl(p, 1.0, m)
        p["eyes"] = "happy"
        hop = abs(math.sin(tau * u))
        ROLL.update(spin=tau * u, curl=1.0, hop=5 * hop)
        X["sx"], X["sy"] = 1 + .03 * (1 - hop), 1 - .03 * (1 - hop)
        return p, X
    if a == "punch" and m.K["back"] == "plates":
        # the club swing: it coils, then spins right round with its tail out stiff, the stone club leading
        p, X = _base_move(m, "idle", 0.0)
        p["look"] = (.25, 0)
        back = keyed([(0, 0), (.22, 1), (.36, 0), (1, 0)], u)
        go = keyed([(0, 0), (.26, 0), (.70, 1), (1, 1)], u)
        w = math.sin(pi * cl((u - .26) / .5))
        X["turn"] = go * tau
        p["root"] = (0, .04 * back, -.03 * back, .25 * back, 0, 0)
        p["neck"] = (.3 * back - .25 * w, 0, 0)
        p["head"] = (.2 * back - .2 * w, .05 * w, 0)
        p["tail"] = (.9 * back - .5 * w, .25 * w)
        p["tail2"] = (.7 * back - .7 * w, .20 * w)
        p["jaw"] = .4 * w
        X["along"] = 8 * w - 3 * back
        X["sx"], X["sy"] = 1 + .05 * w - .03 * back, 1 - .03 * w + .03 * back
        return p, X
    if a == "punch":
        # the spiny roll: it tucks in, rolls into the foe with a full turn, bounces off and unrolls where it began
        p, X = _base_move(m, "idle", 0.0)
        p["look"] = (.25, 0)
        c = keyed([(0, 0), (.22, 1), (.72, 1), (1, 0)], u)
        go = keyed([(0, 0), (.22, 0), (.50, 1), (.62, 1), (1, 0)], u)
        turn = keyed([(0, 0), (.20, 0), (.72, 1), (1, 1)], u)
        curl(p, c, m)
        p["eyes"] = "shut" if c > .5 else "open"
        ROLL.update(spin=tau * turn, curl=c, hop=7 * math.sin(pi * cl((u - .22) / .40)) if .22 < u < .62 else 0.0)
        X["along"] = 20 * go - 3 * keyed([(0, 0), (.14, 1), (.24, 0), (1, 0)], u)
        return p, X
    if a == "sleep":
        # curled up tight on its belly, nose tucked under, breathing slowly
        p, X = _base_move(m, a, i)
        k = ez(cl(u / .25))
        q = curl({}, .75 * k, m)
        p["neck"], p["head"], p["chest"] = (.15 * k, q["neck"][1], 0), (.20 * k, q["head"][1], .15 * k), (.12 * k, q["chest"][1] * .6, 0)
        return p, X
    return _base_move(m, a, i)


def shape(m, a, i):
    V, A = _base_shape(m, a, i)
    c = ROLL["curl"]
    if c > .05:
        # a ball sits on the ground on its spines and turns about its own middle
        lo, hi = V.min(0), V.max(0)
        mid = np.array([(lo[0] + hi[0]) / 2, 0, (lo[2] + hi[2]) / 2], np.float32)
        R = roty(ROLL["spin"]).astype(np.float32)
        V2 = (V - mid) @ R.T + mid
        V2[:, 2] += (ROLL["hop"] * ART - V2[:, 2].min()) * c
        V = (V + (V2 - V) * 1).astype(np.float32) if c >= 1 else V2.astype(np.float32)
        A = np.einsum("ij,vjk->vik", R, A).astype(np.float32)
    return V, A


quad_film.move, quad_film.shape = move, shape

if __name__ == "__main__":
    quad_film.main()
