"""The wood and garden critters: sloths, hounds, deer, mushrooms, snails, seeds."""
from forms import *
from critters import _brows, _daisy, _dots, _nose


def _sloth_face(k, p, x, z, face="#f6e3c4", dark="#7a5236", r=.36):
    k = mix(k, face, step(E, -E, math.hypot(x * .92, z * 1.12) - r))
    k = mix(k, dark, step(E, -E, math.hypot((x - .19 - .12 * (.03 - z)) / .145, (z - .035) / .12) - 1))
    return cheeks(k, p, r * .86, p.z - z - .05, .08, "#ff9f95")


def mosslow():
    c = Critter(1.80, .62, "#4a2c1a")
    b = c.b["hips"]
    b.location.z = .46
    fur, moss = "#a37650", "#6fb84e"
    soft(b, (0, 0, .02), (.54, .46, .50), lambda p: mix(fur, "#d2ab80", step(E, -E, math.hypot(p.x, (p.z + .06) * 1.05) - .29) * (p.y < 0)), pear(.12), det=6)
    c.head = "head"
    head = c.bone("head", b, (0, -.04, .46))
    soft(head, (0, 0, .34), (.44, .40, .40), lambda p: _sloth_face(lin(fur), p, abs(p.x), p.z - .30) if p.y < 0 else lin(fur), det=6)
    c.eyes2(head, .165, -.355, .345, .090, yaw=.35, iris="#3a2415", bead=True, lines="#ffffff")
    _nose(head, (0, -.415, .235), (.062, .042, .040), "#3a2016")
    c.mouth(head, -.410, .155, .075)
    cape = c.bone("cape", b, (0, -.02, .42))
    soft(cape, (0, 0, -.06), (.50, .44, .20), lambda p: mix("#4f9438", moss, step(-.20, .02, p.z)), woolly(34, .06), det=6)
    c.sway(cape, 0, .03)
    for s in (-1, 1):
        e = leaf(head, (s * .20, .02, .66), (-.05, s * .32, 0), (.095, .045, .40), lambda p: mix("#8b6240", "#7cc152", step(.14, .26, p.z)), .85)
        c.sway(e, .14, s * .10)
        c.arm(s, b, (s * .44, -.06, .22), .62, [.135, .125, .115], fur, "claws", None, 1.15, rest=(.30, -.16, .84))
        c.leg(s, b, (s * .24, -.06, -.36), .04, .13, fur, (.17, .20, .085), "#8b6240", foot_z=.03)
    c.crown = ("head", (0, 0, .92))
    return c


def grandbough():
    c = Critter(1.90, .76, "#4a2c1a")
    b = c.b["hips"]
    b.location.z = .60
    fur = "#a37650"

    def col(p):
        k = lin(fur)
        for x0, z0, r in ((-.48, -.10, .13), (.50, -.28, .15)):
            k = mix(k, "#7cc152", step(E, -E, math.hypot(p.x - x0, p.z - z0) - r))
        return _sloth_face(k, p, abs(p.x), p.z - .10, r=.33) if p.y < 0 else k
    soft(b, (0, 0, 0), (.56, .50, .52), col, pear(.10), det=6)
    c.eyes2(b, .165, -.465, .145, .088, yaw=.33, iris="#3a2415", bead=True, lines="#ffffff")
    _nose(b, (0, -.520, .045), (.062, .042, .040), "#3a2016")
    c.mouth(b, -.520, -.035, .070)
    tree = c.bone("tree", b, (0, .02, .46))
    c.sway(tree, 0, .05, 0, .5)
    limb(tree, [(0, 0, -.05), (.01, 0, .12), (0, 0, .30)], [.13, .10, .12], "#8a5a36", n=14)
    soft(tree, (0, 0, .50), (.74, .60, .31), lambda p: mix("#3f8a34", "#79c654", step(.28, .62, p.z)), woolly(26, .09, lambda d, p: Vector((p.x, p.y, max(p.z, -.16)))), det=6)
    nest = bone("nest", tree, (.36, -.42, .70))
    ring(nest, (0, 0, 0), .085, .075, .030, "#a9743f", n=30, w=.010)
    soft(nest, (0, 0, .035), (.062, .075, .058), "#d99a55", det=3, w=.010)
    soft(nest, (0, -.05, .095), (.045, .045, .045), "#d99a55", det=3, w=.010)
    for s in (-1, 1):
        c.arm(s, b, (s * .48, -.10, .10), .56, [.115, .105, .098], fur, "claws", None, 1.0, rest=(.30, -.30, .62))
        c.leg(s, b, (s * .22, -.06, -.46), .05, .12, fur, (.165, .20, .085), "#8b6240", foot_z=.02)
    c.crown = ("tree", (0, 0, .84))
    c.reach = 1.25
    return c


