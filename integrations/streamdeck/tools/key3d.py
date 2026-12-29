"""The Stream Deck keys' 3D pictures, in the prop finish the user approved (2026-12-24: Blender Cycles, three soft
area lights, real materials, no outlines), the same as the app's voice icons (tools/voice_icons/icons3d.py), whose
lights, materials and shapes this reuses so the PC, the phone and the Stream Deck match.

    pip install bpy==5.3.1                                      # Blender as a Python module (Python 3.13)
    PX=288 SAMPLES=128 python tools/key3d.py tools/key3d [name ...]

Each picture is a see-through PNG; tools/make_images.py puts it on the key (dark tile, soft shadow; dimmed when off).
"""
import math
import os
import sys

OUT = sys.argv[1]
WANT = sys.argv[2:]
sys.argv = [sys.argv[0], OUT]
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "..", "tools", "voice_icons"))
import bpy  # noqa: E402
import icons3d as V  # noqa: E402
from icons3d import arrow, ball, box, cone, cyl, lathe, mat, rad, reset, star, torus  # noqa: E402

# One palette for every key (the brand's, made into materials)
C = {"mint": "#3fc98a", "green": "#43c46b", "teal": "#2fc0b5", "blue": "#4f8cff", "violet": "#8b6cf0", "amber": "#ffb43c",
     "orange": "#ff8a3d", "live": "#ff3b5c", "red": "#ef4b3f", "white": "#f3f1ec", "ink": "#22262e", "gold": "#ffc23a",
     "wood": "#a8703f"}


def gloss(c, **k): return mat(C.get(c, c), rough=k.pop("rough", .28), spec=k.pop("spec", .5), coat=k.pop("coat", .55), **k)
def matte(c, **k): return mat(C.get(c, c), rough=k.pop("rough", .55), spec=k.pop("spec", .35), **k)
def glass(c, **k): return mat(C.get(c, c), rough=.04, spec=.7, trans=k.pop("trans", .85), coat=1.0, **k)
def metal(c="#c5ccd3", **k): return mat(C.get(c, c), rough=k.pop("rough", .25), metal=1.0, **k)
def glow(c, s=2.5): return mat(C.get(c, c), rough=.3, glow=s)


def tube(pts, r, m, closed=False):
    cu = bpy.data.curves.new("t", "CURVE"); cu.dimensions = "3D"; cu.bevel_depth = r; cu.bevel_resolution = 8
    cu.use_fill_caps = True
    sp = cu.splines.new("POLY"); sp.points.add(len(pts) - 1)
    for p, q in zip(sp.points, pts): p.co = (*q, 1)
    sp.use_cyclic_u = closed
    o = bpy.data.objects.new("t", cu); bpy.context.scene.collection.objects.link(o); o.data.materials.append(m)
    return o


def arc(cx, cz, R, a0, a1, r, m, y=0.0, n=48):
    return tube([(cx + R * math.cos(math.radians(a0 + (a1 - a0) * i / n)), y,
                  cz + R * math.sin(math.radians(a0 + (a1 - a0) * i / n))) for i in range(n + 1)], r, m)


def slab(pts, depth, m, at=(0, 0, 0), rot=(0, 0, 0), bevel=.06):
    """A flat shape (x, z points, facing the camera) made thick, its edges rounded."""
    n = len(pts); d = depth / 2
    vs = [(x, -d, z) for x, z in pts] + [(x, d, z) for x, z in pts]
    fs = [list(range(n))[::-1], list(range(n, 2 * n))] + [[i, (i + 1) % n, n + (i + 1) % n, n + i] for i in range(n)]
    me = bpy.data.meshes.new("s"); me.from_pydata(vs, [], fs); me.update()
    o = bpy.data.objects.new("s", me); bpy.context.scene.collection.objects.link(o); o.location = at; o.rotation_euler = rot
    if bevel:
        bv = o.modifiers.new("b", "BEVEL"); bv.width = bevel; bv.segments = 5; bv.limit_method = "ANGLE"
    o.data.materials.append(m)
    for p in o.data.polygons: p.use_smooth = True
    o.data.shade_auto_smooth() if hasattr(o.data, "shade_auto_smooth") else None
    return o


