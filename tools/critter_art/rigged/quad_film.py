"""quad_film.py <kind> <out dir> [move[/i...],...]: the 13 Chat Walkers moves for the four-legged critters of quad.py
(Kelpup, Kelphound) in the app's frame. They move as dogs do: the walk is a trot (diagonal legs together), the run is
a bounding gallop, the attack is a lunge and bite, the wave is a sit with one front paw lifted, cheering is rearing up
on the hind legs. Paws are planted by reach, so a paw on the ground stays where it is while the body moves.
POSES=<stage_poses.json> PX=220 gives Critter Catch's stage moves (timed by the game's list)."""
import json, math, os, sys, time
sys.path.insert(0, "/tmp/jk")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np
import importlib
C = importlib.import_module(os.environ.get("QUAD", "quad"))  # misthare.py and other four-legged files share these moves
from brick_film import keyed, roty, rotz, ez, cl, N, SIDE, ART, PX, W, H, eased, played, stand_beat, plus, STAND, chan, mix, SLOTS, TURNED
from stage import Stage

tau, pi = math.tau, math.pi
NEAR = -1  # the side towards the viewer in side moves
LEGS = C.LEGS
HARE = getattr(C, "GAIT", "") == "hare"  # hops, and kicks with its hind legs
GOAT = getattr(C, "GAIT", "") == "goat"  # butts with its horns
BEAR = getattr(C, "GAIT", "") == "bear"  # swats with a front paw
LIZARD = getattr(C, "GAIT", "") == "lizard"  # low and sprawled; whips its tail
TOP = 2.72


def step(ph, a, h, duty=.6, toe=.55):
    """One paw through a stride: on the ground it slides back from -a to +a, then lifts and swings forward."""
    ph %= 1.0
    if ph < duty:
        return (0, -a + 2 * a * ph / duty, 0, 0)
    t = (ph - duty) / (1 - duty)
    return (0, a - 2 * a * ez(t), h * math.sin(pi * t), toe * math.sin(pi * t))


def rear(m, th, z=0.0):
    """The body tipped up by th about the hips, which stay where they are."""
    half = m.K["long"] / 2
    return (0, half * (1 - math.cos(th)), half * math.sin(th) + z, 0, -th, 0)


def sit(m, th):
    """Sat down: the shoulders stay where they are and the hips go down."""
    d = m.K["long"] / 2 + .10
    return (0, -d * (1 - math.cos(th)), -d * math.sin(th), 0, -th, 0)


