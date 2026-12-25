"""stump_film.py <kind> <out dir> [moves]: Stumpling and Hollowlog's films. A stump is heavy and stiff: it waddles by
rocking from one root foot to the other, its twig arms and sprout swaying after it; it attacks by hopping up and
slamming its whole trunk down; knocked out, it topples over like a felled log."""
import math, os, sys
sys.path.insert(0, "/tmp/jk")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import stump as C
import solo_film as F
from solo_film import keyed, ez, cl, N, SIDE, SLOTS, stand_beat, chan, mix, plus, tau, pi, shape  # noqa: F401


def rest():
    return {"root": (0, 0, 0, 0, 0, 0), "legs": {s: (0.0, 0.0) for s in (-1, 1)}, "arms": {s: (0.0, 0.0) for s in (-1, 1)}, "sprout": (0.0, 0.0), "eyes": "open", "mouth": "shut", "look": (0, 0), "blink": 0}


def move(m, a, i):
    n = N[a]
    u = i / n
    X = dict(sx=1.0, sy=1.0, tilt=0.0, lift=0.0, along=0.0, turn=0.0)
    p = rest()
    if a in SIDE:
        p["look"] = (.25, 0)
    if a == "idle":
        b = math.sin(tau * u)
        X["sy"], X["sx"] = 1 + .015 * b, 1 - .008 * b
        p["root"] = (0, 0, 0, .05 * math.sin(tau * u), 0, .02 * math.sin(tau * u + 1))
        p["arms"] = {s: (.10 * b, .05 * math.sin(tau * u + s)) for s in (-1, 1)}
        p["sprout"] = (.25 * math.sin(tau * u), .10 * math.sin(tau * 2 * u))
        p["look"] = (.3 * math.sin(tau * u), 0)
        p["blink"] = 1 if 11.5 <= i < 13.5 else 0
    elif a in ("walk", "run"):
        k = 1.0 if a == "walk" else 1.7
        w = math.sin(tau * u)
        p["root"] = (0, 0, .02 * abs(w) * k, .10 * w * k, .05 * (k - 1) * 2, .11 * w * k)
        p["legs"] = {s: (-.40 * w * s * k, .12 * max(0.0, w * s)) for s in (-1, 1)}
        p["arms"] = {s: (.15 * k + .15 * w * s, .30 * w * s * k) for s in (-1, 1)}
        p["sprout"] = (-.35 * math.sin(tau * u - .8) * k, .15 * (k - 1) + .1)
        p["mouth"] = "open" if a == "run" else "shut"
        X["lift"] = 4 * abs(w) * (k - 1)
        X["tilt"] = 3 * (k - 1)
    elif a == "jump":
        cr = keyed([(0, 0), (.2, 1), (.3, 0), (1, 0)], u)
        up = keyed([(0, 0), (.25, 0), (.4, 1), (.7, 1), (.9, 0), (1, 0)], u)
        land = keyed([(0, 0), (.75, 0), (.86, 1), (1, 0)], u)
        p["arms"] = {s: (-.4 * cr + .9 * up, 0) for s in (-1, 1)}
        p["legs"] = {s: (0, -.10 * cr + .25 * up) for s in (-1, 1)}
        p["sprout"] = (0, -.3 * up + .4 * land)
        p["eyes"], p["mouth"] = ("happy" if up > .5 else "open"), ("open" if up > .3 else "shut")
        X["sy"], X["sx"] = 1 - .12 * cr + .06 * up - .08 * land, 1 + .07 * cr - .03 * up + .05 * land
    elif a == "wave":
        up = ez(cl(i / 4))
        w = math.sin(tau * (i - 4) / 4) if i >= 4 else 0.0
        p["arms"] = {1: (0, 0), -1: (.85 * up + .30 * w * up, .15 * up)}
        p["root"] = (0, 0, 0, 0, 0, -.05 * up + .02 * w)
        p["sprout"] = (.2 * w, 0)
        p["eyes"], p["mouth"] = ("happy" if up > .6 else "open"), ("open" if up > .6 else "shut")
    elif a == "dance":
        b = math.sin(tau * 2 * u)
        if i >= 16:
            X["turn"] = ez(cl((i - 16 + .5) / 15)) * tau
        p["root"] = (0, 0, .03 * abs(b), 0, 0, .14 * b)
        p["legs"] = {s: (0, .25 * max(0.0, b * s)) for s in (-1, 1)}
        p["arms"] = {s: (.5 + .4 * b * s, .1) for s in (-1, 1)}
        p["sprout"] = (-.4 * math.sin(tau * 2 * u - .7), 0)
        p["eyes"], p["mouth"] = "happy", "open"
        X["sy"], X["sx"] = 1 - .04 * abs(b) + .02, 1 + .03 * abs(b) - .01
    elif a == "sleep":
        k = ez(cl(i / 4))
        br = math.sin(tau * (i - 4) / 8) if i >= 4 else 0.0
        p["root"] = (0, 0, 0, 0, 0, .05 * k)
        p["arms"] = {s: (-.70 * k, 0) for s in (-1, 1)}
        p["legs"] = {s: (0, .10 * k) for s in (-1, 1)}
        p["sprout"] = (.5 * k, .5 * k + .08 * br)
        p["eyes"] = "shut" if k > .5 else "open"
        X["sy"], X["sx"] = 1 - .07 * k + .02 * br, 1 + .04 * k - .01 * br
    elif a == "guard":
        b = math.sin(tau * u)
        p["root"] = (0, 0, 0, 0, -.08 + .01 * b, 0)
        p["arms"] = {s: (.25, 1.0 + .05 * b) for s in (-1, 1)}
        p["sprout"] = (0, -.2)
        X["sy"] = 1 - .03
    elif a == "punch":
        back = keyed([(0, 0), (.22, 1), (.36, 0), (1, 0)], u)
        go = keyed([(0, 0), (.26, 0), (.46, 1), (.62, 1), (1, 0)], u)
        air = math.sin(pi * cl((u - .16) / .30))
        hit = keyed([(0, 0), (.44, 0), (.50, 1), (.66, 0), (1, 0)], u)
        p["root"] = (0, 0, 0, 0, -.30 * back + .50 * go, 0)
        p["arms"] = {s: (.9 * back - .3 * go, .5 * go) for s in (-1, 1)}
        p["legs"] = {s: (.3 * back - .3 * go, .15 * air) for s in (-1, 1)}
        p["sprout"] = (0, .5 * back - .6 * go)
        p["eyes"] = "shut" if .42 < u < .62 else "open"
        p["mouth"] = "open" if .2 < u < .7 else "shut"
        X["along"] = 18 * go - 5 * back
        X["lift"] = 14 * air
        X["sy"], X["sx"] = 1 + .05 * air - .10 * hit, 1 - .03 * air + .07 * hit
    elif a == "hit":
        k = math.sin(pi * cl(u * 1.15))
        p["root"] = (0, 0, 0, 0, -.28 * k, .06 * k)
        p["arms"] = {s: (.8 * k, -.3 * k) for s in (-1, 1)}
        p["sprout"] = (0, .6 * k)
        p["eyes"], p["mouth"] = "hurt", "open"
        X["along"], X["tilt"] = -8 * k, -3 * k
    elif a == "dodge":
        k = math.sin(pi * u)
        p["root"] = (0, 0, 0, 0, -.22 * k, 0)
        p["arms"] = {s: (.4 * k, .3 * k) for s in (-1, 1)}
        p["sprout"] = (0, .4 * k)
        X["along"] = -10 * k
        X["sy"], X["sx"] = 1 - .16 * k, 1 + .08 * k
    elif a == "ko":
        t = cl(i / 6)
        fall = keyed([(0, 0), (.25, -.12), (.8, 1), (1, 1)], t)
        b = math.sin(pi * cl((t - .8) / .2))
        p["root"] = (0, 0, 0, 0, -1.42 * fall, .10 * math.sin(pi * t))
        p["arms"] = {s: (.9 * math.sin(pi * cl(t * 1.2)) - .2 * fall, -.3 * fall) for s in (-1, 1)}
        p["legs"] = {s: (-.3 * fall, .1 * fall) for s in (-1, 1)}
        p["sprout"] = (0, .6 * fall)
        p["eyes"], p["mouth"] = "out", "open"
        X["along"] = -10 * max(0.0, fall)
        X["lift"] = 4 * b
    elif a == "cheer":
        hop = max(0.0, math.sin(tau * 2 * u))
        b = math.sin(tau * 4 * u)
        p["root"] = (0, 0, 0, 0, 0, .06 * math.sin(tau * 2 * u))
        p["arms"] = {s: (.85 + .20 * b * s, .1) for s in (-1, 1)}
        p["legs"] = {s: (0, .20 * hop) for s in (-1, 1)}
        p["sprout"] = (-.3 * math.sin(tau * 2 * u - .6), 0)
        p["eyes"], p["mouth"] = "happy", "open"
        X["lift"] = 10 * hop
        X["sy"], X["sx"] = 1 + .04 * math.sin(tau * 2 * u), 1 - .03 * math.sin(tau * 2 * u)
    return p, X