def bellowhound():
    c = Critter(1.80, .62, "#2e1a12")
    b = c.b["hips"]
    b.location.z = .52
    fur, dark, hot = "#935a37", "#6b3d25", "#ff8a2b"
    soft(b, (0, .04, .04), (.42, .42, .48), lambda p: mix(fur, "#b67a4e", step(E, -E, math.hypot(p.x, (p.z + .06) * .8) - .20) * (p.y < 0)), pear(.20), det=6)
    c.head = "head"
    head = c.bone("head", b, (0, -.05, .46))

    def hc(p):
        z = p.z - .36
        k = mix(fur, "#f3dcc2", step(E, -E, math.hypot(p.x * .95, (z + .18) * 1.1) - .20) * (p.y < 0))
        return cheeks(k, p, .32, .21, .075, "#ff9f95")
    soft(head, (0, 0, .36), (.48, .45, .43), hc, snout(.14), det=6)
    c.eyes2(head, .180, -.390, .42, .112, yaw=.36, iris="#5a3218", lines="#2e1a12")
    _brows(head, .18, -.41, .60, .055, 0, "#5a3218")
    _nose(head, (0, -.595, .27), (.078, .055, .055), "#1d1214")
    c.mouth(head, -.575, .175, .085, cat=True)
    for s in (-1, 1):
        floppy(c, head, s, (s * .38, .0, .62), (.15, .11, .32), dark, .08)
    scarf = ring(b, (0, -.04, .44), .33, .33, .085, hot, n=60, tilt=.05)
    leaf(b, (0, -.38, .40), (math.pi - .12, 0, 0), (.20, .045, .24), hot, .9)
    soft(b, (0, -.43, .13), (.048, .03, .048), "#ffc14d", det=3, w=.010, emit=.6)
    for s in (-1, 1):
        c.leg(s, b, (s * .18, -.26, -.10), .30, .105, fur, (.135, .175, .085), fur, phase=0, toe=.05, foot_z=.05)
        c.leg(s, b, (s * .32, .12, -.30), .10, .15, fur, (.155, .22, .085), fur, phase=.5, toe=.10, foot_z=.05)
    t = c.bone("tail", b, (.10, .40, -.26))
    limb(t, [(0, 0, 0), (.26, .12, .02), (.46, .12, .20), (.52, .08, .44)], [.09, .10, .085, .055], fur, n=30)
    soft(t, (.53, .07, .53), (.095, .09, .115), lambda p: mix(hot, "#ffd257", step(.58, .46, p.z)), emit=.7)
    c.sway(t, .05, .08, .35, .8)
    c.crown = ("head", (0, 0, .82))
    return c


