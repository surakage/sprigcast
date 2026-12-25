"""seal_film.py <kind> <out dir> [move[/i...],...]: the 13 Chat Walkers moves for Frostlet / Glaciseal in the app's frame.
They move as seals do on land: the walk is a belly scoot (chest up and forward on the flippers, then the hind end
hitches up behind), the run is a slide in low bounds, the attack is a flipper slap, cheering is clapping.
POSES=<stage_poses.json> PX=220 gives Critter Catch's stage moves (timed by the game's list)."""
import json, math, os, sys, time
sys.path.insert(0, "/tmp/jk")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np
import seal as C
from brick_film import keyed, roty, rotz, ez, cl, N, SIDE, ART, PX, W, H, eased, played, stand_beat, plus, STAND, chan, mix, SLOTS, TURNED
from stage import Stage

tau, pi = math.tau, math.pi
NEAR = -1  # the side towards the viewer in side moves
REST = {1: (0, 0, 0), -1: (0, 0, 0)}


def move(m, a, i):
    n = N[a]
    u = i / n
    X = dict(sx=1.0, sy=1.0, tilt=0.0, lift=0.0, along=0.0, turn=0.0)
    p = {"fl": dict(REST), "hf": {1: (0, 0), -1: (0, 0)}, "eyes": "open", "mouth": "shut", "look": (.25, 0) if a in SIDE else (0, 0)}
    if a == "idle":
        br = math.sin(tau * u)
        X["sy"], X["sx"] = 1 + .02 * br, 1 - .01 * br
        p["chest"] = (0, .10 + .03 * br, 0)
        p["head"] = (.10 * math.sin(tau * u), .06 + .02 * br, .06 * math.sin(tau * u + 1))
        p["tail"] = (.25 * math.sin(tau * u), .10)
        p["hf"] = {s: (.25 + .25 * max(0, math.sin(tau * 2 * u + s)), .15 * max(0, math.sin(tau * 2 * u + s))) for s in (-1, 1)}
        p["fl"] = {s: (0, .10 * max(0, math.sin(tau * u * 2 + (0 if s > 0 else 2))), 0) for s in (-1, 1)}
        p["eyes"] = "shut" if 11.5 <= i < 13.5 else "open"  # a blink: the lid shows as a soft dark line
        p["look"] = (.3 * math.sin(tau * u), 0)
    elif a == "walk":
        # the belly scoot: flippers reach and plant, the chest heaves up and over them, then the hind end hitches up
        ch = max(0.0, math.sin(tau * u))  # chest up
        hp = max(0.0, math.sin(tau * (u - .30)))  # hips hunched
        p["chest"] = (0, .10 + .34 * ch, 0)
        p["head"] = (0, .05 - .12 * ch + .10 * hp, 0)
        p["hips"] = (0, .30 * hp)
        p["tail"] = (.10 * math.sin(tau * u), -.25 * hp + .15 * ch)
        reach = math.cos(tau * u)  # + flippers ahead, - swept back
        p["fl"] = {s: (.55 * reach, .25 * max(0.0, math.sin(tau * (u + .25))), .2 * max(0.0, -reach)) for s in (-1, 1)}
        p["hf"] = {s: (.2 + .3 * hp, .2 * hp) for s in (-1, 1)}
        X["sx"], X["sy"] = 1 + .05 * ch - .05 * hp, 1 - .03 * ch + .05 * hp
        X["lift"] = 2 * hp
    elif a == "run":
        # the slide: thrown forward in low bounds, stretched flat in the air, flippers swept back, landing on its chest
        ext = .5 + .5 * math.cos(tau * (u - .15))
        fly = max(0.0, math.cos(tau * (u - .15))) ** 1.5
        gath = 1 - ext
        p["root"] = (0, 0, 0, 0, -.10 * fly + .12 * gath, 0)
        p["chest"] = (0, .08 + .38 * gath - .06 * fly, 0)
        p["head"] = (0, .14 * fly - .14 * gath + .05, 0)
        p["hips"] = (0, .42 * gath - .10 * fly)
        p["tail"] = (0, -.30 * gath + .30 * fly)
        p["fl"] = {s: (.60 * gath - .75 * fly, .15 + .25 * fly, .25 * fly) for s in (-1, 1)}
        p["hf"] = {s: (.15 + .45 * fly, .25 * fly) for s in (-1, 1)}
        p["mouth"] = "open" if fly > .3 else "shut"
        X["sx"], X["sy"] = 1 + .12 * ext - .05 * gath, 1 - .07 * ext + .06 * gath
        X["lift"] = 15 * fly
    elif a == "jump":
        crouch = keyed([(0, 0.0), (.16, 1.0), (.25, 0.0), (.72, 0.0), (.82, .8), (1, 0.0)], u)
        air = cl((u - .22) / .52)
        hgt = math.sin(pi * air) ** .85 if 0 < air < 1 else 0.0
        rise = math.cos(pi * air) if 0 < air < 1 else 0.0
        X["sy"], X["sx"] = 1 - .18 * crouch + .12 * hgt, 1 + .13 * crouch - .07 * hgt
        X["lift"] = 60 * hgt
        p["root"] = (0, 0, 0, 0, -.30 * rise * hgt, 0)
        p["chest"] = (0, .12 + .25 * hgt - .08 * crouch, 0)
        p["head"] = (0, .10 * rise * hgt + .05, 0)
        p["hips"] = (0, -.25 * hgt * rise + .15 * crouch)
        p["tail"] = (0, .45 * hgt - .2 * crouch)
        p["fl"] = {s: (-.2 * hgt, .85 * hgt + .1 * crouch, .2 * hgt) for s in (-1, 1)}
        p["hf"] = {s: (.6 * hgt, .2 * hgt) for s in (-1, 1)}
        p["mouth"] = "open" if hgt > .15 else "shut"
        p["eyes"] = "happy" if hgt > .5 else "open"
    elif a == "wave":
        up = ez(cl(u / .22)) * (1 - ez(cl((u - .84) / .16)))
        ph = (u - .25) / .55 * tau * 2
        wv = math.sin(ph) if .25 < u < .80 else 0.0
        wl = math.sin(ph - .7) if .28 < u < .84 else 0.0
        p["chest"] = (-.10 * up, .12 + .36 * up, .10 * up)  # propped up on the far flipper, leaning a little away
        p["head"] = (-.06 * up, .04, -.10 * up + .05 * wl * up)
        # the near flipper comes up from the shoulder, flat side to the viewer, and waves from the shoulder with the paddle trailing
        p["fl"] = {NEAR: (.10 * up, (1.25 + .30 * wv) * up, (-.25 + .35 * wl) * up), -NEAR: (.25 * up, -.10 * up, 0)}
        p["tail"] = (.3 * wv * up, .25 * up)
        p["hf"] = {s: (.3 + .3 * up, .2 * up) for s in (-1, 1)}
        p["eyes"] = "happy" if .30 < u < .80 else "open"
        p["mouth"] = "open" if .2 < u < .84 else "shut"
        if i in (1, 15):
            p["eyes"] = "shut"
    elif a == "cheer":
        # seals clap: chest right up, both flippers brought together in front and flung apart, bouncing on its belly
        beat = tau * 4 * u
        clap = .5 + .5 * math.cos(beat)  # 1 = together
        hop = max(0.0, math.sin(tau * 2 * u))
        p["chest"] = (0, .50 + .08 * hop, 0)
        p["head"] = (0, -.05 + .08 * hop, .08 * math.sin(tau * 2 * u))
        p["fl"] = {s: (.25 + .85 * clap, .55 - .15 * clap, .35 * clap) for s in (-1, 1)}
        p["tail"] = (.3 * math.sin(beat / 2), .5 * hop)
        p["hf"] = {s: (.3 + .5 * hop, .3 * hop) for s in (-1, 1)}
        p["eyes"], p["mouth"] = "happy", "open"
        X["lift"] = 8 * hop
        X["sy"], X["sx"] = 1 + .05 * math.sin(tau * 2 * u), 1 - .03 * math.sin(tau * 2 * u)
    elif a == "dance":
        beat = math.sin(tau * 4 * u)
        bob = abs(math.sin(tau * 2 * u))
        X["sy"], X["sx"] = 1 - .07 * bob + .04, 1 + .05 * bob - .02
        if i >= 16:
            X["turn"] = min(1.0, (i - 16 + .5) / 15) * tau
        p["root"] = (.04 * beat, 0, 0, .08 * beat, 0, .14 * beat)  # rocking from side to side on its belly
        p["chest"] = (.10 * beat, .28 + .10 * bob, -.08 * beat)
        p["head"] = (.10 * beat, .04 * bob, .18 * beat)
        p["fl"] = {s: (.15, .55 * max(0.0, beat * s) + .1, .2 * max(0.0, beat * s)) for s in (-1, 1)}
        p["hips"] = (-.20 * beat, .05)
        p["tail"] = (-.35 * beat, .25 * bob)
        p["hf"] = {s: (.3 + .4 * bob, .25 * bob) for s in (-1, 1)}
        p["eyes"], p["mouth"] = "happy", "open"
    elif a == "sleep":
        k = (.45, .85, 1)[min(i, 2)]
        br = math.sin(tau * (i - 2) / 10) if i >= 2 else 0.0
        p["root"] = (0, 0, 0, 0, 0, .10 * k)
        p["chest"] = (0, -.06 * k, 0)  # chin on the floor
        p["head"] = (.20 * k, -.22 * k + .012 * br, -.22 * k)
        p["hips"] = (.35 * k, 0)
        p["tail"] = (.45 * k, 0)  # curled round to one side
        p["fl"] = {s: (.25 * k, -.05, 0) for s in (-1, 1)}
        p["hf"] = {s: (.05, 0) for s in (-1, 1)}
        p["eyes"] = "shut" if i >= 2 else "half"
        X["sy"], X["sx"] = 1 - .05 * k + .025 * br, 1 + .03 * k - .012 * br
    elif a == "guard":
        rock = math.sin(tau * u)
        p["root"] = (0, .02 * rock, 0, 0, 0, 0)
        p["chest"] = (0, .40 + .04 * rock, 0)
        p["head"] = (0, -.18, 0)  # chin tucked, watching
        p["fl"] = {s: (.45, .0, .0) for s in (-1, 1)}  # planted wide and ahead
        p["tail"] = (0, .15)
        p["hf"] = {s: (.5, .1) for s in (-1, 1)}
        X["sy"], X["sx"] = .98 + .01 * rock, 1.02
    elif a == "punch":
        # the flipper slap: it rears and twists away with the near flipper drawn back and up, then throws its whole
        # front round and down, the flipper sweeping across flat; the paddle trails, then snaps through
        coil = keyed([(0, 0.0), (.20, .8), (.34, 1.0), (.50, 0.0), (1, 0.0)], u)
        hit = keyed([(0, 0.0), (.34, 0.0), (.50, 1.0), (.64, .8), (.85, 0.0), (1, 0.0)], u)
        lunge = keyed([(0, 0.0), (.30, -.4), (.36, -.45), (.52, 1.0), (.64, 1.0), (1, 0.0)], u)
        p["root"] = (0, 0, 0, .18 * coil - .22 * hit, 0, -.08 * coil + .10 * hit)
        p["chest"] = (.30 * coil - .40 * hit, .40 + .20 * coil - .22 * hit, 0)
        p["head"] = (-.20 * coil + .15 * hit, -.12 + .10 * hit, 0)
        p["fl"] = {NEAR: (-.70 * coil + 1.15 * hit, .25 + .95 * coil - .25 * hit, -.45 * coil + .55 * hit), -NEAR: (.40, 0, 0)}
        p["hips"] = (-.15 * coil + .15 * hit, 0)
        p["tail"] = (-.5 * coil + .6 * hit, .2 + .3 * hit)
        p["hf"] = {s: (.4 + .4 * hit, .2 * hit) for s in (-1, 1)}
        p["mouth"] = "open" if .2 < u < .8 else "shut"
        X["along"] = 14 * max(lunge, 0) + 8 * min(lunge, 0)
        X["sx"], X["sy"] = 1 + .07 * hit - .03 * coil, 1 - .05 * hit + .03 * coil
    elif a == "hit":
        k = keyed([(0, .6), (.2, 1.0), (.55, .7), (1, .25)], u)
        p["root"] = (0, 0, 0, 0, -.12 * k, 0)
        p["chest"] = (0, .30 + .30 * k, 0)
        p["head"] = (0, .35 * k, -.10 * k)
        p["fl"] = {s: (-.2 * k, .75 * k, .3 * k) for s in (-1, 1)}
        p["hips"] = (0, .10 * k)
        p["tail"] = (0, .3 * k)
        p["hf"] = {s: (.6 * k, .3 * k) for s in (-1, 1)}
        p["eyes"], p["mouth"] = "hurt", "open"
        X["along"], X["tilt"] = -10 * k, -8 * k
        X["sx"], X["sy"] = 1 - .08 * k, 1 + .07 * k
    elif a == "dodge":
        # it drops flat and slides back out of the way on its belly
        k = keyed([(0, .35), (.3, 1.0), (.6, 1.0), (1, .3)], u)
        p["chest"] = (0, -.05 * k, 0)
        p["head"] = (0, .16 * k, .08 * k)
        p["fl"] = {s: (.55 * k, .05, 0) for s in (-1, 1)}
        p["tail"] = (0, .25 * k)
        p["hf"] = {s: (.6 * k, .25 * k) for s in (-1, 1)}
        p["mouth"] = "open" if i > 3 else "shut"
        X["along"] = -9 * k
        X["sy"], X["sx"] = 1 - .16 * k, 1 + .09 * k
    elif a == "ko":
        # knocked back and up, it rolls over onto its back and lies still, flippers loose (the game then turns it to dust)
        t = min(i, 6) / 6
        over = ez(cl(t / .7))
        air = math.sin(pi * cl(t / .7)) if t < .7 else 0.0
        p["root"] = (0, 0, 0, 0, -.20 * air, -2.35 * over)
        p["chest"] = (0, .12 * air - .05 * over, 0)
        p["head"] = (.15 * over, .25 * air - .10 * over, -.15 * over)
        p["fl"] = {NEAR: (.15 * over, .55 * over, .25 * over), -NEAR: (-.10 * over, .35 * over, .2 * over)}
        p["hips"] = (.10 * over, 0)
        p["tail"] = (.15 * over, .15 * air)
        p["hf"] = {s: (.5 * over, 0) for s in (-1, 1)}
        p["eyes"] = "hurt" if i < 2 else "out"
        p["mouth"] = "open"
        X["along"], X["lift"], X["tilt"] = -12 * over, 12 * air, -6 * air
    return p, X


