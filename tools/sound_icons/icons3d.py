"""Sound board icons in the props' finish (the voice icons' lights, materials and helpers): python icons3d.py OUT [id ...]

One function per sound, named as the sound's id in companion/assets/fun/sounds.json with "-" as "_".
"""
import math, os, sys
from pathlib import Path

# The voice icons' lights, camera, materials and shapes, so the two sets match exactly.
_src = (Path(__file__).resolve().parents[1] / "voice_icons" / "icons3d.py").read_text()
exec(compile(_src[: _src.index("\nALL = {")], "voice_icons/icons3d.py", "exec"))
OUT = sys.argv[1]; WANT = [w.replace("-", "_") for w in sys.argv[2:]]

# True-to-life finish (user 12-29: "accurate to what it is representing", not fuzzy): each thing in its real material,
# with the critters' care (rim light, wood grain, leaf veins, polished metal). Real hair only where the thing really
# has fur (fur=True), groomed like the critters'.
FUR_LEN = float(os.environ.get("FUR_LEN", ".045")); FUR_N = int(os.environ.get("FUR_N", "9000"))
_mat0 = mat


def mat(col, rough=.5, spec=.4, sss=0.0, coat=0.0, metal=0.0, bump=0.0, grain=40, glow=0.0, alpha=1.0, trans=0.0, fur=False):
    # softer shine everywhere (user 12-29): no mirror-sharp surfaces, thinner clear coats
    rough = max(rough, .3 if metal else .38); coat *= .45; spec = min(spec, .4)
    m = _mat0(col, rough, spec, sss, coat, metal, bump, grain, glow, alpha, trans)
    b0 = next(n for n in m.node_tree.nodes if n.type == "BSDF_PRINCIPLED"); b0.inputs["Coat Roughness"].default_value = .25
    m["fur"] = fur
    if fur:
        nt = m.node_tree; N, L = nt.nodes.new, nt.links.new
        b = next(n for n in nt.nodes if n.type == "BSDF_PRINCIPLED"); out = next(n for n in nt.nodes if n.type == "OUTPUT_MATERIAL")
        h = N("ShaderNodeBsdfHairPrincipled"); h.parametrization = "COLOR"
        h.inputs["Color"].default_value = (*lin(col), 1); h.inputs["Roughness"].default_value = .40
        h.inputs["Radial Roughness"].default_value = .55
        d = N("ShaderNodeBsdfDiffuse"); d.inputs["Color"].default_value = (*lin(col), 1)
        mh = N("ShaderNodeMixShader"); mh.inputs[0].default_value = .38; L(d.outputs[0], mh.inputs[1]); L(h.outputs[0], mh.inputs[2])
        info, mix = N("ShaderNodeHairInfo"), N("ShaderNodeMixShader")
        L(info.outputs["Is Strand"], mix.inputs[0]); L(b.outputs[0], mix.inputs[1]); L(mh.outputs[0], mix.inputs[2]); L(mix.outputs[0], out.inputs[0])
    return m


def wood(light, dark, rough=.55, scale=6.0, coat=0.0):
    """Wood with real grain: long distorted bands of two browns, a little bump along them."""
    m = mat(light, rough=rough, coat=coat); nt = m.node_tree; N, L = nt.nodes.new, nt.links.new
    b = next(n for n in nt.nodes if n.type == "BSDF_PRINCIPLED")
    tc, mp, w, r, bu = N("ShaderNodeTexCoord"), N("ShaderNodeMapping"), N("ShaderNodeTexWave"), N("ShaderNodeValToRGB"), N("ShaderNodeBump")
    mp.inputs["Scale"].default_value = (1, 1, .15)
    w.wave_type = "BANDS"; w.inputs["Scale"].default_value = scale; w.inputs["Distortion"].default_value = 6
    w.inputs["Detail"].default_value = 4; w.inputs["Detail Scale"].default_value = 1.5
    r.color_ramp.elements[0].color = (*lin(dark), 1); r.color_ramp.elements[1].color = (*lin(light), 1)
    L(tc.outputs["Object"], mp.inputs["Vector"]); L(mp.outputs[0], w.inputs["Vector"]); L(w.outputs["Color"], r.inputs[0])
    L(r.outputs[0], b.inputs["Base Color"]); bu.inputs["Strength"].default_value = .15; bu.inputs["Distance"].default_value = .01
    L(w.outputs["Fac"], bu.inputs["Height"]); L(bu.outputs[0], b.inputs["Normal"])
    return m


