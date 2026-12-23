"""Pond Cast's 20 curios (the boots, ducks and treasure caught instead of a fish) in the critters' cartoon paint.

    python curios.py <out dir> [name ...]

<name>.png, 512 px, seen from a little above like the throwables; tools pack them to store/assets/pond_cast/curios."""
import math, os, random, sys
from kit import *
from parts import soft, limb, outline_shape
from forms import leaf, ring, glass, squarish

OUT = sys.argv[1] if len(sys.argv) > 1 else "/tmp/curios/out"
WANT = sys.argv[2:]
os.makedirs(OUT, exist_ok=True)


def scene(px=512, scale=1.9):
    s = reset(px, 16)
    s.cycles.max_bounces = 0
    s.cycles.transparent_max_bounces = 16
    for l in list(bpy.data.lights):
        bpy.data.lights.remove(l)
    cam = s.camera
    cam.data.ortho_scale = scale
    cam.location = (0, -10, 3.2)
    cam.rotation_euler = (Vector((0, 0, 0)) - cam.location).to_track_quat("-Z", "Y").to_euler()
    return s


def root(turn=(0, 0, 0)):
    r = bone("root")
    r.rotation_euler = turn
    return r


def upright(n, p, q=5.0):
    """A cylinder standing up (z), its edges a little rounded."""
    k = (math.hypot(n.x, n.y) ** q + abs(n.z) ** q) ** (1 / q)
    return p / k


def facing(n, p, q=5.0):
    """A cylinder facing the camera (y): a coin, a lid."""
    k = (math.hypot(n.x, n.z) ** q + abs(n.y) ** q) ** (1 / q)
    return p / k


def hoop(par, at, rx, rz, r, c, n=40, w=.013, a0=0.0, a1=math.tau):
    """A ring standing up, facing the camera (a cup handle, a key's bow)."""
    k = 24
    ps = [(at[0] + math.cos(a0 + (a1 - a0) * i / k) * rx, at[1], at[2] + math.sin(a0 + (a1 - a0) * i / k) * rz) for i in range(k + 1)]
    return limb(par, ps, [r] * 3, c, n=n, seg=12, w=w)


def shine(par, at, size, glow=0.0):
    soft(par, at, size, "#ffffff", det=3, w=0, emit=glow)


def gold(p, lo=-.30):
    return mix("#ffe27a", "#c8901e", step(.15, lo, p.z))


# The curios ---------------------------------------------------------------------------------------------------

def old_garden_boot():
    r = root((0, 0, -.30))
    leather = lambda p: mix("#9a6a3e", "#5e3a1e", step(.25, -.35, p.z))
    soft(r, (-.18, 0, .22), (.22, .20, .42), leather, squarish(3.0), det=6)  # the leg
    soft(r, (.10, 0, -.20), (.44, .21, .17), leather,
         lambda n, p: Vector((p.x, p.y, p.z * (1 - .35 * max(0, n.x)))) / (abs(n.x) ** 2.6 + abs(n.y) ** 2.6 + abs(n.z) ** 2.6) ** (1 / 2.6), det=6)
    soft(r, (.06, 0, -.37), (.52, .23, .06), "#3a2614", squarish(4.0), det=5)  # sole
    ring(r, (-.18, 0, .62), .23, .21, .035, "#6e4626")  # top rim
    for i, z in enumerate((.48, .36, .24, .12, .0)):  # laces
        limb(r, [(-.27, -.21, z), (-.08, -.21, z - .08)], [.016] * 2, "#efe6d2", n=6, w=.008)
        limb(r, [(-.27, -.21, z - .08), (-.08, -.21, z)], [.016] * 2, "#efe6d2", n=6, w=.008)
    soft(r, (.52, -.12, -.20), (.05, .02, .02), "#ffffff", det=3, w=0)
    for i, (x, rot) in enumerate(((.34, .25), (.46, -.15))):  # pond weed hanging off the toe
        leaf(r, (x, -.10, -.36), (math.pi + rot, 0, 0), (.035, .01, .28), lambda p: mix("#5aa040", "#2e6a26", step(0, -.2, p.z)), tip=.6)
    soft(r, (.20, -.18, -.50), (.035, .03, .05), "#9ad8f5", det=4, w=.008)  # a drip
    shine(r, (-.28, -.19, .40), (.04, .01, .12))


