"""Picture Peek's card as a real scene: a carved frame on a plank wall, a slate board beside it, wooden cover tiles.

Front-on, 1 unit = 100 card pixels (card 1280x720), so what Qt draws on top lines up.
    python peek_scene.py <textures> <out folder> [scale]
Writes back.png (the scene, nothing covering the picture) and tiles.png (the 48 cover tiles with their shadows, clear behind).
"""
import math
import random
import sys

import bpy

TEX, OUT = sys.argv[1], sys.argv[2]
SCALE = float(sys.argv[3]) if len(sys.argv) > 3 else 1.5
W, H = 1280, 720
OPEN = (64, 128, 712, 468)     # the picture's opening
BOARD = (852, 112, 380, 500)   # the slate's face
TITLE = (36, 18, 392, 66)
CLOCK = (1052, 22, 180, 58)
TILES = (8, 6)


def X(px): return (px - W / 2) / 100
def Z(py): return (H / 2 - py) / 100


bpy.ops.wm.read_factory_settings(use_empty=True)
S = bpy.context.scene
S.render.engine = "CYCLES"
S.cycles.samples = 96
S.cycles.use_denoising = True
S.cycles.max_bounces = 5
S.render.resolution_x, S.render.resolution_y = int(W * SCALE), int(H * SCALE)
S.render.image_settings.file_format = "PNG"
S.view_settings.view_transform = "AgX"
S.view_settings.look = "AgX - Medium High Contrast"
S.world = bpy.data.worlds.new("w")
S.world.use_nodes = True
bg = S.world.node_tree.nodes["Background"]
bg.inputs[0].default_value, bg.inputs[1].default_value = (.55, .62, .75, 1), .22

cam = bpy.data.objects.new("cam", bpy.data.cameras.new("cam"))
S.collection.objects.link(cam)
S.camera = cam
cam.data.type, cam.data.ortho_scale = "ORTHO", W / 100
cam.location, cam.rotation_euler = (0, -10, 0), (math.pi / 2, 0, 0)


def light(loc, size, power, col, at=(0, 0, 0), spot=None):
    l = bpy.data.lights.new("l", "SPOT" if spot else "AREA")
    l.energy, l.color = power, col
    if spot:
        l.spot_size, l.spot_blend, l.shadow_soft_size = spot, .9, size
    else:
        l.size = size
    o = bpy.data.objects.new("l", l)
    S.collection.objects.link(o)
    o.location = loc
    from mathutils import Vector
    o.rotation_euler = (Vector(at) - Vector(loc)).to_track_quat("-Z", "Y").to_euler()


light((-5.5, -5.5, 5.0), 5, 2600, (1, .9, .74), (-1, 0, 0))             # warm window light from the upper left
light((6, -6, -1), 7, 520, (.72, .84, 1), (1, 0, 0))                    # cool fill
light((X(OPEN[0] + OPEN[2] / 2), -2.6, 5.2), .5, 700, (1, .86, .62), (X(OPEN[0] + OPEN[2] / 2), 0, Z(OPEN[1] + OPEN[3] / 2)), spot=math.radians(62))


def material(name, tex=None, scale=1.0, tint=(1, 1, 1), rough=.6, value=1.0, bump=1.0, turn=0.0, world=False, metal=0.0, colour=None, jitter=False):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    N, L = nt.nodes.new, nt.links.new
    b = next(n for n in nt.nodes if n.type == "BSDF_PRINCIPLED")
    b.inputs["Roughness"].default_value = rough
    b.inputs["Metallic"].default_value = metal
    if colour:
        b.inputs["Base Color"].default_value = (*colour, 1)
    if not tex:
        return m
    tc, mp = N("ShaderNodeTexCoord"), N("ShaderNodeMapping")
    mp.inputs["Scale"].default_value = (scale, scale, scale)
    mp.inputs["Rotation"].default_value = (0, 0, turn)
    L(tc.outputs["UV"], mp.inputs["Vector"])
    if jitter:  # each tile cut from another part of the board
        info, add = N("ShaderNodeObjectInfo"), N("ShaderNodeVectorMath")
        mul = N("ShaderNodeVectorMath")
        mul.operation = "SCALE"
        mul.inputs["Scale"].default_value = 7.0
        comb = N("ShaderNodeCombineXYZ")
        L(info.outputs["Random"], comb.inputs[0])
        L(info.outputs["Random"], comb.inputs[1])
        L(comb.outputs[0], mul.inputs[0])
        L(mp.outputs[0], add.inputs[0])
        L(mul.outputs[0], add.inputs[1])
        vec = add.outputs[0]
    else:
        vec = mp.outputs[0]

    def image(kind, data=False):
        n = N("ShaderNodeTexImage")
        n.image = bpy.data.images.load(f"{TEX}/{tex}_{kind}.jpg")
        if data:
            n.image.colorspace_settings.name = "Non-Color"
        L(vec, n.inputs["Vector"])
        return n

    d = image("diff")
    mix = N("ShaderNodeMix")
    mix.data_type, mix.blend_type = "RGBA", "MULTIPLY"
    mix.inputs["Factor"].default_value = 1
    mix.inputs["B"].default_value = (*[c * value for c in tint], 1)
    L(d.outputs["Color"], mix.inputs["A"])
    if not colour:
        L(mix.outputs["Result"], b.inputs["Base Color"])
    r = image("rough", True)
    rr = N("ShaderNodeMath")
    rr.operation, rr.use_clamp = "MULTIPLY", True
    rr.inputs[1].default_value = rough / .6
    L(r.outputs["Color"], rr.inputs[0])
    L(rr.outputs[0], b.inputs["Roughness"])
    nm, nn = image("nor", True), N("ShaderNodeNormalMap")
    nn.inputs["Strength"].default_value = bump
    L(nm.outputs["Color"], nn.inputs["Color"])
    L(nn.outputs[0], b.inputs["Normal"])
    return m


