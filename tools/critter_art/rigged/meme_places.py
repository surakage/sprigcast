"""places.py <place> <out.png>: the backgrounds of Critter Memes' scenes, modelled like the props (props.py). The
critters stand near y = 0; the camera is at y = -6 or so, and things further back go soft, as a lens would show them."""
from meme_props import *
from meme_props import _link, _noise, _range, _over, _relief


def sun(col, power, at=(-3, -4, 5), soft=.12):
    d = bpy.data.lights.new("sun", "SUN")
    d.energy, d.color, d.angle = power, col, soft
    o = bpy.data.objects.new("sun", d)
    bpy.context.collection.objects.link(o)
    o.rotation_euler = (-Vector(at)).to_track_quat("-Z", "Y").to_euler()


def sky(low, high, power=1.0, turn=.0):
    """The sky from its pale edge up to its deep top; it also lights the place."""
    nt = bpy.context.scene.world.node_tree
    N, L = nt.nodes.new, nt.links.new
    c, s, r, b = N("ShaderNodeTexCoord"), N("ShaderNodeSeparateXYZ"), N("ShaderNodeValToRGB"), nt.nodes["Background"]
    L(c.outputs["Generated"], s.inputs[0])
    L(s.outputs[2], r.inputs["Fac"])
    e = r.color_ramp.elements
    e[0].position, e[0].color, e[1].position, e[1].color = .0, lin(low), .42, lin(high)
    L(r.outputs[0], b.inputs[0])
    b.inputs[1].default_value = power


def copy(o, at, rot=(0, 0, 0), size=1.0):
    q = o.copy()
    bpy.context.collection.objects.link(q)
    q.location, q.rotation_euler, q.scale = at, rot, (size,) * 3 if isinstance(size, (int, float)) else size
    return q


def lumpy(r, m, seed, rough=.22, fine=2.2, det=5):
    """A rounded cloud or rock shape."""
    bm = bmesh.new()
    bmesh.ops.create_icosphere(bm, subdivisions=det, radius=1)
    for v in bm.verts:
        p = v.co.normalized()
        q = p * fine + Vector((seed * 7.1, seed * 3.3, 0))
        v.co = p * r * (1 + rough * (1 - 2 * abs(noise.noise(q))) + rough * .4 * (1 - 2 * abs(noise.noise(q * 2.3))) - rough * .8)
    d = bpy.data.meshes.new("lump")
    bm.to_mesh(d)
    d.materials.append(m)
    d.polygons.foreach_set("use_smooth", [True] * len(d.polygons))
    o = bpy.data.objects.new("lump", d)
    bpy.context.collection.objects.link(o)
    return o


def one(objs):
    """These as one object, so that it can be copied."""
    bpy.context.view_layer.update()
    dg = bpy.context.evaluated_depsgraph_get()
    mats, bm = [], bmesh.new()
    for o in objs:
        d = bpy.data.meshes.new_from_object(o.evaluated_get(dg))
        d.transform(o.matrix_world)
        n0 = len(bm.faces)
        bm.from_mesh(d)
        bm.faces.ensure_lookup_table()
        k = []
        for m in (d.materials[:] or [None]):
            if m not in mats:
                mats.append(m)
            k.append(mats.index(m))
        for f in bm.faces[n0:]:
            f.material_index = k[min(f.material_index, len(k) - 1)]
    for o in objs:
        bpy.data.objects.remove(o)
    d = bpy.data.meshes.new("one")
    bm.to_mesh(d)
    for m in mats:
        d.materials.append(m)
    o = bpy.data.objects.new("one", d)
    bpy.context.collection.objects.link(o)
    return o


def weave(m):
    _relief(m, _noise(m, 240, 3, (1, 1, .25)), .6, .004)
    _over(m, _range(m, _noise(m, 240, 3, (1, 1, .25)), .35, .65, .25, 0), "#6e2f26")
    return m


