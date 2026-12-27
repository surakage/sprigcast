"""props.py <prop> <out.png>: Critter Memes' scene props, modelled whole: real thickness, rounded edges, joined parts.
Run in Blender's Python. SIDE px a side, SMP samples."""
import math, os, random, sys
import bpy, bmesh
from mathutils import Vector, Matrix, noise

SIDE, SMP = int(os.environ.get("SIDE", "800")), int(os.environ.get("SMP", "40"))
TAU = math.tau


# ---------- the room to work in
def fresh():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    s = bpy.context.scene
    s.render.engine = "CYCLES"
    s.cycles.samples, s.cycles.use_denoising, s.cycles.max_bounces = SMP, True, 5
    s.render.threads_mode, s.render.threads = "FIXED", int(os.environ.get("THR", "2"))
    s.render.resolution_x = s.render.resolution_y = SIDE
    s.view_settings.view_transform = "Standard"
    s.world = bpy.data.worlds.new("w")
    s.world.use_nodes = True
    s.world.node_tree.nodes["Background"].inputs[0].default_value = (.62, .74, .95, 1)
    s.world.node_tree.nodes["Background"].inputs[1].default_value = .36
    return s


def light(at, to, size, power, col=(1, 1, 1)):
    d = bpy.data.lights.new("l", "AREA")
    d.size, d.energy, d.color = size, power, col
    o = bpy.data.objects.new("l", d)
    bpy.context.collection.objects.link(o)
    o.location = at
    o.rotation_euler = (Vector(to) - Vector(at)).to_track_quat("-Z", "Y").to_euler()
    return o


def camera(at, to, lens=60, stop=None):
    d = bpy.data.cameras.new("c")
    d.lens = lens
    o = bpy.data.objects.new("c", d)
    bpy.context.collection.objects.link(o)
    o.location = at
    o.rotation_euler = (Vector(to) - Vector(at)).to_track_quat("-Z", "Y").to_euler()
    bpy.context.scene.camera = o
    if stop:
        d.dof.use_dof, d.dof.focus_distance, d.dof.aperture_fstop = True, (Vector(to) - Vector(at)).length, stop
    return o


def studio(wall="#cdd9d3"):
    n, vs = 24, []
    prof = [(-6, 0)] + [(2 + 1.5 * math.sin(a * math.pi / 2 / n), 1.5 - 1.5 * math.cos(a * math.pi / 2 / n)) for a in range(n + 1)] + [(3.5, 8)]
    for y, z in prof:
        vs += [(-9, y, z), (9, y, z)]
    made("sweep", vs, [(2 * i, 2 * i + 1, 2 * i + 3, 2 * i + 2) for i in range(len(prof) - 1)], paint(wall, .9))
    light((-3.2, -3.4, 4.6), (0, 0, .4), 1.5, 190, (1, .92, .80))
    light((3.6, -2.2, 2.4), (0, 0, .5), 3.0, 24, (.8, .88, 1))
    light((1.2, 2.6, 3.6), (0, 0, .5), 1.3, 95, (1, .97, .92))


# ---------- paint
def lin(h):
    h = h.lstrip("#")
    return tuple(((c / 12.92) if c <= .04045 else ((c + .055) / 1.055) ** 2.4) for c in (int(h[i:i + 2], 16) / 255 for i in (0, 2, 4))) + (1,)


def paint(col, rough=.6, coat=0.0, metal=0.0, sss=0.0, bump=0.0, scale=18, glow=0.0, vary=.0, tint=False):
    m = bpy.data.materials.new("m")
    m.use_nodes = True
    nt, b = m.node_tree, m.node_tree.nodes["Principled BSDF"]
    b.inputs["Base Color"].default_value = lin(col)
    b.inputs["Roughness"].default_value, b.inputs["Metallic"].default_value = rough, metal
    b.inputs["Coat Weight"].default_value, b.inputs["Coat Roughness"].default_value = coat, .25
    b.inputs["Specular IOR Level"].default_value = .35
    if sss:
        b.inputs["Subsurface Weight"].default_value, b.inputs["Subsurface Scale"].default_value = sss, .06
    if glow:
        b.inputs["Emission Color"].default_value, b.inputs["Emission Strength"].default_value = lin(col), glow
    if tint:
        a = nt.nodes.new("ShaderNodeVertexColor")
        a.layer_name = "tint"
        nt.links.new(a.outputs[0], b.inputs["Base Color"])
    if bump or vary:
        t, c = nt.nodes.new("ShaderNodeTexNoise"), nt.nodes.new("ShaderNodeTexCoord")
        t.inputs["Scale"].default_value, t.inputs["Detail"].default_value = scale, 5
        nt.links.new(c.outputs["Object"], t.inputs["Vector"])
        if bump:
            u = nt.nodes.new("ShaderNodeBump")
            u.inputs["Strength"].default_value, u.inputs["Distance"].default_value = bump, .02
            nt.links.new(t.outputs["Fac"], u.inputs["Height"])
            nt.links.new(u.outputs["Normal"], b.inputs["Normal"])
        if vary:
            r = nt.nodes.new("ShaderNodeValToRGB")
            k = lin(col)
            r.color_ramp.elements[0].position, r.color_ramp.elements[1].position = .3, .7
            r.color_ramp.elements[0].color = tuple(v * (1 - vary) for v in k[:3]) + (1,)
            r.color_ramp.elements[1].color = tuple(min(1, v * (1 + vary)) for v in k[:3]) + (1,)
            nt.links.new(t.outputs["Fac"], r.inputs["Fac"])
            nt.links.new(r.outputs["Color"], b.inputs["Base Color"])
    return m


def _link(m):
    nt = m.node_tree
    return nt.nodes.new, nt.links.new, nt.nodes["Principled BSDF"]


def _noise(m, scale, detail=6, stretch=(1, 1, 1), kind="ShaderNodeTexNoise", out="Fac"):
    N, L, _b = _link(m)
    c, mp, t = N("ShaderNodeTexCoord"), N("ShaderNodeMapping"), N(kind)
    mp.inputs["Scale"].default_value = stretch
    L(c.outputs["Object"], mp.inputs["Vector"])
    L(mp.outputs[0], t.inputs["Vector"])
    t.inputs["Scale"].default_value = scale
    if "Detail" in t.inputs:
        t.inputs["Detail"].default_value = detail
    return t.outputs[out]


