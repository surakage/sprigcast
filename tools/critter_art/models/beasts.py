"""Pepper beasts, hares, pots, hedgehogs, stones, moles, tortoises, fish, otters, crabs, sheep."""
from forms import *
from critters import _brows, _dots, _nose

HOLD = (-.12, -.62, .50)  # both hands in front of the belly


def _spines(par, pts, col, size=(.07, .05, .24), lean=0.0):
    for (x, y, z), rx, ry, k in pts:
        leaf(par, (x, y, z), (rx + lean, ry, 0), tuple(v * k for v in size), col, .9, w=.011)


def salsalamander():
    c = Critter(1.05, .86, "#4a0f10")
    red = "#f04a36"
    b = quad(c, (.26, .58, .21), .42, lambda p: mix(red, "#ff9a7a", step(-.06, -.13, p.z)), (.17, .070), red, red, .19, (-.36, .38), (.095, .125, .06))
    for k, y in enumerate((-.34, -.17, 0, .17, .34)):
        leaf(b, (0, y, .16), (-.25, 0, math.pi / 2), (.085, .04, (.22, .28, .30, .27, .20)[k]), lambda p: mix("#2f7a34", "#8bd45e", step(.05, .26, p.z)), .9)
    c.head = "head"
    head = c.bone("head", b, (0, -.56, .16))
    soft(head, (0, -.04, .06), (.28, .31, .23), lambda p: cheeks(mix(red, "#ff9a7a", step(-.05, -.10, p.z)), p, .20, .0, .055, "#ffb0a0"), snout(.10, .7), det=6, coat=.4)
    c.eyes2(head, .150, -.255, .135, .082, yaw=.45, iris="#7a1a14", lines="#4a0f10")
    c.mouth(head, -.440, -.02, .085)
    cap = c.bone("cap", head, (0, .06, .27))
    soft(cap, (0, 0, 0), (.13, .12, .05), "#5fae48", det=4, w=.012)
    limb(cap, [(0, 0, .02), (0, .02, .12), (0, -.06, .19)], [.034, .028, .032], "#5fae48", n=10, seg=10, w=.012)
    c.sway(cap, .15, .10, 0, .6)
    c.wavers.append((cap, (0, 1, 0), .8, 0))
    t = c.bone("tail", b, (0, .52, .0))
    limb(t, [(0, 0, 0), (0, .20, -.04), (0, .40, .0), (0, .54, .10)], [.15, .115, .07, .025], red, n=24)
    c.sway(t, .06, 0, .32, .8)
    c.crown = ("head", (0, 0, .50))
    return c


def scovillisk():
    c = Critter(1.85, .66, "#4a0f10")
    b = c.b["hips"]
    b.location.z = .56
    red, pale = "#ee3b33", "#ff9a8a"

    def bc(p):
        k = mix("#c42a2a", red, step(-.45, .0, p.z))
        if p.y < 0:
            q = mix(pale, "#e87868", step(.75, .95, math.sin(p.z * 42)))
            k = mix(k, q, step(E, -E, math.hypot(p.x * 1.15, (p.z + .06) * .72) - .235))
        return k
    soft(b, (0, 0, .02), (.44, .40, .50), bc, pear(.16), det=6, coat=.4)
    c.head = "head"
    head = c.bone("head", b, (0, -.05, .46))
    soft(head, (0, 0, .28), (.37, .35, .32), lambda p: cheeks(lin(red), p, .27, .19, .07, "#ff8f86"), snout(.10), det=6, coat=.4)
    c.eyes2(head, .150, -.305, .33, .095, yaw=.34, iris="#7a1a14", lines="#4a0f10")
    for s in (-1, 1):
        ball("nostril", head, (s * .05, -.435, .23), (.016, .010, .013), mat("n", "#4a0f10"), det=2)
    c.mouth(head, -.430, .145, .085)
    for k in range(7):
        a = k / 7 * math.tau
        o = bone("l", head, (0, 0, .53))
        o.rotation_euler = (0, 0, a)
        leaf(o, (0, -.13, 0), (.55, 0, 0), (.085, .035, .17), "#5fae48", .85, w=.011, det=3)
    for x, k, l in ((-.15, .62, 0), (.15, .62, 1), (0, .95, 2)):
        flame(c, head, (x, 0, .54), k, lag=l)
    _spines(b, [((s * .36, .16, z), -.5, s * a, k) for s in (-1, 1) for z, a, k in ((.34, .7, .95), (.10, 1.1, 1.0))], "#5fae48", (.10, .05, .30))
    t = c.bone("tail", b, (.24, .24, -.30), (0, 0, -.25))
    limb(t, [(0, 0, 0), (.24, .08, -.04), (.42, .06, .12), (.40, .02, .36)], [.14, .13, .10, .05], red, n=30)
    c.sway(t, .04, .08, .25, .8)
    for s in (-1, 1):
        c.arm(s, b, (s * .38, -.05, .22), .50, [.115, .100, .090], red, "nub", None, rest=(.36, -.14))
        c.leg(s, b, (s * .18, -.02, -.40), .05, .11, "#c42a2a", (.13, .18, .085), "#c42a2a", toe=.05, foot_z=.02)
    c.crown = ("head", (0, 0, .92))
    return c


def _hare_head(c, head, k=1.0, crust="#f0b45a", pale="#fff0c8"):
    def hc(p):
        z = p.z - .30 * k
        q = mix(crust, pale, step(E, -E, math.hypot(p.x * .85, (z + .13 * k) * 1.25) - .17 * k) * (p.y < 0))
        return cheeks(q, p, .27 * k, .20 * k, .07 * k, "#ff9a8f")
    soft(head, (0, 0, .30 * k), (.39 * k, .36 * k, .34 * k), hc, snout(.05 * k), det=6)
    c.eyes2(head, .150 * k, -.315 * k, .35 * k, .092 * k, yaw=.36, iris="#5a2f14", lines="#5a3420")
    soft(head, (0, -.402 * k, .235 * k), (.038 * k, .026 * k, .028 * k), "#ff8f9f", det=3, w=.010)
    c.mouth(head, -.395 * k, .165 * k, .062 * k, cat=True)
    for s in (-1, 1):
        ear(c, head, s, (s * .16 * k, .02, .54 * k), (.095 * k, .06, .30 * k), crust, pale, .16, .20, sway=.20)


def _crust_marks(p, k, c1, sx=.30):
    """Scored lines, like on a loaf."""
    for z0 in (-.16, .0, .16):
        k = mix(k, c1, step(.020, .010, abs(p.z - z0 - .45 * (abs(p.x) - sx))) * step(sx - .10, sx - .07, abs(p.x)))
    return k


def loafhare():
    c = Critter(1.82, .50, "#5a3420")
    b = c.b["hips"]
    b.location.z = .52
    crust, pale = "#f0b45a", "#fff0c8"

    def col(p):
        k = _crust_marks(p, lin(crust), "#fff0c8", .27)
        return mix(k, pale, step(E, -E, math.hypot(p.x * 1.05, (p.z + .06) * .72) - .205) * (p.y < 0))
    soft(b, (0, 0, .02), (.36, .33, .46), col, pear(.14), det=6)
    c.head = "head"
    _hare_head(c, c.bone("head", b, (0, -.03, .38)), .98)
    for s in (-1, 1):
        c.arm(s, b, (s * .27, -.10, .24), .34, [.080, .074, .070], crust, "nub", None, rest=(-.10, -.55, .55))
        c.leg(s, b, (s * .17, -.05, -.36), .05, .11, crust, (.135, .20, .085), "#e0a04a", toe=.07, foot_z=.02)
    soft(b, (0, .36, -.20), (.11, .10, .11), pale, woolly(14, .02), det=4)
    c.crown = ("head", (0, 0, 1.06))
    return c


