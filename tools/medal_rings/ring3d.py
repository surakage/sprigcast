"""Season rings for the medallion card, modelled and lit in Blender (real materials, three soft lights, no ink line:
the finish picked for the props on 2026-12-23).  usage: ring3d.py <out dir> <kind,kind|all> [px]
The ring's centre line is radius 1 in a 3.1-unit picture, seen flat-on, on a see-through ground."""
import math, os, random, sys
import bpy
from mathutils import Vector, Euler

OUT = sys.argv[1]
PX = int(sys.argv[3]) if len(sys.argv) > 3 else 640
SPAN = 3.1
T = math.tau


def lin(h):
    h = h.lstrip("#")
    return tuple(((int(h[i:i + 2], 16) / 255) ** 2.2) for i in (0, 2, 4))


def reset():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    s = bpy.context.scene
    s.render.engine = "CYCLES"
    s.cycles.samples = int(os.environ.get("SAMPLES", "56"))
    s.cycles.use_denoising = True
    s.cycles.max_bounces = 5
    s.render.film_transparent = True
    s.render.resolution_x = s.render.resolution_y = PX
    s.render.image_settings.file_format = "PNG"; s.render.image_settings.color_mode = "RGBA"
    s.view_settings.view_transform = "Standard"
    s.render.threads_mode = "AUTO"
    w = bpy.data.worlds.new("w"); s.world = w; w.use_nodes = True
    bg = w.node_tree.nodes["Background"]; bg.inputs[0].default_value = (.86, .89, .95, 1); bg.inputs[1].default_value = .4
    cam = bpy.data.cameras.new("c"); cam.type = "ORTHO"; cam.ortho_scale = SPAN
    co = bpy.data.objects.new("c", cam); s.collection.objects.link(co); co.location = (0, 0, 10); s.camera = co

    def area(loc, size, power, col):
        l = bpy.data.lights.new("a", "AREA"); l.size = size; l.energy = power; l.color = col
        ob = bpy.data.objects.new("a", l); s.collection.objects.link(ob); ob.location = loc
        ob.rotation_euler = (-Vector(loc)).to_track_quat("-Z", "Y").to_euler()
    area((-3.0, 3.4, 4.2), 3.2, 330, (1, .96, .9)); area((3.6, -1.0, 3.0), 4, 110, (.82, .9, 1)); area((0.5, -3.6, 2.2), 2.5, 150, (1, .9, .8))
    return s


def mat(col, rough=.5, spec=.4, sss=0.0, coat=0.0, metal=0.0, glass=0.0, glow=0.0, bump=0.0, grain=40, col2=None):
    m = bpy.data.materials.new("m"); m.use_nodes = True; nt = m.node_tree
    b = next(n for n in nt.nodes if n.type == "BSDF_PRINCIPLED")
    b.inputs["Base Color"].default_value = (*lin(col), 1)
    b.inputs["Roughness"].default_value = rough
    b.inputs["Specular IOR Level"].default_value = spec
    b.inputs["Subsurface Weight"].default_value = sss
    b.inputs["Subsurface Radius"].default_value = (.10, .05, .03); b.inputs["Subsurface Scale"].default_value = .12
    b.inputs["Coat Weight"].default_value = coat; b.inputs["Coat Roughness"].default_value = .1
    b.inputs["Metallic"].default_value = metal
    b.inputs["Transmission Weight"].default_value = glass
    tc = nt.nodes.new("ShaderNodeTexCoord")
    if col2:  # two shades mottled through it
        n = nt.nodes.new("ShaderNodeTexNoise"); n.inputs["Scale"].default_value = 3.0; n.inputs["Detail"].default_value = 4
        mx = nt.nodes.new("ShaderNodeMixRGB"); mx.inputs[1].default_value = (*lin(col), 1); mx.inputs[2].default_value = (*lin(col2), 1)
        nt.links.new(tc.outputs["Object"], n.inputs["Vector"]); nt.links.new(n.outputs[0], mx.inputs[0]); nt.links.new(mx.outputs[0], b.inputs["Base Color"])
    if bump:
        n = nt.nodes.new("ShaderNodeTexNoise"); n.inputs["Scale"].default_value = grain; n.inputs["Detail"].default_value = 5
        u = nt.nodes.new("ShaderNodeBump"); u.inputs["Strength"].default_value = bump; u.inputs["Distance"].default_value = .02
        nt.links.new(tc.outputs["Object"], n.inputs["Vector"]); nt.links.new(n.outputs[0], u.inputs["Height"]); nt.links.new(u.outputs[0], b.inputs["Normal"])
    if glow:
        b.inputs["Emission Color"].default_value = (*lin(col), 1); b.inputs["Emission Strength"].default_value = glow
    return m