def _range(m, a, lo, hi, x=0.0, y=1.0):
    N, L, _b = _link(m)
    k = N("ShaderNodeMapRange")
    for q, v in zip(("From Min", "From Max", "To Min", "To Max"), (lo, hi, x, y)):
        k.inputs[q].default_value = v
    L(a, k.inputs["Value"])
    return k.outputs[0]


def _over(m, much, col, base=None):
    """Lays col over the colour the paint already has."""
    N, L, b = _link(m)
    k, inp = N("ShaderNodeMix"), b.inputs["Base Color"]
    k.data_type = "RGBA"
    if inp.links:
        L(inp.links[0].from_socket, k.inputs["A"])
    else:
        k.inputs["A"].default_value = inp.default_value
    k.inputs["B"].default_value = lin(col)
    L(much, k.inputs["Factor"])
    L(k.outputs["Result"], inp)


def _relief(m, a, strength, deep=.01):
    N, L, b = _link(m)
    k = N("ShaderNodeBump")
    k.inputs["Strength"].default_value, k.inputs["Distance"].default_value = strength, deep
    if b.inputs["Normal"].links:
        L(b.inputs["Normal"].links[0].from_socket, k.inputs["Normal"])
    L(a, k.inputs["Height"])
    L(k.outputs[0], b.inputs["Normal"])


def _edges(m, lo=.53, hi=.60, wide=.02):
    """1 along worn edges."""
    N, L, _b = _link(m)
    v, g, d = N("ShaderNodeBevel"), N("ShaderNodeNewGeometry"), N("ShaderNodeVectorMath")
    v.samples, v.inputs["Radius"].default_value, d.operation = 6, wide, "DOT_PRODUCT"
    L(v.outputs[0], d.inputs[0])
    L(g.outputs["Normal"], d.inputs[1])
    return _range(m, d.outputs["Value"], .995, .93)


def glaze(col):
    """Stoneware: iron speckles in the glaze, thin and brown where it runs off the lip and foot, a wheel's faint rings."""
    m = paint(col, .30, coat=.55, vary=.16, scale=7)
    _over(m, _range(m, _noise(m, 95, 1), .665, .70), "#3a2a20")
    N, L, b = _link(m)
    c, z = N("ShaderNodeTexCoord"), N("ShaderNodeSeparateXYZ")
    L(c.outputs["Object"], z.inputs[0])
    add = N("ShaderNodeMath")
    add.operation = "MULTIPLY_ADD"
    add.inputs[1].default_value = .022
    L(_noise(m, 13, 3), add.inputs[0])
    L(z.outputs[2], add.inputs[2])
    _over(m, _range(m, add.outputs[0], .368, .377), "#8f6a48")
    foot = _range(m, add.outputs[0], .030, .024)
    _over(m, foot, "#c9a582")
    L(_range(m, foot, 0, 1, .30, .9), b.inputs["Roughness"])
    L(_range(m, foot, 0, 1, .55, 0), b.inputs["Coat Weight"])
    _relief(m, _noise(m, 5, 2, (.4, .4, 9)), .22, .02)
    _relief(m, _noise(m, 60, 3), .06, .004)
    return m


def enamel(col, wear=True):
    """Painted steel: a fine orange-peel skin, small scratches, bare metal on the edges."""
    m = paint(col, .42, coat=.15, vary=.07, scale=3)
    N, L, b = _link(m)
    _relief(m, _noise(m, 150, 2), .16, .003)
    L(_range(m, _noise(m, 9, 8), .35, .7, .30, .58), b.inputs["Roughness"])
    if wear:
        k = N("ShaderNodeMath")
        k.operation = "MULTIPLY"
        L(_edges(m, wide=.018), k.inputs[0])
        L(_range(m, _noise(m, 14, 8), .50, .58), k.inputs[1])
        _over(m, k.outputs[0], "#c9ced6")
        L(_range(m, k.outputs[0], 0, 1, 0, .85), b.inputs["Metallic"])
        _over(m, _range(m, _noise(m, 22, 8, (1, 26, 1)), .72, .76, 0, .35), "#d9dee6")
    return m


def brushed(col="#cfd5dd"):
    m = paint(col, .30, metal=1.0)
    N, L, b = _link(m)
    L(_range(m, _noise(m, 30, 6, (1, 1, 14)), .3, .7, .20, .42), b.inputs["Roughness"])
    _relief(m, _noise(m, 120, 3), .05, .002)
    return m


def wood(light_="#d39a62", dark="#a46a3a", along="X", fine=1.0, rough=.5):
    """Grain that runs along the plank, a little different on each one."""
    m = bpy.data.materials.new("wood")
    m.use_nodes = True
    nt, b = m.node_tree, m.node_tree.nodes["Principled BSDF"]
    N, L = nt.nodes.new, nt.links.new
    co, mp, info, add = N("ShaderNodeTexCoord"), N("ShaderNodeMapping"), N("ShaderNodeObjectInfo"), N("ShaderNodeVectorMath")
    k = {"X": (1.1, 13, 13), "Y": (13, 1.1, 13), "Z": (13, 13, 1.1)}[along]
    mp.inputs["Scale"].default_value = tuple(v * fine for v in k)
    sc = N("ShaderNodeVectorMath")
    sc.operation = "SCALE"
    sc.inputs[0].default_value = (17, 31, 23)
    L(info.outputs["Random"], sc.inputs["Scale"])
    L(co.outputs["Object"], add.inputs[0])
    L(sc.outputs[0], add.inputs[1])
    L(add.outputs[0], mp.inputs["Vector"])
    t = N("ShaderNodeTexNoise")
    t.inputs["Scale"].default_value, t.inputs["Detail"].default_value, t.inputs["Distortion"].default_value = 1.6, 6, .7
    L(mp.outputs[0], t.inputs["Vector"])
    r = N("ShaderNodeValToRGB")
    r.color_ramp.elements[0].position, r.color_ramp.elements[1].position = .32, .66
    r.color_ramp.elements[0].color, r.color_ramp.elements[1].color = lin(dark), lin(light_)
    L(t.outputs["Fac"], r.inputs["Fac"])
    hv = N("ShaderNodeHueSaturation")
    mr = N("ShaderNodeMapRange")
    mr.inputs["To Min"].default_value, mr.inputs["To Max"].default_value = .86, 1.12
    L(info.outputs["Random"], mr.inputs["Value"])
    L(mr.outputs[0], hv.inputs["Value"])
    L(r.outputs[0], hv.inputs["Color"])
    L(hv.outputs[0], b.inputs["Base Color"])
    u = N("ShaderNodeBump")
    u.inputs["Strength"].default_value, u.inputs["Distance"].default_value = .45, .012
    L(t.outputs["Fac"], u.inputs["Height"])
    L(u.outputs[0], b.inputs["Normal"])
    b.inputs["Roughness"].default_value, b.inputs["Specular IOR Level"].default_value = rough, .3
    return m