def stand_move(m, i):
    """Standing and waiting: it breathes, shifts its weight from root to root, turns to look each way (a stiff trunk,
    so the whole stump turns), its sprout swaying after it, and its twigs give one small stretch."""
    B = stand_beat(i)
    p, X = move(m, "idle", 0.0)
    u = B["u"]
    p["root"] = (0, 0, 0, .75 * B["yaw"], .01 * B["late"], .03 * B["shift"])
    p["arms"] = {s: (.06 * B["br"] + .30 * B["flick"], .04 * B["late"]) for s in (-1, 1)}
    p["legs"] = {s: (0, .05 * max(0.0, -B["shift"] * s)) for s in (-1, 1)}
    p["sprout"] = (.25 * math.sin(tau * 2 * u) - .5 * (B["yaw"] - B["body"]) * 3, .08 * B["late"])
    p["blink"] = 1 if B["blink"] else 0
    p["eyes"] = "shut" if B["blink"] else "open"
    p["look"] = (B["look"], 0)
    X["sy"], X["sx"] = 1 + .010 * B["br"], 1 - .005 * B["br"]
    return p, X


def mirrored(p):
    q = dict(p)
    x, y, z, yaw, pitch, roll = p["root"]
    q["root"] = (-x, y, z, -yaw, pitch, -roll)
    q["legs"] = {-s: v for s, v in p["legs"].items()}
    q["arms"] = {-s: v for s, v in p["arms"].items()}
    q["sprout"] = (-p["sprout"][0], p["sprout"][1])
    q["look"] = (-p["look"][0], p["look"][1])
    return q