# ---------- plants
def tree(seed=1, tall=2.6, leaf_="#a3cc6a", dark="#6fa650"):
    """A trunk that splits into boughs, and a crown of thousands of real leaves in clumps."""
    rnd = random.Random(seed)
    was = lot()
    bark = paint("#80603f", .95, bump=.9, scale=26, vary=.25)
    tube([(0, 0, -.1), (.03, 0, tall * .16), (-.03, .02, tall * .36), (.02, 0, tall * .55)], [.24, .15, .125, .09], bark, n=40, segs=28)
    for i in range(6):
        a = TAU * i / 6
        tube([(0, 0, .16), (.20 * math.cos(a), .20 * math.sin(a), .03), (.36 * math.cos(a), .36 * math.sin(a), -.05)], [.09, .06, .02], bark, n=14, segs=12)
    clumps = []
    for i in range(9):
        a, up = TAU * i / 9 * 2 + rnd.uniform(-.3, .3), rnd.uniform(.62, .98)
        out = (.85 - abs(up - .72) * 1.6) * tall * .34
        c = Vector((out * math.cos(a), out * math.sin(a), tall * up))
        clumps.append((c, tall * rnd.uniform(.17, .23)))
        tube([(0, 0, tall * rnd.uniform(.34, .5)), (c.x * .5, c.y * .5, c.z - tall * .16), tuple(c)], [.065, .045, .015], bark, n=20, segs=12)
    clumps.append((Vector((0, 0, tall * .86)), tall * .26))
    vs, fs, shade = [], [], []
    lo, hi = lin(dark), lin(leaf_)
    for c, r in clumps:
        for _ in range(1500):
            d = Vector((rnd.gauss(0, 1), rnd.gauss(0, 1), rnd.gauss(0, 1))).normalized()
            p = c + Vector((d.x, d.y, d.z * .8)) * r * (rnd.random() ** .22) * (1 + .22 * noise.noise(d * 2.4 + c * 3))
            x = (d + Vector((rnd.uniform(-.8, .8), rnd.uniform(-.8, .8), rnd.uniform(-.7, .3)))).normalized()
            y = x.cross(Vector((rnd.uniform(-1, 1), rnd.uniform(-1, 1), 1.4))).normalized()
            z = x.cross(y)
            q, k = len(vs), rnd.uniform(.042, .066) * tall / 2.6
            vs += [p - x * k, p - x * k * .2 + y * k * .55 + z * k * .18, p + x * k * .55 + y * k * .36 + z * k * .12, p + x * k * 1.2 - z * k * .2, p + x * k * .55 - y * k * .36 + z * k * .12, p - x * k * .2 - y * k * .55 + z * k * .18, p + x * k * .15]
            fs += [(q, q + 1, q + 6), (q + 1, q + 2, q + 6), (q + 2, q + 3, q + 6), (q + 3, q + 4, q + 6), (q + 4, q + 5, q + 6), (q + 5, q, q + 6)]
            t = min(1, max(0, .45 + .4 * d.z + rnd.uniform(-.25, .25)))
            shade += [tuple(lo[i] * (1 - t) + hi[i] * t for i in range(3)) + (1,)] * 7
    d = bpy.data.meshes.new("leaves")
    d.from_pydata([tuple(v) for v in vs], [], fs)
    a = d.color_attributes.new("tint", "FLOAT_COLOR", "POINT")
    a.data.foreach_set("color", [c for s_ in shade for c in s_])
    m = paint(leaf_, .55, tint=True)
    nt = m.node_tree
    tr, ad, vc = nt.nodes.new("ShaderNodeBsdfTranslucent"), nt.nodes.new("ShaderNodeMixShader"), nt.nodes.new("ShaderNodeVertexColor")
    vc.layer_name, ad.inputs[0].default_value = "tint", .42
    nt.links.new(vc.outputs[0], tr.inputs[0])
    nt.links.new(nt.nodes["Principled BSDF"].outputs[0], ad.inputs[1])
    nt.links.new(tr.outputs[0], ad.inputs[2])
    nt.links.new(ad.outputs[0], nt.nodes["Material Output"].inputs[0])
    d.materials.append(m)
    d.polygons.foreach_set("use_smooth", [True] * len(d.polygons))
    o = bpy.data.objects.new("leaves", d)
    bpy.context.collection.objects.link(o)
    return one(since(was))


def grass(x, y, count, near=lambda p: True, tall=.075, col=("#a9cd68", "#76a84a"), seed=3):
    """Blades, thick enough to read as a lawn."""
    rnd = random.Random(seed)
    vs, fs, shade = [], [], []
    a_, b_ = lin(col[0]), lin(col[1])
    while len(fs) < count * 2:
        p = Vector((rnd.uniform(*x), rnd.uniform(*y), 0))
        if not near(p):
            continue
        a, h, lean = rnd.uniform(0, TAU), tall * rnd.uniform(.6, 1.3), rnd.uniform(.2, .8)
        s, f = Vector((math.cos(a), math.sin(a), 0)) * tall * .085, Vector((-math.sin(a), math.cos(a), 0)) * h * lean
        q = len(vs)
        vs += [p - s, p + s, p + s * .8 + f * .35 + Vector((0, 0, h * .6)), p - s * .8 + f * .35 + Vector((0, 0, h * .6)), p + f + Vector((0, 0, h))]
        fs += [(q, q + 1, q + 2, q + 3), (q + 3, q + 2, q + 4)]
        t = rnd.random() * .6
        for k in (0, 0, .7, .7, 1):
            w = min(1, t + .4 * k)
            shade += [tuple(b_[i] * (1 - w) + a_[i] * w for i in range(3)) + (1,)]
    d = bpy.data.meshes.new("grass")
    d.from_pydata([tuple(v) for v in vs], [], fs)
    d.color_attributes.new("tint", "FLOAT_COLOR", "POINT").data.foreach_set("color", [c for s_ in shade for c in s_])
    d.materials.append(paint(col[0], .7, tint=True))
    o = bpy.data.objects.new("grass", d)
    bpy.context.collection.objects.link(o)
    return o


def cloud(at, size, seed, col="#ffffff", glow=.5, flat=.55):
    """A heap of round billows on a flat base, joined into one skin."""
    m, rnd, parts = paint(col, 1, glow=glow, sss=.0), random.Random(seed), []
    for i in range(26):
        x = rnd.uniform(-1, 1)
        up = (1 - x * x) ** .8 * rnd.random()
        r = size * (.20 + .24 * (1 - abs(x)) * (1 - .5 * up)) * rnd.uniform(.8, 1.2)
        parts.append(ball((x * size * 1.7, rnd.uniform(-.35, .35) * size, up * size * flat + r * .4), r, m))
    o = fuse(parts, m, size * .035, 5)
    t = bpy.data.textures.new("puff", "CLOUDS")
    t.noise_scale, t.noise_depth = size * .34, 3
    k = o.modifiers.new("d", "DISPLACE")
    k.texture, k.strength, k.mid_level, k.texture_coords = t, size * .30, .5, "GLOBAL"
    k = o.modifiers.new("s2", "CORRECTIVE_SMOOTH")
    k.iterations, k.use_only_smooth = 3, True
    o.location = at
    return o


