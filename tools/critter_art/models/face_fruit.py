"""Critter Faces' fruit and vegetable faces: the fruit fills the camera, with drawn eyes and a mouth that opens and
closes with the streamer's (user 2026-12-23: "have the mouth move with mine").

    python face_fruit.py <out> <open,open,...> [name ...]          sample pictures, one per mouth opening
    ASSETS=1 python face_fruit.py <out> <open,open,...> [name ...]  the plugin's pictures: <name>.png (no mouth),
                                                                    <name>-mouth-<open>.png and <name>.json"""
import sys, os, math, random, json
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from forms import *
OUT = sys.argv[1]; OPENS = [float(v) for v in sys.argv[2].split(",")]; WANT = sys.argv[3:]
os.makedirs(OUT, exist_ok=True)

def scene():
    s = reset(720, 16); s.cycles.max_bounces = 0; s.cycles.transparent_max_bounces = 16
    if REAL:  # real light: soft key, fill and rim lights, a few bounces, film-like tones
        s.cycles.samples = int(os.environ.get("SAMPLES", "96")); s.cycles.max_bounces = 6; s.cycles.use_denoising = True
        s.view_settings.view_transform = "AgX"; s.view_settings.look = "AgX - Punchy"
    else:
        for l in list(bpy.data.lights): bpy.data.lights.remove(l)
    cam = s.camera; cam.data.ortho_scale = 4.1; cam.location = (0, -10, -.1)
    cam.rotation_euler = (Vector((0, 0, -.1)) - cam.location).to_track_quat("-Z", "Y").to_euler()
    return s, bone("root")

def body(r, at, rz, R, cx=lambda u: 0.0, paint="#ffffff", q=2.0, sy=1.0, det=6, w=.016):
    """A long round body: u runs -1 (bottom) to 1 (top); R(u) its half width there, cx(u) how far its middle
    bends sideways, q the cross-section (2 round, 3-4 ridged corners)."""
    def shape(n, p):
        u = max(-1, min(1, n.z)); h = math.hypot(n.x, n.y) + 1e-9
        ax, ay = n.x / h, n.y / h
        if h < 1e-5: return Vector((cx(u), 0, u * rz))
        k = (abs(ax) ** q + abs(ay) ** q) ** (-1 / q)
        rr = R(u) * h / max(1e-6, math.sqrt(max(1e-6, 1 - u * u))) if abs(u) < .999 else 0
        return Vector((cx(u) + ax * k * rr, ay * k * rr * sy, u * rz))
    return soft(r, at, (1, 1, rz), paint, shape, det=det, w=w)

def eyes(r, y, z, gap=.26, k=1.0):
    SPOT.update(eyes=(0.0, z), gap=gap * 2)
    if os.environ.get("BARE"):  # the plugin puts the streamer's own eyes and mouth there
        return
    for s in (-1, 1):
        eye(r, (s * gap, y - .02, z), .11 * k)
        line(r, [(s * (gap - .12), y - .06, z + .2), (s * gap, y - .07, z + .24), (s * (gap + .12), y - .05, z + .19)], .022, "#2a1810")

SPOT = {}
CUR = [""]  # the fruit being built


def _lin(c):
    return lin(c) if isinstance(c, str) else tuple(c)


def _skin(c):
    """REAL: the fruit's own skin on top of its colour: mottling everywhere, and what that fruit really has (a
    tomato's faint streaks and yellow shoulders, a banana's freckles and fibres, a carrot's rings...)."""
    base = c if callable(c) else (lambda p, v=c: v)
    def tex(p):
        r, g, b = _lin(base(p)); v = Vector(p); name = CUR[0]
        mott = noise.fractal(v * 3.0, 1.0, 2.0, 4) * .08 + noise.noise(v * 14) * .04
        k = 1 + mott
        if name == "tomato":
            a = math.atan2(v.y, v.x); streak = noise.noise(Vector((a * 3, v.z * .6, 0))) * .05
            k += streak
            top = step(.45, .75, v.z)  # yellow-orange shoulders round the stem
            r, g, b = r + (1 - r) * .0 * top, g + .06 * top, b
        elif name == "banana":
            freck = step(.42, .55, noise.noise(v * 22) + .25 * noise.noise(v * 60))
            fib = .03 * math.sin(math.atan2(v.y, v.x - .0) * 40 + noise.noise(v * 4) * 3)
            k += fib
            r, g, b = mix((r, g, b), lin("#5a3a14"), freck * .85)
        elif name == "carrot":
            ring = step(.55, .9, math.sin(v.z * 46 + noise.noise(v * 3) * 4)) * .18
            k -= ring
        elif name == "broccoli":
            k += noise.noise(v * 30) * .12
        elif name == "strawberry":
            k += noise.noise(v * 40) * .04
        k = max(.55, min(1.4, k))
        return (r * k, g * k, b * k)
    return tex


