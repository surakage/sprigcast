"""Bigger building blocks shared by whole families of critters: leaves and feathers, wings, glass, a sitting animal,
a four-legged one, a snail."""
from parts import *
from critters import E, _brows, _daisy, _dots, _nose, cheeks, woolly


def squarish(q=4.0):
    """An ellipsoid pushed out towards a box (2 is a ball, more is boxier)."""
    def shape(n, p):
        return p / (abs(n.x) ** q + abs(n.y) ** q + abs(n.z) ** q) ** (1 / q)
    return shape


def oval(x, z, x0, z0, rx, rz):
    """Below 0 inside an ellipse seen from the front."""
    return math.hypot((x - x0) / rx, (z - z0) / rz) - 1


def leaf(par, at, rot, size, c, tip=.8, cup=0.0, w=.013, det=4):
    """A leaf, petal or feather growing up (+z) from at; size (half width, half thickness, length)."""
    o = bone("leaf", par, at)
    o.rotation_euler = rot
    a, t, long = size
    soft(o, (0, 0, long / 2), (a, t, long / 2), c, lambda n, p: Vector((p.x * (1 - tip * max(0, n.z) ** 1.5), p.y - cup * (n.x ** 2 + n.z ** 2), p.z)), det=det, w=w)
    return o


def ring(par, at, rx, ry, r, c, n=56, tilt=0.0, w=.013, emit=0):
    """A band lying flat round a neck or a rim."""
    ps = [(at[0] + math.sin(i / 24 * math.tau) * rx, at[1] - math.cos(i / 24 * math.tau) * ry, at[2] - tilt * math.cos(i / 24 * math.tau)) for i in range(25)]
    return limb(par, ps, [r] * 3, c, n=n, seg=12, w=w, emit=emit)


def beads(par, at, rx, ry, r, cols, n=14, tilt=0.0):
    for i in range(n):
        a = i / n * math.tau
        soft(par, (at[0] + math.sin(a) * rx, at[1] - math.cos(a) * ry, at[2] - tilt * math.cos(a)), (r,) * 3, cols[i % len(cols)], det=3, w=.010)


def glassmat(tint="#cfeaf5", edge="#3c6076", behind=None, rim=.62, shine=.10):
    """Clear glass: a faint light over what's inside, a dark rim, and (behind) a plain colour seen through it."""
    m = bpy.data.materials.new("glass")
    m.use_nodes = True
    nt = m.node_tree
    nt.nodes.clear()
    new, link = nt.nodes.new, nt.links.new
    out, front, both = new("ShaderNodeOutputMaterial"), new("ShaderNodeMixShader"), new("ShaderNodeMixShader")
    through, pale, dark, add = (new(f"ShaderNode{k}") for k in ("BsdfTransparent", "Emission", "Emission", "AddShader"))
    face, over, geo = new("ShaderNodeLayerWeight"), new("ShaderNodeMapRange"), new("ShaderNodeNewGeometry")
    pale.inputs[0].default_value, pale.inputs[1].default_value = (*lin(tint), 1), shine
    dark.inputs[0].default_value = (*lin(edge), 1)
    face.inputs[0].default_value = .5
    over.inputs["From Min"].default_value, over.inputs["From Max"].default_value = (rim, rim + .10) if rim else (2, 3)
    link(through.outputs[0], add.inputs[0])
    link(pale.outputs[0], add.inputs[1])
    link(face.outputs["Facing"], over.inputs["Value"])
    link(over.outputs[0], front.inputs[0])
    link(add.outputs[0], front.inputs[1])
    link(dark.outputs[0], front.inputs[2])
    link(geo.outputs["Backfacing"], both.inputs[0])
    link(front.outputs[0], both.inputs[1])
    if behind:
        b = new("ShaderNodeEmission")
        b.inputs[0].default_value = (*lin(behind), 1)
    else:
        b = new("ShaderNodeBsdfTransparent")
    link(b.outputs[0], both.inputs[2])
    link(both.outputs[0], out.inputs[0])
    return m