def link(o):
    bpy.context.scene.collection.objects.link(o); return o


def obj(name, vs, fs, m, smooth=True):
    me = bpy.data.meshes.new(name); me.from_pydata([tuple(v) for v in vs], [], fs); me.update()
    if smooth:
        for p in me.polygons:
            p.use_smooth = True
    me.materials.append(m)
    return link(bpy.data.objects.new(name, me))


def copy(o, loc, rot=(0, 0, 0), scale=1.0, m=None):
    c = bpy.data.objects.new(o.name, o.data if m is None else o.data.copy())
    if m is not None:
        c.data.materials.clear(); c.data.materials.append(m)
    c.location = loc; c.rotation_euler = rot
    c.scale = (scale,) * 3 if isinstance(scale, (int, float)) else scale
    return link(c)


def hide(o):
    o.hide_render = True; return o


def prim(kind, m, loc=(0, 0, 0), scale=(1, 1, 1), rot=(0, 0, 0), **k):
    getattr(bpy.ops.mesh, f"primitive_{kind}_add")(location=loc, rotation=rot, **k)
    o = bpy.context.active_object; o.scale = scale
    bpy.ops.object.shade_smooth()
    o.data.materials.append(m); return o


def torus(m, R=1.0, r=.06, z=0.0):
    return prim("torus", m, (0, 0, z), major_radius=R, minor_radius=r, major_segments=96, minor_segments=20)


def sphere(m, loc, r, scale=(1, 1, 1)):
    return prim("uv_sphere", m, loc, tuple(r * s for s in scale), segments=32, ring_count=16, radius=1)


def leaf_mesh(m, long=.3, wide=.09, cup=.5, curl=.25, teeth=0.0, nu=18, nv=8, point=.7, thick=.012):
    """A leaf along +x from its stem: cupped across, curling up along, a creased midrib."""
    vs, fs = [], []
    for side in (1, -1):
        for i in range(nu + 1):
            t = i / nu
            w = wide * math.sin(math.pi * min(1, t * 1.02)) ** point
            if teeth:
                w *= 1 + teeth * abs(math.sin(t * math.pi * 5))
            for j in range(nv + 1):
                u = j / nv * 2 - 1
                y = u * w
                z = cup * y * y / max(wide, 1e-4) - .05 * abs(y) + curl * long * t * t + side * thick * .5 * (1 - u * u) ** .5
                vs.append((t * long, y, z))
    n1 = (nu + 1) * (nv + 1)
    for side in (0, 1):
        for i in range(nu):
            for j in range(nv):
                a = side * n1 + i * (nv + 1) + j
                q = [a, a + 1, a + nv + 2, a + nv + 1]
                fs.append(q if side else q[::-1])
    return obj("leaf", vs, fs, m)


def flat_shape(m, pts, depth=.05, bevel=.02):
    """A flat outline (x, y points) given depth and a soft rounded edge: stars, hearts."""
    cu = bpy.data.curves.new("s", "CURVE"); cu.dimensions = "2D"; cu.fill_mode = "BOTH"
    sp = cu.splines.new("POLY"); sp.points.add(len(pts) - 1); sp.use_cyclic_u = True
    for q, (x, y) in zip(sp.points, pts):
        q.co = (x, y, 0, 1)
    cu.extrude = depth; cu.bevel_depth = bevel; cu.bevel_resolution = 4
    o = link(bpy.data.objects.new("s", cu)); cu.materials.append(m)
    return o


def pillow(m, pts, depth=.05, layers=7):
    """A flat outline puffed into a soft pillow (hearts, rays): no hard edge anywhere."""
    cx = sum(x for x, _ in pts) / len(pts); cy = sum(y for _, y in pts) / len(pts)
    n = len(pts); vs, fs = [], []
    for sgn in (1, -1):
        for k in range(layers):
            t = k / layers * math.pi / 2
            sc, z = math.cos(t) ** .55, math.sin(t) * depth * sgn
            vs += [(cx + (x - cx) * sc, cy + (y - cy) * sc, z) for x, y in pts]
        vs.append((cx, cy, depth * sgn))
    half = layers * n + 1
    for h in (0, 1):
        o = h * half
        for k in range(layers - 1):
            for i in range(n):
                a, b = o + k * n + i, o + k * n + (i + 1) % n
                q = [a, b, b + n, a + n]
                fs.append(q if h == 0 else q[::-1])
        top = o + layers * n
        for i in range(n):
            a, b = o + (layers - 1) * n + i, o + (layers - 1) * n + (i + 1) % n
            fs.append([a, b, top] if h == 0 else [b, a, top])
    return obj("pillow", vs, fs, m)


