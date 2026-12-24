"""brick_film.py <kind> <out dir> [move[/i/i...],...]: every picture of the 13 Chat Walkers moves for Brickling or
Chimnipede, in the app's own frame (4.6 x 3.4 units, 75 px a unit shipped, drawn at PX=150; same camera as film.py).
They move as their animals do: Brickling crawls like a caterpillar (a hump runs from tail to head) and bounds like an
inchworm; Chimnipede ripples its legs in a wave and snakes its body. Both attack with a body slam: rear up, crash down.
Side moves face right (turned 1.0), front moves are turned .40 with the body curled round so the bricks show."""
import math, os, sys, time
sys.path.insert(0, "/tmp/jk")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np
import brick as C
from stage import Stage

tau, pi = math.tau, math.pi
ART = .0112
N = dict(idle=26, walk=16, run=16, jump=16, wave=16, dance=32, sleep=12, guard=8, punch=10, hit=6, dodge=6, ko=14, cheer=16)
SIDE = ("walk", "run", "guard", "punch", "hit", "dodge", "ko")
PX = int(os.environ.get("PX", "150"))
W, H = round(4.6 * PX / 4) * 4, round(3.4 * PX / 4) * 4
ez = lambda x: x * x * (3 - 2 * x)
cl = lambda x, a=0.0, b=1.0: max(a, min(b, x))


def keyed(keys, u):
    """keys: [(when, value or tuple)], eased between."""
    for (u0, v0), (u1, v1) in zip(keys[:-1], keys[1:]):
        if u <= u1:
            w = ez(cl((u - u0) / max(u1 - u0, 1e-9)))
            return tuple(a * (1 - w) + b * w for a, b in zip(v0, v1)) if isinstance(v0, tuple) else v0 * (1 - w) + v1 * w
    return keys[-1][1]


def roty(a):
    c, s = math.cos(a), math.sin(a)
    return np.array([[c, 0, s], [0, 1, 0], [-s, 0, c]], np.float32)


def rotz(a):
    c, s = math.cos(a), math.sin(a)
    return np.array([[c, -s, 0], [s, c, 0], [0, 0, 1]], np.float32)


def curl(m, c, wag=0.0, ph=0.0):
    """The bricks behind the first swing round to one side, more each brick; wag runs down them as a wave."""
    return [(c * j + wag * math.sin(ph - j * .9) * j / (m.n - 1), 0, 0) for j in range(1, m.n)]


def stand(m):
    return {(i, s): (0, 0, 0) for i in range(m.n) for s in (-1, 1)}


def rear(m, k, hold=0.0):
    """Front end up off the floor: the first bricks tip back, each less than the one before (k: 0 flat .. 1 right up).
    Returns the first brick's pitch and the bricks' pitches behind it."""
    long = m.K["long"]
    up = (3 if long else 1)  # how many bricks leave the floor
    th = (1.05 if long else .80) * k
    p1 = -th
    segs = []
    for j in range(1, m.n):
        segs.append(-th * max(0.0, 1 - j / up) * (.9 if long else 1))
    return p1, segs


