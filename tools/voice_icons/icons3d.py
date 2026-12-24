"""Voice icons in the approved prop finish (real materials, three soft lights, no outlines): python icons3d.py OUT [name ...]"""
import bpy, math, sys, os
from mathutils import Vector
OUT = sys.argv[1]; WANT = sys.argv[2:]
PX = int(os.environ.get("PX", "384")); SAMPLES = int(os.environ.get("SAMPLES", "96"))

def lin(h):
    h = h.lstrip("#"); c = [int(h[i:i+2], 16) / 255 for i in (0, 2, 4)]
    return [x / 12.92 if x <= .04045 else ((x + .055) / 1.055) ** 2.4 for x in c]

def reset(scale=2.3, front=False):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    s = bpy.context.scene; s.render.engine = "CYCLES"; s.cycles.samples = SAMPLES; s.cycles.max_bounces = 6
    try: s.cycles.use_denoising = True
    except Exception: pass
    s.render.resolution_x = s.render.resolution_y = PX; s.render.film_transparent = True
    s.view_settings.view_transform = "Standard"
    w = bpy.data.worlds.new("w"); w.use_nodes = True; s.world = w
    bg = w.node_tree.nodes["Background"]; bg.inputs[0].default_value = (.86, .89, .95, 1); bg.inputs[1].default_value = .5
    def area(loc, size, power, col):
        l = bpy.data.lights.new("a", "AREA"); l.size = size; l.energy = power; l.color = col
        ob = bpy.data.objects.new("a", l); s.collection.objects.link(ob); ob.location = loc
        ob.rotation_euler = (-Vector(loc)).to_track_quat('-Z', 'Y').to_euler()
    area((-2.6, -3.4, 3.6), 3.2, 430, (1, .96, .9)); area((3.6, -2.6, .4), 4, 120, (.82, .9, 1)); area((1.4, 3, 3), 2.5, 300, (1, .9, .8))
    cd = bpy.data.cameras.new("c"); cd.type = "ORTHO"; cd.ortho_scale = scale
    cam = bpy.data.objects.new("c", cd); s.collection.objects.link(cam); s.camera = cam
    cam.location = (0, -10, 0) if front else (0, -10, 2.2)
    cam.rotation_euler = (-cam.location).to_track_quat("-Z", "Y").to_euler()
    return s

def mat(col, rough=.5, spec=.4, sss=0.0, coat=0.0, metal=0.0, bump=0.0, grain=40, glow=0.0, alpha=1.0, trans=0.0):
    m = bpy.data.materials.new("m"); m.use_nodes = True; nt = m.node_tree
    b = next(n for n in nt.nodes if n.type == 'BSDF_PRINCIPLED')
    b.inputs['Base Color'].default_value = (*lin(col), 1); b.inputs['Roughness'].default_value = rough
    b.inputs['Specular IOR Level'].default_value = spec; b.inputs['Metallic'].default_value = metal
    b.inputs['Subsurface Weight'].default_value = sss; b.inputs['Subsurface Radius'].default_value = (.10, .05, .03)
    b.inputs['Subsurface Scale'].default_value = .2
    b.inputs['Coat Weight'].default_value = coat; b.inputs['Coat Roughness'].default_value = .12
    b.inputs['Transmission Weight'].default_value = trans; b.inputs['Alpha'].default_value = alpha
    if bump:
        tc = nt.nodes.new('ShaderNodeTexCoord'); n = nt.nodes.new('ShaderNodeTexNoise'); n.inputs['Scale'].default_value = grain
        n.inputs['Detail'].default_value = 5; u = nt.nodes.new('ShaderNodeBump'); u.inputs['Strength'].default_value = bump
        u.inputs['Distance'].default_value = .02
        nt.links.new(tc.outputs['Object'], n.inputs['Vector']); nt.links.new(n.outputs[0], u.inputs['Height'])
        nt.links.new(u.outputs[0], b.inputs['Normal'])
    if glow:
        b.inputs['Emission Color'].default_value = (*lin(col), 1); b.inputs['Emission Strength'].default_value = glow
    return m

def done(o, m, sub=2, bevel=0.0):
    if bevel:
        bv = o.modifiers.new("b", "BEVEL"); bv.width = bevel; bv.segments = 4
    if sub:
        sd = o.modifiers.new("s", "SUBSURF"); sd.levels = sd.render_levels = sub
    o.data.materials.append(m)
    for p in o.data.polygons: p.use_smooth = True
    return o

def ball(at, size, m, rot=(0, 0, 0)):
    bpy.ops.mesh.primitive_uv_sphere_add(segments=48, ring_count=24, location=at, rotation=rot)
    o = bpy.context.object; o.scale = size if isinstance(size, tuple) else (size,) * 3
    return done(o, m, 1)

def box(at, size, m, bevel=.08, rot=(0, 0, 0)):
    bpy.ops.mesh.primitive_cube_add(location=at, rotation=rot); o = bpy.context.object; o.scale = tuple(x / 2 for x in size)
    bpy.ops.object.transform_apply(scale=True)
    return done(o, m, 0, bevel)

def cyl(at, r, h, m, rot=(0, 0, 0), r2=None, bevel=.02):
    bpy.ops.mesh.primitive_cone_add(vertices=64, radius1=r, radius2=r if r2 is None else r2, depth=h, location=at, rotation=rot)
    return done(bpy.context.object, m, 0, bevel)

def torus(at, R, r, m, rot=(0, 0, 0)):
    bpy.ops.mesh.primitive_torus_add(major_radius=R, minor_radius=r, major_segments=64, minor_segments=24, location=at, rotation=rot)
    return done(bpy.context.object, m, 0)

def lathe(profile, m, at=(0, 0, 0), rot=(0, 0, 0), seg=64):
    """(radius, height) points turned round z."""
    vs, fs = [], []
    for r, z in profile:
        for s in range(seg):
            a = s / seg * math.tau; vs.append((math.cos(a) * r, math.sin(a) * r, z))
    n = len(profile)
    for i in range(n - 1):
        for s in range(seg):
            fs.append([i * seg + s, i * seg + (s + 1) % seg, (i + 1) * seg + (s + 1) % seg, (i + 1) * seg + s])
    me = bpy.data.meshes.new("l"); me.from_pydata(vs, [], fs); me.update()
    o = bpy.data.objects.new("l", me); bpy.context.scene.collection.objects.link(o); o.location = at; o.rotation_euler = rot
    sol = o.modifiers.new("t", "SOLIDIFY"); sol.thickness = .035
    return done(o, m, 2)

def render(name):
    bpy.context.scene.render.filepath = f"{OUT}/{name}.png"; bpy.ops.render.render(write_still=True)

# The icons -----------------------------------------------------------------------------------------------------

def megaphone():
    reset(3.0)
    red = mat("#e2452f", rough=.32, spec=.5, coat=.5); white = mat("#f3efe6", rough=.35, coat=.3)
    dark = mat("#2b2f36", rough=.55, bump=.3, grain=120); inner = mat("#b5301f", rough=.6)
    tilt = (0, math.radians(-68), math.radians(18))
    from mathutils import Euler
    R = Euler(tilt).to_matrix()
    def at(z, x=0, y=0): return tuple(R @ Vector((x, y, z)))
    lathe([(.20, -.95), (.24, -.9), (.26, -.3), (.34, .0), (.62, .55), (.86, .92), (.9, .96)], red, at=(.0, 0, .0), rot=tilt)
    torus(at(.96), .9, .05, white, rot=tilt)
    cyl(at(-1.0), .22, .16, white, rot=tilt)
    ball(at(.1), (.24, .24, .1), inner, rot=tilt)
    cyl(tuple(Vector(at(-.45)) + Vector((0, 0, -.42))), .09, .6, dark, rot=(0, math.radians(12), 0), bevel=.03)
    for o in bpy.context.scene.objects:
        if o.type == "MESH": o.location.x += .28
    render("megaphone")

def robot():
    reset(2.5)
    body = mat("#3fc98a", rough=.3, spec=.5, coat=.4); steel = mat("#aeb6bd", rough=.28, metal=1.0)
    dark = mat("#17211c", rough=.25, coat=.6); eye = mat("#9ff5ff", glow=4.0); bulb = mat("#ffcf4a", glow=3.0)
    box((0, 0, -.05), (1.7, 1.1, 1.35), body, bevel=.28)
    box((0, -.5, .02), (1.3, .2, .78), dark, bevel=.09)
    ball((-.33, -.62, .1), (.17, .06, .17), eye); ball((.33, -.62, .1), (.17, .06, .17), eye)
    box((0, -.62, -.2), (.42, .05, .06), eye, bevel=.02)
    cyl((-.92, 0, 0), .2, .16, steel, rot=(0, math.radians(90), 0)); cyl((.92, 0, 0), .2, .16, steel, rot=(0, math.radians(90), 0))
    cyl((0, 0, .78), .05, .36, steel); ball((0, 0, 1.02), .13, bulb)
    cyl((0, 0, -.8), .3, .16, steel)
    render("robot")

