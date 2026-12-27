"""Acorn Toss's trouble (acorn_trouble.py), modelled like the props (finish.py): the Sticky Messes, the ink, and what
the Sound Pranks show. python trouble.py <out dir> [name ...], then pack_trouble.py <out dir> <assets dir>.

"tar" is the lump alone: its drips are drawn by the plugin, so they can crawl down the screen. "tarsheet" is the lump
with still drips, for pictures only."""
import math, os, random, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from kit import *
from parts import soft, limb
from finish import look, scene as lit, turned, sweep, blade

OUT = sys.argv[1]
WANT = sys.argv[2:]
os.makedirs(OUT, exist_ok=True)


def scene(w, h, scale, above=0.0):
    s = lit(max(w, h), scale, front=True)
    s.render.resolution_x, s.render.resolution_y = w, h
    cam = s.camera
    cam.location = (0, -10, above)
    cam.rotation_euler = (Vector((0, 0, 0)) - cam.location).to_track_quat("-Z", "Y").to_euler()
    return s


def root(turn=(0, 0, 0)):
    r = bone("root")
    r.rotation_euler = turn
    return r


CHROME = dict(rough=.12, spec=.8, metal=1, sss=0)
BRASS = dict(rough=.2, spec=.6, metal=1, sss=0, bump=.05, grain=30)


def splat(seed, colour, shine, finish, arms=11, body=.52):
    """Something wet thrown at glass, seen flat on: a domed middle, arms thrown out, drops beyond them."""
    def make():
        r = root()
        rnd = random.Random(seed)
        lobes = [(rnd.uniform(0, math.tau), rnd.uniform(.35, 1.0), rnd.uniform(5, 11)) for _ in range(arms)]
        off = rnd.random() * 50

        def push(n, p):
            a = math.atan2(n.z, n.x)
            flat = math.hypot(n.x, n.z)  # 1 at the rim, 0 facing the camera
            reach = 0.0
            for at, far, sharp in lobes:
                d = math.atan2(math.sin(a - at), math.cos(a - at))
                reach = max(reach, far * math.exp(-(d * sharp) ** 2))
            wob = .10 * noise.noise(Vector((n.x * 2.2 + off, n.z * 2.2, 0)))
            k = 1 + (reach * .95 + wob) * flat ** 3
            thin = 1 - .55 * min(1, reach * 1.2) * flat ** 2  # the arms lie flatter than the middle
            return Vector((p.x * k, p.y * thin, p.z * k))
        look(**finish)
        soft(r, (0, 0, 0), (body, .16, body), lambda p: mix(colour, shine, step(.0, -.16, p.y) * .5), push, det=7)
        for at, far, _s in lobes:  # a drop or two flung past each arm
            for step_ in range(rnd.randrange(1, 3)):
                d = body * (1 + far * .95) + .07 + step_ * rnd.uniform(.08, .13)
                s = rnd.uniform(.022, .05) * (1 - .3 * step_)
                look(**finish)
                soft(r, (math.cos(at) * d, 0, math.sin(at) * d), (s * 1.3, s * .6, s), colour, det=5).rotation_euler = (0, -at, 0)
    return make


TAR = dict(rough=.3, spec=.4, coat=.2, sss=0, bump=.3, grain=7)
INK = dict(rough=.04, spec=1, coat=1, sss=.1)


def tar():
    """Tar thrown at glass: a thick matte black lump, short blunt arms, and heavy drips crawling down from it."""
    r = root()
    splat(3, "#060608", "#1c1c22", TAR, arms=6, body=.5)()
    for x, long, thick in ((-.42, .55, .07), (-.12, 1.0, .1), (.2, .7, .08), (.45, .4, .06)):
        top = Vector((x * .8, .02, -.05))
        end = Vector((x + .02, -.02, -.3 - long))
        look(**TAR)
        sweep(r, [top, top.lerp(end, .45), top.lerp(end, .85), end], [thick * 1.1, thick * .8, thick * .7, thick * .9], "#060608", n=48, seg=24)
        look(**TAR)
        soft(r, end, (thick * 1.35, thick * 1.1, thick * 1.8), "#060608", det=6)


