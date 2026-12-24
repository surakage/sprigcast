"""Pond Cast's four rods in the realistic finish: a spinning rod lying straight, butt to the left and tip to the right,
with a grip, a reel seat, a spinning reel under it, thread wraps and line guides.

    python rods.py <out dir>        (a Python with Blender's bpy)

Writes rod-<kind>.png (transparent, 1600 x 200). The game cuts the picture into slices and lays them along the rod's
curve, so it bends; everything stiff (grip and reel) is in the first fifth.
"""
import math
import sys
from pathlib import Path

import bpy
from mathutils import Vector

OUT = Path(sys.argv[1])
OUT.mkdir(parents=True, exist_ok=True)
LONG = 10.0
# kind -> (blank, grip, thread, metal, reel body, grip is cork-like)
RODS = {"twig": ("#5b4026", "#8a6a45", "#c9b083", "#8f8a80", "#3a3632", 0.9),
        "bamboo": ("#c9a94e", "#b98a58", "#3f6a3a", "#c9a24a", "#4a3a22", 0.8),
        "willow": ("#4f7a3c", "#c79a68", "#e8dcc0", "#d4d9dd", "#2c3438", 0.85),
        "moon": ("#6f86e0", "#2f345e", "#f2d98a", "#f0d27a", "#20233c", 0.6)}