def ground(col, m=None, y=(-8, 40), x=16, up=lambda p: 0.0, n=120):
    vs = [Vector((x * (2 * i / n - 1), y[0] + (y[1] - y[0]) * j / n, 0)) for j in range(n + 1) for i in range(n + 1)]
    for v in vs:
        v.z = up(v)
    return made("ground", vs, [(j * (n + 1) + i, j * (n + 1) + i + 1, (j + 1) * (n + 1) + i + 1, (j + 1) * (n + 1) + i) for j in range(n) for i in range(n)], m or paint(col, .95, bump=.4, scale=30, vary=.12))


def bench(at, rot=0):
    was = lot()
    iron = paint("#39424a", .5, metal=.6)
    for i in range(4):
        box((0, -.18 + .11 * i, .44), (.75, .045, .018), wood(), .010)
    for i in range(3):
        box((0, .24 + .035 * i, .58 + .12 * i), (.75, .014, .046), wood(), .010, (-.28, 0, 0))
    for s in (-1, 1):
        tube([(s * .62, -.24, 0), (s * .62, -.20, .25), (s * .62, -.21, .42), (s * .62, .10, .42), (s * .62, .22, .46), (s * .62, .34, .92)], [.022], iron, n=40)
        tube([(s * .62, .28, 0), (s * .62, .20, .25), (s * .62, .16, .42)], [.022], iron, n=20)
        tube([(s * .62, -.21, .42), (s * .62, -.26, .58), (s * .62, -.10, .66), (s * .62, .26, .64)], [.018], iron, n=30)
    return group(since(was), at, (0, 0, rot))


# ---------- the places
def park():
    sky("#e6f5fa", "#7cc3f0", 1.0)
    sun((1, .92, .76), 3.0)
    way = lambda p: p.x - (1.1 + .9 * math.sin(p.y * .32 - .6) + p.y * .10)
    hill = lambda p: .5 * max(0, p.y - 6) * .10 + .12 * noise.noise(Vector((p.x * .3, p.y * .3, 0)))
    ground("#8dba5a", up=lambda p: hill(p) - .02)
    # the path
    n, vs = 90, []
    for j in range(n + 1):
        y = -6 + 26 * j / n
        mid = 1.1 + .9 * math.sin(y * .32 - .6) + y * .10
        for i in range(9):
            x = mid + (i / 8 - .5) * 1.5
            vs.append((x, y, hill(Vector((x, y, 0))) + .012 - .03 * (abs(i / 4 - 1) ** 6)))
    made("path", vs, [(j * 9 + i, j * 9 + i + 1, (j + 1) * 9 + i + 1, (j + 1) * 9 + i) for j in range(n) for i in range(8)], paint("#d9c096", .95, bump=.6, scale=60, vary=.10))
    g = grass((-4.5, 4.5), (-1.5, 6), 90000, lambda p: abs(way(p)) > .74)
    for v in g.data.vertices:
        v.co.z += hill(v.co) - .02
    a, b = tree(1), tree(5, leaf_="#bcd676", dark="#86b358")
    a.location, b.location = (-2.4, 5.2, .0), (3.4, 6.4, 0)
    b.scale = (1.15,) * 3
    for i, (x, y, k) in enumerate(((-4.4, 8.5, 1.25), (-1.3, 10.5, 1.2), (1.2, 12, 1.3), (5.2, 9.5, 1.3), (-6.6, 11, 1.5), (3.2, 13, 1.5), (7.2, 13, 1.6), (-3.2, 14, 1.6), (0, 15.5, 1.6), (-8.5, 14, 1.7), (9.5, 15, 1.7))):
        copy((a, b)[i % 2], (x, y, hill(Vector((x, y, 0))) - .05), (0, 0, i * 1.7), k)
    bench((-1.15, 3.9, .02), -.12)
    was = lot()
    iron = paint("#2f3f3a", .45, metal=.5)
    lathe([(0, 0), (.13, 0), (.14, .04), (.10, .08), (.06, .13), (.045, .30), (.036, .6), (.030, 1.9), (.040, 1.95), (.055, 2.0), (.09, 2.03), (.095, 2.06), (0, 2.06)], iron, sub=1, segs=48)
    lathe([(0, 2.06), (.085, 2.06), (.13, 2.16), (.135, 2.26), (.11, 2.36), (0, 2.38)], paint("#fff1c9", .4, glow=.35), smooth_n=40)
    lathe([(0, 2.36), (.16, 2.36), (.15, 2.39), (.08, 2.46), (.02, 2.50), (.018, 2.55), (0, 2.56)], iron, sub=1, segs=48)
    group(since(was), (2.35, 4.4, 0))
    cloud((-4.2, 26, 7.9), 1.5, 2)
    cloud((3.0, 30, 9.2), 1.6, 14)


