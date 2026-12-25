"""tweed_film.py <kind> <out dir> [move[/i...],...]: Grumbleweed's moves in the app's frame. It is a tumbleweed, so it
never walks: it ROLLS. The tangle of twigs turns on its own bone (one full turn per walk loop, two per run loop, so the
loops join), while the face stays the right way up and keeps grumbling. It attacks by spinning up and ramming, waves a
forked twig, and when knocked out it tips over and lies with its twigs limp.
POSES=<stage_poses.json> PX=165 gives Critter Catch's stage moves; "stand" is the 72-picture standing loop."""
import json, math, os, sys, time
sys.path.insert(0, "/tmp/tk")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np
import tweed as C
from brick_film import keyed, roty, rotz, ez, cl, N, SIDE, ART, PX, W, H, played, stand_beat, STAND, chan, mix, SLOTS, TURNED
from stage import Stage

tau, pi = math.tau, math.pi
TOP = 2.72
SCALE = 1.30
DOWN = (0.0, 0.0)  # arms at rest
GRUMBLE = lambda u, n=4: "open" if math.sin(tau * n * u) > .35 else "shut"


def base(a):
    X = dict(sx=1.0, sy=1.0, tilt=0.0, lift=0.0, along=0.0, turn=0.0)
    p = {"root": (0, 0, 0, 0, 0, 0), "spin": 0.0, "wob": 0.0, "arms": {-1: DOWN, 1: DOWN}, "fork": {-1: 0.0, 1: 0.0}, "eyes": "open", "mouth": "shut", "blink": 0,
         "look": (.25, 0) if a in SIDE else (0, 0)}
    return p, X


