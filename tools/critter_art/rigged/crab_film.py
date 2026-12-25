"""crab_film.py <kind> <out dir> [move[/i...],...]: the 13 Chat Walkers moves for Dewclaw, Shellskip and Beaconclaw
(crab.py), and with POSES=<stage_poses.json> PX=165 Critter Catch's moves and standing loop (own_film.py does the
shared part).
They move as crabs do: they scuttle SIDEWAYS (in walk and run the body is turned to face us while it travels, legs
rippling one after the other, claws held up), they wave with a claw (Beaconclaw with both, as its journal page says),
guard with both claws crossed in front of the face, and attack with a pinch: the claw drawn back and open, then
jabbed forward and snapped shut. Knocked out, a crab tips over backwards onto its home and lies legs up."""
import math, os, sys
sys.path.insert(0, "/tmp/jk")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import crab as C
import own_film as OF
from own_film import keyed, ez, cl, N, SIDE, SLOTS, stand_beat

tau, pi = math.tau, math.pi
TOP = 2.74
Z6 = (0, 0, 0, 0, 0, 0)
FACE = float(os.environ.get("FACE", "-.72"))  # in a side move, how far the body is turned back towards us: it travels sideways
def legs(m):
    return [(s, k) for s in (-1, 1) for k in range(m.K["legs"] // 2)]


def base(m, a="idle"):
    return {"root": Z6, "shell": (0, 0, 0), "claws": {s: (0, 0, 0) for s in (-1, 1)}, "legs": {q: (0, 0) for q in legs(m)}, "ground": True, "lamp": 1.0,
            "eyes": "open", "mouth": "shut", "blink": 0, "look": (0, 0)}


def scuttle(p, ph, amt, lift=.5):
    """The four legs ripple: each side's two legs step in turn, the leading side pulling, the trailing side pushing."""
    for s, k in list(p["legs"]):
        f = ph + k * pi * .75 + (0 if s > 0 else pi / 2)
        p["legs"][(s, k)] = (-s * .30 * amt * math.sin(f) * 0 + .22 * amt * math.sin(f) * (1 if k % 2 == 0 else -1), lift * amt * max(0.0, math.cos(f)))


def move(m, a, i):
    n = N[a]
    u = i / n
    K = m.K
    both = K["home"] == "tower"
    X = dict(sx=1.0, sy=1.0, tilt=0.0, lift=0.0, along=0.0, turn=0.0)
    p = base(m, a)
    rt = lambda x=0.0, y=0.0, z=0.0, yaw=0.0, pitch=0.0, roll=0.0: (x, y, z, yaw, pitch, roll)
    side = FACE if a in SIDE else 0.0
    if a == "idle":
        br = math.sin(tau * u)
        p["root"] = rt(yaw=.04 * br, roll=.015 * br)
        p["shell"] = (0, .02 * br, .025 * math.sin(tau * u - 1))
        p["claws"] = {s: (.08 + .05 * math.sin(tau * u + s), .05 * br, .5 + .5 * math.sin(tau * 2 * u + s)) for s in (-1, 1)}
        p["blink"] = 1 if 11.5 <= i < 13.5 else 0
        p["look"] = (.3 * math.sin(tau * u), 0)
        p["lamp"] = .7 + .3 * br
        X["sy"], X["sx"] = 1 + .014 * br, 1 - .007 * br
    elif a == "walk":
        scuttle(p, tau * 2 * u, 1.0)
        p["root"] = rt(yaw=side, roll=.05 * math.sin(tau * 2 * u), pitch=.02)
        p["shell"] = (0, 0, -.05 * math.sin(tau * 2 * u - .8))
        p["claws"] = {s: (.25 + .08 * math.sin(tau * 2 * u + s), .10, .3) for s in (-1, 1)}
        p["look"] = (.45, 0)
        X["lift"] = 1.5 * abs(math.sin(tau * 2 * u))
    elif a == "run":
        scuttle(p, tau * 3 * u, 1.5, lift=.6)
        p["root"] = rt(yaw=side, roll=.09 * math.sin(tau * 3 * u) - .06, pitch=.03)
        p["shell"] = (0, 0, -.09 * math.sin(tau * 3 * u - .8) + .08)
        p["claws"] = {s: (.75 + .15 * math.sin(tau * 3 * u + s * 1.5), .25, .5 + .5 * math.sin(tau * 3 * u)) for s in (-1, 1)}
        p["look"] = (.6, 0)
        p["mouth"] = "open"
        X["lift"] = 4 * abs(math.sin(tau * 3 * u))
    elif a == "jump":
        cr = keyed([(0, 0), (.22, 1), (.34, 0), (.72, 0), (.84, .8), (1, 0)], u)
        air = cl((u - .26) / .50)
        hgt = math.sin(pi * air) if 0 < air < 1 else 0.0
        p["legs"] = {q: (0, .9 * hgt - .25 * cr) for q in legs(m)}
        p["root"] = rt(z=-.03 * cr)
        p["claws"] = {s: (1.2 * hgt - .2 * cr, .3 * hgt, hgt) for s in (-1, 1)}
        p["shell"] = (0, -.10 * hgt + .08 * cr, 0)
        p["eyes"] = "happy" if hgt > .5 else "open"
        p["mouth"] = "open" if hgt > .2 else "shut"
        X["lift"] = 58 * hgt
        X["sy"], X["sx"] = 1 - .10 * cr + .04 * hgt, 1 + .07 * cr - .03 * hgt
    elif a == "wave":
        up = keyed([(0, 0), (.18, 1), (.82, 1), (1, 0)], u)
        wv = math.sin(tau * 3 * u)
        for s in ((-1, 1) if both else (-1,)):
            p["claws"][s] = ((1.35 + .10 * wv * s) * up, (.45 + .35 * wv * s) * up, (.5 + .5 * wv) * up)
        p["root"] = rt(roll=0 if both else .10 * up, pitch=-.06 * up)
        p["shell"] = (0, 0, .05 * wv * up)
        p["eyes"] = "happy" if .30 < u < .80 else "open"
        p["mouth"] = "open" if .2 < u < .84 else "shut"
        p["lamp"] = .6 + .4 * abs(wv)
        if i in (1, 15):
            p["blink"] = 1
    elif a == "cheer":
        hop = max(0.0, math.sin(tau * 2 * u))
        beat = math.sin(tau * 4 * u)
        p["legs"] = {q: (0, .6 * hop) for q in legs(m)}
        p["claws"] = {s: (1.35 + .15 * beat * s, .35, .5 + .5 * beat) for s in (-1, 1)}
        p["root"] = rt(roll=.07 * beat, pitch=-.08)
        p["shell"] = (0, -.06 * hop, .06 * beat)
        p["eyes"], p["mouth"] = "happy", "open"
        p["lamp"] = .5 + .5 * abs(beat)
        X["lift"] = 12 * hop
    elif a == "dance":
        beat = math.sin(tau * 4 * u)
        bob = abs(math.sin(tau * 2 * u))
        if i >= 16:
            X["turn"] = min(1.0, (i - 16 + .5) / 15) * tau
        scuttle(p, tau * 4 * u, .8)
        p["root"] = rt(x=.05 * beat, yaw=.10 * beat, roll=.10 * beat)
        p["claws"] = {s: (.7 + .6 * beat * s, .3, .5 + .5 * beat * s) for s in (-1, 1)}
        p["shell"] = (.10 * beat, 0, -.08 * beat)
        p["eyes"], p["mouth"] = "happy", "open"
        p["lamp"] = .5 + .5 * abs(beat)
        X["lift"] = 4 * bob
        X["sy"], X["sx"] = 1 - .05 * bob + .025, 1 + .03 * bob - .015
    elif a == "sleep":
        k = ez(cl(u / .25))
        br = math.sin(tau * 2 * u)
        p["legs"] = {q: (0, .85 * k) for q in legs(m)}  # legs folded: it rests on its belly
        p["claws"] = {s: (-.15 * k, -.75 * k, 0) for s in (-1, 1)}  # claws tucked under its chin
        p["shell"] = (0, .10 * k + .015 * br * k, .04 * k)
        p["eyes"] = "shut" if i >= 2 else "half"
        p["lamp"] = 1 - .9 * k
        X["sy"], X["sx"] = 1 + .020 * br * k, 1 - .010 * br * k
    elif a == "guard":
        rock = math.sin(tau * u)
        p["legs"] = {q: (0, .25) for q in legs(m)}
        p["claws"] = {s: (.55 + .02 * rock, -.80, 0) for s in (-1, 1)}  # both claws crossed in front of its face
        p["root"] = rt(pitch=.06 + .01 * rock)
        p["shell"] = (0, .16, 0)  # its home tipped forward over its head
        X["sy"], X["sx"] = .97, 1.02
    elif a == "punch":
        back = keyed([(0, 0), (.20, 1), (.30, 0), (1, 0)], u)
        go = keyed([(0, 0), (.22, 0), (.48, 1), (.66, 1), (1, 0)], u)
        snap = cl((u - .44) / .06)
        s = -1  # the claw on the camera's side of the lunge
        p["claws"][s] = (.35 * back + .25 * go, .55 * back - .45 * go, 1.0 * (back > .1 or go > 0) * (1 - snap))
        p["claws"][-s] = (.30 * go, .10, .3)
        p["root"] = rt(yaw=-s * (.30 * back - .25 * go), pitch=-.06 * back + .10 * go, roll=.04 * go)
        p["shell"] = (0, -.08 * back + .10 * go, 0)
        scuttle(p, tau * 3 * u, .5 * (go > 0 and u < .7))
        p["mouth"] = "open" if .3 < u < .7 else "shut"
        X.update(along=18 * go - 6 * back, sy=1 - .05 * back + .02 * go, sx=1 + .03 * back - .01 * go)
    elif a == "hit":
        k = math.sin(pi * cl(u * 1.15))
        p["root"] = rt(y=.05 * k, pitch=-.22 * k)
        p["claws"] = {s: (1.0 * k, .5 * k, k) for s in (-1, 1)}
        p["legs"] = {(s, kq): (0, .4 * k * (kq == 0)) for s, kq in legs(m)}
        p["shell"] = (.10 * k, -.15 * k, .08 * k)
        p["eyes"], p["mouth"] = "hurt", "open"
        p["lamp"] = 1 - .7 * k
        X["along"], X["tilt"] = -8 * k, -4 * k
    elif a == "dodge":
        k = math.sin(pi * u)
        scuttle(p, tau * 2 * u, .8 * k)
        p["root"] = rt(y=.10 * k, pitch=.05 * k, yaw=.2 * k)
        p["claws"] = {s: (.4 * k, -.3 * k, 0) for s in (-1, 1)}
        p["shell"] = (0, .12 * k, 0)
        X["along"] = -10 * k
        X["sy"], X["sx"] = 1 - .08 * k, 1 + .05 * k
    elif a == "ko":
        t = min(i, 6) / 6
        over = ez(cl(t / .75))
        air = math.sin(pi * cl(t / .75)) if t < .75 else 0.0
        p["eyes"] = "hurt" if i < 2 else "out"
        p["mouth"] = "open" if i < 3 else "shut"
        p["root"] = rt(pitch=-1.42 * over, roll=.10 * over)
        p["legs"] = {(s, k): (.2 * over * (1 if k == 0 else -1), .35 * over + .25 * air) for s, k in legs(m)}
        p["claws"] = {s: (.9 * over, .35 * over, .6 * over) for s in (-1, 1)}
        p["shell"] = (0, .08 * air, .05 * over)
        p["lamp"] = 1 - over
        X["along"], X["lift"], X["tilt"] = -10 * over, 10 * air, -2 * air
    if a in ("wave", "cheer", "jump", "hit", "ko", "dance"):  # in crab.pose a positive raise turns the claw DOWN (found by Lupine): these go up
        p["claws"] = {s: (-r, sw, op) for s, (r, sw, op) in p["claws"].items()}
    return p, X


def mirrored(p):
    q = dict(p)
    x, y, z, yaw, pitch, roll = p["root"]
    q["root"] = (-x, y, z, -yaw, pitch, -roll)
    a, b, c = p["shell"]
    q["shell"] = (-a, b, -c)
    q["claws"] = {-s: v for s, v in p["claws"].items()}
    q["legs"] = {(-s, k): v for (s, k), v in p["legs"].items()}
    q["look"] = (-p["look"][0], p["look"][1])
    return q


def stand_move(m, i):
    """Waiting: it breathes, shifts its weight from leg to leg, clicks a claw now and then, looks each way, and its
    home rocks a little on its back; Beaconclaw's lamp glows and dims."""
    B = stand_beat(i)
    p, X = move(m, "idle", 0.0)
    u = B["u"]
    p["root"] = (0, 0, 0, .50 * B["yaw"], 0, .04 * B["shift"])
    p["legs"] = {(s, k): (0, .25 * max(0.0, s * B["shift"]) * (k == 0)) for s, k in legs(m)}
    p["shell"] = (.3 * (B["body"] - B["yaw"]), .02 * B["br"], .03 * math.sin(tau * 2 * u) * B["wake"] - .03 * B["shift"])
    p["claws"] = {s: (.10 + .05 * math.sin(tau * 2 * u + s) + (.5 * B["flick"] if s > 0 else 0), .05 * B["br"], (B["flick"] if s > 0 else .3 + .3 * math.sin(tau * 3 * u))) for s in (-1, 1)}
    p["blink"] = 1 if B["blink"] else 0
    p["look"] = (B["look"], 0)
    p["lamp"] = .7 + .3 * math.sin(tau * 2 * u)
    X["sy"], X["sx"] = 1 + .010 * B["br"], 1 - .005 * B["br"]
    return p, X


def put(m, p, c, eyes):
    g = c.get
    air, kk, ph = g("air", 0.0), g("kick", 0.0), g("ph", 0.0)
    up = g("brow", 0.0)
    p["root"] = (g("shim", 0.0) * 1.5, 0, 0, g("yaw", 0.0), g("rp", 0.0), g("rr", 0.0))
    p["legs"] = {(s, k): (.25 * kk * math.sin(ph + s + k * pi), .7 * air + .35 * kk * (.5 + .5 * math.cos(ph + s + k * pi))) for s, k in legs(m)}
    # the rig lowers a claw for a positive "raise" (crab.pose), so a claw that goes UP takes a negative one
    p["claws"] = {s: (-(1.2 * up + .4 * air + .3 * kk * math.sin(ph + s)), .3 * up + .3 * kk * math.cos(ph + s), max(up, kk * (.5 + .5 * math.sin(ph * 2 + s)))) for s in (-1, 1)}
    p["shell"] = (g("tw", 0.0) + 3 * g("shim", 0.0), -1.5 * g("apart", 0.0) + g("lean", 0.0), g("side", 0.0) * math.sin(ph) + 2 * g("shim", 0.0))
    p.update(eyes=eyes, mouth="open" if g("mouth", 0) > .5 else "shut", look=(g("lx", 0.0), g("ly", 0.0)), blink=g("blink", 0), lamp=g("glow", 1.0))


F = sys.modules[__name__]
shape = lambda m, a, i: OF.shape(F, m, a, i)

if __name__ == "__main__":
    OF.main(F)
