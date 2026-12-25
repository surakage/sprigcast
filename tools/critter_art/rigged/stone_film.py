"""stone_film.py <kind> <out dir> [move[/i...],...]: the 13 Chat Walkers moves for Pebblit, Cairnling and Standstone
(stone.py) in the app's frame, and with POSES=<stage_poses.json> PX=165 Critter Catch's stage moves and standing loop.
They move as stones would if stones could: nothing bends. They rock from foot to foot to walk, skip along in low hops
to run (Pebblit like a skipped pebble; Cairnling's stack lifts apart in the air and clacks down; Standstone thumps), and
attack with a drop slam: up, over, and down flat. Cairnling waves by tipping its top stone like a hat, Standstone with a
floating stone, Pebblit with a foot. Knocked out, Pebblit rolls onto its back, Cairnling's stack tumbles into a row,
Standstone falls flat."""
import json, math, os, sys, time
sys.path.insert(0, "/tmp/jk")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np
import stone as C
from brick_film import keyed, roty, rotz, ez, cl, N, SIDE, ART, PX, W, H, eased, played, stand_beat, plus, STAND, chan, mix, SLOTS, TURNED

tau, pi = math.tau, math.pi
TOP = 2.72
Z6 = (0, 0, 0, 0, 0, 0)


def base(m, a="idle"):
    n = len(m.stones) - 1
    return {"root": Z6, "stack": [Z6] * n, "feet": {s: (0, 0, 0, 0) for s in (-1, 1)}, "free": False, "float": {s: (0, 0, 0, 0) for s in (-1, 1)},
            "brow": {s: 0.0 for s in (-1, 1)}, "glow": 1.0, "eyes": "open", "mouth": "shut", "blink": 0, "look": (.25, 0) if a in SIDE else (0, 0)}


def stack(m, lean=0.0, apart=0.0, side=0.0, ph=0.0, twist=0.0):
    """The upper stones: each leans a little more than the one below (lean, about the side axis; side, about the front
    axis, alternating with ph), lifts apart, and twists."""
    out = []
    for j in range(1, len(m.stones)):
        out.append((0, 0, apart * (.6 + .4 * j), twist * math.sin(ph + j * 1.3), lean, side * math.sin(ph + j * 1.1)))
    return out


def step(ph, a, h, duty=.6):
    ph %= 1.0
    if ph < duty:
        return (0, -a + 2 * a * ph / duty, 0, 0)
    t = (ph - duty) / (1 - duty)
    return (0, a - 2 * a * ez(t), h * math.sin(pi * t), .5 * math.sin(pi * t))


