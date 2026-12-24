"""Pond Cast's crabs, lobsters, shrimp, shells, rays, squid and octopus in the critters' cartoon paint, each built
on its real animal's body plan (legs, claws, arms and shells it really has) and painted from its row in
pond_fish.REAL (back, side, belly, legs or fins, and its markings).

    python sea3d.py <out dir> [kind ...]

<kind>.png, 640 x 384. Needs src/ on the path (for pond_fish)."""
import math, os, random, sys
from kit import *
from parts import limb, outline_shape, soft
from forms import ring

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "..", "src"))
from sprigcast import pond_fish  # noqa: E402

OUT = sys.argv[1] if len(sys.argv) > 1 else "/tmp/sea3d/out"
WANT = sys.argv[2:]
os.makedirs(OUT, exist_ok=True)
W, H = 640, 384


def scene(scale=2.0, up=3.2):
    """Seen from in front and `up` above (0: side on, 10: from straight above)."""
    s = reset(W, 16)
    s.render.resolution_x, s.render.resolution_y = W, H
    s.cycles.max_bounces = 0
    s.cycles.transparent_max_bounces = 16
    for l in list(bpy.data.lights):
        bpy.data.lights.remove(l)
    cam = s.camera
    cam.data.ortho_scale = scale
    cam.location = (0, -10, up)
    cam.rotation_euler = (Vector((0, 0, 0)) - cam.location).to_track_quat("-Z", "Y").to_euler()
    return s


def root(turn=(0, 0, 0)):
    r = bone("root")
    r.rotation_euler = turn
    return r


def shade(a, b, lo, hi, axis="z"):
    """a colour fading to b along an axis (a lambda for soft/limb)."""
    i = "xyz".index(axis)
    return lambda p: mix(a, b, step(lo, hi, p[i]))


def mark(row, kind):
    for m in str(row.get("marks") or "").split(";"):
        bits = m.split(":")
        if bits[0] == kind:
            return bits[1] if len(bits) > 1 else True
    return None


def dark(c, k=.45):
    c = c.lstrip("#")
    return "#" + "".join("%02x" % int(int(c[i:i + 2], 16) * (1 - k)) for i in (0, 2, 4))


def pale(c, k=.4):
    c = c.lstrip("#")
    return "#" + "".join("%02x" % int(int(c[i:i + 2], 16) + (255 - int(c[i:i + 2], 16)) * k) for i in (0, 2, 4))


def stalk_eye(r, at, s, col, long=.10):
    x, y, z = at
    limb(r, [(x, y, z), (x + s * .02, y - .02, z + long)], [.022, .018], col, n=6, seg=8, w=.008)
    soft(r, (x + s * .02, y - .03, z + long + .02), (.04, .04, .04), "#141418", det=4, w=.006)
    soft(r, (x + s * .02 - .012, y - .065, z + long + .035), (.012, .005, .012), "#ffffff", det=3, w=0, emit=1)


def leg(r, base, out, col, k=1.0, joints=3, thick=.035):
    """A jointed walking leg from base, reaching out (x side) and down to the ground."""
    x, y, z = base
    s = 1 if out > 0 else -1
    pts = [(x, y, z), (x + out * .45 * k, y + .02, z + .16 * k), (x + out * .85 * k, y + .04, z + .02 * k),
           (x + out * 1.05 * k, y + .05, z - .22 * k)]
    limb(r, pts[:joints + 1], [thick, thick * .9, thick * .7, thick * .35][:joints + 1], col, n=14, seg=8)


# Crustaceans ----------------------------------------------------------------------------------------------------

