"""The finish the streamer picked on 2026-12-23 for props and throwables: they look like the real thing.

Real materials (Blender's Principled shader), three soft lights, no ink line, no flat two-tone paint, no painted-on white
highlights: the light makes the shine. Import this AFTER parts/forms, before building anything:

    from kit import *
    from parts import soft, limb
    from finish import look, base, scene

    scene(512, 1.9)                     # camera a little above; front=True for flat-on
    look(rough=.3, spec=.5, sss=.3, coat=.25, bump=.5, grain=38)   # how the NEXT shape is finished
    soft(root, (0, 0, 0), (.4, .4, .4), "#a82a12", det=7)

look(): rough (0 mirror .. 1 chalk), spec, sss (light going into it: food, skin, leaves), coat (a wet or lacquered layer),
metal (1 for gold, chrome, foil),
bump + grain (surface roughness you can see, and how fine), wet (glossy patches), glow (lit from inside).
Give each shape enough geometry (det 6-7, MOST=7 in the environment) and shape it like the real object: look at a photo.
"""
import os
import bpy
from mathutils import Vector
import math
from kit import reset, lin, mesh, spline, bone
import parts as _parts
_parts.inked = lambda o, w=.016: o
LOOK = {}
BASE = {}


def look(**k):
    """How the next shape is finished: rough, spec, sss, coat, bump, grain (bump scale), wet (0-1: glossy patches)."""
    LOOK.clear(); LOOK.update(k)


def base(**k):
    """The finish of every shape that isn't given its own with look(), until the next scene()."""
    BASE.clear(); BASE.update(k)


def _mat(name, col=None, rough=.55, sss=0.0, coat=0.0, sheen=0.0, attr=False, bump=0, bscale=30, emit=0):
    k = dict(LOOK) or dict(BASE); LOOK.clear()
    m = bpy.data.materials.new(name); m.use_nodes = True; nt = m.node_tree; N, L = nt.nodes.new, nt.links.new
    b = next(n for n in nt.nodes if n.type == 'BSDF_PRINCIPLED')
    if col: b.inputs['Base Color'].default_value = (*lin(col), 1)
    if attr:
        a = N('ShaderNodeAttribute'); a.attribute_name = 'tint'; L(a.outputs['Color'], b.inputs['Base Color'])
    b.inputs['Roughness'].default_value = k.get("rough", .6)
    b.inputs['Specular IOR Level'].default_value = k.get("spec", .3)
    b.inputs['Subsurface Weight'].default_value = k.get("sss", .15)
    b.inputs['Subsurface Radius'].default_value = (.10, .05, .03); b.inputs['Subsurface Scale'].default_value = .2
    b.inputs['Metallic'].default_value = k.get("metal", 0)
    b.inputs['Coat Weight'].default_value = k.get("coat", 0); b.inputs['Coat Roughness'].default_value = .12
    tc = N('ShaderNodeTexCoord')
    if k.get("bump"):
        n = N('ShaderNodeTexNoise'); n.inputs['Scale'].default_value = k.get("grain", 40); n.inputs['Detail'].default_value = 5
        u = N('ShaderNodeBump'); u.inputs['Strength'].default_value = k["bump"]; u.inputs['Distance'].default_value = .02
        L(tc.outputs['Object'], n.inputs['Vector']); L(n.outputs[0], u.inputs['Height']); L(u.outputs[0], b.inputs['Normal'])
    if k.get("wet"):
        n = N('ShaderNodeTexNoise'); n.inputs['Scale'].default_value = 3.5; n.inputs['Detail'].default_value = 3
        r = N('ShaderNodeMapRange'); r.inputs['From Min'].default_value = .42; r.inputs['From Max'].default_value = .62
        r.inputs['To Min'].default_value = k.get("rough", .6); r.inputs['To Max'].default_value = .16
        L(tc.outputs['Object'], n.inputs['Vector']); L(n.outputs[0], r.inputs['Value']); L(r.outputs[0], b.inputs['Roughness'])
    if k.get("glow"):
        b.inputs['Emission Color'].default_value = (*lin(col or "#ffffff"), 1)
        if attr: L(a.outputs['Color'], b.inputs['Emission Color'])
        b.inputs['Emission Strength'].default_value = k["glow"]
    return m


_parts.mat = _mat


def _glow(m, amount):
    b = next(n for n in m.node_tree.nodes if n.type == 'BSDF_PRINCIPLED')
    a = next((n for n in m.node_tree.nodes if n.type == 'ATTRIBUTE'), None)
    if a:
        m.node_tree.links.new(a.outputs['Color'], b.inputs['Emission Color'])
    b.inputs['Emission Strength'].default_value = amount * 3


_parts.glow = _glow


def _tint(c):
    paint = _parts._paint(c)
    return lambda p, n: paint(p)