def ghost():
    reset(2.5)
    sheet = mat("#f4f6fb", rough=.5, sss=.6, spec=.3); dark = mat("#1b2030", rough=.3, coat=.5); blush = mat("#ffb3c7", rough=.6, sss=.4)
    prof = [(0.0, 1.0), (.3, .97), (.55, .82), (.72, .55), (.78, .2), (.8, -.3), (.86, -.75)]
    vs, fs, seg = [], [], 72
    for i, (r, z) in enumerate(prof):
        for s in range(seg):
            a = s / seg * math.tau
            wave = (.09 * math.sin(a * 6) if i == len(prof) - 1 else 0)
            rr = r * (1 + (.06 * math.sin(a * 6) if i >= len(prof) - 2 else 0))
            vs.append((math.cos(a) * rr, math.sin(a) * rr, z + wave))
    for i in range(len(prof) - 1):
        for s in range(seg):
            fs.append([i * seg + s, i * seg + (s + 1) % seg, (i + 1) * seg + (s + 1) % seg, (i + 1) * seg + s])
    me = bpy.data.meshes.new("g"); me.from_pydata(vs, [], fs); me.update()
    o = bpy.data.objects.new("g", me); bpy.context.scene.collection.objects.link(o)
    sol = o.modifiers.new("t", "SOLIDIFY"); sol.thickness = .05; done(o, sheet, 2)
    ball((-.27, -.7, .3), (.12, .07, .17), dark); ball((.27, -.7, .3), (.12, .07, .17), dark)
    ball((0, -.76, -.02), (.1, .06, .13), dark)
    ball((-.46, -.66, .06), (.11, .04, .07), blush); ball((.46, -.66, .06), (.11, .04, .07), blush)
    ball((-.95, -.1, -.05), (.2, .16, .13), sheet, rot=(0, math.radians(-35), 0)); ball((.95, -.1, -.05), (.2, .16, .13), sheet, rot=(0, math.radians(35), 0))
    render("ghost")

def sloth():
    reset(2.75)
    fur = mat("#8a6a4c", rough=.9, spec=.1, sss=.2, bump=1.0, grain=160); face = mat("#ead9bd", rough=.85, sss=.3, bump=.5, grain=160)
    mask = mat("#5a3f2b", rough=.9, bump=.8, grain=160); dark = mat("#17120e", rough=.2, coat=.8); nose = mat("#3a2a20", rough=.35, coat=.5)
    leaf = mat("#4caf6a", rough=.45, sss=.4, coat=.2)
    ball((0, 0, 0), (1.0, .85, .9), fur)
    ball((0, -.42, -.03), (.78, .55, .68), face)
    for sx in (-1, 1):
        ball((sx * .36, -.84, .06), (.26, .1, .15), mask, rot=(0, math.radians(sx * 28), 0))
        ball((sx * .31, -.93, .09), (.085, .05, .085), dark)
        ball((sx * .29, -.975, .12), (.025, .012, .025), mat("#ffffff", glow=1.5))
    ball((0, -.97, -.12), (.15, .09, .1), nose)
    ball((0, -.93, -.3), (.17, .04, .028), dark)
    for sx in (-1, 1):
        ball((sx * .17, -.91, -.275), (.035, .03, .035), dark)
    ball((.25, 0, .98), (.3, .05, .16), leaf, rot=(0, math.radians(-30), math.radians(20)))
    render("sloth")


def cone(at, r, h, m, rot=(0, 0, 0), verts=64, r2=0.0, sub=0, bevel=0.0):
    bpy.ops.mesh.primitive_cone_add(vertices=verts, radius1=r, radius2=r2, depth=h, location=at, rotation=rot)
    return done(bpy.context.object, m, sub, bevel)

def flat(o):
    for p in o.data.polygons: p.use_smooth = False
    return o

def rad(*d): return tuple(math.radians(x) for x in d)

WHITE = lambda: mat("#ffffff", glow=1.5)
INK = lambda: mat("#17120e", rough=.2, coat=.8)

def eyes(x, y, z, r=.09, shine=True, squash=.6):
    for sx in (-1, 1):
        ball((sx * x, y, z), (r, r * squash, r), INK())
        if shine: ball((sx * x - r * .3, y - r * squash * .8, z + r * .35), (r * .3, r * .15, r * .3), WHITE())

def arrow(at, up, m, size=1.0):
    d = 1 if up else -1
    cyl((at[0], at[1], at[2] - d * .18 * size), .09 * size, .5 * size, m, bevel=.03)
    cone((at[0], at[1], at[2] + d * .25 * size), .26 * size, .4 * size, m, rot=(0 if up else math.pi, 0, 0), bevel=.03)

# Basics ----------------------------------------------------------------------------------------------------------

def deep():  # a woofer
    reset(2.6)
    wood = mat("#2f5fb8", rough=.35, coat=.5); dark = mat("#1a1d24", rough=.6, bump=.3, grain=200); rim = mat("#c8ced6", rough=.25, metal=1)
    conem = mat("#2b2f38", rough=.45); cap = mat("#11131a", rough=.2, coat=.7)
    box((0, 0, 0), (1.5, .9, 1.9), wood, bevel=.16)
    for z, r in ((-.28, .56), (.58, .25)):
        torus((0, -.46, z), r, r * .13, rim, rot=rad(90, 0, 0))
        cyl((0, -.44, z), r * .98, .06, conem, rot=rad(90, 0, 0))
        ball((0, -.47, z), (r * .42, r * .2, r * .42), cap)
    render("deep")

def high():  # a whistle
    reset(2.6)
    body = mat("#f2a93b", rough=.25, coat=.6); steel = mat("#d5dae0", rough=.2, metal=1); dark = mat("#2a1c08", rough=.5)
    ball((.2, 0, -.1), (.62, .34, .62), body)
    box((-.55, 0, .28), (1.0, .5, .34), body, bevel=.1, rot=rad(0, -8, 0))
    box((.02, -.02, .44), (.3, .56, .12), dark, bevel=.03, rot=rad(0, -8, 0))
    torus((.86, 0, -.1), .2, .045, steel, rot=rad(90, 0, 0))
    for i, (x, z) in enumerate(((-.3, .95), (.1, 1.08), (.5, .95))):
        cyl((x, 0, z), .03, .24, steel, rot=rad(0, (i - 1) * 28, 0), bevel=.01)
    render("high")

def kid():  # a propeller beanie
    reset(2.6)
    cols = ["#e8452f", "#f6c23a", "#3b8de0", "#3fc97a"]
    for i, c in enumerate(cols):
        bpy.ops.mesh.primitive_uv_sphere_add(segments=64, ring_count=32, location=(0, 0, -.45)); o = bpy.context.object
        o.scale = (.95, .95, .85); done(o, mat(c, rough=.75, bump=.4, grain=300), 0)
        cut = o.modifiers.new("c", "BOOLEAN")
        bpy.ops.mesh.primitive_cube_add(location=(0, 0, 0)); k = bpy.context.object
        a = i * math.pi / 2 + math.pi / 4
        k.scale = (1, 1, 1); k.location = (math.cos(a) * 1.0 * .7071 * 1.4142, math.sin(a) * 1.0 * .7071 * 1.4142, .55)
        cut.object = k; cut.operation = "INTERSECT"; k.hide_render = True; k.display_type = "WIRE"
    torus((0, 0, -.42), .93, .09, mat("#f3efe6", rough=.8, bump=.4, grain=300))
    cyl((0, 0, .5), .05, .3, mat("#d5dae0", rough=.2, metal=1)); ball((0, 0, .68), .09, mat("#e8452f", rough=.3, coat=.5))
    for sx, c in ((-1, "#3b8de0"), (1, "#f6c23a")):
        ball((sx * .38, 0, .64), (.36, .14, .03), mat(c, rough=.3, coat=.5), rot=rad(0, sx * 10, 25))
    render("kid")

def giant():  # a big boot
    reset(2.8)
    leather = mat("#8a5a3a", rough=.55, bump=.5, grain=120, coat=.15); sole = mat("#2e2420", rough=.8, bump=.4, grain=80)
    lace = mat("#f1e6c8", rough=.8); steel = mat("#c9b27a", rough=.3, metal=1)
    cyl((-.3, 0, .35), .46, 1.2, leather, bevel=.1)
    ball((.2, 0, -.45), (.95, .5, .42), leather)
    ball((.78, 0, -.5), (.45, .47, .36), leather)
    box((.22, 0, -.86), (2.0, .98, .2), sole, bevel=.08)
    box((-.5, 0, -.98), (.6, .94, .2), sole, bevel=.06)
    torus((-.3, 0, .95), .45, .07, mat("#6d4429", rough=.6, bump=.5, grain=120))
    for i in range(4):
        z = -.05 + i * .25
        cyl((.12, -.0, z), .035, .62, lace, rot=rad(90, 0, 0), bevel=.01)
        for sy in (-1, 1): ball((.14, sy * .3, z), .05, steel)
    render("giant")

def tiny():  # a thimble on a matchstick scale: thimble beside a pea
    reset(2.4)
    steel = mat("#cfd6de", rough=.22, metal=1, bump=.6, grain=55); pea = mat("#8fd14a", rough=.4, sss=.4, coat=.2)
    lathe([(.52, -.6), (.56, -.55), (.5, -.45), (.44, .2), (.36, .5), (.2, .62), (0.0, .66)], steel, at=(-.22, 0, 0))
    torus((-.22, 0, -.55), .54, .06, steel)
    ball((.62, -.3, -.46), .2, pea)
    render("tiny")

def whisper():  # a feather
    reset(2.6)
    barb = mat("#b79cf2", rough=.6, sss=.5, bump=.6, grain=18); shaft = mat("#f3efe6", rough=.4)
    n = 26; vs = []; fs = []
    for i in range(n + 1):
        t = i / n; z = -1.0 + 2.0 * t; w = .46 * math.sin(math.pi * min(1, t * 1.05)) ** .6 * (1 - .25 * t)
        bend = .25 * math.sin(t * 2.2)
        for u in (-1, -.5, 0, .5, 1):
            vs.append((u * w + bend, -.12 * abs(u), z + .18 * abs(u)))
    for i in range(n):
        for j in range(4):
            a = i * 5 + j; fs.append([a, a + 1, a + 6, a + 5])
    me = bpy.data.meshes.new("f"); me.from_pydata(vs, [], fs); me.update(); o = bpy.data.objects.new("f", me)
    bpy.context.scene.collection.objects.link(o); o.rotation_euler = rad(0, 28, 0)
    sol = o.modifiers.new("t", "SOLIDIFY"); sol.thickness = .03; done(o, barb, 2)
    from mathutils import Euler
    R = Euler(rad(0, 28, 0)).to_matrix()
    for i in range(12):
        t = i / 11; z = -1.25 + 2.2 * t; p = R @ Vector((.25 * math.sin(max(0, (z + 1) / 2) * 2.2), -.03, z))
        ball(tuple(p), (.035, .035, .13), shaft, rot=rad(0, 28, 0))
    render("whisper")

