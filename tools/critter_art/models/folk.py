"""Kelp dogs, mist hares, geckos, goats, a star, spiders, chimes, clock bears, stumps, post, and the rest."""
from forms import *
from critters import _nose
from sky import _beak, _cat4, _cat_head
from things import _bear_head, _sit
from water import _bird_feet
from wood import _deer


def _dog_face(c, head, fur, pale, dark, k=1.0, iris="#5a3218", paint=None):
    def hc(p):
        z = p.z / k - .28
        q = mix(fur, pale, step(E, -E, math.hypot(p.x / k * .95, (z + .15) * 1.1) - .165) * (p.y < 0))
        q = paint(p, q) if paint else q
        return cheeks(q, p, .29 * k, .19 * k, .065 * k)
    soft(head, (0, 0, .28 * k), (.40 * k, .37 * k, .34 * k), hc, snout(.13 * k), det=6)
    c.eyes2(head, .150 * k, -.318 * k, .345 * k, .094 * k, yaw=.36, iris=iris, lines=dark)
    _nose(head, (0, -.485 * k, .215 * k), (.068 * k, .046 * k, .048 * k))
    c.mouth(head, -.470 * k, .130 * k, .075 * k, cat=True)


def kelpup():
    c = Critter(1.80, .58, "#0f3020")
    b = c.b["hips"]
    b.location.z = .48
    kelp, deep, pale = "#3f9a55", "#23683c", "#b5dc8f"
    soft(b, (0, 0, .06), (.37, .34, .44), lambda p: mix(mix(kelp, pale, step(E, -E, oval(p.x, p.z, 0, -.04, .20, .25) * .2) * (p.y < 0)), deep, step(.012, .005, abs((abs(p.x) + .06 * math.sin(p.z * 9)) - .28)) * .8), pear(.14), det=6)
    c.head = "head"
    head = c.bone("head", b, (0, -.03, .42))
    _dog_face(c, head, kelp, pale, "#0f3020", 1.02, "#5a7a1c")
    for s in (-1, 1):
        floppy(c, head, s, (s * .30, .03, .52), (.135, .06, .32), lambda p: mix(deep, "#6fbf5f", step(.015, .05, abs(p.x))), .10, .9)
        soft(b, (s * .30, -.235, -.02), (.052, .035, .052), "#e0b83c", det=3, w=.011)
    c.sit(b, .13, .10, .48, .085, kelp, deep, hx=.28)
    sh = bone("shell", head, (.13, -.04, .60))
    soft(sh, (0, 0, 0), (.095, .06, .080), lambda p: mix("#fff0e0", "#e3b59a", step(.3, .8, math.sin(math.atan2(p.x, p.z + .08) * 12))), det=4, w=.011)
    t = c.bone("tail", b, (.20, .22, -.20), (0, 0, -.2))
    limb(t, [(0, 0, 0), (.22, .06, .02), (.34, .06, .22), (.32, .04, .44)], [.060, .070, .062, .035], lambda p: mix(deep, kelp, step(.0, .3, p.z)), n=30)
    c.sway(t, .04, .08, .30, .8)
    c.crown = ("head", (0, 0, .86))
    return c


def kelphound():
    c = Critter(1.72, .84, "#0f3020")
    kelp, deep, gold = "#3f9a55", "#23683c", "#a8a03a"
    b = quad(c, (.28, .52, .30), .68, lambda p: mix(deep, kelp, step(-.25, .1, p.z)), (.36, .080), deep, deep, .17, (-.32, .34), (.095, .125, .070))
    neck = c.bone("neck", b, (0, -.38, .12))
    limb(neck, [(0, .06, -.04), (0, -.08, .18), (0, -.12, .34)], [.19, .155, .15], kelp, n=26)
    c.sway(neck, .03, 0, 0, .6)
    c.head = "head"
    head = c.bone("head", neck, (0, -.13, .30))
    _dog_face(c, head, kelp, "#b5dc8f", "#0f3020", .84, "#7a7a1c")
    for s in (-1, 1):
        floppy(c, head, s, (s * .25, .03, .42), (.10, .05, .24), lambda p: mix(deep, "#6fbf5f", step(.015, .05, abs(p.x))), .08, .9)
        for k in range(5):
            m = c.bone(f"mane{s}{k}", neck, (s * (.13 + .025 * k), .04 + .055 * k, .34 - .055 * k), (-.10 + .10 * k, -s * (.34 + .05 * k), 0))
            leaf(m, (0, 0, 0), (math.pi, 0, 0), (.060, .025, .40 - .02 * k), lambda p: mix(gold, "#7a7a2a", step(.0, .4, -p.z)), .5, w=.011)
            c.sway(m, .10, s * .08, 0, k * .4)
    for y, z in ((-.15, .22), (.02, .26)):
        soft(b, (.10, y, z), (.045, .045, .045), "#e0c14c", det=3, w=.010)
    sh = bone("shell", neck, (0, -.23, .08))
    soft(sh, (0, 0, 0), (.080, .04, .070), lambda p: mix("#fff0e0", "#e3b59a", step(.3, .8, math.sin(math.atan2(p.x, p.z + .08) * 12))), det=4, w=.011)
    t = c.bone("tail", b, (0, .48, .10))
    limb(t, [(0, 0, 0), (0, .20, .06), (0, .28, .26), (0, .40, .42)], [.055, .060, .050, .026], kelp, n=28)
    c.sway(t, .10, 0, .32, .8)
    c.crown = ("head", (0, 0, .78))
    return c


def _mist_face(c, par, y, z, k=1.0):
    c.eyes2(par, .165 * k, y + .06, z + .06 * k, .100 * k, yaw=.34, iris="#5a6a9a", lines="#3a4258")
    soft(par, (0, y - .005, z - .055 * k), (.040 * k, .028 * k, .028 * k), "#ff9fb5", det=3, w=.010)
    c.mouth(par, y, z - .125 * k, .062 * k, cat=True)


def mistling():
    c = Critter(1.70, .60, "#3a4258")
    b = c.b["hips"]
    b.location.z = .58
    pale, low = "#eef2fc", "#c3cde6"
    soft(b, (0, 0, 0), (.50, .45, .46), lambda p: cheeks(mix(low, pale, step(-.42, .0, p.z)), p, .33, -.0, .075), lambda n, p: p.lerp(woolly(30, .085)(n, p), step(-.30, -.62, n.z)), det=6)
    _mist_face(c, b, -.455, .06, 1.05)
    for s in (-1, 1):
        ear(c, b, s, (s * .20, .02, .36), (.105, .065, .32), pale, "#ffc3d6", .18, .15, sway=.14, wave=.55)
        d = c.bone(f"drop{s}", b, (s * .24, -.05, -.50))
        soft(d, (0, 0, -.03), (.035, .035, .050), "#8fd0f5", lambda n, p: Vector((p.x * (1 - .7 * max(0, n.z)), p.y * (1 - .7 * max(0, n.z)), p.z)), det=3, w=.009, coat=1)
        c.sway(d, 0, .2, 0, s)

    def creeps(bones, step_, stride, beat):
        a = beat if step_ is None else math.sin(step_ * math.tau)
        bones["hips"].location.z += .025 * a
    c.creeps = creeps
    c.crown = ("hips", (0, 0, 1.12))
    return c


def foghare():
    c = Critter(1.50, .86, "#3a4258")
    pale, low = "#f4f7ff", "#c8d2ea"
    b = quad(c, (.27, .48, .28), .52, lambda p: mix(low, pale, step(-.24, .02, p.z)), (.26, .070), pale, low, .16, (-.30, .28), (.080, .15, .062), lambda n, p: Vector((p.x, p.y, p.z * (1 + .16 * n.y))))
    for s in (-1, 1):
        soft(b, (s * .19, .28, -.04), (.13, .20, .20), pale, det=5)
    c.head = "head"
    head = c.bone("head", b, (0, -.46, .20))
    soft(head, (0, 0, .10), (.29, .30, .28), lambda p: cheeks(lin(pale), p, .21, .02, .055), snout(.05), det=6)
    _mist_face(c, head, -.330, .10, .84)
    for s in (-1, 1):
        ear(c, head, s, (s * .11, .08, .30), (.080, .055, .27), pale, "#ffc3d6", .20, .20, back=-.40, sway=.18, wave=.45)
    t = c.bone("tail", b, (0, .50, .12))
    soft(t, (0, .04, .02), (.14, .13, .13), "#ffffff", woolly(18, .035), det=5)
    c.sway(t, .1, 0, .15, .6)
    c.sway(head, .04, 0, .03, .5)
    c.crown = ("head", (0, 0, .82))
    return c


def _spots(at, r, base, dark):
    return lambda p, k: mix(k, dark, max(step(.012, -.012, math.hypot(p.x - x, p.z - z) - r * q) for x, z, q in at))


