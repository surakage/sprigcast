"""Letter Race's Garden pictures, in the finish the streamer approved (real light and materials, no outlines).

    python tools/letter_race/render.py board 1280 board.png
    python tools/letter_race/render.py coin B B.png         (one for each letter)
    python tools/letter_race/render.py slip paper|brass slip.png

Needs Blender as a module (pip install bpy==5.3.1, Python 3.13) and, in the folder named by WOOD (default
/tmp/lr/ph), Poly Haven's Black Walnut Veneer 01 at 2k (diff, nor_gl, rough jpg): see SOURCES.md. Then pack.py.
"""
import sys, math, bpy
from mathutils import Vector
what, arg, out = sys.argv[1], sys.argv[2], sys.argv[3]
import os
from pathlib import Path
FONT = str(Path(__file__).resolve().parents[2] / "src" / "sprigcast" / "data" / "fonts" / "Nunito-Black.ttf")
import json
LOOK = json.loads(os.environ.get("LOOK", "{}"))  # other woods, cloths and metals: see the office notes
PH = os.environ.get("WOOD", "/tmp/lr/ph") + "/" + LOOK.get("wood", "black_walnut_veneer_01") + "_%s_2k.jpg"
bpy.ops.wm.read_factory_settings(use_empty=True)
s = bpy.context.scene
s.render.engine = "CYCLES"; s.cycles.samples = 96; s.cycles.use_denoising = True; s.cycles.max_bounces = 6
s.render.film_transparent = True; s.view_settings.view_transform = "Standard"
w = bpy.data.worlds.new("w"); s.world = w; w.use_nodes = True
nt = w.node_tree; bg = nt.nodes["Background"]
tc = nt.nodes.new("ShaderNodeTexCoord"); sep = nt.nodes.new("ShaderNodeSeparateXYZ"); ramp = nt.nodes.new("ShaderNodeValToRGB")
mr = nt.nodes.new("ShaderNodeMapRange"); mr.inputs["From Min"].default_value = -1
nt.links.new(tc.outputs["Generated"], sep.inputs[0]); nt.links.new(sep.outputs["Y"], mr.inputs["Value"]); nt.links.new(mr.outputs[0], ramp.inputs[0])
e = ramp.color_ramp.elements; e[0].position = .2; e[0].color = (.10, .13, .18, 1); e[1].position = .8; e[1].color = (1, .95, .86, 1)
nt.links.new(ramp.outputs[0], bg.inputs[0]); bg.inputs[1].default_value = .22

def area(loc, size, power, col):
    l = bpy.data.lights.new("a", "AREA"); l.size = size; l.energy = power; l.color = col
    ob = bpy.data.objects.new("a", l); s.collection.objects.link(ob); ob.location = loc
    ob.rotation_euler = (-Vector(loc)).to_track_quat('-Z', 'Y').to_euler()

def camera(width, height, px_w):
    s.render.resolution_x = px_w; s.render.resolution_y = round(px_w * height / width)
    cd = bpy.data.cameras.new("c"); cd.type = "ORTHO"; cd.ortho_scale = max(width, height)
    cam = bpy.data.objects.new("c", cd); s.collection.objects.link(cam); s.camera = cam; cam.location = (0, 0, 20)

def mat(name, col, metal=0, rough=.5, coat=0, bump=0, grain=40, sheen=0):
    m = bpy.data.materials.new(name); m.use_nodes = True; t = m.node_tree; N, L = t.nodes.new, t.links.new
    b = next(n for n in t.nodes if n.type == "BSDF_PRINCIPLED")
    b.inputs["Base Color"].default_value = (*col, 1); b.inputs["Metallic"].default_value = metal
    b.inputs["Roughness"].default_value = rough; b.inputs["Coat Weight"].default_value = coat; b.inputs["Coat Roughness"].default_value = .15
    b.inputs["Sheen Weight"].default_value = sheen
    if bump:
        tcn = N("ShaderNodeTexCoord"); n = N("ShaderNodeTexNoise"); n.inputs["Scale"].default_value = grain; n.inputs["Detail"].default_value = 5
        u = N("ShaderNodeBump"); u.inputs["Strength"].default_value = bump; u.inputs["Distance"].default_value = .02
        L(tcn.outputs["Object"], n.inputs["Vector"]); L(n.outputs[0], u.inputs["Height"]); L(u.outputs[0], b.inputs["Normal"])
    return m