def hearthare():
    c = Critter(1.85, .62, "#5a3420")
    b = c.b["hips"]
    b.location.z = .54
    crust, pale = "#f0b45a", "#fff0c8"
    soft(b, (0, 0, .0), (.56, .47, .48), lambda p: _crust_marks(p, lin(crust), "#fff0c8", .46), pear(.06), det=6)
    oven = bone("oven", b, (0, -.44, -.06))
    pts = [(-.20, -.24)] + [(math.cos(a) * -.20, .04 + math.sin(a) * .18) for a in (0, .5, 1.05, 1.57, 2.09, 2.64, 3.14)] + [(.20, -.24)]
    outline_shape(oven, (0, 0, 0), pts, .07, "#8a4f28")
    outline_shape(oven, (0, -.045, 0), [(x * .74, z * .80 - .01) for x, z in pts], .05, lambda p: mix("#ffd257", "#ff7a2b", step(-.16, .10, p.z)), w=0)
    soft(oven, (0, -.095, -.15), (.085, .035, .05), "#c98343", det=3, w=.010)
    c.head = "head"
    _hare_head(c, c.bone("head", b, (0, -.02, .40)), .98)
    st = bone("stack", b, (.42, .10, .36))
    soft(st, (0, 0, .22), (.115, .115, .28), lambda p: mix("#a9672f", "#7a4526", max(step(.018, .008, abs((p.z / .09) % 1 - .5) * .09), step(.016, .008, abs((p.x / .11 + .5 * (math.floor(p.z / .09 + .5) % 2)) % 1 - .5) * .11))), squarish(7), det=5)
    soft(st, (0, 0, .49), (.15, .15, .045), "#8a4f28", squarish(6), det=4)
    for s in (-1, 1):
        c.arm(s, b, (s * .42, -.14, .22), .34, [.085, .078, .074], crust, "nub", None, rest=(-.05, -.55, .45))
        c.leg(s, b, (s * .22, -.05, -.40), .03, .12, crust, (.155, .21, .085), "#e0a04a", toe=.07, foot_z=.02)
    c.crown = ("head", (0, 0, 1.06))
    return c


def _pot(par, prof, col, segs=64, w=.016):
    """A turned pot: (radius, height) down the outside, over the rim and down inside."""
    vs, fs = [], []
    n = 80
    P = spline([(r, z, 0) for r, z in prof], n)
    for q in P:
        for s in range(segs):
            a = s / segs * math.tau
            vs.append((math.sin(a) * q.x, -math.cos(a) * q.x * .92, q.y))
    for i in range(n):
        for s in range(segs):
            fs.append([i * segs + s, (i + 1) * segs + s, (i + 1) * segs + (s + 1) % segs, i * segs + (s + 1) % segs])
    fs.append(list(range(segs))[::-1])
    o = mesh("pot", par, vs, fs, mat("pot", rough=.55, coat=.2, attr=True), tint=lambda p, m: col(p))
    bm = bmesh.new()
    bm.from_mesh(o.data)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(o.data)
    bm.free()
    return inked(o, w)


def _swirl(p, k, x0, z0, r, col):
    d, a = math.hypot(p.x - x0, p.z - z0), math.atan2(p.z - z0, p.x - x0)
    return mix(k, col, step(.018, .008, abs((d / .05 - a / math.tau) % 1 - .5) * .05) * step(r, r - .02, d) * (p.y < 0))


def claypip():
    c = Critter(1.50, .56, "#4a2214")
    b = c.b["hips"]
    b.location.z = .12
    clay, dark = "#e58a62", "#b85f3c"

    def col(p):
        if p.z > .98 and math.hypot(p.x, p.y / .92) < .285:
            return mix("#4a2214", dark, step(1.0, 1.14, p.z))
        k = mix(dark, clay, step(.0, .4, p.z))
        k = _swirl(p, _swirl(p, k, -.30, .36, .14, dark), .33, .80, .13, dark)
        return cheeks(k, p, .30, .46, .07, "#ff8f86")
    _pot(b, [(.20, .0), (.44, .14), (.53, .46), (.44, .80), (.29, .96), (.31, 1.09), (.36, 1.13), (.29, 1.12), (.22, 1.0), (.18, .8)], col)
    c.eyes2(b, .165, -.455, .60, .100, yaw=.30, iris="#5a2414", lines="#4a2214")
    c.mouth(b, -.505, .455, .060)
    for s in (-1, 1):
        c.arm(s, b, (s * .47, -.03, .58), .30, [.085, .080, .076], clay, "nub", None, rest=(.45, -.10, .8))
        c.leg(s, b, (s * .20, 0, .04), .04, .11, dark, (.135, .165, .075), dark, toe=.04, foot_z=.02)
    c.crown = ("hips", (0, 0, 1.22))
    return c


def kilnling():
    c = Critter(1.75, .70, "#4a2214")
    b = c.b["hips"]
    b.location.z = .10
    clay, dark = "#eda06a", "#b85f3c"

    def col(p):
        if p.z > 1.30 and math.hypot(p.x, p.y / .92) < .225:
            return mix("#4a2214", dark, step(1.3, 1.5, p.z))
        a = math.atan2(p.x, -p.y)
        k = mix("#d9824e", clay, step(.0, .4, p.z))
        k = mix(k, "#ffd257", step(.045, .035, abs(p.z - 1.16)))
        zig = .78 + .075 * (abs(((a * 11 / math.tau) % 1) - .5) * 4 - 1)
        k = mix(k, "#3aa7c9", step(.045, .035, abs(p.z - zig)))
        u = (a * 16 / math.tau) % 1 - .5
        k = mix(k, "#ffd257", step(.034, .024, math.hypot(u * .20, p.z - .48)))
        k = mix(k, "#3aa7c9", step(.040, .030, abs(p.z - .22)))
        return cheeks(k, p, .27, .93, .065, "#ff8f86")
    _pot(b, [(.28, .0), (.46, .10), (.60, .48), (.57, .84), (.40, 1.10), (.27, 1.24), (.25, 1.38), (.30, 1.52), (.32, 1.56), (.25, 1.54), (.19, 1.40), (.17, 1.2)], col)
    c.eyes2(b, .150, -.445, 1.03, .095, yaw=.28, iris="#5a2414", lines="#4a2214")
    c.mouth(b, -.545, .90, .080)
    for s in (-1, 1):
        c.arm(s, b, (s * .50, 0, .92), .42, [.085, .080, .076], dark, "nub", None, rest=(.42, -.06, .7))
        c.leg(s, b, (s * .22, 0, .04), .03, .12, dark, (.15, .18, .080), dark, toe=.04, foot_z=.02)
    c.reach = 1.1
    c.crown = ("hips", (0, 0, 1.64))
    return c


def terracolossus():
    c = Critter(1.88, .70, "#4a2214")
    b = c.b["hips"]
    b.location.z = .74
    clay, dark, hot = "#d97a4e", "#a34f2e", "#ffc14d"

    def crack(p, lines):
        d = 9
        for ps in lines:
            for (x0, z0), (x1, z1) in zip(ps, ps[1:]):
                t = max(0, min(1, ((p.x - x0) * (x1 - x0) + (p.z - z0) * (z1 - z0)) / ((x1 - x0) ** 2 + (z1 - z0) ** 2)))
                d = min(d, math.hypot(p.x - x0 - t * (x1 - x0), p.z - z0 - t * (z1 - z0)))
        return step(.030, .016, d) * (p.y < 0)

    def bc(p):
        a = math.atan2(p.x, -p.y)
        k = mix(dark, clay, step(-.35, .05, p.z))
        zig = .22 + .035 * (abs(((a * 13 / math.tau) % 1) - .5) * 4 - 1)
        k = mix(k, "#7fa8a8", step(.030, .020, abs(p.z - zig)))
        return mix(k, hot, crack(p, (((-.24, .06), (-.12, -.06), (-.22, -.20)), ((.10, .02), (.22, -.14), (.14, -.26)))))
    soft(b, (0, 0, 0), (.50, .42, .46), bc, lambda n, p: Vector((p.x * (1 + .14 * n.z), p.y, p.z)) if False else (lambda v: Vector((v.x * (1 + .10 * n.z), v.y, v.z)))(squarish(2.8)(n, p)), det=6)
    c.head = "head"
    head = c.bone("head", b, (0, -.03, .42))

    def hc(p):
        if p.z > .52 and math.hypot(p.x, p.y / .92) < .20:
            return lin("#4a2214")
        return mix(lin(clay), hot, crack(p, (((-.20, .44), (-.12, .36), (-.18, .28)), ((.17, .46), (.11, .40)))))
    _pot(head, [(.18, -.02), (.29, .10), (.335, .28), (.27, .46), (.20, .54), (.235, .63), (.26, .66), (.19, .64), (.15, .52), (.12, .4)], hc)
    c.eyes2(head, .125, -.270, .30, .078, yaw=.30, iris="#ff7a1a", white="#ffe9a8", lines="#ffc14d", pupil=.40)
    c.mouth(head, -.312, .145, .070, curve=.02)
    for s in (-1, 1):
        c.arm(s, b, (s * .50, -.02, .26), .66, [.150, .140, .125], clay, "hand", dark, 1.25, cuff=.90, rest=(.26, -.08, .93))
        c.leg(s, b, (s * .22, 0, -.40), .22, .145, dark, (.155, .19, .085), dark, toe=.04, foot_z=.03)
    c.crown = ("head", (0, 0, .74))
    return c