def move(m, a, i):
    n = N[a]
    u = i / n
    K = m.K
    tall = K["floaters"]
    many = len(m.stones) > 1
    heavy = 1.0 if tall else .6 if many else 0.0  # how weighty it moves
    X = dict(sx=1.0, sy=1.0, tilt=0.0, lift=0.0, along=0.0, turn=0.0)
    p = base(m, a)
    fl = lambda dx=0.0, dy=0.0, dz=0.0, sp=0.0, ph=0.0: {s: (s * dx, dy * (1 if ph == 0 else s), dz, sp * s) for s in (-1, 1)}
    if a == "idle":
        br = math.sin(tau * u)
        X["sy"], X["sx"] = 1 + .014 * br, 1 - .007 * br
        p["stack"] = stack(m, side=.035, ph=tau * u)
        p["root"] = (0, 0, 0, .05 * math.sin(tau * u), 0, .015 * math.sin(tau * u))
        p["float"] = {s: (0, .03 * math.sin(tau * u + s), .05 * math.sin(tau * u + (0 if s > 0 else 1.8)), .25 * math.sin(tau * u)) for s in (-1, 1)}
        p["brow"] = {s: .5 * max(0.0, math.sin(tau * u * 2 + s)) for s in (-1, 1)}
        p["blink"] = 1 if 11.5 <= i < 13.5 else 0
        p["look"] = (.3 * math.sin(tau * u), 0)
        p["glow"] = .8 + .2 * br
    elif a == "walk":
        # it rocks from one foot to the other; the foot it has rocked off swings forward
        sw = math.sin(tau * u)
        st = .10 - .02 * heavy
        p["feet"] = {-1: step(u + .25, st, .07), 1: step(u + .75, st, .07)}
        p["root"] = (0, 0, 0, .06 * math.cos(tau * u), .02, (.11 - .03 * heavy) * sw)
        p["stack"] = stack(m, side=-.06, ph=tau * u - .6)
        p["float"] = {s: (0, .12 * math.sin(tau * u) * s, .04 * math.cos(tau * 2 * u), 0) for s in (-1, 1)}
        X["lift"] = 1.2 * abs(math.cos(tau * u))
    elif a == "run":
        # skipping: two low hops a cycle; in the air the feet tuck and the stack lifts apart, on landing it clacks together
        h = (2 * u) % 1.0
        air = math.sin(pi * cl((h - .18) / .64)) if .18 < h < .82 else 0.0
        land = math.exp(-((h - .90) / .07) ** 2) + math.exp(-((h + .10) / .07) ** 2)
        p["free"] = True
        p["feet"] = {s: (0, .10 * air - .04 * (1 - air) + .03 * s * math.cos(pi * h), -.03 * air, .6 * air) for s in (-1, 1)}
        p["root"] = (0, 0, 0, 0, .14 - .10 * air + (.9 - .9 * heavy) * 0, .03 * math.sin(tau * u))
        p["stack"] = stack(m, lean=.04 * air, apart=.05 * air - .012 * land, side=.04, ph=tau * u)
        p["float"] = {s: (0, .18 + .06 * air, .10 * air - .06 * land, .5 * s * air) for s in (-1, 1)}
        p["mouth"] = "open"
        p["brow"] = {s: .6 for s in (-1, 1)}
        X["lift"] = (15 - 6 * heavy) * air
        X["sy"], X["sx"] = 1 + .03 * air - .07 * land, 1 - .02 * air + .05 * land
        if not many and not tall:
            X["tilt"] = 7 * math.sin(tau * 2 * u)  # a skipped pebble wobbles
    elif a == "jump":
        cr = keyed([(0, 0), (.22, 1), (.34, 0), (.72, 0), (.84, .8), (1, 0)], u)
        air = cl((u - .26) / .50)
        hgt = math.sin(pi * air) if 0 < air < 1 else 0.0
        p["free"] = hgt > 0
        p["feet"] = {s: (s * .03 * hgt, 0, -.05 * hgt, .5 * hgt) for s in (-1, 1)}
        p["stack"] = stack(m, apart=.07 * hgt - .015 * cr)
        p["float"] = fl(.06 * hgt, 0, .22 * hgt - .10 * cr, .8 * hgt)
        p["eyes"] = "happy" if hgt > .5 else "open"
        p["mouth"] = "open" if hgt > .2 else "shut"
        p["brow"] = {s: hgt for s in (-1, 1)}
        X["lift"] = 58 * hgt
        X["sy"], X["sx"] = 1 - .10 * cr + .05 * hgt, 1 + .07 * cr - .03 * hgt
    elif a == "wave":
        up = keyed([(0, 0), (.18, 1), (.82, 1), (1, 0)], u)
        wv = math.sin(tau * 3 * u)
        s = -1  # the side away from the camera's turn: it shows clear of the body
        p["root"] = (0, 0, 0, 0, 0, .05 * up * -s + .02 * wv * up)
        if tall:
            p["float"][s] = (s * (.02 + .10 * wv) * up, -.10 * up, (.62 + .04 * abs(wv)) * up, .5 * wv * up)
            p["float"][-s] = (0, 0, .04 * up, 0)
        elif many:
            top = len(m.stones) - 2
            st = stack(m, side=.03 * up, ph=tau * u)
            st[top] = (s * .10 * up, 0, .13 * up + .02 * wv * up, 0, 0, s * (-.55 + .22 * wv) * up)  # the top stone tipped like a hat
            p["stack"] = st
        else:
            p["root"] = (0, 0, 0, 0, 0, -s * .16 * up)
            p["feet"][s] = (s * (.16 + .05 * wv) * up, -.05 * up, (.26 + .05 * wv) * up, (-.7 + .5 * wv) * up)
        p["eyes"] = "happy" if .30 < u < .80 else "open"
        p["mouth"] = "open" if .2 < u < .84 else "shut"
        p["brow"] = {q: up for q in (-1, 1)}
        if i in (1, 15):
            p["blink"] = 1
    elif a == "cheer":
        hop = max(0.0, math.sin(tau * 2 * u))
        beat = math.sin(tau * 4 * u)
        p["free"] = hop > .05
        p["feet"] = {s: (s * .05 * hop, 0, -.04 * hop, .4 * hop) for s in (-1, 1)}
        p["stack"] = stack(m, apart=.06 * hop, side=.08, ph=tau * 2 * u)
        p["root"] = (0, 0, 0, 0, -.04 * hop, .05 * beat)
        p["float"] = {s: (s * .05, 0, .45 + .12 * beat * s, 1.2 * u * tau * 0 + .6 * beat) for s in (-1, 1)}
        p["eyes"], p["mouth"] = "happy", "open"
        p["brow"] = {s: 1.0 for s in (-1, 1)}
        X["lift"] = (12 - 4 * heavy) * hop
        X["sy"], X["sx"] = 1 + .04 * math.sin(tau * 2 * u), 1 - .03 * math.sin(tau * 2 * u)
    elif a == "dance":
        beat = math.sin(tau * 4 * u)
        bob = abs(math.sin(tau * 2 * u))
        if i >= 16:
            X["turn"] = min(1.0, (i - 16 + .5) / 15) * tau
        X["sy"], X["sx"] = 1 - .06 * bob + .03, 1 + .04 * bob - .02
        p["root"] = (.03 * beat, 0, 0, .10 * beat, 0, .10 * beat)
        p["feet"] = {s: (0, 0, .08 * max(0.0, beat * s), .3 * max(0.0, beat * s)) for s in (-1, 1)}
        p["stack"] = [(.05 * beat * (1 if j % 2 else -1), 0, .02 * bob, .25 * beat * (1 if j % 2 else -1), 0, .05 * beat) for j in range(1, len(m.stones))]
        ang = tau * 2 * u
        p["float"] = {s: (-s * .78 + s * .70 * math.cos(ang) - .0, .55 * math.sin(ang) * s, .10 * bob, ang) for s in (-1, 1)}  # the two stones circle it
        p["eyes"], p["mouth"] = "happy", "open"
        X["lift"] = 5 * bob
    elif a == "sleep":
        k = ez(cl(u / .25))
        br = math.sin(tau * 2 * u)
        p["feet"] = {s: (s * .10 * k, .04 * k, 0, 0) for s in (-1, 1)}
        p["root"] = (0, 0, -.11 * k, 0, 0, .03 * k)
        p["stack"] = stack(m, lean=.05 * k, side=.05 * k, ph=1.0)
        p["float"] = {s: (-s * .10 * k, .05 * k, -(m.floats[s][2] - .20) * k if s in m.floats else 0, .4 * k * s) for s in (-1, 1)}
        p["eyes"] = "shut" if i >= 2 else "half"
        p["brow"] = {s: -.4 * k for s in (-1, 1)}
        p["glow"] = 1 - .8 * k
        X["sy"], X["sx"] = 1 + .020 * br * k, 1 - .010 * br * k
    elif a == "guard":
        rock = math.sin(tau * u)
        p["root"] = (0, 0, -.03, 0, .09 + .012 * rock, 0)
        p["feet"] = {s: (s * .04, -.05, 0, 0) for s in (-1, 1)}
        p["stack"] = stack(m, lean=.03)
        p["float"] = {s: (-s * .42, -.40 + .02 * rock, .10 * s, .3 * s) for s in (-1, 1)}  # its two stones held out in front as a shield
        p["brow"] = {s: -.7 for s in (-1, 1)}
        X["sy"], X["sx"] = .97, 1.02
    elif a == "punch":
        # the drop slam: a crouch, up and over, and down flat; the ground shakes it
        back = keyed([(0, 0), (.20, 1), (.30, 0), (1, 0)], u)
        up = keyed([(0, 0), (.20, 0), (.38, 1), (.50, 0), (1, 0)], u)
        go = keyed([(0, 0), (.22, 0), (.48, 1), (.66, 1), (1, 0)], u)
        slam = math.exp(-((u - .52) / .06) ** 2)
        p["free"] = up > .05
        p["feet"] = {s: (0, .08 * up, -.05 * up, .7 * up) for s in (-1, 1)}
        p["root"] = (0, 0, 0, 0, -.10 * back + .34 * up + .06 * slam, 0)
        p["stack"] = stack(m, lean=.06 * up, apart=.06 * up - .02 * slam)
        p["float"] = {s: (-s * .20 * up, -.25 * up - .10 * slam, .50 * up - .45 * slam, 1.0 * up * s) for s in (-1, 1)}
        p["brow"] = {s: -.8 * (back + up + slam > .2) for s in (-1, 1)}
        p["mouth"] = "open" if up > .3 or slam > .3 else "shut"
        X.update(along=18 * go - 5 * back, lift=24 * up, sy=1 - .08 * back + .04 * up - .12 * slam, sx=1 + .05 * back - .03 * up + .09 * slam)
    elif a == "hit":
        k = math.sin(pi * cl(u * 1.15))
        p["root"] = (0, .06 * k, 0, 0, -.16 * k, 0)
        p["stack"] = [(.0, .05 * k * j, .02 * k, .2 * k * (1 if j % 2 else -1), -.08 * k, 0) for j in range(1, len(m.stones))]
        p["float"] = {s: (s * .12 * k, .15 * k, .10 * k * s, 1.5 * k * s) for s in (-1, 1)}
        p["eyes"], p["mouth"] = "hurt", "open"
        p["glow"] = 1 - .7 * k
        X["along"], X["tilt"] = -8 * k, -5 * k
    elif a == "dodge":
        k = math.sin(pi * u)
        p["root"] = (0, .10 * k, 0, 0, -.12 * k, 0)
        p["stack"] = stack(m, lean=-.05 * k)
        p["float"] = {s: (0, .10 * k, -.08 * k, 0) for s in (-1, 1)}
        X["along"] = -9 * k
        X["sy"], X["sx"] = 1 - .10 * k, 1 + .06 * k
    elif a == "ko":
        t = min(i, 6) / 6
        over = ez(cl(t / .75))
        air = math.sin(pi * cl(t / .75)) if t < .75 else 0.0
        p["eyes"] = "hurt" if i < 2 else "out"
        p["mouth"] = "open" if i < 3 else "shut"
        p["glow"] = 1 - over
        p["brow"] = {s: .6 * air for s in (-1, 1)}
        if many:  # the stack tumbles off backwards and lies in a row, smallest last
            st = []
            for j in range(1, len(m.stones)):
                hp, hj = m.stones[j - 1][1], m.stones[j][1]
                lag = ez(cl((t - .06 * j) / .70))
                arc = math.sin(pi * cl((t - .06 * j) / .70))
                st.append((0, (hp[1] + hj[1] + .05) * .66 * lag, -(2 * hp[2] + C.GAP * .5) * lag + .10 * arc, .5 * lag * (1 if j % 2 else -1), -.25 * arc, .10 * lag * (1 if j % 2 else -1)))
            p["stack"] = st
            p["root"] = (0, 0, 0, 0, -.10 * air, 0)
            p["feet"] = {s: (s * .06 * over, 0, 0, 0) for s in (-1, 1)}
        else:  # over onto its back
            th = (1.42 if tall else 1.25) * over
            p["free"] = True
            p["root"] = (0, 0, 0, 0, -th, .05 * over)
            p["feet"] = {s: (s * .03 * over, 0, 0, .5 * over) for s in (-1, 1)}
            p["float"] = {s: (-s * .25 * over, .30 * over, -.25 * over * s - .15 * over, 1.2 * over * s) for s in (-1, 1)}
        X["along"], X["lift"], X["tilt"] = (42 if many else -12) * over, 12 * air, -3 * air
    return p, X