def walnut(scale=(.45, .45, .45)):
    m = bpy.data.materials.new("walnut"); m.use_nodes = True; t = m.node_tree; N, L = t.nodes.new, t.links.new
    b = next(n for n in t.nodes if n.type == "BSDF_PRINCIPLED")
    tcn = N("ShaderNodeTexCoord"); mp = N("ShaderNodeMapping"); mp.inputs["Scale"].default_value = scale
    L(tcn.outputs["Object"], mp.inputs[0])
    def img(kind, data=False):
        n = N("ShaderNodeTexImage"); n.image = bpy.data.images.load(PH % kind); n.projection = "BOX"; n.projection_blend = .2
        if data: n.image.colorspace_settings.name = "Non-Color"
        L(mp.outputs[0], n.inputs[0]); return n
    d = img("diff"); hs = N("ShaderNodeHueSaturation"); hs.inputs["Value"].default_value = LOOK.get("wood_value", .42); hs.inputs["Saturation"].default_value = 1.35
    L(d.outputs[0], hs.inputs["Color"]); L(hs.outputs[0], b.inputs["Base Color"])
    r = img("rough", True); mm = N("ShaderNodeMath"); mm.operation = "MULTIPLY"; mm.inputs[1].default_value = .7
    L(r.outputs[0], mm.inputs[0]); L(mm.outputs[0], b.inputs["Roughness"])
    nm = N("ShaderNodeNormalMap"); nm.inputs["Strength"].default_value = 1.2; L(img("nor_gl", True).outputs[0], nm.inputs["Color"]); L(nm.outputs[0], b.inputs["Normal"])
    b.inputs["Coat Weight"].default_value = .3; b.inputs["Coat Roughness"].default_value = .2
    return m

def box(size, bevel, material, at=(0, 0, 0), seg=10):
    bpy.ops.mesh.primitive_cube_add(size=1, location=at); o = bpy.context.object; o.scale = size
    bpy.ops.object.transform_apply(scale=True)
    bv = o.modifiers.new("b", "BEVEL"); bv.width = bevel; bv.segments = seg; bpy.ops.object.modifier_apply(modifier="b")
    o.data.materials.clear(); o.data.materials.append(material); bpy.ops.object.shade_smooth(); o.modifiers.new("n", "WEIGHTED_NORMAL")
    return o

def rounded(wd, ht, r, z0, z1, material, n=24):
    """A slab with rounded corners (seen from above)."""
    pts = []
    for cx, cy, a0 in ((wd / 2 - r, ht / 2 - r, 0), (-wd / 2 + r, ht / 2 - r, 90), (-wd / 2 + r, -ht / 2 + r, 180), (wd / 2 - r, -ht / 2 + r, 270)):
        for k in range(n + 1):
            a = math.radians(a0 + 90 * k / n); pts.append((cx + math.cos(a) * r, cy + math.sin(a) * r))
    m = len(pts); vs = [(x, y, z0) for x, y in pts] + [(x, y, z1) for x, y in pts]
    fs = [list(range(m))[::-1], list(range(m, 2 * m))] + [(i, (i + 1) % m, m + (i + 1) % m, m + i) for i in range(m)]
    me = bpy.data.meshes.new("slab"); me.from_pydata(vs, [], fs); me.materials.append(material)
    o = bpy.data.objects.new("slab", me); s.collection.objects.link(o)
    bv = o.modifiers.new("b", "BEVEL"); bv.width = min(.05, (z1 - z0) * .45); bv.segments = 5; bv.limit_method = "ANGLE"
    for p in me.polygons: p.use_smooth = True
    o.modifiers.new("n", "WEIGHTED_NORMAL")
    return o

def catcher(z=0):
    bpy.ops.mesh.primitive_plane_add(size=60, location=(0, 0, z)); bpy.context.object.is_shadow_catcher = True

if what == "board":  # 12.8 x 7.2: a walnut tray with a felt bed
    camera(12.8, 7.2, int(arg))
    area((-6, 5, 9), 9, 1100, (1, .95, .88)); area((8, -3, 6), 10, 160, (.82, .9, 1))
    wal = walnut()
    felt = mat("felt", tuple(LOOK.get("felt", (.010, .050, .034))), rough=1, bump=.6, grain=420, sheen=.15)
    rounded(12.7, 7.1, .42, -.3, .0, felt)
    # the rim: outer slab minus inner
    rim = rounded(12.7, 7.1, .42, -.3, .16, wal); inner = rounded(12.06, 6.46, .2, -.1, .5, wal)
    bo = rim.modifiers.new("cut", "BOOLEAN"); bo.object = inner; bo.operation = "DIFFERENCE"; bo.solver = "EXACT"
    rim.modifiers.move(len(rim.modifiers) - 1, 0); inner.hide_render = True
    # a thin brass line inlaid under the title
    brass = mat("brass", tuple(LOOK.get("metal", (.9, .66, .3))), metal=1, rough=.3)
    box((11.3, .03, .02), .008, brass, (0, 2.42, .0), 3)