def turned(par, at, profile, c, seg=96, rows=64, push=None, caps=True):
    """A shape turned on a lathe: profile is (radius, height) points from the bottom up, smoothed; push(angle, t, radius,
    height) -> (radius, height) moves each point (scales, ribs, dents). Closed at both ends."""
    pts = spline([(r, 0, z) for r, z in profile], rows)
    vs, fs = [], []
    for i, q in enumerate(pts):
        for s in range(seg):
            a = s / seg * math.tau
            r, z = max(q.x, 0.0), q.z
            if push:
                r, z = push(a, i / rows, r, z)
            vs.append(Vector((math.cos(a) * r, math.sin(a) * r, z)) + Vector(at))
    for i in range(rows):
        for s in range(seg):
            fs.append([i * seg + s, i * seg + (s + 1) % seg, (i + 1) * seg + (s + 1) % seg, (i + 1) * seg + s])
    if caps:
        fs.append(list(range(seg))[::-1])
        fs.append([rows * seg + s for s in range(seg)])
    return mesh("turned", par, vs, fs, _parts.mat("turned", attr=True), tint=_tint(c))


def sweep(par, pts, rs, c, n=48, seg=24, cross=None, twist=0.0):
    """A tube through pts with radii rs along it; cross(angle, t) scales its section (ridges, a piped star), twist turns
    the section along the way. Flat ends."""
    path = spline(pts, n)
    vs, fs, up = [], [], Vector((0, 1, .001))
    for i, p in enumerate(path):
        t = i / n
        u = t * (len(rs) - 1)
        k = min(int(u), len(rs) - 2)
        rad = rs[k] + (rs[k + 1] - rs[k]) * (u - k)
        d = (path[min(i + 1, n)] - path[max(i - 1, 0)]).normalized()
        x = d.cross(up)
        if x.length < .05:
            x = d.cross(Vector((1, 0, 0)))
        x.normalize()
        y = d.cross(x)
        up = -y
        for s in range(seg):
            a = s / seg * math.tau
            q = rad * (cross(a - twist * t, t) if cross else 1)
            vs.append(p + x * math.cos(a) * q + y * math.sin(a) * q)
    for i in range(n):
        for s in range(seg):
            fs.append([i * seg + s, i * seg + (s + 1) % seg, (i + 1) * seg + (s + 1) % seg, (i + 1) * seg + s])
    fs.append(list(range(seg))[::-1])
    fs.append([n * seg + s for s in range(seg)])
    return mesh("sweep", par, vs, fs, _parts.mat("sweep", attr=True), tint=_tint(c))


def blade(par, at, rot, long, wide, c, edge=None, cup=.15, curl=.0, fold=.08, thick=.012, nu=40, nv=16, twist=0.0):
    """A real leaf or petal growing along +z from at: wide(t) is its half width along its length (0-1), edge(t, side)
    adds lobes or teeth, cup bends it across, curl bends it along, fold creases the midrib. Thin, with both faces."""
    o = bone("blade", par, at)
    o.rotation_euler = rot
    wide = wide if callable(wide) else (lambda t, w=wide: w * math.sin(math.pi * min(1, t * 1.02)) ** .7)
    vs, fs = [], []
    for side in (1, -1):
        for i in range(nu + 1):
            t = i / nu
            w = wide(t)
            for j in range(nv + 1):
                u = j / nv * 2 - 1
                ww = w * (1 + (edge(t, u) if edge and abs(u) > .5 else 0) * (abs(u) - .5) * 2)
                x = u * ww
                y = -cup * (x * x) / max(w, 1e-4) + fold * abs(x) - curl * long * t * t + side * thick * .5 * (1 - u * u) ** .5
                z = t * long
                if twist:
                    ca, sa = math.cos(twist * t), math.sin(twist * t)
                    x, y = x * ca - y * sa, x * sa + y * ca
                vs.append((x, y, z))
    n1 = (nu + 1) * (nv + 1)
    for side in (0, 1):
        for i in range(nu):
            for j in range(nv):
                a = side * n1 + i * (nv + 1) + j
                q = [a, a + 1, a + nv + 2, a + nv + 1]
                fs.append(q if side else q[::-1])
    mesh("blade", o, vs, fs, _parts.mat("blade", attr=True), tint=_tint(c))
    return o


def scene(px, scale, front=False):
    BASE.clear()
    s = reset(px, int(os.environ.get("SAMPLES", "128")))
    s.cycles.use_denoising = True
    s.cycles.max_bounces = 6
    for l in list(bpy.data.lights): bpy.data.lights.remove(l)
    def area(loc, size, power, col):
        l = bpy.data.lights.new("a", "AREA"); l.size = size; l.energy = power; l.color = col
        ob = bpy.data.objects.new("a", l); s.collection.objects.link(ob); ob.location = loc
        ob.rotation_euler = (-Vector(loc)).to_track_quat('-Z', 'Y').to_euler()
    area((-2.6, -3.4, 3.6), 3.2, 430, (1, .96, .9)); area((3.6, -2.6, .4), 4, 120, (.82, .9, 1)); area((1.4, 3, 3), 2.5, 300, (1, .9, .8))
    bg = s.world.node_tree.nodes["Background"]; bg.inputs[0].default_value = (.86, .89, .95, 1); bg.inputs[1].default_value = .5
    cam = s.camera; cam.data.ortho_scale = scale
    cam.location = (0, -10, 0) if front else (0, -10, 3.2)
    cam.rotation_euler = (-cam.location).to_track_quat("-Z", "Y").to_euler()
    return s