def scales(col, edge, rough=.8):
    """An acorn cap's overlapping scales: cells, darker at their edges, raised in the middle."""
    m = mat(col, rough=rough); nt = m.node_tree; N, L = nt.nodes.new, nt.links.new
    b = next(n for n in nt.nodes if n.type == "BSDF_PRINCIPLED")
    tc, v, r, bu = N("ShaderNodeTexCoord"), N("ShaderNodeTexVoronoi"), N("ShaderNodeValToRGB"), N("ShaderNodeBump")
    v.feature = "DISTANCE_TO_EDGE"; v.inputs["Scale"].default_value = 14
    r.color_ramp.elements[0].color = (*lin(edge), 1); r.color_ramp.elements[1].color = (*lin(col), 1); r.color_ramp.elements[1].position = .12
    L(tc.outputs["Object"], v.inputs["Vector"]); L(v.outputs["Distance"], r.inputs[0]); L(r.outputs[0], b.inputs["Base Color"])
    bu.inputs["Strength"].default_value = .6; bu.inputs["Distance"].default_value = .03
    L(v.outputs["Distance"], bu.inputs["Height"]); L(bu.outputs[0], b.inputs["Normal"])
    return m


CACHE = Path(os.environ.get("PH_CACHE", "/tmp/polyhaven"))
HDRI = os.environ.get("HDRI", "studio_small_09")


def _get(url):
    import urllib.request
    return urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "sprigcast-icons"})).read()


def _fetch(url, to):
    to.parent.mkdir(parents=True, exist_ok=True)
    if not to.exists():
        to.write_bytes(_get(url))
    return to


def scan(asset, at=(0, 0, 0), size=1.9, rot=(0, 0, 0), pick=None, hue=0.0, bright=1.0):
    """A CC0 scanned model from Poly Haven (polyhaven.com/a/<asset>), fetched once, placed and sized to fill size
    units. pick keeps only the mesh objects whose names contain it. Credits go in CREDITS.md."""
    import json, urllib.request
    info = json.loads(_get(f"https://api.polyhaven.com/files/{asset}"))["gltf"]["1k"]["gltf"]
    root = CACHE / asset; main = _fetch(info["url"], root / f"{asset}.gltf")
    for rel, f in info["include"].items(): _fetch(f["url"], root / rel)
    before = set(bpy.context.scene.objects)
    bpy.ops.import_scene.gltf(filepath=str(main))
    new = [o for o in bpy.context.scene.objects if o not in before]
    if pick:
        for o in new:
            if o.type == "MESH" and pick not in o.name: bpy.data.objects.remove(o)
        new = [o for o in bpy.context.scene.objects if o not in before]
    meshes = [o for o in new if o.type == "MESH"]
    for m in {m for o in meshes for m in o.data.materials if m and m.use_nodes}:  # scans shine softer too
        b = next((n for n in m.node_tree.nodes if n.type == "BSDF_PRINCIPLED"), None)
        if b and not b.inputs["Roughness"].links: b.inputs["Roughness"].default_value = max(b.inputs["Roughness"].default_value, .4)
        elif b:
            mr = m.node_tree.nodes.new("ShaderNodeMath"); mr.operation = "MAXIMUM"; mr.inputs[1].default_value = .4
            src = b.inputs["Roughness"].links[0].from_socket; m.node_tree.links.new(src, mr.inputs[0]); m.node_tree.links.new(mr.outputs[0], b.inputs["Roughness"])
        if b: b.inputs["Specular IOR Level"].default_value = min(b.inputs["Specular IOR Level"].default_value, .4)
    if hue or bright != 1.0:  # a scan's paint nudged toward the thing's usual colour (an amber duck made yellow)
        for m in {m for o in meshes for m in o.data.materials if m and m.use_nodes}:
            nt = m.node_tree; b = next((n for n in nt.nodes if n.type == "BSDF_PRINCIPLED"), None)
            if not b or not b.inputs["Base Color"].links: continue
            src = b.inputs["Base Color"].links[0].from_socket; hs = nt.nodes.new("ShaderNodeHueSaturation")
            hs.inputs["Hue"].default_value = .5 + hue; hs.inputs["Value"].default_value = bright; hs.inputs["Saturation"].default_value = 1.2
            nt.links.new(src, hs.inputs["Color"]); nt.links.new(hs.outputs[0], b.inputs["Base Color"])
    bpy.context.view_layer.update()
    from mathutils import Vector as V, Euler
    pts = [o.matrix_world @ V(c) for o in meshes for c in o.bound_box]
    lo = V((min(p.x for p in pts), min(p.y for p in pts), min(p.z for p in pts))); hi = V((max(p.x for p in pts), max(p.y for p in pts), max(p.z for p in pts)))
    k = size / max(hi - lo); mid = (lo + hi) / 2
    holder = bpy.data.objects.new("scan", None); bpy.context.scene.collection.objects.link(holder)
    for o in new:
        if o.parent is None: o.parent = holder; o.matrix_parent_inverse.identity()
    holder.scale = (k, k, k); holder.rotation_euler = rot
    bpy.context.view_layer.update()
    holder.location = V(at) - (Euler(rot).to_matrix() @ (mid * k))
    return meshes


_reset0 = reset


