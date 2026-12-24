"""Acorn Toss's meme props and scare bits, finished like the real things (finish.py: real materials and soft lights, no
ink line).

    python props.py <out dir> [name ...]

<name>.png, each cropped later by the packer. Front view (or a little from above for the crown, the drums and the horn)."""
import math, os, random, sys
from kit import *
from parts import soft, limb
from forms import leaf, squarish
from finish import look, scene as lit, turned, blade, sweep

OUT = sys.argv[1] if len(sys.argv) > 1 else "/tmp/thr/props"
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


GOLD = dict(rough=.22, spec=.6, metal=1, sss=0, bump=.06, grain=25)
CHROME = dict(rough=.12, spec=.8, metal=1, sss=0)


# The memes ------------------------------------------------------------------------------------------------------

def shades():
    """Sunglasses: thick glossy black frames, dark lenses, the arms folded back out of sight."""
    r = root(turn=(.10, 0, 0))
    def rim(a):  # one lens's outline: wide at the brow, rounder below
        q = 3.4
        k = (abs(math.cos(a)) ** q + abs(math.sin(a)) ** q) ** (-1 / q)
        x, z = math.cos(a) * k, math.sin(a) * k
        return x * .44 * (1 + .10 * z), z * .30 * (1 - .05 * x) - .02
    for side in (-1, 1):
        o = bone("lens", r, (side * .52, 0, 0))
        o.scale = (side, 1, 1)
        path = [(rim(a)[0], 0, rim(a)[1]) for a in [i / 72 * math.tau for i in range(73)]]
        look(rough=.12, spec=.7, coat=.6, sss=0)
        sweep(o, path, [.045] * 2, "#101014", n=288, seg=16)
        def glass(n, p):
            a = math.atan2(n.z, n.x)
            rho = min(1.0, math.hypot(n.x, n.z))
            x, z = rim(a)
            return Vector((x * rho, (-.03 if n.y < 0 else .01) * (1 - rho ** 2), z * rho))
        look(rough=.03, spec=1, coat=1, sss=0, metal=.3)
        soft(o, (0, 0, 0), (1, 1, 1), lambda p: mix("#0a0c12", "#28303f", step(.1, -.3, p.z)), glass, det=6)
        look(**CHROME)
        soft(o, (.40, -.045, .17), (.022, .012, .022), "#c8ccd4", det=4)  # the hinge pin
        look(rough=.12, spec=.7, coat=.6, sss=0)
        sweep(o, [(.44, 0, .16), (.50, .02, .16), (.54, .12, .15), (.55, .5, .13)], [.045, .04, .035, .03], "#101014", n=24, seg=14)  # the arm
    look(rough=.12, spec=.7, coat=.6, sss=0)
    sweep(r, [(-.12, 0, .10), (-.06, -.02, .16), (0, -.03, .18), (.06, -.02, .16), (.12, 0, .10)], [.045, .04, .038, .04, .045], "#101014", n=32, seg=16)


def clown():
    """A clown's nose: a ball of red foam."""
    r = root()
    look(rough=.55, spec=.35, sss=.5, bump=.5, grain=260)
    soft(r, (0, 0, 0), (.5, .5, .5), lambda p: mix("#e8281e", "#c4140f", .5 + .5 * noise.noise(Vector(p) * 5)), det=7)


