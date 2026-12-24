"""Acorn Toss's meme props and scare bits, in the critters' cartoon paint (kit.cel, an ink line round each shape).

    python props.py <out dir> [name ...]

<name>.png, each cropped later by the packer. Front view (or a little from above for the drums and the horn)."""
import math, os, random, sys
from kit import *
from parts import soft, limb, outline_shape, inked
from forms import ring, squarish, beads

OUT = sys.argv[1] if len(sys.argv) > 1 else "/tmp/thr/props"
WANT = sys.argv[2:]
os.makedirs(OUT, exist_ok=True)


def scene(w, h, scale, above=0.0):
    s = reset(max(w, h), 16)
    s.render.resolution_x, s.render.resolution_y = w, h
    s.cycles.max_bounces = 0
    s.cycles.transparent_max_bounces = 16
    for l in list(bpy.data.lights):
        bpy.data.lights.remove(l)
    cam = s.camera
    cam.data.ortho_scale = scale
    cam.location = (0, -10, above)
    cam.rotation_euler = (Vector((0, 0, 0)) - cam.location).to_track_quat("-Z", "Y").to_euler()
    return s


def root(turn=(0, 0, 0)):
    r = bone("root")
    r.rotation_euler = turn
    return r


def cyl(rz, q=10.0, taper=0.0):
    """A ball pushed out to a can with flat ends (taper: how much it narrows to the top, 1 a point)."""
    def shape(n, p):
        k = ((n.x * n.x + n.y * n.y) ** (q / 2) + abs(n.z) ** q) ** (1 / q)
        b = p / k
        f = 1 - taper * (b.z / rz + 1) / 2
        return Vector((b.x * f, b.y * f, b.z))
    return shape


def shine(par, at, size, c="#ffffff"):
    soft(par, at, size, c, det=3, w=0)


# The memes ------------------------------------------------------------------------------------------------------

SHADES = ("XXXXXXXXXXXXXXXXXXXXXX",
          "XXXXXXXXXXXXXXXXXXXXXX",
          "..XWWXXXXX..XWWXXXXX..",
          "..XXWWXXXX..XXWWXXXX..",
          "...XXXXXX....XXXXXX...",
          "....XXXX......XXXX....")


def shades():
    """Pixel shades, but solid: glossy black blocks with a bevel, the glints white blocks set in."""
    r = root(turn=(.12, 0, 0))
    k = .1
    for row, line in enumerate(SHADES):
        for col, ch in enumerate(line):
            if ch == ".":
                continue
            at = ((col - 10.5) * k, 0, (2.5 - row) * k)
            colour = "#fdfdfb" if ch == "W" else (lambda p: mix("#3a3a46", "#0d0d12", step(.25, -.3, p.z)))
            soft(r, at, (k * .56, k * .5, k * .56), colour, squarish(24), det=4, w=0)  # one ink line round all: the packer
    for x, z in ((-.62, .26), (.48, .26)):  # a sweep of light across each lens
        shine(r, (x, -.07, z), (.05, .01, .03), "#8a8a9c")


def clown():
    r = root()
    soft(r, (0, 0, 0), (.5, .5, .5), lambda p: mix("#ff5a4c", "#b3121a", step(.25, -.45, p.z)), det=6)
    shine(r, (-.18, -.44, .2), (.12, .03, .08))
    shine(r, (-.05, -.49, .3), (.04, .01, .03))


def party():
    r = root(turn=(0, .18, 0))
    r.location = (0, 0, -.08)
    def stripes(p):
        band = (p.z * 3.2 + .3) % 1
        shade = step(.25, -.4, p.x)
        if band < .3:
            return mix("#ffd65c", "#e0a21e", shade)
        if band < .5:
            return mix("#ff7aa2", "#d23f6c", shade)
        return mix("#6a8cff", "#3050c8", shade)
    soft(r, (0, 0, .03), (.48, .48, .6), stripes, cyl(.6, 10, .97), det=7)
    beads(r, (0, 0, -.56), .47, .47, .07, ["#ffffff", "#f3f0ff"], n=20)  # a fluffy rim
    rnd = random.Random(4)
    for i in range(12):  # the pom-pom
        a, b = rnd.uniform(0, math.tau), rnd.uniform(-1, 1)
        soft(r, (math.cos(a) * .07 * math.cos(b), math.sin(a) * .07 * math.cos(b), .68 + .07 * b), (.07, .07, .07),
             lambda p: mix("#fff6b8", "#f2c23a", step(.66, .58, p.z)), det=3, w=.008)