def crab(row, king=False, river=False):
    back, side, belly, legs = row["palette"]
    r = root((0, 0, 0))
    wide = .62 if not king else .48
    def shell(n, p):
        q = Vector((p.x, p.y, p.z))
        if not king and abs(n.x) > .75:  # a blue crab's long side spines
            q.x *= 1 + .35 * (abs(n.x) - .75) / .25 * (1 - abs(n.z))
        return q
    paint = lambda p: mix(back, side, step(.04, -.06, p.z))
    soft(r, (0, 0, .05), (wide, .40, .16), paint, shell, det=6)
    if king:  # spines all over the back
        rnd = random.Random(2)
        for _ in range(22):
            a, b = rnd.uniform(0, math.tau), rnd.uniform(.2, .9)
            x, y = math.cos(a) * wide * b * .9, math.sin(a) * .38 * b * .9 - .02
            soft(r, (x, y, .17 - .1 * b * b), (.03, .03, .05), dark(back, .1), det=3, w=.006)
    soft(r, (0, .02, -.06), (wide * .85, .34, .08), belly, det=5)  # the underside
    for s in (-1, 1):
        for i in range(4):  # four pairs of walking legs (a blue crab's last pair are paddles)
            y = -.10 + i * .11
            if i == 3 and not king and not river and row["kind"] in ("blue-crab",):
                limb(r, [(s * wide * .85, y, .0), (s * wide * 1.15, y + .06, .08), (s * wide * 1.3, y + .10, .10)],
                     [.03, .03, .02], legs, n=10, seg=8)
                soft(r, (s * wide * 1.38, y + .12, .10), (.08, .02, .05), legs, det=4, w=.008)
                continue
            leg(r, (s * wide * .85, y, .0), s * (.36 if not king else .62), legs, 1.0, thick=.034 if not king else .04)
        # the claws
        claw = legs if row["kind"] != "blue-crab" else "#3a78d0"
        arm = [(s * wide * .6, -.30, .02), (s * wide * .95, -.46, .10), (s * wide * .75, -.62, .14)]
        limb(r, arm, [.045, .05, .055], claw, n=14)
        big = .62 if not king else .45
        cx, cy, cz = s * wide * .62, -.70, .20
        tip = mark(row, "claws")
        soft(r, (cx, cy, cz), (.17 * big / .62, .12, .11), lambda p, c=claw: mix(c, dark(c, .25), step(.0, -.1, p.z - cz)), det=5)
        limb(r, [(cx - s * .08, cy - .04, cz + .03), (cx - s * .22, cy - .06, cz + .06)], [.035, .015],
             tip if isinstance(tip, str) else dark(claw, .25), n=8)
        limb(r, [(cx - s * .08, cy - .04, cz - .04), (cx - s * .20, cy - .06, cz - .03)], [.03, .012],
             tip if isinstance(tip, str) else dark(claw, .35), n=8)
        stalk_eye(r, (s * .10, -.36, .14), s, side)
    soft(r, (-.20, -.30, .17), (.08, .02, .03), "#ffffff", det=3, w=0, emit=.4)  # a little shine


def hermit(row):
    back, side, belly, legs = row["palette"]
    r = root((0, 0, -.35))
    shell = mark(row, "shell") or "#d8b888"
    # a borrowed coiled shell, the crab's front poking out of its mouth
    b = bone("shell", r, (.18, .05, .02))
    b.rotation_euler = (0, -1.0, 0)
    spiral(b, (0, 0, 0), .36, shell, 3, lip=pale(shell, .35))
    soft(r, (-.20, -.05, .0), (.18, .2, .16), side, det=5)
    for s in (-1, 1):
        leg(r, (-.25, -.05 + s * .1, -.02), -.32, legs, .8, thick=.03)
    soft(r, (-.42, -.18, .05), (.15, .09, .1), lambda p: mix(back, dark(back, .2), step(0, -.08, p.z)), det=5)  # big claw
    soft(r, (-.36, .08, .02), (.08, .06, .06), back, det=4)
    for s in (-1, 1):
        stalk_eye(r, (-.32, s * .06 - .08, .12), s, side, .12)