def reset(scale=2.3, front=False):
    s = _reset0(scale, front)
    # real reflections: a CC0 studio HDRI (Poly Haven) lights and mirrors in every surface; the set's own lights
    # stay, softer, for shape
    hdr = _fetch(f"https://dl.polyhaven.org/file/ph-assets/HDRIs/hdr/1k/{HDRI}_1k.hdr", CACHE / f"{HDRI}_1k.hdr")
    nt = s.world.node_tree; env = nt.nodes.new("ShaderNodeTexEnvironment"); env.image = bpy.data.images.load(str(hdr))
    bg = nt.nodes["Background"]; nt.links.new(env.outputs[0], bg.inputs[0]); bg.inputs[1].default_value = float(os.environ.get("ENV", ".6"))
    # what shiny parts mirror of the studio is dimmer than the light it gives (user 12-29: reflections "to intense")
    lp, mx, bg2 = nt.nodes.new("ShaderNodeLightPath"), nt.nodes.new("ShaderNodeMixShader"), nt.nodes.new("ShaderNodeBackground")
    nt.links.new(env.outputs[0], bg2.inputs[0]); bg2.inputs[1].default_value = bg.inputs[1].default_value * float(os.environ.get("MIRROR", ".35"))
    wout = nt.nodes["World Output"]; nt.links.new(lp.outputs["Is Glossy Ray"], mx.inputs[0])
    nt.links.new(bg.outputs[0], mx.inputs[1]); nt.links.new(bg2.outputs[0], mx.inputs[2]); nt.links.new(mx.outputs[0], wout.inputs[0])
    for ob in s.objects:  # toned down (user 12-29: "tone down on the lighting")
        if ob.type == "LIGHT": ob.data.energy *= float(os.environ.get("LAMPS", ".35"))
    # a real lens (about 85 mm) from a little further back, not a flat drawing camera
    cam = s.camera; cam.data.type = "PERSP"; cam.data.lens = 85; cam.data.sensor_width = 36
    d = scale / 2 / math.tan(math.atan(18 / 85)) * 1.0
    from mathutils import Vector as _V0
    cam.location = (_V0(cam.location).normalized() * d)
    cam.rotation_euler = (-cam.location).to_track_quat("-Z", "Y").to_euler()
    s.view_settings.view_transform = os.environ.get("VIEW", "Standard"); s.view_settings.look = os.environ.get("LOOK", "None")
    # the critters' warm rim light from behind, so edges read on the dark panel
    l = bpy.data.lights.new("rim", "AREA"); l.size = 2.5; l.energy = 120; l.color = (1, .86, .7)
    ob = bpy.data.objects.new("rim", l); s.collection.objects.link(ob); ob.location = (-1.5, 3.4, 2.6)
    from mathutils import Vector as _V
    ob.rotation_euler = (-_V(ob.location)).to_track_quat("-Z", "Y").to_euler()
    try:
        s.cycles.denoiser = "OPENIMAGEDENOISE"; s.cycles.denoising_input_passes = "RGB_ALBEDO_NORMAL"
    except Exception: pass
    return s


def _groom():
    """Short soft hair on every soft part, as many strands as its size calls for."""
    objs = [o for o in bpy.context.scene.objects if o.type == "MESH" and not o.hide_render and o.data.materials
            and any(m and m.get("fur") for m in o.data.materials)]
    if not objs: return
    dg = bpy.context.evaluated_depsgraph_get()
    area = {}
    for o in objs:
        me = o.evaluated_get(dg).to_mesh(); s = o.matrix_world.to_scale()
        area[o] = sum(p.area for p in me.polygons) * abs(s.x * s.y * s.z) ** (2 / 3); o.evaluated_get(dg).to_mesh_clear()
    tot = sum(area.values()) or 1
    import bmesh
    for o in objs:  # hair grows along the normals, so they must all face out
        bm = bmesh.new(); bm.from_mesh(o.data); bmesh.ops.recalc_face_normals(bm, faces=bm.faces); bm.to_mesh(o.data); bm.free()
        if not any(m.type == "SUBSURF" for m in o.modifiers):  # big flat faces (a can's ends) get even hair too
            sd = o.modifiers.new("even", "SUBSURF"); sd.subdivision_type = "SIMPLE"; sd.levels = sd.render_levels = 3
        ps = o.modifiers.new("fur", "PARTICLE_SYSTEM").particle_system.settings
        ps.use_modifier_stack = True
        ps.type = "HAIR"; ps.count = max(200, int(FUR_N * area[o] / tot)); ps.hair_length = FUR_LEN
        ps.use_advanced_hair = True; ps.use_rotations = True; ps.rotation_mode = "NOR"
        ps.child_type = "INTERPOLATED"; ps.rendered_child_count = 12
        ps.roughness_1 = .012; ps.roughness_2 = .02; ps.roughness_endpoint = .01; ps.length_random = .45
        ps.clump_factor = .15; ps.root_radius = .004; ps.tip_radius = .0006; ps.radius_scale = 1.0
        ps.material_slot = o.data.materials[0].name
        ps.render_step = 3
        if os.environ.get("FUR_LOG"): print("fur", o.name, ps.count, round(area[o], 3))


_render0 = render


def render(name):
    _groom()
    _render0(name)


def _hbar(at, length, r, m, bevel=.02): return cyl(at, r, length, m, rot=rad(0, 90, 0), bevel=bevel)