def party():
    """A party hat: a shiny card cone with spiral stripes, a frilled rim, a pom-pom."""
    r = root(turn=(0, .18, 0))
    r.location = (0, 0, -.08)
    def stripes(p):
        a = math.atan2(p.y, p.x)
        band = ((p.z * 2.6 + a / math.tau) * 3) % 3
        return ("#ffcf3a", "#ff4f8f", "#3f7bff")[int(band)]
    look(rough=.25, spec=.6, sss=0, metal=.55, coat=.3)
    turned(r, (0, 0, 0), [(.47, -.56), (.36, -.30), (.24, 0), (.12, .30), (.02, .58), (0, .60)], stripes, seg=320, rows=300)
    look(rough=.5, spec=.4, metal=.6)
    turned(r, (0, 0, 0), [(.47, -.57), (.53, -.60), (.47, -.62)], "#ffe9a0", seg=192, rows=12,
           push=lambda a, t, rad, z: (rad, z + .03 * math.sin(a * 30) * math.sin(math.pi * t)))  # the frill
    rnd = random.Random(4)
    pom = bone("pom", r, (0, 0, .66))
    look(rough=.9, spec=.1, sss=.5)
    soft(pom, (0, 0, 0), (.09, .09, .09), "#f4c93a", det=4)
    for _ in range(360):  # the pom-pom: short strands of tinsel
        d = Vector((rnd.gauss(0, 1), rnd.gauss(0, 1), rnd.gauss(0, 1))).normalized()
        e = (d + Vector((rnd.gauss(0, .25), rnd.gauss(0, .25), rnd.gauss(0, .25)))).normalized()
        look(rough=.3, spec=.7, metal=.7)
        limb(pom, [tuple(d * .07), tuple(d * .11 + e * .03), tuple(d * .12 + e * rnd.uniform(.05, .08))], [.006, .005, .003],
             rnd.choice(("#ffd84a", "#ffe9a0", "#f4b82a")), n=5, seg=6)


def crown():
    """A gold crown: a round band, five points with pearls, jewels set round it."""
    r = root(turn=(0, 0, .31))
    R = .80
    def wall(a, t, rad, z):  # the top edge rises to five rounded points
        h = .55 + .45 * abs(math.cos(a * 2.5)) ** .7
        return rad * (1 + .10 * max(0, z + .30)), -.30 + (z + .30) * h
    gold = lambda p: mix("#ffd24a", "#e8ae1e", .5 + .5 * noise.noise(Vector(p) * 7))
    look(**GOLD)
    turned(r, (0, 0, 0), [(R, -.30), (R + .012, -.10), (R + .015, .20), (R + .012, .50), (R - .012, .50), (R - .015, .20), (R - .012, -.10), (R - .02, -.30)],
           gold, seg=360, rows=80, push=wall, caps=False)
    for z, w in ((-.30, .045), (-.05, .03)):  # the band's rolled edges
        look(**GOLD)
        turned(r, (0, 0, z), [(R + .02 + math.cos(a) * w, math.sin(a) * w) for a in [i / 12 * math.tau for i in range(13)]], gold, seg=160, rows=24,
               push=lambda a, t, rad, zz: (rad * (1 + .10 * max(0, zz + .30)), zz), caps=False)
    gems = ("#d81e3a", "#1e6fe0", "#1eb86a", "#d81e3a", "#8a3ad8", "#1e6fe0", "#1eb86a", "#d81e3a", "#8a3ad8", "#1e6fe0")
    for i in range(10):
        a = i / 10 * math.tau
        o = bone("gem", r, (math.cos(a) * (R + .035), math.sin(a) * (R + .035), -.175))
        o.rotation_euler = (0, 0, a)
        look(**GOLD)
        soft(o, (0, 0, 0), (.03, .085, .075), gold, det=4)  # its setting
        look(rough=.03, spec=1, coat=1, sss=.6)
        soft(o, (.02, 0, 0), (.035, .065, .055), gems[i], det=5)
    for i in range(5):
        a = i / 5 * math.tau
        look(rough=.15, spec=.7, sss=.6, coat=.8)
        soft(r, (math.cos(a) * (R + .06), math.sin(a) * (R + .06), .245), (.07, .07, .07), "#fbf6ea", det=5)  # a pearl on each point
    look(rough=.9, spec=.05, sss=.3, bump=.5, grain=300)  # the velvet cap inside
    turned(r, (0, 0, 0), [(R - .03, -.25), (R - .02, 0), (R * .8, .20), (R * .4, .30), (0, .32)], lambda p: mix("#a8142e", "#7a0c20", .5 + .5 * noise.noise(Vector(p) * 4)),
           seg=96, rows=32)