def move(m, a, i):
    """-> pose for brick.pose, and how the app's frame moves it: sx, sy (squash), tilt, lift, along, turn."""
    n = N[a]
    u = i / n
    long = m.K["long"]
    S = m.n
    X = dict(sx=1.0, sy=1.0, tilt=0.0, lift=0.0, along=0.0, turn=0.0)
    p = {"legs": stand(m), "eyes": "open", "mouth": "shut", "look": (.25, 0) if a in SIDE else (0, 0)}
    front_curl = .34 if long else .42
    if a == "idle":
        br = math.sin(tau * u)
        X["sy"], X["sx"] = 1 + .018 * br, 1 - .010 * br
        p["segs"] = curl(m, front_curl, .10, tau * u)
        p["head"] = (.06 * math.sin(tau * u), .02 * br, .05 * math.sin(tau * u + 1))
        p["ant"] = (.5 * math.sin(tau * 2 * u), .3 * math.sin(tau * u))
        p["blink"] = 1 if 11.5 <= i < 13.5 else 0
        p["look"] = (.3 * math.sin(tau * u), 0)
        p["smoke"] = u
    elif a == "walk" and not long:
        # a caterpillar: a hump runs from the tail to the head; each brick's legs lift as the hump passes under it
        ph = .22
        A = .42
        ang = lambda j: tau * (u - (S - 1 - j) * ph)  # j = 0 first brick .. S-1 the tail
        p["root"] = (0, 0, 0, 0, A * .6 * math.sin(ang(0)), 0)
        p["segs"] = [(0, A * math.sin(ang(j)), 0) for j in range(1, S)]
        p["gap"] = [.035 * math.sin(ang(j) + 1.2) for j in range(1, S)]
        p["neck"] = .03 * math.sin(ang(0) + 2.0)
        p["head"] = (0, .05 * math.sin(ang(0) + 1.5), 0)
        for j in range(S):
            for s in (-1, 1):
                w = ang(j) + .9
                p["legs"][(j, s)] = (.50 * math.sin(w), .30 * max(0.0, -math.cos(w)), 0)
        p["ant"] = (.3 * math.sin(tau * u), .4 * math.sin(tau * u + 1))
        X["sx"] = 1 + .03 * math.sin(tau * u)
    elif a in ("walk", "run") and long:
        # a centipede: the legs step in a wave that runs up the body, the two sides half a step apart; the body snakes
        sp = 1 if a == "walk" else 2
        amp = .11 if a == "walk" else .17
        ph = .16
        w = lambda j: tau * (sp * u - (S - 1 - j) * ph)
        p["root"] = (amp * .25 * math.sin(w(0) + 1.5), 0, 0, amp * math.sin(w(0)), -.03 if a == "run" else 0, 0)
        p["segs"] = [(amp * math.sin(w(j)), 0, 0) for j in range(1, S)]
        p["head"] = (-amp * .5 * math.sin(w(0)), .10 if a == "run" else .02, .04 * math.sin(w(0)))
        for j in range(S):
            for s in (-1, 1):
                q = w(j) + (0 if s > 0 else pi)
                lift = max(0.0, -math.cos(q))
                p["legs"][(j, s)] = ((.42 if a == "walk" else .55) * math.sin(q), .34 * lift, .45 * lift)
        p["ant"] = (.3 * math.sin(tau * sp * u), (.2 if a == "walk" else .9))
        p["smoke"] = u
        if a == "run":
            X["sx"], X["sy"] = 1.05 + .02 * math.sin(tau * 2 * u), .96
            X["lift"] = 2.5 * abs(math.sin(tau * 2 * u))
            p["mouth"] = "open"
    elif a == "run":
        # an inchworm's bound: the tail is pulled up to the head in a high arch, then it throws itself out long and low
        ext = .5 + .5 * math.cos(tau * (u - .15))
        fly = max(0.0, math.cos(tau * (u - .15))) ** 1.5
        arch = (1 - ext) * 1.0
        p["root"] = (0, 0, 0, 0, arch * .95, 0)
        p["segs"] = [(0, arch * .95 * math.cos(pi * j / (S - 1)), 0) for j in range(1, S)]
        p["gap"] = [.05 * ext - .03 * (1 - ext)] * (S - 1)
        p["neck"] = .04 * ext
        p["head"] = (0, .30 * arch - .12 * fly, 0)
        for j in range(S):
            for s in (-1, 1):
                reach = -.75 * fly if j == 0 else .65 * fly * (j / (S - 1))
                p["legs"][(j, s)] = (reach + .2 * arch * (1 if j else -1), .12 * fly, 0)
        p["ant"] = (0, -.9 * fly + .5 * arch)
        p["mouth"] = "open" if fly > .3 else "shut"
        X["sx"], X["sy"] = 1 + .10 * ext - .04 * (1 - ext), 1 - .06 * ext + .04 * (1 - ext)
        X["lift"] = 16 * fly
    elif a == "jump":
        crouch = keyed([(0, 0.0), (.16, 1.0), (.25, 0.0), (.72, 0.0), (.82, .8), (1, 0.0)], u)
        air = cl((u - .22) / .52)
        hgt = math.sin(pi * air) ** .85 if 0 < air < 1 else 0.0
        rise = math.cos(pi * air) if 0 < air < 1 else 0.0  # + going up, - coming down
        X["sy"], X["sx"] = 1 - .16 * crouch + .12 * hgt, 1 + .12 * crouch - .07 * hgt
        X["lift"] = 58 * hgt
        p["segs"] = [(front_curl * j, -.16 * rise * hgt * j, 0) for j in range(1, S)]
        p["root"] = (0, 0, 0, 0, -.18 * rise * hgt, 0)
        p["head"] = (0, -.22 * rise * hgt + .10 * crouch, 0)
        p["gap"] = [-.03 * crouch + .03 * hgt] * (S - 1)
        for k_ in p["legs"]:
            p["legs"][k_] = (.3 * hgt, .5 * hgt + .25 * crouch, .6 * hgt)
        p["ant"] = (0, 1.2 * rise * hgt - .8 * crouch)
        p["mouth"] = "open" if hgt > .15 else "shut"
        p["eyes"] = "happy" if hgt > .5 else "open"
        p["ground"] = True
    elif a in ("wave", "cheer"):
        if a == "wave":
            up = ez(cl(u / .22)) * (1 - ez(cl((u - .84) / .16)))
            ph = (u - .25) / .55 * tau * 2
            wv = math.sin(ph) if .25 < u < .80 else 0.0
            both = False
        else:
            up = .85 + .15 * abs(math.sin(tau * 2 * u))
            ph = tau * 4 * u
            wv = math.sin(ph)
            both = True
            X["lift"] = 9 * max(0.0, math.sin(tau * 2 * u))
            X["sy"], X["sx"] = 1 + .05 * math.sin(tau * 2 * u), 1 - .03 * math.sin(tau * 2 * u)
        p1, sg = rear(m, up * (.9 if a == "wave" else 1.0))
        p["root"] = (0, 0, 0, 0, p1, 0)
        p["segs"] = [(front_curl * j + .08 * wv * j / (S - 1), sg[j - 1], 0) for j in range(1, S)]
        p["head"] = (-.05 * up, p1 * .25, (-.10 * up + .05 * wv * up) if a == "wave" else .07 * wv)
        # the near front leg comes up and out, then swings from the hip (and the knee, where there is one)
        for s in ((-1, 1) if both else (-1,)):
            sgn = 1 if s < 0 else -1
            p["legs"][(0, s)] = (-.25 * up + .25 * wv * up * sgn, ((1.55 if long else 1.45) + .45 * wv * sgn) * up, (-.9 + .5 * wv * sgn) * up if long else 0)
            if long:  # a second pair joins in a little lower
                p["legs"][(1, s)] = (-.15 * up - .35 * wv * up * sgn, .9 * up, (-.5 - .4 * wv * sgn) * up) if both else (0, .15 * up, 0)
        if not both and long:
            p["legs"][(0, 1)] = (0, .25 * up, .2 * up)
        p["ant"] = (.5 * wv * up, .5 * up)
        p["eyes"] = "happy" if (a == "cheer" or .30 < u < .80) else "open"
        p["mouth"] = "open" if (a == "cheer" or .2 < u < .84) else "shut"
        p["blink"] = 1 if (a == "wave" and i in (1, 15)) else 0
        p["smoke"] = u
    elif a == "dance":
        beat = math.sin(tau * 4 * u)  # eight frames a beat pair
        bob = abs(math.sin(tau * 2 * u))
        X["sy"], X["sx"] = 1 - .07 * bob + .04, 1 + .05 * bob - .02
        if i >= 16:
            X["turn"] = min(1.0, (i - 16 + .5) / 15) * tau
        wag = .30 if i < 16 else .12
        p["segs"] = [(front_curl * j * (.8 if i < 16 else 1.1) + wag * math.sin(tau * 2 * u - j * 1.0), .10 * math.sin(tau * 2 * u - j * 1.2) * (1 if j == S - 1 else .4), 0) for j in range(1, S)]
        p["root"] = (.05 * beat, 0, 0, .10 * beat, 0, .06 * beat)
        p["head"] = (.10 * beat, .04 * bob, .16 * beat)
        for j in range(S):
            for s in (-1, 1):
                tap = max(0.0, math.sin(tau * 2 * u + j * 1.3 + (0 if s > 0 else pi)))
                p["legs"][(j, s)] = (0, .45 * tap, .5 * tap)
        p["ant"] = (.7 * beat, .5 * bob)
        p["eyes"], p["mouth"] = "happy", "open"
        p["smoke"] = (u * 2) % 1
    elif a == "sleep":
        k = (.45, .85, 1)[min(i, 2)]
        br = math.sin(tau * (i - 2) / 10) if i >= 2 else 0.0
        c = (.16 if long else .62) * k + front_curl * (1 - k)
        p["segs"] = [(c * j, 0, 0) for j in range(1, S)]
        p["head"] = (.18 * k, .10 * k + .015 * br, -.16 * k)
        p["root"] = (0, 0, 0, 0, 0, 0)
        for k_ in p["legs"]:  # belly on the floor, legs folded out flat (a long body lies nearly straight, so its legs never cross)
            p["legs"][k_] = (0, .62 * k, -.35 * k if long else 0)
        p["ant"] = (0, -1.3 * k)
        p["eyes"] = "shut" if i >= 2 else "half"
        X["sy"], X["sx"] = 1 - .05 * k + .02 * br, 1 + .03 * k - .01 * br
        p["smoke"] = ((i - 2) / 10) % 1 if i >= 2 else 0
    elif a == "guard":
        rock = math.sin(tau * u)
        p1, sg = rear(m, .30 + .05 * rock)
        p["root"] = (0, .03 * rock, 0, 0, p1, 0)
        p["segs"] = [(0, sg[j - 1], 0) for j in range(1, S)]
        p["gap"] = [-.025] * (S - 1)
        p["head"] = (0, .14 + .03 * rock, 0)
        for s in (-1, 1):
            p["legs"][(0, s)] = (-.45, .25, .2)
        p["ant"] = (0, -.5)
        X["sy"], X["sx"] = .97 + .01 * rock, 1.02
    elif a == "punch":
        # the body slam: coil back and rear right up, hang for a moment, then crash down forward with all its weight
        up = keyed([(0, .30), (.22, .85), (.36, 1.0), (.50, -.12), (.62, -.16), (.8, .1), (1, .30)], u)
        lunge = keyed([(0, 0.0), (.30, -.45), (.38, -.5), (.52, 1.0), (.64, 1.0), (1, 0.0)], u)
        hitk = keyed([(0, 0.0), (.44, 0.0), (.54, 1.0), (.66, .7), (.85, 0.0), (1, 0.0)], u)
        p1, sg = rear(m, max(up, 0.0))
        p["root"] = (0, 0, 0, 0, p1 + .10 * max(-up, 0) * 0, 0)
        p["segs"] = [(0, sg[j - 1] + .28 * hitk * (1 if j == S - 1 else .3 * j / (S - 1)), 0) for j in range(1, S)]  # the tail kicks up as it lands
        p["gap"] = [-.03 * max(up, 0) + .02 * max(lunge, 0) - .03 * hitk] * (S - 1)
        p["head"] = (0, p1 * .55 + .30 * hitk + .2 * max(-up, 0), 0)
        for s in (-1, 1):
            p["legs"][(0, s)] = (-.6 * max(up, 0) - .3 * hitk, .5 * max(up, 0) + .5 * hitk, -.3 * max(up, 0))
            if long:
                p["legs"][(1, s)] = (-.4 * max(up, 0), .4 * max(up, 0) + .4 * hitk, -.2 * max(up, 0))
                p["legs"][(2, s)] = (-.2 * max(up, 0), .2 * max(up, 0) + .3 * hitk, 0)
        p["ant"] = (0, .8 * max(up, 0) - 1.2 * hitk)
        p["mouth"] = "open" if .2 < u < .8 else "shut"
        p["eyes"] = "shut" if .50 <= u < .66 else "open"
        X["along"] = 15 * max(lunge, 0) + 9 * min(lunge, 0)
        X["sy"], X["sx"] = 1 - .14 * hitk + .05 * max(up - .3, 0), 1 + .11 * hitk - .03 * max(up - .3, 0)
    elif a == "hit":
        k = keyed([(0, .6), (.2, 1.0), (.55, .7), (1, .25)], u)
        p1, sg = rear(m, .55 * k)
        p["root"] = (0, 0, 0, 0, p1, 0)
        p["segs"] = [(0, sg[j - 1] + .10 * k * math.sin(j * 1.7), 0) for j in range(1, S)]
        p["gap"] = [-.04 * k] * (S - 1)
        p["neck"] = -.03 * k
        p["head"] = (0, p1 - .35 * k, -.10 * k)
        for k_ in p["legs"]:
            p["legs"][k_] = (.35 * k, .45 * k, 0)
        p["ant"] = (0, -1.2 * k)
        p["eyes"], p["mouth"] = "hurt", "open"
        X["along"], X["tilt"] = -10 * k, -9 * k
        X["sx"], X["sy"] = 1 - .08 * k, 1 + .07 * k
    elif a == "dodge":
        # it drops flat, legs splayed, and slides back out of the way
        k = keyed([(0, .35), (.3, 1.0), (.6, 1.0), (1, .3)], u)
        p["segs"] = [(.10 * k * math.sin(j * 2.0), 0, 0) for j in range(1, S)]
        p["gap"] = [.03 * k] * (S - 1)
        p["head"] = (0, .12 * k, .10 * k)
        for (j, s) in p["legs"]:
            p["legs"][(j, s)] = (-.2 * k, .85 * k, -.5 * k if long else 0)
        p["ant"] = (0, -1.3 * k)
        p["mouth"] = "open" if i > 3 else "shut"
        X["along"] = -9 * k
        X["sy"], X["sx"] = 1 - .20 * k, 1 + .10 * k
    elif a == "ko":
        # knocked off its feet: it is thrown back and up, tips over onto its side and lies still (then crumbles: ko_dust)
        j_ = min(i, 6)
        t = j_ / 6
        over = ez(cl(t / .7))
        air = math.sin(pi * cl(t / .7)) if t < .7 else 0.0
        p["root"] = (0, 0, 0, 0, -.25 * air, -1.45 * over)
        p["segs"] = [(.12 * over * math.sin(j * 2.1), -.20 * air * (1 - j / S), -1.45 * over + .12 * over * math.sin(j * 1.3)) for j in range(1, S)]
        p["head"] = (0, -.35 * air + .06 * over, -1.30 * over)
        for (j, s) in p["legs"]:
            p["legs"][(j, s)] = (.25 * over * math.sin(j * 1.9 + s), (.35 if s > 0 else .1) * over, .3 * over if long else 0)
        p["ant"] = (0, -1.2 * over)
        p["eyes"] = "hurt" if j_ < 2 else "out"
        p["mouth"] = "open"
        p["smoke_k"] = max(.02, 1 - 1.6 * t)
        X["along"] = -12 * over
        X["lift"] = 12 * air
        X["tilt"] = -6 * air
    return p, X


