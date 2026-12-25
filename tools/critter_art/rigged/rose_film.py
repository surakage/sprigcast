"""rose_film.py <kind> <out dir> [move[/i...],...]: every picture of every move for Inchrose, Cocoonrose and Monarose
(rose.py), in the app's frame, laid out the way the games play them.

One list of moves serves all three: each move is a set of eased channels (how coiled, how tall, how far forward, the
sway, the head, a wave, a flutter ...) and each body answers them its own way:
  Inchrose measures its way along: the tail end slides up to the head and the back loops high, then the front reaches
  out. It rears up to look, wave (with its whole bud), guard and strike, curls into a ring to sleep.
  Cocoonrose has no legs: it wobble-hops on its foot, bows and bashes with its whole pod, and waves its leaf.
  Monarose hovers: its wings beat all the time (spread to the viewer in front moves, raised over its back in side
  moves, as a butterfly's are in flight), it waves a front leg and buffets with its wings.
STAGE=1 PX=165: Critter Catch's moves (idle, spawn, call, alarm, flail, burst, look, run, stand)."""
import math, os, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np
import rose as C
from rose import NJ, SL

tau, pi = math.tau, math.pi
ART = .0112
N = dict(idle=26, walk=16, run=16, jump=16, wave=16, dance=32, sleep=12, guard=8, punch=10, hit=6, dodge=6, ko=14, cheer=16)
SLOTS = dict(spawn=17, call=9, alarm=8, flail=8, burst=17, look=15)
STAND = 72
SIDE = ("walk", "run", "guard", "punch", "hit", "dodge", "ko")
PX = int(os.environ.get("PX", "150"))
W, H = round(4.6 * PX / 4) * 4, round(3.4 * PX / 4) * 4
TURNED = -(1.0 + .40)
TOP = 2.72
HOVER = .42
STANDS = .20  # how far Monarose's feet hang above the ground in its rest pose: standing, it is set down by this
BACK = -1.15  # Monarose's wings in side moves: raised over its back
REST = dict(arch=0.0, up=0.0, fwd=0.0, sway=0.0, yaw=0.0, nod=0.0, tilt=0.0, arm=0.0, armph=0.0, flap=0.0, wf=0.0, wa=.38, curl=0.0, limp=0.0, lx=0.0, ly=0.0, blink=0.0,
            mouth=0.0, sx=1.0, sy=1.0, lift=0.0, along=0.0, gt=0.0, turn=0.0, z=0.0, eyes="open")


def cl(x, a=0.0, b=1.0):
    return max(a, min(b, x))


def ez(w):
    w = cl(w)
    return w * w * (3 - 2 * w)


def keyed(keys, u):
    for (u0, v0), (u1, v1) in zip(keys[:-1], keys[1:]):
        if u <= u1:
            w = (u - u0) / (u1 - u0)
            return v0 + (v1 - v0) * w * w * w * (w * (6 * w - 15) + 10)
    return keys[-1][1]


def roty(a):
    c, s = math.cos(a), math.sin(a)
    return np.array([[c, 0, s], [0, 1, 0], [-s, 0, c]], np.float32)


def rotz(a):
    c, s = math.cos(a), math.sin(a)
    return np.array([[c, -s, 0], [s, c, 0], [0, 0, 1]], np.float32)