def lobster(row, spiny=False, cray=False):
    back, side, belly, legs = row["palette"]
    r = root((0, 0, 0))
    paint = lambda p: mix(back, side, step(.04, -.08, p.z))
    soft(r, (-.18, 0, 0), (.34, .17, .15), paint, det=6)  # the carapace
    soft(r, (-.52, 0, .02), (.08, .05, .05), back, det=4)  # rostrum
    for i in range(6):  # the tail, segment by segment
        x = .14 + i * .1
        soft(r, (x, 0, -.01 - .015 * i), (.075, .14 - .01 * i, .11 - .01 * i), paint, det=4, w=.012)
    for i, a in enumerate((-.55, -.25, 0, .25, .55)):  # the tail fan
        b = bone("fan", r, (.74, 0, -.10))
        b.rotation_euler = (0, 0, a)
        soft(b, (.08, 0, 0), (.09, .05, .025), back if i != 2 else side, det=4, w=.010)
    for s in (-1, 1):
        for i in range(4):
            leg(r, (-.12 + i * .08, s * .14, -.08), s * .22, legs, .7, thick=.022)
        if spiny:  # thick spiny antennae, no claws
            limb(r, [(-.48, s * .06, .05), (-.75, s * .25, .12), (-1.0, s * .45, .08)], [.04, .03, .012], legs, n=18)
            for k in range(6):
                t = (k + 1) / 7
                soft(r, (-.48 - .5 * t, s * (.06 + .37 * t), .11 - .03 * t), (.015, .015, .02), pale(legs, .3), det=3, w=0)
        else:  # thin antennae, then the claws
            limb(r, [(-.48, s * .05, .03), (-.80, s * .22, .1), (-1.0, s * .50, .05)], [.012, .008, .004], legs, n=18, w=.006)
            arm = [(-.30, s * .14, .0), (-.45, s * .30, .04), (-.62, s * .32, .06)]
            limb(r, arm, [.04, .045, .05], legs, n=12)
            big = 1.0 if not cray else .75
            soft(r, (-.80, s * .34, .06), (.20 * big, .085 * big, .07 * big), lambda p: mix(back, dark(back, .2), step(0, -.05, p.z)), det=5)
            limb(r, [(-.95, s * .30, .08), (-1.08, s * .27, .09)], [.03, .01], back, n=6)
            limb(r, [(-.95, s * .38, .06), (-1.06, s * .40, .06)], [.025, .01], back, n=6)
            white = mark(row, "claws")
            if isinstance(white, str):
                soft(r, (-.92, s * .34, .10), (.03, .02, .02), white, det=3, w=0)
        stalk_eye(r, (-.44, s * .05, .07), s, back, .05)
    spots = mark(row, "spots")
    if isinstance(spots, str):
        for x, y in ((.1, .06), (.3, -.05), (.5, .04), (-.1, -.08), (-.25, .06)):
            soft(r, (x, y, .12), (.02, .02, .01), spots, det=3, w=0)


def shrimp(row, mantis=False):
    back, side, belly, legs = row["palette"]
    r = root((0, 0, 0))
    curve = [(-.55, 0, .05), (-.25, 0, .12), (.05, 0, .12), (.30, 0, .05), (.45, 0, -.08), (.52, 0, -.22)] if not mantis else \
        [(-.6, 0, .02), (-.3, 0, .05), (0, 0, .05), (.3, 0, .03), (.55, 0, -.02)]
    rad = [.11, .14, .13, .10, .08, .05] if not mantis else [.10, .11, .11, .10, .07]
    body = (lambda p: mix(back, belly, step(.08, -.05, p.z))) if not mantis else \
        (lambda p: mix(back, side, step(.0, .4, p.x)))
    limb(r, curve, rad, body, n=36, seg=20)
    for i in range(5):  # segment lines
        t = .35 + .12 * i
        k = int(t * (len(curve) - 1))
        x, _, z = curve[min(k, len(curve) - 1)]
        ring(r, (x, 0, z), rad[k] * 1.02, rad[k] * 1.02, .012, dark(back, .2), w=0)
    tail = curve[-1]
    for a in (-.6, -.2, .2, .6):  # tail fan
        b = bone("fan", r, tail)
        b.rotation_euler = (0, .9 if not mantis else 0, a)
        soft(b, (.08, 0, 0), (.09, .04, .015), legs, det=4, w=.008)
    for i in range(5):  # little legs below
        x = -.35 + i * .12
        limb(r, [(x, -.04, -.03), (x - .03, -.08, -.16)], [.015, .008], legs, n=6, w=.006)
    head = curve[0]
    limb(r, [head, (head[0] - .3, -.05, head[2] + .1), (head[0] - .7, -.1, head[2] + .3)], [.010, .006, .003],
         legs, n=16, w=.004)  # antennae
    limb(r, [head, (head[0] - .3, .05, head[2] + .05), (head[0] - .65, .12, head[2] + .15)], [.010, .006, .003],
         legs, n=16, w=.004)
    if mantis:  # big stalked eyes and the folded striking clubs
        for s in (-1, 1):
            stalk_eye(r, (head[0] - .02, s * .05 - .05, head[2] + .06), s, "#e8503a", .08)
        for s in (-1, 1):
            limb(r, [(head[0] + .08, s * .07 - .06, -.06), (head[0] - .06, s * .09 - .08, -.16), (head[0] + .02, s * .09 - .09, -.22)],
                 [.035, .04, .03], legs, n=12)
            soft(r, (head[0] + .04, s * .09 - .10, -.22), (.05, .04, .04), "#f2d84a", det=4)
    else:
        soft(r, (head[0] + .04, -.08, head[2] + .05), (.035, .03, .035), "#141418", det=4, w=.006)
        soft(r, (head[0] + .03, -.11, head[2] + .065), (.01, .005, .01), "#ffffff", det=3, w=0, emit=1)
        soft(r, (head[0] - .08, 0, head[2] + .06), (.12, .02, .02), side, det=3)  # rostrum


