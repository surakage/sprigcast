"""Cartoon parts for the Village Critters: soft painted shapes with an ink line, eyes with every look, arms that bend
with real hands, legs, and the bones moves.py poses. Units: a critter is about 1.8 tall, feet at 0, facing -y."""
from kit import *
import anatomy

INK = "#2a1a22"
WHO = [""]  # the critter being built, for what its real animal has for feet (anatomy.py)
_ink = {}


def inkmat():
    """Seen only past the edge of a shape: a soft dark line round it (the shape's own shell, turned inside out)."""
    m = _ink.get("m")
    try:
        if m and m.name:
            return m
    except ReferenceError:
        pass
    m = bpy.data.materials.new("ink")
    m.use_nodes = True
    nt = m.node_tree
    nt.nodes.clear()
    new, link = nt.nodes.new, nt.links.new
    out, mixer = new("ShaderNodeOutputMaterial"), new("ShaderNodeMixShader")
    clear, dark = new("ShaderNodeBsdfTransparent"), new("ShaderNodeEmission")
    geo, path = new("ShaderNodeNewGeometry"), new("ShaderNodeLightPath")
    front, both = new("ShaderNodeMath"), new("ShaderNodeMath")
    front.operation, both.operation = "SUBTRACT", "MULTIPLY"
    front.inputs[0].default_value = 1
    dark.inputs[0].default_value = (*lin(INK), 1)
    link(geo.outputs["Backfacing"], front.inputs[1])
    link(front.outputs[0], both.inputs[0])
    link(path.outputs["Is Camera Ray"], both.inputs[1])
    link(both.outputs[0], mixer.inputs[0])
    link(clear.outputs[0], mixer.inputs[1])
    link(dark.outputs[0], mixer.inputs[2])
    link(mixer.outputs[0], out.inputs[0])
    _ink["m"] = m
    return m


def inked(o, w=.016):
    if w and not REAL:
        o.data.materials.append(inkmat())
        d = o.modifiers.new("ink", "SOLIDIFY")
        d.thickness, d.offset, d.use_flip_normals, d.use_rim, d.material_offset = w * 1.4, 1, True, False, 1
    return o


def _paint(c):
    return (lambda p: lin(q) if isinstance(q := c(p), str) else q) if callable(c) else (lambda p, v=lin(c) if isinstance(c, str) else c: v)


def soft(par, loc, r, c, shape=None, det=5, w=.016, rough=.5, coat=.12, emit=0):
    """An ellipsoid pushed about by shape(direction, point), painted by c (a colour, or colour(point))."""
    c = _paint(c)
    m = mat("soft", rough=rough, sss=.08, coat=coat, attr=True)
    if emit:
        glow(m, emit)
    return inked(ball("soft", par, loc, r, m, shape, det=det, tint=lambda p, n: c(p)), w)


def glow(m, amount):
    """Lit from inside: no shadow side."""
    nt = m.node_tree
    r = next(n for n in nt.nodes if n.type == "MAP_RANGE")
    r.inputs["From Min"].default_value, r.inputs["From Max"].default_value = -3, -2


def limb(par, ps, rs, c, n=24, seg=20, w=.016, rough=.5, flat=1.0, emit=0):
    c = _paint(c)
    m = mat("limb", rough=rough, sss=.08, coat=.12, attr=True)
    if emit:
        glow(m, emit)
    return inked(tube("limb", par, ps, rs, m, n=n, seg=seg, tint=lambda p, n: c(p), flat=flat), w)


def line(par, ps, r=.014, c="#3a2027", n=18):
    return tube("line", par, ps, [r * .75, r, r, r * .75], mat("line", c, rough=.6), n=n, seg=8)


