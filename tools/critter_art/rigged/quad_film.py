"""quad_film.py <kind> <out dir> [move[/i...],...]: the 13 Chat Walkers moves for the four-legged critters of quad.py
(Kelpup, Kelphound) in the app's frame. They move as dogs do: the walk is a trot (diagonal legs together), the run is
a bounding gallop, the attack is a lunge and bite, the wave is a sit with one front paw lifted, cheering is rearing up
on the hind legs. Paws are planted by reach, so a paw on the ground stays where it is while the body moves.
POSES=<stage_poses.json> PX=220 gives Critter Catch's stage moves (timed by the game's list)."""
import json, math, os, sys, time
sys.path.insert(0, "/tmp/jk")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np
import quad as C
from brick_film import keyed, roty, rotz, ez, cl, N, SIDE, ART, PX, W, H, eased, played, stand_beat, plus, STAND
from stage import Stage

tau, pi = math.tau, math.pi
NEAR = -1  # the side towards the viewer in side moves
LEGS = C.LEGS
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
        p["root"] = rear(m, th)
        p["free"] = [("f", s) for s in (-1, 1)]
        p["feet"] = {("f", s): (s * .04, -.06, .10 + .09 * beat * s, -.5 + .4 * beat * s) for s in (-1, 1)}
        p["neck"] = (0, -.45, 0)
        p["head"] = (0, -.25 + .06 * hop, .10 * math.sin(tau * 2 * u))
        p["tail"] = (.6 * math.sin(tau * 4 * u), .2)
        p["ears"] = {s: (.25 + .3 * hop, .2 * hop) for s in (-1, 1)}
        p["eyes"], p["jaw"] = "happy", .6
        X["lift"] = 9 * hop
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
        # knocked back and up, it lands on its side and lies still, legs loose (the game then turns it to dust)
        t = min(i, 6) / 6
        over = ez(cl(t / .7))
        air = math.sin(pi * cl(t / .7)) if t < .7 else 0.0
        p["root"] = (0, 0, 0, 0, -.25 * air, -NEAR * 1.50 * over)  # belly and legs towards the viewer
        p["free"] = LEGS
        p["feet"] = {(g, s): (0, (-.10 if g == "f" else .10) * over, .06 * over, .5 * over) for g, s in LEGS}
        p["neck"] = (0, .10 * air - .30 * over, 0)
        p["head"] = (0, .25 * air, .15 * over)
        p["tail"] = (0, -.9 * over)
        p["ears"] = {s: (.3 * over, .2 * air) for s in (-1, 1)}
        p["eyes"] = "hurt" if i < 2 else "out"
        p["jaw"] = .45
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
    p, X = stand_move(m, i) if a == "stand" else stage_move(m, a, i, eased(STAGE[a], i, a)) if STAGE else played(move, 6.0)(m, a, i)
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