def chans(kind, a, i):
    """The channels of move a at picture i (i may fall between pictures)."""
    c = dict(REST)
    fly, pod, worm = kind == "monarose", kind == "cocoonrose", kind == "inchrose"
    n = N.get(a) or SLOTS.get(a) or STAND
    u = i / n
    if a in SIDE:
        c["wf"], c["lx"] = BACK, .25
    beat4 = math.sin(tau * 4 * u)
    c["flap"] = beat4 if fly else 0.0
    if a == "idle":
        br = math.sin(tau * u)
        c.update(z=.010 * br, sway=.05 * math.sin(tau * u), yaw=.16 * math.sin(tau * u), tilt=.08 * math.sin(tau * u + 1), lx=.3 * math.sin(tau * u), up=.06 * (.5 - .5 * math.cos(tau * u)) if worm else 0.0,
                 eyes="shut" if 11.5 <= i < 13.5 else "open")
        if pod:
            c.update(flap=.5 * math.sin(tau * 2 * u), arm=.12 * (.5 - .5 * math.cos(tau * u)))
        if fly:
            c.update(flap=math.sin(tau * 26 / 4 * u), z=.035 * br)
    elif a == "walk":
        if worm:  # one measure: the tail comes up to the head and the back loops, then the front reaches out along the ground
            reach = math.sin(pi * (u - .5) / .5) if u > .5 else 0.0
            c.update(arch=.5 - .5 * math.cos(tau * u), up=.20 * reach, fwd=.18 * reach, nod=-.10 * reach + .08 * (.5 - .5 * math.cos(tau * u)))
        elif pod:  # a wobble from side to side with a little hop on each
            h = abs(math.sin(tau * u))
            c.update(sway=.55 * math.sin(tau * u), lift=4.5 * h, arch=.28 * (1 - h) ** 2, fwd=.12, flap=math.sin(tau * 2 * u - .8), tilt=-.10 * math.sin(tau * u))
        else:
            c.update(fwd=.22, z=.04 * math.sin(tau * 2 * u), nod=.05, sway=.06 * math.sin(tau * u))
    elif a == "run":
        if worm:  # two quick measures, a small spring off each
            v = (2 * u) % 1.0
            reach = math.sin(pi * (v - .5) / .5) if v > .5 else 0.0
            c.update(arch=.62 * (.5 - .5 * math.cos(tau * v)), up=.26 * reach, fwd=.26 * reach, lift=6 * reach, nod=-.12 * reach, mouth=1.0 * (reach > .3))
        elif pod:
            h = abs(math.sin(tau * u))
            c.update(sway=.45 * math.sin(tau * u), lift=11 * h, arch=.40 * (1 - h) ** 2, fwd=.34, up=.3 * h, flap=math.sin(tau * 2 * u - .8), mouth=1.0)
        else:
            c.update(fwd=.60, z=.05 * math.sin(tau * 2 * u), nod=-.20, wa=.50, lift=4 + 2 * math.sin(tau * 2 * u), mouth=1.0)
    elif a == "jump":
        cr = keyed([(0, 0), (.22, 1), (.34, 0), (.72, 0), (.84, .8), (1, 0)], u)
        air = cl((u - .26) / .50)
        hgt = math.sin(pi * air) if 0 < air < 1 else 0.0
        c.update(arch=.8 * cr, up=.7 * hgt, nod=.10 * cr - .12 * hgt, lift=58 * hgt, sy=1 - .08 * cr + .06 * hgt, sx=1 + .06 * cr - .04 * hgt, eyes="happy" if hgt > .5 else "open", mouth=1.0 * (hgt > .2),
                 arm=.6 * hgt if pod else 0.0, wa=.55)
    elif a == "wave":
        up = keyed([(0, 0), (.18, 1), (.82, 1), (1, 0)], u)
        c.update(arm=up, armph=tau * 3 * u, tilt=.10 * up * math.sin(tau * 1.5 * u), yaw=-.08 * up, eyes="shut" if i in (1, 15) else "happy" if .30 < u < .80 else "open", mouth=1.0 * (.2 < u < .84))
    elif a == "cheer":
        hop = max(0.0, math.sin(tau * 2 * u))
        c.update(up=.75 + .25 * hop, arm=1.0, armph=tau * 4 * u, tilt=.12 * math.sin(tau * 2 * u), lift=9 * hop, sy=1 + .04 * math.sin(tau * 2 * u), sx=1 - .03 * math.sin(tau * 2 * u), eyes="happy", mouth=1.0, wa=.55)
    elif a == "dance":
        bob = abs(math.sin(tau * 2 * u))
        c.update(sway=.8 * beat4, arch=.25 * bob, up=.45, tilt=.20 * beat4, yaw=.12 * beat4, lift=5 * bob, sy=1 - .05 * bob + .03, sx=1 + .035 * bob - .02, eyes="happy", mouth=1.0,
                 arm=.5 if pod else 0.0, armph=tau * 4 * u, turn=min(1.0, (i - 16 + .5) / 15) * tau if i >= 16 else 0.0)
    elif a == "sleep":
        k = ez(cl(i / 2))  # down on the floor by picture 2 (the floor test for flyers)
        br = math.sin(tau * 2 * u)
        c.update(curl=k, nod=.22 * k, tilt=.12 * k, eyes="shut" if i >= 2 else "half", sy=1 + .025 * br * k, sx=1 - .012 * br * k, flap=0.0)
    elif a == "guard":
        rock = math.sin(tau * u)
        c.update(up=.50, fwd=-.12 + .03 * rock, nod=.16 + .02 * rock, arch=.15, wa=.20, wf=BACK + .25)
    elif a == "punch":
        back = keyed([(0, 0), (.22, 1), (.36, 0), (1, 0)], u)
        go = keyed([(0, 0), (.24, 0), (.42, 1), (.62, 1), (1, 0)], u)
        c.update(up=.95 * back + (.10 if worm else .25) * go, fwd=-.45 * back + 1.0 * go, nod=-.22 * back + .45 * go, along=17 * go - 5 * back, sx=1 + .06 * go - .04 * back, sy=1 - .04 * go + .04 * back,
                 mouth=1.0 * (go > .3), arch=.25 * back)
        if fly:  # the buffet: wings drawn right back, then swept forward together
            c.update(wf=BACK - .30 * back + 1.75 * go, wa=.10, nod=-.10 * back + .15 * go, fwd=-.30 * back + .55 * go)
        if pod:
            c.update(arm=.5 * back, eyes="shut" if .40 < u < .66 else "open")
    elif a == "hit":
        k = math.sin(pi * cl(u * 1.15))
        c.update(fwd=-.5 * k, up=.25 * k, nod=-.25 * k, tilt=-.2 * k, eyes="hurt", mouth=1.0, along=-8 * k, gt=-5 * k)
    elif a == "dodge":
        k = math.sin(pi * u)
        c.update(arch=.8 * k, fwd=-.45 * k, nod=.15 * k, along=-9 * k, sy=1 - .10 * k, sx=1 + .06 * k, mouth=1.0 * (i > 3), wf=BACK - .25 * k)
    elif a == "ko":
        t = min(i, 6) / 6
        over = ez(cl(t / .7))
        air = math.sin(pi * cl(t / .7)) if t < .7 else 0.0
        c.update(limp=over, lift=12 * air, along=-12 * over, gt=-6 * air, eyes="hurt" if i < 2 else "out", mouth=1.0 * (air > .2), flap=c["flap"] * (1 - over), up=.3 * air)
    # ---- Critter Catch's own
    elif a == "spawn":
        t = i / (n - 1)
        c.update(up=keyed([(0, .8), (.5, .7), (.62, .2), (1, 0)], t), arm=keyed([(0, .9), (.5, .8), (.70, .2), (1, 0)], t), armph=tau * 2 * t, arch=keyed([(0, 0), (.55, 0), (.68, .8), (.84, 0), (1, 0)], t),
                 sy=keyed([(0, 1.05), (.55, 1.04), (.68, .91), (.82, 1.035), (.92, .99), (1, 1)], t), sx=keyed([(0, .97), (.55, .975), (.68, 1.06), (.82, .98), (.92, 1.005), (1, 1)], t),
                 nod=keyed([(0, -.16), (.55, -.05), (.68, .16), (.84, -.04), (1, 0)], t), mouth=1.0 * (t < .75), eyes="happy" if t < .6 else "open", gt=keyed([(0, -3), (.6, 2), (.75, 0), (1, 0)], t),
                 flap=math.sin(tau * 4 * t) * (1 - ez((t - .8) / .2)) if fly else 0.0)
    elif a == "call":
        t = i / (n - 1)
        c.update(nod=keyed([(0, 0), (.14, .07), (.42, -.34), (.68, -.30), (1, 0)], t), up=keyed([(0, 0), (.42, .55), (.68, .50), (1, 0)], t), arm=keyed([(0, 0), (.42, .5), (.7, .5), (1, 0)], t) if pod else 0.0,
                 sy=keyed([(0, 1), (.14, .975), (.42, 1.04), (.7, 1.03), (1, 1)], t), sx=keyed([(0, 1), (.14, 1.015), (.42, .975), (.7, .98), (1, 1)], t), mouth=1.0 * (.26 < t < .80),
                 eyes="happy" if .3 <= t <= .8 else "open", flap=math.sin(tau * 2 * t) * math.sin(pi * t) if fly else 0.0)
    elif a == "alarm":
        k = ez(min(1.0, i / 3))
        over = math.sin(pi * min(1.0, i / 3)) * .5
        sh = math.sin(tau * (i - 4) / 4) if i >= 4 else 0.0
        c.update(nod=-.30 * k - .06 * over, up=.40 * k + .15 * over, sway=.07 * sh, gt=.9 * sh - 3 * k, ly=.5 * k, mouth=1.0 * (k > .3), arch=.10 * k, sy=1 + .05 * over, sx=1 - .025 * over,
                 flap=sh if i >= 4 else 0.0, wa=.20, arm=.4 * k if pod else 0.0, armph=tau * (i - 4) / 4)
    elif a == "flail":
        f = tau * i / n
        c.update(sway=.55 * math.sin(f), arm=.8, armph=2 * f, up=.5, tilt=.15 * math.sin(f + .4), nod=-.12, eyes="hurt", mouth=1.0, gt=4 * math.sin(f), flap=math.sin(2 * f), wa=.55, arch=.2 + .2 * math.cos(f))
    elif a == "burst":
        t = i / (n - 1)
        shake = math.sin(tau * 2 * (t - .46) / .36) * math.sin(pi * (t - .46) / .36) if .46 < t < .82 else 0.0
        c.update(up=keyed([(0, .5), (.12, 1), (.28, .8), (.40, 0), (1, 0)], t), arm=keyed([(0, .6), (.12, 1), (.28, .8), (.42, 0), (1, 0)], t), armph=tau * 2 * t,
                 arch=keyed([(0, 0), (.32, 0), (.41, .8), (.52, 0), (1, 0)], t), sy=keyed([(0, .95), (.12, 1.06), (.28, 1.03), (.40, .93), (.52, 1.02), (.62, 1), (1, 1)], t),
                 sx=keyed([(0, 1.03), (.12, .965), (.28, .98), (.40, 1.05), (.52, .99), (.62, 1), (1, 1)], t), yaw=.30 * shake, sway=.40 * shake, tilt=.12 * shake, mouth=1.0 * (t < .32),
                 eyes="happy" if t < .3 else ("shut" if abs(shake) > .25 else "open"), flap=(math.sin(tau * 4 * t) * (1 - ez((t - .85) / .15))) if fly else .6 * shake, wa=.5)
    elif a == "look":
        if i <= 7:
            g = keyed([(0, 0), (.30, .42), (.62, -.36), (1, 0)], i / 7)
            c.update(yaw=g, tilt=.10 * g, lx=cl(g * 2.2, -1, 1), up=.25 * math.sin(pi * i / 7), sway=.10 * g, flap=math.sin(tau * 2 * i / 7) * ez(i / 3) if fly else 0.0)
        else:  # it turns to bolt, ending exactly in the run's first picture, mirrored (facing screen-left)
            w = ez((i - 7) / 7)
            r = chans(kind, "run", 0)
            for k in ("sway", "yaw", "tilt", "lx", "gt"):
                r[k] = -r[k]
            c = {k: (v + (r[k] - v) * w if isinstance(v, float) else (r[k] if w > .5 else v)) for k, v in c.items()}
            c.update(turn=TURNED * w, lx=-.6 * math.sin(pi * w) + r["lx"] * w, flap=c["flap"] if fly else 0.0)
    elif a == "stand":
        u = i / STAND
        turn = [(0, 0), (.13, 0), (.27, .30), (.42, .36), (.58, -.24), (.72, -.30), (.88, 0), (1, 0)]
        yaw = keyed(turn, u)
        eye = keyed([(max(0.0, w - .035), v) for w, v in turn], u)
        body = keyed([(min(1.0, w + .03), v) for w, v in turn], u)
        br, wake, b1, b2 = math.sin(tau * 2 * u), math.sin(pi * u) ** 2, round(.19 * STAND), round(.50 * STAND)
        flick = math.exp(-((u - .80) * STAND / 2.2) ** 2)
        c.update(yaw=.9 * yaw, tilt=.14 * yaw, z=.008 * br, sway=.05 * math.sin(tau * u) + .10 * body, lx=cl((eye - yaw) * 6 + eye * 1.1, -1, 1), eyes="shut" if i in (b1, b1 + 1, b2, b2 + 1) else "open",
                 sy=1 + .008 * br, sx=1 - .004 * br, up=.10 * wake if worm else 0.0, arm=.30 * flick if pod else 0.0, armph=tau * 6 * u,
                 flap=math.sin(tau * 18 * u) if fly else (.4 * math.sin(tau * 3 * u) * wake if pod else 0.0))
        if fly:
            c["z"] = .03 * math.sin(tau * 3 * u)
    return c