def rounded(w, h, r, n=10):
    """A rounded rectangle's outline (x, z), centred."""
    pts = []
    for cx, cz, a0 in ((w / 2 - r, h / 2 - r, 0), (-w / 2 + r, h / 2 - r, 90), (-w / 2 + r, -h / 2 + r, 180), (w / 2 - r, -h / 2 + r, 270)):
        for i in range(n + 1):
            a = math.radians(a0 + 90 * i / n); pts.append((cx + r * math.cos(a), cz + r * math.sin(a)))
    return pts


def tri(at, size, m, depth=.18, rot=(0, 0, 0), y=0.0):
    s = size
    return slab([(-s * .45, s * .55), (s * .6, 0), (-s * .45, -s * .55)], depth, m, at=(at[0], y, at[1]), rot=rot, bevel=.04)


def render(name):
    V.OUT = OUT; V.render(name)


KEYS = {}


def key(f):
    KEYS[f.__name__.replace("_", "-")] = f
    return f


# Scenes -----------------------------------------------------------------------------------------------------------
@key
def bloom():
    reset(2.5)
    petal = gloss("#7ee0a8", rough=.38, sss=.4, coat=.3); core = matte("#ffd25a", sss=.3, bump=.3, grain=90)
    for i in range(5):
        a = math.radians(90 + i * 72); ball((math.cos(a) * .5, 0, math.sin(a) * .5), (.38, .18, .38), petal)
    ball((0, -.12, 0), (.28, .16, .28), core)
    render("bloom")


@key
def eye():
    reset(2.4, front=True)
    white = gloss("white", sss=.3); iris = gloss("teal", coat=.8); ink = gloss("ink", coat=1.0)
    ball((0, 0, 0), (1.0, .4, .62), white)
    ball((0, -.3, 0), (.42, .14, .42), iris); ball((0, -.4, 0), (.2, .08, .2), ink)
    ball((-.12, -.46, .12), (.07, .03, .07), V.WHITE())
    render("eye")


@key
def eye_off():
    reset(2.4, front=True)
    white = gloss("white", sss=.3); iris = gloss("teal", coat=.8); ink = gloss("ink", coat=1.0)
    ball((0, 0, 0), (1.0, .4, .62), white)
    ball((0, -.3, 0), (.42, .14, .42), iris); ball((0, -.4, 0), (.2, .08, .2), ink)
    tube([(-.85, -.55, .7), (.85, -.55, -.7)], .09, gloss("red"))
    render("eye-off")


@key
def garden():
    reset(2.6)
    pot = matte("#d07a4a", rough=.7, bump=.4, grain=60); rim = matte("#c06a3c", rough=.7); soil = matte("#4a3324", rough=.95, bump=.8)
    leaf = gloss("green", sss=.5, rough=.4)
    lathe([(.42, -.9), (.5, -.85), (.62, -.2), (.66, -.1)], pot); cyl((0, 0, -.12), .7, .16, rim, bevel=.05)
    cyl((0, 0, -.06), .6, .04, soil)
    cyl((0, 0, .3), .04, .7, leaf)
    ball((-.32, -.05, .55), (.38, .1, .2), leaf, rot=rad(0, 30, 0)); ball((.34, -.05, .72), (.4, .1, .2), leaf, rot=rad(0, -32, 0))
    render("garden")


@key
def path():
    reset(2.6)
    road = matte("#e8e2d6"); pin = gloss("green"); dot = gloss("white")
    pts = [(-.9 + i * .06, 0, -.55 + .35 * math.sin(i * .2)) for i in range(31)]
    tube(pts, .07, road)
    for x, z in ((-.9, -.55), (.9, -.55 + .35 * math.sin(6))): ball((x, 0, z), .13, dot)
    ball((.25, -.05, .5), (.32, .3, .32), pin); cone((.25, -.05, .05), .24, .55, pin, rot=rad(180, 0, 0))
    ball((.25, -.28, .52), .12, dot)
    render("path")


@key
def filter():
    reset(2.5, front=True)
    for (x, z), c in (((-.32, .22), "#8b6cf0"), ((.32, .22), "#4fd6e8"), ((0, -.3), "#ffd25a")):
        cyl((x, 0, z), .52, .16, glass(c, trans=.55, glow=.15), rot=rad(90, 0, 0), bevel=.06)
    render("filter")


@key
def transition():
    reset(2.6)
    back = gloss("violet"); front = glass("#9fc4ff", trans=.6)
    slab(rounded(1.1, 1.1, .2), .22, back, at=(-.28, .2, .25))
    slab(rounded(1.1, 1.1, .2), .22, front, at=(.28, -.2, -.25))
    render("transition")