def played(move, sleep_period=10.0):
    """A film's moves laid out the way the games play them (chat_walkers.pose, critter_catch._standing):
    idle: pictures 0-7 are a breath loop shown at only 2 to 4 a second, so it is the rest pose breathing very softly;
          8-23 are the look-about (the whole lively cycle, out from the rest pose and back); 24-25 the blink.
    jump: the game adds the height itself, so none is drawn in. wave: 0-3 raise, 4-15 loop (out along the wave and
    back again, so 15 joins 4). sleep: 0-3 lie down, 4-11 one breath, looped."""
    def f(m, a, i):
        if a == "idle":
            if i < 8 or i >= 24:
                p, X = move(m, "idle", 0.0)
                if i >= 24:
                    p["eyes"], p["blink"] = "shut", 1
                else:
                    b = .5 - .5 * math.cos(tau * i / 8)
                    X["sy"], X["sx"] = X["sy"] * (1 + .014 * b), X["sx"] * (1 - .007 * b)
                return p, X
            return move(m, "idle", (i - 7) * 26 / 17)
        if a == "jump":
            p, X = move(m, a, i)
            X["lift"] = 0.0
            return p, X
        if a == "wave" and i >= 4:
            return move(m, a, 4.8 + 4.0 * (.5 - .5 * math.cos(tau * (i - 4) / 12)))
        if a == "sleep" and i >= 4:
            return move(m, a, 4 + (i - 4) * sleep_period / 8)
        return move(m, a, i)
    return f


