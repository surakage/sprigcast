"""Render Word Bloom's card art: petal, bud, leaf, the flower's middle and the letter tiles, with real light and
materials (Blender's Cycles). The petal, bud and leaf come out near white, because the plugin colours them to the look
the streamer picked; they are lit from straight above so they can be turned round the flower.

    pip install bpy pillow
    python tools/word_bloom_art/render.py OUT_FOLDER
    python tools/word_bloom_art/pack.py OUT_FOLDER       # -> src/sprigcast/store/assets/word_bloom/*.webp

The outlines here (petal_half, leaf_half, bud_half) are the same ones store/word_bloom.py draws shadows and rims with.
"""
import math
import os
import sys

import bpy
import bmesh  # comes with bpy, so after it
from mathutils import Vector

OUT = sys.argv[-1]
os.makedirs(OUT, exist_ok=True)
MARGIN = 0.06  # see-through room round each petal-like picture, as a share of its length
WIDE = {"petal": 0.86, "bud": 0.62, "leaf": 0.40}  # width over length


def petal_half(u: float) -> float:
    """Half the petal's width (0-1) at u along it: narrow at the middle of the flower, full near a rounded tip."""
    return math.sin(math.pi * u ** 1.35) ** 0.6 if 0 < u < 1 else 0.0


def leaf_half(u: float) -> float:
    return math.sin(math.pi * u ** 0.9) ** 1.3 if 0 < u < 1 else 0.0


def bud_half(u: float) -> float:
    return math.sin(math.pi * u ** 1.5) ** 0.75 if 0 < u < 1 else 0.0


