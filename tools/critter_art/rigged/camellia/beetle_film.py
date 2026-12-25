"""Every move of Fernbeetle and Frondrhino, played on their own six-legged rig (CRITTER=beetle_film KIND=...).
A beetle marches three feet at a time, tosses with its horn, tucks its legs to jump and lands on its back when it is
knocked out. The pictures keep the games' layouts (see GUIDE.md): idle 0-7 breath, 8-23 look, 24-25 blink; jump with
no baked height; wave 0-3 up, 4-15 loop; sleep 0-3 settle, 4-11 loop; and Critter Catch's slots."""
import math, sys
import numpy as np
import importlib, os
BUG = importlib.import_module(os.environ.get("BUG", "beetle"))  # BUG=cricket: the crickets, on the same kind of rig
globals().update({k: getattr(BUG, k) for k in dir(BUG) if not k.startswith("__")})
LEGS, BIG, TALL = BUG.LEGS, BUG.BIG, BUG.TALL

SCULPT = (BUG.__name__,)
tau = math.tau
SIDE = ("walk", "run", "guard", "punch", "hit", "dodge", "ko")
ez = lambda x: x * x * (3 - 2 * x)
cl = lambda x: max(0.0, min(1.0, x))
TRI = {(1, 0): 0, (-1, 1): 0, (1, 2): 0, (-1, 0): 1, (1, 1): 1, (-1, 2): 1}  # the two sets of three feet
TUCK = lambda s: (-s * .16, 0, .30)


def keyed(keys, u):
    for (u0, v0), (u1, v1) in zip(keys[:-1], keys[1:]):
        if u <= u1:
            w = (u - u0) / max(u1 - u0, 1e-9)
            w = w * w * w * (w * (6 * w - 15) + 10)
            return v0 + (v1 - v0) * w
    return keys[-1][1]


def march(u, stride, lift=.10):
    """Feet for one step cycle at u (0..1): each set of three is down for half the time, sliding back under the body,
    then lifted and carried forward."""
    feet = {}
    for key, L in LEGS.items():
        v = (u + .5 * TRI[key]) % 1.0
        if v < .5:
            y, z = -stride + 4 * stride * v, 0.0
        else:
            w = (v - .5) * 2
            y, z = stride - 2 * stride * ez(w), lift * math.sin(math.pi * w)
        feet[key] = tuple(L["F"] + (0, y, z))
    return feet


def base():
    return dict(body=[0, 0, 0, 0, 0, 0], head=[0, 0, 0], fern=[0, 0], ant={-1: 0.0, 1: 0.0}, feet={}, feet_rel={}, look=(0, 0), blink=0, eyes="open", mouth="shut",
                yaw=None, sx=1.0, sy=1.0, tilt=0.0, lift=0.0, along=0.0)