STAND = 72  # Critter Catch's standing loop: this many pictures, 12 a second, one seamless loop


def stand_beat(i, n=STAND):
    """The shared timing of the standing loop (after Hickory's raccoon): two breaths, a slow weight shift, a look to
    one side and then the other with the eyes leading the head and the body following, a blink in each turn, and one
    small flick late on. Everything is 0 on picture 0, which is the plain standing pose, and pictures 0-8 face ahead."""
    u = i / n
    turn = [(0, 0), (.13, 0), (.27, .30), (.42, .36), (.58, -.24), (.72, -.30), (.88, 0), (1, 0)]
    yaw = keyed(turn, u)
    eye = keyed([(max(0.0, w - .035), v) for w, v in turn], u)
    body = keyed([(min(1.0, w + .03), v) for w, v in turn], u)
    b1, b2 = round(.19 * n), round(.50 * n)
    return dict(u=u, br=math.sin(tau * 2 * u), late=math.sin(tau * 2 * u - .7) + math.sin(.7), yaw=yaw, body=body,
                look=max(-1.0, min(1.0, (eye - yaw) * 6 + eye * 1.1)), shift=math.sin(tau * u),
                blink=i in (b1, b1 + 1, b2, b2 + 1), flick=math.exp(-((u - .80) * n / 2.2) ** 2), wake=math.sin(pi * u) ** 2)