def gum():
    """A bubble gum bubble that popped on the glass: a thin pale skin burst flat in round flaps, the chewed wad it was
    blown from in the middle, and strings of gum still joining the two."""
    r = root()
    rnd = random.Random(8)
    finish = dict(rough=.4, spec=.45, sss=.7, coat=.15, bump=.25, grain=7)
    lobes = [(k * math.tau / 7 + rnd.uniform(-.25, .25), rnd.uniform(.35, .7), rnd.uniform(1.6, 2.4)) for k in range(7)]

    def skin(n, p):
        a = math.atan2(n.z, n.x)
        flat = math.hypot(n.x, n.z)
        reach = max(far * math.exp(-(math.atan2(math.sin(a - at), math.cos(a - at)) * sharp) ** 2) for at, far, sharp in lobes)
        k = 1 + (reach + .06 * noise.noise(Vector((n.x * 3, n.z * 3, 2)))) * flat ** 2
        lip = 1 + 1.6 * flat ** 10  # the torn edge rolls up thicker
        return Vector((p.x * k, p.y * lip, p.z * k))
    look(**finish)
    soft(r, (0, 0, 0), (.6, .035, .6), lambda p: mix("#fbb4d2", "#f48dba", step(.5, 1.0, math.hypot(p.x, p.z))), skin, det=7)

    def chewed(n, p):
        fold = 1 + .2 * noise.noise(Vector(n) * 2.6) + .08 * noise.noise(Vector(n) * 6.5)
        return Vector((p.x * fold, p.y * (1 + .25 * noise.noise(Vector(n) * 3 + Vector((5, 0, 0)))), p.z * fold))
    look(**finish)
    soft(r, (.03, -.1, .02), (.3, .17, .27), lambda p: mix("#f178ad", "#d9548f", step(.25, -.3, p.z + .2 * noise.noise(Vector(p) * 5))), chewed, det=7)
    for at, far, _s in lobes[::2]:  # strings pulled from the wad out to the flaps
        d = Vector((math.cos(at), 0, math.sin(at)))
        a, b = d * .24 + Vector((0, -.08, 0)), d * (.6 * (1 + far) * .78) + Vector((0, -.04, 0))
        mid = a.lerp(b, .5) + Vector((0, -.05, -.04))
        look(**finish)
        sweep(r, [a, a.lerp(mid, .5), mid, mid.lerp(b, .5), b], [.05, .022, .014, .02, .045], "#f283b4", n=40, seg=16)


def web():
    """A spider's web across a corner (the corner is top left): silk spokes, sagging rings, beads of dew."""
    r = root()
    rnd = random.Random(4)
    silk = dict(rough=.35, spec=.6, sss=.6, glow=.25)
    corner = Vector((-1.0, 0, 1.0))
    angles = [math.radians(a) for a in (0, 12, 25, 38, 52, 65, 78, 90)]  # from along the top edge round to down the side
    way = lambda a: Vector((math.cos(a), 0, -math.sin(a)))
    for a in angles:
        look(**silk)
        sweep(r, [corner, corner + way(a) * 1.0, corner + way(a) * 2.02], [.011, .011, .011], "#f4f7fb", n=8, seg=8)
    for ring in range(1, 11):
        d = .19 * ring + .02 * (ring % 2)
        for a, b in zip(angles, angles[1:]):
            m = (a + b) / 2
            p0, p1, p2 = corner + way(a) * d, corner + way(m) * d * .9, corner + way(b) * d
            look(**silk)
            sweep(r, [p0, p1, p2], [.008, .008, .008], "#f4f7fb", n=10, seg=8)
            if rnd.random() < .5:  # dew
                look(rough=.02, spec=1, coat=1, sss=.9)
                t = rnd.uniform(.2, .8)
                q = p0.lerp(p1, t * 2) if t < .5 else p1.lerp(p2, t * 2 - 1)
                s = rnd.uniform(.014, .024)
                soft(r, q, (s, s, s), "#dff0ff", det=4)


