"""Acorn Toss's throwables and their splats in the critters' cartoon paint (kit.cel, one ink line round each shape).

    python throwables.py <out dir> [name ...]

<item>.png (the thing flying, 512 px) and <item>-splat-<n>.png (where it hit, 3 of each, 768 px)."""
import math, os, random, sys
from kit import *
from parts import soft, limb, outline_shape, inked
from forms import leaf, ring

OUT = sys.argv[1] if len(sys.argv) > 1 else "/tmp/thr/out"
WANT = sys.argv[2:]
os.makedirs(OUT, exist_ok=True)


def scene(px, scale, front=False):
    s = reset(px, 16)
    s.cycles.max_bounces = 0
    s.cycles.transparent_max_bounces = 16
    for l in list(bpy.data.lights):
        bpy.data.lights.remove(l)
    cam = s.camera
    cam.data.ortho_scale = scale
    aim = Vector((0, 0, 0))
    cam.location = (0, -10, 0) if front else (0, -10, 3.2)
    cam.rotation_euler = (aim - cam.location).to_track_quat("-Z", "Y").to_euler()
    return s


def root(name="root", turn=(0, 0, 0)):
    r = bone(name)
    r.rotation_euler = turn
    return r


# The throwables -------------------------------------------------------------------------------------------------

def acorn():
    r = root(turn=(0, .32, 0))
    def body(p):
        return mix("#d79a52", "#a86630", step(.25, -.55, p.z)) if p.z > -.62 else "#6e4423"
    soft(r, (0, 0, -.12), (.44, .42, .54), body,
         lambda n, p: Vector((p.x * (1 - .38 * max(0, -n.z) ** 2), p.y * (1 - .38 * max(0, -n.z) ** 2), p.z)), det=6)
    soft(r, (0, 0, -.68), (.06, .06, .07), "#6e4423", det=4)  # the tip
    soft(r, (-.18, -.30, .02), (.07, .03, .13), "#f2c88a", det=4, w=0)  # where the light catches it
    hat = bone("hat", r, (0, 0, .22))
    def hc(p):
        a, th = math.atan2(p.x, p.y), math.acos(max(-1, min(1, p.z / .36)))
        u, v = a * 9 / math.tau, th * 2.6
        near = .5 - max(abs((u + v) % 1 - .5), abs((u - v) % 1 - .5))
        return mix("#a9672f", "#6a3c1b", step(.075, .05, near) * step(.10, .35, th))
    soft(hat, (0, 0, 0), (.52, .50, .34), hc, lambda n, p: Vector((p.x, p.y, max(p.z, -.02))), det=6)
    ring(hat, (0, 0, 0), .51, .49, .065, "#8d5527", n=72)
    limb(hat, [(0, 0, .30), (.02, 0, .42), (.10, 0, .50)], [.055, .045, .055], "#6a3c1b", n=12)


def berry():
    r = root()
    spots = ((-.26, .05, -.12, .30), (.24, .02, -.16, .29), (0, -.10, .16, .31))
    for i, (x, y, z, rad) in enumerate(spots):
        b = bone(f"b{i}", r, (x, y, z))
        soft(b, (0, 0, 0), (rad, rad, rad * .97), lambda p: mix("#e0405a", "#9c1f3a", step(.1, -.25, p.z)), det=6)
        soft(b, (-rad * .38, -rad * .80, rad * .38), (rad * .20, rad * .08, rad * .14), "#ffd1da", det=4, w=0)
        soft(b, (rad * .1, -rad * .2, rad * .95), (rad * .14, rad * .14, rad * .06), "#5a2030", det=3, w=.008)  # its top
    for i, (rot, at) in enumerate((((0, .9, .2), (.10, .05, .44)), ((0, -.7, -.3), (.04, .05, .46)))):
        leaf(r, at, rot, (.13, .035, .40), lambda p: mix("#4f9c3c", "#7fc65a", step(.0, .3, p.z)), tip=.7, cup=.04)
    limb(r, [(0, -.05, .44), (.04, -.04, .58), (.12, -.03, .66)], [.028, .024, .02], "#5c7a2a", n=10)


def pinecone(r=None, k=1.0):
    r = r or root(turn=(0, .5, 0))
    soft(r, (0, 0, 0), (.30 * k, .30 * k, .58 * k), "#5a3519", det=5)
    rings = 9
    for ring_i in range(rings):
        t = ring_i / (rings - 1)
        z = (-.50 + t * 1.0) * k
        width = (.34 * math.sin(math.pi * (.12 + .82 * t)) + .06) * k
        n = int(6 + 4 * math.sin(math.pi * t))
        for j in range(n):
            a = (j + .5 * (ring_i % 2)) / n * math.tau
            s = bone(f"s{ring_i}_{j}", r, (math.sin(a) * width * .85, -math.cos(a) * width * .85, z))
            s.rotation_euler = (math.cos(a) * -.9, math.sin(a) * .9 * 0 + 0, 0)
            s.rotation_euler = Euler((-.95, 0, a), "XYZ")
            dark = (j + ring_i) % 3 == 0
            soft(s, (0, 0, 0), ((.16 + .05 * math.sin(math.pi * t)) * k, .05 * k, .12 * k),
                 lambda p, d=dark: mix("#b0773e" if not d else "#9a6334", "#6e4322", step(.04, -.06, p.z)), det=4, w=.012)
    limb(r, [(0, 0, .55 * k), (0, 0, .70 * k)], [.05 * k, .04 * k], "#5a3519", n=8)


def leaves():
    r = root()
    cols = (("#e8862f", "#f3b54a"), ("#c9452c", "#e8743d"), ("#e3b23c", "#f3d468"), ("#a8532a", "#d8823d"),
            ("#d86a2c", "#f0a040"))
    rnd = random.Random(3)
    for i in range(7):
        a = i / 7 * math.tau + rnd.uniform(-.3, .3)
        at = (math.cos(a) * .26, -abs(math.sin(a)) * .12 - .05, -.18 + .10 * math.sin(a) + rnd.uniform(-.06, .06))
        rot = (rnd.uniform(-.6, .4), rnd.uniform(-1.2, 1.2), a + rnd.uniform(-.4, .4))
        lo, hi = cols[i % len(cols)]
        o = leaf(r, at, rot, (.21, .035, .58), lambda p, lo=lo, hi=hi: mix(lo, hi, step(.0, .4, p.z)), tip=.85, cup=.06)
        limb(o, [(0, -.04, .03), (0, -.04, .50)], [.014, .007], "#8a4a22", n=6, w=0)
    # a vein on the front one, and a little twig
    limb(r, [(-.30, -.32, -.32), (-.12, -.30, -.10), (.08, -.28, .12)], [.016, .014, .012], "#6b4225", n=10, w=.008)


def mud():
    r = root()
    def lump(n, p):
        k = 1 + .14 * noise.noise(Vector(n) * 2.4) + .06 * noise.noise(Vector(n) * 6)
        return p * k
    soft(r, (0, 0, 0), (.48, .46, .44), lambda p: mix("#7a5230", "#4a2f1a", step(.15, -.35, p.z)), lump, det=6)
    rnd = random.Random(5)
    for i in range(7):  # clumps and grit stuck on
        a, b = rnd.uniform(0, math.tau), rnd.uniform(-.9, .9)
        d = Vector((math.cos(a) * math.cos(b), math.sin(a) * math.cos(b), math.sin(b)))
        if d.y > .3:
            continue
        soft(r, tuple(d * .43), (.12, .10, .09), lambda p: mix("#6e4a2a", "#4a2f1a", step(.0, -.1, p.z)), det=4, w=.012)
    for at, size in (((-.20, -.42, .20), .10), ((-.04, -.45, .30), .04), ((.20, -.42, -.02), .05)):
        soft(r, at, (size, size * .3, size * .6), "#f3e3cf", det=3, w=0)  # wet shine
    # a drip hanging off the bottom
    limb(r, [(.10, -.20, -.38), (.12, -.22, -.52), (.11, -.22, -.62)], [.08, .06, .05], "#4a2f1a", n=10)
    soft(r, (.11, -.22, -.66), (.075, .06, .08), "#4a2f1a", det=4)


