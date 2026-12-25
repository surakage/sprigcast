"""film.py <out dir> [action[/i/i...],...]: every picture of every Chat Walkers move for the rigged critter, in the
app's own frame (size, camera and poses of tools/critter_art/models/render.py). PX: pixels a unit (75 ships)."""
import json, math, os, sys, time
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import importlib
R = importlib.import_module(os.environ.get("CRITTER", "raccoon"))
import anim_lib as AL
from stage import Stage

HERE = os.path.dirname(os.path.abspath(__file__))
ART = .0112
SIDE = ("walk", "run", "guard", "punch", "hit", "dodge", "ko")
LAUGH = {"wave", "cheer", "dance", "call"}
PX = int(os.environ.get("PX", "150"))
W, H = round(4.6 * PX / 4) * 4, round(3.4 * PX / 4) * 4
tau = math.tau
TALL = getattr(R, "TALL", 1.78)
HOVER = getattr(R, "HOVER", 0.0)  # a flyer: how far off the ground it stays (app units), standing included; 0 = it walks
FLY = getattr(R, "FLY", None)  # a critter with legs AND wings: the moves it flies in (it walks the rest); None = always in the air
FLAP = getattr(R, "FLAP", 4)  # ... and how many pictures one wingbeat (or one drift up and down) takes


def roty(a):
    c, s = math.cos(a), math.sin(a)
    return np.array([[c, 0, s], [0, 1, 0], [-s, 0, c]], np.float32)


def rotz(a):
    c, s = math.cos(a), math.sin(a)
    return np.array([[c, -s, 0], [s, c, 0], [0, 0, 1]], np.float32)


def hand(m, s, want, side, fist):
    """The app asks for a hand at (forward, up) in shares of its height -> a point from the shoulder, in the body's own space."""
    fwd, up = want
    Hh = m.tall
    sh = m.arms[s]["S"]
    if side:  # forward is the way it faces (-y here); both paws a little apart
        T = np.array([s * .26, -fwd * Hh * .62 - .12, up * Hh * .80])
    return tuple(T - sh)


def raised(m, s, k, swing=0.0):
    """A paw held up beside the cheek, palm out (k: 0 hanging .. 1 right up), the same way it waves: the elbow out
    and up, the forearm standing on it. Its head is big, so a paw goes up beside it, never behind it."""
    a = m.arms[s]
    e0, e1 = np.array([s * .60, -.05, -.80]), np.array([s * .92, -.34, .28])
    ed = e0 * (1 - k) + e1 * k
    ed /= np.linalg.norm(ed)
    th = .80 + .25 * swing
    f0, f1 = np.array([s * .45, -.20, -.87]), np.array([s * math.sin(th), -.38, math.cos(th)])
    fd = f0 * (1 - k) + f1 * k
    fd /= np.linalg.norm(fd)
    return tuple(a["L1"] * ed + a["L2"] * fd), tuple(ed)


DOWN = lambda t: (t, (0, -t[2], t[1]))  # toes along t (in the plane it faces); the palm is under them when they point
# ahead, faces ahead when they point up, and faces back when they hang down: a wrist only bends that one way


