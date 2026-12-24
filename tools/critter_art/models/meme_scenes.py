"""Critter Memes' own templates: our critters acting out meme ideas (user 2026-12-23 "critter versions but they have to
look proper"). meme_scenes.py <scene> <out.png>, in Blender's Python; meme_compose.py then puts each on its backdrop."""
from meme_kit import *

MOUTH = (-.47, .17)


def back():
    camera(4.0, (.06, 1.16))
    # walking off to the right together, paw in paw: he looks back over his shoulder at a shiny star
    him = Actor("pilfurr", (.02, 0, 0), 1.05, action="walk", frame=4, yaw=1.05)
    hide(him, "sack")
    him.turn(x=.05, y=-.05, z=-1.72)
    him.look(-.32, -.10, small=.92)
    him.brows(tilt=.04, up=.30, thick=.028, col="#3a3552")
    him.mouth("o", -.672, .205, .10)
    her = Actor("loafhare", (1.36, .05, 0), 1.10, action="walk", frame=10, yaw=.55)
    her.turn(x=.0, y=.04, z=-1.20)
    her.look(-.30, .04, wide=1.12, small=.9)
    her.brows(tilt=.42, up=.02, thick=.024)
    her.mouth("yell", -.388, .150, .070, h=.75)
    him.arm(1, (.72, -.40, .72), "relax", pole=(0, .3, -1))
    him.arm(-1, (-.46, -.50, .56), "relax", pole=(.3, .3, -1))
    her.arm(-1, (.82, -.44, .76), "relax")
    her.arm(1, (1.86, -.40, .84), "relax")
    star = Actor("starmite", (-1.36, -1.0, -.12), .96, action="walk", frame=3, yaw=-.42)
    star.eyes("happy")
    star.arm(-1, (-1.94, -1.25, .60), "relax", pole=(-1, 0, .2))
    star.arm(1, (-.80, -1.15, .50), "relax", pole=(1, 0, .2))


def _sloth(yaw, turn):
    a = Actor("mosslow", (0, 0, 0), 1.2, yaw=yaw)
    a.turn(z=turn)
    return a


def no():
    camera(2.95, (.0, 1.16))
    a = _sloth(.35, .30)
    a.turn(x=-.14, y=.13)
    a.eyes("shut")
    a.brows(tilt=.10, up=.42, w=.9, thick=.026, col="#4a2c1a")
    a.mouth("frown", -.412, .165, .055)
    a.arm(-1, (-.80, -.95, 1.42), "open", palm=(-.15, -1, .05), aim=(-.18, -.05, 1), pole=(-1, .2, -.7), size=1.1)
    a.arm(1, (.60, -.55, .62), "relax", palm=(-1, 0, 0), aim=(-.2, -.3, -1), pole=(1, .3, 0))


def yes():
    camera(2.95, (.0, 1.16))
    a = _sloth(.25, .05)
    a.turn(x=.02, y=-.12)
    a.eyes("happy")
    a.brows(tilt=-.10, up=.50, thick=.026, col="#4a2c1a")
    a.mouth("yell", -.408, .175, .062, h=.62)
    a.arm(1, (1.05, -.80, 1.32), "relax", palm=(0, 0, -1), aim=(1, -.2, .35), pole=(.4, .2, -1), size=1.1)
    a.arm(-1, (-.62, -.55, .62), "relax", palm=(1, 0, 0), aim=(.2, -.3, -1), pole=(-1, .3, 0))