def gemko():
    c = Critter(1.60, .72, "#4a2a0a")
    b = c.b["hips"]
    b.location.z = .46
    gold, pale, dark = "#f5b53a", "#ffe9ae", "#a5651c"
    sp = _spots(((-.26, .18, 1), (.28, .06, .8), (-.30, -.12, .7), (.24, .28, .6)), .045, gold, dark)
    soft(b, (0, 0, .02), (.32, .29, .38), lambda p: mix(sp(p, lin(gold)), pale, step(E, -E, oval(p.x, p.z, 0, -.03, .19, .26) * .2) * (p.y < 0)), pear(.10), det=6)
    c.head = "head"
    head = c.bone("head", b, (0, -.03, .36))
    hs = _spots(((-.05, .44, .8), (.10, .48, .6), (-.32, .30, .7)), .05, gold, dark)
    soft(head, (0, 0, .24), (.50, .38, .28), lambda p: cheeks(hs(p, mix(pale, gold, step(.02, .14, p.z))), p, .36, .15, .06), det=6)
    c.eyes2(head, .265, -.235, .36, .150, yaw=.42, iris="#e0902a", white="#fffbe6", lines="#4a2a0a", pupil=.55)
    c.mouth(head, -.365, .165, .17, curve=.06)
    for s in (-1, 1):
        for k in (-1, 0, 1):
            pass
        c.arm(s, b, (s * .25, -.10, .18), .34, [.068, .060, .056], gold, "hand", pale, .80, rest=(.42, -.16))
        c.leg(s, b, (s * .20, -.05, -.26), .07, .085, gold, (.13, .17, .065), pale, foot_z=.02)
    t = c.bone("tail", b, (-.22, .16, -.18), (0, 0, .15))
    limb(t, [(0, 0, 0), (-.26, .06, -.02), (-.46, .06, .16), (-.40, .04, .42), (-.20, .02, .42), (-.18, .0, .28), (-.29, .0, .27)], [.095, .090, .080, .070, .058, .046, .034], lambda p: mix(gold, dark, step(.3, .8, math.sin(p.z * 22 + p.x * 14)) * .6), n=60, seg=18)
    c.sway(t, .03, .08, .06, .8)
    gem = c.bone("gem", t, (-.30, -.02, .60))
    soft(gem, (0, 0, .02), (.115, .08, .155), lambda p: mix("#b9a9c9", "#f0e6ff", step(-.05, .06, p.x + p.z)), lambda n, p: p * (.72 / max(.5, abs(n.x) + abs(n.y) * .6 + abs(n.z))), det=3, w=.012, coat=1, rough=.1)
    c.sway(gem, 0, .2, .2, .3)
    c.reach = 1.35
    c.crown = ("head", (0, 0, .70))
    return c


def prismander():
    c = Critter(1.20, .86, "#141c3a")
    c.side_yaw, c.front_yaw = 1.05, .70
    b = c.b["hips"]
    b.location.z = .34
    blue, pale = "#5a7fc9", "#a5c3f0"
    dots = (("#ff9fd0", -.20, .06), ("#8ff0c9", .02, .02), ("#ffd257", .22, .08), ("#c9a0ff", .36, -.02), ("#8fe0ff", -.06, .14))

    def bc(p):
        k = mix(pale, blue, step(-.16, -.02, p.z))
        for h, y, z in dots:
            k = mix(k, h, step(.012, -.008, math.hypot(p.y - y, p.z - z) - .026))
        return k
    soft(b, (0, .06, 0), (.29, .56, .25), bc, det=6)
    for k, (y, h, col) in enumerate(((-.30, .20, "#ffc3e6"), (-.14, .30, "#c9f0ff"), (.03, .38, "#e0c9ff"), (.20, .32, "#c9ffe6"), (.36, .22, "#fff0b8"))):
        o = bone("spike", b, (0, y, .16))
        o.rotation_euler = (.10 - .14 * k, 0, 0)
        soft(o, (0, 0, h * .5), (.085, .085, h * .62), lambda p, col=col: mix(col, "#ffffff", step(.0, .05, p.x)), lambda n, p: p * (.80 / max(.62, max(abs(n.x + n.y), abs(n.x - n.y)) * .72 + abs(n.z) * .62)), det=3, w=.012, coat=1, rough=.1)
    c.head = "head"
    head = c.bone("head", b, (0, -.50, .10))
    soft(head, (0, 0, 0), (.32, .29, .22), lambda p: cheeks(mix(pale, blue, step(-.08, .02, p.z)), p, .22, -.06, .05), det=6)
    c.eyes2(head, .185, -.165, .125, .112, yaw=.46, iris="#3a5fb0", white="#f4fbff", lines="#141c3a")
    c.mouth(head, -.285, -.075, .11, curve=.05)
    for s in (-1, 1):
        for y, ph in ((-.24, 0), (.30, .5)):
            c.leg(s, b, (s * .24, y, -.10), .13, .062, blue, (.095, .125, .050), pale, phase=ph, toe=.04, foot_z=.03)
    t = c.bone("tail", b, (0, .56, .0))
    limb(t, [(0, 0, 0), (0, .24, -.12), (0, .48, -.08), (0, .56, .14), (0, .40, .24), (0, .32, .10), (0, .42, .05)], [.150, .115, .090, .075, .060, .046, .034], blue, n=60, seg=18)
    c.sway(t, .06, 0, .16, .8)
    c.wavers.append((t, (1, 0, 0), .35, 0))
    c.sway(head, .03, .03, .04, .5)
    c.crown = ("head", (0, 0, .50))
    return c


def _goat_head(c, head, wool, k=1.0, iris="#8a6a2a", dark="#33282a"):
    def hc(p):
        z = p.z / k - .20
        return cheeks(mix(wool, "#fff3e0", step(E, -E, math.hypot(p.x / k * 1.1, (z + .15) * 1.1) - .16) * (p.y < 0)), p, .21 * k, .10 * k, .055 * k)
    soft(head, (0, 0, .20 * k), (.30 * k, .29 * k, .32 * k), hc, snout(.12 * k), det=6)
    c.eyes2(head, .130 * k, -.245 * k, .255 * k, .086 * k, yaw=.38, iris=iris, lines=dark)
    soft(head, (0, -.395 * k, .115 * k), (.050 * k, .034 * k, .032 * k), "#ff9fae", det=3, w=.010)
    c.mouth(head, -.385 * k, .045 * k, .062 * k, cat=True)
    for s in (-1, 1):
        e = leaf(head, (s * .22 * k, .04, .34 * k), (-.1, s * 1.55, 0), (.075 * k, .045, .26 * k), lambda p: mix(wool, "#ffc3c9", step(.05, .03, abs(p.x)) * (p.y < 0)), .6, cup=.03)
        c.sway(e, .08, s * .14)
        c.wavers.append((e, (0, -s, 0), .75, s))


def cragkid():
    c = Critter(1.55, .70, "#33282a")
    wool = "#fbf6ea"
    b = quad(c, (.32, .42, .32), .60, lambda p: mix("#d9d0be", wool, step(-.3, -.05, p.z)), (.26, .082), wool, "#5a5360", .19, (-.24, .26), (.098, .115, .075), woolly(40, .04))
    c.head = "head"
    head = c.bone("head", b, (0, -.38, .20))
    _goat_head(c, head, wool, 1.05)
    for s in (-1, 1):
        limb(head, [(s * .10, .02, .48), (s * .13, .05, .60), (s * .11, .10, .70)], [.045, .036, .020], "#b8a583", n=10, seg=12)
    ring(head, (0, .08, -.03), .21, .20, .034, "#e0353f", n=40, tilt=.25)
    soft(head, (0, -.14, -.08), (.062, .055, .062), "#ffc93a", det=4, w=.011, coat=.8)
    soft(head, (0, -.12, -.14), (.018, .018, .018), "#7a5a14", det=2, w=.007)
    t = leaf(b, (0, .38, .10), (-.7, 0, 0), (.075, .06, .16), wool, .4)
    c.sway(t, .1, 0, .3, .8)
    c.crown = ("head", (0, 0, .86))
    return c


def summitgoat():
    c = Critter(1.85, .82, "#33282a")
    wool, horn = "#f3ecdc", "#6a6f80"
    b = quad(c, (.33, .54, .35), .72, lambda p: mix("#cfc5b2", wool, step(-.3, -.05, p.z)), (.34, .092), wool, "#5a5360", .20, (-.32, .34), (.105, .125, .078), woolly(44, .035))
    neck = c.bone("neck", b, (0, -.40, .16))
    limb(neck, [(0, .06, -.04), (0, -.05, .12), (0, -.08, .24)], [.22, .185, .17], wool, n=20)
    c.head = "head"
    head = c.bone("head", neck, (0, -.10, .22))
    _goat_head(c, head, wool, 1.02, "#a58a3a")
    for s in (-1, 1):
        h = c.bone(f"horn{s}", head, (s * .10, .0, .46))
        limb(h, [(0, 0, -.02), (s * .03, .02, .18), (s * .07, .16, .34), (s * .11, .36, .34), (s * .13, .48, .20)], [.072, .068, .060, .046, .024], lambda p: mix(horn, "#464a5a", step(.4, .9, math.sin((p.z + p.y) * 42))), n=44, seg=16)
        line(head, [(s * .06, -.285, .37), (s * .13, -.275, .385), (s * .20, -.22, .37)], .015, "#cfc5b2", 6)
    be = c.bone("beard", head, (0, -.30, .02))
    for x, L in ((-.07, .26), (.07, .26), (0, .36)):
        leaf(be, (x, -.01, .02), (math.pi - .1, x * 1.6, 0), (.065, .045, L), "#fffaf0", .7)
    c.sway(be, .10, .10, 0, .7)
    t = leaf(b, (0, .50, .16), (-.7, 0, 0), (.075, .06, .18), wool, .4)
    c.sway(t, .1, 0, .3, .8)
    c.sway(neck, .02, 0, 0, .5)
    c.crown = ("head", (0, 0, .96))
    return c