def move(m, a, i):
    n = N[a]
    u = i / n
    K = m.K
    big = 1 + K["up"] * 1.6  # longer legs take longer strides
    X = dict(sx=1.0, sy=1.0, tilt=0.0, lift=0.0, along=0.0, turn=0.0)
    p = {"feet": {}, "ears": {1: (0, 0), -1: (0, 0)}, "eyes": "open", "jaw": 0.0, "look": (.25, 0) if a in SIDE else (0, 0)}
    wag = math.sin(tau * 2 * u)
    if a == "idle":
        br = math.sin(tau * u)
        p["root"] = (0, 0, .008 * br, 0, 0, 0)
        p["chest"] = (0, .02 * br, 0)
        p["head"] = (.16 * math.sin(tau * u), .04 + .03 * br, .08 * math.sin(tau * u + 1))
        p["tail"] = (.45 * wag, .05)
        p["tail2"] = (.35 * math.sin(tau * 2 * u - .8), 0)
        p["ears"] = {s: (.10 * max(0, math.sin(tau * u * 2 + s)), 0) for s in (-1, 1)}
        p["eyes"] = "shut" if 11.5 <= i < 13.5 else "open"
        p["jaw"] = .30 if 16 <= i <= 22 else 0.0  # a little pant
        p["look"] = (.3 * math.sin(tau * u), 0)
    elif a == "walk" and HARE:
        # a hare's hop: the front paws reach and land one after the other, then both hind feet swing up together
        # outside them and push off; the rump rises as they come under, the ears bounce after
        st = .13 * big
        for sd in (-1, 1):
            p["feet"][("f", sd)] = step(u + (.06 if sd == NEAR else 0), st, .08 * big, duty=.55)
            p["feet"][("h", sd)] = step(u + .50, st * 1.25, .13 * big, duty=.50, toe=.9)
        hop = math.sin(tau * (u - .05))
        late = math.sin(tau * (u - .22))
        p["root"] = (0, 0, .020 * max(0.0, -hop), 0, .13 * hop, 0)
        p["chest"] = (0, .06 * hop, 0)
        p["neck"] = (0, -.08 * hop, 0)
        p["head"] = (0, .05 - .06 * hop, 0)
        p["tail"] = (0, .25 * late)
        p["ears"] = {sd: (.05, -.22 * late) for sd in (-1, 1)}
        X["lift"] = 3 * max(0.0, hop)
    elif a == "punch" and HARE:
        # the hind-leg kick: it crouches, springs up tipping back, drives both hind feet out in front, and lands
        back = keyed([(0, 0), (.22, 1), (.36, 0), (1, 0)], u)
        go = keyed([(0, 0), (.24, 0), (.42, 1), (.60, 1), (.82, 0), (1, 0)], u)
        kick = keyed([(0, 0), (.30, 0), (.44, 1), (.56, 1), (.70, 0), (1, 0)], u)
        x, y, z, yaw, pitch, roll = rear(m, .55 * go)
        p["root"] = (x, y - .10 * go * big, z - .06 * back, yaw, pitch - .22 * go, roll)
        p["free"] = list(LEGS) if go > .05 else []
        p["feet"] = {("f", sd): (sd * .03 * go, .06 * go, .05 * go, -.4 * go) for sd in (-1, 1)}
        p["feet"].update({("h", sd): (sd * .02 * go, (.10 - .42 * kick) * go * big, .05 * go + .06 * kick, -1.0 * kick) for sd in (-1, 1)})
        p["neck"] = (0, -.10 * back - .28 * go, 0)
        p["head"] = (0, -.05 * back - .22 * go, 0)
        p["jaw"] = .5 * kick
        p["tail"] = (0, .4 * go)
        p["ears"] = {sd: (.10 * go, .65 * go - .2 * back) for sd in (-1, 1)}
        X["along"] = 15 * go - 4 * back
        X["lift"] = 16 * math.sin(pi * cl((u - .24) / .58)) if .24 < u < .82 else 0.0
        X["sx"], X["sy"] = 1 - .04 * back + .02 * go, 1 + .05 * back - .02 * go
    elif a == "walk":
        # a trot: diagonal pairs step together, the body bobs twice a stride
        st = .12 * big
        for (g, s) in LEGS:
            ph = u + (0 if (g == "f") == (s == NEAR) else .5)
            p["feet"][(g, s)] = step(ph, st, .09 * big)
        bob = math.cos(tau * 2 * u)
        p["root"] = (0, 0, .012 * bob, 0, .02 * math.sin(tau * 2 * u), .03 * math.sin(tau * u))
        p["neck"] = (0, .04 * bob, 0)
        p["head"] = (0, .05 - .04 * bob, 0)
        p["tail"] = (.40 * math.sin(tau * 2 * u), .15)
        p["tail2"] = (.30 * math.sin(tau * 2 * u - .9), 0)
        p["ears"] = {s: (.12 + .10 * bob, .10 * bob) for s in (-1, 1)}
        p["jaw"] = .25
    elif a == "run":
        # a bounding gallop: the front pair lands and pulls, the hind pair swings under and drives, with a float between
        st = .21 * big
        for (g, s) in LEGS:
            ph = u + (0 if g == "f" else .47) + (.06 if s == NEAR else 0)
            p["feet"][(g, s)] = step(ph, st, .15 * big, duty=.40, toe=.8)
        rock = math.cos(tau * (u - .05))
        fly = max(0.0, math.sin(tau * (u - .42))) ** 1.3 + .6 * max(0.0, math.sin(tau * (u + .08))) ** 1.3
        p["root"] = (0, 0, 0, 0, .15 * rock, 0)
        p["chest"] = (0, .10 * rock, 0)
        p["neck"] = (0, .10 * rock - .12, 0)
        p["head"] = (0, .08 * rock + .10, 0)
        p["tail"] = (0, -.55 + .15 * rock)
        p["tail2"] = (0, -.30)
        p["ears"] = {s: (.35 + .15 * rock, .55) for s in (-1, 1)}
        p["jaw"] = .45
        X["lift"] = 13 * fly
        X["sx"], X["sy"] = 1 + .05 * fly, 1 - .03 * fly
    elif a == "jump":
        cr = keyed([(0, 0), (.22, 1), (.34, 0), (.72, 0), (.84, .8), (1, 0)], u)  # crouch
        air = cl((u - .26) / .50)
        hgt = math.sin(pi * air) if 0 < air < 1 else 0.0
        p["root"] = (0, 0, -.13 * cr * (1 + K["up"]), 0, .10 * cr - .22 * hgt * math.cos(pi * air), 0)
        if hgt > 0:
            p["free"] = LEGS
            p["feet"] = {(g, s): ((0, -.10 * hgt, .10 * hgt, -.4 * hgt) if g == "f" else (0, .16 * hgt, .05 * hgt, .7 * hgt)) for g, s in LEGS}
        p["head"] = (0, .12 * hgt - .08 * cr, 0)
        p["tail"] = (.3 * wag, .3 * hgt - .2 * cr)
        p["ears"] = {s: (.5 * hgt, .3 * hgt) for s in (-1, 1)}
        p["eyes"] = "happy" if hgt > .5 else "open"
        p["jaw"] = .5 * hgt
        X["lift"] = 58 * hgt
        X["sy"], X["sx"] = 1 - .08 * cr + .06 * hgt, 1 + .06 * cr - .04 * hgt
    elif a == "wave":
        up = keyed([(0, 0), (.18, 1), (.82, 1), (1, 0)], u)
        wv = math.sin(tau * 3 * u)
        p["root"] = sit(m, .50 * up)
        p["feet"] = {("h", s): (s * .05 * up, -.10 * up * big, 0, 0) for s in (-1, 1)}
        p["free"] = [("f", NEAR)] if up > .05 else []
        p["feet"][("f", NEAR)] = (NEAR * .07 * up, -.30 * up, (.52 + .08 * wv) * up * big, (-1.2 + .5 * wv) * up) if up > .05 else (0, 0, 0, 0)
        p["chest"] = (0, .05 * up, 0)
        p["neck"] = (0, -.20 * up, 0)
        p["head"] = (-.10 * up, -.22 * up, .16 * up * math.sin(tau * 1.5 * u))
        p["tail"] = (.55 * wag * up, .25 * up)
        p["tail2"] = (.4 * math.sin(tau * 2 * u - .8) * up, 0)
        p["eyes"] = "happy" if .30 < u < .80 else "open"
        p["jaw"] = .5 if .2 < u < .84 else 0.0
        if i in (1, 15):
            p["eyes"] = "shut"
    elif a == "cheer":
        beat = math.sin(tau * 4 * u)
        hop = max(0.0, math.sin(tau * 2 * u))
        th = .64 + .06 * hop
        low = m.K["up"] if HARE else 0.0  # a tall hare with long ears rears less, or its ears leave the picture
        th -= .85 * low
        p["root"] = rear(m, th)
        p["free"] = [("f", s) for s in (-1, 1)]
        p["feet"] = {("f", s): (s * .04, -.06, .10 + .09 * beat * s, -.5 + .4 * beat * s) for s in (-1, 1)}
        p["neck"] = (0, -.45, 0)
        p["head"] = (0, -.25 + .06 * hop, .10 * math.sin(tau * 2 * u))
        p["tail"] = (.6 * math.sin(tau * 4 * u), .2)
        p["ears"] = {s: (.25 + .3 * hop, .2 * hop + 1.2 * low + (.8 if HARE and m.K["ear"] > 1.1 else 0.0)) for s in (-1, 1)}  # the longest ears lie further back
        p["eyes"], p["jaw"] = "happy", .6
        X["lift"] = 9 * hop * (1 - 2 * low)
        X["sy"], X["sx"] = 1 + .04 * math.sin(tau * 2 * u), 1 - .03 * math.sin(tau * 2 * u)
    elif a == "dance":
        beat = math.sin(tau * 4 * u)
        bob = abs(math.sin(tau * 2 * u))
        if i >= 16:
            X["turn"] = min(1.0, (i - 16 + .5) / 15) * tau
        X["sy"], X["sx"] = 1 - .06 * bob + .03, 1 + .04 * bob - .02
        # a play-bow bounce: front end down and paws patting left, right, tail high and wagging
        p["root"] = (.03 * beat, 0, -.03 * bob, .08 * beat, .16 * bob, .08 * beat)
        p["feet"] = {("f", s): (0, -.05, .10 * max(0.0, beat * s), .3 * max(0.0, beat * s)) for s in (-1, 1)}
        p["chest"] = (.08 * beat, .02, 0)
        p["head"] = (.12 * beat, .12 * bob, .20 * beat)
        p["tail"] = (.65 * math.sin(tau * 4 * u), .35)
        p["tail2"] = (.4 * math.sin(tau * 4 * u - 1), 0)
        p["ears"] = {s: (.2 + .3 * bob, .1) for s in (-1, 1)}
        p["eyes"], p["jaw"] = "happy", .55
        X["lift"] = 5 * bob
    elif a == "sleep":
        k = ez(cl(u / .25))
        br = math.sin(tau * 2 * u)
        down = (.335 + K["up"] - .02) * k  # the belly comes down to the ground, legs folded
        p["root"] = (0, 0, -down, .10 * k, 0, .10 * k)
        p["feet"] = {(g, s): ((s * .03, -.24 * k * big, 0, 0) if g == "f" else (s * .09 * k, -.22 * k * big, 0, 0)) for g, s in LEGS}
        p["chest"] = (.22 * k, -.04 * k, 0)
        p["neck"] = (.25 * k, -.40 * k - .15 * K["neck"] * k, 0)
        p["head"] = (.20 * k, -.10 * k, .15 * k)
        p["tail"] = (.9 * k, -.75 * k)
        p["tail2"] = (.7 * k, -.2 * k)
        p["ears"] = {s: (.25 * k, 0) for s in (-1, 1)}
        p["eyes"] = "shut" if i >= 2 else "half"
        X["sy"], X["sx"] = 1 + .025 * br * k, 1 - .012 * br * k
    elif a == "guard":
        rock = math.sin(tau * u)
        # braced low at the front, hackles up, a growl
        p["root"] = (0, .03 + .012 * rock, -.05, 0, .14, 0)
        p["feet"] = {("f", s): (s * .03, -.07, 0, 0) for s in (-1, 1)}
        p["neck"] = (0, -.18, 0)
        p["head"] = (0, .16 + .02 * rock, 0)
        p["tail"] = (.12 * rock, -.35)
        p["ears"] = {s: (.05, .45) for s in (-1, 1)}
        p["jaw"] = .18 + .05 * rock
    elif a == "punch" and LIZARD:
        # the tail whip: it coils, then spins right round, the tail swung out stiff behind it
        back = keyed([(0, 0), (.22, 1), (.36, 0), (1, 0)], u)
        go = keyed([(0, 0), (.26, 0), (.70, 1), (1, 1)], u)
        whip = math.sin(pi * cl((u - .26) / .5))
        X["turn"] = go * tau
        p["root"] = (0, .04 * back, -.03 * back, .25 * back, 0, 0)
        p["neck"] = (.3 * back - .25 * whip, 0, 0)
        p["head"] = (.2 * back - .2 * whip, .05 * whip, 0)
        p["tail"] = (.9 * back - .5 * whip, .12 * whip)
        p["tail2"] = (.7 * back - .7 * whip, .10 * whip)
        p["jaw"] = .5 * whip
        X["along"] = 8 * whip - 3 * back
        X["sx"], X["sy"] = 1 + .05 * whip - .03 * back, 1 - .03 * whip + .03 * back
    elif a == "punch" and BEAR:
        # the paw swat: it rears a little, lifts the near front paw high and brings it down and across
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
        p["jaw"] = .6 * go
        p["tail"] = (0, .3 * go)
        p["ears"] = {s: (.1 * go, .3 * go) for s in (-1, 1)}
        X["along"] = 15 * go - 4 * back
        X["sx"], X["sy"] = 1 + .05 * go - .03 * back, 1 - .03 * go + .03 * back
    elif a == "punch" and GOAT:
        # the head butt: it steps back and rears a little, drops its head so the horns lead, and drives forward
        back = keyed([(0, 0), (.24, 1), (.38, 0), (1, 0)], u)
        go = keyed([(0, 0), (.26, 0), (.42, 1), (.60, 1), (1, 0)], u)
        p["root"] = (0, .12 * back - .22 * go * big, .03 * back - .04 * go, 0, -.16 * back + .14 * go, 0)
        p["feet"] = {("f", s): (0, -.16 * go * big, .06 * back, .3 * back) for s in (-1, 1)}
        p["feet"].update({("h", s): (0, .05 * go, 0, 0) for s in (-1, 1)})
        p["neck"] = (0, .22 * back - .50 * go, 0)
        p["head"] = (0, .10 * back - .55 * go, 0)
        p["tail"] = (0, .4 * go - .2 * back)
        p["ears"] = {s: (.1 * go, .5 * go) for s in (-1, 1)}
        p["eyes"] = "shut" if .40 < u < .62 else "open"
        X["along"] = 18 * go - 6 * back
        X["sx"], X["sy"] = 1 + .06 * go - .04 * back, 1 - .04 * go + .04 * back
    elif a == "punch":
        # the bite: draw back, lunge with the jaws wide, snap shut, shake, recover
        back = keyed([(0, 0), (.22, 1), (.36, 0), (1, 0)], u)
        go = keyed([(0, 0), (.24, 0), (.42, 1), (.62, 1), (1, 0)], u)
        snap = keyed([(0, 0), (.2, .5), (.40, 1), (.48, 1), (.56, 0), (1, 0)], u)
        shake = math.sin(tau * 3 * u) if .5 < u < .85 else 0.0
        p["root"] = (0, .10 * back - .20 * go * big, -.06 * back - .02 * go, 0, .10 * back + .06 * go, 0)
        p["feet"] = {("f", s): (0, -.14 * go * big, 0, 0) for s in (-1, 1)}
        p["feet"].update({("h", s): (0, .04 * go, 0, 0) for s in (-1, 1)})
        p["neck"] = (0, .12 * back - .30 * go, 0)
        p["head"] = (.22 * shake, -.05 * back + .26 * go, .15 * shake)
        p["jaw"] = 1.15 * snap
        p["tail"] = (.2 * shake, -.3 * go)
        p["ears"] = {s: (.2 * go, .5 * go) for s in (-1, 1)}
        X["along"] = 17 * go - 5 * back
        X["sx"], X["sy"] = 1 + .06 * go - .04 * back, 1 - .04 * go + .04 * back
    elif a == "hit":
        k = math.sin(pi * cl(u * 1.15))
        p["root"] = (0, .10 * k, .02 * k, 0, -.14 * k, 0)
        p["neck"] = (0, .20 * k, 0)
        p["head"] = (.10 * k, .22 * k, -.2 * k)
        p["tail"] = (0, -.5 * k)
        p["ears"] = {s: (.6 * k, -.3 * k) for s in (-1, 1)}
        p["eyes"], p["jaw"] = "hurt", .5
        X["along"], X["tilt"] = -8 * k, -5 * k
    elif a == "dodge":
        k = math.sin(pi * u)
        p["root"] = (0, .12 * k, -.15 * k * (1 + K["up"]), 0, .05 * k, 0)
        p["neck"] = (0, -.30 * k, 0)
        p["head"] = (0, .15 * k, 0)
        p["tail"] = (0, -.5 * k)
        p["ears"] = {s: (.1, .5 * k) for s in (-1, 1)}
        p["jaw"] = .2 if i > 3 else 0.0
        X["along"] = -9 * k
        X["sy"], X["sx"] = 1 - .10 * k, 1 + .06 * k
    elif a == "ko":
        # knocked back and up, it lands flat on its belly, legs splayed out front and back, chin on the ground, and lies still
        # (the game then turns it to dust)
        t = min(i, 6) / 6
        over = ez(cl(t / .7))
        air = math.sin(pi * cl(t / .7)) if t < .7 else 0.0
        down = (.335 + K["up"] - .03) * over
        p["root"] = (0, 0, -down, 0, -.22 * air, .06 * over)
        p["feet"] = {(g, s): ((s * .05 * over, -.30 * over * big, 0, -.5 * over) if g == "f" else (s * .08 * over, .30 * over * big, 0, .9 * over)) for g, s in LEGS}
        p["chest"] = (0, -.05 * over, 0)
        p["neck"] = (0, .12 * air - .42 * over - .15 * K["neck"] * over, 0)
        p["head"] = (0, .22 * air - .06 * over, .22 * over)
        p["tail"] = (.15 * over, -.85 * over)
        p["tail2"] = (0, -.25 * over)
        p["ears"] = {s: (.40 * over, .25 * air + .15 * over) for s in (-1, 1)}
        p["eyes"] = "hurt" if i < 2 else "out"
        p["jaw"] = .40 * air
        X["along"], X["lift"], X["tilt"] = -12 * over, 12 * air, -6 * air
    return p, X


