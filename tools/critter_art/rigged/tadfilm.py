"""tadfilm.py <out dir> [move[/i...],...]: Glowpole's 13 Chat Walkers moves. A tadpole has no arms, so everything is
done with the body and the tail: it wriggles along on its belly with its tail swishing, springs off its tail to
jump, waves with its tail curled up over its head, whips its tail round to attack, and its forehead dot glows
brighter when it is happy."""
import math, os, sys, time
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import tadpole as R
from gstage import GlowStage
from frogfilm import N, SIDE, PX, W, H, rotz, ez, cl, STAGE
from frogfilm import keys as FK

tau = math.tau
APP_TALL = 1.02


def move(a, i):
    """-> pose, (sx, sz), lift, extra yaw"""
    n = N[a]
    u = i / n
    p = dict(eyes="open", mouth="shut", look=(0, 0), glow=1.0, legs={})
    sx = sz = 1.0
    lift = 0.0
    yaw = 0.0
    hips = [0, 0, 0, 0, 0]
    roll = 0.0
    tail = (.5, tau * u, 0, 0)
    if STAGE and a == "stand":
        # Critter Catch's standing loop (72 pictures, seamless, 0 = the plain pose, 0-7 face ahead): it breathes, its
        # tail swishes, it looks to each side with its eyes leading and a blink in each turn, and its light flares once
        b2 = .5 - .5 * math.cos(tau * 2 * u)
        turn = [(0, {"v": 0}), (.13, {"v": 0}), (.27, {"v": .30}), (.42, {"v": .36}), (.58, {"v": -.24}), (.72, {"v": -.30}), (.86, {"v": 0}), (1, {"v": 0})]
        yw = float(FK(turn, u)["v"])
        eye = float(FK([(max(0.0, w - .035), v) for w, v in turn], u)["v"])
        fl = math.exp(-((u - .93) / .028) ** 2)
        sz, sx = 1 + .02 * b2 + .03 * fl, 1 - .012 * b2 - .01 * fl
        hips[3], hips[4] = yw, -.06 * fl
        roll = .03 * math.sin(tau * u)
        tail = (.45 + .25 * math.sin(tau * u) ** 2, tau * 3 * u, .12 * b2, 0)
        p.update(glow=.9 + .25 * b2 + 1.0 * fl, look=(cl((eye - yw) * 6 + eye * 1.1, -1, 1), 0), eyes="shut" if i in (14, 15, 36, 37) else "open", mouth="open" if fl > .5 else "shut")
    elif STAGE and a not in ("idle", "run"):
        # (the game carries it through the air itself: no picture is lifted; see frogfilm.stage_move for the layout)
        f = lambda x: x / (n - 1)
        t = i / (n - 1)
        tab = None
        Z = dict(sz=1, sx=1, tl=0, cu=0, lean=0, gl=.9, yw=0, kick=0, hy=0)
        z = lambda **kw: {**Z, **kw}
        AIR = z(sz=1.10, sx=.95, tl=.5, lean=-.15, gl=2.0, kick=-.6)
        DOWN = z(sz=1.05, sx=.97, tl=.7, lean=.05, gl=1.6, kick=-.3)
        SQ = z(sz=.80, sx=1.13, tl=-.2, cu=.3, gl=1.3)
        if a == "spawn":
            tab = [(0, z(sz=.68, sx=.86, tl=-.5, cu=.7, gl=.2)), (f(1.2), z(sz=1.14, sx=.93, tl=-.3, gl=1.2, lean=-.10)), (f(4), AIR), (f(7), AIR), (f(9), DOWN), (f(10), SQ),
                   (f(12), z(sz=1.07, sx=.96, tl=.5, gl=1.5)), (f(14.5), z(sz=.98, sx=1.01, tl=.1)), (1.0, Z)]
            p.update(eyes="shut" if i in (0, 10) else "happy" if 3 <= i <= 13 else "open", mouth="open" if 2 <= i <= 13 and i != 10 else "shut")
        elif a == "burst":
            tab = [(0, AIR), (f(2.5), DOWN), (f(4), SQ), (f(6), z(sz=.96, sx=1.02)), (f(13), z(sz=.98, sx=1.01)), (f(14.5), z(sz=1.06, sx=.97, tl=.5, gl=1.5)), (1.0, Z)]
            p.update(eyes="happy" if i < 3 else "shut" if i <= 13 else "open", mouth="open" if i < 4 or i >= 14 else "shut")
        elif a == "call":  # a bubbly call: chin up, the forehead light flaring
            c = math.sin(math.pi * t) ** .8
            tab = [(0, z(lean=-.22 * c, sz=1 + .06 * c, sx=1 - .03 * c, tl=.5 * c, gl=.9 + 1.6 * c)), (1, z(lean=-.22 * c, sz=1 + .06 * c, sx=1 - .03 * c, tl=.5 * c, gl=.9 + 1.6 * c))]
            p.update(mouth="open" if c > .45 else "shut", eyes="happy" if c > .6 else "open")
        elif a == "alarm":  # a start: it jerks back, tail stiff; then it stares up, trembling
            j = (0, .5, .9, 1.0)[i] if i < 4 else 1.0
            t_ = (1, 0, -1, 0)[i - 4] if i >= 4 else 0
            tab = [(0, z(lean=-.34 * j, hy=.08 * j, sz=1 + .09 * j + .01 * t_, sx=1 - .06 * j, tl=.6 * j, gl=.9 + 1.0 * j, kick=-.5 * j, yw=.03 * t_))] * 2
            tab = [(0, tab[0][1]), (1, tab[0][1])]
            roll = .03 * t_
            p.update(mouth="open" if j > .4 else "shut")
        elif a == "flail":  # shut in: it thrashes from side to side
            ph = tau * i / n
            w = math.sin(ph)
            roll = .22 * w
            tab = [(0, z(yw=.30 * w, lean=-.10, gl=.8 + .8 * abs(w))), (1, z(yw=.30 * w, lean=-.10, gl=.8 + .8 * abs(w)))]
            tail = (1.5, ph - 1.0, .2, 0)
            p.update(eyes="hurt", mouth="open", legs={1: .6 * w, -1: -.6 * w})
        else:
            # look: 0-7 it turns to one side and back, with a blink; 8-14 it swings round and gathers itself, ending
            # in the run's first pose facing screen-left (the game also plays 8-14 alone as the turn before a bolt)
            w = -math.sin(math.pi * i / 7) ** .8 if 0 < i < 7 else 0.0
            tab = [(0, z(yw=.40 * w)), (1, z(yw=.40 * w))]
            p.update(eyes="shut" if i == 6 else "open")
        v = {k_: float(x) for k_, x in FK(tab, t).items()}
        sz, sx = v["sz"], v["sx"]
        hips[3], hips[4], hips[1] = v["yw"], v["lean"], v["hy"]
        if a != "flail":
            tail = (.45, tau * t * 2, v["tl"], v["cu"])
            p.setdefault("legs", {})
            p["legs"] = {1: v["kick"], -1: v["kick"]}
        if a == "burst" and 5 <= i <= 13:  # shakes itself
            s_ = math.sin(tau * (i - 5) / 4) * (1 - .1 * abs(i - 9))
            hips[3], roll, tail = .34 * s_, .14 * s_, (1.3, tau * (i - 5) / 4 - 1.0, .1, 0)
        if a == "look":
            p["look"] = (2 * v["yw"], 0)
        p["glow"] = v["gl"]
        if a == "look" and i >= 8:  # into the run's first picture, turned
            q = ez((i - 8) / 6)
            N["run"] = 16
            pr, (rx, rz), rl, _ = move("run", 0)
            mixt = lambda a_, b_: tuple(np.asarray(a_, float) * (1 - q) + np.asarray(b_, float) * q)
            hips, roll, tail = list(mixt(hips, pr["hips"])), roll * (1 - q) + pr["roll"] * q, mixt(tail, pr["tail"])
            sx, sz = sx * (1 - q) + rx * q, sz * (1 - q) + rz * q
            lift = rl * q + .06 * math.sin(math.pi * q)
            yaw = -1.40 * q
            p.update(legs=pr["legs"] if q > .5 else p["legs"], look=(-.6 * math.sin(math.pi * q), 0), mouth=pr["mouth"] if q > .9 else "shut")
    elif a == "idle":
        # as the game plays it: 0-7 a slow breath, round and round; 8-23 a look to each side with a blink between;
        # 24-25 the first picture with its eyes shut
        b = .5 - .5 * math.cos(tau * i / 8) if i < 8 else 0.0
        w = math.sin(tau * (i - 8) / 16) if 8 <= i < 24 else 0.0
        sz, sx = 1 + .02 * b, 1 - .012 * b
        tail = (.55, tau * (i % 8) / 8, .15 * b, 0)
        p.update(glow=.9 + .3 * b, look=(.5 * w, 0), eyes="shut" if i in (16, 24, 25) else "open")
        hips[3] = .30 * w
    elif a in ("walk", "run"):  # a wriggle: the body swings one way as the tail swings the other, with a little bounce
        k = 1.0 if a == "walk" else 1.6
        ph = tau * u * 2
        hop = abs(math.sin(ph / 2 * (1 if a == "walk" else 2)))
        hips[3] = .16 * k * math.sin(ph)
        hips[4] = .06 + (.10 * hop if a == "run" else 0)
        roll = .10 * k * math.sin(ph + .6)
        tail = (.9 * k, ph - 1.0, .1, 0)
        lift = (.03 if a == "walk" else .14) * hop
        sz, sx = 1 + .04 * k * (hop - .5), 1 - .03 * k * (hop - .5)
        p.update(legs={1: .5 * math.sin(ph), -1: -.5 * math.sin(ph)}, look=(.25, 0), mouth="open" if a == "run" else "shut")
    elif a == "jump":  # squashes down on its curled tail, springs up, tail streaming, lands with a wobble
        t = u * n / (n - 1)
        crouch = ez(cl(t / .2)) * (1 - ez(cl((t - .2) / .1)))
        air = math.sin(math.pi * cl((t - .24) / .52)) if .24 < t < .76 else 0  # (the game lifts it: pictures 4-11)
        land = ez(cl((t - .74) / .08)) * (1 - ez(cl((t - .84) / .14)))
        sz, sx = 1 - .18 * crouch + .10 * air - .14 * land, 1 + .12 * crouch - .06 * air + .10 * land
        tail = (.3, tau * t * 2, -.5 * crouch + .5 * air, .6 * crouch)
        hips[4] = -.15 * air
        p.update(glow=1 + 1.2 * air, eyes="happy" if air > .3 else "open", mouth="open" if air > .1 else "shut", legs={1: -.6 * air, -1: -.6 * air})
    elif a == "wave":  # turns a little, lifts its tail up over its back and waves the tip from side to side
        up = ez(cl(i / 4))  # 0-3 the tail comes up; 4-15 the wave, round and round
        ph = max(0.0, (i - 4) / 12) * tau * 2
        yaw = -.75 * up
        hips[4] = .14 * up
        tail = (1.1 * up, ph, 1.15 * up, 0)
        p.update(glow=1 + .7 * up, eyes="happy" if i >= 5 else "open", mouth="open" if i >= 3 else "shut")
        roll = .05 * math.sin(ph) * up
    elif a == "dance":
        b = u * 8
        hop = abs(math.sin(math.pi * b))
        side = 1 if int(b) % 2 == 0 else -1
        roll = .16 * side * hop
        lift = .12 * hop
        sz, sx = .92 + .14 * hop, 1.05 - .08 * hop
        tail = (1.0, tau * u * 4, .5 * hop, 0)
        p.update(glow=.7 + 1.4 * hop, eyes="happy", mouth="open")
    elif a == "sleep":
        d = ez(cl(i / 4))  # 0-3 it settles; 4-11 slow breaths, round and round
        br = math.sin(tau * (i - 4) / 8) if i >= 4 else 0
        sz, sx = 1 - .08 * d + .015 * br, 1 + .05 * d
        tail = (0, 0, 0, 1.25 * d)  # the tail curled round beside it
        p.update(glow=1 - .7 * d + .12 * br * d, eyes="half" if i == 0 else "shut")
        hips[4] = .05 * d
    elif a == "guard":  # ducks low, tail cocked up behind it ready to whip
        w = math.sin(tau * u)
        sz, sx = .90, 1.08
        hips[4] = .10
        tail = (.3, tau * u, .85 + .06 * w, .5)
        p.update(look=(.25, 0), glow=1.3)
    elif a == "punch":  # the tail whip: winds its tail back, then spins right round and cracks it forward
        t = u * n / (n - 1)
        wind = ez(cl(t / .25)) * (1 - ez(cl((t - .25) / .12)))
        spin = ez(cl((t - .28) / .45))
        yaw = .5 * wind - tau * spin
        swing = math.sin(math.pi * spin)
        tail = (.2, 0, .25 * swing, 1.1 * wind - .5 * swing)
        hips[1] = .06 * wind - .16 * swing
        lift = .10 * swing
        sx, sz = 1 + .08 * swing, 1 - .05 * swing
        roll = -.25 * swing
        p.update(look=(.25, 0), mouth="open" if .2 < t < .8 else "shut", glow=1 + swing)
    elif a == "hit":
        j = (1.0, .85, .6, .35, .15, .05)[i]
        hips[4] = -.40 * j
        hips[1] = .12 * j
        sx, sz = 1 - .08 * j, 1 + .07 * j
        lift = .05 * j
        tail = (.2, 0, -.2 * j, .3 * j)
        p.update(eyes="hurt" if i < 4 else "open", mouth="open" if i < 3 else "shut", glow=1 - .6 * j)
    elif a == "dodge":
        j = (.5, 1.0, 1.0, .7, .35, .1)[i]
        hips[1] = .16 * j
        sx, sz = 1 + .12 * j, 1 - .22 * j
        tail = (.3, 0, .2 * j, .8 * j)
        p.update(look=(.25, .2), mouth="open" if i > 3 else "shut")
    elif a == "ko":  # bowled over: rolls onto its back, tail flops down, lies still
        j = (0, .25, .6, .95, 1.05, 1.0, 1.0)[min(i, 6)]
        hips[4] = -.12 * j
        roll = 2.75 * j
        hips[1] = .10 * j
        tail = (.15 * (1 - j), 0, -.3 * j, .25 * j)
        p.update(eyes="hurt" if i < 3 else "out", mouth="open" if i else "shut", glow=1 - .9 * cl(j), legs={1: -.7 * j, -1: -.4 * j})
    elif a == "cheer":
        hop = abs(math.sin(math.pi * u * 2))
        lift = .40 * hop
        sz, sx = .88 + .20 * hop, 1.07 - .10 * hop
        tail = (1.2, tau * u * 4, .7, 0)
        hips[4] = -.10 * hop
        p.update(glow=1.6 + .6 * hop, eyes="happy", mouth="open", legs={1: -.5 * hop, -1: -.5 * hop})
    p["hips"], p["roll"], p["tail"] = tuple(hips), roll, tail
    return p, (sx, sz), lift, yaw


