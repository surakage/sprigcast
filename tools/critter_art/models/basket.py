"""Critter Catch's three Baskets in 3D: basket.py <jar|honey|moon> <out dir> [action,...] renders every picture of
every move, in the finish the streamer picked for props on 2026-12-24: real materials (Principled), three soft lights,
no ink line, no flat two-tone paint, no painted-on highlights. A Basket stands mouth down on the
ground, its middle at 0; its mouth is about 2 units across. It is really woven: staves, and bands that go over one and
under the next, so when it bursts it comes apart into woven pieces and loose strands."""
import json, os, sys, random
from kit import *
from parts import soft, limb, line, outline_shape
from forms import leaf, flat
from mathutils import Quaternion
from bpy_extras.object_utils import world_to_camera_view
import kit, parts, forms

STYLE = {}


def fin(**k):
    """How the shapes made from now on are finished: rough (0 mirror .. 1 chalk), spec, sss (light going into it),
    coat (a wet or lacquered layer), bump + grain (texture you can see, and how fine), glow (lit from inside)."""
    STYLE.clear(); STYLE.update(k)


def real(name, col=None, rough=.55, sss=0.0, coat=0.0, sheen=0.0, attr=False, bump=0, bscale=30, emit=0):
    k = STYLE
    m = bpy.data.materials.new(name); m.use_nodes = True; nt = m.node_tree; N, L = nt.nodes.new, nt.links.new
    b = next(n for n in nt.nodes if n.type == "BSDF_PRINCIPLED")
    tint = None
    if col: b.inputs["Base Color"].default_value = (*lin(col), 1)
    if attr:
        tint = N("ShaderNodeAttribute"); tint.attribute_name = "tint"; L(tint.outputs["Color"], b.inputs["Base Color"])
    b.inputs["Roughness"].default_value = k.get("rough", .6)
    b.inputs["Specular IOR Level"].default_value = k.get("spec", .35)
    b.inputs["Subsurface Weight"].default_value = k.get("sss", .04)
    b.inputs["Subsurface Radius"].default_value = (.10, .05, .03); b.inputs["Subsurface Scale"].default_value = .1
    b.inputs["Coat Weight"].default_value = k.get("coat", 0); b.inputs["Coat Roughness"].default_value = .1
    tc = N("ShaderNodeTexCoord")
    where = tc.outputs["Object"]
    if k.get("streak"):  # fibres: the texture is pulled long one way (cane runs round the Basket, staves run up it)
        mp = N("ShaderNodeMapping"); mp.inputs["Scale"].default_value = k["streak"]; L(where, mp.inputs["Vector"]); where = mp.outputs["Vector"]
    if k.get("bump") or k.get("mottle"):
        n = N("ShaderNodeTexNoise"); n.inputs["Scale"].default_value = k.get("grain", 60); n.inputs["Detail"].default_value = 6
        L(where, n.inputs["Vector"])
        if k.get("bump"):
            u = N("ShaderNodeBump"); u.inputs["Strength"].default_value = k["bump"]; u.inputs["Distance"].default_value = k.get("deep", .012)
            if k.get("seeds"):  # packed little domes, like the middle of a daisy
                v = N("ShaderNodeTexVoronoi"); v.inputs["Scale"].default_value = k["seeds"]; L(tc.outputs["Object"], v.inputs["Vector"])
                inv = N("ShaderNodeMath"); inv.operation = "SUBTRACT"; inv.inputs[0].default_value = 1; L(v.outputs["Distance"], inv.inputs[1])
                L(inv.outputs[0], u.inputs["Height"])
            else:
                L(n.outputs[0], u.inputs["Height"])
            L(u.outputs[0], b.inputs["Normal"])
        if k.get("mottle") and tint:  # no two strands quite the same colour, darker in the grain
            r = N("ShaderNodeMapRange"); r.inputs["From Min"].default_value, r.inputs["From Max"].default_value = .3, .7
            r.inputs["To Min"].default_value, r.inputs["To Max"].default_value = 1 - k["mottle"], 1.04
            mx = N("ShaderNodeVectorMath"); mx.operation = "SCALE"
            L(n.outputs[0], r.inputs["Value"]); L(tint.outputs["Color"], mx.inputs[0]); L(r.outputs[0], mx.inputs["Scale"])
            L(mx.outputs[0], b.inputs["Base Color"])
    glow = emit or k.get("glow", 0)
    if glow:
        b.inputs["Emission Color"].default_value = (*lin(col or "#ffffff"), 1)
        if tint: L(tint.outputs["Color"], b.inputs["Emission Color"])
        b.inputs["Emission Strength"].default_value = glow
    return m


for _m in (kit, parts, forms):  # every shape the kit makes gets the real finish, and no ink line
    _m.mat = real
    _m.inked = lambda o, w=.016: o