def glass(par, loc, r, shape=None, det=5, turn=0.0, **k):
    """turn: how far round its glint sits, for something seen from its side."""
    o = ball("glass", par, loc, r, glassmat(**k), shape, det=det)
    o.visible_shadow = o.visible_diffuse = o.visible_glossy = False
    g = mat("glint", "#ffffff", emit=1.2)
    u, v = math.cos(turn), math.sin(turn)
    at = [((x * u - y * v) * r[0] + loc[0], (x * v + y * u) * r[1] + loc[1], z * r[2] + loc[2])
          for x, y, z in ((-.62, -.66, .30), (-.48, -.70, .52), (-.24, -.72, .68))]
    t = tube("glint", par, at, [.012, .028, .012], g, n=12, seg=8)
    t.visible_shadow = False
    return o


def ear(c, par, s, at, size, col, inner=None, tilt=.3, tip=.45, back=-.06, sway=.14, wave=0.0, dip=.05):
    """An upright ear with a hollow painted front: round (tip 0) to pointed (tip .9)."""
    a, t, h = size
    e = c.bone(f"ear{s}", par, at, (back, s * tilt, 0))

    def paint(p):
        k = lin(col) if isinstance(col, str) else col(p)
        if inner and p.y < 0:
            u = (p.z - h * .82) / (h * .72)
            k = mix(k, inner, step(E * 3, -E * 3, math.hypot(p.x / (a * .62 * (1 - tip * .8 * max(0, u))), u) - 1))
        return k
    soft(e, (0, 0, h * .85), (a, t, h), paint, lambda n, p: Vector((p.x * (1 - tip * max(0, n.z)), p.y + (dip * max(0, 1 - (n.x ** 2 + n.z ** 2) * 1.2) if n.y < 0 else 0), p.z)))
    c.sway(e, sway, s * sway * .5)
    if wave:
        c.wavers.append((e, (0, s, 0), wave, s))
    return e


def floppy(c, par, s, at, size, col, out=.10, wave=.85):
    """An ear that hangs, and swings up to wave."""
    a, t, h = size
    e = c.bone(f"ear{s}", par, at, (0, -s * .10, 0))
    soft(e, (s * out, -.02, -h * .8), (a, t, h), col, lambda n, p: Vector((p.x * (1 - .35 * max(0, n.z)), p.y, p.z)))
    c.sway(e, .08, s * .14)
    c.wavers.append((e, (0, -s, 0), wave, s))
    return e


def feathers(par, s, n, lo, hi, size, cols, y=0.0, grow=.0):
    """A fan of feathers from angle lo to hi (from straight down, outwards), nearest the body first."""
    for i in range(n):
        q = i / max(1, n - 1)
        a = lo + (hi - lo) * q
        k = 1 + grow * q
        leaf(par, (0, y - .012 * i, 0), (0, math.pi - s * a, 0), (size[0] * k, size[1], size[2] * k), cols[i % len(cols)], .35)


def snout(d, w=.50, lo=-.30, hi=.35):
    """Pushes the front of a head out into a muzzle."""
    def shape(n, p):
        p = p.copy()
        p.y -= d * step(.62, 1, max(0, -n.y)) * step(w, 0, abs(n.x)) * step(hi, lo, n.z)
        return p
    return shape


def pear(k=.14):
    return lambda n, p: Vector((p.x * (1 + k * max(0, -n.z)), p.y * (1 + k * max(0, -n.z)), p.z))


def quad(c, r, z, col, leg, leg_c, foot_c, xs=.24, ys=(-.36, .36), foot=(.10, .13, .08), shape=None, long=None):
    """A four-legged body: r its radii (y is its length), z how high its middle is, leg (length, radius)."""
    c.side_yaw, c.front_yaw = 1.05, .62
    b = c.b["hips"]
    b.location.z = z
    soft(b, (0, 0, 0), r, col, shape, det=6)
    for s in (-1, 1):
        for y, ph in ((ys[0], 0), (ys[1], .5)):
            fz = foot[2] * .5
            c.leg(s, b, (s * xs, y, -z + leg[0] + foot[2] * .7 + fz), leg[0], leg[1], leg_c, foot, foot_c, phase=ph, toe=foot[1] * .22, foot_z=fz, hind=ph == .5)
    return b