def forgemaw():
    c = Critter(1.78, .70, "#191a22")
    b = c.b["hips"]
    b.location.z = .56
    iron, dark, hot = "#6b7080", "#4a4e5c", "#ff8a2b"

    def bc(p):
        k = mix(dark, iron, step(-.45, .0, p.z))
        if p.y < 0:
            for s in (-1, 1):
                k = mix(k, hot, step(.022, .010, abs((p.x * s - .38) * .8 - (p.z - .16) * .6)) * step(.04, .07, p.z) * step(.34, .30, p.z))
        return k
    soft(b, (0, .04, .02), (.54, .44, .48), bc, lambda n, p: pear(.10)(n, squarish(3.0)(n, p)), det=6, rough=.35, coat=.3)
    grate = bone("grate", b, (0, -.45, .02))
    soft(grate, (0, 0, 0), (.155, .06, .165), "#23242e", squarish(5), det=4)
    for z in (-.085, 0, .085):
        soft(grate, (0, -.05, z), (.115, .025, .028), "#ffb13d", squarish(4), det=3, w=0, emit=1.6)
    c.head = "head"
    head = c.bone("head", b, (0, -.08, .46))
    soft(head, (0, 0, .28), (.40, .38, .33), lambda p: cheeks(lin(iron), p, .30, .16, .06, "#ff9f6a", .5), lambda n, p: snout(.10)(n, squarish(3)(n, p)), det=6, rough=.35, coat=.3)
    c.eyes2(head, .185, -.375, .30, .095, yaw=.20, iris="#ff7a1a", white="#ffe08a", lines="#ffb13d", pupil=.36)
    _nose(head, (0, -.515, .19), (.080, .05, .052), "#14151c")
    c.mouth(head, -.505, .095, .08, cat=True)
    top = c.bone("anvil", head, (0, 0, .60))
    soft(top, (0, 0, .0), (.22, .26, .10), dark, squarish(3), det=4)
    # the anvil on its head: flat and long, one end a horn
    soft(top, (.04, 0, .13), (.62, .27, .105), lambda p: mix(dark, "#868c9e", step(.10, .19, p.z)),
         lambda n, p: (lambda v: Vector((v.x * (1.22 if v.x > 0 else 1), v.y * (1 - .72 * step(.30, .74, v.x)), v.z + .14 * max(0, v.x) ** 2)))(squarish(6)(n, p)), det=6, rough=.3, coat=.4)
    for s in (-1, 1):
        c.leg(s, b, (s * .25, -.24, -.18), .20, .125, iron, (.160, .185, .10), dark, phase=0, toe=.04, foot_z=.06)
        c.leg(s, b, (s * .40, .18, -.18), .20, .14, iron, (.160, .185, .10), dark, phase=.5, toe=.04, foot_z=.06)
    c.wavers.append((top, (0, 1, 0), .22, 0))
    c.crown = ("anvil", (0, 0, .26))
    return c