def wishburst():
    c = Critter(1.88, .74, "#5a3d10")
    b = c.b["hips"]
    b.location.z = .92
    gold, light, deep = "#ffd447", "#fff0a0", "#f0a92e"
    pts = []
    for i in range(10):
        a, r = i / 10 * math.tau, .94 if i % 2 == 0 else .52
        pts.append((math.sin(a) * r, math.cos(a) * r))
    edge = []
    for i, (x, z) in enumerate(pts):
        (px, pz), (nx, nz) = pts[i - 1], pts[(i + 1) % 10]
        for t in (.22, .08):
            edge.append((x + (px - x) * t, z + (pz - z) * t))
        for t in (.08, .22):
            edge.append((x + (nx - x) * t, z + (nz - z) * t))

    def col(p):
        k = mix(deep, gold, step(-.65, -.3, p.z + .15 * p.x))
        if p.y < 0:
            k = mix(k, light, step(E, -E, math.hypot(p.x, p.z) - .44))
            for i in range(5):  # a crease out to each point
                a = i / 5 * math.tau
                u, v = p.x * math.sin(a) + p.z * math.cos(a), p.x * math.cos(a) - p.z * math.sin(a)
                k = mix(k, "#fff6c9", step(.018, .008, abs(v)) * step(.50, .54, u) * step(.80, .76, u))
        return cheeks(k, p, .31, -.07, .08, "#ff9f8a")
    outline_shape(b, (0, 0, 0), edge, .34, col)
    c.eyes2(b, .165, -.325, .07, .118, yaw=.12, iris="#7a4a14", lines="#5a3d10")
    c.mouth(b, -.355, -.085, .105, curve=.02)
    m = c.bone("moon", b, (-.20, -.10, .80), (0, .3, 0))
    limb(m, [(.07, 0, .13), (-.05, 0, .09), (-.08, 0, -.02), (-.01, 0, -.11), (.09, 0, -.11)], [.012, .040, .050, .040, .012], "#fff0a0", n=22, seg=12, w=.011, emit=.4)
    c.sway(m, 0, .25, 0, .5)
    for k, a in enumerate((.95, 2.1, 4.2, 5.3)):
        o = c.bone(f"spark{k}", b, (math.sin(a) * .88, -.04, math.cos(a) * .80))
        soft(o, (0, 0, 0), (.055, .03, .075), "#fffbe0", lambda n, p: p * (.45 / max(.45, abs(n.x) + abs(n.z))), det=4, w=.008, emit=.8)
        c.sway(o, .0, .5, 0, k)
    for s in (-1, 1):
        c.arm(s, b, (s * .52, 0, -.02), .48, [.056, .052, .050], deep, "hand", gold, .74, rest=(.62, -.06))
        c.leg(s, b, (s * .19, 0, -.48), .27, .070, deep, (.145, .20, .10), gold, toe=.06, foot_z=.06)
    c.reach = 1.25
    c.crown = ("hips", (0, 0, .98))
    return c


def _spider(c, k, col, dark, down, glasses=False):
    """Two halves, as a spider has: head and legs in front, the big round back behind. Eight legs fan out all round."""
    b = c.b["hips"]
    soft(b, (0, .27 * k, .06 * k), (.39 * k, .42 * k, .37 * k), lambda p: mix(mix(dark, col, step(-.3, .1, p.z)), "#6f7fd9", step(.012, .005, abs(abs(p.x) - .13 * k - .05 * k * math.sin(p.y * 9))) * .7 * (p.z > .06 * k)), woolly(50, .02), det=6)
    soft(b, (0, -.12 * k, -.02 * k), (.27 * k, .27 * k, .21 * k), dark, det=5)
    head = c.bone("head", b, (0, -.24 * k, .20 * k))
    c.head = "head"
    soft(head, (0, 0, .02), (.31 * k, .27 * k, .27 * k), lambda p: cheeks(lin(col), p, .21 * k, -.07 * k, .055 * k, "#ff8fb0", .8), det=6)
    c.eyes2(head, .125 * k, -.225 * k, .055 * k, .092 * k, yaw=.34, iris="#5a6ad0", lines="#e3e8ff")
    for s in (-1, 1):  # its small eyes, above the big ones
        for x, z, r in ((.055, .185, .026), (.135, .200, .020)):
            soft(head, (s * x * k, -.245 * k + x * .45 * k, z * k), (r * k,) * 3, "#0d0f26", det=3, w=0)
            soft(head, (s * x * k - .006, -.268 * k + x * .45 * k, z * k + .010), (.007 * k,) * 3, "#ffffff", det=2, w=0)
    c.mouth(head, -.262 * k, -.085 * k, .062 * k, c="#e3e8ff")
    if glasses:
        for s in (-1, 1):
            o = bone("rim", head, (s * .128 * k, -.285 * k, .055 * k))
            o.rotation_euler = (math.pi / 2, 0, s * .34)
            ring(o, (0, 0, 0), .118 * k, .118 * k, .014, "#ffc93a", n=32, w=.008)
        limb(head, [(-.03, -.318 * k, .06 * k), (.03, -.318 * k, .06 * k)], [.013, .013], "#ffc93a", n=3, seg=8, w=.007)
    for s in (-1, 1):
        for i, (deg, out) in enumerate(((56, .74), (82, .68), (110, .70), (140, .80))):
            a = math.radians(deg)
            u, v = s * math.sin(a), -math.cos(a)
            q = c.bone(f"limb{s}{i}", b, (u * .20 * k, -.12 * k + v * .20 * k, .0))
            out *= k
            tip = (u * (out - .20 * k), v * (out - .20 * k), down + .03)
            limb(q, [(0, 0, 0), (tip[0] * .40, tip[1] * .40, .25 * k), (tip[0] * .78, tip[1] * .78, .10 * k), tip], [.046 * k, .044 * k, .036 * k, .018 * k], lambda p: mix(dark, "#6f7fd9", .55 * step(.02, .01, abs(math.hypot(p.x, p.y) - out * .40) - .02)), n=28, seg=12, w=.013)
            c.legs.append((q, c.bone(f"tip{s}{i}", q, tip), (0 if s > 0 else .5) + (i % 2) * .5))
            c.sideways.append(q)
            if i == 0:
                c.wavers.append((q, (0, -s, s * .45), .95, s))
    return b, head


def inkspin():
    c = Critter(1.30, .62, "#0a0e26")
    b = c.b["hips"]
    b.location.z = .44
    _spider(c, .92, "#3a4699", "#252e6a", -.40)
    c.belly_up = .83
    limb(c.bone("antenna_thread", b, (0, .06, .30)), [(0, 0, 0), (0, 0, .44)], [.008, .008], "#dfe6ff", n=6, seg=6, w=.004)
    c.crown = ("head", (0, 0, .46))
    return c


def scriptula():
    c = Critter(1.45, .84, "#0a0e26")
    b = c.b["hips"]
    b.location.z = .58
    _spider(c, 1.12, "#3a4699", "#252e6a", -.54, True)
    q = c.b["limb10"]
    o = c.bone("quill", q, (.17, -.20, .30), (0, .45, 0))
    limb(o, [(0, 0, -.16), (0, 0, .50)], [.012, .012], "#d9d0be", n=5, seg=8, w=.008)
    leaf(o, (0, 0, .02), (0, 0, 0), (.095, .02, .56), lambda p: mix("#ffffff", "#c9cfe6", step(.010, .004, abs(p.x))), .6, w=.011)
    c.sway(o, .05, .08, 0, .5)
    c.crown = ("head", (0, 0, .56))
    return c


def _chimes(c, par, at, n, L, w=.30, bead=True):
    m = c.bone("chimes", par, at)
    limb(m, [(-w, 0, 0), (w, 0, 0)], [.026, .026], "#a9672f", n=6, seg=10, w=.011)
    for i in range(n):
        x = -w * .8 + 1.6 * w * i / (n - 1)
        o = c.bone(f"pipe{i}", m, (x, 0, 0))
        ln = L * (1 - .10 * abs(i - (n - 1) / 2))
        limb(o, [(0, 0, 0), (0, 0, -.07)], [.007, .007], "#6a5a4a", n=2, seg=5, w=.004)
        limb(o, [(0, 0, -.09), (0, 0, -.09 - ln)], [.030, .030], lambda p: mix("#9fa9c0", "#f0f4ff", step(.0, -.02, p.x)), n=6, seg=12, w=.011, rough=.2)
        if bead and i == n // 2:
            soft(o, (0, 0, -.15 - ln), (.034, .034, .034), "#ffc93a", det=3, w=.010)
        c.sway(o, .10, .22, 0, i * .9)
    c.sway(m, 0, .06, 0, .4)
    return m


def chimeling():
    c = Critter(1.40, .72, "#1f3350")
    c.side_yaw, c.front_yaw = 1.0, .62
    b = c.b["hips"]
    b.location.z = .66
    blue, white = "#7fc0ee", "#f6fbff"
    soft(b, (0, 0, 0), (.45, .46, .44), lambda p: cheeks(mix(blue, white, step(E, -E, oval(p.x, p.z, 0, -.22, .30, .24) * .22) * (p.y < 0)), p, .29, .02, .07), det=6)
    c.eyes2(b, .165, -.395, .13, .098, yaw=.38, iris="#2f5a8a", lines="#1f3350")
    _beak(b, -.48, .03, .95)
    cr = c.bone("crest", b, (0, 0, .41))
    limb(cr, [(0, 0, -.02), (0, .02, .10), (.0, -.06, .17)], [.050, .042, .020], "#ffc93a", n=12, seg=12)
    c.sway(cr, .12, .05, 0, .5)
    for s in (-1, 1):
        w = c.bone(f"wing{s}", b, (s * .42, .02, .08), (0, -s * .15, 0))
        soft(w, (s * .04, .06, -.12), (.075, .23, .17), lambda p: mix("#5a9fd6", blue, step(.0, .012, abs((p.y + .4) % .12 - .06))), lambda n, p: Vector((p.x, p.y, p.z * (1 - .4 * max(0, n.y)))), det=5)
        c.wings.append((w, s, 1.7))
    t = c.bone("tail", b, (0, .42, .02), (0, 0, math.pi / 2))
    limb(b, [(0, .40, .02), (0, .58, .04)], [.05, .03], blue, n=4, seg=12)
    _chimes(c, b, (0, .74, .04), 3, .28, .17).rotation_euler.z = math.pi / 2
    _bird_feet(c, b, .13, -.05, -.42, .10, "#ff9a3d", k=.9)
    c.crown = ("hips", (0, 0, .66))
    return c