def move(m, a, i):
    n = N[a]
    u = i / n
    p, X = base(a)
    if a == "idle":
        br = math.sin(tau * u)
        X["sy"], X["sx"] = 1 + .020 * br, 1 - .010 * br
        p["spin"] = .10 * math.sin(tau * u)
        p["wob"] = .06 * math.sin(tau * u + 1)
        p["arms"] = {s: (.10 * math.sin(tau * u + s), .08 + .08 * br) for s in (-1, 1)}
        p["look"] = (.5 * math.sin(tau * u), 0)
        p["mouth"] = "open" if .55 < u < .75 else "shut"  # a little grumble
        p["blink"] = 1 if 11.5 <= i < 13.5 else 0
    elif a == "walk":  # one slow full turn, two small bumps as the lumpy tangle goes over
        roll = keyed([(0, 0), (.62, 1), (.70, 1), (1, 0)], u)  # it rolls forward on the ground, then a hop sets it upright again
        air = math.sin(pi * cl((u - .66) / .30)) if u > .66 else 0.0
        X["tilt"] = 52 * roll
        X["lift"] = 7 * air
        sq = math.exp(-((u - .02) / .06) ** 2) + math.exp(-((u - 1.0) / .05) ** 2)
        X["sy"], X["sx"] = 1 - .07 * sq + .04 * air, 1 + .04 * sq - .02 * air
        p["spin"] = .15 * math.sin(tau * u)
        p["arms"] = {s: (.5 * math.sin(tau * u + (0 if s > 0 else pi)), .25) for s in (-1, 1)}
        p["mouth"] = GRUMBLE(u, 2)
    elif a == "run":  # two fast turns, leaning into it, twigs streaming back, bouncing
        hop = abs(math.sin(tau * u))  # a true roll: the whole ball goes head over heels once a loop, bouncing
        X["lift"] = 6 * hop
        X["sy"], X["sx"] = 1 + .06 * (hop - .5), 1 - .03 * (hop - .5)
        X["tilt"] = 360 * u + 1e-3
        p["spin"] = .12 * math.sin(tau * 2 * u)
        p["arms"] = {s: (-.9 + .15 * math.sin(tau * 2 * u), .35) for s in (-1, 1)}
        p["mouth"] = "open"
        p["eyes"] = "open"
    elif a == "jump":  # 0-3 squash down, 4-11 stretched in the air with twigs up, 12-15 landing squash
        c = chan({"sy": [(0, 1), (.19, .80), (.27, 1.14), (.70, 1.06), (.78, .84), (.90, 1.04), (1, 1)], "sx": [(0, 1), (.19, 1.12), (.27, .93), (.70, .97), (.78, 1.10), (.90, .98), (1, 1)],
                  "arm": [(0, 0), (.19, -.3), (.30, 1.5), (.70, 1.2), (.80, .2), (1, 0)], "spin": [(0, 0), (.22, -.15), (.5, .15), (1, 0)]}, u)
        X["sy"], X["sx"] = c["sy"], c["sx"]
        p["spin"] = c["spin"]
        p["arms"] = {s: (0, c["arm"]) for s in (-1, 1)}
        p["mouth"] = "open" if .25 < u < .75 else "shut"
        X["lift"] = 40 * math.sin(pi * cl((u - .25) / .5)) if .25 < u < .75 else 0.0
    elif a == "wave":  # one forked twig up and waggling; it still looks put out about it
        k = ez(cl(i / 4))
        wag = math.sin(tau * (i - 4) / 4) if i >= 4 else 0.0
        p["arms"] = {-1: (.15 * k, 2.15 * k + .30 * wag * k), 1: (0, .10 * k)}
        p["fork"] = {-1: .35 * wag * k, 1: 0}
        X["tilt"] = 3 * k + 1.5 * wag
        p["wob"] = .10 * k
        p["mouth"] = "smile" if k > .6 else "shut"
    elif a == "dance":  # rocking from side to side, the tangle swinging to and fro, twigs up in turn, a hop on each beat
        s2 = math.sin(tau * 2 * u)
        hop = abs(math.sin(tau * 2 * u))
        X["tilt"] = 11 * s2
        X["lift"] = 5 * hop
        X["sy"], X["sx"] = 1 + .05 * (hop - .5), 1 - .025 * (hop - .5)
        p["spin"] = .2 * math.sin(tau * u)
        p["wob"] = .12 * math.sin(tau * u)
        X["turn"] = .35 * math.sin(tau * u)
        p["arms"] = {s: (0, 1.0 + .9 * s * s2) for s in (-1, 1)}
        p["mouth"] = "smile"
        p["eyes"] = "happy" if hop > .6 else "open"
    elif a == "sleep":  # it settles into a heap; eyes shut, slow breaths, a snore
        k = ez(cl(i / 4))
        br = math.sin(tau * (i - 4) / 6.0) if i >= 4 else 0.0
        X["sy"], X["sx"] = 1 - .12 * k + .025 * br * k, 1 + .07 * k - .012 * br * k
        p["arms"] = {s: (.2 * k, -.15 * k) for s in (-1, 1)}
        p["root"] = (0, 0, 0, 0, .10 * k, 0)
        p["eyes"] = "shut" if k > .4 else "open"
        p["mouth"] = "open" if (k > .9 and br > .3) else "shut"
    elif a == "guard":  # hunkered down, twigs crossed in front, bristling
        b = math.sin(tau * u)
        X["sy"], X["sx"] = .94 + .012 * b, 1.04 - .006 * b
        p["arms"] = {s: (1.1 + .05 * b, .55) for s in (-1, 1)}
        p["fork"] = {s: .3 for s in (-1, 1)}
        p["root"] = (0, 0, 0, 0, .10, 0)
        p["spin"] = .05 * b
    elif a == "punch":  # winds back spinning, then rams forward; a hard bump and a recoil
        c = chan({"go": [(0, 0), (.22, -.30), (.45, 1.0), (.62, .85), (1, 0)], "spin": [(0, 0), (.22, -22), (.56, 372), (.72, 360), (1, 360)],
                  "sy": [(0, 1), (.22, 1.06), (.45, .90), (.60, 1.05), (1, 1)], "sx": [(0, 1), (.22, .96), (.45, 1.10), (.60, .97), (1, 1)], "tilt": [(0, 0), (1, 0)]}, u)
        X["along"] = 17 * c["go"]
        X["sy"], X["sx"], X["tilt"] = c["sy"], c["sx"], c["spin"] + 1e-3
        X["lift"] = 5 * math.sin(pi * cl((u - .22) / .30)) if .22 < u < .52 else 0.0
        p["arms"] = {s: (-.8 * cl(c["go"], 0, 1), .3) for s in (-1, 1)}
        p["mouth"] = "open" if .3 < u < .7 else "shut"
        p["root"] = (0, 0, 0, 0, .15 * cl(c["go"], 0, 1), 0)
    elif a == "hit":  # knocked back: squashed, twigs flung forward
        k = math.sin(pi * cl(u * 1.15))
        X["along"], X["tilt"] = -8 * k, -9 * k
        X["sy"], X["sx"] = 1 - .08 * k, 1 + .05 * k
        p["spin"] = -.15 * k
        p["arms"] = {s: (.9 * k, .5 * k) for s in (-1, 1)}
        p["eyes"] = "hurt"
        p["mouth"] = "open"
    elif a == "dodge":  # a quick roll back out of reach
        k = math.sin(pi * cl(u * 1.1))
        X["along"] = -10 * k
        X["lift"] = 4 * k
        X["tilt"] = -38 * k
        p["arms"] = {s: (.3 * k, .5 * k) for s in (-1, 1)}
    elif a == "ko":  # bowled over: it tips right back, rocks once and lies still, twigs limp, eyes spun
        t = cl(i / 6)
        over = keyed([(0, 0), (.45, 1.12), (.70, .94), (1, 1.0)], t)
        air = math.sin(pi * cl(t / .45))
        X["tilt"] = -78 * over
        X["along"], X["lift"] = -10 * over, 9 * air
        X["sy"], X["sx"] = 1 - .06 * over, 1 + .03 * over
        p["spin"] = -.15 * over
        p["arms"] = {s: (.4 * over, .9 * over) for s in (-1, 1)}
        p["eyes"] = "hurt" if t < .5 else "out"
        p["mouth"] = "open"
    elif a == "cheer":  # a hop with both twigs thrown up and, for once, a smile; the tangle whirls round
        hop = math.sin(pi * cl((u - .15) / .6)) if .15 < u < .75 else 0.0
        c = chan({"sy": [(0, 1), (.13, .86), (.22, 1.10), (.70, 1.04), (.80, .88), (.92, 1.03), (1, 1)], "sx": [(0, 1), (.13, 1.08), (.22, .95), (.70, .98), (.80, 1.07), (.92, .985), (1, 1)]}, u)
        X["sy"], X["sx"] = c["sy"], c["sx"]
        X["lift"] = 14 * hop
        X["turn"] = tau * ez(cl((u - .12) / .68))
        p["arms"] = {s: (0, 1.9 * ez(cl(u / .2)) * ez(cl((1 - u) / .2)) + .15 * math.sin(tau * 3 * u)) for s in (-1, 1)}
        p["mouth"] = "smile"
        p["eyes"] = "happy" if hop > .3 else "open"
    return p, X