def chat(action, i, n):
    c = base()
    b, h = c["body"], c["head"]
    u = i / n
    if action == "idle":
        if i < 8:
            br = math.sin(tau * i / 8)
            b[2] = .006 * br
            c["fern"] = [.03 * br, 0]
            c["ant"] = {-1: .02 * br, 1: .02 * br}
        elif i < 24:
            t = (i - 8) / 15
            yaw = keyed([(0, 0), (.25, .34), (.42, .34), (.70, -.30), (.84, -.30), (1, 0)], t)
            h[0], h[2] = yaw, .10 * yaw
            c["look"] = (cl(abs(yaw) * 2.5) * (1 if yaw > 0 else -1), 0)
            c["fern"] = [-.5 * yaw, 0]
            c["ant"] = {-1: .15 * yaw, 1: -.15 * yaw}
            b[3] = .05 * yaw
        else:
            c["blink"] = 1
    elif action in ("walk", "run"):
        k = 2 if action == "run" else 1  # a run is the same march, twice as quick and longer
        uu = (u * k * 2) % 1.0 if action == "run" else (u * 2) % 1.0
        st = .17 if action == "run" else .11
        c["feet"] = march(uu, st, .16 if action == "run" else .10)
        ph = tau * uu * 2
        b[2] = (.022 if action == "run" else .012) * math.sin(ph) - (.04 if action == "run" else 0)
        b[5] = (.045 if action == "run" else .03) * math.sin(tau * uu)
        b[4] = -.07 if action == "run" else 0
        h[1] = .05 if action == "run" else 0
        c["fern"] = [.25 * math.sin(ph - .8), (-.6 if action == "run" else -.15)]
        c["ant"] = {s: .10 * math.sin(ph - .5) + (.25 if action == "run" else 0) for s in (-1, 1)}
        c["mouth"] = "open" if action == "run" else "shut"
        c["look"] = (.2, 0)
    elif action == "jump":
        if i < 4:
            k = ez((i + 1) / 4)
            b[2] = -.14 * k
            b[4] = -.05 * k
            c["sy"], c["sx"] = 1 - .05 * k, 1 + .03 * k
        elif i < 12:
            w = (i - 4) / 7
            k = math.sin(math.pi * cl(w * 1.15))
            c["feet_rel"] = {key: tuple(np.array(TUCK(key[0])) * (.55 + .45 * k)) for key in LEGS}
            b[4] = .16 - .30 * w
            c["sy"], c["sx"] = 1 + .05 * (1 - w), 1 - .03 * (1 - w)
            c["fern"] = [0, -.6 + 1.3 * w]
            c["ant"] = {s: .3 - .5 * w for s in (-1, 1)}
            c["eyes"], c["mouth"] = "happy", "open"
        else:
            k = (1, .55, .2, 0)[i - 12]
            b[2] = -.13 * k
            c["sy"], c["sx"] = 1 - .07 * k, 1 + .05 * k
            c["fern"] = [0, .5 * k]
    elif action in ("wave", "cheer"):
        if action == "wave":
            up = ez(cl((i + 1) / 4))
            ph = tau * 2 * (i - 4) / 12 if i >= 4 else 0.0
            sides = (-1,)
        else:
            hop = math.sin(math.pi * cl((i - 2) / 10)) if 2 <= i <= 12 else 0.0
            up = ez(cl((i + 1) / 3)) * (1 - ez(cl((i - 12) / 3)))
            ph = tau * 2 * i / 16
            sides = (-1, 1)
            c["lift"] = 16 * hop
            c["sy"], c["sx"] = 1 + .04 * hop, 1 - .025 * hop
            if hop > 0:
                c["feet_rel"] = {key: tuple(np.array(TUCK(key[0])) * .5 * hop) for key in LEGS if key[1] > 0}
        b[4] = .24 * up
        b[2] = .05 * up
        h[1] = -.10 * up
        h[2] = .06 * up * math.sin(ph)
        for s in sides:
            L = LEGS[(s, 0)]
            wv = math.sin(ph + (0 if s < 0 else math.pi))
            c["feet_rel"][(s, 0)] = tuple((L["H"] + (s * (.44 + .14 * wv), -.20, .56 + .06 * abs(wv)) - L["F"]) * up)
        c["fern"] = [.5 * up * math.sin(ph - .6), 0]
        c["ant"] = {-1: .25 * up, 1: .25 * up}
        if (i >= 3 if action == "wave" else 2 <= i <= 13):
            c["eyes"], c["mouth"] = "happy", "open"
    elif action == "dance":
        ph = tau * i / 8
        sw = math.sin(ph)
        b[5] = .13 * sw
        b[2] = .035 * abs(math.cos(ph)) - .02
        b[0] = .05 * sw
        h[2] = -.12 * sw
        c["fern"] = [.8 * math.sin(ph - .7), 0]
        c["ant"] = {-1: .2 * sw, 1: -.2 * sw}
        for s in (-1, 1):
            k = max(0.0, s * sw)
            c["feet"][(s, 0)] = tuple(LEGS[(s, 0)]["F"] + (s * .10 * k, -.10 * k, .30 * k))
        c["eyes"], c["mouth"] = "happy", "open"
        if i >= 16:
            c["yaw"] = .40 + min(1.0, (i - 16 + .5) / 15) * tau
    elif action == "sleep":
        k = (.45, .8, .95, 1)[min(i, 3)]
        br = math.sin(tau * (i - 4) / 8) if i >= 4 else 0.0
        b[2] = -.24 * k + .008 * br
        h[1] = .22 * k + .012 * br
        c["fern"] = [.25 * k, .35 * k + .03 * br]
        c["ant"] = {s: -.35 * k for s in (-1, 1)}
        c["eyes"] = "shut" if i >= 1 else "half"
    elif action == "guard":
        br = math.sin(tau * i / 8)
        b[4] = -.10 + .012 * br
        b[2] = -.06 + .01 * br
        h[1] = .14
        c["fern"] = [0, .3 + .05 * br]
        c["ant"] = {s: .2 for s in (-1, 1)}
        c["look"] = (.25, 0)
    elif action == "punch":  # the horn toss: it ducks its head, drives forward and heaves up
        coil = keyed([(0, 0), (.25, 1), (.40, .2), (.5, 0), (1, 0)], i / (n - 1))
        toss = keyed([(0, 0), (.28, 0), (.48, 1), (.62, .9), (1, 0)], i / (n - 1))
        b[4] = -.16 * coil + .26 * toss
        b[2] = -.07 * coil + .05 * toss
        h[1] = .30 * coil - .42 * toss
        c["along"] = -5 * coil + 15 * toss
        c["fern"] = [0, .6 * coil - .7 * toss]
        c["ant"] = {s: .3 * toss for s in (-1, 1)}
        c["sx"], c["sy"] = 1 + .05 * toss - .02 * coil, 1 - .03 * toss + .02 * coil
        c["mouth"] = "open" if toss > .3 else "shut"
        c["look"] = (.25, 0)
        for s in (-1, 1):
            c["feet_rel"][(s, 0)] = (0, -.10 * toss, .22 * toss)
    elif action in ("hit", "dodge"):
        k = math.sin(math.pi * cl((i + 1) / (n + 1))) if action == "hit" else (.5, .9, 1, 1, .6, .25)[i]
        if action == "hit":
            b[4] = .20 * k
            b[5] = .10 * k
            h[1], h[2] = -.2 * k, .15 * k
            c["along"] = -12 * k
            c["eyes"], c["mouth"] = "hurt", "open"
            c["fern"] = [.6 * k, -.6 * k]
            c["feet_rel"] = {(s, 0): (0, 0, .18 * k) for s in (-1, 1)}
        else:
            b[2] = -.20 * k
            b[4] = -.08 * k
            h[1] = .2 * k
            c["along"] = -11 * k
            c["fern"] = [0, .7 * k]
            c["ant"] = {s: -.3 * k for s in (-1, 1)}
            c["sy"], c["sx"] = 1 - .05 * k, 1 + .04 * k
    elif action == "ko":  # bowled over backwards onto its shell, feet in the air; a last kick, then still
        w = ez(cl(i / 5))
        b[4] = math.pi * w
        b[2] = .22 * math.sin(math.pi * w) + (.10 + getattr(BUG, "KO_UP", 0.0)) * w  # KO_UP: a bug with horns or a crest on its back lies higher
        c["along"] = -40 * w
        c["lift"] = 6 * math.sin(math.pi * cl(i / 5))
        kick = math.sin(tau * (i - 5) / 4) * max(0.0, 1 - (i - 5) / 5) if i >= 5 else 0.0
        c["feet_rel"] = {key: tuple(np.array(TUCK(key[0])) * (.2 + .7 * w) + (0, (.06 * kick if key[1] != 1 else -.06 * kick), 0)) for key in LEGS}
        h[1] = -.25 * w
        c["fern"] = [.3 * w, -getattr(BUG, "KO_FOLD", .8) * w]
        c["ant"] = {s: -.4 * w for s in (-1, 1)}
        c["eyes"], c["mouth"] = ("hurt" if i < 4 else "out"), ("open" if i < 4 else "shut")
    return c