def mirrored(p):
    q = dict(p)
    x, y, z, yaw, pitch, roll = p["root"]
    q["root"] = (-x, y, z, -yaw, pitch, -roll)
    q["stack"] = [(-dx, dy, dz, -a, b, -c) for dx, dy, dz, a, b, c in p["stack"]]
    q["feet"] = {-s: (-v[0], v[1], v[2], v[3]) for s, v in p["feet"].items()}
    q["float"] = {-s: (-v[0], v[1], v[2], -v[3]) for s, v in p["float"].items()}
    q["brow"] = {-s: v for s, v in p["brow"].items()}
    q["look"] = (-p["look"][0], p["look"][1])
    return q


def stand_move(m, i):
    """Standing and waiting: it breathes, rocks its weight, looks each way (the whole stone turns, eyes first), its
    stack sways, the floating stones drift, the runes pulse."""
    B = stand_beat(i)
    p, X = move(m, "idle", 0.0)
    u = B["u"]
    p["root"] = (0, 0, 0, .55 * B["yaw"], 0, .025 * B["shift"])
    p["stack"] = [(0, 0, 0, .25 * (B["body"] - B["yaw"]) * j, 0, .035 * math.sin(tau * u + j * 1.1) * B["wake"] + .02 * B["shift"]) for j in range(1, len(m.stones))]
    p["float"] = {s: (0, .04 * math.sin(tau * 2 * u + s), .06 * math.sin(tau * 2 * u + (0 if s > 0 else 1.8)), .5 * math.sin(tau * u)) for s in (-1, 1)}
    p["brow"] = {s: .8 * max(0.0, s * B["yaw"] * 3) + (.9 * B["flick"] if s > 0 else 0.0) for s in (-1, 1)}
    p["blink"] = 1 if B["blink"] else 0
    p["look"] = (B["look"], 0)
    p["glow"] = .8 + .2 * math.sin(tau * 2 * u)
    X["sy"], X["sx"] = 1 + .010 * B["br"], 1 - .005 * B["br"]
    return p, X


