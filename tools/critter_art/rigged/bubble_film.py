"""bubble_film.py <kind> <out dir> [move[/i...],...]: the 13 Chat Walkers moves for Bubblit, Bubblefin and Cloudbreach
(bubble.py), and with POSES=<stage_poses.json> PX=165 Critter Catch's moves and standing loop (own_film.py does the
shared part).
Bubblit and Cloudbreach fly: they are in the air in every picture, standing included (user 2026-12-25), swimming
through it with their tails as a fish and a whale do. Bubblit's bubble drifts with it and pops when it is knocked out;
Cloudbreach's raincloud follows underneath. Bubblefin walks on its two fin feet, tail out behind for balance.
The attack is a tail slap (a quick spin) for the two fish and a breach for the whale: up, over and down."""
import math, os, sys
sys.path.insert(0, "/tmp/jk")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bubble as C
import own_film as OF
from own_film import keyed, ez, cl, N, SIDE, SLOTS, stand_beat

tau, pi = math.tau, math.pi
TOP = 2.74
Z6 = (0, 0, 0, 0, 0, 0)


def base(m, a="idle"):
    return {"root": Z6, "tail": (0, 0), "fluke": (0, 0), "fins": {s: (0, 0) for s in (-1, 1)}, "dorsal": 0.0, "spout": 0.0, "legs": {s: (0, 0) for s in (-1, 1)},
            "cloud": (0, 0, 0, 0), "bubble": (0, 0, 0, 1, 1), "ground": m.K["legs"], "eyes": "open", "mouth": "shut", "blink": 0, "look": (.25, 0) if a in SIDE else (0, 0)}


def swim(m, p, ph, amt, flap=.35):
    """One beat of the tail: a fish sweeps it side to side, the whale up and down; the body answers a little."""
    w, w2 = math.sin(ph), math.sin(ph - .9)
    if m.K["whale"]:
        p["tail"], p["fluke"] = (0, .45 * amt * w), (0, .55 * amt * w2)
    else:
        p["tail"], p["fluke"] = (.55 * amt * w, 0), (.60 * amt * w2, 0)
    p["fins"] = {s: (flap * (.5 + .5 * math.sin(ph + (0 if m.K["whale"] else s * 1.2))), .15 * amt * w2) for s in (-1, 1)}
    return w


