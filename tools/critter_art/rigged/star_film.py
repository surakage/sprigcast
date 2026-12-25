"""star_film.py <kind> <out dir> [moves]: Starmite and Wishburst's films. They never touch the ground while awake (user,
12-25: the ones that should fly, fly): they hover and bob, lean into their flight, twirl like a cartwheel to dance and
to attack (a spinning star), and only settle on the floor to sleep or when knocked out. A flat star turned side-on
would vanish, so side moves keep it mostly facing us and it leans the way it goes."""
import math, os, sys
sys.path.insert(0, "/tmp/jk")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import star as C
import solo_film as F
from solo_film import ART, keyed, ez, cl, N, SIDE, SLOTS, stand_beat, chan, mix, plus, tau, pi, shape  # noqa: F401

SIDEYAW = .52
ARMS, FEET, TOPP = (1, 4), (2, 3), 0


def rest():
    return {"root": (0, 0, 0, 0, 0, 0), "pts": {i: (0.0, 0.0) for i in range(5)}, "orbs": (0.0, 1.0, 0.0), "eyes": "open", "mouth": "shut", "look": (0, 0), "blink": 0}


def sgn(i):
    return 1 if i in (1, 2) else -1  # which side a point is on (+ = its left)


def move(m, a, i):
    n = N[a]
    u = i / n
    X = dict(sx=1.0, sy=1.0, tilt=0.0, lift=0.0, along=0.0, turn=0.0)
    p = rest()
    if a in SIDE:
        p["look"] = (.25, 0)
    P = p["pts"]
    if a == "idle":
        b = math.sin(tau * u)
        p["root"] = (0, 0, .05 * b, .10 * math.sin(tau * u), 0, .05 * math.sin(tau * u + 1))
        for k in ARMS:
            P[k] = (.05 * b, sgn(k) * .10 * b)
        for k in FEET:
            P[k] = (0, sgn(k) * .08 * math.sin(tau * u + 1.5))
        P[TOPP] = (.04 * b, .06 * math.sin(tau * u + .8))
        p["orbs"] = (u, 1.0, 0.0)
        p["look"] = (.3 * math.sin(tau * u), 0)
        p["blink"] = 1 if 11.5 <= i < 13.5 else 0
    elif a in ("walk", "run"):
        k = 1.0 if a == "walk" else 1.9
        b = math.sin(tau * 2 * u)
        p["root"] = (0, 0, .04 * b * k, 0, 0, -.16 * k + .05 * math.sin(tau * u))
        for j in FEET:
            P[j] = (0, .22 * math.sin(tau * 2 * u + (0 if j == 2 else pi)) * (.6 + .4 * k))
        for j in ARMS:
            P[j] = (0, sgn(j) * (.10 + .08 * b) + .12 * k)
        P[TOPP] = (0, .10 * k + .05 * b)
        p["orbs"] = (u, 1.0 + .08 * k, 0.0)
        p["mouth"] = "open" if a == "run" else "shut"
        X["sx"], X["sy"] = 1 + .03 * (k - 1), 1 - .02 * (k - 1)
    elif a == "jump":
        cr = keyed([(0, 0), (.2, 1), (.3, 0), (1, 0)], u)
        up = keyed([(0, 0), (.25, 0), (.4, 1), (.7, 1), (.9, 0), (1, 0)], u)
        land = keyed([(0, 0), (.75, 0), (.86, 1), (1, 0)], u)
        for j in range(5):
            P[j] = (0, sgn(j) * (-.15 * cr + .22 * up) if j else 0)
        p["eyes"] = "happy" if up > .5 else "open"
        p["mouth"] = "open" if up > .3 else "shut"
        p["orbs"] = (u, 1.0 + .15 * up, .10 * up)
        X["sy"], X["sx"] = 1 - .10 * cr + .07 * up - .06 * land, 1 + .06 * cr - .04 * up + .04 * land
    elif a == "wave":
        up = ez(cl(i / 4))
        w = math.sin(tau * (i - 4) / 4) if i >= 4 else 0.0
        P[4] = (.10 * up, sgn(4) * (-.45 * up) + .30 * w * up)
        p["root"] = (0, 0, .02 * w, 0, 0, .06 * up + .03 * w)
        p["eyes"], p["mouth"] = ("happy" if up > .6 else "open"), ("open" if up > .6 else "shut")
        p["orbs"] = (u, 1.0, 0.0)
    elif a == "dance":
        b = abs(math.sin(tau * 2 * u))
        spin = ez(cl((i - 16) / 15)) * tau if i >= 16 else 0.0
        p["root"] = (0, 0, .08 * b, 0, 0, .22 * math.sin(tau * 2 * u) * (1 if i < 16 else 0) + spin)
        for j in ARMS:
            P[j] = (0, sgn(j) * (-.25 * b))
        for j in FEET:
            P[j] = (0, .2 * math.sin(tau * 4 * u + j))
        p["eyes"], p["mouth"] = "happy", "open"
        p["orbs"] = (2 * u, 1.05, .05 * b)
    elif a == "sleep":
        k = ez(cl(i / 2))  # down on the floor by picture 2 (the game loops from there)
        br = math.sin(tau * (i - 4) / 8) if i >= 4 else 0.0
        p["root"] = (0, 0, 0, 0, -1.0 * k, .30 * k)  # it comes down and lies on its back on the floor (user, 12-25: floaters sleep on the floor)
        p["settle"] = k
        for j in range(5):
            P[j] = (.10 * k, 0)
        p["eyes"] = "shut" if k > .5 else "open"
        p["orbs"] = (.1 * u, .8, -.25 * k)
        X["sy"], X["sx"] = 1 + .02 * br, 1 - .01 * br
    elif a == "guard":
        b = math.sin(tau * u)
        p["root"] = (0, 0, .02 * b, 0, -.08, .08)
        for j in ARMS:
            P[j] = (.75, sgn(j) * .15)
        P[TOPP] = (.2, 0)
        p["orbs"] = (u, .9, 0)
    elif a == "punch":
        back = keyed([(0, 0), (.2, 1), (.32, 0), (1, 0)], u)
        go = keyed([(0, 0), (.24, 0), (.44, 1), (.62, 1), (1, 0)], u)
        spin = ez(cl((u - .2) / .6)) * tau * 2
        p["root"] = (0, 0, .03 * go, 0, 0, .25 * back - spin)
        for j in range(5):
            P[j] = (0, -sgn(j) * .12 * go if j else 0)
        p["eyes"] = "happy" if .3 < u < .8 else "open"
        p["orbs"] = (2.5 * ez(u), 1.0 + .25 * go, 0)
        X["along"] = 20 * go - 6 * back
        X["sx"], X["sy"] = 1 + .05 * go, 1 + .05 * go
    elif a == "hit":
        k = math.sin(pi * cl(u * 1.15))
        p["root"] = (0, 0, .03 * k, 0, .30 * k, .25 * k)
        for j in range(5):
            P[j] = (-.35 * k, 0)
        p["eyes"], p["mouth"] = "hurt", "open"
        p["orbs"] = (u * .5, 1.0 + .3 * k, .1 * k)
        X["along"], X["tilt"] = -8 * k, -4 * k
    elif a == "dodge":
        k = math.sin(pi * u)
        p["root"] = (0, 0, -.22 * k, 0, .10 * k, .45 * k)
        for j in FEET:
            P[j] = (.3 * k, 0)
        p["orbs"] = (u * .5, .9, -.1 * k)
        X["along"] = -10 * k
        X["sy"], X["sx"] = 1 - .06 * k, 1 + .04 * k
    elif a == "ko":
        n_ = 7
        t = cl(i / (n_ - 1))
        fall = ez(cl(i / 4))  # lying on the floor from picture 4
        b = math.sin(pi * cl((t - .7) / .3)) * .06
        p["root"] = (0, 0, 0, 0, 1.30 * fall, .5 * fall)
        p["settle"] = fall
        X["lift"] = 5 * math.sin(pi * cl((t - .7) / .3))
        for j in range(5):
            P[j] = (-.25 * math.sin(pi * fall), 0)
        p["eyes"], p["mouth"] = "out", "open"
        p["orbs"] = (.3 * fall, 1.0 - .45 * fall, -.5 * fall)
        X["along"], X["tilt"] = -10 * fall, 0
    elif a == "cheer":
        hop = max(0.0, math.sin(tau * 2 * u))
        b = math.sin(tau * 4 * u)
        p["root"] = (0, 0, 0, 0, 0, .10 * math.sin(tau * 2 * u))
        for j in ARMS:
            P[j] = (0, sgn(j) * (-.30 - .15 * b))
        for j in FEET:
            P[j] = (0, sgn(j) * .15 * hop)
        p["eyes"], p["mouth"] = "happy", "open"
        p["orbs"] = (2 * u, 1.1, .1 * hop)
        X["lift"] = 10 * hop
        X["sy"], X["sx"] = 1 + .04 * math.sin(tau * 2 * u), 1 - .03 * math.sin(tau * 2 * u)
    if a in SIDE:
        X["turn"] += SIDEYAW - 1.0 if F.S["side"] == 1.0 else 0.0
    return p, X