def _quills(b, bd, r, at, keep, count, L, cols, w=(.085, .088, .070, .042, .020, .004), seed=4, aim=(0, .42, .05)):
    vs, fs, tint_, Q = [], [], [], 12
    rnd = random.Random(seed)
    for n in _dots(count):
        p = bd(n, Vector((n.x * r[0], n.y * r[1], n.z * r[2]))) + Vector(at)
        if not keep(p):
            continue
        d = (n + Vector(aim)).normalized()
        long = L * (1 + .14 * rnd.random())
        x = d.cross(Vector((.3, .2, 1))).normalized()
        y = d.cross(x)
        k0 = len(vs)
        hs = (-.05, .15, .45, .75, .93, 1)
        for h, q in zip(hs, w, strict=True):
            for k in range(Q):
                a = k / Q * math.tau
                vs.append(p + d * long * h + (x * math.cos(a) + y * math.sin(a)) * q)
                tint_.append(mix(cols[0], cols[1], step(.30, .95, h)))
        for h in range(len(hs) - 1):
            for k in range(Q):
                fs.append([k0 + h * Q + k, k0 + h * Q + (k + 1) % Q, k0 + h * Q + Q + (k + 1) % Q, k0 + h * Q + Q + k])
        fs.append([k0 + (len(hs) - 1) * Q + k for k in range(Q)])
    o = mesh("quills", b, vs, fs, mat("quill", rough=.5, attr=True, coat=.12))
    t = o.data.color_attributes.new("tint", "FLOAT_COLOR", "POINT")
    for i, k in enumerate(tint_):
        t.data[i].color = (*k, 1)
    inked(o, .013)


def _acorn_hat(c, par, at, k=1.0, cols=("#a9672f", "#74431f", "#8d5527")):
    hat = c.bone("hat", par, at)

    def hc(p):
        a, th = math.atan2(p.x, p.y), math.acos(max(-1, min(1, p.z / (.42 * k))))
        u, v = a * 9 / math.tau, th * 2.6
        near = .5 - max(abs((u + v) % 1 - .5), abs((u - v) % 1 - .5))
        return mix(cols[0], cols[1], step(.075, .05, near) * step(.10, .35, th))
    soft(hat, (0, 0, 0), (.60 * k, .55 * k, .40 * k), hc, lambda n, p: Vector((p.x, p.y, max(p.z, -.02))), det=6)
    ring(hat, (0, 0, 0), .585 * k, .535 * k, .075 * k, cols[2], n=72)
    limb(hat, [(0, 0, .37 * k), (.01, 0, .48 * k), (.08 * k, 0, .58 * k)], [.062 * k, .050 * k, .062 * k], cols[1], n=12)
    c.sway(hat, 0, .05, 0, .5)
    return hat


def burrguard():
    c = Critter(1.80, .84, "#33200f")
    b = c.b["hips"]
    b.location.z = .44
    cream = "#ffe3b8"

    def bd(n, p):
        p = Vector((p.x * (1 + .10 * max(0, -n.z)), p.y, p.z))
        p.y -= .09 * step(.70, 1, -n.y) * step(.42, 0, abs(n.x)) * step(.42, 0, abs(n.z + .10))
        return p

    def face(p):
        return -p.y - .10 - .32 * max(0, abs(p.x) - .38)

    def bc(p):
        z = p.z - .28
        k = mix("#5d5a5c", cream, step(-.008, .012, face(p)))
        k = mix(k, "#8d8788", step(.36, .40, abs(p.x) + .25 * (z + .1)) * step(.0, .03, face(p)))
        return cheeks(k, p, .30, .14, .08, "#ff9a8f", .85)
    soft(b, (0, 0, .28), (.66, .56, .62), bc, bd, det=6)
    _quills(b, bd, (.66, .56, .62), (0, 0, .28), lambda p: face(p) < -.06 and -.20 < p.z < .92, 170, .36, ("#4a4648", "#a9a4a6"), (.105, .108, .085, .050, .022, .004))
    c.eyes2(b, .205, -.495, .345, .135, yaw=.34, iris="#5a3218", lines="#33200f")
    for s in (-1, 1):
        line(b, [(s * .09, -.600, .455), (s * .20, -.560, .515), (s * .34, -.470, .575)], .028, "#33200f")
        c.arm(s, b, (s * .54, -.24, .10), .42, [.095, .088, .080], "#8d8788", "hand", "#8d8788", 1.0, rest=(.34, -.30, .60))
        c.leg(s, b, (s * .25, -.03, -.24), .10, .125, "#8d8788", (.145, .20, .085), "#7a7476", foot_z=.035)
    _nose(b, (0, -.680, .235), (.082, .055, .060), "#33191a")
    c.mouth(b, -.650, .135, .10)
    _acorn_hat(c, b, (0, .02, .70), 1.02, ("#8f5a30", "#5a3420", "#74431f"))
    c.crown = ("hat", (0, 0, .62))
    return c


def _rocky(c0="#a3a5ad", c1="#7f818b", moss=None):
    def col(p):
        k = mix(c1, c0, step(-.3, .25, p.z))
        k = mix(k, c1, .5 * step(.52, .60, noise.noise(p * 7) * .5 + .5))
        if moss:
            for x, z, r in moss:
                k = mix(k, "#6fb84e", step(.018, -.018, math.hypot(p.x - x, (p.z - z) * 1.3) - r - .02 * math.sin(p.x * 40)))
        return k
    return col


def boulderhog():
    c = Critter(1.80, .82, "#2f2c30")
    b = c.b["hips"]
    b.location.z = .20
    stone = "#a5a09c"
    for x, y, z, r, m in ((-.42, .10, .52, (.40, .42, .34), 1), (.42, .10, .52, (.40, .42, .34), 1), (0, .16, .80, (.42, .42, .36), 1), (0, .30, .46, (.60, .46, .42), 0)):
        soft(b, (x, y, z), r, lambda p, x=x, z=z, r=r, m=m: mix(mix("#7f7b78", stone, step(z - .25, z + .12, p.z)), "#6fb84e", m * step(.0, .03, p.z - z - r[2] * .62 + .04 * math.sin(p.x * 21))), squarish(2.3), det=5)
    soft(b, (0, -.12, .28), (.68, .50, .30), lambda p: mix("#7f7b78", stone, step(.05, .35, p.z)), squarish(2.4), det=6)
    c.head = "head"
    head = c.bone("head", b, (0, -.48, .26))
    soft(head, (0, 0, 0), (.36, .26, .30), lambda p: cheeks(mix("#7a4f33", "#ffe3b8", step(.0, .03, -p.y - .05)), p, .25, -.05, .07, "#ff9a8f"), snout(.10), det=6)
    c.eyes2(head, .140, -.215, .075, .092, yaw=.30, iris="#5a3218", lines="#33200f")
    _nose(head, (0, -.345, -.015), (.062, .044, .046), "#33191a")
    c.mouth(head, -.330, -.095, .075)
    hat = _acorn_hat(c, b, (0, .14, 1.14), .42)
    c.wavers.append((hat, (0, 1, 0), .7, 0))
    for s in (-1, 1):
        for y, ph in ((-.28, 0), (.28, .5)):
            c.leg(s, b, (s * .40, y, .06), .12, .10, "#8a5a3a", (.12, .15, .07), "#7a4f33", phase=ph, toe=.03, foot_z=.03)
    c.crown = ("hat", (0, 0, .30))
    return c


def _moss_brows(b, x, y, z, k=1.0, yaw=.3):
    for s in (-1, 1):
        o = bone("brow", b, (s * x, y, z))
        o.rotation_euler = (0, 0, s * yaw)
        soft(o, (0, 0, 0), (.12 * k, .045 * k, .040 * k), "#6fb84e", woolly(12, .012), det=4, w=.011)


def pebblit():
    c = Critter(1.20, .62, "#33363f")
    b = c.b["hips"]
    b.location.z = .52
    stone = "#c3c7ce"

    def col(p):
        k = mix("#9da2ac", stone, step(-.35, .0, p.z))
        for x, z, r in ((-.30, -.24, .035), (-.20, -.32, .024), (.36, -.22, .034), (.28, -.30, .022), (.46, .12, .026)):
            k = mix(k, "#8a8f99", step(.008, -.008, math.hypot(p.x - x, p.z - z) - r) * (p.y < 0))
        return cheeks(k, p, .37, -.06, .085)
    soft(b, (0, 0, 0), (.58, .50, .43), col, squarish(2.25), det=6, rough=.4, coat=.3)
    c.eyes2(b, .190, -.450, .055, .112, yaw=.32, iris="#4a4f5c", lines="#33363f")
    c.mouth(b, -.505, -.085, .085)
    _moss_brows(b, .20, -.435, .235)
    for s in (-1, 1):
        c.leg(s, b, (s * .24, 0, -.38), .04, .11, "#9da2ac", (.14, .175, .075), "#8a8f99", toe=.04, foot_z=.02)
    c.wavers.append((c.b["tilt"], (0, 1, 0), .16, 0))
    c.crown = ("hips", (0, 0, .50))
    return c


