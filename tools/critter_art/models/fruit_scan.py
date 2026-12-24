"""Pictures of a scanned fruit for Critter Faces, one every few degrees of a head's turn (bpy 5.3):

    python fruit_scan.py <fruit.gltf> <rendered/fruit-banana> [first turn] [tip] [step] [mesh]

The fruit are free 3D scans from Poly Haven, every one CC0 (public domain, https://polyhaven.com/license), the 2k glTF
of each: bananas (Alexander Shulha), food_apple_01, food_lime_01, food_pomegranate_01, food_kiwi_01 (Oliver Harries),
lemon, yellow_onion (Kuutti Siitonen), food_pears_asian_01 (Amal Kumar). As packed: bananas 0 90 5 bananas_d,
food_pears_asian_01 90 0 5, yellow_onion 150 0 5, the rest 0 0 10.

Matte and softly lit (user 2026-12-23: "any way to limit the shine"), see-through behind."""
import math
import os
import sys

import bpy
from mathutils import Vector

src, out = sys.argv[1:3]
turn, tip = (float(v) for v in (sys.argv[3:5] + ["0", "0"])[:2]) if len(sys.argv) > 4 else (0.0, 0.0)
step = int(sys.argv[5]) if len(sys.argv) > 5 else 10
keep = sys.argv[6] if len(sys.argv) > 6 else ""
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.import_scene.gltf(filepath=src)
meshes = sorted((o for o in bpy.context.scene.objects if o.type == "MESH"), key=lambda o: o.name)
fruit = next((o for o in meshes if o.name == keep), meshes[0])
for o in meshes:
    if o is not fruit:
        bpy.data.objects.remove(o)
fruit.parent = None
fruit.rotation_mode = "XYZ"
fruit.rotation_euler = (math.radians(tip), 0, math.radians(turn))
for material in fruit.data.materials:
    tree = material.node_tree
    for node in [n for n in tree.nodes if n.type == "BSDF_PRINCIPLED"]:
        for link in list(node.inputs["Roughness"].links):
            tree.links.remove(link)
        node.inputs["Roughness"].default_value = 0.85
        node.inputs["Specular IOR Level"].default_value = 0.12
bpy.context.view_layer.update()
corners = [fruit.matrix_world @ Vector(c) for c in fruit.bound_box]
low, high = (Vector([f(p[i] for p in corners) for i in range(3)]) for f in (min, max))
middle, reach = (low + high) / 2, (high - low).length / 2

s = bpy.context.scene
s.render.engine = "CYCLES"
s.cycles.samples, s.cycles.use_denoising = 24, True
s.render.film_transparent = True
s.render.resolution_x = s.render.resolution_y = 640
s.view_settings.view_transform, s.view_settings.exposure = "Standard", float(os.environ.get("EXPOSURE", "-0.55"))
camera = bpy.data.objects.new("camera", bpy.data.cameras.new("camera"))
s.collection.objects.link(camera)
s.camera = camera
camera.data.type = "ORTHO"
camera.data.ortho_scale = max(high.z - low.z, high.x - low.x) * 1.08
camera.location = middle + Vector((0, -reach * 4, 0))
camera.rotation_euler = (math.pi / 2, 0, 0)
world = bpy.data.worlds.new("world")
s.world = world
world.use_nodes = True
world.node_tree.nodes["Background"].inputs[1].default_value = 0.6
for at, power, size in (((-1.2, -2.4, 1.6), 150, 6), ((2, -1.5, 0.3), 80, 6), ((0.5, 2.5, 1.5), 50, 4)):
    light = bpy.data.objects.new("light", bpy.data.lights.new("light", "AREA"))
    light.data.energy, light.data.size = power * reach * reach * 4, reach * size
    light.location = middle + Vector(at) * reach * 1.5
    light.rotation_euler = (middle - light.location).to_track_quat("-Z", "Y").to_euler()
    s.collection.objects.link(light)
for a in range(-40, 41, step):
    fruit.rotation_euler[2] = math.radians(turn + a)
    s.render.filepath = f"{out}{a:+03d}.png"
    bpy.ops.render.render(write_still=True)