def slash(m, i, n):
    """A raccoon fights with its claws. The whole body does it: it coils back with the near paw high and the toes
    spread, then throws itself forward and rakes down and through, and comes back to guard."""
    u = i / (n - 1)
    #       when  paw from the shoulder     toes            coil  lunge
    keys = [(0.00, (-.20, -.34, .10), (0, -.75, .65), 0.0, 0.0), (0.14, (-.36, -.10, .34), (0, -.35, .94), .7, 0.0), (0.26, (-.40, -.04, .38), (0, -.10, 1.0), 1.0, 0.0),
            (0.38, (-.22, -.36, .34), (0, -.80, .60), .2, .6), (0.50, (-.06, -.47, .02), (0, -.95, -.30), 0.0, 1.0), (0.62, (.08, -.36, -.26), (0, -.45, -.90), 0.0, 1.0),
            (0.76, (.06, -.34, -.24), (0, -.50, -.87), 0.0, .7), (1.00, (-.20, -.34, .10), (0, -.75, .65), 0.0, 0.0)]
    for (u0, h0, t0, c0, l0), (u1, h1, t1, c1, l1) in zip(keys[:-1], keys[1:]):
        if u <= u1:
            w = (u - u0) / (u1 - u0)
            w = w * w * (3 - 2 * w)
            h = np.array(h0) * (1 - w) + np.array(h1) * w
            a0, a1 = math.atan2(t0[2], -t0[1]), math.atan2(t1[2], -t1[1])  # the toes swing round steadily, never flip
            ang = a0 * (1 - w) + a1 * w
            coil, lunge = c0 * (1 - w) + c1 * w, l0 * (1 - w) + l1 * w
            break
    t = (0, -math.cos(ang), math.sin(ang))
    lean = .30 * lunge - .14 * coil
    return {"hips": (0, -.10 * lunge + .05 * coil, -.05 * lunge, .10 * coil + .16 * lunge, lean), "chest": (.12 * coil + .16 * lunge, .16 * lunge - .10 * coil, 0),
            "head": (-.08 * coil - .14 * lunge, -.20 * lunge + .08 * coil, 0),
            "hand": {-1: tuple(h), 1: (.20, -.30, .04)}, "pole": {-1: (-.9, .5, .1), 1: (.9, .6, -.2)}, "paw": {-1: DOWN(t), 1: DOWN((0, -.75, .65))},
            "open": {-1: 1.0, 1: .3}, "leg": {1: lean + .45 * lunge - .15 * coil, -1: lean - .35 * lunge + .10 * coil}, "tail": (1.2 * (coil - lunge), .6 + .5 * lunge),
            "ear": {1: -.10 * lunge, -1: .10 * lunge}, "eyes": "open", "mouth": "open" if .30 < u < .8 else "shut", "look": (.25, 0)}, lunge, coil


def gallop(m, i, n):
    """A raccoon runs on all fours in bounds. One bound: the back feet push off, it flies stretched out long and low
    with the front paws reaching, the front paws land one just after the other, the back arches as the back feet swing
    in under the belly, and they push off again. Returns the pose and how stretched it is (0 gathered .. 1 flying)."""
    u = i / n
    ext = .5 + .5 * math.cos(math.tau * (u - .2))
    fly = max(0.0, math.cos(math.tau * (u - .2))) ** 1.5
    lean = .92 + .43 * ext
    curl = .34 * (1 - ext) - .10 * ext
    hands, paws = {}, {}
    for s in (-1, 1):
        v = (u - (.0 if s > 0 else .05)) % 1.0
        if .5 <= v < .85:  # on the ground, the body passing over it
            w = (v - .5) / .35
            y, z, tip = -.66 + .42 * w, .07, .35 * w
        else:  # in the air: lifted, swung forward and reached out
            w = ((v - .85) % 1.0) / .65
            e = w * w * (3 - 2 * w)
            y, z, tip = -.24 - .42 * e - .12 * math.sin(math.pi * w), .07 + .36 * math.sin(math.pi * w) ** .8, -.9 * math.sin(math.pi * w) * (1 - e) + .25 * e
        hands[s] = (s * .21, y, z)
        paws[s] = DOWN((0, -math.cos(tip), math.sin(-tip) if tip < 0 else -math.sin(tip) * 0 + math.sin(tip) * -1))
    legs = {s: lean - .12 + .85 * math.cos(math.tau * (u - .75 - (.0 if s > 0 else .04))) for s in (-1, 1)}
    p = {"hips": (0, .26, -.13 + .09 * ext, 0, lean), "chest": (0, curl, 0), "head": (0, -(lean + curl) * .80, 0), "hand_at": hands, "hand": {}, "paw": paws,
         "pole": {1: (.5, .8, .7), -1: (-.5, .8, .7)}, "open": {1: .7, -1: .7}, "leg": legs, "tail": (.2 * math.sin(math.tau * u), TAIL_RUN[0] + TAIL_RUN[1] * ext),
         "ear": {1: -.10 - .10 * ext, -1: .10 + .10 * ext}, "eyes": "open", "mouth": "open" if fly > .3 else "shut", "look": (.2, 0)}
    return p, ext, fly


TAIL_RUN = getattr(R, "TAIL_RUN", None) or [float(v) for v in os.environ.get("TAIL", "1.4,0.8").split(",")]


def _keyed(keys, u):
    """The value at u (0..1) on a line of (when, value) keys, eased from each to the next."""
    for (u0, v0), (u1, v1) in zip(keys[:-1], keys[1:]):
        if u <= u1:
            w = (u - u0) / (u1 - u0)
            w = w * w * w * (w * (6 * w - 15) + 10)
            return v0 + (v1 - v0) * w
    return keys[-1][1]


