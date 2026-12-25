"""owlfilm.py <kind> <out dir> [move[/i/i...],...]: every picture of the 13 Chat Walkers moves for Hootlet, Moonhoot and
Eclipsowl, in the app's own frame (the same size and camera as film.py), laid out the way the game plays them.
The moves are an owl's own: it waddles for a walk with its head held level, runs in flapping hops, flaps up to
jump, waves a wing with its feathers spread, swivels and tilts its head to look about, spreads both wings wide in a
threat display to guard, and strikes with its talons. With STAGE=1 PX=220: Critter Catch's moves and standing loop."""
import math, os, sys, time
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import owl as R
from stage import Stage

N = {"idle": 26, "walk": 16, "run": 16, "jump": 16, "wave": 16, "dance": 32, "sleep": 12, "guard": 8, "punch": 10, "hit": 6, "dodge": 6, "ko": 14, "cheer": 16}
SN = {"idle": 26, "spawn": 17, "call": 9, "alarm": 8, "flail": 8, "burst": 17, "look": 15, "run": 16, "stand": 72}
STAGE = bool(os.environ.get("STAGE"))
if STAGE:
    N = SN
SIDE = ("walk", "run", "guard", "punch", "hit", "dodge", "ko")
PX = int(os.environ.get("PX", "150"))
W, H = round(4.6 * PX / 4) * 4, round(3.4 * PX / 4) * 4
tau, pi = math.tau, math.pi
APP_TALL = {"hootlet": 1.26, "moonhoot": 1.60, "eclipsowl": 1.72}
ez = lambda x: x * x * (3 - 2 * x)
cl = lambda x, a=0.0, b=1.0: max(a, min(b, x))


def rotz(a):
    c, s = math.cos(a), math.sin(a)
    return np.array([[c, -s, 0], [s, c, 0], [0, 0, 1]], np.float64)


def keys(tab, u, loop=False):
    if loop:
        tab = tab + [(1.0 + tab[0][0], tab[0][1])]
    u = cl(u, tab[0][0], tab[-1][0])
    for (u0, a), (u1, b) in zip(tab[:-1], tab[1:]):
        if u <= u1:
            w = ez((u - u0) / max(u1 - u0, 1e-9))
            return {k: (np.asarray(a[k], np.float64) * (1 - w) + np.asarray(b[k], np.float64) * w) for k in a}
    return dict(tab[-1][1])


# A pose (the owl faces -y, x is to its sides, z is up; lengths are Hootlet's and scale with the critter):
#   hy, hz, lean (+ = beak down), yaw, roll, twist   the body;   nod (+ = beak down), turn, tilt   the head
#   jaw 0..1, tuft (ear tufts lifted), tail
#   aL, aR  each wrist, from its shoulder (x = out to its own side);  tL, tR  the way its flight feathers point;
#   nL, nR  the way the wing's inner face looks: every pose says both, so a wing never flips over
#   fL, fR  each foot, from where it stands at rest;  cL, cR  0 = planted in the world, 1 = carried with the body;
#   thL, thR  toes: 0 flat, + = pointing down
REST = (.08, .02, -.43)
DN, IN = (0, 0, -1), (-1, 0, 0)
SIT = dict(hy=0, hz=0, lean=0, yaw=0, roll=0, twist=0, nod=0, turn=0, tilt=0, jaw=0, tuft=0, tail=0, aL=REST, aR=REST, tL=DN, tR=DN, nL=IN, nR=IN,
           fL=(0, 0, 0), fR=(0, 0, 0), cL=0, cR=0, thL=0, thR=0, sx=1, sz=1, lift=0)
W_OUT = ((.42, .02, .06), (.85, 0, .5), (0, -1, 0))     # spread wide, the inner face to the front: the display
W_UP = ((.28, -.02, .34), (.35, 0, .94), (0, -1, 0))    # thrown up, inner face to the front
W_HIGH = ((.34, .0, .32), (.7, 0, .7), (.7, 0, -.7))    # top of a wing-beat
W_LOW = ((.40, .0, -.16), (.85, 0, -.5), (-.5, 0, -.85))  # bottom of a wing-beat
W_FLAT = ((.44, .0, .04), (1, 0, .05), (0, 0, -1))      # held out level, gliding
W_BACK = ((.20, .24, -.22), (.25, .8, -.55), (-1, .3, 0))  # swept back
W_REST = (REST, DN, IN)
W_HALF = ((.20, .0, -.34), (.45, 0, -.9), (-.9, 0, -.45))  # a little way out from its side