# ---------- shapes
def made(name, vs, fs, m, smooth=True, bevel=0.0, seg=4, sub=0, angle=35, tint=None, thick=0.0):
    d = bpy.data.meshes.new(name)
    d.from_pydata([tuple(v) for v in vs], [], [tuple(f) for f in fs])
    d.validate()
    bm = bmesh.new()
    bm.from_mesh(d)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(d)
    bm.free()
    o = bpy.data.objects.new(name, d)
    bpy.context.collection.objects.link(o)
    d.materials.append(m)
    if tint:
        a = d.color_attributes.new("tint", "FLOAT_COLOR", "POINT")
        for i, v in enumerate(d.vertices):
            a.data[i].color = tint(v.co)
    if smooth:
        d.polygons.foreach_set("use_smooth", [True] * len(d.polygons))
    if thick:
        k = o.modifiers.new("t", "SOLIDIFY")
        k.thickness, k.offset = thick, 0
    if bevel:
        k = o.modifiers.new("b", "BEVEL")
        k.width, k.segments, k.limit_method, k.angle_limit, k.harden_normals = bevel, seg, "ANGLE", math.radians(angle), True
    if sub:
        k = o.modifiers.new("s", "SUBSURF")
        k.levels = k.render_levels = sub
    return o


def box(at, half, m, bevel=.02, rot=(0, 0, 0), seg=5, taper=None):
    x, y, z = half
    vs = [(a * x, b * y, c * z) for a in (-1, 1) for b in (-1, 1) for c in (-1, 1)]
    if taper:
        vs = [(a * (taper if c < 0 else 1), b * (taper if c < 0 else 1), c) for a, b, c in vs]
    o = made("box", vs, [(0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3)], m, bevel=min(bevel, min(half) * .98), seg=seg)
    o.location, o.rotation_euler = at, rot
    return o


def curve(ps, n):
    """n+1 points along a smooth line through ps."""
    ps = [Vector(p) for p in ps]
    out = []
    for i in range(n + 1):
        t = i / n * (len(ps) - 1)
        k = min(int(t), len(ps) - 2)
        f = t - k
        a, b, c, d = ps[max(k - 1, 0)], ps[k], ps[k + 1], ps[min(k + 2, len(ps) - 1)]
        out.append(.5 * ((2 * b) + (c - a) * f + (2 * a - 5 * b + 4 * c - d) * f * f + (3 * b - a - 3 * c + d) * f ** 3))
    return out


def lathe(prof, m, at=(0, 0, 0), segs=128, smooth_n=0, rot=(0, 0, 0), wob=None, **kw):
    """A turned shape from (radius, height) points."""
    if smooth_n:
        prof = [(max(p.x, 0), p.z) for p in curve([(r, 0, z) for r, z in prof], smooth_n)]
    vs = [((r + (wob(TAU * i / segs, z) if wob else 0)) * math.cos(TAU * i / segs), (r + (wob(TAU * i / segs, z) if wob else 0)) * math.sin(TAU * i / segs), z) for r, z in prof for i in range(segs)]
    fs = [(j * segs + i, j * segs + (i + 1) % segs, (j + 1) * segs + (i + 1) % segs, (j + 1) * segs + i) for j in range(len(prof) - 1) for i in range(segs)]
    for j, up in ((0, False), (len(prof) - 1, True)):
        if prof[j][0] > 1e-5:
            fs.append([j * segs + i for i in range(segs)][::1 if up else -1])
    o = made("lathe", vs, fs, m, **kw)
    w = o.modifiers.new("w", "WELD")
    w.merge_threshold = 1e-5
    o.modifiers.move(len(o.modifiers) - 1, 0)
    o.location, o.rotation_euler = at, rot
    return o


def tube(ps, rs, m, n=48, segs=24, at=(0, 0, 0), flat=1.0, caps=True, **kw):
    """A round bar through ps, its thickness changing smoothly through rs, with rounded ends."""
    line = curve(ps, n)
    rad = [p.x for p in curve([(r, 0, 0) for r in rs], n)] if len(rs) > 1 else [rs[0]] * (n + 1)
    vs, up = [], None
    rows = [(line[i], (line[min(i + 1, n)] - line[max(i - 1, 0)]).normalized(), rad[i]) for i in range(n + 1)]
    if caps:
        a, b = rows[0], rows[-1]
        rows = [(a[0] - a[1] * a[2] * math.cos(q), a[1], a[2] * math.sin(q)) for q in (.02, .35, .7, 1.1)] + rows + [(b[0] + b[1] * b[2] * math.cos(q), b[1], b[2] * math.sin(q)) for q in (1.1, .7, .35, .02)]
    for p, t, r in rows:
        if up is None:
            up = t.orthogonal().normalized()
        up = (up - t * up.dot(t)).normalized()
        side = t.cross(up)
        vs += [p + (up * math.cos(TAU * i / segs) + side * math.sin(TAU * i / segs) * flat) * r for i in range(segs)]
    k = len(rows)
    fs = [(j * segs + i, j * segs + (i + 1) % segs, (j + 1) * segs + (i + 1) % segs, (j + 1) * segs + i) for j in range(k - 1) for i in range(segs)]
    fs += [list(range(segs))[::-1], [(k - 1) * segs + i for i in range(segs)]]
    o = made("tube", vs, fs, m, **kw)
    o.location = at
    return o


def ball(at, r, m, squash=(1, 1, 1), rot=(0, 0, 0)):
    bpy.ops.mesh.primitive_uv_sphere_add(segments=64, ring_count=40, radius=r, location=at, rotation=rot)
    o = bpy.context.object
    o.scale = squash
    o.data.materials.append(m)
    o.data.polygons.foreach_set("use_smooth", [True] * len(o.data.polygons))
    return o