def tomato():
    r = root(turn=(0, .2, 0))
    def body(n, p):  # a little flat on top, soft ribs round it
        a = math.atan2(p.y, p.x)
        k = 1 + .045 * math.cos(a * 6) * (1 - abs(n.z))
        return Vector((p.x * k, p.y * k, p.z * (.86 if p.z > 0 else .94)))
    soft(r, (0, 0, 0), (.46, .46, .42), lambda p: mix("#e8432e", "#a81d1a", step(.15, -.38, p.z)), body, det=6)
    soft(r, (-.17, -.36, .14), (.10, .03, .07), "#ffb3a3", det=4, w=0)  # shine
    for i in range(5):  # the green star on top
        a = i / 5 * math.tau + .3
        leaf(r, (math.cos(a) * .10, math.sin(a) * .10, .35), (0, .0, a), (.07, .025, .22),
             lambda p: mix("#3f8a32", "#6fbf4a", step(.0, .2, p.z)), tip=.7, cup=.03)
    limb(r, [(0, 0, .34), (.02, 0, .44), (.07, 0, .50)], [.03, .026, .024], "#4f8a2c", n=10)


def egg():
    r = root(turn=(0, -.35, 0))
    def shape(n, p):
        return Vector((p.x * (1 - .16 * max(0, n.z)), p.y * (1 - .16 * max(0, n.z)), p.z))
    soft(r, (0, 0, 0), (.36, .36, .48), lambda p: mix("#fbf3e4", "#d9c7a6", step(.2, -.45, p.z)), shape, det=6)
    soft(r, (-.13, -.30, .16), (.07, .02, .12), "#ffffff", det=4, w=0)
    for x, z, s in ((.15, -.1, .025), (-.05, -.25, .02), (.1, .2, .018)):  # speckles
        soft(r, (x, -.33, z), (s, .006, s), "#c9b08a", det=3, w=0)


def snowball():
    r = root()
    def lump(n, p):
        return p * (1 + .07 * noise.noise(Vector(n) * 3.0) + .03 * noise.noise(Vector(n) * 8))
    soft(r, (0, 0, 0), (.46, .45, .45), lambda p: mix("#ffffff", "#b9d3ec", step(.2, -.42, p.z)), lump, det=6)
    rnd = random.Random(9)
    for _ in range(6):  # packed clumps
        a, b = rnd.uniform(0, math.tau), rnd.uniform(-.8, .8)
        d = Vector((math.cos(a) * math.cos(b), math.sin(a) * math.cos(b), math.sin(b)))
        if d.y > .3:
            continue
        soft(r, tuple(d * .41), (.11, .09, .09), lambda p: mix("#f6fbff", "#c4daf0", step(.0, -.1, p.z)), det=4, w=.012)
    for x, z in ((-.2, .18), (.12, .25), (-.05, -.1), (.22, -.05)):
        soft(r, (x, -.44, z), (.02, .01, .02), "#ffffff", det=3, w=0, emit=.6)  # glints


def pie():
    r = root(turn=(.9, 0, 0))  # tipped toward us, cream side showing
    ring(r, (0, 0, -.06), .50, .50, .07, "#c98a48", n=72)  # the crust's rim
    soft(r, (0, 0, -.12), (.50, .50, .08), lambda p: mix("#b9bfc6", "#7f8890", step(.0, -.15, p.z)), det=5)  # the tin
    def cream(n, p):
        k = 1 + .08 * math.sin(math.atan2(p.y, p.x) * 7)
        return Vector((p.x * k, p.y * k, max(p.z, -.02) * (1 + .25 * max(0, n.z))))
    soft(r, (0, 0, -.02), (.44, .44, .16), lambda p: mix("#fffdf6", "#efe2c8", step(.1, -.05, p.z)), cream, det=6)
    soft(r, (0, 0, .16), (.12, .12, .10), "#fffaf0", det=5)  # a dollop on top
    soft(r, (0, 0, .27), (.06, .06, .06), "#d8233a", det=4)  # and a cherry
    limb(r, [(0, 0, .31), (.03, 0, .38), (.07, 0, .42)], [.01, .009, .008], "#5a7a2a", n=8, w=.006)


def balloon():
    r = root(turn=(0, .35, 0))
    def drop(n, p):  # round, narrowing to the knot
        return Vector((p.x * (1 - .45 * max(0, -n.z) ** 2.2), p.y * (1 - .45 * max(0, -n.z) ** 2.2), p.z))
    soft(r, (0, 0, .04), (.42, .42, .48), lambda p: mix("#5cc0f2", "#2f7fcf", step(.2, -.45, p.z)), drop, det=6,
         rough=.25, coat=.4)
    soft(r, (-.16, -.33, .20), (.09, .02, .15), "#e6f7ff", det=4, w=0)
    soft(r, (0, 0, -.47), (.06, .06, .05), "#2f7fcf", det=4)  # the knot
    limb(r, [(0, 0, -.50), (.03, 0, -.58), (-.02, 0, -.66)], [.02, .016, .012], "#2a6fb8", n=8)


def slime():
    r = root()
    def wobble(n, p):
        k = 1 + .10 * noise.noise(Vector(n) * 1.8)
        return Vector((p.x * k, p.y * k, p.z * k * (.82 if p.z > 0 else 1.0)))
    soft(r, (0, 0, 0), (.48, .46, .40), lambda p: mix("#8fe04a", "#3f9a2a", step(.15, -.36, p.z)), wobble, det=6,
         rough=.2, coat=.5)
    for at, size in (((-.20, -.38, .16), .11), ((-.02, -.42, .24), .05), ((.20, -.38, -.04), .05)):
        soft(r, at, (size, size * .3, size * .6), "#f2ffe0", det=3, w=0)
    for i, (x, long) in enumerate(((-.22, .20), (.05, .32), (.25, .16))):  # drips off the bottom
        limb(r, [(x, -.15, -.30), (x + .01, -.16, -.30 - long * .6), (x, -.16, -.30 - long)],
             [.07, .055, .045], "#3f9a2a", n=10)
        soft(r, (x, -.16, -.34 - long), (.065, .055, .07), "#3f9a2a", det=4)
    for x, z in ((-.12, .05), (.12, .08)):  # googly eyes: it's a friendly slime
        soft(r, (x, -.47, z + .10), (.085, .04, .085), "#ffffff", det=4, w=.01)
        soft(r, (x + .015, -.51, z + .09), (.04, .015, .04), "#1c2a16", det=3, w=0)


# Splats ---------------------------------------------------------------------------------------------------------

def blob(rnd, radius, spikes, spiky=.35, n=96):
    """The edge of a splash: round, with a few long arms and many little bumps."""
    arms = [(rnd.uniform(0, math.tau), rnd.uniform(.35, 1.0) * spiky, rnd.uniform(.10, .22)) for _ in range(spikes)]
    pts = []
    for i in range(n):
        a = i / n * math.tau
        k = 1 + .08 * math.sin(a * 7 + rnd.random()) + .05 * math.sin(a * 13 + 1.3)
        for at, long, wide in arms:
            d = math.atan2(math.sin(a - at), math.cos(a - at))
            k += long * math.exp(-(d / wide) ** 2)
        pts.append((math.cos(a) * radius * k, math.sin(a) * radius * k))
    return pts, arms