def sylvaroot():
    c = Critter(1.80, .66, "#33200f")
    b = c.b["hips"]
    bark, light = "#8a6440", "#b08a5c"

    def rings(p):
        return mix(bark, light, step(.35, .65, .5 + .5 * math.sin(math.hypot(p.x, p.y) * 34 + math.atan2(p.y, p.x))) * step(-.02, .06, p.z - .10))
    soft(b, (0, .02, .13), (.70, .58, .15), lambda p: mix(bark, light, .35 * (.5 + .5 * math.sin(p.z * 70))), lambda n, p: squarish(3)(n, p), det=6)
    soft(b, (.02, .02, .36), (.52, .44, .13), lambda p: mix(bark, light, .35 * (.5 + .5 * math.sin(p.z * 70))), squarish(3), det=6)
    for x, y, z in ((.40, -.45, .17), (-.36, -.35, .34)):
        soft(b, (x, y, z), (.07, .06, .045), "#a9b0b8", det=3, w=.010)
    soft(b, (-.44, -.32, .22), (.15, .12, .06), "#6fb84e", woolly(10, .02), det=4, w=.011)
    neck = c.bone("neck", b, (0, 0, .44))
    c.sway(neck, 0, .05, 0, .4)
    limb(neck, [(0, 0, 0), (0, -.01, .22), (0, -.02, .48)], [.21, .16, .19], lambda p: mix(bark, "#6d4a2c", step(.5, .9, math.sin(math.atan2(p.x, p.y) * 9))), n=20, seg=36)
    beads(neck, (0, -.02, .27), .215, .215, .048, ("#ffb7c9", "#ff9db5"), 15, .03)
    c.head = "head"
    head = c.bone("head", neck, (0, -.02, .50))

    def hc(p):
        k = mix(bark, light, .25 * (.5 + .5 * math.sin(p.x * 40 + p.z * 6)))
        return mix(k, "#6fb84e", step(-.012, .012, p.z - .32 - .035 * math.sin(p.x * 16)))
    soft(head, (0, 0, .20), (.42, .34, .28), hc, lambda n, p: Vector((p.x * (1 + .10 * n.z), p.y, p.z)) + n * .02 * step(.35, .5, n.z), det=6)
    c.eyes2(head, .175, -.295, .20, .092, yaw=.32, iris="#7ed321", white="#e8ffb0", lines="#c9ff6a", pupil=.34)
    for s in (-1, 1):
        ball("nostril", head, (s * .032, -.345, .115), (.012, .008, .016), mat("n", "#33200f"), det=2)
        a = c.bone(f"antler{s}", head, (s * .22, 0, .42), (0, s * .35, 0))
        limb(a, [(0, 0, 0), (s * .02, 0, .16), (s * .10, 0, .34)], [.055, .048, .040], bark, n=14, seg=12)
        limb(a, [(s * .02, 0, .16), (-s * .06, 0, .28)], [.040, .036], bark, n=8, seg=12)
        limb(a, [(s * .05, 0, .22), (s * .20, 0, .28)], [.038, .034], bark, n=8, seg=12)
        for x, z in ((s * .11, .37), (-s * .07, .31), (s * .22, .29)):
            soft(a, (x, 0, z), (.055, .05, .055), "#7cc152", det=3, w=.011)
        c.sway(a, .06, s * .06)
        c.wavers.append((a, (0, s, 0), .50, s))
    c.mouth(head, -.345, .045, .085)

    def creeps(bones, step_, stride, beat):
        if step_ is not None:
            bones["neck"].rotation_euler.x += .14 * math.sin(step_ * math.tau)
            bones["hips"].rotation_euler.y += .05 * math.sin(step_ * math.tau)
    c.creeps = creeps
    c.crown = ("head", (0, 0, .82))
    return c


def seedlet():
    c = Critter(1.80, .62, "#40240f")
    b = c.b["hips"]
    b.location.z = .66
    nut = "#d08a45"

    def col(p):
        k = mix("#b06f30", nut, step(-.45, .0, p.z))
        if p.y < 0:
            k = mix(k, "#f0be7e", step(E, -E, math.hypot(p.x, (p.z + .28) * .95) - .24))
        return cheeks(k, p, .32, -.06, .08)
    soft(b, (0, 0, 0), (.48, .43, .56), col, lambda n, p: Vector((p.x * (1 - .34 * max(0, -n.z) ** 2), p.y * (1 - .34 * max(0, -n.z) ** 2), p.z)), det=6, coat=.4)
    c.eyes2(b, .170, -.395, .055, .112, yaw=.33, iris="#5a3218", lines="#40240f")
    c.mouth(b, -.425, -.085, .080)
    hat = c.bone("hat", b, (0, 0, .26))
    c.sway(hat, 0, .05, 0, .5)

    def hc(p):
        a, th = math.atan2(p.x, p.y), math.acos(max(-1, min(1, p.z / .46)))
        u, v = a * 9 / math.tau, th * 2.6
        near = .5 - max(abs((u + v) % 1 - .5), abs((u - v) % 1 - .5))
        return mix("#a9672f", "#74431f", step(.075, .05, near) * step(.10, .35, th))
    soft(hat, (0, 0, 0), (.58, .52, .44), hc, lambda n, p: Vector((p.x, p.y, max(p.z, -.02))), det=6)
    ring(hat, (0, 0, 0), .56, .50, .080, "#8d5527", n=72)
    limb(hat, [(0, 0, .40), (.01, 0, .52), (.06, 0, .62)], [.066, .052, .066], "#74431f", n=12)
    for s in (-1, 1):
        e = leaf(hat, (s * .52, 0, .02), (0, s * 1.15, 0), (.15, .035, .38), lambda p: mix("#8bd45e", "#4f9438", step(.02, .008, abs(p.x)) * step(.33, .28, p.z)), .75, cup=.03)
        c.sway(e, .06, s * .16)
        c.wavers.append((e, (0, -s, 0), .80, s))
        c.leg(s, b, (s * .16, -.02, -.46), .08, .085, "#b06f30", (.105, .14, .080), "#a5642b", toe=.03, foot_z=.04)
    c.crown = ("hat", (0, 0, .66))
    return c


