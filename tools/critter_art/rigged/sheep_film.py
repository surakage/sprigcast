"""sheep_film.py <kind> <out> [moves]: Drizzlet, Stormpuff and Tempestram's films: quad_film's moves on sheep.py, with a
sheep's own: a springy trot, a pronk for the jump, and the head butt (it backs up, drops its head and charges)."""
import math, os, sys
sys.path.insert(0, "/tmp/jk")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.environ["QUAD"] = "sheep"
import quad_film
from quad_film import *  # noqa: F401,F403
from quad_film import keyed, ez, cl, N, LEGS, tau, pi, NEAR

_base = quad_film.move


def move(m, a, i):
    p, X = _base(m, a, i)
    n = N[a]
    u = i / n
    big = 1 + m.K["up"] * 1.6
    p["jaw"] = min(p.get("jaw", 0.0), .30) if a not in ("hit", "ko") else p.get("jaw", 0.0)  # a sheep keeps its mouth nearly shut (it does not pant)
    if a in ("idle",):
        p["jaw"] = 0.0
        p["ears"] = {s: (.18 * max(0.0, math.sin(tau * u * 2 + s)), 0) for s in (-1, 1)}  # an ear flicks
    elif a == "walk":
        # a springy little trot: more bounce than a dog's, ears bobbing after
        bob = math.cos(tau * 2 * u)
        late = math.cos(tau * 2 * u - .9)
        x, y, z, yaw, pitch, roll = p["root"]
        p["root"] = (x, y, .020 * bob, yaw, pitch, roll)
        p["ears"] = {s: (.16 * late, 0) for s in (-1, 1)}
        p["tail"] = (.5 * math.sin(tau * 4 * u), .2)
        p["jaw"] = 0.0
        X["lift"] = 2.5 * max(0.0, -bob)
    elif a == "run":
        p["jaw"] = .15
        p["ears"] = {s: (-.25, .35) for s in (-1, 1)}
    elif a == "punch":
        # the head butt: a step back, the head drops so the brow (and horns) lead, a charge, the knock, a shake
        back = keyed([(0, 0), (.24, 1), (.38, 0), (1, 0)], u)
        go = keyed([(0, 0), (.26, 0), (.44, 1), (.62, 1), (1, 0)], u)
        knock = math.exp(-((u - .50) / .07) ** 2)
        shake = math.sin(tau * 3 * u) * (1 if .62 < u < .9 else 0)
        p = {"feet": {}, "eyes": "shut" if .40 < u < .62 else "open", "look": (.25, 0), "jaw": 0.0}
        p["root"] = (0, .12 * back - .22 * go * big, -.05 * back - .02 * go, 0, .06 * back + .16 * go, 0)
        p["feet"] = {("f", s): (0, .05 * back - .15 * go * big, 0, 0) for s in (-1, 1)}
        p["feet"].update({("h", s): (0, .05 * go, 0, 0) for s in (-1, 1)})
        p["neck"] = (0, .10 * back - .42 * go, 0)
        p["head"] = (.10 * shake, -.10 * back - .40 * go + .10 * knock, .08 * shake)
        p["tail"] = (.3 * shake, .3 * back - .2 * go)
        p["ears"] = {s: (-.2 * go + .2 * knock, .5 * go) for s in (-1, 1)}
        X.update(along=19 * go - 6 * back, sx=1 + .05 * go - .04 * back - .05 * knock, sy=1 - .03 * go + .04 * back + .04 * knock, lift=0.0, tilt=0.0)
    elif a == "guard":
        rock = math.sin(tau * u)
        p["neck"] = (0, -.34, 0)  # head down, brow forward
        p["head"] = (0, -.20 + .02 * rock, 0)
        p["jaw"] = 0.0
    return p, X


quad_film.move = move
shape = quad_film.shape
SLOTS = quad_film.SLOTS

if __name__ == "__main__":
    quad_film.main()