def crown():
    r = root()
    pts = [(-.9, -.3), (-.95, .45), (-.55, .05), (-.3, .62), (0, .2), (.3, .62), (.55, .05), (.95, .45), (.9, -.3)]
    pts = [p for p in pts]
    # a smoothed outline of the crown: corners kept rounded a little
    soft_pts = []
    for i, (x, z) in enumerate(pts):
        nx, nz = pts[(i + 1) % len(pts)]
        for t in (0, .5):
            soft_pts.append((x + (nx - x) * t, z + (nz - z) * t))
    outline_shape(r, (0, 0, 0), soft_pts, .2, lambda p: mix("#ffe27a", "#c8870f", step(.55, -.25, p.z)), w=.014)
    band = bone("band", r, (0, -.05, -.18))
    soft(band, (0, 0, 0), (.96, .2, .17), lambda p: mix("#f6cf4a", "#a8700e", step(.12, -.15, p.z)), squarish(6), det=5)
    for x, c in ((-.5, "#e2335a"), (0, "#2f8fe0"), (.5, "#2fc07a")):  # gems
        soft(band, (x, -.2, 0), (.11, .06, .1), c, squarish(3), det=4, w=.01)
        shine(band, (x - .03, -.26, .04), (.03, .01, .02))
    for x, z in ((-.95, .45), (-.3, .62), (.3, .62), (.95, .45)):  # pearls on the points
        soft(r, (x, -.08, z + .02), (.07, .07, .07), lambda p: mix("#ffffff", "#d7d0e8", step(.1, -.1, p.z)), det=4, w=.01)
    shine(r, (-.62, -.17, .1), (.07, .01, .16), "#fffbe2")


def stache():
    """A handlebar: two thick soft curls from the middle out, the ends curled up."""
    r = root()
    hair = lambda p: mix("#6a3e24", "#2c170c", step(.08, -.12, p.z))  # noqa: E731
    for side in (-1, 1):
        pts = [(0, 0, .02), (.25, 0, .02), (.5, 0, -.04), (.75, 0, -.02), (.92, 0, .1), (.95, 0, .24), (.84, 0, .3),
               (.76, 0, .22)]
        limb(r, [(side * x, y, z) for x, y, z in pts], [.17, .16, .13, .09, .06, .045, .035, .03], hair, n=60, seg=24)
    soft(r, (0, 0, .03), (.2, .16, .16), hair, det=5)
    for side in (-1, 1):
        shine(r, (side * .35, -.15, .1), (.12, .01, .025), "#a06a44")


def googly():
    r = root()
    soft(r, (0, 0, 0), (.5, .16, .5), "#c9cdd6", det=5)  # the rim
    soft(r, (0, -.06, 0), (.45, .14, .45), lambda p: mix("#ffffff", "#e5e8ef", step(.2, -.4, p.z)), det=5, w=.006)
    shine(r, (-.18, -.21, .2), (.12, .01, .07))
    shine(r, (.2, -.21, -.22), (.05, .01, .03), "#f3f5f9")


def pupil():
    r = root()
    soft(r, (0, 0, 0), (.5, .2, .5), lambda p: mix("#30323c", "#0b0b10", step(.2, -.4, p.z)), det=5, w=.01)
    shine(r, (-.18, -.21, .2), (.12, .01, .08))


def airhorn():
    r = root(turn=(0, 0, -.8))
    r.location = (-.2, 0, -.1)
    soft(r, (0, 0, -.3), (.32, .32, .5), lambda p: mix("#ff6a55", "#a3141c", step(.15, -.3, p.x)), cyl(.5), det=6)  # the can
    for z in (-.55, -.05):  # label bands
        ring(r, (0, 0, z), .325, .325, .03, "#ffd23c", n=40)
    shine(r, (-.2, -.24, -.3), (.04, .02, .32), "#ffb8ae")
    soft(r, (0, 0, .26), (.27, .27, .1), "#2c2c34", det=4)  # the cap
    soft(r, (0, 0, .4), (.1, .1, .07), "#55555f", det=4)  # its button
    gold = lambda p: mix("#fff1a0", "#c38a17", step(.25, -.15, p.z - .55))  # noqa: E731
    limb(r, [(0, 0, .3), (.1, 0, .52), (.35, 0, .6), (.7, 0, .62), (1.05, 0, .62)], [.07, .07, .09, .16, .3], gold, n=40, seg=30)
    soft(r, (1.08, 0, .62), (.05, .31, .31), "#e5b43a", det=5)  # the bell's lip
    soft(r, (1.1, 0, .62), (.03, .25, .25), "#5a3a0c", det=4, w=0)  # inside its mouth


