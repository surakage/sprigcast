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
    rough = rough if trans else max(rough, .3 if metal else .38); coat *= .45; spec = spec if trans else min(spec, .4)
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
            if o.type == "MESH" and not (pick(o.name) if callable(pick) else pick in o.name): bpy.data.objects.remove(o)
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


def tube(points, r, m, taper=1.0, radii=None):
    """A smooth tube through points (wires, antennae, legs, tubing)."""
    cu = bpy.data.curves.new("t", "CURVE"); cu.dimensions = "3D"; cu.bevel_depth = r; cu.bevel_resolution = 6
    cu.use_fill_caps = True; sp = cu.splines.new("NURBS"); sp.points.add(len(points) - 1)
    for p_, c in zip(sp.points, points): p_.co = (*c, 1)
    sp.use_endpoint_u = True; sp.order_u = min(4, len(points))
    if taper != 1.0:
        for i, p_ in enumerate(sp.points): p_.radius = 1 + (taper - 1) * i / max(1, len(points) - 1)
    if radii:
        for p_, k in zip(sp.points, radii): p_.radius = k
    o = bpy.data.objects.new("t", cu); bpy.context.scene.collection.objects.link(o); o.data.materials.append(m)
    return o


def helix(at, R, r, turns, height, m, R2=None, n=24):
    pts = []
    for i in range(int(turns * n) + 1):
        t = i / n; a = t * math.tau; k = i / (turns * n); rr = R + ((R2 if R2 is not None else R) - R) * k
        pts.append((at[0] + math.cos(a) * rr, at[1] + math.sin(a) * rr, at[2] + k * height))
    return tube(pts, r, m)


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
    """Real over-ear headphones: padded band, metal sliders and yokes, cups with leather cushions."""
    shell = mat("#24272d", rough=.4, coat=.6); leather = mat("#2d2f34", rough=.55, bump=.25, grain=260)
    metal_ = mat("#b8bec5", rough=.3, metal=1); glow = mat("#3ec9b0", glow=1.4)
    arc((0, .05, -.05), .72, .06, 12, 168, shell, n=48, seg=20)
    arc((0, .05, -.05), .66, .045, 30, 150, leather, n=40, seg=16)
    for sx in (-1, 1):
        on = lit == "both" or (lit == "left" and sx < 0) or (lit == "right" and sx > 0)
        tube([(sx * .7, .05, .1), (sx * .76, .05, -.15)], .02, metal_)
        arc((sx * .76, .05, -.42), .28, .02, 70 if sx > 0 else 110, 120 if sx > 0 else 60, metal_)
        cyl((sx * .76, 0, -.45), .26, .2, shell, rot=rad(0, 90, 0), bevel=.04)
        torus((sx * .64, 0, -.45), .2, .07, leather, rot=rad(0, 90, 0))
        if on: torus((sx * .87, 0, -.45), .2, .012, glow, rot=rad(0, 90, 0))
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


def sad_trombone():  # a real tenor trombone side on: flared bell, tuning bend, the long U slide and mouthpiece
    reset(2.9)
    brass = mat("#d8a84e", rough=.3, metal=1, bump=.05, grain=200); nickel = mat("#cfd3d6", rough=.3, metal=1)
    r = .035
    lathe([(.035, 0), (.04, .25), (.07, .45), (.14, .58), (.26, .66), (.36, .7)], brass, at=(.55, 0, .25), rot=rad(0, 90, 0))
    tube([(.56, 0, .25), (-.2, 0, .25), (-.72, 0, .25)], r, brass)
    arc((-.72, 0, .05), .2, r, 90, 270, brass, n=32, seg=20)
    tube([(-.72, 0, -.15), (-.2, 0, -.15), (.1, 0, -.15)], r, brass)
    tube([(-.35, 0, -.15), (.4, 0, -.15), (1.02, 0, -.15)], r * 1.15, nickel)
    tube([(-.35, 0, -.45), (.4, 0, -.45), (1.02, 0, -.45)], r * 1.15, nickel)
    arc((1.02, 0, -.3), .15, r * 1.15, -90, 90, brass, n=32, seg=20)
    tube([(-.35, 0, -.45), (-.62, 0, -.45)], r * .9, brass)
    lathe([(.02, 0), (.03, .08), (.06, .14), (.065, .16)], brass, at=(-.62, 0, -.45), rot=rad(0, -90, 0))
    for x in (-.25, .95):
        tube([(x, -.01, -.15), (x, -.01, -.45)], .018, brass)
    tube([(-.1, -.01, .25), (-.1, -.01, -.15)], .018, brass)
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