def star_pts(r=1.0, inner=.45, n=5):
    return [(math.cos(-T / 4 + i * T / (2 * n)) * (r if i % 2 == 0 else r * inner), -math.sin(-T / 4 + i * T / (2 * n)) * (r if i % 2 == 0 else r * inner)) for i in range(2 * n)]


def heart_pts(s=1.0, n=48):
    out = []
    for i in range(n):
        t = i / n * T
        out.append((s * 16 * math.sin(t) ** 3 / 17, s * (13 * math.cos(t) - 5 * math.cos(2 * t) - 2 * math.cos(3 * t) - math.cos(4 * t)) / 17 + s * .1))
    return out


def around(n, R=1.0, start=0.0, jitter=0.0, rnd=None):
    for i in range(n):
        a = start + T * i / n + ((rnd.uniform(-jitter, jitter)) if rnd else 0)
        yield i, a, R * math.cos(a), R * math.sin(a)


def bow(col, col2, at=(0, -1.02, .12), s=1.0):
    m = mat(col, rough=.35, spec=.6, coat=.4); m2 = mat(col2, rough=.35, spec=.6, coat=.4)
    x, y, z = at
    for sx in (-1, 1):
        o = sphere(m, (x + sx * .17 * s, y + .02 * s, z), 1, (.17 * s, .11 * s, .07 * s)); o.rotation_euler = (0, 0, sx * .35)
        sphere(m2, (x + sx * .16 * s, y + .02 * s, z + .03), 1, (.09 * s, .05 * s, .05 * s)).rotation_euler = (0, 0, sx * .35)
        tail = leaf_mesh(m, long=.3 * s, wide=.075 * s, cup=.2, curl=-.1, point=.35, thick=.02)
        tail.location = (x + sx * .03 * s, y - .03 * s, z - .02); tail.rotation_euler = (0, 0, -T / 4 + sx * .5)
    sphere(m, (x, y, z + .03), 1, (.07 * s, .075 * s, .07 * s))


def cone(m, loc, r, long, a, tilt=0.0, sides=24):
    """A cone lying in the ring's plane, pointing along angle a from loc."""
    o = prim("cone", m, (loc[0] + math.cos(a) * long / 2, loc[1] + math.sin(a) * long / 2, loc[2]), rot=(0, T / 4 - tilt, a), vertices=sides, radius1=r, radius2=0, depth=long)
    return o


def pumpkin(loc, s, m, stem):
    o = sphere(m, loc, 1, (s, s, s * .78))
    for v in o.data.vertices:
        th = math.atan2(v.co.y, v.co.x)
        k = 1 + .09 * abs(math.cos(4 * th))
        v.co.x *= k; v.co.y *= k
    o.rotation_euler = (T / 4 * .75, 0, 0)
    prim("cylinder", stem, (loc[0], loc[1] + s * .55, loc[2] + s * .55), (s * .16, s * .16, s * .3), rot=(-.5, 0, 0), vertices=10, radius=1, depth=1)
    return o


def acorn(loc, s, a):
    nut = sphere(mat("#c98a3a", rough=.3, coat=.3), loc, 1, (s * .75, s * .75, s)); nut.rotation_euler = (T / 4, 0, a)
    cap = sphere(mat("#6b4220", rough=.9, bump=.8, grain=60), (loc[0] - math.sin(a) * -s * .5 * 0, loc[1], loc[2]), 1, (s * .85, s * .85, s * .55))
    cap.location = (loc[0] + math.sin(a) * s * .55 * -1, loc[1] + math.cos(a) * s * .55, loc[2]); cap.rotation_euler = (T / 4, 0, a)


def wreath(rnd, mats, n, long, wide, twig="#4a3421", teeth=0.0, spread=(.55, 1.05), scale=(.8, 1.15), R=1.0, cup=.45, point=.7):
    torus(mat(twig, rough=.8, bump=.6, grain=30), R, .068)
    base = hide(leaf_mesh(mats[0], long, wide, cup=cup, curl=.3, teeth=teeth, point=point))
    for i, a, x, y in around(n, R, jitter=.03, rnd=rnd):
        side = 1 if i % 2 else -1
        rr = R + rnd.uniform(-.03, .03)
        copy(base, (math.cos(a) * rr, math.sin(a) * rr, rnd.uniform(.0, .1)), (rnd.uniform(-.35, .35), rnd.uniform(-.3, .0), a + T / 4 + side * rnd.uniform(*spread)), rnd.uniform(*scale), mats[rnd.randrange(len(mats))])