def room():
    """A small dining room: papered wall over panels, a sash window with curtains, a lamp, a sideboard with a plant."""
    sky("#e8f4f7", "#8ec5e6", .8)
    W, Y = 5, 2.6
    boards = [wood("#b77d4e", "#8c5a34", "Y"), wood("#bf8555", "#94613a", "Y")]
    for i in range(46):
        x = -W + .23 * i
        for j in range(4):
            box((x, -4.6 + 2.6 * j + (i * 1.1) % 2.3, -.02), (.113, 1.297, .02), boards[(i + j) % 2], .005, seg=2)
    wx, wz, ww, wh = -1.05, 1.62, .62, .74   # the window
    m = paint("#e9c49a", .92, bump=.5, scale=55, vary=.05)
    for a, b, c, d in ((-W, wx - ww, 0, 4), (wx + ww, W, 0, 4), (wx - ww, wx + ww, 0, wz - wh), (wx - ww, wx + ww, wz + wh, 4)):
        box(((a + b) / 2, Y + .08, (c + d) / 2), ((b - a) / 2, .08, (d - c) / 2), m, .0005, seg=1)
    box((0, 0, -.09), (W, 8, .04), paint("#4a2f1c", .9), .001)
    white = paint("#f6efe0", .5)
    # panels, rail and skirting
    for a, b in ((-W, W),):
        box((0, Y - .012, .40), (W, .014, .40), white, .003)
        box((0, Y - .045, .82), (W, .045, .022), white, .014)
        box((0, Y - .035, .075), (W, .022, .075), white, .014)
    for i in range(12):
        x = -W + .45 + .84 * i
        for dx, dz, hx, hz in ((0, .24, .32, .016), (0, -.24, .32, .016), (-.305, 0, .016, .24), (.305, 0, .016, .24)):
            box((x + dx, Y - .034, .45 + dz), (hx, .012, hz), white, .008)
    # window: frame, two sashes, glazing bars, sill
    for x in (-1, 1):
        box((wx + x * (ww + .03), Y - .03, wz), (.05, .05, wh + .08), white, .012)
    box((wx, Y - .03, wz + wh + .04), (ww + .10, .055, .055), white, .014)
    box((wx, Y - .08, wz - wh - .02), (ww + .14, .13, .024), white, .016)
    for lo, y in ((wz - wh / 2, Y + .03), (wz + wh / 2, Y + .07)):
        for x in (-1, 1):
            box((wx + x * (ww - .03), y, lo), (.03, .018, wh / 2), white, .008)
        for z in (-1, 1):
            box((wx, y, lo + z * (wh / 2 - .025)), (ww, .018, .028), white, .008)
        for x in (-.2, .2):
            box((wx + x, y, lo), (.011, .012, wh / 2), white, .004)
    # curtains in deep folds, held back
    for s in (-1, 1):
        n, k, vs = 200, 60, []
        for j in range(k + 1):
            v = j / k
            tie = math.exp(-((v - .62) / .16) ** 2)
            for i in range(n + 1):
                u = i / n
                wide = .42 * (1 - .52 * tie) * (1 - .15 * v)
                fold = math.sin(u * TAU * 6 + .8 * v) * (.034 - .012 * tie) + .010 * math.sin(u * TAU * 13 + 2 * v)
                vs.append((wx + s * (ww + .20 - u * wide), Y - .15 - fold, wz + wh + .20 - v * 1.86))
        made("curtain", vs, [(j * (n + 1) + i, j * (n + 1) + i + 1, (j + 1) * (n + 1) + i + 1, (j + 1) * (n + 1) + i) for j in range(k) for i in range(n)], weave(paint("#c9705c", .9, sss=.05)), thick=.006)
        tube([(wx + s * (ww + .24), Y - .10, wz + wh + .20 - 1.12), (wx + s * (ww + .12), Y - .215, wz + wh + .20 - 1.17), (wx + s * (ww - .02), Y - .15, wz + wh + .20 - 1.14)], [.022], paint("#e8c27c", .7), n=30, flat=.5)
    tube([(wx - ww - .32, Y - .15, wz + wh + .215), (wx + ww + .32, Y - .15, wz + wh + .215)], [.016], wood("#8a5a36", "#6b4427"), n=10)
    for s in (-1, 1):
        ball((wx + s * (ww + .34), Y - .15, wz + wh + .215), .034, wood("#8a5a36", "#6b4427"))
    # outside
    t = tree(3)
    t.location = (wx - .9, Y + 3.2, -.5)
    copy(t, (wx + 1.0, Y + 4.4, -.7), (0, 0, 2), 1.1)
    ground("#9ac765", y=(Y + .4, 30), up=lambda p: -.3)
    # a picture on the wall, with a mount and a small landscape
    px, pz = .62, 1.72
    for dx, dz, hx, hz in ((0, .25, .23, .028), (0, -.25, .23, .028), (-.205, 0, .028, .27), (.205, 0, .028, .27)):
        box((px + dx, Y - .025, pz + dz), (hx, .022, hz), wood("#a86e42", "#7d4e2d", "X" if hx > hz else "Z"), .012)
    box((px, Y - .008, pz), (.19, .006, .235), paint("#fbf7ec", .8), .001)
    box((px, Y - .016, pz + .01), (.13, .003, .165), paint("#a9d3dc", .8), .001)
    lathe([(0, 0), (.030, 0), (.030, .002), (0, .002)], paint("#f2c65a", .7), (px + .05, Y - .020, pz + .10), rot=(math.pi / 2, 0, 0))
    for k, (c, h) in enumerate((("#7fae72", .0), ("#5d9560", -.05))):
        vs = [(px - .13 + .26 * i / 40, Y - .0195 - .001 * k, pz - .155) for i in range(41)] + [(px - .13 + .26 * i / 40, Y - .0195 - .001 * k, pz + h + .03 * math.sin(i * .16 + k * 2)) for i in range(41)]
        made("hill", vs, [(i, i + 1, 42 + i, 41 + i) for i in range(40)], paint(c, .8))
    # the lamp over the table
    lx, ly, lz = 1.05, .9, 2.28
    lathe([(.050, .30), (.060, .285), (.075, .25), (.13, .19), (.21, .10), (.255, .0), (.262, -.012), (.255, -.018), (.248, -.004), (.205, .094), (.125, .18), (.07, .24), (.045, .27)], paint("#d8705d", .4, coat=.2), (lx, ly, lz), smooth_n=80)
    lathe([(0, .30), (.052, .30), (.050, .33), (.022, .36), (.014, .40), (0, .40)], paint("#c9a25c", .35, metal=.8), (lx, ly, lz), sub=1)
    tube([(lx, ly, lz + .38), (lx, ly, 4)], [.007], paint("#4b3a30", .7), n=4)
    ball((lx, ly, lz + .04), .062, paint("#ffe9b8", .4, glow=3.0))
    q = bpy.data.lights.new("bulb", "POINT")
    q.energy, q.color, q.shadow_soft_size = 26, (1, .80, .52), .08
    qo = bpy.data.objects.new("bulb", q)
    qo.location = (lx, ly, lz - .06)
    bpy.context.collection.objects.link(qo)
    # a sideboard with a pot plant
    sx = 2.25
    w1 = wood("#a86e42", "#7d4e2d")
    box((sx, Y - .30, .50), (.62, .24, .36), w1, .015)
    box((sx, Y - .30, .875), (.67, .28, .022), w1, .014)
    for s in (-1, 1):
        box((sx + s * .30, Y - .545, .50), (.27, .012, .31), wood("#b57a4b", "#8a5834", "Z"), .008)
        ball((sx + s * .07, Y - .575, .52), .022, paint("#c9a25c", .35, metal=.8))
        for d in (-.18, .18):
            lathe([(0, 0), (.018, 0), (.032, .14), (0, .14)], w1, (sx + s * .54, Y - .30 + d, 0), segs=40)
    lathe([(0, 0), (.085, 0), (.095, .01), (.13, .17), (.145, .175), (.147, .205), (.135, .21), (.125, .19), (0, .18)], paint("#6f9fb0", .5), (sx + .1, Y - .32, .897), segs=80, bevel=.004)
    g = paint("#4f8f45", .5, sss=.1, tint=True)
    for i in range(16):
        leaf(g, .30 + .05 * (i % 3), .065, i, -.35, (sx + .1, Y - .32, 1.09), (0, -1.25 + .07 * i, i * 2.4))
    light((wx - .3, Y - .2, 2.6), (.2, -1, .4), 1.1, 26, (.86, .94, 1))
    light((-2.6, -4.6, 3.6), (0, .5, .9), 3.2, 210, (1, .92, .80))
    light((3.5, -3.0, 2.2), (0, 1, 1), 3.0, 50, (1, .85, .75))