def chimecaller():
    c = Critter(1.85, .78, "#1f3350")
    c.side_yaw, c.front_yaw = 1.05, .70
    b = c.b["hips"]
    b.location.z = .78
    blue, white = "#7fc0ee", "#f6fbff"
    soft(b, (0, .04, 0), (.32, .42, .34), lambda p: mix(blue, white, step(.04, -.04, p.z + .1 + p.y * .5)), lambda n, p: Vector((p.x, p.y, p.z + .10 * n.y)), det=6)
    neck = c.bone("neck", b, (0, -.24, .18))
    limb(neck, [(0, .06, -.06), (0, -.06, .18), (0, -.06, .48)], [.16, .115, .105], blue, n=26)
    c.head = "head"
    head = c.bone("head", neck, (0, -.08, .56))
    soft(head, (0, 0, .04), (.25, .24, .23), lambda p: cheeks(lin(blue), p, .16, -.01, .05), det=6)
    c.eyes2(head, .105, -.195, .08, .078, yaw=.38, iris="#2f5a8a", lines="#1f3350")
    _beak(head, -.27, .0, .85)
    for x, L in ((-.10, .15), (-.035, .21), (.035, .21), (.10, .15)):
        limb(head, [(x, .02, .22), (x * 1.3, .03, .24 + L)], [.020, .020], "#c9d3e6", n=5, seg=10, w=.010, rough=.2)
    c.wavers.append((neck, (0, 1, 0), .30, 0))
    c.sway(neck, .04, 0, .03, .5)
    for s in (-1, 1):
        w = c.bone(f"wing{s}", b, (s * .29, -.02, .12), (0, -s * .12, 0))
        soft(w, (s * .04, .10, -.12), (.070, .30, .19), lambda p: mix("#5a9fd6", blue, step(.0, .012, abs((p.y + .4) % .13 - .065))), lambda n, p: Vector((p.x, p.y, p.z * (1 - .4 * max(0, n.y)))), det=5)
        c.wings.append((w, s, 1.4))
    limb(b, [(0, .40, .08), (0, .58, .16)], [.06, .03], blue, n=4, seg=12)
    _bird_feet(c, b, .13, 0, -.26, .45, "#ffa83a")
    _chimes(c, b, (0, .80, .18), 5, .44, .26).rotation_euler.z = math.pi / 2
    c.crown = ("head", (0, 0, .62))
    return c


def _hourglass(par, k, rim, face="#fff6e0", sand="#5fc0e8", ticks=False):
    """A round clock case with an hourglass in it. par faces -y."""
    def dial(p):
        r = math.hypot(p.x, p.z) / k
        q = mix(rim, face, step(.90, .86, r))
        if ticks:
            a = (math.atan2(p.x, p.z) / math.tau * 12 + .5) % 1 - .5
            q = mix(q, "#5a4a3a", step(.10, .05, abs(a)) * step(.66, .70, r) * step(.84, .80, r))
        x, z = abs(p.x) / k, p.z / k
        inside = step(.03, -.03, x - (.06 + .34 * abs(z) / .5)) * step(.50, .46, abs(z))
        q = mix(q, "#dff4ff", inside)
        q = mix(q, sand, inside * max(step(-.18, -.24, z), step(.10, .14, z) * step(.34, .30, z)))
        return mix(q, "#7a4a26", step(.42, .38, x) * step(.035, .015, abs(abs(z) - .52)))
    soft(par, (0, 0, 0), (k, .055, k), dial, det=6, w=.013)


def tickcub():
    c = Critter(1.80, .54, "#33200f")
    b = c.b["hips"]
    b.location.z = .50
    fur = "#9a6a42"
    soft(b, (0, 0, .04), (.40, .36, .46), fur, pear(.14), det=6)
    d = bone("dial", b, (0, -.36, .02))
    d.rotation_euler = (-.10, 0, 0)
    _hourglass(d, .21, "#7a4a26")
    c.head = "head"
    head = c.bone("head", b, (0, -.03, .42))
    _bear_head(c, head, fur, "#f3dcb8", .98)
    cap = c.bone("cap", head, (0, .03, .52))
    blue = "#6f7ff0"
    ring(cap, (0, 0, .02), .31, .29, .055, "#dfe3ff", n=50)
    soft(cap, (0, 0, .04), (.30, .28, .17), blue, lambda n, p: Vector((p.x, p.y, max(p.z, -.02))), det=5)
    tail = c.bone("captail", cap, (.10, 0, .14))
    limb(tail, [(-.08, 0, -.04), (.12, 0, .04), (.28, -.02, -.04), (.36, -.04, -.20)], [.16, .115, .075, .040], blue, n=26, seg=16)
    p = bone("pom", tail, (.36, -.05, -.28))
    soft(p, (0, 0, 0), (.085, .05, .085), lambda q: mix("#7a4a26", "#fff6e0", step(.075, .065, math.hypot(q.x, q.z))), det=4, w=.011)
    line(p, [(0, -.050, .045), (0, -.055, 0), (.03, -.050, .0)], .008, "#33200f", 6)
    c.sway(tail, .04, .10, 0, .7)
    for s in (-1, 1):
        c.arm(s, b, (s * .33, -.06, .24), .36, [.090, .084, .080], fur, "nub", None, rest=(.22, -.30))
        c.leg(s, b, (s * .19, -.05, -.36), .03, .12, fur, (.14, .185, .085), "#6f4527", foot_z=.03)
    c.crown = ("head", (0, 0, .92))
    return c


def hourbear():
    c = Critter(1.85, .68, "#33200f")
    b = c.b["hips"]
    b.location.z = .56
    fur = "#9a6a42"
    soft(b, (0, 0, .02), (.50, .45, .52), lambda p: mix("#7d5230", fur, step(-.4, 0, p.z)), pear(.14), det=6)
    d = bone("dial", b, (0, -.46, .0))
    d.rotation_euler = (-.08, 0, 0)
    _hourglass(d, .31, "#ffc93a", ticks=True)
    line(b, [(.28, -.40, .14), (.38, -.34, .06), (.42, -.28, .16), (.44, -.22, .28)], .013, "#ffc93a", 20)
    c.head = "head"
    head = c.bone("head", b, (0, -.03, .46))
    _bear_head(c, head, fur, "#f3dcb8", 1.0)
    o = bone("tick", head, (0, -.02, .72))
    soft(o, (0, 0, 0), (.040, .03, .065), "#ffc93a", lambda n, p: Vector((p.x * (.6 + .6 * n.z), p.y, p.z)), det=3, w=.010)
    for s in (-1, 1):
        c.arm(s, b, (s * .43, -.03, .26), .52, [.115, .105, .098], fur, "claws", None, .95, rest=(.26, -.14, .88))
        c.leg(s, b, (s * .22, -.05, -.42), .04, .13, fur, (.155, .20, .09), "#6f4527", foot_z=.03)
    c.crown = ("head", (0, 0, .90))
    return c


def _shroom(par, at, k=1.0, lean=0.0, c=None, s=0):
    o = bone("shroom", par, at) if c is None else c.bone(f"shroom{s}", par, at)
    o.rotation_euler = (0, lean, 0)
    limb(o, [(0, 0, -.02), (0, 0, .15 * k)], [.050 * k, .042 * k], "#fff3df", n=5, seg=12, w=.011)
    dots = ((0, .24, .035), (-.09, .20, .028), (.09, .195, .028), (.02, .175, .02))
    soft(o, (0, 0, .15 * k), (.16 * k, .15 * k, .13 * k), lambda p: mix("#e0353f", "#ffffff", max(step(.008, -.004, math.hypot(p.x / k - x, p.z / k - z) - r) for x, z, r in dots) * (p.y < 0)), lambda n, p: Vector((p.x, p.y, max(p.z, -.015))), det=5, w=.012)
    return o


def _bark(p, c0="#8a5a36", c1="#6d4429"):
    return mix(c0, c1, step(.6, .95, math.sin(math.atan2(p.x, p.y) * 9 + p.z * 3)))