parts.glow = lambda m, amount: None
mat = real
WICKER = dict(rough=.62, spec=.32, sss=.05, bump=.7, grain=26, deep=.02, streak=(1, 1, 22), mottle=.30)
UPRIGHT = dict(WICKER, streak=(22, 22, 1))
ROPE = dict(WICKER, streak=(1, 1, 1), grain=90, bump=.5)
GREEN = dict(rough=.42, spec=.45, sss=.3, bump=.3, grain=18, deep=.01, mottle=.18)

PX = int(os.environ.get("PX", "100"))
WIDE, HIGH = 8.0, 5.6
STAVES, BANDS, TOP = 28, 13, 1.30  # (user 2026-12-24 "too little geometry ... boxy, clunky") fine wicker, not sausages
LOOK = {
    "jar": dict(a="#c58d52", b="#dca868", dark="#8a5a33", stave="#a9713d", rim="#e2b67a", rim2="#b47b45", door="#cf9a5e",
                gem="#5fd08c", gem2="#2f9a63", petal="#fff4ec", mid="#f5b942"),
    "honey": dict(a="#dea243", b="#f0c264", dark="#a1662a", stave="#c98a35", rim="#f6d58a", rim2="#d9a040", door="#e8b458",
                  gem="#ffb52e", gem2="#d97f16", petal="#ffd75e", mid="#8a5426"),
    "moon": dict(a="#8f88b8", b="#aca6d0", dark="#5b547f", stave="#746c9d", rim="#dfe4f6", rim2="#aab3d8", door="#a19ac6",
                 gem="#cfe6ff", gem2="#8fb6ea", petal="#e4ecff", mid="#ffe9a0"),
    # (user 2026-12-26 "create new basket variations with special perks n design in the same style")
    "frost": dict(a="#9fcfe6", b="#c4e6f4", dark="#5f93ad", stave="#7fb4cc", rim="#eefaff", rim2="#a8d6ea", door="#b2dcee",
                  gem="#e8fbff", gem2="#9fdcf2", petal="#ffffff", mid="#bfeaff"),
    "ember": dict(a="#8c4a3a", b="#b0624a", dark="#4d2620", stave="#6e382c", rim="#f0a25a", rim2="#c26a34", door="#a2543f",
                  gem="#ffb347", gem2="#ff6a2a", petal="#ffd27a", mid="#ff7a2e"),
    "star": dict(a="#e6d9a6", b="#f6efc9", dark="#a99555", stave="#cdbb78", rim="#fff7d6", rim2="#e2cd80", door="#eee2b0",
                 gem="#fff1a0", gem2="#ffd04a", petal="#fffbe6", mid="#ffd86a"),
}
MOVES = {"fall": 14, "open": 6, "hover": 8, "shut": 8, "land": 8, "rock1": 14, "rock2": 14, "rock3": 14, "caught": 16,
         "sit": 12, "struggle": 14, "burst": 26}


def round_at(z):
    """How wide it is this high up."""
    return .97 * max(0.0, 1 - (max(0.0, z) / 1.52) ** 3.2) ** (1 / 2.4)