def _harrow(at, left, m, size=1.0):
    d = -1 if left else 1
    _hbar((at[0] - d * .14 * size, at[1], at[2]), .42 * size, .08 * size, m)
    cone((at[0] + d * .2 * size, at[1], at[2]), .22 * size, .34 * size, m, rot=rad(0, d * 90, 0), bevel=.03)


def _waves(at, m, side=1, n=2, R=.3):
    for i in range(n):
        a0 = -38 if side > 0 else 180 - 38
        arc(at, R + i * .22, .045, a0, a0 + 76, m)


def _headphones(lit):
    band = mat("#2c3340", rough=.4, coat=.4); pad = mat("#3b4352", rough=.85, bump=.4, grain=200)
    glow = mat("#3ec9b0", rough=.3, glow=1.2); cupm = mat("#e9edf2", rough=.3, coat=.5)
    arc((0, .05, -.15), .78, .08, 10, 170, band)
    for sx in (-1, 1):
        on = lit == "both" or (lit == "left" and sx < 0) or (lit == "right" and sx > 0)
        ball((sx * .78, 0, -.38), (.24, .3, .38), cupm)
        ball((sx * .78, -.2, -.38), (.17, .12, .28), glow if on else pad)
    return glow


# Funny -------------------------------------------------------------------------------------------------------------

def air_horn():  # a real air horn: aluminium can with a printed sleeve, black valve, red plastic trumpet
    reset(2.7)
    alu = mat("#c9ced4", rough=.28, metal=1, bump=.15, grain=400); sleeve = mat("#d8322a", rough=.35, coat=.8)
    band = mat("#f3efe6", rough=.4, coat=.5); valve = mat("#1d1f24", rough=.4, coat=.3); horn = mat("#e23a2c", rough=.3, spec=.5, coat=.6)
    cyl((-.35, 0, -.4), .34, .9, sleeve, bevel=.02); cyl((-.35, 0, -.42), .345, .2, band, bevel=.01)
    lathe([(.34, .05), (.3, .14), (.16, .22), (.12, .26)], alu, at=(-.35, 0, 0)); lathe([(.34, -.86), (.32, -.9), (.0, -.9)], alu, at=(-.35, 0, 0))
    cyl((-.35, 0, .33), .12, .16, valve, bevel=.02); box((-.35, 0, .45), (.22, .2, .1), valve, bevel=.03)
    lathe([(.07, 0), (.08, .3), (.13, .58), (.3, .86), (.36, .92), (.35, .95)], horn, at=(-.26, 0, .44), rot=rad(0, 62, 0))
    render("air-horn")


def sad_trombone():
    reset(2.8)
    brass = mat("#d9a441", rough=.22, metal=1, bump=.2, grain=60); dark = mat("#5a3d14", rough=.5)
    lathe([(.06, 0), (.08, .25), (.16, .5), (.34, .72), (.5, .8)], brass, at=(.35, 0, .2), rot=rad(0, 90, 0))
    for z in (.2, -.22):
        _hbar((-.25, 0, z), 1.2, .045, brass)
    arc((-.85, 0, -.01), .21, .045, 90, 270, brass)
    cyl((.2, 0, -.01), .05, .44, brass)
    ball((1.14, -.02, .2), (.04, .3, .3), dark)
    for i in range(3):
        ball((-.45 + i * .34, -.25, -.68 - i * .06), (.07, .05, .1), mat("#7aa7e0", rough=.2, coat=.6, sss=.3))
    render("sad-trombone")


def ba_dum_tss():  # a snare with chrome hoops and lugs, a brass cymbal on its stand, a wooden stick
    reset(2.8)
    shell = mat("#b8282c", rough=.2, coat=1.0, metal=.2); head = mat("#efeae0", rough=.65, bump=.2, grain=300); chrome = mat("#e2e6ea", rough=.08, metal=1)
    brass = mat("#d8a548", rough=.22, metal=1, bump=.3, grain=300); stick = wood("#e2b47a", "#c48c52", rough=.45, scale=14)
    cyl((-.2, 0, -.55), .6, .5, shell, bevel=.01); cyl((-.2, 0, -.29), .625, .05, chrome); cyl((-.2, 0, -.81), .625, .05, chrome)
    cyl((-.2, 0, -.27), .6, .02, head)
    for i in range(6):
        a = i / 6 * math.tau + .3; x, y = -.2 + math.cos(a) * .61, math.sin(a) * .61
        if y < .2: box((x, y, -.55), (.07, .07, .2), chrome, bevel=.02)
    cyl((.62, 0, .2), .03, 1.1, chrome, rot=rad(0, -6, 0))
    lathe([(.0, .05), (.07, .05), (.1, .03), (.56, -.01), (.57, -.02)], brass, at=(.66, 0, .76), rot=rad(-12, 10, 0))
    cyl((-.4, -.2, .2), .03, 1.0, stick, rot=rad(10, -55, 0)); ball((.02, -.21, -.1), (.05, .05, .07), stick, rot=rad(10, -55, 0))
    render("ba-dum-tss")


