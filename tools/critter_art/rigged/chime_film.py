"""chime_film.py <kind> <out dir> [moves]: Chimeling and Chimecaller's films. Wind chimes float (user, 12-25: the ones
that should fly, fly): they hang in the air and sway like a bell on a breeze, the cord, paper and tubes swinging a beat
behind the body. They attack with a ring burst: a hard shake that flings everything outward. They only come down to
sleep or when knocked out."""
import math, os, sys
sys.path.insert(0, "/tmp/jk")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import chime as C
import solo_film as F
from solo_film import ART, keyed, ez, cl, N, SIDE, SLOTS, stand_beat, chan, mix, plus, tau, pi, shape  # noqa: F401

TA = [.95 + j * (tau - 1.9) / 4 for j in range(5)]
OUT = -1.0  # sign that swings a tube outward


def hang(p, s=0.0, f=0.0, spread=0.0, ph=None, amp=0.0):
    """Set everything that hangs: s, f = swing to the side and fore; spread = tubes flung outward; ph, amp = a ripple round the ring."""
    p["clap"] = (s, f)
    p["strip"] = (.7 * s, .7 * f)
    p["tubes"] = {j: (s + OUT * spread * math.sin(TA[j]) + (amp * math.sin(ph + j * 1.26) if ph is not None else 0.0), f + OUT * spread * math.cos(TA[j])) for j in range(5)}
    return p


def rest():
    return hang({"root": (0, 0, 0, 0, 0, 0), "settle": 0.0, "eyes": "open", "mouth": "shut", "look": (0, 0), "blink": 0})


def move(m, a, i):
    n = N[a]
    u = i / n
    X = dict(sx=1.0, sy=1.0, tilt=0.0, lift=0.0, along=0.0, turn=0.0)
    p = rest()
    if a in SIDE:
        p["look"] = (.25, 0)
    if a == "idle":
        b = math.sin(tau * u)
        p["root"] = (0, 0, .05 * b, .08 * math.sin(tau * u), 0, .05 * math.sin(tau * u + 1))
        hang(p, .10 * math.sin(tau * u - .9), .03 * b, 0, tau * u, .03)
        p["look"] = (.3 * math.sin(tau * u), 0)
        p["blink"] = 1 if 11.5 <= i < 13.5 else 0
    elif a in ("walk", "run"):
        k = 1.0 if a == "walk" else 1.9
        b = math.sin(tau * 2 * u)
        p["root"] = (0, 0, .04 * b * k, 0, -.10 * k, .05 * math.sin(tau * u))
        hang(p, .10 * math.sin(tau * u - .9), .16 * k + .08 * math.sin(tau * 2 * u - 1.0), 0, tau * 2 * u, .05 * k)
        p["mouth"] = "open" if a == "run" else "shut"
    elif a == "jump":
        cr = keyed([(0, 0), (.2, 1), (.3, 0), (1, 0)], u)
        up = keyed([(0, 0), (.25, 0), (.4, 1), (.7, 1), (.9, 0), (1, 0)], u)
        land = keyed([(0, 0), (.75, 0), (.86, 1), (1, 0)], u)
        hang(p, 0, 0, -.06 * up + .22 * land + .08 * cr)
        p["eyes"] = "happy" if up > .5 else "open"
        p["mouth"] = "open" if up > .3 else "shut"
        X["sy"], X["sx"] = 1 - .10 * cr + .07 * up - .06 * land, 1 + .06 * cr - .04 * up + .04 * land
    elif a == "wave":  # no arms: it tips its whole self to one side and rings hello
        up = ez(cl(i / 4))
        w = math.sin(tau * (i - 4) / 4) if i >= 4 else 0.0
        p["root"] = (0, 0, .02 * w, 0, 0, .22 * up + .10 * w * up)
        hang(p, -.20 * up + .30 * math.sin(tau * (i - 4) / 4 - 1.2) * up, 0, .05 * up, tau * (i - 4) / 4, .08 * up)
        p["eyes"], p["mouth"] = ("happy" if up > .6 else "open"), ("open" if up > .6 else "shut")
    elif a == "dance":
        b = math.sin(tau * 2 * u)
        if i >= 16:
            X["turn"] = ez(cl((i - 16 + .5) / 15)) * tau
        p["root"] = (0, 0, .06 * abs(b), 0, 0, .20 * b)
        hang(p, -.17 * b + .30 * math.sin(tau * 2 * u - 1.1), 0, .10 + (.25 if i >= 16 else 0) * math.sin(pi * cl((i - 16) / 15)), tau * 2 * u, .06)
        p["eyes"], p["mouth"] = "happy", "open"
    elif a == "sleep":
        k = ez(cl(i / 2))  # down on the floor by picture 2 (the game loops from there)
        br = math.sin(tau * (i - 4) / 8) if i >= 4 else 0.0
        p["root"] = (0, 0, 0, 0, 0, 1.25 * k)
        p["settle"] = k
        hang(p, -1.25 * k * (1 - k) - .06 * k, 0, 0)
        p["eyes"] = "shut" if k > .5 else "open"
        X["sy"], X["sx"] = 1 + .02 * br, 1 - .01 * br
    elif a == "guard":
        b = math.sin(tau * u)
        p["root"] = (0, 0, .02 * b, 0, -.14, 0)
        hang(p, 0, .12, -.08 + .01 * b)
    elif a == "punch":  # the ring burst: a wind-up, then a hard shake forward that flings everything out
        back = keyed([(0, 0), (.2, 1), (.32, 0), (1, 0)], u)
        go = keyed([(0, 0), (.24, 0), (.44, 1), (.62, 1), (1, 0)], u)
        shake = math.sin(tau * 3 * (u - .3)) * go
        p["root"] = (0, 0, .03 * go, 0, -.22 * back + .30 * go, .16 * shake)
        hang(p, -.30 * shake, .30 * back - .35 * go, .55 * go, tau * 3 * u, .15 * go)
        p["eyes"] = "happy" if .3 < u < .8 else "open"
        p["mouth"] = "open" if .25 < u < .75 else "shut"
        X["along"] = 18 * go - 6 * back
        X["sx"], X["sy"] = 1 + .05 * go, 1 + .05 * go
    elif a == "hit":
        k = math.sin(pi * cl(u * 1.15))
        p["root"] = (0, 0, .03 * k, 0, -.30 * k, .12 * k)
        hang(p, -.1 * k, -.45 * k, .15 * k)
        p["eyes"], p["mouth"] = "hurt", "open"
        X["along"], X["tilt"] = -8 * k, -4 * k
    elif a == "dodge":
        k = math.sin(pi * u)
        p["root"] = (0, 0, .16 * k, 0, -.12 * k, .30 * k)
        hang(p, -.45 * k, -.2 * k, 0)
        X["along"] = -10 * k
    elif a == "ko":
        t = cl(i / 6)
        fall = ez(cl(i / 4))  # lying on the floor from picture 4
        p["root"] = (0, 0, 0, 0, 0, 1.35 * fall)
        p["settle"] = fall
        hang(p, -1.35 * fall * (1 - fall) - .05 * fall, 0, .10 * math.sin(pi * fall))
        X["lift"] = 5 * math.sin(pi * cl((t - .7) / .3))
        p["eyes"], p["mouth"] = "out", "open"
        X["along"] = -10 * fall
    elif a == "cheer":
        hop = max(0.0, math.sin(tau * 2 * u))
        p["root"] = (0, 0, 0, 0, 0, .12 * math.sin(tau * 2 * u))
        hang(p, -.10 * math.sin(tau * 2 * u) + .20 * math.sin(tau * 2 * u - 1.2), 0, .28 * hop, tau * 4 * u, .08)
        p["eyes"], p["mouth"] = "happy", "open"
        X["lift"] = 10 * hop
        X["sy"], X["sx"] = 1 + .04 * math.sin(tau * 2 * u), 1 - .03 * math.sin(tau * 2 * u)
    return p, X