def move(m, a, i):
    n = N[a]
    u = i / n
    K = m.K
    whale, walker = K["whale"], K["legs"]
    X = dict(sx=1.0, sy=1.0, tilt=0.0, lift=0.0, along=0.0, turn=0.0)
    p = base(m, a)
    rt = lambda x=0.0, y=0.0, z=0.0, yaw=0.0, pitch=0.0, roll=0.0: (x, y, z, yaw, pitch, roll)
    if a == "idle":
        w = swim(m, p, tau * u, .35)
        bob = math.sin(tau * u)
        p["root"] = rt(z=0 if walker else .035 * bob, yaw=(0 if whale else -.06 * w), pitch=.03 * bob if whale else 0)
        p["bubble"] = (0, 0, .015 * math.sin(tau * u - 1.0), 1 + .012 * bob, 1)
        p["cloud"] = (0, 0, 0, .04 * math.sin(tau * u - 1.2))
        p["spout"] = .10 * bob
        p["blink"] = 1 if 11.5 <= i < 13.5 else 0
        p["look"] = (.3 * math.sin(tau * u), 0)
        X["sy"], X["sx"] = 1 + .012 * bob, 1 - .006 * bob
    elif a == "walk":
        w = swim(m, p, tau * u, .55 if walker else .9)
        if walker:
            p["legs"] = {s: (.55 * math.sin(tau * u + (0 if s > 0 else pi)), .9 * max(0.0, math.cos(tau * u + (0 if s > 0 else pi)))) for s in (-1, 1)}
            p["root"] = rt(yaw=-.10 * w, pitch=.05, roll=.07 * math.sin(tau * u))
            X["lift"] = 1.5 * abs(math.sin(tau * u))
        else:
            p["root"] = rt(z=.04 * math.sin(tau * 2 * u), yaw=0 if whale else -.14 * w, pitch=(.07 * math.sin(tau * u - .6)) if whale else .03)
            p["bubble"] = (0, 0, .02 * math.sin(tau * 2 * u - 1), 1, 1)
            p["cloud"] = (0, .05, 0, .05 * math.sin(tau * 2 * u))
    elif a == "run":
        w = swim(m, p, tau * 2 * u, 1.0 if walker else 1.35, flap=.6)
        p["mouth"] = "open"
        if walker:
            p["legs"] = {s: (.85 * math.sin(tau * 2 * u + (0 if s > 0 else pi)), 1.3 * max(0.0, math.cos(tau * 2 * u + (0 if s > 0 else pi)))) for s in (-1, 1)}
            p["root"] = rt(yaw=-.12 * w, pitch=.16, roll=.08 * math.sin(tau * 2 * u))
            X["lift"] = 5 * abs(math.sin(tau * 2 * u))
        else:
            p["root"] = rt(z=.03 * math.sin(tau * 2 * u), yaw=0 if whale else -.20 * w, pitch=.12 + (.10 * math.sin(tau * 2 * u - .6) if whale else 0))
            p["bubble"] = (0, .05, .02 * math.sin(tau * 2 * u - 1), 1, 1)
            p["bubble"] = (0, .05, 0, 1, 1)
            p["cloud"] = (0, .16, 0, .10 + .04 * math.sin(tau * 2 * u))
            X["sx"], X["sy"] = 1.0, 1.0
    elif a == "jump":
        cr = keyed([(0, 0), (.22, 1), (.34, 0), (.72, 0), (.84, .8), (1, 0)], u)
        air = cl((u - .26) / .50)
        hgt = math.sin(pi * air) if 0 < air < 1 else 0.0
        swim(m, p, tau * 3 * u, .8 * hgt, flap=.9 * hgt + .1)
        p["root"] = rt(z=0 if walker else -.05 * cr, pitch=-.22 * hgt + .10 * cr)
        p["legs"] = {s: (.4 * hgt, .9 * hgt) for s in (-1, 1)}
        p["cloud"] = (0, 0, 0, .18 * cr - .05 * hgt)
        p["bubble"] = (0, 0, 0, 1 + .04 * hgt - .03 * cr, 1)
        p["eyes"] = "happy" if hgt > .5 else "open"
        p["mouth"] = "open" if hgt > .2 else "shut"
        X["lift"] = 58 * hgt
        X["sy"], X["sx"] = 1 - .09 * cr + .05 * hgt, 1 + .06 * cr - .03 * hgt
    elif a == "wave":
        up = keyed([(0, 0), (.18, 1), (.82, 1), (1, 0)], u)
        wv = math.sin(tau * 3 * u)
        s = -1
        swim(m, p, tau * u, .3)
        p["root"] = rt(roll=-s * .22 * up, yaw=.10 * up)
        p["fins"][s] = ((1.25 + .45 * wv) * up, .35 * wv * up)
        p["spout"] = .2 * wv * up
        p["eyes"] = "happy" if .30 < u < .80 else "open"
        p["mouth"] = "open" if .2 < u < .84 else "shut"
        if i in (1, 15):
            p["blink"] = 1
    elif a == "cheer":
        hop = max(0.0, math.sin(tau * 2 * u))
        beat = math.sin(tau * 4 * u)
        swim(m, p, tau * 4 * u, 1.0, flap=0)
        p["fins"] = {s: (1.0 + .4 * beat * s, .2) for s in (-1, 1)}
        p["root"] = rt(pitch=-.18 * hop, roll=.10 * beat)
        p["legs"] = {s: (.2 * hop, .7 * hop) for s in (-1, 1)}
        p["cloud"] = (0, 0, 0, -.06 * hop)
        p["spout"] = .25 * beat
        p["bubble"] = (0, 0, 0, 1 + .03 * hop, 1)
        p["eyes"], p["mouth"] = "happy", "open"
        X["lift"] = 13 * hop
    elif a == "dance":
        beat = math.sin(tau * 4 * u)
        bob = abs(math.sin(tau * 2 * u))
        if i >= 16:
            X["turn"] = min(1.0, (i - 16 + .5) / 15) * tau
        swim(m, p, tau * 4 * u, 1.1, flap=0)
        p["fins"] = {s: (.6 + .6 * beat * s, .2 * beat) for s in (-1, 1)}
        p["root"] = rt(x=.04 * beat, yaw=.14 * beat, roll=.16 * beat)
        p["legs"] = {s: (0, .8 * max(0.0, beat * s)) for s in (-1, 1)}
        p["cloud"] = (.03 * beat, 0, 0, .06 * bob)
        p["bubble"] = (-.01 * beat, 0, 0, 1, 1)
        p["eyes"], p["mouth"] = "happy", "open"
        X["lift"] = 5 * bob
    elif a == "sleep":
        k = ez(cl(u / .25))
        br = math.sin(tau * 2 * u)
        p["eyes"] = "shut" if i >= 2 else "half"
        p["tail"], p["fluke"] = ((.35 * k, 0), (.4 * k, 0)) if not whale else ((0, -.15 * k), (0, -.2 * k))
        p["fins"] = {s: (-.25 * k, 0) for s in (-1, 1)}
        if walker:  # it sits down on its tail, feet out in front
            p["legs"] = {s: (-1.2 * k, 0) for s in (-1, 1)}
            p["root"] = rt(pitch=-.30 * k, roll=.05 * k)
        elif whale:  # it settles into its cloud as into a bed
            # (user 2026-12-25: flyers sleep resting on the floor) it comes down and lies on the floor, the cloud a flat pillow around it
            p["root"] = rt(z=-(K["cz"] - K["h"][2] * .97) * k + .010 * br * k, roll=.06 * k)
            p["cloud"] = (0, .10 * k, 0, .55 * k + .02 * br * k)
        else:  # its bubble comes to rest on the floor and it sinks to the bottom of it, asleep
            down = (K["cz"] - K["h"][2] - .04) * k
            p["root"] = rt(z=-down + .008 * br * k, pitch=.10 * k, roll=.10 * k)
            p["bubble"] = (0, 0, down - (K["cz"] + K["bubble"][2] - K["bubble"][3]) * k, 1, 1)
        X["sy"], X["sx"] = 1 + .018 * br * k, 1 - .009 * br * k
    elif a == "guard":
        rock = math.sin(tau * u)
        swim(m, p, tau * u, .15, flap=0)
        p["fins"] = {s: (.25, 1.05 + .04 * rock) for s in (-1, 1)}  # both fins swept forward across its face
        p["root"] = rt(y=.05, pitch=-.10 + .012 * rock)
        p["cloud"] = (0, -.10, 0, -.04)
        p["bubble"] = (0, -.02, 0, 1.03, 1)
        X["sy"], X["sx"] = .97, 1.02
    elif a == "punch":
        back = keyed([(0, 0), (.20, 1), (.30, 0), (1, 0)], u)
        go = keyed([(0, 0), (.22, 0), (.48, 1), (.66, 1), (1, 0)], u)
        hit = math.exp(-((u - .50) / .07) ** 2)
        p["mouth"] = "open" if go > .3 and u < .8 else "shut"
        if whale:  # the breach: up and over, and down belly first
            up = keyed([(0, 0), (.20, 0), (.38, 1), (.52, 0), (1, 0)], u)
            p["root"] = rt(pitch=.20 * back - .55 * up + .30 * hit)
            p["tail"], p["fluke"] = (0, -.5 * up + .4 * hit), (0, -.5 * up + .5 * hit)
            p["fins"] = {s: (.9 * up, .2) for s in (-1, 1)}
            p["cloud"] = (0, -.10 * go, 0, .22 * hit - .05 * up)
            X.update(along=17 * go - 5 * back, lift=26 * up - 9 * hit, sy=1 - .06 * back + .04 * up - .10 * hit, sx=1 + .04 * back - .03 * up + .08 * hit)
        else:  # the tail slap: a quick spin that brings the tail round in front
            spin = ez(cl((u - .22) / .34))
            p["root"] = rt(yaw=-.5 * back + tau * spin, roll=.25 * math.sin(pi * spin), pitch=.08 * back)
            p["tail"], p["fluke"] = (-.7 * back + .9 * math.sin(pi * spin), 0), (-.6 * back + 1.0 * math.sin(pi * spin), 0)
            p["fins"] = {s: (.7 * math.sin(pi * spin), 0) for s in (-1, 1)}
            p["legs"] = {s: (.3 * math.sin(pi * spin) * s, .5 * math.sin(pi * spin)) for s in (-1, 1)}
            p["bubble"] = (0, 0, 0, 1 + .05 * hit, 1)
            X.update(along=17 * go - 5 * back, lift=8 * math.sin(pi * spin), sy=1 - .05 * back, sx=1 + .03 * back)
    elif a == "hit":
        k = math.sin(pi * cl(u * 1.15))
        p["root"] = rt(y=.06 * k, pitch=-.28 * k, roll=.10 * k)
        p["tail"], p["fluke"] = (.3 * k, .3 * k), (.3 * k, .3 * k)
        p["fins"] = {s: (1.0 * k, -.3 * k) for s in (-1, 1)}
        p["cloud"] = (0, .08 * k, 0, .05 * k)
        p["bubble"] = (.02 * math.sin(tau * 3 * u) * k, 0, 0, 1 + .05 * math.sin(tau * 3 * u) * k, 1)
        p["eyes"], p["mouth"] = "hurt", "open"
        X["along"], X["tilt"] = -8 * k, -5 * k
    elif a == "dodge":
        k = math.sin(pi * u)
        p["root"] = rt(y=.10 * k, z=0 if walker else -.10 * k, pitch=-.14 * k, yaw=.25 * k)
        p["tail"], p["fluke"] = (-.5 * k, 0), (-.5 * k, 0)
        p["fins"] = {s: (.5 * k, .3 * k) for s in (-1, 1)}
        p["cloud"] = (0, .10 * k, 0, .08 * k)
        X["along"] = -9 * k
        X["sy"], X["sx"] = 1 - .07 * k, 1 + .04 * k
    elif a == "ko":
        t = min(i, 6) / 6
        over = ez(cl(t / .75))
        air = math.sin(pi * cl(t / .75)) if t < .75 else 0.0
        p["eyes"] = "hurt" if i < 2 else "out"
        p["mouth"] = "open" if i < 3 else "shut"
        p["tail"], p["fluke"] = (.25 * over, -.25 * over), (.3 * over, -.3 * over)
        p["fins"] = {s: (.5 * over, 0) for s in (-1, 1)}
        hx, hy, hz = K["h"]
        if whale:  # it drops onto its cloud, which gives way under it, and lies belly up
            # (user 2026-12-25: a knocked-out flyer falls to the floor) it drops through its cloud, which is blown flat behind it
            p["root"] = rt(z=-(K["cz"] - hz * .95) * over + .10 * air, roll=2.75 * over, pitch=-.08 * over)
            p["cloud"] = (0, .40 * over, 0, .80 * over)
            p["spout"] = -1.5 * over  # folded flat, or it would poke through the floor
        elif walker:  # the helmet pops and it topples onto its side
            p["ground"] = True
            p["root"] = rt(roll=1.40 * over, pitch=-.10 * over)
            p["legs"] = {s: (.4 * over * s, 0) for s in (-1, 1)}
            p["bubble"] = (0, 0, 0, 1 + .25 * cl(t * 5), cl(1 - t * 5))
        else:  # the bubble pops and it drops to the ground on its side
            p["root"] = rt(z=-(K["cz"] - hx * .92) * ez(cl((t - .12) / .60)) + .05 * air, roll=1.45 * over)
            p["bubble"] = (0, 0, 0, 1 + .22 * cl(t * 5), cl(1 - t * 5))
        X["along"], X["lift"], X["tilt"] = -8 * over, 6 * air, -2 * air
    return p, X