def _symbol(name, col, male):
    reset(2.7)
    m = mat(col, rough=.25, coat=.6, spec=.6)
    if male:
        torus((-.2, 0, -.2), .55, .15, m, rot=rad(90, 0, 0))
        cyl((.5, 0, .5), .14, .75, m, rot=rad(0, 45, 0), bevel=.04)
        cyl((.52, 0, .86), .14, .62, m, rot=rad(0, 90, 0), bevel=.04); cyl((.86, 0, .52), .14, .62, m, bevel=.04)
    else:
        torus((0, 0, .32), .55, .15, m, rot=rad(90, 0, 0))
        cyl((0, 0, -.62), .14, .8, m, bevel=.04); cyl((0, 0, -.62), .14, .7, m, rot=rad(0, 90, 0), bevel=.04)
    render(name)

def female(): _symbol("female", "#e85aa0", False)
def male(): _symbol("male", "#27a59a", True)

def clear():  # a cut gem
    reset(2.5)
    gem = mat("#7df0c8", rough=.04, spec=1.0, trans=.75, coat=1.0)
    flat(cone((0, 0, -.38), .8, 1.0, gem, rot=rad(180, 0, 22), verts=8))
    flat(cone((0, 0, .27), .8, .3, gem, rot=rad(0, 0, 22), verts=8, r2=.5))
    for a in range(3):
        an = a * 2.1 + .5
        ball((math.cos(an) * 1.0, -.3, .55 + math.sin(an) * .35), (.05, .02, .13), WHITE()); ball((math.cos(an) * 1.0, -.3, .55 + math.sin(an) * .35), (.13, .02, .05), WHITE())
    render("clear")

# Critters --------------------------------------------------------------------------------------------------------

def _fur(c, grain=160): return mat(c, rough=.9, spec=.1, sss=.2, bump=1.0, grain=grain)

def acorn():
    reset(2.5)
    nut = mat("#c98a3c", rough=.3, coat=.5, sss=.2); cap = mat("#6b4526", rough=.85, bump=1.2, grain=22)
    ball((0, 0, -.2), (.68, .68, .85), nut); cone((0, 0, -1.07), .1, .16, nut, rot=rad(180, 0, 0))
    ball((0, 0, .38), (.8, .8, .5), cap); cyl((.03, 0, .98), .07, .36, cap, rot=rad(0, 12, 0), bevel=.02)
    render("acorn")

def owl():
    reset(2.6)
    fur = _fur("#a9743a", 90); face = _fur("#ecd7ac", 120); beak = mat("#f2a93b", rough=.3, coat=.4)
    ball((0, 0, 0), (.95, .8, 1.0), fur)
    for sx in (-1, 1):
        cone((sx * .6, 0, .9), .26, .5, fur, rot=rad(0, sx * 22, 0), sub=1)
        ball((sx * .38, -.62, .18), (.4, .2, .4), face)
        ball((sx * .38, -.8, .18), (.23, .08, .23), mat("#f6c23a", rough=.2, coat=.8))
        ball((sx * .38, -.86, .18), (.12, .05, .12), INK()); ball((sx * .33, -.9, .25), (.04, .02, .04), WHITE())
    cone((0, -.9, -.08), .13, .3, beak, rot=rad(160, 0, 0), sub=1)
    ball((0, -.5, -.5), (.55, .4, .42), face)
    render("owl")

def frog():
    reset(2.6)
    skin = mat("#63c146", rough=.25, coat=.7, sss=.3, bump=.25, grain=40); belly = mat("#e7f0b4", rough=.3, coat=.5, sss=.3)
    ball((0, 0, -.2), (1.05, .8, .72), skin); ball((0, -.3, -.42), (.85, .6, .5), belly)
    for sx in (-1, 1):
        ball((sx * .48, -.1, .52), .34, skin); ball((sx * .48, -.38, .56), (.2, .1, .2), mat("#fffdf0", rough=.2, coat=.8))
        ball((sx * .48, -.46, .56), (.1, .04, .13), INK()); ball((sx * .44, -.5, .62), (.03, .015, .03), WHITE())
        ball((sx * .2, -.93, .02), .03, INK())
    ball((0, -.86, -.2), (.5, .05, .03), mat("#2e5d1e", rough=.4))
    render("frog")

def bee():
    reset(2.7)
    y = mat("#f6c23a", rough=.7, sss=.2, bump=.8, grain=200); k = mat("#2a2118", rough=.7, bump=.8, grain=200)
    wing = mat("#e8f6ff", rough=.1, coat=1.0, sss=.5)
    ball((.2, 0, -.1), (.85, .66, .66), y)
    for x, r in ((.05, .66), (.5, .58)): torus((x, 0, -.1), r, .1, k, rot=rad(0, 90, 0))
    cone((1.08, 0, -.1), .12, .3, k, rot=rad(0, 90, 0), sub=1)
    ball((-.62, 0, -.02), .5, y)
    for sy in (-1, 1): ball((-.78, sy * .0 - .42, .06 + 0), .0001, k)
    ball((-.86, -.4, .06), .075, INK()); ball((-.52, -.46, .06), .075, INK())
    ball((-.69, -.47, -.16), (.1, .02, .025), k)
    for sx in (-1, 1): ball((-.69 + sx * .3, -.4, -.12), (.07, .02, .045), mat("#f49ab2", rough=.6))
    for i, sx in enumerate((-1, 1)):
        ball((.15 + sx * .22, .1, .72), (.3, .06, .44), wing, rot=rad(0, sx * 24, 0))
        cyl((-.72 + sx * .14, 0, .52), .022, .34, k, rot=rad(0, sx * 18, 0), bevel=0); ball((-.72 + sx * .2, 0, .72), .055, k)
    render("bee")

def _head(name, fur, snout, ear, ear_at=(.62, .7), ear_size=.3, inner=None, extra=None, scale=2.6):
    reset(scale)
    f = _fur(fur); s = _fur(snout)
    ball((0, 0, 0), (1.0, .85, .88), f)
    for sx in (-1, 1):
        ball((sx * ear_at[0], .05, ear_at[1]), (ear_size, ear_size * .5, ear_size), _fur(ear))
        if inner: ball((sx * ear_at[0], -.08, ear_at[1]), (ear_size * .6, ear_size * .3, ear_size * .6), _fur(inner))
    ball((0, -.6, -.22), (.42, .36, .32), s)
    ball((0, -.95, -.1), (.14, .08, .1), mat("#2a1c16", rough=.3, coat=.6))
    eyes(.36, -.74, .16, r=.085)
    if extra: extra()
    render(name)

def bear(): _head("bear", "#9a6238", "#e3c49a", "#9a6238", inner="#6d4024")
def mouse(): _head("mouse", "#b9b3b8", "#efe6e6", "#b9b3b8", ear_at=(.78, .62), ear_size=.5, inner="#f2a7b8")

def raccoon():
    reset(2.7)
    f = _fur("#8d8f98"); w = _fur("#f4f2ee"); d = _fur("#2c2a2e")
    ball((0, 0, 0), (1.0, .82, .8), f)
    for sx in (-1, 1):
        cone((sx * .62, .05, .78), .3, .55, f, rot=rad(0, sx * 20, 0), sub=1); cone((sx * .62, -.08, .74), .16, .34, d, rot=rad(0, sx * 20, 0), sub=1)
        ball((sx * .4, -.62, .12), (.36, .2, .22), d, rot=rad(0, sx * 30, 0))
        ball((sx * .34, -.8, .14), (.085, .05, .085), INK()); ball((sx * .31, -.85, .18), (.028, .012, .028), WHITE())
        ball((sx * .34, -.6, .4), (.3, .12, .08), w, rot=rad(0, sx * 24, 0))
        ball((sx * .85, -.2, -.2), (.3, .3, .34), w)
    ball((0, -.72, -.2), (.3, .4, .26), w); ball((0, -1.1, -.12), (.11, .07, .08), mat("#1c1a1e", rough=.3, coat=.6))
    ball((0, -.7, .62), (.14, .2, .26), d)
    render("raccoon")

def parrot():
    reset(2.6)
    red = mat("#e2452f", rough=.6, sss=.3, bump=.7, grain=70); face = mat("#f6f2e6", rough=.6, bump=.4, grain=120)
    beak = mat("#2f2a26", rough=.25, coat=.6); yel = mat("#f6c23a", rough=.6, bump=.7, grain=70); blue = mat("#3b8de0", rough=.6, bump=.7, grain=70)
    ball((.1, 0, 0), (.9, .75, .95), red)
    ball((-.3, -.5, .12), (.42, .3, .42), face)
    ball((-.32, -.76, .16), (.1, .05, .1), INK()); ball((-.35, -.8, .2), (.03, .015, .03), WHITE())
    ball((-.82, -.2, -.05), (.34, .26, .3), beak); cone((-.98, -.2, -.38), .2, .42, beak, rot=rad(180, -25, 0), sub=1)
    for i, c in enumerate((yel, red, blue)):
        ball((.25 + i * .22, 0, .95 - i * .06), (.14, .1, .4), c, rot=rad(0, 25 + i * 22, 0))
    render("parrot")


# Fantasy ---------------------------------------------------------------------------------------------------------