def stache():
    """A handlebar mustache: hundreds of hairs combed out from the middle, the ends waxed into curls."""
    r = root()
    rnd = random.Random(3)
    spine = [(0, 0, .02), (.25, 0, .02), (.5, 0, -.04), (.75, 0, -.02), (.92, 0, .1), (.95, 0, .24), (.84, 0, .3), (.76, 0, .22)]
    thick = [.16, .16, .13, .09, .06, .045, .035, .028]
    path = spline(spine, 28)
    look(rough=.6, spec=.2)
    for side in (-1, 1):  # what's under the hair
        sweep(r, [(side * x, y + .02, z) for x, y, z in spine], [t * .8 for t in thick], "#2a160b", n=60, seg=20)
    for side in (-1, 1):
        for _ in range(900):
            a, d = rnd.uniform(0, math.tau), math.sqrt(rnd.random())
            start = rnd.choice((0, 0, 0, 1, 2, 4, 7, 10))
            stop = min(28, start + rnd.randint(12, 28))
            pts = []
            wob, ph = rnd.uniform(.0, .012), rnd.uniform(0, 6)
            for j in range(start, stop + 1):
                t = j / 28 * (len(thick) - 1)
                k = min(int(t), len(thick) - 2)
                w = (thick[k] + (thick[k + 1] - thick[k]) * (t - k)) * d
                p = path[j]
                pts.append((side * (p.x - .035 * (1 - j / 28)), p.y - abs(math.sin(a)) * w * .9 * (1 if math.sin(a) < 0 else -.5), p.z + math.cos(a) * w + wob * math.sin(j * .7 + ph)))
            look(rough=.4, spec=.45, sss=.1)
            limb(r, pts, [.0075, .007, .003], rnd.choice(("#5a3218", "#4a2812", "#6e4222", "#3a1e0c", "#7a4c28")), n=len(pts) * 2, seg=6)


def googly():
    """A googly eye: a white card back under a clear plastic dome."""
    r = root()
    look(rough=.5, spec=.3)
    turned(r, (0, 0, 0), [(0, -.02), (.5, -.02), (.5, .02), (0, .02)], "#e9e9ee", seg=128, rows=8).rotation_euler = (math.pi / 2, 0, 0)
    look(rough=.04, spec=1, coat=1, sss=.2)
    soft(r, (0, -.03, 0), (.47, .12, .47), "#ffffff", det=6)


def pupil():
    r = root()
    look(rough=.06, spec=1, coat=1)
    soft(r, (0, 0, 0), (.5, .14, .5), "#08080c", det=6)


def airhorn():
    """An air horn: a white aerosol can with a red label, a red plastic horn on top."""
    r = root(turn=(0, 0, -.8))
    r.location = (-.2, 0, -.1)
    def can(p):
        z = p.z
        if -.62 < z < -.02:
            a = math.atan2(p.y, p.x)
            return "#e0251d" if abs(((z + .32) * 6 + a * 0) % 1 - .5) < .9 and (-.55 < z < -.09) else "#f4f4f4"
        return "#e8eaee"
    look(rough=.3, spec=.6, coat=.4, metal=.3)
    turned(r, (0, 0, 0), [(0, -.80), (.28, -.80), (.31, -.78), (.32, -.74), (.32, .10), (.31, .14), (.22, .22), (.13, .245), (0, .25)], can, seg=128, rows=160)
    for z in (-.76, .12):
        look(**CHROME)
        turned(r, (0, 0, z), [(.315 + math.cos(a) * .018, math.sin(a) * .018) for a in [i / 10 * math.tau for i in range(11)]], "#d8dce2", seg=128, rows=20, caps=False)
    for z in (-.55, -.09):  # the label's white stripes
        look(rough=.3, spec=.6, coat=.4)
        turned(r, (0, 0, z), [(.322, -.02), (.324, 0), (.322, .02)], "#ffffff", seg=128, rows=4, caps=False)
    red = lambda p: mix("#e0251d", "#c21610", .5 + .5 * noise.noise(Vector(p) * 3))
    plastic = dict(rough=.28, spec=.5, coat=.3, sss=.2)
    look(**plastic)
    turned(r, (0, 0, .24), [(0, 0), (.14, 0), (.15, .03), (.15, .16), (.12, .20), (0, .21)], red, seg=64, rows=32)  # the valve housing
    look(**plastic)
    soft(r, (-.02, 0, .47), (.10, .09, .05), "#2a2a30", det=5)  # the button
    h = bone("horn", r, (.10, 0, .36))
    h.rotation_euler = (0, math.pi / 2 - .12, 0)  # pointing out to the side, tipped up a little
    look(**plastic)
    turned(h, (0, 0, 0), [(.06, 0), (.065, .15), (.08, .40), (.12, .62), (.20, .80), (.32, .92), (.345, .945), (.33, .95), (.19, .82), (.11, .64), (.07, .42), (.05, .2)],
           red, seg=128, rows=120, caps=False)
    look(**plastic)
    turned(h, (0, 0, .945), [(.335 + math.cos(a) * .018, math.sin(a) * .018) for a in [i / 10 * math.tau for i in range(11)]], red, seg=128, rows=20, caps=False)