def own_move(m, a, i):
    """Critter Catch's moves drawn on the rig. Each starts from or ends on the standing pose and keeps the game's slots."""
    n = SLOTS[a]
    t = i / (n - 1)
    R, X = move(m, "idle", 0.0)
    p = dict(R)
    many = len(m.stones) > 1

    def put(c, eyes="open"):
        g = c.get
        air = g("air", 0.0)
        p["free"] = air > .05 or g("kick", 0.0) > 0
        kk, ph = g("kick", 0.0), g("ph", 0.0)
        p["feet"] = {s: (s * .05 * air + .06 * kk * math.sin(ph + s), .10 * kk * math.sin(ph + (0 if s > 0 else pi)), -.05 * air + .04 * kk * math.cos(ph + (0 if s > 0 else pi)), .5 * air + .6 * kk * math.sin(ph + s)) for s in (-1, 1)}
        p["root"] = (0, 0, 0, g("yaw", 0.0), g("rp", 0.0), g("rr", 0.0))
        p["stack"] = [(g("shim", 0.0) * (1 if j % 2 else -1), 0, g("apart", 0.0) * (.6 + .4 * j), g("tw", 0.0) * (1 if j % 2 else -1), g("lean", 0.0), g("side", 0.0) * math.sin(ph + j * 1.1)) for j in range(1, len(m.stones))]
        p["float"] = {s: (s * g("fx", 0.0), g("fy", 0.0), g("fz", 0.0) + g("fzs", 0.0) * s, g("spin", 0.0) * s) for s in (-1, 1)}
        p["brow"] = {s: g("brow", 0.0) for s in (-1, 1)}
        p.update(eyes=eyes, mouth="open" if g("mouth", 0) > .5 else "shut", look=(g("lx", 0.0), g("ly", 0.0)), blink=g("blink", 0), glow=g("glow", 1.0))
        X.update(sx=g("sx", 1.0), sy=g("sy", 1.0), tilt=g("tilt", 0.0), turn=g("turn", 0.0))
        return p, X

    if a == "spawn":  # 0-9 in the air (the game lifts and grows it), stack apart, feet tucked; 10-16 it lands with a clack and settles
        c = chan({"air": [(0, 1), (.5, .9), (.66, 0), (1, 0)], "apart": [(0, .07), (.55, .06), (.68, -.02), (.82, .015), (1, 0)], "fz": [(0, .30), (.55, .25), (.70, -.10), (.86, .04), (1, 0)],
                  "spin": [(0, 1.0), (.6, .3), (1, 0)], "brow": [(0, 1), (.6, .8), (.75, 0), (1, 0)], "rp": [(0, -.08), (.55, .04), (.70, .05), (.86, -.01), (1, 0)],
                  "sy": [(0, 1.04), (.55, 1.03), (.68, .90), (.82, 1.03), (.92, .99), (1, 1)], "sx": [(0, .975), (.55, .98), (.68, 1.07), (.82, .985), (.92, 1.005), (1, 1)],
                  "mouth": [(0, 1), (.7, 1), (.8, 0), (1, 0)], "tilt": [(0, -3), (.6, 2), (.75, 0), (1, 0)]}, t)
        return put(c, "happy" if t < .62 else "open")
    if a == "call":  # it dips, then stretches tall and calls, stack lifting, stones up, runes bright
        c = chan({"apart": [(0, 0), (.14, -.012), (.42, .05), (.70, .045), (1, 0)], "rp": [(0, 0), (.14, .05), (.42, -.12), (.56, -.09), (.70, -.12), (1, 0)], "fz": [(0, 0), (.42, .40), (.7, .36), (1, 0)],
                  "brow": [(0, 0), (.42, 1), (.7, .9), (1, 0)], "sy": [(0, 1), (.14, .96), (.42, 1.05), (.7, 1.04), (1, 1)], "sx": [(0, 1), (.14, 1.025), (.42, .97), (.7, .975), (1, 1)],
                  "mouth": [(0, 0), (.22, 0), (.3, 1), (.76, 1), (.84, 0), (1, 0)]}, t)
        return put(c, "happy" if .3 <= t <= .8 else "open")
    if a == "alarm":  # 0-3 a start; 4-7 it stares up at the Basket, trembling (a loop)
        k = ez(cl(i / 3))
        over = math.sin(pi * cl(i / 3)) * .5
        sh = math.sin(tau * (i - 4) / 4) if i >= 4 else 0.0
        return put(dict(rp=-.10 * k, apart=.03 * over, shim=.012 * sh, rr=.012 * sh, fz=.10 * k, fzs=.03 * sh, fy=.10 * k, brow=1.0 * k, sy=1 + .05 * over, sx=1 - .025 * over,
                        tilt=-3 * k - 2 * over + .8 * sh, ly=.5 * k, mouth=1.0 * (k > .3), glow=.6 + .4 * abs(sh)))
    if a == "flail":  # pulled up in the light: feet paddle, the stack swings loose, stones whirl (a loop)
        f = tau * i / n
        return put(dict(air=.6, kick=1.0, ph=f, apart=.05, side=.12, shim=.03 * math.sin(f), rr=.10 * math.sin(f), rp=-.06, fz=.15, fzs=.12 * math.sin(f), fy=.10 * math.cos(f), spin=f,
                        brow=1, tilt=5 * math.sin(f + .4), mouth=1, glow=.5 + .5 * math.sin(f)), "hurt")
    if a == "burst":  # out of the broken Basket: flung up and apart, a landing, a shake that rattles it, and it stands
        shake = math.sin(tau * 2 * (t - .46) / .36) * math.sin(pi * (t - .46) / .36) if .46 < t < .82 else 0.0
        c = chan({"air": [(0, .6), (.12, 1.0), (.28, .8), (.40, 0), (1, 0)], "apart": [(0, .04), (.12, .08), (.28, .06), (.40, -.02), (.52, .01), (1, 0)], "fz": [(0, .2), (.14, .5), (.4, -.1), (.55, .05), (1, 0)],
                  "fx": [(0, .1), (.14, .25), (.4, 0), (1, 0)], "rp": [(0, -.05), (.14, -.12), (.40, .06), (.52, 0), (1, 0)], "brow": [(0, 1), (.3, 1), (.42, 0), (1, 0)],
                  "sy": [(0, .95), (.12, 1.06), (.28, 1.03), (.40, .90), (.52, 1.02), (.62, 1), (1, 1)], "sx": [(0, 1.03), (.12, .965), (.28, .98), (.40, 1.07), (.52, .99), (.62, 1), (1, 1)],
                  "mouth": [(0, 1), (.3, 1), (.36, 0), (1, 0)]}, t)
        c.update(yaw=.22 * shake, tw=.30 * shake, shim=.03 * shake, rr=.05 * shake, spin=1.2 * shake, tilt=2.5 * shake, blink=1 if abs(shake) > .25 else 0)
        return put(c, "happy" if t < .3 else "open")
    # look: 0-7 a glance each way; 8-14 it turns to bolt, ending exactly in the run's first picture, mirrored (facing screen-left)
    if i <= 7:
        g = keyed([(0, 0), (.30, .40), (.62, -.34), (1, 0)], i / 7)
        return put(dict(yaw=.8 * g, tw=-.2 * g, lx=cl(g * 2.2, -1, 1), brow=.5 * abs(g), rr=.03 * g))
    w = ez((i - 7) / 7)
    Pr, Xr = move(m, "run", 0)
    Pr = mirrored(Pr)
    p2, X2 = mix(dict(R, free=False), Pr, w), mix(X, Xr, w)
    p2["free"] = w > .5
    p2["look"] = (-.6 * math.sin(pi * w) + Pr["look"][0] * w, 0)
    X2["turn"] = TURNED * w
    return p2, X2


def stage_move(m, a, i, P):
    return played(move, 6.0)(m, a, i)


STAGE = None
OWN = bool(os.environ.get("OWN"))


def shape(m, a, i):
    p, X = stand_move(m, i) if a == "stand" else own_move(m, a, i) if (a in SLOTS and (STAGE or OWN)) else played(move, 6.0)(m, a, i)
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
    from stage import Stage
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
    st = Stage(m, res=(W, H), ss=int(E("SS", "1")), samples=int(E("S", "12")), fur=m.K["fur"], grain=tuple(m.K["grain"]), shadow=False)
    st.camera((0, 0, 1.22), (0, -10, 2.35), W / PX)
    t0 = time.time()
    for a, i in jobs:
        V, A = shape(m, a, i)
        st.shot(V, A, f"{out}/{kind}-{a}-{i:02d}.png", bg=E("BG") or None)
        print(a, i, round(time.time() - t0), flush=True)


if __name__ == "__main__":
    main()
