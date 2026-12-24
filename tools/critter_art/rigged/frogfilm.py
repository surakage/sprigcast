"""frogfilm.py <kind> <out dir> [move[/i/i...],...]: every picture of the 13 Chat Walkers moves for the frogs, in the
app's own frame (the same size and camera as Hickory's film.py). The moves are a frog's own: it sits, hops for a walk,
leaps for a run, flicks its tongue to attack, puffs its throat to guard, and its throat lantern glows brighter when it
is happy. Every pose says where each hand and foot is and which way it faces."""
import math, os, sys, time
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import frog as R
from gstage import GlowStage

N = {"idle": 26, "walk": 16, "run": 16, "jump": 16, "wave": 16, "dance": 32, "sleep": 12, "guard": 8, "punch": 10, "hit": 6, "dodge": 6, "ko": 14, "cheer": 16}
SN = {"idle": 26, "spawn": 17, "call": 9, "alarm": 8, "flail": 8, "burst": 17, "look": 15, "run": 16, "stand": 72}  # Critter Catch's stage moves
STAGE = bool(os.environ.get("STAGE"))
if STAGE:
    N = SN
SIDE = ("walk", "run", "guard", "punch", "hit", "dodge", "ko")
PX = int(os.environ.get("PX", "150"))
W, H = round(4.6 * PX / 4) * 4, round(3.4 * PX / 4) * 4
tau = math.tau
pi_ = math.pi
APP_TALL = {"lumipad": 1.36, "lanterntoad": 1.62}
ez = lambda x: x * x * (3 - 2 * x)
cl = lambda x, a=0.0, b=1.0: max(a, min(b, x))


def rotz(a):
    c, s = math.cos(a), math.sin(a)
    return np.array([[c, -s, 0], [s, c, 0], [0, 0, 1]], np.float64)


def rotx(a):
    c, s = math.cos(a), math.sin(a)
    return np.array([[1, 0, 0], [0, c, -s], [0, s, c]], np.float64)


def keys(tab, u, loop=False):
    """tab: [(u, {name: number or tuple})]; smooth in-between values."""
    if loop:
        tab = tab + [(1.0 + tab[0][0], tab[0][1])]
    u = cl(u, tab[0][0], tab[-1][0])
    for (u0, a), (u1, b) in zip(tab[:-1], tab[1:]):
        if u <= u1:
            w = ez((u - u0) / max(u1 - u0, 1e-9))
            return {k: (np.asarray(a[k], np.float64) * (1 - w) + np.asarray(b[k], np.float64) * w) for k in a}
    return dict(tab[-1][1])


# what a pose is made of (all in the frog's own space: it faces -y, x is its left/right, z is up; lengths are for
# Lumipad and scale with the critter):
#   hy, hz, lean (+ = nose down), roll, yaw  the body
#   nod (+ = chin down), turn, tilt          the head
#   e   hind legs: 0 folded as it sits .. 1 stretched;  ed: 0 stretched back (a hop), 1 stretched down (a jump up)
#   fp  feet planted on the ground where they rest (1) or carried with the body (0);  fth: heel lift (0 flat, toes ahead)
#   aL, aR  each hand, from its shoulder;  hpL, hpR: planted on the ground (1) or free (0)
#   thL, thR  fingers: 0 = ahead with the palm down, +1.57 = up with the palm ahead, -1.57 = hanging with the palm back
#   sw  throat swell, gl  its glow
RESTV = (.11, -.18, -.365)  # a hand where it rests, from its shoulder
SIT = dict(hy=0, hz=0, lean=0, roll=0, yaw=0, nod=0, turn=0, tilt=0, e=0, ed=0, fp=1, fth=0, aL=RESTV, aR=RESTV, hpL=1, hpR=1, thL=0, thR=0, sw=1, gl=1,
           sx=1, sz=1, lift=0, phi=0, spin=0)


