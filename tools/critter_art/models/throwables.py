"""Acorn Toss's throwables and their splats finished like the real things (finish.py: real materials and soft lights, no ink line).

    python throwables.py <out dir> [name ...]

<item>.png (the thing flying, 512 px) and <item>-splat-<n>.png (where it hit, 3 of each, 768 px)."""
import math, os, random, sys
from kit import *
from parts import soft, limb, outline_shape, inked
from forms import leaf, ring
from finish import look, base, scene, turned, blade, sweep
import parts as _parts

OUT = sys.argv[1] if len(sys.argv) > 1 else "/tmp/thr/out"
WANT = sys.argv[2:]
os.makedirs(OUT, exist_ok=True)


def root(name="root", turn=(0, 0, 0)):
    r = bone(name)
    r.rotation_euler = turn
    return r


def _fbm(v, f=2.0, oct=4):
    s, a = 0.0, 1.0
    for _ in range(oct):
        s += a * noise.noise(v * f); f, a = f * 2.1, a * .5
    return s


# The throwables -------------------------------------------------------------------------------------------------

def _leafpaint(lo, hi, vein, long, spots=0.0, seed=0.0):
    """A leaf's colour: paler veins off a midrib, blotches, a little brown at the edges."""
    def c(p):
        t = p.z / long
        base = mix(lo, hi, .5 + .5 * noise.noise(Vector((p.x * 9 + seed, p.z * 6, seed))))
        side = abs(((t * 7 - abs(p.x) / long * 9) % 1) - .5)
        v = max(step(.012, .004, abs(p.x)), step(.06, .02, side) * step(.0, .03, abs(p.x)) * .4)
        if spots:
            base = mix(base, "#6b3a1c", spots * step(.25, .6, noise.noise(Vector((p.x * 14, p.z * 14, seed + 3)))))
        return mix(base, vein, v * .8)
    return c


def _oak(t, u):  # round lobes along the edge
    return .24 * math.sin(t * 21) * math.sin(math.pi * t) ** .5


def _teeth(t, u):
    return .10 * math.sin(t * 60)


def acorn():
    r = root(turn=(0, .32, 0))
    def nut(p):
        a = math.atan2(p.y, p.x)
        streak = .5 + .5 * noise.noise(Vector((math.cos(a) * 7, math.sin(a) * 7, p.z * .8)))
        c = mix("#a8672a", "#c98a3c", streak)
        c = mix(c, "#e2bd7a", step(-.50, -.66, p.z))  # pale at the point
        return mix(c, "#d9b070", step(.12, .22, p.z))  # and where the cup sat
    look(rough=.24, spec=.55, sss=.08, coat=.45, bump=.05, grain=30)
    turned(r, (0, 0, 0), [(0, -.70), (.012, -.69), (.03, -.655), (.14, -.56), (.30, -.36), (.40, -.10), (.42, .10), (.38, .28), (.24, .40), (0, .44)],
           nut, seg=128, rows=96)
    def scales(a, t, rad, z):  # overlapping scales, in a spiral
        u, v = a * 13 / math.tau, t * 15
        cell = max(abs((u + v) % 1 - .5), abs((u - v) % 1 - .5))
        h = step(.5, .30, cell) * step(.02, .12, t) * step(1.0, .9, t)
        return rad + .022 * h * (.4 + .6 * min(1, rad / .3)), z + .012 * h
    def cupc(p):
        a, t = math.atan2(p.y, p.x), (p.z - .12) / .5
        u, v = a * 13 / math.tau, max(0, min(1, t)) * 15
        cell = max(abs((u + v) % 1 - .5), abs((u - v) % 1 - .5))
        return mix("#5a371a", mix("#8a5a2c", "#a57238", .5 + .5 * noise.noise(Vector(p) * 12)), step(.5, .34, cell))
    look(rough=.85, spec=.2, sss=.05, bump=.5, grain=120)
    turned(r, (0, 0, 0), [(.30, .10), (.44, .10), (.49, .16), (.50, .24), (.46, .36), (.36, .47), (.20, .555), (.06, .585), (0, .59)],
           cupc, seg=208, rows=120, push=scales)
    look(rough=.8, spec=.2, bump=.6, grain=90)
    limb(r, [(0, 0, .56), (.01, 0, .66), (.05, 0, .74), (.11, 0, .78)], [.05, .04, .038, .045],
         lambda p: mix("#6a4420", "#4f3015", .5 + .5 * noise.noise(Vector(p) * 30)), n=30, seg=20)


def berry():
    """Three ripe berries on their stalks, two leaves."""
    r = root()
    spots = ((-.26, .05, -.14, .30), (.25, .02, -.18, .29), (0, -.12, .14, .31))
    join = Vector((.03, 0, .52))
    for i, (x, y, z, rad) in enumerate(spots):
        b = bone(f"b{i}", r, (x, y, z))
        tilt = Vector((x, y, 0)) * .5
        def skin(p, rad=rad, i=i):
            v = Vector(p)
            c = mix("#c21f3a", "#8e1230", .5 + .5 * noise.noise(v * 5 + Vector((i * 3, 0, 0))))
            return mix(c, "#5e0c22", step(.75, 1.0, -v.z / rad) * .6)
        def round_(n, p, rad=rad):  # a dimple where the stalk goes in, a little flat underneath
            d = math.hypot(n.x, n.y)
            return Vector((p.x, p.y, p.z - rad * .16 * math.exp(-(d / .28) ** 2) * (1 if n.z > 0 else .5 * -1)))
        look(rough=.16, spec=.6, sss=.35, coat=.5)
        soft(b, (0, 0, 0), (rad, rad, rad * .96), skin, round_, det=7)
        look(rough=.7, spec=.2)
        for k in range(5):  # the dry star underneath
            a = k / 5 * math.tau
            soft(b, (math.cos(a) * .028, math.sin(a) * .028, -rad * .80), (.022, .012, .012), "#3a1a12", det=3)
        top = Vector((x, y, z + rad * .82))
        mid = (top + join) / 2 + Vector((x * .25, y * .2, .06))
        look(rough=.5, spec=.3, sss=.2)
        limb(r, [tuple(top), tuple(top + Vector((0, 0, .08))), tuple(mid), tuple(join)], [.016, .014, .013, .016],
             lambda p: mix("#6f8a2a", "#8a6a2a", step(.3, .55, p.z)), n=30, seg=12)
    look(rough=.6, spec=.2, bump=.5, grain=60)
    limb(r, [tuple(join), (.05, 0, .60), (.10, .01, .66)], [.018, .02, .024], "#6b4a24", n=12, seg=12)
    for rot, at, long in (((.25, 1.0, .1), (.04, 0, .56), .46), ((.3, -.75, -.2), (.03, 0, .56), .40)):
        look(rough=.42, spec=.4, sss=.35, bump=.15, grain=40)
        blade(r, at, rot, long, .15, _leafpaint("#2f7a2a", "#4f9c3c", "#9fd070", long), edge=_teeth, cup=.9, curl=.25, fold=.05)


def pinecone(r=None, k=1.0):
    r = r or root(turn=(0, .5, 0))
    look(rough=.9, spec=.1)
    soft(r, (0, 0, 0), (.20 * k, .20 * k, .52 * k), "#3d2411", det=5)
    N = 96
    for i in range(N):  # woody scales in a spiral, opening out, smaller to the tip
        t = i / (N - 1)
        z = (-.50 + t * 1.02) * k
        width = (.30 * math.sin(math.pi * (.10 + .80 * t)) ** .8 + .03) * k
        a = i * 2.39996
        s = bone(f"s{i}", r, (math.sin(a) * width * .62, -math.cos(a) * width * .62, z))
        s.rotation_euler = Euler((-.75 - .5 * t, 0, a), "XYZ")
        size = (.105 + .05 * math.sin(math.pi * t)) * k
        def wedge(n, p, size=size):  # thin where it grows from, thick and blunt at the lip, a little knob on it
            out = max(0, -n.y)
            return Vector((p.x * (.5 + .75 * out), p.y, p.z * (.35 + .5 * out) + .12 * size * out * out))
        def wood(p, size=size, i=i):
            v = Vector(p)
            c = mix("#4f2f16", "#6e4424", .5 + .5 * noise.noise(v * 22 + Vector((i, 0, 0))))
            return mix(c, "#96683a", step(size * 2.0, size * 2.4, -p.y))  # the paler lip
        look(rough=.78, spec=.25, bump=.6, grain=80)
        soft(s, (0, -size * .8, 0), (size, size * 1.6, size * .26), wood, wedge, det=5)
    look(rough=.8, spec=.2, bump=.6, grain=80)
    limb(r, [(0, 0, -.52 * k), (0, 0, -.62 * k), (.03 * k, 0, -.70 * k)], [.05 * k, .04 * k, .035 * k], "#4a2d15", n=10, seg=14)