def saplimb():
    c = Critter(1.85, .62, "#33200f")
    b = c.b["hips"]
    b.location.z = .20
    bark = "#9a6a40"

    def col(p):
        k = mix(bark, "#7a5030", step(.6, .95, math.sin(math.atan2(p.x, p.y) * 8 + p.z * 2)))
        if p.y < 0:
            k = mix(k, "#e2b98a", step(E, -E, math.hypot(p.x, (p.z - .52) * 1.0) - .175))
        return cheeks(k, p, .135, .47, .045)
    limb(b, [(0, 0, .14), (0, 0, .28), (0, 0, .55), (0, 0, .92)], [.27, .215, .215, .24], col, n=70, seg=60)
    c.eyes2(b, .078, -.195, .555, .062, yaw=.25, iris="#4a2c1a", lines="#33200f")
    c.mouth(b, -.222, .470, .045)
    top = c.bone("top", b, (0, 0, .86))
    soft(top, (0, 0, .38), (.60, .54, .46), lambda p: mix("#43923a", "#84cf5c", step(.05, .55, p.z)), woolly(26, .10), det=6)
    c.sway(top, 0, .06, 0, .5)
    for s in (-1, 1):
        c.arm(s, b, (s * .19, 0, .62), .46, [.068, .058, .050], bark, "hand", bark, .72, rest=(.60, -.10, .62))
        k = len(c.legs)
        c.leg(s, b, (s * .15, -.02, .04), .08, .115, bark, None, foot_z=0)
        f = c.legs[k][1]
        for x, y in ((s * .26, -.06), (s * .05, -.26)):
            limb(f, [(0, 0, .03), (x * .6, y * .6, -.08), (x, y, -.17)], [.11, .085, .04], bark, n=10, seg=14)
    c.reach = 1.3
    c.crown = ("top", (0, 0, .92))
    return c


def _deer(c, fur, pale, dark, z=.62):
    b = quad(c, (.34, .54, .33), z, lambda p: mix(mix(fur, pale, step(-.10, -.22, p.z)), "#fff3df", max([step(.05, .035, math.hypot(p.y - y, p.z - q)) for y, q in ((.10, .16), (.27, .08), (.36, .20), (-.02, .06))]) * step(.12, .2, abs(p.x))),
             (.28, .085), fur, dark, .20, (-.30, .32), (.095, .115, .07))
    neck = c.bone("neck", b, (0, -.36, .14))
    limb(neck, [(0, .06, -.04), (0, -.06, .16), (0, -.10, .36)], [.20, .165, .155], lambda p: mix(fur, pale, step(E, -E, abs(p.x) - .09) * (p.y < -.08)), n=30, seg=40)
    c.head = "head"
    head = c.bone("head", neck, (0, -.12, .42))
    c.sway(neck, .03, 0, 0, .6)
    return b, head