def fuse(objs, m, grain=.01, rounds=12):
    """Several shapes as ONE skin, the joints between them rounded over."""
    bpy.context.view_layer.update()
    dg = bpy.context.evaluated_depsgraph_get()
    bm = bmesh.new()
    for o in objs:
        d = bpy.data.meshes.new_from_object(o.evaluated_get(dg))
        d.transform(o.matrix_world)
        bm.from_mesh(d)
    d = bpy.data.meshes.new("one")
    bm.to_mesh(d)
    for o in objs:
        bpy.data.objects.remove(o)
    one = bpy.data.objects.new("one", d)
    bpy.context.collection.objects.link(one)
    d.materials.clear()
    d.materials.append(m)
    k = one.modifiers.new("r", "REMESH")
    k.mode, k.voxel_size, k.use_smooth_shade = "VOXEL", grain, True
    k = one.modifiers.new("s", "CORRECTIVE_SMOOTH")
    k.iterations, k.use_only_smooth, k.factor = rounds, True, .5
    return one


def group(objs, at=(0, 0, 0), rot=(0, 0, 0), size=1.0):
    e = bpy.data.objects.new("g", None)
    bpy.context.collection.objects.link(e)
    for o in objs:
        if o.parent is None:
            o.parent = e
    e.location, e.rotation_euler, e.scale = at, rot, (size,) * 3
    return e


def since(before):
    return [o for o in bpy.context.scene.objects if o not in before]


def lot():
    return set(bpy.context.scene.objects)


# ---------- the props
def boat():
    """A clinker rowing boat: seven lapped planks a side on ribs, stem, transom, gunwales, seats, floorboards, oars."""
    was = lot()
    LONG, PL = 1.45, 7
    sheer = lambda u: .52 + .20 * max(0, -u) ** 2.2 + .07 * max(0, u) ** 2
    keel = lambda u: .02 + .30 * max(0, -u - .45) ** 1.7 / .55 ** 1.7 * .9 + .05 * max(0, u - .4)
    beam = lambda u: .56 * (1 - max(0, -u - .05) ** 2.3 / .95 ** 2.3) ** .72 * (1 - .27 * max(0, u) ** 2)

    def at(u, t, side, out=0.0):
        t = min(max(t, 0), 1)
        lean = .22 * max(0, -u) ** 6 * t   # the stem rakes forward
        x = u * LONG - lean
        y = beam(u) * math.sin(t * math.pi / 2) ** .62
        z = keel(u) + (sheer(u) - keel(u)) * (1 - math.cos(t * math.pi / 2)) ** .82
        n = Vector((0, math.sin(min(1, t + .12) * math.pi / 2), -math.cos(min(1, t + .12) * math.pi / 2)))
        return Vector((x, side * (y + .012 + n.y * out), z + n.z * out))

    n = 90
    planks = ["#cf8a50", "#c67f46"]
    for side in (-1, 1):
        for k in range(PL):
            m = wood("#d8945a" if k < PL - 1 else "#5b9aa8", "#ab6836" if k < PL - 1 else "#437f8d", fine=.9)
            rows = []
            for i in range(n + 1):
                u = -1 + 2 * i / n
                a, b = k / PL - .012, (k + 1) / PL + .014
                rows.append([at(u, a, side, .046), at(u, (a + b) / 2, side, .029), at(u, b, side, .010), at(u, b, side, -.008), at(u, (a + b) / 2, side, .006), at(u, a, side, .016)])
            vs = [p for r in rows for p in r]
            fs = [(i * 6 + j, i * 6 + (j + 1) % 6, i * 6 + 6 + (j + 1) % 6, i * 6 + 6 + j) for i in range(n) for j in range(6)] + [tuple(range(6)), tuple(n * 6 + j for j in range(6))]
            made("plank", vs, fs, m, bevel=.004, seg=2, angle=50)
        # the gunwale, and a rubbing strake
        rim = [at(-1 + 2 * i / 24, 1, side) + Vector((0, 0, .008)) for i in range(25)]
        tube(rim, [.034], wood("#e6b27a", "#c28850"), n=96, flat=1.0)
    ribs = wood("#c98a52", "#9a6034", "Y")
    for u in [-.72 + .155 * i for i in range(11)]:
        tube([at(u, t, -1, -.02) for t in (1, .8, .6, .4, .2, 0)] + [at(u, t, 1, -.02) for t in (.2, .4, .6, .8, 1)], [.017], ribs, n=48, segs=12)
    # stem and keel, one bent timber
    tube([(-LONG - .235, 0, sheer(-1) + .10), (-LONG - .16, 0, .55), (-LONG - .03, 0, .33), (-LONG * .72, 0, .10), (-LONG * .35, 0, .01), (.4, 0, .0), (LONG, 0, .02)], [.036, .036, .034, .032, .03, .03, .03], wood("#e6b27a", "#c28850"), n=90)
    # transom
    edge = [at(1, t / 20, -1, .0) for t in range(20, 0, -1)] + [at(1, t / 20, 1, .0) for t in range(0, 21)]
    top = edge[-1].z
    arch = [Vector((LONG, edge[-1].y * (1 - 2 * i / 16), top + .07 * math.sin(math.pi * i / 16))) for i in range(1, 16)]
    ring = edge + arch
    vs = [p + Vector((-.02, 0, 0)) for p in ring] + [p + Vector((.035, 0, 0)) for p in ring]
    q = len(ring)
    made("transom", vs, [tuple(range(q)), tuple(range(q, 2 * q))] + [(i, (i + 1) % q, q + (i + 1) % q, q + i) for i in range(q)], wood("#d8945a", "#ab6836", "Y"), bevel=.012, angle=40)
    # seats and the boards you stand on
    for u, w in ((-.48, .10), (.10, .12), (.70, .13)):
        t = .74
        p = at(u, t, 1)
        box((u * LONG, 0, p.z), (w, p.y - .01, .018), wood("#e2a96c", "#bb7d47", "Y"), .012)
    for j in range(-3, 4):
        box((.02, j * .075, .115 + .010 * abs(j)), (.92 if abs(j) < 2 else .74, .034, .010), wood("#c98a52", "#9a6034"), .006)
    # rowlocks and an oar at rest
    iron = paint("#7d8590", .4, metal=.9)
    for side in (-1, 1):
        p = at(.02, 1, side)
        tube([p + Vector((-.05, 0, .145)), p + Vector((-.045, 0, .09)), p + Vector((0, 0, .062)), p + Vector((.045, 0, .09)), p + Vector((.05, 0, .145))], [.011], iron, n=30, segs=14)
        tube([p, p + Vector((0, 0, .055))], [.015], iron, n=6, segs=14)
        box(p + Vector((0, 0, .034)), (.085, .030, .016), wood("#e6b27a", "#c28850"), .010)
    oar()
    return group(since(was))