def stage_move(m, a, i, P):
    if a in ("idle", "run"):
        return played(move, 6.0)(m, a, i)
    up = {s: ez(cl(((P.get(k) or (0, 0))[1] - .38) / .55)) for s, k in ((-1, "front"), (1, "back"))}
    k = max(up.values())
    tuck, sway, nod, turn = P.get("tuck", 0.0) or 0.0, P.get("sway", 0.0), P.get("nod", 0.0), P.get("turn", 0.0)
    p = {"root": rear(m, .78 * k), "free": [("f", s) for s in (-1, 1)] if k > .03 else [],
         "feet": {("f", s): (s * .04 * k, -.06 * k, (.06 + .10 * up[s]) * k, (-.6 + .2 * sway * s) * up[s]) for s in (-1, 1)} if k > .03 else {},
         "neck": (0, -.42 * k, 0), "head": (.30 * turn, -.22 * k - nod * .8, .08 * sway), "tail": (.5 * sway, .2 * k - .4 * abs(tuck)),
         "ears": {s: (.2 * k + .2 * abs(tuck), .3 * abs(tuck)) for s in (-1, 1)},
         "eyes": P["eyes"], "look": (cl(turn, -1, 1) * .4, 0), "jaw": .55 if (P["eyes"] in ("happy", "hurt") or k > .5 or nod > .15) else 0.0}
    return p, dict(sx=P["sx"], sy=P["sy"], tilt=P["tilt"], lift=P["lift"], along=P["along"], turn=0.0)