def oakenhart():
    c = Critter(1.85, .76, "#3a2010")
    fur, pale, dark = "#c08850", "#f3dcb8", "#5a3420"
    b, head = _deer(c, fur, pale, dark)

    def hc(p):
        z = p.z - .12
        k = mix(fur, pale, step(E, -E, math.hypot(p.x * 1.1, (z + .14) * 1.1) - .165) * (p.y < -.05))
        return cheeks(k, p, .235, .02, .06)
    soft(head, (0, 0, .12), (.32, .31, .30), hc, snout(.15), det=6)
    c.eyes2(head, .135, -.265, .165, .092, yaw=.36, iris="#5a3218", lines="#3a2010")
    _nose(head, (0, -.435, .045), (.058, .040, .040))
    c.mouth(head, -.420, -.025, .065, cat=True)
    for s in (-1, 1):
        e = leaf(head, (s * .24, .06, .24), (-.1, s * 1.05, 0), (.085, .045, .28), lambda p: mix(fur, "#ffc9b8", step(.05, .035, abs(p.x)) * (p.y < 0)), .8, cup=.03)
        c.sway(e, .1, s * .15)
        a = c.bone(f"antler{s}", head, (s * .11, .04, .36), (0, s * .30, 0))
        limb(a, [(0, 0, 0), (s * .02, 0, .14), (s * .16, 0, .30)], [.045, .042, .045], "#8a5a36", n=14, seg=14)
        soft(a, (s * .30, .02, .46), (.34, .28, .215), lambda p: mix("#43923a", "#84cf5c", step(.32, .58, p.z)), woolly(18, .06), det=5)
        for x in (.14, .42):
            soft(a, (s * x, -.16, .27), (.048, .045, .055), "#c98343", det=3, w=.010)
            soft(a, (s * x, -.16, .305), (.056, .052, .030), "#74431f", det=3, w=.010)
        c.sway(a, .03, s * .05, 0, .5)
        c.wavers.append((a, (0, s, 0), .35, s))
    leaf(b, (0, .50, .12), (-.75, 0, 0), (.09, .06, .22), pale, .6)
    c.crown = ("head", (0, 0, .98))
    return c


def _spotted(col, under, white, spots, rx, ry, rz):
    def capc(p):
        if p.z < -.03:
            return lin(under)
        n = Vector((p.x / rx, p.y / ry, max(0, p.z) / rz)).normalized()
        k = mix(mix(col, "#7a1622", .35), col, step(-.02, .18, p.z))
        for d, r in spots:
            f = (n - d).length
            k = mix(k, white, step(E * 1.5, -E * 1.5, f - r) if white[0] == "#" else 0)
        return k
    return capc


def _cap(n, p):
    a = math.atan2(n.x, n.y)
    if n.z < 0:
        return Vector((p.x, p.y, -.075 * min(1, -n.z * 3) + .02 * math.cos(a * 9) * step(0, .2, -n.z) * step(.9, .5, -n.z)))
    return Vector(p)


_SPOTS = [(Vector(v).normalized(), r) for v, r in (((-.45, -.75, .55), .24), ((.28, -.75, .85), .22), ((.72, -.62, .30), .20), ((-.82, -.35, .15), .18), ((.10, -.95, .22), .15),
                                                  ((-.05, .1, 1), .24), ((.8, .3, .5), .24), ((-.7, .5, .5), .24), ((.1, .9, .5), .26), ((-.95, .1, .5), .15))]


def capstool():
    c = Critter(1.62, .82, "#4a1f24")
    b = c.b["hips"]
    b.location.z = .24
    cream = "#fff0da"
    soft(b, (0, 0, .36), (.42, .37, .42), lambda p: cheeks(mix("#ecd2b4", cream, step(-.05, .2, p.z)), p, .315, .27, .075, "#ffa59b"),
         lambda n, p: squarish(3.2)(n, p), det=6)
    c.eyes2(b, .165, -.355, .385, .115, yaw=.26, iris="#6a2f1f", lines="#4a1f24")
    c.mouth(b, -.385, .235, .085)
    cap = c.bone("cap", b, (0, 0, .74))
    c.sway(cap, 0, .06, 0, .5)
    soft(cap, (0, 0, 0), (.80, .70, .42), _spotted("#ef4f4a", "#ffdcbb", "#fff3df", _SPOTS, .80, .70, .42), _cap, det=6, coat=.3)
    c.wavers.append((cap, (0, 1, 0), .30, 0))
    for s in (-1, 1):
        c.leg(s, b, (s * .19, 0, -.06), .08, .12, cream, (.13, .155, .085), cream, toe=.03, foot_z=.03)
    c.crown = ("cap", (0, 0, .44))
    return c