STAND = int(os.environ.get("STAND", "0"))  # Critter Catch: this many pictures of standing, as one loop (12 a second)


def stand(m, i, n):
    """Standing and waiting, alive: one seamless loop. It breathes (chest and shoulders, not a squash of the whole
    picture), shifts its weight, its tail swishes, an ear flicks, and it looks to one side and the other: the eyes
    go first, the head follows, the chest a little after, and it blinks as it turns, as animals do. Everything is a
    smooth curve that ends where it began, and picture 0 is the plain standing pose the other moves end on."""
    u = i / n
    br = math.sin(tau * 2 * u)  # two breaths
    late = math.sin(tau * 2 * u - .7)
    turn = [(0, 0), (.13, 0), (.27, .30), (.42, .36), (.58, -.24), (.72, -.30), (.88, 0), (1, 0)]
    yaw = _keyed(turn, u)
    eye = _keyed([(max(0.0, w - .035), v) for w, v in turn], u)  # the eyes lead
    body = _keyed([(min(1.0, w + .03), v) for w, v in turn], u)
    shift = math.sin(tau * u)
    blink = max((0, .7, 1, .45)[max(0, min(3, i - round(.19 * n) + 1))] if i < round(.19 * n) + 3 else 0,
                (0, .7, 1, .45)[max(0, min(3, i - round(.50 * n) + 1))] if i < round(.50 * n) + 3 else 0)
    flick = math.exp(-((u - .80) * n / 1.6) ** 2)
    sway = -.2 * math.cos(tau * u) + .32 * math.sin(tau * 2 * u) * (.6 + .4 * math.sin(tau * u))
    hands = {s: (s * (.22 + .004 * br), -.07 + .012 * late - .02 * body * s, -.37 + .012 * br) for s in (-1, 1)}
    p = {"hips": (0, 0, .006 * br, .10 * body, 0), "chest": (.015 * shift, -.022 * br, .16 * body), "head": (yaw, .025 * late - .05 * abs(yaw), .10 * yaw + .015 * shift),
         "hand": hands, "open": {-1: .45, 1: .45}, "leg": {-1: 0.0, 1: 0.0}, "tail": (.9 * sway, .12 + .10 * abs(sway) + .04 * br),
         "ear": {1: .05 * sway + .22 * flick, -1: -.05 * sway}, "look": (max(-1, min(1, (eye - yaw) * 6 + eye * 1.1)), 0), "blink": blink, "eyes": "open", "mouth": "shut"}
    return p, {"sx": 1 - .004 * br, "sy": 1 + .007 * br, "lean": .7 * shift, "tilt": 0, "up": 0, "lift": 0, "along": 0}


OWN = os.environ.get("OWN", "") == "1"  # Critter Catch's moves played by the rig itself, not read off the flat poses
REST = dict(z=0, lean=0, hyaw=0, cy=0, cp=0, cr=0, yaw=0, nod=0, tilt=0, kL=0, kR=0, swL=0, swR=0, legL=0, legR=0, ts=-.2, tl=.12, earL=0, earR=0,
            lx=0, ly=0, blink=0, sx=1, sy=1, gl=0, gt=0, face=.40, mouth=0, op=.45)


def _chan(keys, u):
    """Every channel at u: keys is {channel: [(when, value), ...]}, eased from key to key; REST where it has none."""
    return {k: (_keyed(keys[k], u) if k in keys else v) for k, v in REST.items()}


def _act(m, c, eyes="open"):
    """The pose and the picture's own stretch for one set of channel values."""
    hands, poles, opens, rolls = {}, {}, {}, {}
    for s, k, sw in ((1, c["kL"], c["swL"]), (-1, c["kR"], c["swR"])):
        k = max(0.0, min(1.0, k))
        hands[s], poles[s] = raised(m, s, k, sw)
        opens[s] = c["op"] + (1 - c["op"]) * k
        rolls[s] = -s * math.pi * k
    p = {"hips": (0, 0, c["z"], c["hyaw"], c["lean"]), "chest": (c["cy"], c["cp"], c["cr"]), "head": (c["yaw"], c["nod"], c["tilt"]), "hand": hands, "pole": poles,
         "open": opens, "roll": rolls, "leg": {1: c["legL"], -1: c["legR"]}, "tail": (.9 * c["ts"], c["tl"]), "ear": {1: c["earL"], -1: c["earR"]},
         "look": (max(-1, min(1, c["lx"])), c["ly"]), "blink": c["blink"], "eyes": eyes, "mouth": "open" if c["mouth"] > .5 else "shut"}
    return p, {"sx": c["sx"], "sy": c["sy"], "lean": c["gl"], "tilt": c["gt"], "up": 0, "lift": 0, "along": 0, "face": c["face"]}


