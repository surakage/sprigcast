"""The Village Critters in 3D, one function each: shapes, colours, bones."""
from parts import *

E = .012  # the soft edge between two painted colours


def cheeks(c, p, x, z, r=.085, col="#ff9fb0", a=.8):
    return mix(c, col, a * step(r, r * .65, math.hypot(abs(p.x) - x, (p.z - z) * 1.25)) * (p.y < 0))


def pilfurr():
    c = Critter(1.78, .66)
    c.reach = 1.12
    G, D, W = "#9aa0bd", "#3a3552", "#ffffff"
    b = c.b["hips"]
    b.location.z = .46
    c.head = "head"
    head = c.bone("head", b, (0, -.02, .42))

    def pear(n, p):
        k = 1 + .20 * max(0, -n.z) - .12 * max(0, n.z)
        return Vector((p.x * k, p.y * k, p.z))
    soft(b, (0, 0, .08), (.35, .31, .40), lambda p: mix(G, "#f3f1fb", step(.235, .215, math.hypot(p.x, (p.z - .02) * .72)) * step(-.03, -.06, p.y)), pear, det=6)

    def hd(n, p):
        k = max(0, -n.z + .1) * abs(n.x)
        p = Vector((p.x * (1 + .13 * k), p.y, p.z))
        p.y -= .12 * step(.62, 1, max(0, -n.y)) * step(.50, 0, abs(n.x)) * step(.42, -.22, n.z)
        return p

    def hc(p):
        x, z = abs(p.x), p.z - .46
        k = lin(G)
        if p.y > 0:
            return k
        k = mix(k, W, step(.05, -.05, math.hypot((x - .27) / .245, (z - .235 + .20 * (x - .27) + .9 * (x - .27) ** 2) / .085) - 1))
        k = mix(k, W, step(E, -E, math.hypot(x * .86, (z + .24) * 1.15) - .27))
        k = mix(k, D, step(.04, -.04, math.hypot((x - .33) / .27, (z + .33 * (x - .25)) / (.195 - .10 * max(0, x - .3))) - 1))
        k = mix(k, D, step(E, -E, x - .05 - .03 * max(0, z)) * step(.10, .13, z) * .9)
        return cheeks(k, p, .36, .205)
    soft(head, (0, 0, .46), (.66, .54, .53), hc, hd, det=6)
    c.eyes2(head, .235, -.455, .475, .165, yaw=.36, lines="#ffffff")
    for s in (-1, 1):
        e = c.bone(f"ear{s}", head, (s * .42, .02, .80), (-.08, s * .45, 0))
        c.sway(e, .16, s * .08)
        soft(e, (0, 0, .09), (.20, .09, .25), lambda p: mix(D if p.z > .225 else G, "#ffb3bd", step(E, -E, math.hypot(p.x / .115, (p.z - .07) / .145) - 1) * (p.y < 0)),
             lambda n, p: Vector((p.x * (1 - .42 * max(0, n.z)), p.y + (.055 * max(0, 1 - (n.x ** 2 + n.z ** 2) * 1.3) if n.y < 0 else 0), p.z)))
        line(head, [(s * .13, -.505, .775), (s * .21, -.49, .785), (s * .30, -.45, .745)], .018, D)
        c.arm(s, b, (s * .27, -.04, .30), .46, [.092, .084, .076], G, "hand", D, .98, cuff=.72)
        c.leg(s, b, (s * .18, 0, -.19), .17, .13, G, (.135, .20, .088), D, foot_z=.04)
    ball("nose", head, (0, -.685, .315), (.082, .055, .058), mat("nose", "#1d141c", rough=.2, coat=1), det=4)
    c.mouth(head, -.655, .215, .10, cat=True)
    t = c.bone("tail", b, (.05, .24, -.14))
    c.sway(t, .10, .06, .28, .8)

    def tc(p):
        k = p.x * .8 + max(0, p.z)
        return mix(G, D, step(-.02, .02, abs((k / .27) % 1 - .5) - .25)) if k < .93 else lin(D)
    limb(t, [(0, 0, 0), (.24, .10, -.04), (.46, .14, .12), (.54, .12, .40), (.46, .08, .68), (.36, .06, .82)], [.10, .17, .205, .205, .165, .09], tc, n=110, seg=30)
    _scarf(b, "#ef3f58", "#fff4ea")
    sk = c.bone("sack", b, (-.26, .30, .22))
    c.sway(sk, 0, .06)
    tan = "#e0a75a"
    soft(sk, (0, .06, .02), (.36, .29, .38), tan, lambda n, p: Vector((p.x * (1 - .35 * max(0, n.z) ** 2), p.y * (1 - .35 * max(0, n.z) ** 2), p.z + .05 * max(0, n.z))) + n * .014 * math.sin(math.atan2(n.x, n.y) * 8) * max(0, n.z + .2))
    c.crown = ("head", (0, 0, .99))
    return c