def goo(par, pts, thick, c, at=(0, 0, 0), w=.018):
    return outline_shape(par, at, pts, thick, c, w=w)


def drops(par, rnd, radius, arms, c, many=9):
    for at, long, _w in arms:  # a drop at the end of each arm
        d = radius * (1.25 + long * 1.1)
        r = radius * rnd.uniform(.08, .14)
        soft(par, (math.cos(at) * d, -.02, math.sin(at) * d), (r, r * .5, r), c, det=4, w=.012)
    for _ in range(many):
        a = rnd.uniform(0, math.tau)
        d = radius * rnd.uniform(1.3, 2.0)
        r = radius * rnd.uniform(.03, .08)
        soft(par, (math.cos(a) * d, -.02, math.sin(a) * d), (r, r * .5, r), c, det=3, w=.010)


def drips(par, rnd, radius, c, many=3):
    for _ in range(many):
        x = rnd.uniform(-.6, .6) * radius
        long = radius * rnd.uniform(.5, 1.1)
        top = -math.sqrt(max(0, radius * radius - x * x)) * .8
        limb(par, [(x, -.02, top), (x, -.02, top - long * .6), (x, -.02, top - long)],
             [radius * .09, radius * .07, radius * .06], c, n=12, w=.012, flat=.45)
        soft(par, (x, -.02, top - long), (radius * .11, radius * .05, radius * .12), c, det=4, w=.012)


def shine(par, rnd, radius, c="#ffffff"):
    for x, z, s in ((-.35, .30, .13), (-.18, .42, .06), (.30, -.15, .05)):
        soft(par, (x * radius, -.25, z * radius), (s * radius * 1.3, .01, s * radius * .8), c, det=3, w=0)


def splat_goo(seed, a, b, dark, radius=.9, spikes=6, many=9, ndrips=3, spiky=.35):
    rnd = random.Random(seed)
    r = root()
    pts, arms = blob(rnd, radius, spikes, spiky)
    goo(r, pts, .04, lambda p: mix(a, dark, step(.0, -radius, p.z) * .35))
    inner, _ = blob(rnd, radius * .55, 3, .2)
    goo(r, [(x + radius * .05, z + radius * .08) for x, z in inner], .03, b, at=(0, -.05, 0), w=0)
    drops(r, rnd, radius, arms, a, many)
    if ndrips:
        drips(r, rnd, radius, a, ndrips)
    shine(r, rnd, radius)
    return r, rnd


def splat_acorn(seed):
    """Bonk: a dusty star where it hit, the shell cracked in two, the cap knocked off."""
    r, rnd = splat_goo(seed, "#c9a06a", "#e2c48e", "#9a7448", radius=.55, spikes=8, many=12, ndrips=0, spiky=.55)
    for side, rot in ((-1, .7), (1, -.6)):  # the two halves of the shell
        h = bone("half", r, (side * .42, -.20, -.40 + rnd.uniform(-.05, .05)))
        h.rotation_euler = (0, rot + rnd.uniform(-.3, .3), 0)
        soft(h, (0, 0, 0), (.20, .14, .30), lambda p: mix("#d79a52", "#a86630", step(.1, -.25, p.z)),
             lambda n, p: Vector((p.x if p.x * side < 0 else p.x * .25, p.y, p.z)), det=5)
    cap = bone("cap", r, (.50 * (1 if seed % 2 else -1), -.25, .45))
    cap.rotation_euler = (0, rnd.uniform(-.9, .9), 0)
    soft(cap, (0, 0, 0), (.26, .25, .17), lambda p: mix("#a9672f", "#6a3c1b", step(.05, -.05, p.z)),
         lambda n, p: Vector((p.x, p.y, max(p.z, -.02))), det=5)
    for _ in range(6):  # bits of shell
        a, d = rnd.uniform(0, math.tau), rnd.uniform(.7, 1.1)
        soft(r, (math.cos(a) * d, -.22, math.sin(a) * d), (.05, .02, .035), "#b57a3c", det=3, w=.008)


def splat_berry(seed):
    r, rnd = splat_goo(seed, "#c22a4e", "#e8577a", "#7c1032", radius=.85, spikes=7, many=11, ndrips=3)
    for _ in range(9):  # seeds
        a, d = rnd.uniform(0, math.tau), rnd.uniform(0, .55)
        soft(r, (math.cos(a) * d, -.12, math.sin(a) * d), (.03, .015, .045), "#f3d27a", det=3, w=.006)
    for i in range(2):  # burst skins
        a = rnd.uniform(0, math.tau)
        soft(r, (math.cos(a) * .35, -.15, math.sin(a) * .35), (.16, .05, .12), "#9c1f3a", det=4)
    leaf(r, (.35, -.20, .25), (0, .2, -1.0), (.10, .03, .30), "#5f9f40", tip=.7)


def splat_pinecone(seed):
    """Thud: a brown dust burst and scales knocked loose, the cone itself on top."""
    r, rnd = splat_goo(seed, "#8a6b48", "#a88763", "#5e4630", radius=.55, spikes=9, many=10, ndrips=0, spiky=.5)
    for _ in range(9):
        a, d = rnd.uniform(0, math.tau), rnd.uniform(.55, 1.15)
        s = bone("sc", r, (math.cos(a) * d, -.20, math.sin(a) * d))
        s.rotation_euler = (0, rnd.uniform(0, math.tau), 0)
        soft(s, (0, 0, 0), (.11, .03, .08), lambda p: mix("#b0773e", "#6e4322", step(.03, -.05, p.z)), det=4, w=.01)
    c = bone("cone", r, (0, -.45, 0))
    c.rotation_euler = (.5, rnd.uniform(1.0, 2.0) * (1 if seed % 2 else -1), 0)
    pinecone(c, .62)


def splat_leaves(seed):
    """Leaves everywhere: no goo, a soft scatter."""
    rnd = random.Random(seed)
    r = root()
    cols = (("#e8862f", "#f3b54a"), ("#c9452c", "#e8743d"), ("#e3b23c", "#f3d468"), ("#a8532a", "#d8823d"))
    for i in range(14):
        a, d = rnd.uniform(0, math.tau), rnd.uniform(.1, 1.0)
        lo, hi = cols[i % len(cols)]
        o = leaf(r, (math.cos(a) * d * 1.1, -.1 - .02 * i, math.sin(a) * d * .9), (rnd.uniform(-.25, .25), rnd.uniform(0, math.tau), 0),
                 (.17, .03, .46), lambda p, lo=lo, hi=hi: mix(lo, hi, step(.0, .4, p.z)), tip=.85, cup=.05)
        limb(o, [(0, -.035, .02), (0, -.035, .40)], [.012, .006], "#8a4a22", n=6, w=0)  # its vein
    for _ in range(10):
        a, d = rnd.uniform(0, math.tau), rnd.uniform(.9, 1.3)
        soft(r, (math.cos(a) * d, -.05, math.sin(a) * d * .8), (.03, .01, .03), "#c79a6a", det=3, w=0)


def splat_mud(seed):
    r, rnd = splat_goo(seed, "#6a4527", "#8a5f38", "#3f2815", radius=.95, spikes=7, many=12, ndrips=4, spiky=.4)
    for _ in range(6):  # clumps
        a, d = rnd.uniform(0, math.tau), rnd.uniform(0, .6)
        soft(r, (math.cos(a) * d, -.14, math.sin(a) * d), (.11, .05, .08), lambda p: mix("#7a5230", "#5a3a20", step(.0, -.08, p.z)), det=4, w=.01)