def stumpling():
    c = Critter(1.55, .64, "#33200f")
    b = c.b["hips"]
    b.location.z = .10

    def col(p):
        r = math.hypot(p.x, p.y)
        k = _bark(p)
        k = mix(k, "#c98f5a", step(E, -E, (abs(p.x / .30) ** 4 + abs((p.z - .52) / .22) ** 4) ** .25 * .2 - .2) * (p.y < 0))
        k = cheeks(k, p, .21, .46, .055, "#ff9f8a")
        if p.z > .925 and r < .42:
            k = mix("#e6bd88", "#b98a5a", step(.4, .8, math.sin(r * 60)))
        return k
    body = limb(b, [(0, 0, .16), (0, 0, .50), (0, 0, .84)], [.54, .46, .44], col, n=40, seg=64)
    for v in body.data.vertices:
        v.co.z = min(max(v.co.z, .02), .93)
    ring(b, (0, 0, .92), .42, .42, .032, "#74482a", n=60)
    c.eyes2(b, .135, -.435, .59, .095, yaw=.24, iris="#5a2f14", lines="#33200f")
    c.mouth(b, -.480, .455, .085)
    for s in (-1, 1):
        o = _shroom(b, (s * .34, .02, .92), 1.35, s * .25, c, s)
        c.sway(o, 0, s * .06, 0, .5)
        c.wavers.append((o, (0, s, 0), .45, s))
        k = len(c.legs)
        c.leg(s, b, (s * .28, -.10, .10), .02, .13, "#7a4e2e", None)
        limb(c.legs[k][1], [(0, 0, .04), (s * .14, -.08, -.03), (s * .30, -.14, -.05)], [.13, .095, .050], "#7a4e2e", n=10, seg=14)
        lf = leaf(b, (s * .38, -.36, .22), (.3, s * 1.1, 0), (.07, .02, .19), "#6fb84e", .7, w=.010)
    sp = c.bone("sprout", b, (.02, -.05, .92))
    limb(sp, [(0, 0, 0), (.02, 0, .16)], [.020, .017], "#5fae48", n=5, seg=8, w=.010)
    for s in (-1, 1):
        leaf(sp, (.02, 0, .15), (0, s * .9, 0), (.055, .02, .17), "#8bd45e", .8, w=.010)
    c.sway(sp, .05, .14, 0, .8)
    c.crown = ("hips", (0, 0, 1.30))
    return c


def hollowlog():
    c = Critter(1.35, .88, "#33200f")
    c.side_yaw, c.front_yaw = 1.05, .80
    b = c.b["hips"]
    b.location.z = .62

    def col(p):
        k = mix("#8a5a36", "#6d4429", step(.6, .95, math.sin(math.atan2(p.x, p.z) * 9 + p.y * 3)))
        if p.y < -.66:
            r = math.hypot(p.x, p.z)
            k = mix("#e6bd88", "#cf9f6a", step(.5, .9, math.sin(r * 55)))
            k = mix(k, "#6d4429", step(.265, .285, r))
            k = cheeks(k, p, .19, -.05, .05, "#ff9f8a")
        return k
    body = limb(b, [(0, .56, 0), (0, 0, 0), (0, -.56, 0)], [.33, .32, .33], col, n=50, seg=60)
    for v in body.data.vertices:
        v.co.y = max(min(v.co.y, .70), -.70)
    c.eyes2(b, .115, -.690, .05, .085, yaw=.10, iris="#5a2f14", lines="#33200f")
    c.mouth(b, -.712, -.075, .075, curve=.01)
    for s in (-1, 1):  # a mouse and a bird at home in the side
        for y, hue, bill in ((-.10, "#cfc8c0", "#ff8fa9"), (.28, "#6fb8f0", "#ffb13d")):
            o = bone("hole", b, (s * .305, y, .03))
            o.rotation_euler = (0, 0, s * math.pi / 2)
            soft(o, (0, .0, 0), (.120, .035, .120), "#2a1a10", det=4, w=.011)
            soft(o, (0, -.02, -.025), (.075, .05, .070), hue, det=4, w=.010)
            for q in (-1, 1):
                soft(o, (q * .028, -.068, -.01), (.011, .008, .014), "#1a1014", det=2, w=0)
                if bill == "#ff8fa9":
                    soft(o, (q * .055, -.02, .040), (.032, .02, .032), hue, det=3, w=.008)
            soft(o, (0, -.074, -.035), (.016, .018, .012), bill, det=2, w=.006)
    for y, ph in ((-.42, 0), (.42, .5)):
        for s in (-1, 1):
            c.leg(s, b, (s * .17, y, -.24), .24, .062, "#6d4429", (.085, .105, .060), "#6d4429", phase=ph, toe=.03, foot_z=.03)
    soft(b, (0, .02, .29), (.20, .58, .065), "#6fb84e", woolly(30, .03), det=5)
    for k, (x, y, z) in enumerate(((-.05, .02, 1.05), (.08, .20, .85), (-.04, .36, .95))):
        o = _shroom(b, (x, y, .32), z, (-.12, .15, .0)[k], c, k)
        c.sway(o, .04, .06, 0, k)
    lan = c.bone("lamp", b, (0, -.52, .30))
    limb(lan, [(0, .04, .0), (0, .0, .20), (0, -.16, .20)], [.022, .020, .018], "#5a3a22", n=14, seg=8, w=.010)
    hang = c.bone("light", lan, (0, -.16, .19))
    soft(hang, (0, 0, -.10), (.055, .055, .070), "#ffd257", squarish(4), det=4, w=.011, emit=.8)
    c.sway(hang, .15, .10, 0, .3)
    c.wavers.append((lan, (0, 1, 0), .5, 0))
    c.crown = ("hips", (0, -.2, .78))
    return c


def letterwing():
    c = Critter(1.45, .84, "#22263a")
    c.side_yaw, c.front_yaw = 1.05, .72
    b = c.b["hips"]
    b.location.z = .56
    grey, pale = "#a3adc4", "#e6ebf5"
    soft(b, (0, .04, 0), (.32, .48, .32), lambda p: mix(pale, grey, step(-.16, .0, p.z + p.y * .3)), lambda n, p: Vector((p.x, p.y, p.z - .02 * n.y)), det=6)
    c.head = "head"
    head = c.bone("head", b, (0, -.36, .34))
    limb(b, [(0, -.20, .12), (0, -.32, .30)], [.20, .17], lambda p: mix("#8f6fd0", "#5fb8a0", step(-.05, .08, p.x)), n=10)
    soft(head, (0, 0, .08), (.25, .25, .24), lambda p: cheeks(lin(grey), p, .17, .02, .05), det=6)
    c.eyes2(head, .110, -.205, .11, .080, yaw=.38, iris="#e08a2a", lines="#22263a")
    _beak(head, -.275, .03, .85, "#ffb13d")
    cap = c.bone("cap", head, (0, .0, .22))
    soft(cap, (0, .02, .02), (.225, .225, .115), "#3f62c9", lambda n, p: Vector((p.x, p.y, max(p.z, -.03))), det=5)
    soft(cap, (0, -.21, -.01), (.16, .12, .025), "#2a4599", det=4, w=.012)
    soft(cap, (0, -.205, .055), (.036, .02, .030), "#ffc93a", det=3, w=.008)
    env = c.bone("post", head, (0, -.415, .0), (.0, 0, 0))
    outline_shape(env, (0, 0, 0), [(-.15, -.10), (.15, -.10), (.15, .10), (-.15, .10)], .018, "#fffaf0", w=.011)
    line(env, [(-.13, -.026, .085), (0, -.030, -.015), (.13, -.026, .085)], .008, "#8a7a6a", 12)
    soft(env, (0, -.026, -.02), (.026, .012, .026), "#e0353f", det=3, w=.006)
    c.sway(env, .06, .10, 0, .3)
    for s in (-1, 1):
        w = c.bone(f"wing{s}", b, (s * .29, -.06, .12), (0, -s * .12, 0))
        soft(w, (s * .04, .16, -.08), (.065, .36, .19), lambda p: mix("#7f8aa6", grey, step(.0, .014, abs((p.y + .4) % .15 - .075))), lambda n, p: Vector((p.x, p.y, p.z * (1 - .4 * max(0, n.y)))), det=5)
        c.wings.append((w, s, 1.5))
    bag = bone("bag", b, (.36, -.02, -.12))
    bag.rotation_euler = (0, 0, math.pi / 2)
    soft(bag, (0, 0, 0), (.17, .07, .13), lambda p: mix("#a9672f", "#7a4a26", step(.010, .004, abs(p.z - .02 + .10 * (1 - abs(p.x) / .17) - .04))), squarish(4), det=5)
    soft(bag, (0, -.07, -.03), (.024, .014, .024), "#ffc93a", det=3, w=.007)
    line(b, [(.36, -.02, .0), (.24, -.10, .24), (0, -.16, .33), (-.26, -.12, .20)], .020, "#7a4a26", 24)
    t = c.bone("tail", b, (0, .46, .02))
    for a in (-.35, 0, .35):
        leaf(t, (0, -.02, 0), (-1.65, 0, a), (.085, .03, .38), ("#7f8aa6", grey)[a == 0], .1)
    c.sway(t, .12, 0, .06, .8)
    _bird_feet(c, b, .13, -.02, -.28, .14, "#f08a7a", k=.95)
    c.crown = ("head", (0, 0, .66))
    return c


