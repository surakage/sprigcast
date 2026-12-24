"""The lure for Pond Cast's close-up: a painted minnow plug with a diving lip, an eye, split rings and two treble hooks.

    python lure.py <out dir>        (a Python with Blender's bpy)

Writes lure-<look>.png (transparent, side on, nose to the left where the line ties) for each look in LOOKS.
"""
import math
import sys
from pathlib import Path

import bpy
from mathutils import Vector

OUT = Path(sys.argv[1])
OUT.mkdir(parents=True, exist_ok=True)
# look -> (back, side, belly, stripe)
LOOKS = {"perch": ("#2f5a2a", "#d9c24a", "#f08a2a", "#1d3318"), "shad": ("#2a4a7a", "#d8dee4", "#f4f4f0", "#1a2c4a"),
         "fire": ("#c8321e", "#f6a21e", "#ffe26a", "#7a1410"), "night": ("#1a1830", "#6a4ad0", "#c9b8ff", "#0c0a18")}


def lin(code):
    c = [int(code[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    return tuple(v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4 for v in c)


def mat(name, color=None, rough=0.3, metal=0.0, coat=0.0, alpha=1.0, attr=False):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    b = next(n for n in m.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
    if color:
        b.inputs["Base Color"].default_value = (*lin(color), 1)
    if attr:
        a = m.node_tree.nodes.new("ShaderNodeAttribute")
        a.attribute_name = "tint"
        m.node_tree.links.new(a.outputs["Color"], b.inputs["Base Color"])
    b.inputs["Roughness"].default_value, b.inputs["Metallic"].default_value = rough, metal
    b.inputs["Coat Weight"].default_value, b.inputs["Coat Roughness"].default_value = coat, 0.05
    if alpha < 1:
        b.inputs["Alpha"].default_value = alpha
        b.inputs["Transmission Weight"].default_value = 0.9
    return m


def add(obj):
    bpy.context.scene.collection.objects.link(obj)
    return obj


def body(look):
    back, side, belly, stripe = (lin(c) for c in LOOKS[look])
    bpy.ops.mesh.primitive_uv_sphere_add(segments=96, ring_count=48, radius=1.0)
    o = bpy.context.object
    o.rotation_euler = (0, math.pi / 2, 0)
    bpy.ops.object.transform_apply(rotation=True)
    tint = o.data.color_attributes.new("tint", "FLOAT_COLOR", "POINT")
    for v in o.data.vertices:
        x = v.co.x  # -1 nose .. 1 tail
        t = (x + 1) / 2
        deep = 0.34 * (math.sin(math.pi * min(1.0, t * 1.15) ** 0.62) ** 0.9) * (1 - 0.45 * t ** 2.2) + 0.035
        wide = deep * 0.62
        r = math.hypot(v.co.y, v.co.z) or 1.0
        up = v.co.z / r
        v.co.y, v.co.z = v.co.y / r * wide * (r ** 0.9), up * deep * (r ** 0.9) - 0.05 * math.sin(math.pi * t) + 0.04
        h = max(-1.0, min(1.0, up * (r ** 0.5)))
        c = [side[i] + (back[i] - side[i]) * max(0.0, (h - 0.25) / 0.6) + (belly[i] - side[i]) * max(0.0, (-h - 0.3) / 0.5) for i in range(3)]
        bars = max(0.0, math.sin(t * 34.0 + 0.6 * h)) ** 6 * max(0.0, min(1.0, (h + 0.15) / 0.5)) * (0.15 < t < 0.9)
        c = [c[i] + (stripe[i] - c[i]) * min(0.85, bars) for i in range(3)]
        tint.data[v.index].color = (*[max(0.0, min(1.0, k)) for k in c], 1)
    bpy.ops.object.shade_smooth()
    o.data.materials.append(mat("paint", rough=0.22, metal=0.55, coat=1.0, attr=True))
    return o


def ball(at, r, material, squash=(1, 1, 1)):
    bpy.ops.mesh.primitive_uv_sphere_add(segments=32, ring_count=16, radius=r, location=at)
    o = bpy.context.object
    o.scale = squash
    bpy.ops.object.shade_smooth()
    o.data.materials.append(material)
    return o


def wire(points, r, material, closed=False):
    curve = bpy.data.curves.new("wire", "CURVE")
    curve.dimensions, curve.bevel_depth, curve.bevel_resolution = "3D", r, 6
    s = curve.splines.new("NURBS")
    s.points.add(len(points) - 1)
    for p, at in zip(s.points, points):
        p.co = (*at, 1)
    s.use_endpoint_u, s.use_cyclic_u, s.order_u = not closed, closed, 3
    o = add(bpy.data.objects.new("wire", curve))
    o.data.materials.append(material)
    return o


def ring(at, r, material, turn=(math.pi / 2, 0, 0), thick=0.012):
    bpy.ops.mesh.primitive_torus_add(major_radius=r, minor_radius=thick, location=at, rotation=turn, major_segments=40, minor_segments=10)
    bpy.ops.object.shade_smooth()
    bpy.context.object.data.materials.append(material)


def treble(at, steel):
    x, y, z = at
    ring((x, y, z - 0.035), 0.035, steel)
    for i in range(3):
        a = i * math.tau / 3 + 0.5
        dx, dy = math.cos(a), math.sin(a)
        wire([(x, y, z - 0.07), (x, y, z - 0.30), (x + dx * 0.02, y + dy * 0.02, z - 0.40), (x + dx * 0.10, y + dy * 0.10, z - 0.44),
              (x + dx * 0.17, y + dy * 0.17, z - 0.36), (x + dx * 0.165, y + dy * 0.165, z - 0.27)], 0.011, steel)
        wire([(x + dx * 0.165, y + dy * 0.165, z - 0.27), (x + dx * 0.135, y + dy * 0.135, z - 0.315)], 0.007, steel)


def scene():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    s = bpy.context.scene
    s.render.engine = "CYCLES"
    s.cycles.samples, s.cycles.use_denoising = 96, True
    s.render.film_transparent = True
    s.render.resolution_x, s.render.resolution_y = 760, 440
    s.view_settings.view_transform = "Khronos PBR Neutral"
    s.render.image_settings.file_format, s.render.image_settings.color_mode = "PNG", "RGBA"
    w = bpy.data.worlds.new("w")
    s.world = w
    w.use_nodes = True
    bg = w.node_tree.nodes["Background"]
    bg.inputs[0].default_value, bg.inputs[1].default_value = (0.75, 0.85, 1.0, 1), 0.9
    for at, size, power, color in (((-2, -4, 4), 4, 700, (1, 0.96, 0.9)), ((3, -3, 0.5), 5, 200, (0.8, 0.9, 1)), ((1, 3, 3), 3, 400, (1, 0.92, 0.8))):
        light = bpy.data.lights.new("a", "AREA")
        light.size, light.energy, light.color = size, power, color
        o = add(bpy.data.objects.new("a", light))
        o.location = at
        o.rotation_euler = (-Vector(at)).to_track_quat("-Z", "Y").to_euler()
    lens = bpy.data.cameras.new("c")
    lens.type, lens.ortho_scale = "ORTHO", 2.75
    cam = add(bpy.data.objects.new("c", lens))
    cam.location = (0.25, -8, 1.3)
    cam.rotation_euler = (Vector((0.0, 0, -0.13)) - cam.location).to_track_quat("-Z", "Y").to_euler()
    s.camera = cam
    return s


for look in LOOKS:
    s = scene()
    steel = mat("steel", "#c9ced4", rough=0.2, metal=1.0)
    body(look)
    for side in (-1, 1):  # eyes
        ball((-0.66, side * 0.125, 0.115), 0.075, mat("eye", "#f2d23a", rough=0.15, coat=1.0), (0.5, 0.35, 0.5) if False else (1, 0.45, 1))
        ball((-0.672, side * 0.15, 0.115), 0.038, mat("pupil", "#0a0a0c", rough=0.1, coat=1.0), (1, 0.45, 1))
    bpy.ops.mesh.primitive_cylinder_add(vertices=48, radius=0.24, depth=0.018, location=(-1.04, 0, -0.17), rotation=(0, math.radians(-52), 0))
    lip = bpy.context.object  # the clear diving lip under the nose
    lip.scale = (1.0, 0.72, 1.0)
    bpy.ops.object.shade_smooth()
    lip.data.materials.append(mat("lip", "#eaf6ff", rough=0.05, alpha=0.35))
    ring((-1.06, 0, 0.06), 0.045, steel)  # where the line ties
    wire([(-0.99, 0, 0.06), (-0.93, 0, 0.07)], 0.012, steel)
    treble((-0.30, 0, -0.245), steel)
    ring((0.985, 0, 0.0), 0.035, steel, (math.pi / 2, 0, 0))
    treble((1.03, 0, 0.0), steel)
    s.render.filepath = str(OUT / f"lure-{look}.png")
    bpy.ops.render.render(write_still=True)
    print("made", look, flush=True)