# ------------------------------------------------------------- each body's answer
def _spine(m, yn, yt, rear=0.0, nb=0.0, side=0.0):
    """Inchrose's joints: neck at yn, tail at yt (both on the ground), the back looped up as high as its length needs;
    rear lifts the front of it up off the ground."""
    L = NJ * SL
    Z0 = m.J[0][2]

    def curve(h):
        def f(t):
            w = max(0.0, 1 - t / .45) ** 2 * rear
            return (side * .30 * w, yn + (yt - yn) * t + nb * w, Z0 + h * math.sin(pi * t) ** 1.4 + .66 * w)
        return f

    def length(h):
        P = np.array([curve(h)(t) for t in np.linspace(0, 1, 120)])
        return float(np.linalg.norm(np.diff(P, axis=0), axis=1).sum())
    lo, hi = 0.0, 1.2
    if length(0.0) >= L:
        h = 0.0
    else:
        for _ in range(22):
            mid = (lo + hi) / 2
            lo, hi = (mid, hi) if length(mid) < L else (lo, mid)
        h = (lo + hi) / 2
    return C.chain(curve(h), n=240)


def _ring(m):
    Z0, r, cy = m.J[0][2], .225, m.mid_y
    return C.chain(lambda t: (r * math.sin(t * 6.1), cy - r * math.cos(t * 6.1) * (1 - .10 * t), Z0), n=240)