@key
def sprig():
    reset(2.6)
    track = gloss("ink", coat=.8); knob = gloss("white"); leaf = gloss("green", sss=.5)
    slab(rounded(1.7, .8, .4), .4, track)
    ball((.45, -.2, 0), .32, knob)
    cyl((.45, -.2, .42), .03, .3, leaf); ball((.32, -.2, .62), (.15, .05, .08), leaf, rot=rad(0, 25, 0)); ball((.58, -.2, .66), (.15, .05, .08), leaf, rot=rad(0, -25, 0))
    ball((-.42, -.2, 0), .14, glow("green", 1.5))
    render("sprig")


@key
def move():
    reset(2.6)
    block = gloss("teal"); arr = gloss("white")
    box((-.35, 0, 0), (.8, .8, .8), block, bevel=.16)
    tube([(.15, -.45, 0), (.75, -.45, 0)], .09, arr); cone((.85, -.45, 0), .2, .34, arr, rot=rad(0, 90, 0))
    render("move")


@key
def break_():
    reset(2.6)
    cup = gloss("amber", coat=.6); coffee = matte("#5a3420", rough=.3, coat=.6); plate = gloss("white")
    lathe([(.42, -.6), (.5, -.55), (.58, .3), (.6, .4)], cup)
    cyl((0, 0, .32), .55, .02, coffee)
    torus((.66, 0, -.05), .24, .07, cup, rot=rad(90, 0, 0))
    cyl((0, 0, -.66), .9, .08, plate, bevel=.04)
    steam = mat("#ffffff", rough=.5, alpha=.6, trans=.3)
    for x in (-.18, .18):
        tube([(x + .08 * math.sin(i * .8), 0, .55 + i * .1) for i in range(7)], .045, steam)
    render("break")


@key
def end():
    reset(2.7)
    pole = metal(); white = gloss("white"); ink = gloss("ink")
    cyl((-.6, 0, -.05), .05, 2.0, pole); ball((-.6, 0, .98), .09, metal("#ffd25a"))
    for i in range(3):
        for j in range(4):
            box((-.4 + j * .3, 0, .72 - i * .3 - .05 * math.sin(j)), (.3, .06, .3), white if (i + j) % 2 == 0 else ink, bevel=.01)
    render("end")


# Sound ------------------------------------------------------------------------------------------------------------
def _speaker(c="orange"):
    body = gloss(c); dark = gloss("ink")
    box((-.62, 0, 0), (.42, .5, .58), body, bevel=.1)
    lathe([(.18, -.42), (.22, -.38), (.6, .12), (.66, .2)], body, rot=rad(0, 90, 0), at=(-.2, 0, 0))
    ball((0, 0, 0), (.06, .5, .5), dark)


@key
def sound():
    reset(2.6, front=False)
    _speaker(); wave = gloss("#ffc06b")
    arc(.15, 0, .5, -38, 38, .065, wave); arc(.15, 0, .85, -38, 38, .065, wave)
    render("sound")


@key
def muted():
    reset(2.6, front=False)
    _speaker(); x = gloss("red")
    tube([(.35, -.1, -.3), (.9, -.1, .3)], .08, x); tube([(.35, -.1, .3), (.9, -.1, -.3)], .08, x)
    render("muted")


@key
def volume():
    reset(2.6)
    base = gloss("ink", coat=.7); knob = gloss("orange"); slot = matte("#0e1014")
    slab(rounded(1.8, 1.5, .25), .2, base, at=(0, .1, 0))
    for x, z in ((-.5, -.2), (0, .3), (.5, -.05)):
        slab(rounded(.08, 1.1, .04), .05, slot, at=(x, -.02, 0), bevel=.01)
        box((x, -.12, z), (.3, .16, .22), knob, bevel=.06)
    render("volume")


@key
def monitor():
    reset(2.6)
    band = gloss("ink", coat=.6); cup = gloss("blue"); pad = matte("#2b2f36", rough=.8)
    arc(0, -.05, .75, 10, 170, .08, band)
    for sx in (-1, 1):
        ball((sx * .75, 0, -.2), (.22, .3, .36), cup); ball((sx * .62, 0, -.2), (.1, .26, .3), pad)
    render("monitor")