def mixw(a, b, w):
    return tuple(tuple(np.asarray(x, float) * (1 - w) + np.asarray(y, float) * w) for x, y in zip(a, b))


def K(L=None, R_=None, both=None, **kw):
    d = dict(SIT)
    for side, wv in (("L", L or both), ("R", R_ or both)):
        if wv is not None:
            d["a" + side], d["t" + side], d["n" + side] = wv
    d.update(kw)
    return d


def step(ph, stride=.07, high=.055):
    """One foot through a step: (forward/back, lift, toes down). ph 0..1; on the ground for the first .55."""
    if ph < .55:
        return (0, -stride + 2 * stride * ph / .55, 0), 0.0
    q = (ph - .55) / .45
    return (0, stride - 2 * stride * ez(q), high * math.sin(pi * q)), .7 * math.sin(pi * q)


def beat(ph):
    """A wing-beat, ph 0..1: down, then up."""
    w = .5 - .5 * math.cos(tau * ph)
    return mixw(W_HIGH, W_LOW, w)


def stage_move(action, i):
    n = SN[action]
    u = i / (n - 1)
    f = lambda x: x / (n - 1)
    face = dict(eyes="open", look=(0, 0), blink=0)
    air = K(both=W_HIGH, hz=.03, fL=(0, -.02, .05), fR=(0, -.02, .05), cL=1, cR=1, thL=.9, thR=.9, sz=1.04, sx=.98, jaw=.6, tuft=.3)
    glide = K(both=W_FLAT, fL=(0, -.05, .01), fR=(0, -.05, .01), cL=1, cR=1, thL=-.3, thR=-.3, lean=-.10, tail=.4, tuft=.2)
    squash = K(both=W_HALF, hz=-.07, sz=.88, sx=1.07, nod=.10)
    if action == "spawn":
        low = K(hz=-.09, sz=.72, sx=.90, nod=.30, tuft=-.3)
        tab = [(0, low), (f(1.2), K(both=W_LOW, hz=.02, sz=1.10, sx=.95, lean=-.05, tuft=.3)), (f(3), air), (f(5), K(**{**air, "aL": W_LOW[0], "tL": W_LOW[1], "nL": W_LOW[2], "aR": W_LOW[0], "tR": W_LOW[1], "nR": W_LOW[2]})),
               (f(7), air), (f(9), glide), (f(10), squash), (f(12), K(both=W_HALF, hz=.02, sz=1.04, sx=.98, tuft=.3)), (f(14.5), K(sz=.99, sx=1.005)), (1.0, K())]
        k = keys(tab, u)
        face["eyes"] = "shut" if i in (0, 10) else "happy" if 3 <= i <= 13 else "open"
    elif action == "burst":
        tab = [(0, air), (f(2.5), glide), (f(4), squash), (f(6), K(hz=-.02, sz=.97, sx=1.02)), (f(13), K(hz=-.01, sz=.98, sx=1.01)), (f(14.5), K(both=W_HALF, sz=1.03, sx=.98, tuft=.3)), (1.0, K())]
        k = keys(tab, u)
        if 5 <= i <= 13:  # shakes its feathers out, eyes shut
            s_ = math.sin(tau * (i - 5) / 4) * (1 - .1 * abs(i - 9))
            fl = mixw(W_REST, W_HALF, .6 + .4 * abs(s_))
            k.update(turn=.5 * s_, tilt=.14 * s_, twist=.14 * s_, roll=.05 * s_, aL=fl[0], tL=fl[1], nL=fl[2], aR=fl[0], tR=fl[1], nR=fl[2], sx=1.04)
        face["eyes"] = "happy" if i < 3 else "shut" if i <= 13 else "open"
    elif action == "call":  # a hoot: it stretches up, head back, beak open
        c = math.sin(pi * u) ** .8
        k = K(both=mixw(W_REST, W_HALF, .5 * c), hz=.02 * c, sz=1 + .05 * c, sx=1 - .02 * c, nod=-.30 * c, jaw=c, tuft=.4 * c, lean=-.05 * c)
        face["eyes"] = "happy" if c > .6 else "open"
    elif action == "alarm":  # a start: feathers pulled in tight and tall, eyes wide; then staring up, trembling
        j = (0, .5, .9, 1.0)[i] if i < 4 else 1.0
        t_ = (1, 0, -1, 0)[i - 4] if i >= 4 else 0
        k = K(hz=.02 * j, sz=1 + .10 * j, sx=1 - .09 * j, nod=-.30 * j, tuft=.6 * j, roll=.02 * t_, tilt=.03 * t_, jaw=.4 * j, lean=-.06 * j)
    elif action == "flail":  # shut in: it beats its wings in turn and rocks
        a = tau * i / n
        w = math.sin(a)
        k = K(L=mixw(W_LOW, W_HIGH, .5 + .5 * w), R_=mixw(W_LOW, W_HIGH, .5 - .5 * w), roll=.12 * w, tilt=.10 * w, turn=.15 * w, jaw=.8, lean=-.08, hz=.02 * abs(w), tuft=-.2)
        face["eyes"] = "hurt"
    elif action == "stand":
        # Critter Catch's standing loop (72, seamless; 0 = the plain pose, 0-7 face ahead): breath in the chest, a
        # shift of weight, a slow owl's swivel of the head to each side with a tilt at the far end, eyes leading
        # and a blink in each turn, an ear tuft flick, and one ruffle of its wings
        u = i / n
        b2 = .5 - .5 * math.cos(tau * 2 * u)
        shift = math.sin(tau * u)
        turn = [(0, {"v": 0}), (.13, {"v": 0}), (.27, {"v": .70}), (.42, {"v": .80}), (.58, {"v": -.60}), (.72, {"v": -.70}), (.86, {"v": 0}), (1, {"v": 0})]
        yaw = float(keys(turn, u)["v"])
        eye = float(keys([(max(0.0, w - .035), v) for w, v in turn], u)["v"])
        far = math.exp(-((u - .36) / .05) ** 2) - math.exp(-((u - .66) / .05) ** 2)
        ruf = math.exp(-((u - .93) / .03) ** 2)
        flick = math.exp(-((u - .50) / .02) ** 2)
        fl = mixw(W_REST, W_HALF, .7 * ruf)
        k = K(both=fl, hz=.004 * b2, sz=1 + .008 * b2 + .02 * ruf, sx=1 - .004 * b2 + .03 * ruf, turn=yaw, tilt=.22 * far + .02 * shift, roll=.02 * shift, twist=.08 * yaw, nod=.03 * abs(yaw), tuft=.5 * flick + .3 * ruf)
        face["look"] = (cl((eye - yaw) * 3 + eye * .6, -1, 1), 0)
        face["eyes"] = "shut" if i in (14, 15, 36, 37) else "open"
    else:
        # look: 0-7 its head swivels far to one side and back, with a blink; 8-14 it turns and tips forward, ending in
        # the run's first pose facing screen-left (the game mirrors the run, and plays 8-14 alone before a bolt)
        if i < 8:
            w = -math.sin(pi * i / 7) ** .8 if 0 < i < 7 else 0.0
            k = K(turn=.85 * w, tilt=.14 * w * abs(w), twist=.10 * w)
            face["look"] = (cl(w, -1, 1), 0)
            face["eyes"] = "shut" if i == 6 else "open"
        else:
            q = ez((i - 8) / 6)
            go, _ = move("run", 0)
            k = keys([(0, K()), (1, go)], q)
            k["spin"] = -1.40 * q
            k["turn"] = -.5 * math.sin(pi * q)
            face["look"] = (-.6 * math.sin(pi * q), 0)
    return k, face