STAGE = None
OWN = bool(os.environ.get("OWN"))  # previews: Critter Catch's moves without the stage poses file


def own_move(m, a, i):
    """Critter Catch's moves as a dog makes them, drawn on the rig (not read off the flat cut-out poses). Each starts
    from or ends on the standing pose (the standing loop's picture 0) and keeps the game's slots."""
    n = SLOTS[a]
    t = i / (n - 1)
    R, X = move(m, "idle", 0.0)
    p = dict(R)

    def put(c, eyes="open"):
        g = c.get
        th, arm = g("up", 0.0), g("arm", 0.0)
        low = (m.K["up"] + (.12 if m.K["ear"] > 1.1 else 0.0)) if HARE and a in ("spawn", "burst") else 0.0  # a tall hare rears less and lays its ears back, or they leave the picture
        th *= 1 - 1.7 * low
        x, y, z, yaw, pitch, roll = rear(m, .78 * th)
        p["root"] = (x, y, z + g("dz", 0.0), yaw, pitch + g("rp", 0.0), g("rr", 0.0))
        p["free"] = [("f", s) for s in (-1, 1)] if th > .03 else []
        p["feet"] = {("f", s): (s * .04 * th, -.06 * th + g("pad", 0.0) * s, (.06 + .10 * arm) * th, -.6 * arm - .5 * g("pad", 0.0) * s) for s in (-1, 1)} if th > .03 else {}
        if g("kick", 0.0):
            p["free"] = list(LEGS)
            for (q, s) in LEGS:
                f = g("ph", 0.0) + (0 if q == "f" else 1.6) + (0 if s > 0 else pi)
                p["feet"][(q, s)] = plus(p["feet"].get((q, s), (0, 0, 0, 0)), (0, .10 * g("kick") * math.sin(f), .04 * g("kick") * (1 + math.cos(f)), .4 * g("kick") * math.sin(f)))
        p["chest"] = plus(R["chest"], (g("cy", 0.0), g("cp", 0.0), 0))
        p["neck"] = (0, -.42 * th + g("np", 0.0), 0)
        p["head"] = plus(R["head"], (g("hy", 0.0), -.22 * th + g("hp", 0.0), g("hr", 0.0)))
        p["tail"] = (g("ts", 0.0), .05 + g("tl", 0.0))
        p["tail2"] = (.7 * g("ts2", g("ts", 0.0)), 0)
        p["ears"] = {s: (g("ea", 0.0) + g("ef", 0.0) * s, g("eb", 0.0) + 2.2 * low * th) for s in (-1, 1)}
        p.update(eyes=eyes, jaw=g("jaw", 0.0), look=(g("lx", 0.0), g("ly", 0.0)))
        X.update(sx=g("sx", 1.0), sy=g("sy", 1.0), tilt=g("tilt", 0.0), turn=g("turn", 0.0))
        return p, X

    if a == "spawn":  # 0-9 in the air (the game lifts and grows it): paws up, ears and tail flying; 10-16 it lands on all fours
        c = chan({"up": [(0, .55), (.5, .48), (.66, 0), (1, 0)], "arm": [(0, 1), (.5, .9), (.66, .3), (1, 0)], "pad": [(0, .05), (.25, -.05), (.5, .04), (.66, 0), (1, 0)],
                  "np": [(0, .10), (.55, .05), (.68, -.16), (.84, .04), (1, 0)], "hp": [(0, .10), (.55, .05), (.70, -.14), (.86, .04), (1, 0)], "dz": [(0, 0), (.6, 0), (.69, -.035), (.84, .01), (1, 0)],
                  "ea": [(0, .45), (.6, .40), (.72, -.10), (.86, .08), (1, 0)], "eb": [(0, .5), (.6, .4), (.72, 0), (1, 0)], "tl": [(0, .5), (.6, .6), (.72, -.2), (.86, .2), (1, 0)],
                  "ts": [(0, .4), (.3, -.4), (.6, .4), (.8, -.3), (1, 0)], "sy": [(0, 1.04), (.55, 1.03), (.68, .93), (.82, 1.03), (.92, .99), (1, 1)],
                  "sx": [(0, .975), (.55, .98), (.68, 1.05), (.82, .985), (.92, 1.005), (1, 1)], "jaw": [(0, .6), (.7, .6), (.8, 0), (1, 0)], "tilt": [(0, -3), (.6, 2), (.75, 0), (1, 0)]}, t)
        return put(c, "happy" if t < .62 else "open")
    if a == "call":  # a howl: it dips, then throws its head right back, ears flat, tail up
        c = chan({"np": [(0, 0), (.14, -.08), (.42, .34), (.70, .30), (1, 0)], "hp": [(0, 0), (.14, -.08), (.42, .30), (.56, .24), (.70, .30), (1, 0)], "cp": [(0, 0), (.42, .06), (.7, .05), (1, 0)],
                  "ea": [(0, 0), (.42, .40), (.70, .36), (1, 0)], "eb": [(0, 0), (.42, .5), (.7, .45), (1, 0)], "tl": [(0, 0), (.5, .55), (.75, .5), (1, 0)], "dz": [(0, 0), (.14, -.02), (.42, .0), (1, 0)],
                  "sy": [(0, 1), (.14, .975), (.42, 1.035), (.7, 1.03), (1, 1)], "sx": [(0, 1), (.14, 1.015), (.42, .98), (.7, .98), (1, 1)], "jaw": [(0, 0), (.22, 0), (.3, .38), (.76, .38), (.84, 0), (1, 0)]}, t)
        return put(c, "shut" if .32 <= t <= .78 else "open")
    if a == "alarm":  # 0-3 a start: it shrinks back, ears pricked; 4-7 it stares up at the Basket, trembling, tail tucked (a loop)
        k = ez(cl(i / 3))
        over = math.sin(pi * cl(i / 3)) * .5
        sh = math.sin(tau * (i - 4) / 4) if i >= 4 else 0.0
        return put(dict(dz=-.03 * k + .03 * over, rp=-.06 * k, np=.20 * k + .06 * over, hp=.14 * k, hr=.03 * sh, ea=-.25 * k, ef=.05 * sh, tl=-.55 * k, ts=.10 * sh, ts2=.3 * sh,
                        sy=1 + .05 * over, sx=1 - .025 * over, tilt=-3 * k - 2 * over + .8 * sh, ly=.5 * k, jaw=.18 * (k > .3)))
    if a == "flail":  # pulled up in the light: all four legs paddle, the tail whips (a loop)
        f = tau * i / n
        return put(dict(up=.42, arm=.5, kick=1.0, ph=f, pad=.05 * math.sin(f), rr=.10 * math.sin(f), hy=.10 * math.cos(f), hr=.10 * math.sin(f), hp=.10, ea=.3, eb=.3 + .2 * math.sin(f),
                        ts=.9 * math.sin(f + 1.2), tl=.2 + .25 * math.cos(f), tilt=5 * math.sin(f + .4), jaw=.6), "hurt")
    if a == "burst":  # out of the broken Basket: paws flung wide, a landing, a proper dog shake, and it stands
        shake = math.sin(tau * 2 * (t - .46) / .36) * math.sin(pi * (t - .46) / .36) if .46 < t < .82 else 0.0
        c = chan({"up": [(0, .40), (.12, .62), (.28, .45), (.40, 0), (1, 0)], "arm": [(0, .6), (.12, 1.0), (.28, .8), (.40, 0), (1, 0)], "np": [(0, .05), (.14, .12), (.40, -.14), (.52, 0), (1, 0)],
                  "hp": [(0, .05), (.14, .12), (.42, -.12), (.54, 0), (1, 0)], "dz": [(0, 0), (.32, 0), (.41, -.035), (.52, .01), (.62, 0), (1, 0)], "tl": [(0, .3), (.14, .7), (.4, -.1), (.55, .25), (1, 0)],
                  "ea": [(0, .3), (.3, .35), (.42, -.1), (.52, 0), (1, 0)], "eb": [(0, .4), (.3, .4), (.42, 0), (1, 0)],
                  "sy": [(0, .95), (.12, 1.06), (.28, 1.03), (.40, .93), (.52, 1.02), (.62, 1), (1, 1)], "sx": [(0, 1.03), (.12, .965), (.28, .98), (.40, 1.05), (.52, .99), (.62, 1), (1, 1)],
                  "jaw": [(0, .6), (.3, .6), (.36, 0), (1, 0)]}, t)
        c.update(hy=.30 * shake, hr=.30 * shake, cy=-.14 * shake, rr=.06 * shake, ts=1.0 * shake, ef=.35 * shake, eb=c["eb"] + .4 * abs(shake), tilt=2.5 * shake)
        return put(c, "happy" if t < .3 else ("shut" if abs(shake) > .25 else "open"))
    # look: 0-7 a quick glance each way, ears following; 8-14 it turns to bolt, ending exactly in the run's first picture, mirrored (facing screen-left)
    if i <= 7:
        g = keyed([(0, 0), (.30, .42), (.62, -.36), (1, 0)], i / 7)
        return put(dict(hy=g, hr=.10 * g, cy=.12 * g, lx=cl(g * 2.2, -1, 1), ef=.25 * g, ea=.12 * abs(g), ts=-.4 * g))
    w = ez((i - 7) / 7)
    Pr, Xr = move(m, "run", 0)
    Pr = dict(Pr, feet={(q, -s): v for (q, s), v in Pr["feet"].items()}, ears={-s: v for s, v in Pr["ears"].items()}, look=(-Pr["look"][0], Pr["look"][1]))
    zero = (0, 0, 0)
    R0 = dict(R, root=R.get("root", (0,) * 6), chest=R.get("chest", zero), neck=R.get("neck", zero), tail=R.get("tail", (0, 0)), tail2=R.get("tail2", (0, 0)),
              feet={k: R.get("feet", {}).get(k, (0, 0, 0, 0)) for k in LEGS})
    p2, X2 = mix(R0, Pr, w), mix(X, Xr, w)
    p2["look"] = (-.6 * math.sin(pi * w) + Pr["look"][0] * w, 0)  # the eyes go first
    X2["turn"] = TURNED * w
    return p2, X2