def _scarf(par, red, dot):
    vs, fs, S, R = [], [], 100, 16
    for i in range(S):
        a = i / S * math.tau
        for j in range(R):
            q = j / R * math.tau
            r = .285 + .085 * math.cos(q)
            vs.append((math.sin(a) * r, -math.cos(a) * r * .92 - .02, .415 + .078 * math.sin(q) - .05 * math.cos(a)))
    for i in range(S):
        for j in range(R):
            fs.append([i * R + j, ((i + 1) % S) * R + j, ((i + 1) % S) * R + (j + 1) % R, i * R + (j + 1) % R])

    def dots(p, n):
        a = math.atan2(p[0], -p[1])
        u = a / .42
        return lin(dot) if math.hypot((u - round(u)) * .15, p[2] - .40 + .05 * math.cos(a)) < .034 else lin(red)
    inked(mesh("scarf", par, vs, fs, mat("scarf", rough=.6, attr=True), tint=dots))
    k = bone("knot", par, (-.13, -.375, .35))
    soft(k, (0, 0, 0), (.072, .055, .062), red, det=4)
    for a in (-.45, .35):
        e = bone("kt", k, (0, 0, -.03))
        e.rotation_euler.y = -a
        soft(e, (0, -.01, -.11), (.075, .026, .13), red, lambda n, p: Vector((p.x * (1 - .55 * max(0, n.z)), p.y, p.z)), det=4)



def _dots(n, seed=0):
    """n places spread evenly over a ball."""
    g = math.pi * (3 - 5 ** .5)
    out = []
    for i in range(n):
        z = 1 - 2 * (i + .5) / n
        r = math.sqrt(1 - z * z)
        out.append(Vector((math.cos(i * g + seed) * r, math.sin(i * g + seed) * r, z)))
    return out


def woolly(n, amount, then=None):
    """A shape covered in soft bumps: wool, fluff."""
    at = _dots(n)
    reach = 2.6 / math.sqrt(n)

    def shape(d, p):
        near = min((d - a).length for a in at) / reach
        p = p + d * amount * max(0.0, 1 - near * near)
        return then(d, p) if then else p
    return shape


def _brows(par, x, y, z, w=.09, tilt=.0, c="#3a2027", r=.017):
    for s in (-1, 1):
        line(par, [(s * (x - w), y - .02, z - tilt), (s * x, y, z + .02), (s * (x + w), y + .045, z - .015 + tilt)], r, c)


def _nose(par, loc, r=(.08, .055, .058), c="#1d141c"):
    ball("nose", par, loc, r, mat("nose", c, rough=.2, coat=1), det=4)


