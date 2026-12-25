"""lq_film.py <kind> <out> [moves]: quad_film's moves for Larch's two four-legged families, with their own attacks.
QUAD=fawn: Seedlet, Saplimb, Oakenhart (deer): mouth shut as they go, the attack is a butt with the cap or the antlers,
a cheer is a prance (they rear only a little, so antlers stay in the picture).
QUAD=pup: Dandelet, Puffpaw, Galefluff: the attack is a pounce; Galefluff drifts a little off the ground."""
import math, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import quad_film as Q
from quad_film import keyed, cl, ez, LEGS, rear, tau, pi

DEER = os.environ.get("QUAD") == "fawn"
base = Q.move


def move(m, a, i):
    K = m.K
    big = 1 + K["up"] * 1.6
    n = Q.N[a]
    u = i / n
    if a == "punch":
        p, X = base(m, "guard", 0)
        X = dict(sx=1.0, sy=1.0, tilt=0.0, lift=0.0, along=0.0, turn=0.0)
        p = {"feet": {}, "ears": {1: (0, 0), -1: (0, 0)}, "eyes": "open", "jaw": 0.0, "look": (.25, 0)}
        back = keyed([(0, 0), (.22, 1), (.36, 0), (1, 0)], u)
        if DEER:  # the butt: it draws back and lowers its head, drives forward off its hind legs, and recovers
            go = keyed([(0, 0), (.24, 0), (.42, 1), (.62, 1), (1, 0)], u)
            p["root"] = (0, .10 * back - .22 * go * big, -.05 * back - .03 * go, 0, .07 * back + .14 * go, 0)
            p["feet"] = {("f", s): (0, -.15 * go * big, 0, 0) for s in (-1, 1)}
            p["feet"].update({("h", s): (0, .05 * go, 0, 0) for s in (-1, 1)})
            low = .55 if K["antler"] >= 1 else 1.0  # the stag lowers its great crown less far
            p["neck"] = (0, .10 * back - .50 * go * low, 0)
            p["head"] = (0, -.20 * back - .42 * go * low, 0)
            p["tail"] = (0, .5 * go)
            p["ears"] = {s: (.15 * go, .55 * go + .2 * back) for s in (-1, 1)}
            p["eyes"] = "shut" if .36 < u < .66 else "open"
            X["along"] = (17 - 23 * (K["antler"] >= 1)) * go - 5 * back  # Oakenhart's wide crown stays inside the picture
            X["sx"], X["sy"] = 1 + .06 * go - .04 * back, 1 - .04 * go + .04 * back
        else:  # the pounce: a play-bow crouch, a spring with both front paws reaching, a landing on them
            go = keyed([(0, 0), (.22, 0), (.40, 1), (.62, 1), (.86, 0), (1, 0)], u)
            tip = keyed([(0, 0), (.22, 0), (.36, 1), (.50, .1), (.62, -.55), (.84, 0), (1, 0)], u)
            air = math.sin(pi * cl((u - .24) / .42)) if .24 < u < .66 else 0.0
            p["root"] = (0, .09 * back - .16 * go * big, -.08 * back, 0, .16 * back - .34 * tip, 0)
            p["free"] = [("f", s) for s in (-1, 1)] if air > .05 else []
            p["feet"] = {("f", s): ((s * .04 * air, -.20 * air * big, .05 * air, -.9 * air) if air > .05 else (0, -.14 * go * big, 0, 0)) for s in (-1, 1)}
            p["feet"].update({("h", s): (0, .10 * go * big, 0, .5 * air) for s in (-1, 1)})
            p["neck"] = (0, .14 * back - .10 * go, 0)
            p["head"] = (0, -.10 * back + .16 * go, 0)
            p["jaw"] = .7 * go
            p["tail"] = (.3 * math.sin(tau * 3 * u), .5 * go - .3 * back)
            p["ears"] = {s: (.2 * go, .5 * go - .2 * back) for s in (-1, 1)}
            p["eyes"] = "happy" if go > .5 else "open"
            X["along"] = 16 * go - 5 * back
            X["lift"] = 15 * air
            X["sx"], X["sy"] = 1 + .05 * air - .04 * back, 1 - .03 * air + .05 * back
        return afloat(m, a, u, p, X)
    if a == "cheer" and DEER:  # a prance on the spot: little hops, the front hooves tucked up in turn, head tossing
        hop = max(0.0, math.sin(tau * 2 * u))
        beat = math.sin(tau * 2 * u)
        p, X = base(m, "idle", 0)
        th = .16 + .10 * hop
        p["root"] = rear(m, th)
        p["free"] = [("f", s) for s in (-1, 1)]
        p["feet"] = {("f", s): (s * .02, -.02, .08 + .10 * max(0.0, beat * s), -.7 * max(0.0, beat * s) - .2) for s in (-1, 1)}
        p["neck"] = (0, -.10 - .10 * hop, 0)
        p["head"] = (.10 * math.sin(tau * u), -.06 + .08 * hop, .14 * math.sin(tau * 2 * u))
        p["tail"] = (.5 * math.sin(tau * 4 * u), .5)
        p["ears"] = {s: (.2 + .25 * hop, .15 * hop) for s in (-1, 1)}
        p["eyes"], p["jaw"] = "happy", .0
        X["lift"] = 8 * hop
        X["sy"], X["sx"] = 1 + .03 * beat, 1 - .02 * beat
        return p, X
    p, X = base(m, a, i)
    if DEER and a in ("walk", "run", "idle", "guard", "dodge", "dance", "wave", "jump"):
        p["jaw"] = 0.0
        if a == "walk":  # a deer steps high and nods as it goes
            p["head"] = (0, p["head"][1] + .04 * math.sin(tau * 2 * u), 0)
    return afloat(m, a, u, p, X)