def _mix(a, b, w):
    if isinstance(a, dict):
        return {k: _mix(a[k], b[k], w) if k in b else a[k] for k in a}
    if isinstance(a, (tuple, list, np.ndarray)):
        return tuple(_mix(x, y, w) for x, y in zip(a, b))
    return a + (b - a) * w if isinstance(a, (int, float)) and not isinstance(a, bool) else (b if w > .5 else a)


def own(m, action, i, n):
    """Critter Catch's moves as a raccoon makes them. Each starts from, or ends on, the plain standing pose (the
    standing loop's picture 0), keeps the game's own slots (which pictures loop, which play once), and every part
    moves on its own eased curve: the eyes and ears first, then the head, the body after, the tail last."""
    t = i / max(1, n - 1)
    if action == "spawn":  # 0-9 in the air (the game lifts and grows it), 10-16 the landing
        c = _chan({"kL": [(0, .95), (.5, .8), (.62, .55), (.74, .22), (1, 0)], "kR": [(0, .9), (.5, .85), (.62, .5), (.76, .2), (1, 0)], "swL": [(0, .4), (.6, -.3), (1, 0)], "swR": [(0, -.2), (.6, .4), (1, 0)],
                   "legL": [(0, .55), (.45, .45), (.62, 0), (1, 0)], "legR": [(0, -.35), (.45, -.2), (.62, 0), (1, 0)], "tl": [(0, .2), (.3, .95), (.6, .8), (.72, -.1), (.86, .25), (1, .12)],
                   "ts": [(0, .3), (.6, -.4), (.8, .3), (1, -.2)], "earL": [(0, .28), (.6, .22), (.72, -.12), (.86, .05), (1, 0)], "earR": [(0, -.28), (.6, -.22), (.72, .12), (.86, -.05), (1, 0)],
                   "sy": [(0, 1.05), (.55, 1.04), (.68, .91), (.82, 1.035), (.92, .99), (1, 1)], "sx": [(0, .97), (.55, .975), (.68, 1.06), (.82, .98), (.92, 1.005), (1, 1)],
                   "cp": [(0, -.10), (.55, -.04), (.68, .16), (.84, -.03), (1, 0)], "nod": [(0, -.16), (.55, -.05), (.68, .16), (.84, -.04), (1, 0)], "mouth": [(0, 1), (.7, 1), (.8, 0), (1, 0)],
                   "gl": [(0, -3), (.6, 2), (.75, 0), (1, 0)]}, t)
        return _act(m, c, "happy" if t < .6 else "open")
    if action == "call":  # head back, a chittering call, the whole chest behind it
        c = _chan({"nod": [(0, 0), (.14, .07), (.42, -.34), (.68, -.30), (1, 0)], "cp": [(0, 0), (.14, .05), (.42, -.13), (.68, -.11), (1, 0)], "kL": [(0, 0), (.42, .30), (.68, .26), (1, 0)],
                   "kR": [(0, 0), (.46, .26), (.7, .30), (1, 0)], "tl": [(0, .12), (.5, .7), (.75, .6), (1, .12)], "earL": [(0, 0), (.42, .18), (.7, .16), (1, 0)], "earR": [(0, 0), (.42, -.18), (.7, -.16), (1, 0)],
                   "sy": [(0, 1), (.14, .975), (.42, 1.04), (.7, 1.03), (1, 1)], "sx": [(0, 1), (.14, 1.015), (.42, .975), (.7, .98), (1, 1)], "mouth": [(0, 0), (.22, 0), (.3, 1), (.76, 1), (.84, 0), (1, 0)]}, t)
        return _act(m, c, "happy" if .3 <= t <= .8 else "open")
    if action == "alarm":  # 0-3 a start, 4-7 staring up at the Basket, trembling (a loop)
        k = min(1.0, i / 3)
        k = k * k * (3 - 2 * k)
        over = math.sin(math.pi * min(1.0, i / 3)) * .5  # it jumps a little past the pose, then settles
        f = tau * (i - 4) / 4 if i >= 4 else 0.0
        sh = math.sin(f) if i >= 4 else 0.0
        c = dict(REST, nod=-.30 * k - .06 * over, cp=-.10 * k, kL=.50 * k + .15 * over + .03 * sh, kR=.46 * k + .15 * over - .03 * sh, swL=.3 * sh, swR=-.3 * sh, gl=-4.5 * k - 2 * over, gt=.9 * sh,
                 tl=.12 + .9 * k, ts=-.2 + .35 * sh, earL=.30 * k, earR=-.30 * k, sy=1 + .05 * over, sx=1 - .025 * over, ly=.5 * k, mouth=1.0 * (k > .3), op=.8)
        return _act(m, c)
    if action == "flail":  # pulled up in the light: it paddles and kicks, the tail whipping (a loop)
        f = tau * i / n
        c = dict(REST, kL=.62 + .30 * math.sin(f), kR=.62 - .30 * math.sin(f), swL=.5 * math.cos(f), swR=-.5 * math.cos(f), legL=.50 * math.sin(f + .6), legR=-.50 * math.sin(f + .6),
                 ts=.9 * math.sin(f + 1.2), tl=.5 + .25 * math.cos(f), cr=.10 * math.sin(f), cy=.10 * math.cos(f), tilt=.09 * math.sin(f + .4), nod=-.14, earL=.22, earR=-.22, gl=3 * math.sin(f),
                 mouth=1, op=.9)
        return _act(m, c, "hurt")
    if action == "burst":  # out of the broken Basket: arms flung wide, a landing, a good shake, and it stands
        shake = math.sin(tau * 2 * (t - .46) / .36) * math.sin(math.pi * (t - .46) / .36) if .46 < t < .82 else 0.0
        c = _chan({"kL": [(0, .55), (.12, 1), (.26, .85), (.40, .25), (.55, .08), (1, 0)], "kR": [(0, .5), (.12, .95), (.28, .9), (.42, .22), (.55, .08), (1, 0)], "swL": [(0, 0), (.12, .6), (.4, 0), (1, 0)],
                   "swR": [(0, 0), (.12, .6), (.4, 0), (1, 0)], "sy": [(0, .95), (.12, 1.07), (.28, 1.03), (.40, .92), (.52, 1.02), (.62, 1), (1, 1)],
                   "sx": [(0, 1.03), (.12, .96), (.28, .98), (.40, 1.05), (.52, .99), (.62, 1), (1, 1)], "tl": [(0, .3), (.14, 1), (.4, 0), (.55, .3), (1, .12)],
                   "earL": [(0, .2), (.3, .25), (.42, -.1), (.52, 0), (1, 0)], "earR": [(0, -.2), (.3, -.25), (.42, .1), (.52, 0), (1, 0)], "nod": [(0, -.1), (.14, -.2), (.40, .14), (.52, 0), (1, 0)],
                   "cp": [(0, -.05), (.14, -.12), (.40, .12), (.52, 0), (1, 0)], "mouth": [(0, 1), (.3, 1), (.36, 0), (1, 0)]}, t)
        c.update(yaw=.30 * shake, cy=-.16 * shake, tilt=.12 * shake, ts=-.2 + 1.1 * shake, earL=c["earL"] + .16 * shake, earR=c["earR"] + .16 * shake, hyaw=.08 * shake)
        return _act(m, c, "happy" if t < .3 else "shut" if .48 < t < .80 else "open")
    if action == "look":  # time's up: ears up, a look each way, then it turns, drops onto all fours and is off
        turn = [(0, 0), (.08, 0), (.26, .46), (.34, .46), (.54, -.50), (.60, -.50), (.74, -.2), (1, 0)]
        yaw = _keyed(turn, t)
        eye = _keyed([(max(0.0, w - .05), v) for w, v in turn], t)
        c = _chan({"sy": [(0, 1), (.10, 1.035), (.6, 1.03), (.72, 1), (1, 1)], "sx": [(0, 1), (.10, .98), (.6, .985), (.72, 1), (1, 1)], "earL": [(0, 0), (.08, -.14), (.6, -.12), (1, 0)],
                   "earR": [(0, 0), (.08, .14), (.6, .12), (1, 0)], "tl": [(0, .12), (.12, .6), (.6, .55), (1, .3)], "cp": [(0, 0), (.10, -.06), (.6, -.05), (.7, 0), (1, 0)]}, t)
        c.update(yaw=yaw, tilt=.08 * yaw, cy=.35 * _keyed([(min(1.0, w + .04), v) for w, v in turn], t), lx=(eye - yaw) * 5 + eye, ts=-.2 - .8 * yaw)
        p, P = _act(m, c)
        w = max(0.0, (t - .54) / .46)
        if w > 0:
            w = w * w * (3 - 2 * w)
            if "run" in getattr(R, "MOVES", {}):  # a critter with its own run (a flyer taking off): turn into that instead
                run = R.MOVES["run"](m, 0, 16)[0]
                for k in ("hips", "chest", "head", "leg", "ear"):
                    p[k] = _mix(p[k], run[k], w)
                P.update(face=.40 + (-1.0 - .40) * w)
                return p, P
            run, ext, fly = gallop(m, 0, 16)
            at = {s: tuple(np.asarray(m.arms[s]["S"], float) + np.asarray(p["hand"][s], float)) for s in (-1, 1)}
            paws = {s: DOWN(tuple(v / np.linalg.norm(v) for v in [np.array([0, 0, -1.0]) * (1 - w) + np.asarray(run["paw"][s][0], float) * w])[0]) for s in (-1, 1)}
            for k in ("hips", "chest", "leg", "tail", "ear", "open", "pole"):
                p[k] = _mix(p[k], run[k], w)
            p["head"] = _mix(p["head"], run["head"], w)
            p["hand_at"], p["paw"], p["hand"] = _mix(at, run["hand_at"], w), paws, {}
            p["roll"] = {}
            p["look"] = _mix(p["look"], run["look"], w)
            P.update(sx=1 + (.07) * w, sy=1 - .034 * w, lift=2.2 * w, face=.40 + (-1.0 - .40) * w)
        return p, P
    return None