def boing():
    reset(2.6)
    steel = mat("#cfd6de", rough=.2, metal=1); red = mat("#e8452f", rough=.25, coat=.7); base = mat("#3b4352", rough=.6)
    for i in range(7):
        torus((0, 0, -.7 + i * .17), .34, .045, steel)
    cyl((0, 0, -.86), .48, .12, base, bevel=.04)
    ball((0, 0, .72), .36, red); ball((-.12, -.27, .86), (.07, .04, .07), WHITE())
    render("boing")


def slide_whistle():
    reset(2.7)
    tube = mat("#3b8de0", rough=.25, coat=.6); steel = mat("#d5dae0", rough=.2, metal=1); tip = mat("#f6c23a", rough=.3, coat=.5)
    tilt = rad(0, -60, 0)
    cyl((-.1, 0, .2), .2, 1.2, tube, rot=tilt, bevel=.04)
    box((-.69, 0, .54), (.34, .3, .26), tip, bevel=.07, rot=rad(0, 30, 0))
    cyl((.72, 0, -.275), .045, .7, steel, rot=tilt)
    torus((1.05, 0, -.465), .13, .04, steel, rot=rad(90, 0, 0))
    _waves((-.85, -.2, .85), mat("#f3efe6", rough=.4), side=-1, n=2, R=.12)
    render("slide-whistle")


def crickets():
    reset(2.6)
    body = mat("#5fae4a", rough=.45, sss=.3, coat=.3); dark = mat("#2f5a26", rough=.5); moon = mat("#f3e6a8", rough=.6, glow=.6)
    ball((.55, .4, .55), .3, moon)
    ball((-.1, 0, -.35), (.62, .28, .26), body, rot=rad(0, -8, 0)); ball((-.75, -.02, -.25), (.22, .22, .22), body)
    ball((-.84, -.18, -.18), .06, INK())
    for sx in (-1, 1):
        cyl((-.95, sx * .08, .2), .015, .9, dark, rot=rad(sx * 10, -30, 0))
    for x in (-.4, 0, .3):
        cyl((x, -.18, -.66), .03, .42, dark, rot=rad(0, 30, 0))
    ball((.15, -.16, -.12), (.45, .05, .14), dark, rot=rad(0, -10, 0))
    render("crickets")


def bass_boom():
    reset(2.8)
    shell = mat("#6c3fc4", rough=.3, coat=.6); head = mat("#f4f0e8", rough=.7, bump=.3, grain=200); rim = mat("#d5dae0", rough=.2, metal=1)
    glow = mat("#b78cff", rough=.3, glow=1.0)
    cyl((0, 0, 0), .7, .55, shell, rot=rad(90, 0, 0), bevel=.03)
    cyl((0, -.28, 0), .66, .02, head, rot=rad(90, 0, 0)); torus((0, -.28, 0), .68, .05, rim, rot=rad(90, 0, 0))
    ball((0, -.32, 0), (.24, .02, .24), mat("#2b2f38", rough=.5))
    for i, R in enumerate((.9, 1.1)):
        torus((0, -.1, 0), R, .03 - i * .008, glow, rot=rad(90, 0, 0))
    render("bass-boom")


def pipe_clang():  # a real cast-iron pipe elbow with flanges and bolts, ringing
    reset(2.7)
    iron = mat("#6f767c", rough=.42, metal=1, bump=.5, grain=60); bolt = mat("#9aa1a6", rough=.3, metal=1)
    spark = mat("#ffd35a", rough=.3, glow=2.0)
    from mathutils import Vector as V
    R = .2
    cyl((-.4, 0, -.35), R, .9, iron, rot=rad(0, 90, 0), bevel=.01)
    arc((.05, 0, .0), .35, R, 270, 360, iron, n=32, seg=32)
    cyl((.4, 0, .45), R, .9, iron, bevel=.01)
    for (c, r) in (((-.85, 0, -.35), rad(0, 90, 0)), ((.4, 0, .9), (0, 0, 0))):
        cyl(c, R * 1.6, .08, iron, rot=r, bevel=.01)
        for i in range(6):
            a = i / 6 * math.tau
            off = V((0, math.cos(a) * R * 1.3, math.sin(a) * R * 1.3)) if r != (0, 0, 0) else V((math.cos(a) * R * 1.3, math.sin(a) * R * 1.3, 0))
            cyl(tuple(V(c) + off), .03, .12, bolt, rot=r, bevel=.005)
    star((-.35, -.35, .5), .28, spark, depth=.04, points=8, inner=.35)
    render("pipe-clang")


# Hype, Magic, Cute, Chill ------------------------------------------------------------------------------------------

def drumroll_ta_da():
    reset(2.7)
    gold = mat("#f2b632", rough=.25, coat=.6, metal=.3); wood = mat("#d7a56b", rough=.5, bump=.3, grain=60)
    star((0, -.1, .1), .78, gold, depth=.16)
    for sx in (-1, 1):
        cyl((sx * .3, -.35, -.35), .04, 1.2, wood, rot=rad(0, sx * 40, 0)); ball((sx * -.08, -.35, .1), .065, wood)
    for x, z, c in ((-.85, .7, "#e8452f"), (.85, .65, "#3b8de0"), (.7, -.8, "#3fc97a"), (-.75, -.7, "#e85aa0")):
        box((x, -.3, z), (.12, .04, .2), mat(c, rough=.4, coat=.4), bevel=.02, rot=rad(0, x * 40, 0))
    render("drumroll-ta-da")


