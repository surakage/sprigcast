"""Pond Cast's 20 odd catches, lit and rendered like photos, so they sit well beside the real fish.

    python pond_items.py <Poly Haven folder> <out dir> [names]        (a Python with Blender's bpy, numpy and pillow)

Six come from Poly Haven's CC0 models; the other fourteen are modelled here, smooth and with real detail (hundreds of
pinecone scales, a relief struck on the coin, stitches on the mitten). SOURCES.md names every model and picture used.
The folder holds each model as <name>/<name>.gltf, textures as tex/<name>_d.jpg (and _n, _r) and the light as
brown_photostudio_02.hdr. Pictures come out as <name>.png, 640 px; pack_items.py makes them small.
"""

from __future__ import annotations

import math
import os
import random
import sys
from pathlib import Path

import bpy  # isort: skip  (it brings bmesh and mathutils)
import bmesh
import numpy as np
from mathutils import Euler, Matrix, Vector
from PIL import Image, ImageDraw, ImageFilter

HAVEN, OUT, WANT = Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3:]
OUT.mkdir(parents=True, exist_ok=True)
PX, SAMPLES = (400, 20) if os.environ.get("DRAFT") else (640, 96)
TAU = math.tau


# The studio ------------------------------------------------------------------------------------------------------

def studio() -> None:
    bpy.ops.wm.read_factory_settings(use_empty=True)
    s = bpy.context.scene
    s.render.engine = "CYCLES"
    s.cycles.samples, s.cycles.use_denoising = SAMPLES, True
    s.cycles.transparent_max_bounces = 24
    s.render.film_transparent, s.cycles.film_transparent_glass = True, True
    s.render.resolution_x = s.render.resolution_y = PX
    s.view_settings.view_transform = "Khronos PBR Neutral"
    world = bpy.data.worlds.new("light")
    s.world = world
    world.use_nodes = True
    nodes, links = world.node_tree.nodes, world.node_tree.links
    sky = nodes.new("ShaderNodeTexEnvironment")
    sky.image = bpy.data.images.load(str(HAVEN / "brown_photostudio_02.hdr"))
    turn = nodes.new("ShaderNodeMapping")
    turn.inputs["Rotation"].default_value = (0, 0, math.radians(120))
    where = nodes.new("ShaderNodeTexCoord")
    links.new(where.outputs["Generated"], turn.inputs[0])
    links.new(turn.outputs[0], sky.inputs[0])
    links.new(sky.outputs[0], nodes["Background"].inputs[0])
    nodes["Background"].inputs[1].default_value = 0.95
    for at, power, size, tint in (((-3, -4, 5), 330, 2.2, (1, 0.96, 0.9)), ((4, 2, 3), 160, 2.0, (0.85, 0.93, 1))):
        light = bpy.data.lights.new("lamp", "AREA")
        light.energy, light.size, light.color = power, size, tint
        lamp = bpy.data.objects.new("lamp", light)
        lamp.location = at
        lamp.rotation_euler = (-Vector(at)).to_track_quat("-Z", "Y").to_euler()
        s.collection.objects.link(lamp)