def tin_can():
    r = root((0, 0, .25))
    soft(r, (0, 0, 0), (.32, .32, .44), lambda p: mix("#eef2f6", "#9aa4b0", step(-.1, .3, p.x)), upright, det=6, coat=.5)
    soft(r, (0, 0, 0), (.335, .335, .22), lambda p: mix("#e8483a", "#b02a22", step(-.1, .3, p.x)), lambda n, p: upright(n, p, 12), det=6, w=.010)
    ring(r, (0, 0, 0), .322, .322, .022, "#fff2c4", w=0)
    ring(r, (0, 0, .43), .30, .30, .03, "#b8c0ca")
    for z in (-.36, -.29, .29, .36):  # ridges
        ring(r, (0, 0, z), .325, .325, .012, "#a8b0ba", w=0)
    soft(r, (0, 0, .44), (.27, .27, .02), "#c9d0d8", upright, det=5, w=.008)  # the lid, opened
    lid = bone("lid", r, (.0, .26, .44))
    lid.rotation_euler = (-1.1, 0, 0)
    soft(lid, (0, -.24, 0), (.26, .24, .015), "#d6dce2", upright, det=5, w=.010)
    shine(r, (-.20, -.25, .30), (.03, .01, .05))


def soggy_map():
    r = root((-.45, 0, .10))
    paper = lambda p: mix("#f3e2b0", "#cfae6e", step(.3, -.5, p.z) * .6)
    pts = [(-.72, -.40), (-.30, -.44), (.10, -.39), (.48, -.45), (.74, -.40), (.70, .02), (.75, .40), (.32, .44),
           (-.10, .38), (-.48, .44), (-.75, .40), (-.70, .0)]
    outline_shape(r, (0, 0, 0), pts, .03, paper, w=.012)
    y = -.045
    for x in (-.22, .25):  # folds
        limb(r, [(x, y, -.40), (x, y, .40)], [.008] * 2, "#b8955a", n=8, w=0)
    for x, z, a, b in ((-.46, .16, .17, .12), (.10, .24, .11, .08), (-.05, -.24, .10, .07)):  # islands
        soft(r, (x, y, z), (a, .008, b), lambda p: mix("#8cc070", "#5a9a50", step(.0, -.06, p.z)), det=4, w=.006)
    path = [(-.58, y - .01, -.10), (-.38, y - .01, -.22), (-.16, y - .01, -.06), (.06, y - .01, -.14), (.28, y - .01, .02), (.44, y - .01, .12)]
    for i in range(len(path) - 1):  # the dashed way
        (x0, _, z0), (x1, _, z1) = path[i], path[i + 1]
        for t in (.1, .55):
            limb(r, [(x0 + (x1 - x0) * t, y - .01, z0 + (z1 - z0) * t), (x0 + (x1 - x0) * (t + .3), y - .01, z0 + (z1 - z0) * (t + .3))],
                 [.014] * 2, "#7a4a22", n=4, w=0)
    for s_ in (-1, 1):  # X marks the spot
        limb(r, [(.44, y - .02, .12), (.56 + .0, y - .02, .12)], [.0001] * 2, "#d02a22", n=2, w=0) if False else None
        limb(r, [(.42, y - .02, .12 - s_ * .10), (.62, y - .02, .12 + s_ * .10)], [.030] * 2, "#d8302a", n=6, w=.006)
    for x, z in ((-.60, -.30), (.62, -.32)):
        soft(r, (x, y, z), (.07, .006, .05), "#c0a066", det=3, w=0)  # wet blots