def K(**kw):
    d = dict(SIT)
    d.update(kw)
    return d


REACH = (.05, -.34, -.12)   # a hand stretched ahead, a little down, to land on
UP = (.48, .0, .24)       # a hand thrown up and out, beside the head (never against the cheek)
FLOP = (.22, .02, -.30)     # a slack arm
HOPS = {  # a frog's hop: crouch, push off with the hind legs (body low and level), fly stretched out, land on the hands, fold up
    "walk": [(0, K(hz=-.02, lean=.04)), (.14, K(hz=-.08, lean=.14, nod=-.14, sz=.94, sx=1.04, sw=1.1)),
             (.28, K(hz=.06, hy=-.10, lean=.10, nod=-.10, e=.8, fp=.6, fth=1.2, aL=(.08, -.14, -.16), aR=(.08, -.14, -.16), hpL=0, hpR=0, thL=-.5, thR=-.5, sz=1.04, sx=.98)),
             (.44, K(hz=.20, hy=-.06, lean=.38, nod=-.30, e=1, fp=0, fth=2.4, aL=(.08, -.20, -.22), aR=(.08, -.20, -.22), hpL=0, hpR=0, thL=-.4, thR=-.4, sz=1.04, sx=.98, lift=.10)),
             (.60, K(hz=.16, lean=.58, nod=-.40, e=.6, fp=0, fth=1.5, aL=REACH, aR=REACH, hpL=0, hpR=0, thL=.3, thR=.3, lift=.05)),
             (.74, K(hz=.02, lean=.34, nod=-.25, e=.2, fp=.6, fth=.4, hpL=1, hpR=1, sz=.95, sx=1.03)), (.88, K(hz=-.06, lean=.10, sz=.93, sx=1.05))],
    "run": [(0, K(hz=-.09, lean=.16, nod=-.18, sz=.90, sx=1.07, sw=1.15)),
            (.14, K(hz=.06, hy=-.14, lean=.10, nod=-.10, e=.9, fp=.7, fth=1.3, aL=(.08, -.12, -.16), aR=(.08, -.12, -.16), hpL=0, hpR=0, thL=-.7, thR=-.7, sz=1.08, sx=.96)),
            (.30, K(hz=.36, hy=-.08, lean=.36, nod=-.28, e=1, fp=0, fth=2.5, aL=(.10, -.04, -.32), aR=(.10, -.04, -.32), hpL=0, hpR=0, thL=-1.2, thR=-1.2, sz=1.10, sx=.95, lift=.30)),
            (.48, K(hz=.46, lean=.56, nod=-.42, e=1, fp=0, fth=2.6, aL=(.08, -.24, -.24), aR=(.08, -.24, -.24), hpL=0, hpR=0, thL=-.5, thR=-.5, sz=1.10, sx=.95, lift=.36)),
            (.64, K(hz=.30, lean=.82, nod=-.55, e=.6, fp=0, fth=1.5, aL=REACH, aR=REACH, hpL=0, hpR=0, thL=.2, thR=.2, lift=.16)),
            (.78, K(hz=.02, lean=.46, nod=-.32, e=.25, fp=.5, fth=.5, hpL=1, hpR=1, sz=.92, sx=1.05)), (.90, K(hz=-.10, lean=.18, sz=.88, sx=1.08))],
}