def oar(a=(.55, -.16, .60), b=(-1.0, -1.35, .30)):
    """An oar: a round loom with a leather collar, thinning into a spoon blade."""
    a, b = Vector(a), Vector(b)
    a = Vector((.62, .28, .74)); b = Vector((-.62, -1.10, .36))
    d = (b - a).normalized()
    m = wood("#ecc48e", "#cf9a5e", "X", .7)
    tube([a, a.lerp(b, .3), a.lerp(b, .75)], [.026, .027, .021], m, n=40)
    tube([a.lerp(b, .40), a.lerp(b, .50)], [.034, .034], paint("#7a4a34", .8, bump=.3), n=10)
    side = d.cross(Vector((0, 0, 1))).normalized()
    up = side.cross(d)
    vs, n, k = [], 40, 16
    for i in range(n + 1):
        t = i / n
        p = a.lerp(b, .72 + .42 * t)
        w = .02 + .085 * min(1, max(0, (t - .12) / .5)) ** .8 * (1 if t < .9 else math.sqrt(max(0, 1 - ((t - .9) / .1) ** 2)) * .55 + .45)
        for j in range(k):
            q = TAU * j / k
            vs.append(p + side * math.cos(q) * w + up * (math.sin(q) * (.020 - .011 * min(1, t * 1.6)) + .5 * (math.cos(q) * w) ** 2 * 4 * t))
    fs = [(i * k + j, i * k + (j + 1) % k, (i + 1) * k + (j + 1) % k, (i + 1) * k + j) for i in range(n) for j in range(k)] + [tuple(range(k)), tuple(n * k + j for j in range(k))]
    made("blade", vs, fs, m, sub=1)


def mug(col="#4f93c9", steam=True, at=(0, 0, 0), size=1.0, rot=0.0):
    """A stoneware mug: thick wall, rolled lip, a foot, and a handle that grows out of the side."""
    was = lot()
    body = lathe([(0, .012), (.10, .012), (.118, 0), (.132, 0), (.150, .020), (.166, .07), (.172, .16), (.170, .27), (.172, .345), (.170, .362), (.158, .368), (.147, .360), (.144, .33), (.144, .16), (.135, .06), (.10, .035), (0, .032)], paint(col), smooth_n=110)
    grip = tube([(.150, 0, .295), (.215, 0, .312), (.275, 0, .270), (.283, 0, .195), (.245, 0, .120), (.190, 0, .088), (.150, 0, .090)], [.030, .024, .022, .021, .021, .024, .031], paint(col), n=60, flat=1.45)
    fuse([body, grip], glaze(col), .0042, 10)
    lathe([(0, .318), (.10, .318), (.138, .3185), (.1445, .322)], paint("#7a4526", .25, coat=.5), smooth_n=24)
    if steam:
        for k, (x, h) in enumerate(((-.05, .30), (.045, .36))):
            m = paint("#ffffff", 1, glow=.25)
            b = m.node_tree.nodes["Principled BSDF"]
            N, L, _ = _link(m)
            lw = N("ShaderNodeLayerWeight")
            lw.inputs["Blend"].default_value = .35
            L(_range(m, lw.outputs["Facing"], .05, .62, .36, 0), b.inputs["Alpha"])
            tube([(x + .026 * math.sin(i * .42 + k * 2), 0, .39 + h * i / 18) for i in range(19)], [.006, .020, .028, .026, .018, .004], m, n=50, segs=16, flat=.6)
    return group(since(was), at, (0, 0, rot), size)


def star():
    """A star with puffed-out sides and round tips; its arms and legs grow out of the one skin."""
    def edge(a):
        return .515 + .125 * math.cos(5 * a) + .026 * math.cos(10 * a)
    na, nb, vs = 300, 60, []
    for j in range(1, nb):
        f = -math.pi / 2 + math.pi * j / nb
        for i in range(na):
            a = TAU * i / na
            c = math.cos(f)
            r = edge(a) * c ** .85 * (1 if c > .999 else 1) * (1 - .0 * c)
            r = (edge(a) * c ** .8) * (c ** .25) + .50 * c ** .8 * (1 - c ** .25)
            vs.append((r * math.sin(a), (.30 * math.sin(f)), .86 + r * math.cos(a)))
    vs += [(0, -.30, .86), (0, .30, .86)]
    fs = [(j * na + i, j * na + (i + 1) % na, (j + 1) * na + (i + 1) % na, (j + 1) * na + i) for j in range(nb - 2) for i in range(na)]
    fs += [(na * (nb - 1), (i + 1) % na, i) for i in range(na)] + [(na * (nb - 1) + 1, (nb - 2) * na + i, (nb - 2) * na + (i + 1) % na) for i in range(na)]
    m = paint("#f5c542")
    parts = [made("s", vs, fs, m)]
    parts += [tube([(.36, 0, .80), (.56, -.03, .74), (.72, -.08, .82), (.80, -.11, .97)], [.085, .068, .060, .066], m), ball((.81, -.115, 1.01), .088, m),
              tube([(-.36, 0, .80), (-.55, -.05, .68), (-.54, -.18, .56), (-.42, -.27, .56)], [.085, .068, .060, .066], m), ball((-.40, -.28, .565), .085, m)]
    for s in (-1, 1):
        parts += [tube([(s * .24, 0, .56), (s * .29, 0, .36), (s * .31, -.01, .15)], [.16, .125, .088], m), ball((s * .325, -.06, .088), .118, m, (.98, 1.35, .74))]
    one = fuse(parts, m, .009, 40)
    nt = m.node_tree
    b = nt.nodes["Principled BSDF"]
    b.inputs["Roughness"].default_value, b.inputs["Subsurface Weight"].default_value, b.inputs["Subsurface Scale"].default_value = .55, .25, .08
    c, g, r = nt.nodes.new("ShaderNodeTexCoord"), nt.nodes.new("ShaderNodeVectorMath"), nt.nodes.new("ShaderNodeValToRGB")
    g.operation = "DISTANCE"
    g.inputs[1].default_value = (0, -.1, .86)
    nt.links.new(c.outputs["Object"], g.inputs[0])
    nt.links.new(g.outputs["Value"], r.inputs["Fac"])
    e = r.color_ramp.elements
    e[0].position, e[0].color, e[1].position, e[1].color = .15, lin("#ffd95c"), .72, lin("#f39a2a")
    nt.links.new(r.outputs[0], b.inputs["Base Color"])
    b.inputs["Sheen Weight"].default_value, b.inputs["Sheen Roughness"].default_value, b.inputs["Roughness"].default_value = .55, .4, .8
    _relief(m, _noise(m, 85, 8), .55, .006)
    _relief(m, _noise(m, 6, 3), .12, .02)
    _over(m, _range(m, _noise(m, 85, 8), .35, .65, .20, 0), "#c97a1c")
    ink = paint("#4a2b18", .25, coat=.6)
    bpy.context.view_layer.update()
    dg = bpy.context.evaluated_depsgraph_get()
    ev = one.evaluated_get(dg)

    def on(x, z, lift=.004):
        hit, p, nrm, _ = ev.ray_cast(Vector((x, -3, z)), Vector((0, 1, 0)))
        return p + nrm * lift if hit else Vector((x, -.2, z))
    for s in (-1, 1):
        tube([on(s * .15 + .055 * math.cos(q), .90 + .055 * math.sin(q)) for q in [math.pi * i / 8 for i in range(9)]], [.006, .012, .013, .012, .006], ink, n=40, segs=12)
        n_, vs2 = 40, [on(s * .255, .815, .003)]
        for q in range(n_):
            vs2.append(on(s * .255 + .050 * math.cos(TAU * q / n_), .815 + .030 * math.sin(TAU * q / n_), .003))
        made("blush", vs2, [(0, 1 + q, 1 + (q + 1) % n_) for q in range(n_)], paint("#f08a5c", .7))
    tube([on(.062 * math.cos(q), .835 + .055 * math.sin(q)) for q in [math.pi + math.pi * i / 8 for i in range(9)]], [.006, .011, .012, .011, .006], ink, n=40, segs=12)
    return one