def drums():
    """A snare drum with its sticks, and a cymbal on a stand."""
    r = root(turn=(0, 0, .25))
    d = bone("drum", r, (-.15, 0, -.3))
    def sparkle(p):
        v = Vector(p) * 70
        h = (int(v.x) * 73856093 ^ int(v.y) * 19349663 ^ int(v.z) * 83492791) & 255
        return mix("#c8181e", "#ff5a50", h / 255)
    look(rough=.2, spec=.7, coat=.8, metal=.5)
    turned(d, (0, 0, 0), [(0, -.19), (.59, -.19), (.60, -.18), (.60, .18), (.59, .19), (0, .19)], sparkle, seg=192, rows=60)
    for z in (-.20, .20):  # chrome hoops
        look(**CHROME)
        turned(d, (0, 0, z), [(.60, -.03), (.63, -.03), (.635, 0), (.63, .03), (.60, .03)], "#dfe3ea", seg=192, rows=16, caps=False)
    look(rough=.6, spec=.3, sss=.4)
    turned(d, (0, 0, .215), [(0, 0), (.60, 0), (.605, .01), (0, .012)], "#f6f3ea", seg=128, rows=8)  # the head
    for k in range(10):  # lugs and their rods
        a = k / 10 * math.tau
        x, y = math.cos(a) * .625, math.sin(a) * .625
        look(**CHROME)
        limb(d, [(x, y, -.22), (x, y, .22)], [.012, .012], "#dfe3ea", n=8, seg=10)
        look(**CHROME)
        soft(d, (x * .99, y * .99, 0), (.04, .04, .07), "#cfd3da", det=4)
    look(**CHROME)
    limb(r, [(.75, 0, -1.0), (.75, 0, -.2), (.75, 0, .5)], [.03, .026, .02], "#cfd3da", n=20, seg=16)  # the cymbal's stand
    for a in (0, 2.1, 4.2):
        look(**CHROME)
        limb(r, [(.75, 0, -.85), (.75 + .32 * math.cos(a), .32 * math.sin(a), -1.3)], [.022, .022], "#cfd3da", n=6, seg=12)
        look(rough=.8, spec=.1)
        soft(r, (.75 + .33 * math.cos(a), .33 * math.sin(a), -1.31), (.04, .04, .03), "#17171a", det=4)
    c = bone("cymbal", r, (.75, 0, .52))
    c.rotation_euler = (.12, .1, 0)
    def bronze(p):
        rad = math.hypot(p.x, p.y)
        return mix("#e8c060", "#c89a34", .5 + .5 * math.sin(rad * 240))
    look(rough=.25, spec=.7, metal=1, bump=.08, grain=12)
    turned(c, (0, 0, 0), [(0, .06), (.05, .058), (.10, .035), (.14, .012), (.30, .0), (.52, -.03), (.522, -.035), (.30, -.008), (.14, .004), (.10, .027), (0, .05)],
           bronze, seg=192, rows=120, push=lambda a, t, rad, z: (rad, z + .0015 * math.sin(rad * 240)))
    look(**CHROME)
    soft(c, (0, 0, .08), (.035, .035, .03), "#cfd3da", det=4)  # the wing nut
    wood = lambda p: mix("#e8c48a", "#d2a868", .5 + .5 * noise.noise(Vector((p.x * 40, p.y * 40, p.z * 4))))
    for a, at in ((-.6, (-.55, -.2, .35)), (.7, (.25, -.2, .45))):  # sticks
        b = bone("stick", r, at)
        b.rotation_euler = (0, a, 0)
        look(rough=.5, spec=.3, coat=.2, bump=.15, grain=60)
        turned(b, (0, 0, 0), [(0, .46), (.033, .45), (.035, .0), (.03, -.30), (.018, -.42), (.022, -.44), (.034, -.47), (.03, -.50), (0, -.51)], wood, seg=32, rows=80)