def splat_tomato(seed):
    r, rnd = splat_goo(seed, "#d8342a", "#f0624a", "#8f1515", radius=.9, spikes=7, many=12, ndrips=3)
    for _ in range(14):  # seeds in their jelly
        a, d = rnd.uniform(0, math.tau), rnd.uniform(0, .6)
        soft(r, (math.cos(a) * d, -.12, math.sin(a) * d), (.045, .02, .03), "#f6e08a", det=3, w=.006)
    for _ in range(3):  # torn skin
        a = rnd.uniform(0, math.tau)
        s = bone("skin", r, (math.cos(a) * .55, -.16, math.sin(a) * .55))
        s.rotation_euler = (0, rnd.uniform(0, math.tau), 0)
        soft(s, (0, 0, 0), (.20, .05, .13), lambda p: mix("#e8432e", "#a81d1a", step(.0, -.1, p.z)), det=4)
    for i in range(5):
        a = i / 5 * math.tau
        leaf(r, (.30 + math.cos(a) * .07, -.24, .30 + math.sin(a) * .07), (math.pi / 2, 0, a), (.06, .02, .18),
             "#4f9a38", tip=.7)


def splat_egg(seed):
    """The white spreads out, the yolk sits fat in the middle, bits of shell all round."""
    rnd = random.Random(seed)
    r = root()
    pts, arms = blob(rnd, .95, 6, .3)
    goo(r, pts, .03, lambda p: mix("#fbfbf4", "#e7e7d8", step(.0, -.9, p.z) * .5))
    drops(r, rnd, .95, arms, "#f3f3e8", 8)
    drips(r, rnd, .8, "#f3f3e8", 2)
    yolk = bone("yolk", r, (rnd.uniform(-.1, .1), -.10, rnd.uniform(-.05, .1)))
    soft(yolk, (0, 0, 0), (.36, .14, .34), lambda p: mix("#ffc21f", "#f08a10", step(.1, -.3, p.z)), det=6, rough=.2, coat=.5)
    soft(yolk, (-.12, -.13, .12), (.09, .02, .06), "#fff3c4", det=3, w=0)
    for _ in range(7):  # shell
        a, d = rnd.uniform(0, math.tau), rnd.uniform(.75, 1.25)
        s = bone("shell", r, (math.cos(a) * d, -.20, math.sin(a) * d))
        s.rotation_euler = (0, rnd.uniform(0, math.tau), 0)
        pts2 = [(math.cos(k / 5 * math.tau) * rnd.uniform(.07, .14), math.sin(k / 5 * math.tau) * rnd.uniform(.06, .12))
                for k in range(5)]
        outline_shape(s, (0, 0, 0), pts2, .03, "#f7ecd8", w=.010)


def splat_snowball(seed):
    """Poof: a powdery white burst, packed clumps and sparkles, no drips."""
    r, rnd = splat_goo(seed, "#f4f9ff", "#ffffff", "#bcd2ea", radius=.75, spikes=10, many=16, ndrips=0, spiky=.6)
    for _ in range(9):
        a, d = rnd.uniform(0, math.tau), rnd.uniform(.25, 1.1)
        soft(r, (math.cos(a) * d, -.14, math.sin(a) * d), (.13, .07, .10),
             lambda p: mix("#ffffff", "#c6dcf2", step(.0, -.1, p.z)), det=4, w=.012)
    for _ in range(10):
        a, d = rnd.uniform(0, math.tau), rnd.uniform(.3, 1.4)
        soft(r, (math.cos(a) * d, -.22, math.sin(a) * d), (.025, .01, .025), "#ffffff", det=3, w=0, emit=.6)


def splat_pie(seed):
    """Right in the face: thick cream everywhere, the tin sliding off, crumbs of crust."""
    r, rnd = splat_goo(seed, "#fffaf0", "#ffffff", "#e3d4b6", radius=1.0, spikes=6, many=10, ndrips=4, spiky=.3)
    tin = bone("tin", r, (rnd.choice((-.55, .55)), -.35, -.62))
    tin.rotation_euler = (1.45, rnd.uniform(-.5, .5), 0)  # nearly side on: sliding down
    ring(tin, (0, 0, 0), .34, .34, .05, "#c98a48", n=64)
    soft(tin, (0, 0, -.04), (.34, .34, .05), lambda p: mix("#c3c9d0", "#828c95", step(.0, -.1, p.z)), det=5)
    for _ in range(10):  # crust crumbs
        a, d = rnd.uniform(0, math.tau), rnd.uniform(.5, 1.2)
        soft(r, (math.cos(a) * d, -.16, math.sin(a) * d), (.06, .03, .045), "#d39a55", det=3, w=.008)
    soft(r, (.30, -.20, .35), (.07, .07, .07), "#d8233a", det=4)  # the cherry stuck on


def splat_balloon(seed):
    """Splash: water flying out in long arms and drops, the burst rubber in the middle."""
    r, rnd = splat_goo(seed, "#7fd0f7", "#c4ecff", "#3a8fd8", radius=.85, spikes=11, many=20, ndrips=4, spiky=.75)
    for _ in range(3):  # rubber scraps
        a = rnd.uniform(0, math.tau)
        s = bone("rub", r, (math.cos(a) * .18, -.20, math.sin(a) * .18))
        s.rotation_euler = (0, rnd.uniform(0, math.tau), 0)
        pts = [(math.cos(k / 6 * math.tau) * rnd.uniform(.08, .2), math.sin(k / 6 * math.tau) * rnd.uniform(.05, .12))
               for k in range(6)]
        outline_shape(s, (0, 0, 0), pts, .03, "#2f7fcf", w=.010)


def splat_slime(seed):
    r, rnd = splat_goo(seed, "#7fd23e", "#b6f06a", "#3c8a22", radius=.95, spikes=7, many=12, ndrips=6, spiky=.4)
    for _ in range(8):  # bubbles in it
        a, d = rnd.uniform(0, math.tau), rnd.uniform(0, .7)
        b = rnd.uniform(.03, .07)
        soft(r, (math.cos(a) * d, -.12, math.sin(a) * d), (b, b * .6, b), "#d8ffb0", det=3, w=.006)


# The second dozen (user 2026-12-23 "need more throwables", "more options") --------------------------------------

def banana(par=None, k=1.0):
    r = par or root(turn=(0, .25, 0))
    arc = [(math.cos(a) * .55 * k, 0, (math.sin(a) * .55 - .30) * k) for a in (2.55, 2.2, 1.85, 1.57, 1.29, .94, .6)]
    limb(r, arc, [.07 * k, .15 * k, .18 * k, .185 * k, .18 * k, .15 * k, .08 * k],
         lambda p: mix("#ffe25a", "#e0aa22", step(.0, -.25 * k, p.z - .1 * k)), n=24)
    soft(r, (arc[0][0] - .03 * k, 0, arc[0][2] - .02 * k), (.06 * k, .06 * k, .07 * k), "#5a3a1a", det=4)  # the tip
    limb(r, [arc[-1], (arc[-1][0] + .07 * k, 0, arc[-1][2] - .07 * k), (arc[-1][0] + .12 * k, 0, arc[-1][2] - .06 * k)],
         [.06 * k, .05 * k, .05 * k], "#6f8a2a", n=8)  # the stalk
    for x, z in ((-.25, .14), (.18, .16), (.02, .23)):
        soft(r, (x * k, -.15 * k, z * k), (.02 * k, .01 * k, .02 * k), "#8a5a22", det=3, w=0)  # freckles
    soft(r, (-.12 * k, -.16 * k, .17 * k), (.13 * k, .02 * k, .03 * k), "#fff4b0", det=3, w=0)  # shine