if REAL:
    _soft_cel, _limb_cel = soft, limb
    def soft(par, loc, r, c, *a, **k):
        return _soft_cel(par, loc, r, _skin(c), *a, **k)
    def limb(par, ps, rs, c, *a, **k):
        return _limb_cel(par, ps, rs, _skin(c), *a, **k)


def mouth(r, y, z, op, wide=.2):
    """Closed: a smile. Open (0-1, from the finder): a round dark mouth, top teeth and tongue, as tall as it's open."""
    SPOT["mouth"] = (0.0, z)
    if op < 0:
        return
    if op < .08:
        o = line(r, [(-wide, y - .03, z + .05), (-wide * .4, y - .07, z - .03), (wide * .4, y - .07, z - .03), (wide, y - .03, z + .05)], .026, "#5a1e1e")
        o["mouth"] = 1
        return
    hgt = .05 + .2 * op
    m = bone("mouth", r, (0, y - .04, z - hgt * .35))
    soft(m, (0, 0, 0), (wide * (1 - .15 * op), .03, hgt), lambda p: mix("#5a1420", "#2a060c", .5), lambda n, p: Vector((p.x, p.y, p.z if n.z < 0 else p.z * .75)), det=5, w=.018)
    soft(m, (0, -.025, hgt * .55), (wide * .62, .012, .035), "#fffaf0", squarish(5), det=4, w=.006)      # top teeth
    soft(m, (0, -.022, -hgt * .5), (wide * .58, .014, hgt * .38), lambda p: mix("#ff8a98", "#e0566a", .4), det=4, w=.006)  # tongue

def tomato(r, op):
    RZ = .95
    def R(u):
        return 1.22 * math.sqrt(max(0, 1 - u * u)) * (1 - .08 * max(0, u) ** 3)
    def paint(p):
        if REAL:
            return mix(mix("#e8301c", "#a8140e", step(.3, -.9, p.z) * .6), "#e8742a", step(.35, .6, p.z) * .35)
        return mix("#f2452e", "#9c1a14", step(.3, -.9, p.z) * .7 + step(.7, 1.25, abs(p.x)) * .3)
    def shape(n, p):  # gentle ribs that fade down from the top, a dip round the stem
        a = math.atan2(n.y, n.x); k = 1 + .05 * math.cos(6 * a) * max(0, n.z + .2) ** 1.5
        q = Vector((p.x * k, p.y * k, p.z))
        if REAL:  # a smooth dip round the stem, as a real tomato's shoulders
            q.z -= .2 * math.exp(-((1 - n.z) / .08) ** 2)
        elif n.z > .8: q.z -= .16 * ((n.z - .8) / .2) ** 1.5
        return q
    soft(r, (0, 0, -.25), (1.22, 1.08, RZ), paint, shape, det=7)
    if not REAL:  # a painted shine (real light makes its own)
        soft(r, (-.48, -.98, .2), (.2, .02, .1), "#ff9e86", det=3, w=0)
        soft(r, (-.36, -1.03, .3), (.06, .01, .04), "#ffe0d6", det=2, w=0)
    for i in range(6):  # thin curling sepals
        a = i / 6 * math.tau + .2
        pts = [(0, 0, .6), (math.cos(a) * .2, math.sin(a) * .2, .64), (math.cos(a) * .42, math.sin(a) * .42, .58), (math.cos(a + .25) * .55, math.sin(a + .25) * .55, .5)]
        limb(r, pts, [.06, .05, .03, .008], lambda p: mix("#5aa83e", "#2a6424", .35), n=16, seg=8, flat=.4, w=.01)
    limb(r, [(0, 0, .58), (.02, 0, .78), (.1, 0, .9), (.16, 0, .88)], [.05, .045, .04, .045], lambda p: mix("#5a9a3a", "#2e5a22", .3), n=14, seg=10, w=.012)
    y = -1.08 * math.sqrt(1 - (.26 / 1.22) ** 2 - (.25 / RZ) ** 2)
    eyes(r, y, 0.0); mouth(r, -1.08 * math.sqrt(1 - (.3 / RZ) ** 2) - .01, -.55, op)