@key
def ducking():
    reset(2.6)
    duck = gloss("#ffd43c", rough=.25, coat=.7); beak = gloss("orange"); ink = gloss("ink")
    ball((0, 0, -.3), (.8, .62, .52), duck); ball((.3, -.05, .38), .42, duck)
    ball((.72, -.05, .32), (.22, .14, .08), beak)
    ball((.42, -.36, .5), .06, ink); ball((-.72, 0, -.05), (.25, .2, .22), duck)
    render("ducking")


@key
def vodsafe():
    reset(2.5, front=True)
    shield = gloss("green"); tick = gloss("white")
    right = [(.0, .78), (.25, .84), (.5, .82), (.74, .72), (.74, .2), (.66, -.2), (.45, -.55), (.0, -.95)]
    pts = right + [(-x, z) for x, z in reversed(right[1:-1])]
    slab(pts[::-1], .4, shield, bevel=.12)
    tube([(-.32, -.28, 0), (-.06, -.28, -.28), (.38, -.28, .3)], .09, tick)
    render("vodsafe")


@key
def tts():
    reset(2.6)
    bub = gloss("orange"); bar = gloss("white")
    slab(rounded(1.7, 1.15, .4), .34, bub, at=(0, 0, .12))
    slab([(-.5, -.35), (-.15, -.35), (-.62, -.8)], .3, bub, bevel=.04)
    for i, h in enumerate((.25, .5, .7, .45, .2)):
        slab(rounded(.12, h, .06), .1, bar, at=(-.44 + i * .22, -.2, .12), bevel=.02)
    render("tts")


@key
def chat():
    reset(2.6)
    bub = gloss("blue"); dot = gloss("white")
    slab(rounded(1.7, 1.15, .4), .34, bub, at=(0, 0, .12))
    slab([(-.5, -.35), (-.15, -.35), (-.62, -.8)], .3, bub, bevel=.04)
    for x in (-.42, 0, .42): ball((x, -.2, .12), (.13, .07, .13), dot)
    render("chat")


@key
def teleprompter():
    reset(2.6)
    page = gloss("white", rough=.4); line = matte("#9aa3ad"); arr = gloss("orange")
    slab(rounded(1.1, 1.5, .1), .1, page, at=(-.25, 0, 0), bevel=.03)
    for i in range(5): slab(rounded(.7 - (i % 2) * .2, .07, .03), .03, line, at=(-.3 - (i % 2) * .1, -.07, .45 - i * .22), bevel=.01)
    arrow((.62, -.2, .0), True, arr, 1.1)
    render("teleprompter")


@key
def media():
    reset(2.5, front=True)
    slab(rounded(1.8, 1.3, .38), .4, gloss("orange")); tri((.06, 0), .7, gloss("white"), y=-.25)
    render("media")


@key
def media_on():
    reset(2.5, front=True)
    slab(rounded(1.8, 1.3, .38), .4, gloss("orange"))
    for x in (-.2, .2): slab(rounded(.2, .65, .07), .2, gloss("white"), at=(x, -.25, 0), bevel=.03)
    render("media-on")


# Live -------------------------------------------------------------------------------------------------------------
@key
def live():
    reset(2.6, front=True)
    red = gloss("live", rough=.25, coat=.6); g = mat("#ff5c78", rough=.2, coat=.5, glow=.6)
    ball((0, 0, 0), .3, g)
    for R in (.62, 1.0): arc(0, 0, R, -42, 42, .07, red); arc(0, 0, R, 138, 222, .07, red)
    render("live")


@key
def record():
    reset(2.4)
    cyl((0, 0, 0), .95, .28, gloss("ink", rough=.4, coat=.4), rot=rad(90, 0, 0), bevel=.08)
    ball((0, -.16, 0), (.56, .22, .56), gloss("live", rough=.18, coat=.8))
    render("record")


@key
def place():
    reset(2.6)
    paper = gloss("#ff6f8f", rough=.35, sss=.2); fold = gloss("#e0496c")
    slab([(-.9, -.05), (.95, .55), (-.2, -.25)], .05, paper, bevel=.02, rot=rad(-14, 0, 0))
    slab([(-.2, -.25), (.95, .55), (-.05, -.75)], .05, fold, bevel=.02, rot=rad(14, 0, 0))
    render("place")