# Shells ---------------------------------------------------------------------------------------------------------

def clam(row, kind="clam"):
    back, side, belly, inner = row["palette"]
    r = root((-.5, 0, .15))
    rnd = random.Random(row["kind"])
    def valve(n, p):
        q = Vector((p.x, p.y, p.z))
        if kind == "oyster":
            q *= 1 + .12 * noise.noise(Vector(n) * 3.0)
        if kind == "scallop":  # a fan with a wavy edge, ribs fanning out from the hinge
            a = math.atan2(p.x, p.z + .45)
            q.x *= 1 + .05 * math.cos(a * 17) - .35 * max(0, -p.z / .52) ** 2
            q.z *= 1 + .05 * math.cos(a * 17)
        if kind == "mussel":
            q.x *= 1 - .45 * max(0, -n.x)
        return q
    size = {"clam": (.58, .26, .48), "oyster": (.62, .18, .50), "scallop": (.58, .2, .52), "mussel": (.70, .20, .32)}[kind]
    paint = lambda p: mix(side, back, step(-.3, .45, p.z + .2 * math.sin(p.x * 9)))
    if kind == "scallop":
        paint = lambda p: mix(side, dark(back, .15), (.5 + .5 * math.cos(math.atan2(p.x, p.z + .45) * 17)) ** 3)
    if kind == "clam":
        paint = lambda p: mix(side, dark(back, .1), .5 + .5 * math.sin(math.hypot(p.x, p.z + .4) * 30))
    soft(r, (0, 0, 0), size, paint, valve, det=6)
    if kind == "scallop":  # the ears either side of the hinge, a row of blue eyes
        for s in (-1, 1):
            soft(r, (s * .14, 0, -.46), (.12, .05, .07), side, det=4)
        for i in range(12):
            a = -1.2 + i * .22
            soft(r, (math.sin(a) * .55, -.05, math.cos(a) * .48 - .05), (.016, .01, .016), "#3a8ae8", det=3, w=0, emit=.6)
    if kind == "clam":
        soft(r, (0, -.02, -.44), (.10, .1, .08), dark(back, .2), det=4)  # the hinge's bump
    if kind == "mussel":  # a hint of the shell's sheen
        soft(r, (-.15, -.17, .08), (.25, .01, .05), "#6a7ab0", det=3, w=0)
    else:
        soft(r, (-.18, -.2, .18), (.07, .02, .05), "#ffffff", det=3, w=0, emit=.3)


def spiral(r, at, big, col, turns=4, spikes=False, lip=None):
    """A coiled shell: whorls getting smaller up to its tip."""
    x0, y0, z0 = at
    for i in range(turns + 2):
        t = i / (turns + 1)
        rad = big * (1 - .82 * t)
        z = z0 + big * 1.3 * t ** .8
        soft(r, (x0 + big * .25 * t, y0, z), (rad, rad * .9, rad * .75),
             lambda p, t=t: mix(pale(col, .25 * t), dark(col, .3), step(.0, -.3, p.y + p.z * .2)), det=5)
        if spikes and i < turns:
            for k in range(7):
                a = k / 7 * math.tau
                soft(r, (x0 + math.cos(a) * rad * .95, y0 + math.sin(a) * rad * .85, z + rad * .5),
                     (.04 * big / .4, .04 * big / .4, .09 * big / .4), pale(col, .15), det=3, w=.008)
    if lip:  # the flared opening
        soft(r, (x0 - big * .55, y0 - big * .35, z0 - big * .1), (big * .6, big * .12, big * .75), lip, det=5)


