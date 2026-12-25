"""tquad_film.py <kind> <out dir> [moves]: quad_film.py's moves for Tamarind's four-legged critters (tquad.py), with each
critter's own attack: "butt" (Anvilope rams with its anvil horns, Umbrellama with its umbrella mane), "swat" (the
kittens' clawed paw swipe), and the bite for the rest (Napapotamus chomps, Thimbleshrew nips)."""
import math, os
import numpy as np
os.environ.setdefault("QUAD", "tquad")
import quad_film as _f
from quad_film import *  # noqa: F401,F403
from quad_film import keyed, cl, ez, rear, LEGS, NEAR, N, tau, pi

_move = _f.move


def move(m, a, i):
    how = m.K.get("attack", "bite")
    if a != "punch" or how == "bite":
        return _move(m, a, i)
    p, X = _move(m, "guard", 0)
    u = i / N[a]
    big = 1 + m.K["up"] * 1.6
    p.update(feet={}, free=[], jaw=0.0, eyes="open", look=(.25, 0))
    X.update(sx=1.0, sy=1.0, tilt=0.0, lift=0.0, along=0.0, turn=0.0)
    back = keyed([(0, 0), (.22, 1), (.36, 0), (1, 0)], u)
    go = keyed([(0, 0), (.24, 0), (.42, 1), (.62, 1), (1, 0)], u)
    hit = keyed([(0, 0), (.38, 0), (.46, 1), (.56, .3), (.7, 0), (1, 0)], u)
    if how == "butt":
        # the ram: it rocks back with its head high, drops its head so the horns lead, drives forward off its hind legs,
        # and bounces off the hit with a shake
        shake = math.sin(tau * 3 * u) if .56 < u < .88 else 0.0
        p["root"] = (0, .12 * back - .22 * go * big, -.05 * back - .03 * go, 0, -.06 * back + .16 * go, 0)
        p["feet"] = {("f", s): (0, -.16 * go * big, .03 * hit, 0) for s in (-1, 1)}
        p["feet"].update({("h", s): (0, .08 * go * big, 0, 0) for s in (-1, 1)})
        p["chest"] = (0, .06 * back - .08 * go, 0)
        p["neck"] = (0, .18 * back - .62 * go + .12 * hit, 0)
        p["head"] = (.16 * shake, .10 * back - .50 * go + .10 * hit, .10 * shake)
        p["tail"] = (.2 * shake, .5 * go)
        p["ears"] = {s: (.1 * go, .6 * go) for s in (-1, 1)}
        p["eyes"] = "shut" if .40 < u < .56 else "open"
        X["along"] = 20 * go - 5 * back - 3 * hit
        X["lift"] = 5 * math.sin(pi * cl((u - .24) / .2)) if .24 < u < .44 else 0.0
        X["sx"], X["sy"] = 1 + .06 * go - .04 * back, 1 - .04 * go + .04 * back
    else:
        # the swat: it sits back a little, lifts the near front paw high with toes spread, and swipes it forward and down
        up = keyed([(0, 0), (.24, 1), (.36, 1), (.50, 0), (1, 0)], u)
        sw = keyed([(0, 0), (.34, 0), (.48, 1), (.62, 1), (.84, 0), (1, 0)], u)
        p["root"] = (0, .10 * back - .14 * go * big, -.04 * back - .03 * go, -.10 * up + .12 * sw, -.14 * back + .08 * go, -.06 * up)
        p["free"] = [("f", NEAR)] if (up > .03 or sw > .03) else []
        p["feet"] = {("f", NEAR): (NEAR * (.08 * up - .04 * sw), .08 * up - .34 * sw * big, (.40 * up + .22 * sw * (1 - hit * .6)) * big, -1.1 * up + .9 * sw),
                     ("f", -NEAR): (0, -.10 * go * big, 0, 0)}
        p["feet"].update({("h", s): (0, .05 * go, 0, 0) for s in (-1, 1)})
        p["chest"] = (-.10 * up + .14 * sw, .06 * up - .04 * sw, 0)
        p["neck"] = (0, .10 * up - .16 * sw, 0)
        p["head"] = (-.08 * up + .10 * sw, .06 * up + .10 * sw, -.10 * up + .08 * sw)
        p["jaw"] = .7 * hit
        p["tail"] = (.7 * math.sin(tau * 2 * u), .25 + .3 * up)
        p["tail2"] = (.5 * math.sin(tau * 2 * u - .9), .2 * up)
        p["ears"] = {s: (.05, .55 * up + .3 * sw) for s in (-1, 1)}
        X["along"] = 13 * go - 4 * back
        X["sx"], X["sy"] = 1 + .04 * go - .03 * back, 1 - .03 * go + .03 * back
    return p, X


_f.move = move


def hover(m, a, i):
    """The user's rules (2026-12-25): critters with legs walk normally. A row with K["hover"] (units off the ground)
    leaves the ground only in its run: Wispurr, a spirit, dashes through the air."""
    h = m.K.get("hover", 0.0)
    if not h or a != "run":
        return 0.0
    return h + .03 * math.sin(tau * i / 8)


def shape(m, a, i):
    S = _f
    p, X = S.stand_move(m, i) if a == "stand" else S.own_move(m, a, i) if (a in S.SLOTS and (S.STAGE or S.OWN)) else S.stage_move(m, a, i, S.eased(S.STAGE[a], i, a)) if S.STAGE else S.played(S.move, 6.0)(m, a, i)
    V, A = S.C.pose(m, p)
    up = hover(m, a, i)
    top = float(V[:, 2].max()) * m.K["scale"] * X["sy"] + X["lift"] * S.ART + up
    if top > S.TOP:
        X["lift"] = max(0.0, X["lift"] - (top - S.TOP) / S.ART)
    yaw = (1.0 if a in S.SIDE else .40) + X["turn"]
    tilt = math.radians(X["tilt"])
    M = S.roty(tilt) @ np.diag([X["sx"], X["sx"], X["sy"]]).astype(np.float32) @ S.rotz(yaw) * m.K["scale"]
    mid = np.array([0, 0, .6], np.float32)
    t = np.array([X["along"] * S.ART, 0, X["lift"] * S.ART + up], np.float32) + mid - S.roty(tilt) @ mid
    V = (V - np.array([0, m.mid_y, 0], np.float32)) @ M.T + t
    return V.astype(np.float32), np.einsum("ij,vjk->vik", M, A).astype(np.float32)


_f.shape = shape

if __name__ == "__main__":
    _f.main()