STAGE = ("spawn", "call", "alarm", "flail", "burst", "look")  # Critter Catch's own moves
ROUND = ("alarm", "flail")  # (these two go round and round)


def _near(run, i, action, reach=2):
    """The pictures either side of this one, with how much each counts: a rigged body is eased through the app's
    poses, which were drawn for a flat cut-out and jump from one to the next."""
    n = len(run)
    if action not in ROUND and i == n - 1:  # it ends exactly on its last pose, so the next move starts clean
        return [(run[i], 1)]
    out = []
    for d in range(-reach, reach + 1):
        j = (i + d) % n if action in ROUND and i + d >= 0 else min(n - 1, max(0, i + d))
        out.append((run[j], reach + 1 - abs(d)))
    return out


def _lift(P, s, lead):
    want = P["front"] if s == lead else P["back"]
    if want is None:
        return 0.0, 0.0
    k = min(1.0, max(0.0, (want[1] - .38) / .55))
    return k * k * (3 - 2 * k), (abs(want[0]) - .44) / .10


def frame(m, action, i, run):
    P = run[i]
    if action in STAGE and not OWN:  # eased, and squashed half as hard: fur and bones can't flatten the way a drawing can
        near = _near(run, i, action, 1)
        tot = sum(w for _p, w in near)
        P = {**P, **{k: sum(p[k] * w for p, w in near) / tot for k in ("sx", "sy", "up", "lean", "tilt", "lift", "sway")}}
        P["sx"], P["sy"] = 1 + (P["sx"] - 1) * .55, 1 + (P["sy"] - 1) * .55
    if action == "sleep":
        P = {**P, "tilt": 0, "lean": 0}
    side = action in SIDE
    lead = -1 if side else 1
    beat = P["sway"]
    n = len(run)
    if action in getattr(R, "MOVES", {}) and (not os.environ.get("POSES") or action == "run"):  # (its own run in Critter Catch too)  # this critter's own way of doing it
        p, Pm = R.MOVES[action](m, i, n)
        P = {**P, "up": 0, "lean": 0, "tilt": 0, "sx": 1, "sy": 1, "lift": 0, "along": 0, **Pm}
    elif action == "wave":  # its own wave: elbow first, forearm swinging from the elbow, the paw trailing
        u = .06 + i / 4 * .24 if i < 4 else .30 + (i - 4) / 12 * .25
        p = AL.wave(u * 32, 32)
        p["blink"] = 0
        p["eyes"] = "happy" if i >= 5 else "open"
        p["mouth"] = "open" if i >= 3 else "shut"
    elif OWN and action in STAGE:
        p, over = own(m, action, i, n)
        P = {**P, **over}
    elif action == "idle" and STAND:
        p, over = stand(m, i, n)
        P = {**P, **over}
    elif action == "punch":
        p, lunge, coil = slash(m, i, n)
        P = {**P, "up": 0, "lean": 0, "tilt": 0, "sx": 1 + .07 * lunge - .03 * coil, "sy": 1 - .05 * lunge + .03 * coil, "lift": 0, "along": (14 * lunge - 5 * coil)}
    elif action == "run":
        p, ext, fly = gallop(m, i, n)  # stretched long and low in the air, bunched up as it lands
        P = {**P, "up": 0, "lean": 0, "tilt": 0, "sx": 1 + .13 * ext - .04 * (1 - ext), "sy": 1 - .08 * ext + .05 * (1 - ext), "lift": 13 * fly, "along": 0}
    else:
        yaw_h = P["turn"] * (0 if side else .30)
        nod = htilt = 0.0
        nod -= P.get("nod", 0) * 1.2  # Critter Catch: its head thrown back to call or to stare up
        bob = P["up"] * ART
        step, stride, tuck = P["step"], P["stride"], P["tuck"]
        legs, croll = {-1: 0.0, 1: 0.0}, 0.0
        hyaw = 0.0
        if step is not None and stride:
            a = step * tau
            for s in (-1, 1):
                legs[s] = .56 * stride * math.sin(a + (0 if s > 0 else math.pi))
            hyaw = .10 * stride * math.sin(a)
            croll = -.14 * stride * math.sin(a)
            yaw_h -= .08 * stride * math.sin(a)
            nod = .03 * math.cos(2 * a)
        elif tuck:
            legs = {1: .45 * max(0.0, tuck), -1: -.35 * max(0.0, tuck)}
        hands, opens, rolls, poles, paws = {}, {}, {}, {}, {}
        fist = action in ("guard", "punch", "hit", "dodge")
        for s in (-1, 1):
            want = P["front"] if s == lead else P["back"]
            if action == "ko":  # out cold: the arms go slack and flop beside it
                k = min(1.0, i / 4)
                hands[s] = (s * (.22 + .10 * k), -.12 + .10 * k, -.20 - .14 * k)
                opens[s] = .5
                paws[s] = (None, (-s * .5, .85, 0))
            elif action in STAGE:  # the arms ease up and down through the pictures either side
                near = _near(run, i, action)
                tot = sum(w for _p, w in near)
                k = sum(_lift(p, s, lead)[0] * w for p, w in near) / tot
                swing = sum(_lift(p, s, lead)[1] * w for p, w in near) / tot
                hands[s], poles[s] = raised(m, s, k, swing)
                opens[s] = .45 + .55 * k
                rolls[s] = -s * math.pi * k
            elif want is None:
                sw = math.sin(step * tau + (math.pi if s > 0 else 0)) * stride if step is not None else 0.0
                hands[s] = (s * .22, -.07 - .19 * sw, -.37 + .06 * abs(sw))
                opens[s] = .45
                if action in ("hit", "ko", "dodge"):  # a loose arm: the palm turns in to its side
                    paws[s] = (None, (-s * .5, .85, 0))
            else:
                up = want[1]
                if side:  # paws held out in front: toes forward and up, palms down, claws ready
                    hands[s] = hand(m, s, want, side, fist)
                    opens[s] = .75 if action == "guard" else .6
                    poles[s] = (s * .9, .6, -.2)
                    tz = max(-.3, min(.8, (up - .45) * 2.2)) if action != "guard" else .62 + .1 * s
                    paws[s] = DOWN((0, -math.sqrt(1 - tz * tz), tz))
                else:
                    k = min(1.0, max(0.0, (up - .38) / .55))
                    k = k * k * (3 - 2 * k)
                    hands[s], poles[s] = raised(m, s, k, (abs(want[0]) - .44) / .10)
                    opens[s] = .45 + .55 * k
                    rolls[s] = -s * math.pi * k
        how = P["eyes"]
        laugh = action in LAUGH and how != "shut" or action == "jump" and 4 <= i <= 11 or how == "hurt" or action == "dodge" and i > 3
        if action == "sleep":
            k = (.45, .85, 1)[min(i, 2)]
            nod += (.28 + .03 * beat) * k
            bob -= .03 * k
        p = {"hips": (0, 0, bob, hyaw, 0), "chest": (croll, 0, 0), "head": (yaw_h, nod, htilt), "hand": hands, "open": opens, "roll": rolls, "pole": poles, "paw": paws,
             "leg": legs, "tail": (.9 * beat, .35 * abs(beat)), "ear": {1: .07 * beat, -1: -.07 * beat},
             "look": (max(-1, min(1, P["turn"])) * .4 if not side else .25, 0), "eyes": how, "mouth": "open" if laugh else "shut"}
        if action == "ko" and getattr(R, "KO_TAIL", None):  # a stiff tail that would stick down through the floor: laid along it instead
            kk = min(1.0, i / 4)
            p["tail"] = (R.KO_TAIL[0] * kk, R.KO_TAIL[1] * kk)
    k = TALL / m.tall
    yaw = 1.0 if side else .40
    if OWN and action in STAGE:
        yaw = P["face"]
    if action == "dance" and i >= 16:
        yaw += min(1.0, (i - 16 + .5) / 15) * tau
    tilt = math.radians(P["tilt"])
    M = roty(tilt) @ np.diag([P["sx"], P["sx"], P["sy"]]).astype(np.float32) @ roty(P["lean"] * .0095) @ rotz(yaw) * k
    mid = np.array([0, 0, TALL * .5], np.float32)
    t = np.array([P["along"] * ART, 0, P["lift"] * ART], np.float32) + mid - roty(tilt) @ mid
    if HOVER:
        t[2] += hover(p, action, i, n)
    return p, M, t