def alarm():
    """A twin-bell alarm clock: red enamel case, brass bells and hammer, a white face."""
    r = root(turn=(0, 0, .25))
    look(rough=.25, spec=.6, coat=.6)
    turned(r, (0, 0, 0), [(0, -.2), (.6, -.2), (.66, -.16), (.68, 0), (.66, .16), (.6, .2), (0, .2)], "#d2281e", seg=128, rows=48).rotation_euler = (math.pi / 2, 0, 0)
    look(**CHROME)
    turned(r, (0, 0, .2), [(.57, 0), (.63, .01), (.63, .03), (.57, .04)], "#dfe3e8", seg=128, rows=12, caps=False).rotation_euler = (math.pi / 2, 0, 0)
    look(rough=.5, spec=.3)
    face = turned(r, (0, 0, .2), [(0, 0), (.57, 0), (.57, .012), (0, .014)], "#fbf8ef", seg=96, rows=8)
    face.rotation_euler = (math.pi / 2, 0, 0)
    for k in range(12):  # the hour marks
        a = k / 12 * math.tau
        look(rough=.4)
        soft(r, (math.sin(a) * .47, -.23, math.cos(a) * .47), (.022, .01, .05 if k % 3 == 0 else .03), "#22242c", det=4).rotation_euler = (0, a, 0)
    for a, long, wide in ((-1.05, .3, .028), (.5, .42, .02)):  # the hands: ten past ten
        look(rough=.3)
        h = soft(r, (math.sin(a) * long / 2, -.24, math.cos(a) * long / 2), (wide, .01, long / 2), "#22242c", det=4)
        h.rotation_euler = (0, a, 0)
    look(**CHROME)
    soft(r, (0, -.25, 0), (.04, .02, .04), "#dfe3e8", det=4)
    for side in (-1, 1):
        b = bone("bell", r, (side * .42, 0, .66))
        b.rotation_euler = (0, side * .5, 0)
        look(**BRASS)
        turned(b, (0, 0, 0), [(0, .2), (.12, .19), (.22, .12), (.27, .0), (.28, -.05), (.25, -.05), (.2, .08), (0, .15)], "#e2b04a", seg=96, rows=48)
        look(**CHROME)
        limb(b, [(0, 0, -.05), (0, 0, -.22)], [.03, .03], "#c9ced6")
        look(rough=.3, spec=.5, coat=.5)
        limb(r, [(side * .34, 0, -.5), (side * .52, 0, -.78)], [.05, .04], "#d2281e")  # a foot
        look(**CHROME)
        soft(r, (side * .53, 0, -.8), (.06, .06, .05), "#dfe3e8", det=4)
    look(**CHROME)
    limb(r, [(0, 0, .66), (0, 0, .9)], [.025, .025], "#c9ced6")  # the hammer between the bells
    look(**BRASS)
    soft(r, (0, 0, .93), (.07, .07, .06), "#e2b04a", det=5)
    look(**CHROME)
    limb(r, [(-.3, 0, .88), (0, 0, 1.06), (.3, 0, .88)], [.022, .022, .022], "#c9ced6", n=24)  # the carry handle