def move(action, i):
    if STAGE and action not in ("idle", "run"):
        return stage_move(action, i)
    n = N[action]
    u = i / n
    f = lambda x: x / (n - 1)
    face = dict(eyes="open", look=(0, 0), blink=0)
    if action == "idle":
        # 0-7 a slow breath, round and round; 8-23 an owl's look about: the head swivels far to each side with a
        # tilt, a blink between; 24-25 the first picture with its eyes shut
        if 8 <= i < 24:
            w = math.sin(tau * (i - 8) / 16)
            k = K(turn=.75 * w, tilt=.16 * w * abs(w), twist=.08 * w, tuft=.15 * abs(w))
            face["look"] = (.6 * w, 0)
            face["eyes"] = "shut" if i == 16 else "open"
        else:
            b = .5 - .5 * math.cos(tau * i / 8) if i < 8 else 0.0
            k = K(hz=.004 * b, sz=1 + .012 * b, sx=1 - .006 * b)
            face["eyes"] = "shut" if i >= 24 else "open"
    elif action == "walk":  # a waddle: the body rocks over each standing foot, the head stays level
        (fl, tl), (fr, tr) = step(u), step((u + .5) % 1)
        rock = math.sin(tau * u + .6)
        k = K(fL=fl, fR=fr, thL=tl, thR=tr, roll=.10 * rock, tilt=-.09 * rock, hz=-.008 + .012 * abs(rock), lean=.05, nod=-.05, twist=.06 * rock, tail=.25 * rock,
              L=mixw(W_REST, W_HALF, .25 + .15 * rock), R_=mixw(W_REST, W_HALF, .25 - .15 * rock))
        face["look"] = (.25, 0)
    elif action == "run":  # flapping hops: wings beating, body tipped forward, feet pattering under it
        (fl, tl), (fr, tr) = step((2 * u) % 1, .11, .08), step((2 * u + .5) % 1, .11, .08)
        wb = beat((2 * u) % 1)
        hop = .5 - .5 * math.cos(tau * 2 * u)
        k = K(both=wb, fL=fl, fR=fr, thL=tl, thR=tr, lean=.46, nod=-.42, hz=.01 + .02 * hop, tail=-.3, jaw=.5, tuft=-.3, sz=1 + .02 * hop, sx=1 - .01 * hop, lift=.05 * hop)
        face["look"] = (.25, 0)
    elif action == "jump":
        # the game lifts the walker itself: 0-3 the crouch, 4-11 as it looks in the air (a push of the wings, a beat
        # up and down, wings spread to come down), 12-13 the landing squash, 14-15 settled
        up_ = dict(fL=(0, -.02, .05), fR=(0, -.02, .05), cL=1, cR=1, thL=.9, thR=.9)
        tab = [(0, K()), (f(2.5), K(both=W_HALF, hz=-.08, sz=.87, sx=1.08, nod=.08, tuft=-.2)), (f(4), K(both=W_LOW, sz=1.10, sx=.95, tuft=.3, thL=.5, thR=.5)),
               (f(6), K(both=W_HIGH, sz=1.04, sx=.98, jaw=.6, tuft=.3, **up_)), (f(8), K(both=W_LOW, jaw=.6, tuft=.3, **up_)), (f(9.5), K(both=W_HIGH, jaw=.6, tuft=.3, **up_)),
               (f(11), K(both=W_FLAT, fL=(0, -.05, .01), fR=(0, -.05, .01), cL=1, cR=1, thL=-.3, thR=-.3, lean=-.10, tail=.4)),
               (f(12.5), K(both=W_HALF, hz=-.07, sz=.88, sx=1.07, nod=.10)), (1.0, K())]
        k = keys(tab, u * n / (n - 1))
        face["eyes"] = "happy" if 6 <= i <= 11 else "open"
    elif action == "wave":  # 0-3 a wing comes up, feathers spread, its inner face to you; 4-15 it waves from the elbow
        up = ez(cl(i / 4))
        ph = max(0.0, (i - 4) / 12) * tau * 2
        w = math.sin(ph) * up
        wv = ((.34 + .05 * w, -.06, .22 - .02 * abs(w)), (.25 + .55 * w, 0, 1), (0, -1, 0))
        k = K(R_=mixw(W_REST, wv, up), tilt=.10 * up + .05 * w, roll=-.04 * up, twist=-.06 * up, tuft=.3 * up, jaw=.5 * up, hz=.01 * up)
        face["eyes"] = "happy" if i >= 5 else "open"
    elif action == "dance":  # bobs to the beat with a wing flung out each side in turn and its head swivelling
        b = u * 8
        hop = abs(math.sin(pi * b))
        side = 1 if int(b) % 2 == 0 else -1
        k = K(L=mixw(W_HALF, W_OUT, hop if side > 0 else 0), R_=mixw(W_HALF, W_OUT, hop if side < 0 else 0), hz=-.05 + .06 * hop, sz=.94 + .09 * hop, sx=1.04 - .05 * hop,
              roll=.10 * side * hop, turn=.5 * side * hop, tilt=.12 * side * hop, tuft=.3 * hop, jaw=.5, tail=.3 * side * hop)
        face["eyes"] = "happy"
    elif action == "sleep":  # 0-3 it fluffs up and its head sinks; 4-11 slow breaths
        d = ez(cl(i / 4))
        br = math.sin(tau * (i - 4) / 8) if i >= 4 else 0
        k = K(hz=-.03 * d, sz=1 - .05 * d + .012 * br, sx=1 + .06 * d, nod=.22 * d + .02 * br, tilt=.10 * d, tuft=-.5 * d)
        face["eyes"] = "half" if i == 0 else "shut"
    elif action == "guard":  # an owl's threat display: low, both wings spread wide and tipped forward, tufts up
        w = math.sin(tau * u)
        k = K(both=mixw(((.36, -.14, .14), (.7, -.2, .7), (0, -1, 0)), W_UP, .35 + .08 * w), hz=-.05 + .006 * w, lean=.12, nod=-.14, tuft=.6, sx=1.05, sz=.96, fL=(.03, 0, 0), fR=(.03, 0, 0), tail=.4, jaw=.3)
        face["look"] = (.25, 0)
    elif action == "punch":  # the talons: it rears back with wings up, then springs feet first, both feet thrust out, toes spread
        tab = [(0, K()), (f(2), K(both=W_HIGH, lean=-.22, hy=.03, nod=.20, tuft=.4, fR=(0, .02, .05), cR=.5, thR=.6)),
               (f(4), K(both=W_HIGH, lean=-.80, hy=-.12, nod=.62, jaw=.8, tuft=.5, fR=(0, -.05, -.02), fL=(0, -.03, -.01), cR=1, cL=1, thR=-1.0, thL=-.9, lift=.24, tail=-.5)),
               (f(5), K(both=W_OUT, lean=-.76, hy=-.13, nod=.58, jaw=.8, tuft=.5, fR=(0, -.05, -.02), fL=(0, -.03, -.01), cR=1, cL=1, thR=-.9, thL=-.8, lift=.20, tail=-.5)),
               (f(7), K(both=W_HALF, lean=-.15, hy=-.03, nod=.12, lift=.04, cL=1, cR=1)), (1.0, K())]
        k = keys(tab, u * n / (n - 1))
        face["look"] = (.25, 0)
    elif action == "hit":  # knocked back: head thrown back, wings fly out, eyes shut tight
        j = (1.0, .85, .6, .35, .15, .05)[i]
        k = K(both=mixw(W_REST, W_OUT, .8 * j), lean=-.26 * j, hy=.08 * j, nod=-.20 * j, sx=1 - .06 * j, sz=1 + .05 * j, tuft=-.5 * j, jaw=.8 * cl(j * 2), tail=-.4 * j,
              fL=(0, .04 * j, 0), fR=(0, -.03 * j, .03 * j), cR=cl(j * 2), thR=.4 * j)
        face["eyes"] = "hurt" if i < 4 else "open"
    elif action == "dodge":  # ducks right down, feathers pulled tight, and leans away
        j = (.5, 1.0, 1.0, .7, .35, .1)[i]
        k = K(hy=.10 * j, hz=-.11 * j, sz=1 - .16 * j, sx=1 + .08 * j, lean=.16 * j, nod=-.10 * j, tuft=-.6 * j, both=mixw(W_REST, W_BACK, .5 * j))
        face["look"] = (.25, .2)
    elif action == "ko":  # topples over backwards, wings flopped out, feet in the air; lies still (the game makes the dust)
        j = (0, .2, .5, .85, 1.05, 1.0, 1.0)[min(i, 6)]
        sl = cl(j * 1.5)
        k = K(both=mixw(W_REST, W_OUT, .7 * sl), lean=-1.62 * j, hy=.10 * j, nod=-.10 * sl, jaw=.8 * sl, tuft=-.5 * sl, fL=(0, -.02 * sl, .03 * sl), fR=(0, -.04 * sl, .05 * sl), cL=1 if i else 0, cR=1 if i else 0,
              thL=.5 * sl, thR=.7 * sl, tail=-.3 * sl)
        face["eyes"] = "hurt" if i < 3 else "out"
    elif action == "cheer":  # happy hops with both wings thrown up, feathers spread
        hop = abs(math.sin(pi * u * 2))
        k = K(both=mixw(W_OUT, W_UP, .4 + .6 * hop), hz=-.04 + .05 * hop, sz=.93 + .11 * hop, sx=1.04 - .06 * hop, lift=.22 * max(0.0, hop - .35) / .65, jaw=.8, tuft=.4,
              tilt=.06 * math.sin(tau * u * 2), thL=.6 * hop, thR=.6 * hop, cL=1, cR=1, fL=(0, 0, .02 * hop), fR=(0, 0, .02 * hop))
        face["eyes"] = "happy"
    return k, face