def conch(row):
    back, side, belly, fins = row["palette"]
    r = root((0, 0, 0))
    paint = lambda p: mix(pale(side, .1), dark(side, .25), step(.1, -.3, p.z))
    soft(r, (0, 0, 0), (.42, .34, .36), paint, det=6)  # the big body whorl
    for i in range(4):  # the spire, up and to the right
        t = (i + 1) / 4
        soft(r, (.18 + .30 * t, .02, .20 + .20 * t), (.30 * (1 - .75 * t), .26 * (1 - .75 * t), .14 * (1 - .6 * t)),
             paint, det=5, w=.012)
    for k in range(7):  # blunt knobs on the shoulder
        a = -2.4 + k * .55
        soft(r, (math.cos(a) * .30 + .05, math.sin(a) * .26, .26 + .06 * math.cos(a)), (.06, .06, .08),
             pale(side, .2), det=3, w=.008)
    # the flared pink lip and its opening
    soft(r, (-.30, -.18, -.06), (.30, .10, .40), lambda p: mix(belly, pale(belly, .4), step(-.3, .3, p.z)), det=5)
    soft(r, (-.18, -.27, -.10), (.10, .03, .26), dark(belly, .25), det=4, w=0)


def snail(row):
    back, side, belly, fins = row["palette"]
    r = root((0, 0, 0))
    soft(r, (-.08, 0, -.22), (.62, .25, .10), lambda p: mix(pale(back, .2), dark(back, .2), step(.0, -.08, p.z)), det=5)  # foot
    soft(r, (-.58, 0, -.1), (.12, .12, .1), pale(back, .15), det=4)  # head
    for s in (-1, 1):  # tentacles, eyes at their base
        limb(r, [(-.62, s * .06 - .03, -.04), (-.82, s * .12 - .06, .12)], [.02, .012], pale(back, .2), n=8)
        soft(r, (-.64, s * .07 - .09, -.02), (.02, .012, .02), "#141418", det=3, w=0)
    bands = mark(row, "bands")
    spiral(r, (.05, .02, .08), .38, side, 3)
    if isinstance(bands, str):
        for k in range(3):
            ring(r, (.05 + .04 * k, .02, .02 + .18 * k), .36 - .1 * k, .32 - .1 * k, .014, bands, tilt=.08, w=0)


def nautilus(row):
    back, side, belly, fins = row["palette"]
    r = root((0, 0, 0))
    rnd = random.Random(1)
    def stripes(p):
        a = math.atan2(p.z, p.x)
        return fins if math.sin(a * 7 + math.hypot(p.x, p.z) * 9) > .45 and p.z > -.1 else side
    soft(r, (.08, 0, .05), (.55, .32, .55), stripes,
         lambda n, p: Vector((p.x, p.y * (1 - .2 * abs(n.z)), p.z)), det=6)
    soft(r, (.18, -.27, .12), (.14, .06, .14), dark(fins, .2), det=4, w=.008)  # the coil's middle
    soft(r, (-.42, -.02, -.12), (.18, .22, .22), pale(fins, .4), det=5)  # the hood
    soft(r, (-.40, -.20, -.02), (.05, .03, .05), "#141418", det=4, w=.006)
    for i in range(14):  # many little tentacles
        a = -.9 + i * .12
        limb(r, [(-.5, -.05 + .01 * i, -.2), (-.65 - .05 * math.cos(a), -.1 + .015 * i, -.28 + .12 * math.sin(a)),
                 (-.78 - .08 * math.cos(a), -.12 + .02 * i, -.32 + .2 * math.sin(a))], [.022, .016, .008],
             pale(fins, .5), n=10, seg=6, w=.006)