def stand_move(m, i):
    """A dog standing and waiting: it breathes, its tail wags in two bursts, it looks each way with an ear pricking
    towards where it looks, and it pants for a moment near the end."""
    B = stand_beat(i)
    p, X = move(m, "idle", 0.0)
    u, w = B["u"], B["wake"]
    wag = math.sin(tau * 6 * u) * (.35 + .65 * math.sin(pi * ((2 * u) % 1.0)) ** 2)
    p["root"] = (0, 0, .008 * B["br"], .05 * B["body"], 0, .02 * B["shift"])
    p["chest"] = plus(p["chest"], (.10 * B["body"], .02 * B["br"], 0))
    p["head"] = plus(p["head"], (.9 * B["yaw"], .03 * B["late"] - .05 * abs(B["yaw"]), .14 * B["yaw"]))
    p["tail"] = (.45 * wag, .05 + .10 * w)
    p["tail2"] = (.35 * math.sin(tau * 6 * u - .8) * w, 0)
    p["ears"] = {s: plus(p["ears"][s], (.22 * max(0.0, s * B["yaw"] * 3) + (.25 * B["flick"] if s > 0 else 0.0), 0)) for s in (-1, 1)}
    p["eyes"] = "shut" if B["blink"] else "open"
    p["jaw"] = .30 * ez(cl((u - .74) / .04)) * (1 - ez(cl((u - .93) / .05)))
    p["look"] = (B["look"], 0)
    X["sy"], X["sx"] = 1 + .008 * B["br"], 1 - .004 * B["br"]
    return p, X