def act(m, c, a=""):
    kind = m.kind
    eyes = c["eyes"]
    p = {"look": (cl(c["lx"], -1, 1), c["ly"]), "blink": 1 if eyes == "shut" else 0, "eyes": eyes, "mouth": "open" if c["mouth"] > .5 else "shut"}
    X = dict(sx=c["sx"], sy=c["sy"], tilt=c["gt"], lift=c["lift"], along=c["along"], turn=c["turn"])
    wv = math.sin(c["armph"])
    if kind == "inchrose":
        L = NJ * SL
        D = L * (1 - .46 * c["arch"])
        up = max(c["up"], .85 * c["arm"])
        yn, yt = m.mid_y - D / 2 - .30 * c["fwd"], m.mid_y + D / 2
        J = _spine(m, yn, yt, rear=up, nb=.12 * up - .10 * max(0.0, c["fwd"]) * up, side=c["sway"] + .25 * c["arm"] * wv)
        if c["curl"] > 0:
            Rg, k = _ring(m), c["curl"]
            mixd = [J[j] * (1 - k) + Rg[j] * k for j in range(NJ + 1)]
            ss = np.linspace(0, 1, NJ + 1)
            J = C.chain(lambda t: tuple(np.interp(t, ss, [q[d] for q in mixd]) for d in range(3)), n=240)
        p["spine"] = J
        p["head"] = (c["yaw"] + .5 * c["curl"], c["nod"] + .25 * c["limp"], c["tilt"] + .30 * c["arm"] * wv + 1.15 * c["limp"])
        p["z"] = c["z"]
        X["sy"] *= 1 - .06 * c["limp"]
    elif kind == "cocoonrose":
        lp = c["limp"]
        p["root"] = (0, 0, c["z"], 0, .50 * c["fwd"] + .22 * c["arch"] - .10 * c["up"], .30 * c["sway"] + 1.45 * lp + .16 * c["curl"])
        p["bend"] = (.25 * c["fwd"] + .12 * c["arch"] + .10 * c["curl"], .22 * c["sway"])
        p["head"] = (c["yaw"] * .7, c["nod"] * .8, c["tilt"])
        p["stem"] = (.35 * c["arch"] - .25 * c["up"] + .3 * c["fwd"], -.30 * c["sway"] - .35 * c["arm"] + .55 * c["curl"] + .5 * lp)
        p["leaf"] = (.35 * c["flap"], -.85 * c["arm"] + .45 * c["arm"] * wv + .9 * c["curl"] + .8 * lp - .2 * c["up"])
        X["sy"] *= (1 + .06 * c["up"]) * (1 - .09 * c["arch"])
        X["sx"] *= 1 + .06 * c["arch"] - .03 * c["up"]
    else:
        lp, cu = c["limp"], c["curl"]
        down = max(lp, cu)
        fold = c["wf"] + c["wa"] * c["flap"]
        fold = fold * (1 - cu) + (-1.38) * cu
        fold = fold * (1 - lp) + (.10) * lp
        p["root"] = (0, -.14 * c["fwd"], c["z"] + .06 * c["up"] - .07 * c["arch"] - .20 * down, 0, .32 * c["fwd"] + .18 * c["arch"] - .08 * c["up"] - 1.30 * lp, .22 * c["sway"] + .10 * cu)
        p["wings"] = {("u", s): fold for s in (-1, 1)}
        p["wings"].update({("l", s): fold * .9 - .10 * c["wa"] * math.cos(c["flap"] * 1.5) for s in (-1, 1)})
        p["belly"] = .45 * c["arch"] - .25 * c["up"] + .12 * c["flap"] * c["wa"] + .3 * c["fwd"] * (c["fwd"] > 0) - .4 * lp
        p["head"] = (c["yaw"], c["nod"] + .20 * cu - .3 * lp, c["tilt"])
        p["feelers"] = {s: (.25 * c["up"] - .25 * c["arch"] + .5 * down, .30 * c["arch"] + .08 * c["flap"] + .5 * down) for s in (-1, 1)}
        k = c["arm"]
        p["arm"] = {-1: (-.12 - .10 * k - .05 * k * wv, -.08 - .05 * k, -.18 + .36 * k + .03 * k * wv), 1: (.12, -.08, -.18 + .10 * c["up"])}
        if a == "cheer" or a in ("spawn", "burst", "flail"):
            p["arm"][1] = (.12 + .10 * k + .05 * k * wv, -.08 - .05 * k, -.18 + .36 * k - .03 * k * wv)
        if a in ("guard", "punch"):
            p["arm"] = {s: (s * .08, -.20, .02) for s in (-1, 1)}
        p["feet"] = .25 * c["flap"] * c["wa"] + .5 * c["fwd"] - .4 * c["arch"]
        p["ground"] = down > .5
    return p, X