def mirrored(p):
    q = dict(p)
    x, y, z, yaw, pitch, roll = p["root"]
    q["root"] = (-x, y, z, -yaw, pitch, -roll)
    q["tail"], q["fluke"] = (-p["tail"][0], p["tail"][1]), (-p["fluke"][0], p["fluke"][1])
    q["fins"] = {-s: v for s, v in p["fins"].items()}
    q["legs"] = {-s: v for s, v in p["legs"].items()}
    q["dorsal"], q["spout"] = -p["dorsal"], -p["spout"]
    q["cloud"] = (-p["cloud"][0],) + tuple(p["cloud"][1:])
    q["bubble"] = (-p["bubble"][0],) + tuple(p["bubble"][1:])
    q["look"] = (-p["look"][0], p["look"][1])
    return q


def stand_move(m, i):
    """Waiting: it hangs in the air (or stands, Bubblefin), tail and fins idling; it looks each way, the body turning
    after the eyes; the bubble breathes, the cloud drifts."""
    B = stand_beat(i)
    p, X = move(m, "idle", 0.0)
    u = B["u"]
    walker, whale = m.K["legs"], m.K["whale"]
    swim(m, p, tau * 3 * u, .30 + .15 * B["wake"], flap=.30 + .5 * B["flick"])
    p["root"] = (0, 0, 0 if walker else .035 * math.sin(tau * 3 * u), .55 * B["yaw"], .02 * B["br"] if whale else 0, .03 * B["shift"])
    p["bubble"] = (0, 0, .015 * math.sin(tau * 3 * u - 1.0), 1 + .010 * B["br"], 1)
    p["cloud"] = (.02 * B["shift"], 0, 0, .04 * math.sin(tau * 3 * u - 1.2))
    p["spout"] = .15 * B["flick"]
    p["blink"] = 1 if B["blink"] else 0
    p["look"] = (B["look"], 0)
    X["sy"], X["sx"] = 1 + .010 * B["br"], 1 - .005 * B["br"]
    return p, X