def cairnling():
    c = Critter(1.75, .62, "#33363f")
    b = c.b["hips"]
    b.location.z = .38
    stone = "#c3c7ce"

    def rock(z0, moss):
        def col(p):
            k = mix("#9da2ac", stone, step(z0 - .15, z0 + .06, p.z))
            return mix(k, "#6fb84e", step(.02, -.02, math.hypot(p.x - moss[0], (p.z - moss[1]) * 1.6) - moss[2]) * (p.y < .1)) if moss else k
        return col
    soft(b, (0, 0, 0), (.62, .50, .25), rock(0, (-.32, .12, .16)), squarish(3.4), det=6, rough=.4, coat=.3)
    two = c.bone("two", b, (-.07, 0, .47), (0, .07, 0))
    soft(two, (0, 0, 0), (.47, .42, .27), lambda p: cheeks(rock(0, None)(p), p, .30, -.05, .07), squarish(2.4), det=6, rough=.4, coat=.3)
    c.eyes2(two, .150, -.375, .045, .095, yaw=.30, iris="#4a4f5c", lines="#33363f")
    c.mouth(two, -.420, -.075, .075)
    _moss_brows(two, .16, -.365, .19, .85)
    three = c.bone("three", two, (.13, 0, .43), (0, -.16, 0))
    soft(three, (0, 0, 0), (.35, .31, .17), rock(0, (.08, .13, .11)), squarish(3.6), det=5, rough=.4, coat=.3)
    four = c.bone("four", three, (-.10, 0, .29), (0, .22, 0))
    soft(four, (0, 0, 0), (.19, .18, .15), rock(0, None), squarish(3), det=5, rough=.4, coat=.3)
    c.sway(two, 0, .04, 0, .3)
    c.sway(three, 0, .07, 0, .7)
    c.sway(four, 0, .10, 0, 1.1)
    c.wavers += [(three, (0, 1, 0), .20, 0), (four, (0, 1, 0), .35, 0)]
    for s in (-1, 1):
        c.leg(s, b, (s * .25, 0, -.22), .05, .11, "#9da2ac", (.14, .175, .075), "#8a8f99", toe=.04, foot_z=.02)
    c.crown = ("four", (0, 0, .20))
    return c


def standstone():
    c = Critter(1.88, .42, "#33363f")
    b = c.b["hips"]
    b.location.z = .90
    stone, glow_ = "#b9bec8", "#4fe0c8"

    def rune(p):
        d = 9
        for x, z, s in ((-.16, -.14, 1), (.14, -.10, -1), (-.10, -.42, -1), (.16, -.46, 1), (.02, -.68, 1)):
            for x1, z1 in ((.07 * s, .07), (.07 * s, -.07)):
                t = max(0, min(1, ((p.x - x) * -x1 + (p.z - z) * z1) / (x1 * x1 + z1 * z1)))
                d = min(d, math.hypot(p.x - x + x1 * t, p.z - z - z1 * t))
        return d

    def col(p):
        k = mix("#8f95a1", stone, step(-.8, -.1, p.z))
        k = mix(k, "#6fb84e", max(step(.0, .03, p.z - .80 + .05 * math.sin(p.x * 17)), step(.02, -.02, math.hypot(p.x + .36, (p.z + .62) * .7) - .15)))
        if p.y < 0:
            k = mix(k, glow_, step(.026, .014, rune(p)))
        return cheeks(k, p, .23, .32, .055)
    soft(b, (0, 0, 0), (.40, .33, .92), col, lambda n, p: (lambda v: Vector((v.x * (1 - .22 * step(.2, .9, v.z)), v.y * (1 - .15 * step(.2, .9, v.z)), v.z)))(squarish(4.2)(n, p)), det=6, rough=.45, coat=.25)
    c.eyes2(b, .125, -.300, .43, .085, yaw=.18, iris="#2f8a7f", lines="#33363f")
    c.mouth(b, -.330, .315, .070)
    _moss_brows(b, .14, -.315, .57, .85, .1)
    c.wavers.append((c.b["tilt"], (0, 1, 0), .14, 0))
    c.crown = ("hips", (0, 0, .98))
    return c


def _mole(c, z=.50, w=.62, h=.46):
    b = c.b["hips"]
    b.location.z = z
    fur, pink = "#6f5f66", "#ffb3bd"

    def col(p):
        k = mix("#54464d", fur, step(-h * .8, .0, p.z))
        return cheeks(k, p, w * .58, -.02, .08, "#e07a92", .8)
    soft(b, (0, 0, 0), (w, .52, h), col, lambda n, p: snout(.06)(n, squarish(2.3)(n, p)), det=6)
    ring_ = bone("geode", b, (0, -.565, .05))
    ring_.rotation_euler = (math.pi / 2, 0, 0)
    limb(ring_, [(math.sin(i / 20 * math.tau) * .125, math.cos(i / 20 * math.tau) * .125, 0) for i in range(21)], [.034] * 2, "#a89e94", n=44, seg=12, w=.011)
    gem = bone("gem", b, (0, -.575, .05))

    def facet(p):
        a = math.atan2(p.x, p.z)
        k = mix("#8a52e0", "#d9b8ff", .5 + .5 * math.cos(math.floor(a / (math.pi / 3)) * 2.4))
        return mix(k, "#ffffff", step(.02, .006, min(abs(math.sin(a * 3)) * math.hypot(p.x, p.z), 1)) * .7)
    soft(gem, (0, 0, 0), (.112, .05, .112), facet, det=5, w=0, emit=.25, coat=.8, rough=.15)
    c.eyes2(b, .27, -.475, .17, .085, yaw=.36, iris="#2a1a2a", bead=True, lines="#f0dfe6")
    c.mouth(b, -.560, -.155, .085)
    for s in (-1, 1):
        c.arm(s, b, (s * w * .78, -.18, .02), .34, [.105, .098, .092], pink, "hand", pink, 1.15, rest=(.34, -.62, .45))
        c.leg(s, b, (s * .24, -.06, -h * .86), .02, .10, pink, (.14, .18, .070), pink, toe=.07, foot_z=.02)
    return b


def _crystal(par, at, rot, r, h, w=.012):
    """A six-sided crystal with a point."""
    o = bone("crystal", par, at)
    o.rotation_euler = rot
    vs = [(math.sin(k * math.pi / 3) * r * q, math.cos(k * math.pi / 3) * r * q, z) for q, z in ((.80, 0), (1, h * .68)) for k in range(6)] + [(0, 0, h)]
    fs = [[k, (k + 1) % 6, 6 + (k + 1) % 6, 6 + k] for k in range(6)] + [[6 + k, 6 + (k + 1) % 6, 12] for k in range(6)] + [list(range(6))]
    cols = ("#8a52e0", "#a673f0", "#d9b8ff", "#b98af7", "#8a52e0", "#c9a0ff")
    m = mat("cr", rough=.15, coat=.8, attr=True)
    glow(m, .22)
    ob = mesh("crystal", o, [vs[i] for f in fs for i in f], [], m, smooth=False)
    me, n, faces = ob.data, 0, []
    for f in fs:
        faces.append(list(range(n, n + len(f)))[::-1])
        n += len(f)
    me.clear_geometry()
    me.from_pydata([vs[i] for f in fs for i in f], [], faces)
    t = me.color_attributes.new("tint", "FLOAT_COLOR", "POINT")
    n = 0
    for j, f in enumerate(fs):
        for _ in f:
            t.data[n].color = (*lin(cols[(j * 5 + 1) % 6]), 1)
            n += 1
    shell = mesh("crystal", o, vs, fs, inkmat(), smooth=False)
    bm = bmesh.new()
    bm.from_mesh(shell.data)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    for v in bm.verts:
        q = Vector((v.co.x, v.co.y, 0))
        v.co += (q.normalized() * w * 1.3 if q.length > 1e-6 else Vector((0, 0, w * 2)))
    bmesh.ops.reverse_faces(bm, faces=bm.faces)
    bm.to_mesh(shell.data)
    bm.free()
    return o