def leaves():
    """A heap of autumn leaves, oak and beech, a little curled as they dry."""
    r = root(turn=(.8, 0, 0))
    cols = (("#c9601c", "#e8922c", "#f4c060"), ("#a8321a", "#cf5626", "#f0a050"), ("#c99a1e", "#e8c23c", "#fbe38a"),
            ("#7a4a22", "#a36a30", "#d6a565"), ("#b8481c", "#e07830", "#f6c070"), ("#8a8a22", "#c4a82c", "#f0de80"))
    rnd = random.Random(7)
    for i in range(22):
        a = i * 2.39996
        d = .47 * math.sqrt((21 - i + .5) / 22)  # the outside ones first, the top ones last
        head = a + math.pi / 2 + rnd.uniform(-1.0, 1.0)
        long = rnd.uniform(.36, .50)
        cx, cy, cz = math.cos(a) * d, math.sin(a) * d, -.08 + .26 * (1 - d / .47) + i * .004
        at = (cx - math.cos(head) * long / 2, cy - math.sin(head) * long / 2, cz)
        lo, hi, vein = cols[i % len(cols)]
        oak = i % 3 != 1
        rot = (math.pi / 2 + rnd.uniform(-.22, .10), rnd.uniform(-.3, .3), head - math.pi / 2)
        look(rough=.62, spec=.25, sss=.4, bump=.25, grain=50)
        o = blade(r, at, rot, long, (lambda t: .17 * math.sin(math.pi * min(1, t * 1.03)) ** .6 * (1 - .2 * t)) if oak else .15,
                  _leafpaint(lo, hi, vein, long, spots=.5, seed=i * 1.7), edge=_oak if oak else _teeth,
                  cup=rnd.uniform(.2, .7), curl=rnd.uniform(-.06, .15), fold=.05, twist=rnd.uniform(-.2, .2), nu=56, nv=20)
        look(rough=.7, spec=.2)
        limb(o, [(0, .004, .02), (0, .008, -.05), (rnd.uniform(-.02, .02), .01, -.11)], [.008, .007, .009], "#6b4225", n=8, seg=8)


def mud():
    """A wet clod of mud: lumpy, cracked where it's drier, pebbles and grass pressed in, a slow drip under it."""
    r = root(turn=(0, .25, 0))
    def lump(n, p):
        v = Vector(n)
        k = 1 + .12 * _fbm(v + Vector((3, 1, 7)), 1.5, 5) + .035 * abs(noise.noise(v * 7)) - .05 * max(0, -n.z) ** 2
        sag = math.exp(-((n.x - .15) ** 2 + (n.y + .2) ** 2) / .09) * max(0, -n.z) ** 3
        return p * k + Vector((0, 0, -.16 * sag))
    def earth(p):
        v = Vector(p)
        t = .5 + .5 * noise.noise(v * 3.2 + Vector((9, 2, 1)))
        return mix(mix("#4a2c16", "#6e4828", t), "#2a170a", step(.1, -.45, p.z) * .7 + .25 * step(.55, .8, .5 + .5 * noise.noise(v * 9)))
    look(rough=.5, spec=.5, sss=.03, bump=.6, grain=55, wet=1, coat=.15)
    soft(r, (0, 0, 0), (.47, .45, .43), earth, lump, det=7)
    rnd = random.Random(12)
    for i in range(7):  # pebbles, half sunk in
        a, b = rnd.uniform(0, math.tau), rnd.uniform(-.5, .8)
        d = Vector((math.cos(a) * math.cos(b), math.sin(a) * math.cos(b), math.sin(b)))
        if d.y > .1:
            continue
        s = rnd.uniform(.03, .055)
        g = rnd.choice(("#8d877b", "#a69c8a", "#6f6a62"))
        look(rough=.5, spec=.4, sss=0, bump=.2, grain=90)
        soft(r, tuple(d * (.43 + .12 * _fbm(d + Vector((3, 1, 7)), 1.5, 5) * .47)), (s * 1.25, s, s * .8), g,
             lambda n, p, o=rnd.random() * 9: p * (1 + .15 * noise.noise(Vector(n) * 2 + Vector((o, 0, 0)))), det=5)
    for i in range(6):  # blades of grass caught in it
        a = -1.9 + i * .33 + rnd.uniform(-.1, .1)
        d = Vector((math.cos(a) * .7, -.35, .62)).normalized()
        o = bone("grass", r, tuple(d * .41))
        o.rotation_euler = (rnd.uniform(-.6, -.1), rnd.uniform(-.9, .9), rnd.uniform(-.5, .5))
        long = rnd.uniform(.14, .26)
        look(rough=.5, spec=.3, sss=.3)
        limb(o, [(0, 0, -.03), (0, -.01, long * .5), (rnd.uniform(-.07, .07), -.05, long)], [.020, .015, .003],
             lambda p: mix("#3f8a2a", "#86c64e", step(.0, .2, p.z)), n=20, seg=12, flat=.22)
    look(rough=.3, spec=.5, sss=.05, coat=.3)  # the drip, wet
    soft(r, (.07, -.11, -.50), (.065, .06, .09), "#3d2412",
         lambda n, p: Vector((p.x * (1 - .5 * max(0, n.z)), p.y * (1 - .5 * max(0, n.z)), p.z)), det=5)


def tomato():
    r = root(turn=(.35, .2, 0))
    def body(n, p):  # soft shoulders, a dip where the stalk sits, a little flat underneath
        a = math.atan2(n.y, n.x)
        d = math.hypot(n.x, n.y)
        k = 1 + .035 * math.cos(a * 5 + .4) * (1 - abs(n.z)) ** .5 * (1 if n.z > -.2 else .4)
        dip = .13 * math.exp(-(d / .30) ** 2) if n.z > 0 else .04 * math.exp(-(d / .25) ** 2) * -1
        return Vector((p.x * k, p.y * k, p.z * (.84 if p.z > 0 else .90) - dip))
    def skin(p):
        v = Vector(p)
        c = mix("#d62a18", "#b81a12", .5 + .5 * noise.noise(v * 4))
        return mix(c, "#e8571e", step(.22, .38, p.z) * (.4 + .4 * noise.noise(v * 6)))  # a little orange at the shoulders
    look(rough=.14, spec=.6, sss=.4, coat=.5)
    soft(r, (0, 0, 0), (.47, .47, .43), skin, body, det=7)
    green = lambda p: mix("#2f6a22", "#5a9a34", .5 + .5 * noise.noise(Vector(p) * 20))
    for i in range(5):  # the calyx: five thin sepals, curling up at the ends
        a = i / 5 * math.tau + .3
        look(rough=.5, spec=.3, sss=.3, bump=.3, grain=70)
        blade(r, (math.cos(a) * .02, math.sin(a) * .02, .262), (math.pi / 2 - .30, 0, a - math.pi / 2), .25,
              lambda t: .042 * (1 - t) ** .6 * (.4 + t * 3 if t < .2 else 1), green, cup=.8, curl=-.5 - .1 * (i % 2), fold=.0, nu=24, nv=8)
    look(rough=.6, spec=.3, bump=.5, grain=70)
    limb(r, [(0, 0, .25), (.005, 0, .33), (.03, 0, .40), (.035, 0, .43)], [.034, .026, .024, .03], green, n=20, seg=14)


def egg():
    r = root(turn=(0, -.35, 0))
    def shell(p):
        v = Vector(p)
        c = mix("#d8a474", "#c9905e", .5 + .5 * noise.noise(v * 3))
        return mix(c, "#9a6a44", step(.55, .75, .5 + .5 * noise.noise(v * 38)) * .6)  # speckles
    look(rough=.5, spec=.35, sss=.25, bump=.12, grain=260)
    turned(r, (0, 0, 0), [(0, -.46), (.10, -.45), (.24, -.36), (.345, -.16), (.36, .02), (.31, .22), (.20, .39), (.08, .48), (0, .495)],
           shell, seg=128, rows=96)


def snowball():
    r = root()
    def lump(n, p):
        v = Vector(n)
        return p * (1 + .06 * _fbm(v + Vector((1, 5, 2)), 2.2, 5) + .02 * abs(noise.noise(v * 14)))
    def snow(p):
        v = Vector(p)
        return mix("#ffffff", "#cfe2f6", step(.45, .75, .5 + .5 * noise.noise(v * 7)) * .6 + .25 * step(.1, -.45, p.z))
    look(rough=.85, spec=.5, sss=1.0, bump=1.0, grain=130)
    soft(r, (0, 0, 0), (.46, .45, .45), snow, lump, det=7)
    rnd = random.Random(9)
    for _ in range(26):  # loose crumbs of snow on it and coming off
        a, b = rnd.uniform(0, math.tau), rnd.uniform(-1.2, 1.2)
        d = Vector((math.cos(a) * math.cos(b), math.sin(a) * math.cos(b), math.sin(b)))
        s = rnd.uniform(.012, .035)
        look(rough=.85, spec=.5, sss=1.0, bump=.8, grain=160)
        soft(r, tuple(d * rnd.choice((.46, .47, .47, .56))), (s, s * .8, s * .9), "#ffffff",
             lambda n, p, o=rnd.random() * 9: p * (1 + .25 * noise.noise(Vector(n) * 2 + Vector((o, 0, 0)))), det=4)


def _piped(par, at, rad, high, c, points=8, turn=1.2):
    """A star of whipped cream or icing, as it leaves the piping bag: fluted, twisting to a soft point."""
    return turned(par, at, [(rad * .2, 0), (rad, high * .06), (rad * .92, high * .3), (rad * .6, high * .62), (rad * .22, high * .88), (0, high)], c,
                  seg=96, rows=40, push=lambda a, t, r, z: (r * (1 + .09 * math.cos(points * (a + turn * t))), z))


def _cherry(par, at, s):
    look(rough=.12, spec=.6, sss=.35, coat=.6)
    soft(par, at, (s, s, s * .95), lambda p: mix("#b3122a", "#7e0c20", .5 + .5 * noise.noise(Vector(p) * 9)),
         lambda n, p: Vector((p.x, p.y, p.z - s * .2 * math.exp(-(math.hypot(n.x, n.y) / .3) ** 2) * (1 if n.z > 0 else 0))), det=6)
    look(rough=.5, spec=.3)
    limb(par, [(at[0], at[1], at[2] + s * .7), (at[0] + s * .3, at[1], at[2] + s * 1.9), (at[0] + s * .9, at[1], at[2] + s * 2.7)],
         [s * .09, s * .08, s * .11], "#6f7a2a", n=16, seg=10)