def leafy(pairs, **k):
    return [mat(c, rough=.4, spec=.45, sss=.25, coat=.12, col2=c2, **k) for c, c2 in pairs]


# the rings -----------------------------------------------------------------------------------------------
def canopy(rnd):
    wreath(rnd, leafy((("#2f9c64", "#1f7a4b"), ("#46c47e", "#2a9a5e"), ("#1f7a4b", "#145a36"), ("#6fd69a", "#3fbf7a"))), 64, .36, .12)
    glow = mat("#ffe680", glow=9.0)
    halo = mat("#ffd23a", glow=2.5)
    for i, a, x, y in around(6, 1.03, start=.5, jitter=.25, rnd=rnd):
        sphere(glow, (x, y, .2), .03); sphere(halo, (x, y, .17), .045)


def christmas(rnd):
    torus(mat("#1d3a22", rough=.9), 1.0, .09)
    needle = [mat(c, rough=.45, spec=.4, sss=.15) for c in ("#1f6a3a", "#2d8a4c", "#17512c", "#3aa35c")]
    vs, fs = [], []
    n = 0
    for k in range(18):  # a fir sprig: needles off a short twig
        t = k / 17
        for sd in (-1, 1):
            bx = t * .34; ang = sd * (1.05 - t * .45); ln = .13 * (1 - t * .45)
            tip = (bx + math.cos(ang) * ln, math.sin(ang) * ln, .02 + .03 * (k % 3))
            w = .016
            vs += [(bx, -w * sd, 0), (bx + w, 0, w), (bx, w * sd, 0), (bx + w, 0, -w), tip]
            fs += [[n, n + 1, n + 4], [n + 1, n + 2, n + 4], [n + 2, n + 3, n + 4], [n + 3, n, n + 4]]
            n += 5
    sprig = hide(obj("sprig", vs, fs, needle[0], smooth=False))
    for i, a, x, y in around(190, 1.0, jitter=.04, rnd=rnd):
        rr = 1.0 + rnd.uniform(-.10, .10)
        copy(sprig, (math.cos(a) * rr, math.sin(a) * rr, rnd.uniform(.0, .14)), (rnd.uniform(-.5, .5), rnd.uniform(-.35, .0), a + T / 4 + rnd.uniform(-.8, .8)), rnd.uniform(1.0, 1.4), needle[rnd.randrange(4)])
    berry = mat("#d81e2c", rough=.18, spec=.7, coat=.6)
    for i, a, x, y in around(7, 1.0, start=.35, jitter=.12, rnd=rnd):
        if abs(a % T - 3 * T / 4) < .5:
            continue
        for dx, dy in ((0, 0), (.085, .03), (.03, .09)):
            sphere(berry, (x + dx, y + dy, .22), .06)
    gold = mat("#f2c14e", rough=.22, metal=1.0)
    for i, a, x, y in around(5, .99, start=1.1, jitter=.1, rnd=rnd):
        if abs(a % T - 3 * T / 4) < .5:
            continue
        sphere(gold, (x, y, .24), .1)
    bow("#d81e2c", "#a0121e", at=(0, -1.04, .34), s=1.3)


def winter(rnd):
    ice = mat("#bfe6ff", rough=.12, spec=.9, coat=.8, sss=.5)
    deep = mat("#6fb8f0", rough=.1, spec=.9, coat=.8, sss=.4)
    torus(ice, 1.0, .075)
    for i, a, x, y in around(22, 1.0, jitter=.05, rnd=rnd):  # ice crystals standing off the ring
        big = i % 2 == 0
        cone(deep if big else ice, (math.cos(a) * 1.02, math.sin(a) * 1.02, .03), .075 if big else .055, .32 if big else .19, a + rnd.uniform(-.25, .25), sides=6)
        cone(ice, (math.cos(a) * .98, math.sin(a) * .98, .03), .05, .12, a + math.pi + rnd.uniform(-.3, .3), sides=6)
    snow = mat("#ffffff", rough=.85, sss=.6, bump=.4, grain=70)
    for i, a, x, y in around(26, 1.0, start=.2, jitter=.08, rnd=rnd):
        sphere(snow, (x, y, .1), rnd.uniform(.065, .105), (1, 1, .7))