def control():
    """A control room: racks of machines with their own lamps, dials, screens, vents and cables, in blue night light."""
    sky("#1b2a42", "#0f1a2c", .5)
    box((0, 3.2, 2), (6, .1, 2.6), paint("#34486a", .8), .01)
    ground("#26344b", paint("#2b3b54", .3, coat=.2), y=(-7, 4), x=7, n=2)
    for i in range(9):
        box((-4.8 + 1.2 * i, 3.08, 2), (.02, .03, 2.6), paint("#40567c", .6), .01)
    body, face, dark, steel = enamel("#3e5170"), enamel("#506788"), paint("#1b2636", .6), brushed("#b7c3d2")
    lamps = [paint(c, .3, glow=g) for c, g in (("#53d08a", 2.2), ("#f4bb45", 2.2), ("#ef6456", 2.2), ("#5bb6ef", 2.0), ("#2b3a50", 0))]
    rnd = random.Random(8)
    for r in range(6):
        cx, wide, tall = -3.25 + 1.3 * r, .56, 2.75 - .25 * (r % 2)
        box((cx, 2.55, tall / 2), (wide, .40, tall / 2), body, .035)
        z = tall - .16
        kind = r
        while z > .35:
            h = rnd.choice((.13, .16, .20))
            y = 2.55 - .40 - .012
            box((cx, y, z - h), (wide - .06, .022, h - .012), face, .012)
            for s in (-1, 1):
                for t in (-1, 1):
                    ball((cx + s * (wide - .095), y - .022, z - h + t * (h - .035)), .010, steel, (1, .6, 1))
            f = y - .024
            k = kind % 5
            if k == 0:   # rows of lamps
                for a in range(8):
                    for b in range(2 if h < .19 else 3):
                        x, zz = cx - .33 + .094 * a, z - h + (.045 - .09 * b if h < .19 else .085 - .085 * b)
                        lathe([(0, 0), (.026, 0), (.026, .008), (.020, .010), (0, .008)], steel, (x, f + .003, zz), segs=28, rot=(math.pi / 2, 0, 0))
                        ball((x, f - .008, zz), .018, rnd.choice(lamps), (1, .7, 1))
            elif k == 1:   # a screen with a wave on it
                box((cx - .10, f, z - h), (.28, .012, h - .045), dark, .02)
                box((cx - .10, f - .009, z - h), (.26, .006, h - .062), paint("#173c44", .25, glow=.6), .02)
                tube([(cx - .34 + .48 * i / 40, f - .017, z - h + (h - .10) * .8 * math.sin(i * .55 + r) * math.sin(i * .13)) for i in range(41)], [.0045], paint("#7ff0c4", .4, glow=3), n=160, segs=8)
                for b in range(2):
                    lathe([(0, 0), (.042, 0), (.040, .022), (.030, .032), (0, .033)], dark, (cx + .31, f + .002, z - h + (.052 - .104 * b) * h / .16), segs=48, rot=(math.pi / 2, 0, 0))
                    box((cx + .31, f - .033, z - h + (.052 - .104 * b) * h / .16 + .016), (.004, .002, .014), steel, .001)
            elif k == 2:   # vents
                for b in range(int(h * 2 / .034) - 1):
                    box((cx, f + .004, z - .045 - .034 * b), (.36, .010, .009), dark, .008)
            elif k == 3:   # dials
                for b in range(3):
                    x = cx - .27 + .27 * b
                    rr = min(.095, h - .035)
                    lathe([(0, 0), (rr, 0), (rr + .004, .012), (rr - .008, .022), (rr - .014, .014), (0, .012)], steel, (x, f + .003, z - h), segs=64, rot=(math.pi / 2, 0, 0))
                    lathe([(0, .0145), (rr - .014, .0145)], paint("#f4ecd2", .5, glow=.35), (x, f + .003, z - h), segs=64, rot=(math.pi / 2, 0, 0))
                    q = rnd.uniform(.5, 2.6)
                    tube([(x, f - .015, z - h), (x + rr * .75 * math.cos(q), f - .015, z - h + rr * .75 * math.sin(q))], [.005, .002], paint("#d9392f", .5), n=6, segs=8)
            else:   # switches
                for a in range(6):
                    x = cx - .30 + .12 * a
                    box((x, f, z - h), (.030, .008, .050), dark, .008)
                    tube([(x, f - .004, z - h), (x, f - .05, z - h + rnd.choice((-.030, .030)))], [.009, .012], steel, n=8, segs=14)
                    ball((x, f - .004, z - h + .075), .011, rnd.choice(lamps[:4]))
            kind += rnd.choice((1, 2, 3))
            z -= 2 * h + .012
    for i in range(5):
        x = -3.2 + 1.5 * i
        tube([(x, 2.4, 2.7), (x + .2, 2.2, 3.05), (x + .7, 2.25, 3.0), (x + 1.1, 2.4, 2.65)], [.035], paint(("#2a3548", "#7a3b3b", "#2a3548")[i % 3], .6), n=50, segs=16)
    light((0, -3.8, 4.4), (0, 1.5, .8), 2.6, 230, (.90, .95, 1))
    light((-3.4, .4, 3.4), (0, 1.5, 1), 1.6, 60, (.45, .75, 1))
    light((3.6, .6, 2.6), (0, 1.5, 1), 1.6, 45, (1, .60, .45))