def pie():
    """A cream pie in its foil tin: a crimped golden crust, cream piped in stars, a cherry."""
    r = root(turn=(.95, 0, 0))  # tipped toward us, cream side showing
    look(rough=.3, spec=.9, sss=0, bump=.15, grain=18)
    turned(r, (0, 0, 0), [(0, -.17), (.36, -.17), (.38, -.16), (.50, -.03), (.53, -.03), (.53, -.045), (.50, -.05)], "#c9ccd2", seg=180, rows=48,
           push=lambda a, t, rad, z: (rad * (1 + .012 * math.sin(a * 36) * min(1, t * 3)), z))
    def crust(p):
        v = Vector(p)
        return mix(mix("#d9a45a", "#b9793a", .5 + .5 * noise.noise(v * 9)), "#8f5424", step(.55, .8, .5 + .5 * noise.noise(v * 5 + Vector((4, 0, 0)))) * .7)
    look(rough=.75, spec=.2, sss=.2, bump=.7, grain=90)
    turned(r, (0, 0, 0), [(.40, -.04), (.46, -.02), (.50, .01), (.505, .04), (.47, .065), (.42, .05), (.40, .02)], crust, seg=200, rows=40,
           push=lambda a, t, rad, z: (rad * (1 + .028 * math.sin(a * 22) * math.sin(math.pi * t)), z + .012 * math.sin(a * 22) * math.sin(math.pi * t)))
    cream = lambda p: mix("#fff8e6", "#f6e9cf", .5 + .5 * noise.noise(Vector(p) * 6))
    look(rough=.55, spec=.3, sss=.9)
    turned(r, (0, 0, 0), [(0, .0), (.43, .0), (.44, .03), (.40, .07), (.2, .09), (0, .095)], cream, seg=96, rows=32,
           push=lambda a, t, rad, z: (rad, z + .008 * math.sin(a * 5 + rad * 20)))
    for i in range(10):  # stars round the edge
        a = i / 10 * math.tau
        look(rough=.55, spec=.3, sss=.9)
        _piped(r, (math.cos(a) * .32, math.sin(a) * .32, .055), .105, .15, cream, turn=1.3)
    for i in range(5):
        a = i / 5 * math.tau + .3
        look(rough=.55, spec=.3, sss=.9)
        _piped(r, (math.cos(a) * .15, math.sin(a) * .15, .08), .10, .15, cream, turn=1.3)
    look(rough=.55, spec=.3, sss=.9)
    _piped(r, (0, 0, .09), .15, .22, cream, points=7, turn=1.6)
    _cherry(r, (0, 0, .30), .075)


def balloon():
    """A water balloon: thin rubber sagging with the water in it, knotted, wet."""
    r = root(turn=(0, .5, 0))
    def bag(n, p):  # heavy at the bottom, drawn up to the neck
        up = max(0, n.z)
        pull = 1 - .62 * up ** 2.4
        sag = 1 + .10 * max(0, -n.z) ** 1.5
        wob = 1 + .025 * noise.noise(Vector(n) * 2.2)
        return Vector((p.x * pull * sag * wob, p.y * pull * sag * wob, p.z * (1.12 if n.z > 0 else .92)))
    rubber = lambda p: mix("#2f9df0", "#1c6fd0", step(.30, -.40, p.z) * .6 + .2 * noise.noise(Vector(p) * 3))
    look(rough=.1, spec=.7, sss=.6, coat=.7)
    soft(r, (0, 0, -.06), (.43, .43, .46), rubber, bag, det=7)
    look(rough=.3, spec=.5, sss=.4)
    turned(r, (0, 0, 0), [(.035, .44), (.05, .46), (.055, .49), (.04, .515), (.03, .53), (.045, .55), (.075, .585), (.085, .60), (.075, .615), (.05, .61), (.03, .59)],
           "#1c6fd0", seg=48, rows=48, push=lambda a, t, rad, z: (rad * (1 + .12 * math.sin(a * 9) * step(.5, .9, t)), z))
    rnd = random.Random(4)
    for _ in range(22):  # beads of water on it
        a, b = rnd.uniform(0, math.tau), rnd.uniform(-1.1, .7)
        n = Vector((math.cos(a) * math.cos(b), math.sin(a) * math.cos(b), math.sin(b)))
        if n.y > .25:
            continue
        s = rnd.uniform(.012, .03)
        look(rough=.03, spec=1, sss=.9, coat=1)
        soft(r, tuple(bag(n, Vector((n.x * .43, n.y * .43, n.z * .46))) * 1.005 + Vector((0, 0, -.06))), (s, s, s * 1.3), "#d8f0ff", det=4)
    for x, z, s in ((-.50, -.30, .035), (.47, -.12, .028), (.18, -.66, .04)):  # and a few flying off
        look(rough=.03, spec=1, sss=.9, coat=1)
        soft(r, (x, -.1, z), (s, s, s * 1.4), "#bfe6ff", lambda n, p: Vector((p.x * (1 - .5 * max(0, n.z)), p.y * (1 - .5 * max(0, n.z)), p.z)), det=4)


def slime():
    """A handful of slime: wet, see-through green, stretching into strings as it falls."""
    r = root()
    strings = [(-2.3, .55, .16), (-1.45, .95, .13), (-.6, .65, .15), (.5, .5, .2), (1.8, .8, .2), (2.8, .6, .2)]
    def goo(n, p):
        v = Vector(n)
        k = 1 + .13 * _fbm(v + Vector((2, 7, 1)), 1.3, 3)
        q = Vector((p.x * k, p.y * k, p.z * k * (.80 if n.z > 0 else 1.0)))
        a = math.atan2(n.y, n.x)
        down = max(0, -n.z)
        pull = 0.0
        for c, long, w in strings:  # each string: a neck of goo drawn down from underneath
            d = math.atan2(math.sin(a - c), math.cos(a - c))
            pull = max(pull, long * math.exp(-(d / w) ** 2) * math.exp(-((math.hypot(n.x, n.y) - .55) / .22) ** 2) * down ** .5)
        return q + Vector((0, 0, -pull * .75))
    green = lambda p: mix("#7be02a", "#2f9a12", step(.2, -.5, p.z) * .7 + .25 * noise.noise(Vector(p) * 4))
    look(rough=.06, spec=.8, sss=1.0, coat=1.0)
    soft(r, (0, 0, .14), (.47, .45, .38), green, goo, det=7)
    rnd = random.Random(8)
    for _ in range(12):  # bubbles in it
        a, b = rnd.uniform(0, math.tau), rnd.uniform(-.2, 1.2)
        n = Vector((math.cos(a) * math.cos(b), math.sin(a) * math.cos(b), math.sin(b)))
        if n.y > .2:
            continue
        s = rnd.uniform(.015, .04)
        look(rough=.05, spec=1, sss=1, coat=1)
        soft(r, (n.x * .44, n.y * .42, n.z * .28 + .14), (s, s, s), "#c8f88a", det=4)
    for x, z, s in ((-.42, -.52, .04), (.36, -.62, .05), (.05, -.80, .035)):  # drops let go
        look(rough=.06, spec=.8, sss=1.0, coat=1.0)
        soft(r, (x, -.12, z), (s, s, s * 1.5), "#4fb81c", lambda n, p: Vector((p.x * (1 - .55 * max(0, n.z)), p.y * (1 - .55 * max(0, n.z)), p.z)), det=4)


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


WET = dict(rough=.10, spec=.6, sss=.35, coat=.6)
DUST = dict(rough=.95, spec=.05, sss=.2, bump=.6, grain=120)
CREAM = dict(rough=.5, spec=.3, sss=.8)
SNOW = dict(rough=.85, spec=.5, sss=1.0, bump=.9, grain=140)


def goo(par, pts, thick, c, at=(0, 0, 0), w=.018):
    """A splash seen from the front: liquid lying on the glass, a fat bead round its edge, thinner and rippled inside."""
    n, rings = len(pts), 26
    paint = _parts._paint(c)
    vs, fs = [Vector((0, -thick * 1.6, 0)) + Vector(at)], []
    for k in range(1, rings + 1):
        rho = (k / rings) ** .75
        bead = math.exp(-((rho - .90) / .09) ** 2)
        for i, (x, z) in enumerate(pts):
            h = thick * (1.6 + 1.5 * bead + .35 * noise.noise(Vector((x * rho * 4, z * rho * 4, thick * 50)))) * max(0.0, 1 - rho ** 10) ** .5
            vs.append(Vector((x * rho, -h, z * rho)) + Vector(at))
    for i in range(n):
        fs.append([0, 1 + (i + 1) % n, 1 + i])
    for k in range(rings - 1):
        for i in range(n):
            a, b = 1 + k * n + i, 1 + k * n + (i + 1) % n
            fs.append([a, b, b + n, a + n])
    return mesh("goo", par, vs, fs, _parts.mat("goo", attr=True), tint=lambda p, nn: paint(p))


def drops(par, rnd, radius, arms, c, many=9):
    for at, long, _w in arms:  # a drop at the end of each arm
        d = radius * (1.25 + long * 1.1)
        r = radius * rnd.uniform(.08, .14)
        soft(par, (math.cos(at) * d, -.02, math.sin(at) * d), (r, r * .5, r), c, det=5)
    for _ in range(many):
        a = rnd.uniform(0, math.tau)
        d = radius * rnd.uniform(1.3, 2.0)
        r = radius * rnd.uniform(.03, .08)
        soft(par, (math.cos(a) * d, -.02, math.sin(a) * d), (r * rnd.uniform(.8, 1.3), r * .5, r), c, det=4)