def leaf(m, long=.22, wide=.10, seed=0, curl=.5, at=(0, 0, 0), rot=(0, 0, 0)):
    """A lettuce leaf: a pale rib, a ruffled edge, cupped."""
    n, k, vs = 90, 48, []
    for i in range(n + 1):
        t = i / n
        w = wide * math.sin(math.pi * min(1, t * .93 + .07)) ** .7 * (1 + .05 * math.sin(t * 22 + seed))
        for j in range(k + 1):
            s = 2 * j / k - 1
            ruff = .013 * abs(s) ** 2.2 * math.sin(t * 24 + seed * 3 + s * 2) + .007 * abs(s) ** 4 * math.sin(t * 47 + seed) + .008 * noise.noise((t * 7, s * 4, seed))
            vs.append((t * long, s * w, curl * long * (t * t * .8) + .45 * w * s * s + ruff + .012 * (1 - abs(s)) ** 8 * -1))

    def tint(p):
        i = math.exp(-(p.y / .006) ** 2)
        v = .5 + .5 * math.sin(p.x * 150 - abs(p.y) * 160)
        a, b, c = lin("#86bd4a"), lin("#4f9440"), lin("#dfeeb0")
        e = min(1, abs(p.y) / wide)
        q = [a[q_] * (1 - e) + b[q_] * e for q_ in range(3)]
        q = [x * (.92 + .10 * v) for x in q]
        return tuple(q[q_] * (1 - i * .8) + c[q_] * i * .8 for q_ in range(3)) + (1,)
    o = made("leaf", vs, [(i * (k + 1) + j, i * (k + 1) + j + 1, (i + 1) * (k + 1) + j + 1, (i + 1) * (k + 1) + j) for i in range(n) for j in range(k)], m, tint=tint, thick=.004)
    o.location, o.rotation_euler = at, rot
    return o


def salad(at=(0, 0, 0), size=1.0):
    """A plate of salad: a rimmed plate, ruffled leaves, small tomatoes with their stalks, cucumber slices."""
    was = lot()
    lathe([(0, .012), (.17, .012), (.185, 0), (.205, 0), (.215, .016), (.26, .036), (.33, .062), (.338, .068), (.330, .074), (.262, .050), (.215, .032), (.19, .026), (0, .024)], paint("#f7f3ea", .35, coat=.35), smooth_n=90)
    tube([(.318 * math.cos(TAU * i / 40), .318 * math.sin(TAU * i / 40), .0725) for i in range(41)], [.0035], paint("#6fa3bd", .4), n=160, segs=10, caps=False)
    m = paint("#76b445", .5, sss=.15, tint=True)
    m.node_tree.nodes["Principled BSDF"].inputs["Transmission Weight"].default_value = 0
    rnd = random.Random(4)
    for ring, (count, r, tilt, up, ln) in enumerate(((9, .035, .06, .035, .21), (8, .02, -.38, .055, .19), (6, .0, -.85, .070, .16))):
        for i in range(count):
            a = TAU * i / count + ring * .4 + rnd.uniform(-.15, .15)
            leaf(m, ln * rnd.uniform(.9, 1.1), .085, i + ring * 9, .35, (r * math.cos(a), r * math.sin(a), up), (rnd.uniform(-.3, .3), tilt, a))
    red, stalk = paint("#d63a2c", .28, coat=.5, sss=.1, vary=.12, scale=5), paint("#5b8f3c", .6)
    for x, y, z, r in ((-.12, -.13, .115, .052), (.09, -.15, .110, .050), (.16, .0, .135, .048), (-.03, -.03, .20, .050), (-.17, .04, .13, .047)):
        ball((x, y, z), r, red, (1, 1, .92))
        for q in range(5):
            a = TAU * q / 5 + x * 9
            tube([(x, y, z + r * .90), (x + .5 * r * math.cos(a), y + .5 * r * math.sin(a), z + r * .93), (x + .95 * r * math.cos(a), y + .95 * r * math.sin(a), z + r * .72)], [.006, .006, .001], stalk, n=14, segs=10, flat=.4)
        tube([(x, y, z + r * .85), (x + .006, y, z + r * 1.25)], [.004, .005], stalk, n=6, segs=10)
    rind, flesh, seed = paint("#3f7d3a", .45), paint("#dcedb4", .5, sss=.2), paint("#f3f1cf", .5)
    for x, y, z, rx, ry in ((.02, -.20, .10, .85, .1), (-.06, -.20, .085, .75, -.25), (.20, -.09, .10, .6, .75)):
        w = lot()
        lathe([(0, 0), (.050, 0), (.054, .004), (.054, .010), (.050, .014), (0, .014)], rind, segs=64)
        lathe([(0, -.001), (.0485, -.001), (.0485, .015), (0, .015)], flesh, segs=64)
        for q in range(9):
            ball((.026 * math.cos(TAU * q / 9), .026 * math.sin(TAU * q / 9), .015), .006, seed, (1.5, .7, .35), (0, 0, TAU * q / 9))
        group(since(w), (x, y, z), (rx, 0, ry))
    return group(since(was), at, (0, 0, 0), size)