def stand_move(m, i):
    """Hovering and waiting: two slow bobs, a turn to each side, its points drifting like a jellyfish, a blink in each turn."""
    B = stand_beat(i)
    p, X = move(m, "idle", 0.0)
    u = B["u"]
    p["root"] = (0, 0, .05 * B["br"], .9 * B["yaw"], 0, .06 * B["shift"] + .10 * B["yaw"])
    for j in range(5):
        p["pts"][j] = (.05 * B["late"], sgn(j) * .08 * B["br"] if j else .08 * B["shift"])
    p["blink"] = 1 if B["blink"] else 0
    p["eyes"] = "shut" if B["blink"] else "open"
    p["look"] = (B["look"], 0)
    p["orbs"] = (u, 1.0, 0.0)
    return p, X


def mirrored(p):
    q = dict(p)
    x, y, z, yaw, pitch, roll = p["root"]
    q["root"] = (-x, y, z, -yaw, pitch, -roll)
    sw = {0: 0, 1: 4, 4: 1, 2: 3, 3: 2}
    q["pts"] = {sw[j]: (f, -w) for j, (f, w) in p["pts"].items()}
    q["look"] = (-p["look"][0], p["look"][1])
    ph, rk, lf = p["orbs"]
    q["orbs"] = (-ph, rk, lf)
    return q