def outline_shape(par, loc, pts, thick, c, puff=.5, w=.016, det=3):
    """A flat shape (points round its edge, x and z) with a puffed front and back."""
    bm = bmesh.new()
    k = len(pts)
    cx, cz = sum(p[0] for p in pts) / k, sum(p[1] for p in pts) / k
    rings = 7
    vs = []
    for side in (-1, 1):
        ring = []
        for i in range(rings):
            t = i / (rings - 1) * math.pi / 2
            s, y = math.sin(t) if i else 0.0, side * thick * math.cos(t)
            ring.append([bm.verts.new((cx + (x - cx) * s, y, cz + (z - cz) * s)) for x, z in (pts if i else pts[:1])])
        vs.append(ring)
    for side, ring in zip((-1, 1), vs, strict=True):
        for i in range(rings - 1):
            for j in range(k):
                a, b = ring[i + 1][j], ring[i + 1][(j + 1) % k]
                f = [ring[0][0], a, b] if i == 0 else [ring[i][j], a, b, ring[i][(j + 1) % k]]
                bm.faces.new(f if side < 0 else f[::-1])
    bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=1e-4)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.verts.index_update()
    pv, pf = [v.co + Vector(loc) for v in bm.verts], [[v.index for v in f.verts] for f in bm.faces]
    bm.free()
    paint = _paint(c)
    o = mesh("shape", par, pv, pf, mat("shape", rough=.5, sss=.08, coat=.12, attr=True), tint=lambda p, n: paint(p), sub=2)
    return inked(o, w)