def burrbit():
    c = Critter(1.72, .74, "#4a2c1a")
    c.crown = ("hat", (0, 0, .56))
    b = c.b["hips"]
    b.location.z = .38
    cream, brown = "#ffe3b8", "#9a5f38"

    def bd(n, p):
        k = 1 + .10 * max(0, -n.z)
        p = Vector((p.x * k, p.y * k, p.z))
        p.y -= .09 * step(.70, 1, -n.y) * step(.42, 0, abs(n.x)) * step(.42, 0, abs(n.z + .10))
        return p

    def face(p):
        return -p.y - .10 - .32 * max(0, abs(p.x) - .38)

    def bc(p):
        z = p.z - .28
        k = mix(brown, cream, step(-.008, .012, face(p)))
        k = mix(k, "#fff6e4", step(E, -E, math.hypot(p.x, (z + .17) * 1.05) - .27) * step(.2, .25, -p.y))
        return cheeks(k, p, .43, .18, .10, "#ff9a8f", .85)
    soft(b, (0, 0, .28), (.68, .58, .62), bc, bd, det=6)
    vs, fs, cols, Q = [], [], [], 12
    rnd = random.Random(4)
    for n in _dots(230):
        p = bd(n, Vector((n.x * .68, n.y * .58, n.z * .62))) + Vector((0, 0, .28))
        if face(p) > -.06 or p.z < -.16 or p.z > .84:
            continue
        d = (n + Vector((0, .42, .05))).normalized()
        L = .25 + .03 * rnd.random()
        x = d.cross(Vector((.3, .2, 1))).normalized()
        y = d.cross(x)
        k0 = len(vs)
        prof = ((-.05, .085), (.15, .088), (.45, .070), (.75, .042), (.93, .020), (1, .004))
        for h, w in prof:
            for k in range(Q):
                q = k / Q * math.tau
                vs.append(p + d * L * h + (x * math.cos(q) + y * math.sin(q)) * w)
                cols.append(mix("#7d4526", "#e8a765", step(.30, .95, h)))
        for h in range(len(prof) - 1):
            for k in range(Q):
                fs.append([k0 + h * Q + k, k0 + h * Q + (k + 1) % Q, k0 + h * Q + Q + (k + 1) % Q, k0 + h * Q + Q + k])
        fs.append([k0 + (len(prof) - 1) * Q + k for k in range(Q)])
    o = mesh("quills", b, vs, fs, mat("quill", rough=.5, attr=True, coat=.12))
    tint = o.data.color_attributes.new("tint", "FLOAT_COLOR", "POINT")
    for i, k in enumerate(cols):
        tint.data[i].color = (*k, 1)
    inked(o, .013)
    c.eyes2(b, .225, -.515, .345, .155, yaw=.34)
    _brows(b, .21, -.535, .60, .08, 0, "#7d4526")
    for s in (-1, 1):
        e = c.bone(f"ear{s}", b, (s * .56, -.16, .66), (0, s * .75, 0))
        c.sway(e, .1, s * .12)
        soft(e, (0, 0, .04), (.14, .07, .14), lambda p: mix("#b87848", "#ffb0a4", step(.10, .085, math.hypot(p.x, p.z - .035)) * (p.y < 0)),
             lambda n, p: Vector((p.x, p.y + (.045 * max(0, 1 - (n.x ** 2 + n.z ** 2) * 1.3) if n.y < 0 else 0), p.z)))
        c.arm(s, b, (s * .56, -.22, .12), .40, [.088, .080, .074], cream, "hand", "#ffbe95", .95, cuff=.80, rest=(.34, -.30, .60))
        c.leg(s, b, (s * .24, -.03, -.20), .09, .12, cream, (.135, .19, .082), "#ffbe95", foot_z=.035)
    _nose(b, (0, -.695, .235), (.082, .055, .060), "#33191a")
    c.mouth(b, -.665, .135, .10, cat=True)
    hat = c.bone("hat", b, (0, .02, .68))
    c.sway(hat, 0, .07, 0, .5)

    def hc(p):
        a, th = math.atan2(p.x, p.y), math.acos(max(-1, min(1, p.z / .42)))
        u, v = a * 9 / math.tau, th * 2.6
        near = .5 - max(abs((u + v) % 1 - .5), abs((u - v) % 1 - .5))
        return mix("#c98343", "#8a4f28", step(.075, .05, near) * step(.10, .35, th))
    soft(hat, (0, 0, 0), (.60, .55, .40), hc, lambda n, p: Vector((p.x, p.y, max(p.z, -.02))), det=6)
    limb(hat, [(math.sin(i / 24 * math.tau) * .585, math.cos(i / 24 * math.tau) * .535, 0) for i in range(25)], [.075] * 3, "#a9672f", n=72, seg=14)
    limb(hat, [(0, 0, .37), (.01, 0, .48), (.08, 0, .58)], [.062, .050, .062], "#7a4a26", n=12)
    return c


