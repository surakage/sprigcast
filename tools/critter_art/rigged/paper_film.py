"""paper_film.py <kind> <out> [moves]: the paper family's films (Origamouse, Origaminx, Foldrake): quad_film's moves
on paper.py. The mouse scurries and whips its paper tail round as a paper cut; the lynx swats with a front paw; the
dragon beats its page wings as it runs and jumps, and spins to slash with its tail, wings spread."""
import math, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.environ["QUAD"] = "paper"
import quad_film
from quad_film import *  # noqa: F401,F403
from quad_film import keyed, ez, cl, N, LEGS, step, NEAR, rear

tau, pi = math.tau, math.pi
_base_move = quad_film.move


def whip(m, p, X, u):
    """The paper cut: it coils, then spins right round with its tail swung out stiff, edge first."""
    back = keyed([(0, 0), (.22, 1), (.36, 0), (1, 0)], u)
    go = keyed([(0, 0), (.26, 0), (.70, 1), (1, 1)], u)
    w = math.sin(pi * cl((u - .26) / .5))
    X["turn"] = go * tau
    p["root"] = (0, .04 * back, -.03 * back, .25 * back, 0, 0)
    p["neck"] = (.3 * back - .25 * w, 0, 0)
    p["head"] = (.2 * back - .2 * w, .05 * w, 0)
    p["tail"] = (.9 * back - .5 * w, .12 * w)
    p["tail2"] = (.7 * back - .7 * w, .10 * w)
    p["jaw"] = .4 * w
    X["along"] = 8 * w - 3 * back
    X["sx"], X["sy"] = 1 + .05 * w - .03 * back, 1 - .03 * w + .03 * back
    return w, back


def swat(m, p, X, u, big):
    """The paw swat: it rears a little, lifts the near front paw high and brings it down and across."""
    back = keyed([(0, 0), (.24, 1), (.40, 0), (1, 0)], u)
    go = keyed([(0, 0), (.26, 0), (.44, 1), (.62, 1), (1, 0)], u)
    up_ = keyed([(0, 0), (.24, 1), (.36, 1), (.50, 0), (1, 0)], u)
    x, y, z, yaw, pitch, roll = rear(m, .30 * max(back, go * .7))
    p["root"] = (x, y + .06 * back - .14 * go * big, z, yaw, pitch, roll)
    p["free"] = [("f", NEAR)]
    p["feet"] = {("f", NEAR): (NEAR * .04, .04 * up_ - .26 * go * big, .30 * up_ * big + .08 * go, -1.1 * up_ - .2 * go)}
    p["feet"][("f", -NEAR)] = (0, -.06 * go * big, 0, 0)
    p["neck"] = (0, .10 * back - .16 * go, 0)
    p["head"] = (0, .05 * back - .10 * go, -.10 * go)
    p["jaw"] = .5 * go
    p["tail"] = (0, .3 * go)
    p["ears"] = {s: (.1 * go, .3 * go) for s in (-1, 1)}
    X["along"] = 15 * go - 4 * back
    X["sx"], X["sy"] = 1 + .05 * go - .03 * back, 1 - .03 * go + .03 * back