def _ringed(p, rx, ry, rz):
    if p.z < -.03:
        return lin("#5a2230")
    n = Vector((p.x / rx, p.y / ry, max(0, p.z) / rz)).normalized()
    k = mix("#7a2434", "#b03a48", step(-.02, .25, p.z))
    for d, r in _SPOTS:
        f = (n - d).length
        k = mix(k, "#7a2434", step(.035, .020, abs(f - r * .75)))
        k = mix(k, "#d96a70", step(E, -E, f - r * .35))
    return k


def myceliath():
    c = Critter(1.72, .82, "#33121e")
    b = c.b["hips"]
    b.location.z = .06
    cream = "#efe2cd"
    limb(b, [(0, 0, .16), (0, 0, .45), (0, 0, .90)], [.23, .26, .33], lambda p: cheeks(mix("#cdb69a", cream, step(.0, .4, p.z)), p, .22, .60, .05, "#ffa59b", .6), n=40, seg=48)
    c.eyes2(b, .125, -.250, .735, .082, yaw=.28, iris="#2fc9a5", white="#d8fff2", lines="#4fe0bd", pupil=.34)
    c.mouth(b, -.285, .590, .075)
    for x, z, dx, dz in ((-.10, .30, .06, -.10), (.02, .34, .0, -.12), (.10, .30, -.05, -.08)):
        line(b, [(x, -.245, z), (x + dx * .5, -.250, z + dz * .4), (x + dx, -.245, z + dz)], .009, "#6fa8d6", 8)
    cap = c.bone("cap", b, (0, 0, .98))
    c.sway(cap, 0, .05, 0, .5)
    soft(cap, (0, 0, 0), (.66, .58, .60), lambda p: _ringed(p, .66, .58, .60), _cap, det=6, coat=.3)
    for s in (-1, 1):
        for k, (x, y, h, r) in enumerate(((.60, -.16, .20, .24), (.46, .22, .46, .18))):
            m = c.bone(f"small{s}{k}", b, (s * .18, y * .7, .10))
            limb(m, [(0, 0, 0), (s * (x - .18) * .8, y * .2, .04), (s * (x - .18), y * .3, h)], [.055, .050, .050], cream, n=16, seg=14, w=.012)
            soft(m, (s * (x - .18), y * .3, h + .04), (r, r * .9, r * .85), lambda p, x0=s * (x - .18), y0=y * .3, z0=h + .04, r=r: _ringed(Vector((p.x - x0, p.y - y0, p.z - z0)), r, r * .9, r * .85), _cap, det=5)
            c.sway(m, 0, s * .06, 0, k * .9)
            c.wavers.append((m, (0, -s, 0), .38, s))
    c.crown = ("cap", (0, 0, .62))
    return c


def _sprouts(par, y=0.0, z=0.0, pink=True):
    for x, d, h, k in ((-.10, .05, .26, 1), (.06, -.10, .34, -1), (.12, .16, .24, 1)):
        grown(par, (x, y + d, z), h, bend=.03 * k)
        for q in (.45, .75):
            leaf(par, (x + .02, y + d, z + h * q), (-.6 * k, .9 * k, 0), (.065, .018, .17), "#7ccf58", .7, w=.009, det=3)
    for x, d, h in (((-.05, -.18, .30), (.02, .20, .36)) if pink else ()):
        grown(par, (x, y + d, z), h, bend=.02)
        for q in range(5):
            a = q / 5 * math.tau
            soft(par, (x + .02, y + d + math.cos(a) * .045, z + h + math.sin(a) * .045), (.028, .034, .034), "#ff9ec8", det=3, w=.008)
        soft(par, (x, y + d, z + h), (.036, .028, .028), "#ffe08a", det=3, w=0)