# Capture ----------------------------------------------------------------------------------------------------------
def _clapper(c):
    board = gloss(c); white = gloss("white"); ink = gloss("ink")
    slab(rounded(1.6, 1.0, .12), .22, board, at=(0, 0, -.3))
    for i in range(5): box((-.64 + i * .32, -.02, .38), (.3, .22, .2), white if i % 2 == 0 else ink, bevel=.02, rot=rad(0, -10, 0))
    return white


@key
def clip():
    reset(2.6); _clapper("violet")
    slab(rounded(1.0, .08, .04), .05, matte("#c9bff7"), at=(0, -.13, -.25), bevel=.01)
    slab(rounded(.7, .08, .04), .05, matte("#c9bff7"), at=(-.15, -.13, -.45), bevel=.01)
    render("clip")


@key
def clipnext():
    reset(2.5, front=True)
    slab(rounded(1.7, 1.25, .3), .36, gloss("violet"))
    tri((-.12, 0), .6, gloss("white"), y=-.22); slab(rounded(.14, .62, .05), .16, gloss("white"), at=(.38, -.22, 0), bevel=.03)
    render("clipnext")


@key
def clips():
    reset(2.6)
    for i, c in enumerate(("#5b45b8", "#7458d8", "violet")):
        slab(rounded(1.4, .95, .18), .14, gloss(c), at=(-.22 + i * .2, .3 - i * .25, .22 - i * .2))
    tri((.2, -.2), .4, gloss("white"), y=-.35)
    render("clips")


@key
def camera():
    reset(2.6)
    body = gloss("blue"); dark = gloss("ink", rough=.2, coat=.8); lens = glass("#9fd0ff", trans=.2)
    box((-.2, 0, 0), (1.25, .8, .9), body, bevel=.2)
    cyl((-.2, -.42, 0), .34, .2, dark, rot=rad(90, 0, 0), bevel=.04); ball((-.2, -.5, 0), (.24, .08, .24), lens)
    lathe([(.0, 0), (.3, .0), (.55, .55)], body, rot=rad(0, 90, 0), at=(.42, 0, 0))
    ball((-.62, -.42, .3), .06, glow("live"))
    render("camera")


@key
def screenshot():
    reset(2.6)
    body = gloss("#3a76e8"); top = gloss("ink"); lens = glass("#bfe0ff", trans=.2); ring = metal()
    box((0, 0, -.1), (1.7, .6, 1.1), body, bevel=.18); box((-.35, 0, .52), (.5, .45, .2), top, bevel=.06)
    cyl((0, -.3, -.1), .42, .14, ring, rot=rad(90, 0, 0)); cyl((0, -.36, -.1), .32, .1, top, rot=rad(90, 0, 0))
    ball((0, -.42, -.1), (.22, .06, .22), lens); ball((.6, -.32, .25), .07, glow("white", 1.5))
    render("screenshot")


@key
def record_pause():
    reset(2.4)
    cyl((0, 0, 0), .95, .28, gloss("ink", rough=.4), rot=rad(90, 0, 0), bevel=.08)
    ball((0, -.12, 0), (.62, .2, .62), gloss("amber"))
    for x in (-.17, .17): slab(rounded(.16, .5, .06), .1, gloss("white"), at=(x, -.3, 0), bevel=.03)
    render("record-pause")


@key
def replay():
    reset(2.5, front=True)
    slab(rounded(1.8, 1.3, .38), .4, gloss("violet"))
    for x in (-.25, .2): tri((x, 0), .55, gloss("white"), y=-.25, rot=rad(0, 180, 0))
    render("replay")


@key
def chapter():
    reset(2.6)
    rib = gloss("amber", sss=.2)
    slab([(-.4, .9), (.4, .9), (.4, -.85), (0, -.45), (-.4, -.85)], .14, rib, bevel=.05, rot=rad(0, 0, -8))
    star((.0, -.1, .3), .2, gloss("white"), depth=.05)
    render("chapter")


@key
def clipnext_():  # (unused name guard)
    pass


# Fun --------------------------------------------------------------------------------------------------------------
def _stopwatch(c="amber"):
    case = gloss(c); face = gloss("white", rough=.3); ink = gloss("ink")
    cyl((0, 0, -.1), .78, .3, case, rot=rad(90, 0, 0), bevel=.08)
    cyl((0, -.16, -.1), .62, .04, face, rot=rad(90, 0, 0), bevel=.01)
    cyl((0, 0, .8), .1, .22, case, bevel=.03); box((0, 0, .95), (.4, .2, .12), case, bevel=.05)
    tube([(0, -.22, -.1), (0, -.22, .35)], .04, ink); tube([(0, -.22, -.1), (.28, -.22, -.25)], .04, ink)
    ball((0, -.22, -.1), .06, ink)