def cottage(seed=1, wall="#f1dfc0", roof="#b9573f", tall=1.5):
    """A cottage: timber frame, a roof of separate rounded tiles, small-paned windows, flower boxes, a chimney."""
    rnd = random.Random(seed)
    was = lot()
    W, D = 1.05, .8
    ridge = tall + .92
    vs = [(-W, -D, 0), (W, -D, 0), (W, -D, tall), (0, -D, ridge), (-W, -D, tall), (-W, D, 0), (W, D, 0), (W, D, tall), (0, D, ridge), (-W, D, tall)]
    made("walls", vs, [(0, 1, 2, 3, 4), (5, 6, 7, 8, 9), (0, 1, 6, 5), (1, 2, 7, 6), (2, 3, 8, 7), (3, 4, 9, 8), (4, 0, 5, 9)], paint(wall, .95, bump=.5, scale=22, vary=.05), bevel=.03, seg=4)
    beam = wood("#7a5133", "#553520", "Z")
    beamx = wood("#7a5133", "#553520", "X")
    f = -D - .012
    for x in (-W + .05, W - .05, -.36, .36):
        box((x, f, tall / 2), (.050, .03, tall / 2), beam, .012)
    for z in (.06, tall * .52, tall):
        box((0, f, z), (W, .034, .048), beamx, .012)
    box((0, f, tall + .42), (.044, .03, .42), beam, .012)
    for s in (-1, 1):
        tube([(s * .92, f, tall + .04), (s * .60, f - .003, tall + .16), (s * .08, f, tall + .56)], [.040], beamx, n=20)
    # roof tiles, row over row; the ridge runs front to back
    tile = [paint(roof, .8, vary=.18, scale=5), paint(roof, .8, vary=.05), paint("#a24a36" if roof == "#b9573f" else roof, .85, vary=.3)]
    k = 14
    prof = [(-.095, 0), (-.095, -.15), (-.085, -.19), (-.055, -.225), (0, -.24), (.055, -.225), (.085, -.19), (.095, -.15), (.095, 0)]
    q = len(prof)
    t0 = made("tile", [(x, y, 0) for x, y in prof] + [(x, y, .026) for x, y in prof], [tuple(range(q)), tuple(range(q, 2 * q))] + [(i, (i + 1) % q, q + (i + 1) % q, q + i) for i in range(q)], tile[0], bevel=.008, seg=3)
    tm = one([t0]).data
    tm.materials[0] = tile[0]
    meshes = [tm] + [tm.copy(), tm.copy()]
    meshes[1].materials[0], meshes[2].materials[0] = tile[1], tile[2]
    slope = Vector((W + .16, 0, -(ridge - tall) * (W + .16) / W))
    L_ = slope.length
    tiles = []
    for s in (-1, 1):
        down = Vector((s * slope.x, 0, slope.z)).normalized()
        nrm = Vector((s * -slope.z, 0, slope.x)).normalized()
        across = Vector((0, 1, 0))
        rows = int(L_ / .15)
        for r in range(rows + 1):
            for c in range(10):
                p = Vector((0, 0, ridge + .05)) + down * (r * .15 - .02) + across * (-D - .10 + .195 * c + (.0975 if r % 2 else 0)) + nrm * (.02 + rnd.uniform(0, .006))
                o = bpy.data.objects.new("t", rnd.choice(meshes))
                bpy.context.collection.objects.link(o)
                yax = -(down * math.cos(.10) - nrm * math.sin(-.10))
                m = Matrix((across, yax, across.cross(yax))).transposed()
                o.matrix_world = Matrix.Translation(p) @ m.to_4x4()
                tiles.append(o)
    bpy.data.objects.remove([o for o in since(was) if o.data == tm and o not in tiles][0])
    tube([(0, -D - .20, ridge + .085), (0, D + .2, ridge + .085)], [.055], tile[1], n=30, segs=20)
    for s in (-1, 1):   # the boards along the gable
        tube([(0, f - .10, ridge + .03), (s * (W + .15), f - .10, ridge + .03 + slope.z)], [.045], wood("#8a5c39", "#64402a"), n=12, flat=.6)
    # door
    box((0, f - .008, .40), (.23, .03, .42), wood("#5f8f8a", "#47716d", "Z"), .02)
    tube([(-.25, f - .02, 0), (-.25, f - .02, .78), (-.17, f - .02, .92), (0, f - .02, .97), (.17, f - .02, .92), (.25, f - .02, .78), (.25, f - .02, 0)], [.032], beam, n=70)
    ball((.15, f - .055, .42), .024, paint("#c9a25c", .3, metal=.9))
    box((0, f - .12, .02), (.32, .14, .03), paint("#a9a39a", .9, bump=.6), .02)
    # windows with panes, shutters and flower boxes
    white, glass = paint("#fbf3e2", .5), paint("#8fc0d2", .12, coat=.6)
    for x, z in ((-.68, tall * .30), (.68, tall * .30), (-.66, tall * .78), (.66, tall * .78), (0, tall * .80)):
        box((x, f + .004, z), (.17, .012, .19), glass, .004)
        for dx, dz, hx, hz in ((0, .19, .19, .022), (0, -.19, .19, .022), (-.17, 0, .022, .19), (.17, 0, .022, .19), (0, 0, .010, .18), (0, .04, .16, .010)):
            box((x + dx, f - .012, z + dz), (hx, .020, hz), white, .007)
        if x:
            for s in (-1, 1):
                box((x + s * .245, f - .008, z), (.055, .014, .20), wood("#5f8f8a", "#47716d", "Z"), .008)
        box((x, f - .075, z - .255), (.20, .055, .040), beamx, .012)
        for i in range(12):
            p = (x - .17 + .031 * i, f - .075 + rnd.uniform(-.03, .03), z - .20 + rnd.uniform(-.01, .035))
            o = lumpy(.036, paint(rnd.choice(("#5d9a4a", "#6fae55", "#e56a7c", "#f3c04f", "#f5efe6")), .7), i + x, .35, 2.5, 3)
            o.location = p
    lathe([(0, 0), (.13, 0), (.13, .55), (.16, .56), (.165, .62), (.14, .64), (.10, .64), (.10, .5), (0, .5)], paint("#a8674f", .9, bump=.7, scale=14, vary=.2), (.52, .25, ridge - .52), segs=4, bevel=.012, rot=(0, 0, math.pi / 4))
    return one(since(was))