def terrashell():
    def shell(c, sh):
        r = .52
        soft(sh, (0, 0, .46), (r * .93, r * .93, r * .93), lambda p: mix("#6b4128", "#8d5a38", step(.05, .20, p.z)), lambda n, p: Vector((p.x, p.y, min(p.z, -.20 + .02 * math.sin(p.y * 14)))), det=6, w=0)
        _sprouts(sh, 0, .24)
        for x, y in ((-.20, -.22), (.22, .10), (-.12, .28)):
            soft(sh, (x, y, .27), (.06, .055, .035), "#a9b0b8", det=3, w=.008)
        glass(sh, (0, 0, .46), (r, r, r), behind="#a9c9d3")
        soft(sh, (0, 0, 1.0), (.17, .17, .075), "#a9743f", squarish(4), det=4)
        ring(sh, (0, 0, .94), .16, .16, .028, "#d6eef5", n=40)
    return snail(shell, "#e9cf9e", "#fff0cf", "#c9a670", "#4a8fd0")


def greenhaven():
    def shell(c, sh):
        frame, x, y0, y1, z0, z1, top = "#3f7a5c", .34, -.42, .46, .06, .66, 1.02
        soft(sh, (0, .02, .10), (.36, .46, .13), lambda p: mix("#8d5a38", "#a86b42", step(.13, .19, p.z)), squarish(6), det=5)
        _sprouts(sh, .02, .20)
        roof = lambda s, y, t: (s * x * (1 - t), y, z1 + (top - z1) * t)
        w = .013
        for y in (y0, (y0 + y1) / 2, y1):
            for s in (-1, 1):
                limb(sh, [(s * x, y, z0), (s * x, y, z1)], [.024, .024], frame, n=4, seg=8, w=w)
                limb(sh, [roof(s, y, 0), roof(s, y, 1)], [.024, .024], frame, n=4, seg=8, w=w)
        for s in (-1, 1):
            for z in (z1, .38):
                limb(sh, [(s * x, y0, z), (s * x, y1, z)], [.022, .022], frame, n=4, seg=8, w=w)
        limb(sh, [(0, y0, top), (0, y1, top)], [.030, .030], frame, n=4, seg=8, w=w)
        for y in (y0, y1):
            limb(sh, [(-x, y, z1), (x, y, z1)], [.022, .022], frame, n=4, seg=8, w=w)
        # panes
        m = glassmat(behind="#a9c9d3", rim=0)
        vs, fs = [], []
        for quad_ in ([(s * x, y0, z0), (s * x, y1, z0), (s * x, y1, z1), (s * x, y0, z1)] for s in (-1, 1)):
            fs.append([len(vs) + i for i in range(4)])
            vs += quad_
        for s in (-1, 1):
            fs.append([len(vs) + i for i in range(4)])
            vs += [(s * x, y0, z1), (s * x, y1, z1), (0, y1, top), (0, y0, top)]
        for y in (y0, y1):
            fs.append([len(vs) + i for i in range(5)])
            vs += [(-x, y, z0), (x, y, z0), (x, y, z1), (0, y, top), (-x, y, z1)]
        o = mesh("panes", sh, vs, fs, m, smooth=False)
        bm = bmesh.new()
        bm.from_mesh(o.data)
        bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=1e-4)
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
        bm.to_mesh(o.data)
        bm.free()
        o.visible_shadow = o.visible_diffuse = o.visible_glossy = False
    return snail(shell, "#e9cf9e", "#fff0cf", "#c9a670", "#3fae8a")