@key
def timer():
    reset(2.6); _stopwatch(); render("timer")


@key
def timer_on():
    reset(2.6); _stopwatch(); ball((.62, -.25, .62), .14, glow("green", 2)); render("timer-on")


@key
def timer_reset():
    reset(2.6); _stopwatch()
    a = gloss("teal"); arc(0, -.1, 1.0, 120, 400, .07, a, y=-.25); cone((-.5, -.25, .77), .15, .26, a, rot=rad(0, -60, 0))
    render("timer-reset")


@key
def timer_add():
    reset(2.6); _stopwatch()
    g = gloss("green"); ball((.62, -.25, -.62), (.34, .2, .34), g)
    w = gloss("white"); box((.62, -.45, -.62), (.32, .06, .08), w, bevel=.02); box((.62, -.45, -.62), (.08, .06, .32), w, bevel=.02)
    render("timer-add")


@key
def countdown():
    reset(2.6)
    wood = matte("wood", bump=.4, grain=50); g = glass("#dff2ff", trans=.9); sand = matte("#ffc46b", rough=.8, bump=.3, grain=150)
    for z in (-.9, .9): cyl((0, 0, z), .62, .14, wood, bevel=.04)
    for x in (-.5, .5): cyl((x, .1, 0), .045, 1.8, wood)
    lathe([(.02, -.82), (.45, -.7), (.48, -.4), (.08, -.02), (.08, .02), (.48, .4), (.45, .7), (.02, .82)], g)
    cone((0, 0, -.6), .38, .3, sand); cone((0, 0, .25), .25, .28, sand, rot=rad(180, 0, 0))
    render("countdown")


@key
def freeze():
    reset(2.5)
    ice = glass("#bfe8ff", trans=.8); flake = mat("#ffffff", rough=.3, glow=.4)
    box((0, 0, 0), (1.3, 1.3, 1.3), ice, bevel=.22)
    for k in range(6):
        a = math.radians(90 + k * 60); c, s_ = math.cos(a), math.sin(a)
        tube([(0, -.7, 0), (.44 * c, -.7, .44 * s_)], .04, flake)
        for t in (.24, .36):
            for side in (-1, 1):
                b = a + side * math.radians(45)
                tube([(t * c, -.7, t * s_), (t * c + .12 * math.cos(b), -.7, t * s_ + .12 * math.sin(b))], .028, flake)
    ball((0, -.7, 0), .06, flake)
    render("freeze")


@key
def hang():  # Flip
    reset(2.6)
    a = gloss("blue"); b = gloss("#a9c8ff"); bar = matte("#e8edf5")
    slab([(-.12, .6), (-.12, -.6), (-.9, 0)][::-1], .22, a, bevel=.05)
    slab([(.12, .6), (.9, 0), (.12, -.6)][::-1], .22, b, bevel=.05)
    for z in (-.6, -.2, .2, .6): box((0, -.05, z), (.06, .06, .22), bar, bevel=.02)
    arc(0, .55, .55, 30, 150, .05, gloss("white"), y=-.15); cone((.48, -.15, .82), .1, .18, gloss("white"), rot=rad(0, 120, 0))
    render("hang")


@key
def hide():  # Mosaic and Curtain
    reset(2.6)
    shades = ("#3a4150", "#566078", "#7a86a3", "#2b303b", "#8b6cf0")
    for i in range(3):
        for j in range(3):
            box((-.52 + j * .52, .0 + .04 * ((i * 3 + j) % 2), .52 - i * .52), (.48, .3, .48), gloss(shades[(i * 2 + j) % 5]), bevel=.06)
    render("hide")


@key
def deaths():
    reset(2.5)
    bone = gloss("#f1ece1", rough=.4, sss=.2); ink = gloss("ink")
    ball((0, 0, .18), (.75, .65, .68), bone); box((0, 0, -.45), (.75, .5, .45), bone, bevel=.15)
    for sx in (-1, 1): ball((sx * .27, -.52, .12), (.18, .1, .2), ink)
    ball((0, -.58, -.12), (.07, .05, .09), ink)
    for x in (-.2, 0, .2): box((x, -.26, -.58), (.06, .1, .2), ink, bevel=.02)
    render("deaths")