def tangled_line():
    r = root()
    rnd = random.Random(4)
    for i in range(16):  # the nest
        a0 = rnd.uniform(0, math.tau)
        rx, rz, ry = rnd.uniform(.18, .38), rnd.uniform(.12, .28), rnd.uniform(.08, .2)
        tilt = rnd.uniform(-.6, .6)
        ps = []
        for k in range(13):
            a = a0 + k / 12 * math.tau
            x, z = math.cos(a) * rx, math.sin(a) * rz
            ps.append((x * math.cos(tilt) - z * math.sin(tilt) - .05, math.sin(a * 2) * ry, x * math.sin(tilt) + z * math.cos(tilt) + .05))
        limb(r, ps, [.014] * 3, "#7fb2c8" if i % 3 else "#e6f2f6", n=40, seg=6, w=.006)
    limb(r, [(.30, 0, .0), (.50, -.05, -.18), (.62, -.05, -.42)], [.012] * 3, "#7fb2c8", n=16, seg=6, w=.006)
    hook = [(.62, -.05, -.42), (.63, -.05, -.60), (.60, -.05, -.68), (.53, -.05, -.66), (.52, -.05, -.58)]
    limb(r, hook, [.020] * 5, "#cdd4da", n=16, seg=8, w=.008)
    b = bone("bobber", r, (-.52, -.10, -.20))
    soft(b, (0, 0, 0), (.15, .15, .15), lambda p: "#e8382e" if p.z > 0 else "#fbfbf6", det=5)
    limb(b, [(0, 0, .14), (0, 0, .24)], [.018, .014], "#3a3a3a", n=6, w=.006)
    shine(b, (-.06, -.13, .07), (.03, .01, .03))


def bent_spoon():
    r = root((0, .25, 0))
    steel = lambda p: mix("#f2f5f8", "#8e98a4", step(.05, -.12, p.z - p.x * .2))
    limb(r, [(-.72, 0, -.32), (-.40, 0, -.22), (-.10, 0, -.12), (.12, 0, .02), (.24, 0, .20)], [.06, .05, .035, .03, .03], steel, n=30, flat=.45)
    soft(r, (.38, -.02, .34), (.24, .09, .17), steel, lambda n, p: Vector((p.x, p.y - .06 * max(0, -n.y), p.z)), det=6, coat=.6)
    soft(r, (-.70, -.01, -.32), (.09, .035, .07), steel, det=4)
    shine(r, (.30, -.11, .40), (.07, .01, .03))


def chipped_teacup():
    r = root()
    china = lambda p: "#f0c94a" if abs(p.z + .05) < .025 else mix("#cfeee8", "#7ab8b0", step(.1, -.35, p.z))
    def bowl(n, p):
        return Vector((p.x * (1 - .25 * max(0, -n.z)), p.y * (1 - .25 * max(0, -n.z)), min(p.z, .12)))
    soft(r, (0, 0, .0), (.40, .40, .42), china, bowl, det=6)
    soft(r, (0, 0, .11), (.35, .35, .02), "#7a4a24", upright, det=5, w=.006)  # tea
    ring(r, (0, 0, .12), .39, .39, .025, "#e6f7f4")
    hoop(r, (.46, 0, -.06), .13, .13, .04, "#9fd4cc", a0=-1.6, a1=1.6)
    soft(r, (0, 0, -.40), (.58, .50, .05), lambda p: mix("#dff4f0", "#8ac4bc", step(0, -.05, p.z)), upright, det=6)  # saucer
    soft(r, (-.18, -.36, .10), (.07, .03, .05), "#3a5a56", det=3, w=0)  # the chip
    shine(r, (-.20, -.34, -.08), (.03, .01, .08))
    for i, x in enumerate((-.05, .08)):  # steam
        limb(r, [(x, 0, .20), (x + .05, 0, .32), (x - .02, 0, .44), (x + .03, 0, .56)], [.018, .022, .018, .010], "#ffffff", n=16, w=0, emit=.5)


