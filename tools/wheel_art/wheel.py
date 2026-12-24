"""Lucky Leaf Wheel's art, drawn in Blender (bpy 5.3, Cycles): our own models, nothing from outside.

    python tools/wheel_art/wheel.py OUTDIR     (a Python 3.13 venv with `pip install bpy==5.3.1`)

Writes wedges.png (the 24 lacquered wedges in white: the plugin tints each one), top.png (brass pegs and the hub) and
rim.png (the walnut rim, bulbs and leaf pointer, which stay still). Shrink them to 760 px webp for
src/sprigcast/store/assets/wheel_puzzle/, and lift wedges so its flat lacquer is near white (about 238).
tiles.py beside this draws the board's two tiles."""
import bpy, bmesh, math, sys, os
from mathutils import Vector
OUT = sys.argv[-1]; os.makedirs(OUT, exist_ok=True)
N = 24
WHITE = True
COLS = ["#2fae5a", "#f4c03c", "#ee4f82", "#2f9be6", "#9a62e0", "#ff8a2a"]
SPECIAL = {0: "#221915", 12: "#f6efe0", 6: "#e8c25a", 18: "#221915", 22: "#3fd6c4"}

def lin(h):
    h = h.lstrip('#'); c = [int(h[i:i+2], 16)/255 for i in (0, 2, 4)]
    return [x/12.92 if x <= .04045 else ((x+.055)/1.055)**2.4 for x in c]

def mat(name, col, rough=.4, coat=0, metal=0, spec=.5, bump=0, grain=40, wood=False):
    m = bpy.data.materials.new(name); m.use_nodes = True; nt = m.node_tree
    b = next(n for n in nt.nodes if n.type == 'BSDF_PRINCIPLED')
    b.inputs['Base Color'].default_value = (*lin(col), 1); b.inputs['Roughness'].default_value = rough
    b.inputs['Metallic'].default_value = metal; b.inputs['Specular IOR Level'].default_value = spec
    b.inputs['Coat Weight'].default_value = coat; b.inputs['Coat Roughness'].default_value = .08
    tc = nt.nodes.new('ShaderNodeTexCoord')
    if wood:
        w = nt.nodes.new('ShaderNodeTexWave'); w.wave_type = 'RINGS'; w.inputs['Scale'].default_value = 3
        w.inputs['Distortion'].default_value = 6; w.inputs['Detail'].default_value = 4
        r = nt.nodes.new('ShaderNodeValToRGB'); r.color_ramp.elements[0].color = (*[x*.55 for x in lin(col)], 1)
        r.color_ramp.elements[1].color = (*lin(col), 1)
        nt.links.new(tc.outputs['Object'], w.inputs['Vector']); nt.links.new(w.outputs[0], r.inputs[0])
        nt.links.new(r.outputs[0], b.inputs['Base Color'])
    if bump:
        n = nt.nodes.new('ShaderNodeTexNoise'); n.inputs['Scale'].default_value = grain
        u = nt.nodes.new('ShaderNodeBump'); u.inputs['Strength'].default_value = bump; u.inputs['Distance'].default_value = .004
        nt.links.new(tc.outputs['Object'], n.inputs['Vector']); nt.links.new(n.outputs[0], u.inputs['Height'])
        nt.links.new(u.outputs[0], b.inputs['Normal'])
    return m

def obj(name, me, m):
    o = bpy.data.objects.new(name, me); bpy.context.collection.objects.link(o); o.data.materials.append(m); return o

def bevel(o, w=.012, seg=4):
    md = o.modifiers.new("b", 'BEVEL'); md.width = w; md.segments = seg; md.limit_method = 'ANGLE'
    for p in o.data.polygons: p.use_smooth = True