def move(m, a, i):
    n = N[a]
    u = i / n
    K = m.K
    big = 1 + K["up"] * 1.6
    kind = "mouse" if K["write"] else "drake" if K["wings"] else "lynx"
    if a == "punch":
        p, X = _base_move(m, "idle", 0.0)
        p["look"] = (.25, 0)
        if kind == "lynx":
            swat(m, p, X, u, big)
        else:
            w, back = whip(m, p, X, u)
            if kind == "drake":
                p["wings"] = {s: (.25 * back + .75 * w, -.3 * back + .2 * w) for s in (-1, 1)}
        return p, X
    p, X = _base_move(m, a, i)
    if a == "walk":
        p["jaw"] = 0.0
        if kind == "mouse":  # a scurry: two quick short strides to the loop, nose down and twitching
            for (g, s) in LEGS:
                ph = 2 * u + (0 if (g == "f") == (s == NEAR) else .5)
                p["feet"][(g, s)] = step(ph, .075 * big, .055 * big)
            bob = math.cos(tau * 4 * u)
            p["root"] = (0, 0, -.010 + .006 * bob, 0, .015 * math.sin(tau * 4 * u), .02 * math.sin(tau * 2 * u))
            p["head"] = (0, .06 + .03 * math.sin(tau * 4 * u), 0)
    if kind == "drake":
        fl = math.sin(tau * u)
        if a == "idle":
            p["wings"] = {s: (.05 * fl, 0) for s in (-1, 1)}
        elif a == "walk":
            p["wings"] = {s: (.08 * math.sin(tau * 2 * u), 0) for s in (-1, 1)}
        elif a == "run":  # the wings beat once a bound: down as it pushes off, up through the float
            p["wings"] = {s: (.35 + .55 * math.sin(tau * (u - .30)), .10) for s in (-1, 1)}
            X["lift"] = X["lift"] * 1.5
        elif a == "jump":
            air = cl((u - .26) / .50)
            hgt = math.sin(pi * air) if 0 < air < 1 else 0.0
            p["wings"] = {s: (.9 * hgt * math.cos(pi * air * 1.2) + .3 * hgt, 0) for s in (-1, 1)}
        elif a == "cheer":
            p["wings"] = {s: (.55 + .35 * math.sin(tau * 4 * u), 0) for s in (-1, 1)}
        elif a == "dance":
            p["wings"] = {s: (.30 + .30 * math.sin(tau * 4 * u) * s, 0) for s in (-1, 1)}
        elif a == "wave":
            up = keyed([(0, 0), (.18, 1), (.82, 1), (1, 0)], u)
            p["wings"] = {s: (.35 * up + .12 * up * math.sin(tau * 3 * u), 0) for s in (-1, 1)}
        elif a == "guard":
            p["wings"] = {s: (.45, .25) for s in (-1, 1)}
        elif a in ("hit", "dodge"):
            k = math.sin(pi * cl(u * 1.1))
            p["wings"] = {s: (.4 * k, -.2 * k) for s in (-1, 1)}
        elif a == "sleep":
            k = ez(cl(u / .25))
            p["wings"] = {s: (-.25 * k, -.35 * k) for s in (-1, 1)}
        elif a == "ko":
            over = ez(cl(min(i, 6) / 6 / .7))
            p["wings"] = {s: (.5 * math.sin(pi * over) - .30 * over, -.2 * over) for s in (-1, 1)}
    return p, X


def flap(a, i):
    """Where the wings are in their beat (an angle) for picture i of move a: whole beats inside every loop the game plays."""
    if a == "idle":
        return tau * (i / 8 if i < 24 else 0.0)
    if a == "wave":
        return tau * (i / 4 if i < 4 else (i - 4) / 6)
    if a == "sleep":
        return 0.0
    return tau * i / (8 if N.get(a, 16) >= 16 else N.get(a, 8))


HOVER = 34.0  # how far off the ground the dragon holds itself (in the film's units)


