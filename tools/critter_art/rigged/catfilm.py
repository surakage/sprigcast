"""catfilm.py <kind> <out> [moves]: Dusklet, Gloamcat and Nocturnyx's films: quad_film's four-legged moves on cat.py,
with a cat's own attack (it sits back on its haunches, lifts a front paw by its ear and swats, with a hiss) and no
dog's pant: a cat keeps its mouth shut."""
import math, os, sys
sys.path.insert(0, "/tmp/jk")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.environ["QUAD"] = "cat"
import quad_film
from quad_film import *  # noqa: F401,F403
from quad_film import keyed, sit, N, NEAR, tau

dog_move, dog_stand = quad_film.move, quad_film.stand_move


def move(m, a, i):
    p, X = dog_move(m, a, i)
    u = i / N[a]
    if a == "idle":
        p["jaw"] = 0.0
    elif a == "punch":
        big = 1 + m.K["up"] * 1.6
        wind = keyed([(0, 0), (.25, 1), (.40, 0), (1, 0)], u)
        hit = keyed([(0, 0), (.28, 0), (.42, 1), (.58, 1), (.82, 0), (1, 0)], u)
        k = max(wind, hit)
        X = dict(sx=1.0, sy=1.0, tilt=0.0, lift=0.0, along=15 * hit - 4 * wind, turn=0.0)
        p = {"feet": {}, "eyes": "open", "look": (.25, 0)}
        p["root"] = sit(m, .48 * k)
        p["feet"].update({("h", s): (s * .05 * k, -.10 * k * big, 0, 0) for s in (-1, 1)})
        p["free"] = [("f", NEAR)] if k > .05 else []
        p["feet"][("f", NEAR)] = (NEAR * .06 * k, -.22 * wind - .52 * hit, (.66 * wind + .34 * hit) * big, -1.4 * wind + .2 * hit) if k > .05 else (0, 0, 0, 0)
        p["feet"][("f", -NEAR)] = (0, -.05 * hit, 0, 0)
        p["chest"] = (-.10 * NEAR * wind + .14 * NEAR * hit, .04 * k, 0)
        p["neck"] = (0, -.10 * wind + .14 * hit, 0)
        p["head"] = (0, -.06 * wind + .10 * hit, .10 * wind)
        p["jaw"] = .75 * hit
        p["tail"] = (.5 * math.sin(tau * 2 * u) * k, .15 * k)
        p["tail2"] = (.5 * math.sin(tau * 2 * u - .8) * k, 0)
        p["ears"] = {s: (.25 * hit, .55 * hit) for s in (-1, 1)}
    return p, X


def stand_move(m, i):
    p, X = dog_stand(m, i)
    p["jaw"] = 0.0
    return p, X


quad_film.move, quad_film.stand_move = move, stand_move
if __name__ == "__main__":
    quad_film.main()