def stand_move(m, i):
    """Hanging in the air and waiting: two slow bobs, a turn to each side, everything below swinging a beat behind, a blink in each turn."""
    B = stand_beat(i)
    p, X = move(m, "idle", 0.0)
    u = B["u"]
    p["root"] = (0, 0, .05 * B["br"], .9 * B["yaw"], 0, .05 * B["shift"])
    hang(p, .10 * B["late"] - .04 * B["shift"], .03 * B["br"], 0, tau * 2 * u, .03)
    p["blink"] = 1 if B["blink"] else 0
    p["eyes"] = "shut" if B["blink"] else "open"
    p["look"] = (B["look"], 0)
    return p, X


def mirrored(p):
    q = dict(p)
    x, y, z, yaw, pitch, roll = p["root"]
    q["root"] = (-x, y, z, -yaw, pitch, -roll)
    q["clap"] = (-p["clap"][0], p["clap"][1])
    q["strip"] = (-p["strip"][0], p["strip"][1])
    q["tubes"] = {4 - j: (-a, b) for j, (a, b) in p["tubes"].items()}
    q["look"] = (-p["look"][0], p["look"][1])
    return q


def own_move(m, a, i):
    """Critter Catch's moves on the rig; each starts from or ends on the rest pose (hanging in the air)."""
    n = SLOTS[a]
    t = i / (n - 1)
    R, X = move(m, "idle", 0.0)
    p = rest()

    def put(c, eyes="open"):
        g = c.get
        p["root"] = (0, 0, g("z", 0.0), g("yaw", 0.0), g("pitch", 0.0), g("roll", 0.0))
        hang(p, g("sw", 0.0), g("fw", 0.0), g("spread", 0.0), g("ph", 0.0), g("flap", 0.0))
        p.update(eyes=eyes, mouth="open" if g("mouth", 0) > .5 else "shut", look=(g("lx", 0.0), g("ly", 0.0)), blink=g("blink", 0))
        X.update(sx=g("sx", 1.0), sy=g("sy", 1.0), tilt=g("tilt", 0.0), turn=g("turn", 0.0))
        return p, X
    if a == "spawn":  # 0-9 coming down (the game lifts and grows it): everything streams up behind; 10-16 it catches itself in the air and its tubes clatter down
        c = chan({"spread": [(0, .45), (.5, .40), (.66, -.06), (.82, .08), (1, 0)], "z": [(0, 0), (.55, 0), (.68, -.14), (.84, .04), (1, 0)], "roll": [(0, -.3), (.55, -.1), (.7, .06), (1, 0)],
                  "sw": [(0, .3), (.55, .1), (.7, -.15), (.85, .06), (1, 0)], "sy": [(0, 1.05), (.55, 1.03), (.68, .93), (.82, 1.02), (1, 1)], "sx": [(0, .97), (.55, .98), (.68, 1.05), (.82, .99), (1, 1)], "mouth": [(0, 1), (.7, 1), (.8, 0), (1, 0)]}, t)
        return put(c, "happy" if t < .62 else "open")
    if a == "call":  # it rises and rings: a shimmer runs round its tubes
        ring = math.sin(pi * cl((t - .25) / .55))
        c = chan({"z": [(0, 0), (.14, -.05), (.42, .14), (.70, .12), (1, 0)], "pitch": [(0, 0), (.42, -.16), (.7, -.13), (1, 0)], "spread": [(0, 0), (.14, -.04), (.42, .22), (.7, .20), (1, 0)],
                  "sy": [(0, 1), (.14, .97), (.42, 1.04), (.7, 1.03), (1, 1)], "sx": [(0, 1), (.14, 1.02), (.42, .98), (.7, .98), (1, 1)], "mouth": [(0, 0), (.22, 0), (.3, 1), (.76, 1), (.84, 0), (1, 0)]}, t)
        c.update(sw=.22 * ring * math.sin(tau * 3 * t), ph=tau * 3 * t, flap=.12 * ring)
        return put(c, "happy" if .3 <= t <= .8 else "open")
    if a == "alarm":  # 0-3 it starts back; 4-7 it stares up at the Basket, trembling so that it tinkles (a loop)
        k = ez(cl(i / 3))
        over = math.sin(pi * cl(i / 3)) * .5
        sh = math.sin(tau * (i - 4) / 4) if i >= 4 else 0.0
        return put(dict(z=.06 * k + .05 * over, pitch=-.20 * k, roll=.04 * sh, fw=-.15 * k, sw=.06 * sh, spread=.08 * k, ph=tau * (i - 4) / 4, flap=.05 * k, sy=1 + .04 * over, sx=1 - .02 * over, tilt=.8 * sh, ly=.5 * k, mouth=1.0 * (k > .3)))
    if a == "flail":  # pulled up in the light: it rocks and everything jangles (a loop)
        f = tau * i / n
        return put(dict(z=.04 * math.sin(f), roll=.22 * math.sin(f), pitch=-.10, sw=.35 * math.sin(f - 1.1), spread=.15, ph=f, flap=.22, tilt=4 * math.sin(f + .4), mouth=1), "hurt")
    if a == "burst":  # out of the broken Basket: flung wide, it steadies, shakes itself with a jangle, and hangs still
        shake = math.sin(tau * 2 * (t - .46) / .36) * math.sin(pi * (t - .46) / .36) if .46 < t < .82 else 0.0
        c = chan({"spread": [(0, .2), (.12, .5), (.28, .32), (.40, -.05), (.55, .04), (1, 0)], "z": [(0, .05), (.14, .12), (.40, -.10), (.52, .02), (1, 0)],
                  "sy": [(0, .96), (.12, 1.06), (.28, 1.03), (.40, .94), (.52, 1.02), (.62, 1), (1, 1)], "sx": [(0, 1.03), (.12, .97), (.28, .98), (.40, 1.04), (.52, .99), (.62, 1), (1, 1)],
                  "mouth": [(0, 1), (.3, 1), (.36, 0), (1, 0)]}, t)
        c.update(roll=.30 * shake, yaw=.15 * shake, sw=-.45 * shake, ph=tau * 4 * t, flap=.15 * abs(shake), tilt=2 * shake, blink=1 if abs(shake) > .25 else 0)
        return put(c, "happy" if t < .3 else "open")
    if i <= 7:  # look: a quick glance each way
        g = keyed([(0, 0), (.30, .40), (.62, -.34), (1, 0)], i / 7)
        return put(dict(yaw=.9 * g, roll=.08 * g, lx=cl(g * 2.2, -1, 1), sw=-.12 * g))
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