def wedge(i, r0=.20, r1=.955, h=.05, gap=.004):
    a0 = 2*math.pi*i/N + gap*2; a1 = 2*math.pi*(i+1)/N - gap*2
    bm = bmesh.new(); steps = 10; top = []; bot = []
    pts = [(r0*math.cos(a0+(a1-a0)*k/steps), r0*math.sin(a0+(a1-a0)*k/steps)) for k in range(steps+1)]
    pts += [(r1*math.cos(a1-(a1-a0)*k/steps), r1*math.sin(a1-(a1-a0)*k/steps)) for k in range(steps+1)]
    for x, y in pts: top.append(bm.verts.new((x, y, h))); bot.append(bm.verts.new((x, y, 0)))
    bm.faces.new(top); bm.faces.new(list(reversed(bot)))
    n = len(pts)
    for k in range(n): bm.faces.new((bot[k], bot[(k+1) % n], top[(k+1) % n], top[k]))
    me = bpy.data.meshes.new(f"w{i}"); bm.to_mesh(me); bm.free()
    col = '#f4f1ea' if WHITE else SPECIAL.get(i, COLS[i % len(COLS)])
    o = obj(f"w{i}", me, mat(f"m{i}", col, rough=.32, coat=.55, bump=.08, grain=90)); bevel(o, .01, 3)
    return o

def scene(size=1400):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    s = bpy.context.scene; s.render.engine = 'CYCLES'; s.cycles.samples = 48; s.cycles.use_denoising = True
    s.render.resolution_x = s.render.resolution_y = size; s.render.film_transparent = True
    s.view_settings.view_transform = 'AgX'; s.view_settings.look = 'AgX - Punchy'
    w = bpy.data.worlds.new("w"); s.world = w; w.use_nodes = True
    w.node_tree.nodes['Background'].inputs[0].default_value = (.5, .5, .5, 1); w.node_tree.nodes['Background'].inputs[1].default_value = .12
    cam = bpy.data.cameras.new("c"); cam.type = 'ORTHO'; cam.ortho_scale = 2.34
    c = bpy.data.objects.new("c", cam); s.collection.objects.link(c); c.location = (0, 0, 5); s.camera = c
    return s

def light(name, loc, power, size, col=(1, .97, .92)):
    l = bpy.data.lights.new(name, 'AREA'); l.energy = power; l.size = size; l.color = col
    o = bpy.data.objects.new(name, l); bpy.context.collection.objects.link(o); o.location = loc
    o.rotation_euler = (Vector((0, 0, 0)) - Vector(loc)).to_track_quat('-Z', 'Y').to_euler()

def ring_mesh(name, r0, r1, z0, z1, m, seg=192):
    bpy.ops.mesh.primitive_cylinder_add(vertices=seg, radius=r1, depth=z1-z0, location=(0, 0, (z0+z1)/2))
    o = bpy.context.object; o.name = name
    bpy.ops.mesh.primitive_cylinder_add(vertices=seg, radius=r0, depth=(z1-z0)*3, location=(0, 0, (z0+z1)/2))
    cut = bpy.context.object; md = o.modifiers.new("x", 'BOOLEAN'); md.object = cut; md.operation = 'DIFFERENCE'
    bpy.context.view_layer.objects.active = o; bpy.ops.object.modifier_apply(modifier="x"); bpy.data.objects.remove(cut)
    o.data.materials.clear(); o.data.materials.append(m); bevel(o, .012, 4); return o