def bell():
    """A brass doorbell bell with its clapper."""
    r = root(turn=(0, .12, 0))
    look(**BRASS)
    turned(r, (0, 0, 0), [(0, .62), (.1, .62), (.2, .56), (.3, .38), (.36, .05), (.44, -.3), (.62, -.5), (.66, -.56), (.6, -.56),
                         (.5, -.46), (.38, -.26), (.3, .05), (.24, .36), (.1, .5), (0, .52)], "#e0ab3e", seg=128, rows=120)
    look(**BRASS)
    turned(r, (0, 0, .62), [(0, 0), (.07, 0), (.1, .06), (.07, .14), (0, .15)], "#e0ab3e", seg=48, rows=24)
    look(**CHROME)
    limb(r, [(0, 0, .3), (.03, 0, -.5)], [.025, .025], "#c9ced6")
    look(**BRASS)
    soft(r, (.035, 0, -.6), (.11, .11, .11), "#c9952e", det=5)


def duck():
    """A rubber duck: glossy yellow, an orange bill, a black eye with a light in it."""
    r = root(turn=(0, 0, -.5))
    rubber = dict(rough=.3, spec=.6, coat=.5, sss=.4)
    look(**rubber)
    soft(r, (0, 0, -.2), (.62, .46, .42), "#ffd21e",
         lambda n, p: Vector((p.x * (1 + .25 * max(0, -n.x) ** 2 * (1 if n.z > -.2 else .5)), p.y, p.z + .22 * max(0, -n.x) ** 3)), det=7)  # the tail lifts
    look(**rubber)
    soft(r, (.3, 0, .36), (.33, .31, .31), "#ffd21e", det=7)
    look(rough=.35, spec=.5, coat=.4, sss=.3)
    soft(r, (.62, 0, .3), (.2, .15, .07), "#f28a1c", lambda n, p: Vector((p.x, p.y * (1 - .3 * max(0, n.x)), p.z + .03 * max(0, n.x))), det=6)
    look(rough=.35, spec=.5, coat=.4, sss=.3)
    soft(r, (.6, 0, .25), (.16, .13, .04), "#e07a12", det=5)
    for side in (-1, 1):
        look(rough=.05, spec=1, coat=1)
        soft(r, (.47, side * .24, .44), (.05, .03, .055), "#101014", det=5)
        look(**rubber)
        soft(r, (-.05, side * .4, -.12), (.34, .1, .2), "#ffc814", lambda n, p: Vector((p.x, p.y, p.z + .1 * max(0, -n.x))), det=6)  # a wing


def knocker():
    """A brass door knocker: a round back plate, a heavy ring hanging from its hinge, the stud it strikes."""
    r = root(turn=(0, 0, .3))
    look(**BRASS)
    plate = bone("plate", r, (0, .02, .42))
    plate.rotation_euler = (math.pi / 2, 0, 0)  # its top faces the camera
    turned(plate, (0, 0, 0), [(0, -.05), (.3, -.05), (.34, -.02), (.34, .02), (.27, .05), (.2, .09), (0, .1)], "#d9a63e", seg=128, rows=40)
    look(**BRASS)
    soft(r, (0, -.12, .42), (.12, .1, .1), "#e2b04a", det=6)  # the hinge
    ring = [Vector((math.sin(a) * .44, -.14 - .05 * (1 - math.cos(a)) / 2, -.02 + math.cos(a) * .44)) for a in (k / 32 * math.tau for k in range(33))]
    look(**BRASS)
    sweep(r, ring, [.06 + .025 * (1 - math.cos(k / 32 * math.tau)) / 2 for k in range(33)], "#e2b04a", n=128, seg=32)  # heavier at the bottom
    look(**BRASS)
    soft(r, (0, -.2, -.47), (.12, .09, .1), "#e2b04a", det=6)  # the knob that knocks
    look(**BRASS)
    stud = bone("stud", r, (0, .02, -.5))
    stud.rotation_euler = (math.pi / 2, 0, 0)
    turned(stud, (0, 0, 0), [(0, -.04), (.13, -.04), (.16, 0), (.12, .05), (0, .07)], "#c9942e", seg=96, rows=24)


