"""The fruit and vegetables of Critter Faces, modelled (user 2026-12-24: "model every fruit for more freedom"), so each
can be pictured at any turn and nod (bpy 5.3; needs finish.py, the real-materials finish, beside it or on the path):

    python fruit_model.py <name> <out folder> yaw:pitch [yaw:pitch ...]      -> <out>/<name>+yaw+pitch.png

Every one is built from what the real thing looks like: its own outline, lobes, dimples, stalk, leaves and skin, never one
flat colour. Matte and softly lit, as the streamer asked of the scans ("any way to limit the shine"). About 2.3 high."""
import math
import os
import random
import sys

sys.path[:0] = [os.path.dirname(os.path.abspath(__file__)), "/mnt/project-files/peony/03-remodel"]
os.environ.setdefault("MOST", "7")
from kit import *  # noqa: E402,F403
from mathutils import Vector, noise  # noqa: E402
from parts import limb, soft  # noqa: E402
from finish import blade, look, scene, sweep, turned  # noqa: E402

NAME, OUT = sys.argv[1:3]
os.makedirs(OUT, exist_ok=True)
s = scene(int(os.environ.get("PX", "512")), 3.0, front=True)
s.view_settings.view_transform = "Standard"
s.view_settings.exposure = -0.6
root = bone("root")
root.rotation_mode = "XYZ"
rnd = random.Random(4)
tau = math.tau


def nz(p, k=1.0, z=0.0):
    return noise.noise(Vector((p[0] * k, p[1] * k, p[2] * k + z)))


def dent(x, wide):
    """1 at x = 0, falling away over `wide`."""
    return math.exp(-abs(x) / wide)


def stalk(pts, rs, a="#5a4526", b="#7c6a3c"):
    look(rough=.75, spec=.12, bump=.5, grain=60)
    limb(root, pts, rs, lambda p: mix(a, b, .5 + .5 * nz(p, 9)), n=18, seg=12)


def leaf(at, rot, long, wide, a="#2f6a1c", b="#5f9a30", **k):
    look(rough=.6, spec=.2, sss=.25, bump=.3, grain=110)
    return blade(root, at, rot, long, wide, lambda p: mix(a, b, .5 + .5 * nz(p, 6) + .25 * abs(p[0]) / max(wide, .01) if not callable(wide) else .5 + .5 * nz(p, 6)), **k)


def tomato():
    def body(n, p):
        a = math.atan2(n.y, n.x)
        side = math.sqrt(max(0, 1 - n.z * n.z))
        ribs = 1 + .035 * math.cos(5 * a + .4) * side ** 1.5 * (.5 + .5 * max(0, n.z + .3))
        lump = 1 + .02 * math.sin(2 * a + 1.3) + .012 * math.sin(3 * a - .5)
        return Vector((p.x * ribs * lump, p.y * ribs * lump, p.z * .86 * (1 - .2 * dent(1 - n.z, .06)) * (1 - .05 * dent(1 + n.z, .05))))

    def skin(p):
        a, r = math.atan2(p.y, p.x), math.hypot(p.x, p.y)
        c = mix("#b3190e", "#cf3a16", step(.2, .78, p.z) * .7)
        c = mix(c, "#9a120c", .35 * max(0, nz(p, 1.6) + .2))
        c = mix(c, "#e0762a", step(.5, .8, p.z) * (.35 + .3 * noise.noise(Vector((a * 3, r * 2, 1)))))
        streak = max(0, math.sin(a * 11 + 2 * noise.noise(Vector((a * 2, 0, 0))))) ** 6 * step(.75, .3, r) * step(.3, .7, p.z)
        c = mix(c, "#e8a050", .45 * streak)
        return mix(c, "#e9b27a", .35) if nz(p, 38) > .62 else c

    look(rough=.62, spec=.22, sss=.3, coat=.04, bump=.1, grain=140)
    soft(root, (0, 0, 0), (1, 1, 1), skin, body, det=7)

    def on_top(x, y, lift=0.0):
        r = min(.97, math.hypot(x, y))
        up = math.sqrt(1 - r * r)
        return (x, y, up * .86 * (1 - .2 * dent(1 - up, .06)) + .012 + lift)

    for i in range(6):
        a, long, curl, bend = i / 6 * tau + rnd.uniform(-.2, .2), rnd.uniform(.62, .8), rnd.uniform(0, .14), rnd.uniform(-.25, .25)
        ps = [on_top(math.cos(a + bend * t * t) * (.04 + long * t), math.sin(a + bend * t * t) * (.04 + long * t), curl * t ** 4 + .05 * (1 - t))
              for t in (0, .25, .5, .75, .92, 1)]
        look(rough=.65, spec=.18, sss=.25, bump=.3, grain=120)
        limb(root, ps, [.07, .1, .085, .05, .02, .004], lambda p: mix("#2f6a1c", "#5f9a30", .5 + .5 * nz(p, 5)), n=24, seg=14, flat=.22)
    stalk([(0, 0, .66), (.01, 0, .8), (.05, -.02, .93), (.11, -.03, 1.0)], [.06, .045, .04, .05], "#4c7a26", "#8a8a4a")