def village():
    sky("#e8f6fa", "#7cc3f0", 1.0)
    sun((1, .91, .76), 2.7)
    # cobbles: each its own rounded stone
    ground("#a08f78", y=(-6, 5), n=8, up=lambda p: -.03)
    rnd = random.Random(2)
    stones = []
    for i, c in enumerate(("#c9b79c", "#bba88d", "#d4c3a8", "#b3a490")):
        o = lumpy(.11, paint(c, .85, bump=.3), i, .10, 1.2, 3)
        stones.append(o.data)
        bpy.data.objects.remove(o)
    for j in range(52):
        for i in range(50):
            o = bpy.data.objects.new("c", rnd.choice(stones))
            bpy.context.collection.objects.link(o)
            y = -3.2 + .165 * j
            o.location = (-5.0 + .205 * i + (.10 if j % 2 else 0) + rnd.uniform(-.012, .012), y + rnd.uniform(-.012, .012), -.035)
            o.rotation_euler, o.scale = (0, 0, rnd.uniform(-.12, .12)), (.96, .78, .42)
    ground("#9ac765", y=(4.9, 40), up=lambda p: .0 + .09 * max(0, p.y - 7))
    for i in range(22):
        box((-5.2 + .5 * i, 4.86, .0), (.24, .09, .07), paint("#c4b59c", .9, bump=.5, vary=.08), .03)
    a, b, c = cottage(1), cottage(2, "#dfe6d8", "#5f7f97", 1.75), cottage(3, "#f3d2b4", "#8a6a9c", 1.4)
    a.location, a.rotation_euler = (-2.75, 5.9, 0), (0, 0, .72)
    b.location, b.scale = (.1, 7.0, 0), (1.05,) * 3
    c.location, c.rotation_euler = (2.95, 5.9, 0), (0, 0, -.72)
    t = tree(4)
    t.location = (-1.45, 8.6, .1)
    copy(t, (1.65, 8.9, .1), (0, 0, 2), 1.15)
    for i, (x, y) in enumerate(((-5.4, 8), (5.6, 8.5), (-3.4, 11), (3.8, 12), (0, 13), (-7.5, 12), (7.6, 12.5))):
        copy(t, (x, y, .1 + .09 * max(0, y - 7)), (0, 0, i * 1.3), 1.3)
    cloud((-4.6, 28, 7.2), 1.6, 5)
    cloud((4.6, 30, 8.4), 1.7, 25)