class Critter:
    """A critter's bones and what moves.py needs to know about it."""

    def __init__(self, tall=1.8, half=.6, line_colour="#3a2027"):
        self.b = {}
        self.kind = anatomy.KIND.get(WHO[0])
        self.tall, self.half, self.ink = tall, half, line_colour
        self.eyes, self.arms, self.swayers, self.wavers, self.wings = [], {}, [], [], []
        self.stands, self.poses_, self.up_high = [], None, 0  # a sitting animal's standing legs, and (sitting, standing) parts
        self.sideways = []
        self.belly_up = 0.0  # an insect that ends on its back when knocked out: how high its back is, standing
        self.brows = None
        self.unfold = {}  # side: (wing folded, wing open)
        self.legs, self.mouths, self.closed = [], [], []
        self.head = None
        self.tuck, self.settle = [], 0.0  # asleep: what draws into its shell (bone, where to), and how far that lets it down
        self.creeps, self.wide_eyed = None, False
        for name, parent in (("place", None), ("tilt", "place"), ("sq", "tilt"), ("yaw", "sq"), ("hips", "yaw")):
            self.bone(name, parent)
        self.crown = ("hips", (0, 0, tall))
        self.front_yaw = .40  # how far round it stands when it faces you
        self.side_yaw = 1.0
        self.wave_up = 0.0  # how much higher a short arm waves
        self.reach = 1.0  # how much further out its hands go, for a wide head

    def bone(self, name, parent=None, loc=(0, 0, 0), rot=None):
        o = bone(name, self.b.get(parent) if isinstance(parent, str) else parent, loc)
        if rot:
            o.rotation_euler = rot
        self.b[name] = o
        return o

    def sway(self, o, x=0.0, y=0.0, z=0.0, lag=0.0):
        self.swayers.append((o, x, y, z, lag))

    # Faces ---------------------------------------------------------------------------------------------------------
    def eye(self, par, loc, r, side=1, yaw=0.0, iris="#6a3f1f", white="#ffffff", lines=None, bead=False, pupil=.45, key=None):
        """One eye: open (white, iris, lights; bead: all dark with lights), and the lines it becomes when it's happy,
        shut, hurt or out cold."""
        b = self.bone(key or f"eye{len(self.eyes)}", par, loc, (0, 0, side * yaw))
        see = []
        m = mat("eye", rough=.15, coat=1, attr=True)
        if bead:
            def tint(p, n):
                q = Vector(p) / r
                return mix(iris, "#0d0709", step(-.95, -.35, q.z))
        else:
            def tint(p, n):
                q = Vector(p) / r
                d = math.hypot(q.x + side * .16, q.z / 1.08)
                c = mix(white, "#150c10", step(.80, .77, d))
                c = mix(c, mix("#1b0f10", iris, .35 + .65 * step(.45, -.6, q.z)), step(.71, .68, d))
                return mix(c, "#0d0708", step(pupil, pupil - .03, d))
        see.append(inked(ball("eb", b, (0, 0, 0), (r, r * .55, r * 1.14), m, det=5, tint=tint), 0 if bead else .013))
        g = mat("gl", "#ffffff", emit=1.5)
        off = 0 if bead else side * r * .12
        see.append(ball("g1", b, (-r * .20 - off, -r * .53, r * .40), (r * .24, r * .07, r * .26), g, det=3))
        see.append(ball("g2", b, (r * .28 - off, -r * .52, -r * .30), (r * .12, r * .05, r * .12), g, det=3))
        c, t, y = lines or self.ink, max(.016, r * .15), -r * .50
        w = r * (.85 if not bead else 1.0)
        looks = {"open": see,
                 "happy": [line(b, [(-w, y, -w * .35), (-w * .55, y, w * .30), (0, y, w * .52), (w * .55, y, w * .30), (w, y, -w * .35)], t, c)],
                 "shut": [line(b, [(-w, y, w * .15), (-w * .5, y, -w * .28), (0, y, -w * .42), (w * .5, y, -w * .28), (w, y, w * .15)], t, c)],
                 "hurt": [line(b, [(side * w * .7, y, w * .6), (0, y, w * .28), (-side * w * .6, y, 0)], t, c, 4),
                          line(b, [(side * w * .7, y, -w * .6), (0, y, -w * .28), (-side * w * .6, y, 0)], t, c, 4)],
                 "out": [line(b, [(-w * .65, y, w * .65), (0, y, 0), (w * .65, y, -w * .65)], t, c, 4),
                         line(b, [(-w * .65, y, -w * .65), (0, y, 0), (w * .65, y, w * .65)], t, c, 4)]}
        self.eyes.append((b, looks))
        return b

    def eyes2(self, par, x, y, z, r, **k):
        for s in (-1, 1):
            self.eye(par, (s * x, y, z), r, side=s, **k)

    def mouth(self, par, y, z, w=.12, cat=False, c=None, curve=.05, open_=True):
        """A smile, and the laughing mouth it opens into."""
        c = c or self.ink
        if cat:
            ps = [(-w, y + curve * .9, z + .035), (-w * .5, y + .008, z - .018), (0, y, z + .004), (w * .5, y + .008, z - .018), (w, y + curve * .9, z + .035)]
        else:
            ps = [(-w, y + curve, z + .03), (-w * .5, y + curve * .25, z - .02), (0, y, z - .035), (w * .5, y + curve * .25, z - .02), (w, y + curve, z + .03)]
        smile = [line(par, ps, .013, c, 30)]
        laugh = []
        if open_:
            def tint(p, n):
                return mix("#5a1626", "#ff7d86", step(-.012, -.03, p.z - z + .035 - .25 * p.x * p.x))
            laugh = [inked(ball("lm", par, (0, y + .02, z - .06), (w * .72, .035, .085), mat("lm", rough=.5, attr=True),
                                lambda n, p: Vector((p.x, p.y, min(p.z, .042))), det=4, tint=tint), .011)]
        self.mouths.append((smile, laugh or smile))

    # Arms and hands ------------------------------------------------------------------------------------------------
    def arm(self, s, par, at, long, r, c, hand="nub", hand_c=None, size=1.0, cuff=None, rest=(.32, -.05)):
        """An arm that bends (its tube is laid along shoulder, elbow, wrist for every frame) and what's on its end:
        its own animal's paw (anatomy.py), or nub (rounded off), point, twig, block, fin, pincer."""
        if hand in ("hand", "nub", "claws"):
            hand = self.kind or anatomy.HAND.get(WHO[0], "nub")
        paint = _paint(c)
        n, seg = 22, 18
        ps = [(0, 0, 0), (0, -.01, -long / 2), (0, 0, -long)]
        rs = r if isinstance(r, (list, tuple)) else [r, r * .92, r * .84]
        o = tube("arm", None, ps, rs, mat("arm", rough=.5, sss=.08, coat=.12, attr=True), n=n, seg=seg)
        tint = o.data.color_attributes.new("tint", "FLOAT_COLOR", "POINT")
        edge = lin(hand_c) if cuff and hand_c else None
        for i, v in enumerate(o.data.vertices):
            q = -v.co.z / long
            tint.data[i].color = (*(edge if edge and q > cuff else paint(v.co)), 1)
        inked(o)
        h = self.bone(f"hand{s}", None)
        looks = _hand(h, s, hand, hand_c or c, size, rs[-1])
        self.arms[s] = dict(o=o, par=par if not isinstance(par, str) else self.b[par], at=Vector(at), long=long, rs=rs,
                            n=n, seg=seg, hand=h, looks=looks, rest=rest)

    # Legs ----------------------------------------------------------------------------------------------------------
    def leg(self, s, par, at, long, r, c, foot=(.13, .19, .085), foot_c=None, phase=0.0, toe=.06, foot_z=0.0, hind=False, stay=False):
        """A leg that swings from the hip with its animal's own foot; phase .5 steps with the other side's. An animal
        that walks on its toes has a hock behind: knee forward, heel up and back."""
        k = len(self.b)
        b = self.bone(f"leg{k}", par, at)
        if self.kind == "fin":  # a fish stands on its fins: broad blades, widest at the ground
            wide = lambda n, p: Vector((p.x, p.y * (1 - .55 * n.z), p.z * (.72 if n.z < 0 else 1)))
            soft(b, (0, 0, -long * .62), (.050, .125, long * .60), c, wide, det=5)
            foot = None
        elif hind and long > .15 and self.kind in anatomy.HOCK:
            q = min(.09, long * .24)
            limb(b, [(0, -.01, .05), (0, -q, -long * .36), (0, q, -long * .70), (0, .01, -long)], [r * 1.45, r * 1.25, r * .82, r * .84], c, n=18)
        else:
            limb(b, [(0, 0, 0), (0, 0, -long)], [r, r * .88], c, n=8)
        f = self.bone(f"foot{k}", b, (0, 0, -long - foot_z))
        if foot:
            _foot(f, s, self.kind, foot, toe, foot_c or c, hind)
        self.legs.append((b, f, (0.0 if s > 0 else .5) + phase))
        return b

    def sit(self, par, x, top, h, r, c, foot_c=None, y=-.26, haunch=.17, hx=None, hy=.02, foot=(.105, .13, .075), wave=1.9):
        """A sitting dog, cat or fox: straight front legs under its chest and folded hind legs at its sides. h is how
        high par is off the ground, top where the front legs start. It lifts a front paw to wave. To walk it gets up on
        four standing legs, hocks and all (moves.py lays its body level and swaps the legs)."""
        before = set(bpy.data.objects)
        for s in (-1, 1):
            fz = foot[2] * .5
            b = self.leg(s, par, (s * x, y, top), h + top - foot[2] * .7 - fz, r, c, foot, foot_c, phase=0, toe=.04, foot_z=fz)
            self.wavers.append((b, (-1, 0, s * .42), wave, s))
            hx_ = hx or x * 2.1
            g = haunch
            b = self.leg(s, par, (s * hx_, hy, -h + g * .95), max(.02, g * .95 - foot[2] * 1.1), r, c, (foot[0] * 1.05, foot[1] * 1.25, foot[2]), foot_c, phase=.5, toe=.12, foot_z=foot[2] * .4)
            soft(b, (0, .03, .02), (g * .72, g * 1.12, g * 1.05), c, det=5)
        sat = [o for o in set(bpy.data.objects) - before if o.type == "MESH"]
        keep, self.legs = self.legs, []
        before = set(bpy.data.objects)
        up = self.up_high = .60
        fz = foot[2] * .5
        long = up - .06 - foot[2] * .7 - fz
        for s in (-1, 1):
            self.leg(s, "yaw", (s * x * 1.15, -.27, up - .06), long, r * 1.12, c, foot, foot_c, phase=0, toe=.04, foot_z=fz)
            self.leg(s, "yaw", (s * x * 1.25, .24, up - .06), long, r * 1.18, c, foot, foot_c, phase=.5, toe=.04, foot_z=fz, hind=True)
        self.stands, self.legs = self.legs, keep
        self.poses_ = (sat, [o for o in set(bpy.data.objects) - before if o.type == "MESH"])

    def bug_leg(self, s, par, at, out, down, y=0.0, r=.036, c="#3a261c", phase=0.0, up=.08):
        """An insect's leg: up and out to the knee, down to the ground, a little hooked foot."""
        k = len(self.legs)
        b = self.bone(f"leg{k}", par, at)
        limb(b, [(0, 0, 0), (s * out * .55, y * .4, up), (s * out * .85, y * .8, -down * .55), (s * out, y, -down + r)], [r * 1.25, r * 1.1, r * .85, r * .7], c, n=18, seg=10, w=.011)
        f = self.bone(f"foot{k}", b, (s * out, y, -down + r))
        limb(f, [(0, 0, 0), (s * .02, -.035, .0), (s * .035, -.085, -.004)], [r * .75, r * .7, r * .45], c, n=6, seg=8, w=.010)
        self.legs.append((b, f, (0.0 if s > 0 else .5) + phase))
        self.sideways.append(b)