def phone():
    """An old desk phone: a glossy body that leans back, a dial with its ten finger holes, the handset across the top
    and its curly cord."""
    r = root(turn=(-.12, 0, .35))
    shell = dict(rough=.16, spec=.7, coat=.8)
    blue = "#2f6fc0"

    def body(n, p):
        lean = 1 - .34 * max(0, p.z + .1)  # narrower toward the top
        z = max(p.z, -.26) if n.z < 0 else p.z  # a flat foot
        return Vector((p.x * lean, p.y * lean + .1 * max(0, p.z), z))
    look(**shell)
    soft(r, (0, 0, -.3), (.66, .5, .46), blue, body, det=7)
    look(rough=.3, spec=.5, coat=.4)
    dial = bone("dial", r, (0, -.4, -.16))
    dial.rotation_euler = (math.pi / 2 - .32, 0, 0)  # on the front, leaning back with it
    turned(dial, (0, 0, 0), [(0, -.03), (.25, -.03), (.27, 0), (.25, .03), (0, .035)], "#f4efe2", seg=128, rows=24)
    for k in range(10):  # the finger holes
        a = math.radians(-60 + k * 30)
        look(rough=.5)
        soft(dial, (math.sin(a) * .18, math.cos(a) * .18, .03), (.034, .034, .012), "#1a2740", det=4)
    look(**shell)
    soft(dial, (0, 0, .035), (.09, .09, .02), blue, det=5)
    for side in (-1, 1):  # the cradle
        look(**shell)
        soft(r, (side * .3, .08, .17), (.1, .2, .12), blue, det=6)
    hand = [Vector((x, .1, .3 + .1 * (1 - (x / .68) ** 2))) for x in (-.68, -.45, -.2, 0, .2, .45, .68)]
    look(**shell)
    sweep(r, hand, [.1, .085, .08, .08, .08, .085, .1], blue, n=64, seg=32)
    for side in (-1, 1):
        look(**shell)
        soft(r, (side * .7, .1, .24), (.19, .19, .15), blue, lambda n, p: Vector((p.x, p.y, max(p.z, -.09))), det=6)
    coil = [Vector((-.74 - .012 * k + .05 * math.cos(k * 1.3), .1 + .05 * math.sin(k * 1.3), .1 - .022 * k)) for k in range(30)]
    look(rough=.4, spec=.4)
    sweep(r, coil, [.02] * 30, "#1a2740", n=240, seg=12)


def mosquito():
    """A mosquito, close up: a humped body, a long striped tail, big eyes, the needle, six long bent legs and two
    clear wings held up."""
    r = root(turn=(0, 0, -.25))
    bug = dict(rough=.45, spec=.4, sss=.2, bump=.15, grain=14)
    look(**bug)
    soft(r, (.1, 0, .1), (.26, .2, .22), "#4b3a30", det=6)  # the humped middle
    stripes = lambda p: "#2c211b" if int((p.x + 2) * 11) % 2 else "#b79a78"
    look(**bug)
    soft(r, (-.48, 0, .02), (.46, .11, .11), stripes, lambda n, p: Vector((p.x, p.y * (1 - .3 * max(0, -n.x)), p.z - .12 * max(0, -n.x) ** 2)), det=6)
    look(**bug)
    soft(r, (.42, 0, .2), (.13, .13, .12), "#3a2c24", det=6)  # the head
    for side in (-1, 1):
        look(rough=.08, spec=1, coat=1)
        soft(r, (.47, side * .09, .24), (.075, .06, .085), "#7a1d16", det=5)  # an eye
        look(**bug)
        limb(r, [(.5, side * .04, .28), (.62, side * .1, .42), (.78, side * .14, .44)], [.012, .009, .005], "#2c211b")  # a feeler
        look(rough=.25, spec=.5, sss=.9, coat=.3)
        wing = blade(r, (.02, side * .1, .28), (-.9 * side * 0 - .15, -1.05, side * .28), .95, lambda t: .17 * math.sin(math.pi * min(1, t * 1.02)) ** .6,
                     "#cfe4ee", cup=.05, curl=.05, fold=.02, thick=.006)
        for k, (x, reach, foot) in enumerate(((.22, .5, .34), (.08, .62, .0), (-.06, .6, -.42))):  # legs: up to a knee, then down
            look(**bug)
            limb(r, [(x, side * .14, .0), (x + foot * .4, side * (.14 + reach * .6), .28), (x + foot, side * (.14 + reach), -.62)],
                 [.022, .014, .008], "#2c211b", n=32)
    look(rough=.3, spec=.5)
    limb(r, [(.52, 0, .16), (.74, 0, -.02), (.98, 0, -.3)], [.02, .012, .004], "#1c1512", n=32)  # the needle