def hover(m, a, i, p, X, f=None):
    """The dragon in flight (its run): its wings beat, its body rides up after each downstroke, its legs hang tucked
    under it."""
    f = flap(a, i) if f is None else f
    beat = math.sin(f)
    keep = {("f", NEAR): p.get("feet", {}).get(("f", NEAR))} if a == "wave" else {}
    pad = .03 * math.sin(f + 1.0) if a in ("walk",) else 0.0
    back = .10 if a == "run" else 0.0
    p["free"] = list(LEGS)
    p["feet"] = {(g, s): ((s * .01, .04 + back + pad * s, .07, .5) if g == "f" else (s * .01, -.02 + back * 1.6 - pad * s, .06, -.3 + 1.2 * back * 4)) for g, s in LEGS}
    for k, v in keep.items():
        if v is not None:
            p["feet"][k] = v
    if a in ("wave", "walk", "run"):
        pitch = {"wave": -.22 * keyed([(0, 0), (.18, 1), (.82, 1), (1, 0)], i / N[a]), "walk": .07, "run": .20}[a]
        p["root"] = (0, 0, 0, 0, pitch, 0)
        if a == "run":
            p["chest"], p["neck"], p["head"] = (0, 0, 0), (0, -.14, 0), (0, .12, 0)
            p["tail"], p["tail2"] = (0, .10 + .08 * math.sin(f - 1.5)), (0, .10 * math.sin(f - 2.2))
            p["ears"] = {s: (.3, .5) for s in (-1, 1)}
            X["sx"], X["sy"] = 1.0, 1.0
    big = 1.25 if a == "run" else 1.0
    p["wings"] = {s: (.28 + .58 * big * beat, .06 * math.cos(f)) for s in (-1, 1)}
    X["lift"] = X.get("lift", 0.0) * (.4 if a not in ("jump",) else 1.0) + HOVER + 3.0 * math.sin(f - 1.3)
    return p, X


_base_played = quad_film.played


def played(mv, period=6.0):
    inner = _base_played(mv, period)

    def f(m, a, i):
        p, X = inner(m, a, i)
        if m.K["wings"]:  # legs and wings: it stands and walks on its legs and flies when it runs (user rule)
            if a == "run":
                hover(m, a, i, p, X)
            elif a == "ko":
                o = ez(cl(min(i, 6) / 6 / .7))
                p["tail"], p["tail2"] = (.5 * o, .06 * o), (.4 * o, .04 * o)  # the long tail lies out on the floor beside it
            elif a == "sleep":
                o = ez(cl(i / 2))
                p["tail"], p["tail2"] = (.9 * o, .06 * o), (.7 * o, .04 * o)
        return p, X
    return f


_base_own = quad_film.own_move


def own_move(m, a, i):
    """Critter Catch's moves. The dragon makes them on the ground, but its run is a flight, so its look ends by lifting
    off into the first picture of that flight."""
    p, X = _base_own(m, a, i)
    if not m.K["wings"]:
        return p, X
    if a == "flail":  # pulled up in the light: its wings beat hard
        f = tau * i / 4
        p["wings"] = {s: (.30 + .55 * math.sin(f), 0) for s in (-1, 1)}
    if a == "look" and i > 7:
        w = ez((i - 7) / 7)
        Pr, Xr = played(move)(m, "run", 0)
        P0, X0 = _base_own(m, a, 7)
        lerp = lambda u, v: tuple(x + (y - x) * w for x, y in zip(u, v))
        for k, n0 in (("root", 6), ("chest", 3), ("neck", 3), ("head", 3), ("tail", 2), ("tail2", 2)):
            p[k] = lerp(P0.get(k, (0,) * n0), Pr.get(k, (0,) * n0))
        p["free"] = list(LEGS)
        p["feet"] = {k: lerp((0, 0, 0, 0), Pr["feet"][k]) for k in LEGS}
        p["wings"] = {s: lerp((0, 0), Pr["wings"][s]) for s in (-1, 1)}
        p["ears"] = {s: lerp(P0["ears"][s], Pr["ears"][s]) for s in (-1, 1)}
        for k in ("lift", "sx", "sy"):
            X[k] = X0[k] + (Xr[k] - X0[k]) * w
    return p, X


_base_shape = quad_film.shape


def shape(m, a, i):
    """A flyer that is knocked out falls all the way to the floor and lies on it; asleep, it rests on the floor (user rule)."""
    V, A = _base_shape(m, a, i)
    if m.K["wings"] and a in ("ko", "sleep"):
        k = ez(cl(min(i, 6) / (4 if a == "ko" else 2)))
        V[:, 2] -= float(V[:, 2].min()) * k
    return V, A


quad_film.move, quad_film.played, quad_film.own_move, quad_film.shape = move, played, own_move, shape

if __name__ == "__main__":
    quad_film.main()