def plus(a, b):
    return tuple(x + y for x, y in zip(a, b))


def stand_move(m, i):
    """Brickling and Chimnipede standing and waiting: the brick body breathes and its curl sways, the feelers wave,
    the head looks each way, the chimney keeps puffing."""
    B = stand_beat(i)
    p, X = move(m, "idle", 0.0)
    u = B["u"]
    p["segs"] = curl(m, .34 if m.K["long"] else .42, .10, tau * u)
    p["head"] = plus(p["head"], (.9 * B["yaw"], .02 * B["late"] - .04 * abs(B["yaw"]), .10 * B["yaw"] + .02 * B["shift"]))
    p["ant"] = (.5 * math.sin(tau * 3 * u) + .5 * B["flick"], .3 * math.sin(tau * 2 * u))
    p["blink"] = 1 if B["blink"] else 0
    p["look"] = (B["look"], 0)
    p["smoke"] = (3 * u) % 1.0
    X["sy"], X["sx"] = 1 + .010 * B["br"], 1 - .005 * B["br"]
    return p, X


def stage_move(m, a, i, P):
    """Critter Catch's stage moves, timed by the game's own pose list (the raccoon's stage_poses.json): each signal
    there is read the way this body can show it. Paws up = front end reared and the front legs flung out; tuck = legs
    pulled in; nod and turn = the head; sway = the bricks behind wagging."""
    if a in ("idle", "run"):
        return played(move)(m, a, i)
    long, S = m.K["long"], m.n
    up = {s: ez(cl(((P.get(k) or (0, 0))[1] - .38) / .55)) for s, k in ((-1, "front"), (1, "back"))}
    k = max(up.values())
    tuck, sway, nod, turn = P.get("tuck", 0.0) or 0.0, P.get("sway", 0.0), P.get("nod", 0.0), P.get("turn", 0.0)
    p1, sg = rear(m, .9 * k)
    c = .34 if long else .42
    p = {"root": (0, 0, 0, 0, p1, 0), "segs": [(c * j + .12 * sway * j / (S - 1), sg[j - 1] + .10 * tuck * j / (S - 1), 0) for j in range(1, S)],
         "head": (.30 * turn, p1 * .25 + nod * .8, .05 * sway), "legs": {key: (.25 * tuck, .45 * abs(tuck), .4 * abs(tuck)) for key in stand(m)},
         "ant": (.5 * sway, .6 * k - (1.0 if P["eyes"] == "hurt" else 0)), "eyes": P["eyes"], "look": (cl(turn, -1, 1) * .4, 0),
         "mouth": "open" if (P["eyes"] in ("happy", "hurt") or k > .5 or nod > .15) else "shut", "smoke": (i / 8) % 1}
    for s in (-1, 1):
        if up[s] > 0:
            p["legs"][(0, s)] = (-.2 * up[s], (1.5 + .25 * sway * s) * up[s], -.8 * up[s] if long else 0)
            if long:
                p["legs"][(1, s)] = (-.1 * up[s], .9 * up[s], -.5 * up[s])
    X = dict(sx=P["sx"], sy=P["sy"], tilt=P["tilt"], lift=P["lift"], along=P["along"], turn=0.0)
    return p, X