def yell():
    camera(3.62, (.02, 1.06))
    a = Actor("burrguard", (-.80, .1, .02), 1.08, yaw=.62)
    a.lean(x=0, y=.10 + .025 * wave(2))
    a.mouth("yell", -.668, .120, .105, h=1.0 + .30 * wave(3))
    a.arm(1, (.30 + .05 * wave(3), -.80, 1.02 + .09 * wave(3, .1)), "fist", palm=(0, 0, -1), aim=(1, -.2, .10), pole=(0, 0, -1), stretch=1.75)
    a.arm(-1, (-1.10, -1.1, .85), "fist", aim=(.3, -1, .4), pole=(-1, 0, -.4))
    b = Actor("moplet", (1.04, .35, .32), 1.06, yaw=-.22)
    b.lids(low=.42 if abs(T - .6) > .07 else .95, col="#7a5236")
    b.mouth("flat", -.478, -.012, .055 - .012 * max(0, wave(2)))
    b.arm(-1, (.62, -.70, .74), "relax", aim=(.6, -.6, -.2), pole=(-1, 0, -.3))
    b.arm(1, (1.55, -.70, .74), "relax", aim=(-.4, -.6, -.2), pole=(1, 0, -.3))
    table(1.10, -.62, .60, .84)
    turned(None, (1.08, -.80, .645), [(0, 0), (.16, 0), (.30, .035), (.31, .05), (.29, .055), (.15, .02), (0, .02)], "#ffffff")
    for x, y, r in ((-.10, 0, .4), (.08, -.05, -.5), (0, .05, 0.0), (.14, .04, -.9), (-.02, -.07, .9)):
        soft(None, (1.08 + x, -.80 + y, .75), (.115, .05, .06), "#7cc152" if r > 0 else "#5fae48", lambda n, p, t=r: Vector((p.x, p.y, p.z + .5 * t * p.x)), det=4, w=.012)
    for x in (-.09, .11):
        soft(None, (1.08 + x, -.90, .79), (.045, .045, .045), "#ee5a4a", det=4, w=.012)


def table(x, y, z, half, cloth="#f3ede0"):
    box(None, (x, y, z), (half, .42, .045), "#b98352")
    box(None, (x, y - .40, z - .52), (half - .05, .02, .49), cloth, round_=.015)


def buttons():
    camera(3.0, (.0, 1.12))
    a = Actor("pebblotter", (0, .25, .02), 1.30, yaw=.0)
    hide(a, "stone")
    side = max(-1.0, min(1.0, 1.6 * math.cos(T * math.tau)))  # to the red one, to the blue one
    a.turn(x=.10, y=.10 * side, z=-.12 * side)
    a.look(-.20 * side, -.20, wide=1.14, small=.80)
    a.brows(tilt=-.42, up=.10, thick=.028)
    a.mouth("frown", MOUTH[0], MOUTH[1], .085)
    # a desk that tips towards us, and two big buttons on it
    desk = bone("desk", None, (0, -.80, .44))
    desk.rotation_euler.x = .55
    box(desk, (0, 0, 0), (1.32, .40, .09), "#a7afc4", round_=.05)
    box(None, (0, -.75, .02), (1.22, .34, .36), "#7d859c", round_=.05)
    for x, c, d in ((-.60, "#f0483e", "#ffa79c"), (.60, "#3f8ef0", "#a9d2ff")):
        turned(desk, (x, 0, .085), [(0, 0), (.34, 0), (.345, .03), (.32, .05), (.30, .05)], "#e9edf5")
        turned(desk, (x, 0, .10), [(.27, 0), (.27, .11), (.235, .155), (.12, .175), (0, .178)], lambda p, c=c, d=d: mix(c, d, step(.06, .05, math.hypot(p.x + .10, (p.y - .09) * 1.5)) * (p.z > .1)))
    a.arm(-1, (-.50 - .07 * side, -1.05, 1.02 + .02 * wave(4)), "open", palm=(0, -.3, -1), aim=(-.25, -1, -.5), pole=(-1, 0, .1), stretch=1.6)
    a.arm(1, (.30, -.62, 1.16), "relax", palm=(0, 1, 0), aim=(-.4, -.1, 1), pole=(1, 0, -.6))
    for x, z, k in ((-.60, 1.98, 1.2), (.64, 1.86, 1.35), (.72, 1.55, 1.0), (-.70, 1.60, .9)):
        fall = (T * 2 + x * 1.7) % 1
        drop(None, (x * (1 + .12 * fall), -.8, z + (.10 - .34 * fall if T else 0)), k * (1 if not T else min(1, 4 * fall, 4 * (1 - fall)) + .02))


def mind():
    camera(3.35, (.0, 1.05))
    a = Actor("weirwarden", (-.12, .30, .20), 1.18, yaw=.20)
    a.turn(y=-.07)
    a.lids(low=.24, tilt=0, col="#8f5e3c")
    a.mouth("smirk", MOUTH[0] * 1.0, MOUTH[1], .075)
    a.arm(-1, (-.72, -.60, .84), "relax", aim=(.5, -.6, -.1), pole=(-1, 0, -.2))
    a.arm(1, (.62, -.62, .92), "relax", palm=(-1, -.2, 0), aim=(.5, -.6, .1), pole=(1, 0, -.4))
    box(None, (0, -.50, .74), (1.48, .42, .045), "#b98352")
    box(None, (0, -.95, -.02), (1.30, .03, .70), "#fbf7ee", round_=.02, rot=(-.10, 0, 0))
    mug((.86, -.62, .785), "#5aa9e6", 1.25)