def stage_move(m, a, i, P):
    if a in ("idle", "run"):
        return played(move, 10.0)(m, a, i)
    up = {s: ez(cl(((P.get(k) or (0, 0))[1] - .38) / .55)) for s, k in ((-1, "front"), (1, "back"))}
    k = max(up.values())
    tuck, sway, nod, turn = P.get("tuck", 0.0) or 0.0, P.get("sway", 0.0), P.get("nod", 0.0), P.get("turn", 0.0)
    p = {"chest": (0, .12 + .40 * k, 0), "head": (.30 * turn, .04 - nod * .8, .05 * sway), "hips": (.10 * sway, .15 * abs(tuck)), "tail": (.3 * sway, .2 * k + .3 * abs(tuck)),
         "fl": {s: (.15 * up[s] + .3 * tuck, (1.2 + .2 * sway * s) * up[s], .1 * up[s]) for s in (-1, 1)}, "hf": {s: (.3 + .3 * k, .2 * k) for s in (-1, 1)},
         "eyes": P["eyes"], "look": (cl(turn, -1, 1) * .4, 0), "mouth": "open" if (P["eyes"] in ("happy", "hurt") or k > .5 or nod > .15) else "shut"}
    return p, dict(sx=P["sx"], sy=P["sy"], tilt=P["tilt"], lift=P["lift"], along=P["along"], turn=0.0)