def new_year(rnd):
    gold = mat("#f2c14e", rough=.2, metal=1.0); pale = mat("#fff1c4", rough=.25, metal=1.0); silver = mat("#e8eef5", rough=.2, metal=1.0)
    torus(gold, 1.0, .06); torus(pale, 1.09, .018); torus(pale, .91, .018)
    for i, a, x, y in around(11, 1.03, start=.3, jitter=.08, rnd=rnd):
        s_ = (.21, .13, .16)[i % 3]
        st = flat_shape((gold, silver, pale)[i % 3], star_pts(s_, .42), .03, .018)
        st.location = (x, y, .1 + .03 * (i % 3)); st.rotation_euler = (rnd.uniform(-.25, .25), rnd.uniform(-.25, .25), rnd.uniform(0, T))
    cols = [mat(c, rough=.3, coat=.3) for c in ("#ff5c8a", "#7cc4ff", "#7ee0a8", "#b78cff")]
    for i, a, x, y in around(34, 1.0, jitter=.09, rnd=rnd):
        rr = 1.0 + rnd.uniform(-.16, .18)
        prim("cube", cols[i % 4], (math.cos(a) * rr, math.sin(a) * rr, .12), (.045, .02, .005), rot=(rnd.uniform(-.8, .8), rnd.uniform(-.8, .8), rnd.uniform(0, T)), size=2)
    for i, a, x, y in around(16, 1.0, start=.1, rnd=rnd):
        sphere(silver if i % 2 else gold, (x, y, .1), .034)


def valentines(rnd):
    torus(mat("#e8a2a8", rough=.25, metal=1.0), 1.0, .06)
    reds = [mat("#e8203f", rough=.15, spec=.7, coat=.8), mat("#ff7fa5", rough=.2, spec=.6, coat=.6), mat("#ffd3df", rough=.25, coat=.5), mat("#b3122e", rough=.15, coat=.8)]
    for i, a, x, y in around(18, 1.0, rnd=rnd):
        if abs(a - 3 * T / 4) < .25:
            continue
        s_ = .15 if i % 2 == 0 else .105
        h = pillow(reds[i % 4], heart_pts(s_ * 1.5), .07)
        h.location = (x, y, .06 + .04 * (i % 2)); h.rotation_euler = (rnd.uniform(-.2, .2), rnd.uniform(-.2, .2), a - T / 4 + rnd.uniform(-.3, .3))
    h = pillow(reds[0], heart_pts(.3), .09); h.location = (0, -1.04, .16)