def lost_mitten():
    r = root((-.25, 0, .15))
    knit = lambda p: mix("#e04a6a", "#9c2444", step(.3, -.4, p.z))
    pts = [(-.30, -.30), (.25, -.30), (.27, .10), (.34, .14), (.50, .10), (.56, .20), (.46, .34), (.28, .32), (.20, .52),
           (-.05, .62), (-.28, .50), (-.33, .20)]
    outline_shape(r, (0, 0, 0), pts, .12, knit)
    for k in range(3):  # a snowflake knitted in
        a = k / 3 * math.pi
        limb(r, [(-.04 - .13 * math.cos(a), -.125, .16 - .13 * math.sin(a)), (-.04 + .13 * math.cos(a), -.125, .16 + .13 * math.sin(a))],
             [.022] * 2, "#ffffff", n=6, w=0)
    for z in (-.18, .44):  # knit rows
        limb(r, [(-.26, -.115, z), (.20, -.115, z)], [.012] * 2, "#ffffff", n=8, w=0)
    soft(r, (-.03, 0, -.40), (.36, .16, .12), lambda p: mix("#ffffff", "#d8d8e6", step(.0, -.1, p.z)), squarish(3.5), det=5)  # cuff
    for x in (-.25, -.12, .01, .14, .26):
        limb(r, [(x, -.16, -.48), (x, -.16, -.32)], [.012] * 2, "#cfcfe0", n=4, w=0)


def broken_kite():
    r = root((-.25, 0, -.25))
    def edge(*pts):
        out = []
        for i, a in enumerate(pts):
            b = pts[(i + 1) % len(pts)]
            out += [(a[0] + (b[0] - a[0]) * t / 8, a[1] + (b[1] - a[1]) * t / 8) for t in range(8)]
        return out
    top, right, bottom, left, mid = (0, .74), (.44, .12), (0, -.62), (-.44, .12), (0, .12)
    outline_shape(r, (0, 0, 0), edge(top, right, bottom, left), .02, "#ff7a4a", puff=.15, w=.012)
    for tri in ((right, bottom, mid), (left, top, mid)):
        outline_shape(r, (0, -.012, 0), edge(*tri), .012, "#ffd04a", puff=.1, w=0)
    limb(r, [(0, -.03, .72), (0, -.03, -.60)], [.016] * 2, "#7a4a22", n=10)
    limb(r, [(-.42, -.03, .12), (.06, -.03, .12)], [.016] * 2, "#7a4a22", n=8)
    limb(r, [(.14, -.03, .12), (.30, -.12, .22)], [.016] * 2, "#7a4a22", n=6)  # the snapped half
    soft(r, (.18, -.02, .36), (.09, .01, .07), "#5a3a22", det=3, w=.006)  # a rip
    tail = [(0, -.02, -.62), (.12, -.04, -.74), (.30, -.04, -.76), (.46, -.04, -.70), (.62, -.04, -.78)]
    limb(r, tail, [.008] * 5, "#5a4a3a", n=20, w=0)
    for i, (x, _, z) in enumerate(tail[1:]):
        for s in (-1, 1):
            leaf(r, (x, -.05, z), (0, s * 1.3, 0), (.04, .01, .07), ("#5cc0f2", "#7fe04a", "#ff6fa0", "#ffd04a")[i], tip=.4)


def flip_flop():
    r = root((-1.0, 0, .45))
    pts = [(-.20, -.62), (.0, -.66), (.20, -.60), (.24, -.20), (.18, .10), (.27, .40), (.18, .62), (-.05, .68), (-.24, .55),
           (-.24, .20), (-.18, -.10), (-.24, -.40)]
    outline_shape(r, (0, 0, 0), pts, .05, lambda p: "#2e8ec0" if p.y > .02 else mix("#8ad8f5", "#5ab8e0", step(.3, -.4, p.z)))
    for s in (-1, 1):
        limb(r, [(0, -.06, .40), (s * .10, -.16, .20), (s * .20, -.10, .02), (s * .23, -.04, -.04)], [.035, .045, .045, .035], "#ff5a6a", n=16)
    soft(r, (0, -.08, .40), (.05, .05, .04), "#e0404e", det=4)