def drips(par, rnd, radius, c, many=3):
    for _ in range(many):
        x = rnd.uniform(-.6, .6) * radius
        long = radius * rnd.uniform(.5, 1.1)
        top = -math.sqrt(max(0, radius * radius - x * x)) * .8
        limb(par, [(x, -.02, top), (x, -.03, top - long * .6), (x, -.03, top - long)],
             [radius * .09, radius * .06, radius * .055], c, n=24, seg=20, flat=.5)
        soft(par, (x, -.03, top - long), (radius * .095, radius * .06, radius * .12), c,
             lambda n, p: Vector((p.x * (1 - .45 * max(0, n.z)), p.y, p.z)), det=5)


def shine(par, rnd, radius, c="#ffffff"):
    """Nothing now: the lights make the shine."""


def splat_goo(seed, a, b, dark, radius=.9, spikes=6, many=9, ndrips=3, spiky=.35, fin=None):
    rnd = random.Random(seed)
    r = root()
    base(**(fin or WET))
    pts, arms = blob(rnd, radius, spikes, spiky)
    goo(r, pts, .04, lambda p: mix(mix(a, b, step(radius * .75, radius * .1, math.hypot(p.x, p.z)) * .6), dark, step(.0, -radius, p.z) * .35))
    drops(r, rnd, radius, arms, a, many)
    if ndrips:
        drips(r, rnd, radius, a, ndrips)
    return r, rnd


def splat_acorn(seed):
    """Bonk: a dusty star where it hit, the shell cracked in two, the cap knocked off."""
    r, rnd = splat_goo(seed, "#c9a06a", "#e2c48e", "#9a7448", radius=.55, spikes=8, many=12, ndrips=0, spiky=.55, fin=DUST)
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
    r, rnd = splat_goo(seed, "#8a6b48", "#a88763", "#5e4630", radius=.55, spikes=9, many=10, ndrips=0, spiky=.5, fin=DUST)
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
    cols = (("#c9601c", "#e8922c", "#f4c060"), ("#a8321a", "#cf5626", "#f0a050"), ("#c99a1e", "#e8c23c", "#fbe38a"),
            ("#7a4a22", "#a36a30", "#d6a565"), ("#b8481c", "#e07830", "#f6c070"))
    for i in range(13):
        a, d = rnd.uniform(0, math.tau), rnd.uniform(.1, 1.0)
        lo, hi, vein = cols[i % len(cols)]
        long = rnd.uniform(.60, .80)
        oak = i % 3 != 1
        head = rnd.uniform(0, math.tau)
        at = (math.cos(a) * d * 1.1 - math.sin(head) * long / 2, -.1 - .02 * i, math.sin(a) * d * .9 - math.cos(head) * long / 2)
        look(rough=.62, spec=.25, sss=.4, bump=.25, grain=50)
        blade(r, at, (rnd.uniform(-.25, .25), head, 0), long, (lambda t: .26 * math.sin(math.pi * min(1, t * 1.03)) ** .6 * (1 - .2 * t)) if oak else .22,
              _leafpaint(lo, hi, vein, long, spots=.5, seed=i * 1.7 + seed), edge=_oak if oak else _teeth,
              cup=rnd.uniform(.2, .7), curl=rnd.uniform(-.06, .15), fold=.05, twist=rnd.uniform(-.2, .2), nu=56, nv=20)
    for _ in range(10):
        a, d = rnd.uniform(0, math.tau), rnd.uniform(.9, 1.3)
        look(**DUST)
        soft(r, (math.cos(a) * d, -.05, math.sin(a) * d * .8), (.03, .01, .03), "#c79a6a", det=3)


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
    base(**WET)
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
    r, rnd = splat_goo(seed, "#f4f9ff", "#ffffff", "#bcd2ea", radius=.75, spikes=10, many=16, ndrips=0, spiky=.6, fin=SNOW)
    for _ in range(9):
        a, d = rnd.uniform(0, math.tau), rnd.uniform(.25, 1.1)
        soft(r, (math.cos(a) * d, -.14, math.sin(a) * d), (.13, .07, .10),
             lambda p: mix("#ffffff", "#c6dcf2", step(.0, -.1, p.z)), det=4, w=.012)
    for _ in range(10):
        a, d = rnd.uniform(0, math.tau), rnd.uniform(.3, 1.4)
        soft(r, (math.cos(a) * d, -.22, math.sin(a) * d), (.025, .01, .025), "#ffffff", det=3, w=0, emit=.6)


def splat_pie(seed):
    """Right in the face: thick cream everywhere, the tin sliding off, crumbs of crust."""
    r, rnd = splat_goo(seed, "#fffaf0", "#ffffff", "#e3d4b6", radius=1.0, spikes=6, many=10, ndrips=4, spiky=.3, fin=CREAM)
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
    arc = [(math.cos(a) * .55 * k, 0, (math.sin(a) * .55 - .30) * k) for a in (2.62, 2.50, 2.2, 1.85, 1.57, 1.29, .94, .66, .52, .44)]
    def peel(p):
        v = Vector(p) / k
        c = mix("#f7d23a", "#eec22a", .5 + .5 * noise.noise(v * 4))
        c = mix(c, "#b9c23a", step(.36, .52, v.x) * .6)  # a little green towards the stalk
        c = mix(c, "#6a4418", step(.74, .84, .5 + .5 * noise.noise(v * 44)) * .6)  # freckles
        return mix(c, "#3a2410", step(-.44, -.49, v.x))  # the dark end
    ridged = lambda a, t: 1 + .06 * math.cos(5 * a) * math.sin(math.pi * min(1, t * 1.1)) ** .5
    look(rough=.42, spec=.35, sss=.2, bump=.12, grain=50)
    sweep(r, arc, [.03 * k, .085 * k, .15 * k, .175 * k, .18 * k, .175 * k, .15 * k, .075 * k, .05 * k, .055 * k], peel, n=96, seg=60, cross=ridged)
    look(rough=.8, spec=.1)
    soft(r, (arc[0][0] - .012 * k, 0, arc[0][2] - .012 * k), (.032 * k, .032 * k, .028 * k), "#2a1a0c", det=4)  # where the flower was
    soft(r, arc[-1], (.057 * k, .057 * k, .02 * k), "#4a3416", det=4)  # the cut end of the stalk


def duck(par=None, k=1.0, dazed=False):
    """A rubber duck, the bath kind: one soft moulded shape, a painted bill and eyes."""
    r = par or root(turn=(0, 0, -.35))
    yellow = lambda p: mix("#ffd51c", "#f7bf0c", .5 + .5 * noise.noise(Vector(p) / k * 2.5))
    def body(n, p):
        tail = max(0, n.x) ** 3 * max(0, n.z + .3)
        wing = math.exp(-((n.x - .15) ** 2 + (n.z + .05) ** 2) / .10) * abs(n.y) ** 2
        z = max(p.z, -.25 * k)  # it sits flat
        return Vector((p.x + .10 * k * tail, p.y * (1 + .10 * wing), z + .26 * k * tail))
    vinyl = dict(rough=.3, spec=.5, sss=.25, coat=.3)
    look(**vinyl)
    soft(r, (0, 0, -.12 * k), (.44 * k, .35 * k, .30 * k), yellow, body, det=7)
    for s in (-1, 1):  # the wings: raised, swept back to a point
        w = bone("wing", r, (.06 * k, s * .30 * k, -.08 * k))
        w.rotation_euler = (0, -.25, s * .12)
        look(**vinyl)
        soft(w, (0, 0, 0), (.20 * k, .06 * k, .12 * k), yellow,
             lambda n, p: Vector((p.x + .06 * k * max(0, n.x) ** 2, p.y, p.z * (1 - .5 * max(0, n.x) ** 2) + .04 * k * max(0, n.x) ** 2)), det=5)
    look(**vinyl)
    soft(r, (-.17 * k, 0, .29 * k), (.255 * k, .245 * k, .245 * k), yellow, lambda n, p: Vector((p.x, p.y * (1 + .06 * max(0, -n.z)), p.z)), det=7)
    bill = lambda p: mix("#ff8a12", "#f06a08", .5 + .5 * noise.noise(Vector(p) / k * 6))
    def upper(n, p):  # wide, flat, turned up a little at the tip
        f = max(0, -n.x)
        return Vector((p.x, p.y * (.75 + .35 * f), p.z + .03 * k * f ** 3))
    look(**vinyl)
    soft(r, (-.40 * k, 0, .265 * k), (.17 * k, .13 * k, .045 * k), bill, upper, det=6)
    look(**vinyl)
    soft(r, (-.385 * k, 0, .225 * k), (.13 * k, .10 * k, .03 * k), lambda p: mix("#e8620a", "#c94c04", .5), det=5)
    for s in (-1, 1):
        at = Vector((-.275 * k, s * .185 * k, .365 * k))
        if dazed:  # little x eyes
            for t in (.7, -.7):
                look(rough=.3, spec=.5)
                limb(r, [(at.x - .035 * k, at.y * 1.08, at.z - .035 * t * k), (at.x + .035 * k, at.y * 1.08, at.z + .035 * t * k)], [.012 * k] * 2, "#17171c", n=6, seg=8)
        else:
            look(rough=.1, spec=.8, coat=.6)
            soft(r, tuple(at), (.05 * k, .03 * k, .06 * k), "#101014", det=5)
            look(rough=.3, spec=.3, glow=.3)
            soft(r, (at.x - .018 * k, at.y * 1.13, at.z + .022 * k), (.016 * k, .008 * k, .018 * k), "#ffffff", det=3)