def apple():
    def body(n, p):
        a = math.atan2(n.y, n.x)
        wide = 1 + .09 * step(-.9, .5, n.z) - .05 * step(.3, 1, n.z)              # broad shoulders, narrower foot
        feet = 1 + .03 * math.cos(5 * a) * step(.1, -1, n.z)                        # five bumps round the foot
        lump = 1 + .025 * math.sin(2 * a + .6)
        tall = (1 - .3 * dent(1 - n.z, .07)) * (1 - .16 * dent(1 + n.z, .06))       # the stalk's hollow, and the eye below
        return Vector((p.x * wide * feet * lump * .96, p.y * wide * feet * lump * .96, p.z * .95 * tall))

    def skin(p):
        a = math.atan2(p.y, p.x)
        blush = step(-.35, .45, nz(p, .9, 3) + .55 * math.cos(a - .6) + .2 * p.z)
        c = mix("#b9c13e", "#b01a1c", blush)                                        # yellow-green where the sun missed it
        stripe = max(0, math.sin(a * 23 + 3 * nz((a * 2, 0, p.z * .6), 1))) ** 3
        c = mix(c, "#d9483a" if blush > .5 else "#cdb43f", .35 * stripe)
        c = mix(c, "#a8b04a", .7 * dent(math.hypot(p.x, p.y), .1) * step(.3, .6, p.z))  # green in the stalk's hollow
        return mix(c, "#e8d9a0", .55) if nz(p, 30) > .66 else c                      # the pale dots every apple has

    look(rough=.5, spec=.3, sss=.2, coat=.08, bump=.05, grain=160)
    soft(root, (0, 0, 0), (1, 1, 1), skin, body, det=7)
    stalk([(0, 0, .6), (.0, .0, .8), (.04, -.02, .98), (.1, -.04, 1.12)], [.035, .028, .028, .04])
    leaf((.03, -.01, .86), (math.radians(62), math.radians(12), math.radians(-70)), .62, .19, cup=.25, curl=.25)


def citrus(lime=False):
    def body(n, p):
        wide = .86 if lime else .74
        tip = 1 + (.1 if lime else .2) * math.exp(-(1 + n.z) / .05) + (.03 if lime else .09) * math.exp(-(1 - n.z) / .06)
        lump = 1 + .02 * nz(n, 1.5)
        return Vector((p.x * wide * lump, p.y * wide * lump, p.z * (.92 if lime else .98) * tip))

    def skin(p):
        a, b, d = ("#3f7a1a", "#6d9c22", "#8fae35") if lime else ("#e3b90f", "#f1cf24", "#d9c13a")
        c = mix(a, b, .5 + .5 * nz(p, 1.3))
        c = mix(c, d, .4 * step(.8, 1.15, abs(p.z)))
        return mix(c, a, .3) if nz(p, 45) > .3 else c                                # pores

    look(rough=.55, spec=.3, sss=.25, coat=.05, bump=.55, grain=95)
    soft(root, (0, 0, 0), (1, 1, 1), skin, body, det=7)
    look(rough=.8, spec=.1, bump=.4, grain=60)
    soft(root, (0, 0, .94 if lime else 1.06), (.06, .06, .03), "#55602a", det=4)        # where the stalk was


