"""Cartoon parts for the Village Critters: soft painted shapes with an ink line, eyes with every look, arms that bend
with real hands, legs, and the bones moves.py poses. Units: a critter is about 1.8 tall, feet at 0, facing -y."""
from kit import *

INK = "#2a1a22"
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
    if w:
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
        self.tall, self.half, self.ink = tall, half, line_colour
        self.eyes, self.arms, self.swayers, self.wavers, self.wings = [], {}, [], [], []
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
    def arm(self, s, par, at, long, r, c, hand="hand", hand_c=None, size=1.0, cuff=None, rest=(.32, -.05)):
        """An arm that bends (its tube is laid along shoulder, elbow, wrist for every frame) and what's on its end:
        hand (three fingers and a thumb), claws (a sloth's), nub (rounded off), fin."""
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
    def leg(self, s, par, at, long, r, c, foot=(.13, .19, .085), foot_c=None, phase=0.0, toe=.06, foot_z=0.0):
        """A leg that swings from the hip with a rounded foot; phase .5 steps with the other side's."""
        k = len(self.legs)
        b = self.bone(f"leg{k}", par, at)
        limb(b, [(0, 0, 0), (0, 0, -long)], [r, r * .88], c, n=8)
        f = self.bone(f"foot{k}", b, (0, 0, -long - foot_z))
        if foot:
            soft(f, (0, -toe, 0), foot, foot_c or c, lambda n, p: Vector((p.x * (1 + .14 * max(0, -n.y)), p.y, p.z if p.z > 0 else p.z * .7)))
        self.legs.append((b, f, (0.0 if s > 0 else .5) + phase))


def _hand(h, s, kind, c, k, wrist):
    """The hand's looks. In its own axes: fingers down (-z), palm to -y, thumb towards s * x."""
    if kind == "nub":
        o = [soft(h, (0, 0, -.01), (wrist * 1.12, wrist * 1.05, wrist * 1.15), c, det=4)]
        return {"open": o, "relax": o, "fist": o}
    if kind == "fin":
        o = [soft(h, (0, 0, -.10 * k), (.12 * k, .05 * k, .17 * k), c, det=4)]
        return {"open": o, "relax": o, "fist": o}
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
    if kind == "claws":
        o = [soft(h, (0, 0, -.02), (wrist * 1.15, wrist * 1.05, wrist * 1.2), c, det=4)]
        for q in (-.055, 0, .055):
            o.append(limb(h, [(q * k, -.02, -.08 * k), (q * 1.2 * k, -.045 * k, -.15 * k), (q * 1.1 * k, -.10 * k, -.20 * k)], [.030 * k, .027 * k, .012 * k], "#fff0d2", n=8, seg=12, w=.012))
        return {"open": o, "relax": o, "fist": o}

    def palm(depth=.062):
        return soft(h, (0, 0, -.055 * k), (.092 * k, depth * k, .095 * k), c, lambda n, p: Vector((p.x * (1 + .12 * max(0, -n.z)), p.y, p.z)), det=4)

    def finger(ps, r):
        return limb(h, [(x * k, y * k, z * k) for x, y, z in ps], [r * k, r * 1.06 * k, r * .98 * k], c, n=8, seg=14, w=.013)
    open_ = [palm()]
    for q, long in ((-.36, .115), (0, .135), (.36, .115)):  # spread like a fan
        dx, dz = math.sin(q), -math.cos(q)
        open_.append(finger([(q * .13, 0, -.10), (q * .13 + dx * long * .55, -.004, -.10 + dz * long * .55), (q * .13 + dx * long, 0, -.10 + dz * long)], .040))
    open_.append(finger([(s * .055, -.01, -.035), (s * .115, -.02, -.055), (s * .150, -.02, -.105)], .037))
    relax = [palm(.068)]
    for q in (-.056, 0, .056):
        relax.append(finger([(q, -.005, -.105), (q * 1.05, -.022, -.160), (q * .95, -.058, -.185)], .038))
    relax.append(finger([(s * .055, -.03, -.03), (s * .088, -.058, -.075), (s * .080, -.075, -.115)], .036))
    fist = [soft(h, (0, -.005 * k, -.075 * k), (.104 * k, .092 * k, .100 * k), c, det=4)]
    for q in (-.062, 0, .062):
        fist.append(soft(h, (q * k, -.052 * k, -.125 * k), (.042 * k, .050 * k, .046 * k), c, det=3, w=.012))
    fist.append(finger([(s * .085, -.035, -.045), (s * .060, -.095, -.075), (s * -.01, -.108, -.080)], .034))
    return {"open": open_, "relax": relax, "fist": fist}
