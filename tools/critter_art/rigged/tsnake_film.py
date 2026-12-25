"""tsnake_film.py <kind> <out dir> [moves]: Sylvaroot in the app's frame. It rests in a coil with its head raised;
to travel it stretches out and slithers, a wave running down its body. It strikes like a snake (rears back, then
lunges), waves the leaf sprout at its tail tip, sleeps with its chin on the ground, and faints backwards over its own
coil. POSES=<stage_poses.json> PX=165 gives Critter Catch's moves; "stand" is the 72-picture standing loop."""
import math, os, sys
sys.path.insert(0, "/tmp/tk")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import tsnake as C
from brick_film import keyed, ez, cl, N, SIDE, stand_beat, chan, mix, SLOTS, TURNED
from tfilm import Film

tau, pi = math.tau, math.pi
Z3 = (0.0, 0.0, 0.0)


def base(a):
    X = dict(sx=1.0, sy=1.0, tilt=0.0, lift=0.0, along=0.0, turn=0.0)
    p = {"root": (0, 0, 0, 0, 0, 0), "coil": 1.0, "side": 1, "wave": 0.0, "amp": 0.0, "neck": Z3, "head": Z3, "rear": 0.0, "tail": (0.0, 0.0), "twigs": 0.0,
         "eyes": "open", "mouth": "shut", "blink": 0, "look": (.25, 0) if a in SIDE else (0, 0)}
    return p, X