def FRAME(FL, m, action, i, run):
    n = len(run)
    c = None
    if action == "idle" and FL.STAND:
        c = stand(i, n)
    elif action in STAGE_MOVES:
        c = stage(action, i, n)
    if hasattr(BUG, "MOVE"):  # a move this bug makes its own way
        c = BUG.MOVE(sys.modules[__name__], action, i, n) or c
    c = c or chat(action, i, n)
    side = action in SIDE or action == "run"
    yaw = c["yaw"] if c["yaw"] is not None else (1.0 if side else .40)
    k = TALL / m.tall
    tilt = math.radians(c["tilt"])
    M = FL.roty(tilt) @ np.diag([c["sx"], c["sx"], c["sy"]]).astype(np.float32) @ FL.rotz(yaw) * k
    t = np.array([c["along"] * FL.ART, 0, c["lift"] * FL.ART], np.float32)
    p = {"body": tuple(c["body"]), "head": tuple(c["head"]), "fern": tuple(c["fern"]), "ant": c["ant"], "feet": c["feet"], "feet_rel": c["feet_rel"],
         "look": c["look"], "blink": c["blink"], "eyes": c["eyes"], "mouth": c["mouth"]}
    return p, M, t


STAGE_MOVES = ("spawn", "call", "alarm", "flail", "burst", "look")