def lin(h):
    h = h.lstrip('#')
    c = [int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    return [x / 12.92 if x <= .04045 else ((x + .055) / 1.055) ** 2.4 for x in c]


def scene(w: int, h: int, wide: float, at=(0.0, 0.0), samples=96):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    s = bpy.context.scene
    s.render.engine = 'CYCLES'
    s.cycles.samples = samples
    s.cycles.use_denoising = True
    s.render.resolution_x, s.render.resolution_y = w, h
    s.render.film_transparent = True
    s.view_settings.view_transform = 'Standard'
    world = bpy.data.worlds.new("w")
    s.world = world
    world.use_nodes = True
    world.node_tree.nodes['Background'].inputs[0].default_value = (1, 1, 1, 1)
    world.node_tree.nodes['Background'].inputs[1].default_value = .07
    cam = bpy.data.cameras.new("c")
    cam.type = 'ORTHO'
    cam.ortho_scale = wide
    c = bpy.data.objects.new("c", cam)
    s.collection.objects.link(c)
    c.location = (at[0], at[1], 5)
    s.camera = c
    return s


def light(loc, power, size, col=(1, .98, .95)):
    data = bpy.data.lights.new("l", 'AREA')
    data.energy, data.size, data.color = power, size, col
    o = bpy.data.objects.new("l", data)
    bpy.context.collection.objects.link(o)
    o.location = loc
    o.rotation_euler = (Vector((0, 0, 0)) - Vector(loc)).to_track_quat('-Z', 'Y').to_euler()


def mat(name, col, rough=.45, sss=0.0, coat=0.0, metal=0.0, spec=.5, bump=0.0, grain=60, veins=0.0, wood=False):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    new, link = nt.nodes.new, nt.links.new
    b = next(n for n in nt.nodes if n.type == 'BSDF_PRINCIPLED')
    b.inputs['Base Color'].default_value = (*lin(col), 1)
    b.inputs['Roughness'].default_value = rough
    b.inputs['Metallic'].default_value = metal
    b.inputs['Specular IOR Level'].default_value = spec
    b.inputs['Subsurface Weight'].default_value = sss
    b.inputs['Subsurface Radius'].default_value = (.08, .05, .04)
    b.inputs['Subsurface Scale'].default_value = .15
    b.inputs['Coat Weight'].default_value = coat
    b.inputs['Coat Roughness'].default_value = .1
    tc = new('ShaderNodeTexCoord')
    height = None
    if wood:
        wave = new('ShaderNodeTexWave')
        wave.inputs['Scale'].default_value = 1.1
        wave.inputs['Distortion'].default_value = 2.5
        wave.inputs['Detail'].default_value = 4
        ramp = new('ShaderNodeValToRGB')
        ramp.color_ramp.elements[0].color = (*[x * .9 for x in lin(col)], 1)
        ramp.color_ramp.elements[1].color = (*lin(col), 1)
        link(tc.outputs['Object'], wave.inputs['Vector'])
        link(wave.outputs[0], ramp.inputs[0])
        link(ramp.outputs[0], b.inputs['Base Color'])
    if veins:  # fine lines running the petal's length, fanning out from its base
        wave = new('ShaderNodeTexWave')
        wave.bands_direction = 'Y'
        wave.inputs['Scale'].default_value = 7
        wave.inputs['Distortion'].default_value = 1.2
        wave.inputs['Detail'].default_value = 2
        link(tc.outputs['UV'], wave.inputs['Vector'])
        height = wave.outputs[0]
        strength = veins
        sep = new('ShaderNodeSeparateXYZ')  # deeper colour toward the base, as real petals have
        link(tc.outputs['UV'], sep.inputs[0])
        ramp = new('ShaderNodeValToRGB')
        ramp.color_ramp.elements[0].color = (*[x * .72 for x in lin(col)], 1)
        ramp.color_ramp.elements[1].color = (*lin(col), 1)
        ramp.color_ramp.elements[1].position = .6
        link(sep.outputs[0], ramp.inputs[0])
        link(ramp.outputs[0], b.inputs['Base Color'])
    elif bump:
        noise = new('ShaderNodeTexNoise')
        noise.inputs['Scale'].default_value = grain
        noise.inputs['Detail'].default_value = 4
        link(tc.outputs['Object'], noise.inputs['Vector'])
        height = noise.outputs[0]
        strength = bump
    if height is not None:
        u = new('ShaderNodeBump')
        u.inputs['Strength'].default_value = strength
        u.inputs['Distance'].default_value = .006
        link(height, u.inputs['Height'])
        link(u.outputs[0], b.inputs['Normal'])
    return m


def smooth(o, levels=2):
    for poly in o.data.polygons:
        poly.use_smooth = True
    md = o.modifiers.new("s", 'SUBSURF')
    md.levels = md.render_levels = levels


def bevel(o, width=.05, seg=6):
    md = o.modifiers.new("b", 'BEVEL')
    md.width, md.segments, md.limit_method = width, seg, 'ANGLE'
    for poly in o.data.polygons:
        poly.use_smooth = True


def sheet(name, half, wide, lift, material, nu=72, nv=28, thick=.014):
    """A petal-like sheet along x from 0 to 1. lift(u, v, s) -> z: how it cups, creases and curls."""
    bm = bmesh.new()
    uv = bm.loops.layers.uv.new()
    rows = []
    for i in range(nu + 1):
        u = .004 + .992 * i / nu
        s = half(u)
        rows.append([bm.verts.new((u, v * s * wide / 2, lift(u, v, s)))
                     for v in (-1 + 2 * j / nv for j in range(nv + 1))])
    for i in range(nu):
        for j in range(nv):
            face = bm.faces.new((rows[i][j], rows[i + 1][j], rows[i + 1][j + 1], rows[i][j + 1]))
            for loop, (a, c) in zip(face.loops, ((i, j), (i + 1, j), (i + 1, j + 1), (i, j + 1))):
                loop[uv].uv = (a / nu, c / nv)
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    o = bpy.data.objects.new(name, me)
    bpy.context.collection.objects.link(o)
    o.data.materials.append(material)
    md = o.modifiers.new("t", 'SOLIDIFY')
    md.thickness, md.offset = thick, -1
    smooth(o, 1)
    return o


def petal_like(name, half, lift, material, px=512):
    wide = WIDE[name]
    span = 1 + 2 * MARGIN
    s = scene(px, round(px * (wide + 2 * MARGIN) / span), span, at=(.5, 0))
    s.render.resolution_y += s.render.resolution_y % 2
    # lit from straight above (the camera's side), so the picture can be turned any way round the flower
    light((.75, 0, 3.2), 58, 1.6)
    light((-.6, 0, 2.5), 10, 3)
    sheet(name, half, wide, lift, material())
    s.render.filepath = os.path.join(OUT, f"{name}.png")
    bpy.ops.render.render(write_still=True)


def petal():
    def lift(u, v, s):
        cup = .42 * (abs(v) ** 2.4) * s * (.35 + .65 * u)          # the sides rise: a cupped petal
        crease = -.03 * math.exp(-(v / .10) ** 2) * (1 - u) ** .6
        curl = .10 * u ** 3 - .05 * max(0.0, u - .86) / .14  # lifts toward the tip, the very tip rolls over
        ruffle = .006 * math.sin(v * 9 + u * 7) * u * u
        return cup + crease + curl + ruffle
    petal_like("petal", petal_half, lift,
               lambda: mat("petal", "#f2efea", rough=.45, sss=.3, spec=.4, coat=.1, veins=.18))


def leaf():
    def lift(u, v, s):
        fold = .26 * abs(v) * s                              # a V along the midrib
        rib = -.02 * math.exp(-(v / .07) ** 2)
        side = .010 * math.sin((abs(v) * 1.6 + u * 9) * math.pi * 2) * s  # the side veins
        return fold + rib + side + .05 * u * u
    petal_like("leaf", leaf_half, lift, lambda: mat("leaf", "#e6e6e0", rough=.32, sss=.2, spec=.55, coat=.35, bump=.12, grain=90))


def bud():
    def lift(u, v, s):
        dome = .30 * math.sqrt(max(0.0, 1 - v * v)) * s      # closed: a full, rounded bud
        seam = -.022 * math.exp(-((v - .12 * math.sin(u * 5)) / .07) ** 2) * s
        return dome + seam
    petal_like("bud", bud_half, lift, lambda: mat("bud", "#e6e6e0", rough=.42, sss=.2, spec=.45, coat=.2, veins=.3), px=512)


def catcher(z=0.0):
    bpy.ops.mesh.primitive_plane_add(size=20, location=(0, 0, z))
    bpy.context.object.is_shadow_catcher = True


def core(px=440):
    """The flower's middle: a low golden dome ringed with seeds, lit from the upper left like the tiles."""
    scene(px, px, 2.5, samples=128)
    light((-2.4, 2.6, 4.5), 330, 3.5)
    light((2.5, -1.5, 3), 60, 5, (1, .9, .78))
    catcher()
    gold = mat("gold", "#f3b63f", rough=.34, coat=.6, spec=.6, sss=.15, bump=.05, grain=140)
    bpy.ops.mesh.primitive_uv_sphere_add(segments=96, ring_count=48, radius=1, location=(0, 0, .02))
    dome = bpy.context.object
    dome.scale = (1, 1, .26)
    dome.data.materials.append(gold)
    smooth(dome, 1)
    seed = mat("seed", "#a8701c", rough=.42, coat=.4, spec=.5)
    k = 0
    for ring, (r, n, size) in enumerate(((.875, 34, .046), (.79, 30, .034))):
        for i in range(n):
            a = 2 * math.pi * (i + ring * .5) / n
            z = .02 + .26 * math.sqrt(max(0.0, 1 - r * r))
            bpy.ops.mesh.primitive_uv_sphere_add(segments=16, ring_count=8, radius=size,
                                                 location=(r * math.cos(a), r * math.sin(a), z))
            o = bpy.context.object
            o.scale = (1, 1, .7)
            o.data.materials.append(seed)
            for poly in o.data.polygons:
                poly.use_smooth = True
            k += 1
    bpy.context.scene.render.filepath = os.path.join(OUT, "core.png")
    bpy.ops.render.render(write_still=True)


def tile(name, col, rough=.32, coat=.5, metal=0.0, wood=True, px=176):
    """A letter tile, 1 wide in a 1.2 frame (room for its shadow)."""
    scene(px, px, 1.2, samples=128)
    light((-2.2, 2.6, 4.5), 230, 3)
    light((2.2, -2, 4), 60, 4, (1, .92, .8))
    catcher(-.001)
    bpy.ops.mesh.primitive_cube_add(size=1, location=(0, 0, .08))
    o = bpy.context.object
    o.scale = (1, 1, .16)
    bpy.ops.object.transform_apply(scale=True)
    o.data.materials.append(mat(name, col, rough=rough, coat=coat, metal=metal, wood=wood, bump=.03, grain=80))
    bevel(o, .2, 10)
    bpy.context.scene.render.filepath = os.path.join(OUT, f"{name}.png")
    bpy.ops.render.render(write_still=True)


if __name__ == "__main__":
    want = [a for a in sys.argv[1:-1] if not a.endswith(".py")]
    jobs = {"petal": petal, "leaf": leaf, "bud": bud, "core": core,
            "tile": lambda: tile("tile", "#f4ead2"),
            "tile-gold": lambda: tile("tile-gold", "#f0b03a", rough=.28, coat=.7, metal=.55, wood=False)}
    for name, job in jobs.items():
        if not want or name in want:
            job()