def banana(r, op):
    RZ = 1.8
    R = lambda u: .6 * (1 - u * u) ** .55 + .04
    cx = lambda u: 1.0 * u * u - .45
    def paint(p):
        u = p.z / RZ
        if u > .93 or u < -.95: return mix("#4a3216", "#2a1a0c", .4)
        g = step(.85, .93, abs(u)) * .7  # greenish-brown near the ends
        base = mix("#ffe45a", "#d9a51c", step(.1, .7, p.x - cx(u)) * .7)
        return mix(base, "#8a7a2a", g)
    body(r, (0, 0, 0), RZ, R, cx, paint, q=3.2, det=7)
    for a in (math.pi * .75, math.pi * 1.25):  # the ridges along the front corners
        ps = []
        for k in range(9):
            u = -.85 + k * 1.7 / 8; ax, ay = math.cos(a), math.sin(a)
            kk = (abs(ax) ** 3.2 + 1e-9 + abs(ay) ** 3.2) ** (-1 / 3.2)
            ps.append((cx(u) + ax * kk * R(u) * 1.01, ay * kk * R(u) * 1.01, u * RZ))
        line(r, ps, .012, "#c49218", n=40)
    limb(r, [(cx(.95), 0, .95 * RZ), (cx(1) + .1, 0, 1.03 * RZ), (cx(1) + .22, 0, 1.08 * RZ)], [.09, .075, .085], lambda p: mix("#7a6a2e", "#4a3a1a", .3), n=10, seg=10)
    yz = lambda x, z: -R(z / RZ) * 1.0 * math.sqrt(max(.05, 1 - ((x - cx(z / RZ)) / R(z / RZ)) ** 2))
    eyes(r, yz(-.26, .1) * .98, .1, gap=.22, k=.95); mouth(r, yz(-.25, -.45), -.45, op, wide=.17)

def carrot(r, op):
    RZ = 1.9
    def R(u):
        t = (u + 1) / 2
        return .78 * t ** .85 * math.sqrt(max(0, 1 - u ** 10)) + .02
    def paint(p):
        return mix("#ff8a26", "#c84e14", step(.3, .78, abs(p.x)) * .55 + step(-.6, -1.7, p.z) * .35)
    body(r, (0, 0, -.25), RZ, R, lambda u: .06 * (1 - u) ** 2, paint, det=7)
    r.location.z = -.55
    rnd = random.Random(4)
    for i in range(16):  # the rings round it, and a few root hairs
        u = rnd.uniform(-.8, .75); a = rnd.uniform(math.pi * .6, math.pi * 1.4); z = u * RZ - .25
        rr = R(u); w = rnd.uniform(.12, .28)
        ps = [(math.cos(a - w) * rr * 1.01, math.sin(a - w) * rr * 1.01, z), (math.cos(a) * rr * 1.02, math.sin(a) * rr * 1.02, z - .02), (math.cos(a + w) * rr * 1.01, math.sin(a + w) * rr * 1.01, z)]
        if abs(ps[1][0]) < .45 and -.9 < z < .55: continue
        line(r, ps, .01, "#b0481a", n=8)
    for s, z in ((-1, -.9), (1, -1.25), (-1, -1.55)):
        u = (z + .25) / RZ; rr = R(u)
        line(r, [(s * rr * .95, -.1, z), (s * (rr + .14), -.12, z - .08), (s * (rr + .22), -.1, z - .2)], .007, "#d88a5a", n=8)
    for i in range(7):  # feathery tops: stems, each with leaflets
        a = (i - 3) * .3; top = .55 + rnd.uniform(-.05, .12)
        ps = [(math.sin(a) * .08, 0, 1.45), (math.sin(a) * .35, rnd.uniform(-.1, .1), 1.45 + top * .5), (math.sin(a) * .65, 0, 1.45 + top)]
        limb(r, ps, [.035, .025, .015], "#4a8a30", n=12, seg=8, w=.008)
        for k in range(5):
            t = .35 + k * .15; px = math.sin(a) * (.08 + .57 * t); pz = 1.45 + top * t
            for side in (-1, 1):
                leaf(r, (px, 0, pz), (0, a + side * .9, 0), (.05, .012, .17), lambda p: mix("#6cc44a", "#2f7a2a", .3), tip=.7, w=.007, det=3)
    yz = lambda x, z: -R((z + .25) / RZ) * math.sqrt(max(.05, 1 - (x / R((z + .25) / RZ)) ** 2))
    eyes(r, yz(.26, .3), .3); mouth(r, yz(.2, -.3), -.3, op)