def hover(p, action, i, n):
    """A flyer stays in the air: the picture's ground stays where it is (the games draw the shadow there), and the
    critter is lifted above it and bobs with its wingbeat. p["flap"] (0..1 through one beat) is for the critter's own
    pose() to move its wings, or to drift if it has none. Whole beats fit each move, so loops close. Knocked out it
    drops to the ground (the game turns it to dust there); asleep it settles down."""
    beats = max(1, round(n / FLAP))
    p["flap"] = (i * beats / n) % 1.0
    up = 1.0
    if action == "ko":
        up = max(0.0, 1 - i / 4) ** 2
    elif action == "sleep":
        up = (.5, .15, 0)[min(i, 2)]
    if FLY is not None and action not in FLY:
        up = 0.0
        if OWN and action == "look" and "run" in FLY:  # Critter Catch: the look ends in the run's first picture, so it takes off
            w = max(0.0, (i / max(1, n - 1) - .54) / .46)
            up = w * w * (3 - 2 * w)
    if action == "ko":
        p["flat"] = min(1.0, i / 4)  # lying on its back: wings open flat on the floor, not folded behind (= under) it
    p["air"] = up  # 1 = flying, 0 = down: wings can fold as it lands
    return up * (HOVER + .035 * math.sin(p["flap"] * tau))