def umbrellama():
    c = Critter(2.06, .66, "#4a3524")
    b = c.b["hips"]
    b.location.z = .60
    wool = "#fff4dc"
    soft(b, (0, .02, 0), (.44, .42, .32), lambda p: mix("#dccfae", wool, step(-.3, -.02, p.z)), woolly(44, .06), det=6)
    neck = c.bone("neck", b, (0, -.12, .20))
    limb(neck, [(0, .02, -.04), (0, -.02, .20), (0, -.02, .42)], [.15, .125, .125], wool, n=20)
    c.head = "head"
    head = c.bone("head", neck, (0, -.03, .44))
    soft(head, (0, 0, .06), (.23, .23, .22), lambda p: cheeks(lin("#fbe9cc"), p, .165, .0, .045), snout(.12), det=6)
    c.eyes2(head, .105, -.190, .10, .080, yaw=.36, iris="#5a3a24", lines="#4a3524")
    soft(head, (0, -.330, .02), (.034, .022, .024), "#5a3a2a", det=3, w=.008)
    c.mouth(head, -.325, -.035, .048, cat=True)
    soft(head, (0, .0, .25), (.17, .15, .10), wool, woolly(18, .04), det=5)
    for s in (-1, 1):
        ear(c, head, s, (s * .15, .04, .17), (.050, .035, .10), "#fbe9cc", "#ffc3c9", .55, .4, wave=.7)
        for y, ph in ((-.15, 0), (.20, .5)):
            c.leg(s, b, (s * .19, y, -.24), .22, .070, "#fbe9cc", (.090, .11, .070), "#7a5a40", phase=ph, toe=.03, foot_z=.03)
    um = c.bone("umbrella", neck, (0, .10, .30))
    limb(um, [(0, 0, -.12), (0, 0, .62)], [.018, .018], "#a9672f", n=6, seg=8, w=.010)

    def canopy(n, p):
        a = math.atan2(n.x, n.y)
        return Vector((p.x, p.y, max(p.z, .035 * abs(math.sin(a * 4)) - .02))) if n.z < .3 else p

    def dye(p):
        a = math.atan2(p.x, p.y)
        k = mix("#ff7f86", "#ff9fa2", step(.12, .25, p.z))
        return mix(k, "#d9505e", step(.05, .02, abs(math.sin(a * 4))) * .9)
    soft(um, (0, 0, .44), (.62, .58, .34), dye, canopy, det=6)
    limb(um, [(0, 0, .77), (0, 0, .86)], [.018, .016], "#a9672f", n=3, seg=8, w=.009)
    soft(um, (0, 0, .89), (.040, .040, .040), "#ff7f86", det=3, w=.010)
    c.sway(um, .03, .06, .20, .5)
    c.sway(neck, .03, .03, 0, .4)
    fr = bone("frog", b, (0, -.42, -.10))
    soft(fr, (0, 0, 0), (.075, .06, .058), "#7cc24a", det=4, w=.011)
    for s in (-1, 1):
        soft(fr, (s * .038, -.02, .052), (.028, .026, .028), "#7cc24a", det=3, w=.009)
        soft(fr, (s * .038, -.044, .055), (.013, .009, .015), "#14200c", det=2, w=0)
    line(fr, [(-.03, -.056, -.008), (0, -.062, -.018), (.03, -.056, -.008)], .006, "#14200c", 6)
    c.crown = ("umbrella", (0, 0, 1.0))
    return c


def napapotamus():
    c = Critter(1.80, .66, "#3a1a40")
    b = c.b["hips"]
    b.location.z = .56
    hue, pale, pink = "#b87fc4", "#f0cbee", "#ffc3dc"
    soft(b, (0, 0, .02), (.50, .46, .50), lambda p: mix(hue, pale, step(E, -E, oval(p.x, p.z, 0, -.06, .30, .32) * .3) * (p.y < 0)), pear(.12), det=6)
    c.head = "head"
    head = c.bone("head", b, (0, -.05, .46))
    soft(head, (0, .02, .30), (.32, .30, .30), hue, det=6)
    soft(head, (0, -.17, .16), (.39, .27, .21), lambda p: cheeks(lin("#d6a0dc"), p, .28, .17, .07), det=6)
    c.eyes2(head, .135, -.235, .42, .080, yaw=.30, iris="#5a2a60", lines="#3a1a40")
    for s in (-1, 1):
        soft(head, (s * .13, -.395, .27), (.032, .024, .024), "#7a4486", det=3, w=0)
        soft(head, (s * .055, -.435, .05), (.034, .022, .042), "#fffaf0", squarish(4), det=3, w=.009)
        ear(c, head, s, (s * .22, .04, .50), (.080, .05, .070), hue, pink, .45, .0)
        c.arm(s, b, (s * .42, -.05, .24), .38, [.115, .108, .104], hue, "nub", None, rest=(.45, -.20))
        c.leg(s, b, (s * .25, -.10, -.42), .02, .13, hue, (.15, .15, .10), pink, foot_z=.02)
    c.mouth(head, -.430, .095, .13, curve=.04)
    c.crown = ("head", (0, 0, .82))
    return c


def wayfinch():
    c = Critter(1.40, .84, "#12183a")
    c.side_yaw, c.front_yaw = 1.05, .68
    b = c.b["hips"]
    b.location.z = .52
    blue, deep, pale = "#4f66c9", "#34458f", "#fff3d9"
    soft(b, (0, .04, 0), (.33, .44, .33), lambda p: mix(pale, blue, step(-.04, .06, p.z + p.y * .55 + .10)), lambda n, p: Vector((p.x, p.y, p.z - .05 * n.y)), det=6)
    d = bone("dial", b, (0, -.36, -.08))
    d.rotation_euler = (-.35, 0, 0)

    def rose(p):
        r = math.hypot(p.x, p.z)
        k = mix("#ffc93a", "#fffaf0", step(.145, .135, r))
        x, z = abs(p.x), abs(p.z)
        k = mix(k, "#5a6ad0", step(.005, -.005, x / .035 + z / .115 - 1) * step(.004, -.004, 0) + step(.06, -.06, x / .115 + z / .035 - 1))
        return mix(k, "#e0353f", step(.06, -.06, x / .035 + z / .115 - 1) * (p.z > 0) + step(.06, -.06, x / .035 + z / .115 - 1) * .0)
    soft(d, (0, 0, 0), (.165, .045, .165), rose, det=6, w=.012)
    c.head = "head"
    head = c.bone("head", b, (0, -.30, .34))
    soft(head, (0, 0, .06), (.27, .27, .26), lambda p: cheeks(lin(blue), p, .18, .0, .052), det=6)
    c.eyes2(head, .120, -.220, .09, .086, yaw=.38, iris="#2f3f8a", lines="#12183a")
    soft(head, (0, -.36, .0), (.040, .17, .040), "#ff7a4a", lambda n, p: Vector((p.x * (1 - .75 * max(0, -n.y)), p.y, p.z * (1 - .7 * max(0, -n.y)))), det=4)
    for a, L in ((-.35, .13), (.0, .18), (.35, .13)):
        q = c.bone(f"crest{a}", head, (a * .08, .02, .30))
        limb(q, [(0, 0, -.02), (a * .2, .02, L)], [.016, .012], deep, n=5, seg=8, w=.009)
        soft(q, (a * .2, .02, L), (.026, .026, .030), deep, det=3, w=.009)
        c.sway(q, .14, .08, 0, a * 3)
    for s in (-1, 1):
        w = c.bone(f"wing{s}", b, (s * .30, -.06, .12), (0, -s * .12, 0))
        soft(w, (s * .04, .16, -.06), (.065, .34, .19), lambda p: mix(deep, blue, step(.0, .014, abs((p.y + .4) % .15 - .075))), lambda n, p: Vector((p.x, p.y, p.z * (1 - .4 * max(0, n.y)))), det=5)
        c.wings.append((w, s, 1.5))
    t = c.bone("tail", b, (0, .42, .0))
    for a in (-.22, .22, 0):
        leaf(t, (0, -.02, 0), (-1.85, 0, a), (.075, .03, .46), deep if a else blue, .1)
    c.sway(t, .14, 0, .06, .8)
    _bird_feet(c, b, .12, -.02, -.28, .10, "#ff9a3d", k=.9)
    c.crown = ("head", (0, 0, .58))
    return c


def thimbleshrew():
    c = Critter(1.80, .60, "#33241c")
    b = c.b["hips"]
    b.location.z = .46
    fur, pale = "#a5806a", "#f0dcc3"
    soft(b, (0, 0, .06), (.32, .30, .40), lambda p: mix(fur, pale, step(E, -E, oval(p.x, p.z, 0, -.04, .18, .26) * .2) * (p.y < 0)), pear(.16), det=6)
    cape = c.bone("cape", b, (0, .12, .36))
    soft(cape, (0, .02, -.36), (.46, .24, .42), "#f3c14a", lambda n, p: Vector((p.x * (1 - .45 * max(0, n.z)), max(p.y, -.06) if abs(n.x) < .75 else p.y, p.z)), det=6)
    c.sway(cape, .06, .04, 0, .6)
    ring(b, (0, -.02, .36), .23, .21, .036, "#e0a92e", n=40)
    soft(b, (0, -.25, .35), (.045, .03, .045), "#e0475a", det=3, w=.010)
    bt = bone("spool", b, (0, -.30, .02))
    soft(bt, (0, -.01, 0), (.075, .05, .055), lambda p: mix("#e0475a", "#a92f42", step(.4, .8, math.sin(p.z * 160))), squarish(5), det=4, w=.010)
    c.head = "head"
    head = c.bone("head", b, (0, -.03, .38))
    soft(head, (0, 0, .24), (.34, .32, .29), lambda p: cheeks(mix(fur, pale, step(E, -E, math.hypot(p.x, (p.z - .12) * 1.2) - .13) * (p.y < 0)), p, .245, .16, .058), snout(.18, .42), det=6)
    c.eyes2(head, .135, -.275, .29, .084, yaw=.36, iris="#5a3218", lines="#33241c")
    soft(head, (0, -.490, .17), (.046, .036, .038), "#ff8fa0", det=4, w=.010)
    c.mouth(head, -.455, .095, .055, cat=True)
    for s in (-1, 1):
        ear(c, head, s, (s * .27, .02, .26), (.105, .05, .085), fur, "#ffc0b8", .9, .0)
        for z in (.0, -.045):
            line(head, [(s * .10, -.44, .15 + z), (s * .30, -.42, .16 + z * 1.6)], .007, "#33241c", 5)
    hat = c.bone("hat", head, (0, .02, .40))
    tin = limb(hat, [(0, 0, .02), (0, 0, .16), (0, 0, .30)], [.29, .245, .19], lambda p: mix("#e3e8f2", "#a3adc0", step(.25, .6, math.sin(math.atan2(p.x, p.y) * 20) * math.sin(p.z * 62))), n=30, seg=60, rough=.2)
    _sit(tin, -.02)
    ring(hat, (0, 0, .0), .30, .29, .036, "#c3cbdb", n=50)
    fe = c.bone("feather", hat, (.06, .0, .42))
    leaf(fe, (0, 0, 0), (0, .28, 0), (.055, .02, .26), "#e0475a", .6, w=.011)
    c.sway(fe, .08, .14, 0, .8)
    for s in (-1, 1):
        c.arm(s, b, (s * .27, -.08, .24), .32, [.066, .060, .056], fur, "hand", None, .66, rest=(.34, -.14))
        c.leg(s, b, (s * .16, -.05, -.32), .02, .10, fur, (.115, .165, .075), "#ffc0b8", foot_z=.03)
    nd = c.bone("needle", b, (.44, .16, -.44), (0, .10, 0))
    limb(nd, [(0, 0, 0), (0, 0, .70), (0, 0, 1.36)], [.012, .022, .026], "#c9d1e0", n=8, seg=10, w=.011, rough=.2)
    soft(nd, (0, -.022, 1.30), (.010, .008, .045), "#33241c", det=2, w=0)
    th = c.bone("thread", nd, (0, 0, 1.30))
    limb(th, [(0, 0, 0), (.12, 0, -.14), (.13, 0, -.50), (.03, 0, -.80), (.14, 0, -1.12)], [.012] * 2, "#e0475a", n=40, seg=6, w=.006)
    c.sway(th, .05, .08, 0, .5)
    t = c.bone("tail", b, (-.14, .24, -.26))
    limb(t, [(0, 0, 0), (-.24, .04, -.06), (-.42, .04, .08)], [.034, .030, .018], "#d9a08f", n=20, seg=10)
    c.sway(t, .04, .06, .22, .8)
    c.crown = ("hat", (0, 0, .60))
    return c