def pinecone():
    r = root((0, .5, 0))
    soft(r, (0, 0, 0), (.30, .30, .58), "#5a3519", det=5)
    rings = 9
    for i in range(rings):
        t = i / (rings - 1)
        z = -.50 + t
        width = .34 * math.sin(math.pi * (.12 + .82 * t)) + .06
        n = int(6 + 4 * math.sin(math.pi * t))
        for j in range(n):
            a = (j + .5 * (i % 2)) / n * math.tau
            s = bone(f"s{i}_{j}", r, (math.sin(a) * width * .85, -math.cos(a) * width * .85, z))
            s.rotation_euler = Euler((-.95, 0, a), "XYZ")
            dark = (j + i) % 3 == 0
            soft(s, (0, 0, 0), (.16 + .05 * math.sin(math.pi * t), .05, .12),
                 lambda p, d=dark: mix("#9a6334" if d else "#b0773e", "#6e4322", step(.04, -.06, p.z)), det=4, w=.012)
    limb(r, [(0, 0, .55), (0, 0, .70)], [.05, .04], "#5a3519", n=8)


def rubber_duck():
    r = root((0, 0, -.35))
    yellow = lambda p: mix("#ffd83a", "#f0a818", step(.0, -.35, p.z))
    soft(r, (0, 0, -.12), (.44, .36, .30), yellow,
         lambda n, p: Vector((p.x + (.10 if p.x > 0 and p.z > 0 else 0) * max(0, n.x) * max(0, n.z), p.y, p.z)), det=6)
    soft(r, (.36, 0, .02), (.12, .10, .14), yellow, det=4)  # the tail tuft
    soft(r, (-.16, 0, .30), (.26, .25, .25), yellow, det=6)
    soft(r, (-.40, -.02, .25), (.15, .12, .06), "#ff8a1e", det=5)  # beak
    soft(r, (-.38, -.02, .21), (.12, .10, .03), "#e0661a", det=4)
    for side in (-1, 1):  # glossy eyes on each side of the head, the far one half hidden
        d = Vector((-.34, .80 * side, .50)).normalized()
        at = Vector((-.16, 0, .30)) + Vector((d.x * .26, d.y * .25, d.z * .25)) * .92
        eye(r, tuple(at), .078, iris="#3a2410", look=tuple(d))
    soft(r, (.05, -.30, -.08), (.18, .04, .10), "#f0b020", det=4, w=.01)  # wing
    soft(r, (-.28, -.20, .22), (.05, .01, .03), "#ffa0a0", det=3, w=0)  # cheek


def message_in_a_bottle():
    r = root((0, .55, 0))
    limb(r, [(-.20, 0, -.08), (.16, 0, .0)], [.075, .075], "#f2e4c0", n=10, seg=16)  # the rolled note
    ring(r, (-.02, 0, -.04), .08, .08, .015, "#d0302a", tilt=0)
    glass(r, (0, 0, -.12), (.26, .26, .48), upright, det=6, tint="#bfe8dc", edge="#3e7a6a")
    limb(r, [(0, 0, .32), (0, 0, .62)], [.10, .09], lambda p: mix("#cdeee4", "#6aa898", step(0, -.08, p.x)), n=10, w=.012)
    soft(r, (0, 0, .70), (.10, .10, .09), lambda p: mix("#c89a62", "#8a5e34", step(.05, -.05, p.z)), upright, det=4)  # cork