def pear():
    def body(n, p):
        t = (n.z + 1) / 2
        wide = .9 * (1 - .52 * step(.42, .95, t)) * (1 + .04 * step(.3, 0, t))       # a belly, then a long neck
        lump = 1 + .03 * math.sin(2 * math.atan2(n.y, n.x) + 1) * (1 - t)
        tall = 1.18 * (1 - .1 * dent(1 + n.z, .05)) * (1 - .05 * dent(1 - n.z, .04))
        lean = .06 * step(.4, 1, t)
        return Vector((p.x * wide * lump + lean, p.y * wide * lump, p.z * tall + .12 * step(.3, 1, t)))

    def skin(p):
        c = mix("#b9b53c", "#d4c04a", .5 + .5 * nz(p, 1.2))
        c = mix(c, "#c98a3a", .45 * step(-.1, .6, nz(p, .8, 5) + .5 * p.x))           # a warm blush on one side
        c = mix(c, "#9a7a3a", .5 * step(.85, 1.3, p.z))                               # russet up the neck
        return mix(c, "#7c6a30", .6) if nz(p, 34) > .6 else c                         # freckles

    look(rough=.6, spec=.22, sss=.2, bump=.12, grain=150)
    soft(root, (0, 0, -.1), (1, 1, 1), skin, body, det=7)
    stalk([(.06, 0, 1.14), (.07, 0, 1.3), (.12, -.02, 1.45), (.2, -.03, 1.52)], [.04, .03, .028, .04])


def pomegranate():
    def body(n, p):
        a = math.atan2(n.y, n.x)
        flats = 1 - .035 * abs(math.sin(3 * a + .5)) ** .6 * math.sqrt(max(0, 1 - n.z * n.z))   # six flattish sides
        neck = 1 + .04 * math.exp(-(1 - n.z) / .05)
        return Vector((p.x * flats * .98, p.y * flats * .98, p.z * .93 * neck * (1 - .03 * dent(1 + n.z, .06))))

    def skin(p):
        c = mix("#a3141c", "#c8302a", .5 + .5 * nz(p, 1.1))
        c = mix(c, "#d98a3a", .5 * step(.1, .7, nz(p, .9, 7)))                         # yellow-orange where it's less ripe
        c = mix(c, "#7c1016", .3 * step(.2, .6, nz(p, 3.5, 2)))
        return mix(c, "#5a2a1a", .5) if nz(p, 26) > .68 else c                         # scuffs

    look(rough=.5, spec=.3, sss=.12, coat=.06, bump=.25, grain=55)
    soft(root, (0, 0, -.06), (1, 1, 1), skin, body, det=7)
    look(rough=.6, spec=.2, sss=.15, bump=.3, grain=60)                                # the crown: a short tube...
    turned(root, (0, 0, .8), [(.2, 0), (.17, .06), (.19, .12), (.23, .17)], lambda p: mix("#a3141c", "#8a2a1e", step(.85, 1.0, p[2])), seg=48, rows=16)
    for i in range(6):                                                                 # ...and its six stiff points
        a = i / 6 * tau + rnd.uniform(-.08, .08)
        blade(root, (math.cos(a) * .21, math.sin(a) * .21, .95), (math.radians(rnd.uniform(18, 34)), 0, a - math.pi / 2), rnd.uniform(.2, .27), .1,
              lambda p: mix("#9a2a1e", "#6a3a22", step(.1, .26, p[2])), cup=.5, curl=-.3, thick=.03, nu=12, nv=8)


def kiwi():
    def body(n, p):
        lump = 1 + .02 * nz(n, 1.4)
        return Vector((p.x * .8 * lump, p.y * .76 * lump, p.z * 1.02 * (1 - .05 * dent(1 - n.z, .05))))

    def skin(p):
        c = mix("#6a5226", "#8a6e36", .5 + .5 * nz(p, 2.2))
        return mix(c, "#7c7a3a", .3 * step(0, .6, nz(p, 1, 4)))                        # green showing through

    look(rough=.9, spec=.05, bump=.6, grain=120)
    o = soft(root, (0, 0, 0), (1, 1, 1), skin, body, det=7)
    fur(o, 26000, .05, lambda p: mix("#8a6a34", "#b89a5a", .5 + .5 * nz(p, 8)), comb=(0, 0, -1), lay=.35, thick=.004, rough=.8, seed=3, curl=.5)
    look(rough=.85, spec=.08, bump=.5, grain=50)
    soft(root, (0, 0, .98), (.07, .07, .04), "#4a3a20", det=4)