def grumbleweed():
    c = Critter(1.50, .68, "#3a2810")
    b = c.b["hips"]
    b.location.z = .66
    soft(b, (0, .02, 0), (.47, .45, .47), lambda p: mix("#6d4f22", "#8a6830", step(-.3, .3, p.z)), det=5, w=0)
    browns = ("#c9a356", "#a57f3a", "#dcbb72", "#8f6a2c")
    import random
    r = random.Random(7)
    for k in range(34):
        n = Vector((r.gauss(0, 1), r.gauss(0, 1), r.gauss(0, 1))).normalized()
        u = n.orthogonal().normalized()
        v = n.cross(u)
        a0, span, off = r.uniform(0, math.tau), r.uniform(1.4, 2.6), r.uniform(-.22, .22)
        rad = math.sqrt(max(.05, .53 ** 2 - off ** 2))
        ps = [n * off + (u * math.cos(a0 + span * q / 6) + v * math.sin(a0 + span * q / 6)) * rad for q in range(7)]
        if any(p.y < -.38 and math.hypot(p.x, p.z - .02) < .30 for p in ps):
            continue
        ps[0], ps[-1] = ps[0] * 1.16, ps[-1] * 1.2
        w = r.uniform(.026, .040)
        limb(b, ps, [w * .7, w, w, w * .5], browns[k % 4], n=18, seg=8, w=.011)
    for k in range(14):
        d = Vector((r.gauss(0, 1), r.gauss(0, .6), r.gauss(0, 1))).normalized()
        if d.y < -.6:
            continue
        limb(b, [d * .48, d * .62 + Vector((r.uniform(-.06, .06), 0, r.uniform(-.06, .06)))], [.030, .016], browns[k % 4], n=4, seg=8, w=.010)
    soft(b, (0, -.20, .0), (.37, .32, .30), lambda p: mix("#a57f3a", "#c9a356", step(-.2, .2, p.z)), det=5)
    c.eyes2(b, .150, -.475, .06, .115, yaw=.26, iris="#7a4a14", lines="#3a2810")
    for s in (-1, 1):
        limb(b, [(s * .04, -.585, .15), (s * .17, -.56, .215), (s * .29, -.47, .24)], [.030, .034, .026], "#5a3f16", n=8, seg=10, w=.010)
    line(b, [(-.10, -.505, -.125), (-.05, -.522, -.095), (0, -.528, -.088), (.05, -.522, -.095), (.10, -.505, -.125)], .015, "#3a2810", 20)
    tw = c.bone("twig", b, (.30, -.05, .40), (0, .55, 0))
    limb(tw, [(0, 0, -.06), (.02, 0, .16), (-.02, 0, .30)], [.034, .028, .016], browns[2], n=8, seg=8, w=.011)
    leaf(tw, (.0, 0, .20), (0, .9, 0), (.045, .02, .13), "#a5b04a", .6, w=.010)
    c.sway(tw, 0, .10, 0, .5)
    c.wavers.append((tw, (0, 1, 0), .75, 0))

    def creeps(bones, step_, stride, beat):  # it tumbles a little from side to side
        if step_ is not None:
            bones["hips"].rotation_euler.x += .24 * math.sin(step_ * math.tau)
            bones["hips"].location.z += .05 * abs(math.sin(step_ * math.tau))
    c.creeps = creeps
    c.crown = ("hips", (0, 0, .78))
    return c


def pumpkit():
    c = Critter(1.75, .76, "#2a1420")
    b = c.b["hips"]
    b.location.z = .48
    orange, deep = "#ff9a3a", "#e0701e"

    def ribs(n, p):
        a = math.atan2(n.x, n.y)
        k = 1 - .055 * (1 - abs(math.sin(a * 5)) ** .6) * (1 - n.z * n.z)
        return Vector((p.x * k, p.y * k, min(p.z, .36)))

    def cut(p):
        a = math.atan2(p.x, p.y)
        k = mix(orange, deep, step(.35, .05, abs(math.sin(a * 5))))
        if p.y > 0:
            return k
        x, z = abs(p.x), p.z
        eye = step(.012, -.012, max(abs(x - .22) * 1.5 + (z - .06) - .13, .06 - z))
        nose = step(.012, -.012, max(x * 1.5 + (z + .02) - .06, -.03 - z))
        saw = .03 * abs(((p.x * 9) % 1) - .5) * 2
        grin = step(.012, -.012, max(x - .36, (z - (-.12 + .35 * x * x) - saw), (-.235 + .75 * x * x + saw) - z))
        m = max(eye, nose, grin)
        return mix(k, "#ffe36a", m)
    soft(b, (0, 0, 0), (.64, .58, .47), cut, ribs, det=6)
    ring(b, (0, 0, .355), .36, .33, .045, deep, n=60)
    soft(b, (0, 0, .335), (.36, .33, .04), "#5a2414", det=4, w=0)
    c.head = "head"
    head = c.bone("head", b, (0, -.02, .38))
    fur = "#6a5a78"
    _cat_head(c, head, fur, "#8f7fa0", "#ffc93a", .90, inner="#ff9fc0", lines="#2a1420", nose="#ff9fc0")
    st = c.bone("stem", head, (0, .02, .56))
    soft(st, (0, 0, .0), (.17, .15, .055), orange, det=4, w=.012)
    limb(st, [(0, 0, .02), (.01, 0, .12), (.07, 0, .19)], [.048, .040, .036], "#5a8a3a", n=10, seg=12)
    c.sway(st, 0, .06, 0, .5)
    for s in (-1, 1):
        c.arm(s, b, (s * .27, -.16, .36), .30, [.076, .070, .068], fur, "nub", None, rest=(-.20, -.90, .10))
    c.reach = 1.2
    c.crown = ("head", (0, 0, .90))
    return c


def anvilope():
    c = Critter(1.85, .82, "#33200f")
    fur, pale, dark = "#c98a4a", "#ffe9cc", "#4a3020"
    c.side_yaw = 1.05
    b, head = _deer(c, fur, pale, dark, .66)
    iron = "#5a6072"

    def hc(p):
        z = p.z - .12
        k = mix(fur, pale, step(E, -E, math.hypot(p.x * 1.1, (z + .14) * 1.1) - .150) * (p.y < -.05))
        return cheeks(k, p, .22, .02, .058)
    soft(head, (0, 0, .12), (.29, .30, .28), hc, snout(.15), det=6)
    c.eyes2(head, .125, -.258, .165, .088, yaw=.38, iris="#5a3218", lines="#33200f")
    _nose(head, (0, -.425, .045), (.054, .038, .038))
    c.mouth(head, -.410, -.025, .062, cat=True)
    for s in (-1, 1):
        e = leaf(head, (s * .22, .06, .22), (-.1, s * 1.15, 0), (.075, .04, .25), lambda p: mix(fur, "#ffc9b8", step(.05, .035, abs(p.x)) * (p.y < 0)), .8, cup=.03)
        c.sway(e, .1, s * .15)
        c.wavers.append((e, (0, -s, 0), .6, s))
        a = c.bone(f"horn{s}", head, (s * .10, .02, .36), (0, s * .22, 0))
        limb(a, [(0, 0, -.02), (s * .01, 0, .13)], [.060, .046], iron, n=8, seg=16)
        soft(a, (s * .01, 0, .13), (.085, .075, .035), iron, squarish(5), det=4, w=.012)
        # an anvil: a flat top with a horn out to the side
        soft(a, (s * .06, 0, .21), (.17, .085, .062), lambda p: mix(iron, "#8f97ab", step(.235, .25, p.z)), squarish(6), det=5, w=.014, rough=.3)
        limb(a, [(s * .18, 0, .22), (s * .32, 0, .235)], [.050, .014], iron, n=8, seg=14, w=.013, rough=.3)
        c.sway(a, .02, s * .03, 0, .5)
    leaf(b, (0, .50, .14), (-.75, 0, 0), (.085, .06, .20), pale, .6)
    c.crown = ("head", (0, 0, .82))
    return c