def star(at, R, m, depth=.22, points=5, rot=(math.pi / 2, 0, 0), inner=.45):
    vs = [(0, 0, depth), (0, 0, -depth)]; fs = []
    for i in range(points * 2):
        a = i / (points * 2) * math.tau + math.pi / 2; r = R if i % 2 == 0 else R * inner
        vs.append((math.cos(a) * r, math.sin(a) * r, 0))
    n = points * 2
    for i in range(n):
        fs.append([0, 2 + i, 2 + (i + 1) % n]); fs.append([1, 2 + (i + 1) % n, 2 + i])
    me = bpy.data.meshes.new("s"); me.from_pydata(vs, [], fs); me.update(); o = bpy.data.objects.new("s", me)
    bpy.context.scene.collection.objects.link(o); o.location = at; o.rotation_euler = rot
    return done(o, m, 0, .03)

def pixie():  # a star wand with sparkles
    reset(2.6)
    gold = mat("#ffd65a", rough=.2, metal=.6, coat=.6, glow=.6); pink = mat("#f277c6", rough=.3, coat=.6)
    cyl((-.3, 0, -.45), .06, 1.5, pink, rot=rad(0, 35, 0), bevel=.02)
    star((.25, -.05, .35), .62, gold, rot=rad(90, 0, 0)); 
    for x, z, r in ((-.75, .7, .16), (.95, -.25, .13), (.75, .95, .1), (-.55, .1, .09)):
        star((x, 0, z), r, WHITE(), depth=.04, points=4, inner=.3)
    render("pixie")

def flame():
    reset(2.6)
    outer = mat("#f0481e", rough=.4, sss=.8, glow=1.2); mid = mat("#ffa51f", rough=.4, sss=.8, glow=2.0); core = mat("#fff2a8", glow=4)
    def tongue(m, sc, at, lean):
        prof = [(0.0, -1.0), (.5, -.85), (.72, -.45), (.62, .05), (.36, .5), (.14, .85), (0.0, 1.12)]
        vs, fs, seg = [], [], 48
        for r, z in prof:
            for k in range(seg):
                a = k / seg * math.tau; vs.append((math.cos(a) * r * sc + lean * max(0, z) ** 2, math.sin(a) * r * sc * .8, z * sc))
        for i in range(len(prof) - 1):
            for k in range(seg): fs.append([i * seg + k, i * seg + (k + 1) % seg, (i + 1) * seg + (k + 1) % seg, (i + 1) * seg + k])
        me = bpy.data.meshes.new("f"); me.from_pydata(vs, [], fs); me.update(); o = bpy.data.objects.new("f", me)
        bpy.context.scene.collection.objects.link(o); o.location = at; done(o, m, 2)
    tongue(outer, 1.0, (0, 0, 0), .22); tongue(mid, .66, (.02, -.35, -.3), -.15); tongue(core, .36, (0, -.6, -.58), .1)
    render("flame")

def troll():
    reset(2.7)
    skin = mat("#5fae62", rough=.7, sss=.3, bump=.9, grain=60); tusk = mat("#f4ecd2", rough=.3, coat=.4); hair = _fur("#7a4a2a", 40)
    ball((0, 0, 0), (.95, .82, .9), skin)
    for sx in (-1, 1):
        cone((sx * 1.05, 0, .15), .3, .7, skin, rot=rad(0, sx * 75, 0), sub=1)
        cone((sx * .3, -.72, -.38), .09, .34, tusk, sub=1)
        ball((sx * .36, -.7, .26), (.3, .12, .1), skin, rot=rad(0, sx * 18, 0))
    eyes(.34, -.76, .12, r=.07)
    ball((0, -.86, -.05), (.24, .22, .2), skin)
    ball((0, -.74, -.42), (.42, .08, .05), mat("#2c4a2c", rough=.5))
    ball((0, .05, .8), (.5, .4, .3), hair)
    render("troll")

def wizard():
    reset(2.8)
    cloth = mat("#7a55d8", rough=.8, bump=.6, grain=220); band = mat("#f6c23a", rough=.3, metal=.5)
    lathe([(1.15, -.72), (1.1, -.66), (.56, -.6), (.48, -.2), (.34, .25), (.18, .7), (.0, 1.05)], cloth)
    torus((0, 0, -.52), .56, .08, band)
    star((0, -.52, -.05), .2, mat("#ffd65a", glow=1.5, rough=.3), depth=.05)
    for x, z in ((.28, .45), (-.3, .2)): star((x, -.42 + abs(x) * .2, z), .09, mat("#ffd65a", glow=1.5), depth=.03)
    render("wizard")

def shell():
    reset(2.6)
    pearl = mat("#ffb7c9", rough=.25, coat=.8, sss=.4); n = 9
    for i in range(n):
        a = math.radians(-60 + i * 120 / (n - 1))
        ball((math.sin(a) * .5, 0, -.45 + math.cos(a) * .55), (.17, .16, .78), pearl, rot=(0, a, 0))
    ball((0, .0, -.78), (.3, .2, .16), mat("#f48fb0", rough=.3, coat=.8))
    ball((0, -.3, -.2), .14, mat("#fdfbf5", rough=.12, coat=1.0, spec=1))
    render("shell")

def mushroom():
    reset(2.6)
    cap = mat("#e2452f", rough=.3, coat=.6); stem = mat("#f4ecd9", rough=.6, sss=.5, bump=.3, grain=60); dot = mat("#fffaf0", rough=.5)
    lathe([(0.0, -.95), (.34, -.95), (.38, -.6), (.3, -.1), (.32, .1)], stem)
    bpy.ops.mesh.primitive_uv_sphere_add(segments=64, ring_count=32, location=(0, 0, .0)); o = bpy.context.object; o.scale = (1.0, 1.0, .82)
    bpy.ops.object.transform_apply(scale=True); done(o, cap, 0)
    bpy.ops.mesh.primitive_cube_add(location=(0, 0, -1.02)); k = bpy.context.object; k.scale = (2, 2, 1); k.hide_render = True
    b = o.modifiers.new("c", "BOOLEAN"); b.object = k; b.operation = "DIFFERENCE"
    cyl((0, 0, -.0), .93, .08, mat("#f1d9c4", rough=.7))
    for x, z, r in ((-.45, .45, .17), (.3, .6, .14), (.62, .22, .12), (-.1, .22, .1), (-.75, .12, .09)):
        ball((x, -math.sqrt(max(.01, 1 - x * x - (z / .82) ** 2)) * .98, z), (r, r * .35, r), dot)
    render("mushroom")

# Scary -----------------------------------------------------------------------------------------------------------

def demon():
    reset(2.7)
    skin = mat("#d8342a", rough=.45, sss=.3, bump=.4, grain=50); horn = mat("#2a1a1a", rough=.3, coat=.5); glowe = mat("#ffe65a", glow=5)
    ball((0, 0, -.05), (.92, .8, .88), skin)
    cone((0, -.2, -.95), .3, .5, skin, rot=rad(180, 0, 0), sub=1)
    for sx in (-1, 1):
        cone((sx * .55, 0, .92), .2, .7, horn, rot=rad(0, sx * 28, 0), sub=1)
        ball((sx * .34, -.74, .12), (.19, .06, .09), glowe, rot=rad(0, sx * 22, 0))
        ball((sx * .36, -.7, .3), (.3, .1, .08), skin, rot=rad(0, sx * 28, 0))
        cone((sx * .2, -.74, -.42), .06, .2, mat("#fff8e8", rough=.3), rot=rad(180, 0, 0))
    ball((0, -.72, -.36), (.4, .1, .09), horn)
    render("demon")

def zhand():  # a hand from the ground
    reset(2.7)
    skin = mat("#8fbf6a", rough=.7, sss=.3, bump=.8, grain=50); soil = mat("#4a3426", rough=.95, bump=1.5, grain=14); nail = mat("#3e4a2c", rough=.4)
    ball((0, 0, -1.0), (1.15, .8, .28), soil)
    cyl((0, 0, -.5), .26, .9, skin, bevel=.08); ball((0, 0, .08), (.42, .22, .38), skin)
    for i, (x, h, lean) in enumerate(((-.33, .5, -14), (-.11, .64, -4), (.11, .6, 5), (.32, .46, 14))):
        cyl((x + math.sin(math.radians(lean)) * h / 2, 0, .38 + h / 2), .085, h, skin, rot=rad(0, lean, 0), bevel=.06)
        ball((x + math.sin(math.radians(lean)) * h, -.07, .38 + h - .04), (.06, .03, .07), nail)
    cyl((-.55, 0, .12), .09, .4, skin, rot=rad(0, -62, 0), bevel=.06)
    for x in (-.8, .75): ball((x, -.4, -.88), .12, soil)
    render("zhand")

def doll():
    reset(2.7)
    face = mat("#f6e3d3", rough=.25, coat=.6, sss=.2); hair = mat("#2b2130", rough=.5, bump=.5, grain=30); bow = mat("#e85aa0", rough=.5, coat=.3)
    ball((0, 0, -.05), (.9, .8, .88), face)
    ball((0, .18, .2), (.98, .8, .85), hair)
    for sx in (-1, 1):
        ball((sx * .85, .1, -.55), (.3, .3, .42), hair)
        ball((sx * .34, -.72, .02), (.17, .07, .19), mat("#16121c", rough=.1, coat=1)); ball((sx * .3, -.79, .1), (.045, .02, .045), WHITE())
        ball((sx * .52, -.62, -.3), (.13, .04, .08), mat("#f49ab2", rough=.6))
        ball((sx * .28, 0, .95), (.3, .14, .2), bow, rot=rad(0, sx * 20, 0))
    ball((0, -.05, .93), .12, bow)
    ball((0, -.8, -.42), (.1, .03, .04), mat("#b02a4a", rough=.3))
    cyl((.3, -.8, -.6), .012, .5, mat("#3a2a30", rough=.5), rot=rad(0, 20, 0), bevel=0)
    render("doll")