def boing():  # a door-stop spring: steel coil on a brass screw plate with a white rubber tip, mid-wobble
    reset(2.6)
    steel = mat("#c9ced3", rough=.3, metal=1); brass = mat("#c9a04a", rough=.32, metal=1); rubber = mat("#f1eee6", rough=.7)
    cyl((0, 0, -.9), .3, .06, brass, bevel=.02); cyl((0, 0, -.82), .12, .12, brass, bevel=.02)
    o = helix((0, 0, -.78), .14, .028, 11, 1.3, steel, R2=.1); o.rotation_euler = rad(0, 8, 0)
    lathe([(.0, -.02), (.13, 0), (.15, .1), (.12, .22), (.0, .26)], rubber, at=(.09, 0, .55))
    render("boing")


def slide_whistle():  # a metal slide whistle: anodised tube, black mouthpiece with its window, chrome plunger and ring
    reset(2.7)
    tube_m = mat("#2f6fc4", rough=.32, metal=1); steel = mat("#d5dae0", rough=.3, metal=1); black = mat("#1b1d22", rough=.45)
    tilt = rad(0, -60, 0)
    cyl((-.1, 0, .2), .13, 1.2, tube_m, rot=tilt, bevel=.01)
    cyl((-.66, 0, .52), .14, .3, black, rot=tilt, bevel=.02)
    box((-.6, -.12, .49), (.1, .04, .07), mat("#050506", rough=.9), bevel=.005, rot=rad(0, 30, 0))
    cyl((-.84, 0, .62), .09, .14, black, rot=tilt, r2=.07, bevel=.02)
    cyl((.72, 0, -.275), .025, .75, steel, rot=tilt)
    torus((1.02, 0, -.45), .12, .028, steel, rot=rad(90, 0, 0))
    render("slide-whistle")


def _xlathe(profile, m, at=(0, 0, 0), squash=(1, 1), tilt=0):
    """A body turned round the x axis: (radius, x) points, squashed in y and z, tilted (degrees) nose up."""
    o = lathe([(r, x) for r, x in profile], m, at=(0, 0, 0), rot=rad(0, 90 + tilt, 0))
    o.scale = (squash[1], squash[0], 1); o.location = at
    return o