CLAW = "#f3e6cc"


def _claw(par, at, way, long, r, c=CLAW, drop=.35):
    """A claw from at towards way (x, y), curving down."""
    x, y = way
    limb(par, [at, (at[0] + x * long * .55, at[1] + y * long * .55, at[2] + long * .10), (at[0] + x * long, at[1] + y * long, at[2] - long * drop)], [r, r * .85, r * .30], c, n=8, seg=8, w=.010)


def _fan(f, n, long, r, spread, c, z, web=None, tip=0.0, claw=None, back=0.0):
    """Toes spread from the heel: webbed, round tipped or clawed."""
    if web:
        soft(f, (0, -long * .50, z - r * .3), (long * math.sin(spread) * .82, long * .52, r * .55), web, lambda q, p: Vector((p.x * (1 - .55 * max(0, q.y)), p.y, p.z)), det=4, w=.012)
    for i in range(n):
        a = -spread + 2 * spread * i / (n - 1)
        L = long * (1 - .14 * abs(2 * i / (n - 1) - 1))
        x, y = math.sin(a), -math.cos(a)
        limb(f, [(0, back, z + r * .3), (x * L * .5, y * L * .5, z + r * .25), (x * L, y * L, z)], [r * 1.1, r, r * .85], c, n=8, seg=10, w=.012)
        if tip:
            soft(f, (x * L, y * L, z), (tip, tip, tip * .72), c, det=3, w=.012)
        if claw:
            _claw(f, (x * (L + r * .5), y * (L + r * .5), z), (x, y), claw, r * .62)