def cauldron():
    reset(2.7)
    iron = mat("#2d3038", rough=.5, metal=.7, bump=.5, grain=60); brew = mat("#7be04a", rough=.2, glow=1.6, coat=.6)
    ball((0, 0, -.2), (.95, .95, .8), iron); torus((0, 0, .32), .78, .1, iron)
    cyl((0, 0, .34), .74, .05, brew)
    for x, y, z, r in ((-.3, -.2, .46, .16), (.25, -.3, .42, .11), (.42, .1, .7, .1), (-.05, 0, .92, .13), (.3, 0, 1.12, .07)):
        ball((x, y, z), r, brew)
    for sx in (-1, 1):
        cyl((sx * .5, 0, -.98), .1, .22, iron); torus((sx * .98, 0, .12), .14, .035, iron, rot=rad(90, 0, 0))
    render("cauldron")

def possessed():
    reset(2.7)
    face = mat("#e9e2f2", rough=.5, sss=.4); shade = mat("#3a1450", rough=.7, bump=.6, grain=10); glowe = mat("#9dff5a", glow=7); dark = mat("#1a0a22", rough=.6)
    lathe([(1.12, -1.0), (1.05, -.3), (.95, .3), (.7, .8), (.3, 1.05), (0, 1.1)], shade, at=(0, .5, 0))
    for sx in (-1, 1):
        cone((sx * .62, .5, 1.1), .2, .6, shade, rot=rad(0, sx * 24, 0), sub=1)
        ball((sx * 1.0, -.05, -.45), (.2, .2, .26), shade)
        for i in range(3): cone((sx * (.9 + i * .1), -.2, -.72), .045, .22, shade, rot=rad(180, sx * -12 * (i - 1), 0))
    ball((0, -.15, -.12), (.72, .64, .78), face)
    for sx in (-1, 1):
        ball((sx * .27, -.72, .02), (.2, .08, .2), dark); ball((sx * .27, -.78, .02), (.14, .05, .14), glowe)
        ball((sx * .3, -.66, .28), (.22, .06, .04), dark, rot=rad(0, sx * -22, 0))
    ball((0, -.74, -.48), (.2, .06, .17), dark)
    render("possessed")

def banshee():
    reset(2.7)
    hair = mat("#1f8f86", rough=.5, bump=.8, grain=16, sss=.2); face = mat("#dff5ee", rough=.5, sss=.5); dark = mat("#0f2a2a", rough=.4)
    lathe([(1.0, -1.05), (.95, -.6), (.9, 0), (.75, .55), (.45, .88), (0, 1.0)], hair)
    ball((0, -.45, -.05), (.6, .5, .72), face)
    for sx in (-1, 1): ball((sx * .22, -.9, .14), (.1, .05, .15), dark, rot=rad(0, sx * -15, 0))
    ball((0, -.9, -.38), (.16, .06, .26), dark)
    render("banshee")

def shadow():
    reset(2.7)
    body = mat("#3a2a66", rough=.85, bump=.8, grain=8); eye = mat("#ffffff", glow=7)
    lathe([(1.02, -1.0), (.98, -.5), (.85, .1), (.6, .6), (.3, .9), (0, 1.0)], body)
    for sx in (-1, 1):
        cone((sx * .5, 0, .95), .2, .5, body, rot=rad(0, sx * 25, 0), sub=1)
        ball((sx * .3, -.78, .2), (.16, .06, .1), eye, rot=rad(0, sx * 25, 0))
    for i in range(5): cone((-.36 + i * .18, -.86, -.22), .08, .2, eye, rot=rad(180 if i % 2 else 0, 0, 0), verts=4)
    render("shadow")

def _radio(name, col, cursed):
    reset(2.7)
    body = mat(col, rough=.45, bump=.4, grain=90, coat=.2); grille = mat("#2a2420", rough=.7, bump=1.5, grain=140)
    knob = mat("#f1e6c8", rough=.3, coat=.5); steel = mat("#cfd6de", rough=.2, metal=1)
    box((0, 0, -.1), (1.9, .8, 1.25), body, bevel=.18)
    box((-.38, -.4, -.08), (.86, .06, .8), grille, bevel=.05)
    box((.5, -.4, .18), (.6, .06, .3), mat("#fff0b8", glow=1.2 if not cursed else .2, rough=.3), bevel=.04)
    for x in (.33, .68): cyl((x, -.44, -.3), .13, .1, knob, rot=rad(90, 0, 0))
    cyl((.55, 0, .85), .025, .9, steel, rot=rad(0, 28, 0), bevel=0); ball((.77, 0, 1.25), .06, steel)
    if cursed:
        g = mat("#b6ff4a", glow=5)
        pts = [(-.7, 0), (-.5, .12), (-.38, -.2), (-.25, .25), (-.1, -.12), (.0, .05)]
        for (x0, z0), (x1, z1) in zip(pts, pts[1:]):
            L = math.hypot(x1 - x0, z1 - z0); cyl(((x0 + x1) / 2, -.46, (z0 + z1) / 2 - .08), .025, L, g, rot=(0, math.atan2(x1 - x0, z1 - z0), 0), bevel=0)
        box((.2, -.2, .56), (.5, .5, .04), mat("#1a1a1a"), bevel=0, rot=rad(0, 30, 0))
    render(name)

def cursedradio(): _radio("cursedradio", "#6a4a8a", True)
def radio(): _radio("radio", "#d98a3a", False)

def moon():
    reset(2.6)
    m = mat("#f3e7a8", rough=.7, bump=1.0, grain=9, glow=.25)
    bpy.ops.mesh.primitive_uv_sphere_add(segments=64, ring_count=32); o = bpy.context.object; o.scale = (.95, .5, .95); bpy.ops.object.transform_apply(scale=True)
    done(o, m, 0)
    bpy.ops.mesh.primitive_uv_sphere_add(segments=48, ring_count=24, location=(.5, 0, .3)); k = bpy.context.object; k.scale = (.85, 1, .85); k.hide_render = True
    b = o.modifiers.new("c", "BOOLEAN"); b.object = k; b.operation = "DIFFERENCE"
    for x, z, r in ((.7, .75, .14), (.9, -.2, .09), (.45, .2, .07)): star((x, 0, z), r, WHITE(), depth=.04, points=4, inner=.3)
    ball((-.55, -.46, -.15), (.07, .03, .05), mat("#5a4a2a", rough=.5)); 
    render("moon")

# Sci-Fi ----------------------------------------------------------------------------------------------------------

def tvbot():
    reset(2.7)
    body = mat("#e8702e", rough=.4, coat=.3); screen = mat("#1c2a2a", rough=.15, coat=.8); g = mat("#7dffb0", glow=4); steel = mat("#b8c0c8", rough=.25, metal=1)
    box((0, 0, -.05), (1.75, .95, 1.45), body, bevel=.12)
    box((-.18, -.46, .05), (1.15, .08, 1.0), screen, bevel=.14)
    for sx in (-1, 1): box((-.18 + sx * .26, -.52, .2), (.16, .03, .22), g, bevel=.02)
    for i in range(5): box((-.5 + i * .16, -.52, -.2), (.1, .03, .1 + (i % 2) * .1), g, bevel=.01)
    for z in (.3, -.05): cyl((.68, -.5, z), .09, .08, steel, rot=rad(90, 0, 0))
    for sx in (-1, 1): cyl((sx * .3, 0, .98), .025, .7, steel, rot=rad(0, sx * 28, 0), bevel=0); ball((sx * .47, 0, 1.3), .07, steel)
    render("tvbot")

def alien():
    reset(2.7)
    skin = mat("#9be04a", rough=.3, coat=.5, sss=.4); eye = mat("#0c0f14", rough=.05, coat=1, spec=1)
    lathe([(0, -1.05), (.3, -.95), (.52, -.55), (.82, .1), (.9, .5), (.7, .88), (.3, 1.02), (0, 1.05)], skin)
    for sx in (-1, 1):
        ball((sx * .36, -.66, .22), (.27, .1, .17), eye, rot=rad(0, sx * 30, 0))
        ball((sx * .44, -.76, .3), (.05, .02, .035), WHITE())
        ball((sx * .05, -.62, -.38), .018, eye)
    ball((0, -.5, -.66), (.12, .03, .02), mat("#3d6a1a", rough=.4))
    render("alien")

def helmet():
    reset(2.7)
    shell = mat("#f1f3f6", rough=.3, coat=.6); visor = mat("#17306a", rough=.05, coat=1, spec=1, metal=.6); trim = mat("#3b8de0", rough=.3, coat=.4)
    ball((0, 0, 0), (1.0, .95, 1.0), shell)
    ball((0, -.42, .08), (.74, .6, .62), visor)
    ball((-.3, -.92, .3), (.16, .03, .08), WHITE(), rot=rad(0, 25, 0))
    torus((0, 0, -.82), .6, .14, trim)
    for sx in (-1, 1): cyl((sx * .98, 0, 0), .2, .14, trim, rot=rad(0, 90, 0))
    cyl((.55, 0, 1.05), .02, .5, trim, rot=rad(0, 15, 0), bevel=0); ball((.62, 0, 1.3), .06, mat("#ff5a4a", glow=3))
    render("helmet")