def lin(code):
    c = [int(code[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    return tuple(v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4 for v in c)


def mat(name, color, rough=0.4, metal=0.0, coat=0.0, bump=0.0):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    tree = m.node_tree
    b = next(n for n in tree.nodes if n.type == "BSDF_PRINCIPLED")
    b.inputs["Base Color"].default_value = (*lin(color), 1)
    b.inputs["Roughness"].default_value, b.inputs["Metallic"].default_value = rough, metal
    b.inputs["Coat Weight"].default_value = coat
    if bump:  # cork and wood: a fine grain
        noise, bm = tree.nodes.new("ShaderNodeTexNoise"), tree.nodes.new("ShaderNodeBump")
        noise.inputs["Scale"].default_value, noise.inputs["Detail"].default_value = 90.0, 6.0
        bm.inputs["Strength"].default_value = bump
        tree.links.new(noise.outputs["Fac"], bm.inputs["Height"])
        tree.links.new(bm.outputs["Normal"], b.inputs["Normal"])
    return m


def tube(x0, x1, r0, r1, material, z=0.0, sides=32):
    bpy.ops.mesh.primitive_cone_add(vertices=sides, radius1=r0, radius2=r1, depth=x1 - x0, location=((x0 + x1) / 2, 0, z),
                                    rotation=(0, math.pi / 2, 0))
    o = bpy.context.object
    bpy.ops.object.shade_smooth()
    o.data.materials.append(material)
    return o


def ring(at, r, material, thick=0.012, turn=(0, math.pi / 2, 0)):
    bpy.ops.mesh.primitive_torus_add(major_radius=r, minor_radius=thick, location=at, rotation=turn, major_segments=40, minor_segments=10)
    bpy.ops.object.shade_smooth()
    bpy.context.object.data.materials.append(material)


def ball(at, r, material, squash=(1, 1, 1)):
    bpy.ops.mesh.primitive_uv_sphere_add(segments=32, ring_count=16, radius=r, location=at)
    o = bpy.context.object
    o.scale = squash
    bpy.ops.object.shade_smooth()
    o.data.materials.append(material)


def thick(x):  # the blank's radius x along it
    return 0.052 * max(0.0, 1 - x / LONG) ** 0.85 + 0.012


def scene():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    s = bpy.context.scene
    s.render.engine = "CYCLES"
    s.cycles.samples, s.cycles.use_denoising = 64, True
    s.render.film_transparent = True
    s.render.resolution_x, s.render.resolution_y = 1600, 200
    s.view_settings.view_transform = "Khronos PBR Neutral"
    s.render.image_settings.file_format, s.render.image_settings.color_mode = "PNG", "RGBA"
    w = bpy.data.worlds.new("w")
    s.world = w
    w.use_nodes = True
    w.node_tree.nodes["Background"].inputs[0].default_value = (0.75, 0.85, 1.0, 1)
    w.node_tree.nodes["Background"].inputs[1].default_value = 0.9
    for at, size, power in (((3, -5, 5), 10, 1500), ((7, -4, -1), 8, 300), ((5, 4, 4), 8, 700)):
        light = bpy.data.lights.new("a", "AREA")
        light.size, light.energy = size, power
        o = bpy.data.objects.new("a", light)
        s.collection.objects.link(o)
        o.location = at
        o.rotation_euler = (Vector((5, 0, 0)) - Vector(at)).to_track_quat("-Z", "Y").to_euler()
    lens = bpy.data.cameras.new("c")
    lens.type, lens.ortho_scale = "ORTHO", LONG * 1.06
    cam = bpy.data.objects.new("c", lens)
    s.collection.objects.link(cam)
    cam.location = (LONG / 2 + 0.1, -20, -0.2)
    cam.rotation_euler = (math.pi / 2, 0, 0)
    s.camera = cam
    return s


for kind, (blank, grip, thread, metal, body, rough) in RODS.items():
    s = scene()
    wood = mat("blank", blank, rough=0.28 if kind != "twig" else 0.7, coat=0.0 if kind == "twig" else 0.8, bump=0.25 if kind == "twig" else 0.0)
    cork = mat("grip", grip, rough=rough, bump=0.5)
    steel = mat("metal", metal, rough=0.22, metal=1.0)
    wrap = mat("thread", thread, rough=0.5, coat=0.6)
    dark = mat("body", body, rough=0.35, metal=0.6, coat=0.5)
    tube(0.0, 0.08, 0.10, 0.115, steel)  # butt cap
    tube(0.08, 0.95, 0.115, 0.105, cork)  # rear grip
    tube(0.95, 1.45, 0.095, 0.095, dark)  # reel seat
    tube(0.93, 1.0, 0.108, 0.108, steel)
    tube(1.40, 1.47, 0.108, 0.108, steel)
    tube(1.47, 1.95, 0.105, 0.085, cork)  # fore grip
    tube(1.95, 2.05, 0.085, thick(2.05) + 0.004, steel)
    steps = 120
    for i in range(steps):  # the blank
        x0, x1 = 2.0 + (LONG - 2.0) * i / steps, 2.0 + (LONG - 2.0) * (i + 1) / steps
        r0, r1 = thick(x0), thick(x1)
        if kind == "bamboo" and i % 6 == 0:
            tube(x0 - 0.02, x0 + 0.03, r0 * 1.3, r0 * 1.3, wood)
        tube(x0, x1, r0, r1, wood)
    for x, r in ((2.9, 0.16), (4.4, 0.12), (5.7, 0.09), (6.9, 0.07), (7.9, 0.055), (8.8, 0.045), (9.5, 0.038), (9.97, 0.032)):
        tube(x - 0.055, x + 0.055, thick(x - 0.055) + 0.007, thick(x + 0.055) + 0.007, wrap)  # a wrap and its guide, under the rod
        drop = thick(x) + r + 0.03
        ring((x, 0, -drop), r, steel, 0.011)
        tube(x - 0.08, x, 0.008, 0.008, steel, 0)
        bpy.ops.mesh.primitive_cylinder_add(vertices=12, radius=0.008, depth=0.05 + r * 0.2, location=(x, 0, -thick(x) - 0.02))
        bpy.context.object.data.materials.append(steel)
    # the spinning reel under the seat: foot, stem, body, rotor, spool with line, bail and handle
    bpy.ops.mesh.primitive_cube_add(size=1, location=(1.2, 0, -0.115), scale=(0.34, 0.07, 0.03))
    bpy.context.object.data.materials.append(dark)
    bpy.ops.mesh.primitive_cube_add(size=1, location=(1.18, 0, -0.25), scale=(0.09, 0.05, 0.26))
    bpy.context.object.data.materials.append(dark)
    ball((1.12, 0, -0.44), 0.17, dark, (1.15, 0.55, 1.0))
    tube(1.26, 1.36, 0.17, 0.19, dark, -0.44)  # rotor
    tube(1.36, 1.62, 0.15, 0.15, mat("line", "#e9eef0", rough=0.6), -0.44)  # the spool, full of line
    tube(1.34, 1.38, 0.185, 0.185, steel, -0.44)
    tube(1.60, 1.66, 0.185, 0.16, steel, -0.44)
    ring((1.47, 0, -0.44), 0.235, steel, 0.009, (math.pi / 2, 0, 0))  # the bail
    bpy.ops.mesh.primitive_cylinder_add(vertices=16, radius=0.018, depth=0.26, location=(1.08, -0.2, -0.44), rotation=(math.pi / 2, 0, 0))
    bpy.context.object.data.materials.append(steel)
    bpy.ops.mesh.primitive_cylinder_add(vertices=16, radius=0.016, depth=0.24, location=(1.0, -0.33, -0.52), rotation=(0, math.radians(40), 0))
    bpy.context.object.data.materials.append(steel)
    ball((0.92, -0.36, -0.62), 0.055, cork, (1.0, 1.4, 1.0))
    s.render.filepath = str(OUT / f"rod-{kind}.png")
    bpy.ops.render.render(write_still=True)
    print("made", kind, flush=True)