def shape(m, a, i):
    p, X = stand_move(m, i) if a == "stand" else own_move(m, a, i) if (a in SLOTS and (STAGE or OWN)) else stage_move(m, a, i, eased(STAGE[a], i, a)) if STAGE else played(move, 6.0)(m, a, i)
    V, A = C.pose(m, p)
    top = float(V[:, 2].max()) * m.K["scale"] * X["sy"] + X["lift"] * ART
    if top > TOP:  # nothing may leave the picture: a hop that would pass the top edge is made lower
        X["lift"] = max(0.0, X["lift"] - (top - TOP) / ART)
    yaw = (1.0 if a in SIDE else .40) + X["turn"]
    tilt = math.radians(X["tilt"])
    M = roty(tilt) @ np.diag([X["sx"], X["sx"], X["sy"]]).astype(np.float32) @ rotz(yaw) * m.K["scale"]
    mid = np.array([0, 0, .6], np.float32)
    t = np.array([X["along"] * ART, 0, X["lift"] * ART], np.float32) + mid - roty(tilt) @ mid
    V = (V - np.array([0, m.mid_y, 0], np.float32)) @ M.T + t
    return V.astype(np.float32), np.einsum("ij,vjk->vik", M, A).astype(np.float32)


def main():
    global STAGE
    kind, out, want = sys.argv[1], sys.argv[2], sys.argv[3] if len(sys.argv) > 3 else ""
    os.makedirs(out, exist_ok=True)
    if os.environ.get("POSES"):
        STAGE = json.load(open(os.environ["POSES"]))
    jobs = []
    for a in (want.split(",") if want else (STAGE or N)):
        a, *pick = a.split("/")
        jobs += [(a, int(i)) for i in pick] if pick else [(a, i) for i in range(72 if a == "stand" else len(STAGE[a]) if STAGE else N[a] if a != "ko" else 7)]
    share, of = (int(v) for v in os.environ.get("PART", "0/1").split("/"))
    jobs = [j for j in jobs[share::of] if not os.path.exists(f"{out}/{kind}-{j[0]}-{j[1]:02d}.png")]
    if not jobs:
        return
    E = os.environ.get
    m = C.build(kind, cache=f"/tmp/jk/{kind}.npz")
    st = Stage(m, res=(W, H), ss=int(E("SS", "1")), samples=int(E("S", "12")), fur=m.K["fur"], grain=(70, .22), shadow=False)
    st.camera((0, 0, 1.22), (0, -10, 2.35), W / PX)
    t0 = time.time()
    for a, i in jobs:
        V, A = shape(m, a, i)
        st.shot(V, A, f"{out}/{kind}-{a}-{i:02d}.png", bg=E("BG") or None)
        print(a, i, round(time.time() - t0), flush=True)


if __name__ == "__main__":
    main()