def lichenail():
    c = Critter(1.62, .72, "#5a3420")
    c.side_yaw, c.front_yaw = 1.0, .66
    c.wide_eyed = True  # its eyes are up on stalks: they stay open when it laughs
    b = c.b["hips"]
    neck = c.bone("neck", b, (0, -.42, .20))
    c.head = "head"
    Y, Y2 = "#f7c873", "#ffe6ad"

    def ft(n, p):
        z = p.z if p.z > -.10 else -.10 - .02 * (abs(p.z) - .10)
        return Vector((p.x * (1 - .55 * step(.2, 1.1, p.y)) + math.copysign(.055 * step(.02, -.10, z), n.x) * min(1, abs(n.x) * 3), p.y, z + .12))
    sole = c.bone("sole", b, (0, .18, 0))
    soft(sole, (0, 0, 0), (.37, 1.0, .27), lambda p: mix("#e39d4e", Y, step(.045, .065, p.z)), ft, det=6)
    c.tuck = [(neck, (0, .30, .22)), (sole, (0, .36, .06))]  # (asleep: all of it inside the shell)
    limb(neck, [(0, .30, .08), (0, .02, .12), (0, -.10, .36), (0, -.13, .64)], [.20, .27, .25, .32],
         lambda p: mix(Y, Y2, step(E, -E, math.hypot(p.x * 1.05, (p.z - .22) * .55) - .17) * (p.y < -.1)), n=60, seg=40)
    head = c.bone("head", neck, (0, -.15, .74))
    soft(head, (0, 0, 0), (.42, .38, .36), lambda p: cheeks(lin(Y), p, .27, -.055, .095, "#ff8f86", .85), det=6)
    c.mouth(head, -.385, -.075, .12)
    for s in (-1, 1):
        e = c.bone(f"stalk{s}", head, (s * .17, -.04, .26), (0, s * .12, 0))
        e2 = c.bone(f"stalkb{s}", e, (s * .05, -.01, .22))
        limb(e, [(0, 0, -.06), (s * .015, 0, .09), (s * .05, -.01, .23)], [.085, .068, .062], Y, n=14, w=.013)
        limb(e2, [(0, 0, -.02), (s * .015, -.01, .10)], [.062, .066], Y, n=8, w=.013)
        top = c.bone(f"top{s}", e2, (s * .02, 0, .23))
        soft(top, (0, .03, 0), (.185, .15, .19), Y)
        c.eye(top, (0, -.085, 0), .165, s, 0, "#5fc25a", lines="#5a3420")
        c.sway(e, .22, s * .06, 0, .4)
        c.sway(e2, .28, 0, 0, 1.0)
        c.wavers += [(e, (0, s, 0), .55, s), (e2, (0, s, 0), .60, s)]
    sh = c.bone("shell", b, (0, .36, .30))
    c.sway(sh, -.10)
    R = .50

    def drip(a):
        return .13 + .075 * math.sin(a * 5 + 1) + .05 * math.sin(a * 9)

    def sc(p):
        y, z = p.y, p.z - .46
        r, a = math.hypot(y, z), math.atan2(z, y)
        k = (r / .135 - a / math.tau) % 1
        edge = step(.13, .09, min(k, 1 - k)) * step(.47, .44, r) * step(.10, .14, abs(p.x))
        q = mix(mix("#d5793b", "#f0a45c", step(.0, .5, r)), "#7c3b1f", edge)
        return mix(q, "#6cc644" if z < drip(a) + .17 else "#8edb5b", step(-E, E, z - drip(a) - .02))

    def ss(n, p):
        z, a, r = p.z, math.atan2(p.z, p.y), math.hypot(p.y, p.z)
        g = step(-.01, .035, z - drip(a) - .02)
        k = (r / .135 - a / math.tau) % 1
        return p + n * (.035 * g - .028 * step(.20, .06, min(k, 1 - k)) * step(.47, .42, r) * (1 - g))
    soft(sh, (0, 0, .46), (.40, R, R), sc, ss, det=6, coat=.35)
    for y, x in ((-.10, -.12), (.20, -.20), (.12, .12)):
        _daisy(c, sh, (x, y, .46 + R * math.sqrt(max(0, 1 - (x / .40) ** 2 - (y / R) ** 2)) + .03), (-y * 1.6, x * 1.8, x * 9))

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


def _daisy(c, par, loc, rot, size=1.0, petal="#ffffff", eye="#ffc22e"):
    f = bone("daisy", par, loc)
    f.rotation_euler = rot
    f.scale = (size,) * 3
    soft(f, (0, 0, .035), (.036, .036, .026), eye, det=3, w=0)
    for k in range(5):
        a = k / 5 * math.tau
        soft(f, (math.cos(a) * .062, math.sin(a) * .062, .022), (.046, .046, .018), petal, det=3, w=.009)


def moplet():
    c = Critter(1.62, .56, "#4a2c1a")
    b = c.b["hips"]
    b.location.z = .62
    fur, face, dark = "#a87a55", "#f6e3c4", "#7a5236"

    def shape(n, p):
        k = 1 + .16 * max(0, -n.z) - .10 * max(0, n.z)
        return Vector((p.x * k, p.y * k, p.z))

    def col(p):
        x, z = abs(p.x), p.z - .13
        k = lin(fur)
        for y0, z0, x0, r in ((.1, -.35, .50, .17), (.2, -.48, -.42, .20)):
            k = mix(k, "#7cc152", step(E, -E, math.hypot(p.x - x0, (p.z - z0) * .9) - r))
        if p.y > 0:
            return k
        k = mix(k, "#c9a27c", step(E, -E, math.hypot(p.x * .8, (z + .55) * 1.35) - .30))
        k = mix(k, face, step(E, -E, math.hypot(x * .92, z * 1.12) - .40))
        k = mix(k, dark, step(E, -E, math.hypot((x - .20 - .12 * (.03 - z)) / .155, (z - .035) / .135) - 1))
        return cheeks(k, p, .34, -.03, .085, "#ff9f95")
    soft(b, (0, 0, 0), (.52, .46, .60), col, shape, det=6)
    c.eyes2(b, .185, -.425, .175, .105, yaw=.35, iris="#3a2415", bead=True, lines="#ffffff")
    _nose(b, (0, -.475, .075), (.070, .045, .045), "#3a2016")
    c.mouth(b, -.475, -.005, .085)
    moss = c.bone("moss", b, (0, -.02, .52))
    soft(moss, (0, 0, 0), (.33, .29, .14), "#7cc152", woolly(16, .05), det=5)
    leaf = c.bone("sprig", moss, (.05, 0, .12))
    limb(leaf, [(0, 0, 0), (.02, 0, .12), (.09, 0, .20)], [.022, .020, .018], "#5a9a3c", n=8, seg=10, w=.012)
    soft(leaf, (.17, 0, .24), (.115, .03, .055), "#8bd45e", lambda n, p: Vector((p.x, p.y, p.z + p.x * .5)), det=4)
    c.sway(leaf, 0, .30, 0, .5)
    for s in (-1, 1):
        c.arm(s, b, (s * .40, -.03, .24), .74, [.125, .110, .100], fur, "claws", None, 1.0, rest=(.40, -.14, .66))
    c.reach = 1.05
    c.crown = ("hips", (0, 0, .72))
    return c


