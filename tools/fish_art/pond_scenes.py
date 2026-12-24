"""Pond Cast's ponds, built in Blender from real plants, rocks and wood: 5 spots x 4 seasons x day and night.

    python pond_scenes.py <Poly Haven folder> <out dir> [spot-season ...]        (a Python with Blender's bpy and numpy)

The camera, the pond's shape, the dock and the ice hole are the game's own numbers (store/pond_cast.py), so the rod, the
line and the bobber it draws on top land in the right place. Trees, grass, flowers, rocks, lanterns and ground pictures are
Poly Haven's (CC0, listed in SOURCES.md); the dock, reeds, lily pads, palms and snow are modelled here. DRAFT=1 is quick.
"""

from __future__ import annotations

import math
import os
import random
import sys
from pathlib import Path

import bpy  # isort: skip
import numpy as np
from mathutils import Euler, Matrix, Vector
from PIL import Image, ImageChops, ImageDraw, ImageFilter

HAVEN, OUT, WANT = Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3:]
OUT.mkdir(parents=True, exist_ok=True)
DRAFT = bool(os.environ.get("DRAFT"))
WIDE, HIGH, SAMPLES = (684, 376, 24) if DRAFT else (1026, 564, 28)
TAU = math.tau
# from store/pond_cast.py: x across, y up, z away; here that is x, z, y
SCENE = (28.0, 108.0, 712.0, 484.0)
EYE, LOOK_AT, FOV = (0.0, 31.0, -60.0), (0.0, 0.0, -4.0), 36.0
# Two more views of each pond for a cast (VIEW=behind|close|fight; the game's VIEWS in store/pond_cast.py): from behind the
# angler on the dock, and low over the water right at the float, with the far bank out of focus.
VIEWS = {"behind": ((-17.0, 10.0, -31.0), (1.0, -3.5, 3.0), 38.0, 0.0), "close": ((1.2, 1.5, -8.5), (5.0, 0.5, 1.0), 26.0, 0.9),
         "fight": ((-15.5, 6.0, -21.5), (0.0, -2.5, -1.0), 40.0, 0.0)}
VIEW = os.environ.get("VIEW", "")
BLUR = 0.0  # the lens's f-stop when the far bank should blur (0: everything sharp)
if VIEW:
    EYE, LOOK_AT, FOV, BLUR = VIEWS[VIEW]
POND_A, POND_B, BOBBER, DOCK_X, DOCK_END = 30.0, 19.0, (5.0, 0.0, 1.0), -11.0, -8.0
ISLE = (20.0, 36.0, 9.0)
SPOTS = {
    "garden": {"pads": 7, "reeds": 5, "flowers": 620, "firs": 0.35},
    "marsh": {"pads": 11, "reeds": 11, "flowers": 160, "firs": 0.15},
    "lantern": {"pads": 6, "reeds": 3, "flowers": 160, "firs": 0.3},
    "pine": {"pads": 0, "reeds": 2, "flowers": 90, "firs": 1.0},
    "cove": {"pads": 0, "reeds": 0, "flowers": 0, "firs": 0.0},
}
SEASONS = ("spring", "summer", "fall", "winter")
METRE = 3.33  # game units in a metre


def shore(x, z):
    return np.hypot(np.asarray(x) / POND_A, np.asarray(z) / POND_B)


def bank(x, z):
    r = shore(x, z)
    part = np.clip((r - 0.95) / 0.4, 0, 1)
    part = part * part * (3 - 2 * part)
    out = -0.2 + 1.9 * part + (1.4 * np.sin(x * 0.17 + 0.6) * np.cos(z * 0.15) + 0.8) * part * np.minimum(1, r - 0.95)
    return np.where(r < 0.95, -4.5 * (1 - (r / 0.95) ** 2) - 0.2, out)


def sea_bank(x, z):
    out = np.clip((z - 2) / 14, 0, 1)
    out = out * out * (3 - 2 * out)
    isle = np.hypot((x - ISLE[0]) / ISLE[2], (z - ISLE[1]) / (ISLE[2] * 0.7))
    return np.maximum(bank(x, z) * (1 - out) - 3.2 * out, 1.9 - 2.4 * isle ** 1.6)


def rough(x, z):
    """Small bumps in the ground, so no edge is a drawn line."""
    return (np.sin(x * 0.9 + 1.3 * np.sin(z * 0.7)) * np.cos(z * 1.1 + np.sin(x * 0.6)) * 0.16 +
            np.sin(x * 2.3 + z * 1.7) * np.cos(z * 2.9 - x) * 0.06)


def path(x, z):
    """How much the ground dips under the dock, so the boards stay clear of it all the way."""
    return 1.7 * np.exp(-((np.asarray(x) - DOCK_X) / 4.2) ** 4) * np.clip((-9 - np.asarray(z)) / 6, 0, 1)