def hologram():
    reset(2.7)
    base = mat("#2a3442", rough=.3, metal=.8); beam = mat("#5ad8ff", glow=2.5, alpha=.35, trans=.8, rough=.1); fig = mat("#aef0ff", glow=4, alpha=.85)
    cyl((0, 0, -.95), .75, .18, base); torus((0, 0, -.86), .6, .04, mat("#5ad8ff", glow=5))
    lathe([(.55, -.84), (.95, .95)], beam)
    ball((0, 0, .48), .24, fig); lathe([(.0, .22), (.3, .1), (.36, -.5), (.0, -.52)], fig)
    for z in (-.3, .05, .4): torus((0, 0, z), .62 + (z + .84) * .2, .012, mat("#d8f8ff", glow=5))
    render("hologram")

def cyborg():
    reset(2.7)
    skin = mat("#f0c8a4", rough=.5, sss=.5); metal = mat("#8a94a2", rough=.25, metal=1, bump=.2, grain=30); red = mat("#ff3a2a", glow=6)
    ball((0, 0, 0), (.88, .8, .98), skin)
    bpy.ops.mesh.primitive_uv_sphere_add(segments=64, ring_count=32); o = bpy.context.object; o.scale = (.9, .82, 1.0); bpy.ops.object.transform_apply(scale=True)
    done(o, metal, 0)
    bpy.ops.mesh.primitive_cube_add(location=(-1.02, 0, 0)); k = bpy.context.object; k.hide_render = True; k.scale = (1, 2, 2)
    b = o.modifiers.new("c", "BOOLEAN"); b.object = k; b.operation = "DIFFERENCE"
    ball((-.32, -.72, .12), (.09, .05, .09), INK()); ball((-.35, -.76, .16), (.03, .015, .03), WHITE())
    torus((.34, -.74, .12), .15, .04, mat("#3a4048", rough=.3, metal=1), rot=rad(90, 0, 0)); ball((.34, -.74, .12), (.1, .05, .1), red)
    ball((-.2, -.74, -.42), (.16, .03, .03), mat("#a0522d", rough=.5))
    for z in (-.3, -.45, -.6): box((.4, -.66, z), (.3, .04, .05), mat("#3a4048", rough=.3, metal=1), bevel=.01)
    cyl((.9, 0, .1), .14, .12, metal, rot=rad(0, 90, 0))
    render("cyborg")

def planet():
    reset(2.8)
    p = mat("#8a6ae8", rough=.6, bump=.5, grain=6); ring = mat("#f2c9ff", rough=.4, coat=.4)
    ball((0, 0, 0), .78, p)
    bpy.ops.mesh.primitive_torus_add(major_radius=1.15, minor_radius=.13, major_segments=96, minor_segments=16, rotation=rad(18, 16, 0)); o = bpy.context.object
    o.scale = (1, 1, .12); done(o, ring, 0)
    for x, z, r in ((-1.0, .9, .1), (1.0, .8, .14), (.9, -.9, .08)): star((x, 0, z), r, WHITE(), depth=.04, points=4, inner=.3)
    render("planet")


# Places ----------------------------------------------------------------------------------------------------------

def joystick():
    reset(2.7)
    base = mat("#2b2f3a", rough=.4, coat=.3); red = mat("#e8324a", rough=.15, coat=.9, spec=.8); steel = mat("#cfd6de", rough=.2, metal=1)
    box((0, 0, -.72), (1.8, 1.2, .5), base, bevel=.12)
    cyl((-.3, 0, -.1), .07, .9, steel, rot=rad(0, -10, 0), bevel=0); ball((-.38, 0, .5), .32, red)
    ball((-.3, 0, -.48), (.26, .26, .1), mat("#14161c", rough=.6))
    for x, c in ((.4, "#f6c23a"), (.72, "#3b8de0")): cyl((x, -.2, -.44), .14, .1, mat(c, rough=.2, coat=.8))
    render("joystick")

def cathedral():
    reset(2.8)
    stone = mat("#b9a9d8", rough=.85, bump=.9, grain=40); roof = mat("#6a55a8", rough=.6, bump=.4, grain=60); glass = mat("#ffd65a", glow=3)
    box((0, 0, -.45), (1.0, .8, 1.1), stone, bevel=.03)
    cone((0, 0, .38), .72, .6, roof, verts=4, rot=rad(0, 0, 45))
    for sx in (-1, 1):
        box((sx * .72, 0, -.25), (.46, .6, 1.5), stone, bevel=.03)
        cone((sx * .72, 0, .9), .36, .85, roof, verts=4, rot=rad(0, 0, 45))
        box((sx * .72, -.31, .1), (.14, .03, .4), glass, bevel=.05)
    cyl((0, -.41, .0), .2, .04, glass, rot=rad(90, 0, 0)); box((0, -.41, -.72), (.3, .04, .56), mat("#4a3426", rough=.7), bevel=.1)
    render("cathedral")

def cave():
    reset(2.7)
    rock = mat("#8a6a50", rough=.95, bump=1.6, grain=7); dark = mat("#0d0a08", rough=1); moss = mat("#5a9a4a", rough=.9, bump=1, grain=40)
    ball((0, 0, -.35), (1.15, .85, .95), rock); ball((.5, .1, -.1), (.7, .7, .8), rock); ball((-.6, 0, -.5), (.6, .7, .6), rock)
    ball((0, -.62, -.52), (.45, .3, .52), dark)
    ball((-.2, -.2, .52), (.5, .4, .14), moss); ball((.6, -.2, .6), (.3, .3, .1), moss)
    box((0, 0, -1.15), (3, 2, .5), mat("#000000"), bevel=0).hide_render = True
    for sx in (-.2, .1): cone((sx, -.7, -.1), .05, .22, rock, rot=rad(180, 0, 0), verts=8)
    render("cave")

def jar():
    reset(2.7)
    glass = mat("#bfeee6", rough=.03, trans=.9, spec=1, coat=1, alpha=.55); lid = mat("#c9a03a", rough=.3, metal=1); fly = mat("#fff3a0", glow=6)
    lathe([(0, -1.0), (.62, -1.0), (.7, -.9), (.7, .35), (.52, .58), (.5, .7)], glass)
    cyl((0, 0, .8), .56, .24, lid)
    for x, z in ((-.2, -.3), (.25, .05), (0, -.65)): ball((x, -.1, z), .08, fly)
    ball((-.42, -.56, .0), (.05, .02, .4), WHITE())
    render("jar")

def deskphone():
    reset(2.7)
    body = mat("#e8702e", rough=.25, coat=.7); dark = mat("#2a1c14", rough=.4); dial = mat("#f6f0e2", rough=.3, coat=.5)
    lathe([(0, -.8), (.95, -.8), (.98, -.7), (.7, -.1), (.5, .1), (0, .12)], body)
    cyl((0, -.62, -.36), .34, .08, dial, rot=rad(62, 0, 0))
    for i in range(8):
        a = i / 8 * math.tau; ball((math.cos(a) * .22, -.66 - math.sin(a) * .02, -.36 + math.sin(a) * .2), .04, dark)
    for sx in (-1, 1): cyl((sx * .4, 0, .25), .08, .3, body); ball((sx * .78, 0, .38), (.3, .26, .2), body)
    ball((0, 0, .5), (.8, .17, .13), body)
    render("deskphone")

def gramophone():
    reset(2.8)
    wood = mat("#7a4a2a", rough=.5, bump=.4, grain=30, coat=.3); brass = mat("#e0b04a", rough=.22, metal=1); vinyl = mat("#15151a", rough=.25, coat=.6)
    box((-.15, 0, -.82), (1.5, 1.2, .42), wood, bevel=.06)
    cyl((-.15, 0, -.58), .58, .04, vinyl); cyl((-.15, 0, -.55), .16, .03, mat("#e8452f", rough=.4))
    lathe([(.07, 0), (.1, .5), (.3, .95), (.7, 1.3), (.9, 1.38)], brass, at=(-.5, .2, -.45), rot=rad(0, 52, 0))
    cyl((-.52, .2, -.5), .05, .25, brass)
    render("gramophone")

def stadium():  # the announcer's microphone
    reset(2.8)
    steel = mat("#cfd6de", rough=.2, metal=1); mesh_ = mat("#8a94a2", rough=.35, metal=1, bump=2.5, grain=90); dark = mat("#22262e", rough=.4)
    ball((0, 0, .45), (.52, .42, .68), mesh_)
    for z in (.2, .45, .7): torus((0, 0, z), .5 if z == .45 else .46, .035, steel)
    arc((0, 0, .45), .72, .05, -160, -20, steel)
    cyl((0, 0, -.5), .06, .5, steel, bevel=0); cyl((0, 0, -.82), .5, .14, dark, bevel=.04)
    box((0, -.38, -.28), (.62, .08, .24), mat("#e2452f", rough=.3, coat=.5), bevel=.04); box((0, -.43, -.28), (.4, .02, .06), mat("#fff6d0", glow=3), bevel=.01)
    render("stadium")

def underwater():  # a fishbowl
    reset(2.7)
    glass = mat("#d8f4ff", rough=.03, trans=.95, coat=1, spec=1, alpha=.35); water = mat("#3ba8e8", rough=.08, coat=.8, sss=.6)
    fish = mat("#ff8a2a", rough=.3, coat=.6); sand = mat("#f0d9a0", rough=.9, bump=1, grain=90); weed = mat("#3fae5a", rough=.5, sss=.4)
    ball((0, 0, -.05), .98, glass); torus((0, 0, .8), .52, .07, mat("#eaf8ff", rough=.05, coat=1))
    bpy.ops.mesh.primitive_uv_sphere_add(segments=64, ring_count=32, location=(0, 0, -.05)); o = bpy.context.object; o.scale = (.9, .9, .9); bpy.ops.object.transform_apply(scale=True); done(o, water, 0)
    bpy.ops.mesh.primitive_cube_add(location=(0, 0, 1.4)); k = bpy.context.object; k.hide_render = True
    b = o.modifiers.new("c", "BOOLEAN"); b.object = k; b.operation = "DIFFERENCE"
    ball((.05, -.9, -.12), (.32, .1, .2), fish); cone((.46, -.9, -.12), .18, .26, fish, rot=rad(0, -90, 0), verts=3)
    ball((-.1, -.99, -.06), .04, INK()); ball((.05, -.9, .1), (.12, .03, .08), fish)
    ball((0, -.5, -.78), (.6, .4, .14), sand)
    for x, h in ((-.5, .5), (-.36, .34)): ball((x, -.72, -.6 + h / 2), (.05, .03, h / 2), weed, rot=rad(0, -8, 0))
    for x, z, r in ((-.42, .22, .07), (-.3, .42, .05), (-.4, .56, .035)): ball((x, -.86, z), r, mat("#ffffff", rough=.05, coat=1, glow=.6))
    ball((-.45, -.86, .4), (.06, .02, .2), WHITE(), rot=rad(0, 25, 0))
    render("underwater")