def drape(half, m, top, drop=.62, grid=130):
    """A tablecloth let fall over the table: Blender's cloth works out the folds."""
    s = bpy.context.scene
    x, y = half
    nx, ny = grid, int(grid * (y + drop) / (x + drop))
    X, Y = x + drop, y + drop
    vs = [(X * (2 * i / nx - 1), Y * (2 * j / ny - 1), top + .02) for j in range(ny + 1) for i in range(nx + 1)]
    fs = [(j * (nx + 1) + i, j * (nx + 1) + i + 1, (j + 1) * (nx + 1) + i + 1, (j + 1) * (nx + 1) + i) for j in range(ny) for i in range(nx)]
    o = made("cloth", vs, fs, m)
    uv = o.data.uv_layers.new(name="flat")
    for l in o.data.loops:
        uv.data[l.index].uv = o.data.vertices[l.vertex_index].co.xy
    k = o.modifiers.new("c", "CLOTH")
    k.settings.quality, k.settings.mass, k.settings.bending_stiffness = 6, .35, .25
    k.settings.tension_stiffness = k.settings.compression_stiffness = 18
    k.settings.air_damping = 2.5
    k.collision_settings.distance_min, k.collision_settings.use_self_collision = .006, False
    k.point_cache.frame_start, k.point_cache.frame_end = 1, 70
    s.frame_start, s.frame_end = 1, 70
    for f in range(1, 71):
        s.frame_set(f)
    d = bpy.data.meshes.new_from_object(o.evaluated_get(bpy.context.evaluated_depsgraph_get()))
    bpy.data.objects.remove(o)
    o = bpy.data.objects.new("cloth", d)
    bpy.context.collection.objects.link(o)
    d.polygons.foreach_set("use_smooth", [True] * len(d.polygons))
    for a, v in (("s", 1),):
        q = o.modifiers.new(a, "SMOOTH")
        q.iterations, q.factor = 3, .5
        q = o.modifiers.new("t", "SOLIDIFY")
        q.thickness = .007
        q = o.modifiers.new("u", "SUBSURF")
        q.levels = q.render_levels = 1
    return o


def linen(X, Y, col="#f4eee0", band="#d9705f"):
    """Woven cloth with a stripe near its hem."""
    m = paint(col, .92)
    nt = m.node_tree
    N, L = nt.nodes.new, nt.links.new
    b = nt.nodes["Principled BSDF"]
    uv, sep = N("ShaderNodeUVMap"), N("ShaderNodeSeparateXYZ")
    uv.uv_map = "flat"
    L(uv.outputs[0], sep.inputs[0])

    def math_(op, a, v):
        q = N("ShaderNodeMath")
        q.operation = op
        L(a, q.inputs[0])
        if isinstance(v, (int, float)):
            q.inputs[1].default_value = v
        else:
            L(v, q.inputs[1])
        return q.outputs[0]
    far = math_("MAXIMUM", math_("SUBTRACT", math_("ABSOLUTE", sep.outputs[0], 0), X), math_("SUBTRACT", math_("ABSOLUTE", sep.outputs[1], 0), Y))
    on = None
    for mid, w in ((-.085, .024), (-.135, .006), (-.035, .006)):
        q = math_("LESS_THAN", math_("ABSOLUTE", math_("SUBTRACT", far, mid), 0), w)
        on = q if on is None else math_("MAXIMUM", on, q)
    mx = N("ShaderNodeMix")
    mx.data_type = "RGBA"
    L(on, mx.inputs["Factor"])
    mx.inputs["A"].default_value, mx.inputs["B"].default_value = lin(col), lin(band)
    L(mx.outputs["Result"], b.inputs["Base Color"])
    b.inputs["Sheen Weight"].default_value = .25
    t = None
    for d in ("X", "Y"):
        w = N("ShaderNodeTexWave")
        w.bands_direction = d
        w.inputs["Scale"].default_value, w.inputs["Distortion"].default_value, w.inputs["Detail Scale"].default_value = 38, .8, 2.5
        L(uv.outputs[0], w.inputs["Vector"])
        t = w.outputs["Fac"] if t is None else math_("MULTIPLY", t, w.outputs["Fac"])
    _relief(m, t, .55, .006)
    _over(m, _range(m, t, .0, .25, .16, 0), "#8d7a62")
    _relief(m, _noise(m, 4.5, 5), .35, .03)
    return m


def leg(at, tall, m):
    lathe([(0, 0), (.030, 0), (.036, .02), (.030, .05), (.040, .09), (.050, .15), (.052, .22), (.040, .32), (.030, .40), (.034, .43), (.046, .45), (.034, .47), (.034, .50), (.050, .52), (.052, .54), (.052, tall)], m, at, smooth_n=0, segs=64, sub=2)


def table(x=.95, y=.55, tall=.86, drop=.42):
    was = lot()
    m = wood("#b87a48", "#8a5630")
    top = box((0, 0, tall), (x, y, .028), m, .022)
    bpy.context.view_layer.objects.active = top
    k = top.modifiers.new("hit", "COLLISION")
    top.collision.thickness_outer, top.collision.cloth_friction = .008, 25
    for sx in (-1, 1):
        for sy in (-1, 1):
            leg((sx * (x - .13), sy * (y - .12), 0), tall, wood("#b87a48", "#8a5630", "Z"))
        box((sx * (x - .13), 0, tall - .09), (.018, y - .14, .05), m, .008)
    for sy in (-1, 1):
        box((0, sy * (y - .12), tall - .09), (x - .15, .018, .05), m, .008)
    drape((x, y), linen(x + drop, y + drop), tall + .03, drop)
    return group(since(was))


def button(at, col, m_ring):
    was = lot()
    lathe([(.0, 0), (.262, 0), (.275, .010), (.275, .030), (.262, .042), (.235, .046), (.222, .040), (.218, .010), (.0, .008)], m_ring, segs=160, bevel=.004, seg=3, angle=25)
    cap = paint(col, .28, coat=.6, sss=.06, vary=.05, scale=6)
    _relief(cap, _noise(cap, 130, 2), .05, .002)
    lathe([(0, .01), (.206, .01), (.206, .085), (.203, .112), (.190, .136), (.160, .156), (.110, .170), (.055, .177), (0, .179)], cap, segs=160, sub=1)
    return group(since(was), at)