def crickets():  # a black field cricket side on: one smooth body, wings folded over it, big hind legs, long antennae
    reset(2.0)
    shell = mat("#15120e", rough=.3, coat=.8, bump=.12, grain=240); wing = mat("#3e2c1a", rough=.36, coat=.8, bump=.35, grain=420)
    leg = mat("#1d1610", rough=.38, coat=.6); eye = mat("#050505", rough=.1, coat=1)
    # head, thorax and abdomen as one body, nose to tail
    _xlathe([(0, -.78), (.12, -.74), (.17, -.62), (.17, -.5), (.15, -.45), (.19, -.38), (.2, -.2), (.18, -.12), (.21, .0),
             (.22, .25), (.19, .5), (.12, .66), (0, .72)], shell, at=(0, 0, -.1), squash=(1, .9))
    ball((-.68, -.13, -.04), (.045, .03, .055), eye)
    # forewings lying flat on the back, a little longer than the body, with veins
    ball((.08, 0, .05), (.62, .2, .06), wing, rot=rad(0, -3, 0))
    for y in (-.1, 0, .1): tube([(-.4, y - .11 * (y == 0), .1), (.2, y, .09), (.66, y * .8, .06)], .004, mat("#5a4430", rough=.4))
    # antennae from the face, sweeping back
    for y in (-.04, .04):
        tube([(-.74, y, -.02), (-.88, y * 2, .2), (-.75, y * 3, .52), (-.3, y * 4, .7), (.4, y * 5, .7)], .006, leg, taper=.35)
    for y in (-.05, .05): tube([(.7, y, -.08), (.95, y * 2.4, -.02)], .008, leg, taper=.4)
    for sy in (-1, 1):
        y = sy * .14
        # front and middle legs under the thorax
        tube([(-.52, y, -.2), (-.6, y * 1.5, -.34), (-.68, y * 1.6, -.5)], .017, leg)
        tube([(-.3, y, -.22), (-.3, y * 1.5, -.36), (-.24, y * 1.6, -.5)], .017, leg)
        # hind leg: a thick femur from the hip angled up and back, the spiny tibia folded down beneath it
        tube([(-.05, sy * .2, -.2), (.25, sy * .22, -.06), (.52, sy * .22, .06)], .065, shell, taper=.35)
        tube([(.52, sy * .22, .06), (.42, sy * .23, -.2), (.28, sy * .23, -.5)], .02, leg)
        for k in range(4): cone((.5 - k * .055, sy * .24, .02 - k * .14), .009, .07, leg, rot=rad(0, -55, 0))
        tube([(.28, sy * .23, -.5), (.42, sy * .23, -.52)], .014, leg)
    render("crickets")


def bass_boom():  # Poly Haven's scanned boombox (CC0)
    reset(2.6)
    scan("boombox", at=(0, 0, 0), size=2.0, rot=rad(0, 0, -18))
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

def drumroll_ta_da():  # a natural-wood snare from above, two sticks crossed on the head, paper confetti
    reset(2.7)
    shell = wood("#c98e55", "#9a6334", rough=.4, scale=9, coat=.8); head = mat("#ece6d8", rough=.7, bump=.15, grain=300)
    chrome = mat("#e2e6ea", rough=.3, metal=1); stick = wood("#e2b47a", "#c48c52", rough=.45, scale=14)
    cyl((0, 0, -.45), .7, .45, shell, bevel=.01); cyl((0, 0, -.21), .725, .05, chrome); cyl((0, 0, -.69), .725, .05, chrome)
    cyl((0, 0, -.2), .7, .02, head)
    for i in range(8):
        a = i / 8 * math.tau; x, y = math.cos(a) * .71, math.sin(a) * .71
        if y < .25: box((x, y, -.45), (.07, .07, .18), chrome, bevel=.02)
    for sx in (-1, 1):
        tube([(sx * -.55, -.35, .55), (sx * .45, .05, -.15)], .028, stick, taper=.75)
    import random; rnd = random.Random(3)
    for c in ("#e8452f", "#3b8de0", "#3fc97a", "#f6c23a", "#e85aa0", "#f3efe6"):
        box((rnd.uniform(-.9, .9), -.3, rnd.uniform(.35, .9)), (.1, .005, .16), mat(c, rough=.6), bevel=0, rot=rad(rnd.uniform(0, 90), rnd.uniform(0, 180), rnd.uniform(0, 90)))
    render("drumroll-ta-da")