def drums():
    r = root(turn=(0, 0, .25))
    soft(r, (-.15, 0, -.3), (.6, .6, .2), lambda p: mix("#e3393d", "#a3141c", step(.2, -.3, p.x + .15)), cyl(.2), det=6)
    for z in (-.5, -.1):  # the rims
        soft(r, (-.15, 0, z), (.62, .62, .035), lambda p: mix("#eef1f6", "#9aa0ab", step(.2, -.3, p.x + .15)), cyl(.035), det=5)
    soft(r, (-.15, 0, -.09), (.58, .58, .02), lambda p: mix("#ffffff", "#e8e6e0", step(.2, -.3, p.x)), cyl(.02), det=5, w=0)  # the skin
    for k in range(8):  # its lugs
        a = k / 8 * math.tau
        soft(r, (-.15 + math.cos(a) * .61, math.sin(a) * .61, -.3), (.04, .04, .1), "#c9ccd4", det=3, w=.006)
    limb(r, [(.75, 0, -1.0), (.75, 0, -.2), (.75, 0, .5)], [.03, .03, .03], "#8a8d96", n=20)  # the cymbal's stand
    for a in (-1, 1):
        limb(r, [(.75, 0, -1.0), (.75 + .25 * a, 0, -1.3)], [.025, .025], "#8a8d96", n=6)
    soft(r, (.75, 0, .52), (.52, .52, .035), lambda p: mix("#fff0a0", "#c38a17", step(.3, -.3, p.x - .75)), det=5)
    soft(r, (.75, 0, .57), (.06, .06, .04), "#c38a17", det=3)
    for a, at in ((-.6, (-.55, -.2, .35)), (.7, (.25, -.2, .45))):  # sticks
        b = bone("stick", r, at)
        b.rotation_euler = (0, a, 0)
        limb(b, [(0, 0, -.45), (0, 0, .45)], [.03, .035], "#e2b77a", n=10)
        soft(b, (0, 0, -.47), (.045, .045, .05), "#e2b77a", det=3)


def cloud():
    r = root()
    rnd = random.Random(2)
    for x, z, s in ((-.6, -.05, .32), (-.25, .2, .42), (.2, .28, .46), (.62, .05, .34), (.0, -.1, .4), (-.85, -.15, .22),
                    (.88, -.12, .22)):
        soft(r, (x, rnd.uniform(-.05, .05), z), (s, s * .7, s * .92), lambda p: mix("#c2cad6", "#6d7888", step(.35, -.3, p.z)), det=5)
    shine(r, (-.3, -.45, .5), (.16, .01, .06), "#dde3ec")


def drop():
    r = root()
    soft(r, (0, 0, 0), (.3, .3, .42), lambda p: mix("#a8dcff", "#3a86d6", step(.1, -.35, p.z)),
         lambda n, p: Vector((p.x * (1 - .85 * max(0, n.z) ** 1.6), p.y * (1 - .85 * max(0, n.z) ** 1.6), p.z)), det=5)
    shine(r, (-.1, -.28, 0), (.05, .01, .1))


def confetti(c):
    def make():
        r = root(turn=(.3, .5, .2))
        soft(r, (0, 0, 0), (.5, .08, .25), c, squarish(6), det=4, w=.02)
    return make


ITEMS = {"shades": (shades, 768, 256, 2.4, 0), "clown": (clown, 256, 256, 1.15, 0), "party": (party, 384, 512, 1.8, .6),
         "crown": (crown, 512, 384, 2.2, 0), "stache": (stache, 512, 256, 2.3, 0), "googly": (googly, 256, 256, 1.12, 0),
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