def mesh(name, verts, faces, uvs, mat, smooth=True):
    me = bpy.data.meshes.new(name)
    me.from_pydata(verts, [], faces)
    layer = me.uv_layers.new()
    for loop in me.loops:
        layer.data[loop.index].uv = uvs[loop.vertex_index]
    me.materials.append(mat)
    for p in me.polygons:
        p.use_smooth = smooth
    o = bpy.data.objects.new(name, me)
    S.collection.objects.link(o)
    return o


def plate(name, rect, y, mat, uv=1.0):
    """A flat face at depth y (toward the wall is +)."""
    x, t, w, h = rect
    vs = [(X(x), y, Z(t + h)), (X(x + w), y, Z(t + h)), (X(x + w), y, Z(t)), (X(x), y, Z(t))]
    return mesh(name, vs, [[0, 1, 2, 3]], [(v[0] * uv, v[2] * uv) for v in vs], mat, False)


def rounded(rect, r, n=10):
    """Points and outward normals round a rounded box, counter-clockwise as the camera sees it."""
    x, t, w, h = rect
    x0, x1, z0, z1 = X(x), X(x + w), Z(t + h), Z(t)
    r /= 100
    out = []
    for cx, cz, a0 in ((x1 - r, z0 + r, -90), (x1 - r, z1 - r, 0), (x0 + r, z1 - r, 90), (x0 + r, z0 + r, 180)):
        for i in range(n + 1):
            a = math.radians(a0 + 90 * i / n)
            out.append((cx + r * math.cos(a), cz + r * math.sin(a), math.cos(a), math.sin(a)))
    return out