elif what == "coin":
    camera(2.6, 2.6, 440); catcher(0)
    cam = s.camera; cam.location = (0, -4.4, 20); cam.rotation_euler = (-cam.location).to_track_quat("-Z", "Y").to_euler()
    nt.links.new(sep.outputs["Y"], mr.inputs["Value"]); bg.inputs[1].default_value = .7
    area((-3.4, 2.6, 3.6), 3.2, 430, (1, .96, .9)); area((2.6, .4, 3.6), 4, 120, (.82, .9, 1)); area((-3, 3, 1.4), 2.5, 300, (1, .9, .8))
    gold = mat("gold", tuple(LOOK.get("metal", (1.0, .74, .30))), metal=1, rough=.2, bump=.06, grain=70)
    field = mat("field", tuple(LOOK.get("face", (.0015, .012, .008))), rough=.5, bump=.3, grain=260)
    seg, prof = 900, [(0, 0), (.96, 0), (1.0, .03), (1.0, .15), (.985, .185), (.93, .19), (.885, .175), (.86, .135), (0, .135)]
    vs, fs = [], []
    for i, (r, z) in enumerate(prof):
        for k in range(seg):
            a = k / seg * math.tau; rr = r * (1 + (.004 * math.cos(a * 150) if 2 <= i <= 3 else 0))
            vs.append((math.cos(a) * rr, math.sin(a) * rr, z))
    for i in range(len(prof) - 1):
        for k in range(seg):
            fs.append((i * seg + k, i * seg + (k + 1) % seg, (i + 1) * seg + (k + 1) % seg, (i + 1) * seg + k))
    me = bpy.data.meshes.new("coin"); me.from_pydata(vs, [], fs); me.materials.append(gold); me.materials.append(field)
    for p in me.polygons:
        p.use_smooth = True
        if p.vertices[0] // seg >= 7: p.material_index = 1
    s.collection.objects.link(bpy.data.objects.new("coin", me))
    c = bpy.data.curves.new("t", "FONT"); c.body = arg; c.font = bpy.data.fonts.load(FONT); c.size = 1.72
    c.extrude = .05; c.bevel_depth = .024; c.bevel_resolution = 6; c.resolution_u = 24
    o = bpy.data.objects.new("t", c); s.collection.objects.link(o); bpy.context.view_layer.objects.active = o; o.select_set(True)
    bpy.ops.object.convert(target="MESH")
    v = [q.co for q in o.data.vertices]; cx = (min(q.x for q in v) + max(q.x for q in v)) / 2; cy = (min(q.y for q in v) + max(q.y for q in v)) / 2
    for q in o.data.vertices: q.co.x -= cx; q.co.y -= cy
    for p in o.data.polygons: p.use_smooth = True
    o.location = (0, 0, .18); o.data.materials.append(gold)
    for k in range(48):
        a = k / 48 * math.tau
        bpy.ops.mesh.primitive_uv_sphere_add(radius=.017, location=(math.cos(a) * .80, math.sin(a) * .80, .14), segments=16, ring_count=8)
        bpy.context.object.data.materials.append(gold); bpy.ops.object.shade_smooth()
else:  # a slip an answer is written on: paper (cream card) or brass (a unique answer)
    camera(4.26, .68, 426 * 2); catcher(0)
    area((-3, 2.5, 5), 4, 420, (1, .96, .9)); area((4, -1.5, 3), 5, 110, (.82, .9, 1))
    m = mat("paper", (.86, .80, .66), rough=.85, bump=.25, grain=160) if arg == "paper" else mat("brass", tuple(LOOK.get("metal", (1.0, .74, .30))), metal=1, rough=.34, bump=.1, grain=90)
    rounded(4.06, .48, .12, 0, .035 if arg == "paper" else .05, m)
s.render.filepath = out
bpy.ops.render.render(write_still=True)