HOVER = .34  # Galefluff rides the wind: it floats this far off the ground in every move, and comes down only asleep or knocked out


def afloat(m, a, u, p, X):
    if DEER or m.K.get("ruff", 0) < 1:
        return p, X
    air = 1 - ez(cl(u * Q.N["sleep"] / 2)) if a == "sleep" else 1 - ez(cl(u * Q.N.get("ko", 14) / 4)) if a == "ko" else 1.0
    X["lift"] = X.get("lift", 0.0) + (HOVER + .035 * math.sin(tau * 2 * u)) * air / Q.ART
    if a in ("walk", "run", "look") and air:  # no steps in the air: the legs hang and paddle, or stretch out in a dash
        ph = tau * 2 * u
        p["free"] = [(e, s) for e in "fh" for s in (-1, 1)]
        if a == "run":
            p["feet"] = {("f", s): (0, -.13 + .02 * math.sin(ph), .09, -.8) for s in (-1, 1)}
            p["feet"].update({("h", s): (0, .15 + .02 * math.sin(ph), .08, .8) for s in (-1, 1)})
        else:
            p["feet"] = {(e, s): (0, .035 * math.sin(ph + (0 if (e == "f") == (s > 0) else pi)), .04 + .02 * math.cos(ph + (0 if (e == "f") == (s > 0) else pi)), -.25 if e == "f" else .25) for e in "fh" for s in (-1, 1)}
    return p, X


Q.move = move
_stand, _own = Q.stand_move, Q.own_move


def stand_move(m, i):
    p, X = _stand(m, i)
    if DEER:
        p["jaw"] = 0.0
    return afloat(m, "stand", i / 72, p, X)


def own_move(m, a, i):
    p, X = _own(m, a, i)
    if DEER:
        p["jaw"] = min(p.get("jaw") or 0.0, .30) if a in ("call", "flail") else 0.0
    if DEER and a == "burst" and m.K["antler"] >= 1:  # the stag's crown would leave the picture at the top of its rear
        k = (0, .03, .07, .07, .03)[i] if i < 5 else 0.0
        X["sy"], X["sx"] = X["sy"] * (1 - k), X["sx"] * (1 + .4 * k)
    return afloat(m, a, i / max(1, Q.SLOTS.get(a, 16)), p, X)


Q.stand_move, Q.own_move = stand_move, own_move

if __name__ == "__main__":
    Q.main()