def moulding(name, rect, r, profile, mat, back=.02):
    """A frame swept round the box: profile is (out from the opening, height off the wall) in card pixels."""
    path = rounded(rect, r)
    fine = []
    for i in range(len(profile) - 1):  # a smooth section through the points
        p0, p1, p2, p3 = profile[max(i - 1, 0)], profile[i], profile[i + 1], profile[min(i + 2, len(profile) - 1)]
        for k in range(6):
            t = k / 6
            fine.append(tuple(.5 * (2 * p1[j] + (-p0[j] + p2[j]) * t + (2 * p0[j] - 5 * p1[j] + 4 * p2[j] - p3[j]) * t * t
                                   + (-p0[j] + 3 * p1[j] - 3 * p2[j] + p3[j]) * t ** 3) for j in (0, 1)))
    fine.append(profile[-1])
    vs, uvs, fs, n, m = [], [], [], len(path), len(fine)
    around = [0.0]
    for j in range(1, m):
        around.append(around[-1] + math.dist(fine[j], fine[j - 1]) / 100)
    along = 0.0
    for i, (px, pz, nx, nz) in enumerate(path):
        if i:
            along += math.dist(path[i][:2], path[i - 1][:2])
        for j, (o, d) in enumerate(fine):
            vs.append((px + nx * o / 100, back - d / 100, pz + nz * o / 100))
            uvs.append((along * .35, around[j] * .35 + (i // 11) * .31))
    for i in range(n):
        for j in range(m - 1):
            a, b = i * m + j, ((i + 1) % n) * m + j
            fs.append([a, b, b + 1, a + 1])
    return mesh(name, vs, fs, uvs, mat)


def chalkboard():
    """Dark slate with a little dusty chalk left on it."""
    m = bpy.data.materials.new("slate")
    m.use_nodes = True
    nt = m.node_tree
    N, L = nt.nodes.new, nt.links.new
    b = next(n for n in nt.nodes if n.type == "BSDF_PRINCIPLED")
    tc = N("ShaderNodeTexCoord")
    big, fine = N("ShaderNodeTexNoise"), N("ShaderNodeTexNoise")
    big.inputs["Scale"].default_value, big.inputs["Detail"].default_value = 1.1, 6
    fine.inputs["Scale"].default_value, fine.inputs["Detail"].default_value = 60, 4
    L(tc.outputs["Object"], big.inputs["Vector"])
    L(tc.outputs["Object"], fine.inputs["Vector"])
    ramp = N("ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].position, ramp.color_ramp.elements[0].color = .3, (.016, .026, .024, 1)
    ramp.color_ramp.elements[1].position, ramp.color_ramp.elements[1].color = .8, (.05, .068, .064, 1)
    L(big.outputs[0], ramp.inputs[0])
    L(ramp.outputs[0], b.inputs["Base Color"])
    b.inputs["Roughness"].default_value = .8
    bump = N("ShaderNodeBump")
    bump.inputs["Strength"].default_value, bump.inputs["Distance"].default_value = .25, .01
    L(fine.outputs[0], bump.inputs["Height"])
    L(bump.outputs[0], b.inputs["Normal"])
    return m


wall = material("wall", "dark_wooden_planks", .3, (.36, .5, .4), rough=.7, bump=1.5)
oak = material("oak", "american_walnut_veneer", .9, (.5, .29, .16), rough=.5, bump=.6)
rim = material("rim", "american_walnut_veneer", .9, (.4, .23, .13), rough=.55, bump=.6)
felt = material("felt", "velour_velvet", 1.2, rough=1.0, bump=.8, colour=(.022, .075, .045))
slate = chalkboard()
sign = material("sign", "oak_veneer_01", .5, (1, .9, .74), rough=.8, bump=.6)
tile = material("tile", "oak_veneer_01", .8, (1, .9, .74), rough=.75, bump=.6, jitter=True)
brass = material("brass", colour=(.83, .62, .26), rough=.28, metal=1.0)

plate("wall", (-40, -40, W + 80, H + 80), .06, wall)
plate("felt", (OPEN[0] - 6, OPEN[1] - 6, OPEN[2] + 12, OPEN[3] + 12), .03, felt)
frame = moulding("frame", OPEN, 18, [(-3, 0), (-3, 9), (2, 15), (8, 16), (13, 12), (17, 13), (23, 21), (30, 22), (35, 15), (37, 0)], oak)
plate("slate", (BOARD[0] - 4, BOARD[1] - 4, BOARD[2] + 8, BOARD[3] + 8), .035, slate)
moulding("slate rim", BOARD, 12, [(-2, 0), (-2, 7), (3, 11), (11, 12), (16, 8), (17, 0)], rim)
for name, rect in (("title", TITLE), ("clock", CLOCK)):
    plate(name, rect, .0, sign if name == "title" else slate)
    moulding(name + " rim", rect, 10, [(-2, 0), (-2, 5), (2, 8), (8, 8), (11, 5), (12, 0)], rim, back=.035)
groove = plate("groove", (OPEN[0], 646, OPEN[2], 14), .05, material("groove", colour=(.02, .025, .02), rough=.9))


def cover_tiles():
    made = []
    tw, th = OPEN[2] / TILES[0], OPEN[3] / TILES[1]
    rng = random.Random(4)
    for row in range(TILES[1]):
        for col in range(TILES[0]):
            cx, cz = X(OPEN[0] + (col + .5) * tw), Z(OPEN[1] + (row + .5) * th)
            bpy.ops.mesh.primitive_cube_add(size=1, location=(cx, -.03, cz))
            o = bpy.context.object
            o.scale = ((tw - 5) / 100, .075, (th - 5) / 100)
            o.rotation_euler = (0, rng.uniform(-.012, .012), 0)
            bpy.ops.object.transform_apply(scale=True)
            bev = o.modifiers.new("b", "BEVEL")
            bev.width, bev.segments = .028, 5
            o.data.materials.append(tile)
            for p in o.data.polygons:
                p.use_smooth = True
            layer = o.data.uv_layers.active
            for loop in o.data.loops:  # the grain runs across every face the same way
                v = o.data.vertices[loop.vertex_index].co
                layer.data[loop.index].uv = (v.x + v.y, v.z + v.y)
            bpy.ops.mesh.primitive_uv_sphere_add(radius=.085, location=(cx, -.068, cz), segments=32, ring_count=16)
            k = bpy.context.object
            k.scale = (1, .45, 1)
            k.data.materials.append(brass)
            for p in k.data.polygons:
                p.use_smooth = True
            made += [o, k]
    return made


S.render.filepath = f"{OUT}/back.png"
bpy.ops.render.render(write_still=True)

tiles = cover_tiles()
plate("catch", OPEN, .029, felt)
S.render.film_transparent = True
for o in S.objects:
    if o.type == "MESH" and o not in tiles:
        if o.name == "catch":
            o.is_shadow_catcher = True
        else:
            o.hide_render = True
S.render.image_settings.color_mode = "RGBA"
S.render.filepath = f"{OUT}/tiles.png"
bpy.ops.render.render(write_still=True)