def walkie():
    reset(2.7)
    body = mat("#3a4a3e", rough=.5, bump=.4, grain=100); grille = mat("#1a211c", rough=.7, bump=1.5, grain=160); g = mat("#9dff7a", glow=3)
    box((0, 0, -.2), (.95, .5, 1.6), body, bevel=.1)
    cyl((-.26, 0, .95), .07, .9, mat("#20261f", rough=.5), bevel=.02); cyl((.22, 0, .68), .12, .2, mat("#20261f", rough=.4))
    box((0, -.26, -.5), (.68, .04, .66), grille, bevel=.05); box((0, -.26, .2), (.6, .04, .3), g, bevel=.04)
    box((-.5, 0, .1), (.08, .3, .4), mat("#e8702e", rough=.4), bevel=.03)
    render("walkie")

# Silly -----------------------------------------------------------------------------------------------------------

def choir():
    reset(2.7)
    for x, y, z, c, s in ((-.6, .3, .1, "#3b8de0", .8), (.6, .3, .1, "#e85aa0", .8), (0, -.1, -.15, "#f6c23a", 1.0)):
        robe = mat(c, rough=.7, bump=.4, grain=200); skin = mat("#f0c8a4", rough=.5, sss=.5)
        lathe([(0, -.9 * s), (.5 * s, -.9 * s), (.42 * s, -.2 * s), (.2 * s, .0), (0, .02)], robe, at=(x, y, z))
        ball((x, y, z + .32 * s), .32 * s, skin)
        ball((x, y - .3 * s, z + .24 * s), (.09 * s, .04 * s, .11 * s), mat("#5a2a2a", rough=.5))
        for sx in (-1, 1): ball((x + sx * .12 * s, y - .29 * s, z + .4 * s), .03 * s, INK())
    for x, z in ((-1.0, .95), (1.0, 1.0)): 
        ball((x, 0, z), (.1, .06, .08), mat("#ffffff", glow=2)); cyl((x + .09, 0, z + .16), .015, .32, mat("#ffffff", glow=2), bevel=0)
    render("choir")

def arc(at, R, r, a0, a1, m, n=48, seg=16):
    vs, fs = [], []
    for i in range(n + 1):
        a = math.radians(a0 + (a1 - a0) * i / n); c = Vector((math.cos(a) * R, 0, math.sin(a) * R))
        for k in range(seg):
            b = k / seg * math.tau; vs.append(tuple(c + Vector((math.cos(a), 0, math.sin(a))) * math.cos(b) * r + Vector((0, 1, 0)) * math.sin(b) * r))
    for i in range(n):
        for k in range(seg): fs.append([i * seg + k, i * seg + (k + 1) % seg, (i + 1) * seg + (k + 1) % seg, (i + 1) * seg + k])
    me = bpy.data.meshes.new("a"); me.from_pydata(vs, [], fs); me.update(); o = bpy.data.objects.new("a", me)
    bpy.context.scene.collection.objects.link(o); o.location = at; done(o, m, 1)
    for a in (a0, a1):
        t = math.radians(a); ball((at[0] + math.cos(t) * R, at[1], at[2] + math.sin(t) * R), r, m)

def echo():
    reset(3.3)
    ball((-.85, 0, 0), .26, mat("#f6f2e6", rough=.2, coat=.7))
    for R, c in ((.62, "#1fa89a"), (1.08, "#3fd0c0"), (1.54, "#9af0e4")):
        arc((-.85, 0, 0), R, .1, -42, 42, mat(c, rough=.25, coat=.6))
    render("echo")

def balloon():
    reset(2.7)
    rub = mat("#f0508a", rough=.12, coat=.9, sss=.3, spec=.8)
    lathe([(0, -.48), (.07, -.5), (.1, -.4), (.42, -.05), (.72, .45), (.66, .9), (.36, 1.15), (0, 1.2)], rub, at=(0, 0, -.25))
    cone((0, 0, -.8), .1, .14, rub)
    pts = [(0, -.85), (.08, -1.0), (-.06, -1.15), (.05, -1.3)]
    for (x0, z0), (x1, z1) in zip(pts, pts[1:]):
        L = math.hypot(x1 - x0, z1 - z0); cyl(((x0 + x1) / 2, 0, (z0 + z1) / 2), .012, L, mat("#f3efe6"), rot=(0, math.atan2(x1 - x0, z1 - z0), 0), bevel=0)
    ball((-.3, -.52, .5), (.1, .03, .18), WHITE(), rot=rad(0, 20, 0))
    render("balloon")

def snail():
    reset(2.7)
    body = mat("#c8d86a", rough=.25, coat=.7, sss=.5); shell = mat("#d98a3a", rough=.3, coat=.5, bump=.3, grain=20)
    ball((0, 0, -.7), (1.15, .4, .24), body); ball((-.85, 0, -.35), (.3, .28, .42), body)
    for sy in (-1, 1): cyl((-.95, sy * .12, .18), .03, .46, body, rot=rad(sy * -12, -12, 0), bevel=0); ball((-1.0, sy * .17, .42), .08, body); ball((-1.05, sy * .17 - .04, .44), .035, INK())
    ball((.2, 0, -.05), (.72, .34, .72), shell)
    for r in (.5, .28): torus((.2, -.3 - (0.5 - r) * .1, -.05), r, .05, mat("#a8602a", rough=.4), rot=rad(90, 0, 0))
    render("snail")

def jelly():
    reset(2.7)
    j = mat("#f4d23a", rough=.05, trans=.6, coat=1, sss=.8, spec=1); plate = mat("#f6f2ea", rough=.2, coat=.7)
    def push(a, z): return 1 + .08 * math.cos(a * 8) * (1 - max(0, z))
    prof = [(.95, -.6), (.9, -.2), (.74, .3), (.55, .62), (.3, .74), (0, .76)]; vs, fs, seg = [], [], 96
    for r, z in prof:
        for k in range(seg):
            a = k / seg * math.tau; rr = r * push(a, z); vs.append((math.cos(a) * rr + .1 * (z + .6), math.sin(a) * rr, z))
    for i in range(len(prof) - 1):
        for k in range(seg): fs.append([i * seg + k, i * seg + (k + 1) % seg, (i + 1) * seg + (k + 1) % seg, (i + 1) * seg + k])
    fs.append(list(range(seg))[::-1])
    me = bpy.data.meshes.new("j"); me.from_pydata(vs, [], fs); me.update(); o = bpy.data.objects.new("j", me); bpy.context.scene.collection.objects.link(o); done(o, j, 1)
    cyl((0, 0, -.68), 1.2, .1, plate, bevel=.04)
    for sx in (-1, 1):
        for i in range(2): ball((sx * (1.25 + i * .12), 0, .1 + i * .3), (.03, .03, .2), mat("#ffffff", glow=1.5), rot=rad(0, sx * 20, 0))
    render("jelly")

# Seasonal --------------------------------------------------------------------------------------------------------

def elf():  # an elf hat with ears
    reset(2.7)
    green = mat("#2fae5a", rough=.8, bump=.6, grain=220); red = mat("#e2452f", rough=.8, bump=.6, grain=220); skin = mat("#f0c8a4", rough=.5, sss=.5)
    ball((0, 0, -.45), (.78, .7, .6), skin)
    for sx in (-1, 1): cone((sx * .92, 0, -.35), .2, .6, skin, rot=rad(0, sx * 65, 0), sub=1); ball((sx * .26, -.64, -.4), .06, INK()); ball((sx * .45, -.55, -.58), (.1, .03, .06), mat("#f49ab2", rough=.6))
    ball((0, -.66, -.66), (.16, .03, .03), mat("#a0522d", rough=.5))
    lathe([(.8, -.2), (.72, .0), (.5, .4), (.25, .8), (0, 1.1)], green, at=(0, 0, -.1))
    torus((0, 0, -.2), .78, .13, red); ball((.12, 0, 1.03), .15, mat("#ffd65a", rough=.2, metal=.7))
    render("elf")

def pumpkin():
    reset(2.7)
    skin = mat("#f08a1e", rough=.35, coat=.3, sss=.3); g = mat("#ffe27a", glow=6); stem = mat("#4a7a2a", rough=.7, bump=.6, grain=40)
    for i in range(7):
        a = i / 7 * math.tau; ball((math.cos(a) * .42, math.sin(a) * .36, -.1), (.6, .55, .8), skin)
    cyl((.04, 0, .78), .1, .34, stem, rot=rad(0, 14, 0), bevel=.03)
    for sx in (-1, 1): cone((sx * .34, -.93, .12), .17, .06, g, rot=rad(90, 0, 0), verts=3)
    ball((0, -.95, -.32), (.46, .04, .12), g)
    for x in (-.2, .12): box((x, -.99, -.25), (.12, .04, .12), skin, bevel=.01)
    render("pumpkin")