def sea(T=0.0):
    """A stormy sea: rolling crested waves with foam, heavy clouds, slanting rain light."""
    sky("#b4c3cd", "#4d5d78", .95)
    s = bpy.context.scene
    bpy.ops.mesh.primitive_plane_add(size=1)
    o = bpy.context.object
    k = o.modifiers.new("o", "OCEAN")
    k.geometry_mode, k.repeat_x, k.repeat_y = "GENERATE", 1, 2
    k.resolution = k.viewport_resolution = 18
    k.spatial_size, k.size, k.wave_scale, k.choppiness, k.wind_velocity, k.wave_scale_min = 22, .72, .62, 1.25, 7.5, .02
    k.random_seed, k.time, k.wave_alignment, k.wave_direction = 3, 2 + T, .5, .4
    k.use_foam, k.foam_layer_name, k.foam_coverage = True, "foam", .12
    o.location = (0, 4.2, .02)
    m = paint("#2f6f92", .16)
    nt = m.node_tree
    b = nt.nodes["Principled BSDF"]
    N, L = nt.nodes.new, nt.links.new
    g, sp, r, at, mx = N("ShaderNodeNewGeometry"), N("ShaderNodeSeparateXYZ"), N("ShaderNodeValToRGB"), N("ShaderNodeVertexColor"), N("ShaderNodeMix")
    L(g.outputs["Position"], sp.inputs[0])
    mr = N("ShaderNodeMapRange")
    mr.inputs["From Min"].default_value, mr.inputs["From Max"].default_value = -.28, .36
    L(sp.outputs[2], mr.inputs["Value"])
    L(mr.outputs[0], r.inputs["Fac"])
    r.color_ramp.elements[0].color, r.color_ramp.elements[1].color = lin("#2a6484"), lin("#74bcc6")
    at.layer_name = "foam"
    n, ml, rm = N("ShaderNodeTexNoise"), N("ShaderNodeMath"), N("ShaderNodeMapRange")
    n.inputs["Scale"].default_value, n.inputs["Detail"].default_value = 9, 6
    # foam as a lace of bubbles, not a blot
    lace = N("ShaderNodeTexVoronoi")
    lace.feature = "DISTANCE_TO_EDGE"
    lace.inputs["Scale"].default_value = 7
    warp = N("ShaderNodeVectorMath")
    warp.operation = "MULTIPLY_ADD"
    warp.inputs[1].default_value = (.35, .35, .35)
    L(n.outputs["Color"], warp.inputs[0])
    L(g.outputs["Position"], warp.inputs[2])
    L(warp.outputs[0], lace.inputs["Vector"])
    ml.operation = "MULTIPLY"
    L(at.outputs[0], ml.inputs[0])
    L(_range(m, lace.outputs["Distance"], .0, .13, 1, 0), ml.inputs[1])
    rm.inputs["From Min"].default_value, rm.inputs["From Max"].default_value = .10, .75
    L(ml.outputs[0], rm.inputs["Value"])
    mx.data_type = "RGBA"
    L(rm.outputs[0], mx.inputs["Factor"])
    L(r.outputs[0], mx.inputs["A"])
    mx.inputs["B"].default_value = lin("#e8f3f4")
    L(mx.outputs["Result"], b.inputs["Base Color"])
    rr = N("ShaderNodeMapRange")
    rr.inputs["To Min"].default_value, rr.inputs["To Max"].default_value = .30, .8
    L(rm.outputs[0], rr.inputs["Value"])
    L(rr.outputs[0], b.inputs["Roughness"])
    o.data.materials.append(m)
    # the clouds: heavy heaps, row behind row
    for i in range(13):
        x, row = -8.5 + 1.42 * i, i % 3
        cloud((x, 17 + 3 * row, (4.9, 5.0, 4.0)[row] + .35 * math.sin(i * 2.1)), 2.1, i * 3 + 1, ("#76859d", "#8b99ae", "#a3b0c0")[row], .22, .5)
    sun((.86, .92, 1), 2.2, (-4, -3, 6), .5)
    light((4.5, 6, 6), (0, 2, 0), 3, 160, (1, .90, .72)).data.specular_factor = .1


LOOK = {"park": ((0, -5.6, 1.5), (0, 0, 1.12), 62, 1.1), "room": ((0, -5.2, 1.5), (0, 0, 1.24), 58, 1.6), "control": ((0, -5.2, 1.6), (0, 0, 1.22), 58, 1.6),
        "village": ((0, -5.4, 1.5), (0, 0, 1.12), 58, 1.4), "sea": ((0, -5.6, 1.75), (0, 0, 1.02), 58, 1.6)}

if __name__ == "__main__":
    s = fresh()
    name = sys.argv[1]
    if sys.argv[3:] == ["boat"]:
        g = boat()
        g.location, g.rotation_euler = (0, .1, -.13), (.02, .07, -.10)
    globals()[name]()
    at, to, lens, stop = LOOK[name]
    camera(at, to, lens, None if os.environ.get("SHARP") else stop)
    s.render.filepath = sys.argv[2]
    bpy.ops.render.render(write_still=True)