def onion():
    def body(n, p):
        t = (n.z + 1) / 2
        neck = 1 - .86 * step(.72, 1, t)                                               # the papery neck it dries into
        lump = 1 + .02 * math.sin(2 * math.atan2(n.y, n.x) + 2)
        return Vector((p.x * neck * lump, p.y * neck * lump, p.z * (.84 + .55 * step(.7, 1, t)) * (1 - .06 * dent(1 + n.z, .05))))

    def skin(p):
        a = math.atan2(p.y, p.x)
        c = mix("#b8792a", "#d79a45", .5 + .5 * nz(p, 1.3))
        vein = max(0, math.sin(a * 34 + 2.5 * nz((a * 3, 0, p.z * .4), 1))) ** 4       # fine lines from root to neck
        c = mix(c, "#8f5a1e", .4 * vein)
        c = mix(c, "#e8c98a", .45 * step(.25, .7, nz(p, 1.1, 9)))                      # where the outer skin has flaked
        return mix(c, "#c9a86a", step(.9, 1.3, p.z) * .7)

    look(rough=.42, spec=.35, coat=.12, sss=.1, bump=.12, grain=70)
    soft(root, (0, 0, -.12), (1, 1, 1), skin, body, det=7)
    look(rough=.9, spec=.05, bump=.5, grain=80)
    for i in range(26):                                                                # the root tuft
        a, r = rnd.uniform(0, tau), rnd.uniform(.0, .1)
        x, y = math.cos(a) * r, math.sin(a) * r
        limb(root, [(x, y, -.9), (x * 2, y * 2, -.99), (x * 3.4 + rnd.uniform(-.04, .04), y * 3.4, -1.03 - rnd.uniform(0, .07))], [.012, .009, .003],
             lambda p: mix("#cdb98a", "#8a7648", .5 + .5 * nz(p, 20)), n=8, seg=6)


def banana():
    path = [(.52 - .95 * math.cos((t - .5) * 2.2), 0, -1.12 + 2.2 * t) for t in [i / 8 for i in range(9)]]   # the bow of a banana
    rs = [.035, .19, .28, .31, .32, .31, .275, .17, .08]

    def cross(a, t):
        return 1 + .07 * math.cos(5 * a) * math.sin(math.pi * t) ** .5                  # five soft ridges

    def skin(p):
        t = (p[2] + 1.12) / 2.2
        c = mix("#e7bf1c", "#f2d232", .5 + .5 * nz(p, 1.6))
        c = mix(c, "#a9b83a", .6 * step(.84, .97, t) + .35 * step(.1, .0, t))          # green toward both ends
        c = mix(c, "#4a341a", step(.03, .0, t))                                        # the dark blossom end
        return mix(c, "#6a4a1c", .75) if nz(p, 20) > .7 else c                          # sugar spots

    look(rough=.6, spec=.2, sss=.15, bump=.08, grain=130)
    sweep(root, path, rs, skin, n=64, seg=40, cross=cross)
    top = Vector(path[-1])
    stalk([tuple(top - Vector((0, 0, .03))), tuple(top + Vector((-.09, 0, .12))), tuple(top + Vector((-.22, 0, .2)))], [.07, .06, .075], "#8a8a34", "#5a4a20")