def cinderpup():
    c = Critter(1.62, .70, "#2a2024")
    b = c.b["hips"]
    b.location.z = .40
    fur, dark, pale, hot = "#75676d", "#4e4348", "#f0e4da", "#ff8a2b"
    soft(b, (0, 0, .06), (.46, .40, .42), lambda p: mix(fur, pale, step(E, -E, math.hypot(p.x, (p.z + .02) * .95) - .26) * (p.y < 0)),
         lambda n, p: Vector((p.x * (1 + .12 * max(0, -n.z)), p.y * (1 + .12 * max(0, -n.z)), p.z)), det=6)
    c.head = "head"
    head = c.bone("head", b, (0, -.03, .34))

    def hd(n, p):
        p = p.copy()
        p.y -= .13 * step(.62, 1, max(0, -n.y)) * step(.50, 0, abs(n.x)) * step(.35, -.30, n.z)
        return p

    def hc(p):
        z = p.z - .42
        k = mix(fur, pale, step(E, -E, math.hypot(p.x * .82, (z + .20) * 1.15) - .235) * (p.y < 0))
        return cheeks(k, p, .37, .24, .085, "#ff9f95")
    soft(head, (0, 0, .42), (.60, .52, .50), hc, hd, det=6)
    c.eyes2(head, .225, -.445, .46, .135, yaw=.38, iris="#7a4a2a", lines="#1a1215")
    _brows(head, .22, -.46, .67, .06, 0, "#3a3034")
    _nose(head, (0, -.665, .30), (.085, .058, .058), "#1d1214")
    c.mouth(head, -.640, .195, .10, cat=True)
    for s in (-1, 1):
        e = c.bone(f"ear{s}", head, (s * .46, .0, .72), (0, -s * .10, 0))
        soft(e, (s * .10, -.02, -.28), (.19, .13, .36), lambda p: mix(dark, hot, step(-.40, -.50, p.z)), lambda n, p: Vector((p.x * (1 - .35 * max(0, n.z)), p.y, p.z)))
        c.sway(e, .08, s * .14)
        c.wavers.append((e, (0, -s, 0), .85, s))
        c.leg(s, b, (s * .23, -.10, -.20), .10, .15, fur, (.165, .22, .095), fur, toe=.09, foot_z=.02)
    t = c.bone("tail", b, (.06, .30, -.08))
    limb(t, [(0, 0, 0), (.22, .14, .02), (.42, .14, .20), (.48, .10, .42)], [.11, .115, .10, .07], fur, n=30)
    soft(t, (.49, .09, .52), (.105, .10, .12), lambda p: mix(hot, "#ffd257", step(.56, .46, p.z)), emit=.7)
    c.sway(t, .05, .08, .35, .8)
    c.crown = ("head", (0, 0, .92))
    return c


def puddlepip():
    c = Critter(1.80, .58, "#143a5c")
    b = c.b["hips"]
    b.location.z = .62
    blue, light, deep = "#4db4f2", "#a6dcff", "#2f86cf"

    def drop(n, p):
        u = max(0.0, n.z)
        k = 1 - .62 * u ** 1.5
        return Vector((p.x * k, p.y * k, p.z * (1 + .62 * u ** 3)))

    def col(p):
        k = mix(deep, blue, step(-.55, -.25, p.z + .12 * p.x))
        if p.y < 0:
            k = mix(k, light, step(E, -E, math.hypot(p.x * 1.05, (p.z + .10) * (.80 if p.z > -.1 else 1.0)) - .36))
            k = mix(k, "#d8f1ff", step(.03, -.01, abs(p.x + .24 + .12 * (p.z - .35)) - .035) * step(.20, .24, p.z) * step(.58, .52, p.z))
        return cheeks(k, p, .34, -.13, .08)
    soft(b, (0, 0, 0), (.60, .54, .62), col, drop, det=6, coat=.6, rough=.3)
    limb(b, [(0, 0, .97), (0, 0, 1.06), (.05, 0, 1.12), (.11, 0, 1.08)], [.05, .035, .032, .03], blue, n=14, seg=12, w=.013)
    c.eyes2(b, .19, -.505, .02, .125, yaw=.30, iris="#1f6fb0", lines="#143a5c")
    c.mouth(b, -.545, -.145, .085)
    for s in (-1, 1):
        f = c.bone(f"fin{s}", b, (s * .52, .02, -.02), (0, s * .1, 0))

        def fin(n, p, s=s):
            a = math.atan2(p.z, p.x * s)
            return p * (1 + .13 * math.cos(a * 5) * step(.0, .15, p.x * s))
        soft(f, (s * .15, 0, .07), (.21, .06, .19), "#3d9be0", fin, det=5)
        c.sway(f, 0, s * .20)
        c.wavers.append((f, (0, -s, 0), .75, s))
    t = c.bone("tail", b, (-.10, .36, -.38))
    limb(t, [(0, 0, 0), (-.16, .20, .0), (-.38, .26, .10), (-.56, .22, .26)], [.13, .12, .085, .03], "#3d9be0", n=24)
    c.sway(t, 0, .10, .30, .8)
    c.crown = ("hips", (0, 0, 1.10))
    return c