def console():
    """A control desk: a sloping top on a rounded body, two big push buttons in steel rings, lamps, a dial, vents, screws."""
    was = lot()
    side = [(-.50, .0), (-.50, .30), (-.56, .42), (.42, .84), (.50, .84), (.50, .0)]   # y, z
    w, q = 1.12, len(side)
    vs = [(-w, y, z) for y, z in side] + [(w, y, z) for y, z in side]
    fs = [tuple(range(q)), tuple(range(q, 2 * q))] + [(i, (i + 1) % q, q + (i + 1) % q, q + i) for i in range(q)]
    made("body", vs, fs, enamel("#7f90a8"), bevel=.055, seg=8, angle=12)
    a = math.atan2(.42, .98)
    t = lot()
    # everything here lies on the sloping top
    box((0, 0, .0), (1.03, .45, .014), enamel("#b9c4d2"), .012)
    steel, dark = brushed(), paint("#2f3947", .6)
    for x, c in ((-.50, "#d9392f"), (.50, "#2f73d6")):
        lathe([(0, 0), (.33, 0), (.335, .003), (.330, .006), (0, .006)], paint("#f0c63c" if False else "#e9edf3", .5), (x, -.06, .013), segs=128)
        button((x, -.06, .018), c, steel)
        box((x, .335, .018), (.23, .055, .007), paint("#fbfaf4", .6), .006)
    for x in (-.985, .985):
        for y in (-.40, .40):
            lathe([(0, 0), (.022, 0), (.022, .005), (.017, .010), (0, .011)], steel, (x, y, .013), segs=40, smooth_n=20)
            box((x, y, .0245), (.013, .0025, .0012), dark, .001, (0, 0, x + y))
    for i, c in enumerate(("#59c27a", "#f2c14b", "#e8685a")):
        y = .10 - .13 * i
        lathe([(0, 0), (.036, 0), (.038, .006), (.034, .012), (.028, .012), (0, .010)], steel, (0, y, .013), segs=48)
        ball((0, y, .022), .026, paint(c, .25, coat=.5, glow=.35), (1, 1, .8))
    group(since(t), (0, -.07, .635), (a, 0, 0))
    for i in range(6):
        box((-.72 + .0 * i, -.505, .08 + .032 * i), (.20, .012, .008), dark, .007)
    lathe([(0, 0), (.095, 0), (.10, .012), (.092, .024), (.082, .020), (0, .018)], steel, (.70, -.50, .165), segs=80, rot=(math.pi / 2, 0, 0))
    lathe([(0, .0185), (.082, .0185)], paint("#fbfaf4", .5), (.70, -.50, .165), segs=80, rot=(math.pi / 2, 0, 0))
    for i in range(9):
        q = math.radians(215 - 31 * i)
        box((.70 + .066 * math.cos(q), -.5195, .165 + .066 * math.sin(q)), (.008, .001, .0018), dark, .0005, (0, -q, 0))
    tube([(.70, -.521, .165), (.70 + .052, -.521, .165 + .032)], [.005, .002], paint("#d9392f", .5), n=8, segs=10)
    ball((.70, -.521, .165), .009, dark)
    tube([(1.10, .30, .10), (1.22, .28, .06), (1.34, .10, .024), (1.52, .16, .022), (1.75, .5, .022)], [.022], paint("#3a4453", .7), n=60)
    return group(since(was))


def stand():
    """The park table: planks on folding steel legs, with a blank paper sign pinned to its front."""
    was = lot()
    for i in range(5):
        box((0, -.32 + .16 * i, .80), (1.10, .076, .022), wood("#d9a368", "#b27843"), .010)
    for x in (-.80, .80):
        box((x, 0, .765), (.03, .36, .016), wood("#b98250", "#8f5f36", "Y"), .006)
    m = paint("#8b96a3", .35, metal=.8)
    for x in (-.86, .86):
        for s in (-1, 1):
            tube([(x + s * .02, -s * .30, .755), (x + s * .02, 0, .39), (x + s * .02, s * .34, .015)], [.016], m, n=20)
        tube([(x - .035, 0, .39), (x + .035, 0, .39)], [.012], m, n=6)
        for s in (-1, 1):
            ball((x + s * .02, s * .34, .018), .026, paint("#3b424c", .8), (1, 1, .8))
    n, k, vs = 60, 40, []
    for j in range(k + 1):
        for i in range(n + 1):
            u, v = 2 * i / n - 1, j / k
            vs.append((u * .76, -.418 - .018 * v ** 2 - .035 * max(0, abs(u) - .6) ** 2 * v * 6 + .008 * math.sin(u * 5 + 1) * v, .80 - .54 * v))
    made("sign", vs, [(j * (n + 1) + i, j * (n + 1) + i + 1, (j + 1) * (n + 1) + i + 1, (j + 1) * (n + 1) + i) for j in range(k) for i in range(n)], paint("#fbf8ef", .9), thick=.005)
    tape = paint("#e3d3a1", .7)
    for x, r in ((-.70, .5), (.70, -.45), (0, .06)):
        box((x, -.4235, .785), (.065, .002, .022), tape, .001, (0, r, 0))
    mug("#4f93c9", True, (.72, -.12, .822), .72, -.5)
    return group(since(was))


VIEWS = {  # where the camera stands, what it looks at, lens
    "boat": ((-2.5, -4.9, 2.5), (-.08, -.05, .36), 58), "mug": ((-.35, -1.75, .95), (.045, 0, .30), 78), "star": ((-.7, -4.2, 1.25), (.03, 0, .74), 72),
    "salad": ((-.1, -1.25, .82), (0, -.01, .09), 58), "table": ((-1.1, -3.7, 2.0), (0, 0, .55), 54), "console": ((-1.1, -4.2, 2.35), (.03, -.02, .46), 58),
    "stand": ((-1.2, -4.2, 1.75), (0, 0, .56), 58)}

if __name__ == "__main__":
    s = fresh()
    name = sys.argv[1]
    studio()
    globals()[name]()
    if name == "table":
        salad((0, -.12, .905), .8)
    camera(*VIEWS[name])
    s.render.filepath = sys.argv[2]
    bpy.ops.render.render(write_still=True)