def strawberry():
    def body(n, p):
        t = (n.z + 1) / 2
        wide = .2 + .78 * math.sin(math.pi * min(1, t ** 1.5 * .9 + .06)) ** .7         # a broad shoulder running to a point
        lump = 1 + .03 * math.sin(2 * math.atan2(n.y, n.x) + .7)
        return Vector((p.x * wide * lump, p.y * wide * lump * .94, p.z * 1.02 * (1 - .08 * dent(1 - n.z, .08))))

    def at(a, t):
        n = Vector((math.cos(a) * math.sin(math.pi * t), math.sin(a) * math.sin(math.pi * t), -math.cos(math.pi * t)))
        return body(n, n.copy())

    seeds = []
    for row in range(13):                                                              # the seeds: in rows, each in its dimple
        t = .08 + .78 * row / 12
        count = max(4, round(21 * math.sin(math.pi * t) * (.2 + .78 * math.sin(math.pi * min(1, t ** 1.5 * .9 + .06)) ** .7) / .9))
        seeds += [(at(row * .6 + i / count * tau, t), row * .6 + i / count * tau) for i in range(count)]

    def dimpled(n, p):
        q = body(n, p)
        near = min((q - c).length for c, _ in seeds)
        return q * (1 - .035 * math.exp(-(near / .05) ** 2))

    def skin(p):
        c = mix("#b3101a", "#d7261f", .5 + .5 * nz(p, 1.5))
        c = mix(c, "#e86a4a", .5 * step(.7, 1.0, p.z))                                 # paler under the leaves
        return mix(c, "#8a0c14", .3 * step(.2, .6, nz(p, 4, 3)))

    look(rough=.38, spec=.4, sss=.3, coat=.15, bump=.1, grain=90)
    soft(root, (0, 0, 0), (1, 1, 1), skin, dimpled, det=6)
    look(rough=.5, spec=.3, bump=.2, grain=80)
    for c, a in seeds:
        out = Vector((c.x, c.y, 0)).normalized() if abs(c.x) + abs(c.y) > .01 else Vector((0, 0, -1))
        soft(root, tuple(c - out * .016), (.014, .014, .026), "#d9b23a" if rnd.random() > .25 else "#b9892a", det=2)
    for i in range(10):                                                                # the cap of pointed leaves
        a = i / 10 * tau + rnd.uniform(-.15, .15)
        leaf((math.cos(a) * .05, math.sin(a) * .05, .93), (math.radians(rnd.uniform(74, 100)), 0, a - math.pi / 2), rnd.uniform(.5, .7), .15,
             "#2f6a1c", "#4f8a2a", cup=.3, curl=rnd.uniform(.1, .5), nu=16, nv=8)
    stalk([(0, 0, .92), (.0, 0, 1.05), (.05, -.01, 1.18)], [.035, .028, .032], "#4c7a26", "#7c8a3a")


def carrot():
    def push(a, t, r, z):
        ring = 1 - .035 * max(0, math.sin(t * 60 + 2 * math.sin(a))) ** 8               # the fine rings round a carrot
        lump = 1 + .03 * noise.noise(Vector((math.cos(a), math.sin(a), z * 1.4)))
        bend = .05 * math.sin(z * 1.6)
        return r * ring * lump + bend * 0, z

    def skin(p):
        c = mix("#e2681a", "#f0842a", .5 + .5 * nz(p, 1.8))
        c = mix(c, "#b8521a", .35 * max(0, math.sin((p[2] + 1.1) / 1.8 * 60)) ** 8)       # the rings are darker
        c = mix(c, "#7c8a3a", step(.72, .8, p[2]) * .7)                                  # green at the shoulder
        return mix(c, "#c9a27a", .5) if nz(p, 30) > .7 else c                             # root-hair scars

    look(rough=.65, spec=.18, sss=.15, bump=.25, grain=85)
    o = turned(root, (0, 0, 0), [(.0, -1.12), (.06, -1.08), (.16, -.8), (.28, -.3), (.38, .2), (.45, .58), (.43, .74), (.25, .8), (.0, .8)], skin, seg=72, rows=90, push=push)
    for i in range(9):                                                                    # the feathery top
        a, lean = i / 9 * tau + rnd.uniform(-.3, .3), rnd.uniform(.05, .4)
        tip = (math.cos(a) * lean * .9, math.sin(a) * lean * .9, .8 + rnd.uniform(.3, .5))
        look(rough=.6, spec=.2, sss=.25, bump=.3, grain=110)
        limb(root, [(math.cos(a) * .06, math.sin(a) * .06, .76), (tip[0] * .5, tip[1] * .5, .76 + (tip[2] - .76) * .6), tip], [.03, .022, .012],
             lambda p: mix("#5f9a30", "#8ab84a", .5 + .5 * nz(p, 7)), n=12, seg=8)
        for k in range(7):
            t = .35 + .65 * k / 6
            at = (tip[0] * t, tip[1] * t, .76 + (tip[2] - .76) * t)
            for side in (-1, 1):
                leaf(at, (math.radians(rnd.uniform(30, 60)), 0, a + side * math.radians(rnd.uniform(50, 90))), rnd.uniform(.09, .15) * (1.3 - t * .5), .035,
                     "#2f7a1c", "#5fa030", cup=.2, curl=.3, nu=8, nv=4)
    return o


