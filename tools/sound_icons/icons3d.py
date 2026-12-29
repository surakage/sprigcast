"""Sound board icons in the props' finish (the voice icons' lights, materials and helpers): python icons3d.py OUT [id ...]

One function per sound, named as the sound's id in companion/assets/fun/sounds.json with "-" as "_".
"""
import math, os, sys
from pathlib import Path

# The voice icons' lights, camera, materials and shapes, so the two sets match exactly.
_src = (Path(__file__).resolve().parents[1] / "voice_icons" / "icons3d.py").read_text()
exec(compile(_src[: _src.index("\nALL = {")], "voice_icons/icons3d.py", "exec"))
OUT = sys.argv[1]; WANT = [w.replace("-", "_") for w in sys.argv[2:]]

# Plush finish (the critters' plush look, user 12-29): soft parts grow short real hair in their own colour (a hair
# shader on the strands, the old surface underneath), while metal, glass, glowing bits and glossy eyes stay smooth.
PLUSH = os.environ.get("PLUSH", "1") != "0"
FUR_LEN = float(os.environ.get("FUR_LEN", ".045")); FUR_N = int(os.environ.get("FUR_N", "9000"))
_mat0 = mat


def mat(col, rough=.5, spec=.4, sss=0.0, coat=0.0, metal=0.0, bump=0.0, grain=40, glow=0.0, alpha=1.0, trans=0.0):
    m = _mat0(col, rough, spec, sss, coat, metal, bump, grain, glow, alpha, trans)
    soft = metal == 0 and glow == 0 and alpha == 1 and trans == 0 and coat < .75
    m["fur"] = soft
    if soft and PLUSH:
        nt = m.node_tree; N, L = nt.nodes.new, nt.links.new
        b = next(n for n in nt.nodes if n.type == "BSDF_PRINCIPLED"); out = next(n for n in nt.nodes if n.type == "OUTPUT_MATERIAL")
        b.inputs["Coat Weight"].default_value = 0; b.inputs["Roughness"].default_value = max(rough, .75)
        b.inputs["Sheen Weight"].default_value = .8; b.inputs["Sheen Roughness"].default_value = .4
        h = N("ShaderNodeBsdfHairPrincipled"); h.parametrization = "COLOR"
        h.inputs["Color"].default_value = (*lin(col), 1); h.inputs["Roughness"].default_value = .42
        h.inputs["Radial Roughness"].default_value = .55
        d = N("ShaderNodeBsdfDiffuse"); d.inputs["Color"].default_value = (*lin(col), 1)
        mh = N("ShaderNodeMixShader"); mh.inputs[0].default_value = .38; L(d.outputs[0], mh.inputs[1]); L(h.outputs[0], mh.inputs[2])
        info, mix = N("ShaderNodeHairInfo"), N("ShaderNodeMixShader")
        L(info.outputs["Is Strand"], mix.inputs[0]); L(b.outputs[0], mix.inputs[1]); L(mh.outputs[0], mix.inputs[2]); L(mix.outputs[0], out.inputs[0])
    return m


def _groom():
    """Short soft hair on every soft part, as many strands as its size calls for."""
    objs = [o for o in bpy.context.scene.objects if o.type == "MESH" and not o.hide_render and o.data.materials
            and o.data.materials[0].get("fur")]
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
    if PLUSH: _groom()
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

def air_horn():
    reset(2.7)
    can = mat("#e2452f", rough=.3, coat=.6); cap = mat("#f3efe6", rough=.35, coat=.3); horn = mat("#f6c23a", rough=.3, coat=.5)
    cyl((-.35, 0, -.35), .36, 1.0, can, bevel=.08); cyl((-.35, 0, .2), .25, .12, cap)
    box((-.35, 0, .34), (.3, .3, .2), cap, bevel=.05)
    lathe([(.1, 0), (.12, .3), (.2, .62), (.4, .9), (.44, .94)], horn, at=(-.2, 0, .38), rot=rad(0, 62, 0))
    _waves((.66, -.2, .72), mat("#f3efe6", rough=.4), n=2, R=.18)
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