def stage_move(action, i):
    """Critter Catch's own moves, laid out the way the game plays them. The game itself carries the critter through
    the air (spawn 0-9, burst 0-3), so no picture is lifted: in those it is drawn as it looks in the air.
    spawn: tucked, leaping (0-9), the landing squash (10), up and settled (11-16). call: a croak. alarm: a start
    (0-3), then staring up and trembling (4-7, round and round). flail: round and round. burst: coming down (0-3),
    landing (4), shaking itself (5-13), settled (14-16). look: one way, a blink, the other way, up on its toes, and
    crouched to leap off (14)."""
    n = SN[action]
    u = i / (n - 1)
    f = lambda x: x / (n - 1)
    face = dict(eyes="open", mouth="shut", look=(0, 0), blink=0)
    mixv = lambda a, b, w: tuple(np.array(a) * (1 - w) + np.array(b) * w)
    A_ = (.20, -.08, -.20)
    B_ = (.14, -.22, -.14)
    air = lambda **kw: K(**{**dict(hz=.10, e=.12, ed=1, fp=0, fth=.5, aL=UP, aR=UP, hpL=0, hpR=0, thL=1.57, thR=1.57, sz=1.05, sx=.97, gl=2.0, sw=1.3), **kw})
    reach = K(hz=.14, e=.42, ed=1, fp=0, fth=.3, aL=B_, aR=B_, hpL=0, hpR=0, thL=.3, thR=.3, gl=1.6, sw=1.15)
    squash = K(hz=-.11, sz=.86, sx=1.09, lean=.08, gl=1.3, nod=.06)
    if action == "spawn":
        low = K(hz=-.12, lean=.10, nod=.20, sz=.70, sx=.88, gl=.2, sw=.8)
        tab = [(0, low), (f(1.2), K(hz=.26, fth=1.0, aL=A_, aR=A_, hpL=0, hpR=0, thL=-1.0, thR=-1.0, sz=1.12, sx=.94, lean=-.06, gl=1.2)), (f(3), air(e=.30, sz=1.08, sx=.95)),
               (f(6), air()), (f(9), reach), (f(10), squash), (f(12), K(hz=.05, sz=1.05, sx=.97, aL=mixv(RESTV, UP, .45), aR=mixv(RESTV, UP, .45), hpL=0, hpR=0, thL=.9, thR=.9, gl=1.5, sw=1.2)),
               (f(14.5), K(hz=-.02, sz=.98, sx=1.01, gl=1.0)), (1.0, K(gl=.8))]
        k = keys(tab, u)
        face["eyes"] = "shut" if i in (0, 10) else "happy" if 3 <= i <= 13 else "open"
        face["mouth"] = "open" if 2 <= i <= 13 and i != 10 else "shut"
    elif action == "burst":
        tab = [(0, air()), (f(2.5), reach), (f(4), squash), (f(6), K(hz=-.03, sz=.97, sx=1.02, gl=1.0)), (f(13), K(hz=-.02, sz=.98, sx=1.01, gl=1.0)),
               (f(14.5), K(hz=.04, sz=1.04, sx=.98, gl=1.4, sw=1.2)), (1.0, K(gl=.8))]
        k = keys(tab, u)
        if 5 <= i <= 13:  # shakes itself, eyes shut
            s_ = math.sin(tau * (i - 5) / 4) * (1 - .1 * abs(i - 9))
            k.update(turn=.36 * s_, tilt=.12 * s_, roll=.07 * s_)
        face["eyes"] = "happy" if i < 3 else "shut" if i <= 13 else "open"
        face["mouth"] = "open" if i < 4 or i >= 14 else "shut"
    elif action == "call":  # a big croak: chin up, the throat lantern blown right out and bright
        c = math.sin(math.pi * u) ** .8
        k = K(lean=-.14 * c, hz=.04 * c, nod=-.22 * c, sw=1 + .80 * c, gl=.8 + 1.5 * c, sx=1 + .03 * c)
        face["mouth"] = "open" if c > .45 else "shut"
        face["eyes"] = "happy" if c > .6 else "open"
    elif action == "alarm":  # a start: it rears back, hands off the ground; then it stares up, trembling
        j = (0, .5, .9, 1.0)[i] if i < 4 else 1.0
        t_ = (1, 0, -1, 0)[i - 4] if i >= 4 else 0
        h_ = mixv(RESTV, (.30 + .015 * t_, -.12, .14), j)
        k = K(lean=-.24 * j, hz=.08 * j + .008 * t_, hy=.05 * j, nod=-.26 * j, roll=.025 * t_, aL=h_, aR=h_, hpL=1 - cl(j * 3), hpR=1 - cl(j * 3), thL=1.3 * j, thR=1.3 * j,
              sw=1 - .2 * j, gl=.8 + 1.1 * j, sz=1 + .08 * j, sx=1 - .05 * j)
        face["mouth"] = "open" if j > .4 else "shut"
    elif action == "flail":  # shut in: it rocks from side to side with its hands beating in turn
        a = tau * i / n
        w = math.sin(a)
        k = K(lean=-.12, hz=.03 + .02 * abs(w), roll=.14 * w, tilt=.10 * w, turn=.12 * w, aL=mixv((.30, -.18, .02), UP, .5 + .5 * w), aR=mixv((.30, -.18, .02), UP, .5 - .5 * w),
              hpL=0, hpR=0, thL=1.3, thR=1.3, sw=1.1 + .2 * abs(w), gl=.8 + .8 * abs(w), e=.10, fth=.2)
        face["eyes"], face["mouth"] = "hurt", "open"
    elif action == "stand":
        # Critter Catch's standing loop (72 pictures, 12 a second, seamless; 0 is the plain sitting pose and 0-7 face
        # ahead): it breathes in its throat, shifts its weight, looks to each side with its eyes leading its head and
        # a blink in each turn, and gives one soft croak near the end
        u = i / n
        b2 = .5 - .5 * math.cos(tau * 2 * u)
        shift = math.sin(tau * u)
        turn = [(0, {"v": 0}), (.13, {"v": 0}), (.27, {"v": .30}), (.42, {"v": .36}), (.58, {"v": -.24}), (.72, {"v": -.30}), (.86, {"v": 0}), (1, {"v": 0})]
        yaw = float(keys(turn, u)["v"])
        eye = float(keys([(max(0.0, w - .035), v) for w, v in turn], u)["v"])
        body = float(keys([(min(1.0, w + .03), v) for w, v in turn], u)["v"])
        cro = math.exp(-((u - .93) / .028) ** 2)
        k = K(hz=.006 * b2 + .01 * cro, sw=1 + .08 * b2 + .45 * cro, gl=.8 + .15 * b2 + 1.0 * cro, turn=yaw, tilt=.10 * yaw + .015 * shift, roll=.03 * shift, yaw=.10 * body,
              nod=-.05 * abs(yaw) - .08 * cro, sz=1 + .007 * b2, sx=1 - .004 * b2)
        face["look"] = (cl((eye - yaw) * 6 + eye * 1.1, -1, 1), 0)
        face["eyes"] = "shut" if i in (14, 15, 36, 37) else "open"
        face["mouth"] = "open" if cro > .5 else "shut"
    else:
        # look: 0-7 its head goes to one side and back, with a blink; 8-14 it turns and crouches, ending in the run's
        # first pose facing screen-left (the game mirrors the run, and also plays 8-14 alone as the turn before a bolt)
        T = lambda w: K(turn=.42 * w, tilt=.05 * w, yaw=.10 * w, nod=-.04 * abs(w), sw=1 + .08 * abs(w), gl=.8)
        if i < 8:
            w = -math.sin(pi_ * i / 7) ** .8 if 0 < i < 7 else 0.0
            k = T(w)
            face["look"] = (.9 * w, 0)
            face["eyes"] = "shut" if i == 6 else "open"
        else:
            q = ez((i - 8) / 6)
            go = keys(HOPS["run"], 0.0)
            k = keys([(0, K(gl=.8)), (1, {**go, "gl": .9})], q)
            k["spin"] = -1.40 * q
            k["lift"] = .08 * math.sin(pi_ * q)
            k["hz"] = float(k["hz"]) + .03 * math.sin(pi_ * q)
            face["look"] = (-.6 * math.sin(pi_ * q), 0)
    return k, face, 0.0