def crumbun():
    c = Critter(1.80, .66, "#5a3420")
    b = c.b["hips"]
    b.location.z = .56
    crust, light = "#efb75f", "#ffe3a6"

    def col(p):
        k = mix(crust, light, step(.10, -.35, p.z) * .55)
        if p.y < 0:
            k = mix(k, "#fff3d3", step(E, -E, math.hypot(p.x * .85, (p.z + .13) * 1.2) - .20))
        return cheeks(k, p, .38, -.10, .09, "#ff9a8f")
    soft(b, (0, 0, 0), (.66, .56, .54), col, lambda n, p: Vector((p.x * (1 + .06 * max(0, -n.z)), p.y, p.z)), det=6)
    c.eyes2(b, .215, -.505, .06, .115, yaw=.36, iris="#5a2f14", lines="#5a3420")
    soft(b, (0, -.565, -.045), (.045, .03, .032), "#ff9fa8", det=3, w=.011)
    c.mouth(b, -.555, -.13, .075, cat=True)
    for s in (-1, 1):
        e = c.bone(f"ear{s}", b, (s * .20, .02, .46), (-.05, s * .13, 0))
        soft(e, (0, 0, .33), (.135, .085, .38), lambda p: mix(crust, "#fff0c8", step(E * 2, -E * 2, math.hypot(p.x / .075, (p.z - .32) / .27) - 1) * (p.y < 0)),
             lambda n, p: Vector((p.x * (1 - .18 * n.z), p.y + (.045 * max(0, 1 - (n.x ** 2 + n.z ** 2)) if n.y < 0 else 0), p.z)))
        c.sway(e, .22, s * .06)
        c.wavers.append((e, (0, s, 0), .62, s))
        c.leg(s, b, (s * .24, -.08, -.36), .06, .14, crust, (.17, .23, .10), "#e0a04a", toe=.08, foot_z=.02)
    soft(b, (.0, .56, -.18), (.14, .12, .13), "#fff3d3", woolly(14, .025), det=4)
    c.crown = ("hips", (0, 0, .62))
    return c


def hootlet():
    c = Critter(1.50, .66, "#2a2142")
    b = c.b["hips"]
    b.location.z = .66
    p1, p2, pale = "#8f7cc9", "#5a4a94", "#d9cdf5"

    def col(p):
        k = lin(p1)
        if p.y < 0:
            k = mix(k, pale, step(E, -E, math.hypot(p.x * .95, (p.z + .27) * 1.05) - .31))
        return k
    soft(b, (0, 0, 0), (.60, .54, .57), col, woolly(70, .045), det=6)
    for s in (-1, 1):
        soft(b, (s * .22, -.44, .16), (.225, .10, .225), "#f4efff", det=5)
        c.eye(b, (s * .215, -.515, .165), .165, s, .22, "#6a55b8", lines="#2a2142", pupil=.52)
        line(b, [(s * .10, -.52, .47), (s * .22, -.49, .505), (s * .39, -.41, .435)], .034, "#3d3168")
        e = c.bone(f"tuft{s}", b, (s * .36, .0, .46), (0, s * .45, 0))
        soft(e, (0, 0, .10), (.13, .09, .24), p2, lambda n, p: Vector((p.x * (1 - .75 * max(0, n.z)), p.y * (1 - .6 * max(0, n.z)), p.z)))
        c.sway(e, .12, s * .10)
        w = c.bone(f"wing{s}", b, (s * .56, .02, .14), (0, -s * .10, 0))
        soft(w, (s * .06, .0, -.22), (.10, .24, .34), p2, lambda n, p: Vector((p.x, p.y + .10 * max(0, -n.z), p.z)))
        c.wings.append((w, s, 1.9))
        k = c.bone(f"leg{s}", b, (s * .17, -.06, -.52))
        limb(k, [(0, 0, 0), (0, 0, -.09)], [.05, .045], "#ffc14d", n=5, seg=10, w=.012)
        f = c.bone(f"foot{s}", k, (0, 0, -.11))
        for q in (-.055, 0, .055):
            limb(f, [(q * .5, 0, 0), (q * 1.4, -.12, -.005)], [.036, .034], "#ffc14d", n=5, seg=10, w=.012)
        c.legs.append((k, f, 0.0 if s > 0 else .5))
    soft(b, (0, -.60, .05), (.065, .075, .085), "#ffc14d", lambda n, p: Vector((p.x * (1 + .5 * n.z), p.y, p.z)), det=4)
    c.crown = ("hips", (0, 0, .62))
    return c