def own_move(m, a, i):
    """Critter Catch's moves on the rig; each starts from or ends on the rest pose (hovering)."""
    n = SLOTS[a]
    t = i / (n - 1)
    R, X = move(m, "idle", 0.0)
    p = rest()

    def put(c, eyes="open"):
        g = c.get
        p["root"] = (0, 0, g("z", 0.0), g("yaw", 0.0), g("pitch", 0.0), g("roll", 0.0))
        for j in range(5):
            p["pts"][j] = (g("fold", 0.0), (sgn(j) if j else 0) * g("wag", 0.0) + g("flap", 0.0) * math.sin(g("ph", 0.0) + j * 1.3))
        p.update(eyes=eyes, mouth="open" if g("mouth", 0) > .5 else "shut", look=(g("lx", 0.0), g("ly", 0.0)), blink=g("blink", 0), orbs=(g("orb", 0.0), g("orbr", 1.0), g("orbz", 0.0)))
        X.update(sx=g("sx", 1.0), sy=g("sy", 1.0), tilt=g("tilt", 0.0), turn=g("turn", 0.0))
        return p, X
    if a == "spawn":  # 0-9 coming down (the game lifts and grows it): points flung up; 10-16 it catches itself in the air, bobs and settles
        c = chan({"wag": [(0, -.40), (.5, -.34), (.66, .20), (.82, -.06), (1, 0)], "z": [(0, 0), (.55, 0), (.68, -.14), (.84, .04), (1, 0)], "roll": [(0, -.5), (.55, -.1), (.7, .06), (1, 0)],
                  "sy": [(0, 1.05), (.55, 1.03), (.68, .93), (.82, 1.02), (1, 1)], "sx": [(0, .97), (.55, .98), (.68, 1.05), (.82, .99), (1, 1)], "mouth": [(0, 1), (.7, 1), (.8, 0), (1, 0)],
                  "orbr": [(0, 1.3), (.6, 1.2), (1, 1)], "orb": [(0, -1.0), (1, 0)]}, t)
        return put(c, "happy" if t < .62 else "open")
    if a == "call":  # it rises, stretches its points wide and sings out, twinkling
        c = chan({"z": [(0, 0), (.14, -.05), (.42, .14), (.70, .12), (1, 0)], "wag": [(0, 0), (.14, .10), (.42, -.30), (.56, -.22), (.70, -.30), (1, 0)], "pitch": [(0, 0), (.42, -.18), (.7, -.15), (1, 0)],
                  "sy": [(0, 1), (.14, .97), (.42, 1.04), (.7, 1.03), (1, 1)], "sx": [(0, 1), (.14, 1.02), (.42, .98), (.7, .98), (1, 1)], "mouth": [(0, 0), (.22, 0), (.3, 1), (.76, 1), (.84, 0), (1, 0)],
                  "orbr": [(0, 1), (.42, 1.25), (.7, 1.25), (1, 1)], "orb": [(0, 0), (1, 1)]}, t)
        return put(c, "happy" if .3 <= t <= .8 else "open")
    if a == "alarm":  # 0-3 it starts back; 4-7 it stares up at the Basket, trembling (a loop)
        k = ez(cl(i / 3))
        over = math.sin(pi * cl(i / 3)) * .5
        sh = math.sin(tau * (i - 4) / 4) if i >= 4 else 0.0
        return put(dict(z=.06 * k + .05 * over, pitch=-.22 * k, roll=.04 * sh, wag=-.18 * k + .04 * sh, fold=-.12 * k, sy=1 + .04 * over, sx=1 - .02 * over, tilt=.8 * sh, ly=.5 * k, mouth=1.0 * (k > .3), orbr=1 + .1 * k, orb=.05 * sh))
    if a == "flail":  # pulled up in the light: its points flap and it rocks (a loop)
        f = tau * i / n
        return put(dict(z=.04 * math.sin(f), roll=.22 * math.sin(f), pitch=-.10, flap=.35, ph=f, fold=.10 * math.sin(f * 2), tilt=4 * math.sin(f + .4), mouth=1, orb=i / n, orbr=1.15), "hurt")
    if a == "burst":  # out of the broken Basket: flung wide, it steadies, shakes itself with a quick half twirl each way, and hovers
        shake = math.sin(tau * 2 * (t - .46) / .36) * math.sin(pi * (t - .46) / .36) if .46 < t < .82 else 0.0
        c = chan({"wag": [(0, -.2), (.12, -.45), (.28, -.30), (.40, .12), (.55, 0), (1, 0)], "z": [(0, .05), (.14, .12), (.40, -.10), (.52, .02), (1, 0)],
                  "sy": [(0, .96), (.12, 1.06), (.28, 1.03), (.40, .94), (.52, 1.02), (.62, 1), (1, 1)], "sx": [(0, 1.03), (.12, .97), (.28, .98), (.40, 1.04), (.52, .99), (.62, 1), (1, 1)],
                  "mouth": [(0, 1), (.3, 1), (.36, 0), (1, 0)], "orbr": [(0, 1.4), (.4, 1.1), (1, 1)], "orb": [(0, -1), (1, 0)]}, t)
        c.update(roll=.45 * shake, yaw=.15 * shake, tilt=2 * shake, blink=1 if abs(shake) > .25 else 0)
        return put(c, "happy" if t < .3 else "open")
    if i <= 7:  # look: a quick glance each way
        g = keyed([(0, 0), (.30, .40), (.62, -.34), (1, 0)], i / 7)
        return put(dict(yaw=.9 * g, roll=.10 * g, lx=cl(g * 2.2, -1, 1), wag=.05 * abs(g)))
    w = ez((i - 7) / 7)  # 8-14: it turns to bolt, ending exactly in the run's first picture, mirrored
    Pr, Xr = move(m, "run", 0)
    turn_run = Xr["turn"]
    Pr = mirrored(Pr)
    Xr = dict(Xr, turn=0.0)
    p2, X2 = mix(R, Pr, w), mix(X, Xr, w)
    p2["look"] = (-.6 * math.sin(pi * w) + Pr["look"][0] * w, 0)
    X2["turn"] = -(F.S["side"] + turn_run + .40) * w
    return p2, X2


F.setup(C, move, stand_move, own_move, side=1.0, grain=(90, .18))
main = F.main
if __name__ == "__main__":
    F.main()