def duck(par=None, k=1.0, dazed=False):
    r = par or root(turn=(0, 0, -.35))
    yellow = lambda p: mix("#ffd83a", "#f0a818", step(.0, -.35 * k, p.z))
    soft(r, (0, 0, -.12 * k), (.44 * k, .36 * k, .30 * k), yellow,
         lambda n, p: Vector((p.x + (.10 * k if p.x > 0 and p.z > 0 else 0) * max(0, n.x) * max(0, n.z), p.y, p.z)), det=6)
    soft(r, (.36 * k, 0, .02 * k), (.12 * k, .10 * k, .14 * k), yellow, det=4)  # the tail tuft
    soft(r, (-.16 * k, 0, .30 * k), (.26 * k, .25 * k, .25 * k), yellow, det=6)  # head
    soft(r, (-.40 * k, -.02 * k, .25 * k), (.15 * k, .12 * k, .06 * k), "#ff8a1e", det=5)  # beak
    soft(r, (-.38 * k, -.02 * k, .21 * k), (.12 * k, .10 * k, .03 * k), "#e0661a", det=4)
    for x in (-.24, -.06):
        if dazed:  # little x eyes
            for t in (.7, -.7):
                limb(r, [((x - .03) * k, -.24 * k, (.37 - .03 * t) * k), ((x + .03) * k, -.24 * k, (.37 + .03 * t) * k)],
                     [.012 * k] * 2, "#1c1c22", n=6, w=0)
        else:
            soft(r, (x * k, -.22 * k, .37 * k), (.05 * k, .02 * k, .06 * k), "#1c1c22", det=4, w=0)
            soft(r, ((x - .015) * k, -.24 * k, .39 * k), (.015 * k, .006 * k, .018 * k), "#ffffff", det=3, w=0)
    soft(r, (.05 * k, -.30 * k, -.08 * k), (.18 * k, .04 * k, .10 * k), "#f0b020", det=4, w=.01)  # wing
    soft(r, (-.20 * k, -.28 * k, .44 * k), (.06 * k, .01 * k, .04 * k), "#fff6c0", det=3, w=0)


def donut(par=None, k=1.0):
    r = par or root(turn=(1.0, 0, .2))
    ring(r, (0, 0, 0), .30 * k, .30 * k, .17 * k, lambda p: mix("#e8b06a", "#b8783a", step(.0, .12 * k, -p.y)), n=48)
    ring(r, (0, 0, .045 * k), .30 * k, .30 * k, .15 * k, "#ff8fc4", n=48, w=.012)  # the icing
    rnd = random.Random(5)
    for _ in range(26):  # sprinkles
        a, d = rnd.uniform(0, math.tau), rnd.uniform(.20, .42) * k
        s = bone("spr", r, (math.cos(a) * d, math.sin(a) * d, .19 * k))
        s.rotation_euler = (0, 0, rnd.uniform(0, math.tau))
        soft(s, (0, 0, 0), (.045 * k, .012 * k, .012 * k), rnd.choice(("#ffffff", "#5cc0f2", "#ffe25a", "#8fe04a", "#b07ae8")),
             det=3, w=.004)


def pillow():
    r = root(turn=(.15, .3, .25))
    def puff(n, p):
        q = 6.0
        k = ((abs(n.x)) ** q + abs(n.z) ** q) ** (1 / q)
        return Vector((p.x / max(k, .6), p.y * (1 - .55 * max(abs(n.x), abs(n.z)) ** 3), p.z / max(k, .6)))
    soft(r, (0, 0, 0), (.50, .24, .38), lambda p: mix("#f4f0ff", "#c9bce8", step(.1, -.3, p.z)), puff, det=6)
    for x, z in ((-.5, .38), (.5, .38), (-.5, -.38), (.5, -.38)):  # corners
        soft(r, (x, 0, z), (.07, .05, .07), "#e0d8f6", det=4)
    limb(r, [(-.2, -.235, -.05), (0, -.24, .05), (.2, -.235, -.04)], [.008] * 3, "#a99ad0", n=8, w=0)  # a seam
    for x, z, a in ((-.62, .45, .6), (.58, -.42, 2.6)):  # feathers poking out
        leaf(r, (x, -.02, z), (0, a, 0), (.05, .01, .20), "#ffffff", tip=.6, cup=.02)


def glitter():
    r = root(turn=(0, .4, 0))
    soft(r, (0, 0, -.04), (.42, .42, .42), lambda p: mix("#ff6fcf", "#a43ad8", step(.2, -.4, p.z)), det=6, rough=.15, coat=.8)
    rnd = random.Random(3)
    for _ in range(40):  # glitter all over it
        a, b = rnd.uniform(0, math.tau), rnd.uniform(-1.2, 1.2)
        d = Vector((math.cos(a) * math.cos(b), math.sin(a) * math.cos(b), math.sin(b)))
        if d.y > .2:
            continue
        soft(r, tuple(d * .41 + Vector((0, 0, -.04))), (.022, .022, .022),
             rnd.choice(("#ffffff", "#ffe25a", "#7ff0ff", "#ffb3ec")), det=2, w=0, emit=.7)
    limb(r, [(0, 0, .36), (.04, 0, .50), (.12, 0, .58)], [.035, .03, .028], "#6a5030", n=10)  # the fuse
    soft(r, (.14, 0, .61), (.06, .06, .06), "#ffe25a", det=4, w=0, emit=1.5)  # its spark
    soft(r, (-.15, -.36, .14), (.08, .02, .12), "#ffe0f6", det=4, w=0)


def noodles(par, rnd, many, spread, c="#f3d27a", k=1.0):
    for _ in range(many):
        x0, z0 = rnd.uniform(-spread, spread), rnd.uniform(-spread, spread)
        pts = []
        a = rnd.uniform(0, math.tau)
        for j in range(7):
            a += rnd.uniform(-1.1, 1.1)
            x0 += math.cos(a) * .12 * k
            z0 += math.sin(a) * .12 * k
            pts.append((x0, -.06 - rnd.uniform(0, .05), z0))
        limb(par, pts, [.028 * k] * 3, lambda p: mix(c, "#d8a848", step(.0, -.3, p.z) * .4), n=20, w=.008)


def spaghetti():
    r = root()
    soft(r, (0, 0, 0), (.40, .36, .32), "#f0c868", det=5)  # the tangle's core
    rnd = random.Random(8)
    for _ in range(14):
        a0 = rnd.uniform(0, math.tau)
        pts = [(math.cos(a0 + t * 1.6) * (.38 + .06 * math.sin(t * 5)), -.05 * math.sin(a0 + t), math.sin(a0 + t * 1.6) * (.34 + .05 * math.cos(t * 4)))
               for t in (0, .2, .4, .6, .8, 1.0)]
        limb(r, pts, [.03] * 3, lambda p: mix("#f6d888", "#d8a848", step(.0, -.3, p.z)), n=20, w=.008)
    def sauce(n, p):
        return Vector((p.x * (1 + .1 * math.sin(math.atan2(p.y, p.x) * 6)), p.y, max(p.z, .0)))
    soft(r, (0, -.06, .10), (.34, .30, .22), lambda p: mix("#e8442a", "#a82418", step(.1, -.05, p.z)), sauce, det=5)
    soft(r, (.05, -.12, .30), (.15, .14, .14), lambda p: mix("#8a4a2a", "#5a2e18", step(.0, -.12, p.z)), det=5)  # meatball
    for k in range(9):  # noodles wound round the front of the tangle
        cx, cz, rad = rnd.uniform(-.2, .2), rnd.uniform(-.2, .05), rnd.uniform(.10, .2)
        a0 = rnd.uniform(0, math.tau)
        pts = []
        for t in range(9):
            a = a0 + t * .55
            x, z = cx + math.cos(a) * rad, cz + math.sin(a) * rad * .8
            q = 1 - (x / .40) ** 2 - (z / .32) ** 2
            if q < .05:
                break
            pts.append((x, -.36 * math.sqrt(q) - .02, z))
        if len(pts) >= 3:
            limb(r, pts, [.028] * 3, lambda p: mix("#f6d888", "#d8a848", step(.0, -.3, p.z)), n=16, w=.008)
    soft(r, (-.15, -.24, .24), (.04, .01, .03), "#ffb3a0", det=3, w=0)
    for x, z in ((-.12, .28), (.18, .22)):
        leaf(r, (x, -.18, z), (1.2, 0, x * 4), (.04, .01, .08), "#3f9a3a", tip=.6)  # basil