def sparkle():  # a round brilliant-cut diamond: table, crown and pavilion facets, light bouncing through it
    reset(2.3)
    import bmesh
    glass = mat("#f6faff", rough=.0, spec=.5, trans=1.0)
    glass.node_tree.nodes["Principled BSDF"].inputs["IOR"].default_value = 2.42
    bm = bmesh.new(); n = 8
    T = [bm.verts.new((math.cos(i / n * math.tau) * .34, math.sin(i / n * math.tau) * .34, .3)) for i in range(n)]
    G = [bm.verts.new((math.cos((i + .5) / (2 * n) * math.tau) * .62, math.sin((i + .5) / (2 * n) * math.tau) * .62, .04)) for i in range(2 * n)]
    B = [bm.verts.new((v.co.x, v.co.y, -.02)) for v in G]
    C = bm.verts.new((0, 0, -.62))
    bm.faces.new(T)
    for i in range(n):
        t0, t1 = T[i], T[(i + 1) % n]; g0, g1, g2 = G[(2 * i - 1) % (2 * n)], G[2 * i], G[(2 * i + 1) % (2 * n)]
        bm.faces.new([t0, g1, t1][::-1]); bm.faces.new([t0, g0, g1][::-1]); bm.faces.new([t1, g1, g2][::-1])
    for j in range(2 * n):
        bm.faces.new([G[j], B[j], B[(j + 1) % (2 * n)], G[(j + 1) % (2 * n)]])
        bm.faces.new([B[j], C, B[(j + 1) % (2 * n)]])
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    me = bpy.data.meshes.new("gem"); bm.to_mesh(me); o = bpy.data.objects.new("gem", me); bpy.context.scene.collection.objects.link(o)
    o.data.materials.append(glass); o.rotation_euler = rad(24, 0, 12)
    # bright cards the stone mirrors (hidden from the camera), as a jeweller lights one
    for at, sz in (((0, -4, 3), 3), ((-3, -2, 1), 2), ((3, -1, 2), 2)):
        bpy.ops.mesh.primitive_plane_add(size=sz, location=at); c = bpy.context.object
        c.rotation_euler = (-Vector(at)).to_track_quat("Z", "Y").to_euler(); c.data.materials.append(mat("#ffffff", glow=3.0))
        c.visible_camera = False
    for (x, z, R) in ((.5, .48, .12), (-.52, -.3, .08)):
        star((x, -.4, z), R, mat("#ffffff", glow=3.0), depth=.01, points=4, inner=.16)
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

def jump_scare():  # a tin jack-in-the-box: lid flung open, crank on the side, a clown on its spring
    reset(2.9)
    tin = mat("#7b3fc4", rough=.35, coat=.9, metal=.3); trim = mat("#d9b34a", rough=.32, metal=1); steel = mat("#cfd6de", rough=.3, metal=1)
    face = mat("#f6f1e6", rough=.38, coat=.8); nose = mat("#d9242a", rough=.38, coat=.9); hat = mat("#2a9d5c", rough=.5)
    box((0, 0, -.62), (.9, .9, .7), tin, bevel=.02); box((0, 0, -.27), (.94, .94, .05), trim, bevel=.01)
    box((0, .5, -.05), (.9, .05, .9), tin, bevel=.02, rot=rad(-15, 0, 0))
    tube([(.47, 0, -.6), (.6, 0, -.6)], .025, steel); tube([(.6, 0, -.6), (.6, -.05, -.85)], .02, steel)
    cyl((.6, -.06, -.88), .035, .12, mat("#b83a2a", rough=.5), rot=rad(90, 0, 0))
    helix((0, 0, -.27), .14, .022, 5, .55, steel)
    ball((0, 0, .5), (.3, .28, .32), face); ball((0, -.29, .48), .07, nose)
    for sx in (-1, 1):
        ball((sx * .11, -.25, .6), (.045, .02, .06), INK()); ball((sx * .2, -.2, .43), (.07, .02, .05), mat("#e86a7a", rough=.5))
    ball((0, -.25, .34), (.12, .03, .04), mat("#9a1c26", rough=.45))
    cone((0, 0, .92), .22, .45, hat, rot=rad(0, -10, 0)); ball((-.04, 0, 1.15), .06, mat("#f6c23a", rough=.5))
    torus((0, 0, .2), .26, .07, mat("#f3efe6", rough=.7))
    render("jump-scare")