def strawberry(r, op):
    RZ = 1.3
    def R(u):
        return 1.05 * math.sqrt(max(0, 1 - u * u)) * (.5 + .5 * ((u + 1) / 2) ** .6) * (1 - .1 * max(0, u) ** 4)
    def paint(p):
        return mix("#ee2a3c", "#9a0e22", step(-.1, -1.5, p.z) * .55 + step(.6, 1.05, abs(p.x)) * .45)
    body(r, (0, 0, -.35), RZ, R, paint=paint, det=7)
    n = 140; ga = math.pi * (3 - math.sqrt(5))
    for i in range(n):  # seeds sitting in little dimples, spread evenly
        u = 1 - 2 * (i + .5) / n; a = i * ga
        if u > .82 or u < -.92: continue
        rr = R(u); x, y, z = math.cos(a) * rr, math.sin(a) * rr, u * RZ - .35
        if y > -.25: continue
        if abs(x) < .48 and -.95 < z < .28: continue          # keep the face clear
        soft(r, (x * 1.0, y * 1.0, z), (.045, .02, .06), "#b81828", det=2, w=0)
        soft(r, (x * 1.01, y * 1.01 - .01, z + .005), (.022, .012, .036), lambda p: mix("#ffe07a", "#d8a83a", .3), det=2, w=.005)
    for i in range(9):  # broad sepals spread over the shoulders
        a = i / 9 * math.tau
        leaf(r, (0, 0, .82), (1.75, 0, a), (.15, .02, .48), lambda p: mix("#5fae48", "#2a6424", .35), tip=.75, cup=.03, w=.012, det=4)
    limb(r, [(0, 0, .85), (.02, 0, 1.05), (.08, 0, 1.18)], [.055, .05, .05], "#4a8a34", n=10, seg=10)
    yz = lambda x, z: -R((z + .35) / RZ) * math.sqrt(max(.05, 1 - (x / R((z + .35) / RZ)) ** 2))
    eyes(r, yz(.26, -.1), -.1); mouth(r, yz(.2, -.65), -.65, op)

def broccoli(r, op):
    stalk = lambda p: mix("#cfe6a2", "#8cb862", step(.25, .55, abs(p.x)))
    limb(r, [(0, 0, -2.0), (0, 0, -1.2), (0, 0, -.5), (0, 0, -.1)], [.48, .44, .46, .55], stalk, n=20, seg=24)
    rnd = random.Random(6)
    heads = [(-.75, -.05, .25, .55), (.75, -.05, .3, .55), (0, -.15, .55, .62), (-.4, .1, .85, .5), (.42, .1, .9, .5), (0, .2, 1.05, .45), (-1.05, .15, .0, .4), (1.05, .15, .05, .4)]
    for hx, hy, hz, hs in heads:  # a branch to each floret head
        limb(r, [(hx * .25, 0, -.2), (hx * .7, hy, hz - hs * .6)], [.18, .12], stalk, n=10, seg=12)
    for hx, hy, hz, hs in sorted(heads, key=lambda h: -h[1]):
        soft(r, (hx, hy, hz), (hs, hs * .8, hs * .8), lambda p: mix("#3a8a38", "#1a4a1e", .45), det=5, w=.014)
        for k in range(34):  # the little buds that make its bumpy top
            a = rnd.uniform(0, math.tau); b = rnd.uniform(-.2, 1)
            d = Vector((math.cos(a) * math.sqrt(1 - b * b), math.sin(a) * math.sqrt(1 - b * b), b))
            if d.y > .3: continue
            at = (hx + d.x * hs, hy + d.y * hs * .8, hz + d.z * hs * .8)
            rr = hs * rnd.uniform(.2, .3)
            soft(r, at, (rr, rr, rr), lambda p, c=rnd.random(): mix("#5aae4a", "#2a6a2c", c * .6), det=3, w=.008)
    eyes(r, -.46, -.75, gap=.2, k=.9); mouth(r, -.46, -1.25, op, wide=.17)