def broccoli():
    look(rough=.7, spec=.15, sss=.2, bump=.3, grain=60)
    green = lambda p: mix("#8fae4a", "#b4c86a", .5 + .5 * nz(p, 3))  # noqa: E731
    limb(root, [(0, 0, -1.12), (0, 0, -.7), (0, 0, -.25), (0, 0, .1)], [.3, .27, .3, .4], green, n=20, seg=24)
    heads = [((0, 0, .5), .5)]
    for ring, (count, out, up, size) in enumerate(((6, .5, .28, .42), (9, .84, -.02, .34))):
        for i in range(count):
            a = i / count * tau + ring * .4 + rnd.uniform(-.12, .12)
            at = (math.cos(a) * out, math.sin(a) * out, up + rnd.uniform(-.05, .05))
            heads.append((at, size * rnd.uniform(.9, 1.1)))
            look(rough=.7, spec=.15, sss=.2, bump=.3, grain=60)
            limb(root, [(math.cos(a) * .12, math.sin(a) * .12, -.3 + ring * -.12), (at[0] * .6, at[1] * .6, at[2] - .32), (at[0] * .92, at[1] * .92, at[2] - .1)],
                 [.14, .12, .15], green, n=12, seg=14)

    def buds(n, p):
        """Each floret is a dome of tight buds: small bumps on bigger bumps."""
        k = 1 + .1 * nz(n, 2.6, 1) + .06 * abs(nz(n, 7, 2)) + .035 * abs(nz(n, 17, 3))
        return Vector((p.x * k, p.y * k, p.z * k * (.85 if n.z < 0 else 1)))

    def bud_skin(p):
        c = mix("#1f4a22", "#3a6a2a", .5 + .5 * nz(p, 9))
        c = mix(c, "#27584a", .35 * step(0, .5, nz(p, 2.2, 6)))                           # the blue-green of the crown
        return mix(c, "#5a8a3a", .5) if nz(p, 40) > .45 else c                             # single buds catching the light

    for at, size in heads:
        look(rough=.85, spec=.08, sss=.1, bump=.9, grain=150)
        soft(root, at, (size, size, size * .82), bud_skin, buds, det=6)
        for k in range(7):                                                                # smaller domes crowding each one
            a, lift = rnd.uniform(0, tau), rnd.uniform(.25, .95)
            d = Vector((math.cos(a) * math.sqrt(1 - lift * lift), math.sin(a) * math.sqrt(1 - lift * lift), lift)) * size * .72
            look(rough=.85, spec=.08, sss=.1, bump=.9, grain=150)
            soft(root, tuple(Vector(at) + d), (size * .42,) * 3, bud_skin, buds, det=5)