def pose_frame(m, a, i):
    p, (sx, sz), lift, yaw_x = move(a, i)
    yaw = (1.0 if a in SIDE else .40) + yaw_x
    if a == "dance" and i >= 16:
        yaw += min(1.0, (i - 16 + .5) / 15) * tau
    kk = APP_TALL / m.tall
    M = (np.diag([sx, sx, sz]) @ rotz(yaw) * kk).astype(np.float32)
    V, A = R.pose(m, p)
    V = V @ M.T
    V[:, 2] -= float(V[:, 2].min())
    V[:, 2] += lift * kk
    return V, np.einsum("ij,vjk->vik", M, A)


def main():
    out, want = sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else ""
    os.makedirs(out, exist_ok=True)
    jobs = []
    for a in (want.split(",") if want else N):
        a, *pick = a.split("/")
        jobs += [(a, int(i)) for i in pick] if pick else [(a, i) for i in range(N[a])]
    share, of = (int(v) for v in os.environ.get("PART", "0/1").split("/"))
    jobs = [j for j in jobs[share::of] if not os.path.exists(f"{out}/glowpole-{j[0]}-{j[1]:02d}.png")]
    if not jobs:
        return
    E = os.environ.get
    m = R.build(cache=f"{os.path.dirname(os.path.abspath(__file__))}/glowpole.npz")
    st = GlowStage(m, res=(W, H), ss=int(E("SS", "1")), samples=int(E("S", "12")), fur=None, grain=(26, .16), shadow=False)
    st.camera((0, 0, 1.22), (0, -10, 2.35), W / PX)
    t0 = time.time()
    for a, i in jobs:
        V, A = pose_frame(m, a, i)
        st.shot(V, A, f"{out}/glowpole-{a}-{i:02d}.png", bg=E("BG") or None)
        print(a, i, round(time.time() - t0), flush=True)


if __name__ == "__main__":
    main()