def painted_egg():
    r = root((0, -.25, 0))
    def paint(p):
        z = p.z
        if abs(z - (.10 + .05 * math.sin(math.atan2(p.x, -p.y) * 7))) < .045:
            return "#5cc8f0"
        if abs(z + .14) < .035:
            return "#ffd04a"
        if z > .26 and math.sin(math.atan2(p.x, -p.y) * 6) > .7 and abs(z - .34) < .04:
            return "#ffffff"
        if z < -.26 and math.sin(math.atan2(p.x, -p.y) * 8) > .6 and abs(z + .33) < .04:
            return "#8fe04a"
        return mix("#ffb6d6", "#e86aa0", step(.2, -.45, z))
    soft(r, (0, 0, 0), (.36, .36, .48), paint, lambda n, p: Vector((p.x * (1 - .16 * max(0, n.z)), p.y * (1 - .16 * max(0, n.z)), p.z)), det=7)
    shine(r, (-.14, -.30, .18), (.06, .02, .11))


def sun_hat():
    r = root((.25, 0, 0))
    straw = lambda p: mix("#f6dc8a", "#c8a050", .5 + .5 * math.sin(math.atan2(p.x, p.y) * 40) * .6 + step(.0, -.05, p.z) * .3)
    soft(r, (0, 0, -.05), (.86, .78, .045), straw, det=6)  # brim
    soft(r, (0, 0, .10), (.36, .34, .30), straw, lambda n, p: Vector((p.x, p.y, max(p.z, -.05))), det=6)  # crown
    ring(r, (0, 0, .04), .365, .345, .06, "#e2483a")
    b = bone("daisy", r, (.18, -.32, .08))
    b.rotation_euler = (-1.2, 0, 0)
    for i in range(8):
        leaf(b, (0, 0, 0), (0, i / 8 * math.tau, 0), (.035, .01, .10), "#ffffff", tip=.3)
    soft(b, (0, -.02, 0), (.04, .02, .04), "#ffc83a", det=4, w=.008)


def pumpkin():
    r = root((0, .1, 0))
    for i in range(8):
        a = i / 8 * math.tau
        soft(r, (math.sin(a) * .24, -math.cos(a) * .22, 0), (.27, .27, .40),
             lambda p: mix("#ff9a3a", "#d0561a", step(.1, -.35, p.z)), det=6, w=.014)
    soft(r, (0, 0, 0), (.40, .40, .40), "#e06a20", det=5, w=0)
    limb(r, [(0, 0, .30), (.02, 0, .46), (.10, 0, .56)], [.07, .06, .055], lambda p: mix("#8aa040", "#4e6a24", step(.4, .56, p.z)), n=14)
    leaf(r, (.06, 0, .40), (0, 1.5, -.4), (.14, .02, .30), lambda p: mix("#5aa040", "#3a7a2e", step(0, .2, p.z)), tip=.6, cup=.03)
    curl = [(-.04, 0, .40) if k == 0 else (-.04 - .06 * k + .08 * math.cos(k * 1.4), -.04, .44 + .07 * math.sin(k * 1.4)) for k in range(6)]
    limb(r, curl, [.012] * 6, "#5aa040", n=20, w=.006)
    shine(r, (-.30, -.26, .16), (.04, .01, .10))


def snow_globe():
    r = root()
    soft(r, (0, 0, -.42), (.42, .40, .14), lambda p: mix("#a8703a", "#5a3414", step(.05, -.12, p.z)), upright, det=6)  # base
    ring(r, (0, 0, -.34), .41, .39, .025, "#e0b048")
    soft(r, (0, 0, -.22), (.34, .32, .08), lambda p: mix("#ffffff", "#c8dcf0", step(0, -.06, p.z)), det=5)  # snow
    for k, (z, w) in enumerate(((-.12, .20), (.02, .15), (.15, .10))):  # the tree
        soft(r, (0, 0, z), (w, w, .12), "#3a9a5a", lambda n, p: Vector((p.x * (1 - .9 * max(0, n.z)), p.y * (1 - .9 * max(0, n.z)), p.z)), det=5)
    soft(r, (0, -.02, .27), (.035, .02, .035), "#ffd04a", det=3, w=0, emit=.8)
    rnd = random.Random(3)
    for _ in range(14):
        a, d, z = rnd.uniform(0, math.tau), rnd.uniform(.05, .30), rnd.uniform(-.10, .42)
        soft(r, (math.cos(a) * d, -.20 - .1 * abs(math.sin(a)), z), (.016,) * 3, "#ffffff", det=2, w=0, emit=.4)
    glass(r, (0, 0, .06), (.42, .42, .42), det=6, tint="#dff0ff", edge="#5a7a9a")


