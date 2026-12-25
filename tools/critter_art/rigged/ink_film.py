"""ink_film.py <kind> <out dir> [moves]: Inkspin and Scriptula's films. Spiders: they scuttle with four legs moving at a
time (each leg opposite to its neighbours), stop dead, then scuttle again; they pounce with the two front legs raised
high and brought down together; they wave a front leg; knocked out, they flip onto their backs and curl their legs."""
import math, os, sys
sys.path.insert(0, "/tmp/jk")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ink as C
import solo_film as F
from solo_film import keyed, ez, cl, N, SIDE, SLOTS, stand_beat, chan, mix, plus, tau, pi, shape  # noqa: F401

LEGS = [(s, i) for s in (-1, 1) for i in range(4)]


def grp(s, i):
    return 0.0 if (i + (s > 0)) % 2 == 0 else pi  # neighbours step in turn


def legs(f=None):
    return {k: (f(*k) if f else (0.0, 0.0, 0.0)) for k in LEGS}


def rest():
    return {"root": (0, 0, 0, 0, 0, 0), "legs": legs(), "abd": (0.0, 0.0), "quill": (0.0, 0.0), "eyes": "open", "mouth": "shut", "look": (0, 0), "blink": 0}


def step(ph, amp, up):
    return lambda s, i: (amp * math.sin(ph + grp(s, i)), up * max(0.0, math.cos(ph + grp(s, i))), .3 * up * max(0.0, math.cos(ph + grp(s, i))))