def sand_dollar(row):
    back, side, belly, fins = row["palette"]
    r = root((1.1, 0, 0))
    soft(r, (0, 0, 0), (.6, .6, .07), lambda p: mix(side, back, step(.3, .6, math.hypot(p.x, p.y))), det=6)
    for k in range(5):  # the five-petal flower on its back
        a = k / 5 * math.tau + math.pi / 2
        b = bone("petal", r, (math.cos(a) * .2, math.sin(a) * .2, .07))
        b.rotation_euler = (0, 0, a)
        soft(b, (0, 0, 0), (.16, .05, .01), pale(side, .35), det=4, w=.006)
    soft(r, (0, 0, .07), (.04, .04, .01), dark(side, .15), det=3, w=0)


def starfish(row):
    back, side, belly, fins = row["palette"]
    r = root((1.05, 0, .2))
    soft(r, (0, 0, 0), (.2, .2, .1), side, det=5)
    for k in range(5):
        a = k / 5 * math.tau + math.pi / 2
        pts = [(math.cos(a) * d, math.sin(a) * d + .02 * math.sin(d * 9), .06 * (1 - d)) for d in (0, .25, .5, .7)]
        limb(r, pts, [.16, .12, .07, .03], lambda p: mix(side, back, step(.06, .0, p.z)), n=16)
        for d in (.15, .3, .45, .58):
            soft(r, (math.cos(a) * d, math.sin(a) * d, .1 * (1 - d) + .02), (.018, .018, .015), pale(belly, .2), det=3, w=0)


# Rays -----------------------------------------------------------------------------------------------------------

def ray(row, kind="ray"):
    back, side, belly, fins = row["palette"]
    top = root((1.0, 0, 0))
    r = bone("spin", top)
    r.rotation_euler = (0, 0, -.35 if kind == "ray" else -math.pi / 2 + .12)
    if kind == "ray":
        river = row["kind"] == "river-stingray"
        def disc(n, p):
            if river:
                return p
            a = math.atan2(p.y, p.x)  # a stingray's diamond
            k = abs(math.cos(a)) ** 1.4 + abs(math.sin(a)) ** 1.4
            return Vector((p.x / k ** .3, p.y / k ** .3, p.z))
        soft(r, (0, 0, 0), (.62, .55, .07), lambda p: mix(back, side, step(.0, .5, -p.y)), disc, det=6)
    else:
        wing = .95 if kind == "manta" else .82
        pts = [(-.44, 0), (-.40, .12), (-.22, wing * .30), (.12, wing), (.24, wing * .95), (.20, wing * .45), (.38, .10),
               (.42, 0), (.38, -.10), (.20, -wing * .45), (.24, -wing * .95), (.12, -wing), (-.22, -wing * .30), (-.40, -.12)]
        b = bone("wings", r, (0, 0, 0))
        b.rotation_euler = (math.pi / 2, 0, 0)
        outline_shape(b, (0, 0, 0), pts, .06, lambda p: back, puff=.6, w=.014)
        if kind == "manta":  # pale edges to the wings, the two horn-like fins in front
            for s in (-1, 1):
                soft(r, (-.44, s * .13, 0), (.13, .04, .03), back, det=4, w=.010)
                soft(r, (-.08, s * .24, .05), (.09, .10, .012), pale(back, .6), det=3, w=0)
        else:  # an eagle ray's duck bill of a snout
            soft(r, (-.46, 0, .0), (.14, .08, .05), back, det=4, w=.010)
    spots = mark(row, "spots")
    rnd = random.Random(row["kind"])
    if isinstance(spots, str):
        for _ in range(40):
            x, y = rnd.uniform(-.2, .3), rnd.uniform(-.7, .7)
            if kind == "eagleray" and not (-.30 + .50 * abs(y) / .82 < x < .30 - .12 * abs(y)):
                continue
            soft(r, (x, y, .07), (.025, .025, .006), spots, det=3, w=0)
    oc = mark(row, "ocelli")
    if isinstance(oc, str):  # a river stingray's orange eye-rings
        for _ in range(26):
            x, y = rnd.uniform(-.45, .45), rnd.uniform(-.45, .45)
            if math.hypot(x / .55, y / .5) > .9:
                continue
            soft(r, (x, y, .068), (.04, .04, .005), oc, det=3, w=0)
            soft(r, (x, y, .072), (.02, .02, .005), dark(back, .2), det=3, w=0)
    front = -.3 if kind != "ray" else -.30
    for s in (-1, 1):  # eyes on top, the breathing holes behind them
        soft(r, (front, s * .09, .07), (.03, .025, .02), "#141418", det=3, w=.006)
        soft(r, (front + .07, s * .09, .065), (.02, .015, .01), dark(back, .4), det=3, w=0)
    tail = [(.26 if kind != "ray" else .50, 0, 0), (.8, 0, -.02), (1.1, .05, -.04), (1.35, .1, -.05)]
    limb(r, tail, [.05, .03, .015, .004], back, n=24, w=.010)
    if kind == "ray":  # the barb
        limb(r, [(.85, 0, .01), (.98, .02, .02)], [.012, .003], "#d8d0c0", n=6, w=.006)