class Basket:
    def __init__(self, kind):
        self.look = c = LOOK[kind]
        self.place, self.tilt = bone("place"), None
        self.tilt = bone("tilt", self.place)
        self.squash = bone("squash", self.tilt)
        self.body = bone("body", self.squash)
        self.pieces = []  # (object, middle, which part of it)
        self.points = {}  # a piece's name: points all over it (burst)
        self._weave(c)
        self._mouth(c)
        self._crown(kind, c)
        self._clasp(kind, c)

    def piece(self, o, at, wall=""):
        """One thing that flies off when it bursts; those of one `wall` ("low" or "high") stay woven together."""
        o.rotation_mode = "XYZ"
        at = Vector(at)
        self.pieces.append((o, at, f"{wall}{int(math.atan2(at.x, -at.y) % math.tau / math.tau * 4)}" if wall else o.name))

    def _weave(self, c):
        fin(rough=.95, spec=.1)
        inside = soft(self.body, (0, 0, .70), (.90, .90, .63), "#2c1c1a", w=0, det=6)  # dark between the strands
        self.lining = inside
        fin(**WICKER)
        for b in range(BANDS):
            z = .15 + b * (TOP - .20) / (BANDS - 1)
            first = 1 - b % 2  # a strand's ends are tucked behind a stave
            for q in range(STAVES // 4):  # each strand runs over and under four staves, then the next takes over
                a0, a1 = (first + q * 4) / STAVES * math.tau, (first + q * 4 + 4) / STAVES * math.tau
                n = 33
                ps = []
                for i in range(n):
                    a = a0 + (a1 - a0) * i / (n - 1)
                    r = round_at(z) + .026 * math.cos(STAVES / 2 * a + math.pi * b)
                    ps.append((math.sin(a) * r, -math.cos(a) * r, z + .004 * math.sin(a * 7 + b)))
                pale = c["b"] if b % 2 else c["a"]

                def paint(p, b=b, pale=pale):
                    a = math.atan2(p.x, -p.y)
                    return mix(c["dark"], pale, step(-1.0, -.1, math.cos(STAVES / 2 * a + math.pi * b)))
                o = limb(self.body, ps, [.040, .047, .047, .047, .040], paint, n=96, seg=16, w=.006, flat=.62)
                m = (a0 + a1) / 2
                loose = (b * 3 + q * 5) % 9 == 0  # a few strands come away by themselves
                self.piece(o, (math.sin(m) * round_at(z), -math.cos(m) * round_at(z), z), "" if loose else "low" if b < BANDS / 2 else "high")
        fin(**UPRIGHT)
        for k in range(STAVES):
            a = k / STAVES * math.tau
            ps = [(math.sin(a) * (round_at(z) + .004), -math.cos(a) * (round_at(z) + .004), z) for z in (.02, .20, .40, .60, .80, .96, 1.10, 1.20, 1.27)]
            o = limb(self.body, ps, [.026, .026, .022], c["stave"], n=48, seg=12, w=.005)
            self.piece(o, (math.sin(a) * .95, -math.cos(a) * .95, .65), "high" if k % 2 else "low")

    def _mouth(self, c):
        fin(**ROPE)
        for q in range(4):  # the rim: three strands twisted round each other, like a rope
            for s, tone in ((0, c["rim"]), (math.tau / 3, c["rim2"]), (2 * math.tau / 3, c["rim"])):
                ps = []
                for i in range(61):
                    a = (q + i / 60) / 4 * math.tau
                    t = a * 22 + s
                    r = 1.005 + .036 * math.cos(t)
                    ps.append((math.sin(a) * r, -math.cos(a) * r, .045 + .036 * math.sin(t)))
                o = limb(self.body, ps, [.040] * 3, tone, n=180, seg=14, w=.008)
                m = (q + .5) / 4 * math.tau
                self.piece(o, (math.sin(m), -math.cos(m), .03), "low")
        fin(rough=1, spec=0)
        self.light = soft(self.body, (0, 0, .04), (.93, .93, .04), "#fff2b8", emit=1.0, w=0)
        fin(**UPRIGHT)
        self.doors = []
        for s in (-1, 1):  # two half lids that let it down over the critter
            d = bone(f"door{s}", self.body, (s * .93, 0, -.01))
            for i in range(9):  # woven slats, curved like the round mouth they close
                x = .06 + i * .105
                half = math.sqrt(max(.02, .93 ** 2 - (.93 - x) ** 2))
                ys = [-half + 2 * half * j / 8 for j in range(9)]
                limb(d, [(-s * x, y, .012 * math.cos(j * math.pi + i * math.pi)) for j, y in enumerate(ys)], [.045, .052, .052, .045],
                     c["door"] if i % 2 else c["b"], n=40, seg=14, w=.006, flat=.6)
            for y in (-.35, .35):
                limb(d, [(-s * .02, y, .035), (-s * .45, y, .055), (-s * .84, y, .035)], [.028] * 3, c["rim2"], n=32, seg=12, w=.006)
            self.doors.append((d, s))
            self.piece(d, (s * .5, 0, 0))

    def _crown(self, kind, c):
        """Its closed end, on top, and the bud that opens when a critter is caught."""
        top = bone("top", self.body, (0, 0, TOP - .03))
        fin(**GREEN)
        if kind == "jar":  # a cap of leaves
            soft(top, (0, 0, .02), (.60, .60, .17), "#4f8f4a", w=.010, det=6)
            for i in range(13):  # slim pointed leaves with a midrib, lying out over the top
                a = i / 13 * math.tau
                lay = 1.55 + .18 * (i % 3)
                lf = leaf(top, (math.sin(a) * .18, -math.cos(a) * .18, .14), (math.cos(a) * lay, math.sin(a) * lay, 0), (.13, .016, .56),
                          "#6fb35c" if i % 2 else "#5ba052", tip=1.0, cup=-.07, w=.007, det=6)
                line(lf, [(0, -.018, .04), (0, -.022, .28), (0, -.016, .50)], .007, "#3f7a3c")
        elif kind == "honey":  # honey run down over it
            fin(rough=.08, spec=.6, sss=.7, coat=.8, glow=.06)
            soft(top, (0, 0, .0), (.70, .70, .22), "#f3a51f", det=6, w=.010, emit=.25)
            for j, k in enumerate((.20, .52, .10, .66, .30, .14, .44, .24, .58, .12)):
                a = (j + .3) / 10 * math.tau
                run = bone(f"run{j}", self.body, (0, 0, TOP - .03))  # each run of it goes with the wall it's on when it bursts
                x, y = math.sin(a), -math.cos(a)
                out = [round_at(TOP - .03 - d) + .045 for d in (.10, .10 + k / 2, .10 + k)]  # on the wall, not off it
                limb(run, [(x * .48, y * .48, .14), (x * .70, y * .70, .06), (x * out[0], y * out[0], -.10), (x * out[1], y * out[1], -.10 - k / 2), (x * out[2], y * out[2], -.10 - k)],
                     [.075, .066, .052, .040, .036], "#f3a51f", n=64, seg=18, w=.008, emit=.25, flat=.7)
                soft(run, (x * (out[2] + .01), y * (out[2] + .01), -.13 - k), (.062, .055, .078), "#f3a51f", w=.008, emit=.25, det=6,
                     shape=lambda nn, pp: Vector((pp.x * (1 - .35 * max(0, nn.z)), pp.y * (1 - .35 * max(0, nn.z)), pp.z)))
                self.piece(run, (x * out[1], y * out[1], TOP - .13 - k / 2), "high")
            soft(top, (-.16, -.36, .15), (.20, .13, .04), "#ffd77a", w=0, emit=.4)
        elif kind == "frost":  # a cap of snow, icicles hanging from its edge
            fin(rough=.75, spec=.3, sss=.6, bump=.12, grain=40)
            soft(top, (0, 0, .0), (.72, .72, .25), "#f6fbff", w=.010, det=6)
            for j, k in enumerate((.26, .44, .16, .56, .30, .20, .48, .22, .38, .14, .52, .28)):
                a = (j + .4) / 12 * math.tau
                x, y = math.sin(a), -math.cos(a)
                out = [round_at(TOP - .03 - d) + .04 for d in (.08, .08 + k / 2, .08 + k)]
                fin(rough=.05, spec=.8, sss=.5, coat=1.0, glow=.05)
                limb(top, [(x * .60, y * .60, .08), (x * out[0], y * out[0], -.08), (x * out[1], y * out[1], -.08 - k / 2),
                           (x * out[2], y * out[2], -.08 - k)], [.070, .055, .030, .006], "#d6f1ff", n=48, seg=14, w=.006, flat=.8)
        elif kind == "ember":  # a bed of glowing coals with small flames standing on it
            fin(rough=.7, spec=.2, bump=.4, grain=14, glow=.5)
            soft(top, (0, 0, -.01), (.70, .70, .21), "#e2551c", w=.010, det=6, emit=.6)
            for i in range(11):
                a = i / 11 * math.tau
                r = .16 + .20 * (i % 2)
                fin(rough=.3, spec=.3, sss=.4, glow=.9)
                leaf(top, (math.sin(a) * r, -math.cos(a) * r, .12), (math.cos(a) * .35, math.sin(a) * .35, 0), (.11, .05, .34 + .12 * (i % 3)),
                     "#ffb02e" if i % 2 else "#ff7a1f", tip=1.0, cup=.05, w=.006, det=5)
            fin(rough=.3, spec=.3, sss=.4, glow=1.0)
            leaf(top, (0, 0, .14), (0, 0, 0), (.14, .07, .52), "#ffd257", tip=1.0, cup=.04, w=.006, det=5)
        elif kind == "star":  # a pale dome ringed with standing stars, one big one on top
            fin(rough=.3, spec=.6, sss=.1, coat=.5)
            soft(top, (0, 0, -.02), (.72, .72, .23), "#fff3c4", w=.010, det=6)
            def a_star(r):
                pts = [((r * .46 if i % 2 else r) * math.sin(i / 10 * math.tau), (r * .46 if i % 2 else r) * math.cos(i / 10 * math.tau)) for i in range(10)]
                return pts
            for i in range(9):
                a = i / 9 * math.tau
                fin(rough=.25, spec=.7, coat=.7, glow=.7)
                f = flat(top, (math.sin(a) * .60, -math.cos(a) * .60, .13), a_star(.10 + .03 * (i % 2)), .03, "#ffd85a", w=.006, n=2)
                f.rotation_euler = (math.pi / 2, 0, a)
            fin(rough=.2, spec=.8, coat=.8, glow=1.0)
            f = flat(top, (0, 0, .40), a_star(.22), .05, "#fff0a0", w=.006, n=2)
            f.rotation_euler = (math.pi / 2, 0, 0)
        else:  # a piece of night sky, with stars
            fin(rough=.35, spec=.5, sss=.05, coat=.4, bump=.06, grain=30)
            soft(top, (0, 0, -.02), (.72, .72, .24), "#3d4a86", w=.010, det=6)
            for a, up, r in ((-.5, .5, .055), (.35, .2, .07), (.9, .75, .045), (-1.2, .2, .05), (0, .9, .05), (1.7, .4, .05), (2.6, .5, .05), (-2.2, .4, .05)):
                e = up * 1.2
                star = [((r if i % 2 else r * 2.0) * math.sin(i / 8 * math.tau), (r if i % 2 else r * 2.0) * math.cos(i / 8 * math.tau)) for i in range(8)]
                star = [(x * (.55 if i % 2 else 1), z * (.55 if i % 2 else 1)) for i, (x, z) in enumerate(star)]
                fin(rough=.3, spec=.6, coat=.6, glow=.8)
                f = flat(top, (math.sin(a) * .74 * math.cos(e), -math.cos(a) * .74 * math.cos(e), .25 * math.sin(e)), star, .02, "#fff3b8", w=.006, n=2)
                f.rotation_euler = (-e * 1.1, 0, a)
        top["left"] = .8
        fin(**ROPE)
        self.piece(top, (0, 0, TOP))
        handle = bone("handle", self.body, (0, 0, TOP + .10))  # the loop it's carried by lies back behind the bud
        bow = [Vector(v) for v in ((-.30, .10, 0), (-.34, .16, .26), (0, .20, .44), (.34, .16, .26), (.30, .10, 0))]
        from kit import spline
        path = spline(bow, 80)
        for s, tone in ((0, c["rim"]), (math.pi, c["rim2"])):  # two strands wrapped round each other
            twist = []
            for i, pnt in enumerate(path):
                t = i / (len(path) - 1)
                turn = t * math.tau * 7 + s
                side = Vector((math.cos(turn) * .022, 0, 0))
                up = Vector((0, math.sin(turn) * .022, 0))
                twist.append(pnt + side + up)
            limb(handle, twist, [.026] * 3, tone, n=160, seg=12, w=.007)
        self.piece(handle, (0, .1, TOP + .3))
        self.bud = bone("bud", self.body, (0, -.02, TOP + .12))
        fin(**GREEN)
        limb(self.bud, [(0, 0, 0), (.02, 0, .08), (0, 0, .15)], [.035] * 3, "#5a9a4c", n=8, seg=8, w=.010)
        self.petals = []
        pale, deep_ = lin(c["petal"]), lin(c["mid"])

        def petal(p):  # deeper and warmer at its base, a soft crease down the middle; never paper white
            k = .66 - .16 * step(.20, .0, p.z) - .09 * step(.02, .0, abs(p.x)) * step(.32, .05, p.z)
            warm = .30 * step(.16, .0, p.z)
            return tuple((a * (1 - warm) + d * warm) * k for a, d in zip(pale, deep_))
        for i in range(8):
            a = (i + .5) / 8 * math.tau
            p = bone(f"petal{i}", self.bud, (math.sin(a) * .045, -math.cos(a) * .045, .16))
            p.rotation_euler = (0, 0, a)
            q = bone(f"petalup{i}", p)
            fin(rough=.55, spec=.25, sss=.3, bump=.25, grain=14, deep=.01, streak=(9, 1, 1))  # veins run its length
            leaf(q, (0, 0, 0), (0, 0, 0), (.125, .028, .36), petal, tip=.25, cup=.07, w=.008, det=6)
            self.petals.append(q)
        fin(rough=.7, spec=.3, sss=.2, bump=1.0, seeds=38, deep=.02)
        self.eye = soft(self.bud, (0, 0, .19), (.115, .115, .08), c["mid"], w=.008, det=6)
        # closed, it's one smooth bud (the petals folded inside would show their edges through each other)
        fin(rough=.55, spec=.25, sss=.3, bump=.25, grain=14, deep=.01, streak=(1, 1, .12))
        self.shut = soft(self.bud, (0, 0, .27), (.105, .105, .15), tuple(v * .66 for v in pale), w=.008, det=6,
                         shape=lambda nn, pp: Vector((pp.x * (1 - .55 * max(0, nn.z) ** 1.4), pp.y * (1 - .55 * max(0, nn.z) ** 1.4), pp.z)))
        fin(**GREEN)
        for i in range(4):  # the green leaves that hold it
            a = (i + .5) / 4 * math.tau
            leaf(self.bud, (math.sin(a) * .05, -math.cos(a) * .05, .14), (math.cos(a) * .55, math.sin(a) * .55, 0), (.05, .012, .17), "#5a9a4c", tip=1.0, w=.006, det=5)
        self.piece(self.bud, (0, 0, TOP + .2))

    def _clasp(self, kind, c):
        """The charm on its front that lights up."""
        z = .50
        clasp = bone("clasp", self.body, (0, -round_at(z) - .075, z))
        fin(rough=.06, spec=.7, sss=.3, coat=1.0, glow=.12)
        g = mat("gem", c["gem"])
        fin(**GREEN) if kind == "jar" else fin(rough=.4, spec=.4, coat=.3)
        self.gem = g
        if kind == "jar":  # a leaf, with a dewdrop on it
            flat(clasp, (0, .03, 0), [(0, -.30), (.20, -.10), (.19, .12), (0, .32), (-.19, .12), (-.20, -.10)], .05, "#4f8f4a", w=.014)
            line(clasp, [(0, -.03, -.24), (0, -.045, 0), (0, -.03, .24)], .012, "#356b36")
            o = ball("gem", clasp, (0, -.05, -.02), (.115, .075, .125), g, lambda n, p: Vector((p.x * (1 - .45 * max(0, n.z)), p.y, p.z * (1.25 if n.z > 0 else 1))), det=4)
        elif kind == "honey":  # one cell of comb, full
            corner = [Vector((math.sin(i / 6 * math.tau), math.cos(i / 6 * math.tau))) for i in range(7)]
            hexa = [corner[i].lerp(corner[i + 1], j / 4) for i in range(6) for j in range(4)]
            outline_shape(clasp, (0, .03, 0), [(x * .29, y * .29) for x, y in hexa], .05, "#fbe3a0", w=.014)
            o = outline_shape(clasp, (0, -.03, 0), [(x * .19, y * .19) for x, y in hexa], .05, c["gem"], w=0)
            o.data.materials[0] = g
        elif kind == "frost":  # a snowflake
            flat(clasp, (0, .04, 0), [(math.sin(i / 12 * math.tau) * .30, math.cos(i / 12 * math.tau) * .30) for i in range(12)], .05, "#4f86a6", w=.014, n=2)
            o = None
            for i in range(3):
                t = i / 3 * math.pi
                o = limb(clasp, [(.22 * math.sin(t), -.06, .22 * math.cos(t)), (0, -.07, 0), (-.22 * math.sin(t), -.06, -.22 * math.cos(t))],
                         [.022, .034, .022], c["gem"], n=20, seg=8, w=0)
                o.data.materials[0] = g
        elif kind == "ember":  # a flame
            flat(clasp, (0, .04, 0), [(math.sin(i / 12 * math.tau) * .30, math.cos(i / 12 * math.tau) * .30) for i in range(12)], .05, "#4d2620", w=.014, n=2)
            o = outline_shape(clasp, (0, -.03, 0), [(0, .26), (.10, .10), (.17, -.06), (.11, -.20), (0, -.24), (-.11, -.20), (-.17, -.06), (-.07, .06)], .05, c["gem"], w=0)
            o.data.materials[0] = g
        elif kind == "star":  # a five-pointed star
            flat(clasp, (0, .04, 0), [(math.sin(i / 12 * math.tau) * .30, math.cos(i / 12 * math.tau) * .30) for i in range(12)], .05, "#a99555", w=.014, n=2)
            o = outline_shape(clasp, (0, -.03, 0), [((.11 if i % 2 else .25) * math.sin(i / 10 * math.tau), (.11 if i % 2 else .25) * math.cos(i / 10 * math.tau)) for i in range(10)], .05, c["gem"], w=0)
            o.data.materials[0] = g
        else:  # a crescent moon
            flat(clasp, (0, .04, 0), [(math.sin(i / 12 * math.tau) * .30, math.cos(i / 12 * math.tau) * .30) for i in range(12)], .05, "#3d4a86", w=.014, n=2)
            arc = [.9 + i * (math.tau - 1.9) / 8 for i in range(9)]
            o = limb(clasp, [(.17 * math.sin(t) - .02, -.06, .17 * math.cos(t)) for t in arc], [.008, .05, .078, .05, .008], c["gem"], n=28, seg=10, w=0)
            o.data.materials[0] = g
        # no painted-on glint: the lights make the shine
        self.piece(clasp, (0, -1, z))

    # Posing ----------------------------------------------------------------------------------------------------------
    def rest(self):
        for o in (self.place, self.tilt, self.squash, self.body):
            o.location, o.rotation_euler, o.scale = (0, 0, 0), (0, 0, 0), (1, 1, 1)
        for o, _at, _part in self.pieces:
            o.hide_render = False
            if o.type == "MESH":
                o.matrix_basis = Matrix.Identity(4)
            elif "home" in o:
                o.location, o.rotation_euler = o["home"], (0, 0, 0)
            else:
                o["home"] = list(o.location)
        self.lining.hide_render = False
        self.doors_open(0)
        self.bloom(0)
        self.glow(0)

    def doors_open(self, k):
        for d, s in self.doors:
            d.rotation_euler = (0, s * 1.95 * k, 0)
        self.light.hide_render = k < .12

    def bloom(self, k):
        """0 a tight bud, 1 wide open."""
        self.shut.hide_render = k > .12
        for p in self.petals:
            p.hide_render = k <= .12
            for part in p.children_recursive:
                part.hide_render = k <= .12
        self.eye.hide_render = k <= .12
        for i, p in enumerate(self.petals):
            p.rotation_euler = (.14 + 1.05 * k + (.12 * k if i % 2 else 0), 0, 0)
            p.scale = (.62 + .73 * k, 1, .62 + .68 * k)
        self.eye.scale = [.5 + .9 * k] * 3
        self.bud.location = Vector(self.bud["home"]) + Vector((0, -.26 * k, .16 * k))
        self.bud.rotation_euler = (.85 * k, 0, 0)  # it turns its face to you

    def glow(self, k):
        b = next(n for n in self.gem.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
        b.inputs["Emission Strength"].default_value = .12 + 2.4 * k

    def pose(self, action, i, n):
        self.rest()
        k = i / (n - 1) if n > 1 else 0.0  # 0..1 through a move that ends
        go = i / n * math.tau  # round a move that repeats
        LEAN = -.50  # hanging in the air it leans back, so you look up into it
        if action == "fall":  # turns over and over on the way down, and steadies
            left = (1 - k) ** 1.4
            self._about((LEAN * k - 5.2 * left, .9 * left, 0), left)
            self.body.rotation_euler = (0, 0, 3.4 * left)
        elif action == "open":
            self.tilt.rotation_euler = (LEAN, 0, 0)
            self.doors_open(min(1.12, 1.25 * k) if k < 1 else 1)
            self.glow(k)
        elif action == "hover":
            self.tilt.rotation_euler = (LEAN + .05 * math.sin(go), .06 * math.cos(go), 0)
            self.doors_open(1 + .05 * math.sin(go))
            self.glow(1)
        elif action == "shut":  # the lids clap to, and it comes upright to drop
            self.tilt.rotation_euler = (LEAN * (1 - step(.35, 1, k)), 0, 0)
            self.doors_open(max(0.0, 1 - 1.6 * k))
            self.glow(1 - k)
            self.squash.scale = [1 + .06 * math.sin(k * math.pi)] * 3
        elif action == "land":
            s = math.cos(k * 7.5) * (1 - k) ** 1.2
            self.squash.scale = (1 + .16 * s, 1 + .16 * s, 1 - .24 * s)
        elif action.startswith("rock"):  # up on one edge of its mouth, then the other: something wants out
            far = {"1": .20, "2": .30, "3": .42}[action[-1]]
            a = -far * math.sin(k * math.tau) * (1.0 if k < .5 else .86)
            edge = Vector((math.copysign(1.0, a), 0, 0))
            self.tilt.rotation_euler = (0, a, 0)
            self.tilt.location = edge - Euler((0, a, 0)).to_matrix() @ edge
            self.body.rotation_euler = (0, 0, a * .55)
            push = abs(math.sin(k * math.tau))
            self.squash.scale = (1 + .05 * push, 1 + .02 * push, 1 + .03 * push)
            self.bud.rotation_euler = (0, -a * 1.2, 0)
            self.glow(.75 * push)
        elif action == "caught":  # a click, and its flower opens
            s = math.sin(min(1.0, k * 1.6) * math.tau) * (1 - k)
            self.squash.scale = (1 - .07 * s, 1 - .07 * s, 1 + .10 * s)
            grow = step(.10, .75, k)
            self.bloom(grow + .22 * math.sin(grow * math.pi) * (k > .4))
            self.glow(1 - .5 * k)
        elif action == "sit":
            self.bloom(1 + .04 * math.sin(go))
            self.bud.rotation_euler = (.85 + .06 * math.sin(go), .10 * math.cos(go), 0)
            self.glow(.5 + .4 * math.sin(go))
            self.squash.scale = (1 + .008 * math.sin(go), 1 + .008 * math.sin(go), 1 - .012 * math.sin(go))
        elif action == "struggle":  # thumped from inside, this side and that, harder each time
            t = k * 3
            j, u = min(2, int(t)), t - min(2, int(t))
            side = 1 if j % 2 else -1
            hit = math.sin(min(1, u) * math.pi) * (.6 + .3 * j)
            self.tilt.rotation_euler = (0, side * .20 * hit, side * .16 * hit)
            self.squash.location = (side * .06 * hit, 0, .20 * hit)
            self.squash.scale = (1 + .13 * hit, 1 + .10 * hit, 1 - .05 * hit)
            self.glow(hit)
            self.bud.rotation_euler = (0, -side * .5 * hit, 0)
        elif action == "burst":
            self.burst(i / 30.0)
        bpy.context.view_layer.update()

    def _about(self, turn, k=1.0):
        """Turned about its own middle (k 1), or about its foot (k 0)."""
        mid = Vector((0, 0, .66 * k))
        self.tilt.rotation_euler = turn
        self.tilt.location = mid - Euler(turn).to_matrix() @ mid

    def burst(self, t):
        """It comes apart: each piece of wall and loose strand hops up, turns over, lands with a skip and lies flat."""
        self.lining.hide_render = self.light.hide_render = True
        parts = {}
        for o, at, part in self.pieces:
            parts.setdefault(part, []).append((o, at))
        middles = {part: sum((a for _o, a in members), Vector()) / len(members) for part, members in parts.items()}
        walls = sorted((part for part in parts if len(parts[part]) > 1), key=lambda part: middles[part].x)
        rnd = random.Random(11)
        for part, members in parts.items():
            at = middles[part]
            if part in walls:  # the walls side by side over the ground, the ones in front nearer
                n = walls.index(part)
                to, land = Vector((-3.0 + 3.55 * n / (len(walls) - 1), (-.55, .25)[n % 2], 0)), .44 + .07 * (n * 2 % 3)
            else:
                to, land = Vector((rnd.uniform(-3.2, .8), rnd.uniform(-1.0, .3), 0)), rnd.uniform(.46, .64)
            out = Vector((at.x, at.y, 0))
            # lying down: the side that faced out faces up (what stood on top falls on its side)
            flat = out.rotation_difference(Vector((0, 0, 1))) if out.length > .15 else (
                Quaternion() if part.startswith("top") else Euler((math.pi / 2, 0, 0)).to_quaternion())
            flat = Euler((0, 0, rnd.uniform(-.7, .7))).to_quaternion() @ flat
            over = Vector((rnd.uniform(-1, 1), 1 if to.x < at.x else -1, 0)).normalized()  # over the way it goes
            tt = t + .035  # already on its way in the first picture
            k = min(1.0, tt / land)
            way = 1 - (1 - min(1.0, tt / (land + .22))) ** 2  # it slides a little further where it lands
            turn = Quaternion(over, -math.tau * (1 - k) * k * 1.2) @ Quaternion().slerp(flat, k * k * (3 - 2 * k))
            shape = [turn @ (v - at) for v in self._points(members)]
            low = min(v.z for v in shape)
            start = min(v.z for v in self._points(members))
            if k < 1:  # up and down again
                height = start * (1 - k) + 28 * land * land * k * (1 - k)
            else:  # one small skip
                b = (tt - land) / .20
                height = .13 * 4 * b * (1 - b) if b < 1 else 0.0
            p = Vector((at.x + (to.x - at.x) * way, at.y + (to.y - at.y) * way, height - low))
            for o, _at in members:
                size = 1 - (1 - o.get("left", 1.0)) * min(1.0, t / .12)
                m = Matrix.Translation(p) @ turn.to_matrix().to_4x4() @ Matrix.Scale(size, 4) @ Matrix.Translation(-at)
                o.matrix_basis = m if o.type == "MESH" else m @ Matrix.Translation(Vector(o["home"]))

    def _points(self, members):
        """Points all over a piece, where they are while the Basket is whole (kept: it's asked for every picture)."""
        key = members[0][0].name
        if key not in self.points:
            found = []
            for o, _at in members:
                home = Matrix() if o.type == "MESH" else Matrix.Translation(Vector(o["home"]))
                for part in (o, *o.children_recursive):
                    if part.type != "MESH":
                        continue
                    where, up = Matrix(), part
                    while up is not o:
                        where, up = up.matrix_local @ where, up.parent
                    found += [home @ where @ v.co for v in list(part.data.vertices)[::7]]
            self.points[key] = found
        return self.points[key]


def main():
    kind, out, want = sys.argv[1], sys.argv[2], sys.argv[3] if len(sys.argv) > 3 else ""
    s = reset(100, int(os.environ.get("SAMPLES", "48")))
    s.cycles.transparent_max_bounces = 8
    s.cycles.max_bounces = 4
    s.cycles.use_denoising = True
    s.render.threads_mode, s.render.threads = "FIXED", int(os.environ.get("THR", "1"))
    s.render.resolution_x, s.render.resolution_y = w, h = round(WIDE * PX), round(HIGH * PX)
    cam = s.camera
    cam.data.ortho_scale = WIDE
    aim = Vector((-.7, 0, 1.62))
    cam.location = (-.7, -10, 2.75)
    cam.rotation_euler = (aim - cam.location).to_track_quat("-Z", "Y").to_euler()
    for l in list(bpy.data.lights):
        bpy.data.lights.remove(l)
    def area(loc, size, power, col):  # three soft lights: warm key high on the left, cool fill, warm rim behind
        l = bpy.data.lights.new("a", "AREA"); l.size = size; l.energy = power; l.color = col
        o = bpy.data.objects.new("a", l); s.collection.objects.link(o); o.location = Vector(loc) + Vector((-.7, 0, 1.4))
        o.rotation_euler = (-Vector(loc)).to_track_quat("-Z", "Y").to_euler()
    area((-5.2, -6.8, 7.2), 6.4, 2300, (1, .96, .9)); area((7.2, -5.2, .8), 8, 800, (.82, .9, 1)); area((2.8, 6, 6), 5, 1900, (1, .9, .8))
    bg = s.world.node_tree.nodes["Background"]; bg.inputs[0].default_value = (.86, .89, .95, 1); bg.inputs[1].default_value = .3
    b = Basket(kind)
    b.rest()
    os.makedirs(out, exist_ok=True)
    for a in want.split(",") if want else MOVES:
        a, *pick = a.split("/")
        for i in ([int(v) for v in pick] or range(MOVES[a])):
            b.pose(a, i, MOVES[a])
            shoot(f"{out}/{kind}-{a}-{i:02d}.png")
    foot = world_to_camera_view(s, cam, Vector((0, 0, 0)))
    json.dump(dict(foot=(foot.x * w, (1 - foot.y) * h), px=PX), open(f"{out}/{kind}.0.json", "w"))


if __name__ == "__main__":
    main()