ROUND = ("alarm", "flail")  # (these two go round and round)


def eased(run, i, a):
    """Critter Catch's poses were drawn for flat cut-outs and jump from one to the next. A rigged body is eased through
    the pictures either side, squashed about half as hard, and each move ends exactly on its last pose (Hickory's fix
    for the raccoon, user 12-24 19:55Z: "it does not flow smoothly after spawning")."""
    if a not in ("spawn", "call", "alarm", "flail", "burst", "look"):
        return run[i]
    n = len(run)

    def near(reach):
        if a not in ROUND and i == n - 1:
            return [(run[i], 1)]
        return [(run[(i + d) % n if a in ROUND and i + d >= 0 else min(n - 1, max(0, i + d))], reach + 1 - abs(d)) for d in range(-reach, reach + 1)]
    P = dict(run[i])
    nr = near(1)
    tot = sum(w for _p, w in nr)
    for k in ("sx", "sy", "tilt", "lift", "sway", "nod", "turn", "tuck", "along"):
        P[k] = sum((p.get(k) or 0.0) * w for p, w in nr) / tot
    nr = near(2)
    tot = sum(w for _p, w in nr)
    for k in ("front", "back"):
        P[k] = [(run[i].get(k) or (0, 0))[0], sum((p.get(k) or (0, 0))[1] * w for p, w in nr) / tot]
    P["sx"], P["sy"] = 1 + (P["sx"] - 1) * .55, 1 + (P["sy"] - 1) * .55
    return P