def boat():
    camera(3.3, (.0, 1.10))
    tip = .13 + .05 * wave()
    bob = .035 * wave(1, .25)
    a = Actor("tickcub", (-.06, .12, .30 + bob), 1.18, yaw=.28)
    a.lean(y=tip * .6)
    a.eyes("happy")
    a.arm(1, (.50, -.80, 1.02 + bob), "relax", palm=(-1, -.2, 0), aim=(.5, -.6, .1), pole=(1, 0, -.4))
    a.arm(-1, (-.56, -.62, .80), "relax", aim=(.3, -.7, -.3), pole=(-1, 0, -.3))
    mug((.54, -.98, .93 + bob), "#f4efe4", 1.15)
    hull = bone("hull", None, (0, 0, .52 + bob))
    hull.rotation_euler.y = tip
    # a rowing boat: ribs from bow to stern, planks along it, open on top
    n, m = 60, 24
    vs, fs = [], []
    for i in range(n + 1):
        u = 2 * i / n - 1
        wide, rise = .60 * (1 - abs(u) ** 2.6) + .02, .26 * abs(u) ** 2.4
        for j in range(m + 1):
            t = -math.pi / 2 + math.pi * j / m
            vs.append((1.36 * u * (1 - .16 * math.cos(t) ** 2), math.sin(t) * wide, rise - math.cos(t) ** .7 * (.56 + rise * .35)))
    for i in range(n):
        for j in range(m):
            q = i * (m + 1) + j
            fs.append([q, q + m + 1, q + m + 2, q + 1])

    def wood(p, _n):
        rise = .26 * abs(p[0] / 1.3) ** 2.4
        k = (p[2] - rise) / .115
        return mix("#b9743f", "#7d4727", step(.10, .04, abs(k - round(k))))
    o = inked(mesh("hull", hull, vs, fs, mat("hull", attr=True), tint=wood))
    for sgn in (-1, 1):
        rim = [(1.37 * (2 * i / 24 - 1), sgn * (.60 * (1 - abs(2 * i / 24 - 1) ** 2.6) + .02), .26 * abs(2 * i / 24 - 1) ** 2.4) for i in range(25)]
        limb(hull, rim, [.045, .05, .045], "#d99a5c", n=60, seg=12)
    # water coming in
    for x, h in ((-.86, .52), (.92, .40)):
        limb(hull, [(x, -.05, .0), (x + .02, -.05, h * .7), (x + .10, -.10, h), (x + .19, -.16, h * .62)], [.05, .042, .035, .012], lambda p: mix("#8fd3ff", "#eefaff", .5 + .5 * math.sin(p.x * 60 - T * math.tau * 3)), n=20, seg=12, w=.010)
        for k in range(3):
            drop(hull, (x + .20 + .07 * k, -.2, h * (.95 - .22 * k)), .6)
    # the sea, over the hull's bottom
    top = [(-2.2 + 4.4 * i / 60, .47 + .035 * math.sin(i * .72 + T * math.tau) + .015 * math.sin(i * 1.7 + 1 - T * math.tau)) for i in range(61)]
    for y, dz, c in ((-1.3, 0, "#4f9fd0"), (-1.5, -.17, "#3f8bc0"), (-1.7, -.36, "#3279ad")):
        pts = [(x + (.35 if dz else 0) * (y + 1.3), z + dz) for x, z in top]
        vs = [(x, y, z) for x, z in pts] + [(x, y, -1.5) for x, _z in pts]
        mesh("sea", None, vs, [[i, i + 1, 61 + i + 1, 61 + i] for i in range(60)], mat("sea", c, emit=1), smooth=False)
        line(None, [(x, y - .02, z) for x, z in pts], .012, "#e6f6ff", 240)


if __name__ == "__main__":
    globals()[sys.argv[1]]()
    shoot(sys.argv[2])