def sheetling():
    c = Critter(1.70, .58, "#2d2a40")
    b = c.b["hips"]
    b.location.z = .86
    white = "#ffffff"

    def sheet(n, p):
        if n.z >= 0:
            return Vector((p.x, p.y, p.z))
        a = math.atan2(n.x, n.y)
        r = math.hypot(n.x, n.y)
        k = min(1.0, (r + .0) * 1.0) ** .28 if r > 1e-6 else 0.0
        side = Vector((n.x / max(r, 1e-6) * .56 * k, n.y / max(r, 1e-6) * .48 * k, 0))
        t = max(0.0, -n.z)
        flare = 1 + .10 * t + .055 * math.cos(a * 7) * t
        z = -.72 * min(1.0, t * 1.25) + (.075 * math.cos(a * 7) * step(.55, .85, t) if t < .985 else 0)
        if t > .93:
            z += .22 * step(.93, 1, t)
        return Vector((side.x * flare, side.y * flare, z))

    def col(p):
        k = mix("#d5d8f2", white, step(-.70, -.25, p.z))
        if p.y < 0:
            for x0, z0, rx, rz in ((-.17, .13, .085, .125), (.17, .13, .085, .125)):
                pass
        return cheeks(k, p, .30, -.04, .075, "#ffb1c4")
    soft(b, (0, 0, 0), (.56, .48, .58), col, sheet, det=6)
    c.eyes2(b, .17, -.44, .14, .115, yaw=.32, iris="#4a4470", bead=True, lines="#2d2a40")
    soft(b, (0, -.485, -.045), (.05, .03, .068), "#2d2a40", det=4, w=0)
    bow = c.bone("bow", b, (0, -.06, .60))
    for s in (-1, 1):
        soft(bow, (s * .17, 0, .02), (.17, .08, .135), "#ff9ec2", lambda n, p, s=s: Vector((p.x, p.y, p.z * (.55 + .5 * (.5 + .5 * n.x * s)))), det=5)
        c.arm(s, b, (s * .50, -.06, -.08), .24, [.10, .088, .080], white, "nub", None, rest=(.75, -.10))
    soft(bow, (0, -.03, .02), (.070, .075, .075), "#ff6fa3", det=4)
    c.sway(bow, 0, .10)
    q = bone("patch", b, (.27, -.435, -.36))
    q.rotation_euler = (0, .15, .42)
    outline_shape(q, (0, 0, 0), [(-.075, -.075), (.075, -.075), (.075, .075), (-.075, .075)], .02, "#ffb3cc", w=.010)
    for u in ((-1, 1), (1, 1)):
        line(q, [(-.045 * u[0], -.028, -.045), (0, -.030, 0), (.045 * u[0], -.028, .045)], .008, "#c05a86", 6)
    c.crown = ("hips", (0, 0, .76))
    return c


def mushmop():
    c = Critter(1.76, .74, "#4a1f24")
    b = c.b["hips"]
    b.location.z = .30
    cream, red = "#fff0da", "#ef4f4a"

    def col(p):
        return cheeks(mix("#ecd2b4", cream, step(-.10, .15, p.z)), p, .235, .165, .065, "#ffa59b")
    soft(b, (0, 0, .30), (.33, .29, .42), col, lambda n, p: Vector((p.x * (1 + .14 * n.z), p.y * (1 + .14 * n.z), p.z)), det=6)
    c.eyes2(b, .130, -.262, .255, .098, yaw=.28, iris="#6a2f1f", lines="#4a1f24")
    c.mouth(b, -.300, .135, .065)
    cap = c.bone("cap", b, (0, 0, .66))
    c.sway(cap, 0, .07, 0, .5)
    spots = [(Vector(v).normalized(), r) for v, r in (((-.45, -.75, .55), .27), ((.28, -.75, .85), .22), ((.72, -.62, .30), .20), ((-.80, -.35, .15), .18), ((.05, -.95, .22), .17),
                                                      ((-.05, .1, 1), .24), ((.8, .3, .5), .24), ((-.7, .5, .5), .24), ((.1, .9, .5), .26), ((-.95, .1, .5), .15))]

    def capc(p):
        n = Vector((p.x / .68, p.y / .62, max(0, p.z) / .60))
        if p.z < -.03:
            return lin("#ffdcbb")
        n.normalize()
        k = mix("#c93238", red, step(-.02, .18, p.z))
        for d, r in spots:
            k = mix(k, "#fff3df", step(E * 1.5, -E * 1.5, (n - d).length - r))
        return k

    def capd(n, p):
        a = math.atan2(n.x, n.y)
        if n.z < 0:
            return Vector((p.x, p.y, -.075 * min(1, -n.z * 3) + .02 * math.cos(a * 9) * step(0, .2, -n.z) * step(.9, .5, -n.z)))
        return Vector((p.x, p.y, p.z))
    soft(cap, (0, 0, 0), (.68, .62, .60), capc, capd, det=6, coat=.3)
    for s in (-1, 1):
        c.arm(s, b, (s * .29, -.02, .36), .33, [.085, .080, .078], cream, "nub", None, rest=(.50, -.08))
        c.leg(s, b, (s * .14, 0, -.06), .14, .10, cream, (.10, .13, .075), cream, toe=.03, foot_z=.02)
    c.reach = 1.35
    c.crown = ("cap", (0, 0, .60))
    return c