def geodig():
    c = Critter(1.15, .68, "#2a1a22")
    b = _mole(c)
    c.crown = ("hips", (0, 0, .54))
    return c


def amethole():
    c = Critter(1.75, .74, "#2a1a22")
    b = _mole(c, .54, .66, .50)
    top = c.bone("top", b, (0, .10, .30))
    for x, a, r, h in ((-.40, -.80, .095, .52), (.40, .80, .095, .52), (-.22, -.38, .115, .72), (.22, .38, .115, .72), (0, 0, .13, .88)):
        _crystal(top, (x, 0, .02 if x else .06), (0, a, 0), r, h)
    c.sway(top, .03, .03)
    c.crown = ("top", (0, 0, 1.0))
    return c


def cavernking():
    c = Critter(1.80, .74, "#2a1a22")
    b = _mole(c, .50, .66, .46)
    arch = c.bone("arch", b, (0, .16, .28))
    pts = [(math.cos(a) * .58, .30 + math.sin(a) * .62) for a in (math.pi * k / 14 for k in range(15))]
    limb(arch, [(.52, 0, -.10)] + [(x * .90, 0, z * .92) for x, z in pts] + [(-.52, 0, -.10)], [.19] * 3,
         lambda p: mix(mix("#7f7b80", "#a8a4aa", step(-.1, .6, p.z)), "#6fb84e", step(.0, .03, p.z - .90 + .06 * math.sin(p.x * 15))), n=70, seg=28)
    soft(arch, (0, .10, .30), (.42, .10, .46), "#2f2436", det=5, w=0)
    for x, a, r, h in ((-.16, -.35, .07, .36), (.16, .35, .07, .36), (0, 0, .085, .50)):
        _crystal(arch, (x, -.06, .10), (0, a, 0), r, h, .010)
    c.sway(arch, .02, .02)
    c.crown = ("arch", (0, 0, 1.16))
    return c


def _tort(c, shell, z=.44, body=(.42, .52, .16), legs=(.20, .095), ys=(-.34, .34), xs=.28):
    green, pale = "#9fcf68", "#d3eda0"
    b = quad(c, body, z, lambda p: mix(pale, green, step(-.06, .02, p.z)), legs, green, "#8bbd55", xs, ys, (.115, .14, .070))
    neck = c.bone("neck", b, (0, -.46, .06))
    limb(neck, [(0, .10, -.02), (0, -.06, .04), (0, -.16, .14)], [.12, .115, .12], green, n=14, seg=18)
    c.head = "head"
    head = c.bone("head", neck, (0, -.20, .20))
    soft(head, (0, -.03, .02), (.25, .26, .22), lambda p: cheeks(mix(pale, green, step(-.12, -.05, p.z)), p, .175, -.04, .05), snout(.05), det=6)
    c.eyes2(head, .130, -.205, .065, .082, yaw=.42, iris="#3f5a1c", lines="#2f3a1c")
    c.mouth(head, -.325, -.07, .070)
    t = c.bone("tail", b, (0, .50, .0))
    limb(t, [(0, 0, 0), (0, .14, -.02), (0, .24, .02)], [.06, .045, .02], green, n=10, seg=12)
    c.sway(t, 0, 0, .35, .8)
    c.sway(neck, .06, 0, .05, .5)
    c.wavers.append((neck, (0, 1, 0), .28, 0))
    shell(b)
    c.tuck, c.settle = [(neck, (0, -.16, .04)), (t, (0, .20, 0)), *((leg, None) for leg, _f, _p in c.legs)], z - .15
    return b


def _cobbles(par, at, r, n=60):
    """A dome of round stones."""
    at_ = _dots(n)

    def col(p):
        d = Vector((p.x / r[0], p.y / r[1], max(0, p.z) / r[2]))
        if d.length < 1e-6:
            return lin("#5d5f59")
        d.normalize()
        q = sorted((d - a).length for a in at_)[:2]
        return mix("#5d5f59", mix("#96988f", "#b9bbb0", step(.0, .8, d.z)), step(.02, .07, q[1] - q[0]))

    def bump(d, p):
        q = sorted((d - a).length for a in at_)[:2]
        v = Vector((p.x, p.y, max(p.z, -.05 * r[2])))
        return v + d * .03 * step(.02, .16, q[1] - q[0]) * (d.z > 0)
    return soft(par, at, r, lambda p: col(p - Vector(at)), bump, det=6)


def cobbletort():
    c = Critter(1.10, .80, "#2f3428")

    def shell(b):
        _cobbles(b, (0, .02, .06), (.54, .62, .50), 54)
        ring(b, (0, .02, .06), .53, .61, .060, "#7f8178", n=60)
    _tort(c, shell)
    c.crown = ("hips", (0, 0, .66))
    return c


def bridgetort():
    c = Critter(1.30, .84, "#2f3428")
    c.side_yaw, c.front_yaw = 1.15, .80
    b = c.b["hips"]
    b.location.z = .78
    green, pale = "#9fcf68", "#d3eda0"

    def stones(p):
        a = math.atan2(p.z + .30, p.y)
        q = abs((a * 11 / math.pi) % 1 - .5)
        k = mix("#8f9188", "#b9bbb0", step(-.1, .5, p.z))
        return mix(k, "#5d5f59", step(.47, .49, .5 - q + .47 - .0) * 0 + step(.06, .03, .5 - q))
    arch = [(0, math.cos(a) * .56, -.30 + math.sin(a) * .62) for a in (math.pi * k / 16 for k in range(17))]
    for x in (-.20, 0, .20):
        limb(b, [(x, .56, -.34)] + [(x, y, z) for _, y, z in arch] + [(x, -.56, -.34)], [.17] * 2, stones, n=70, seg=22, w=.016 if x else 0)
    for x, y, z in ((.18, -.05, .46), (-.2, .3, .36)):
        soft(b, (x, y, z), (.14, .16, .05), "#6fb84e", woolly(10, .02), det=4, w=.011)
    for s in (-1, 1):
        for y, ph in ((-.52, 0), (.52, .5)):
            c.leg(s, b, (s * .19, y, -.36), .26, .110, green, (.125, .15, .075), "#8bbd55", phase=ph, toe=.03, foot_z=.03)
    neck = c.bone("neck", b, (0, -.60, .02))
    limb(neck, [(0, .10, -.06), (0, -.10, .02), (0, -.18, .14)], [.12, .115, .12], green, n=14, seg=18)
    c.head = "head"
    head = c.bone("head", neck, (0, -.22, .20))
    soft(head, (0, -.03, .02), (.25, .26, .22), lambda p: cheeks(mix(pale, green, step(-.12, -.05, p.z)), p, .175, -.04, .05), snout(.05), det=6)
    c.eyes2(head, .130, -.205, .065, .082, yaw=.42, iris="#3f5a1c", lines="#2f3a1c")
    c.mouth(head, -.325, -.07, .070)
    c.sway(neck, .06, 0, .05, .5)
    c.wavers.append((neck, (0, 1, 0), .28, 0))
    c.crown = ("head", (0, 0, .34))
    return c


def castletort():
    c = Critter(1.70, .80, "#2f3428")

    def shell(b):
        _cobbles(b, (0, .02, .06), (.52, .60, .34), 54)
        ring(b, (0, .02, .06), .51, .59, .060, "#7f8178", n=60)
        k = c.bone("castle", b, (0, .04, .36))
        c.sway(k, .02, .02)

        def wall(p):
            q = max(step(.016, .006, abs((p.z / .11) % 1 - .5) * .11), step(.014, .006, abs((math.atan2(p.x, p.y) * 2.2 + .5 * (math.floor(p.z / .11 + .5) % 2)) % 1 - .5) * .10))
            return mix("#b9bfcb", "#8d93a1", q * .7)
        for x, y, h, r in ((-.27, -.20, .52, .125), (.27, -.20, .52, .125), (-.27, .24, .52, .125), (.27, .24, .52, .125), (0, .02, .82, .16)):
            limb(k, [(x, y, -.10), (x, y, h)], [r, r], wall, n=20, seg=28)
            for q in range(6):
                a = q / 6 * math.tau
                soft(k, (x + math.sin(a) * r * .82, y + math.cos(a) * r * .82, h + r * .75), (.045, .045, .062), "#cfd4de", squarish(4), det=3, w=.010)
            soft(k, (x, y - r * .92, h * .72), (.030, .02, .055), "#3a4152", det=3, w=0)
        soft(k, (0, -.20, .10), (.27, .07, .20), wall, squarish(5), det=5)
        soft(k, (0, -.275, .04), (.075, .02, .12), "#5a3420", det=4, w=.010)
        for x, y, z in ((0, .02, .95), (-.27, -.20, .62), (.27, -.20, .62)):
            limb(k, [(x, y, z), (x, y, z + .20)], [.010, .010], "#5a4a3a", n=3, seg=6, w=.007)
            flat(k, (x, y, z + .15), [(0, .055), (.12, .0), (0, -.055)], .012, "#ff6f6f", w=.008, n=2)
    _tort(c, shell)
    c.crown = ("castle", (0, 0, 1.20))
    return c