def pineapple(r, op):
    RX, RY, RZ = 1.0, .95, 1.3
    def paint(p):
        a = math.atan2(p.y, p.x) * 2.2; z = (p.z + .45) * 3.4
        u, v = (a + z) % 1, (a - z) % 1
        edge = min(u, 1 - u, v, 1 - v); mid = math.hypot(u - .5, v - .5)
        base = mix("#f6c445", "#b06c1a", step(.0, -1.3, p.z) * .45 + step(.5, 1.0, abs(p.x)) * .45)
        base = mix(base, mix("#f9d468", "#c8841e", .3), step(.3, .1, mid) * .5)      # each scale swells lighter
        base = mix(base, "#5a3410", step(.07, .04, mid))                              # its brown point
        return mix(base, "#6a7a2a", step(.05, .02, edge))                             # green-brown seams
    def bumps(n, p):
        a = math.atan2(n.y, n.x) * 2.2; z = n.z * RZ * 3.4
        u, v = (a + z) % 1, (a - z) % 1
        return Vector(p) * (1 + .025 * min(u, 1 - u, v, 1 - v) * 4)
    soft(r, (0, 0, -.45), (RX, RY, RZ), paint, bumps, det=7)
    rnd = random.Random(2)
    for ring_, n, ln, tilt in ((0, 9, 1.15, .55), (1, 7, 1.0, .3), (2, 5, .8, .08)):  # the crown: rosette of stiff leaves
        for i in range(n):
            a = (i + ring_ * .5) / n * math.tau
            o = bone("lf", r, (math.cos(a) * .12, math.sin(a) * .12, .78)); o.rotation_euler = (0, 0, a)
            leaf(o, (0, 0, 0), (0, tilt + .15 * rnd.random(), 0), (.1, .025, ln), lambda p: mix("#5a9e4a", "#2a5e34", .4 + .2 * rnd.random()), tip=.85, w=.012, det=4)
    yz = lambda x, z: -RY * math.sqrt(max(.05, 1 - (x / RX) ** 2 - ((z + .45) / RZ) ** 2))
    eyes(r, yz(.26, .0), .0); mouth(r, yz(.2, -.6), -.6, op)

FRUIT = dict(tomato=tomato, banana=banana, carrot=carrot, strawberry=strawberry, broccoli=broccoli, pineapple=pineapple)
ASSETS = bool(os.environ.get("ASSETS"))
for name in (WANT or FRUIT):
    CUR[0] = name
    if not ASSETS:
        for op in OPENS:
            s, r = scene(); FRUIT[name](r, op); shoot(os.path.join(OUT, f"fr2-{name}-{int(op * 100):03d}.png"))
        continue
    px = 1024
    s, r = scene(); s.render.resolution_x = s.render.resolution_y = px; FRUIT[name](r, -1)   # the fruit, no mouth
    k = px / s.camera.data.ortho_scale; cz = s.camera.location.z; lift = r.location.z
    at = lambda xz: [px / 2 + xz[0] * k, px / 2 - (xz[1] + lift - cz) * k]
    shoot(os.path.join(OUT, name + ".png"))
    for op in OPENS:  # the mouth alone, at each opening
        s, r = scene(); s.render.resolution_x = s.render.resolution_y = px; FRUIT[name](r, op)
        keep = {o.name for o in bpy.context.scene.objects if o.name.startswith(("mouth", "limb", "line", "soft")) and (o.parent and o.parent.name.startswith("mouth") or o.name.startswith("mouth"))}
        for o in bpy.context.scene.objects:
            if not (o.name.startswith("mouth") or (o.parent is not None and o.parent.name.startswith("mouth")) or o.get("mouth")):
                o.hide_render = True
        shoot(os.path.join(OUT, f"{name}-mouth-{int(op * 100):03d}.png"))
    json.dump({"eyes": at(SPOT["eyes"]), "gap": SPOT["gap"] * k, "mouth": at(SPOT["mouth"]), "height": px}, open(os.path.join(OUT, name + ".json"), "w"))