def scream():  # a pale screaming face: long skull, dark hollow eyes, the mouth stretched open
    reset(2.6)
    skin = mat("#e6dcc4", rough=.5, sss=.4, bump=.1, grain=120); dark = mat("#140f12", rough=.6)
    lathe([(0, -.95), (.3, -.85), (.45, -.5), (.52, -.05), (.55, .35), (.48, .7), (.3, .9), (0, .97)], skin, at=(0, 0, 0))
    for sx in (-1, 1):
        ball((sx * .2, -.43, .28), (.11, .08, .17), dark, rot=rad(0, sx * -12, 0))
        ball((sx * .2, -.47, .45), (.12, .03, .03), mat("#b8a98e", rough=.5), rot=rad(0, sx * 20, 0))
    ball((0, -.44, -.42), (.15, .1, .3), dark)
    ball((0, -.49, -.03), (.05, .03, .05), mat("#cbbca0", rough=.5))
    render("scream")


def monster_roar():  # a T. rex roaring, side on: long skull with its brow ridge, jaw wide open, rows of teeth
    reset(2.2)
    skin = scales("#5d6b3c", "#2e3620", rough=.5); belly = mat("#b9a77c", rough=.5, bump=.4, grain=140)
    mouth = mat("#6a1e26", rough=.5, sss=.4); tooth = mat("#eee6cf", rough=.32, coat=.85); eyeg = mat("#e0a020", rough=.2, coat=.9)
    # upper skull: wide at the back, tapering to the snout (pointing left), tilted up with the roar
    up = _xlathe([(0, -1.0), (.12, -.95), (.2, -.75), (.25, -.45), (.32, -.1), (.42, .2), (.46, .45), (.4, .65), (0, .75)],
                 skin, at=(.15, 0, .2), squash=(.85, .75), tilt=14)
    # lower jaw hinged at the back, dropped open
    lo = _xlathe([(0, -.9), (.1, -.85), (.15, -.6), (.17, -.2), (.2, .2), (.18, .45), (0, .55)], skin, at=(.2, 0, -.25), squash=(.8, .5), tilt=-22)
    bpy.context.view_layer.update()
    from mathutils import Vector as V
    def rim(o, prof, u, side):  # a point on the jaw's edge facing the other jaw, at axial place u
        pts = sorted((x, r) for r, x in prof); r = next(r0 + (r1 - r0) * (u - x0) / (x1 - x0) for (x0, r0), (x1, r1) in zip(pts, pts[1:]) if x0 <= u <= x1)
        return o.matrix_world @ V((side * r * .92, -r * .35, u))
    UP = [(0, -1.0), (.12, -.95), (.2, -.75), (.25, -.45), (.32, -.1), (.42, .2), (.46, .45), (.4, .65), (0, .75)]
    LO = [(0, -.9), (.1, -.85), (.15, -.6), (.17, -.2), (.2, .2), (.18, .45), (0, .55)]
    for i in range(8):
        u = -.86 + i * .13; p_ = rim(up, UP, u, 1); cone(tuple(p_ - V((0, 0, .05))), .022 + i * .003, .12, tooth, rot=rad(180, 0, 0))
        u2 = -.78 + i * .12; q = rim(lo, LO, u2, -1); cone(tuple(q + V((0, 0, .04))), .02 + i * .003, .1, tooth)
    m1, m2 = rim(up, UP, .2, 1), rim(lo, LO, .2, -1)
    ball(tuple((m1 + m2) / 2 + V((0, .08, 0))), (.32, .2, .16), mouth)
    ball((.32, -.3, .42), (.12, .06, .05), skin, rot=rad(0, 14, 0))
    ball((.32, -.33, .36), (.05, .03, .05), eyeg); ball((.31, -.36, .36), (.012, .01, .04), INK())
    ball((-.62, -.2, .24), (.03, .02, .02), INK())
    render("monster-roar")


