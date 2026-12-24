"""Blender: real materials and three soft lights (the finish picked for the props), then the paint is laid per pixel.
Three renders of the same sculpt: light on a plain surface (D), its shine alone (G), and where each pixel is (P).
Picture = paint(P) x D + G. Markings stay razor clean, the light and shadows are real."""
import os, tempfile
import bpy
import numpy as np
from mathutils import Vector
from sculpt import laplace

TMP = tempfile.mkdtemp()
GRAIN = [70, .22]
EXPO = .66


def _scene(px, samples):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    s = bpy.context.scene
    s.render.engine = "CYCLES"
    c = s.cycles
    c.samples = samples
    c.use_adaptive_sampling = False
    c.use_denoising = True
    c.max_bounces = 3
    s.render.film_transparent = True
    s.render.resolution_x = s.render.resolution_y = px
    s.view_settings.view_transform = "Standard"
    s.render.image_settings.file_format = "OPEN_EXR"
    s.render.image_settings.color_mode = "RGBA"
    s.render.image_settings.color_depth = "32"
    w = bpy.data.worlds.new("w")
    s.world = w
    w.use_nodes = True
    bg = w.node_tree.nodes["Background"]
    bg.inputs[0].default_value = (.86, .89, .95, 1)
    bg.inputs[1].default_value = .32
    cam = bpy.data.cameras.new("c")
    cam.type = "ORTHO"
    co = bpy.data.objects.new("c", cam)
    s.collection.objects.link(co)
    s.camera = co

    def area(loc, size, power, col):
        l = bpy.data.lights.new("a", "AREA")
        l.size, l.energy, l.color = size, power, col
        ob = bpy.data.objects.new("a", l)
        s.collection.objects.link(ob)
        ob.location = loc
        ob.rotation_euler = (Vector((0, 0, 1)) - Vector(loc)).to_track_quat("-Z", "Y").to_euler()
    # the props' three lights, at twice the distance for critters twice the size (so four times the power)
    area((-5.2, -6.8, 8.2), 6.4, 1720, (1, .96, .9))
    area((7.2, -5.2, 1.8), 8, 480, (.82, .9, 1))
    area((2.8, 6, 7), 5, 1200, (1, .9, .8))
    return s


def _mat(kind):
    m = bpy.data.materials.new(kind)
    m.use_nodes = True
    nt = m.node_tree
    N, L = nt.nodes.new, nt.links.new
    out = next(n for n in nt.nodes if n.type == "OUTPUT_MATERIAL")
    b = next(n for n in nt.nodes if n.type == "BSDF_PRINCIPLED")
    if kind == "P":
        nt.nodes.remove(b)
        g, e = N("ShaderNodeNewGeometry"), N("ShaderNodeEmission")
        L(g.outputs["Position"], e.inputs[0])
        L(e.outputs[0], out.inputs[0])
        return m
    a = N("ShaderNodeAttribute")
    a.attribute_name = "gloss"
    sep = N("ShaderNodeSeparateColor")
    L(a.outputs["Color"], sep.inputs[0])
    gl = sep.outputs[0]
    # a fine felt-like grain you can see in the light; smooth where it's glossy (eyes, nose)
    tc, nz, bump = N("ShaderNodeTexCoord"), N("ShaderNodeTexNoise"), N("ShaderNodeBump")
    nz.inputs["Scale"].default_value = GRAIN[0]
    nz.inputs["Detail"].default_value = 4
    inv = N("ShaderNodeMath")
    inv.operation = "MULTIPLY_ADD"
    inv.inputs[1].default_value, inv.inputs[2].default_value = -GRAIN[1], GRAIN[1]
    L(gl, inv.inputs[0])
    L(tc.outputs["Object"], nz.inputs["Vector"])
    L(nz.outputs[0], bump.inputs["Height"])
    L(inv.outputs[0], bump.inputs["Strength"])
    bump.inputs["Distance"].default_value = .012
    L(bump.outputs[0], b.inputs["Normal"])
    if kind == "D":
        b.inputs["Base Color"].default_value = (1, 1, 1, 1)
        b.inputs["Roughness"].default_value = 1
        b.inputs["Specular IOR Level"].default_value = 0
    else:  # the shine alone
        b.inputs["Base Color"].default_value = (0, 0, 0, 1)
        rough = N("ShaderNodeMapRange")
        rough.inputs["To Min"].default_value, rough.inputs["To Max"].default_value = .62, .07
        L(gl, rough.inputs["Value"])
        L(rough.outputs[0], b.inputs["Roughness"])
        spec = N("ShaderNodeMapRange")
        spec.inputs["To Min"].default_value, spec.inputs["To Max"].default_value = .30, .9
        L(gl, spec.inputs["Value"])
        L(spec.outputs[0], b.inputs["Specular IOR Level"])
        b.inputs["Sheen Weight"].default_value = .35
        b.inputs["Sheen Roughness"].default_value = .45
        L(bump.outputs[0], b.inputs["Coat Normal"])
    return m