def _foot(f, s, kind, size, toe, c, hind):
    """One foot, flat on the ground: size its radii, toe how far forward its middle is."""
    rx, ry, rz = size
    low = -rz * .7  # the ground
    flat_ = lambda n, p: Vector((p.x * (1 + .14 * max(0, -n.y)), p.y, p.z if p.z > 0 else p.z * .7))

    def pad(n, claw=0, wide=1.0, cc=CLAW):
        soft(f, (0, -toe + ry * .12, 0), (rx * .94 * wide, ry * .86, rz), c, flat_)
        t = rx * wide * 1.85 / n * .62
        for i in range(n):
            u = 2 * i / (n - 1) - 1
            x, y = u * rx * wide * .80, -toe - ry * (.80 - .22 * u * u)
            soft(f, (x, y, low + rz * .50), (t, ry * .30, rz * .56), c, det=4, w=.012)
            if claw:
                _claw(f, (x * 1.04, y - ry * .24, low + rz * .52), (u * .25, -1), claw, min(.022, t * .55), cc)
    if kind == "paw4":
        pad(4)
    elif kind == "paw5":
        pad(5, .035, cc="#4a3a34")
    elif kind == "bear":
        pad(5, .075, 1.06, "#3a2a24" if c != "#1d1f29" else CLAW)
    elif kind == "sloth":
        pad(3, .12)
    elif kind == "mole":
        pad(5, .05)
    elif kind == "monkey":
        pad(5, 0)
    elif kind == "bat":
        pad(5, .05)
    elif kind in ("hoof", "pad2"):
        soft(f, (0, -toe * .4, rz * .75), (rx * .72, ry * .60, rz * .8), c, det=4) if kind == "pad2" else None
        for q in (-1, 1):
            soft(f, (q * rx * .47, -toe, rz * .05), (rx * .50, ry * .95, rz * 1.12), c,
                 lambda n, p, q=q: Vector((p.x * (1 - .30 * max(0, -n.y)) - q * .018 * max(0, -n.y), p.y * (1 - .22 * max(0, n.z)), p.z if p.z > 0 else p.z * .68)), det=4, w=.014)
            if kind == "pad2":
                soft(f, (q * rx * .42, -toe - ry * .80, rz * .05), (rx * .26, ry * .22, rz * .42), "#4a3a34", det=3, w=.010)
    elif kind == "nails":
        soft(f, (0, -toe * .6, rz * .1), (rx, ry * .92, rz * 1.05), c, flat_)
        n = 4
        for i in range(n):
            u = 2 * i / (n - 1) - 1
            a = u * .95
            soft(f, (math.sin(a) * rx * 1.02, -toe * .6 - math.cos(a) * ry * .94, low + rz * .42), (rx * .20, ry * .14, rz * .42), CLAW, det=3, w=.010)
    elif kind == "beaver":
        _fan(f, 5, ry * 1.75, .034, .55, c, low + .034, web=c, claw=.035, back=.04)
        soft(f, (0, .02, 0), (rx * .8, ry * .55, rz), c, flat_)
    elif kind == "web":
        _fan(f, 5 if hind else 4, ry * 1.55, .032, .72, c, low + .032, web=mix(c, "#ffffff", .22), tip=.040, back=.04)
    elif kind == "pads":
        _fan(f, 5, max(.13, ry * 1.05), .026, .95, c, low + .030, tip=.044, back=.02)
    elif kind == "lizard":
        _fan(f, 5 if hind else 4, max(.14, ry * 1.15), .027, .80, c, low + .027, claw=.03, back=.03)
        soft(f, (0, 0, rz * .1), (rx * .72, ry * .55, rz * .9), c, flat_)
    else:
        soft(f, (0, -toe, 0), size, c, flat_)