def shoot(name: str, view=(0.3, -1.0, 0.45), roll: float = 0.0) -> None:
    """Fit the camera to everything in the scene and take the picture."""
    bpy.context.view_layer.update()
    s = bpy.context.scene
    points = []
    deps = bpy.context.evaluated_depsgraph_get()
    for o in s.objects:
        if o.type in ("MESH", "CURVE"):
            seen = o.evaluated_get(deps)
            mesh = seen.to_mesh()
            step = max(1, len(mesh.vertices) // 4000)
            points += [o.matrix_world @ v.co for v in list(mesh.vertices)[::step]]
            seen.to_mesh_clear()
    turn = (-Vector(view)).to_track_quat("-Z", "Y").to_matrix() @ Matrix.Rotation(math.radians(roll), 3, "Z")
    flat = np.array([list(turn.transposed() @ p) for p in points])
    low, high = flat.min(0), flat.max(0)
    middle = turn @ Vector((low + high) / 2)
    lens = bpy.data.cameras.new("camera")
    lens.type, lens.ortho_scale = "ORTHO", float(max(high[:2] - low[:2])) * 1.05
    lens.clip_end = 1000
    camera = bpy.data.objects.new("camera", lens)
    camera.location = middle + Vector(view).normalized() * 40
    camera.rotation_euler = turn.to_euler()
    s.collection.objects.link(camera)
    s.camera = camera
    s.render.filepath = str(OUT / f"{name}.png")
    bpy.ops.render.render(write_still=True)


# Materials -------------------------------------------------------------------------------------------------------

def stuff(color="#808080", rough=0.5, metal=0.0, **more) -> bpy.types.Material:
    """A plain material; `picture` and `bumps` are image files over the UVs, `speck` = (colour, size, share)."""
    m = bpy.data.materials.new("stuff")
    m.use_nodes = True
    nodes, links = m.node_tree.nodes, m.node_tree.links
    p = nodes["Principled BSDF"]
    p.inputs["Base Color"].default_value = linear(color)
    p.inputs["Roughness"].default_value, p.inputs["Metallic"].default_value = rough, metal
    p.inputs["Coat Weight"].default_value = more.get("coat", 0)
    p.inputs["Coat Roughness"].default_value = 0.08
    p.inputs["Subsurface Weight"].default_value = more.get("soft", 0)
    p.inputs["Subsurface Radius"].default_value = (0.1, 0.06, 0.04)
    p.inputs["Sheen Weight"].default_value = more.get("sheen", 0)
    p.inputs["Transmission Weight"].default_value = more.get("clear", 0)
    p.inputs["IOR"].default_value = more.get("ior", 1.45)
    if "picture" in more:
        image = nodes.new("ShaderNodeTexImage")
        image.image = bpy.data.images.load(str(more["picture"]))
        links.new(image.outputs[0], p.inputs["Base Color"])
        if more.get("cut"):
            links.new(image.outputs[1], p.inputs["Alpha"])
    if "speck" in more:  # patches of another colour (verdigris, soil, sun-bleaching)
        color2, size, share = more["speck"]
        spots = nodes.new("ShaderNodeTexNoise")
        spots.inputs["Scale"].default_value, spots.inputs["Detail"].default_value = size, 9
        spots.inputs["Roughness"].default_value = 0.68
        ramp = nodes.new("ShaderNodeValToRGB")
        ramp.color_ramp.elements[0].position, ramp.color_ramp.elements[1].position = 1 - share - 0.06, 1 - share + 0.06
        where = nodes.new("ShaderNodeTexCoord")
        links.new(where.outputs["Object"], spots.inputs["Vector"])
        links.new(spots.outputs[0], ramp.inputs[0])
        blend = nodes.new("ShaderNodeMix")
        blend.data_type = "RGBA"
        links.new(ramp.outputs[0], blend.inputs["Factor"])
        if p.inputs["Base Color"].is_linked:
            links.new(p.inputs["Base Color"].links[0].from_socket, blend.inputs[6])
        else:
            blend.inputs[6].default_value = linear(color)
        blend.inputs[7].default_value = linear(color2)
        links.new(blend.outputs[2], p.inputs["Base Color"])
        if metal:
            less = nodes.new("ShaderNodeMapRange")
            less.inputs["To Min"].default_value, less.inputs["To Max"].default_value = metal, 0.15
            links.new(ramp.outputs[0], less.inputs[0])
            links.new(less.outputs[0], p.inputs["Metallic"])
            dull = nodes.new("ShaderNodeMapRange")
            dull.inputs["To Min"].default_value, dull.inputs["To Max"].default_value = rough, 0.8
            links.new(ramp.outputs[0], dull.inputs[0])
            links.new(dull.outputs[0], p.inputs["Roughness"])
    if "bumps" in more or "grain" in more:
        bump = nodes.new("ShaderNodeBump")
        bump.inputs["Strength"].default_value = more.get("deep", 0.4)
        bump.inputs["Distance"].default_value = more.get("far", 0.02)
        if "bumps" in more:
            image = nodes.new("ShaderNodeTexImage")
            image.image = bpy.data.images.load(str(more["bumps"]))
            image.image.colorspace_settings.name = "Non-Color"
            links.new(image.outputs[0], bump.inputs["Height"])
        else:
            grain = nodes.new("ShaderNodeTexNoise")
            grain.inputs["Scale"].default_value, grain.inputs["Detail"].default_value = more["grain"], 6
            where = nodes.new("ShaderNodeTexCoord")
            links.new(where.outputs["Object"], grain.inputs["Vector"])
            links.new(grain.outputs[0], bump.inputs["Height"])
        links.new(bump.outputs[0], p.inputs["Normal"])
    return m


def linear(code: str) -> tuple[float, float, float, float]:
    raw = [int(code[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    return (*(c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in raw), 1.0)


def glass(tint="#f4fbf8", rough=0.0) -> bpy.types.Material:
    return stuff(tint, rough, clear=1.0, ior=1.45)


# Shapes ----------------------------------------------------------------------------------------------------------

def mesh(name: str, verts, faces, material=None, uvs=None, smooth=True) -> bpy.types.Object:
    data = bpy.data.meshes.new(name)
    data.from_pydata([tuple(map(float, v)) for v in verts], [], [tuple(map(int, f)) for f in faces])
    if uvs is not None:
        layer = data.uv_layers.new()
        corner = np.empty(len(data.loops), dtype="i4")
        data.loops.foreach_get("vertex_index", corner)
        layer.data.foreach_set("uv", np.asarray(uvs, "f4")[corner].ravel())
    data.polygons.foreach_set("use_smooth", [smooth] * len(data.polygons))
    if material is not None:
        data.materials.append(material)
    o = bpy.data.objects.new(name, data)
    bpy.context.scene.collection.objects.link(o)
    return o


def grid(rows: int, cols: int, wrap: bool = False) -> list[tuple[int, int, int, int]]:
    wide = cols if wrap else cols - 1
    return [(r * cols + c, r * cols + (c + 1) % cols, (r + 1) * cols + (c + 1) % cols, (r + 1) * cols + c)
            for r in range(rows - 1) for c in range(wide)]


def curve(points, n: int) -> np.ndarray:
    """A smooth line through the points (Catmull-Rom), n places along it."""
    p = np.asarray(points, "f8")
    p = np.vstack([2 * p[0] - p[1], p, 2 * p[-1] - p[-2]])
    t = np.linspace(0, len(points) - 1 - 1e-9, n)
    i = t.astype(int)
    u = (t - i)[:, None]
    a, b, c, d = p[i], p[i + 1], p[i + 2], p[i + 3]
    return 0.5 * (2 * b + (c - a) * u + (2 * a - 5 * b + 4 * c - d) * u ** 2 + (3 * b - a - 3 * c + d) * u ** 3)


def lathe(profile, material, around=160, along=220, shape=None, sharp=False, seam=False) -> bpy.types.Object:
    """Turn a profile [(radius, height)] round the z axis; shape(angle, share, r, z) may bend the wall.

    seam: end where it began with a second row of points, so a picture wraps all the way round without a squeezed strip."""
    line = np.asarray(profile, "f8") if sharp else curve(profile, along)
    angles = np.linspace(0, TAU, around + 1 if seam else around, endpoint=seam)
    verts, uvs = [], []
    for k, (r, z) in enumerate(line):
        for a in angles:
            rr, zz = shape(a, k / (len(line) - 1), r, z) if shape else (r, z)
            verts.append((rr * math.cos(a), rr * math.sin(a), zz))
            uvs.append((a / TAU, k / (len(line) - 1)))
    faces = grid(len(line), len(angles), not seam)
    o = mesh("turned", verts, faces, material, uvs)
    return o


def pipe(points, radius, material, around=20, n=160, flat=1.0, closed=False) -> bpy.types.Object:
    """A round (or flattened) rod along a smooth line; radius is a number or a list along it."""
    line = curve(points, n)
    if closed:
        line = curve([*points, points[0], points[1]], n)
        line = line[:int(n * len(points) / (len(points) + 1))]
    radii = np.interp(np.linspace(0, 1, len(line)), np.linspace(0, 1, len(np.atleast_1d(radius))), np.atleast_1d(radius))
    verts = []
    up = Vector((0, 0, 1))
    side = None
    for i, at in enumerate(line):
        ahead = Vector(line[(i + 1) % len(line)] if closed else line[min(i + 1, len(line) - 1)]) - \
            Vector(line[i - 1] if (closed or i) else line[0])
        ahead.normalize()
        side = (side - ahead * side.dot(ahead)).normalized() if side is not None else (
            ahead.cross(up) if abs(ahead.z) < 0.95 else ahead.cross(Vector((0, 1, 0)))).normalized()
        out = ahead.cross(side)
        for k in range(around):
            a = TAU * k / around
            verts.append(Vector(at) + (side * math.cos(a) + out * math.sin(a) * flat) * radii[i])
    faces = grid(len(line), around, True)
    if closed:
        base = (len(line) - 1) * around
        faces += [(base + k, base + (k + 1) % around, (k + 1) % around, k) for k in range(around)]
    else:
        for start, back in ((0, True), ((len(line) - 1) * around, False)):
            ring = [start + k for k in range(around)]
            faces.append(tuple(reversed(ring)) if back else tuple(ring))
    return mesh("rod", verts, faces, material)


def ball(at, size, material, detail=48) -> bpy.types.Object:
    size = (size,) * 3 if np.isscalar(size) else size
    o = lathe([(math.sin(math.pi * i / detail), -math.cos(math.pi * i / detail)) for i in range(detail + 1)], material,
              detail * 2, sharp=True)
    o.scale, o.location = size, at
    return o


def sheet(width, height, nx, ny, bend, material) -> bpy.types.Object:
    """A sheet facing the camera: bend(u, v) gives its (x, y, z)."""
    us, vs = np.linspace(0, 1, nx), np.linspace(0, 1, ny)
    return mesh("sheet", [bend((u - 0.5) * width, (v - 0.5) * height) for v in vs for u in us], grid(ny, nx), material,
                [(u, v) for v in vs for u in us])


def puffed(mask: np.ndarray, width: float, thick: float, material, rim: float = 0.35) -> bpy.types.Object:
    """A flat outline (a picture, white inside) made plump like a cushion, facing the camera."""
    from scipy import ndimage

    high, wide = mask.shape
    deep = ndimage.distance_transform_edt(mask > 127)
    limit = rim * deep.max()
    swell = np.sqrt(np.clip(1 - (1 - np.clip(deep / limit, 0, 1)) ** 2, 0, 1)) * (0.75 + 0.25 * deep / deep.max())
    swell = ndimage.gaussian_filter(swell, 1.2) * (deep > 0)
    ids = -np.ones((2, high, wide), "i8")
    verts, uvs, faces = [], [], []
    k = width / wide
    for side in (0, 1):
        for y, x in zip(*np.nonzero(deep > 0), strict=True):
            if side and swell[y, x] < 1e-3:
                ids[1, y, x] = ids[0, y, x]
                continue
            ids[side, y, x] = len(verts)
            verts.append(((x - wide / 2) * k, (-1 if side == 0 else 1) * swell[y, x] * thick, (high / 2 - y) * k))
            uvs.append((x / wide, 1 - y / high))
        a, b = ids[side, :-1, :-1], ids[side, :-1, 1:]
        c, d = ids[side, 1:, 1:], ids[side, 1:, :-1]
        good = (a >= 0) & (b >= 0) & (c >= 0) & (d >= 0)
        quads = np.stack([a[good], b[good], c[good], d[good]], 1)
        faces += [tuple(q) for q in (quads if side else quads[:, ::-1])]
    faces = [f for f in faces if len(set(f)) == 4]
    o = mesh("cushion", verts, faces, material, uvs)
    weld = bmesh.new()
    weld.from_mesh(o.data)
    edge = [e for e in weld.edges if e.is_boundary]
    if edge:
        bmesh.ops.holes_fill(weld, edges=edge, sides=8)
        bmesh.ops.bridge_loops(weld, edges=[e for e in weld.edges if e.is_boundary]) if any(
            e.is_boundary for e in weld.edges) else None
    weld.to_mesh(o.data)
    weld.free()
    smoother = o.modifiers.new("smooth", "SMOOTH")
    smoother.iterations, smoother.factor = 6, 0.5
    return o


def scales(count, place, build, material_of) -> list[bpy.types.Object]:
    """Copies of one scale set in a sunflower spiral: place(i, share) -> (position, turn, size)."""
    out = []
    shared: dict[int, bpy.types.Mesh] = {}
    for i in range(count):
        kind = i % len(material_of)
        if kind not in shared:
            first = build(material_of[kind])
            shared[kind] = first.data
            bpy.data.objects.remove(first)
        o = bpy.data.objects.new("scale", shared[kind])
        o.location, o.rotation_euler, o.scale = place(i, i / (count - 1))
        bpy.context.scene.collection.objects.link(o)
        out.append(o)
    return out


def drawn(name: str, picture: Image.Image) -> Path:
    path = OUT / f"_{name}.png"
    picture.save(path)
    return path


def haven(name: str, *parts: str, smooth: int = 0) -> list[bpy.types.Object]:
    """A Poly Haven model, only the parts named (all of them with none named); smooth rounds its outline."""
    before = set(bpy.data.objects)
    bpy.ops.import_scene.gltf(filepath=str(HAVEN / name / f"{name}.gltf"), merge_vertices=bool(smooth))
    new = [o for o in bpy.data.objects if o not in before]
    for o in [o for o in new if parts and o.name not in parts]:
        bpy.data.objects.remove(o)
        new.remove(o)
    for o in new if smooth else ():
        rounder = o.modifiers.new("round", "SUBSURF")
        rounder.levels = rounder.render_levels = smooth
    return new


def fractal(shape, seed=1, sizes=(60, 24, 9, 3)) -> np.ndarray:
    from scipy import ndimage

    rng = np.random.default_rng(seed)
    out = sum(ndimage.gaussian_filter(rng.standard_normal(shape), s) * s * (0.6 ** i) for i, s in enumerate(sizes))
    return (out - out.min()) / np.ptp(out)


# The catches -----------------------------------------------------------------------------------------------------

def old_garden_boot():
    boot = haven("rubber_boots", "rubber_boots_dirty_l", smooth=1)[0]
    boot.rotation_mode = "XYZ"
    boot.rotation_euler = (0, 0, math.radians(118))
    shoot("old-garden-boot", (0.1, -1, 0.42), -8)


def tin_can():
    can = haven("can_rusted")[0]
    can.rotation_mode = "XYZ"
    can.rotation_euler = (0, 0, math.radians(150))
    shoot("tin-can", (0.2, -1, 0.5), 12)


def rubber_duck():
    duck = haven("rubber_duck_toy", smooth=2)[0]
    duck.rotation_mode = "XYZ"
    duck.rotation_euler = (0, 0, math.radians(-38))
    for m in duck.data.materials:  # a little yellower than the toy photographed
        nodes, links = m.node_tree.nodes, m.node_tree.links
        p = next(n for n in nodes if n.type == "BSDF_PRINCIPLED")
        if p.inputs["Base Color"].is_linked:
            tint = nodes.new("ShaderNodeHueSaturation")
            tint.inputs["Hue"].default_value, tint.inputs["Saturation"].default_value = 0.535, 1.12
            tint.inputs["Value"].default_value = 1.35
            links.new(p.inputs["Base Color"].links[0].from_socket, tint.inputs["Color"])
            links.new(tint.outputs[0], p.inputs["Base Color"])
    shoot("rubber-duck", (0, -1, 0.32))


def sun_hat():
    """A woven straw hat: a round crown, a wide wavy brim, a red ribbon with a bow."""
    k, w, h = 2048, 2048, 1024  # the braid: rows of little slanted stitches round the hat
    yy, xx = np.mgrid[:h, :w].astype("f")
    rows, per = 64, 150
    v = yy / h * rows
    u = xx / w * per + np.floor(v) * 0.5
    fu, fv = u % 1 - 0.5, v % 1 - 0.5
    lean = fu + np.where(np.floor(v) % 2 == 0, 1, -1) * fv * 0.8
    high = np.clip(1 - (lean * 2.1) ** 2, 0, 1) * np.clip(1 - (fv * 2.0) ** 4, 0, 1)
    tone = (np.sin(np.floor(u) * 12.9898 + np.floor(v) * 78.233) * 43758.5453) % 1
    straw = np.array([226, 186, 110], "f") * (0.74 + 0.26 * high[..., None]) * (0.90 + 0.16 * tone[..., None])
    weave = drawn("straw", Image.fromarray(np.clip(straw, 0, 255).astype("u1"), "RGB"))
    lumps = drawn("straw_h", Image.fromarray((high * 255).astype("u1"), "L"))
    hay = stuff("#ffffff", 0.78, picture=weave, bumps=lumps, deep=1.0, far=0.012, sheen=0.25)

    def wavy(a, s, r, z):
        out = max(0.0, (r - 0.62) / 0.9)
        return r * (1 + 0.012 * math.sin(a * 5 + 1)), z + out * (0.10 * math.sin(a * 3 + 0.6) + 0.05 * math.sin(a * 7)) - 0.10 * out * out

    top = lathe([(0.0001, 0.60), (0.20, 0.595), (0.42, 0.55), (0.555, 0.42), (0.60, 0.20), (0.615, 0.03), (0.66, -0.02), (0.80, -0.04),
                 (1.10, -0.05), (1.40, -0.045), (1.50, -0.04), (1.515, -0.055), (1.50, -0.075), (1.10, -0.085), (0.70, -0.075), (0.60, -0.06)],
                hay, 260, 320, wavy, seam=True)
    silk = stuff("#c8323c", 0.42, sheen=0.8, grain=220, deep=0.12)
    band = lathe([(0.612, 0.035), (0.628, 0.04), (0.632, 0.12), (0.622, 0.215), (0.606, 0.22)], silk, 200, 40)
    knot = ball((0.0, -0.64, 0.125), (0.075, 0.05, 0.085), silk)
    loops = [pipe([(0, -0.64, 0.13), (side * 0.16, -0.67, 0.21), (side * 0.30, -0.63, 0.16), (side * 0.17, -0.635, 0.07), (0, -0.64, 0.12)],
                  [0.03, 0.075, 0.085, 0.075, 0.03], silk, 24, 120, 0.3) for side in (-1, 1)]
    tails = [pipe([(0, -0.645, 0.10), (side * 0.07, -0.66, -0.02), (side * 0.16, -0.72, -0.045), (side * 0.30, -0.80, -0.04)],
                  [0.04, 0.06, 0.07, 0.075], silk, 24, 100, 0.25) for side in (-1, 1)]
    hat = bpy.data.objects.new("hat", None)
    bpy.context.scene.collection.objects.link(hat)
    for o in (top, band, knot, *loops, *tails):
        o.parent = hat
    hat.rotation_euler = (math.radians(-8), math.radians(7), math.radians(-28))
    shoot("sun-hat", (0, -1, 0.62), -4)


def chipped_teacup():
    cup, saucer = haven("tea_set_01", "tea_set_01_cup_small_01", "tea_set_01_saucer_circular_03")
    if "saucer" in cup.name:
        cup, saucer = saucer, cup
    cup.location, saucer.location = (0, 0, 0.012), (0, 0, 0)
    cup.rotation_mode = "XYZ"
    cup.rotation_euler = (0, 0, math.radians(120))
    bpy.context.view_layer.update()
    rim = max((cup.matrix_world @ v.co for v in cup.data.vertices), key=lambda c: c.z * 3 - c.y + c.x * 0.4)
    bite = ball(rim, 0.013, stuff("#efe6d6", 0.9, grain=220, deep=0.6))
    rng = random.Random(4)
    for v in bite.data.vertices:
        v.co *= rng.uniform(0.86, 1.12)
    cutter = cup.modifiers.new("chip", "BOOLEAN")
    cutter.object, cutter.operation, cutter.solver = bite, "DIFFERENCE", "EXACT"
    bite.hide_render = True
    # tea, a little below the rim
    wide = max(math.hypot(c.x, c.y) for c in (cup.matrix_world @ v.co for v in cup.data.vertices if v.co.z > 0.055)
               if c.y < 0)
    tea = lathe([(0.0001, 0.052), (wide * 0.86, 0.052)], stuff("#7a3d12", 0.03, coat=1), sharp=True)
    tea.location.z = 0.008
    bpy.data.objects.remove(tea)
    points = bite
    bpy.context.scene.collection.objects.unlink(points)
    shoot("chipped-teacup", (0.15, -1, 0.62))


def treasure_chest():
    parts = {o.name.replace("treasure_chest_", ""): o for o in haven("treasure_chest")}
    lid, lock = parts["lid"], parts["lock"]
    for o in (lid, lock):
        o.rotation_mode = "XYZ"
    lock.parent = None
    hinge = lid.location.copy()
    turn = Matrix.Translation(hinge) @ Matrix.Rotation(math.radians(-68), 4, "X") @ Matrix.Translation(-hinge)
    bpy.context.view_layer.update()
    for o in (lid, lock):
        o.matrix_world = turn @ o.matrix_world
    rng = random.Random(11)
    gold = stuff("#f3b53a", 0.24, 1.0, grain=60, deep=0.05)
    coin = lathe([(0.0001, 0.0045), (0.024, 0.0045), (0.026, 0.0062), (0.0285, 0.0062), (0.03, 0.004), (0.03, -0.004),
                  (0.0285, -0.0062), (0.026, -0.0062), (0.024, -0.0045), (0.0001, -0.0045)], gold, 40, sharp=True)
    base = ball((0, 0, 0.33), (0.41, 0.2, 0.09), gold)
    base.location.z = 0.35
    for _ in range(620):
        x, y = rng.uniform(-0.42, 0.42), rng.uniform(-0.21, 0.21)
        z = 0.36 + 0.10 * max(0, 1 - (x / 0.44) ** 2) * max(0, 1 - (y / 0.25) ** 2) + rng.uniform(-0.012, 0.012)
        o = bpy.data.objects.new("coin", coin.data)
        o.location = (x, y, z)
        o.rotation_euler = (rng.gauss(0, 0.5), rng.gauss(0, 0.5), rng.uniform(0, 6))
        bpy.context.scene.collection.objects.link(o)
    bpy.data.objects.remove(coin)
    for x, y, tint, size in ((-0.2, -0.13, "#d01038", 0.062), (0.05, -0.14, "#0a8f4a", 0.068), (0.27, -0.10, "#1548d8", 0.060),
                             (-0.05, 0.0, "#8a1fd0", 0.056)):
        gem = bpy.data.meshes.new("gem")
        cut = bmesh.new()
        ring = [[cut.verts.new((r * math.cos(TAU * (i + s) / 10), r * math.sin(TAU * (i + s) / 10), z)) for i in range(10)]
                for r, z, s in ((0.55, 0.42, 0.5), (1, 0.08, 0), (1, -0.02, 0))]
        tip = cut.verts.new((0, 0, -0.8))
        cut.faces.new(ring[0])
        for a, b in ((0, 1), (1, 2)):
            for i in range(10):
                cut.faces.new((ring[a][i], ring[b][i], ring[b][(i + 1) % 10], ring[a][(i + 1) % 10]))
        for i in range(10):
            cut.faces.new((ring[2][i], tip, ring[2][(i + 1) % 10]))
        cut.normal_update()
        cut.to_mesh(gem)
        gem.materials.append(stuff(tint, 0.02, coat=1, soft=0.2))
        o = bpy.data.objects.new("gem", gem)
        o.scale = (size,) * 3
        o.location = (x, y, 0.36 + 0.10 * (1 - (x / 0.44) ** 2) * (1 - (y / 0.25) ** 2) + 0.045)
        o.rotation_euler = (rng.uniform(-0.6, 0.2), rng.uniform(-0.4, 0.4), 0)
        bpy.context.scene.collection.objects.link(o)
    pearls = [(-0.36 + 0.055 * i, -0.17 - 0.03 * math.sin(i * 0.9), 0.415 + 0.025 * math.sin(i * 0.7)) for i in range(14)]
    for at in pearls:
        ball(at, 0.0165, stuff("#f6eee4", 0.12, coat=1, soft=0.3), 20)
    shoot("treasure-chest", (0.42, -1, 0.62))


def message_in_a_bottle():
    outside = [(0.0001, 0.02), (0.20, 0.0), (0.285, 0.02), (0.30, 0.08), (0.30, 0.3), (0.30, 0.62), (0.27, 0.78), (0.17, 0.92),
               (0.105, 1.02), (0.095, 1.16), (0.095, 1.26), (0.125, 1.27), (0.128, 1.33), (0.10, 1.345)]
    inside = [(0.072, 1.34), (0.072, 1.16), (0.082, 1.02), (0.145, 0.91), (0.245, 0.77), (0.272, 0.62), (0.272, 0.3),
              (0.272, 0.10), (0.25, 0.05), (0.0001, 0.06)]
    bottle = lathe([*map(tuple, curve(outside, 160)), *map(tuple, curve(inside, 120))], glass("#f1f9f6"), 128, sharp=True)
    cork = lathe([(0.0001, 1.20), (0.068, 1.20), (0.078, 1.36), (0.080, 1.43), (0.074, 1.45), (0.0001, 1.45)],
                 stuff("#b98a5a", 0.85, speck=("#7c5636", 16, 0.36), grain=40, deep=0.7), 64, sharp=True)
    turns, rows = 260, 60
    verts, uvs = [], []
    for j in range(rows):
        for i in range(turns):
            a = TAU * 2.6 * i / (turns - 1)
            r = 0.045 + 0.055 * i / (turns - 1)
            z = 0.17 + 0.62 * j / (rows - 1) + 0.006 * math.sin(a * 3) * (j in (0, rows - 1))
            verts.append((r * math.cos(a), r * math.sin(a), z))
            uvs.append((i / turns, j / rows))
    paper = Image.fromarray((np.stack([fractal((256, 512), 5)] * 3, -1) * np.array([40, 50, 60]) + np.array([205, 178, 130])).clip(0, 255).astype("u1"))
    ink = ImageDraw.Draw(paper)
    rng = random.Random(2)
    for y in range(26, 236, 17):
        x = 300
        while x < 490:
            wide = rng.randint(10, 34)
            ink.line([(x + k, y + rng.randint(-3, 3)) for k in range(0, wide, 3)], fill=(74, 46, 30), width=2)
            x += wide + 8
    scroll = mesh("scroll", verts, grid(rows, turns), stuff("#e0c89a", 0.85, picture=drawn("letter", paper)), uvs)
    ribbon = lathe([(0.106, 0.455), (0.109, 0.46), (0.109, 0.505), (0.106, 0.51)], stuff("#b3202c", 0.5, sheen=0.5), 80, sharp=True)
    for side in (-1, 1):
        pipe([(0, -0.108, 0.48), (side * 0.05, -0.135, 0.52), (side * 0.09, -0.12, 0.50), (side * 0.05, -0.13, 0.465),
              (0, -0.112, 0.48)], 0.011, stuff("#b3202c", 0.5), flat=0.35).parent = scroll
        pipe([(0, -0.112, 0.48), (side * 0.03, -0.125, 0.42), (side * 0.055, -0.115, 0.36)], 0.011, stuff("#b3202c", 0.5),
             flat=0.35).parent = scroll
    ribbon.parent = scroll
    scroll.location.z = -0.05
    for o in (bottle, cork, scroll):
        o.rotation_euler = (math.radians(10), math.radians(38), 0)
    shoot("message-in-a-bottle", (0, -1, 0.22))


def bent_spoon():
    n, m = 420, 90
    marks = [(0, 0.004), (0.012, 0.045), (0.05, 0.082), (0.14, 0.088), (0.32, 0.055), (0.55, 0.034), (0.66, 0.040), (0.71, 0.085), (0.78, 0.165),
             (0.86, 0.195), (0.93, 0.172), (0.98, 0.105), (0.996, 0.05), (1.0, 0.004)]
    from scipy.interpolate import PchipInterpolator

    half = PchipInterpolator(*zip(*marks, strict=True))
    verts = []
    for i in range(n):
        s = 0.5 - 0.5 * math.cos(math.pi * i / (n - 1))
        t0 = min(1, max(0, (s - 0.68) / 0.32))
        lift = 0.11 * math.sin(min(1, s / 0.66) * math.pi) - 0.30 * math.exp(-((s - 0.42) / 0.07) ** 2)
        for j in range(m):
            t = 2 * j / (m - 1) - 1
            dip = -0.13 * (1 - t * t) * math.sin(math.pi * t0 ** 0.9) ** 0.9 if t0 > 0 else 0.0
            verts.append((2.1 * s, t * float(half(s)), lift + dip + 0.014 * (1 - t * t) * (1 - t0)))
    spoon = mesh("spoon", verts, grid(n, m), stuff("#cfd2d6", 0.17, 1.0, speck=("#77604a", 5, 0.26)))
    solid = spoon.modifiers.new("thick", "SOLIDIFY")
    solid.thickness, solid.offset = 0.018, 0
    spoon.rotation_euler = (math.radians(6), math.radians(-4), 0)
    shoot("bent-spoon", (-0.1, -0.8, 1), -38)


def pirate_coin():
    side = 900
    relief = Image.new("L", (side, side), 60)
    d = ImageDraw.Draw(relief)
    c = side / 2
    for i in range(72):  # beads round the rim
        a = TAU * i / 72
        x, y = c + 398 * math.cos(a), c + 398 * math.sin(a)
        d.ellipse((x - 11, y - 11, x + 11, y + 11), fill=150)
    for angle in (35, -35):  # crossed bones
        bone = Image.new("L", (side, side), 0)
        b = ImageDraw.Draw(bone)
        b.rounded_rectangle((c - 270, c - 24, c + 270, c + 24), 24, fill=135)
        for s in (-1, 1):
            for up in (-1, 1):
                b.ellipse((c + s * 282 - 40, c + up * 32 - 40, c + s * 282 + 40, c + up * 32 + 40), fill=135)
        bone = bone.rotate(angle, center=(c, c + 0)).transform(relief.size, Image.Transform.AFFINE, (1, 0, 0, 0, 1, -40))
        relief = Image.fromarray(np.maximum(np.asarray(relief), np.asarray(bone)))
    d = ImageDraw.Draw(relief)
    skull = Image.new("L", (side, side), 0)
    k = ImageDraw.Draw(skull)
    k.ellipse((c - 150, c - 230, c + 150, c + 60), fill=230)
    k.rounded_rectangle((c - 88, c - 40, c + 88, c + 128), 34, fill=230)
    skull = skull.filter(ImageFilter.GaussianBlur(4))
    relief = Image.fromarray(np.maximum(np.asarray(relief), np.asarray(skull)))
    d = ImageDraw.Draw(relief)
    for s in (-1, 1):
        d.ellipse((c + s * 66 - 44, c - 110, c + s * 66 + 44, c - 22), fill=70)
    d.polygon([(c, c - 26), (c - 22, c + 22), (c + 22, c + 22)], fill=80)
    for x in range(-60, 61, 24):
        d.line((c + x, c + 62, c + x, c + 124), fill=110, width=6)
    from scipy import ndimage

    raised = np.asarray(relief, "f") / 255
    raised = ndimage.gaussian_filter(raised, 3.2) * 0.6 + ndimage.gaussian_filter(raised, 9) * 0.4
    raised += fractal((side, side), 3, (90, 30, 8)) * 0.06
    rings, around = 330, 420
    verts = []
    for face in (-1, 1):
        for i in range(rings):
            r = i / (rings - 1)
            for j in range(around):
                a = TAU * j / around
                wobble = 1 + 0.012 * math.sin(3 * a + 1) + 0.008 * math.sin(7 * a)
                x, z = r * wobble * math.cos(a), r * wobble * math.sin(a)
                h = 0.0
                if r < 0.97:
                    h = float(raised[int(np.clip((0.5 - z * 0.485) * side, 0, side - 1)), int(np.clip((0.5 + x * 0.485) * side, 0, side - 1))])
                rim = 0.05 * math.exp(-((r - 0.95) / 0.028) ** 2)
                edge = 0.075 * math.sqrt(max(0.0, 1 - max(0.0, (r - 0.965) / 0.035) ** 2))
                verts.append((x, face * (edge + (h * 0.13 if r < 0.97 else 0) * 1.0 + rim), z))
    faces = [tuple(reversed(f)) for f in grid(rings, around, True)]
    faces += [tuple(v + rings * around for v in f) for f in grid(rings, around, True)]
    a, b = (rings - 1) * around, (2 * rings - 1) * around
    faces += [(a + j, b + j, b + (j + 1) % around, a + (j + 1) % around) for j in range(around)]
    coin = mesh("coin", verts, faces, stuff("#e0aa48", 0.27, 1.0, speck=("#74501f", 3.2, 0.36), grain=26, deep=0.08))
    coin.rotation_euler = (math.radians(-14), 0, math.radians(-24))
    shoot("pirate-coin", (0, -1, 0.12))


def ancient_pond_key():
    bronze = stuff("#a8743a", 0.36, 1.0, speck=("#4f9a84", 3.4, 0.42), grain=22, deep=0.18)
    lathe_y = []
    shaft = lathe([(0.0001, -1.16), (0.05, -1.155), (0.07, -1.12), (0.055, -1.08), (0.055, 0.0), (0.055, 0.30), (0.10, 0.33), (0.10, 0.37),
                   (0.062, 0.40), (0.062, 0.46), (0.115, 0.49), (0.115, 0.545), (0.07, 0.58), (0.06, 0.66), (0.06, 0.80), (0.0001, 0.82)], bronze, 64, 360)
    lathe_y.append(shaft)
    for x, z in ((0, 1.18), (-0.25, 0.88), (0.25, 0.88)):  # three open loops, like a clover
        pipe([(x + 0.20 * math.cos(TAU * i / 12), 0, z + 0.20 * math.sin(TAU * i / 12)) for i in range(12)], 0.055, bronze, 24,
             200, closed=True)
    ball((0, 0, 0.93), (0.12, 0.085, 0.12), bronze)
    pipe([(0, 0, 0.6), (0, 0, 0.94)], 0.06, bronze, 32, 20)
    for x, z in ((0, 1.44), (-0.49, 0.90), (0.49, 0.90)):
        ball((x, 0, z), 0.055, bronze, 24)
    # the bit: a plate with slots cut in it
    outline = [(0.03, -1.05), (0.42, -1.05), (0.42, -0.93), (0.30, -0.93), (0.30, -0.86), (0.42, -0.86), (0.42, -0.70), (0.24, -0.70),
               (0.24, -0.63), (0.42, -0.63), (0.42, -0.50), (0.03, -0.50)]
    plate = mesh("bit", [(x, -0.035, z) for x, z in outline], [tuple(range(len(outline)))], bronze, smooth=False)
    thick = plate.modifiers.new("thick", "SOLIDIFY")
    thick.thickness, thick.offset = 0.075, 0
    soft = plate.modifiers.new("soft", "BEVEL")
    soft.width, soft.segments = 0.014, 4
    plate.location.y = 0.035
    top = bpy.data.objects.new("key", None)
    bpy.context.scene.collection.objects.link(top)
    for o in [o for o in bpy.context.scene.objects if o.type == "MESH"]:
        o.parent = top
    top.rotation_euler = (math.radians(12), math.radians(-52), math.radians(-14))
    shoot("ancient-pond-key", (0, -1, 0.2))


def scale_shape(material, wide=0.5, long=1.0, thick=0.10, tip=0.25, knob=0.0):
    """One woody scale: a rounded wedge, thicker at its outer end with a little point."""
    n, m = 22, 18
    verts = []
    for i in range(n):
        s = i / (n - 1)
        half = wide * (0.35 + 0.65 * math.sin(min(1, s * 1.15) * math.pi * 0.5)) * math.sqrt(max(0.0, 1 - max(0, (s - 0.72) / 0.28) ** 2.4)) + 0.002
        for j in range(m):
            a = TAU * j / m
            up = math.sin(a) * thick * (0.35 + 0.9 * s) * math.sqrt(max(0.0, 1 - max(0, (s - 0.86) / 0.14) ** 2) + 0.001)
            lump = knob * math.exp(-((s - 0.86) / 0.07) ** 2 - (math.cos(a) / 0.35) ** 2) * (1 if math.sin(a) > 0 else 0)
            verts.append((math.cos(a) * half, s * long, up + lump + 0.10 * s * s + tip * max(0, s - 0.9)))
    return mesh("scale", verts, [*grid(n, m, True), tuple(range(m)), tuple(reversed(range((n - 1) * m, n * m)))], material)


def pinecone():
    browns = [stuff(c, 0.72, speck=(d, 5, 0.45), grain=14, deep=0.5) for c, d in (
        ("#7a4c2a", "#4a2a16"), ("#8a5a34", "#55321b"), ("#6c4226", "#3d2212"))]
    count = 150

    def place(i, s):
        a = i * 2.399963
        wide = math.sin(math.pi * (0.20 + 0.80 * s)) ** 0.85
        r, z = 0.40 * wide, -0.95 + 1.75 * s
        size = 0.17 + 0.36 * wide
        lean = math.radians(-24 + 108 * s ** 1.25)
        return (r * math.cos(a), r * math.sin(a), z), Euler((lean, 0, a - math.pi / 2)), (size, size * 1.15, size * 1.1)

    cone = scales(count, place, lambda m: scale_shape(m, 0.44, 1.0, 0.085, 0.5, 0.07), browns)
    core = ball((0, 0, -0.1), (0.32, 0.32, 0.92), browns[2])
    stem = pipe([(0, 0, -0.95), (0.02, 0, -1.12), (0.07, 0, -1.26)], [0.07, 0.06, 0.075], browns[2])
    top = bpy.data.objects.new("cone", None)
    bpy.context.scene.collection.objects.link(top)
    for o in (*cone, core, stem):
        o.parent = top
    top.rotation_euler = (math.radians(24), math.radians(26), 0)
    shoot("pinecone", (0, -1, 0.3))


def golden_acorn():
    gold = stuff("#f0ac2e", 0.17, 1.0, speck=("#b06a12", 2.2, 0.32), grain=9, deep=0.05)
    deep = [stuff("#c9821c", 0.30, 1.0), stuff("#b87416", 0.34, 1.0)]
    nut = lathe([(0.0001, -1.04), (0.022, -1.03), (0.03, -0.97), (0.07, -0.90), (0.24, -0.78), (0.45, -0.48), (0.55, -0.08), (0.55, 0.22), (0.4, 0.36)], gold, 180,
                shape=lambda a, s, r, z: (r * (1 + 0.006 * math.cos(a * 22)), z))
    w, h = 2048, 1024  # the cup: rows of small overlapping scales, each a little bump with a darker lower edge
    yy, xx = np.mgrid[:h, :w].astype("f")
    v = yy / h * 15
    u = xx / w * 46 + np.floor(v) * 0.5
    fu, fv = u % 1 - 0.5, v % 1
    high = np.clip(1 - (fu * 2) ** 2 - (1 - fv) ** 2.2, 0, 1) ** 0.6
    bumps = drawn("cup_h", Image.fromarray((high * 255).astype("u1"), "L"))
    tint = np.array([214, 142, 34], "f") * (0.55 + 0.45 * high[..., None])
    cup = stuff("#ffffff", 0.36, 1.0, picture=drawn("cup", Image.fromarray(tint.astype("u1"), "RGB")), bumps=bumps, deep=1.0, far=0.05)
    cap = [lathe([(0.52, 0.13), (0.60, 0.11), (0.655, 0.16), (0.66, 0.26), (0.60, 0.40), (0.46, 0.52), (0.26, 0.60), (0.09, 0.63), (0.0001, 0.635)],
                 cup, 220, 200, lambda a, s, r, z: (r * (1 + 0.012 * math.sin(a * 4 + 1)), z + 0.012 * math.sin(a * 3)), seam=True)]
    under = lathe([(0.0001, 0.56), (0.3, 0.52), (0.55, 0.36), (0.645, 0.18), (0.60, 0.12), (0.5, 0.16)], deep[1], 128)
    stem = pipe([(0, 0, 0.60), (0.02, 0, 0.74), (0.09, 0, 0.87), (0.17, 0, 0.93)], [0.085, 0.06, 0.055, 0.075], deep[0])
    top = bpy.data.objects.new("acorn", None)
    bpy.context.scene.collection.objects.link(top)
    for o in (nut, *cap, under, stem):
        o.parent = top
    top.rotation_euler = (math.radians(14), math.radians(20), 0)
    shoot("golden-acorn", (0, -1, 0.35))


def pumpkin():
    ribs = 11

    def ribbed(a, s, r, z):
        fold = abs(math.sin(a * ribs / 2 + 0.25 * math.sin(a * 2)))
        k = 0.87 + 0.15 * fold ** 0.55
        k = 1 - (1 - k) * min(1, r / 0.45)
        return r * k * (1 + 0.03 * math.sin(a * 2 + 1)), z * (0.985 + 0.03 * fold)

    skin = stuff("#e2741a", 0.36, coat=0.25, speck=("#c4550c", 5, 0.40), grain=26, deep=0.12, soft=0.06)
    lathe([(0.0001, -0.62), (0.18, -0.66), (0.5, -0.66), (0.86, -0.44), (1.0, -0.02), (0.90, 0.40), (0.58, 0.64), (0.26, 0.64), (0.10, 0.53),
           (0.0001, 0.50)], skin, 460, 260, ribbed)
    wood = stuff("#6f7a3c", 0.8, speck=("#4c4a26", 6, 0.45), grain=18, deep=0.6)
    stem = pipe([(0, 0, 0.48), (0.01, 0, 0.66), (0.06, 0.0, 0.84), (0.18, 0, 0.99), (0.30, 0, 1.03)], [0.20, 0.115, 0.09, 0.085, 0.11], wood, 60)
    for i, v in enumerate(stem.data.vertices):
        line = i // 60
        v.co += (v.co - Vector(curve([(0, 0, 0.48), (0.01, 0, 0.66), (0.06, 0.0, 0.84), (0.18, 0, 0.99), (0.30, 0, 1.03)], 160)[min(159, line)])) \
            * 0.22 * math.cos(TAU * (i % 60) / 60 * 6 + line * 0.012)
    vine = [(-0.05 - 0.13 * t + 0.02 * t * t, -0.10 - 0.035 * t, 0.70 + 0.10 * t) for t in np.linspace(0, 2, 8)]
    vine += [(-0.40 - 0.05 * t + (0.10 - 0.012 * t) * math.cos(t * 3 + 0.5), -0.17 + (0.09 - 0.01 * t) * math.sin(t * 3 + 0.5), 0.93 + 0.055 * t)
             for t in np.linspace(0, 5.5, 34)]
    pipe(vine, [0.026, 0.02, 0.010], stuff("#6f8f3a", 0.6), 12, 320)
    shoot("pumpkin", (0.1, -1, 0.5))


def painted_egg():
    w, h = 1600, 1000
    art = Image.new("RGB", (w, h), "#f5a9c0")
    d = ImageDraw.Draw(art)

    def band(y0, y1, color):
        d.rectangle((0, y0, w, y1), fill=color)

    band(0, 150, "#8ed0e6"); band(390, 610, "#fff3d6"); band(850, h, "#8ed0e6")
    for y, c in ((150, "#ffffff"), (382, "#e2577f"), (610, "#e2577f"), (842, "#ffffff")):
        band(y, y + 14, c)
    for y0, c in ((265, "#ffffff"), (735, "#ffffff")):
        d.line([(x, y0 + (44 if (x // 50) % 2 else -44)) for x in range(-50, w + 60, 50)], fill=c, width=16, joint="curve")
        for x in range(0, w, 100):
            d.ellipse((x - 11, y0 + 24, x + 11, y0 + 46), fill="#f2c14b")
    for i in range(10):
        x, y = 80 + i * 160, 505
        for k in range(6):
            a = TAU * k / 6
            d.ellipse((x + 38 * math.cos(a) - 24, y + 38 * math.sin(a) - 24, x + 38 * math.cos(a) + 24, y + 38 * math.sin(a) + 24), fill=("#e2577f", "#5fae7a", "#7a6fd0")[i % 3])
        d.ellipse((x - 18, y - 18, x + 18, y + 18), fill="#f2c14b")
        for s in (-1, 1):
            d.ellipse((x + 80 - 14, y + s * 46 - 14, x + 80 + 14, y + s * 46 + 14), fill="#5fae7a")
    for y in (75, 925):
        for x in range(0, w, 64):
            d.ellipse((x - 13, y - 13, x + 13, y + 13), fill="#ffffff")
    art = art.filter(ImageFilter.GaussianBlur(1.2)).transpose(Image.Transpose.FLIP_TOP_BOTTOM).transpose(Image.Transpose.FLIP_TOP_BOTTOM)
    shell = stuff("#ffffff", 0.32, coat=0.7, picture=drawn("egg", art), grain=60, deep=0.05, soft=0.05)
    egg = lathe([(0.0001 + 0.78 * math.sin(t) * (1 - 0.12 * math.cos(math.pi - t) * 1.0), -math.cos(t)) for t in np.linspace(0, math.pi, 200)], shell, 220, sharp=True)
    egg.rotation_euler = (math.radians(-6), math.radians(16), math.radians(30))
    shoot("painted-egg", (0, -1, 0.25))


def soggy_map():
    w, h = 1200, 860
    base = np.array([214, 184, 132], "f") + (fractal((h, w), 9)[..., None] - 0.5) * np.array([90, 96, 90], "f")
    stain = fractal((h, w), 21, (110, 40)) > 0.66
    base[stain] *= np.array([0.80, 0.76, 0.70])
    art = Image.fromarray(base.clip(0, 255).astype("u1"))
    d = ImageDraw.Draw(art, "RGBA")
    ink, rng = (82, 48, 26, 230), random.Random(6)
    land = [(140, 220), (260, 130), (460, 150), (620, 110), (800, 190), (960, 170), (1060, 330), (1010, 480), (1080, 640), (900, 740), (700, 690), (520, 750), (330, 700), (170, 610), (220, 430), (140, 220)]
    shore = [tuple(p) for p in curve(land, 400) + np.random.default_rng(3).normal(0, 2.4, (400, 2))]
    d.polygon(shore, fill=(168, 142, 84, 90))
    d.line(shore, fill=ink, width=6)
    for k in (14, 28):
        d.line([(x + (x - 600) * k / 520, y + (y - 430) * k / 330) for x, y in shore], fill=(82, 48, 26, 80), width=3)
    for x, y in ((330, 260), (400, 230), (370, 300), (470, 270)):
        d.line([(x - 42, y + 40), (x, y - 32), (x + 42, y + 40)], fill=ink, width=5)
        d.line([(x + 8, y - 14), (x + 22, y + 38)], fill=(82, 48, 26, 130), width=4)
    for _ in range(26):
        x, y = rng.randint(620, 780), rng.randint(490, 640)
        d.line((x, y, x, y + 20), fill=ink, width=4)
        d.ellipse((x - 14, y - 26, x + 14, y + 6), fill=(86, 104, 58, 190), outline=ink, width=3)
    trail = curve([(250, 560), (360, 470), (500, 520), (600, 400), (720, 370), (850, 300)], 40)
    for i in range(0, 38, 2):
        d.line([tuple(trail[i]), tuple(trail[i + 1])], fill=(150, 32, 24, 240), width=10)
    for s in (-1, 1):
        d.line((900 - 42, 290 - 42 * s, 900 + 42, 290 + 42 * s), fill=(168, 24, 20, 255), width=20)
    cx, cy = 210, 720
    for i in range(8):
        a, long = TAU * i / 8, 74 if i % 2 == 0 else 42
        d.polygon([(cx + long * math.cos(a), cy + long * math.sin(a)), (cx + 14 * math.cos(a + 0.7), cy + 14 * math.sin(a + 0.7)), (cx + 14 * math.cos(a - 0.7), cy + 14 * math.sin(a - 0.7))], fill=ink)
    edge = fractal((h, w), 33, (26, 9, 4))
    yy, xx = np.mgrid[:h, :w]
    near = np.minimum(np.minimum(xx, w - xx), np.minimum(yy, h - yy))
    cut = near > edge * 46
    shade = np.clip((near - edge * 46) / 46, 0, 1)[..., None] * 0.5 + 0.5
    rgba = np.dstack([np.asarray(art, "f") * shade, cut * 255]).clip(0, 255).astype("u1")

    def bend(x, z):
        fold = 0.035 * (abs(((x + 1.2) * 1.67 / 2 * 2) % 2 - 1)) + 0.03 * abs(((z + 0.86) * 1.16) % 2 - 1)
        curl = 0.16 * max(0, abs(x) - 0.92) ** 1.5 * 6 + 0.10 * max(0, z - 0.55) ** 1.4 * 5
        return x, -curl + fold + 0.025 * math.sin(x * 4 + z * 3), z

    paper = sheet(2.4, 1.72, 260, 190, bend, stuff("#ffffff", 0.62, picture=drawn("map", Image.fromarray(rgba, "RGBA")), cut=True, grain=9, deep=0.25))
    paper.rotation_euler = (math.radians(-22), math.radians(-7), math.radians(9))
    shoot("soggy-map", (0, -1, 0.25))


def lost_mitten():
    from scipy import ndimage

    w, h = 420, 560
    shape = Image.new("L", (w, h), 0)
    d = ImageDraw.Draw(shape)
    d.rounded_rectangle((70, 40, 280, 430), 104, fill=255)
    thumb = Image.new("L", (w, h), 0)
    ImageDraw.Draw(thumb).rounded_rectangle((236, 190, 326, 400), 45, fill=255)
    thumb = thumb.rotate(-36, center=(270, 390))
    outline = np.maximum(np.asarray(shape), np.asarray(thumb))
    outline = (ndimage.gaussian_filter(outline.astype("f"), 9) > 120).astype("u1") * 255
    cuff = Image.new("L", (w, h), 0)
    ImageDraw.Draw(cuff).rounded_rectangle((84, 396, 268, 530), 26, fill=255)
    # stitches: little Vs in rows, the pattern coloured stitch by stitch
    sx, sy = 9.0, 8.0
    k = 3
    yy, xx = np.mgrid[:h * k, :w * k].astype("f") / k
    col, row = np.floor(xx / sx), None
    u = (xx / sx - col) * 2 - 1
    lean = yy + np.abs(u) * -5.0
    row = np.floor(lean / sy)
    v = lean / sy - row
    height = np.clip(np.cos((v - 0.5) * math.pi), 0, 1) ** 0.6 * np.clip(1 - (np.abs(np.abs(u) - 0.5) / 0.5) ** 2.4, 0, 1)
    twist = 0.88 + 0.12 * np.sin((yy * 1.6 + np.abs(u) * 9) * 2.4)
    red, cream, dark = np.array([176, 30, 44], "f"), np.array([240, 232, 216], "f"), np.array([120, 16, 30], "f")
    cx, cy = 19, 31
    dc, dr = col - cx, row - cy
    flake = (((dc == 0) | (dr == 0) | (np.abs(dc) == np.abs(dr))) & (np.maximum(np.abs(dc), np.abs(dr)) <= 6)) | \
        ((np.abs(dc) + np.abs(dr) == 6) & (np.minimum(np.abs(dc), np.abs(dr)) >= 1))
    lines = np.isin(row, (15, 17, 45, 47)) | ((row == 16) & (col % 2 == 0)) | ((row == 46) & (col % 2 == 0))
    paint = np.where((flake | lines)[..., None], cream, red) * (0.55 + 0.45 * height * twist)[..., None]
    wool = Image.fromarray(paint.clip(0, 255).astype("u1"))
    rough = Image.fromarray((height * twist * 255).clip(0, 255).astype("u1"))
    hand = puffed(outline, 1.5, 0.17, stuff("#ffffff", 0.95, sheen=0.6, picture=drawn("knit", wool), bumps=drawn("knit_h", rough), deep=0.9, far=0.02), 0.6)
    rib = np.clip(np.cos(xx / 13 * TAU) * 0.5 + 0.5, 0, 1) ** 0.7
    ribbed = np.array([236, 228, 212], "f") * (0.74 + 0.26 * rib * (0.92 + 0.08 * np.sin(yy * 2)))[..., None]
    band = puffed(np.asarray(cuff), 1.5, 0.20, stuff("#ffffff", 0.95, sheen=0.6, picture=drawn("rib", Image.fromarray(ribbed.clip(0, 255).astype("u1"))),
                  bumps=drawn("rib_h", Image.fromarray((rib * 255).astype("u1"))), deep=1.0, far=0.03), 0.5)
    for o in (hand, band):
        o.rotation_euler = (math.radians(-8), math.radians(10), math.radians(-16))
    shoot("lost-mitten", (0, -1, 0.2))


def flip_flop():
    from scipy import ndimage

    w, h = 260, 620
    line = curve([(130, 14), (206, 46), (232, 130), (222, 240), (190, 350), (196, 460), (190, 560), (130, 606), (72, 566), (60, 460), (54, 340), (30, 220), (34, 110), (76, 36), (130, 14)], 400)
    outline = Image.new("L", (w, h), 0)
    ImageDraw.Draw(outline).polygon([tuple(p) for p in line], fill=255)
    mask = ndimage.gaussian_filter(np.asarray(outline, "f"), 2) > 127
    dots = np.zeros((h * 3, w * 3), "f")
    yy, xx = np.mgrid[:h * 3, :w * 3].astype("f")
    dots = np.clip(1.25 - np.hypot(((xx + (np.floor(yy / 14) % 2) * 7) % 14) - 7, (yy % 14) - 7) / 3.6, 0, 1)
    top = np.array([78, 176, 214], "f") * (0.86 + 0.14 * dots)[..., None]
    wear = np.exp(-(((xx / 3 - 128) / 60) ** 2 + ((yy / 3 - 150) / 90) ** 2)) + np.exp(-(((xx / 3 - 126) / 46) ** 2 + ((yy / 3 - 520) / 60) ** 2))
    top *= (1 - 0.22 * np.clip(wear, 0, 1))[..., None]
    ring = np.array([(p[0], p[1]) for p in line[:-1]])
    n = len(ring)
    k = 2.4 / h

    def spot(p, y, inset=0.0):
        c = ring.mean(0)
        q = p + (c - p) / np.linalg.norm(c - p) * inset
        return ((q[0] - w / 2) * k, y, (h / 2 - q[1]) * k)

    def layer(y0, y1, material, uv=False):
        rows = [(y0, 6), (y0 - 0.004 + 0.010, 1.5), (y0 + 0.02, 0), (y1 - 0.02, 0), (y1, 5)]
        verts = [spot(p, y, i) for y, i in rows for p in ring]
        faces = grid(len(rows), n, True)
        faces += [tuple(reversed(range(n))), tuple(range((len(rows) - 1) * n, len(rows) * n))]
        uvs = [(p[0] / w, 1 - p[1] / h) for _ in rows for p in ring]
        o = mesh("sole", verts, faces, material, uvs)
        o.data.polygons[-1].use_smooth = o.data.polygons[-2].use_smooth = False
        return o

    layer(-0.10, 0.0, stuff("#ffffff", 0.8, picture=drawn("foam", Image.fromarray(top.clip(0, 255).astype("u1"))), bumps=drawn("foam_h", Image.fromarray((dots * 255).astype("u1"))), deep=0.7, far=0.012))
    layer(0.001, 0.045, stuff("#f3f0e8", 0.7))
    layer(0.046, 0.10, stuff("#1f6f9a", 0.75))
    strap = stuff("#ea4b5c", 0.30, coat=0.3, soft=0.05)
    toe = (0.0, -0.10, 0.80)
    for side, x in ((-1, -0.25), (1, 0.215)):
        pipe([toe, (side * 0.05, -0.25, 0.72), (x * 0.85, -0.35, 0.42), (x * 1.08, -0.24, 0.08), (x * 1.0, -0.06, -0.10)], [0.045, 0.062, 0.078, 0.070, 0.055], strap, 28, 160, flat=0.42)
    pipe([(0, -0.08, 0.80), (0, -0.2, 0.785), (0, -0.265, 0.75)], [0.035, 0.032, 0.05], strap)
    top_ = bpy.data.objects.new("shoe", None)
    bpy.context.scene.collection.objects.link(top_)
    for o in [o for o in bpy.context.scene.objects if o.type == "MESH"]:
        o.parent = top_
    top_.rotation_euler = (math.radians(-30), math.radians(32), math.radians(26))
    shoot("flip-flop", (0, -1, 0.35))


def broken_kite():
    w, h = 900, 1200
    weave = 0.94 + 0.06 * np.sin(np.arange(w) * 1.6)[None, :] * np.sin(np.arange(h) * 1.6)[:, None]
    art = Image.new("RGB", (w, h), "#e8492e")
    d = ImageDraw.Draw(art)
    middle = (w / 2, 380)
    d.polygon([(0, 380), (w / 2, 0), middle], fill="#f7b32b")
    d.polygon([(w, 380), (w / 2, h), middle], fill="#f7b32b")
    d.polygon([(0, 380), (w / 2, h), middle], fill="#2f86c9")
    for a, b in (((w / 2, 0), (w / 2, h)), ((0, 380), (w, 380))):
        d.line((*a, *b), fill="#fff4de", width=16)
    edge = [(w / 2, 6), (w - 6, 380), (w / 2, h - 8), (6, 380), (w / 2, 6)]
    d.line(edge, fill="#fff4de", width=22)
    alpha = Image.new("L", (w, h), 0)
    a = ImageDraw.Draw(alpha)
    a.polygon(edge[:-1], fill=255)
    rng = random.Random(8)
    tear = [(690, 250), (640, 300), (610, 372), (650, 420), (700, 470), (690, 400), (742, 380), (716, 330)]
    a.polygon([(x + rng.randint(-9, 9), y + rng.randint(-9, 9)) for x, y in tear], fill=0)
    a.polygon([(150, 560), (240, 640), (300, 612), (262, 700), (330, 800), (200, 690)], fill=0)
    cloth = np.dstack([np.asarray(art, "f") * weave[..., None], np.asarray(alpha)]).clip(0, 255).astype("u1")

    def bend(x, z):
        up = 0.5 - z / 2.4
        across = abs(x) / 0.9
        cx = across * (1 - abs(up - 0.317) * 0.9)
        return x, 0.16 * across ** 1.6 + 0.045 * math.sin(z * 7 + x * 3) * cx - 0.06 * math.sin(max(0, 1 - across) * 3) * 0.5, z

    parts = [sheet(1.8, 2.4, 200, 260, bend, stuff("#ffffff", 0.62, picture=drawn("kite", Image.fromarray(cloth, "RGBA")), cut=True, sheen=0.3, grain=30, deep=0.08))]
    wood = stuff("#b98a55", 0.55, grain=30, deep=0.3)
    parts.append(pipe([(0, 0.035, 1.23), (0, 0.0, 0.4), (0, 0.035, -1.23)], 0.020, wood))
    parts.append(pipe([(-0.92, 0.19, 0.44), (-0.4, 0.06, 0.44), (0.0, 0.02, 0.44), (0.30, 0.03, 0.44)], 0.018, wood))
    parts.append(pipe([(0.33, -0.07, 0.36), (0.6, -0.01, 0.42), (0.93, 0.18, 0.52)], 0.018, wood))  # the snapped half
    tail = curve([(0, 0.03, -1.22), (0.10, 0, -1.42), (0.34, 0, -1.50), (0.52, 0, -1.38), (0.74, 0, -1.36), (0.92, 0, -1.52), (1.14, 0, -1.56)], 120)
    parts.append(pipe([tuple(p) for p in tail[::10]], 0.009, stuff("#f2ead8", 0.8), 10))
    for n, i in enumerate((22, 46, 70, 94, 116)):
        at = Vector(tail[i])
        tint = stuff(("#f7b32b", "#2f86c9", "#e8492e", "#5bb26a", "#f7b32b")[n], 0.6, sheen=0.4)
        for s in (-1, 1):
            loop = pipe([(0, 0, 0), (s * 0.06, -0.015, 0.055), (s * 0.135, 0, 0.05), (s * 0.14, 0.01, -0.03), (s * 0.06, 0.01, -0.03), (0, 0, 0)], [0.02, 0.034, 0.036, 0.03, 0.02], tint, 16, 60, flat=0.28)
            loop.location, loop.rotation_euler, loop.scale = at, (0, 0.5 - 0.35 * n, 0), (1.55,) * 3
            parts.append(loop)
        parts.append(ball(at, 0.026, tint, 16))
    top = bpy.data.objects.new("kite", None)
    bpy.context.scene.collection.objects.link(top)
    for o in parts:
        o.parent = top
    top.rotation_euler = (math.radians(-6), math.radians(14), math.radians(20))
    shoot("broken-kite", (0, -1, 0.12))


def tangled_line():
    rng = random.Random(5)
    nylon = stuff("#bfe6ee", 0.12, coat=0.6, soft=0.2)
    parts = []
    for n in range(9):
        tilt, size = rng.uniform(-0.5, 0.5), rng.uniform(0.62, 0.95)
        points = []
        for i in range(15):
            a = TAU * i / 7.5 + n
            r = size * (1 + 0.22 * math.sin(a * 1.7 + n * 2))
            points.append((r * math.cos(a) * 0.95, 0.20 * math.sin(a * 2.3 + n) + rng.uniform(-0.05, 0.05), r * math.sin(a) * (0.62 + tilt * 0.3) + rng.uniform(-0.06, 0.06)))
        parts.append(pipe(points, 0.0115, nylon, 10, 420))
    parts.append(pipe([(0.7, 0, -0.3), (1.0, -0.05, -0.42), (1.22, 0, -0.66), (1.28, 0, -0.86)], 0.0115, nylon, 10))
    parts.append(pipe([(-0.7, 0, 0.1), (-0.96, -0.05, 0.0), (-1.12, 0, -0.18), (-1.16, 0, -0.30)], 0.0115, nylon, 10))
    steel = stuff("#c9ced4", 0.16, 1.0, speck=("#6e4a30", 6, 0.3))
    parts.append(pipe([(1.28 + 0.045 * math.cos(TAU * i / 10), 0, -0.90 + 0.045 * math.sin(TAU * i / 10)) for i in range(10)], 0.013, steel, 12, 80, closed=True))
    parts.append(pipe([(1.28, 0, -0.945), (1.28, 0, -1.25), (1.24, 0, -1.42), (1.10, 0, -1.50), (0.96, 0, -1.42), (0.93, 0, -1.26)], [0.017, 0.018, 0.019, 0.018, 0.015, 0.003], steel, 16))
    parts.append(pipe([(0.945, 0, -1.33), (0.985, 0, -1.30), (1.0, 0, -1.24)], [0.010, 0.007, 0.001], steel, 10, 30))
    red, white = stuff("#d8262c", 0.14, coat=1), stuff("#f7f5ef", 0.16, coat=1)
    ring = [(math.sin(t), -math.cos(t)) for t in np.linspace(0, math.pi, 121)]
    float_ = bpy.data.objects.new("float", None)
    bpy.context.scene.collection.objects.link(float_)
    halves = [lathe([(max(r, 1e-4) * 0.23, z * 0.23) for r, z in ring[:61]], white, 96, sharp=True), lathe([(max(r, 1e-4) * 0.23, z * 0.23) for r, z in ring[60:]], red, 96, sharp=True),
              lathe([(0.231, -0.012), (0.236, 0), (0.231, 0.012)], stuff("#24262a", 0.4), 96, sharp=True),
              lathe([(0.0001, 0.215), (0.045, 0.215), (0.045, 0.27), (0.03, 0.285), (0.03, 0.36), (0.0001, 0.365)], red, 48, sharp=True),
              lathe([(0.0001, -0.27), (0.03, -0.268), (0.034, -0.215), (0.0001, -0.215)], white, 48, sharp=True)]
    for o in halves:
        o.parent = float_
    float_.location, float_.rotation_euler = (-1.16, 0, -0.62), (0.25, 0.3, 0)
    shoot("tangled-line", (0, -1, 0.15))


def snow_globe():
    wood = stuff("#ffffff", 0.32, coat=0.4, picture=HAVEN / "tex" / "rosewood_veneer1_d.jpg")
    lathe([(0.0001, -1.42), (0.80, -1.42), (0.86, -1.38), (0.86, -1.27), (0.80, -1.22), (0.77, -1.10), (0.72, -0.96), (0.74, -0.90), (0.72, -0.84), (0.62, -0.80), (0.0001, -0.80)], wood, 160, sharp=True).modifiers.new("b", "BEVEL").width = 0.012
    brass = stuff("#d9a441", 0.2, 1.0)
    lathe([(0.735, -0.90), (0.755, -0.885), (0.755, -0.865), (0.73, -0.85)], brass, 160, sharp=True)
    wall = [(0.62, -0.80), *((math.sin(t), -math.cos(t)) for t in np.linspace(0.70, math.pi, 120))]
    lathe([(max(1e-4, r), z) for r, z in wall] + [(max(1e-4, r * 0.975), z * 0.975) for r, z in reversed(wall)], glass("#ffffff"), 160, sharp=True)
    snow = stuff("#f4f8ff", 0.65, soft=0.3, grain=26, deep=0.25)
    rng = random.Random(3)
    lathe([(0.0001, -0.44), (0.25, -0.46), (0.5, -0.53), (0.74, -0.62), (0.76, -0.66), (0.62, -0.76), (0.0001, -0.78)], snow, 120, shape=lambda a, s, r, z: (r, z + (0.03 * math.sin(a * 3) + 0.02 * math.sin(a * 5 + 1)) * min(1, r * 3) * (s < 0.5)))
    greens = [stuff(c, 0.6, grain=20, deep=0.2) for c in ("#1f5a34", "#28703f", "#1a4a2c")]
    needle = {}
    for g, m in enumerate(greens):
        o = pipe([(0, 0, 0), (0, 0.5, -0.05), (0, 1, 0.04)], [0.16, 0.11, 0.02], m, 6, 8)
        needle[g] = o.data
        bpy.data.objects.remove(o)

    def tree(x, y, base, tall, wide):
        pipe([(x, y, base - 0.05), (x, y, base + tall * 0.9)], [0.035 * tall, 0.01], stuff("#5a3a22", 0.8), 12, 20)
        for i in range(int(900 * tall)):
            s = rng.random() ** 0.8
            tier = (s * 7) % 1
            r = wide * (1 - s) * (0.70 + 0.45 * (1 - tier)) + 0.015
            a = rng.uniform(0, TAU)
            o = bpy.data.objects.new("needle", needle[i % 3])
            o.location = (x + 0.45 * r * math.cos(a), y + 0.45 * r * math.sin(a), base + tall * (0.06 + 0.94 * s))
            o.rotation_euler = (math.radians(rng.uniform(-38, -14)), 0, a - math.pi / 2)
            o.scale = (0.12 * wide / 0.4, r * 0.62, 0.12 * wide / 0.4)
            bpy.context.scene.collection.objects.link(o)
            if rng.random() < 0.18:
                tip = Vector((x + r * 0.95 * math.cos(a), y + r * 0.95 * math.sin(a), base + tall * (0.06 + 0.94 * s) - r * 0.24))
                ball(tip, rng.uniform(0.012, 0.024), snow, 8)

    tree(-0.10, 0.10, -0.46, 1.05, 0.44)
    tree(0.42, 0.18, -0.52, 0.62, 0.27)
    ball((-0.10, 0.10, 0.60), 0.035, brass, 16)
    logs = stuff("#7a4a2a", 0.7, grain=22, deep=0.4)
    for i in range(6):  # a little log cabin in front
        z = -0.47 + i * 0.05
        for y in (-0.42, -0.18):
            pipe([(-0.02, y, z), (0.34, y, z)], 0.027, logs, 12, 8)
        for x in (0.0, 0.32):
            pipe([(x, -0.46, z + 0.025), (x, -0.14, z + 0.025)], 0.027, logs, 12, 8)
    for s in (-1, 1):
        roof = sheet(0.44, 0.27, 24, 16, lambda x, z: (x, 0, z), snow)
        roof.modifiers.new("t", "SOLIDIFY").thickness = 0.035
        roof.location, roof.rotation_euler = (0.16, -0.30 + s * 0.095, -0.10), (math.radians(s * 50), 0, 0)
    window = mesh("light", [(0.12, -0.452, -0.38), (0.22, -0.452, -0.38), (0.22, -0.452, -0.28), (0.12, -0.452, -0.28)], [(0, 1, 2, 3)], stuff("#ffcf6a", 0.4), smooth=False)
    glow = window.data.materials[0].node_tree.nodes["Principled BSDF"]
    glow.inputs["Emission Color"].default_value, glow.inputs["Emission Strength"].default_value = linear("#ffb84a"), 3
    for _ in range(150):
        at = Vector((rng.uniform(-1, 1), rng.uniform(-1, 1), rng.uniform(-0.6, 1)))
        if at.length < 0.9:
            ball(at, rng.uniform(0.008, 0.018), snow, 6)
    shoot("snow-globe", (0.12, -1, 0.22))


CATCHES = [old_garden_boot, tin_can, soggy_map, tangled_line, bent_spoon, chipped_teacup, lost_mitten, broken_kite, flip_flop,
           pinecone, rubber_duck, message_in_a_bottle, painted_egg, sun_hat, pumpkin, snow_globe, pirate_coin,
           ancient_pond_key, golden_acorn, treasure_chest]
for catch in CATCHES:
    title = catch.__name__.replace("_", "-")
    if not WANT or title in WANT:
        studio()
        catch()
        print("made", title, flush=True)