def _read(path):
    img = bpy.data.images.load(path)
    w, h = img.size
    a = np.empty(w * h * 4, np.float32)
    img.pixels.foreach_get(a)
    bpy.data.images.remove(img)
    return a.reshape(h, w, 4)[::-1].copy()


def _group(o, name, weight, steps=10):
    vg = o.vertex_groups.new(name=name)
    idx = np.nonzero(weight > .02)[0]
    for lo_ in np.linspace(0, 1, steps + 1)[:-1]:  # a few weight steps: quick to set
        sel = idx[(weight[idx] > lo_) & (weight[idx] <= lo_ + 1 / steps)]
        if len(sel):
            vg.add(sel.tolist(), float(lo_ + 1 / steps), "REPLACE")
    return idx


def _fur(o, me, weight, fur, V, short):
    idx = _group(o, "fur", weight, 5)
    ln = weight.copy()
    for c, r in short:  # shorter fur round the eyes and mouth, so the face stays clear
        d = np.linalg.norm(V - np.asarray(c, np.float32), axis=1)
        ln = np.minimum(ln, np.clip((d - r) / .30, .10, 1))
    _group(o, "len", ln)
    o.modifiers.new("fur", "PARTICLE_SYSTEM")
    ps = o.particle_systems[-1]
    st = ps.settings
    st.type = "HAIR"
    st.count = fur.get("count", 9000)
    st.hair_length = fur.get("length", .05)
    st.hair_step = 3
    L = fur.get('length', .05) / 4  # hair length here is four times its starting speed
    st.normal_factor = L * .8
    st.object_align_factor = (0, 0, -L * .6)  # lies down a little, like brushed plush
    st.factor_random = L * .25
    st.length_random = .35
    st.child_type = "INTERPOLATED"
    st.rendered_child_count = fur.get("kids", 14)
    st.child_percent = 2
    st.child_length = 1
    st.roughness_1 = .012
    st.roughness_1_size = .5
    st.roughness_endpoint = .025
    st.clump_factor = .15
    st.root_radius = fur.get("width", .0045)
    st.tip_radius = .0008
    st.radius_scale = 1
    st.use_hair_bspline = True
    st.display_step = 2
    st.render_step = 3
    ps.vertex_group_density = "fur"
    ps.vertex_group_length = "len"
    o.show_instancer_for_render = True
    print('FUR verts', len(idx), 'of', len(weight), flush=True)