# Squid and octopus -----------------------------------------------------------------------------------------------

def squid(row, cuttle=False):
    back, side, belly, fins = row["palette"]
    r = root((0, 0, 0))
    spots = mark(row, "spots")
    zebra = mark(row, "zebra")
    rnd = random.Random(row["kind"])

    def skin(p):
        c = mix(back, belly, step(.05, -.12, p.z))
        if isinstance(zebra, str) and math.sin(p.x * 30 + p.z * 8) > .5 and p.z > -.02:
            return tuple(lin(zebra))
        return c
    if cuttle:
        soft(r, (.15, 0, 0), (.52, .24, .20), skin, det=6)  # the mantle
        soft(r, (.15, 0, -.02), (.55, .28, .05), pale(side, .2), det=5)  # its frill of fin all round
        head = (-.38, 0, -.02)
    else:
        soft(r, (.25, 0, 0), (.60, .15, .15), skin, lambda n, p: Vector((p.x, p.y * (1 - .55 * max(0, n.x) ** 2),
                                                                         p.z * (1 - .55 * max(0, n.x) ** 2))), det=6)
        for s in (-1, 1):  # the fins at the end, a diamond
            soft(r, (.72, 0, s * .12), (.16, .03, .12), side, det=4)
        head = (-.40, 0, 0)
    if isinstance(spots, str):
        for _ in range(60):
            x, a = rnd.uniform(-.25, .8), rnd.uniform(0, math.pi)
            soft(r, (x, -math.sin(a) * .15, math.cos(a) * .15), (.012, .006, .012), spots, det=2, w=0)
    soft(r, head, (.14, .14, .13), mix(back, side, .3), det=5)
    eye(r, (head[0], -.12, head[2] + .03), .06, iris="#c8a040", look=(0, -1, 0))
    if cuttle:  # its W-shaped pupil reads as a dark band
        soft(r, (head[0], -.18, head[2] + .03), (.035, .006, .012), "#141418", det=3, w=0)
    for i in range(8):  # eight arms
        a = -.8 + i * .23
        tip = (head[0] - .45 - .1 * math.cos(a * 2), .02 * i - .08, head[2] + .25 * math.sin(a))
        limb(r, [(head[0] - .08, 0, head[2]), (head[0] - .25, .01 * i - .04, head[2] + .12 * math.sin(a)), tip],
             [.04, .028, .008], lambda p: mix(back, belly, step(.0, -.06, p.z - head[2])), n=14, seg=8, w=.008)
    for s in (-1, 1):  # the two long feeding tentacles
        limb(r, [(head[0] - .08, s * .02, head[2] - .02), (head[0] - .55, s * .05, head[2] - .1 + s * .05),
                 (head[0] - .85, s * .06, head[2] - .05 + s * .1)], [.025, .015, .012], side, n=18, seg=8, w=.008)
        soft(r, (head[0] - .9, s * .06, head[2] - .04 + s * .1), (.06, .03, .03), side, det=4, w=.008)