HOVER = .32   # how far off the ground a flyer holds itself (in Hootlet's units; 0 = this critter walks)
FLY = "run"  # "run": walks on its feet and flies only in the run (birds); "all": in the air in every move (bats)
FLAP = 4      # pictures to a wing-beat: every loop the games play is a whole number of beats


def fly(k, action, i):
    """The user's rule: flyers hover off the ground with their wings flapping, standing included. Whatever the move
    says, the critter is held in the air with its feet hanging; a wing the move leaves at its side beats instead (one
    the move is using keeps its pose, with a little of the beat in it). Asleep it settles to the ground, knocked out
    it drops, and where Critter Catch throws it (spawn, burst) it comes down, touches, and lifts off again."""
    if not HOVER:
        return k
    if FLY == "run":  # a bird with feet (the user's rule): it walks, and takes to the air only to run
        if action == "run":
            h = 1.0
        elif STAGE and action == "look" and i >= 8:   # Critter Catch: the turn before a bolt lifts off into the run
            h = ez((i - 8) / 6)
        else:
            return k
    elif action == "sleep":
        h = 1 - ez(cl(i / 3))
    elif action == "ko":
        h = max(0.0, 1 - i / 2.5)
    elif STAGE and action == "spawn":
        h = ez(cl((i - 10) / 5))
    elif STAGE and action == "burst":
        h = ez(cl((i - 4) / 5))
    else:
        h = 1.0
    if h <= 0:
        return k
    k = dict(k)
    ph = (i % FLAP) / FLAP
    if action == "idle" and not STAGE and i >= 24:
        ph = 0.0
    wb = beat(ph)
    down = .5 - .5 * math.cos(tau * ph)   # 0 at the top of the beat, 1 at the bottom
    for sd in "LR":
        w = h * max(.22, cl(1 - float(np.linalg.norm(np.asarray(k["a" + sd], float) - np.asarray(REST, float))) / .30))
        k["a" + sd], k["t" + sd], k["n" + sd] = mixw((k["a" + sd], k["t" + sd], k["n" + sd]), wb, w)
        if action not in ("punch", "ko"):
            k["f" + sd] = tuple(np.asarray(k["f" + sd], float) * (1 - h) + np.array([0, .02, .035]) * h)
            k["th" + sd] = float(k["th" + sd]) * (1 - h) + .75 * h
        k["c" + sd] = max(float(k["c" + sd]), h)
    k["lift"] = max(float(k["lift"]), h * HOVER) + h * .022 * (down - .5)
    k["hz"] = float(k["hz"]) * (1 - .6 * h)   # no crouching against a floor it is not standing on
    if action == "walk":
        k["lean"] = float(k["lean"]) + .14 * h
        k["nod"] = float(k["nod"]) - .12 * h
        k["roll"] = float(k["roll"]) * .4
    return k