def own_move(m, a, i):
    """Critter Catch's moves on the rig; each starts from or ends on the rest pose."""
    n = SLOTS[a]
    t = i / (n - 1)
    R, X = move(m, "idle", 0.0)
    p = rest()

    def put(c, eyes="open"):
        g = c.get
        p["root"] = (0, 0, 0, g("yaw", 0.0), g("pitch", 0.0), g("roll", 0.0))
        p["arms"] = {s: (g("arm", 0.0) + g("flap", 0.0) * math.sin(g("ph", 0.0) + s), g("fwd", 0.0)) for s in (-1, 1)}
        p["legs"] = {s: (g("kick", 0.0) * math.sin(g("ph", 0.0) + (0 if s > 0 else pi)), g("leg", 0.0) + .5 * g("kick", 0.0) * max(0.0, math.cos(g("ph", 0.0) + (0 if s > 0 else pi)))) for s in (-1, 1)}
        p["sprout"] = (g("ss", 0.0), g("sb", 0.0))
        p.update(eyes=eyes, mouth="open" if g("mouth", 0) > .5 else "shut", look=(g("lx", 0.0), g("ly", 0.0)), blink=g("blink", 0))
        X.update(sx=g("sx", 1.0), sy=g("sy", 1.0), tilt=g("tilt", 0.0), turn=g("turn", 0.0))
        return p, X
    if a == "spawn":  # 0-9 in the air: twigs thrown up, roots dangling; 10-16 a heavy landing, a squash, and it settles
        c = chan({"arm": [(0, .95), (.5, .85), (.64, .3), (.76, -.15), (.88, .05), (1, 0)], "leg": [(0, .30), (.55, .25), (.66, 0), (1, 0)], "sb": [(0, -.4), (.55, -.3), (.68, .6), (.84, -.15), (1, 0)],
                  "sy": [(0, 1.04), (.55, 1.03), (.68, .86), (.82, 1.04), (.92, .99), (1, 1)], "sx": [(0, .975), (.55, .98), (.68, 1.09), (.82, .98), (.92, 1.005), (1, 1)],
                  "mouth": [(0, 1), (.7, 1), (.8, 0), (1, 0)], "tilt": [(0, -3), (.6, 2), (.75, 0), (1, 0)]}, t)
        return put(c, "happy" if t < .62 else "open")
    if a == "call":  # it leans back, lifts both twigs and hoots like wind over a hollow
        c = chan({"pitch": [(0, 0), (.14, .05), (.42, -.20), (.56, -.15), (.70, -.20), (1, 0)], "arm": [(0, 0), (.42, .80), (.70, .72), (1, 0)], "sb": [(0, 0), (.42, -.3), (.7, -.25), (1, 0)],
                  "sy": [(0, 1), (.14, .97), (.42, 1.04), (.7, 1.03), (1, 1)], "sx": [(0, 1), (.14, 1.02), (.42, .98), (.7, .98), (1, 1)], "mouth": [(0, 0), (.22, 0), (.3, 1), (.76, 1), (.84, 0), (1, 0)]}, t)
        return put(c, "happy" if .3 <= t <= .8 else "open")
    if a == "alarm":  # 0-3 it starts back; 4-7 it stares up at the Basket, trembling (a loop)
        k = ez(cl(i / 3))
        over = math.sin(pi * cl(i / 3)) * .5
        sh = math.sin(tau * (i - 4) / 4) if i >= 4 else 0.0
        return put(dict(pitch=-.16 * k, roll=.03 * sh, arm=.55 * k + .10 * over + .05 * sh, fwd=.2 * k, ss=.2 * sh, sb=-.2 * k, sy=1 + .04 * over, sx=1 - .02 * over, tilt=.8 * sh, ly=.5 * k, mouth=1.0 * (k > .3)))
    if a == "flail":  # pulled up in the light: twigs and roots paddle, the trunk rocks (a loop)
        f = tau * i / n
        return put(dict(roll=.14 * math.sin(f), pitch=-.08, arm=.5, flap=.45, kick=.35, ph=f, ss=.5 * math.sin(f), tilt=4 * math.sin(f + .4), mouth=1), "hurt")
    if a == "burst":  # out of the broken Basket: twigs flung wide, a heavy landing, a shake that rattles its leaves, and it stands
        shake = math.sin(tau * 2 * (t - .46) / .36) * math.sin(pi * (t - .46) / .36) if .46 < t < .82 else 0.0
        c = chan({"arm": [(0, .5), (.12, 1.0), (.26, .85), (.40, .1), (.55, .05), (1, 0)], "leg": [(0, .2), (.14, .3), (.40, 0), (1, 0)], "sb": [(0, -.2), (.14, -.4), (.4, .5), (.55, -.1), (1, 0)],
                  "sy": [(0, .95), (.12, 1.06), (.28, 1.03), (.40, .88), (.52, 1.03), (.62, 1), (1, 1)], "sx": [(0, 1.03), (.12, .965), (.28, .98), (.40, 1.07), (.52, .985), (.62, 1), (1, 1)],
                  "mouth": [(0, 1), (.3, 1), (.36, 0), (1, 0)]}, t)
        c.update(yaw=.30 * shake, roll=.08 * shake, ss=.8 * shake, flap=.3 * abs(shake), ph=1.0, tilt=2 * shake, blink=1 if abs(shake) > .25 else 0)
        return put(c, "happy" if t < .3 else "open")
    if i <= 7:  # look: a quick glance each way
        g = keyed([(0, 0), (.30, .40), (.62, -.34), (1, 0)], i / 7)
        return put(dict(yaw=.8 * g, roll=.04 * g, lx=cl(g * 2.2, -1, 1), ss=-.4 * g, arm=.10 * abs(g)))
    w = ez((i - 7) / 7)  # 8-14: it turns to bolt, ending exactly in the run's first picture, mirrored
    Pr, Xr = move(m, "run", 0)
    Pr = mirrored(Pr)
    p2, X2 = mix(R, Pr, w), mix(X, Xr, w)
    p2["look"] = (-.6 * math.sin(pi * w) + Pr["look"][0] * w, 0)
    X2["turn"] = F.turned() * w
    X2["tilt"] = -Xr["tilt"] * w
    return p2, X2


F.setup(C, move, stand_move, own_move, side=1.0, grain=(110, .45))
main = F.main
if __name__ == "__main__":
    F.main()