def snail(shell, skin="#f7c873", pale="#ffe6ad", under="#e39d4e", iris="#5fc25a", dark="#5a3420"):
    c = Critter(1.62, .72, dark)
    c.side_yaw, c.front_yaw = 1.0, .66
    c.wide_eyed = True
    b = c.b["hips"]
    neck = c.bone("neck", b, (0, -.42, .20))
    c.head = "head"

    def ft(n, p):
        z = p.z if p.z > -.10 else -.10 - .02 * (abs(p.z) - .10)
        return Vector((p.x * (1 - .55 * step(.2, 1.1, p.y)) + math.copysign(.055 * step(.02, -.10, z), n.x) * min(1, abs(n.x) * 3), p.y, z + .12))
    sole = c.bone("sole", b, (0, .18, 0))
    soft(sole, (0, 0, 0), (.37, 1.0, .27), lambda p: mix(under, skin, step(.045, .065, p.z)), ft, det=6)
    c.tuck = [(neck, (0, .30, .22)), (sole, (0, .36, .06))]  # (asleep: all of it inside the shell)
    limb(neck, [(0, .30, .08), (0, .02, .12), (0, -.10, .36), (0, -.13, .64)], [.20, .27, .25, .32],
         lambda p: mix(skin, pale, step(E, -E, math.hypot(p.x * 1.05, (p.z - .22) * .55) - .17) * (p.y < -.1)), n=60, seg=40)
    head = c.bone("head", neck, (0, -.15, .74))
    soft(head, (0, 0, 0), (.42, .38, .36), lambda p: cheeks(lin(skin), p, .27, -.055, .095, "#ff8f86", .85), det=6)
    c.mouth(head, -.385, -.075, .12)
    for s in (-1, 1):
        e = c.bone(f"stalk{s}", head, (s * .17, -.04, .26), (0, s * .12, 0))
        e2 = c.bone(f"stalkb{s}", e, (s * .05, -.01, .22))
        limb(e, [(0, 0, -.06), (s * .015, 0, .09), (s * .05, -.01, .23)], [.085, .068, .062], skin, n=14, w=.013)
        limb(e2, [(0, 0, -.02), (s * .015, -.01, .10)], [.062, .066], skin, n=8, w=.013)
        top = c.bone(f"top{s}", e2, (s * .02, 0, .23))
        soft(top, (0, .03, 0), (.185, .15, .19), skin)
        c.eye(top, (0, -.085, 0), .165, s, 0, iris, lines=dark)
        c.sway(e, .22, s * .06, 0, .4)
        c.sway(e2, .28, 0, 0, 1.0)
        c.wavers += [(e, (0, s, 0), .55, s), (e2, (0, s, 0), .60, s)]
    sh = c.bone("shell", b, (0, .36, .30))
    c.sway(sh, -.10)
    shell(c, sh)

    def creeps(bones, step_, stride, beat):
        if step_ is None:
            return
        g, h = math.sin(step_ * math.tau), math.cos(step_ * math.tau)
        bones["hips"].scale = (1 - .05 * g, 1 + .11 * g, 1 - .05 * g)
        bones["neck"].rotation_euler.x += .16 * g
        bones["head"].rotation_euler.x -= .12 * g
        bones["shell"].location.z += .02 * h
    c.creeps = creeps
    c.crown = ("head", (0, 0, .72))
    return c


def bell(rx, ry, drop, waves=7, frill=.075, flare=.10):
    """A sheet hung over a ball, with a wavy hem."""
    def shape(n, p):
        if n.z >= 0:
            return Vector(p)
        a, r = math.atan2(n.x, n.y), math.hypot(n.x, n.y)
        k = min(1.0, r) ** .28 if r > 1e-6 else 0.0
        t = max(0.0, -n.z)
        f = 1 + flare * t + .055 * math.cos(a * waves) * t
        z = -drop * min(1.0, t * 1.25) + (frill * math.cos(a * waves) * step(.55, .85, t) if t < .985 else 0)
        if t > .93:
            z += .22 * step(.93, 1, t)
        return Vector((n.x / max(r, 1e-6) * rx * k * f, n.y / max(r, 1e-6) * ry * k * f, z))
    return shape


def grown(par, at, h, col="#5a9a3c", bend=.05, r=.016):
    """A thin stem."""
    limb(par, [at, (at[0] + bend * .3, at[1], at[2] + h * .5), (at[0] + bend, at[1], at[2] + h)], [r, r, r * .9], col, n=10, seg=8, w=.009)