def move(m, a, i):
    n = N[a]
    u = i / n
    p, X = base(a)
    if a == "idle":  # looks slowly to each side, tongue of a tail tip twitching
        w = math.sin(tau * u)
        p["neck"] = (.04 * math.sin(tau * 2 * u), .25 * w, 0)
        p["head"] = (.35 * w, 0, .08 * w)
        p["look"] = (.6 * w, 0)
        p["tail"] = (.3 * math.sin(tau * 2 * u), .35)
        p["blink"] = 1 if 12.5 <= i < 14.5 else 0
    elif a in ("walk", "run"):  # stretched out and slithering: the wave runs from neck to tail; the head stays level
        fast = a == "run"
        ph = tau * u * (2 if fast else 1)
        p["coil"] = .10
        p["wave"], p["amp"] = ph, .85 if fast else .75
        p["root"] = (0, 0, 0, (.20 if fast else .14) * math.sin(ph + .6), 0, 0)
        p["neck"] = (.55 if fast else .18, -.16 * math.sin(ph + .6), 0)
        p["head"] = (-.10 * math.sin(ph + .6), .10 if fast else 0, .06 * math.sin(ph))
        p["tail"] = (0, .25)
        p["mouth"] = "open" if fast else "shut"
        X["along"] = 62
    elif a == "jump":  # the coil is its spring: it presses down, then shoots up stretched
        c = chan({"sy": [(0, 1), (.19, .78), (.27, 1.16), (.70, 1.06), (.78, .84), (.90, 1.04), (1, 1)], "sx": [(0, 1), (.19, 1.12), (.27, .93), (.70, .97), (.78, 1.10), (.90, .98), (1, 1)],
                  "np": [(0, 0), (.19, .35), (.30, -.12), (.70, -.05), (.80, .25), (1, 0)], "tw": [(0, 0), (.3, .5), (.7, .4), (1, 0)]}, u)
        X["sy"], X["sx"] = c["sy"], c["sx"]
        p["neck"] = (c["np"], 0, 0)
        p["twigs"] = c["tw"]
        p["tail"] = (0, .9 * math.sin(pi * u))
        p["mouth"] = "open" if .25 < u < .75 else "shut"
        p["eyes"] = "happy" if .3 < u < .7 else "open"
    elif a == "wave":  # its tail tip comes up out of the coil and waves its leaf sprout
        k = ez(cl(i / 4))
        wag = math.sin(tau * (i - 4) / 4) if i >= 4 else 0.0
        p["tail"] = (.9 * wag * k, 1.5 * k)
        p["neck"] = (0, .10 * k, .14 * k + .05 * wag)
        p["head"] = (0, 0, .14 * k + .05 * wag)
        p["twigs"] = .2 * k
        p["mouth"] = "smile" if k > .5 else "shut"
        p["eyes"] = "happy" if k > .9 else "open"
    elif a == "dance":  # swaying like a charmed snake, twigs wiggling, tail tip keeping time
        s2 = math.sin(tau * 2 * u)
        hop = abs(s2)
        p["neck"] = (.08 * hop, .15 * math.sin(tau * u), .50 * s2)
        p["head"] = (.2 * math.sin(tau * u), 0, -.22 * s2)
        p["twigs"] = .35 * hop
        p["tail"] = (.7 * s2, 1.1)
        X["turn"] = .35 * math.sin(tau * u)
        X["lift"] = 4 * hop
        X["sy"], X["sx"] = 1 + .04 * (hop - .5), 1 - .02 * (hop - .5)
        p["mouth"] = "smile"
        p["eyes"] = "happy" if hop > .6 else "open"
    elif a == "sleep":  # its neck sinks until its chin rests on the ground; eyes shut, slow breaths
        k = ez(cl(i / 4))
        br = math.sin(tau * (i - 4) / 6.0) if i >= 4 else 0.0
        p["neck"] = (1.42 * k, .0, 0)
        p["head"] = (.12 * k, -.22 * k, .10 * k)
        p["twigs"] = -.15 * k
        X["sy"], X["sx"] = 1 + .02 * br * k, 1 - .01 * br * k
        p["eyes"] = "shut" if k > .4 else "open"
        p["mouth"] = "open" if (k > .9 and br > .4) else "shut"
    elif a == "guard":  # reared tall, swaying, twigs spread
        b = math.sin(tau * u)
        p["neck"] = (-.16, .10 * b, 0)
        p["head"] = (0, .10, 0)
        p["rear"] = .25
        p["twigs"] = .35
        p["tail"] = (.5 * b, .8)
        X["sy"], X["sx"] = 1.03 + .01 * b, .985
    elif a == "punch":  # the strike: rears back, lunges with its mouth open, recoils
        c = chan({"back": [(0, 0), (.22, 1), (.36, 0), (1, 0)], "go": [(0, 0), (.24, 0), (.42, 1), (.60, .9), (1, 0)]}, u)
        p["neck"] = (-.50 * c["back"] + 1.05 * c["go"], 0, 0)
        p["head"] = (0, .15 * c["back"] - .10 * c["go"], 0)
        p["coil"] = 1 - .25 * c["go"]
        p["twigs"] = -.3 * c["go"] + .3 * c["back"]
        p["tail"] = (0, .6 * c["back"])
        X["along"] = 14 * c["go"] - 4 * c["back"]
        X["sx"], X["sy"] = 1 + .05 * c["go"] - .03 * c["back"], 1 - .03 * c["go"] + .04 * c["back"]
        p["mouth"] = "open" if .34 < u < .66 else "shut"
    elif a == "hit":  # its head is thrown back
        k = math.sin(pi * cl(u * 1.15))
        p["neck"] = (-.60 * k, 0, .10 * k)
        p["head"] = (0, -.25 * k, 0)
        p["twigs"] = .4 * k
        X["along"] = -7 * k
        X["sy"], X["sx"] = 1 - .05 * k, 1 + .03 * k
        p["eyes"], p["mouth"] = "hurt", "open"
    elif a == "dodge":  # ducks its head down and away
        k = math.sin(pi * cl(u * 1.1))
        p["neck"] = (.75 * k, -.5 * k, 0)
        p["head"] = (.3 * k, -.15 * k, 0)
        X["along"] = -8 * k
        X["sy"], X["sx"] = 1 - .08 * k, 1 + .04 * k
    elif a == "ko":  # it faints: the neck goes over backwards and the head comes to rest on its own coil
        t = cl(i / 6)
        over = keyed([(0, 0), (.50, 1.08), (.75, .95), (1, 1.0)], t)
        np_ = -1.50 * over
        p["neck"] = (np_, .25 * over, 0)
        p["head"] = (0, np_ * .8 - .25 * over, .15 * over)  # (undoes the level-head rule: the head goes with the neck)
        p["coil"] = 1 - .12 * over
        p["twigs"] = .3 * over
        p["tail"] = (0, .3 * math.sin(pi * t))
        X["along"] = -5 * over
        p["eyes"] = "hurt" if t < .5 else "out"
        p["mouth"] = "open"
    elif a == "cheer":  # springs up off its coil with a twirl, twigs out, tail tip waving
        hop = math.sin(pi * cl((u - .15) / .6)) if .15 < u < .75 else 0.0
        c = chan({"sy": [(0, 1), (.13, .84), (.22, 1.12), (.70, 1.04), (.80, .88), (.92, 1.03), (1, 1)], "sx": [(0, 1), (.13, 1.08), (.22, .95), (.70, .98), (.80, 1.07), (.92, .985), (1, 1)]}, u)
        X["sy"], X["sx"] = c["sy"], c["sx"]
        X["lift"] = 14 * hop
        X["turn"] = tau * ez(cl((u - .12) / .68))
        up = ez(cl(u / .2)) * ez(cl((1 - u) / .2))
        p["neck"] = (-.10 * up, 0, 0)
        p["twigs"] = .5 * up
        p["tail"] = (.8 * math.sin(tau * 3 * u) * up, 1.3 * up)
        p["mouth"] = "smile"
        p["eyes"] = "happy" if hop > .3 else "open"
    return p, X