def _yarn(p, c0="#ff8fb8", c1="#e0608f"):
    return mix(c0, c1, step(.72, .95, math.sin((p.z * 1.0 + .55 * p.x * (1 if p.z > .0 else -1)) * 62)))


def yarnling():
    c = Critter(1.80, .56, "#5a1a38")
    b = c.b["hips"]
    b.location.z = .46
    soft(b, (0, 0, .06), (.38, .35, .42), _yarn, pear(.12), det=6)
    c.head = "head"
    head = c.bone("head", b, (0, -.03, .40))
    _cat_head(c, head, "#ff8fb8", "#ffc9dc", "#c93a78", .98, inner="#ffd9e6", lines="#5a1a38", nose="#c93a6a",
              paint=lambda p, k: mix(k, "#e0608f", step(.72, .95, math.sin((p.z + .5 * p.x) * 62)) * step(.17, .21, math.hypot(p.x, p.z - .14) if p.y < 0 else 1)))
    for at, rot, tip, L in (((-.10, .30, .0), (.0, .95, 0), "#5fb8f0", .56), ((.10, .14, .60), (0, .80, 0), "#ffc93a", .40)):
        o = bone("needle", b if L > .5 else head, at)
        o.rotation_euler = rot
        limb(o, [(0, 0, -L), (0, 0, L)], [.018, .022], "#e0b070", n=6, seg=10, w=.011)
        soft(o, (0, 0, L + .02), (.050,) * 3, tip, det=3, w=.011)
    c.sit(b, .13, .08, .46, .080, _yarn, _yarn, y=-.29, hx=.28)
    t = c.bone("tail", b, (.24, .16, -.30), (0, 0, -.1))
    limb(t, [(0, 0, 0), (.20, .02, -.04), (.38, .02, .06), (.42, .02, .24), (.30, .02, .30), (.24, .02, .19), (.32, .02, .15)], [.040, .036, .034, .032, .030, .028, .024], "#ff6f9f", n=60, seg=10)
    c.sway(t, .04, .10, .08, .8)
    c.crown = ("head", (0, 0, .94))
    return c


def steamacaque():
    c = Critter(1.80, .58, "#33282a")
    b = c.b["hips"]
    b.location.z = .46
    fur, dark, pink = "#b3a294", "#8f7d70", "#ffb3b0"
    soft(b, (0, 0, .06), (.46, .42, .44), lambda p: mix(dark, fur, step(-.35, .05, p.z)), woolly(60, .045), det=6)
    c.head = "head"
    head = c.bone("head", b, (0, -.04, .42))

    def hc(p):
        z = p.z - .30
        heart = min(math.hypot(abs(p.x) - .12, z - .06) - .155, math.hypot(p.x, z + .09) - .19)
        k = mix(fur, pink, step(.015, -.015, heart) * (p.y < 0))
        return cheeks(k, p, .22, .20, .06, "#ff7f8a", .8)

    def wool(n, p):
        return p if n.y < -.62 else woolly(44, .05)(n, p)
    soft(head, (0, 0, .30), (.42, .38, .38), hc, wool, det=6)
    c.eyes2(head, .125, -.345, .335, .085, yaw=.26, iris="#5a3218", lines="#33282a")
    for s in (-1, 1):
        soft(head, (s * .024, -.392, .235), (.011, .010, .014), "#a5505a", det=2, w=0)
        soft(head, (s * .42, .02, .28), (.075, .05, .090), pink, det=4, w=.013)
        c.arm(s, b, (s * .36, -.06, .24), .36, [.110, .102, .096], fur, "hand", pink, .82, rest=(.30, -.26))
        c.leg(s, b, (s * .22, -.10, -.32), .02, .12, fur, (.135, .19, .085), pink, foot_z=.03)
    c.mouth(head, -.390, .165, .070)
    tw = c.bone("towel", head, (0, -.02, .64))
    soft(tw, (0, 0, .03), (.24, .20, .062), lambda p: mix("#ffffff", "#5fa8e8", step(.016, .008, abs(p.z - .035))), squarish(5), det=5)
    c.sway(tw, 0, .05, 0, .5)
    c.crown = ("head", (0, 0, .98))
    return c


def keykit():
    c = Critter(1.80, .58, "#33282a")
    b = c.b["hips"]
    b.location.z = .48
    fur, grey = "#fbf8f2", "#c3bdb8"
    soft(b, (0, 0, .06), (.36, .33, .45), lambda p: mix(fur, grey, step(.018, .008, abs((p.z + .1) % .16 - .08)) * step(.22, .28, abs(p.x))), pear(.14), det=6)
    ring(b, (0, -.02, .40), .26, .24, .040, "#e0353f", n=44)
    lock = c.bone("lock", b, (0, -.30, .30))
    limb(lock, [(-.045, 0, .02), (-.04, 0, .09), (0, 0, .115), (.04, 0, .09), (.045, 0, .02)], [.014] * 2, "#c9cfdb", n=20, seg=8, w=.008)
    soft(lock, (0, -.01, -.03), (.080, .045, .065), "#ffc93a", squarish(5), det=4, w=.011, coat=.8)
    soft(lock, (0, -.055, -.03), (.014, .008, .022), "#5a3a10", det=2, w=0)
    c.sway(lock, .10, .10, 0, .5)
    c.head = "head"
    head = c.bone("head", b, (0, -.03, .42))
    _cat_head(c, head, fur, "#ffffff", "#d99a1c", 1.0, inner="#ffc3cf", lines="#33282a", nose="#ff8fa0",
              paint=lambda p, k: mix(k, grey, step(.020, .008, abs(abs(p.x) - .07)) * step(.48, .52, p.z)))
    c.sit(b, .125, .08, .48, .080, fur, fur, hx=.27)
    t = c.bone("tail", b, (.20, .20, -.26), (0, 0, -.2))
    gold = "#ffc93a"
    limb(t, [(0, 0, 0), (.22, .04, .0), (.32, .04, .16), (.33, .04, .62)], [.060, .058, .050, .044], gold, n=36, seg=14, rough=.25)
    for z, L in ((.24, .13), (.38, .10)):
        soft(t, (.34 + L * .7, .04, z), (L * .62, .035, .036), gold, squarish(5), det=4, w=.012, rough=.25)
    for k in range(3):
        a = (k - 1) * 1.75
        o = bone("bow", t, (.33 + math.sin(a) * .10, .04, .74 + math.cos(a) * .10))
        o.rotation_euler = (math.pi / 2, 0, 0)
        ring(o, (0, 0, 0), .070, .070, .024, gold, n=28, w=.011)
    c.sway(t, .03, .08, .16, .8)
    c.crown = ("head", (0, 0, .98))
    return c


def auroray():
    c = Critter(1.30, .90, "#0a1030")
    c.side_yaw, c.front_yaw = .80, .35
    b = c.b["hips"]
    b.location.z = .72
    navy, sky, teal, violet = "#2f4488", "#a9d6ff", "#3fd0b0", "#8f6ff0"
    soft(b, (0, .04, 0), (.38, .46, .24), lambda p: cheeks(mix(mix("#8fb8f0", navy, step(-.10, .02, p.z)), sky, step(E, -E, oval(p.x, p.z, 0, -.08, .16, .10) * .13) * (p.y < 0)), p, .235, -.02, .055), det=6)
    c.eyes2(b, .185, -.325, .07, .092, yaw=.42, iris="#3f7fd0", lines="#d9e6ff")
    c.mouth(b, -.408, -.075, .080, c="#1a2450")
    for x, y, z in ((-.10, -.14, .215), (.10, -.14, .215), (0, .0, .24), (-.16, .10, .205), (.16, .10, .205)):
        soft(b, (x, y, z), (.022, .022, .014), "#dff0ff", det=2, w=0, emit=.8)

    def aurora(p):
        u = p.x + .5 * p.z
        k = mix(navy, violet, step(.10, .22, u))
        k = mix(k, teal, step(.40, .52, u + .04 * math.sin(p.z * 14)))
        return mix(k, "#1f2f66", step(.86, .93, u))
    pts = [(0, .16), (.30, .24), (.62, .10), (.98, -.18), (.66, -.18), (.34, -.24), (0, -.18)]
    for s in (-1, 1):
        w = c.bone(f"wing{s}", b, (s * .22, .04, .0), (.35, 0, 0))
        flat(w, (0, 0, 0), pts, .05, aurora, s)
        c.wings.append((w, s, .50))
        h = c.bone(f"lobe{s}", b, (s * .15, -.34, .16))
        soft(h, (s * .02, -.03, .05), (.050, .055, .085), navy, det=4, w=.013)
        c.sway(h, .1, s * .1)
    t = c.bone("tail", b, (0, .44, -.02))
    limb(t, [(0, 0, 0), (.02, .20, -.10), (.08, .34, -.30), (.18, .42, -.48)], [.050, .034, .024, .014], "#1f2f66", n=26, seg=10)
    c.sway(t, .10, .06, .22, .8)

    def creeps(bones, step_, stride, beat):
        a = beat if step_ is None else math.sin(step_ * math.tau)
        bones["hips"].location.z += .05 * a
        if step_ is not None:
            for s in (-1, 1):
                bones[f"wing{s}"].rotation_euler.y += -s * .35 * math.sin(step_ * math.tau)
    c.creeps = creeps
    c.crown = ("hips", (0, 0, .50))
    return c