def _fish(c, par, k=1.0, col="#ff9f56", pale="#ffd9a8"):
    """A little fish swimming along -y."""
    soft(par, (0, 0, 0), (.17 * k, .30 * k, .20 * k), lambda p: mix(col, pale, step(-.02, -.10, p.z / k)), lambda n, p: Vector((p.x * (1 - .3 * max(0, n.y)), p.y, p.z * (1 - .35 * max(0, n.y)))), det=5, w=.013)
    t = c.bone("tailfin", par, (0, .27 * k, 0))
    for a in (-.65, .65):
        leaf(t, (0, 0, 0), (-math.pi / 2 + a, 0, 0), (.035 * k, .075 * k, .24 * k), "#ff7a45", .2, w=.011)
    c.sway(t, 0, 0, .45, .8)
    return t


def bubblit():
    c = Critter(1.75, .56, "#143a5c")
    c.side_yaw, c.front_yaw = 1.0, .85
    b = c.b["hips"]
    b.location.z = 1.18
    fish = c.bone("fish", b, (0, 0, -.02))
    _fish(c, fish, 1.10)
    c.eyes2(fish, .125, -.235, .045, .082, yaw=.62, iris="#7a3a14", lines="#143a5c")
    c.mouth(fish, -.335, -.055, .045)
    for s in (-1, 1):
        f = c.bone(f"fin{s}", fish, (s * .17, .0, -.05), (0, 0, 0))
        leaf(f, (0, 0, 0), (-.6, s * 1.9, 0), (.06, .02, .17), "#ff7a45", .3, w=.010)
        c.sway(f, 0, s * .25, 0, .4)
        c.wavers.append((f, (0, -s, 0), 1.1, s))
    leaf(fish, (0, .02, .17), (-.7, 0, math.pi * 0), (.03, .07, .17), "#ff7a45", .5, w=.010)
    c.sway(fish, 0, 0, .08, .2)
    glass(b, (0, 0, 0), (.56, .56, .56), edge="#bfe9ff", rim=.70, shine=.05, turn=-.9)
    soft(b, (-.05, -.40, -.26), (.045, .045, .045), "#ffffff", det=3, w=0, emit=.5)
    c.crown = ("hips", (0, 0, .64))
    return c


def bubblefin():
    c = Critter(1.45, .84, "#143a5c")
    c.side_yaw, c.front_yaw = 1.05, .72
    b = c.b["hips"]
    b.location.z = .66
    col, pale = "#ffab63", "#ffe0b8"

    def bc(p):
        k = mix(pale, col, step(-.12, .02, p.z))
        return mix(k, "#ee8a45", step(.022, .010, abs((p.y * 1.0 + .10 * math.cos(p.z * 5)) % .19 - .095)) * step(-.15, .05, p.y) * step(.45, .35, abs(p.z)) * .7)
    soft(b, (0, .06, 0), (.30, .58, .33), bc, lambda n, p: Vector((p.x * (1 - .25 * max(0, n.y)), p.y, p.z * (1 - .30 * max(0, n.y)))), det=6)
    c.head = "head"
    head = c.bone("head", b, (0, -.42, .14))
    soft(head, (0, .0, 0), (.27, .30, .25), lambda p: cheeks(mix(pale, col, step(-.10, .0, p.z)), p, .19, -.05, .055), det=6)
    c.eyes2(head, .140, -.245, .065, .090, yaw=.42, iris="#7a3a14", lines="#143a5c")
    c.mouth(head, -.300, -.075, .070)
    glass(head, (0, -.02, .02), (.41, .41, .41), edge="#5fb3d9", rim=.66, shine=.08, turn=-.9)
    t = c.bone("tail", b, (0, .60, .02))
    for a in (-.6, .6):
        leaf(t, (0, 0, 0), (-math.pi / 2 + a, 0, 0), (.05, .13, .36), "#ff8a45", .2)
    c.sway(t, 0, 0, .40, .8)
    fin = c.bone("fin", b, (0, .10, .28))
    leaf(fin, (0, 0, 0), (-.65, 0, 0), (.04, .16, .26), "#ff8a45", .5)
    c.sway(fin, 0, .15)
    c.wavers.append((fin, (0, 1, 0), .5, 0))
    for s in (-1, 1):
        for y, ph in ((-.18, 0), (.24, .5)):
            c.leg(s, b, (s * .15, y, -.24), .24, .062, "#ff8a45", (.13, .17, .045), "#ff8a45", phase=ph, toe=.07, foot_z=.05)
    c.crown = ("head", (0, 0, .50))
    return c


def cloudbreach():
    c = Critter(1.45, .84, "#14305c")
    c.side_yaw, c.front_yaw = 1.05, .75
    b = c.b["hips"]
    b.location.z = .82
    blue, pale = "#7cc0f2", "#eaf6ff"

    def bd(n, p):
        t = max(0, n.y)
        return Vector((p.x * (1 - .55 * t ** 1.5), p.y, p.z * (1 - .55 * t ** 1.5) + .16 * t * t))
    soft(b, (0, 0, 0), (.42, .74, .39), lambda p: cheeks(mix(mix(pale, "#cfe4f5", step(.6, .9, math.sin(p.x * 38)) * step(.0, -.1, p.y)), blue, step(-.12, -.08, p.z - .10 * max(0, p.y))), p, .33, -.02, .065), bd, det=6, coat=.4)
    c.eyes2(b, .27, -.555, .055, .085, yaw=.62, iris="#1f6fb0", lines="#14305c")
    c.mouth(b, -.745, -.055, .12)
    t = c.bone("tail", b, (0, .70, .18))
    limb(t, [(0, -.10, -.02), (0, .06, .06), (0, .16, .16)], [.13, .09, .07], blue, n=10)
    for s in (-1, 1):
        leaf(t, (0, .14, .16), (-.9, s * .85, 0), (.13, .045, .34), blue, .5)
    c.sway(t, .22, 0, .05, .8)
    for s in (-1, 1):
        f = c.bone(f"fin{s}", b, (s * .36, -.14, -.16), (0, -s * .35, 0))
        leaf(f, (0, 0, 0), (-.45, s * 2.1, 0), (.12, .04, .40), "#5fa8de", .45)
        c.sway(f, .06, s * .18, 0, .4)
        c.wavers.append((f, (0, -s, 0), .95, s))
    sp = c.bone("spout", b, (0, -.10, .37))
    for a in (-.75, 0, .75):
        limb(sp, [(0, 0, 0), (a * .10, 0, .14), (a * .26, 0, .17 if a else .22)], [.020, .024, .026], "#eaf9ff", n=10, seg=8, w=.009)
    c.sway(sp, .05, .15, 0, .5)
    for x, y, r in ((-.2, -.3, .13), (0, -.38, .15), (.2, -.28, .13), (.1, -.1, .14), (-.12, -.08, .14)):
        soft(b, (x, y, -.44), (r * 1.2, r * 1.2, r * .75), "#ffffff", det=4, w=.012)
    c.crown = ("hips", (0, 0, .66))
    return c


def _otter(c, stern=False, w=1.0):
    b = c.b["hips"]
    b.location.z = .52
    fur, pale, dark = "#8f5e3c", "#f0d9b8", "#6d4429"
    soft(b, (0, 0, .06), (.40 * w, .37, .50), lambda p: mix(fur, pale, step(E, -E, math.hypot(p.x / w * 1.0, (p.z + .06) * .72) - .235) * (p.y < 0)), pear(.12), det=6)
    c.head = "head"
    head = c.bone("head", b, (0, -.03, .46))

    def hc(p):
        z = p.z - .32
        k = mix(fur, pale, step(E, -E, math.hypot(p.x * .90, (z + .17) * 1.15) - .20) * (p.y < 0))
        return cheeks(k, p, .32, .22, .07)
    soft(head, (0, 0, .32), (.43, .40, .38), hc, snout(.12), det=6)
    c.eyes2(head, .165, -.345, .39, .100, yaw=.36, iris="#4a2c1a", lines="#2e1a12")
    if stern:
        for s in (-1, 1):
            line(head, [(s * .07, -.42, .50), (s * .16, -.40, .545), (s * .28, -.34, .59)], .024, "#2e1a12")["brow"] = s
    _nose(head, (0, -.515, .245), (.075, .052, .050))
    c.mouth(head, -.505, .155, .085, cat=True)
    for s in (-1, 1):
        ear(c, head, s, (s * .30, .04, .56), (.095, .06, .08), fur, "#d9a58a", .5, .0)
        for z in (0, -.06):
            line(head, [(s * .20, -.44, .22 + z), (s * .44, -.45, .24 + z * 1.6)], .008, "#2e1a12", 6)
        c.leg(s, b, (s * .19 * w, -.04, -.40), .04, .125, fur, (.145, .20, .080), dark, foot_z=.02)
    return b