def donut(par=None, k=1.0):
    r = par or root(turn=(1.0, 0, .2))
    R, t_ = .30 * k, .165 * k
    circle = [(R + math.cos(a) * t_, math.sin(a) * t_ * .86) for a in [i / 24 * math.tau for i in range(25)]]
    def dough(p):
        v = Vector(p) / k
        c = mix("#c98a42", "#a86a2a", .5 + .5 * noise.noise(v * 8))
        return mix(c, "#e8c88a", step(.035, .0, abs(v.z + .01)))  # the pale band round its waist
    look(rough=.7, spec=.2, sss=.25, bump=.5, grain=70)
    turned(r, (0, 0, 0), circle, dough, seg=128, rows=64, caps=False)
    half = [(R + math.cos(a) * (t_ + .014 * k), math.sin(a) * (t_ * .86 + .014 * k)) for a in [-.25 + i / 16 * (math.pi + .5) for i in range(17)]]
    def run(a, t, rad, z):  # the icing's edge runs down in places, outside and in
        e = min(t, 1 - t) * 2
        low = step(.22, .0, e) * (.5 + .5 * math.sin(a * 7 + (0 if t < .5 else 2)) + .3 * math.sin(a * 13))
        return rad, z - .05 * k * low
    look(rough=.22, spec=.5, sss=.4, coat=.4)
    turned(r, (0, 0, 0), half, lambda p: mix("#ff86bd", "#f96aa8", .5 + .5 * noise.noise(Vector(p) * 5)), seg=160, rows=48, push=run, caps=False)
    rnd = random.Random(5)
    for _ in range(46):  # sprinkles, lying on the icing
        a, b = rnd.uniform(0, math.tau), rnd.uniform(.25, math.pi - .25)
        d = R + math.cos(b) * (t_ + .02 * k)
        s = bone("spr", r, (math.cos(a) * d, math.sin(a) * d, math.sin(b) * (t_ * .86 + .02 * k)))
        s.rotation_euler = Euler((0, -(math.pi / 2 - b), a), "ZYX")
        h = rnd.uniform(0, math.pi)
        look(rough=.3, spec=.5, sss=.2, coat=.3)
        limb(s, [(0, -math.cos(h) * .04 * k, -math.sin(h) * .04 * k) if False else (0, -math.cos(h) * .038 * k, 0), (0, 0, .004 * k), (0, math.cos(h) * .038 * k, 0)], [.011 * k] * 3,
             rnd.choice(("#ffffff", "#49b8f0", "#ffd83a", "#7fd84a", "#a66ae8", "#ff5a4a")), n=8, seg=10)


def pillow():
    """A feather pillow in striped ticking: plump in the middle, pinched at the corners, a few feathers working out."""
    r = root(turn=(.2, .3, .25))
    W, Hh, T = .54, .40, .27
    def plump(n, p):
        q = 5.0
        rho = math.hypot(n.x, n.z)
        dx, dz = (n.x / rho, n.z / rho) if rho > 1e-6 else (1.0, 0.0)
        k = (abs(dx) ** q + abs(dz) ** q) ** (1 / q)
        x, z = dx / k * rho ** .7, dz / k * rho ** .7  # a rounded square, seen flat on
        u, v = abs(x), abs(z)
        corner = (u * v) ** 2.5
        pinch = 1 + .12 * corner - .07 * (max(u, v) ** 6) * (1 - corner)  # ears at the corners, sides drawn in a little
        thick = max(0.0, 1 - max(u, v) ** 3.2) ** .6 * (1 - .55 * corner)
        wr = .035 * math.sin((u - v) * 22) * corner ** .5 * (1 - max(u, v) ** 8)  # creases running into the corners
        y = (1 if n.y > 0 else -1) * max(0.0, 1 - rho ** 8) ** .5 * T * thick * (1 + wr) * (1 + .05 * noise.noise(Vector((x * 2, z * 2, 0))))
        return Vector((x * W * pinch, y, z * Hh * pinch))
    def ticking(p):
        s = (p.x * 6.5) % 1
        c = mix("#f6f1e6", "#ece4d2", .5 + .5 * noise.noise(Vector(p) * 5))
        return mix(c, "#d9d2c2", .35 * step(.55, .8, .5 + .5 * noise.noise(Vector((p.x * 3, p.z * 3, 4)))))
    look(rough=.95, spec=.1, sss=.3, bump=.35, grain=380)
    soft(r, (0, 0, 0), (1, 1, 1), ticking, plump, det=7)
    seam = []
    for i in range(97):  # the piped seam round the edge
        a = i / 96 * math.tau
        n = Vector((math.cos(a), 0, math.sin(a)))
        seam.append(tuple(plump(n, n) * 1.004))
    look(rough=.9, spec=.1, bump=.5, grain=300)
    limb(r, seam, [.013] * 3, "#7f9fd0", n=384, seg=10)
    def barbs(t, u):
        return .12 * math.sin(t * 70) - .05
    for at, rot, long in (((-.62, -.12, .40), (.3, -.8, .4), .34), ((.60, -.16, -.34), (-.2, 2.3, .2), .30), ((.34, -.30, .50), (.5, .6, -.3), .24)):
        look(rough=.8, spec=.1, sss=.7)
        o = blade(r, at, rot, long, lambda t: .075 * math.sin(math.pi * min(1, t * .98 + .02)) ** .5 * (1 - .3 * t), "#ffffff", edge=barbs,
                  cup=.6, curl=.25, fold=.12, nu=60, nv=12)
        look(rough=.6, spec=.2)
        limb(o, [(0, .002, -.04), (0, .004, long * .5), (0, .002 - .25 * long * .9 ** 2, long * .95)], [.005, .004, .002], "#efe6d2", n=16, seg=8)