def pirate_coin():
    r = root((.35, 0, -.25))
    soft(r, (0, 0, 0), (.48, .08, .48), gold, facing, det=6, coat=.5)
    hoop(r, (0, -.075, 0), .40, .40, .022, "#c8901e")
    bone_ = "#fff0b0"
    soft(r, (0, -.09, .08), (.15, .03, .14), bone_, det=5, w=.008)  # the skull
    soft(r, (0, -.09, -.06), (.09, .03, .06), bone_, squarish(3), det=4, w=.008)
    for x in (-.055, .055):
        soft(r, (x, -.12, .07), (.04, .01, .045), "#6a4410", det=3, w=0)
    soft(r, (0, -.12, -.01), (.015, .01, .02), "#6a4410", det=3, w=0)
    for s in (-1, 1):
        limb(r, [(-.24, -.085, -.20 * s - .02), (.24, -.085, .20 * s - .02)], [.03, .03], bone_, n=8, w=.008)
        for x in (-.25, .25):
            soft(r, (x, -.085, (.20 if x * s > 0 else -.20) - .02), (.035, .03, .035), bone_, det=3, w=.008)
    shine(r, (-.22, -.09, .26), (.08, .01, .04), .3)


def ancient_pond_key():
    r = root((0, .30, 0))
    def brass(p):
        g = mix("#e0b060", "#8a5a20", step(.04, -.06, p.z))
        moss = abs(noise.noise(Vector((p.x * 6, p.y * 6, p.z * 6)))) < .10
        return mix(g, "#5a9a6a", .75) if moss else g
    hoop(r, (-.48, 0, 0), .20, .20, .055, brass)
    soft(r, (-.48, 0, 0), (.05, .05, .05), brass, det=4)
    limb(r, [(-.27, 0, 0), (.60, 0, 0)], [.05, .045], brass, n=16)
    for x, h in ((.36, .16), (.46, .22), (.56, .14)):
        soft(r, (x, 0, -.06 - h / 2), (.04, .04, h / 2), brass, squarish(4), det=4)
    ring(r, (-.20, 0, 0), .065, .065, .02, "#c89a4a")
    shine(r, (-.60, -.05, .12), (.04, .01, .03))


def golden_acorn():
    r = root((0, .32, 0))
    body = lambda p: mix("#ffe27a", "#c8901e", step(.25, -.55, p.z)) if p.z > -.62 else "#a8741a"
    soft(r, (0, 0, -.12), (.44, .42, .54), body,
         lambda n, p: Vector((p.x * (1 - .38 * max(0, -n.z) ** 2), p.y * (1 - .38 * max(0, -n.z) ** 2), p.z)), det=6, coat=.5)
    soft(r, (0, 0, -.68), (.06, .06, .07), "#a8741a", det=4)
    hat = bone("hat", r, (0, 0, .22))
    def hc(p):
        a, th = math.atan2(p.x, p.y), math.acos(max(-1, min(1, p.z / .36)))
        u, v = a * 9 / math.tau, th * 2.6
        near = .5 - max(abs((u + v) % 1 - .5), abs((u - v) % 1 - .5))
        return mix("#d8a038", "#8a5a14", step(.075, .05, near) * step(.10, .35, th))
    soft(hat, (0, 0, 0), (.52, .50, .34), hc, lambda n, p: Vector((p.x, p.y, max(p.z, -.02))), det=6)
    ring(hat, (0, 0, 0), .51, .49, .065, "#b07a20", n=72)
    limb(hat, [(0, 0, .30), (.02, 0, .42), (.10, 0, .50)], [.055, .045, .055], "#8a5a14", n=12)
    shine(r, (-.18, -.32, .02), (.07, .03, .15), .6)
    for x, z, k in ((.55, .30, .07), (-.55, -.30, .05), (.45, -.50, .04)):  # sparkles
        for a in (0, math.pi / 2):
            limb(r, [(x - k * math.cos(a), -.5, z - k * math.sin(a)), (x + k * math.cos(a), -.5, z + k * math.sin(a))], [.004, .018, .004][:2], "#fff6c0", n=6, w=0, emit=1)