@key
def pngtuber():
    reset(2.6)
    skin = gloss("violet", sss=.3); ink = gloss("ink"); blush = matte("#ff9ec0", sss=.3)
    ball((0, 0, -.05), (.85, .7, .78), skin)
    for sx in (-1, 1): cone((sx * .5, 0, .72), .2, .45, skin, rot=rad(0, sx * 20, 0)); ball((sx * .38, -.6, -.2), (.12, .03, .07), blush)
    V.eyes(.26, -.62, .1, r=.1)
    arc(0, -.12, .2, 200, 340, .035, ink, y=-.68)
    render("pngtuber")


@key
def emotes():
    reset(2.5)
    face = gloss("#ffcf3a", sss=.2); ink = gloss("ink"); tongue = gloss("#ff6f7f")
    ball((0, 0, 0), (.88, .7, .88), face)
    for sx in (-1, 1): ball((sx * .3, -.62, .25), (.11, .05, .17), ink)
    ball((0, -.6, -.28), (.38, .1, .22), ink); ball((0, -.65, -.36), (.2, .06, .1), tongue)
    render("emotes")


@key
def run():  # Plugin action: a puzzle piece
    reset(2.6)
    p = gloss("violet")
    slab(rounded(1.2, 1.2, .14), .3, p, at=(-.1, 0, -.1))
    ball((.6, 0, -.1), (.26, .15, .26), p); ball((-.1, 0, .6), (.26, .15, .26), p)
    render("run")


@key
def app():  # SprigCast: a heart with a pulse
    reset(2.5, front=True)
    heart = gloss("green")
    pts = []
    for i in range(41):
        t = math.tau * i / 40
        pts.append((.06 * 16 * math.sin(t) ** 3, .06 * (13 * math.cos(t) - 5 * math.cos(2 * t) - 2 * math.cos(3 * t) - math.cos(4 * t)) + .1))
    slab(pts[:-1], .45, heart, bevel=.16)
    tube([(-.7, -.3, .05), (-.25, -.3, .05), (-.1, -.3, .35), (.1, -.3, -.25), (.25, -.3, .05), (.7, -.3, .05)], .055, gloss("white"))
    render("app")


@key
def updates():
    reset(2.5, front=True)
    a = gloss("blue"); arc(0, 0, .65, 60, 350, .12, a); cone((.33, 0, .62), .26, .4, a, rot=rad(0, -105, 0))
    render("updates")


@key
def alerts():
    reset(2.6)
    bell = gloss("gold", metal=.6, rough=.2); clap = metal("#d6a72c")
    lathe([(.04, .75), (.25, .7), (.38, .4), (.45, -.1), (.68, -.45), (.75, -.55)], bell)
    ball((0, 0, -.68), .15, clap); torus((0, 0, .82), .1, .03, bell, rot=rad(90, 0, 0))
    for sx in (-1, 1): arc(0, .05, 1.0, 90 - sx * 52 - 14, 90 - sx * 52 + 14, .045, gloss("violet"))
    render("alerts")


@key
def hydrate():
    reset(2.5, front=True)
    g = glass("#4fd6e8", trans=.75)
    lathe([(0, -.75), (.4, -.7), (.6, -.4), (.6, -.1), (.45, .25), (.2, .6), (0, .9)], g)
    ball((-.22, -.45, -.15), (.1, .04, .2), V.WHITE())
    render("hydrate")


@key
def nametag():
    reset(2.6)
    card = gloss("white", rough=.4); band = gloss("green"); ink = matte("#7d8792"); clip_ = metal()
    slab(rounded(1.6, 1.1, .14), .08, card, bevel=.03)
    slab(rounded(1.6, .34, .14), .1, band, at=(0, -.01, .38), bevel=.03)
    for i, w in enumerate((.9, .6)): slab(rounded(w, .08, .04), .03, ink, at=(0, -.06, -.05 - i * .22), bevel=.01)
    box((0, 0, .66), (.34, .12, .18), clip_, bevel=.04)
    render("nametag")


