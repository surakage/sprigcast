"""tfloat_film.py <kind> <out dir> [moves]: Auroray and Lunatide in the app's frame. They never touch the ground
(the user's rule: critters that fly, fly): Auroray hovers upright and beats its aurora wings, a ripple running out to
the tips; Lunatide floats, its bell pulsing and its silver threads trailing. They sink low to sleep and drop only when
knocked out. POSES=<stage_poses.json> PX=165 gives Critter Catch's moves; "stand" is the 72-picture standing loop."""
import math, os, sys
sys.path.insert(0, "/tmp/tk")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import tfloat as C
from brick_film import keyed, ez, cl, N, SIDE, played, stand_beat, chan, mix, SLOTS, TURNED
from tfilm import Film

tau, pi = math.tau, math.pi
Z = (0.0, 0.0)


def base(a):
    X = dict(sx=1.0, sy=1.0, tilt=0.0, lift=0.0, along=0.0, turn=0.0, floor=0.0)
    p = {"root": (0, 0, 0, 0, 0, 0), "beat": 0.0, "wave": 0.0, "amp": 0.0, "arms": {-1: Z, 1: Z}, "tail": Z, "eyes": "open", "mouth": "shut", "blink": 0, "look": (.25, 0) if a in SIDE else (0, 0)}
    return p, X


def flap(m, p, X, ph, big=1.0):
    """ph = wing-beats so far. Wings (or the bell and its threads) beat, and it bobs with each one."""
    s = math.sin(tau * ph)
    p["beat"] = p["beat"] + .75 * big * s
    p["wave"], p["amp"] = tau * ph, .22 * big
    X["lift"] += 3.5 * big * (1 + math.sin(tau * ph - 1.2))
    if m.kind == "lunatide":
        X["sy"], X["sx"] = X["sy"] * (1 - .05 * big * s), X["sx"] * (1 + .03 * big * s)