def move(action, i):
    if STAGE and action not in ("idle", "run"):
        return stage_move(action, i)
    n = N[action]
    u = i / n
    face = dict(eyes="open", mouth="shut", look=(0, 0), blink=0)
    tongue = 0.0
    if action in HOPS:
        k = keys(HOPS[action], u, loop=True)
        face["look"] = (.25, 0)
        if action == "run":
            face["mouth"] = "open" if .2 < u < .7 else "shut"
    elif action == "idle":
        # as the game plays it: 0-7 a slow breath with a soft croak, round and round; 8-23 a look to each side with a
        # blink between; 24-25 the first picture with its eyes shut (the blink)
        if 8 <= i < 24:
            w = math.sin(tau * (i - 8) / 16)
            k = K(turn=.26 * w, tilt=.04 * w, sw=1 + .10 * abs(w), gl=.8 + .2 * abs(w), nod=-.03 * abs(w))
            face["look"] = (.5 * w, 0)
            face["eyes"] = "shut" if i == 16 else "open"
        else:
            cro = (.5 - .5 * math.cos(tau * i / 8)) ** 1.2 if i < 8 else 0.0
            k = K(hz=.008 * cro, sw=1 + .12 * cro, gl=.8 + .4 * cro, nod=-.02 * cro, sz=1 + .012 * cro, sx=1 - .007 * cro)  # (tiny: the games show these under 4 a second)
            face["eyes"] = "shut" if i >= 24 else "open"
    elif action == "jump":
        # the game lifts the walker itself, so no picture is lifted: 0-3 the crouch, 4-11 as it looks in the air (the
        # spring, arms flung up and legs tucked, reaching down), 12-13 the landing squash, 14-15 settled
        f = lambda x: x / (n - 1)
        tab = [(0, K()), (f(2.5), K(hz=-.11, lean=.10, sz=.84, sx=1.10, nod=-.2, sw=1.2)),
               (f(4), K(hz=.30, fth=1.0, aL=(.20, -.08, -.20), aR=(.20, -.08, -.20), hpL=0, hpR=0, thL=-1.0, thR=-1.0, sz=1.12, sx=.94, lean=-.06)),
               (f(6.5), K(hz=.10, e=.15, ed=1, fp=0, fth=.55, aL=UP, aR=UP, hpL=0, hpR=0, thL=1.57, thR=1.57, sz=1.06, sx=.97, gl=1.8, sw=1.2)),
               (f(9), K(hz=.10, e=.10, ed=1, fp=0, fth=.45, aL=UP, aR=UP, hpL=0, hpR=0, thL=1.57, thR=1.57, gl=1.8, sw=1.2)),
               (f(11), K(hz=.14, e=.40, ed=1, fp=0, fth=.3, aL=(.14, -.22, -.14), aR=(.14, -.22, -.14), hpL=0, hpR=0, thL=.3, thR=.3)),
               (f(12.5), K(hz=-.11, sz=.84, sx=1.10, lean=.08)), (1.0, K())]
        k = keys(tab, u * n / (n - 1))
        face["mouth"] = "open" if 4 <= i <= 11 else "shut"
        face["eyes"] = "happy" if 6 <= i <= 11 else "open"
    elif action == "wave":  # one hand up beside the head, palm to the viewer, swung from the elbow
        up = ez(cl(i / 4))  # 0-3 the hand comes up; 4-15 the wave, round and round
        ph = max(0.0, (i - 4) / 12) * tau * 2
        w = math.sin(ph) * up
        k = K(aR=tuple(np.array(RESTV) * (1 - up) + np.array((.50, .0, .26)) * up + np.array((.06 * w, 0, -.03 * abs(w)))), hpR=1 - up, thR=1.57 * up, phi=.60 * w, tilt=.10 * up + .07 * w, roll=-.06 * up - .04 * w,
              sw=1 + .15 * up, gl=1 + .6 * up, hz=.10 * up + .01 * abs(w), lean=-.20 * up, nod=.12 * up)
        face["eyes"] = "happy" if i >= 5 else "open"
        face["mouth"] = "open" if i >= 3 else "shut"
    elif action == "dance":  # bounces to the beat with the throat lantern flashing, hands up in turn; the second half spins
        b = u * 8  # eight beats
        hop = abs(math.sin(math.pi * b))
        side = 1 if int(b) % 2 == 0 else -1
        mixv = lambda w_: tuple(np.array(RESTV) * (1 - w_) + np.array(UP) * w_)
        aL = mixv(hop if side > 0 else 0)
        aR = mixv(hop if side < 0 else 0)
        k = K(hz=-.07 + .11 * hop, fth=.5 * hop, roll=.12 * side * hop, tilt=.10 * side * hop, aL=aL, aR=aR, hpL=1 - hop if side > 0 else 1, hpR=1 - hop if side < 0 else 1,
              thL=1.57 * hop if side > 0 else 0, thR=1.57 * hop if side < 0 else 0, sw=1 + .3 * hop, gl=.7 + 1.3 * hop, sz=.92 + .12 * hop, sx=1.05 - .07 * hop, lift=.06 * hop)
        face["eyes"], face["mouth"] = "happy", "open"
    elif action == "sleep":  # sinks down flat, eyes shut, the lantern dimmed to a slow glimmer
        d = ez(cl(i / 4))  # 0-3 it sinks down; 4-11 slow breaths, round and round
        br = math.sin(tau * (i - 4) / 8) if i >= 4 else 0
        k = K(hz=-.08 * d, lean=.06 * d, nod=.14 * d, sw=1 + .10 * br * d, gl=1 - .65 * d + .15 * br * d, sz=1 - .07 * d + .015 * br, sx=1 + .04 * d)
        face["eyes"] = "half" if i == 0 else "shut"
    elif action == "guard":  # a frog guards by puffing itself up: low and braced, throat blown out big
        w = math.sin(tau * u)
        k = K(hz=-.05 + .01 * w, lean=-.16, nod=-.04, sw=1.7 + .10 * w, gl=1.4 + .2 * w, sx=1.12 + .01 * w, sz=.97)
        face["look"] = (.25, 0)
    elif action == "punch":  # the tongue: rears back with the mouth open, snaps forward, the tongue shoots out and snaps back
        tab = [(0, K()), (.12, K(lean=-.20, hy=.05, nod=-.20, sw=1.3, sz=1.04, sx=.98)), (.24, K(lean=-.24, hy=.06, nod=-.22, sw=1.35)),
               (.36, K(lean=.20, hy=-.10, nod=.05, sz=.96, sx=1.05, e=.25, fth=.5)), (.56, K(lean=.24, hy=-.12, nod=.08, sz=.95, sx=1.06, e=.3, fth=.6)),
               (.80, K(lean=.08, hy=-.04)), (1.0, K())]
        k = keys(tab, u * n / (n - 1))
        tongue = {3: .55, 4: 1.0, 5: 1.0, 6: .5, 7: .15}.get(i, 0.0)
        face["mouth"] = "tongue" if tongue else ("open" if i in (1, 2, 8) else "shut")
        face["look"] = (.25, 0)
    elif action == "hit":  # knocked back: head thrown back, hands fly up, eyes shut tight; then it rocks forward again
        j = (1.0, .85, .6, .35, .15, .05)[i]
        k = K(lean=-.30 * j, hy=.12 * j, hz=-.03 * j, nod=-.22 * j, aL=tuple(np.array(RESTV) * (1 - j) + np.array((.22, -.16, .22)) * j), aR=tuple(np.array(RESTV) * (1 - j) + np.array((.22, -.16, .22)) * j), hpL=1 - cl(j * 3), hpR=1 - cl(j * 3),
              thL=1.2 * j, thR=1.2 * j, sw=1 - .25 * j, gl=1 - .5 * j, sx=1 - .08 * j, sz=1 + .07 * j, e=.2 * j, fth=.3 * j)
        face["eyes"] = "hurt" if i < 4 else "open"
        face["mouth"] = "open" if i < 3 else "shut"
    elif action == "dodge":  # a quick flat duck and a hop back
        j = (.5, 1.0, 1.0, .7, .35, .1)[i]
        k = K(hy=.16 * j, hz=-.10 * j, lean=.20 * j, nod=-.25 * j, sx=1 + .10 * j, sz=1 - .16 * j, sw=1 - .1 * j)
        face["look"] = (.25, .2)
        face["mouth"] = "open" if i > 3 else "shut"
    elif action == "ko":  # reels, tips over onto its back with the legs up, lies still (the dust comes after)
        j = (0, .2, .5, .85, 1.06, 1.0, 1.0)[min(i, 6)]
        slack = cl(j * 1.5)
        k = K(lean=-1.75 * j, hy=.10 * j, e=.55 * slack, ed=.5, fp=0 if i else 1, fth=1.1 * slack, aL=tuple(np.array(RESTV) * (1 - slack) + np.array(FLOP) * slack), aR=tuple(np.array(RESTV) * (1 - slack) + np.array(FLOP) * slack),
              hpL=0 if i else 1, hpR=0 if i else 1, thL=-.8 * slack, thR=-.8 * slack, sw=1 - .2 * slack, gl=1 - .9 * slack, nod=-.15 * slack)
        face["eyes"] = "hurt" if i < 3 else "out"
        face["mouth"] = "open" if i >= 1 else "shut"
    elif action == "cheer":  # two happy bounces, both hands up, the lantern at its brightest
        hop = abs(math.sin(math.pi * u * 2))
        k = K(hz=-.07 + .13 * hop, fth=.6 * hop, e=.1 * hop, aL=UP, aR=UP, hpL=0, hpR=0, thL=1.57, thR=1.57, sw=1.25 + .15 * hop, gl=1.6 + .5 * hop,
              sz=.90 + .16 * hop, sx=1.06 - .09 * hop, lift=.30 * max(0.0, hop - .35) / .65, phi=0, tilt=.06 * math.sin(tau * u * 2))
        if i == 0 or i == n - 1:
            h_ = tuple(np.array(RESTV) * .5 + np.array(UP) * .5)
            k.update(aL=h_, aR=h_, thL=.8, thR=.8)
        face["eyes"], face["mouth"] = "happy", "open"
    return k, face, tongue