def glitter():
    """A glitter bomb: a ball crusted with glitter, a lit fuse, sparkles coming off it."""
    r = root(turn=(0, .4, 0))
    R = .41
    cols = [lin(c) for c in ("#ff4fc0", "#ff4fc0", "#d63ad8", "#ffd84a", "#7ff0ff", "#ffffff", "#b07aff")]
    def flakes(p):
        v = Vector(p) * 60
        cell = (math.floor(v.x), math.floor(v.y), math.floor(v.z))
        h = (cell[0] * 73856093 ^ cell[1] * 19349663 ^ cell[2] * 83492791) & 0xffff
        return cols[h % len(cols)]
    look(rough=.12, spec=1.0, sss=0, coat=.5, bump=1.0, grain=420)
    soft(r, (0, 0, -.04), (R, R, R), flakes, lambda n, p: p * (1 + .006 * noise.noise(Vector(n) * 40)), det=7)
    cap = (0, 0, R - .07)
    look(rough=.35, spec=.8, sss=0)
    turned(r, cap, [(0, 0), (.11, 0), (.12, .02), (.12, .08), (.105, .095), (0, .10)], "#c8a23a", seg=64, rows=24)
    fuse = [(0, 0, cap[2] + .09), (.02, 0, cap[2] + .18), (.08, -.01, cap[2] + .27), (.17, -.02, cap[2] + .30), (.23, -.02, cap[2] + .27)]
    look(rough=.8, spec=.1, sss=.1, bump=1, grain=70)
    limb(r, fuse, [.022, .021, .02, .019, .018], lambda p: mix("#d2b07a", "#8c6a3c", .5 + .5 * math.sin((p.z * 1.2 + p.x) * 130)), n=40, seg=14)
    sp = bone("spark", r, (.245, -.02, cap[2] + .26))
    look(glow=9, rough=1, spec=0, sss=0)
    soft(sp, (0, 0, 0), (.035, .035, .035), "#fff0a8", det=4)
    rnd = random.Random(6)
    for i in range(12):
        look(glow=6, rough=1, spec=0, sss=0)
        leaf(sp, (0, 0, 0), (rnd.uniform(-.5, .5), i / 12 * math.tau + rnd.uniform(-.2, .2), 0), (.010, .005, rnd.uniform(.06, .14)), "#ffa822", tip=.97)
    for (x, z, s), c in zip(((-.56, .34, .10), (.56, .02, .08), (-.50, -.30, .07), (.40, -.46, .06), (-.30, .58, .05)),
                            ("#ffe25a", "#7ff0ff", "#ff8fe0", "#ffffff", "#ffe25a")):  # four-pointed sparkles
        o = bone("twinkle", r, (x, -.2, z))
        for j in range(4):
            look(glow=2.5, rough=.2, spec=1, sss=0)
            leaf(o, (0, 0, 0), (0, j * math.pi / 2, 0), (s * .22, s * .08, s * (1 if j % 2 == 0 else .6)), c, tip=.98)
    for _ in range(40):  # loose glitter in the air round it
        a, d = rnd.uniform(0, math.tau), rnd.uniform(.46, .72)
        o = bone("fl", r, (math.cos(a) * d, rnd.uniform(-.3, .1), math.sin(a) * d - .04))
        o.rotation_euler = (rnd.uniform(0, 3), rnd.uniform(0, 3), rnd.uniform(0, 3))
        look(rough=.1, spec=1, sss=0, glow=.6)
        soft(o, (0, 0, 0), (.012, .003, .012), rnd.choice(("#ff4fc0", "#ffd84a", "#7ff0ff", "#ffffff", "#b07aff")), det=2)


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
    """A serving of spaghetti: a low soft mound of thin noodles swirled together, draping at the edge, a chunky tomato
    sauce running down into it, meatballs, basil and grated cheese."""
    r = root(turn=(.75, 0, 0))
    RM, H = .56, .27
    def top(rho, th=0.0):
        return H * max(0.0, 1 - (rho / RM) ** 2) ** .6 * (1 + .16 * noise.noise(Vector((math.cos(th) * rho * 5, math.sin(th) * rho * 5, 1.3))))
    pasta = dict(rough=.42, spec=.4, sss=.45, coat=.15)
    look(**pasta)
    soft(r, (0, 0, .0), (RM * .95, RM * .95, H * .9), "#d9a84e", lambda n, p: Vector((p.x, p.y, max(p.z, -.02))), det=6)
    rnd = random.Random(33)
    def strand(pts, n):
        look(**pasta)
        c = rnd.choice(("#f0c873", "#efc46a", "#f4d184", "#eabf66"))
        limb(r, pts, [.0135] * 3, c, n=n, seg=10)
    def swirl(rho, lift, span):
        th0 = rnd.uniform(0, math.tau)
        drift, ph = rnd.uniform(-.14, .14), rnd.uniform(0, 9)
        k = max(8, int(span * rho * 30) + 6)
        pts = []
        for j in range(k + 1):
            t = j / k
            q = max(.02, rho + drift * t + .025 * math.sin(t * 7 + ph))
            th = th0 + span * t
            pts.append((math.cos(th) * q, math.sin(th) * q, top(min(q, RM * .995), th) + lift + .008 * math.sin(t * 13 + ph)))
        strand(pts, k * 3)
    for _ in range(170):
        swirl(RM * math.sqrt(rnd.uniform(.02, 1.0)), rnd.uniform(.006, .03), rnd.uniform(1.4, 3.0))
    for i in range(9):  # loops slipping over the edge
        th = i / 9 * math.tau + rnd.uniform(-.3, .3)
        sw, deep = rnd.uniform(.12, .3) * rnd.choice((-1, 1)), rnd.uniform(.07, .18)
        pts = []
        for j, (out, z) in enumerate(((.80, None), (.96, None), (1.05, -.03), (1.07, -.03 - deep * .8), (1.02, -.04 - deep),
                                      (.94, -.05 - deep * .7), (.86, -.04))):
            a = th + sw * j * .18
            q = RM * out
            pts.append((math.cos(a) * q, math.sin(a) * q, (top(min(q, RM * .995), a) if z is None else z) + .012))
        strand(pts, 40)
    # the sauce: thick and chunky, poured on top, running out between the noodles
    def sauce(n, p):
        a = math.atan2(n.y, n.x)
        k = 1 + .22 * noise.noise(Vector((math.cos(a) * 1.6, math.sin(a) * 1.6, 4.2))) + .08 * noise.noise(Vector((math.cos(a) * 4, math.sin(a) * 4, 1)))
        q = Vector((p.x * k, p.y * k, 0))
        rho = math.hypot(q.x, q.y)
        thick = .085 * max(0, 1 - (rho / .36) ** 2) ** .5 * (1 + .25 * noise.noise(Vector((q.x * 9, q.y * 9, 2))))
        base = top(min(rho, RM * .99), a) + .012
        return Vector((q.x, q.y, base + (thick if n.z > 0 else -.02)))
    def red(p):
        t = .5 + .5 * noise.noise(Vector(p) * 14)
        return mix("#a82a12", "#c9401c", t)
    look(rough=.3, spec=.5, sss=.3, coat=.25, bump=.5, grain=38)
    soft(r, (.02, 0, 0), (.30, .29, 1), red, sauce, det=7)
    for _ in range(5):  # sauce that ran further down
        a, d = rnd.uniform(0, math.tau), rnd.uniform(.30, .42)
        look(rough=.3, spec=.5, sss=.3, coat=.25, bump=.4, grain=38)
        soft(r, (math.cos(a) * d, math.sin(a) * d, top(d, a) + .018), (rnd.uniform(.04, .07), rnd.uniform(.03, .05), .022), red,
             lambda n, p, o=rnd.random() * 9: p * (1 + .3 * noise.noise(Vector(n) * 1.5 + Vector((o, 0, 0)))), det=5)
    for _ in range(12):  # noodles lying over the sauce's edge
        swirl(rnd.uniform(.20, .33), rnd.uniform(.035, .06), rnd.uniform(.5, 1.1))
    for _ in range(12):  # chunks of tomato and onion in it
        a, d = rnd.uniform(0, math.tau), rnd.uniform(.03, .22)
        look(rough=.3, spec=.5, sss=.4, coat=.3)
        soft(r, (math.cos(a) * d, math.sin(a) * d, top(d, a) + .085 * (1 - (d / .36) ** 2) ** .5 + .01), (.028, .022, .014),
             rnd.choice(("#d1481f", "#b8321a", "#e06a3a")), lambda n, p, o=rnd.random() * 9: p * (1 + .3 * noise.noise(Vector(n) * 2 + Vector((o, 0, 0)))), det=4)
    for at, s in (((-.11, -.07, H + .085), .115), ((.12, .03, H + .09), .11), ((-.01, .15, H + .075), .10)):  # meatballs
        def meat(p, at=at):
            v = Vector(p)
            t = .5 + .5 * noise.noise(v * 16)
            return mix(mix("#7a4426", "#4f2a16", t), "#2e170b", .5 * step(.6, .85, .5 + .5 * noise.noise(v * 7 + Vector((5, 0, 0)))))
        look(rough=.55, spec=.4, sss=.1, bump=.9, grain=60, coat=.1)
        soft(r, at, (s, s, s * .9), meat, lambda n, p, at=at: p * (1 + .07 * _fbm(Vector(n) + Vector(at) * 9, 3, 4)), det=6)
    for _ in range(40):  # grated cheese
        a, d = rnd.uniform(0, math.tau), rnd.uniform(.0, .34)
        o = bone("ch", r, (math.cos(a) * d, math.sin(a) * d, top(d, a) + .1 * max(0, 1 - (d / .36) ** 2) ** .5 + .03))
        o.rotation_euler = (rnd.uniform(0, 3), rnd.uniform(0, 3), rnd.uniform(0, 3))
        look(rough=.6, spec=.2, sss=.5)
        limb(o, [(-.02, 0, 0), (0, 0, .006), (.02, 0, 0)], [.005] * 3, "#fbf0cc", n=6, seg=6)
    g = lambda p: mix("#256f26", "#4fa63c", step(-.02, .12, p.z))
    o = bone("basil", r, (.04, -.03, H + .19))
    o.rotation_euler = (1.25, 0, .2)
    for rot, size in (((0, 0, 0), (.062, .008, .15)), ((0, 1.0, 0), (.05, .008, .12)), ((0, -1.1, 0), (.04, .008, .09))):
        look(rough=.4, spec=.4, sss=.35, bump=.25, grain=25)
        leaf(o, (0, 0, 0), rot, size, g, tip=.75, cup=.035, det=5)


def fish(par=None, k=1.0, flop=False):
    """A trout: dark spotted back, a pink band down its silver side, pale belly, fins with their rays."""
    r = par or root(turn=(0, -.2, 0))
    flat = lambda a, t: .40 / math.sqrt((.40 * math.cos(a)) ** 2 + math.sin(a) ** 2) * (1 + .12 * math.cos(a) * (1 - t))
    def skin(p):
        v = Vector(p) / k
        h = v.z / (.02 + .23 * math.sin(math.pi * min(1, max(0, (v.x + .52) / 1.0)) ** .7))  # -1 belly .. 1 back
        c = mix("#f4f1ea", "#b9c6cc", step(-.85, -.3, h))
        c = mix(c, "#e58a9a", math.exp(-((h - .05) / .28) ** 2) * .75 * step(-.42, -.25, v.x))
        c = mix(c, "#50705a", step(.25, .65, h))
        c = mix(c, "#2c4034", step(.6, .95, h))
        spots = step(.66, .76, .5 + .5 * noise.noise(Vector((v.x * 30, v.z * 30, 3)))) * step(-.1, .4, h)
        c = mix(c, "#141a16", spots * .85)
        u, w = v.x * 38, v.z * 38
        cell = max(abs((u + w) % 1 - .5), abs((u - w) % 1 - .5))
        return mix(c, "#5a6a6a", step(.40, .5, cell) * .35 * step(-.30, -.22, v.x))  # the edges of its scales
    xs = (-.50, -.46, -.38, -.26, -.12, .04, .18, .30, .40, .46)
    look(rough=.22, spec=.75, sss=.15, coat=.5, bump=.25, grain=90)
    sweep(r, [(x * k, 0, (.0 if not flop else .05 * math.sin(x * 5)) * k) for x in xs],
          [q * k for q in (.012, .075, .15, .215, .245, .235, .19, .13, .075, .06)], skin, n=120, seg=72, cross=flat)
    fin = lambda long: (lambda p: mix(mix("#7a8a6a", "#4a5a48", step(.0, long, p.z)), "#2c3a30", step(.25, .0, abs(((p.x / max(.02, .25 * p.z + .02) * 1.5) % 1) - .5)) * .5))
    rays = lambda t, u: .06 * math.sin(u * 40)
    def finned(at, rot, long, wide):
        look(rough=.4, spec=.5, sss=.15)
        blade(r, tuple(Vector(at) * k), rot, long * k, (lambda t: wide * k * (.25 + .75 * t ** .7) * (1 - .15 * t ** 6)), fin(long * k), cup=.0, fold=.0,
              thick=.01 * k, nu=30, nv=24)
    finned((.43, 0, .01), (0, math.pi / 2 - .35, 0), .26, .10)   # the tail, two lobes
    finned((.43, 0, -.01), (0, math.pi / 2 + .35, 0), .26, .10)
    finned((.00, 0, .21), (0, .55, 0), .15, .12)                  # back fin
    finned((.27, 0, .12), (0, .9, 0), .06, .035)                  # the little one behind it
    finned((.02, 0, -.21), (0, math.pi - .7, 0), .11, .06)        # belly fins
    finned((.24, 0, -.14), (0, math.pi - .8, 0), .10, .07)
    for s in (-1, 1):
        finned((-.22, s * .095, -.10), (s * .5, math.pi - 1.0, 0), .13, .055)  # the ones behind its gills
        look(rough=.3, spec=.6, sss=.2)
        limb(r, [(-.285 * k, s * .088 * k, .13 * k), (-.245 * k, s * .10 * k, .0), (-.275 * k, s * .085 * k, -.14 * k)], [.006 * k, .008 * k, .005 * k], "#6a7a78", n=20, seg=8)  # gill cover
        e = Vector((-.385 * k, s * .068 * k, .055 * k))
        look(rough=.08, spec=.9, coat=.8)
        soft(r, tuple(e), (.038 * k, .016 * k, .038 * k), "#d8c070", det=5)
        look(rough=.05, spec=1, coat=1)
        soft(r, (e.x, e.y + s * .008 * k, e.z), (.021 * k, .012 * k, .021 * k), "#07080a", det=4)
    look(rough=.5, spec=.3)
    limb(r, [(-.495 * k, 0, -.012 * k), (-.45 * k, -.045 * k, -.03 * k), (-.40 * k, -.062 * k, -.022 * k)], [.004 * k, .006 * k, .004 * k], "#3a2a2a", n=12, seg=8)  # its mouth