def stand_move(m, i):
    """Waiting in Critter Catch: coiled, head raised, looking each way, the tail tip flicking once."""
    B = stand_beat(i)
    p, X = base("idle")
    X["sy"], X["sx"] = 1 + .012 * B["br"], 1 - .006 * B["br"]
    X["turn"] = .45 * B["body"]
    p["neck"] = (.03 * B["late"], .5 * (B["yaw"] - B["body"]), .04 * B["shift"])
    p["head"] = (.6 * (B["yaw"] - B["body"]), 0, .05 * B["shift"])
    p["tail"] = (.6 * B["flick"], .30 + .7 * B["flick"])
    p["twigs"] = .15 * B["flick"]
    p["look"] = (B["look"], 0)
    p["blink"] = 1 if B["blink"] else 0
    return p, X


def own_move(m, a, i):
    n = SLOTS[a]
    t = i / (n - 1)
    p, X = base("idle")
    if a == "spawn":  # 0-9 falling stretched, tail whirling; 10 the squash; then it settles into its coil
        c = chan({"sy": [(0, 1.10), (.55, 1.08), (.66, .80), (.80, 1.06), (.92, .99), (1, 1)], "sx": [(0, .95), (.55, .96), (.66, 1.12), (.80, .97), (.92, 1.005), (1, 1)],
                  "np": [(0, -.15), (.55, -.10), (.66, .40), (.82, -.05), (1, 0)], "tw": [(0, .5), (.6, .4), (1, 0)], "tu": [(0, 1.4), (.6, 1.2), (.8, .3), (1, 0)]}, t)
        X.update(sy=c["sy"], sx=c["sx"])
        p["neck"] = (c["np"], 0, 0)
        p["twigs"] = c["tw"]
        p["tail"] = (.8 * math.sin(tau * 2 * t) * (1 - t), c["tu"])
        p["mouth"] = "open" if t < .7 else "shut"
        p["eyes"] = "happy" if t < .6 else "open"
    elif a == "call":  # head thrown back, mouth open: a long hiss of a call
        c = math.sin(pi * t) ** .8
        p["neck"] = (-.30 * c, 0, 0)
        p["head"] = (0, -.30 * c, 0)
        p["twigs"] = .4 * c
        p["tail"] = (0, .8 * c)
        X["sy"], X["sx"] = 1 + .05 * c, 1 - .025 * c
        p["mouth"] = "open" if c > .4 else "shut"
        p["eyes"] = "happy" if c > .6 else "open"
    elif a == "alarm":  # 0-3 a start; 4-7 staring up, trembling (a loop)
        k = ez(cl(i / 3))
        sh = math.sin(tau * (i - 4) / 4) if i >= 4 else 0.0
        p["neck"] = (-.28 * k, 0, .04 * sh)
        p["head"] = (0, -.30 * k, .04 * sh)
        p["twigs"] = .5 * k + .08 * sh
        p["tail"] = (.2 * sh, .9 * k)
        X["sy"], X["sx"] = 1 + .05 * k, 1 - .03 * k
        p["look"] = (0, .6 * k)
        p["mouth"] = "open" if k > .3 else "shut"
    elif a == "flail":  # held in the light: its neck and tail thrash from side to side (a loop)
        f = tau * i / n
        p["neck"] = (.2 * math.cos(f), .5 * math.sin(f), .45 * math.sin(f))
        p["head"] = (.3 * math.sin(f), 0, -.2 * math.sin(f))
        p["tail"] = (.9 * math.cos(f), 1.2)
        p["twigs"] = .3
        p["coil"] = .9 + .08 * math.sin(f)
        p["eyes"], p["mouth"] = "hurt", "open"
    elif a == "burst":  # out of the broken Basket: stretched tall, a landing, a good shake of the head, settled
        shake = math.sin(tau * 2 * (t - .46) / .36) * math.sin(pi * (t - .46) / .36) if .46 < t < .82 else 0.0
        c = chan({"sy": [(0, .94), (.12, 1.12), (.28, 1.06), (.40, .82), (.52, 1.04), (.62, 1), (1, 1)], "sx": [(0, 1.04), (.12, .95), (.28, .97), (.40, 1.10), (.52, .985), (.62, 1), (1, 1)],
                  "tw": [(0, .5), (.3, .4), (.45, 0), (1, 0)]}, t)
        X.update(sy=c["sy"], sx=c["sx"], turn=.3 * shake)
        p["neck"] = (0, .3 * shake, .25 * shake)
        p["head"] = (.5 * shake, 0, .2 * shake)
        p["twigs"] = c["tw"] + .3 * abs(shake)
        p["tail"] = (.8 * shake, .8 * c["tw"] + .4 * abs(shake))
        p["blink"] = 1 if abs(shake) > .25 else 0
        p["mouth"] = "open" if t < .34 else "shut"
        p["eyes"] = "happy" if t < .3 else "open"
    elif i <= 7:  # look: a glance each way
        g = keyed([(0, 0), (.30, .40), (.62, -.34), (1, 0)], i / 7)
        X["turn"] = .35 * g
        p["neck"] = (0, .5 * g, 0)
        p["head"] = (.6 * g, 0, .08 * g)
        p["look"] = (cl(g * 2.2, -1, 1), 0)
    else:  # 8-14: it uncoils and turns to bolt, ending in the run's first picture, mirrored
        w = ez((i - 7) / 7)
        Pr, Xr = move(m, "run", 0)
        p, X = mix(p, Pr, w), mix(X, Xr, w)
        X["along"] = -Xr["along"] * w  # the game mirrors the run, so its shift along the picture is mirrored too
        p["side"] = 1
        p["look"] = (-.6 * math.sin(pi * w) + Pr["look"][0] * w, 0)
        p["mouth"] = "open" if w > .6 else "shut"
        p["eyes"] = "open"
        X["turn"] = TURNED * w
    return p, X


F = Film(C, move, stand_move, own_move, scale=1.15, mid=.5, fur=C.FUR)
shape = F.shape

if __name__ == "__main__":
    F.main()
