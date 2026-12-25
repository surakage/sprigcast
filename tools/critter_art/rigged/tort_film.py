"""tort_film.py <kind> <out> [moves]: Cobbletort, Bridgetort and Castletort's films: quad_film's machinery on tort.py,
moving as a tortoise does. It plods one foot at a time and never gallops (its run is a determined, head-out hurry);
it hides in its shell to guard, dodge and sleep; its attack is a snap: head drawn in, then shot out with a bite."""
import math, os, sys
sys.path.insert(0, "/tmp/jk")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.environ["QUAD"] = "tort"
import quad_film
from quad_film import *  # noqa: F401,F403
from quad_film import keyed, ez, cl, N, LEGS, tau, pi, NEAR, step, rear

_base = quad_film.move
ORDER = {("h", NEAR): 0.0, ("f", NEAR): .25, ("h", -NEAR): .5, ("f", -NEAR): .75}  # a tortoise's walk: one foot after another


def belly(m):
    return .085 + m.K["up"]  # how far the body drops to lie on the ground


def move(m, a, i):
    p, X = _base(m, a, i)
    n = N[a]
    u = i / n
    big = 1 + m.K["up"]
    p["ears"] = {1: (0, 0), -1: (0, 0)}
    p["jaw"] = 0.0 if a not in ("hit", "ko", "cheer", "jump", "dance", "wave") else min(p.get("jaw", 0.0), .45)
    p["tail"] = tuple(.5 * v for v in p.get("tail", (0, 0)))
    p["tail2"] = (0, 0)
    if a == "idle":
        br = math.sin(tau * u)
        p["neck"] = (.10 * math.sin(tau * u), .03 * br, 0)
        p["head"] = (.14 * math.sin(tau * u), .04 + .03 * br, .06 * math.sin(tau * u + 1))
        p["tuck"] = .06 * (1 - br) / 2
    elif a == "walk":
        st = .085 * big
        p["feet"] = {k: step(u + ph, st, .055 * big, duty=.75, toe=.35) for k, ph in ORDER.items()}
        sway = math.sin(tau * u)
        p["root"] = (.018 * sway, 0, .006 * math.cos(tau * 2 * u), .03 * sway, 0, .035 * sway)
        p["neck"] = (-.04 * sway, .05 * math.sin(tau * 2 * u), 0)
        p["head"] = (-.03 * sway, .04 - .04 * math.sin(tau * 2 * u - .6), 0)
        p["tail"] = (.25 * sway, 0)
        X.update(lift=0.0, sx=1.0, sy=1.0)
    elif a == "run":
        # the hurry: diagonal pairs, quick short steps, head pushed out ahead, the shell rocking
        st = .12 * big
        p["feet"] = {(g, s): step(2 * u + (0 if (g == "f") == (s == NEAR) else .5), st, .075 * big, duty=.58, toe=.5) for g, s in LEGS}
        bob = math.cos(tau * 4 * u)
        rock = math.sin(tau * 2 * u)
        p["root"] = (0, -.02, .010 * bob, 0, .05 + .03 * rock, .05 * rock)
        p["neck"] = (0, .10 + .04 * bob, 0)
        p["head"] = (0, .08 - .04 * bob, 0)
        p["tuck"] = -.25
        p["tail"] = (.3 * rock, .1)
        p["jaw"] = .25
        X.update(lift=1.5 * max(0.0, bob), sx=1.0, sy=1.0)
    elif a == "wave":
        up = keyed([(0, 0), (.18, 1), (.82, 1), (1, 0)], u)
        wv = math.sin(tau * 3 * u)
        p["root"] = (0, .02 * up, 0, 0, -.06 * up, -.05 * up * NEAR)
        p["free"] = [("f", NEAR)] if up > .05 else []
        p["feet"] = {("f", NEAR): (NEAR * (.10 + .03 * wv) * up, -.10 * up, (.20 + .05 * wv) * up, (-1.0 + .4 * wv) * up)} if up > .05 else {}
        p["neck"] = (-.10 * up * NEAR, -.10 * up, 0)
        p["head"] = (-.25 * up * NEAR, -.12 * up, .14 * up * math.sin(tau * 1.5 * u))
        p["eyes"] = "happy" if .30 < u < .80 else "open"
        p["jaw"] = .45 if .2 < u < .84 else 0.0
        if i in (1, 15):
            p["eyes"] = "shut"
    elif a == "cheer":
        hop = max(0.0, math.sin(tau * 2 * u))
        beat = math.sin(tau * 4 * u)
        p["root"] = rear(m, .32 + .05 * hop)
        p["free"] = [("f", s) for s in (-1, 1)]
        p["feet"] = {("f", s): (s * .05, -.05, .05 + .06 * beat * s, -.5 + .4 * beat * s) for s in (-1, 1)}
        p["neck"] = (0, -.20, 0)
        p["head"] = (0, -.12 + .05 * hop, .10 * math.sin(tau * 2 * u))
        X["lift"] = 6 * hop
    elif a == "sleep":
        k = ez(cl(u / .25))
        br = math.sin(tau * 2 * u)
        p["root"] = (0, 0, -belly(m) * k, 0, 0, 0)
        p["feet"] = {(g, s): (-s * .05 * k, (.07 if g == "f" else -.07) * k, 0, 0) for g, s in LEGS}
        p["neck"] = (.10 * k, -.10 * k, 0)
        p["head"] = (.10 * k, -.06 * k, .08 * k)
        p["tuck"] = .85 * k
        p["eyes"] = "shut" if i >= 2 else "half"
        p["tail"] = (.5 * k, 0)
        X["sy"], X["sx"] = 1 + .012 * br * k, 1 - .006 * br * k
    elif a == "guard":
        rock = math.sin(tau * u)
        p["root"] = (0, .02, -belly(m) * .7, 0, .03, 0)
        p["feet"] = {(g, s): (-s * .03, (.05 if g == "f" else -.05), 0, 0) for g, s in LEGS}
        p["tuck"] = .75 + .05 * rock
        p["neck"], p["head"] = (0, -.05, 0), (0, .06 + .02 * rock, 0)
    elif a == "punch":
        back = keyed([(0, 0), (.26, 1), (.38, 0), (1, 0)], u)
        go = keyed([(0, 0), (.28, 0), (.42, 1), (.60, 1), (1, 0)], u)
        snap = keyed([(0, 0), (.26, .2), (.42, 1), (.50, 1), (.58, 0), (1, 0)], u)
        p["root"] = (0, .08 * back - .16 * go * big, -.04 * back, 0, .04 * back + .05 * go, 0)
        p["feet"] = {("f", s): (0, -.10 * go * big, 0, 0) for s in (-1, 1)}
        p["feet"].update({("h", s): (0, .03 * go, 0, 0) for s in (-1, 1)})
        p["tuck"] = .85 * back - .55 * go
        p["neck"] = (0, .05 * back + .10 * go, 0)
        p["head"] = (0, -.04 * back + .10 * go, 0)
        p["jaw"] = 1.1 * snap
        p["eyes"] = "open"
        X.update(along=16 * go - 5 * back, sx=1 + .04 * go - .03 * back, sy=1 - .03 * go + .03 * back, lift=0.0)
    elif a == "hit":
        k = math.sin(pi * cl(u * 1.15))
        p["tuck"] = .5 * k
    elif a == "dodge":
        k = math.sin(pi * u)
        p["root"] = (0, .08 * k, -belly(m) * .8 * k, 0, .02 * k, 0)
        p["feet"] = {(g, s): (-s * .03 * k, (.05 if g == "f" else -.05) * k, 0, 0) for g, s in LEGS}
        p["tuck"] = .9 * k
        p["neck"], p["head"] = (0, -.05 * k, 0), (0, .05 * k, 0)
        X.update(along=-6 * k, sy=1 - .04 * k, sx=1 + .03 * k)
    elif a == "ko":
        t = min(i, 6) / 6
        over = ez(cl(t / .7))
        air = math.sin(pi * cl(t / .7)) if t < .7 else 0.0
        p["root"] = (0, 0, -belly(m) * over, 0, -.16 * air, .04 * over)
        p["feet"] = {(g, s): ((s * .07 * over, -.10 * over * big, 0, -.4 * over) if g == "f" else (s * .07 * over, .10 * over * big, 0, .6 * over)) for g, s in LEGS}
        p["neck"] = (0, .10 * air - .14 * over, 0)
        p["head"] = (0, .18 * air - .08 * over, .20 * over)
        p["tuck"] = -.35 * over
        p["tail"] = (.1 * over, 0)
        X.update(along=-10 * over, lift=9 * air, tilt=-5 * air)
    elif a == "jump":
        p["tuck"] = 0.0
    return p, X


_own = quad_film.own_move


def own_move(m, a, i):
    p, X = _own(m, a, i)
    p["ears"] = {1: (0, 0), -1: (0, 0)}
    if a == "alarm":  # it shrinks into its shell and peeps up
        p["tuck"] = .6 * ez(cl(i / 3))
    return p, X


quad_film.move = move
quad_film.own_move = own_move
shape = quad_film.shape
SLOTS = quad_film.SLOTS

if __name__ == "__main__":
    quad_film.main()