def disc(part):
    s = scene(); light("top", (0, 0, 6), 160, 9)        # soft, round light: the disc turns, its light must not
    held = []
    bpy.ops.mesh.primitive_cylinder_add(vertices=192, radius=.97, depth=.03, location=(0, 0, -.016))
    base = bpy.context.object; base.data.materials.append(mat("base", "#3a2a1c", wood=True, rough=.5)); held.append(base)
    for i in range(N): held.append(wedge(i))
    brass = mat("brass", "#d8aa55", rough=.22, metal=1); tops = []
    for i in range(N):                                     # pegs on every line between wedges
        a = 2*math.pi*i/N
        bpy.ops.mesh.primitive_cylinder_add(vertices=32, radius=.018, depth=.09, location=(.93*math.cos(a), .93*math.sin(a), .09))
        p = bpy.context.object; p.data.materials.append(brass); bevel(p, .008, 4); tops.append(p)
    tops.append(ring_mesh("hubring", .17, .215, 0, .08, brass))
    bpy.ops.mesh.primitive_uv_sphere_add(segments=96, ring_count=48, radius=.18, location=(0, 0, -.06)); d = bpy.context.object
    d.scale = (1, 1, .55); d.data.materials.append(mat("dome", "#6b4126", wood=True, rough=.3, coat=.6)); tops.append(d)
    for p in d.data.polygons: p.use_smooth = True
    bm = bmesh.new(); out = []
    for k in range(25):
        t = k/24; out.append((.075*math.sin(math.pi*t)**.85, .13 - .26*t))
    outline = out + [(-x, y) for x, y in reversed(out[1:-1])]
    vt = [bm.verts.new((x, y, .055)) for x, y in outline]; vb = [bm.verts.new((x, y, .035)) for x, y in outline]
    bm.faces.new(vt); bm.faces.new(list(reversed(vb)))
    for k in range(len(vt)): bm.faces.new((vb[k], vb[(k+1) % len(vb)], vt[(k+1) % len(vt)], vt[k]))
    me = bpy.data.meshes.new("hl"); bm.to_mesh(me); bm.free()
    hl = obj("hl", me, brass); hl.rotation_euler = (0, 0, math.radians(30)); bevel(hl, .008, 4)
    md = hl.modifiers.new("s", 'SUBSURF'); md.levels = md.render_levels = 2; tops.append(hl)
    if part == "wedges":
        for o in tops: o.hide_render = True
    else:
        for o in held: o.is_holdout = True
    s.render.filepath = f"{OUT}/{part}.png"; bpy.ops.render.render(write_still=True)

def still():
    s = scene(); light("key", (-3, 3, 5), 260, 3); light("fill", (3, -2, 4), 60, 5); light("rim", (0, 4, 1.5), 60, 2)
    walnut = mat("walnut", "#4a2e1b", wood=True, rough=.35, coat=.45); brass = mat("brass", "#d8aa55", rough=.2, metal=1)
    ring_mesh("rim", .955, 1.10, -.02, .07, walnut); ring_mesh("lip", .95, .975, -.02, .085, brass)
    for i in range(48):                                    # little brass bulbs round the rim
        a = 2*math.pi*(i+.5)/48
        bpy.ops.mesh.primitive_uv_sphere_add(segments=24, ring_count=12, radius=.016, location=(1.035*math.cos(a), 1.035*math.sin(a), .075))
        b = bpy.context.object; b.data.materials.append(mat(f"bulb{i}", "#fff2c8", rough=.1, spec=.8))
        nt = b.data.materials[0].node_tree; bs = next(n for n in nt.nodes if n.type == 'BSDF_PRINCIPLED')
        bs.inputs['Emission Color'].default_value = (1, .85, .5, 1); bs.inputs['Emission Strength'].default_value = 2.5
    # pointer: a green leaf, glossy, at the top
    bm = bmesh.new(); pts = []
    for k in range(25):
        t = k/24; y = 1.13 - .3*t; w = .07*math.sin(math.pi*t)**.8
        pts.append((w, y))
    outline = pts + [(-x, y) for x, y in reversed(pts[1:-1])]
    vt = [bm.verts.new((x, y, .14)) for x, y in outline]; vb = [bm.verts.new((x, y, .11)) for x, y in outline]
    bm.faces.new(vt); bm.faces.new(list(reversed(vb)))
    for k in range(len(vt)): bm.faces.new((vb[k], vb[(k+1) % len(vb)], vt[(k+1) % len(vt)], vt[k]))
    me = bpy.data.meshes.new("leaf"); bm.to_mesh(me); bm.free()
    leaf = obj("leaf", me, mat("leafm", "#3aa35a", rough=.28, coat=.4, bump=.15, grain=60)); bevel(leaf, .012, 4)
    md = leaf.modifiers.new("s", 'SUBSURF'); md.levels = 2; md.render_levels = 2
    bpy.ops.mesh.primitive_cylinder_add(vertices=48, radius=.035, depth=.06, location=(0, 1.1, .14)); bpy.context.object.data.materials.append(brass); bevel(bpy.context.object, .01, 4)
    s.render.filepath = f"{OUT}/rim.png"; bpy.ops.render.render(write_still=True)

disc("wedges"); disc("top"); still()