def pebblotter():
    c = Critter(1.82, .58, "#2e1a12")
    b = _otter(c)
    soft(b, (0, -.43, .04), (.165, .10, .125), "#b9bec8", det=5, rough=.35, coat=.4)
    for s in (-1, 1):
        c.arm(s, b, (s * .33, -.10, .28), .42, [.095, .088, .080], "#8f5e3c", "nub", None, rest=(-.30, -.72, .52))
    t = c.bone("tail", b, (.20, .22, -.36), (0, 0, -.2))
    limb(t, [(0, 0, 0), (.24, .08, -.02), (.44, .08, .08), (.58, .06, .24)], [.12, .115, .09, .035], "#8f5e3c", n=26)
    c.sway(t, .04, .08, .25, .8)
    c.crown = ("head", (0, 0, .80))
    return c


def weirwarden():
    c = Critter(1.85, .62, "#2e1a12")
    b = _otter(c, True, 1.12)
    for s in (-1, 1):
        c.arm(s, b, (s * .38, -.08, .30), .50, [.115, .105, .095], "#8f5e3c", "hand", "#6d4429", 1.05, cuff=.92, rest=(.24, -.22, .82))
    t = c.bone("tail", b, (.26, .20, -.38), (0, 0, -.15))

    def paddle(p):
        u, v = (p.x + p.z) * 9, (p.x - p.z) * 9
        return mix("#6d4429", "#4a2c1a", step(.10, .05, min(abs(u % 1 - .5), abs(v % 1 - .5))))
    limb(t, [(0, 0, 0), (.18, .04, .0)], [.11, .10], "#8f5e3c", n=8)
    o = bone("paddle", t, (.42, .05, .04))
    o.rotation_euler = (0, -.30, 0)
    soft(o, (0, 0, 0), (.32, .07, .18), paddle, det=5)
    c.sway(t, .02, .12, .12, .8)
    c.crown = ("head", (0, 0, .80))
    return c


def raftotter():
    c = Critter(1.05, .86, "#2e1a12")
    c.side_yaw, c.front_yaw = 1.10, .80
    b = c.b["hips"]
    b.location.z = .32
    fur, pale, dark = "#8f5e3c", "#f0d9b8", "#6d4429"
    # on its back, holding a raft of logs on its belly
    soft(b, (0, .06, 0), (.34, .60, .28), lambda p: mix(fur, pale, step(.10, .15, p.z)), det=6)
    c.head = "head"
    head = c.bone("head", b, (0, -.60, .14))

    def hc(p):
        z = p.z - .04
        return cheeks(mix(fur, pale, step(E, -E, math.hypot(p.x * .9, (z + .13) * 1.15) - .155) * (p.y < 0)), p, .235, -.03, .055)
    soft(head, (0, 0, .06), (.32, .30, .28), hc, snout(.09), det=6)
    c.eyes2(head, .125, -.255, .11, .078, yaw=.36, iris="#4a2c1a", lines="#2e1a12")
    _nose(head, (0, -.385, .005), (.056, .040, .038))
    c.mouth(head, -.375, -.06, .062, cat=True)
    for s in (-1, 1):
        ear(c, head, s, (s * .22, .04, .24), (.075, .05, .065), fur, "#d9a58a", .5, .0, wave=.8)
    raft = c.bone("raft", b, (0, .12, .36))
    for k in range(5):
        y = -.24 + k * .12
        limb(raft, [(-.34, y, .02), (0, y, .03), (.34, y, .02)], [.062] * 2, lambda p: mix("#d9ad62", "#fff0c8", step(.33, .37, abs(p.x))), n=14, seg=14)
    for x in (-.20, .20):
        limb(raft, [(x, -.32, .07), (x, 0, .11), (x, .32, .07)], [.026] * 2, "#a9743f", n=14, seg=10, w=.010)
    for s in (-1, 1):
        for y in (-.18, .28):
            limb(b, [(s * .28, y, .10), (s * .36, y - .02, .30), (s * .26, y - .03, .42)], [.075, .070, .066], fur, n=12, seg=14)
    c.sway(raft, .03, .03)
    t = c.bone("tail", b, (0, .60, .0))
    limb(t, [(0, 0, 0), (0, .18, .0), (0, .34, .08)], [.12, .10, .04], fur, n=14)
    c.sway(t, .05, 0, .30, .8)

    def creeps(bones, step_, stride, beat):
        if step_ is not None:
            g = math.sin(step_ * math.tau)
            bones["hips"].rotation_euler.y += .10 * g
            bones["hips"].location.z += .03 * abs(g)
    c.creeps = creeps
    c.crown = ("head", (0, 0, .44))
    return c


def _crab(c, body=(.36, .28, .22), z=.46, red="#f0563a", dark="#c23a28", legs=4, reach=.36, eyes_up=.24):
    b = c.b["hips"]
    b.location.z = z
    soft(b, (0, 0, 0), body, lambda p: cheeks(mix(dark, red, step(-body[2] * .7, 0, p.z)), p, body[0] * .62, -.02, .065, "#ffb08a"), squarish(2.3), det=6, coat=.4)
    for s in (-1, 1):
        e = c.bone(f"stalk{s}", b, (s * body[0] * .34, -body[1] * .62, body[2] * .72), (0, s * .10, 0))
        limb(e, [(0, 0, 0), (0, 0, eyes_up)], [.036, .034], red, n=5, seg=10, w=.011)
        c.eye(e, (0, -.02, eyes_up + .07), .095, s, 0, "#7a2414", lines="#4a140c")
        c.sway(e, .10, s * .05, 0, .5)
        c.arm(s, b, (s * body[0] * .80, -body[1] * .35, .04), .34, [.070, .062, .060], red, "pincer", red, 1.25, rest=(.85, -.35, -.35))
        for k in range(legs):
            y = (k - (legs - 1) / 2) * body[1] * .75
            g = c.bone(f"leg{s}{k}", b, (s * body[0] * .72, y, -body[2] * .45))
            f = c.bone(f"foot{s}{k}", g, (0, 0, 0))
            out = reach * (1 - .12 * abs(k - 1))
            limb(g, [(0, 0, 0), (s * out * .55, y * .3, .06), (s * out, y * .6, -z + body[2] * .45 + .03)], [.055, .048, .018], dark, n=14, seg=12, w=.012)
            c.legs.append((g, f, (k * .33 + (0 if s > 0 else .5)) % 1))
    c.mouth(b, -body[1] * 1.0, -.05, .085)
    c.wide_eyed = False
    c.reach = 1.15
    c.wave_up = .06
    return b


def dewclaw():
    c = Critter(1.70, .60, "#4a140c")
    b = _crab(c, (.33, .27, .22), .42)
    nut = c.bone("nut", b, (0, .16, .68))
    c.sway(nut, .03, .05, 0, .6)

    def husk(p):
        a = math.atan2(p.x, p.y)
        z = p.z + .05 * math.sin(a * 9)
        return mix("#b5894a", "#8a6232", step(.022, .010, abs((z + .2) % .16 - .08)) * step(.05, -.05, p.z))
    nut.rotation_euler = (0, .18, 0)
    soft(nut, (0, 0, 0), (.47, .43, .50), husk, lambda n, p: Vector((p.x, p.y, min(p.z, .28))), det=6)
    soft(nut, (0, 0, .285), (.375, .345, .055), lambda p: mix("#a9e0ff", "#e8f8ff", step(-.1, .3, p.x)), det=5, coat=1, rough=.1, w=.010)
    ring(nut, (0, 0, .28), .385, .355, .035, "#fff0d2", n=56)
    d = c.bone("drop", nut, (.30, -.05, .40))
    soft(d, (0, 0, .04), (.05, .05, .055), "#a9e0ff", lambda n, p: Vector((p.x * (1 - .7 * max(0, n.z)), p.y * (1 - .7 * max(0, n.z)), p.z * (1 + .7 * max(0, n.z)))), det=4, w=.010, coat=1)
    c.crown = ("nut", (0, 0, .52))
    return c