def sparkle():
    reset(2.6)
    for (x, z, R, c) in ((-.15, -.1, .72, "#b78cff"), (.62, .6, .32, "#f6c23a"), (.6, -.6, .22, "#7fd8f0")):
        star((x, 0, z), R, mat(c, rough=.15, coat=.8, glow=.3), depth=.12 * R / .5, points=4, inner=.3)
    render("sparkle")


def critter_squeak():  # Poly Haven's scanned rubber duck (CC0)
    reset(2.5)
    scan("rubber_duck_toy", at=(0, 0, -.05), size=1.55, rot=rad(0, 0, -35), hue=.045, bright=1.1)
    render("critter-squeak")


def sloth_yawn():
    reset(2.75)
    fur = mat("#8a6a4c", rough=.9, spec=.1, sss=.2, bump=1.0, grain=160, fur=True); face = mat("#ead9bd", rough=.85, sss=.3, bump=.5, grain=160, fur=True)
    mask = mat("#5a3f2b", rough=.9, bump=.8, grain=160, fur=True); dark = mat("#17120e", rough=.2, coat=.8); mouth = mat("#5a1f24", rough=.5)
    tongue = mat("#e77a86", rough=.4, sss=.3)
    ball((0, 0, 0), (1.0, .85, .9), fur); ball((0, -.42, -.03), (.78, .55, .68), face)
    for sx in (-1, 1):
        ball((sx * .36, -.84, .14), (.26, .1, .13), mask, rot=(0, math.radians(sx * 28), 0))
        arc((sx * .31, -.96, .17), .08, .018, 200, 340, dark)
    ball((0, -.97, -.02), (.13, .08, .08), mat("#3a2a20", rough=.35, coat=.5))
    ball((0, -.9, -.36), (.2, .06, .22), mouth); ball((0, -.93, -.5), (.12, .04, .07), tongue)
    for i, z in enumerate((.75, .95)):
        ball((.85 + i * .15, -.4, z), (.07 + i * .03,) * 3, mat("#c9d8f0", rough=.3, coat=.4))
    render("sloth-yawn")


def leaf_rustle():  # three real leaves with midribs and veins, light through them
    reset(2.6)
    for (x, z, s0, a, c) in ((-.3, -.1, 1.0, 25, "#4caf6a"), (.35, .2, .85, -35, "#79c24a"), (.1, -.55, .7, 70, "#d9a441")):
        leaf = mat(c, rough=.4, sss=.35, coat=.25, bump=.15, grain=80); vein = mat("#e6efc0" if c != "#d9a441" else "#f2dca0", rough=.5, sss=.3)
        ball((x, 0, z), (.5 * s0, .045, .22 * s0), leaf, rot=rad(0, a, 0))
        from mathutils import Euler, Vector as V
        M = Euler(rad(0, a, 0)).to_matrix()
        cyl(tuple(V((x, -.05, z)) + M @ V((-.05 * s0, 0, 0))), .012, .95 * s0, vein, rot=rad(0, 90 + a, 0))
        for k in (-.25, 0, .25):
            for sz in (-1, 1):
                p = V((x, -.05, z)) + M @ V((k * s0 + .06 * s0, 0, sz * .07 * s0))
                cyl(tuple(p), .006, .2 * s0, vein, rot=rad(0, 90 + a + sz * 40, 0))
        cyl(tuple(V((x, -.02, z)) + M @ V((-.58 * s0, 0, 0))), .02, .2 * s0, mat("#6b4a2a", rough=.6), rot=rad(0, 90 + a, 0))
    render("leaf-rustle")


def acorn_bonk():  # a real acorn: polished nut with its little point, a scaly cap and stem, seeing stars
    reset(2.7)
    nut = mat("#b87a3e", rough=.25, coat=.6, bump=.1, grain=30); cap = scales("#7a5232", "#3e2816"); gold = mat("#f6c23a", rough=.3, glow=.6)
    R = rad(0, 18, 0)
    lathe([(0, -.95), (.08, -.88), (.36, -.65), (.5, -.35), (.52, -.05), (.5, .1)], nut, at=(0, 0, .0), rot=R)
    lathe([(.47, .02), (.58, .08), (.6, .22), (.52, .36), (.3, .45), (0, .48)], cap, at=(0, 0, .0), rot=R)
    cyl((.17, 0, .55), .05, .22, wood("#6b4a2a", "#4a3020", scale=10), rot=rad(0, 25, 0))
    for (x, z) in ((-.75, .65), (.7, .7), (.85, .2)):
        star((x, -.1, z), .14, gold, depth=.04)
    render("acorn-bonk")


# Scary -------------------------------------------------------------------------------------------------------------