def move(m, a, i):
    n = N[a]
    u = i / n
    p, X = base(a)
    ray = m.kind == "auroray"
    if a == "idle":  # (the layout below gives the beat) a look to each side
        p["look"] = (.6 * math.sin(tau * u), 0)
        X["turn"] = .30 * math.sin(tau * u)
        p["tail"] = (.4 * math.sin(tau * u + 1), 0)
    elif a == "walk":  # gliding forward on slow beats, leaning into it
        X["tilt"] = 8
        p["tail"] = (.3 * math.sin(tau * u), .3)
        flap(m, p, X, i / 8)
    elif a == "run":  # fast beats, tipped well forward, tail streaming
        X["tilt"] = 22
        p["tail"] = (.2 * math.sin(tau * 2 * u), .7)
        p["mouth"] = "open"
        flap(m, p, X, i / 4, 1.25)
    elif a == "jump":  # gathers itself (wings up), one hard downbeat throws it higher, wings spread to come down
        c = chan({"sy": [(0, 1), (.19, .86), (.27, 1.12), (.70, 1.05), (.78, .90), (.90, 1.03), (1, 1)], "sx": [(0, 1), (.19, 1.08), (.27, .94), (.70, .98), (.78, 1.06), (.90, .99), (1, 1)],
                  "beat": [(0, 0), (.19, .9), (.30, -1.0), (.50, .6), (.70, -.6), (.85, .3), (1, 0)]}, u)
        X["sy"], X["sx"] = c["sy"], c["sx"]
        p["beat"] = c["beat"]
        p["amp"], p["wave"] = .15, tau * u
        p["tail"] = (0, .8 * math.sin(pi * u))
        p["mouth"] = "open" if .25 < u < .75 else "shut"
        p["eyes"] = "happy" if .3 < u < .7 else "open"
    elif a == "wave":  # one wing (or arm) lifted and waggled
        k = ez(cl(i / 4))
        wag = math.sin(tau * (i - 4) / 4) if i >= 4 else 0.0
        p["arms"] = {-1: (.25 * k, (.95 if ray else 1.9) * k + (.30 if ray else .45) * wag * k), 1: Z}
        p["root"] = (0, 0, 0, 0, 0, .10 * k)
        p["beat"] = .15 * math.sin(tau * i / 8)
        p["amp"], p["wave"] = .12, tau * i / 8
        p["mouth"] = "smile" if k > .5 else "shut"
        p["eyes"] = "happy" if k > .9 else "open"
        X["lift"] = 3
    elif a == "dance":  # swaying from side to side, wings (arms) up in turn, a little rise on each beat
        s2 = math.sin(tau * 2 * u)
        hop = abs(s2)
        p["root"] = (0, 0, 0, 0, 0, .22 * s2)
        X["turn"] = .35 * math.sin(tau * u)
        X["lift"] = 3 + 6 * hop
        p["arms"] = {s: (0, (.35 if ray else .9) * (1 + s * s2)) for s in (-1, 1)}
        p["amp"], p["wave"] = .25, tau * 4 * u
        p["tail"] = (.6 * s2, .3)
        p["mouth"] = "smile"
        p["eyes"] = "happy" if hop > .6 else "open"
    elif a == "sleep":  # the user's rule: flyers come down to sleep. Auroray lies back on the floor, wings spread flat;
        # Lunatide settles its bell on the floor with its threads fanned out round it. Eyes shut, slow breaths
        k = ez(cl(i / 4))
        br = math.sin(tau * (i - 4) / 6.0) if i >= 4 else 0.0
        X["floor"] = k
        X["sy"], X["sx"] = 1 - .04 * k + .02 * br * k, 1 + .03 * k - .01 * br * k
        if ray:
            p["root"] = (0, 0, 0, 0, -1.40 * k, 0)  # (tipped back about its own middle: a flat ray cannot use the picture's tilt)
            p["beat"] = .12 * k + .05 * br * k
            p["tail"] = (.6 * k, .5 * k)
        else:
            p["beat"] = 3.2 * k + .15 * br * k
            p["tail"] = (0, 3.0 * k)
            p["arms"] = {s: (0, 1.25 * k) for s in (-1, 1)}
            p["root"] = (0, 0, 0, 0, .10 * k, .05 * k)
        p["eyes"] = "shut" if k > .4 else "open"
        p["mouth"] = "open" if (k > .9 and br > .4) else "shut"
    elif a == "guard":  # wings (arms) drawn forward round itself, low and wary
        b = math.sin(tau * u)
        p["arms"] = {s: ((1.0 if ray else 1.2) + .05 * b, .15 if ray else .5) for s in (-1, 1)}
        p["root"] = (0, 0, 0, 0, .10, 0)
        p["beat"] = -.15 + .08 * b
        p["amp"], p["wave"] = .10, tau * u
        X["lift"] = 2 + 1.5 * b
    elif a == "punch":  # a wing slap (Lunatide: a lash of its arm): drawn back, then swung hard forward as it darts in
        c = chan({"back": [(0, 0), (.22, 1), (.38, 0), (1, 0)], "go": [(0, 0), (.24, 0), (.44, 1), (.62, .9), (1, 0)]}, u)
        p["arms"] = {1: (-.7 * c["back"] + 1.45 * c["go"], .25 * c["back"] + .2), -1: (-.3 * c["go"], .3 * c["go"])}
        p["root"] = (0, 0, 0, -.35 * c["back"] + .45 * c["go"], .12 * c["go"], 0)
        p["beat"] = .3 * c["back"] - .3 * c["go"]
        p["tail"] = (0, .8 * c["go"])
        X["along"] = 16 * c["go"] - 5 * c["back"]
        X["tilt"] = 10 * c["go"] - 6 * c["back"]
        X["lift"] = 3
        p["mouth"] = "open" if .3 < u < .7 else "shut"
    elif a == "hit":  # knocked back, wings flung up
        k = math.sin(pi * cl(u * 1.15))
        X["along"], X["tilt"] = -8 * k, -12 * k
        X["sy"], X["sx"] = 1 - .06 * k, 1 + .04 * k
        p["beat"] = .9 * k
        p["tail"] = (0, -.5 * k)
        p["eyes"], p["mouth"] = "hurt", "open"
    elif a == "dodge":  # a quick dart up and back
        k = math.sin(pi * cl(u * 1.1))
        X["along"], X["lift"], X["tilt"] = -10 * k, 7 * k, -14 * k
        p["beat"] = -.7 * k
        p["tail"] = (0, .6 * k)
    elif a == "ko":  # it tips over backwards and drops to the ground, where it lies with its wings limp
        t = cl(i / 6)
        over = keyed([(0, 0), (.45, 1.10), (.72, .95), (1, 1.0)], t)
        if ray:
            p["root"] = (0, 0, 0, .25 * over, -1.42 * over, 0)
        else:
            X["tilt"] = -84 * over
        X["floor"] = ez(cl(t / .7))
        X["along"] = -8 * over
        p["beat"] = .5 * math.sin(pi * t) - .1 * over
        p["tail"] = (.5 * over, -.3 * over)
        p["arms"] = {s: (0, .25 * over) for s in (-1, 1)}
        p["eyes"] = "hurt" if t < .5 else "out"
        p["mouth"] = "open"
    elif a == "cheer":  # a happy twirl upward, wings thrown high
        hop = math.sin(pi * cl((u - .12) / .68)) if .12 < u < .80 else 0.0
        X["lift"] = 3 + 13 * hop
        X["turn"] = tau * ez(cl((u - .12) / .68))
        up = ez(cl(u / .2)) * ez(cl((1 - u) / .2))
        p["beat"] = .85 * up + .15 * math.sin(tau * 3 * u)
        p["arms"] = {s: (0, (.2 if ray else 1.6) * up) for s in (-1, 1)}
        p["amp"], p["wave"] = .2, tau * 3 * u
        p["tail"] = (.5 * math.sin(tau * 2 * u), .5 * up)
        p["mouth"] = "smile"
        p["eyes"] = "happy" if hop > .3 else "open"
    return p, X