def put(m, p, c, eyes):
    """Critter Catch's channels laid on the pose: air (off its feet), kick/ph (paddling), apart and fz (stretching up),
    shim (a shake), yaw/rp/rr (turns), brow (fins up), spin."""
    g = c.get
    air, kk, ph = g("air", 0.0), g("kick", 0.0), g("ph", 0.0)
    walker, whale = m.K["legs"], m.K["whale"]
    up = g("brow", 0.0)
    p["root"] = (g("shim", 0.0) * 1.5, 0, (0 if walker else .03 * air + .6 * g("apart", 0.0)), g("yaw", 0.0), g("rp", 0.0) * 1.2, g("rr", 0.0) + g("side", 0.0) * math.sin(ph))
    tw = g("tw", 0.0) + .7 * kk * math.sin(ph) + 6 * g("shim", 0.0)
    p["tail"], p["fluke"] = ((0, tw) if whale else (tw, 0)), ((0, tw * 1.1) if whale else (tw * 1.1, 0))
    p["fins"] = {s: (.9 * up + .5 * air + .5 * kk * math.sin(ph + s), .2 * g("lean", 0.0)) for s in (-1, 1)}
    p["legs"] = {s: (.6 * kk * math.sin(ph + (0 if s > 0 else pi)) + .3 * air, .8 * air + .4 * kk * max(0.0, math.cos(ph + (0 if s > 0 else pi)))) for s in (-1, 1)}
    p["cloud"] = (0, g("fy", 0.0) * .3, 0, -.8 * g("apart", 0.0) + .05 * kk * math.sin(ph))
    p["bubble"] = (0, 0, .2 * g("apart", 0.0), 1 + .5 * g("apart", 0.0), 1)
    p["spout"] = .3 * g("spin", 0.0) * 0 + .2 * up
    p.update(eyes=eyes, mouth="open" if g("mouth", 0) > .5 else "shut", look=(g("lx", 0.0), g("ly", 0.0)), blink=g("blink", 0))


F = sys.modules[__name__]
shape = lambda m, a, i: OF.shape(F, m, a, i)

if __name__ == "__main__":
    OF.main(F)