def main():
    out, want = sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else ""
    data = json.load(open(os.environ.get("POSES") or f"{HERE}/poses2.json"))  # POSES=stage_poses.json with PX=220: Critter Catch's moves
    os.makedirs(out, exist_ok=True)
    if STAND and "idle" in data:
        data["idle"] = [data["idle"][0]] * STAND
    jobs = []
    for a in (want.split(",") if want else data):
        a, *pick = a.split("/")
        jobs += [(a, int(i)) for i in pick] if pick else [(a, i) for i in range(len(data[a]))]
    share, of = (int(v) for v in os.environ.get("PART", "0/1").split("/"))
    jobs = [j for j in jobs[share::of] if not os.path.exists(f"{out}/{R.NAME}-{j[0]}-{j[1]:02d}.png")]
    if not jobs:
        return
    E = os.environ.get
    m = R.build(cache=f"{HERE}/{R.NAME}.npz")
    st = Stage(m, res=(W, H), ss=int(E("SS", "1")), samples=int(E("S", "12")), fur=R.FUR, shadow=False)
    st.camera((0, 0, 1.22), (0, -10, 2.35), W / PX)
    t0 = time.time()
    for a, i in jobs:
        p, M, t = frame(m, a, i, data[a])
        V, A = R.pose(m, p)
        Vw = V @ M.T + t
        if a == "ko":  # knocked out it lies ON the floor: its lowest point comes down to the ground as it lands
            Vw[:, 2] -= min(1.0, max(0.0, (i - 3) / 3)) * max(0.0, float(Vw[:, 2].min()) - .01)
        st.shot(Vw, np.einsum("ij,vjk->vik", M, A), f"{out}/{R.NAME}-{a}-{i:02d}.png", bg=E("BG") or None)
        print(a, i, round(time.time() - t0), flush=True)


if __name__ == "__main__":
    main()