def pineapple():
    rows, per = 11, 13

    def push(a, t, r, z):
        u = (a / tau * per + t * rows * .5) % 1                                           # the eyes run in spirals both ways
        v = (t * rows) % 1
        dome = (1 - abs(u * 2 - 1)) * (1 - abs(v * 2 - 1))
        return r * (1 + .1 * dome ** .7 * math.sin(math.pi * t) ** .3), z

    def skin(p):
        a = math.atan2(p[1], p[0]) % tau
        t = (p[2] + 1.12) / 1.6
        u, v = (a / tau * per + t * rows * .5) % 1, (t * rows) % 1
        dome = (1 - abs(u * 2 - 1)) * (1 - abs(v * 2 - 1))
        c = mix("#5a4a1a", "#c98a1e", step(.05, .45, dome))                               # dark seams, golden eyes
        c = mix(c, "#e3b23a", step(.5, .8, dome) * .6)
        c = mix(c, "#7a8a2a", .45 * step(.55, 1, t) * (.5 + .5 * nz(p, 2)))                # greener toward the crown
        return mix(c, "#6a4a1a", step(.86, .97, dome))                                    # the little brown spike in each eye

    look(rough=.7, spec=.15, sss=.1, bump=.5, grain=70)
    turned(root, (0, 0, 0), [(.0, -1.12), (.3, -1.1), (.52, -.95), (.62, -.6), (.64, -.2), (.58, .2), (.42, .44), (.2, .5), (.0, .5)], skin, seg=156, rows=132, push=push)
    for i in range(46):                                                                   # the crown: stiff leaves in a spiral, short outside, tall inside
        t = i / 45
        a = i * 2.4
        out = .2 * (1 - t) + .02
        tilt = math.radians(62 * (1 - t) ** 1.2 + rnd.uniform(-5, 5))
        long = .34 + .62 * t + rnd.uniform(-.04, .04)
        look(rough=.6, spec=.2, sss=.2, bump=.3, grain=120)
        blade(root, (math.cos(a) * out, math.sin(a) * out, .46 + .1 * t), (tilt, 0, a - math.pi / 2), long, .1 - .035 * t,
              lambda p, long=long: mix(mix("#3a6a2a", "#6a9a4a", .5 + .5 * nz(p, 5)), "#8a8a5a", .5 * step(long * .8, long, p[2])), cup=.6, curl=.25 * (1 - t), thick=.014, nu=18, nv=8)


def pumpkin():
    def body(n, p):
        a = math.atan2(n.y, n.x)
        side = math.sqrt(max(0, 1 - n.z * n.z))
        ribs = 1 - .075 * (1 - abs(math.sin(5.5 * a))) ** 2.2 * side ** .6             # eleven deep grooves from top to bottom
        lump = 1 + .03 * math.sin(2 * a + .8) + .02 * nz(n, 1.2)
        tall = .78 * (1 - .22 * dent(1 - n.z, .09)) * (1 - .1 * dent(1 + n.z, .07))
        return Vector((p.x * ribs * lump * 1.08, p.y * ribs * lump * 1.08, p.z * tall))

    def skin(p):
        a = math.atan2(p.y, p.x)
        groove = (1 - abs(math.sin(5.5 * a))) ** 2.2
        c = mix("#e2701a", "#f08a22", .5 + .5 * nz(p, 1.4))
        c = mix(c, "#b84e12", .55 * groove)                                               # darker down in the grooves
        c = mix(c, "#f2a83a", .3 * step(.1, .6, nz(p, 1.1, 4)))                           # paler where it sat in the sun
        c = mix(c, "#8a7a2a", .5 * dent(math.hypot(p.x, p.y), .12) * step(.3, .6, p.z))   # green round the stalk
        return mix(c, "#c9863a", .4) if nz(p, 32) > .66 else c

    look(rough=.55, spec=.25, sss=.15, coat=.05, bump=.2, grain=75)
    soft(root, (0, 0, -.08), (1, 1, 1), skin, body, det=7)
    look(rough=.8, spec=.1, bump=.6, grain=45)                                            # a thick, ridged, twisting stalk
    sweep(root, [(0, 0, .52), (.0, .0, .7), (.05, -.02, .88), (.16, -.05, 1.0)], [.17, .11, .095, .11],
          lambda p: mix("#5a5a22", "#8a7a3a", .5 + .5 * nz(p, 6)), n=28, seg=20, cross=lambda a, t: 1 + .14 * math.cos(6 * a), twist=1.2)