def fish(par=None, k=1.0, flop=False):
    r = par or root(turn=(0, -.2, 0))
    def body(n, p):
        return Vector((p.x, p.y * (1 - .25 * abs(n.z)), p.z * (1 - .5 * max(0, n.x) ** 2)))
    soft(r, (0, 0, 0), (.48 * k, .16 * k, .26 * k), lambda p: mix("#9fd8ee", "#4f88b8", step(.05 * k, -.2 * k, p.z)), body, det=6,
         rough=.25, coat=.6)
    soft(r, (-.05 * k, -.13 * k, -.08 * k), (.30 * k, .04 * k, .10 * k), "#e6f6ff", det=4, w=0)  # belly
    for i, a in enumerate((.6, -.6)):  # tail
        leaf(r, (.44 * k, 0, 0), (0, math.pi / 2 + a, 0), (.10 * k, .02 * k, .26 * k), "#4f88b8", tip=.2, cup=.0)
    leaf(r, (0, 0, .22 * k), (0, -.3, 0), (.14 * k, .015 * k, .14 * k), "#4f88b8", tip=.5)  # top fin
    if flop:
        for t in (.7, -.7):
            limb(r, [(-.34 * k, -.16 * k, (.06 - .03 * t) * k), (-.28 * k, -.16 * k, (.06 + .03 * t) * k)], [.012 * k] * 2,
                 "#1c1c22", n=6, w=0)
    else:
        soft(r, (-.31 * k, -.13 * k, .06 * k), (.06 * k, .02 * k, .06 * k), "#ffffff", det=4, w=.008)
        soft(r, (-.32 * k, -.15 * k, .06 * k), (.03 * k, .01 * k, .03 * k), "#1c1c22", det=3, w=0)
    soft(r, (-.47 * k, -.04 * k, -.04 * k), (.04 * k, .03 * k, .03 * k), "#d46a7a", det=3, w=.006)  # mouth
    for x in (-.1, .05, .2):
        limb(r, [(x * k, -.15 * k, .12 * k), ((x + .05) * k, -.16 * k, .0), (x * k, -.15 * k, -.10 * k)], [.008 * k] * 3,
             "#7fb8d8", n=8, w=0)  # scales


PAINTS = ("#ff4fa0", "#3fb0ff", "#ffd83a", "#7fe04a", "#b06aff")


def paint():
    r = root()
    rnd = random.Random(4)
    for i, c in enumerate(PAINTS):  # paint balls of every colour stuck together
        a = i / len(PAINTS) * math.tau
        soft(r, (math.cos(a) * .18, -abs(math.sin(a)) * .05, math.sin(a) * .18), (.26, .26, .26),
             lambda p, c=c: mix(c, "#000000", step(.1, -.3, p.z) * .25), det=5, rough=.2, coat=.6)
        soft(r, (math.cos(a) * .2 - .06, -.24, math.sin(a) * .2 + .07), (.05, .01, .04), "#ffffff", det=3, w=0)
    for i, (x, z) in enumerate(((-.46, .18), (.44, -.12), (.1, .48))):  # flicks of paint coming off it
        soft(r, (x, -.1, z), (.06, .05, .06), PAINTS[i + 1], det=4)


def cupcake(par=None, k=1.0):
    r = par or root(turn=(0, .15, 0))
    def cup(n, p):
        z = p.z
        f = 1 - .25 * (-z / (.28 * k) + 1) / 2 if z < 0 else 1
        q = 8.0
        kk = ((n.x * n.x + n.y * n.y) ** (q / 2) + abs(n.z) ** q) ** (1 / q)
        b = p / kk
        f = 1 - .22 * (1 - (b.z / (.22 * k) + 1) / 2)
        return Vector((b.x * f, b.y * f, b.z))
    def stripes(p):
        a = math.atan2(p.y, p.x)
        return mix("#5cc0f2", "#2f7fcf", .5 + .5 * math.copysign(1, math.sin(a * 8)))
    soft(r, (0, 0, -.25 * k), (.34 * k, .34 * k, .22 * k), stripes, cup, det=6)  # the paper
    soft(r, (0, 0, .0), (.37 * k, .37 * k, .12 * k), "#c98a48", det=5)  # cake peeking out
    for z, s in ((.06, .36), (.18, .30), (.29, .21), (.38, .12)):  # the frosting swirl
        ring(r, (0, 0, z * k), s * k, s * k, .085 * k, lambda p: mix("#ffc0e0", "#ff8fc4", step(.0, -.08 * k, p.z - z * k)), n=40)
    soft(r, (0, 0, .46 * k), (.08 * k, .08 * k, .08 * k), "#d8233a", det=4)  # cherry
    limb(r, [(0, 0, .52 * k), (.03 * k, 0, .60 * k), (.07 * k, 0, .64 * k)], [.01 * k] * 3, "#5a7a2a", n=8, w=.006)


def honey():
    r = root(turn=(0, -.2, 0))
    def pot(n, p):
        return Vector((p.x * (1 - .18 * max(0, n.z) ** 2), p.y * (1 - .18 * max(0, n.z) ** 2), p.z))
    soft(r, (0, 0, -.08), (.42, .42, .40), lambda p: mix("#e8a04a", "#a8602a", step(.1, -.35, p.z)), pot, det=6)
    ring(r, (0, 0, .26), .27, .27, .06, "#a8602a", n=48)  # the lip
    soft(r, (0, 0, .30), (.25, .25, .06), lambda p: mix("#ffc23a", "#e08a10", step(.0, -.05, p.z)), det=5, rough=.15, coat=.8)
    for x, long in ((-.14, .14), (.06, .24), (.22, .10)):  # honey running down its side, lying on it
        for z, sz in ((.16, .10), (.16 - long, .07)):
            q = .42 ** 2 - x * x - (z + .08) ** 2
            soft(r, (x, -math.sqrt(max(q, 0)) - .01, z), (sz * .7, .04, sz), "#f0a020", det=4, rough=.15, coat=.8, w=.010)
        q = .42 ** 2 - x * x - (.16 - long / 2 + .08) ** 2
        soft(r, (x, -math.sqrt(max(q, 0)) - .01, .16 - long / 2), (.05, .04, long / 2 + .04), "#f0a020", det=4, rough=.15,
             coat=.8, w=.010)
    limb(r, [(.10, 0, .30), (.18, 0, .50), (.24, 0, .62)], [.035, .03, .03], "#c98a48", n=10)  # the dipper
    soft(r, (.25, 0, .66), (.07, .07, .09), "#c98a48", det=4)


def mushroom(par=None, k=1.0):
    r = par or root(turn=(0, .25, 0))
    soft(r, (0, 0, -.22 * k), (.17 * k, .17 * k, .26 * k), lambda p: mix("#fff6e6", "#e0d0b6", step(.0, -.3 * k, p.z)), det=5)
    def cap(n, p):
        return Vector((p.x, p.y, max(p.z, -.05 * k) + (.0 if p.z > 0 else -.02 * k)))
    soft(r, (0, 0, .08 * k), (.50 * k, .48 * k, .34 * k), lambda p: mix("#ee3a32", "#a81d1a", step(.2 * k, -.0, p.z - .08 * k)), cap,
         det=6)
    for x, y, z, s in ((-.22, -.35, .22, .07), (.12, -.40, .20, .06), (.30, -.25, .10, .05), (-.02, -.25, .36, .07),
                       (-.36, -.18, .08, .05), (.15, -.15, .38, .05)):
        soft(r, (x * k, y * k, z * k), (s * k, s * .5 * k, s * k), "#ffffff", det=4, w=.006)
    for x in (-.06, .06):  # it's a friendly one
        soft(r, (x * k, -.16 * k, -.18 * k), (.025 * k, .01 * k, .035 * k), "#1c1c22", det=3, w=0)