def frame(m, action, i):
    k, face = move(action, i)
    k = fly(k, action, i)
    s_ = m.L["size"]
    g = lambda n: float(k[n])
    hy, hz = g("hy") * s_, g("hz") * s_
    Rp = np.asarray(R.rot(yaw=g("yaw"), pitch=g("lean")), np.float64)
    at = m.bones["hips"][1]
    tp = np.array([0, hy, hz]) + at - Rp @ at
    Rc = Rp @ np.asarray(R.rot(g("twist"), 0, g("roll")), np.float64)
    # the head stays level when the body tips, as a bird's does: it is given its own nod
    p = {"hips": (0, hy, hz, g("yaw"), g("lean")), "chest": (g("twist"), 0, g("roll")), "head": (g("turn"), g("nod"), g("tilt")), "jaw": g("jaw"),
         "tuft": {1: g("tuft"), -1: g("tuft")}, "tail": (0, g("tail")), "hand": {}, "paw": {}, "pole": {}, "foot_at": {}, "sole": {}, "knee": {}, **face}
    wk = m.L["wing"]
    for s, nm in ((1, "L"), (-1, "R")):
        mir = np.array([s, 1, 1.0])
        p["hand"][s] = tuple(np.asarray(k["a" + nm], np.float64) * mir * s_ * np.array([1, 1, wk]))
        p["paw"][s] = (Rc @ (np.asarray(k["t" + nm], np.float64) * mir), Rc @ (np.asarray(k["n" + nm], np.float64) * mir))
        a = m.legs[s]
        off = np.asarray(k["f" + nm], np.float64) * mir * s_
        c = g("c" + nm)
        T = (a["An"] + off) * (1 - c) + (Rp @ (a["An"] + off) + tp) * c
        if c < .5:
            T[2] = max(T[2], a["An"][2])
        p["foot_at"][s] = tuple(T)
        th = g("th" + nm)
        td, pn = np.array([s * .08, -math.cos(th), -math.sin(th)]), np.array([0, -math.sin(th), math.cos(th)])
        if c > .5:
            td, pn = Rp @ td, Rp @ pn
        p["sole"][s] = (td, pn)
        p["knee"][s] = Rp @ np.array([0, -1.0, .2])
    yaw = 1.0 if action in SIDE else .40
    yaw += float(k.get("spin", 0))  # (a turn of the whole critter on the spot)
    if action == "dance" and i >= 16 and not STAGE:
        yaw += min(1.0, (i - 16 + .5) / 15) * tau
    kk = APP_TALL[m.kind] / m.tall
    M = np.diag([g("sx"), g("sx"), g("sz")]) @ rotz(yaw) * kk
    return p, M.astype(np.float32), g("lift") * kk * s_