def jump_scare():  # a jack-in-the-box
    reset(2.8)
    boxm = mat("#7b3fc4", rough=.35, coat=.5); trim = mat("#f6c23a", rough=.3, coat=.5); steel = mat("#cfd6de", rough=.2, metal=1)
    face = mat("#f4f0e8", rough=.4, sss=.3); nose = mat("#e8452f", rough=.25, coat=.6)
    box((0, 0, -.65), (1.0, .9, .7), boxm, bevel=.05); box((0, 0, -.28), (1.06, .96, .06), trim, bevel=.02)
    for i in range(4): torus((0, 0, -.18 + i * .14), .2, .04, steel)
    ball((0, 0, .55), .38, face); ball((0, -.36, .55), .09, nose)
    for sx in (-1, 1):
        ball((sx * .15, -.32, .68), (.06, .03, .08), INK())
        cone((sx * .35, 0, .9), .14, .4, mat("#3fc97a" if sx < 0 else "#3b8de0", rough=.4), rot=rad(0, sx * 40, 0))
    ball((0, -.33, .4), (.14, .03, .06), INK())
    render("jump-scare")


def scream():
    reset(2.6)
    skin = mat("#e9e2c8", rough=.5, sss=.4); dark = mat("#1b1418", rough=.4); hand = mat("#e2d8bc", rough=.5, sss=.4)
    ball((0, 0, 0), (.62, .6, .86), skin)
    for sx in (-1, 1):
        ball((sx * .22, -.53, .25), (.11, .05, .16), dark)
        ball((sx * .72, -.2, -.1), (.2, .2, .42), hand, rot=rad(0, sx * -10, 0))
    ball((0, -.55, -.35), (.17, .05, .3), dark)
    render("scream")


def monster_roar():
    reset(2.7)
    skin = mat("#5fae4a", rough=.6, bump=.6, grain=80, sss=.2); mouth = mat("#4a1820", rough=.5); tooth = mat("#f4f0e8", rough=.2, coat=.85)
    horn = mat("#f0e2c0", rough=.25, coat=.85)
    ball((0, 0, 0), (.85, .7, .8), skin)
    ball((0, -.52, -.25), (.5, .2, .34), mouth)
    for i, x in enumerate((-.3, -.1, .1, .3)):
        cone((x, -.66, .02), .07, .18, tooth, rot=rad(180, 0, 0)); cone((x * .9, -.66, -.52), .06, .15, tooth)
    for sx in (-1, 1):
        cone((sx * .55, 0, .78), .15, .45, horn, rot=rad(0, sx * 30, 0))
        ball((sx * .3, -.56, .35), (.13, .05, .13), mat("#f6d23a", rough=.2, glow=.8)); ball((sx * .3, -.6, .35), (.04, .03, .1), INK())
    render("monster-roar")


def whisper():  # soft lips and a quiet wave
    reset(2.5)
    lip = mat("#d9536f", rough=.3, coat=.5, sss=.3); soft = mat("#c9b8f2", rough=.4, sss=.3)
    ball((-.2, 0, .1), (.5, .2, .16), lip, rot=rad(0, -6, 0)); ball((-.2, 0, -.16), (.46, .2, .17), lip)
    ball((-.2, -.17, -.03), (.4, .02, .025), mat("#7a2436", rough=.4))
    _waves((.35, -.1, 0), soft, n=3, R=.22)
    render("whisper")


def ghost_wail():
    ghost()
    os.replace(f"{OUT}/ghost.png", f"{OUT}/ghost-wail.png")


def creaky_door():  # an old plank door, iron straps, a brass knob, ajar onto a dark room
    reset(2.8)
    frame = wood("#5b3b26", "#3a2416", rough=.7, scale=5); dark = mat("#0b0910", rough=1.0); glow = mat("#9be08a", glow=1.2)
    iron = mat("#2f3238", rough=.55, metal=.9, bump=.5, grain=90); knob = mat("#c9a04a", rough=.2, metal=1)
    box((0, .1, 0), (1.3, .2, 1.9), frame, bevel=.03); box((0, .02, 0), (1.06, .1, 1.7), dark, bevel=.0)
    R = rad(0, 0, -32)
    from mathutils import Euler, Vector as V
    M = Euler(R).to_matrix()
    def at(x, y, z): return tuple(V((-.18, -.3, 0)) + M @ V((x, y, z)))
    for i, c in enumerate(("#8a5a3a", "#7d5034", "#94623e")):
        box(at(-.3 + i * .3, 0, 0), (.29, .1, 1.66), wood(c, "#5a3822", rough=.65, scale=7), bevel=.015, rot=R)
    for z in (-.55, .55): box(at(-.1, -.06, z), (.75, .03, .09), iron, bevel=.01, rot=R)
    ball(at(.33, -.08, 0), .06, knob)
    for sx in (-1, 1): ball((.38 + sx * .08, -.05, .25), (.035, .02, .02), glow)
    render("creaky-door")