def skull():
    reset(2.7)
    bone = mat("#efe8d6", rough=.6, bump=.3, grain=50, sss=.2); dark = mat("#14101a", rough=.8)
    ball((0, 0, .12), (.92, .85, .85), bone); box((0, -.2, -.62), (.9, .7, .5), bone, bevel=.16)
    for sx in (-1, 1): ball((sx * .34, -.7, .05), (.22, .14, .25), dark, rot=rad(0, sx * -12, 0))
    cone((0, -.82, -.28), .1, .2, dark, verts=3, rot=rad(0, 0, 0))
    for i in range(5): box((-.32 + i * .16, -.56, -.72), (.02, .06, .3), dark, bevel=0)
    render("skull")

def snowman():
    reset(2.8)
    snow = mat("#f7fbff", rough=.7, sss=.6, bump=.5, grain=70); coal = mat("#1c1c22", rough=.5); carrot = mat("#f08a1e", rough=.5)
    ball((0, 0, -.55), .72, snow); ball((0, 0, .38), .52, snow)
    for sx in (-1, 1): ball((sx * .2, -.46, .5), .06, coal)
    cone((0, -.68, .36), .08, .4, carrot, rot=rad(90, 0, 0))
    for i in range(3): ball((0, -.7, -.3 - i * .22), .06, coal)
    torus((0, 0, .02), .42, .12, mat("#e2452f", rough=.8, bump=.6, grain=220)); box((.3, -.4, -.25), (.2, .1, .5), mat("#e2452f", rough=.8, bump=.6, grain=220), bevel=.04, rot=rad(0, -10, 0))
    cyl((0, 0, .84), .55, .06, coal); cyl((0, 0, 1.08), .36, .46, coal)
    render("snowman")

def vampire():
    reset(2.7)
    skin = mat("#dfe6ee", rough=.4, sss=.5); hair = mat("#15121a", rough=.3, coat=.5); cape = mat("#b01e2e", rough=.5, coat=.2); fang = mat("#ffffff", rough=.2, coat=.6)
    for sx in (-1, 1):
        cone((sx * .7, .35, -.35), .55, 1.3, cape, rot=rad(0, sx * 20, 0), sub=1)
        ball((sx * .2, -.2, -.98), (.3, .2, .16), mat("#17121c", rough=.5))
    ball((0, -.3, -.98), .1, cape)
    ball((0, 0, 0), (.7, .66, .82), skin); ball((0, .14, .3), (.74, .68, .66), hair)
    cone((0, -.5, .5), .22, .4, hair, rot=rad(200, 0, 0), verts=3)
    for sx in (-1, 1):
        ball((sx * .26, -.62, .02), (.1, .04, .06), mat("#c01e2e", glow=1.5)); cone((sx * .14, -.62, -.44), .045, .18, fang, rot=rad(180, 0, 0))
        ball((sx * .28, -.58, .16), (.2, .06, .04), hair, rot=rad(0, sx * 20, 0))
    ball((0, -.64, -.35), (.26, .04, .04), mat("#5a1420", rough=.4))
    render("vampire")

def wolf():
    reset(2.7)
    fur = _fur("#7b828e", 90); light = _fur("#dfe3e8", 110)
    ball((0, 0, .05), (.92, .8, .85), fur)
    for sx in (-1, 1):
        cone((sx * .55, .05, .88), .28, .62, fur, rot=rad(0, sx * 18, 0), sub=1); cone((sx * .55, -.06, .84), .15, .4, _fur("#3a3e48"), rot=rad(0, sx * 18, 0), sub=1)
        ball((sx * .34, -.7, .16), (.13, .05, .08), mat("#ffd23a", glow=2.5), rot=rad(0, sx * 22, 0)); ball((sx * .34, -.74, .16), (.04, .03, .07), INK())
        ball((sx * .62, -.3, -.35), (.4, .3, .4), light)
        cone((sx * .16, -.98, -.5), .04, .16, mat("#ffffff", rough=.3), rot=rad(180, 0, 0))
    ball((0, -.7, -.28), (.36, .5, .32), light); ball((0, -1.16, -.16), (.14, .09, .1), mat("#1c1a1e", rough=.3, coat=.6))
    ball((0, -.95, -.44), (.26, .1, .03), mat("#2a1c20", rough=.5))
    render("wolf")

# Heroes & Villains -----------------------------------------------------------------------------------------------

def knight():
    reset(2.7)
    steel = mat("#b8c2cc", rough=.25, metal=1, bump=.15, grain=30); dark = mat("#0f1114", rough=.8); plume = mat("#e2452f", rough=.8, bump=1, grain=30); brass = mat("#e0b04a", rough=.25, metal=1)
    lathe([(0, -1.0), (.7, -1.0), (.78, -.3), (.74, .4), (.5, .82), (0, .95)], steel)
    box((0, -.7, .02), (1.0, .2, .12), dark, bevel=.03); box((0, -.72, -.4), (.1, .2, .8), dark, bevel=.02)
    torus((0, 0, -.98), .72, .07, brass); box((0, -.76, .02), (1.2, .04, .03), brass, bevel=0)
    for i in range(5): ball((0, .1 + i * .16, .95 - i * i * .05), (.12, .2, .32 - i * .02), plume)
    for sx in (-1, 1):
        for i in range(3): ball((sx * .28, -.76, -.3 - i * .15), .03, dark)
    render("knight")

def popcorn():
    reset(2.7)
    red = mat("#e2452f", rough=.5); white = mat("#fbf7ee", rough=.5); corn = mat("#fff1c0", rough=.7, sss=.5, bump=.6, grain=30)
    n = 16
    for i in range(n):
        a0, a1 = i / n * math.tau, (i + 1) / n * math.tau; vs = []
        for a in (a0, a1):
            for r, z in ((.5, -1.0), (.78, .25)): vs.append((math.cos(a) * r, math.sin(a) * r, z))
        me = bpy.data.meshes.new("p"); me.from_pydata(vs + [(0, 0, -1.0)], [], [[0, 2, 3, 1], [0, 4, 2]]); me.update(); o = bpy.data.objects.new("p", me)
        bpy.context.scene.collection.objects.link(o); o.data.materials.append(red if i % 2 else white)
    import random; random.seed(4)
    for i in range(46):
        a = random.random() * math.tau; r = random.random() ** .5 * .68; z = .3 + random.random() * .5 * (1 - r)
        ball((math.cos(a) * r, math.sin(a) * r, z), (.17 + random.random() * .07, .16, .15), corn if i % 6 else mat("#ffe27a", rough=.6, sss=.5))
    render("popcorn")

def heromask():  # a hero: cowl, white eyes, cape collar
    reset(2.7)
    skin = mat("#f0c8a4", rough=.5, sss=.5); cowl = mat("#2a6ae0", rough=.3, coat=.6); cape = mat("#e2452f", rough=.55, coat=.2); gold = mat("#ffd23a", rough=.25, metal=.7)
    for sx in (-1, 1): cone((sx * .62, .35, -.55), .5, 1.0, cape, rot=rad(0, sx * 24, 0), sub=1)
    ball((0, 0, -.05), (.74, .68, .84), skin)
    bpy.ops.mesh.primitive_uv_sphere_add(segments=64, ring_count=32, location=(0, 0, -.03)); o = bpy.context.object; o.scale = (.77, .71, .87); bpy.ops.object.transform_apply(scale=True); done(o, cowl, 0)
    bpy.ops.mesh.primitive_cube_add(location=(0, -1.0, -1.08)); k = bpy.context.object; k.hide_render = True; k.scale = (1, 1, 1)
    b = o.modifiers.new("c", "BOOLEAN"); b.object = k; b.operation = "DIFFERENCE"
    for sx in (-1, 1):
        ball((sx * .27, -.66, .1), (.19, .06, .1), WHITE(), rot=rad(0, sx * -16, 0))
        cone((sx * .5, .05, .8), .14, .42, cowl, rot=rad(0, sx * 14, 0), sub=1)
    ball((0, -.66, -.42), (.2, .04, .035), mat("#a0522d", rough=.5)); ball((.12, -.66, -.4), (.05, .03, .03), mat("#a0522d", rough=.5))
    star((0, -.6, .5), .13, gold, depth=.04)
    render("heromask")

def villain():
    reset(2.7)
    hat = mat("#2a2238", rough=.6, bump=.4, grain=200); band = mat("#8a3ad8", rough=.4, coat=.3); skin = mat("#e8d2bc", rough=.5, sss=.4); tash = mat("#17121c", rough=.4, coat=.3)
    ball((0, 0, -.42), (.68, .62, .62), skin)
    cyl((0, 0, .1), .98, .08, hat, bevel=.03); cyl((0, 0, .62), .58, 1.0, hat, bevel=.05); torus((0, 0, .2), .6, .07, band)
    for sx in (-1, 1):
        ball((sx * .26, -.58, -.28), (.09, .04, .05), mat("#ffffff", glow=2), rot=rad(0, sx * 25, 0)); ball((sx * .24, -.6, -.29), (.035, .03, .04), INK())
        ball((sx * .27, -.55, -.18), (.17, .06, .04), tash, rot=rad(0, sx * 28, 0))
        ball((sx * .22, -.6, -.62), (.22, .06, .06), tash, rot=rad(0, sx * -18, 0)); ball((sx * .44, -.56, -.56), (.06, .05, .1), tash, rot=rad(0, sx * 30, 0))
    render("villain")

ALL = {k: v for k, v in list(globals().items()) if callable(v) and getattr(v, "__module__", "") == "__main__"
       and not k.startswith("_") and k not in ("lin", "reset", "mat", "done", "ball", "box", "cyl", "torus", "lathe", "render",
                                               "cone", "flat", "rad", "eyes", "arrow", "WHITE", "INK", "star", "arc")}
for name in (WANT or ALL):
    ALL[name]()