STAGE = None
OWN = bool(os.environ.get("OWN"))  # previews: Critter Catch's moves without the stage poses file


def own_move(m, a, i):
    """Critter Catch's moves as a seal pup makes them, drawn on the rig (not read off the flat cut-out poses). Each
    starts from or ends on the lying rest pose (the standing loop's picture 0) and keeps the game's slots."""
    n = SLOTS[a]
    t = i / (n - 1)
    R, X = move(m, "idle", 0.0)
    p = dict(R)

    def put(c, eyes="open"):
        fl = {s: (c.get("fs", 0) + c.get("fa", 0) * s, c.get("fu", 0) + c.get("fd", 0) * s, .1 * c.get("fu", 0)) for s in (-1, 1)}
        p.update(chest=plus(R["chest"], (c.get("cy", 0), c.get("cp", 0), c.get("cr", 0))), head=plus(R["head"], (c.get("hy", 0), c.get("hp", 0), c.get("hr", 0))),
                 hips=(c.get("hs", 0), c.get("hk", 0)), tail=plus(R["tail"], (c.get("ts", 0), c.get("tl", 0))),
                 fl={s: plus(R["fl"][s], fl[s]) for s in (-1, 1)}, hf={s: plus(R["hf"][s], (c.get("hf", 0), .5 * c.get("hf", 0))) for s in (-1, 1)},
                 eyes=eyes, mouth="open" if c.get("mouth", 0) > .5 else "shut", look=(c.get("lx", 0), c.get("ly", 0)))
        X.update(sx=c.get("sx", 1.0), sy=c.get("sy", 1.0), tilt=c.get("tilt", 0.0), turn=c.get("turn", 0.0))
        return p, X

    if a == "spawn":  # 0-9 in the air (the game lifts and grows it): flippers thrown wide; 10-16 it lands on its belly and settles
        c = chan({"fu": [(0, 1.0), (.5, .9), (.64, .45), (.76, .12), (1, 0)], "fd": [(0, .1), (.3, -.1), (.6, .08), (1, 0)], "cp": [(0, .30), (.5, .22), (.66, -.06), (.82, .05), (1, 0)],
                  "hp": [(0, .20), (.5, .12), (.68, -.14), (.84, .04), (1, 0)], "tl": [(0, .5), (.5, .6), (.68, -.1), (.84, .15), (1, 0)], "ts": [(0, .3), (.3, -.3), (.6, .2), (1, 0)],
                  "hf": [(0, .5), (.55, .4), (.7, 0), (1, 0)], "hk": [(0, .25), (.55, .15), (.7, 0), (1, 0)],
                  "sy": [(0, 1.04), (.55, 1.03), (.68, .90), (.82, 1.035), (.92, .99), (1, 1)], "sx": [(0, .975), (.55, .98), (.68, 1.07), (.82, .98), (.92, 1.005), (1, 1)],
                  "mouth": [(0, 1), (.7, 1), (.8, 0), (1, 0)], "tilt": [(0, -3), (.6, 2), (.75, 0), (1, 0)]}, t)
        return put(c, "happy" if t < .62 else "open")
    if a == "call":  # it props itself up, throws its head back and barks
        c = chan({"cp": [(0, 0), (.14, -.04), (.42, .42), (.70, .38), (1, 0)], "hp": [(0, 0), (.14, -.06), (.42, .34), (.56, .26), (.70, .34), (1, 0)], "fu": [(0, 0), (.42, .22), (.70, .18), (1, 0)],
                  "tl": [(0, 0), (.5, .35), (.75, .3), (1, 0)], "hf": [(0, 0), (.45, .3), (.75, .25), (1, 0)], "sy": [(0, 1), (.14, .975), (.42, 1.04), (.7, 1.03), (1, 1)],
                  "sx": [(0, 1), (.14, 1.015), (.42, .975), (.7, .98), (1, 1)], "mouth": [(0, 0), (.22, 0), (.3, 1), (.76, 1), (.84, 0), (1, 0)]}, t)
        return put(c, "happy" if .3 <= t <= .8 else "open")
    if a == "alarm":  # 0-3 it starts up onto its flippers; 4-7 it stares up at the Basket, trembling (a loop)
        k = ez(cl(i / 3))
        over = math.sin(pi * cl(i / 3)) * .5
        sh = math.sin(tau * (i - 4) / 4) if i >= 4 else 0.0
        return put(dict(cp=.46 * k + .08 * over, hp=.30 * k + .06 * over, hr=.03 * sh, fu=.25 * k + .10 * over, fd=.04 * sh, fa=.04 * sh, tl=.45 * k, ts=.25 * sh, hf=.35 * k + .1 * sh,
                        sy=1 + .05 * over, sx=1 - .025 * over, tilt=-3.5 * k - 2 * over + .8 * sh, ly=.5 * k, mouth=1.0 * (k > .3)))
    if a == "flail":  # pulled up in the light: it paddles its flippers and its tail whips (a loop)
        f = tau * i / n
        return put(dict(cp=.20 + .06 * math.sin(f), hp=.10, cr=.10 * math.sin(f), cy=.10 * math.cos(f), fu=.55, fd=.35 * math.sin(f), fa=.40 * math.cos(f), ts=.8 * math.sin(f + 1.2),
                        tl=.35 + .2 * math.cos(f), hs=.25 * math.sin(f + .6), hf=.4 + .2 * math.sin(f + .6), tilt=5 * math.sin(f + .4), mouth=1), "hurt")
    if a == "burst":  # out of the broken Basket: flippers flung wide, a belly landing, a good shake, and it settles
        shake = math.sin(tau * 2 * (t - .46) / .36) * math.sin(pi * (t - .46) / .36) if .46 < t < .82 else 0.0
        c = chan({"fu": [(0, .55), (.12, 1.05), (.26, .9), (.40, .2), (.55, .06), (1, 0)], "cp": [(0, .15), (.14, .34), (.40, -.08), (.52, .04), (1, 0)], "hp": [(0, .10), (.14, .22), (.40, -.14), (.52, 0), (1, 0)],
                  "tl": [(0, .3), (.14, .7), (.4, -.1), (.55, .2), (1, 0)], "hf": [(0, .3), (.14, .5), (.4, 0), (1, 0)],
                  "sy": [(0, .95), (.12, 1.07), (.28, 1.03), (.40, .91), (.52, 1.02), (.62, 1), (1, 1)], "sx": [(0, 1.03), (.12, .96), (.28, .98), (.40, 1.06), (.52, .99), (.62, 1), (1, 1)],
                  "mouth": [(0, 1), (.3, 1), (.36, 0), (1, 0)]}, t)
        c.update(hy=.30 * shake, hr=.22 * shake, cy=-.14 * shake, cr=.10 * shake, ts=.9 * shake, fd=.12 * shake, tilt=2.5 * shake)
        return put(c, "happy" if t < .3 else ("shut" if abs(shake) > .25 else "open"))
    # look: 0-7 a quick glance over each shoulder; 8-14 it turns to bolt, ending exactly in the run's first picture, mirrored (facing screen-left)
    if i <= 7:
        g = keyed([(0, 0), (.30, .42), (.62, -.36), (1, 0)], i / 7)
        return put(dict(hy=g, hr=.10 * g, hp=.08 * abs(g), cy=.25 * g, cp=.10 * abs(g), lx=cl(g * 2.2, -1, 1), ts=-.3 * g))
    w = ez((i - 7) / 7)
    Pr, Xr = move(m, "run", 0)
    p2, X2 = mix(dict(R, root=R.get("root", (0,) * 6), hips=R.get("hips", (0, 0))), Pr, w), mix(X, Xr, w)
    p2["look"] = (-.6 * math.sin(pi * w) - .25 * w, 0)  # the eyes go first
    X2["turn"] = TURNED * w
    X2["sy"], X2["sx"] = X2["sy"] * (1 - .04 * math.sin(pi * w)), X2["sx"] * (1 + .03 * math.sin(pi * w))
    return p2, X2