def cloud():
    """A rain cloud: heaped, soft, dark underneath."""
    r = root()
    rnd = random.Random(2)
    grey = lambda p: mix("#aab2c0", "#4a5466", step(.30, -.32, p.z + .1 * noise.noise(Vector(p) * 3)))
    puffs = [(-.6, -.05, .32), (-.25, .2, .42), (.2, .28, .46), (.62, .05, .34), (.0, -.1, .4), (-.85, -.15, .22), (.88, -.12, .22),
             (-.45, -.12, .3), (.4, -.1, .32), (-.05, .42, .26), (.42, .40, .24), (-.42, .34, .24)]
    for x, z, s in puffs:
        look(rough=1, spec=0, sss=1.0, bump=.35, grain=14)
        soft(r, (x, rnd.uniform(-.08, .08), z), (s, s * .75, s * .9), grey,
             lambda n, p, o=rnd.random() * 30: p * (1 + .16 * noise.noise(Vector(n) * 2.2 + Vector((o, 0, 0))) + .07 * noise.noise(Vector(n) * 5 + Vector((0, o, 0)))), det=6)


def drop():
    r = root()
    look(rough=.03, spec=1, coat=1, sss=.9)
    soft(r, (0, 0, 0), (.3, .3, .42), lambda p: mix("#bfe4ff", "#4a9ae6", step(.2, -.35, p.z)),
         lambda n, p: Vector((p.x * (1 - .85 * max(0, n.z) ** 1.6), p.y * (1 - .85 * max(0, n.z) ** 1.6), p.z)), det=6)


def confetti(c):
    def make():  # a scrap of foil paper
        r = root(turn=(.3, .5, .2))
        look(rough=.25, spec=.7, metal=.6)
        soft(r, (0, 0, 0), (.5, .03, .25), c, lambda n, p: squarish(8)(n, p) + Vector((0, .10 * (p.x / .5) ** 2, 0)), det=5)
    return make


ITEMS = {"shades": (shades, 768, 256, 2.4, 0), "clown": (clown, 256, 256, 1.15, 0), "party": (party, 384, 512, 1.8, .6),
         "crown": (crown, 512, 384, 2.2, 3.0), "stache": (stache, 512, 256, 2.3, 0), "googly": (googly, 256, 256, 1.12, 0),
         "pupil": (pupil, 128, 128, 1.1, 0), "airhorn": (airhorn, 512, 512, 2.4, .8), "drums": (drums, 512, 512, 2.9, 2.0),
         "cloud": (cloud, 512, 320, 2.3, 0), "drop": (drop, 64, 96, 1.0, 0)}
for n, c in enumerate(("#f6c445", "#f06292", "#5a7df0", "#4fd88f", "#ff8a3d")):
    ITEMS[f"confetti{n}"] = (confetti(c), 64, 64, 1.2, 0)

for name, (make, w, h, scale, above) in ITEMS.items():
    if WANT and name not in WANT:
        continue
    scene(w, h, scale, above)
    make()
    shoot(f"{OUT}/{name}.png")
    print(name, "done", flush=True)