def stand(i, n):
    """Critter Catch's standing loop (72 pictures, 12 a second): it breathes, its fern and feelers stir, it looks one
    way and the other with its eyes leading, blinks as it turns, and taps a front foot once. Ends where it began."""
    c = base()
    b, h = c["body"], c["head"]
    u = i / n
    br = math.sin(tau * 2 * u)
    turn = [(0, 0), (.13, 0), (.27, .32), (.42, .36), (.58, -.26), (.72, -.32), (.88, 0), (1, 0)]
    yaw = keyed(turn, u)
    eye = keyed([(max(0.0, w - .035), v) for w, v in turn], u)
    b[2] = .008 * br
    b[5] = .012 * math.sin(tau * u)
    b[3] = .08 * keyed([(min(1.0, w + .03), v) for w, v in turn], u)
    h[0], h[1], h[2] = yaw, .02 * math.sin(tau * 2 * u - .7), .10 * yaw
    c["look"] = (max(-1, min(1, (eye - yaw) * 6 + eye * 1.1)), 0)
    c["fern"] = [.10 * math.sin(tau * u) + .12 * math.sin(tau * 2 * u - .5) - .4 * yaw, .05 * br]
    tw = math.exp(-((u - .80) * n / 1.6) ** 2)
    c["ant"] = {-1: .04 * br + .10 * yaw, 1: .04 * br - .10 * yaw + .30 * tw}
    for at in (.19, .50):
        d = i - round(at * n) + 1
        if 0 <= d <= 3:
            c["blink"] = max(c["blink"], (0, .7, 1, .45)[d])
    tap = max(0.0, math.sin(math.pi * (u - .90) / .08)) if .90 < u < .98 else 0.0
    c["feet"][(1, 0)] = tuple(LEGS[(1, 0)]["F"] + (0, -.03 * tap, .14 * tap))
    return c