def smooth(pts, n=6):
    """A closed curve through points."""
    k, out = len(pts), []
    for i in range(k):
        a, b, c, d = (Vector((*pts[(i + j) % k], 0)) for j in (-1, 0, 1, 2))
        for q in range(n):
            u = q / n
            v = .5 * ((2 * b) + (c - a) * u + (2 * a - 5 * b + 4 * c - d) * u * u + (3 * b - a - 3 * c + d) * u ** 3)
            out.append((v.x, v.y))
    return out


def flat(par, at, pts, thick, c, s=1, rot=(0, 0, 0), w=.013, n=6):
    """A flat soft shape through points (drawn for the right side; s -1 mirrors it); c: colour(point, unmirrored x)."""
    o = bone("flat", par, at)
    o.rotation_euler = rot
    q = [(s * x, z) for x, z in smooth(pts, n)]
    paint = c if callable(c) else (lambda p: c)
    outline_shape(o, (0, 0, 0), q if s > 0 else q[::-1], thick, lambda p: paint(Vector((p.x * s, p.y, p.z))), w=w)
    return o


def wing(c, par, s, at, pts, thick, col, amount=.45, yaw=.0, **k):
    w = c.bone(f"wing{s}{len(c.wings)}", par, at, (0, 0, s * yaw))
    flat(w, (0, 0, 0), pts, thick, col, s, **k)
    c.wings.append((w, s, amount))
    return w


def flame(c, par, at, k=1.0, out="#ff8a2b", inside="#ffe37a", lag=0.0):
    f = c.bone(f"flame{len(c.b)}", par, at)

    def lick(n, p):
        u = max(0, n.z)
        return Vector((p.x * (1 - .72 * u ** 1.2) + .05 * k * u * u, p.y * (1 - .72 * u ** 1.2), p.z * (1 + .35 * u)))
    soft(f, (0, 0, .16 * k), (.125 * k, .105 * k, .19 * k), lambda p: mix(inside, out, step(.05, .24, p.z / k)), lick, det=4, emit=.9, w=.012)
    soft(f, (0, -.07 * k, .11 * k), (.062 * k, .05 * k, .10 * k), "#fff6c9", lick, det=3, emit=1.0, w=0)
    c.sway(f, .10, .22, 0, 1.2 + lag)
    return f


def puff(c, par, at, r, eye="#f0a030", n=26, lag=0.0):
    """A dandelion clock: a middle with fine spokes, each with a white tuft."""
    f = c.bone(f"puff{len(c.b)}", par, at)
    soft(f, (0, 0, 0), (r * .22,) * 3, eye, det=3, w=.010)
    stalk, tuft = mat("stalk", "#e9e4d4"), mat("tuft", "#ffffff", emit=.25)
    for d in _dots(n):
        tube("spoke", f, [d * r * .2, d * r * .5, d * r * .9], [.006] * 3, stalk, n=2, seg=5)
        inked(ball("tuft", f, d * r * .92, (r * .13,) * 3, tuft, det=2), .007)
    c.sway(f, .08, .12, 0, lag)
    return f


def crawler(c, parts, lift=.07, slide=.0):
    """Segments that rise one after another as it goes along."""
    def creeps(bones, step_, stride, beat):
        for k, name in enumerate(parts):
            if step_ is not None:
                a = (step_ - k * .17) * math.tau
                bones[name].location.z += lift * max(0.0, math.sin(a))
            else:
                bones[name].location.z += lift * .25 * beat * math.cos(k)
    c.creeps = creeps


def antenna(c, par, s, at, long, col, tip=None, r=.022, tilt=.35, curl=.12, wave=.55, tip_r=.05):
    a = c.bone(f"antenna{s}", par, at, (0, s * tilt, 0))
    limb(a, [(0, 0, 0), (0, 0, long * .55), (s * curl, -.02, long)], [r, r, r], col, n=12, seg=8, w=.010)
    if tip:
        soft(a, (s * curl, -.02, long), (tip_r,) * 3, tip, det=3, w=.010)
    c.sway(a, .10, s * .10, 0, .6)
    if wave:
        c.wavers.append((a, (0, s, 0), wave, s))
    return a