def whisper():  # lips just parted, as in a whisper: a full lower lip, the upper with its cupid's bow
    reset(1.6)
    lip = mat("#c4546a", rough=.4, coat=.6, sss=.5, bump=.15, grain=180); inside = mat("#3a0d16", rough=.6)
    up = [(-.62, 0, 0), (-.4, 0, .1), (-.16, 0, .17), (0, 0, .12), (.16, 0, .17), (.4, 0, .1), (.62, 0, 0)]
    lo = [(-.62, 0, -.01), (-.42, 0, -.12), (-.2, 0, -.2), (0, 0, -.22), (.2, 0, -.2), (.42, 0, -.12), (.62, 0, -.01)]
    tube(up, .1, lip, radii=[.15, .6, .95, .8, .95, .6, .15])
    tube(lo, .12, lip, radii=[.15, .6, .95, 1.0, .95, .6, .15])
    ball((0, .06, -.04), (.42, .05, .05), inside)
    render("whisper")


def ghost_wail():  # a bedsheet ghost: real cotton folds, cut-out eyes and a wailing mouth
    reset(2.75)
    sheet = mat("#f4f2ee", rough=.85, sss=.15, bump=.3, grain=60); hole = mat("#0a0a0c", rough=1.0)
    prof = [(0.0, 1.0), (.3, .97), (.55, .82), (.72, .55), (.8, .1), (.86, -.4), (.95, -.8)]
    vs, fs, seg = [], [], 96
    for i, (r, z) in enumerate(prof):
        for k in range(seg):
            a = k / seg * math.tau; f = i / (len(prof) - 1)
            rr = r * (1 + f * f * .09 * math.sin(a * 7)); wave = f ** 3 * .12 * math.sin(a * 7 + .5)
            vs.append((math.cos(a) * rr, math.sin(a) * rr, z + wave))
    for i in range(len(prof) - 1):
        for k in range(seg):
            fs.append([i * seg + k, i * seg + (k + 1) % seg, (i + 1) * seg + (k + 1) % seg, (i + 1) * seg + k])
    me = bpy.data.meshes.new("g"); me.from_pydata(vs, [], fs); me.update()
    o = bpy.data.objects.new("g", me); bpy.context.scene.collection.objects.link(o)
    sol = o.modifiers.new("t", "SOLIDIFY"); sol.thickness = .03; done(o, sheet, 2)
    for sx in (-1, 1): ball((sx * .26, -.7, .34), (.1, .05, .14), hole)
    ball((0, -.78, -.02), (.13, .05, .19), hole)
    render("ghost-wail")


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


def thunder():  # a real storm cloud (a volume, not a shell) with a bolt of lightning under it
    reset(2.7)
    cloud = bpy.data.materials.new("cloud"); cloud.use_nodes = True; nt = cloud.node_tree
    nt.nodes.remove(nt.nodes["Principled BSDF"]); v = nt.nodes.new("ShaderNodeVolumePrincipled")
    v.inputs["Color"].default_value = (.62, .64, .68, 1); v.inputs["Density"].default_value = 10
    v.inputs["Anisotropy"].default_value = .3
    nt.links.new(v.outputs[0], nt.nodes["Material Output"].inputs["Volume"])
    import random; rnd = random.Random(7)
    for (x, z, r) in ((-.5, .3, .36), (-.1, .5, .48), (.38, .42, .42), (.7, .25, .3), (.1, .2, .4), (-.3, .15, .32)):
        ball((x + rnd.uniform(-.03, .03), rnd.uniform(-.05, .05), z), r, cloud)
    bolt = mat("#ffe27a", glow=4.0)
    pts = [(.05, -.1, .1), (-.12, -.1, -.25), (.06, -.1, -.3), (-.16, -.1, -.85)]
    for a, b in zip(pts, pts[1:]): tube([a, b], .05, bolt)
    render("thunder")