def layout(m, a, i):
    """The games' picture layouts; the idle is this film's own so that the wings keep beating in it:
    0-7 one slow beat (a loop), 8-23 the look to each side over two beats, 24-25 the first picture with eyes shut."""
    if a != "idle":
        return played(move, 6.0)(m, a, i)
    if 8 <= i < 24:
        p, X = move(m, "idle", (i - 8) * 26 / 16)
        flap(m, p, X, (i - 8) / 8, .8)
        p["blink"] = 1 if i in (15, 16) else 0
    else:
        p, X = base("idle")
        flap(m, p, X, (i / 8) if i < 8 else 0.0, .8)
        if i >= 24:
            p["eyes"], p["blink"] = "shut", 1
    return p, X


def stand_move(m, i):
    """Waiting in Critter Catch: hovering on slow beats, looking each way."""
    B = stand_beat(i)
    p, X = base("idle")
    X["turn"] = .55 * B["body"]
    p["root"] = (0, 0, 0, 0, 0, .10 * (B["yaw"] - B["body"]))
    p["tail"] = (.4 * B["shift"] + .5 * B["flick"], .3 * B["flick"])
    p["look"] = (B["look"], 0)
    p["blink"] = 1 if B["blink"] else 0
    flap(m, p, X, i / 8, .8)
    return p, X