def thunder():
    reset(2.7)
    cloud = mat("#7b8494", rough=.8, sss=.3, bump=.3, grain=40); bolt = mat("#ffd35a", rough=.3, glow=1.5)
    for (x, z, r) in ((-.45, .35, .38), (0, .5, .48), (.45, .35, .38), (0, .25, .4)):
        ball((x, 0, z), r, cloud)
    vs = [(-.1, .5), (.25, .5), (.05, .05), (.3, .05), (-.15, -.85), (0, -.25), (-.25, -.25)]
    import bmesh
    me = bpy.data.meshes.new("b"); bm = bmesh.new()
    top = [bm.verts.new((x, -.35, z)) for x, z in vs]; bot = [bm.verts.new((x, -.2, z)) for x, z in vs]
    bm.faces.new(top); bm.faces.new(list(reversed(bot)))
    for i in range(len(vs)):
        j = (i + 1) % len(vs); bm.faces.new([top[i], top[j], bot[j], bot[i]])
    bm.to_mesh(me); o = bpy.data.objects.new("b", me); bpy.context.scene.collection.objects.link(o)
    o.location = (0, 0, -.1); done(o, bolt, 0, bevel=.02)
    render("thunder")


def heartbeat():
    reset(2.5)
    red = mat("#e2334a", rough=.4, coat=.3, sss=.3); line = mat("#ffe3e8", rough=.3, glow=1.2)
    for sx in (-1, 1):
        ball((sx * .25, 0, .02), (.36, .34, .6), red, rot=rad(0, sx * 40, 0))
    ball((-.42, -.3, .42), (.09, .04, .06), WHITE())
    pts = [(-.95, 0), (-.35, 0), (-.22, .28), (-.05, -.32), (.12, .18), (.25, 0), (.95, 0)]
    for (x0, z0), (x1, z1) in zip(pts, pts[1:]):
        L = math.hypot(x1 - x0, z1 - z0); a = math.degrees(math.atan2(z1 - z0, x1 - x0))
        cyl(((x0 + x1) / 2, -.45, (z0 + z1) / 2 + .02), .03, L + .03, line, rot=rad(0, 90 - a, 0), bevel=.0)
    render("heartbeat")


# Headphones --------------------------------------------------------------------------------------------------------

def knock_left():
    reset(2.7); g = _headphones("left"); _harrow((-.05, -.3, -.4), True, g, size=.8); render("knock-left")


def knock_right():
    reset(2.7); g = _headphones("right"); _harrow((.05, -.3, -.4), False, g, size=.8); render("knock-right")


def knock_around():
    reset(2.7); g = _headphones("both")
    arc((0, -.35, -.4), .32, .045, 30, 330, g); cone((.28, -.35, -.24), .1, .16, g, rot=rad(0, -60, 0))
    render("knock-around")


def footsteps():  # two sneakers mid-step
    reset(2.7)
    sole = mat("#e9edf2", rough=.5, coat=.3); top = mat("#3ec9b0", rough=.4, coat=.4); lace = mat("#f3efe6", rough=.6)
    for (x, z, a) in ((-.38, -.45, 0), (.38, .3, -14)):
        box((x, 0, z - .16), (.9, .38, .14), sole, bevel=.06, rot=rad(0, a, 0))
        ball((x - .12, 0, z + .06), (.34, .2, .26), top, rot=rad(0, a, 0)); ball((x + .22, 0, z - .06), (.24, .19, .14), top, rot=rad(0, a, 0))
        for i in range(3): cyl((x - .02 + i * .09, -.18, z + .1 - i * .05), .018, .14, lace, rot=rad(90, 0, 0))
    render("footsteps")


def fly_buzz():
    reset(2.6)
    body = mat("#2b2f38", rough=.35, coat=.5, bump=.3, grain=120); eye = mat("#c2332f", rough=.2, coat=.7)
    wing = mat("#dfe9f2", rough=.1, alpha=.35, trans=.6)
    ball((0, 0, -.2), (.3, .3, .46), body); ball((0, -.05, .32), .26, body)
    for sx in (-1, 1):
        ball((sx * .17, -.18, .4), (.13, .1, .15), eye)
        ball((sx * .52, .1, .1), (.42, .03, .2), wing, rot=rad(0, sx * -25, 0))
        for z in (-.1, -.35): cyl((sx * .4, -.05, z), .02, .4, body, rot=rad(0, sx * 70, 0))
    _waves((.8, -.2, .6), mat("#f3efe6", rough=.4), n=2, R=.12)
    render("fly-buzz")


SOUNDS = [k for k, v in list(globals().items()) if callable(v) and getattr(v, "__module__", "") == "__main__"
          and k in {"air_horn", "sad_trombone", "ba_dum_tss", "boing", "slide_whistle", "crickets", "bass_boom", "pipe_clang",
                    "drumroll_ta_da", "sparkle", "critter_squeak", "sloth_yawn", "leaf_rustle", "acorn_bonk", "jump_scare",
                    "scream", "monster_roar", "whisper", "ghost_wail", "creaky_door", "thunder", "heartbeat", "knock_left",
                    "knock_right", "knock_around", "footsteps", "fly_buzz"}]
for name in (WANT or SOUNDS):
    globals()[name]()