def heartbeat():  # a stethoscope: chrome chest piece, black tubing, ear tubes with soft tips
    reset(2.7)
    chrome = mat("#d9dde1", rough=.3, metal=1); rubber = mat("#16171a", rough=.5); tip = mat("#2c2e33", rough=.6)
    lathe([(0, -.04), (.26, -.04), (.28, 0), (.26, .05), (.12, .09), (.06, .16), (0, .16)], chrome, at=(.45, -.1, -.6), rot=rad(55, 0, 25))
    cyl((.47, -.15, -.68), .25, .015, mat("#c9ccd0", rough=.45, trans=.3), rot=rad(55, 0, 25))
    tube([(.45, .05, -.5), (.4, .05, -.1), (.05, .0, .05), (-.25, .0, -.2), (-.35, 0, -.55), (-.05, 0, -.75), (.1, 0, -.45), (0, 0, .2)], .04, rubber)
    for sx in (-1, 1):
        tube([(0, 0, .2), (sx * .12, 0, .35), (sx * .3, 0, .7), (sx * .36, 0, .92), (sx * .3, 0, 1.0)], .022, chrome)
        ball((sx * .28, 0, 1.03), (.06, .06, .05), tip)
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


def footsteps():  # Poly Haven's scanned rubber boots (CC0)
    reset(2.6)
    scan("rubber_boots", at=(0, 0, -.05), size=1.9, rot=rad(0, 0, -20), pick=lambda n: "dirt" not in n)
    render("footsteps")


def fly_buzz():  # a housefly seen from above and a little in front, close: red eyes, striped thorax, veined wings
    reset(1.9)
    hair = mat("#5c5a52", rough=.5, bump=.6, grain=420); stripe = mat("#1e1d1a", rough=.45, bump=.4, grain=420)
    belly = mat("#3a332a", rough=.36, coat=.6, bump=.3, grain=260); eye = scales("#a3291c", "#5a120c", rough=.35)
    leg = mat("#121212", rough=.45, bump=.3, grain=300)
    vein = mat("#3a3a3a", rough=.4); wing = mat("#c9d2da", rough=.08, spec=.5, alpha=.6, trans=.6)
    ball((0, 0, .08), (.26, .26, .3), hair)
    for x in (-.11, 0, .11): ball((x, -.02, .1), (.03, .25, .26), stripe)
    for i in range(3):
        ball((0, 0, -.25 - i * .12), (.24 - i * .04, .22 - i * .04, .1), belly)
    ball((0, -.02, .43), (.2, .17, .14), stripe)
    for sx in (-1, 1):
        ball((sx * .14, -.04, .5), (.13, .13, .13), eye)
        ball((sx * .4, .1, -.12), (.42, .008, .15), wing, rot=rad(0, sx * -35, 0))
        for k, dz in enumerate((.05, -.05, -.12)):
            tube([(sx * .1, .02, .1), (sx * (.3 + k * .05), .05, -.05 + dz * 2), (sx * (.66 - k * .03), .06, -.3 + dz * 3)], .004, vein)
        for k, z in enumerate((.24, .08, -.08)):
            tube([(sx * .2, .05, z), (sx * .4, .02, z + .12 - k * .1), (sx * .5, -.02, z - .12 - k * .12), (sx * .56, -.04, z - .2 - k * .12)], .011, leg)
    render("fly-buzz")


SOUNDS = [k for k, v in list(globals().items()) if callable(v) and getattr(v, "__module__", "") == "__main__"
          and k in {"air_horn", "sad_trombone", "ba_dum_tss", "boing", "slide_whistle", "crickets", "bass_boom", "pipe_clang",
                    "drumroll_ta_da", "sparkle", "critter_squeak", "sloth_yawn", "leaf_rustle", "acorn_bonk", "jump_scare",
                    "scream", "monster_roar", "whisper", "ghost_wail", "creaky_door", "thunder", "heartbeat", "knock_left",
                    "knock_right", "knock_around", "footsteps", "fly_buzz"}]
for name in (WANT or SOUNDS):
    globals()[name]()