def ba_dum_tss():
    reset(2.8)
    shell = mat("#e8452f", rough=.3, coat=.6); head = mat("#f4f0e8", rough=.7, bump=.3, grain=200); rim = mat("#d5dae0", rough=.2, metal=1)
    brass = mat("#e0b04a", rough=.18, metal=1, bump=.3, grain=300); wood = mat("#d7a56b", rough=.5, bump=.3, grain=60)
    cyl((-.2, 0, -.55), .62, .55, shell, bevel=.03); cyl((-.2, 0, -.26), .63, .04, rim); cyl((-.2, 0, -.83), .63, .04, rim)
    cyl((-.2, 0, -.25), .6, .02, head)
    cyl((.6, 0, .25), .05, 1.0, rim, rot=rad(0, -8, 0))
    lathe([(.0, .04), (.1, .045), (.55, .0), (.56, -.01)], brass, at=(.66, 0, .72), rot=rad(-12, 10, 0))
    cyl((-.4, -.2, .2), .035, 1.0, wood, rot=rad(10, -55, 0)); ball((-.02, -.27, .47), .055, wood)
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


def pipe_clang():
    reset(2.7)
    steel = mat("#9aa4ae", rough=.35, metal=1, bump=.4, grain=40); spark = mat("#ffd35a", rough=.3, glow=2.0)
    cyl((-.35, 0, -.2), .2, 1.1, steel, rot=rad(0, 90, 0)); ball((.22, 0, -.2), .21, steel)
    cyl((.22, 0, .25), .2, .9, steel)
    for x, z in ((-.9, -.2), (.22, .72)):
        cyl((x, 0, z), .25, .1, steel, rot=rad(0, 90 if z < 0 else 0, 0))
    star((-.35, -.3, .45), .3, spark, depth=.05, points=8, inner=.4)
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


def critter_squeak():  # a rubber duck
    reset(2.6)
    duck = mat("#f6c23a", rough=.25, coat=.6, sss=.2); beak = mat("#f08a2a", rough=.3, coat=.5)
    ball((.05, 0, -.4), (.8, .6, .52), duck); ball((-.25, -.05, .3), .42, duck)
    ball((-.7, -.1, .2), (.22, .16, .08), beak)
    ball((-.42, -.36, .42), (.06, .03, .06), INK()); ball((-.44, -.39, .45), (.02, .01, .02), WHITE())
    ball((.3, -.4, -.3), (.32, .1, .2), duck, rot=rad(0, -20, 0))
    _waves((.75, -.2, .5), mat("#f3efe6", rough=.4), n=2, R=.12)
    render("critter-squeak")


def sloth_yawn():
    reset(2.75)
    fur = mat("#8a6a4c", rough=.9, spec=.1, sss=.2, bump=1.0, grain=160); face = mat("#ead9bd", rough=.85, sss=.3, bump=.5, grain=160)
    mask = mat("#5a3f2b", rough=.9, bump=.8, grain=160); dark = mat("#17120e", rough=.2, coat=.8); mouth = mat("#5a1f24", rough=.5)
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


def leaf_rustle():
    reset(2.6)
    for (x, z, s, a, c) in ((-.3, -.1, 1.0, 25, "#4caf6a"), (.35, .2, .85, -35, "#79c24a"), (.1, -.55, .7, 70, "#d9a441")):
        ball((x, 0, z), (.5 * s, .05, .22 * s), mat(c, rough=.45, sss=.4, coat=.2, bump=.3, grain=50), rot=rad(0, a, 0))
        cyl((x, -.06, z), .015, .9 * s, mat("#2f6a3a", rough=.5), rot=rad(0, 90 + a, 0))
    render("leaf-rustle")


def acorn_bonk():
    reset(2.7)
    nut = mat("#c98a4b", rough=.3, coat=.5); cap = mat("#6d4429", rough=.85, bump=1.0, grain=140); gold = mat("#f6c23a", rough=.3, glow=.6)
    ball((0, 0, -.25), (.52, .52, .62), nut, rot=rad(0, 18, 0))
    ball((-.1, 0, .2), (.6, .6, .32), cap, rot=rad(0, 18, 0)); cyl((-.2, 0, .55), .05, .25, cap, rot=rad(0, 30, 0))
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


def creaky_door():
    reset(2.8)
    wood = mat("#8a5a3a", rough=.6, bump=.6, grain=60); frame = mat("#4a3020", rough=.7, bump=.4, grain=60)
    iron = mat("#3a3f46", rough=.5, metal=.6); dark = mat("#0d0a12", rough=1.0); glow = mat("#9be08a", glow=1.2)
    box((0, .1, 0), (1.3, .2, 1.9), frame, bevel=.03); box((0, .02, 0), (1.06, .1, 1.7), dark, bevel=.0)
    box((-.18, -.3, 0), (.9, .1, 1.66), wood, bevel=.03, rot=rad(0, 0, -32))
    for z in (-.55, .55): box((-.5, -.12, z), (.3, .04, .08), iron, bevel=.01, rot=rad(0, 0, -32))
    ball((.1, -.56, 0), .06, iron)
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