def record():
    """A vinyl record: fine grooves that catch the light, a red label."""
    r = root(turn=(-1.05, 0, .25))
    def vinyl(p):
        d = math.hypot(p.x, p.y)
        if d < .32:
            return "#d93030" if d < .3 else "#f3ead2"
        if d > .94 or abs(d - .55) < .008 or abs(d - .74) < .008:
            return "#050506"  # the smooth rim and the gaps between tracks
        return "#101013" if int(d * 150) % 2 else "#1c1c21"  # grooves
    def grooves(a, t, rad, z):
        return rad, z + (.0016 * math.sin(rad * 520) if .34 < rad < .93 and z > 0 else 0)
    look(rough=.2, spec=.8, coat=.4, sss=0)
    turned(r, (0, 0, 0), [(0, -.012), (.98, -.012), (1.0, 0), (.98, .012), (.33, .012), (.3, .016), (.03, .016), (0, .016)], vinyl, seg=160, rows=900, push=grooves)
    look(**CHROME)
    turned(r, (0, 0, .016), [(0, 0), (.035, 0), (.035, .03), (0, .03)], "#dfe3e8", seg=32, rows=8)


def siren():
    """A red beacon light: a glowing ribbed dome on a chrome base."""
    r = root()
    ribs = lambda a, t, rad, z: (rad * (1 + .02 * math.sin(a * 28)), z)
    look(rough=.06, spec=1, coat=1, sss=.6, glow=.35)
    turned(r, (0, 0, -.3), [(0, 0), (.46, 0), (.47, .1), (.46, .5), (.4, .74), (.26, .9), (0, .96)], "#e21208", seg=168, rows=96, push=ribs)
    look(**CHROME)
    turned(r, (0, 0, -.52), [(0, 0), (.6, 0), (.62, .04), (.62, .16), (.56, .22), (0, .22)], "#dfe3e8", seg=128, rows=40)
    look(rough=.5)
    turned(r, (0, 0, -.6), [(0, 0), (.64, 0), (.64, .08), (0, .08)], "#1c1d22", seg=96, rows=8)


ITEMS = {"tar": (splat(3, "#060608", "#1c1c22", TAR, arms=6, body=.5), 512, 512, 2.8, 0), "tarsheet": (tar, 512, 512, 3.3, -.4),
         **{f"ink{n}": (splat(20 + n, "#0a0c22", "#2c3470", INK, arms=13, body=.46), 512, 512, 2.5, 0) for n in range(3)},
         "gum": (gum, 512, 512, 2.2, 0), "web": (web, 512, 512, 2.04, 0),
         "alarm": (alarm, 512, 512, 2.4, .6), "bell": (bell, 512, 512, 1.7, .3), "duck": (duck, 512, 512, 1.9, 1.2),
         "record": (record, 512, 512, 2.2, 0), "knock": (knocker, 512, 512, 2.2, .3), "phone": (phone, 512, 512, 2.3, 1.2),
         "mosquito": (mosquito, 512, 512, 2.4, .9), "siren": (siren, 512, 512, 1.6, .8)}

for name, (make, w, h, scale, above) in ITEMS.items():
    if WANT and name not in WANT:
        continue
    scene(w, h, scale, above)
    make()
    shoot(f"{OUT}/{name}.png")
    print(name, "done", flush=True)