def linear(code):
    raw = [int(code[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    return (*(c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in raw), 1.0)


# Materials -------------------------------------------------------------------------------------------------------

class Paint:
    """A small helper round a material's nodes."""

    def __init__(self, name="paint", material=None):
        self.m = material or bpy.data.materials.new(name)
        self.m.use_nodes = True
        self.nodes, self.links = self.m.node_tree.nodes, self.m.node_tree.links
        self.p = next((n for n in self.nodes if n.type == "BSDF_PRINCIPLED"), None)

    def add(self, kind, **values):
        n = self.nodes.new(f"ShaderNode{kind}")
        for key, value in values.items():
            if key in n.bl_rna.properties and not key[0].isupper():
                setattr(n, key, value)
            else:
                n.inputs[key.replace("_", " ")].default_value = value
        return n

    def link(self, a, b):
        self.links.new(a, b)
        return b

    def mix(self, share, a, b):
        n = self.nodes.new("ShaderNodeMix")
        n.data_type = "RGBA"
        for socket, value in ((n.inputs[0], share), (n.inputs[6], a), (n.inputs[7], b)):
            if isinstance(value, (tuple, float, int)):
                socket.default_value = value
            else:
                self.links.new(value, socket)
        return n.outputs[2]

    def noise(self, scale, detail=6, where="Object"):
        n = self.add("TexNoise", Scale=scale, Detail=detail)
        self.links.new(self.add("TexCoord").outputs[where], n.inputs["Vector"])
        return n.outputs[0]

    def between(self, value, low, high):
        n = self.add("MapRange")
        n.interpolation_type = "SMOOTHSTEP"
        n.inputs[1].default_value, n.inputs[2].default_value = low, high
        self.links.new(value, n.inputs[0])
        return n.outputs[0]

    def picture(self, name, size, colour=True):
        n = self.add("TexImage")
        n.image = bpy.data.images.load(str(HAVEN / "tex" / f"{name}.jpg"), check_existing=True)
        if not colour:
            n.image.colorspace_settings.name = "Non-Color"
        scale = self.add("Mapping")
        scale.inputs["Scale"].default_value = (1 / size,) * 3
        scale.inputs["Rotation"].default_value = (0, 0, 0.4)
        self.links.new(self.add("TexCoord").outputs["Object"], scale.inputs[0])
        self.links.new(scale.outputs[0], n.inputs[0])
        return n.outputs[0]

    def bump(self, height, deep=0.5, far=0.2):
        n = self.add("Bump", Strength=deep, Distance=far)
        self.links.new(height, n.inputs["Height"])
        return n.outputs[0]

    def colour(self, value):
        socket = self.p.inputs["Base Color"]
        if isinstance(value, tuple):
            socket.default_value = value
        else:
            self.links.new(value, socket)


def plain(color, rough=0.6, metal=0.0, grain=0.0, deep=0.4, glow=0.0, soft=0.0, vary=""):
    q = Paint()
    q.p.inputs["Roughness"].default_value, q.p.inputs["Metallic"].default_value = rough, metal
    q.p.inputs["Subsurface Weight"].default_value = soft
    q.colour(q.mix(q.between(q.noise(grain or 3), 0.35, 0.7), linear(color), linear(vary)) if vary else linear(color))
    if grain:
        q.links.new(q.bump(q.noise(grain), deep, 0.1), q.p.inputs["Normal"])
    if glow:
        q.p.inputs["Emission Color"].default_value, q.p.inputs["Emission Strength"].default_value = linear(color), glow
    return q.m


def dress(material, season, tint=None, snow=0.0):
    """Give a Poly Haven material the season: its leaves recoloured by brightness, snow lying on what faces up."""
    q = Paint(material=material)
    socket = q.p.inputs["Base Color"]
    if tint and socket.is_linked:
        grey = q.add("RGBToBW")
        q.link(socket.links[0].from_socket, grey.inputs[0])
        ramp = q.add("ValToRGB")
        dark, light = (linear(c) for c in tint)
        ramp.color_ramp.elements[0].color, ramp.color_ramp.elements[1].color = dark, light
        ramp.color_ramp.elements[1].position = 0.22
        q.link(grey.outputs[0], ramp.inputs[0])
        vary = q.add("ObjectInfo")
        hue = q.add("HueSaturation")
        q.link(q.add("MapRange", To_Min=0.482, To_Max=0.518).inputs[0], hue.inputs["Hue"]) if False else None
        spread = q.add("MapRange")
        spread.inputs[3].default_value, spread.inputs[4].default_value = 0.478, 0.522
        q.link(vary.outputs["Random"], spread.inputs[0])
        q.link(spread.outputs[0], hue.inputs["Hue"])
        q.link(ramp.outputs[0], hue.inputs["Color"])
        q.link(hue.outputs[0], socket)
    if snow:
        up = q.add("NewGeometry")
        split = q.add("SeparateXYZ")
        q.link(up.outputs["Normal"], split.inputs[0])
        lie = q.between(split.outputs[2], 0.62 - snow, 0.95 - snow)
        base = socket.links[0].from_socket if socket.is_linked else tuple(socket.default_value)
        q.link(q.mix(lie, base, (0.86, 0.90, 0.96, 1)), socket)


# Shapes ----------------------------------------------------------------------------------------------------------

def mesh(name, verts, faces, materials=(), smooth=True, slots=None):
    data = bpy.data.meshes.new(name)
    data.from_pydata([tuple(map(float, v)) for v in verts], [], [tuple(map(int, f)) for f in faces])
    for m in materials if isinstance(materials, (list, tuple)) else (materials,):
        data.materials.append(m)
    data.polygons.foreach_set("use_smooth", [smooth] * len(data.polygons))
    if slots is not None:
        data.polygons.foreach_set("material_index", slots)
    return data


def put(data, at, turn=(0, 0, 0), size=1.0, parent=None):
    o = bpy.data.objects.new(data.name, data)
    o.location, o.rotation_euler = at, turn
    o.scale = (size,) * 3 if np.isscalar(size) else size
    bpy.context.scene.collection.objects.link(o)
    return o


class Build:
    """Collects tubes, blades and lumps into one mesh with several materials."""

    def __init__(self):
        self.v, self.f, self.s = [], [], []

    def tube(self, line, radii, slot=0, around=10, flat=1.0):
        line, start = [Vector(p) for p in line], len(self.v)
        for i, at in enumerate(line):
            ahead = (line[min(i + 1, len(line) - 1)] - line[max(i - 1, 0)]).normalized()
            side = ahead.cross(Vector((0.31, 0.95, 0.05))).normalized()
            out = ahead.cross(side)
            r = radii[i] if hasattr(radii, "__len__") else radii
            for k in range(around):
                a = TAU * k / around
                self.v.append(at + (side * math.cos(a) + out * math.sin(a) * flat) * r)
        rings = len(line)
        self.f += [(start + r * around + k, start + r * around + (k + 1) % around, start + (r + 1) * around + (k + 1) % around,
                    start + (r + 1) * around + k) for r in range(rings - 1) for k in range(around)]
        self.f += [tuple(start + k for k in reversed(range(around))), tuple(start + (rings - 1) * around + k for k in range(around))]
        self.s += [slot] * ((rings - 1) * around + 2)
        return self

    def blade(self, line, width, slot=0, across=(1, 0, 0), fold=0.25):
        """A leaf: a ribbon folded along its middle, wide in the middle and pointed at the end."""
        start, across = len(self.v), Vector(across).normalized()
        n = len(line)
        for i, at in enumerate(line):
            s = i / (n - 1)
            w = width * (min(1.0, 0.45 + s * 3) * (1 - s ** 2.2) ** 0.8 + 0.01)
            at = Vector(at)
            self.v += [at - across * w + Vector((0, 0, w * fold)), at, at + across * w + Vector((0, 0, w * fold))]
        for i in range(n - 1):
            a = start + i * 3
            self.f += [(a, a + 1, a + 4, a + 3), (a + 1, a + 2, a + 5, a + 4)]
            self.s += [slot, slot]
        return self

    def done(self, name, materials):
        return mesh(name, self.v, self.f, materials, slots=self.s)


def lump(data_materials, seed=1, detail=40, knobs=0.12):
    """A rounded, slightly uneven ball."""
    rng = np.random.default_rng(seed)
    waves = [(rng.normal(size=3) * k, rng.uniform(0, 6), knobs / k) for k in (1.5, 2, 3, 4.5, 6)]
    verts, faces = [], []
    for i in range(detail + 1):
        t = math.pi * i / detail
        for j in range(detail * 2):
            a = TAU * j / (detail * 2)
            v = np.array([math.sin(t) * math.cos(a), math.sin(t) * math.sin(a), math.cos(t)])
            verts.append(v * (1 + sum(h * math.sin(float(v @ k) + p) for k, p, h in waves)))
    m = detail * 2
    faces = [(i * m + j, i * m + (j + 1) % m, (i + 1) * m + (j + 1) % m, (i + 1) * m + j) for i in range(detail) for j in range(m)]
    return mesh("lump", verts, [tuple(reversed(f)) for f in faces], data_materials)


_LOADED: dict[str, dict] = {}


def haven(name):
    """The meshes of a Poly Haven model by object name, standing at the origin, in game units."""
    if name not in _LOADED:
        before = set(bpy.data.objects)
        bpy.ops.import_scene.gltf(filepath=str(HAVEN / name / f"{name}.gltf"))
        found = {}
        bpy.context.view_layer.update()
        for o in [o for o in bpy.data.objects if o not in before]:
            if o.type == "MESH":
                o.data = o.data.copy()  # some of a model's parts share one mesh
                o.data.transform(Matrix.Scale(METRE, 4) @ Matrix.Diagonal((*o.matrix_world.to_scale(), 1)))
                found[o.name] = o.data
            bpy.data.objects.remove(o)
        _LOADED[name] = found
    return _LOADED[name]


def without(data, word):
    """A copy of a mesh with every face of one material taken off (a tree with no leaves)."""
    import bmesh

    gone = [i for i, m in enumerate(data.materials) if word in m.name]
    b = bmesh.new()
    b.from_mesh(data)
    bmesh.ops.delete(b, geom=[f for f in b.faces if f.material_index in gone], context="FACES")
    out = data.copy()
    b.to_mesh(out)
    b.free()
    return out


# The place -------------------------------------------------------------------------------------------------------

def ground(spot, season):
    sea, winter = spot == "cove", season == "winter" and spot != "cove"
    level = sea_bank if sea else bank
    xs = np.concatenate([np.linspace(-130, -52, 60), np.linspace(-51.6, 51.6, 380), np.linspace(52, 130, 60)])
    zs = np.concatenate([np.linspace(-56, 30, 330), np.linspace(30.6, 190, 120)])
    gx, gz = np.meshgrid(xs, zs)
    bumps = rough(gx, gz) * np.clip(np.abs(shore(gx, gz) - 0.9) * 3, 0.35, 1) * (0.5 if sea else 1.0)
    gy = level(gx, gz) + bumps - path(gx, gz)
    n = len(xs)
    faces = [(r * n + c, r * n + c + 1, (r + 1) * n + c + 1, (r + 1) * n + c) for r in range(len(zs) - 1) for c in range(n - 1)]
    q = Paint("ground")
    q.p.inputs["Roughness"].default_value = 0.92
    height = q.add("SeparateXYZ")
    q.link(q.add("NewGeometry").outputs["Position"], height.inputs[0])
    wobble = q.add("Math", operation="MULTIPLY_ADD")
    q.link(q.noise(0.35, 8), wobble.inputs[0])
    wobble.inputs[1].default_value = 1.5
    q.link(height.outputs[2], wobble.inputs[2])  # height + a ragged edge
    if sea:
        sand = q.mix(0.45 if season != "winter" else 0.75, q.picture("coast_sand_01_d", 9), linear("#f3dfb2" if season != "winter" else "#c9c0aa"))
        wet = q.between(height.outputs[2], 0.55, 0.05)
        q.colour(q.mix(wet, sand, q.mix(0.5, sand, linear("#a8875a"))))
        q.links.new(q.bump(q.picture("coast_sand_01_d", 9, False), 0.5, 0.25), q.p.inputs["Normal"])
        q.p.inputs["Roughness"].default_value = 0.85
    elif winter:
        snow = q.mix(0.55, q.picture("snow_02_d", 10), linear("#eef4fb"))
        q.colour(q.mix(q.between(wobble.outputs[0], 0.95, 0.55), snow, q.mix(0.4, q.picture("river_small_rocks_d", 8), linear("#c9d4e0"))))
        q.links.new(q.bump(q.noise(0.8, 10), 0.6, 0.5), q.p.inputs["Normal"])
        q.p.inputs["Subsurface Weight"].default_value = 0.15
    else:
        turf = {"spring": "#5f8f34", "summer": "#4f7f2c", "fall": "#8a7a34"}[season]
        if spot == "marsh":
            turf = "#6d7434" if season != "fall" else "#80692f"
        elif spot == "pine":
            turf = "#4f6a30" if season != "fall" else "#6d6a30"
        floor = q.picture("forest_ground_04_d" if spot == "pine" else "leafy_grass_d", 12)
        grass = q.mix(0.55, floor, linear(turf))
        mud = q.mix(0.35, q.picture("brown_mud_leaves_01_d", 11), linear("#8d7a55" if spot != "marsh" else "#5a4a30"))
        stones = q.mix(0.25, q.picture("river_small_rocks_d", 9), linear("#a4987c"))
        damp = q.mix(q.between(wobble.outputs[0], 0.55, 0.95), stones, mud)
        q.colour(q.mix(q.between(wobble.outputs[0], 1.15, 1.6), damp, grass))
        q.links.new(q.bump(q.picture("river_small_rocks_d", 9, False), 0.5, 0.2), q.p.inputs["Normal"])
    put(mesh("ground", np.stack([gx, gz, gy], -1).reshape(-1, 3), faces, q.m), (0, 0, 0))
    return lambda x, z: float(level(x, z) + rough(x, z) * np.clip(abs(shore(x, z) - 0.9) * 3, 0.35, 1) * (0.5 if sea else 1.0) - path(x, z))


WATERS = {  # shallow, deep
    "garden": ("#6fb0a4", "#1f6470"), "marsh": ("#a8905a", "#55512f"), "lantern": ("#5a9f98", "#1a5563"),
    "pine": ("#5fa0b0", "#184f70"), "cove": ("#5fd6cc", "#1a7fae"),
}


def water(spot, season):
    sea = spot == "cove"
    level = sea_bank if sea else bank
    span = (-240, 240, -20, 260) if sea else (-POND_A * 1.12, POND_A * 1.12, -POND_B * 1.12, POND_B * 1.12)
    xs = np.linspace(*span[:2], 420) if not sea else np.concatenate([np.linspace(-240, -46, 50), np.linspace(-45, 45, 380), np.linspace(46, 240, 50)])
    zs = np.linspace(*span[2:], 300) if not sea else np.concatenate([np.linspace(-20, 48, 330), np.linspace(49, 260, 90)])
    gx, gz = np.meshgrid(xs, zs)
    deep = np.clip(-(level(gx, gz) + rough(gx, gz) * 0.4), 0, 6)
    n = len(xs)
    faces = [(r * n + c, r * n + c + 1, (r + 1) * n + c + 1, (r + 1) * n + c) for r in range(len(zs) - 1) for c in range(n - 1)]
    if not sea:
        mid = shore((gx[:-1, :-1] + gx[1:, 1:]) / 2, (gz[:-1, :-1] + gz[1:, 1:]) / 2).ravel()
        faces = [f for f, r in zip(faces, mid, strict=True) if r < 1.1]
    data = mesh("water", np.stack([gx, gz, np.zeros_like(gx)], -1).reshape(-1, 3), faces)
    layer = data.attributes.new("deep", "FLOAT", "POINT")
    layer.data.foreach_set("value", deep.ravel().astype("f4"))
    shallow, far = (linear(c) for c in WATERS[spot])
    if sea and season == "winter":
        shallow, far = linear("#7fa3ac"), linear("#23465f")
    if season == "fall" and not sea:
        far = tuple(a * 0.75 + b * 0.25 for a, b in zip(far, linear("#3a4a34"), strict=True))
    q = Paint("water")
    q.nodes.remove(q.p)
    q.p = None
    here = q.add("Attribute", attribute_name="deep").outputs["Fac"]
    body = q.add("BsdfDiffuse")
    q.link(q.mix(q.between(here, 0.0, 3.6), shallow, far), body.inputs[0])
    clear = q.add("BsdfTransparent")
    clear.inputs[0].default_value = (0.80, 0.93, 0.92, 1)
    inside = q.add("MixShader")
    thick = q.add("Math", operation="MULTIPLY")
    q.link(q.between(here, -0.4, 2.6 if not sea else 2.2), thick.inputs[0])
    thick.inputs[1].default_value = 0.80  # the shadows of fish show through, faintly
    q.link(thick.outputs[0], inside.inputs[0])
    q.link(clear.outputs[0], inside.inputs[1])
    q.link(body.outputs[0], inside.inputs[2])
    ripples = q.add("Mapping")
    ripples.inputs["Scale"].default_value = (0.45, 1.0, 1)
    q.link(q.add("TexCoord").outputs["Object"], ripples.inputs[0])
    waves = q.add("TexNoise", Scale=0.55 if not sea else 0.4, Detail=5, Roughness=0.55, Distortion=0.6)
    q.link(ripples.outputs[0], waves.inputs["Vector"])
    wavy = q.bump(waves.outputs[0], 0.35 if not sea else 0.6, 0.5 if not sea else 1.1)
    shine = q.add("BsdfGlossy", Roughness=0.05)
    q.link(wavy, shine.inputs["Normal"])
    edge = q.add("Fresnel", IOR=1.75)
    q.link(wavy, edge.inputs["Normal"])
    top = q.add("MixShader")
    q.link(edge.outputs[0], top.inputs[0])
    q.link(inside.outputs[0], top.inputs[1])
    q.link(shine.outputs[0], top.inputs[2])
    # foam where it meets the beach; a thin bright wet line round a pond
    froth = q.add("Math", operation="MULTIPLY_ADD")
    q.link(q.noise(1.6 if sea else 2.4, 8), froth.inputs[0])
    froth.inputs[1].default_value = -0.75 if sea else -0.16
    q.link(here, froth.inputs[2])
    foam = q.add("BsdfDiffuse")
    foam.inputs[0].default_value = (0.92, 0.96, 0.96, 1)
    last = q.add("MixShader")
    share = q.add("Math", operation="MULTIPLY")
    q.link(q.between(froth.outputs[0], 0.03 if sea else 0.0, -0.22 if sea else -0.06), share.inputs[0])
    share.inputs[1].default_value = 0.85 if sea else 0.13
    q.link(share.outputs[0], last.inputs[0])
    q.link(top.outputs[0], last.inputs[1])
    q.link(foam.outputs[0], last.inputs[2])
    out = next(n for n in q.nodes if n.type == "OUTPUT_MATERIAL")
    q.link(last.outputs[0], out.inputs[0])
    data.materials.append(q.m)
    put(data, (0, 0, 0))
    dark = plain("#0a1a1f", 0.8)
    for fx, fz, long, turn in ((-12, 6, 4.0, 0.3), (13, -6, 3.2, 2.6), (16, 8, 4.6, 3.4), (-18, -3, 2.8, 5.6)):  # fish below
        b = Build()
        s = np.linspace(0, 1, 26)
        b.tube([(long * (1 - 2.1 * t), 0.18 * long * math.sin(t * 4), 0) for t in s],
               [long * 0.15 * (math.sin(math.pi * min(1, t * 1.02) ** 0.7) ** 0.8 * (1 - 0.35 * t) + 0.03) for t in s], around=14, flat=0.8)
        for up in (-1, 1):
            b.blade([(-long * 1.02, 0.18 * long * math.sin(4), 0), (-long * 1.25, up * long * 0.16, 0), (-long * 1.5, up * long * 0.36, 0)], long * 0.10, across=(0.3, 1, 0))
        put(b.done("fish", dark), (fx, fz, -1.0), (0, 0, turn))


def ice(rng):
    around, rings = 200, 60
    verts = [(0, 0, 0)] + [(POND_A * 1.06 * r / rings * math.cos(TAU * a / around), POND_B * 1.06 * r / rings * math.sin(TAU * a / around), 0)
                           for r in range(1, rings + 1) for a in range(around)]
    faces = [(0, 1 + a, 1 + (a + 1) % around) for a in range(around)]
    faces += [(1 + r * around + a, 1 + (r + 1) * around + a, 1 + (r + 1) * around + (a + 1) % around, 1 + r * around + (a + 1) % around)
              for r in range(rings - 1) for a in range(around)]
    q = Paint("ice")
    cracks = q.add("TexVoronoi", feature="DISTANCE_TO_EDGE", Scale=0.095)
    bend = q.add("Mapping")
    warp = q.add("MixRGB", blend_type="ADD")
    warp.inputs[0].default_value = 5.0
    where = q.add("TexCoord").outputs["Object"]
    twist = q.add("TexNoise", Scale=0.35, Detail=5)
    q.link(where, twist.inputs["Vector"])
    q.link(where, warp.inputs[1])
    q.link(twist.outputs[1], warp.inputs[2])
    q.link(warp.outputs[0], bend.inputs[0])
    q.link(bend.outputs[0], cracks.inputs["Vector"])
    line = q.add("Math", operation="MULTIPLY")
    q.link(q.between(cracks.outputs[0], 0.010, 0.0), line.inputs[0])
    q.link(q.between(q.noise(0.085, 3), 0.47, 0.60), line.inputs[1])  # only here and there
    line = line.outputs[0]
    blue = q.mix(q.between(q.noise(0.16, 7), 0.3, 0.7), linear("#8fbdd6"), linear("#c4e0ee"))
    cracked = q.mix(line, blue, linear("#f2fafe"))
    drift = q.between(q.noise(0.10, 9), 0.52, 0.66)
    q.colour(q.mix(drift, cracked, linear("#eef5fb")))
    shiny = q.add("MapRange")
    q.link(drift, shiny.inputs[0])
    shiny.inputs[3].default_value, shiny.inputs[4].default_value = 0.12, 0.85
    q.link(shiny.outputs[0], q.p.inputs["Roughness"])
    q.p.inputs["Subsurface Weight"].default_value = 0.2
    q.links.new(q.bump(drift, 0.5, 0.25), q.p.inputs["Normal"])
    put(mesh("ice", verts, faces, q.m), (0, 0, 0))
    bx, _, bz = BOBBER
    disc = mesh("hole", [(math.cos(TAU * a / 80) * (2.95 + 0.12 * math.sin(a * 0.9)), math.sin(TAU * a / 80) * (2.95 + 0.12 * math.sin(a * 0.7)), 0) for a in range(80)], [tuple(range(80))], plain("#06202f", 0.04))
    put(disc, (bx, bz, 0.03))
    snow = plain("#f4f8fc", 0.9, grain=2.2, deep=0.5, soft=0.2)
    clump = lump(snow, 3, 16)
    for i in range(70):  # the ice shaved out of the hole, heaped round it
        a = TAU * i / 70 + rng.uniform(-0.05, 0.05)
        r = 3.25 + rng.uniform(-0.05, 0.75)
        put(clump, (bx + r * math.cos(a), bz + r * math.sin(a), 0.05), (rng.uniform(0, 3), rng.uniform(0, 3), 0), rng.uniform(0.18, 0.5))


def dock(season, spot, rng):
    snowy = season == "winter" and spot != "cove"
    q = Paint("planks")
    vary = q.add("ObjectInfo").outputs["Random"]
    wood = q.add("TexImage")
    wood.image = bpy.data.images.load(str(HAVEN / "tex" / "brown_planks_03_d.jpg"), check_existing=True)
    spread = q.add("Mapping")
    spread.inputs["Scale"].default_value = (0.13, 0.13, 0.13)
    shift = q.add("VectorMath", operation="ADD")
    q.link(q.add("TexCoord").outputs["Object"], shift.inputs[0])
    far = q.add("VectorMath", operation="SCALE")
    far.inputs[0].default_value = (13, 7, 0)
    q.link(vary, far.inputs[3])
    q.link(far.outputs[0], shift.inputs[1])
    q.link(shift.outputs[0], spread.inputs[0])
    grainy = q.add("TexNoise", Scale=1.0, Detail=9, Roughness=0.65)
    long = q.add("Mapping")
    long.inputs["Scale"].default_value = (0.5, 7, 7)
    q.link(shift.outputs[0], long.inputs[0])
    q.link(long.outputs[0], grainy.inputs["Vector"])
    base = q.mix(q.between(grainy.outputs[0], 0.35, 0.68), linear("#7d5c3c"), linear("#c29c6e"))
    toned = q.add("HueSaturation")
    q.link(base, toned.inputs["Color"])
    light = q.add("MapRange")
    q.link(vary, light.inputs[0])
    light.inputs[3].default_value, light.inputs[4].default_value = 0.72, 1.18
    q.link(light.outputs[0], toned.inputs["Value"])
    q.colour(toned.outputs[0])
    q.p.inputs["Roughness"].default_value = 0.7
    q.links.new(q.bump(grainy.outputs[0], 0.5, 0.06), q.p.inputs["Normal"])
    if snowy:
        dress(q.m, season, snow=0.12)
    step = (DOCK_END + 38) / 22
    nail = plain("#4a4644", 0.4, 0.9)
    head = lump(nail, 1, 6, 0)
    snow = plain("#f3f7fc", 0.9, grain=1.6, soft=0.2)
    for i in range(22):
        z = -38 + step * (i + 0.5)
        n = 26
        side = [(-1, -1), (-0.82, -1), (0.82, -1), (1, -1), (1, 1), (0.82, 1), (-0.82, 1), (-1, 1)]
        verts = []
        for k in range(n + 1):  # a sawn board: edges eased, slightly bowed and worn
            u = 2 * k / n - 1
            wear = 1 - 0.05 * abs(u) ** 14 + 0.012 * math.sin(k * 1.7 + i)
            for y, h in side:
                ease = 0.88 if abs(y) == 1 else 1.0
                verts.append((u * 2.85, y * step * 0.465 * wear, h * 0.17 * ease))
        m = len(side)
        faces = [(r * m + c, (r + 1) * m + c, (r + 1) * m + (c + 1) % m, r * m + (c + 1) % m) for r in range(n) for c in range(m)]
        faces += [tuple(range(m)), tuple(n * m + c for c in reversed(range(m)))]
        board = mesh("board", verts, faces, q.m, smooth=False)
        put(board, (DOCK_X + rng.uniform(-0.1, 0.1), z, 1.55 + rng.uniform(-0.02, 0.02)), (rng.uniform(-0.01, 0.01), rng.uniform(-0.006, 0.006), rng.uniform(-0.012, 0.012)))
        for s in (-2.35, 2.35):
            for t in (-0.22, 0.22):
                put(head, (DOCK_X + s, z + t * step, 1.73), size=(0.055, 0.055, 0.02))
        if snowy and i % 4 != 2:
            b = Build()
            wide = rng.uniform(1.2, 2.3)
            b.tube([(-wide + 2 * wide * k / 12, 0.08 * math.sin(k * 1.3 + i), 0) for k in range(13)], [step * 0.40 * (math.sin(math.pi * (k + 0.6) / 13.2) ** 0.4) * (0.85 + 0.12 * math.sin(k * 2.1 + i)) for k in range(13)], around=16, flat=0.22)
            put(b.done("drift", snow), (DOCK_X + rng.uniform(-0.5, 0.5), z, 1.76))
    bark = Paint("post")
    bark.colour(bark.mix(0.35, bark.picture("bark_brown_02_d", 3), linear("#7a5a3c")))
    bark.links.new(bark.bump(bark.noise(4, 9), 0.7, 0.15), bark.p.inputs["Normal"])
    if snowy:
        dress(bark.m, season, snow=0.05)
    cut = plain("#b8946a", 0.75, grain=5, vary="#8a6a48")
    for z in (-30, -19, DOCK_END - 0.6):
        for s in (-2.95, 2.95):
            b = Build()
            wob = [(0.03 * math.sin(k * 0.9 + z + s), 0.03 * math.cos(k * 1.1 + s), -3.2 + k * 0.36) for k in range(17)]
            b.tube(wob, [0.44 + 0.02 * math.sin(k * 1.7 + z) - (0.05 if k == 16 else 0) for k in range(17)], around=28)
            b.tube([(wob[-1][0], wob[-1][1], 2.55), (wob[-1][0], wob[-1][1], 2.585)], [0.38, 0.36], slot=1, around=28)
            put(b.done("post", (bark.m, cut)), (DOCK_X + s, z, 0))
            if snowy:
                put(lump(snow, 2, 14), (DOCK_X + s, z, 2.62), size=(0.46, 0.46, 0.24))
    beam = Build()
    for s in (-2.2, 2.2):
        beam.tube([(s, -38, 1.12), (s, DOCK_END - 0.2, 1.12)], 0.24, around=12)
    put(beam.done("beam", bark.m), (DOCK_X, 0, 0))
    if spot != "cove" or season:  # a coil of rope and a small tackle box at the end
        rope = Build()
        line = [((0.95 - 0.012 * k * 0.35) * math.cos(k * 0.32) * 0.72, (0.95 - 0.012 * k * 0.35) * math.sin(k * 0.32) * 0.72, 0.09 + 0.0042 * k) for k in range(96)]
        rope.tube(line, 0.085, around=10)
        put(rope.done("rope", plain("#c9b083", 0.9, grain=9, deep=0.9, vary="#97804f")), (DOCK_X - 1.6, DOCK_END - 4.6, 1.72))
    red, dark, steel = plain("#a8241c", 0.3, vary="#8c1c16"), plain("#26282b", 0.4), plain("#c4c8cc", 0.22, 1.0)
    box = bpy.data.meshes.new("box")
    for size, at, m in (((1.9, 1.15, 0.72), (0, 0, 0.36), red), ((1.98, 1.22, 0.34), (0, 0, 0.90), red), ((1.99, 1.23, 0.05), (0, 0, 0.72), dark)):
        import bmesh

        b = bmesh.new()
        bmesh.ops.create_cube(b, size=1)
        bmesh.ops.scale(b, vec=size, verts=b.verts)
        bmesh.ops.bevel(b, geom=b.edges[:], offset=min(size) * 0.28, segments=5, profile=0.5, affect="EDGES")
        box = bpy.data.meshes.new("box")
        b.to_mesh(box)
        b.free()
        box.materials.append(m)
        box.polygons.foreach_set("use_smooth", [True] * len(box.polygons))
        put(box, (DOCK_X + 1.35 + at[0], DOCK_END - 2.2, 1.73 + at[2]), (0, 0, 0.12))
    b = Build()
    b.tube([(-0.5, 0, 1.06), (-0.48, 0, 1.28), (-0.3, 0, 1.36), (0.3, 0, 1.36), (0.48, 0, 1.28), (0.5, 0, 1.06)], 0.06, around=12)
    for x in (-0.55, 0.55):
        b.tube([(x, -0.62, 0.86), (x, -0.63, 0.62)], 0.09, slot=1, around=10, flat=0.4)
    put(b.done("handle", (dark, steel)), (DOCK_X + 1.35, DOCK_END - 2.2, 1.73), (0, 0, 0.12))


def reeds(spot, season, level, rng):
    dry = season in ("fall", "winter")
    green = plain("#8c7a42" if dry else "#4f7f35", 0.6, grain=1.2, deep=0.1, vary="#6d5c30" if dry else "#76a045", soft=0.05)
    tan = plain("#b39a5e" if dry else "#7f9a4a", 0.6)
    brown = plain("#5a3418", 0.95, grain=14, deep=0.8, vary="#6f4522")
    if season == "winter":
        for m in (green, tan, brown):
            dress(m, season, snow=0.15)
    clumps = []
    for _ in range(6):
        b = Build()
        for _k in range(rng.randint(16, 24) if season != "winter" else 8):
            a, lean, tall = rng.uniform(0, TAU), rng.uniform(0.05, 0.42), rng.uniform(3.2, 6.4)
            x, y = rng.uniform(-0.7, 0.7), rng.uniform(-0.6, 0.6)
            droop = rng.uniform(0.0, 0.35) + (0.25 if dry else 0)
            line = [(x + math.cos(a) * lean * tall * t ** 1.7, y + math.sin(a) * lean * tall * t ** 1.7, tall * (t - droop * t ** 4)) for t in np.linspace(0, 1, 12)]
            b.blade(line, rng.uniform(0.07, 0.13), across=(-math.sin(a + 0.6), math.cos(a + 0.6), 0))
        for _k in range(rng.randint(2, 4)):
            x, y, tall, a = rng.uniform(-0.6, 0.6), rng.uniform(-0.5, 0.5), rng.uniform(4.6, 7.0), rng.uniform(0, TAU)
            top = (x + 0.35 * math.cos(a), y + 0.35 * math.sin(a))
            b.tube([(x + (top[0] - x) * t * t, y + (top[1] - y) * t * t, tall * t) for t in np.linspace(0, 1, 10)], 0.055, slot=1, around=8)
            s = np.linspace(0, 1, 9)
            b.tube([(top[0], top[1], tall + 1.15 * t - 0.2) for t in s], [0.19 * math.sin(math.pi * (0.08 + 0.84 * t)) ** 0.35 for t in s], slot=2, around=14)
            b.tube([(top[0], top[1], tall + 0.9), (top[0], top[1], tall + 1.6)], [0.03, 0.012], slot=1, around=6)
        clumps.append(b.done("reeds", (green, tan, brown)))
    for a in (0.25, 0.5, 0.95, 1.2, 1.9, 2.3, 2.75, 3.6, 5.9, 5.5):
        for _ in range(max(1, SPOTS[spot]["reeds"] // 2)):
            r, t = rng.uniform(0.97, 1.09), a + rng.uniform(-0.09, 0.09)
            x, z = POND_A * r * math.cos(t), POND_B * r * math.sin(t)
            put(rng.choice(clumps), (x, z, level(x, z) - 0.1), (0, 0, rng.uniform(0, TAU)), rng.uniform(0.8, 1.05) * (1.2 if spot == "marsh" else 1))


def lilies(spot, season, rng):
    fall = season == "fall"
    q = Paint("pad")
    where = q.add("TexCoord").outputs["Object"]
    veins = q.add("TexGradient", gradient_type="RADIAL")
    q.link(where, veins.inputs[0])
    wave = q.add("Math", operation="SINE")
    many = q.add("Math", operation="MULTIPLY")
    q.link(veins.outputs[1], many.inputs[0])
    many.inputs[1].default_value = TAU * 17
    q.link(many.outputs[0], wave.inputs[0])
    vein = q.between(wave.outputs[0], 0.90, 1.0)
    leaf = q.mix(q.between(q.noise(1.4, 7), 0.35, 0.7), linear("#3c7a30" if not fall else "#8a7a34"), linear("#5f9a3e" if not fall else "#a8742f"))
    q.colour(q.mix(vein, leaf, linear("#94bb62" if not fall else "#c9a860")))
    q.p.inputs["Roughness"].default_value = 0.32
    q.links.new(q.bump(vein, 0.3, 0.05), q.p.inputs["Normal"])
    kinds = []
    for n in range(4):
        rings, around = 14, 72
        verts, faces = [], []
        for i in range(rings + 1):
            r = i / rings
            for j in range(around + 1):
                a = 0.16 + (TAU - 0.32 * (0.35 + 0.65 * r)) * j / around
                lift = 0.09 * r ** 7 * (1 + math.sin(a * 5 + n)) + 0.03 * math.sin(a * 3 + n) * r
                verts.append((r * math.cos(a) * (1 + 0.025 * math.sin(a * 7 + n)), r * math.sin(a), lift + 0.02))
        w = around + 1
        faces = [(i * w + j, (i + 1) * w + j, (i + 1) * w + j + 1, i * w + j + 1) for i in range(rings) for j in range(around)]
        kinds.append(mesh("pad", verts, faces, q.m))
    spots = ((-17, 9, 3.0), (-12, 12, 2.2), (17, 6, 2.8), (21, 1, 2.0), (12, -11, 2.4), (-22, -2, 2.2), (-6, 14, 2.0), (23, -6, 2.4),
             (-24, 5, 2.6), (6, 13.5, 1.9), (-21, -7, 1.8))[:SPOTS[spot]["pads"]]
    for x, z, r in spots:
        put(rng.choice(kinds), (x, z, 0.03), (0, 0, rng.uniform(0, TAU)), (r, r, 1.6))
        for _ in range(3):  # smaller pads crowd round each big one
            a, s = rng.uniform(0, TAU), rng.uniform(0.35, 0.62) * r
            fx, fz = x + (r + s * 0.8) * math.cos(a), z + (r + s * 0.8) * math.sin(a)
            if shore(fx, fz) < 0.93 and math.hypot(fx - BOBBER[0], fz - BOBBER[2]) > 6:
                put(rng.choice(kinds), (fx, fz, 0.045), (0, 0, rng.uniform(0, TAU)), (s, s, 1.2))
    if season not in ("spring", "summer"):
        return
    petal, heart = plain("#f4a9c4", 0.45, soft=0.35, vary="#fbdce8"), plain("#f2c230", 0.6, grain=8)
    b = Build()
    for ring, (count, long, up, wide) in enumerate(((10, 1.15, 0.25, 0.27), (9, 1.0, 0.62, 0.25), (7, 0.78, 1.0, 0.21), (5, 0.52, 1.3, 0.17))):
        for i in range(count):
            a = TAU * (i + 0.5 * (ring % 2)) / count
            line = [(math.cos(a) * long * (s * math.cos(up) + 0.0), math.sin(a) * long * s * math.cos(up), 0.12 + long * (s ** 1.5) * math.sin(up) + 0.05 * s) for s in np.linspace(0, 1, 9)]
            b.blade(line, wide, across=(-math.sin(a), math.cos(a), 0), fold=0.6)
    b.tube([(0, 0, 0.12), (0, 0, 0.34)], [0.14, 0.2], slot=1, around=16)
    flower = b.done("lily", (petal, heart))
    for x, z in ((-15.2, 10.4), (18.6, 4.2), (-22.4, 0.6), (13.6, -9.4))[:2 if spot == "lantern" else 4]:
        put(flower, (x, z, 0.08), (0, 0, rng.uniform(0, 6)), 1.35)


def floats(season, rng, level, sea):
    """Petals in spring and leaves in fall, on the water and the ground."""
    if sea or season not in ("spring", "fall"):
        return
    looks = ("#f6bcd2", "#fbdbe6", "#ef9dbd") if season == "spring" else ("#c8641e", "#d99a2b", "#a83a1c", "#b9782a")
    kinds = []
    for c in looks:
        for bent in (0.12, 0.3):
            b = Build()
            b.blade([(t - 0.5, 0, bent * (2 * t - 1) ** 2) for t in np.linspace(0, 1, 9)], 0.3 if season == "spring" else 0.36, across=(0, 1, 0), fold=0.35)
            kinds.append(b.done("petal", plain(c, 0.6, soft=0.15)))
    for _ in range(70):
        a, r = rng.uniform(0, TAU), rng.uniform(0.2, 0.93)
        put(rng.choice(kinds), (POND_A * r * math.cos(a), POND_B * r * math.sin(a), 0.03), (0, 0, rng.uniform(0, 6)), rng.uniform(0.45, 0.85))
    for _ in range(900 if season == "fall" else 350):
        x, z = rng.uniform(-50, 50), rng.uniform(-44, 45)
        if shore(x, z) > 1.03:
            put(rng.choice(kinds), (x, z, level(x, z) + (0.5 if shore(x, z) > 1.25 else 0.12)), (rng.uniform(-0.4, 0.4), rng.uniform(-0.4, 0.4), rng.uniform(0, 6)), rng.uniform(0.4, 0.8))


def rocks(spot, season, level, rng):
    sea = spot == "cove"
    mossy = list(haven("rock_moss_set_01").values())
    bare = [*haven("namaqualand_boulder_05").values(), *haven("namaqualand_boulder_02").values()]
    if season == "winter" and not sea:
        for m in {m for d in (*mossy, *bare) for m in d.materials}:
            dress(m, season, snow=0.22)
    where = [(-27, -12, 2.0), (-30, -8, 1.3), (25, -13, 1.8), (29, 9, 2.2), (-6, 19.5, 1.6), (4, -19, 1.2), (31, 6, 1.0), (-3, 20.5, 0.9), (22, -15, 0.9)]
    if sea:
        where = [(-27, -12, 2.4), (-31, -8, 1.5), (26, -14, 2.0), (34, 14, 3.2), (-36, 20, 2.6), (40, 26, 2.2), (37, 11, 1.6), (-33, 17, 1.4), (ISLE[0] + 5.5, ISLE[1] - 2.5, 1.7)]
    if spot == "pine":
        where += [(-34, 12, 2.8), (33, -4, 2.4), (14, 22, 2.0), (-16, -18, 1.8), (-31, 14, 1.4), (17, 21, 1.1)]
    for x, z, size in where:
        data = rng.choice(bare if sea else mossy + bare[:1])
        wide = max(v.co.x for v in data.vertices) - min(v.co.x for v in data.vertices)
        put(data, (x, z, max(level(x, z), -0.9) - size * 0.14), (0, 0, rng.uniform(0, TAU)), size * 2.3 / wide)
    if not sea:
        for _ in range(110):  # stones along the water's edge
            a, r = rng.uniform(0, TAU), rng.uniform(0.985, 1.1)
            x, z = POND_A * r * math.cos(a), POND_B * r * math.sin(a)
            if abs(x - DOCK_X) > 3.4 or z > 0:
                data = rng.choice(mossy)
                put(data, (x, z, level(x, z) - 0.05), (rng.uniform(-0.3, 0.3), rng.uniform(-0.3, 0.3), rng.uniform(0, TAU)), rng.uniform(0.014, 0.05))


def woods(spot, season, level, rng):
    winter = season == "winter"
    firs = list(haven("fir_sapling_medium").values())
    for m in {m for d in firs for m in d.materials}:
        if "twigs" in m.name:
            dress(m, season, ("#0f2413", "#5f8a48"), 0.5 if winter else 0)
        elif winter:
            dress(m, season, snow=0.2)
    leafy = []
    if SPOTS[spot]["firs"] < 1:
        leafy = [*haven("tree_small_02").values(), *haven("island_tree_02").values()]
        if winter:
            leafy = [without(d, "leaves") for d in leafy]
        crowns = {"spring": [("#a8486e", "#ffd3e2")], "summer": [("#1f3f14", "#7fae48")],
                  "fall": [("#7a2a08", "#f0922a"), ("#8a4a06", "#f7c945"), ("#6a1c06", "#e0562a")], "winter": [None]}[season]
        if spot == "marsh":
            crowns = {"spring": [("#33491a", "#a3b85a")], "summer": [("#2a3d12", "#8c9f42")]}.get(season, crowns)
        if spot == "lantern" and season == "summer":
            crowns = [("#1f3f14", "#7fae48"), ("#5f1208", "#c8442a")]
        dressed = []
        for tint in crowns:
            for d in leafy:
                d = d.copy()
                for i, m in enumerate(d.materials):
                    d.materials[i] = m.copy()
                    dress(d.materials[i], season, tint if "leaves" in m.name else None, 0.3 if winter else 0)
                dressed.append(d)
        if season == "spring" and spot != "marsh":  # some still green among the blossom
            for d in leafy:
                d = d.copy()
                for i, m in enumerate(d.materials):
                    d.materials[i] = m.copy()
                    dress(d.materials[i], season, ("#2a4f18", "#9cc45c") if "leaves" in m.name else None)
                dressed.append(d)
        leafy = dressed
    tall = {d.name: max(v.co.z for v in d.vertices) for d in (*firs, *leafy)}
    share = SPOTS[spot]["firs"]
    places = [(-46, 20, 12), (-36, 30, 10), (-20, 34, 13), (2, 36, 10), (22, 33, 12), (40, 24, 11), (52, 10, 13), (-56, 2, 11), (52, -10, 10), (-54, -16, 12), (34, 40, 14), (-8, 44, 12)]
    if share >= 1:
        places += [(-38, 9, 11), (43, 13, 12), (-28, 27, 9), (12, 30, 9), (31, 26, 10), (-41, -8, 10), (42, -4, 10)]
    for row, (z, count) in enumerate(((52, 11), (62, 13), (74, 15), (88, 17), (104, 18))):
        places += [((i - (count - 1) / 2) * (12 + row) + rng.uniform(-3, 3), z + rng.uniform(-4, 4), rng.uniform(12, 16)) for i in range(count)]
    for n, (x, z, high) in enumerate(places):
        fir = rng.random() < share if n >= 12 else (n % 3 == 0 or share >= 1)
        d = rng.choice(firs) if fir or not leafy else leafy[(n * 5 + n // 3) % len(leafy)]
        k = high * ((1.1 if fir else 0.95) if n < 12 else (1.45 if fir else 1.2)) / tall[d.name]
        for part in range(3 if fir and n < 40 else 1):  # these firs are thin saplings: three grown together make a full one
            wide = k * rng.uniform(1.05, 1.25) if fir else k * rng.uniform(0.9, 1.1)
            put(d if not part else rng.choice(firs), (x, z, level(x, z) - 0.2), (0, 0, rng.uniform(0, TAU)), (wide, wide, k * (1 - 0.06 * part)))


def petals(material, tint):
    """The same flower with petals of another colour; its leaves stay green."""
    q = Paint(material=material)
    socket = q.p.inputs["Base Color"]
    was = socket.links[0].from_socket
    split = q.add("SeparateColor")
    q.link(was, split.inputs[0])
    top = q.add("Math", operation="MAXIMUM")
    q.link(split.outputs[0], top.inputs[0])
    q.link(split.outputs[2], top.inputs[1])
    more = q.add("Math", operation="SUBTRACT")
    q.link(top.outputs[0], more.inputs[0])
    q.link(split.outputs[1], more.inputs[1])
    bright = q.add("MixRGB", blend_type="MULTIPLY")
    bright.inputs[0].default_value = 1
    level = q.add("Math", operation="MULTIPLY_ADD")
    q.link(top.outputs[0], level.inputs[0])
    level.inputs[1].default_value, level.inputs[2].default_value = 0.7, 0.45
    q.link(level.outputs[0], bright.inputs[1])
    bright.inputs[2].default_value = linear(tint)
    q.link(q.mix(q.between(more.outputs[0], 0.03, 0.12), was, bright.outputs[0]), socket)
    return material


def meadow(spot, season, level, rng):
    winter = season == "winter"
    tufts = [d for n, d in (*haven("grass_medium_01").items(), *haven("grass_medium_02").items()) if "tiny" not in n]
    low = [d for d in tufts if d in list(haven("grass_medium_01").values())]
    tint = {"spring": ("#3f6a1a", "#a8d45c"), "summer": ("#38601a", "#93c04c"), "fall": ("#66521c", "#d2b45c"), "winter": ("#4a3f24", "#b8a878")}[season]
    if spot == "marsh":
        tint = {"fall": ("#664c1c", "#cca24a"), "winter": tint}.get(season, ("#535c1c", "#b8bc58"))
    for m in {m for d in tufts for m in d.materials}:
        dress(m, season, tint, 0.2 if winter else 0)
    count = {"pine": 12000}.get(spot, 15000) if not winter else 420
    made = 0
    while made < count:
        near = rng.random() < 0.62
        x, z = (rng.uniform(-48, 48), rng.uniform(-47, 22)) if near else (rng.uniform(-75, 75), rng.uniform(18, 70))
        r = float(shore(x, z))
        if r < 1.07 or (r < 1.2 and rng.random() < 0.6) or (abs(x - DOCK_X) < 3.3 and z < 0):
            continue
        d = rng.choice(low if rng.random() < 0.75 else tufts)
        size = rng.uniform(0.9, 1.7) * (0.75 if r < 1.2 else 1)
        put(d, (x, z, level(x, z) - 0.05), (rng.uniform(-0.12, 0.12), rng.uniform(-0.12, 0.12), rng.uniform(0, TAU)), (size * 1.25, size * 1.25, size * (0.85 if spot != "marsh" else 1.25)))
        made += 1
    if winter:
        return
    blooms = [d for n in ("flower_gazania", "flower_empodium", "flower_ursinia") for d in haven(n).values()]
    if season != "fall":
        blooms += list(haven("periwinkle_plant").values()) + list(haven("dandelion_01").values())
    many = []
    for tint in ({"spring": ("#f28fb0", "#ffffff", "#f2cf4a", "#a884ee"), "summer": ("#ffb52e", "#ff7f66", "#f7f3e6", "#9a78e8")}.get(season, ("#e8893a", "#d9583f"))):
        for d in blooms:
            d = d.copy()
            for i, m in enumerate(d.materials):
                d.materials[i] = petals(m.copy(), tint)
            many.append(d)
    blooms = many
    ferns = list(haven("fern_02").values())
    for _ in range(int(SPOTS[spot]["flowers"] * (1 if season != "fall" else 0.35))):
        patch = rng.choice(((-34, -26), (30, -24), (12, -30), (-40, 8), (38, 2), (-14, 27), (10, 28), (28, 24), (-28, 26), (-24, -30)))
        x, z = patch[0] + rng.gauss(0, 5), patch[1] + rng.gauss(0, 4)
        if shore(x, z) > 1.15 and (abs(x - DOCK_X) > 3.6 or z > 0):
            put(rng.choice(blooms), (x, z, level(x, z) + 0.15), (0, 0, rng.uniform(0, TAU)), rng.uniform(1.0, 1.7))
    for _ in range(90 if spot in ("pine", "lantern") else 26):
        a, r = rng.uniform(0, TAU), rng.uniform(1.2, 2.1)
        x, z = POND_A * r * math.cos(a), POND_B * r * math.sin(a)
        if z > -46 and (abs(x - DOCK_X) > 4.2 or z > 0):
            put(rng.choice(ferns), (x, z, level(x, z)), (0, 0, rng.uniform(0, TAU)), rng.uniform(0.8, 1.4))


def palms(level, rng, season):
    trunk = plain("#9a7a54", 0.85, grain=2.5, deep=0.7, vary="#6f5638")
    leaf = plain("#3f7a2c", 0.42, vary="#6ea03e", soft=0.08)
    nut = plain("#5b3a1e", 0.7, grain=6)
    for k, (x, z, tall, lean) in enumerate(((ISLE[0] - 3, ISLE[1] + 0.5, 12.5, -0.22), (ISLE[0] + 2.6, ISLE[1] - 1.0, 10, 0.3), (ISLE[0] - 0.4, ISLE[1] + 2.2, 8, 0.05),
                                            (-34.5, -2, 12, 0.16))):
        b = Build()
        s = np.linspace(0, 1, 90)
        line = [(lean * tall * t * t, 0.03 * tall * math.sin(t * 3), tall * t) for t in s]
        b.tube(line, [tall * (0.032 - 0.011 * t + 0.02 * math.exp(-t * 18)) * (1 + 0.10 * ((t * 30) % 1)) for t in s], around=18)
        top = Vector(line[-1])
        for i in range(20):
            a = i * 2.399963 + k
            up = 0.95 - 1.25 * (i / 19)
            long = tall * rng.uniform(0.42, 0.52)
            spine = [top + Vector((math.cos(a) * long * t * math.cos(up * (1 - t * 0.4)), math.sin(a) * long * t * math.cos(up * (1 - t * 0.4)), long * (t * math.sin(up) - 0.62 * t ** 2.3)))
                     for t in np.linspace(0, 1, 30)]
            b.tube(spine, [0.05 * (1 - 0.8 * i2 / 29) * tall / 10 for i2 in range(30)], slot=1, around=6)
            side = Vector((-math.sin(a), math.cos(a), 0))
            for j in range(3, 30):
                w = long * 0.24 * math.sin(math.pi * min(1, 0.12 + j / 31)) ** 0.7
                along = (spine[j] - spine[j - 1]).normalized()
                for s2 in (-1, 1):
                    tip = spine[j] + side * s2 * w + along * w * 0.75 + Vector((0, 0, -w * rng.uniform(0.35, 0.6)))
                    mid = spine[j] * 0.5 + tip * 0.5 + Vector((0, 0, w * 0.16))
                    b.blade([spine[j], mid, tip], 0.026 * long, slot=1, across=along, fold=0.3)
        ball = [(math.cos(a), math.sin(a)) for a in np.linspace(0, TAU, 5)[:-1]]
        for cx, cy in ball:
            s = np.linspace(0.02, 0.98, 10)
            at = top + Vector((cx * 0.045 * tall, cy * 0.045 * tall, -0.05 * tall))
            b.tube([at + Vector((0, 0, tall * 0.06 * (t - 0.5))) for t in s], [tall * 0.029 * math.sin(math.pi * t) ** 0.5 for t in s], slot=2, around=14)
        put(b.done("palm", (trunk, leaf, nut)), (x, z, level(x, z) - 0.15), (0, 0, 0))
    shells = list(haven("lambis_shell").values())
    star = Build()
    for i in range(5):
        a = TAU * i / 5
        star.tube([(math.cos(a) * 0.8 * t, math.sin(a) * 0.8 * t, 0.12 * (1 - t * 0.7)) for t in np.linspace(0, 1, 9)], [0.24 * (1 - 0.72 * t) for t in np.linspace(0, 1, 9)], around=12, flat=0.6)
    star = star.done("star", plain("#d8683a", 0.8, grain=9, deep=0.8, vary="#e89a5e"))
    for i in range(46):
        x, z = rng.uniform(-32, 32), rng.uniform(-42, -10)
        if shore(x, z) > 1.12 and abs(x - DOCK_X) > 4:
            turn = (0, 0, rng.uniform(0, TAU))
            put(star, (x, z, level(x, z) + 0.05), turn, rng.uniform(0.7, 1.1)) if i % 3 == 0 else put(rng.choice(shells), (x, z, level(x, z) + 0.12), turn, rng.uniform(1.6, 3.2))
    blades = [d for n, d in haven("grass_medium_01").items() if "tall" in n or "large" in n]
    for m in {m for d in blades for m in d.materials}:
        dress(m, season, ("#4f5a24", "#c9c27a"))
    for cx, cz in ((-23, -29), (20, -31), (-35, -4), (34, -9), (26, -23), (-29, -17), (3, -39), (ISLE[0], ISLE[1])):  # beach grass
        for _ in range(60 if cz < 0 else 40):
            x, z = cx + rng.gauss(0, 3.4 if cz < 0 else 2.6), cz + rng.gauss(0, 2.4 if cz < 0 else 1.4)
            if level(x, z) > 0.9 and (abs(x - DOCK_X) > 4 or z > 0):
                put(rng.choice(blades), (x, z, level(x, z) - 0.05), (0, 0, rng.uniform(0, TAU)), rng.uniform(1.1, 1.9))


LANTERNS = ((-26, -10), (-30, 4), (-18, 16), (0, 21), (18, 17), (31, 3), (26, -11), (-6, -21))


def lanterns(spot, level):
    """Wooden lanterns: round the pond at Lantern Lake, one hung on the dock everywhere. Gives where each light is."""
    lamp, lights = haven("wooden_lantern_01"), []
    post = plain("#5d4630", 0.8, grain=4, deep=0.6, vary="#7a5f42")
    b = Build()
    b.tube([(0.02 * math.sin(k), 0, k * 0.55) for k in range(12)], [0.17 - 0.004 * k for k in range(12)], around=16)
    b.tube([(-0.05, 0, 5.75), (0.7, 0, 5.95), (1.35, 0, 5.9)], [0.11, 0.09, 0.07], around=12)
    b.tube([(0.0, 0, 4.9), (0.4, 0, 5.5), (0.75, 0, 5.92)], 0.06, around=10)
    stand = b.done("stand", post)
    places = [(x, z, level(x, z) - 0.2, 1.0) for x, z in LANTERNS] if spot == "lantern" else []
    places.append((DOCK_X - 2.95, DOCK_END - 0.6, 1.9, 0.75))
    for x, z, y, k in places:
        side = 1 if x < 0 else -1
        put(stand, (x, z, y), (0, 0, 0 if side > 0 else math.pi), k)
        at = Vector((x + side * 1.3 * k, z, y + (5.9 - 2.6) * k))
        for name, d in lamp.items():
            turn = Matrix.Rotation(0.5, 4, "Z")
            shift = Vector((0.06, -0.09, 0.17)) * METRE if "door" in name else Vector((0, 0, 0.35)) * METRE if "handle" in name else Vector()
            put(d, at + (turn @ shift) * 1.5 * k, (0, 0, 0.5), 1.5 * k).visible_shadow = False  # its light gets out
        lights.append((at + Vector((0, 0, 0.95 * k)), k))
    return lights


# Light and camera ------------------------------------------------------------------------------------------------

def daylight(spot, season, night, lights):
    s = bpy.context.scene
    world = bpy.data.worlds.new("sky")
    s.world = world
    world.use_nodes = True
    nodes, links = world.node_tree.nodes, world.node_tree.links
    sunset = spot == "marsh" and season != "winter"
    name = "qwantani_sunset" if sunset else "kloofendal_overcast" if season == "winter" else "kloofendal_48d_partly_cloudy"
    sky = nodes.new("ShaderNodeTexEnvironment")
    sky.image = bpy.data.images.load(str(HAVEN / f"{name}_puresky.hdr"), check_existing=True)
    turn = nodes.new("ShaderNodeMapping")
    turn.inputs["Rotation"].default_value = (0, 0, math.radians(68 if sunset else 60))
    where = nodes.new("ShaderNodeTexCoord")
    links.new(where.outputs["Generated"], turn.inputs[0])
    links.new(turn.outputs[0], sky.inputs[0])
    tint = nodes.new("ShaderNodeMixRGB")
    tint.blend_type = "MULTIPLY"
    tint.inputs[0].default_value = 1
    links.new(sky.outputs[0], tint.inputs[1])
    links.new(tint.outputs[0], nodes["Background"].inputs[0])
    tint.inputs[2].default_value = (1, 0.86, 0.72, 1) if sunset and not night else (1, 1, 1, 1) if not night else (0.22, 0.36, 0.85, 1)
    nodes["Background"].inputs[1].default_value = (0.75 if not sunset else 1.7) if not night else (0.42 if not sunset else 0.8)
    sun = bpy.data.lights.new("sun", "SUN")
    if night:
        sun.energy, sun.color, sun.angle, way = 1.6, (0.55, 0.70, 1.0), 0.03, (-0.45, -0.5, -0.8)
    elif sunset:
        sun.energy, sun.color, sun.angle, way = 4.6, (1.0, 0.60, 0.30), 0.03, (0.45, -0.8, -0.46)
    elif season == "winter":
        sun.energy, sun.color, sun.angle, way = 1.7, (1.0, 0.95, 0.88), 0.06, (0.6, 0.25, -0.75)
    else:
        sun.energy, sun.color, sun.angle, way = 3.6, (1.0, 0.95, 0.86) if season != "fall" else (1.0, 0.88, 0.70), 0.02, (0.55, 0.32, -0.82)
    o = bpy.data.objects.new("sun", sun)
    o.rotation_euler = Vector(way).to_track_quat("-Z", "Y").to_euler()
    s.collection.objects.link(o)
    made = [o]
    if night:
        flame = plain("#ffb04a", glow=26)
        dot = lump(flame, 1, 8, 0)
        for at, k in lights:
            made.append(put(dot, at, size=(0.16 * k, 0.16 * k, 0.26 * k)))
            lamp = bpy.data.lights.new("lantern", "POINT")
            lamp.energy, lamp.color, lamp.shadow_soft_size = 1500 * k, (1.0, 0.58, 0.22), 0.5
            glow = bpy.data.objects.new("lantern", lamp)
            glow.location = at + Vector((0, 0, -0.1))
            s.collection.objects.link(glow)
            made.append(glow)
            made[-2].visible_shadow = False
    return made


def begin():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    _LOADED.clear()
    s = bpy.context.scene
    s.render.engine = "CYCLES"
    s.cycles.samples, s.cycles.use_denoising = SAMPLES, True
    s.cycles.max_bounces, s.cycles.transparent_max_bounces = 6, 16
    s.cycles.sample_clamp_indirect = 4
    s.render.use_persistent_data = True
    s.render.resolution_x, s.render.resolution_y = WIDE, HIGH
    s.view_settings.view_transform = "Khronos PBR Neutral"
    lens = bpy.data.cameras.new("camera")
    lens.sensor_fit, lens.angle, lens.clip_end = "VERTICAL", math.radians(FOV), 600
    if BLUR:
        lens.dof.use_dof, lens.dof.aperture_fstop = True, BLUR
        lens.dof.focus_distance = math.dist(EYE, (BOBBER[0], BOBBER[1], BOBBER[2]))
    o = bpy.data.objects.new("camera", lens)
    eye, at = Vector((EYE[0], EYE[2], EYE[1])), Vector((LOOK_AT[0], LOOK_AT[2], LOOK_AT[1]))
    o.location, o.rotation_euler = eye, (at - eye).to_track_quat("-Z", "Y").to_euler()
    s.collection.objects.link(o)
    s.camera = o


def seen(x, y, z):
    """Where a game point lands in the picture: across, down, picture dots per game unit."""
    eye, at = Vector((EYE[0], EYE[2], EYE[1])), Vector((LOOK_AT[0], LOOK_AT[2], LOOK_AT[1]))
    ahead = (at - eye).normalized()
    right = Vector((1, 0, 0))
    up = right.cross(ahead)
    rel = Vector((x, z, y)) - eye
    k = (HIGH / 2) / math.tan(math.radians(FOV) / 2) / rel.dot(ahead)
    return WIDE / 2 + rel.dot(right) * k, HIGH / 2 - rel.dot(up) * k, k


def finish(path, spot, season, night, lights, rng):
    """Glows, fireflies, falling snow and the haze far off, added to the render."""
    image = Image.open(path).convert("RGB")
    haze = Image.new("L", (1, HIGH))
    for y in range(HIGH):
        haze.putpixel((0, y), int(max(0, 1 - y / (HIGH * 0.30)) ** 1.6 * (72 if not night else 50)))
    air = (18, 26, 54) if night else (255, 190, 128) if spot == "marsh" and season != "winter" else (226, 234, 242) if season == "winter" else (214, 232, 238)
    if spot != "cove":
        image = Image.composite(Image.new("RGB", image.size, air), image, haze.resize(image.size))
    glow = Image.new("RGB", image.size)
    if night:
        for at, k in lights:
            x, y, dot = seen(at.x, at.z, at.y)
            one = Image.new("RGB", image.size)
            for r, c in ((3.4, (40, 20, 6)), (1.6, (84, 46, 14)), (0.4, (150, 96, 40))):
                ImageDraw.Draw(one).ellipse((x - r * dot * k, y - r * dot * k, x + r * dot * k, y + r * dot * k), fill=c)
            glow = ImageChops.lighter(glow, one.filter(ImageFilter.GaussianBlur(dot * 0.75 * k)))
        if spot != "cove" and (season in ("spring", "summer") or (spot == "lantern" and season == "fall")):
            flies = Image.new("RGB", image.size)
            for _ in range(34):
                x, y, dot = seen(rng.uniform(-40, 40), rng.uniform(1.5, 9), rng.uniform(-22, 36))
                for r, c in ((0.42, (70, 80, 14)), (0.13, (246, 255, 170))):
                    ImageDraw.Draw(flies).ellipse((x - r * dot, y - r * dot, x + r * dot, y + r * dot), fill=c)
            glow = ImageChops.add(glow, flies.filter(ImageFilter.GaussianBlur(1.3 * WIDE / 1026)))
        image = ImageChops.screen(image, glow)
    if season == "winter" and spot != "cove":
        flakes = Image.new("RGB", image.size)
        for _ in range(150):
            x, y, r = rng.uniform(0, WIDE), rng.uniform(0, HIGH), rng.uniform(0.9, 2.6) * WIDE / 1026
            v = rng.randint(120, 235) if not night else rng.randint(70, 140)
            ImageDraw.Draw(flakes).ellipse((x - r, y - r, x + r, y + r), fill=(v, v, v))
        image = ImageChops.screen(image, flakes.filter(ImageFilter.GaussianBlur(0.8 * WIDE / 1026)))
    image.save(path)


def look(spot, season):
    begin()
    rng = random.Random(f"{spot}{season}")
    sea, winter = spot == "cove", season == "winter"
    level = ground(spot, season)
    if winter and not sea:
        ice(rng)
    else:
        water(spot, season)
    dock(season, spot, rng)
    rocks(spot, season, level, rng)
    if sea:
        palms(level, rng, season)
    else:
        woods(spot, season, level, rng)
        meadow(spot, season, level, rng)
        if SPOTS[spot]["reeds"]:
            reeds(spot, season, level, rng)
        if not winter and SPOTS[spot]["pads"]:
            lilies(spot, season, rng)
        floats(season, rng, level, sea)
    lights = lanterns(spot, level)
    for night in (False, True):
        if os.environ.get("ONLY") and os.environ["ONLY"] != ("night" if night else "day"):
            continue
        made = daylight(spot, season, night, lights)
        path = OUT / f"{spot}-{season}-{'night' if night else 'day'}{'-' + VIEW if VIEW else ''}.png"
        bpy.context.scene.render.filepath = str(path)
        bpy.ops.render.render(write_still=True)
        finish(path, spot, season, night, lights, random.Random(5))
        for o in made:
            bpy.data.objects.remove(o)
        print("made", path.stem, flush=True)


for spot in SPOTS:
    for season in SEASONS:
        if not WANT or f"{spot}-{season}" in WANT:
            look(spot, season)