def stand_move(m, i):
    """A seal pup lying and waiting: it breathes, lifts its head to look each way, its hind flippers fan and its
    tail sways, and it pats the ground once with a front flipper."""
    B = stand_beat(i)
    p, X = move(m, "idle", 0.0)
    u, w = B["u"], B["wake"]
    p["chest"] = plus(p["chest"], (.35 * B["body"], .03 * B["br"] + .05 * abs(B["yaw"]), 0))
    p["head"] = plus(p["head"], (.8 * B["yaw"], .02 * B["late"] + .05 * abs(B["yaw"]), .12 * B["yaw"] + .02 * B["shift"]))
    p["tail"] = plus(p["tail"], (.30 * math.sin(tau * 2 * u) * (.5 + .5 * w), 0))
    p["hf"] = {s: plus(p["hf"][s], (.22 * w * math.sin(tau * 3 * u + s), .12 * w * max(0.0, math.sin(tau * 3 * u + s)))) for s in (-1, 1)}
    p["fl"] = {s: plus(p["fl"][s], (0, .20 * B["flick"] if s == NEAR else 0.0, 0)) for s in (-1, 1)}
    p["eyes"] = "shut" if B["blink"] else "open"
    p["look"] = (B["look"], 0)
    X["sy"], X["sx"] = 1 + .012 * B["br"], 1 - .006 * B["br"]
    return p, X