def shellskip():
    c = Critter(1.45, .70, "#4a140c")
    b = _crab(c, (.42, .32, .20), .36, eyes_up=.20)
    cup = c.bone("bowl", b, (0, .16, .22))
    c.sway(cup, .03, .05, 0, .6)

    def china(p):
        if p.z > .50 and math.hypot(p.x, p.y / .92) < .505:
            return lin("#dfe9f7")
        a = math.atan2(p.x, -p.y)
        k = mix("#dfe6f2", "#ffffff", step(.0, .3, p.z))
        k = mix(k, "#3a7fd0", step(.026, .016, abs(p.z - .44 - .022 * math.sin(a * 8))))
        u = (a * 13 / math.tau) % 1 - .5
        k = mix(k, "#3a7fd0", step(.042, .030, math.hypot(u * .20, p.z - .27)))
        return k
    _pot(cup, [(.22, .0), (.24, .04), (.40, .16), (.52, .36), (.58, .60), (.60, .66), (.55, .64), (.46, .40), (.30, .24)], china)
    o = bone("chip", cup, (.26, -.505, .60))
    outline_shape(o, (0, 0, 0), [(-.10, .05), (-.03, -.05), (.02, .02), (.07, -.04), (.11, .05)], .035, "#5a4a5a", w=0)
    c.crown = ("bowl", (0, 0, .74))
    return c


def beaconclaw():
    c = Critter(1.75, .80, "#4a140c")
    b = _crab(c, (.56, .38, .24), .38, eyes_up=.16, reach=.30)
    t = c.bone("tower", b, (0, .10, .16))
    c.sway(t, .02, .03, 0, .6)
    limb(t, [(0, 0, 0), (0, 0, .70)], [.23, .165], lambda p: mix("#ffffff", "#d9382f", step(-.04, .04, math.sin((p.z + .02) * 21))), n=40, seg=36)
    soft(t, (0, 0, .82), (.235, .235, .035), "#4a4f66", squarish(4), det=4)
    soft(t, (0, 0, .95), (.135, .135, .125), lambda p: mix("#ffe27a", "#4a4f66", step(.016, .008, abs((math.atan2(p.x, p.y) / math.tau * 8) % 1 - .5) * .10)), squarish(4), det=5, emit=.8)
    soft(t, (0, 0, 1.10), (.20, .20, .13), "#4a4f66", lambda n, p: Vector((p.x * (1 - .7 * max(0, n.z)), p.y * (1 - .7 * max(0, n.z)), max(p.z, -.03))), det=4)
    soft(t, (0, 0, 1.25), (.035, .035, .035), "#d9382f", det=3, w=.010)
    c.crown = ("tower", (0, 0, 1.34))
    return c


def _sheep(c, wool, shade, face, legc, bolts=0, z=.72):
    b = quad(c, (.42, .56, .42), z, lambda p: mix(shade, wool, step(-.35, .05, p.z)), (.30, .085), legc, face, .23, (-.30, .32), (.095, .12, .075), woolly(46, .075))
    for y, zz in ((.28, .14), (-.02, -.04))[:bolts]:
        for s in (-1, 1):
            o = bone("bolt", b, (s * .455, y, zz))
            o.rotation_euler = (0, 0, s * math.pi / 2)
            outline_shape(o, (0, 0, 0), [(.02, .13), (-.07, -.02), (-.005, -.01), (-.03, -.13), (.07, .03), (.005, .02)], .04, "#ffd23f", w=.011)
    c.head = "head"
    head = c.bone("head", b, (0, -.60, .16))
    return b, head


def _sheep_face(c, head, face, lines="#e8eeff", iris="#33405c", stern=False):
    soft(head, (0, 0, 0), (.30, .27, .33), lambda p: cheeks(lin(face), p, .20, -.09, .055, "#ff9fb0", .7), lambda n, p: snout(.08)(n, Vector((p.x * (1 + .10 * n.z), p.y, p.z))), det=6)
    c.eyes2(head, .130, -.225, .055, .092, yaw=.34, iris=iris, lines=lines)
    if stern:
        for s in (-1, 1):
            line(head, [(s * .05, -.305, .14), (s * .13, -.285, .175), (s * .22, -.225, .205)], .020, "#1c2030")
    c.mouth(head, -.335, -.13, .065)


def stormpuff():
    c = Critter(1.55, .78, "#1c2030")
    b, head = _sheep(c, "#a3aabd", "#717a92", "#4a5166", "#5d6680", 1)
    _sheep_face(c, head, "#4a5166")
    soft(head, (0, .04, .29), (.25, .22, .13), "#a3aabd", woolly(16, .05), det=5)
    for s in (-1, 1):
        e = c.bone(f"ear{s}", head, (s * .25, .03, .20), (0, s * .30, 0))
        soft(e, (s * .15, -.01, 0), (.18, .065, .085), "#3a4056")
        c.sway(e, 0, s * .22)
        c.wavers.append((e, (0, -s, 0), .95, s))
    soft(b, (0, .60, .06), (.12, .11, .12), "#a3aabd", woolly(10, .04), det=4)
    c.crown = ("head", (0, 0, .48))
    return c


def tempestram():
    c = Critter(1.55, .82, "#1c2030")
    b, head = _sheep(c, "#8d95ac", "#5d6680", "#4a5166", "#5d6680", 2)
    _sheep_face(c, head, "#4a5166", stern=True)
    soft(head, (0, .06, .29), (.23, .20, .12), "#8d95ac", woolly(16, .05), det=5)
    for s in (-1, 1):
        h = c.bone(f"horn{s}", head, (s * .20, .06, .20))
        ps = [(s * (.13 + .05 * q / 14), .20 * (1 - q / 24) * math.sin(q * .42) + .06, .04 + .22 * (1 - q / 24) * math.cos(q * .42) - .06) for q in range(14)]
        limb(h, ps, [.085, .080, .060, .025], lambda p: mix("#fff0c8", "#ffc93a", step(.3, .7, math.sin(math.atan2(p.y - .06, p.z) * 9))), n=60, seg=16)
        c.sway(h, .0, s * .03)
        c.wavers.append((h, (0, s, 0), .35, s))
    soft(b, (0, .60, .06), (.12, .11, .12), "#8d95ac", woolly(10, .04), det=4)
    c.crown = ("head", (0, 0, .50))
    return c


def glowpole():
    c = Critter(1.30, .80, "#0f2238")
    c.side_yaw, c.front_yaw = 1.10, .72
    b = c.b["hips"]
    b.location.z = .92
    blue, pale = "#3f7fa8", "#9fd0e6"
    c.head = "head"
    head = c.bone("head", b, (0, -.26, 0))

    def col(p):
        k = mix("#2c5f82", blue, step(-.3, .0, p.z))
        k = mix(k, pale, step(E, -E, math.hypot(p.x * .9, (p.z + .20) * 1.2) - .24) * (p.y < 0))
        return cheeks(k, p, .29, -.07, .07)
    soft(head, (0, 0, 0), (.42, .40, .39), col, det=6, coat=.5, rough=.3)
    c.eyes2(head, .175, -.345, .055, .105, yaw=.38, iris="#1f5a7a", lines="#0f2238")
    c.mouth(head, -.395, -.09, .085)
    soft(head, (0, -.17, .34), (.085, .080, .055), "#e6ff5a", det=4, emit=1.4, w=.010)
    t = c.bone("tail", b, (0, .06, .02))
    limb(t, [(0, -.06, 0), (0, .16, .02), (0, .36, -.04)], [.23, .13, .10], "#2c5f82", n=24)
    t2 = c.bone("tail2", t, (0, .32, -.04))
    o = bone("fin", t2, (0, 0, 0))
    o.rotation_euler = (0, 0, math.pi / 2)
    flat(o, (0, 0, 0), [(-.06, .06), (.14, .17), (.36, .20), (.54, .12), (.62, .0), (.46, -.06), (.24, -.10), (-.06, -.08)], .045, lambda p: mix("#2c5f82", "#5fa8c9", step(.1, .5, p.x)))
    c.sway(t, .06, 0, .30, .6)
    c.sway(t2, .06, 0, .40, 1.4)
    c.wavers.append((t2, (1, 0, 0), .5, 0))
    c.crown = ("head", (0, 0, .48))
    return c