def stage(action, i, n):
    """Critter Catch's moves on the rig. Each starts from or ends on the plain standing pose and keeps the game's
    slots: spawn 0-9 in the air, 10 the squash, 11-16 settling; alarm 0-3 a start, 4-7 a loop; flail a loop; burst
    0-3 in the air, 4 squash, 5-13 a shake, 14-16 settling; look 8-14 turning to go, ending in the run's first pose."""
    c = base()
    b, h = c["body"], c["head"]
    t = i / max(1, n - 1)
    if action == "spawn":
        air = 1 - ez(cl((t - .5) / .14))
        sq = keyed([(0, 0), (.55, 0), (.66, 1), (.80, -.25), (.92, .08), (1, 0)], t)
        c["feet_rel"] = {key: tuple(np.array(TUCK(key[0])) * .85 * air) for key in LEGS} if air > 0 else {}
        b[4] = keyed([(0, .18), (.5, -.08), (.66, -.04), (1, 0)], t)
        b[2] = -.15 * sq
        c["sy"], c["sx"] = 1 + .04 * air - .08 * sq, 1 - .025 * air + .06 * sq
        c["fern"] = [.3 * math.sin(tau * t * 1.5) * (1 - t), keyed([(0, -.8), (.5, -.6), (.66, .7), (.82, -.2), (1, 0)], t)]
        c["ant"] = {s: keyed([(0, .35), (.55, .3), (.68, -.3), (.85, .1), (1, 0)], t) for s in (-1, 1)}
        h[1] = keyed([(0, -.14), (.55, -.05), (.68, .14), (.84, -.03), (1, 0)], t)
        c["eyes"] = "happy" if t < .6 else "open"
        c["mouth"] = "open" if t < .75 else "shut"
    elif action == "call":
        k = keyed([(0, 0), (.14, -.15), (.42, 1), (.68, .92), (1, 0)], t)
        b[4] = .22 * k
        b[2] = .04 * k
        h[1] = -.26 * k
        c["ant"] = {s: .35 * max(k, 0) for s in (-1, 1)}
        c["fern"] = [.35 * math.sin(tau * 2 * t) * max(k, 0), -.4 * k]
        c["sy"], c["sx"] = 1 + .03 * k, 1 - .02 * k
        if .3 <= t <= .8:
            c["eyes"], c["mouth"] = "happy", "open"
        for s in (-1, 1):
            c["feet_rel"][(s, 0)] = tuple(np.array([0, -.06, .16]) * max(k, 0))
    elif action == "alarm":
        k = ez(cl(i / 3))
        over = math.sin(math.pi * cl(i / 3)) * .5
        sh = math.sin(tau * (i - 4) / 4) if i >= 4 else 0.0
        b[4] = .16 * k + .05 * over
        b[2] = .03 * k + .03 * over
        b[5] = .02 * sh
        h[1] = -.28 * k - .05 * over
        c["look"] = (0, .5 * k)
        c["ant"] = {-1: .40 * k + .04 * sh, 1: .40 * k - .04 * sh}
        c["fern"] = [.10 * sh, -.5 * k - .2 * over]
        c["mouth"] = "open" if k > .3 else "shut"
    elif action == "flail":
        f = tau * i / n
        c["feet_rel"] = {key: tuple(np.array(TUCK(key[0])) * .55 + (0, .10 * math.sin(f + key[1] * 2.1 + (0 if key[0] > 0 else math.pi)), .06 * math.cos(f + key[1] * 2.1))) for key in LEGS}
        b[5] = .10 * math.sin(f)
        b[4] = .10 + .06 * math.cos(f)
        h[1], h[2] = -.12, .09 * math.sin(f + .4)
        c["fern"] = [.6 * math.sin(f + 1.2), .2 * math.cos(f)]
        c["ant"] = {-1: .25 + .15 * math.sin(f), 1: .25 - .15 * math.sin(f)}
        c["eyes"], c["mouth"] = "hurt", "open"
    elif action == "burst":
        air = 1 - ez(cl((t - .16) / .10))
        sq = keyed([(0, 0), (.18, 0), (.26, 1), (.38, -.2), (.5, 0), (1, 0)], t)
        shake = math.sin(tau * 2 * (t - .32) / .50) * math.sin(math.pi * (t - .32) / .50) if .32 < t < .82 else 0.0
        if air > 0:
            c["feet_rel"] = {key: (key[0] * .16 * air, (key[1] - 1) * .10 * air, .20 * air) for key in LEGS}
        b[4] = .16 * air
        b[2] = -.14 * sq
        b[3] = .10 * shake
        b[5] = .09 * shake
        h[0], h[2] = .26 * shake, .12 * shake
        c["sy"], c["sx"] = 1 + .05 * air - .08 * sq, 1 - .03 * air + .06 * sq
        c["fern"] = [1.0 * shake, -.5 * air + .5 * sq]
        c["ant"] = {-1: .3 * air + .3 * shake, 1: .3 * air - .3 * shake}
        c["eyes"] = "happy" if t < .2 else "shut" if .36 < t < .78 else "open"
        c["mouth"] = "open" if t < .2 else "shut"
    elif action == "look":
        turn = [(0, 0), (.08, 0), (.26, .46), (.34, .46), (.54, -.50), (.60, -.50), (.74, -.2), (1, 0)]
        yaw = keyed(turn, t)
        eye = keyed([(max(0.0, w - .05), v) for w, v in turn], t)
        up = keyed([(0, 0), (.10, 1), (.6, .9), (.74, 0), (1, 0)], t)
        h[0], h[2] = yaw, .08 * yaw
        b[4] = .06 * up
        c["look"] = (max(-1, min(1, (eye - yaw) * 5 + eye)), 0)
        c["ant"] = {-1: .30 * up + .1 * yaw, 1: .30 * up - .1 * yaw}
        c["fern"] = [-.6 * yaw, -.2 * up]
        w = ez(cl((t - .54) / .46))
        if w > 0:  # it turns to go: by the last picture it is the run's first picture, seen the other way round
            r = chat("run", 0, 16)
            b[2], b[4], b[5] = r["body"][2] * w, b[4] * (1 - w) + r["body"][4] * w, -r["body"][5] * w
            h[1] = r["head"][1] * w
            for (s, j), L in LEGS.items():
                fx, fy, fz = np.asarray(r["feet"][(-s, j)]) - LEGS[(-s, j)]["F"]
                c["feet"][(s, j)] = tuple(L["F"] + np.array([-fx, fy, fz]) * w)
            c["fern"] = [c["fern"][0] * (1 - w) - r["fern"][0] * w, c["fern"][1] * (1 - w) + r["fern"][1] * w]
            c["ant"] = {s: c["ant"][s] * (1 - w) + r["ant"][-s] * w for s in (-1, 1)}
            c["mouth"] = "open" if w > .6 else "shut"
            c["yaw"] = .40 + (-1.0 - .40) * w
    else:
        return None
    return c