STAGE = None
TOP = 2.72  # the frame's top edge is near 2.9 units up; keep a margin


def shape(m, a, i):
    p, X = stand_move(m, i) if a == "stand" else stage_move(m, a, i, eased(STAGE[a], i, a)) if STAGE else played(move)(m, a, i)
    V, A = C.pose(m, p)
    # nothing may leave the picture: if the top (the chimney smoke, on a rear or a hop) would pass the frame's top edge,
    # the smoke is drawn in first, and only then is the hop made lower
    top = lambda V: float(V[:, 2].max()) * m.K["scale"] * X["sy"] + X["lift"] * ART + .10 * abs(math.sin(math.radians(X["tilt"]))) * 3
    shape.clamped = False
    for sk in (.6, .3, .02):
        if top(V) <= TOP:
            break
        shape.clamped = True
        if "smoke" not in m.bones:
            break
        p["smoke_k"] = sk
        V, A = C.pose(m, p)
    if top(V) > TOP:
        shape.clamped = True
        X["lift"] = max(0.0, X["lift"] - (top(V) - TOP) / ART)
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
    jobs = []
    if os.environ.get("POSES"):  # Critter Catch: POSES=<stage_poses.json> PX=220
        import json
        STAGE = json.load(open(os.environ["POSES"]))
    for a in (want.split(",") if want else (STAGE or N)):
        a, *pick = a.split("/")
        jobs += [(a, int(i)) for i in pick] if pick else [(a, i) for i in range(72 if a == "stand" else len(STAGE[a]) if STAGE else N[a] if a != "ko" else 7)]
    share, of = (int(v) for v in os.environ.get("PART", "0/1").split("/"))
    jobs = [j for j in jobs[share::of] if not os.path.exists(f"{out}/{kind}-{j[0]}-{j[1]:02d}.png")]
    if not jobs:
        return
    E = os.environ.get
    m = C.build(kind, cache=f"/tmp/jk/{kind}.npz")
    st = Stage(m, res=(W, H), ss=int(E("SS", "1")), samples=int(E("S", "12")), fur=None, grain=(110, .5), shadow=False)
    st.camera((0, 0, 1.22), (0, -10, 2.35), W / PX)
    t0 = time.time()
    for a, i in jobs:
        V, A = shape(m, a, i)
        if E("ONLYCLAMPED") and not shape.clamped:
            continue
        st.shot(V, A, f"{out}/{kind}-{a}-{i:02d}.png", bg=E("BG") or None)
        print(a, i, round(time.time() - t0), flush=True)


if __name__ == "__main__":
    main()