def shoot(sc, box, out, at, frm, scale, px=960, ss=2, h=.010, samples=48, shadow=True, bg=None, fur=None, grain=(70, .22), wall=None, xf=None, res=None):
    """xf = (M, t): the finished sculpt turned, squashed and moved as a whole (a move's lean, hop or fall); res = (w, h)."""
    V0, Fc = sc.mesh(*box, h=h)
    V0 = laplace(V0, Fc, 2)
    M, t = (np.eye(3, dtype=np.float32), np.zeros(3, np.float32)) if xf is None else (np.asarray(xf[0], np.float32), np.asarray(xf[1], np.float32))
    Mi = np.linalg.inv(M)
    V = (V0 @ M.T + t).astype(np.float32)
    if np.linalg.det(M) < 0:
        Fc = np.asarray(Fc)[:, ::-1]
    s = _scene(px * ss, samples)
    RW, RH = (px, px) if res is None else res
    s.render.resolution_x, s.render.resolution_y = RW * ss, RH * ss
    me = bpy.data.meshes.new("m")
    me.vertices.add(len(V))
    me.vertices.foreach_set("co", V.ravel())
    Fc = np.asarray(Fc, np.int32)
    me.loops.add(Fc.size)
    me.loops.foreach_set("vertex_index", Fc.ravel())
    me.polygons.add(len(Fc))
    me.polygons.foreach_set("loop_start", np.arange(0, Fc.size, 3, dtype=np.int32))
    me.update()
    me.polygons.foreach_set("use_smooth", [True] * len(me.polygons))
    gloss = sc.colour(V0)[:, 3]
    a = me.color_attributes.new("gloss", "FLOAT_COLOR", "POINT")
    a.data.foreach_set("color", np.repeat(gloss[:, None], 4, 1).astype(np.float32).ravel())
    o = bpy.data.objects.new("m", me)
    s.collection.objects.link(o)
    if fur is not None:
        _fur(o, me, np.clip(1 - gloss / .04, 0, 1), fur, V, [(M @ np.asarray(c_, np.float32) + t, r_) for c_, r_ in getattr(sc, 'short', [])])
    GRAIN[:] = grain
    GRAIN[:] = grain
    mats = {k: _mat(k) for k in "DGP"}
    me.materials.append(mats["D"])
    cam = s.camera
    cam.data.ortho_scale = scale
    cam.location = frm
    cam.rotation_euler = (Vector(at) - Vector(frm)).to_track_quat("-Z", "Y").to_euler()
    floor = None
    if shadow:
        z0 = float(V[:, 2].min()) + .004
        if wall:  # a studio sweep: floor curving up into a back wall, like a photo backdrop
            n = 24
            prof = [(-14, 0)] + [(4 + 3 * np.sin(a * np.pi / 2 / n), 3 - 3 * np.cos(a * np.pi / 2 / n)) for a in range(n + 1)] + [(7, 16)]
            vs = []
            for y, z in prof:
                vs += [(-18, y, z0 + z), (18, y, z0 + z)]
            sm = bpy.data.meshes.new("sweep")
            sm.from_pydata(vs, [], [(2 * i, 2 * i + 1, 2 * i + 3, 2 * i + 2) for i in range(len(prof) - 1)])
            sm.polygons.foreach_set("use_smooth", [True] * len(sm.polygons))
            floor = bpy.data.objects.new("sweep", sm)
            s.collection.objects.link(floor)
            wm = bpy.data.materials.new("wall")
            wm.use_nodes = True
            wb = next(n_ for n_ in wm.node_tree.nodes if n_.type == "BSDF_PRINCIPLED")
            wb.inputs["Base Color"].default_value = (1, 1, 1, 1)
            wb.inputs["Roughness"].default_value = .9
            sm.materials.append(wm)
        else:
            bpy.ops.mesh.primitive_plane_add(size=40, location=(0, 0, z0))
            floor = bpy.context.object
            floor.is_shadow_catcher = True

    def go(kind, n, denoise=True):
        me.materials[0] = mats[kind]
        s.cycles.samples = n
        s.cycles.use_denoising = denoise
        s.render.filepath = f"{TMP}/{kind}.exr"
        bpy.ops.render.render(write_still=True)
        return _read(f"{TMP}/{kind}.exr")
    D = go("D", samples)
    if floor:
        floor.hide_render = True
    s.world.node_tree.nodes["Background"].inputs[1].default_value = .06  # eyes mirror the lights, not a grey sky
    G = go("G", max(samples // 2, 8))
    s.cycles.filter_width = .01
    s.world.node_tree.nodes["Background"].inputs[1].default_value = 0
    P = go("P", 1, False)
    m = P[..., 3] > .5
    Pm = ((P[m][:, :3] - t) @ Mi.T).astype(np.float32)
    pc = sc.colour(Pm)
    paint = pc[:, :3]
    # a fine natural mottle on everything that isn't glossy (fur, felt, crust): never one flat colour
    q = Pm * 95
    mot = np.sin(q[:, 0] * 1.3 + np.sin(q[:, 1] * 1.7) * 2) * np.sin(q[:, 1] * 1.1 + np.sin(q[:, 2] * 1.9) * 2) * np.sin(q[:, 2] * 1.5 + np.sin(q[:, 0]) * 2)
    paint = paint * (1 + (.07 * mot * (1 - np.clip(pc[:, 3] * 2, 0, 1)))[:, None])
    img = np.zeros((RH * ss, RW * ss, 4), np.float32)
    # the ground shadow (D outside the critter), then the critter on top
    if wall:
        from base import hexc as _hx
        img[..., :3] = D[..., :3] * _hx(wall) * EXPO
        img[..., 3] = 1
    elif shadow:
        sh = np.clip(D[..., 3], 0, 1) * .55
        img[..., 3] = sh
        img[..., :3] = np.array([.05, .06, .12], np.float32) * sh[..., None]
    Dm = D[m][:, :3]
    rgb = (paint * (Dm + .10 * np.sqrt(paint) * np.clip(1.2 - Dm, 0, 1)) + G[m][:, :3]) * EXPO
    img[m, :3] = rgb
    img[m, 3] = 1
    img = img.reshape(RH, ss, RW, ss, 4).mean((1, 3))  # premultiplied average
    al = img[..., 3:]
    rgb = np.where(al > 1e-5, img[..., :3] / np.maximum(al, 1e-5), 0)
    rgb = np.clip(rgb, 0, None)
    rgb = rgb / (1 + .12 * rgb)  # a gentle shoulder so whites keep their shape
    srgb = np.where(rgb <= .0031308, rgb * 12.92, 1.055 * np.clip(rgb, 1e-6, None) ** (1 / 2.4) - .055)
    o8 = (np.clip(np.concatenate([srgb, al], 2), 0, 1) * 255 + .5).astype(np.uint8)
    from PIL import Image
    im = Image.fromarray(o8, "RGBA")
    if bg:
        b = Image.new("RGBA", im.size, bg)
        b.alpha_composite(im)
        im = b.convert("RGB")
    im.save(out)
    return im