def black_history(rnd):
    torus(mat("#15110c", rough=.7, bump=.4, grain=120), 1.0, .1)
    cloth = [mat(c, rough=.75, bump=.9, grain=160) for c in ("#c8322f", "#f2c14e", "#2f9a55")]
    gold = mat("#f2c14e", rough=.25, metal=1.0)
    n = 30
    for i, a, x, y in around(n, 1.0, rnd=rnd):
        if i % 5 == 4:
            sphere(gold, (x, y, .0), .075, (1.55, 1.55, 1.55))
            continue
        prim("cylinder", cloth[(i - i // 5) % 3], (x, y, 0), (.118, .118, .085), rot=(0, T / 4, a + T / 4), vertices=28, radius=1, depth=1)
    torus(gold, 1.135, .016); torus(gold, .865, .016)


def spring(rnd):
    wreath(rnd, leafy((("#6fcf7a", "#4fae62"), ("#9be08f", "#6fcf7a"), ("#4fae62", "#2f8a4a"))), 40, .30, .10)
    petal_m = [mat("#ffc3dc", rough=.45, sss=.5), mat("#ffffff", rough=.45, sss=.5), mat("#ff9ec7", rough=.45, sss=.5)]
    heart_m = mat("#ffd23a", rough=.5)
    petal = hide(leaf_mesh(petal_m[0], .12, .062, cup=.5, curl=.5, point=.42))
    for i, a, x, y in around(9, 1.0, start=.2, jitter=.1, rnd=rnd):
        s_ = rnd.uniform(.95, 1.4)
        tilt = (rnd.uniform(-.3, .3), rnd.uniform(-.3, .3))
        for k in range(5):
            copy(petal, (x, y, .16), (tilt[0], tilt[1] - .15, k * T / 5 + a), s_, petal_m[i % 3])
        sphere(heart_m, (x, y, .185), .035 * s_)


def easter(rnd):
    grass = leafy((("#7fd67a", "#4fae52"), ("#a6e88f", "#7fd67a"), ("#4fae52", "#2f8a3a")))
    torus(grass[2], 1.0, .07)
    blade_ = hide(leaf_mesh(grass[0], .30, .05, cup=.2, curl=.5, point=.5))
    for i, a, x, y in around(210, 1.0, jitter=.03, rnd=rnd):
        rr = 1.0 + rnd.uniform(-.06, .06)
        copy(blade_, (math.cos(a) * rr, math.sin(a) * rr, 0), (rnd.uniform(-.4, .4), rnd.uniform(-.4, -.05), a + T / 4 + rnd.uniform(-1.2, 1.2)), rnd.uniform(.7, 1.1), grass[rnd.randrange(3)])
    cols = ["#ffc2dc", "#a9dcff", "#fff0a0", "#b9f0c6", "#d2bcff", "#ffcfa3"]
    for i, a, x, y in around(9, 1.0, start=.15, rnd=rnd):
        c, c2 = cols[i % 6], cols[(i + 3) % 6]
        tilt = a + T / 4 + rnd.uniform(-.5, .5)
        e = sphere(mat(c, rough=.22, coat=.5, spec=.6), (x, y, .16), 1, (.125, .165, .125)); e.rotation_euler = (0, 0, tilt)
        b_ = prim("torus", mat(c2, rough=.3, coat=.4), (x, y, .16), major_radius=.118, minor_radius=.026, major_segments=32, minor_segments=10, rot=(T / 4, 0, tilt)); b_.scale = (1, 1, 1)


def summer(rnd):
    gold = mat("#ffc83a", rough=.25, spec=.7, coat=.7); orange = mat("#ff8a3c", rough=.25, spec=.7, coat=.7); pale = mat("#fff0a8", rough=.3, coat=.5)
    torus(gold, 1.0, .085); torus(pale, .9, .02)
    for i, a, x, y in around(20, 1.06, rnd=rnd):
        long = i % 2 == 0
        L_, w_ = (.34, .12) if long else (.2, .1)
        ray = pillow(orange if long else gold, [(-w_, 0), (-w_ * .5, L_ * .55), (0, L_), (w_ * .5, L_ * .55), (w_, 0), (0, -.04)], .05)
        ray.location = (x, y, -.02); ray.rotation_euler = (0, 0, a - T / 4)


def fall(rnd):
    wreath(rnd, leafy((("#e2702a", "#b84a1a"), ("#c8432b", "#8f2616"), ("#f0b13c", "#d98a1e"), ("#a8561f", "#6b3410"))), 60, .34, .13, teeth=.22)
    berry = mat("#b3202e", rough=.2, coat=.6)
    for i, a, x, y in around(7, 1.0, start=.5, jitter=.2, rnd=rnd):
        for dx, dy in ((0, 0), (.07, .03)):
            sphere(berry, (x + dx, y + dy, .2), .045)
    for i, a in enumerate((3 * T / 4 - .22, 3 * T / 4 + .22)):
        acorn((math.cos(a) * 1.02, math.sin(a) * 1.02, .2), .085, (-.5, .5)[i] + math.pi)


def halloween(rnd):
    torus(mat("#1c1420", rough=.75, bump=.9, grain=25), 1.0, .06)
    wreath(rnd, leafy((("#5b2d86", "#3a1d52"), ("#7a45b0", "#5b2d86"), ("#2a1838", "#1c1024"))), 34, .30, .10, twig="#1c1420", teeth=.3)
    orange = mat("#f08a24", rough=.4, sss=.2, coat=.2, col2="#d96a12"); stem = mat("#4f8a3a", rough=.7)
    for i, a in enumerate((3 * T / 4, 3 * T / 4 - .42, 3 * T / 4 + .42, .9, 2.4)):
        pumpkin((math.cos(a) * 1.01, math.sin(a) * 1.01, .2), (.2, .14, .14, .12, .12)[i], orange, stem)
    corn = mat("#ffb52e", rough=.3, coat=.5, glow=.0)
    for i, a, x, y in around(9, 1.0, start=.55, jitter=.2, rnd=rnd):
        if abs(a - 3 * T / 4) < .7:
            continue
        sphere(corn, (x, y, .19), .055)


def veterans(rnd):
    torus(mat("#1b2f66", rough=.18, spec=.8, coat=.9), 1.0, .11)
    gold = mat("#f2c14e", rough=.22, metal=1.0)
    torus(gold, 1.125, .022); torus(gold, .875, .022)
    white = mat("#ffffff", rough=.3, coat=.5)
    for i, a, x, y in around(13, 1.0, start=T / 4 + T / 26, rnd=rnd):
        if abs(a % T - 3 * T / 4) < .3:
            continue
        st = flat_shape(white, star_pts(.085, .42), .02, .012); st.location = (x, y, .105); st.rotation_euler = (0, 0, a - T / 4)
    bow("#d81e2c", "#ffffff", s=1.1)


def thanksgiving(rnd):
    torus(mat("#6b4a22", rough=.85, bump=.6, grain=30), 1.0, .07)
    grain = [mat(c, rough=.5, sss=.15, coat=.15) for c in ("#e8b54a", "#d99a2e", "#f2cf73")]
    for i, a, x, y in around(26, 1.0, jitter=.05, rnd=rnd):  # ears of wheat laid round the ring
        dirn = a + T / 4 + (.35 if i % 2 else -.35)
        m = grain[i % 3]
        for k in range(7):
            for sd in (-1, 1):
                px = x + math.cos(dirn) * k * .05 + math.cos(dirn + T / 4) * sd * .024
                py = y + math.sin(dirn) * k * .05 + math.sin(dirn + T / 4) * sd * .024
                g = sphere(m, (px, py, .06 + .02 * (i % 3)), 1, (.045, .022, .022)); g.rotation_euler = (0, 0, dirn + sd * .5)
    wreath(rnd, leafy((("#c8432b", "#8f2616"), ("#e2702a", "#b84a1a"))), 14, .28, .11, teeth=.22, R=1.0)
    orange = mat("#e8802a", rough=.4, sss=.2, coat=.2, col2="#c8601a"); stem = mat("#5f7a32", rough=.7)
    for i, a in enumerate((3 * T / 4, 3 * T / 4 - .4, 3 * T / 4 + .4)):
        pumpkin((math.cos(a) * 1.01, math.sin(a) * 1.01, .2), (.2, .14, .14)[i], orange, stem)
    berry = mat("#a3182a", rough=.2, coat=.6)
    for i, a, x, y in around(8, 1.02, start=.3, jitter=.2, rnd=rnd):
        if abs(a - 3 * T / 4) < .7:
            continue
        sphere(berry, (x, y, .2), .045)


def glass(rnd):
    """A cut-glass bangle: flat facets all round, frosted on its outer faces, clear enough to see the card through,
    a thin polished rim inside and out."""
    bpy.context.scene.cycles.film_transparent_glass = True
    bpy.context.scene.cycles.max_bounces = 10; bpy.context.scene.cycles.transmission_bounces = 10
    m = mat("#e3f3ff", rough=.14, spec=1.0, coat=.8, glass=.5, sss=.3)
    b_ = next(n for n in m.node_tree.nodes if n.type == "BSDF_PRINCIPLED"); b_.inputs["IOR"].default_value = 1.52
    NA, NB, rr = 36, 6, .12
    vs, fs = [], []
    for i in range(NA):  # a diamond cut: each ring of the tube is turned half a facet from the last
        a = T * i / NA
        for j in range(NB):
            b = T * (j + .5 * (i % 2)) / NB
            R_ = 1.0 + rr * math.cos(b)
            vs.append((math.cos(a) * R_, math.sin(a) * R_, rr * .8 * math.sin(b)))
    for i in range(NA):
        i2 = (i + 1) % NA
        for j in range(NB):
            j2 = (j + 1) % NB
            if i % 2 == 0:
                fs += [[i * NB + j, i2 * NB + j, i * NB + j2], [i * NB + j2, i2 * NB + j, i2 * NB + j2]]
            else:
                fs += [[i * NB + j, i2 * NB + j2, i * NB + j2], [i * NB + j, i2 * NB + j, i2 * NB + j2]]
    obj("cut", vs, fs, m, smooth=False)
    silver = mat("#f4f8fc", rough=.12, metal=1.0)
    torus(silver, 1.13, .026); torus(silver, .87, .026)
    frost = mat("#ffffff", rough=.55, sss=.7, coat=.3)
    for i, a, x, y in around(70, 1.0, jitter=.05, rnd=rnd):  # frost caught along its inner and outer edge
        rr2 = rnd.choice((.89, 1.11)) + rnd.uniform(-.012, .012)
        sphere(frost, (math.cos(a) * rr2, math.sin(a) * rr2, .03), rnd.uniform(.008, .02))


def plain(rnd):
    torus(mat("#2a2d30", rough=.35, metal=1.0), 1.0, .085)
    torus(mat("#f4f6f8", rough=.3, coat=.4), .9, .022); torus(mat("#f4f6f8", rough=.3, coat=.4), 1.1, .012)


def clean(rnd):
    torus(mat("#ffffff", rough=.15, spec=.6, coat=.8, sss=.3), 1.0, .095)
    torus(mat("#2f9e6a", rough=.2, coat=.8), 1.0, .03, z=.08)
    torus(mat("#d6dedb", rough=.25, metal=1.0), 1.115, .014)


def neon(rnd):
    torus(mat("#1a0a2a", rough=.25, metal=1.0), 1.0, .075)
    torus(mat("#ff3df2", glow=7.0), 1.0, .034, z=.075)
    torus(mat("#7df9ff", glow=6.0), 1.135, .018, z=.02)
    torus(mat("#7df9ff", glow=6.0), .88, .012, z=.02)


def cozy(rnd):
    yarn = [mat("#f6e3c5", rough=.9, bump=.8, grain=200, sss=.2), mat("#f2a65a", rough=.9, bump=.8, grain=200, sss=.2)]
    bead = [hide(sphere(yarn[k], (0, 0, 0), .062)) for k in (0, 1)]
    n = 260
    for k in (0, 1):  # two strands of wool twisted round the ring
        for i in range(n):
            a = T * i / n; ph = 22 * a + k * math.pi
            rr = 1.0 + .05 * math.cos(ph)
            copy(bead[k], (math.cos(a) * rr, math.sin(a) * rr, .05 * math.sin(ph)), scale=.062)
    wood = mat("#8a5a34", rough=.5, coat=.3, bump=.3, grain=25, col2="#6b4226")
    for a in (3 * T / 4, T / 4 + .0001):
        prim("cylinder", wood, (math.cos(a) * 1.0, math.sin(a) * 1.0, .12), (.11, .11, .025), vertices=32, radius=1, depth=1)
        for dx in (-.035, .035):
            sphere(mat("#3a2414", rough=.8), (math.cos(a) * 1.0 + dx, math.sin(a) * 1.0, .14), .016)


def village_post(rnd):
    brass = mat("#b8923a", rough=.38, metal=1.0, bump=.25, grain=60)
    torus(brass, 1.0, .09)
    torus(mat("#3a2a18", rough=.7, bump=.5, grain=30), .885, .03); torus(mat("#3a2a18", rough=.7, bump=.5, grain=30), 1.115, .022)
    rivet = mat("#e0c47e", rough=.25, metal=1.0)
    for i, a, x, y in around(14, 1.0, start=T / 28, rnd=rnd):
        sphere(rivet, (x, y, .075), .042, (1, 1, .7))


def pixel(rnd):
    cols = [mat(c, rough=.45, coat=.2) for c in ("#d8b24c", "#f2d27a", "#b08a2e")]
    blue = mat("#4fc3f7", rough=.4, coat=.3)
    g = .095
    k = int(1.4 / g)
    for ix in range(-k, k + 1):
        for iy in range(-k, k + 1):
            x, y = ix * g, iy * g
            d = math.hypot(x, y)
            if .93 <= d <= 1.085:
                prim("cube", cols[(ix + iy) % 3], (x, y, 0), (g * .47, g * .47, g * .47), size=2)
            elif 1.085 < d <= 1.17 and (abs(ix) <= 1 or abs(iy) <= 1 or abs(abs(ix) - abs(iy)) <= 0 and False):
                prim("cube", blue, (x, y, 0), (g * .47, g * .47, g * .47), size=2)


RINGS = {"canopy": canopy, "christmas": christmas, "winter": winter, "new-year": new_year, "valentines": valentines,
         "black-history": black_history, "spring": spring, "easter": easter, "summer": summer, "fall": fall,
         "halloween": halloween, "veterans": veterans, "thanksgiving": thanksgiving,
         "glass": glass, "plain": plain, "clean": clean, "neon": neon, "cozy": cozy, "village-post": village_post, "pixel": pixel}


def render(kind):
    reset()
    RINGS[kind](random.Random(7))
    bpy.context.scene.render.filepath = os.path.join(OUT, f"ring-{kind}.png")
    bpy.ops.render.render(write_still=True)


if __name__ == "__main__":
    kinds = list(RINGS) if sys.argv[2] == "all" else sys.argv[2].split(",")
    for k in kinds:
        render(k)
        print("ring", k, flush=True)