def own_move(m, a, i):
    n = SLOTS[a]
    t = i / (n - 1)
    p, X = base("idle")
    ray = m.kind == "auroray"
    out = lambda v: {s: (0, v * (.25 if ray else 1.0)) for s in (-1, 1)}
    if a == "spawn":  # it swoops in tumbling, then steadies on a few quick beats
        c = chan({"tilt": [(0, -360), (.58, -14), (.70, 6), (.84, -2), (1, 0)], "sy": [(0, 1.05), (.55, 1.04), (.66, .90), (.80, 1.04), (.92, .99), (1, 1)],
                  "sx": [(0, .97), (.55, .975), (.66, 1.06), (.80, .98), (.92, 1.005), (1, 1)], "big": [(0, 1.3), (.6, 1.2), (1, .8)]}, t)
        X.update(tilt=c["tilt"], sy=c["sy"], sx=c["sx"])
        flap(m, p, X, i / 4, c["big"])
        p["mouth"] = "open" if t < .7 else "shut"
        p["eyes"] = "happy" if t < .6 else "open"
    elif a == "call":  # it stretches up, wings high, and calls
        c = math.sin(pi * t) ** .8
        X["sy"], X["sx"] = 1 + .06 * c, 1 - .03 * c
        p["root"] = (0, 0, 0, 0, -.22 * c, 0)
        p["arms"] = out(1.2 * c)
        flap(m, p, X, i / 4, .8)
        p["beat"] += .5 * c
        p["mouth"] = "open" if c > .4 else "shut"
        p["eyes"] = "happy" if c > .6 else "open"
    elif a == "alarm":  # 0-3 a start, wings thrown up; 4-7 staring up, trembling (a loop)
        k = ez(cl(i / 3))
        sh = math.sin(tau * (i - 4) / 4) if i >= 4 else 0.0
        p["root"] = (0, 0, 0, 0, -.20 * k, .04 * sh)
        X["sy"], X["sx"] = 1 + .05 * k, 1 - .03 * k
        flap(m, p, X, (i / 4) if i < 4 else (i - 4) / 4, .6)
        p["beat"] += .45 * k
        p["look"] = (0, .6 * k)
        p["mouth"] = "open" if k > .3 else "shut"
    elif a == "flail":  # held in the light: it beats one wing, then the other, and rocks (a loop)
        f = tau * i / n
        p["arms"] = {s: (.3 * math.cos(f), (.5 if ray else 1.1) * (.5 + .5 * s * math.sin(f))) for s in (-1, 1)}
        p["root"] = (0, 0, 0, .2 * math.sin(f), 0, .22 * math.sin(f))
        X["tilt"] = 14 * math.sin(f + .4)
        p["tail"] = (.8 * math.sin(f), .4)
        p["amp"], p["wave"] = .3, 2 * f
        p["eyes"], p["mouth"] = "hurt", "open"
        X["lift"] = 3
    elif a == "burst":  # out of the broken Basket: wings flung wide, a good shake, and steady again
        shake = math.sin(tau * 2 * (t - .46) / .36) * math.sin(pi * (t - .46) / .36) if .46 < t < .82 else 0.0
        c = chan({"up": [(0, .6), (.12, 1.0), (.30, .7), (.45, 0), (1, 0)], "sy": [(0, .94), (.12, 1.08), (.28, 1.04), (.40, .92), (.52, 1.03), (.62, 1), (1, 1)],
                  "sx": [(0, 1.04), (.12, .955), (.28, .975), (.40, 1.05), (.52, .99), (.62, 1), (1, 1)]}, t)
        X.update(sy=c["sy"], sx=c["sx"], turn=.5 * shake)
        p["root"] = (0, 0, 0, 0, 0, .25 * shake)
        p["arms"] = out(1.3 * c["up"])
        flap(m, p, X, i / 4, .8)
        p["beat"] += .6 * c["up"]
        p["tail"] = (.8 * shake, .2)
        p["blink"] = 1 if abs(shake) > .25 else 0
        p["mouth"] = "open" if t < .34 else "shut"
        p["eyes"] = "happy" if t < .3 else "open"
    elif i <= 7:  # look: a glance each way
        g = keyed([(0, 0), (.30, .40), (.62, -.34), (1, 0)], i / 7)
        X["turn"] = .55 * g
        p["look"] = (cl(g * 2.2, -1, 1), 0)
        p["root"] = (0, 0, 0, 0, 0, .10 * g)
        flap(m, p, X, i / 7, .8)
    else:  # 8-14: it turns to bolt, ending in the run's first picture, mirrored
        w = ez((i - 7) / 7)
        flap(m, p, X, 1.0, .8)
        Pr, Xr = move(m, "run", 0)
        p, X = mix(p, Pr, w), mix(X, Xr, w)
        p["look"] = (-.6 * math.sin(pi * w) + Pr["look"][0] * w, 0)
        p["mouth"] = "open" if w > .6 else "shut"
        p["eyes"] = "open"
        X["turn"] = TURNED * w
    return p, X


F = Film(C, move, stand_move, own_move, scale=1.0, mid=1.0, fur=None, layout=layout)
shape = F.shape

if __name__ == "__main__":
    F.main()