def shape(m, a, i):
    p, X = stand_move(m, i) if a == "stand" else own_move(m, a, i) if (a in SLOTS and (STAGE or OWN)) else stage_move(m, a, i, eased(STAGE[a], i, a)) if STAGE else played(move, 10.0)(m, a, i)
    V, A = C.pose(m, p)
    yaw = (1.0 if a in SIDE else .40) + X["turn"]
    tilt = math.radians(X["tilt"])
    M = roty(tilt) @ np.diag([X["sx"], X["sx"], X["sy"]]).astype(np.float32) @ rotz(yaw) * m.K["scale"]
    mid = np.array([0, 0, .6], np.float32)
    t = np.array([X["along"] * ART, 0, X["lift"] * ART], np.float32) + mid - roty(tilt) @ mid
    V = (V - np.array([0, m.mid_y, 0], np.float32)) @ M.T + t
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
    share, of = (int(v) for v in os.environ.get("PART", "0/1").split("/"))
    jobs = [j for j in jobs[share::of] if not os.path.exists(f"{out}/{kind}-{j[0]}-{j[1]:02d}.png")]
    if not jobs:
        return
    E = os.environ.get
    m = C.build(kind, cache=f"/tmp/jk/{kind}.npz")
    st = Stage(m, res=(W, H), ss=int(E("SS", "1")), samples=int(E("S", "12")), fur=m.K["fur"], shadow=False)
    st.camera((0, 0, 1.22), (0, -10, 2.35), W / PX)
    t0 = time.time()
    for a, i in jobs:
        V, A = shape(m, a, i)
        st.shot(V, A, f"{out}/{kind}-{a}-{i:02d}.png", bg=E("BG") or None)
        print(a, i, round(time.time() - t0), flush=True)


if __name__ == "__main__":
    main()