def _hand(h, s, kind, c, k, wrist):
    """The end of an arm, by its animal: how it looks open (waving, pads to you), relaxed, and balled up to box.
    In its own axes: toes down (-z), pads to -y, its inner side towards s * x."""
    def same(o):
        return {"open": o, "relax": o, "fist": o}
    if kind == "nub":
        return same([soft(h, (0, 0, -.01), (wrist * 1.12, wrist * 1.05, wrist * 1.15), c, det=4)])
    if kind == "point":  # a star's own point
        return same([soft(h, (0, 0, -.02 * k), (wrist * 1.25, wrist * 1.15, .15 * k), c, lambda n, p: Vector((p.x * (1 - .55 * max(0, -n.z)), p.y * (1 - .5 * max(0, -n.z)), p.z)), det=4)])
    if kind == "twig":  # three bare twigs and a leaf
        o = [limb(h, [(0, 0, .03), (x * .5, 0, -.09 * k), (x, y, -L)], [.034 * k, .028 * k, .014 * k], c, n=8, seg=10, w=.012) for x, y, L in ((-.10 * k, 0, .17 * k), (.0, -.03, .22 * k), (.11 * k, .0, .15 * k))]
        return same([*o, soft(h, (.11 * k, -.01, -.19 * k), (.05 * k, .022, .075 * k), "#6fb84e", det=4, w=.012)])
    if kind == "block":  # a boulder of clay
        return same([soft(h, (0, 0, -.07 * k), (.125 * k, .115 * k, .125 * k), c, lambda n, p: p / (abs(n.x) ** 3 + abs(n.y) ** 3 + abs(n.z) ** 3) ** (1 / 3), det=5),
                     line(h, [(-.10 * k, -.118 * k, -.05 * k), (-.02 * k, -.128 * k, -.09 * k), (.05 * k, -.122 * k, -.07 * k)], .010, "#5a2f22", 8)])
    if kind == "fin":
        return same([soft(h, (0, 0, -.10 * k), (.12 * k, .05 * k, .17 * k), c, det=4)])
    if kind == "pincer":
        def half(big):
            return lambda n, p: Vector((p.x * (1 - .45 * max(0, -n.z)) - s * (.05 if big else -.04) * k * n.z * n.z, p.y, p.z))
        o = [soft(h, (0, 0, -.03 * k), (.085 * k, .065 * k, .085 * k), c, det=4),
             soft(h, (-s * .045 * k, 0, -.175 * k), (.080 * k, .058 * k, .135 * k), c, half(True), det=4)]
        for look, turn in (("open", .75), ("shut", .30)):
            t = bone("thumb", h, (s * .05 * k, 0, -.07 * k))
            t.rotation_euler = (0, -s * turn, 0)
            o.append(soft(t, (0, 0, -.085 * k), (.045 * k, .045 * k, .10 * k), c, half(False), det=4))
        return {"open": o[:3], "relax": o[:2] + o[3:], "fist": o[:2] + o[3:]}
    if kind == "sloth":  # three long hooks, nothing else
        o = [soft(h, (0, 0, -.02), (wrist * 1.15, wrist * 1.05, wrist * 1.2), c, det=4)]
        for q in (-.055, 0, .055):
            o.append(limb(h, [(q * k, -.02, -.08 * k), (q * 1.2 * k, -.045 * k, -.15 * k), (q * 1.1 * k, -.10 * k, -.20 * k)], [.030 * k, .027 * k, .012 * k], "#fff0d2", n=8, seg=12, w=.012))
        return same(o)

    # a paw: one round pad, short toes in a row round its end, soft pads underneath, and its own claws
    n, w, d, t, claw, cc, reach = {
        "paw4": (4, .100, .100, .042, 0, CLAW, .100), "paw5": (5, .098, .092, .034, .032, "#4a3a34", .108),
        "bear": (5, .120, .108, .038, .080, "#3a2a24", .112), "mole": (5, .135, .105, .036, .062, CLAW, .100),
        "nails": (4, .115, .100, .040, 0, CLAW, .092), "beaver": (5, .098, .088, .032, .050, "#3a2a24", .108),
        "lizard": (4, .070, .070, .028, .030, CLAW, .150), "pads": (5, .066, .066, .025, 0, CLAW, .145),
        "monkey": (4, .088, .090, .032, 0, CLAW, .130)}.get(kind, (4, .095, .095, .040, 0, CLAW, .100))
    w, d, t, reach = w * k, d * k, t * k, reach * k
    wide = {"mole": 1.25, "lizard": .85, "pads": 1.15, "monkey": .62}.get(kind, .95)
    thin = kind in ("lizard", "pads", "monkey")
    bean = "#6b4a4a" if kind in ("paw5", "bear", "beaver") else "#f2a3a8"

    def toes(at, curl):
        out = []
        for i in range(n):
            a = wide * (2 * i / (n - 1) - 1)
            x, z = math.sin(a) * w * 1.02, -d * .55 - math.cos(a) * reach * .62
            if thin:
                L = reach * (.95 if curl else 1.0) * (1 - .12 * abs(2 * i / (n - 1) - 1))
                ex, ez = math.sin(a) * L * 1.15, -d * .35 - math.cos(a) * L
                out.append(limb(h, [(math.sin(a) * w * .4, 0, -d * .45), (ex * .7, -curl * .4, ez * .75), (ex, -curl, ez + curl * .6)], [t, t, t * .85], c, n=8, seg=10, w=.012))
                if kind == "pads":
                    out.append(soft(h, (ex, -curl, ez + curl * .6), (t * 1.4, t * 1.1, t * 1.4), c, det=3, w=.012))
                x, z = ex, ez + curl * .6
            else:
                out.append(soft(h, (x, at, z), (t, t * 1.15, t * 1.25), c, det=4, w=.012))
            if claw:
                L = claw * k
                q = (x, at - t * .3 if not thin else -curl, z - t * .6)
                out.append(limb(h, [q, (q[0] + math.sin(a) * L * .5, q[1] - L * .10, q[2] - L * .6), (q[0] + math.sin(a) * L * .7, q[1] - L * .55, q[2] - L)], [t * .55, t * .45, t * .16], cc, n=8, seg=8, w=.010))
            if kind == "nails":
                out.append(soft(h, (x * 1.06, at + t * .5, z - t * .7), (t * .7, t * .5, t * .6), CLAW, det=3, w=.010))
        return out
    palm = soft(h, (0, 0, -d * .55), (w, d * .74, d), c, det=4)
    open_ = [palm, *toes(-.012 * k, 0)]
    if not thin and kind != "nails":
        open_.append(soft(h, (0, -d * .62, -d * .48), (w * .52, d * .20, d * .42), bean, lambda q, p: Vector((p.x * (1 + .25 * q.z), p.y, p.z)), det=4, w=0))
        for i in range(n):
            a = wide * (2 * i / (n - 1) - 1)
            open_.append(soft(h, (math.sin(a) * w * 1.02, -.012 * k - t * .95, -d * .55 - math.cos(a) * reach * .62), (t * .52, t * .35, t * .60), bean, det=3, w=0))
    if kind == "monkey":  # a macaque's thumb is small and low
        open_.append(limb(h, [(s * w * .7, 0, -d * .3), (s * w * 1.15, -.01, -d * .55), (s * w * 1.2, -.01, -d * .85)], [t * .9, t * .85, t * .7], c, n=8, seg=10, w=.012))
    relax = [palm, *toes(-.030 * k, .035 * k)]
    fist = [soft(h, (0, -.005 * k, -d * .75), (w * 1.10, d * .98, d * 1.05), c, det=4)]
    for i in range(min(n, 4)):
        u = 2 * i / (min(n, 4) - 1) - 1
        fist.append(soft(h, (u * w * .72, -d * .62, -d * 1.30), (w * .30, d * .42, d * .36), c, det=3, w=.012))
    return {"open": open_, "relax": relax, "fist": fist}