def popcorn():
    r = root(turn=(.15, .2, 0))
    def tub(n, p):  # a tub that opens out to the top
        q = 10.0
        k = ((n.x * n.x + n.y * n.y) ** (q / 2) + abs(n.z) ** q) ** (1 / q)
        b = p / k
        f = 1 - .25 * (1 - (b.z / .34 + 1) / 2)
        return Vector((b.x * f, b.y * f, b.z))
    soft(r, (0, 0, -.18), (.34, .34, .34), lambda p: "#e8342e" if math.sin(math.atan2(p.y, p.x) * 6) > 0 else "#fff6ea", tub, det=6)
    rnd = random.Random(12)
    for _ in range(16):  # heaped over the top
        a, d = rnd.uniform(0, math.tau), rnd.uniform(0, .30)
        kernel(r, rnd, (math.cos(a) * d, math.sin(a) * d, .18 + rnd.uniform(0, .16) * (1 - d * 2)), rnd.uniform(.11, .15))


def kernel(par, rnd, at, s):
    o = bone("pop", par, at)
    o.rotation_euler = (rnd.uniform(0, math.tau), rnd.uniform(0, math.tau), 0)
    def lump(n, p):
        return p * (1 + .25 * noise.noise(Vector(n) * 2.2 + Vector((at[0], at[2], 0)) * 9))
    soft(o, (0, 0, 0), (s, s * .9, s * .85), lambda p: mix("#fffbe8", "#f2d68a", step(.0, -s, p.z) * .7), lump, det=4, w=.01)
    soft(o, (s * .3, -s * .2, -s * .5), (s * .3, s * .3, s * .25), "#e0a840", det=3, w=.006)  # the hull


# Their splats

def splat_banana(seed):
    """The peel flat on the floor, mush in the middle."""
    r, rnd = splat_goo(seed, "#fbe9a6", "#fff6cc", "#e0c070", radius=.6, spikes=5, many=7, ndrips=2, spiky=.3)
    peel = bone("peel", r, (rnd.uniform(-.1, .1), -.16, -.05))
    peel.rotation_euler = (0, rnd.uniform(-.5, .5), 0)
    for a in (-2.5, -1.0, .9, 2.4):  # the peel's four flaps, flopped out, brown at the tips
        arm = [(math.sin(a) * d, -.02 * d, -math.cos(a) * d + .12 * d * d) for d in (0, .3, .6, .85)]
        limb(peel, arm, [.13, .17, .14, .05], lambda p: mix("#ffe25a", "#d89a22", step(.4, .8, p.length)), n=18, flat=.35)
        soft(peel, (arm[-1][0], arm[-1][1], arm[-1][2]), (.05, .03, .05), "#6a4520", det=3)
    soft(peel, (0, -.06, .05), (.17, .08, .17), lambda p: mix("#fff2b0", "#f0d070", step(.0, -.1, p.z)), det=5)  # the mush
    limb(peel, [(0, -.08, .12), (.05, -.08, .28), (.12, -.08, .36)], [.06, .05, .055], "#6f8a2a", n=8)


def splat_duck(seed):
    """A splash, and the duck sat in it seeing stars."""
    r, rnd = splat_goo(seed, "#7fd0f7", "#c4ecff", "#3a8fd8", radius=.7, spikes=8, many=12, ndrips=2, spiky=.55)
    d = bone("duck", r, (0, -.45, -.05))
    d.rotation_euler = (0, rnd.uniform(-.25, .25), rnd.uniform(-.5, .5))
    duck(d, .9, dazed=True)
    for i in range(4):  # stars round its head
        a = i / 4 * math.tau + rnd.random()
        star(r, (math.cos(a) * .42 - .1, -.8, .55 + math.sin(a) * .12), .07)


def star(par, at, s, c="#ffe25a"):
    pts = [(math.cos(i / 10 * math.tau - math.pi / 2) * s * (1 if i % 2 == 0 else .45),
            -math.sin(i / 10 * math.tau - math.pi / 2) * s * (1 if i % 2 == 0 else .45)) for i in range(10)]
    outline_shape(par, at, pts, s * .25, c, w=.008)


def splat_donut(seed):
    r, rnd = splat_goo(seed, "#ff9fcc", "#ffc8e2", "#e86aa8", radius=.75, spikes=6, many=9, ndrips=3, spiky=.35)
    for _ in range(30):
        a, d = rnd.uniform(0, math.tau), rnd.uniform(0, 1.1)
        s = bone("spr", r, (math.cos(a) * d, -.12, math.sin(a) * d))
        s.rotation_euler = (0, rnd.uniform(0, math.tau), 0)
        soft(s, (0, 0, 0), (.045, .012, .012), rnd.choice(("#ffffff", "#5cc0f2", "#ffe25a", "#8fe04a", "#b07ae8")), det=3, w=.004)
    for _ in range(4):  # bits of dough
        a, d = rnd.uniform(0, math.tau), rnd.uniform(.7, 1.1)
        soft(r, (math.cos(a) * d, -.16, math.sin(a) * d), (.12, .06, .09), lambda p: mix("#e8b06a", "#b8783a", step(.0, -.1, p.z)),
             det=4, w=.01)


def splat_pillow(seed):
    """Poof: feathers everywhere, nothing wet."""
    rnd = random.Random(seed)
    r = root()
    for _ in range(9):  # a soft dust puff
        a, d = rnd.uniform(0, math.tau), rnd.uniform(0, .35)
        soft(r, (math.cos(a) * d, .1, math.sin(a) * d), (.28, .05, .24), "#efeaff", det=4, w=0)
    for _ in range(26):
        a, d = rnd.uniform(0, math.tau), rnd.uniform(.1, 1.35)
        leaf(r, (math.cos(a) * d, -.1 - rnd.uniform(0, .1), math.sin(a) * d - .06), (0, rnd.uniform(0, math.tau), 0),
             (rnd.uniform(.05, .08), .01, rnd.uniform(.16, .28)), lambda p: mix("#ffffff", "#ddd4f2", step(.0, .2, p.z)),
             tip=.65, cup=.03)


def splat_glitter(seed):
    """A burst of sparkle: stars and glitter of every colour."""
    rnd = random.Random(seed)
    r = root()
    pts, arms = blob(rnd, .7, 12, .8)
    goo(r, pts, .015, lambda p: mix("#ffb3ec", "#c88aff", step(.0, -.7, p.z) * .6), w=0)
    for _ in range(140):
        a, d = rnd.uniform(0, math.tau), rnd.uniform(0, 1.5) ** 1.2
        c = rnd.choice(("#ffffff", "#ffe25a", "#7ff0ff", "#ff6fcf", "#b07ae8", "#8fe04a"))
        s = rnd.uniform(.012, .032)
        soft(r, (math.cos(a) * d, -.08, math.sin(a) * d), (s, s * .5, s), c, det=2, w=0, emit=.8)
    for _ in range(8):
        a, d = rnd.uniform(0, math.tau), rnd.uniform(.4, 1.3)
        star(r, (math.cos(a) * d, -.12, math.sin(a) * d), rnd.uniform(.06, .11),
             rnd.choice(("#ffe25a", "#7ff0ff", "#ff6fcf")))