def stand_move(m, i):
    """Standing and waiting in Critter Catch: it breathes, the tangle rocks a little, it looks each way with a grumble."""
    B = stand_beat(i)
    p, X = base("idle")
    u = B["u"]
    X["sy"], X["sx"] = 1 + .014 * B["br"], 1 - .007 * B["br"]
    X["turn"] = .55 * B["body"]
    p["spin"] = .12 * B["shift"] + .10 * B["flick"]
    p["wob"] = .3 * (B["yaw"] - B["body"])
    p["arms"] = {s: (.10 * math.sin(tau * u + s) * B["wake"], .06 * (B["late"]) + .25 * B["flick"]) for s in (-1, 1)}
    p["look"] = (B["look"], 0)
    p["blink"] = 1 if B["blink"] else 0
    p["mouth"] = "open" if (.30 < u < .38 or .62 < u < .70) else "shut"
    return p, X


def own_move(m, a, i):
    n = SLOTS[a]
    t = i / (n - 1)
    p, X = base("idle")

    def put(c, eyes="open", mouth="shut"):
        g = c.get
        p.update(spin=g("spin", 0.0), wob=g("wob", 0.0), arms={s: (g("fw", 0.0), g("out", 0.0) + s * g("alt", 0.0)) for s in (-1, 1)}, eyes=eyes, mouth=mouth,
                 look=(g("lx", 0.0), g("ly", 0.0)), blink=g("blink", 0), root=(0, 0, 0, 0, g("rp", 0.0), 0))
        X.update(sx=g("sx", 1.0), sy=g("sy", 1.0), tilt=g("tilt", 0.0), turn=g("turn", 0.0))
        return p, X
    if a == "spawn":  # 0-9 in the air, twigs up, whirling; 10-16 a landing squash and a settle
        c = chan({"out": [(0, 1.7), (.5, 1.5), (.64, .5), (.76, .1), (1, 0)], "tilt": [(0, -360), (.58, -14), (.70, 5), (.84, -2), (1, 0)], "spin": [(0, -.15), (.6, .1), (1, 0)],
                  "sy": [(0, 1.05), (.55, 1.04), (.66, .84), (.80, 1.05), (.92, .99), (1, 1)], "sx": [(0, .97), (.55, .975), (.66, 1.10), (.80, .975), (.92, 1.005), (1, 1)],
                  }, t)
        return put(c, "open", "open" if t < .7 else "shut")
    if a == "call":  # it puffs itself up and shouts its complaint at the sky
        c = chan({"out": [(0, 0), (.14, -.1), (.42, 1.5), (.70, 1.4), (1, 0)], "rp": [(0, 0), (.14, .08), (.42, -.28), (.56, -.20), (.70, -.28), (1, 0)],
                  "sy": [(0, 1), (.14, .93), (.42, 1.08), (.7, 1.06), (1, 1)], "sx": [(0, 1), (.14, 1.05), (.42, .96), (.7, .97), (1, 1)], "spin": [(0, 0), (.42, -.25), (.7, -.2), (1, 0)]}, t)
        return put(c, "happy" if .3 <= t <= .8 else "open", "open" if .25 <= t <= .82 else "shut")
    if a == "alarm":  # 0-3 it starts back; 4-7 it stares up, trembling (a loop)
        k = ez(cl(i / 3))
        over = math.sin(pi * cl(i / 3)) * .5
        sh = math.sin(tau * (i - 4) / 4) if i >= 4 else 0.0
        return put(dict(out=1.1 * k + .2 * over, fw=.3 * k, rp=-.22 * k, spin=-.2 * k + .05 * sh, wob=.06 * sh, sy=1 + .05 * over + .04 * k, sx=1 - .025 * over - .02 * k, tilt=-3 * k + .9 * sh, ly=.6 * k), "open", "open" if k > .3 else "shut")
    if a == "flail":  # pulled up in the light: twigs thrash, the tangle spins helplessly one way then the other (a loop)
        f = tau * i / n
        return put(dict(out=1.2, alt=.6 * math.sin(f), fw=.5 * math.cos(f), spin=.2 * math.sin(f), wob=.1 * math.cos(f), tilt=22 * math.sin(f + .4), sy=1.04, sx=.98), "hurt", "open")
    if a == "burst":  # out of the broken Basket: twigs flung wide, a landing, a good shake, and it sets itself straight
        shake = math.sin(tau * 2 * (t - .46) / .36) * math.sin(pi * (t - .46) / .36) if .46 < t < .82 else 0.0
        c = chan({"out": [(0, 1.0), (.12, 1.9), (.26, 1.6), (.40, .3), (.55, .1), (1, 0)], "sy": [(0, .94), (.12, 1.08), (.28, 1.04), (.40, .86), (.52, 1.04), (.62, 1), (1, 1)],
                  "sx": [(0, 1.04), (.12, .955), (.28, .975), (.40, 1.09), (.52, .985), (.62, 1), (1, 1)], "spin": [(0, .2), (.38, .05), (.5, 0), (1, 0)]}, t)
        c.update(wob=.2 * shake, turn=.5 * shake, tilt=5 * shake, alt=.5 * shake, blink=1 if abs(shake) > .25 else 0)
        c["spin"] += .12 * shake
        return put(c, "happy" if t < .3 else "open", "open" if t < .34 else "shut")
    if i <= 7:  # look: a quick glance each way
        g = keyed([(0, 0), (.30, .40), (.62, -.34), (1, 0)], i / 7)
        return put(dict(wob=.12 * g, turn=.55 * g, lx=cl(g * 2.2, -1, 1), alt=.15 * g, out=.1 * abs(g)))
    w = ez((i - 7) / 7)  # 8-14: it turns to bolt, ending in the run's first picture, mirrored
    Pr, Xr = move(m, "run", 0)
    p2, X2 = mix(dict(p, arms={-1: DOWN, 1: DOWN}), Pr, w), mix(X, Xr, w)
    p2["look"] = (-.6 * math.sin(pi * w) + Pr["look"][0] * w, 0)
    X2["turn"] = TURNED * w
    return p2, X2