def frame_c(kind, a, i):
    """The channels of picture i of move a, laid out the way the games play the film (see critter-film-layout)."""
    if a == "idle":
        if i < 8 or i >= 24:
            c = chans(kind, "idle", 0.0)
            if i >= 24:
                c["eyes"] = "shut"
            else:
                b = .5 - .5 * math.cos(tau * i / 8)
                c["sy"], c["sx"] = c["sy"] * (1 + .014 * b), c["sx"] * (1 - .007 * b)
                if kind == "monarose":  # still on the wing: the smallest beat
                    c["flap"], c["wa"] = math.sin(tau * i / 4), .34
            return c
        return chans(kind, "idle", (i - 7) * 26 / 17)
    if a == "jump":
        c = chans(kind, a, i)
        c["lift"] = 0.0
        return c
    if a == "wave" and i >= 4:
        return chans(kind, a, 4.8 + 4.0 * (.5 - .5 * math.cos(tau * (i - 4) / 12)))
    if a == "sleep" and i >= 4:
        return chans(kind, a, 4 + (i - 4) * 6.0 / 8)
    return chans(kind, a, i)


def shape(m, a, i):
    c = frame_c(m.kind, a, i)
    if m.kind == "monarose" and a in ("walk", "idle", "guard", "stand", "call", "alarm", "wave", "dodge", "hit"):
        c["wa"] = min(c["wa"], .10)  # on its feet the wings only stir
    p, X = act(m, c, a)
    V, A = C.pose(m, p)
    if m.kind == "inchrose":
        V[:, 2] += p.get("z", 0.0)
    sc = m.K["scale"]
    if m.kind == "monarose":  # legs and wings: it stands and walks on its feet, and flies only when it runs
        air = 1.0 if a == "run" else cl(c["turn"] / TURNED) if a == "look" else 0.0  # the look-round lifts off into the run
        X["lift"] += ((HOVER - .04 * c["flap"]) * air - STANDS * (1 - air)) * (1 - max(c["limp"], c["curl"])) / ART
    top = float(V[:, 2].max()) * sc * X["sy"] + X["lift"] * ART
    if top > TOP:
        X["lift"] = max(0.0, X["lift"] - (top - TOP) / ART)
    yaw = (1.0 if a in SIDE else .40) + X["turn"]
    tilt = math.radians(X["tilt"])
    M = roty(tilt) @ np.diag([X["sx"], X["sx"], X["sy"]]).astype(np.float32) @ rotz(yaw) * sc
    mid = np.array([0, 0, .6], np.float32)
    t = np.array([X["along"] * ART, 0, X["lift"] * ART], np.float32) + mid - roty(tilt) @ mid
    V = (V - np.array([0, m.mid_y, 0], np.float32)) @ M.T + t
    return V.astype(np.float32), np.einsum("ij,vjk->vik", M, A).astype(np.float32)