def move(m, a, i):
    n = N[a]
    u = i / n
    X = dict(sx=1.0, sy=1.0, tilt=0.0, lift=0.0, along=0.0, turn=0.0)
    p = rest()
    if a in SIDE:
        p["look"] = (.25, 0)
    if a == "idle":
        b = math.sin(tau * u)
        p["root"] = (0, 0, .012 * b, .05 * math.sin(tau * u), 0, 0)
        p["abd"] = (.05 * b, .06 * math.sin(tau * u + 1))
        p["quill"] = (.15 * math.sin(tau * u), .05 * b)
        p["legs"] = legs(lambda s, i: (0, .10 * max(0.0, math.sin(tau * u * 2)) if (s, i) == (1, 0) and .25 < u < .5 else 0, 0))
        p["look"] = (.3 * math.sin(tau * u), 0)
        p["blink"] = 1 if 11.5 <= i < 13.5 else 0
    elif a in ("walk", "run"):
        k = 1.0 if a == "walk" else 1.6
        ph = tau * 2 * u
        p["root"] = (0, 0, .012 * math.sin(2 * ph) * k, .04 * math.sin(ph) * k, .05 * (k - 1), .03 * math.sin(ph))
        p["legs"] = legs(step(ph, .26 * k, .22 * k))
        p["abd"] = (.06 * math.sin(2 * ph) + .10 * (k - 1), -.10 * math.sin(ph - .8) * k)
        p["quill"] = (-.25 * math.sin(ph - 1.2) * k, .25 * (k - 1) + .08 * math.sin(2 * ph))
        p["mouth"] = "open" if a == "run" else "shut"
        X["tilt"] = 2 * (k - 1)
    elif a == "jump":
        cr = keyed([(0, 0), (.2, 1), (.3, 0), (1, 0)], u)
        up = keyed([(0, 0), (.25, 0), (.4, 1), (.7, 1), (.9, 0), (1, 0)], u)
        land = keyed([(0, 0), (.75, 0), (.86, 1), (1, 0)], u)
        p["legs"] = legs(lambda s, i: (0, .22 * cr - .30 * up + .18 * land, -.2 * cr + .55 * up))
        p["abd"] = (-.10 * cr + .20 * up - .12 * land, 0)
        p["quill"] = (0, -.3 * up + .4 * land)
        p["eyes"], p["mouth"] = ("happy" if up > .5 else "open"), ("open" if up > .3 else "shut")
        X["sy"], X["sx"] = 1 - .08 * cr + .05 * up - .06 * land, 1 + .05 * cr - .03 * up + .04 * land
    elif a == "wave":
        up = ez(cl(i / 4))
        w = math.sin(tau * (i - 4) / 4) if i >= 4 else 0.0
        p["legs"] = legs(lambda s, i_: (.25 * w * up, 1.05 * up, -.35 * up - .25 * w * up) if (s, i_) == (-1, 0) else (0, 0, 0))
        p["root"] = (0, 0, 0, 0, -.06 * up, -.07 * up + .02 * w)
        p["abd"] = (.08 * up, .08 * w)
        p["quill"] = (.2 * w, 0)
        p["eyes"], p["mouth"] = ("happy" if up > .6 else "open"), ("open" if up > .6 else "shut")
    elif a == "dance":
        b = math.sin(tau * 2 * u)
        if i >= 16:
            X["turn"] = ez(cl((i - 16 + .5) / 15)) * tau
        p["root"] = (0, 0, 0, .10 * b, 0, .12 * b)
        p["legs"] = legs(lambda s, i_: (.10 * b, (.55 * max(0.0, b * s) if i_ == 0 else .16 * max(0.0, math.sin(tau * 4 * u + i_ * 1.6 + s))), -.2 * max(0.0, b * s) if i_ == 0 else 0))
        p["abd"] = (.12 * abs(b), -.30 * b)
        p["quill"] = (-.4 * math.sin(tau * 2 * u - .7), 0)
        p["eyes"], p["mouth"] = "happy", "open"
    elif a == "sleep":
        k = ez(cl(i / 4))
        br = math.sin(tau * (i - 4) / 8) if i >= 4 else 0.0
        p["legs"] = legs(lambda s, i_: (0, .50 * k, .45 * k))
        p["abd"] = (-.10 * k + .03 * br, 0)
        p["quill"] = (.3 * k, .5 * k)
        p["eyes"] = "shut" if k > .5 else "open"
        X["sy"], X["sx"] = 1 + .02 * br, 1 - .01 * br
    elif a == "guard":
        b = math.sin(tau * u)
        p["root"] = (0, 0, 0, 0, -.14 + .01 * b, 0)
        p["legs"] = legs(lambda s, i_: (.25, .85 + .04 * b, -.25) if i_ == 0 else (0, -.05, 0))
        p["abd"] = (.15, 0)
    elif a == "punch":  # the pounce: rear back with the front legs high, spring, and bring them down together
        back = keyed([(0, 0), (.22, 1), (.36, 0), (1, 0)], u)
        go = keyed([(0, 0), (.26, 0), (.46, 1), (.62, 1), (1, 0)], u)
        air = math.sin(pi * cl((u - .18) / .30))
        p["root"] = (0, 0, 0, 0, -.38 * back + .22 * go, 0)
        p["legs"] = legs(lambda s, i_: (.30 * back + .35 * go, 1.25 * back + .10 * go, -.45 * back + .15 * go) if i_ == 0 else (-.20 * go + .10 * back, .10 * air, .2 * air))
        p["abd"] = (.30 * back - .15 * go, 0)
        p["quill"] = (0, .5 * back - .6 * go)
        p["eyes"] = "happy" if .2 < u < .7 else "open"
        p["mouth"] = "open" if .2 < u < .7 else "shut"
        X["along"] = 18 * go - 5 * back
        X["lift"] = 12 * air
    elif a == "hit":
        k = math.sin(pi * cl(u * 1.15))
        p["root"] = (0, 0, 0, 0, -.25 * k, .06 * k)
        p["legs"] = legs(lambda s, i_: (-.15 * k, .45 * k if i_ < 2 else 0, .2 * k))
        p["abd"] = (-.2 * k, 0)
        p["quill"] = (0, .6 * k)
        p["eyes"], p["mouth"] = "hurt", "open"
        X["along"], X["tilt"] = -8 * k, -3 * k
    elif a == "dodge":
        k = math.sin(pi * u)
        p["legs"] = legs(lambda s, i_: (-.2 * k, .40 * k, .40 * k))
        p["abd"] = (-.15 * k, 0)
        X["along"] = -10 * k
    elif a == "ko":
        t = cl(i / 6)
        fall = keyed([(0, 0), (.25, -.06), (.8, 1), (1, 1)], t)
        b = math.sin(pi * cl((t - .8) / .2))
        tw = math.sin(tau * 2 * t) * (1 - fall) * .3
        p["root"] = (0, 0, 0, 0, 0, 2.85 * max(0.0, fall))
        p["legs"] = legs(lambda s, i_: (tw, .55 * abs(fall) + .25 * math.sin(pi * t), .75 * max(0.0, fall)))
        p["abd"] = (-.15 * fall, 0)
        p["quill"] = (0, .7 * fall)
        p["eyes"], p["mouth"] = "out", "open"
        X["along"] = -10 * max(0.0, fall)
        X["lift"] = 5 * b + 10 * math.sin(pi * cl(t / .8))
    elif a == "cheer":
        hop = max(0.0, math.sin(tau * 2 * u))
        b = math.sin(tau * 4 * u)
        p["root"] = (0, 0, 0, 0, -.10, .05 * math.sin(tau * 2 * u))
        p["legs"] = legs(lambda s, i_: (.2, 1.0 + .15 * b * s, -.35) if i_ == 0 else (0, -.10 * hop, .25 * hop))
        p["abd"] = (.15 + .10 * hop, .10 * b)
        p["quill"] = (-.3 * math.sin(tau * 2 * u - .6), 0)
        p["eyes"], p["mouth"] = "happy", "open"
        X["lift"] = 10 * hop
    return p, X