STAGE = None
OWN = bool(os.environ.get("OWN"))


def shape(m, a, i):
    p, X = stand_move(m, i) if a == "stand" else own_move(m, a, i) if (a in SLOTS and (STAGE or OWN)) else played(move, 6.0)(m, a, i)
    V, A = C.pose(m, p)
    top = float(V[:, 2].max()) * SCALE * X["sy"] + X["lift"] * ART
    if top > TOP:
        X["lift"] = max(0.0, X["lift"] - (top - TOP) / ART)
    yaw = (1.0 if a in SIDE else .40) + X["turn"]
    tilt = math.radians(X["tilt"])
    M = roty(tilt) @ np.diag([X["sx"], X["sx"], X["sy"]]).astype(np.float32) @ rotz(yaw) * SCALE
    mid = np.array([0, 0, .58 * SCALE], np.float32)
    t = np.array([X["along"] * ART, 0, X["lift"] * ART], np.float32) + mid - roty(tilt) @ mid
    V = V @ M.T + t
    if X["tilt"]:  # tipped over: keep it on the ground
        V[:, 2] -= min(0.0, float(V[:, 2].min()) - X["lift"] * ART)
    return V.astype(np.float32), np.einsum("ij,vjk->vik", M, A).astype(np.float32)


def main():
    global STAGE
    kind, out, want = sys.argv[1], sys.argv[2], sys.argv[3] if len(sys.argv) > 3 else ""
    os.makedirs(out, exist_ok=True)
    if os.environ.get("POSES"):
        STAGE = json.load(open(os.environ["POSES"]))
    jobs = []
    for a in (want.split(",") if want else (STAGE or N)):
        a, *pick = a.split("/")
        jobs += [(a, int(i)) for i in pick] if pick else [(a, i) for i in range(72 if a == "stand" else len(STAGE[a]) if STAGE else N[a] if a != "ko" else 7)]
    jobs = [j for j in jobs if not os.path.exists(f"{out}/{kind}-{j[0]}-{j[1]:02d}.png")]
    if not jobs:
        return
    E = os.environ.get
    m = C.build(kind, cache=f"/tmp/tk/{kind}.npz")
    st = Stage(m, res=(W, H), ss=int(E("SS", "1")), samples=int(E("S", "12")), fur=None, grain=(70, .22), shadow=False)
    st.camera((0, 0, 1.22), (0, -10, 2.35), W / PX)
    t0 = time.time()
    for a, i in jobs:
        V, A = shape(m, a, i)
        st.shot(V, A, f"{out}/{kind}-{a}-{i:02d}.png", bg=E("BG") or None)
        print(a, i, round(time.time() - t0), flush=True)


if __name__ == "__main__":
    main()