PAINTS3 = ("#ff3f95", "#2fa8ff", "#ffd21f")
PAINTS = ("#ff4fa0", "#3fb0ff", "#ffd83a", "#7fe04a", "#b06aff")


def paint():
    """A paint bomb: a round cast-iron bomb, a lit rope fuse, thick paint poured over the top and running down it."""
    r = root(turn=(0, -.25, 0))
    R = .40
    look(rough=.5, spec=.5, sss=0, bump=.25, grain=120)
    soft(r, (0, 0, -.04), (R, R, R), "#1d1e24", det=6)
    cap = (0, 0, R - .03)
    def can(n, p):
        q = 8.0
        k = ((n.x * n.x + n.y * n.y) ** (q / 2) + abs(n.z) ** q) ** (1 / q)
        return p / k
    look(rough=.35, spec=.8, sss=0, bump=.1, grain=150)
    soft(r, cap, (.125, .125, .075), "#3a3c44", can, det=6)
    look(rough=.3, spec=.8, sss=0)
    ring(r, (0, 0, cap[2] + .07), .118, .118, .016, "#4a4c55", n=64)
    fuse = [(0, 0, cap[2] + .05), (.02, 0, cap[2] + .15), (.08, -.01, cap[2] + .24), (.17, -.02, cap[2] + .28), (.24, -.02, cap[2] + .25)]
    look(rough=.8, spec=.1, sss=.1, bump=1, grain=70)
    limb(r, fuse, [.024, .023, .022, .021, .02],
         lambda p: mix("#d2b07a", "#8c6a3c", .5 + .5 * math.sin((p.z * 1.2 + p.x) * 130)), n=40, seg=14)
    sp = bone("spark", r, (.255, -.02, cap[2] + .24))
    look(glow=9, rough=1, spec=0, sss=0)
    soft(sp, (0, 0, 0), (.035, .035, .035), "#fff0a8", det=4)
    rnd = random.Random(6)
    for i in range(12):  # the spark's rays
        look(glow=6, rough=1, spec=0, sss=0)
        leaf(sp, (0, 0, 0), (rnd.uniform(-.5, .5), i / 12 * math.tau + rnd.uniform(-.2, .2), 0),
             (.010, .005, rnd.uniform(.06, .15)), "#ffa822", tip=.97)
    drips = [(.3, .45), (1.1, .78), (1.75, .35), (2.6, .62), (3.4, .85), (4.0, .4), (4.8, .72), (5.6, .5)]
    def edge(a):
        e = .50 + .05 * math.sin(a * 4 + 1.0) + .03 * math.sin(a * 9)
        for c, long in drips:
            d = math.atan2(math.sin(a - c), math.cos(a - c))
            e -= long * math.exp(-(d / .10) ** 2)
        return e
    def ends(n):  # each drip ends fat, as paint does
        a = math.atan2(n.y, n.x)
        fat = 0.0
        for c, long in drips:
            d = math.atan2(math.sin(a - c), math.cos(a - c))
            fat = max(fat, math.exp(-(d / .12) ** 2) * math.exp(-((n.z - (.50 - long + .06)) / .07) ** 2))
        return fat
    def coat(n, p):
        a = math.atan2(n.y, n.x)
        t = step(-.05, .035, n.z - edge(a))
        return Vector(n) * (R - .02 + (.046 + .022 * ends(n)) * t)
    def swirl(p):
        a = math.atan2(p.y, p.x)
        f = ((a + 1.4 * p.z / R + .5 * noise.noise(Vector(p) * 3)) / math.tau * 3) % 3
        return PAINTS3[int(f)]
    look(rough=.18, spec=.6, sss=.1, coat=.6)
    soft(r, (0, 0, -.04), (1, 1, 1), swirl, coat, det=7)
    for (x, z), c in zip(((-.55, .30), (.54, .14), (-.47, -.20), (.50, -.28)), ("#ffd21f", "#ff3f95", "#2fa8ff", "#ffd21f")):
        look(rough=.18, spec=.6, sss=.1, coat=.6)  # drops flying off
        soft(r, (x, -.15, z), (.03, .028, .04), c,
             lambda n, p: Vector((p.x * (1 - .5 * max(0, n.z)), p.y * (1 - .5 * max(0, n.z)), p.z)), det=4)


def cupcake(par=None, k=1.0):
    r = par or root(turn=(0, .15, 0))
    pleat = lambda a, t, rad, z: (rad * (1 + .035 * (abs(((a * 30 / math.tau) % 1) - .5) * 4 - 1) * min(1, t * 6)), z)
    def paper(p):
        a = math.atan2(p.y, p.x)
        return mix("#58b8ec", "#3f96d4", abs(((a * 30 / math.tau) % 1) - .5) * 2)
    look(rough=.6, spec=.2, sss=.3)
    turned(r, (0, 0, 0), [(0, -.47 * k), (.24 * k, -.47 * k), (.255 * k, -.46 * k), (.30 * k, -.25 * k), (.345 * k, -.03 * k), (.33 * k, -.03 * k)], paper, seg=240, rows=40, push=pleat)
    def cake(p):
        v = Vector(p) / k
        return mix(mix("#c98a48", "#a8682c", .5 + .5 * noise.noise(v * 12)), "#e2b070", step(.6, .8, .5 + .5 * noise.noise(v * 30)) * .5)
    look(rough=.85, spec=.1, sss=.3, bump=.9, grain=110)
    turned(r, (0, 0, 0), [(.30 * k, -.06 * k), (.355 * k, -.02 * k), (.38 * k, .03 * k), (.34 * k, .09 * k), (.2 * k, .12 * k), (0, .125 * k)], cake, seg=96, rows=32)
    # the frosting: one long piped rope, wound up to a peak
    turns, pts, rs = 3.4, [], []
    for i in range(61):
        t = i / 60
        a = t * turns * math.tau
        rad = (.275 * (1 - t) ** .8 + .01) * k
        pts.append((math.cos(a) * rad, math.sin(a) * rad, (.10 + .42 * t ** .9) * k))
        rs.append((.115 * (1 - t * .55) if t < .93 else .115 * .49 * (1 - (t - .93) / .07) + .004) * k)
    look(rough=.5, spec=.3, sss=.8)
    sweep(r, pts, rs, lambda p: mix("#ffc4e2", "#ff9fd0", .5 + .5 * noise.noise(Vector(p) * 5)), n=420, seg=48,
          cross=lambda a, t: 1 + .14 * math.cos(7 * a), twist=5.0)
    _cherry(r, (0, 0, .58 * k), .07 * k)
    rnd = random.Random(2)
    for _ in range(30):  # sprinkles
        t = rnd.uniform(.05, .85)
        a = rnd.uniform(0, math.tau)
        rad = (.275 * (1 - t) ** .8 + .10 * (1 - t * .5)) * k
        s = bone("spr", r, (math.cos(a) * rad, math.sin(a) * rad, (.13 + .42 * t ** .9) * k))
        s.rotation_euler = (rnd.uniform(0, 3), rnd.uniform(0, 3), rnd.uniform(0, 3))
        look(rough=.3, spec=.5, coat=.3)
        limb(s, [(0, -.03 * k, 0), (0, 0, 0), (0, .03 * k, 0)], [.009 * k] * 3, rnd.choice(("#ffffff", "#49b8f0", "#ffd83a", "#7fd84a", "#a66ae8")), n=6, seg=8)