def octopus(row):
    back, side, belly, fins = row["palette"]
    r = root((0, 0, 0))
    rings = mark(row, "rings")
    rnd = random.Random(row["kind"])

    def skin(p):
        c = mix(back, side, step(.3, -.1, p.z))
        return c
    soft(r, (.08, .12, .38), (.30, .30, .36), skin, lambda n, p: Vector((p.x + .12 * max(0, n.z), p.y + .05 * max(0, n.z), p.z)), det=6)
    for x, z in ((.0, .55), (.2, .45), (.12, .25), (-.12, .32)):  # bumpy skin
        soft(r, (x, -.15, z), (.03, .01, .025), dark(back, .15), det=3, w=0)
    for s in (-1, 1):
        soft(r, (s * .16, -.22, .10), (.07, .05, .07), mix(back, side, .4), det=4)  # eye bumps
        eye(r, (s * .16, -.27, .10), .05, iris="#d8b050", look=(s * .3, -1, .1))
    if isinstance(rings, str):
        for _ in range(26):
            a, z = rnd.uniform(-2.6, -.5), rnd.uniform(.15, .65)
            x, y = math.cos(a) * .3, math.sin(a) * .3 + .12
            if y < -.1:
                ring(r, (x, y - .01, z), .035, .035, .009, rings, w=0)
    for i in range(8):  # eight arms, curling out along the ground, suckers under them
        a = math.pi + (i - 3.5) * .42
        d = Vector((math.cos(a) * -1, math.sin(a), 0)) if False else Vector((math.sin((i - 3.5) * .42), -math.cos((i - 3.5) * .42), 0))
        curl = .6 if i % 2 else -.6
        pts = []
        for k in range(7):
            t = k / 6
            side_ = Vector((-d.y, d.x, 0)) * curl * t * t * .35
            pts.append(tuple(Vector((0, .05, .05)) + d * (.12 + .7 * t) + side_ + Vector((0, 0, -.06 - .08 * math.sin(t * 3) + .2 * t ** 3))))
        limb(r, pts, [.09, .075, .06, .045, .03, .018, .008], lambda p: mix(back, side, step(.0, -.08, p.z)), n=30, seg=10)
        for k in range(1, 6):
            x, y, z = pts[k]
            soft(r, (x, y - .02, z - .045 + .01 * k), (.022 - .003 * k, .022 - .003 * k, .01), pale(belly, .3), det=3, w=0)


MAKERS = {"crab": crab, "kingcrab": lambda r: crab(r, king=True), "hermit": hermit, "lobster": lobster,
          "spiny": lambda r: lobster(r, spiny=True), "crayfish": lambda r: lobster(r, cray=True), "shrimp": shrimp,
          "mantis": lambda r: shrimp(r, mantis=True), "clam": clam, "oyster": lambda r: clam(r, "oyster"),
          "scallop": lambda r: clam(r, "scallop"), "mussel": lambda r: clam(r, "mussel"), "conch": conch,
          "snail": snail, "nautilus": nautilus, "sanddollar": sand_dollar, "starfish": starfish, "ray": ray,
          "eagleray": lambda r: ray(r, "eagleray"), "manta": lambda r: ray(r, "manta"), "squid": squid,
          "cuttlefish": lambda r: squid(r, cuttle=True), "octopus": octopus}
# How each is seen: (camera width, how high above) - rays and stars from above, shrimp and squid from the side.
VIEW = {"crab": (2.3, 4.0), "kingcrab": (2.6, 4.0), "hermit": (1.7, 2.5), "lobster": (2.5, 6.0), "spiny": (2.6, 6.0),
        "crayfish": (2.5, 6.0), "shrimp": (2.6, 1.5), "mantis": (2.6, 3.0), "ray": (3.2, 3.0), "eagleray": (3.6, 3.0),
        "manta": (3.6, 3.0), "sanddollar": (2.2, 4.0), "starfish": (2.8, 4.0),
        "nautilus": (2.2, 2.5), "conch": (2.0, 3.0), "squid": (3.3, 1.5), "cuttlefish": (3.0, 1.8), "octopus": (3.2, 2.6)}


def rows():
    out = {}
    for r in pond_fish.real_rows():
        if r["form"] in MAKERS:
            out.setdefault(r["kind"], r)
    return out


if __name__ == "__main__":
    for kind, row in rows().items():
        if WANT and kind not in WANT:
            continue
        scale, up = VIEW.get(row["form"], (1.8, 3.0))
        scene(scale, up)
        MAKERS[row["form"]](row)
        shoot(f"{OUT}/{kind}.png")
        print(kind, "done", flush=True)