def treasure_chest():
    r = root((0, 0, .30))
    wood = lambda p: mix("#a8703a", "#5a3414", .5 * step(.0, -.30, p.z) + .3 * (math.sin(p.z * 40) > .85))
    soft(r, (0, 0, -.20), (.56, .36, .26), wood, squarish(5), det=6)  # the box
    lid = bone("lid", r, (0, .34, .06))
    lid.rotation_euler = (-1.25, 0, 0)
    def half(n, p):
        q = p / (abs(n.x) ** 5 + (n.y ** 2 + n.z ** 2) ** 2.5) ** .2
        return Vector((q.x, q.y, max(q.z, 0)))
    soft(lid, (0, -.34, .0), (.56, .34, .20), wood, half, det=6)
    for x in (-.36, .36):
        soft(lid, (x, -.34, .02), (.06, .35, .21), gold, half, det=5)
        soft(r, (x, -.01, -.20), (.06, .37, .27), gold, squarish(5), det=5)
    soft(r, (0, -.37, -.06), (.08, .03, .09), gold, squarish(3), det=4)  # the lock
    soft(r, (0, -.40, -.07), (.018, .01, .03), "#2e1a08", det=3, w=0)
    rnd = random.Random(8)
    for i in range(38):  # the heap of coins
        x, y = rnd.uniform(-.46, .46), rnd.uniform(-.26, .26)
        z = .08 + .14 * (1 - (x / .5) ** 2) * (1 - (y / .3) ** 2) + rnd.uniform(-.02, .02)
        c = bone("coin", r, (x, y, z))
        c.rotation_euler = (rnd.uniform(-.5, .5) + math.pi / 2, rnd.uniform(-.5, .5), 0)
        soft(c, (0, 0, 0), (.08, .022, .08), gold, facing, det=4, w=.008)
    for x, y, col in ((-.12, -.18, "#e83a6a"), (.18, -.12, "#3ac8e8"), (.02, .05, "#7fe04a")):
        soft(r, (x, y, .24), (.055, .055, .05), col, det=4, w=.008)
        shine(r, (x - .02, y - .05, .27), (.015, .005, .015), .5)
    for x, z in ((.66, -.42), (-.64, -.44)):  # spilled
        c = bone("spill", r, (x, -.25, z))
        c.rotation_euler = (1.3, 0, .4)
        soft(c, (0, 0, 0), (.08, .022, .08), gold, facing, det=4, w=.008)


ITEMS = {f.__name__.replace("_", "-"): f for f in (
    old_garden_boot, tin_can, soggy_map, tangled_line, bent_spoon, chipped_teacup, lost_mitten, broken_kite, flip_flop,
    pinecone, rubber_duck, message_in_a_bottle, painted_egg, sun_hat, pumpkin, snow_globe, pirate_coin, ancient_pond_key,
    golden_acorn, treasure_chest)}

if __name__ == "__main__":
    for name, make in ITEMS.items():
        if WANT and name not in WANT:
            continue
        scene()
        make()
        shoot(f"{OUT}/{name}.png")
        print(name, "done", flush=True)