def stand_move(m, i):
    """Standing and waiting: it breathes, turns to look each way, taps a front foot, and its abdomen and quill sway after it."""
    B = stand_beat(i)
    p, X = move(m, "idle", 0.0)
    u = B["u"]
    p["root"] = (0, 0, .010 * B["br"], .75 * B["yaw"], .01 * B["late"], .02 * B["shift"])
    p["legs"] = legs(lambda s, i_: (0, .45 * B["flick"] if (s, i_) == (1, 0) else .03 * max(0.0, -B["shift"] * s), -.15 * B["flick"] if (s, i_) == (1, 0) else 0))
    p["abd"] = (.04 * B["br"], -.5 * (B["yaw"] - B["body"]) * 2)
    p["quill"] = (.2 * math.sin(tau * 2 * u) - .5 * (B["yaw"] - B["body"]) * 3, .08 * B["late"])
    p["blink"] = 1 if B["blink"] else 0
    p["eyes"] = "shut" if B["blink"] else "open"
    p["look"] = (B["look"], 0)
    return p, X


def mirrored(p):
    q = dict(p)
    x, y, z, yaw, pitch, roll = p["root"]
    q["root"] = (-x, y, z, -yaw, pitch, -roll)
    q["legs"] = {(-s, i): v for (s, i), v in p["legs"].items()}
    q["abd"] = (p["abd"][0], -p["abd"][1])
    q["quill"] = (-p["quill"][0], p["quill"][1])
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
        p["legs"] = legs(lambda s, i_: (g("kick", 0.0) * math.sin(g("ph", 0.0) + grp(s, i_)), (g("front", 0.0) if i_ == 0 else 0.0) + g("leg", 0.0) + .5 * g("kick", 0.0) * max(0.0, math.cos(g("ph", 0.0) + grp(s, i_))), g("bend", 0.0) - (.3 * g("front", 0.0) if i_ == 0 else 0.0)))
        p["abd"] = (g("ab", 0.0), g("as", 0.0))
        p["quill"] = (g("ss", 0.0), g("sb", 0.0))
        p.update(eyes=eyes, mouth="open" if g("mouth", 0) > .5 else "shut", look=(g("lx", 0.0), g("ly", 0.0)), blink=g("blink", 0))
        X.update(sx=g("sx", 1.0), sy=g("sy", 1.0), tilt=g("tilt", 0.0), turn=g("turn", 0.0))
        return p, X
    if a == "spawn":  # 0-9 coming down: legs spread wide like a parachute; 10-16 a springy landing on all eight
        c = chan({"leg": [(0, .45), (.5, .40), (.64, -.12), (.78, .10), (.9, -.02), (1, 0)], "bend": [(0, -.2), (.55, -.15), (.66, .25), (.82, 0), (1, 0)], "ab": [(0, .3), (.55, .25), (.68, -.2), (.84, .08), (1, 0)], "sb": [(0, -.4), (.55, -.3), (.68, .6), (.84, -.15), (1, 0)],
                  "sy": [(0, 1.04), (.55, 1.03), (.68, .90), (.82, 1.03), (.92, .99), (1, 1)], "sx": [(0, .975), (.55, .98), (.68, 1.07), (.82, .985), (.92, 1.005), (1, 1)],
                  "mouth": [(0, 1), (.7, 1), (.8, 0), (1, 0)]}, t)
        return put(c, "happy" if t < .62 else "open")
    if a == "call":  # it rears and drums the air with its front legs
        c = chan({"pitch": [(0, 0), (.14, .04), (.42, -.26), (.70, -.24), (1, 0)], "front": [(0, 0), (.42, 1.05), (.50, .80), (.58, 1.05), (.66, .80), (.74, 1.0), (1, 0)], "ab": [(0, 0), (.42, .22), (.7, .2), (1, 0)], "sb": [(0, 0), (.42, -.3), (.7, -.25), (1, 0)],
                  "mouth": [(0, 0), (.22, 0), (.3, 1), (.76, 1), (.84, 0), (1, 0)]}, t)
        return put(c, "happy" if .3 <= t <= .8 else "open")
    if a == "alarm":  # 0-3 it starts back; 4-7 it stares up at the Basket, trembling (a loop)
        k = ez(cl(i / 3))
        over = math.sin(pi * cl(i / 3)) * .5
        sh = math.sin(tau * (i - 4) / 4) if i >= 4 else 0.0
        return put(dict(pitch=-.18 * k, roll=.03 * sh, front=.55 * k + .10 * over + .06 * sh, ab=-.12 * k, ss=.2 * sh, sb=-.2 * k, sy=1 + .03 * over, sx=1 - .015 * over, tilt=.8 * sh, ly=.5 * k, mouth=1.0 * (k > .3)))
    if a == "flail":  # pulled up in the light: all eight legs paddle (a loop)
        f = tau * i / n
        return put(dict(roll=.14 * math.sin(f), pitch=-.08, leg=.30, kick=.40, ph=f * 2, bend=.15, ab=.1 * math.sin(f), ss=.5 * math.sin(f), tilt=4 * math.sin(f + .4), mouth=1), "hurt")
    if a == "burst":  # out of the broken Basket: legs flung wide, a springy landing, a shake, and it stands
        shake = math.sin(tau * 2 * (t - .46) / .36) * math.sin(pi * (t - .46) / .36) if .46 < t < .82 else 0.0
        c = chan({"leg": [(0, .2), (.12, .5), (.26, .40), (.40, -.10), (.55, .04), (1, 0)], "bend": [(0, 0), (.14, -.2), (.40, .25), (.55, 0), (1, 0)], "ab": [(0, .1), (.14, .3), (.4, -.2), (.55, .05), (1, 0)], "sb": [(0, -.2), (.14, -.4), (.4, .5), (.55, -.1), (1, 0)],
                  "sy": [(0, .96), (.12, 1.05), (.28, 1.03), (.40, .91), (.52, 1.02), (.62, 1), (1, 1)], "sx": [(0, 1.03), (.12, .97), (.28, .98), (.40, 1.06), (.52, .99), (.62, 1), (1, 1)],
                  "mouth": [(0, 1), (.3, 1), (.36, 0), (1, 0)]}, t)
        c.update(yaw=.25 * shake, roll=.08 * shake, **{"as": .5 * shake}, ss=.8 * shake, tilt=2 * shake, blink=1 if abs(shake) > .25 else 0)
        return put(c, "happy" if t < .3 else "open")
    if i <= 7:  # look: a quick glance each way
        g = keyed([(0, 0), (.30, .40), (.62, -.34), (1, 0)], i / 7)
        return put(dict(yaw=.8 * g, roll=.04 * g, lx=cl(g * 2.2, -1, 1), ss=-.4 * g, **{"as": -.3 * g}))
    w = ez((i - 7) / 7)  # 8-14: it turns to bolt, ending exactly in the run's first picture, mirrored
    Pr, Xr = move(m, "run", 0)
    Pr = mirrored(Pr)
    p2, X2 = mix(R, Pr, w), mix(X, Xr, w)
    p2["look"] = (-.6 * math.sin(pi * w) + Pr["look"][0] * w, 0)
    X2["turn"] = F.turned() * w
    X2["tilt"] = -Xr["tilt"] * w
    return p2, X2


F.setup(C, move, stand_move, own_move, side=1.0, grain=(90, .18))
main = F.main
if __name__ == "__main__":
    F.main()