@key
def goal():
    reset(2.5)
    for i, (R, c) in enumerate(((.9, "red"), (.68, "white"), (.46, "red"), (.24, "white"))):
        cyl((0, -i * .04, 0), R, .12, gloss(c), rot=rad(90, 0, 0), bevel=.03)
    dart = gloss("amber"); cyl((.22, -.5, .22), .04, .8, metal(), rot=rad(-45, 45, 0)); cone((.48, -.75, .48), .12, .25, dart, rot=rad(-45, 45, 0))
    render("goal")


@key
def reward():
    reset(2.6)
    b = gloss("violet"); rib = gloss("gold", metal=.4)
    box((0, 0, -.25), (1.3, 1.1, .9), b, bevel=.08); box((0, 0, .32), (1.45, 1.2, .3), b, bevel=.08)
    box((0, 0, -.05), (.24, 1.22, 1.35), rib, bevel=.03); box((0, 0, -.05), (1.47, .24, 1.35), rib, bevel=.03)
    for sx in (-1, 1): ball((sx * .25, 0, .62), (.28, .1, .16), rib, rot=rad(0, sx * -30, 0))
    render("reward")


@key
def points():
    reset(2.4)
    coin = metal("#ffc23a", rough=.2)
    cyl((0, 0, 0), .9, .22, coin, rot=rad(90, 0, 0), bevel=.06)
    torus((0, -.12, 0), .74, .04, coin, rot=rad(90, 0, 0))
    star((0, -.14, 0), .45, metal("#ffd76a", rough=.18), depth=.06)
    render("points")


@key
def battles():
    reset(2.6)
    blade = metal("#dfe5ec", rough=.15); guard = metal("#ffc23a", rough=.3); grip = matte("#6b4526", bump=.6, grain=80)
    for s in (-1, 1):
        r = rad(0, s * 45, 0)
        box((0, 0, 0), (.2, .07, 1.6), blade, bevel=.02, rot=r)
        px, pz = s * .55, -.55
        box((px * .78, -.02, pz * .78), (.5, .1, .09), guard, bevel=.03, rot=r)
        cyl((px, -.02, pz), .06, .38, grip, rot=r); ball((px * 1.2, -.02, pz * 1.2), .09, guard)
    render("battles")


@key
def acorns():
    reset(2.5)
    nut = mat("#c98a3c", rough=.3, coat=.5, sss=.2); cap = mat("#6b4526", rough=.85, bump=1.2, grain=22)
    ball((0, 0, -.2), (.68, .68, .85), nut); cone((0, 0, -1.07), .1, .16, nut, rot=rad(180, 0, 0))
    ball((0, 0, .38), (.8, .8, .5), cap); cyl((.03, 0, .98), .07, .36, cap, rot=rad(0, 12, 0), bevel=.02)
    render("acorns")


@key
def poll():
    reset(2.6)
    base = gloss("ink")
    slab(rounded(1.9, .14, .07), .5, base, at=(0, 0, -.78), bevel=.04)
    for x, h, c in ((-.6, .7, "#7fb0ff"), (0, 1.35, "blue"), (.6, 1.0, "#6a9dff")):
        box((x, 0, -.7 + h / 2), (.42, .42, h), gloss(c), bevel=.08)
    render("poll")


@key
def prediction():
    reset(2.6)
    orb = glass("#c9b6ff", trans=.7, glow=.4); stand = metal("#ffc23a", rough=.3); mist = glow("#d7c8ff", .8)
    ball((0, 0, .18), .7, orb); ball((.1, 0, .2), .22, mist)
    lathe([(.0, -.9), (.6, -.9), (.62, -.82), (.42, -.65), (.3, -.45), (.32, -.4)], stand)
    render("prediction")


@key
def light():
    reset(2.6)
    g = glass("#ffe7a0", trans=.5, glow=.5); base = metal(); coil = glow("#ffcf4a", 6)
    lathe([(0, .9), (.42, .82), (.62, .5), (.6, .15), (.38, -.15), (.3, -.35)], g)
    tube([(-.12, 0, -.1), (-.06, 0, .2), (.06, 0, .2), (.12, 0, -.1)], .03, coil)
    for i in range(3): cyl((0, 0, -.42 - i * .14), .3 - i * .015, .12, base, bevel=.04)
    cone((0, 0, -.88), .14, .14, metal("#555b63"), rot=rad(180, 0, 0))
    render("light")


del KEYS["clipnext-"]
for name in (WANT or KEYS):
    KEYS[name]()