def snowman():
    def ball(n, p):
        k = 1 + .025 * nz(n, 2.2) + .012 * nz(n, 6, 3)                                    # packed by hand: never quite round
        return Vector((p.x * k, p.y * k, p.z * k * .97))

    def snow(p):
        c = mix("#e8eef6", "#ffffff", .5 + .5 * nz(p, 3))
        return mix(c, "#cfdcec", .5 * step(.1, .6, nz(p, 1.3, 2)))                        # blue in the hollows

    look(rough=.85, spec=.25, sss=.5, bump=.8, grain=170)
    soft(root, (0, 0, -.12), (.92, .92, .92), snow, ball, det=7)
    look(rough=.75, spec=.12, sheen=.3, bump=.5, grain=90)                                # a top hat, a little crooked
    hat = bone("hat", root, (0.03, 0, .66))
    hat.rotation_euler = (0, math.radians(-7), 0)
    felt = lambda p: mix("#1c1c22", "#2c2c34", .5 + .5 * nz(p, 9))  # noqa: E731
    turned(hat, (0, 0, 0), [(.0, 0), (.74, 0), (.76, .025), (.74, .05), (.5, .055), (.47, .1), (.46, .5), (.49, .56), (.0, .57)], felt, seg=72, rows=60)
    look(rough=.6, spec=.2, sheen=.4, bump=.4, grain=120)
    turned(hat, (0, 0, .055), [(.485, 0), (.495, .02), (.49, .13), (.475, .15)], lambda p: mix("#a81c22", "#c8262a", .5 + .5 * nz(p, 14)), seg=72, rows=12, caps=False)
    look(rough=.9, spec=.05, sheen=.5, bump=.9, grain=60)                                 # a knitted scarf round where the neck would be

    def knit(a, t, r, z):
        return r * (1 + .03 * math.sin(a * 46) * math.sin(z * 90)), z

    stripes = lambda p: mix("#c8262a", "#f2efe6", step(.4, .6, .5 + .5 * math.sin(math.atan2(p[1], p[0]) * 7)))  # noqa: E731
    turned(root, (0, 0, -.98), [(.5, 0), (.66, .04), (.7, .13), (.64, .22), (.5, .24)], stripes, seg=96, rows=24, push=knit)
    sweep(root, [(.5, -.4, -.84), (.56, -.5, -1.0), (.54, -.52, -1.2)], [.16, .15, .15], stripes, n=16, seg=20, cross=lambda a, t: 1 - .55 * abs(math.sin(a)))


def potato():
    def body(n, p):
        k = 1 + .09 * nz(n, 1.1, 2) + .045 * nz(n, 2.3, 5)                                # lumps, big and small
        eyes = 1 - .03 * max(0, nz(n, 5.5, 8) - .35) * 3                                   # the little dents its eyes sit in
        return Vector((p.x * .82 * k * eyes, p.y * .72 * k * eyes, p.z * 1.02 * k + .07 * n.x * n.z))

    def skin(p):
        c = mix("#b08a52", "#c9a468", .5 + .5 * nz(p, 2))
        c = mix(c, "#8f6a3a", .5 * step(.05, .55, nz(p, 1.2, 3)))                         # earthier patches
        c = mix(c, "#5f4526", .8 * step(.35, .5, nz(p, 5.5, 8)))                          # the eyes
        return mix(c, "#7a5a32", .6) if nz(p, 36) > .55 else c                             # the fine freckling of the skin

    look(rough=.88, spec=.08, sss=.05, bump=.55, grain=110)
    soft(root, (0, 0, 0), (1, 1, 1), skin, body, det=7)


def egg():
    def body(n, p):
        t = (n.z + 1) / 2
        wide = .78 * (1 - .16 * step(.35, 1, t))                                          # blunt below, narrower above
        return Vector((p.x * wide, p.y * wide, p.z * 1.04))

    def shell(p):
        c = mix("#c98f62", "#dba577", .5 + .5 * nz(p, 1.5))
        c = mix(c, "#b9794c", .35 * step(.2, .7, nz(p, 2.6, 4)))
        return mix(c, "#8a5632", .7) if nz(p, 30) > .7 else c                               # speckles

    look(rough=.5, spec=.3, sss=.1, bump=.12, grain=260)
    soft(root, (0, 0, 0), (1, 1, 1), shell, body, det=7)


FRUIT = {"tomato": tomato, "apple": apple, "lemon": citrus, "lime": lambda: citrus(True), "pear": pear, "pomegranate": pomegranate, "kiwi": kiwi,
         "onion": onion, "banana": banana, "strawberry": strawberry, "carrot": carrot, "broccoli": broccoli, "pineapple": pineapple,
         "pumpkin": pumpkin, "snowman": snowman, "potato": potato, "egg": egg}
FRUIT[NAME]()
for turn in sys.argv[3:]:
    yaw, pitch = (float(x) for x in turn.split(":"))
    root.rotation_euler = (math.radians(pitch), 0, math.radians(yaw))
    shoot(os.path.join(OUT, f"{NAME}{int(yaw):+03d}{int(pitch):+03d}.png"))