def pose_frame(m, action, i):
    p, M, lift = frame(m, action, i)
    V, A = R.pose(m, p)
    V = V @ M.T
    V[:, 2] += lift
    mn = float(V[:, 2].min())
    V[:, 2] -= mn if lift == 0 else min(0.0, mn)
    return V, np.einsum("ij,vjk->vik", M, A)


def main():
    kind, out, want = sys.argv[1], sys.argv[2], sys.argv[3] if len(sys.argv) > 3 else ""
    os.makedirs(out, exist_ok=True)
    jobs = []
    for a in (want.split(",") if want else N):
        a, *pick = a.split("/")
        jobs += [(a, int(i)) for i in pick] if pick else [(a, i) for i in range(N[a])]
    share, of = (int(v) for v in os.environ.get("PART", "0/1").split("/"))
    jobs = [j for j in jobs[share::of] if not os.path.exists(f"{out}/{kind}-{j[0]}-{j[1]:02d}.png")]
    if not jobs:
        return
    E = os.environ.get
    m = R.build(kind, cache=f"{os.path.dirname(os.path.abspath(__file__))}/{kind}.npz")
    st = Stage(m, res=(W, H), ss=int(E("SS", "1")), samples=int(E("S", "12")), fur=None if E("NOFUR") else R.FUR, grain=(60, .20), shadow=False)
    st.camera((0, 0, 1.22), (0, -10, 2.35), W / PX)
    t0 = time.time()
    for a, i in jobs:
        V, A = pose_frame(m, a, i)
        st.shot(V, A, f"{out}/{kind}-{a}-{i:02d}.png", bg=E("BG") or None)
        print(a, i, round(time.time() - t0), flush=True)


if __name__ == "__main__":
    main()