def frame(m, action, i):
    k, face, tongue = move(action, i)
    s_ = m.L["size"]
    g = lambda n: float(k[n])
    toad = m.kind == "lanterntoad"  # a toad is heavy: lower hops, a shorter tongue (and it all stays in the picture)
    hy, hz = g("hy") * s_, g("hz") * s_ * (.6 if toad and g("hz") > 0 else 1.0)
    Rp = np.asarray(R.rot(yaw=g("yaw"), pitch=g("lean")), np.float64)
    p = {"hips": (0, hy, hz, g("yaw"), g("lean")), "chest": (0, 0, g("roll")), "head": (g("turn"), g("nod"), g("tilt")), "throat": g("sw"), "glow": g("gl"),
         "hand": {}, "hand_at": {}, "paw": {}, "foot_at": {}, "sole": {}, "knee": {}, **face, "flies": tau * i / N[action] * 2 + {"idle": 0, "dance": 1}.get(action, .5),
         "fly_glow": .9 + .5 * max(0.0, math.sin(tau * i / N[action] * 2))}
    # hips are turned about the root bone's joint; work out where a hips-space point is now
    at = m.bones["hips"][1]
    tp = np.array([0, hy, hz]) + at - Rp @ at
    Rc = Rp @ np.asarray(R.rot(0, 0, g("roll")), np.float64)
    ca = m.bones["chest"][1]
    tcw = Rp @ ca + tp - Rc @ ca
    for s, nm in ((1, "L"), (-1, "R")):
        a = m.arms[s]
        v = np.asarray(k["a" + nm], np.float64) * s_
        v = v * np.array([s, 1, 1])
        hp = g("hp" + nm)
        free = Rc @ (a["S"] + v) + tcw
        T = a["Wr"].astype(np.float64) * hp + free * (1 - hp)
        if hp > .5:
            T[2] = max(T[2], .07 * s_)
        p["hand_at"][s] = tuple(T)
        th = g("th" + nm)
        phi = g("phi") * (-s)
        td = np.array([math.sin(phi) * math.sin(max(th, 0)), -math.cos(th), math.sin(th) * math.cos(phi)])
        pn = np.array([0, -math.sin(th), -math.cos(th)])
        p["paw"][s] = (td, pn)
        if th > .8:  # a raised hand: the elbow out to the side and down, the forearm standing on it
            p.setdefault("pole", {})[s] = (s * .8, .3, -.6)
    e, ed, fp, fth = g("e"), g("ed"), g("fp"), g("fth")
    for s in (-1, 1):
        a = m.legs[s]
        rv = a["An"] - a["H"]
        back = np.array([s * .12, .76, -.63]) * (a["L1"] + a["L2"]) * .97
        down = np.array([s * .22, .12, -.97]) * (a["L1"] + a["L2"]) * .97
        ev = back * (1 - ed) + down * ed
        v = rv * (1 - e) + ev * e
        free = Rp @ (a["H"] + v) + tp
        T = a["An"].astype(np.float64) * fp + free * (1 - fp)
        T[2] = max(T[2], .06 * s_) if fp > .5 else T[2]
        p["foot_at"][s] = tuple(T)
        th = fth * (1 - .0)
        td = np.array([s * .10, -math.cos(th), -math.sin(th)])
        pn = np.array([0, -math.sin(th), math.cos(th)])
        if fp < 1 and th > .2:  # a foot in the air trails with the leg, turned with the body
            td, pn = Rp @ td, Rp @ pn
        p["sole"][s] = (td, pn)
        p["knee"][s] = Rp @ np.array([s * .8, -.5 * (1 - e), .5 - .3 * e])
    if tongue:
        Rh = Rc @ np.asarray(R.rot(g("turn"), g("nod"), g("tilt")), np.float64)
        ha = m.bones["head"][1]
        th_ = Rc @ ha + tcw - Rh @ ha
        mouth = Rh @ m.mouth_at + th_
        reach_ = .95 if toad else 1.25
        p["tongue"] = tuple(mouth + np.array([0, -reach_ * s_ * tongue, -.10 * s_ * tongue]))
    side = action in SIDE
    yaw = 1.0 if side else .40
    yaw += float(k.get("spin", 0))  # (a turn of the whole critter on the spot)
    if action == "dance" and i >= 16:
        yaw += min(1.0, (i - 16 + .5) / 15) * tau
    kk = APP_TALL[m.kind] / m.tall
    M = np.diag([g("sx"), g("sx"), g("sz")]) @ rotz(yaw) * kk
    return p, M.astype(np.float32), g("lift") * kk * s_ * (.5 if m.kind == "lanterntoad" else 1.0)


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
    st = GlowStage(m, res=(W, H), ss=int(E("SS", "1")), samples=int(E("S", "12")), fur=None, grain=(26, .16), shadow=False)
    st.camera((0, 0, 1.22), (0, -10, 2.35), W / PX)
    t0 = time.time()
    for a, i in jobs:
        V, A = pose_frame(m, a, i)
        st.shot(V, A, f"{out}/{kind}-{a}-{i:02d}.png", bg=E("BG") or None)
        print(a, i, round(time.time() - t0), flush=True)


if __name__ == "__main__":
    main()