STAGE_MOVES = ("idle", "spawn", "call", "alarm", "flail", "burst", "look", "run", "stand")


def count(a):
    return STAND if a == "stand" else SLOTS.get(a) or (7 if a == "ko" else N[a])


def main():
    from stage import Stage
    kind, out, want = sys.argv[1], sys.argv[2], sys.argv[3] if len(sys.argv) > 3 else ""
    os.makedirs(out, exist_ok=True)
    jobs = []
    for a in (want.split(",") if want else (STAGE_MOVES if os.environ.get("STAGE") else N)):
        a, *pick = a.split("/")
        jobs += [(a, int(i)) for i in pick] if pick else [(a, i) for i in range(count(a))]
    jobs = [j for j in jobs if not os.path.exists(f"{out}/{kind}-{j[0]}-{j[1]:02d}.png")]
    if not jobs:
        return
    E = os.environ.get
    m = C.build(kind, cache=os.path.dirname(os.path.abspath(__file__)) + f"/{kind}.npz")
    st = Stage(m, res=(W, H), ss=int(E("SS", "1")), samples=int(E("S", "12")), fur=None, grain=(70, .22), shadow=False)
    st.camera((0, 0, 1.22), (0, -10, 2.35), W / PX)
    t0 = time.time()
    for a, i in jobs:
        V, A = shape(m, a, i)
        st.shot(V, A, f"{out}/{kind}-{a}-{i:02d}.png", bg=E("BG") or None)
        print(a, i, round(time.time() - t0), flush=True)


if __name__ == "__main__":
    main()