def starmite():
    c = Critter(1.72, .60, "#5a3d10")
    b = c.b["hips"]
    b.location.z = .92
    gold, light, deep = "#ffd447", "#fff0a0", "#f0a92e"
    pts = []
    for i in range(10):
        a, r = i / 10 * math.tau, .80 if i % 2 == 0 else .43
        pts.append((math.sin(a) * r, math.cos(a) * r))
    ring = []
    for i, (x, z) in enumerate(pts):  # round every corner off a little
        (px, pz), (nx, nz) = pts[i - 1], pts[(i + 1) % 10]
        for t in (.22, .08):
            ring.append((x + (px - x) * t, z + (pz - z) * t))
        for t in (.08, .22):
            ring.append((x + (nx - x) * t, z + (nz - z) * t))

    def col(p):
        k = mix(deep, gold, step(-.55, -.25, p.z + .15 * p.x))
        if p.y < 0:
            k = mix(k, light, step(E, -E, math.hypot(p.x, p.z) - .37))
        return cheeks(k, p, .27, -.07, .07, "#ff9f8a")
    outline_shape(b, (0, 0, 0), ring, .30, col)
    c.eyes2(b, .145, -.285, .055, .105, yaw=.12, iris="#7a4a14", lines="#5a3d10")
    c.mouth(b, -.315, -.085, .085, curve=.02)
    for s in (-1, 1):
        c.arm(s, b, (s * .42, 0, -.02), .46, [.050, .046, .046], deep, "hand", gold, .70, rest=(.62, -.06))
        c.leg(s, b, (s * .17, 0, -.42), .33, .062, deep, (.135, .19, .095), gold, toe=.06, foot_z=.06)
    c.reach = 1.15
    c.crown = ("hips", (0, 0, .82))
    return c


def drizzlet():
    c = Critter(1.52, .78, "#232c42")
    b = c.b["hips"]
    b.location.z = .84
    wool, face = "#eef3ff", "#5d6b86"
    soft(b, (0, .06, 0), (.68, .58, .48), lambda p: mix("#b9c6e4", wool, step(-.42, .05, p.z)), woolly(44, .085), det=6)
    c.head = "head"
    head = c.bone("head", b, (0, -.50, .04))

    def hc(p):
        return cheeks(lin(face), p, .20, -.09, .06, "#ff9fb0", .7)
    soft(head, (0, 0, 0), (.33, .24, .37), hc, lambda n, p: Vector((p.x * (1 + .10 * n.z), p.y, p.z)), det=6)
    c.eyes2(head, .135, -.195, .06, .098, yaw=.30, iris="#33405c", lines="#e8eeff")
    c.mouth(head, -.235, -.125, .065, c=None)
    soft(head, (0, .02, .33), (.27, .22, .14), wool, woolly(16, .06), det=5)
    for s in (-1, 1):
        e = c.bone(f"ear{s}", head, (s * .27, .02, .22), (0, s * .30, 0))
        soft(e, (s * .17, -.01, 0), (.20, .07, .095), "#3f4a62")
        c.sway(e, 0, s * .22)
        c.wavers.append((e, (0, -s, 0), .95, s))
        for y, ph in ((-.22, 0), (.30, .5)):
            c.leg(s, b, (s * .28, y, -.36), .36, .085, "#8d9bb8", (.095, .115, .08), "#4a566f", phase=ph, toe=.025, foot_z=.05)
    soft(b, (0, .68, .04), (.14, .12, .13), wool, woolly(10, .04), det=4)
    c.crown = ("hips", (0, 0, .56))
    return c


ALL = {k: v for k, v in list(globals().items()) if callable(v) and getattr(v, "__module__", "") == __name__ and not k.startswith("_")
       and k not in ("cheeks", "woolly")}