def splat_spaghetti(seed):
    r, rnd = splat_goo(seed, "#e0402a", "#f0684a", "#9a2014", radius=.8, spikes=6, many=11, ndrips=4, spiky=.35)
    noodles(r, rnd, 11, .55)
    soft(r, (rnd.uniform(-.2, .2), -.22, rnd.uniform(-.1, .2)), (.17, .15, .16),
         lambda p: mix("#8a4a2a", "#5a2e18", step(.0, -.12, p.z)), det=5)  # the meatball, stuck
    for _ in range(4):
        a, d = rnd.uniform(0, math.tau), rnd.uniform(.3, .8)
        leaf(r, (math.cos(a) * d, -.16, math.sin(a) * d), (math.pi / 2, 0, rnd.uniform(0, math.tau)), (.04, .01, .09), "#3f9a3a",
             tip=.6)


def splat_fish(seed):
    """Slap: a wet splash and the fish flopped across it."""
    r, rnd = splat_goo(seed, "#8fd8f7", "#c8f0ff", "#4a9ad8", radius=.75, spikes=9, many=14, ndrips=3, spiky=.55)
    f = bone("fish", r, (0, -.35, 0))
    f.rotation_euler = (-math.pi / 2, rnd.uniform(-.5, .5), 0)
    f2 = bone("fish2", f, (0, 0, 0))
    f2.rotation_euler = (math.pi / 2, 0, 0)
    fish(f2, 1.05, flop=True)


def splat_paint(seed):
    """Every colour at once, layered."""
    rnd = random.Random(seed)
    r = root()
    for i, c in enumerate(PAINTS):
        o = bone("p", r, (rnd.uniform(-.35, .35), -.02 - i * .035, rnd.uniform(-.3, .3)))
        rad = rnd.uniform(.42, .6)
        pts, arms = blob(rnd, rad, 5, .5)
        goo(o, pts, .025, c)
        drops(o, rnd, rad, arms, c, 4)
        if i % 2 == 0:
            drips(o, rnd, rad, c, 2)
    shine(r, rnd, .8)


def splat_cupcake(seed):
    r, rnd = splat_goo(seed, "#ffb0d6", "#ffd2e8", "#e86aa8", radius=.8, spikes=6, many=9, ndrips=3, spiky=.3)
    paper = bone("paper", r, (rnd.choice((-.55, .55)), -.3, -.55))
    paper.rotation_euler = (0, rnd.uniform(-.7, .7), 0)
    outline_shape(paper, (0, 0, 0), [(-.30, .16), (.30, .16), (.22, -.16), (-.22, -.16)], .04,
                  lambda p: mix("#5cc0f2", "#2f7fcf", .5 + .5 * math.copysign(1, math.sin(p.x * 40))), w=.010)  # the wrapper
    for _ in range(9):
        a, d = rnd.uniform(0, math.tau), rnd.uniform(.5, 1.15)
        soft(r, (math.cos(a) * d, -.16, math.sin(a) * d), (.08, .04, .06), "#c98a48", det=3, w=.008)
    soft(r, (.25, -.22, .3), (.08, .08, .08), "#d8233a", det=4)


def splat_honey(seed):
    """Sticky: a thick amber puddle, long slow drips, a bee checking it out."""
    r, rnd = splat_goo(seed, "#f5a81e", "#ffd060", "#c06a10", radius=.85, spikes=5, many=7, ndrips=7, spiky=.3)
    for _ in range(3):  # pot shards
        a, d = rnd.uniform(0, math.tau), rnd.uniform(.85, 1.25)
        s = bone("shard", r, (math.cos(a) * d, -.18, math.sin(a) * d))
        s.rotation_euler = (0, rnd.uniform(0, math.tau), 0)
        pts = [(math.cos(k / 5 * math.tau) * rnd.uniform(.08, .16), math.sin(k / 5 * math.tau) * rnd.uniform(.06, .13)) for k in range(5)]
        outline_shape(s, (0, 0, 0), pts, .04, "#c98a48", w=.010)
    b = bone("bee", r, (.55, -.5, .60))
    soft(b, (0, 0, 0), (.20, .15, .15), lambda p: "#1c1c22" if math.sin(p.x * 32) > .35 else "#ffd23a", det=5)
    soft(b, (-.22, -.02, .02), (.10, .10, .10), "#1c1c22", det=4)
    soft(b, (-.26, -.10, .05), (.025, .01, .03), "#ffffff", det=3, w=0)
    for s in (-1, 1):
        leaf(b, (s * .04, .02, .12), (0, s * .5, 0), (.07, .012, .16), "#e6f6ff", tip=.3)


def splat_mushroom(seed):
    """Puff of spores, the cap broken in two."""
    r, rnd = splat_goo(seed, "#e8d8ff", "#f6f0ff", "#b8a0e8", radius=.65, spikes=10, many=16, ndrips=0, spiky=.7)
    for i, side in enumerate((-1, 1)):
        o = bone("cap", r, (side * .28, -.25, -.05 + i * .1))
        o.rotation_euler = (0, side * .6, 0)
        pts = [(math.cos(a) * .32, math.sin(a) * .22) for a in [j / 12 * math.pi for j in range(13)]]
        outline_shape(o, (0, 0, 0), [(x * side if side > 0 else x, z) for x, z in pts], .07, "#e8382e", w=.012)
        for x, z in ((-.12, .1), (.1, .14), (.0, .04)):
            soft(o, (x, -.07, z), (.04, .01, .04), "#ffffff", det=3, w=0)
    for _ in range(14):
        a, d = rnd.uniform(0, math.tau), rnd.uniform(.3, 1.3)
        soft(r, (math.cos(a) * d, -.2, math.sin(a) * d), (.02, .01, .02), "#fff8c0", det=3, w=0, emit=.4)


def splat_popcorn(seed):
    """Popcorn bouncing everywhere, a smear of butter."""
    r, rnd = splat_goo(seed, "#ffe8a0", "#fff2c8", "#e8c060", radius=.45, spikes=4, many=3, ndrips=0, spiky=.25)
    for _ in range(18):
        a, d = rnd.uniform(0, math.tau), rnd.uniform(.0, 1.3)
        kernel(r, rnd, (math.cos(a) * d, -.15, math.sin(a) * d), rnd.uniform(.10, .15))


ITEMS = {"acorn": acorn, "berry": berry, "pinecone": pinecone, "leaves": leaves, "mud": mud, "tomato": tomato, "egg": egg,
         "snowball": snowball, "pie": pie, "balloon": balloon, "slime": slime,
         "banana": banana, "duck": duck, "donut": donut, "pillow": pillow, "glitter": glitter, "spaghetti": spaghetti,
         "fish": fish, "paint": paint, "cupcake": cupcake, "honey": honey, "mushroom": mushroom, "popcorn": popcorn}
SPLATS = {"acorn": splat_acorn, "berry": splat_berry, "pinecone": splat_pinecone, "leaves": splat_leaves, "mud": splat_mud,
          "tomato": splat_tomato, "egg": splat_egg, "snowball": splat_snowball, "pie": splat_pie,
          "balloon": splat_balloon, "slime": splat_slime, **{n: globals()[f"splat_{n}"] for n in (
              "banana", "duck", "donut", "pillow", "glitter", "spaghetti", "fish", "paint", "cupcake", "honey", "mushroom",
              "popcorn")}}

for name, make in ITEMS.items():
    if WANT and name not in WANT:
        continue
    scene(512, 1.9)
    make()
    shoot(f"{OUT}/{name}.png")
    for n in range(3):
        scene(768, 3.4, front=True)
        SPLATS[name](11 + n * 7)
        shoot(f"{OUT}/{name}-splat-{n}.png")
    print(name, "done", flush=True)