def honey():
    """A stoneware honey pot, honey over the lip and down its side, the wooden dipper in it."""
    r = root(turn=(.25, -.2, 0))
    prof = [(0, -.48), (.22, -.48), (.27, -.46), (.40, -.24), (.43, -.04), (.39, .14), (.30, .26), (.275, .30), (.295, .33), (.30, .36), (.27, .385), (.25, .37)]
    def clay(p):
        v = Vector(p)
        c = mix("#b86a38", "#a05a2c", .5 + .5 * noise.noise(v * 5))
        c = mix(c, "#f1e0b8", step(.03, .0, abs(p.z + .02) - .10) * .0)
        return mix(c, "#7a4322", step(.6, .8, .5 + .5 * noise.noise(v * 40)) * .4)
    look(rough=.3, spec=.5, sss=.05, coat=.5, bump=.12, grain=90)
    turned(r, (0, 0, 0), prof, clay, seg=160, rows=120)
    amber = lambda p: mix("#f0a010", "#d87f06", .5 + .5 * noise.noise(Vector(p) * 4))
    hon = dict(rough=.08, spec=.7, sss=.9, coat=1.0)
    look(**hon)
    turned(r, (0, 0, 0), [(0, .335), (.24, .335), (.262, .35), (.24, .36), (0, .365)], amber, seg=96, rows=16)
    runs = [(-1.95, .42, .11), (-1.3, .20, .09), (-.75, .55, .12), (-2.6, .30, .10), (.2, .25, .1), (1.6, .4, .1), (3.0, .2, .1)]
    def edge(a):  # how far down the honey has run, round the pot
        e = .27 + .02 * math.sin(a * 5)
        for c, long, w in runs:
            d = math.atan2(math.sin(a - c), math.cos(a - c))
            e -= long * math.exp(-(d / w) ** 2)
        return e
    def poured(a, t, rad, z):
        on = step(-.035, .02, z - edge(a))
        fat = max(math.exp(-(math.atan2(math.sin(a - c), math.cos(a - c)) / (w * 1.3)) ** 2) * math.exp(-((z - (.27 - long + .05)) / .05) ** 2) for c, long, w in runs)
        return rad - .012 + (.03 + .022 * fat) * on, z + (.012 * on if z > .3 else 0)
    look(**hon)
    turned(r, (0, 0, 0), [(.24, .345), (.262, .375), (.285, .385), (.30, .36), (.295, .33), (.275, .30), (.30, .26), (.39, .14), (.43, -.04), (.40, -.24), (.33, -.38)],
           amber, seg=256, rows=200, push=poured, caps=False)
    d = bone("dipper", r, (.05, -.03, .36))
    d.rotation_euler = (.2, .45, 0)
    wood = lambda p: mix("#c99a5a", "#a87a3c", .5 + .5 * noise.noise(Vector((p.x * 40, p.y * 40, p.z * 5))))
    look(rough=.6, spec=.25, sss=.1, bump=.25, grain=60)
    turned(d, (0, 0, 0), [(0, -.02), (.028, 0), (.03, .25), (.026, .45), (.04, .50), (.045, .54), (.03, .575), (0, .58)], wood, seg=48, rows=48)
    look(rough=.5, spec=.3, sss=.1, coat=.4)
    turned(d, (0, 0, -.22), [(0, 0), (.05, .01), (.085, .06), (.095, .12), (.085, .18), (.045, .22), (.03, .23)], lambda p: mix("#c98a30", "#a86a18", .5),
           seg=64, rows=60, push=lambda a, t, rad, z: (rad * (1 - .22 * step(.25, .5, math.sin(t * 32))), z))


def mushroom(par=None, k=1.0):
    """A fly agaric: red cap with white warts, pale gills underneath, a ring round the stalk."""
    r = par or root(turn=(.0, .22, 0))
    def gills(p):
        a = math.atan2(p.y, p.x)
        return mix("#fbf1dc", "#d8c6a6", step(.3, .0, abs(((a * 44 / math.tau) % 1) - .5)))
    look(rough=.7, spec=.2, sss=.5)  # under the cap
    turned(r, (0, 0, 0), [(0, .0 * k), (.10 * k, .01 * k), (.30 * k, .0 * k), (.47 * k, .02 * k), (.49 * k, .035 * k)], gills, seg=176, rows=24,
           push=lambda a, t, rad, z: (rad, z + .008 * k * math.sin(a * 44) * min(1, rad / (.2 * k))))
    def cap(p):
        v = Vector(p)
        c = mix("#d8201a", "#b3120f", .5 + .5 * noise.noise(v * 5))
        return mix(c, "#e8582a", step(.30 * k, .40 * k, p.z) * .5)
    look(rough=.3, spec=.5, sss=.3, coat=.3)
    turned(r, (0, 0, 0), [(.485 * k, .03 * k), (.50 * k, .05 * k), (.49 * k, .12 * k), (.42 * k, .24 * k), (.28 * k, .35 * k), (.12 * k, .405 * k), (0, .415 * k)],
           cap, seg=128, rows=64)
    rnd = random.Random(5)
    n = 0
    while n < 30:  # the warts: raised, ragged, bigger towards the top
        a, t = rnd.uniform(0, math.tau), rnd.uniform(.05, .98)
        rad = .49 * k * math.sin(t * math.pi / 2) ** .9
        z = (.04 + .375 * math.cos(t * math.pi / 2) ** .85) * k
        s = rnd.uniform(.022, .05) * k * (1.2 - .5 * t)
        n += 1
        w = bone("wart", r, (math.cos(a) * rad * .985, math.sin(a) * rad * .985, z))
        w.rotation_euler = Euler((0, t * math.pi / 2 * .95, a), "ZYX")
        look(rough=.85, spec=.15, sss=.5, bump=.8, grain=110)
        soft(w, (0, 0, 0), (s, s * rnd.uniform(.7, 1.1), s * .35), lambda p: mix("#fff8ea", "#eadcc0", .5 + .5 * noise.noise(Vector(p) * 40)),
             lambda nn, p, o=rnd.random() * 9: p * (1 + .3 * noise.noise(Vector(nn) * 2.2 + Vector((o, 0, 0)))), det=4)
    stalk = lambda p: mix("#fbf3e2", "#e3d3b4", .5 + .5 * noise.noise(Vector((p.x * 30, p.y * 30, p.z * 4))))
    look(rough=.7, spec=.2, sss=.5, bump=.3, grain=60)
    turned(r, (0, 0, 0), [(0, -.50 * k), (.13 * k, -.49 * k), (.19 * k, -.43 * k), (.17 * k, -.34 * k), (.115 * k, -.22 * k), (.10 * k, -.08 * k), (.095 * k, .02 * k), (0, .02 * k)],
           stalk, seg=96, rows=64)
    look(rough=.7, spec=.2, sss=.6)  # the ring: a thin skirt hanging off the stalk
    turned(r, (0, 0, 0), [(.095 * k, -.08 * k), (.14 * k, -.10 * k), (.20 * k, -.15 * k), (.215 * k, -.19 * k)], "#f6ecd6", seg=96, rows=20,
           push=lambda a, t, rad, z: (rad * (1 + .05 * t * math.sin(a * 9)), z - .02 * k * t * math.sin(a * 5 + 1)))


def popcorn():
    r = root(turn=(.3, .2, 0))
    def stripes(p):
        a = math.atan2(p.y, p.x)
        c = "#d9251d" if (a * 8 / math.tau) % 1 < .5 else "#fbf6ec"
        return mix(c, "#000000", .0)
    look(rough=.55, spec=.25, sss=.15)
    turned(r, (0, 0, 0), [(0, -.52), (.22, -.52), (.235, -.51), (.30, -.15), (.345, .10), (.36, .115), (.35, .13), (.33, .12)], stripes, seg=256, rows=40)
    look(rough=.9, spec=.1)
    turned(r, (0, 0, 0), [(0, .0), (.32, .0), (.33, .10)], "#e8dcc0", seg=64, rows=8)
    rnd = random.Random(12)
    for i in range(44):  # heaped over the top
        a = i * 2.39996
        d = .30 * math.sqrt((43 - i + .5) / 44)
        kernel(r, rnd, (math.cos(a) * d, math.sin(a) * d, .13 + .24 * (1 - (d / .31) ** 2) + rnd.uniform(-.02, .02)), rnd.uniform(.07, .09))
    for at in ((.42, -.1, .22), (-.44, -.05, .05), (.36, -.15, -.2)):  # a few falling out
        kernel(r, rnd, at, .075)


def kernel(par, rnd, at, s):
    """One piece of popped corn: a few puffed lobes burst out of the hull."""
    o = bone("pop", par, at)
    o.rotation_euler = (rnd.uniform(0, math.tau), rnd.uniform(0, math.tau), rnd.uniform(0, math.tau))
    off = rnd.random() * 20
    def white(p):
        v = Vector(p) / s
        return mix("#fffdf2", "#f3dfa0", step(.45, .8, .5 + .5 * noise.noise(v * 2.2 + Vector((off, 0, 0)))) * .8)
    for i, (x, y, z, q) in enumerate(((0, 0, 0, .72), (.55, .1, .2, .55), (-.45, .3, .25, .5), (.05, -.5, .3, .5), (.1, .35, -.45, .45))):
        look(rough=.9, spec=.1, sss=.7, bump=.6, grain=45 / s * .1)
        soft(o, (x * s, y * s, z * s), (q * s, q * s * .9, q * s * .85), white,
             lambda n, p, i=i: p * (1 + .28 * noise.noise(Vector(n) * 2.0 + Vector((off + i * 3, 0, 0))) + .08 * noise.noise(Vector(n) * 6 + Vector((off, i, 0)))), det=4)
    look(rough=.4, spec=.4)
    soft(o, (.1 * s, .1 * s, -.6 * s), (s * .28, s * .22, s * .12), "#c9861c", det=3)  # the hull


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
    r, rnd = splat_goo(seed, "#ff9fcc", "#ffc8e2", "#e86aa8", radius=.75, spikes=6, many=9, ndrips=3, spiky=.35, fin=CREAM)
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
    base(**WET)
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
    base(**WET)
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
    r, rnd = splat_goo(seed, "#ffb0d6", "#ffd2e8", "#e86aa8", radius=.8, spikes=6, many=9, ndrips=3, spiky=.3, fin=CREAM)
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
    r, rnd = splat_goo(seed, "#e8d8ff", "#f6f0ff", "#b8a0e8", radius=.65, spikes=10, many=16, ndrips=0, spiky=.7, fin=DUST)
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
    for n in range(int(os.environ.get("SPLATS", "3"))):
        scene(768, 3.4, front=True)
        SPLATS[name](11 + n * 7)
        shoot(f"{OUT}/{name}-splat-{n}.png")
    print(name, "done", flush=True)
