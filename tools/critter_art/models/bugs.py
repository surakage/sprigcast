"""The meadow: ferret, caterpillars, flower folk, bees, foxes, moths, candles, pepper."""
from forms import *
from critters import _brows, _dots, _nose


def _mask(k, p, z, mask, pale, x0=.17, r=.16):
    """A ferret's or badger's mask."""
    k = mix(k, pale, step(E, -E, math.hypot(p.x * .95, (z + .16) * 1.1) - .20))
    return mix(k, mask, step(.04, -.04, math.hypot((abs(p.x) - x0) / (r * 1.5), (z - .05) / r) - 1))


def bramblet():
    c = Critter(1.80, .58, "#2e1a12")
    b = c.b["hips"]
    b.location.z = .50
    fur, dark, pale = "#c49a72", "#6d4a35", "#f6e8d4"
    soft(b, (0, 0, .06), (.37, .34, .50), lambda p: mix(fur, pale, step(E, -E, math.hypot(p.x * 1.05, (p.z + .06) * .75) - .22) * (p.y < 0)), pear(.12), det=6)
    berry = bone("berry", b, (0, -.355, .10))
    soft(berry, (0, 0, 0), (.085, .06, .085), "#8d1f4f", det=4, coat=.8, rough=.2)
    leaf(berry, (0, -.01, .07), (0, .7, 0), (.04, .015, .10), "#6fb84e", .8, w=.009, det=3)
    c.head = "head"
    head = c.bone("head", b, (0, -.04, .46))
    soft(head, (0, 0, .34), (.45, .41, .39), lambda p: cheeks(_mask(lin(fur), p, p.z - .36, dark, pale), p, .33, .22, .075) if p.y < 0 else lin(fur), snout(.12), det=6)
    c.eyes2(head, .175, -.355, .40, .100, yaw=.36, iris="#5a3218", lines="#ffffff")
    _nose(head, (0, -.535, .26), (.062, .044, .044))
    c.mouth(head, -.515, .175, .08, cat=True)
    for s in (-1, 1):
        ear(c, head, s, (s * .33, .02, .56), (.12, .07, .10), fur, "#ffb3bd", .5, .0, wave=.6)
        for z in (.0, -.06):
            line(head, [(s * .22, -.44, .24 + z), (s * .46, -.46, .26 + z * 1.6)], .008, "#2e1a12", 6)
        c.leg(s, b, (s * .19, -.04, -.40), .04, .12, fur, (.13, .17, .08), dark, foot_z=.02)
        c.arm(s, b, (s * .28, -.12, .28), .32, [.076, .068, .060], lambda p: mix(dark, fur, step(-.26, -.16, p.z)), "nub", dark, .76, rest=(-.12, -.60, .52))
    t = c.bone("tail", b, (.27, .20, -.26), (0, 0, -.35))
    ps = [(0, 0, 0), (.26, .06, -.02), (.46, .06, .16), (.42, .04, .42), (.22, .02, .46), (.18, .02, .32)]
    limb(t, ps, [.055, .055, .052, .048, .042, .032], "#5fae48", n=50, seg=14)
    for k, p in enumerate(spline(ps, 12)[1:-1]):
        leaf(t, p, (0, k * 1.9, 0), (.024, .018, .085), "#3f8a34", .9, w=.008, det=2)
    leaf(t, ps[2], (0, 1.0, 0), (.055, .018, .16), "#8bd45e", .7, w=.010)
    c.sway(t, .05, .10, .22, .8)
    c.crown = ("head", (0, 0, .84))
    return c


def thornferret():
    c = Critter(1.10, .84, "#2e1a12")
    fur, dark, pale = "#b8875e", "#6d4a35", "#f6e8d4"
    b = quad(c, (.25, .62, .23), .44, lambda p: mix(fur, "#5fae48", step(-.015, .015, p.z - .13 - .035 * math.sin(p.y * 13))), (.18, .075), fur, pale, .15, (-.42, .42), (.09, .115, .065),
             lambda n, p: Vector((p.x, p.y, p.z + .05 * (1 - n.y * n.y))))
    for y, s in ((-.25, 1), (.05, -1), (.30, 1)):
        for q in (0, .09):
            soft(b, (s * .10 + q * .3, y + q, .25), (.052,) * 3, "#8d1f4f", det=3, w=.010, coat=.8)
        leaf(b, (s * .06, y - .06, .24), (.6, s * .8, 0), (.05, .018, .15), "#8bd45e", .7, w=.010, det=3)
    c.head = "head"
    head = c.bone("head", b, (0, -.60, .20))
    soft(head, (0, 0, .06), (.29, .28, .25), lambda p: cheeks(_mask(lin(fur), p, p.z - .06, dark, pale, .12, .10), p, .20, -.02, .05) if p.y < 0 else lin(fur), snout(.11), det=6)
    c.eyes2(head, .115, -.235, .095, .070, yaw=.38, iris="#5a3218", lines="#ffffff")
    _nose(head, (0, -.385, .005), (.046, .034, .034))
    c.mouth(head, -.370, -.055, .055, cat=True)
    for s in (-1, 1):
        ear(c, head, s, (s * .19, .04, .20), (.085, .055, .075), fur, "#ffb3bd", .5, .0, wave=.7)
    t = c.bone("tail", b, (0, .58, .06))
    limb(t, [(0, 0, 0), (0, .20, .05), (0, .36, .20), (0, .42, .36)], [.10, .125, .12, .06], dark, n=24)
    c.sway(t, .12, 0, .28, .8)
    c.crown = ("head", (0, 0, .42))
    return c


def hedgewyrm():
    c = Critter(1.45, .84, "#1f3a18")
    c.side_yaw, c.front_yaw = 1.05, .62
    b = c.b["hips"]
    b.location.z = .52
    names = []
    for k, (y, z, r) in enumerate(((-.36, .38, .27), (-.20, .06, .29), (.16, -.02, .27), (.46, .02, .23), (.68, .12, .17))):
        g = c.bone(f"seg{k}", b, (0, y, z))
        names.append(f"seg{k}")
        soft(g, (0, 0, 0), (r, r, r), lambda p, r=r: mix("#3d8a35", "#74c250", step(-r * .5, r * .6, p.z)), woolly(16, .045), det=5)
        if k in (1, 2, 3):
            f = bone("rose", g, (r * .86, -.05, r * .45))
            soft(f, (0, 0, 0), (.065, .065, .065), "#ff9ec2", det=3, w=.010)
            soft(f, (.025, -.035, .02), (.036, .036, .036), "#fff0f6", det=3, w=0)
            f = bone("rose", g, (-r * .55, -.10, r * .75))
            soft(f, (0, 0, 0), (.060, .060, .060), "#ff9ec2", det=3, w=.010)
    t = c.bone("tail", b, (0, .80, .20))
    limb(t, [(0, 0, 0), (0, .10, .12), (0, .02, .20), (0, -.04, .12)], [.085, .075, .06, .04], "#4f9d40", n=20)
    c.sway(t, .1, 0, .2)
    c.head = "head"
    head = c.bone("head", b, (0, -.52, .62))

    def hc(p):
        return cheeks(mix("#4f9d40", "#84cf5c", step(-.2, .2, p.z)), p, .20, -.05, .065)
    soft(head, (0, 0, 0), (.30, .29, .27), hc, lambda n, p: snout(.12)(n, woolly(20, .03)(n, p) if n.y > -.4 else p), det=6)
    c.eyes2(head, .130, -.250, .065, .085, yaw=.38, iris="#2f5a1c", lines="#1f3a18")
    c.mouth(head, -.380, -.095, .070)
    for s in (-1, 1):
        antenna(c, head, s, (s * .11, .02, .23), .26, "#7a5236", None, .028, .30, .06, .7)
    for s in (-1, 1):
        for y, z in ((-.56, .34), (-.54, .16), (-.42, -.04)):  # three pairs of short pointed true legs in front
            limb(b, [(s * .13, y + .10, z), (s * .17, y - .03, z - .02), (s * .15, y - .10, z - .07)], [.046, .038, .014], "#4a7a30", n=10, seg=10, w=.011)
        for y, ph in ((.12, 0), (.32, .35), (.52, .7)):  # and stubby sucker feet behind
            c.leg(s, b, (s * .13, y, -.20), .22, .072, "#5fae48", (.080, .080, .045), "#3d8a35", phase=ph, toe=.0, foot_z=.03)
    crawler(c, names[2:], .05)
    c.crown = ("head", (0, 0, .48))
    return c


def budling():
    c = Critter(1.80, .66, "#4a1530")
    b = c.b["hips"]
    b.location.z = .80
    pink = "#f58fbb"

    def drop(n, p):
        u = max(0.0, n.z)
        k = 1 - .60 * u ** 1.6
        return Vector((p.x * k, p.y * k, p.z * (1 + .45 * u ** 3)))

    def col(p):
        a = math.atan2(p.x, -p.y)
        k = mix(pink, "#ffc0da", .55 * step(.2, .9, math.cos(a * 5)))
        k = mix(k, "#d9669a", step(.05, .02, abs(math.sin(a * 2.5 + 1.57)) * (.7 + p.z * .3)) * .8)
        return mix("#74b85a", k, step(-.02, .02, p.z + .30 - .13 * abs(math.sin(a * 2.5))))  # the green cup it grew from
    soft(b, (0, 0, 0), (.50, .45, .55), col, drop, det=7, coat=.3)
    soft(b, (0, -.355, -.005), (.30, .118, .155), "#3a1028", det=5)  # the gap it peeps out of
    for s in (-1, 1):
        c.eye(b, (s * .125, -.440, .02), .080, s, .22, "#6a2a4a", lines="#ffd6e6")
        soft(b, (s * .34, -.32, -.13), (.06, .02, .04), "#ff6f9d", det=3, w=0)
    for k in range(6):
        a = k / 6 * math.tau + .52
        o = bone("sepal", b, (math.sin(a) * .16, -math.cos(a) * .15, -.50))
        o.rotation_euler = (0, 0, a)
        leaf(o, (0, 0, 0), (.62, 0, 0), (.20, .03, .46), lambda p: mix("#4f9438", "#8bd45e", step(.0, .3, p.z)), .85, cup=-.06)
    limb(b, [(0, 0, -.62), (0, 0, -.46)], [.07, .08], "#5fae48", n=6, seg=14)
    for s in (-1, 1):
        c.arm(s, b, (s * .40, -.06, -.16), .34, [.052, .048, .046], "#5fae48", "fin", "#7ccf58", 1.15, rest=(.80, -.10, .25))
        c.leg(s, b, (s * .05, 0, -.60), .07, .055, "#5fae48", (.17, .13, .06), "#7ccf58", toe=.03, foot_z=.03)
        c.legs[-1][1].location.x = s * .13
    c.reach = 1.1
    c.crown = ("hips", (0, 0, .86))
    return c


def petalskirt():
    c = Critter(1.80, .52, "#4a1530")
    b = c.b["hips"]
    b.location.z = .60
    pink, skin = "#f58fbb", "#fff0ea"
    soft(b, (0, 0, .30), (.115, .105, .24), "#6fb84e", det=5)
    skirt = c.bone("skirt", b, (0, 0, .24))
    for layer, (n, L, a0, col) in enumerate(((11, .42, .75, "#d9669a"), (10, .36, .95, pink))):
        for k in range(n):
            o = bone("p", skirt, (0, 0, -.01 + layer * .03))
            o.rotation_euler = (0, 0, (k + layer * .5) / n * math.tau)
            leaf(o, (0, -.07, 0), (math.pi - a0, 0, 0), (.115, .035, L), lambda p, col=col: mix(col, "#ffd0e4", step(.05, .38, p.z)), .0, cup=.02, det=4, w=.011)
    c.sway(skirt, .05, .08, .10, .5)
    c.head = "head"
    head = c.bone("head", b, (0, -.02, .50))
    soft(head, (0, 0, .25), (.31, .29, .29), lambda p: cheeks(mix(skin, "#ffc0da", step(-.01, .01, p.z - .41 + .3 * p.x * p.x)), p, .20, .17, .065), det=6)
    c.eyes2(head, .125, -.255, .265, .082, yaw=.34, iris="#8a3a62", lines="#4a1530")
    c.mouth(head, -.285, .155, .065)
    hair = c.bone("hair", head, (0, 0, .48))
    for a, L, col in ((-.85, .26, pink), (.85, .26, pink), (-.42, .32, "#ffa9cb"), (.42, .32, "#ffa9cb"), (0, .36, pink)):
        leaf(hair, (a * .08, 0, -.04), (.08, a, 0), (.105, .05, L), col, .1, w=.012)
    c.sway(hair, .08, .08, 0, .6)
    for s in (-1, 1):
        w = c.bone(f"armb{s}", b, (s * .14, 0, .42), (0, -s * .75, 0))
        leaf(w, (0, -.02, .02), (math.pi + .12, 0, 0), (.105, .030, .40), lambda p: mix("#7ccf58", "#4f9d40", step(.014, .005, abs(p.x))), .75, cup=.03, w=.012)
        c.wavers.append((w, (0, -s, 0), .85, s))
        c.sway(w, .05, s * .10)
        c.leg(s, b, (s * .11, 0, .04), .50, .042, "#6fb84e", (.085, .15, .050), "#5fae48", toe=.05, foot_z=.04)
    c.crown = ("head", (0, 0, .84))
    return c


def florabelle():
    c = Critter(1.55, .82, "#3a1530")
    c.side_yaw, c.front_yaw = 1.05, .85
    b = c.b["hips"]
    b.location.z = .34
    white = "#ffffff"
    soft(b, (0, .08, 0), (.40, .60, .32), lambda p: mix("#dcdcef", white, step(-.28, .0, p.z)), lambda n, p: Vector((p.x, p.y, p.z + .10 * max(0, n.y) ** 2)), det=6)
    neck = c.bone("neck", b, (0, -.36, .12))
    limb(neck, [(0, .02, -.04), (0, -.18, .14), (0, -.12, .42), (0, .02, .66), (0, -.04, .86)], [.17, .125, .098, .090, .10], white, n=44, seg=22)
    c.sway(neck, .06, 0, .04, .5)
    c.head = "head"
    head = c.bone("head", neck, (0, -.08, .90))
    soft(head, (0, 0, .04), (.20, .22, .19), lambda p: cheeks(lin(white), p, .14, -.01, .05), det=5)
    c.eyes2(head, .105, -.165, .085, .068, yaw=.50, iris="#8a3a62", lines="#3a1530")
    soft(head, (0, -.27, .015), (.062, .15, .048), lambda p: mix("#ff9a4a", "#3a1530", step(-.38, -.40, p.y)), lambda n, p: Vector((p.x * (1 - .5 * max(0, -n.y)), p.y, p.z * (1 - .4 * max(0, -n.y)))), det=4, w=.012)
    for a in (-.5, 0, .5):
        leaf(head, (0, .04, .18), (-.4, a, 0), (.045, .025, .15), "#c84f8e", .5, w=.010, det=3)
    fan = c.bone("fan", b, (0, .34, .16))
    for layer, (r, L, col, tip) in enumerate((( .52, .62, "#b84583", "#d9669a"), (.36, .50, "#f58fbb", "#ffc0da"), (.20, .36, "#ffd0e4", "#ffffff"))):
        for k in range(5):
            a = (k - 2) / 2 * r * 1.9
            leaf(fan, (0, -.10 * layer, 0), (-.55 + .20 * layer, a, 0), (.15 - .02 * layer, .035, L), lambda p, c0=col, c1=tip: mix(c0, c1, step(.0, .5, p.z)), .55, cup=.03, w=.011)
    c.sway(fan, .05, .05, 0, .7)
    for s in (-1, 1):
        w = c.bone(f"wing{s}", b, (s * .36, -.10, .10), (0, s * .15, 0))
        for k, (dz, L) in enumerate(((-.02, .52), (.08, .44))):
            leaf(w, (s * .02, 0, dz), (-1.45, 0, 0), (.05, .13, L), ("#f58fbb", "#ffc0da")[k], .4, w=.012)
        c.wings.append((w, s, .9))
    c.wavers.append((neck, (0, 1, 0), .22, 0))

    def creeps(bones, step_, stride, beat):
        if step_ is not None:
            bones["hips"].rotation_euler.x += .05 * math.sin(step_ * math.tau)
            bones["neck"].rotation_euler.x += .09 * math.cos(step_ * math.tau)
    c.creeps = creeps
    from water import _bird_feet
    _bird_feet(c, b, .17, .06, -.24, .07, "#3a3040", k=1.0, web=True)
    c.crown = ("head", (0, 0, .36))
    return c


def _six(b, x, y, z, long, c="#3a261c", r=.030, spread=.12):
    """Six thin jointed legs tucked under a flying insect."""
    for s in (-1, 1):
        for k in range(3):
            at = (s * x, y + k * spread, z)
            limb(b, [at, (at[0] + s * long * .45, at[1] - .03, at[2] - long * .30), (at[0] + s * long * .30, at[1] - .02, at[2] - long)], [r, r * .85, r * .45], c, n=12, seg=8, w=.010)


def _beewing(c, b, s, at, size=(.17, .05, .34), tilt=.55, amount=.9):
    w = c.bone(f"wing{s}", b, at, (-.15, s * tilt, 0))
    a, t, h = size
    soft(w, (0, 0, h * .8), (a, t, h * .8), lambda p: mix("#c9d6e6", "#f4faff", step(.1, .5, p.z)), lambda n, p: Vector((p.x * (1 + .25 * n.z), p.y, p.z)), det=4)
    c.wings.append((w, s, 0))
    c.wavers.append((w, (0, s, 0), .6, s))
    return w


def pollipuff():
    c = Critter(1.70, .60, "#4a3410")
    b = c.b["hips"]
    b.location.z = 1.02
    gold = "#ffd23f"
    c.b["hips"].location.z = 1.0
    soft(b, (0, 0, 0), (.54, .50, .52), lambda p: cheeks(mix("#eaa92b", gold, step(-.45, .0, p.z)), p, .36, -.09, .085, "#ff9f6a"), woolly(90, .045, lambda n, p: p), det=6)
    c.eyes2(b, .195, -.445, .06, .115, yaw=.36, iris="#6a4a14", lines="#4a3410")
    c.mouth(b, -.510, -.095, .090)
    for s in (-1, 1):
        _beewing(c, b, s, (s * .22, .06, .40))
    _six(b, .14, -.16, -.44, .24, r=.034, spread=.15)
    c.crown = ("hips", (0, 0, .78))
    return c


def hummbud():
    c = Critter(1.75, .58, "#4a3410")
    b = c.b["hips"]
    b.location.z = 1.08
    gold = "#ffd23f"
    soft(b, (0, 0, 0), (.50, .46, .50), lambda p: cheeks(mix("#4a3020", gold, step(-.265, -.245, p.z)), p, .33, -.06, .08, "#ff9f6a"), woolly(80, .04), det=6)
    c.eyes2(b, .180, -.415, .07, .108, yaw=.36, iris="#6a4a14", lines="#4a3410")
    c.mouth(b, -.475, -.075, .085)
    for s in (-1, 1):
        _beewing(c, b, s, (s * .30, .08, .32), (.16, .05, .30), .75)
        antenna(c, b, s, (s * .12, -.02, .44), .16, "#4a3020", "#4a3020", .026, .35, .03, .0, .060)
    k = c.bone("basket", b, (0, -.04, -.62))
    for s in (-1, 1):
        limb(k, [(s * .22, 0, .05), (s * .20, 0, .28)], [.02, .02], "#8d5527", n=4, seg=8, w=.010)

    def weave(p):
        q = (math.floor(p.z / .055) + math.floor(math.atan2(p.x, p.y) * 5)) % 2
        return mix("#c98a4a", "#a5682f", q)
    soft(k, (0, 0, -.02), (.25, .21, .15), weave, lambda n, p: (lambda v: Vector((v.x * (1 + .5 * v.z), v.y * (1 + .5 * v.z), v.z)))(squarish(4)(n, p)), det=5)
    ring(k, (0, 0, .10), .27, .225, .030, "#8d5527", n=40)
    for x, y, col in ((-.12, -.05, "#ff9ec2"), (.02, -.09, "#8fd0ff"), (.14, -.03, "#ffb1d4"), (.02, .08, "#fff0a0")):
        soft(k, (x, y, .14), (.078, .078, .075), col, det=3, w=.010)
    c.sway(k, .10, .10, 0, .8)
    _six(b, .30, -.20, -.30, .24, r=.032, spread=.14)
    c.crown = ("hips", (0, 0, .72))
    return c


def hiveheart():
    c = Critter(1.85, .60, "#2e1a12")
    b = c.b["hips"]
    b.location.z = .56
    gold, dark, robe = "#ffc93a", "#3a261c", "#6d3aa8"
    soft(b, (0, -.02, .04), (.33, .30, .48), lambda p: mix(gold, dark, step(-.1, .1, math.sin((p.z + .02) * 25))), pear(.12), det=6)
    cape = c.bone("cape", b, (0, .06, .44))
    vs, fs, S, R = [], [], 40, 14
    for i in range(S + 1):
        a = -2.35 + 4.7 * i / S
        for j in range(R + 1):
            t = j / R
            r = .27 + .33 * t ** .8 + .025 * math.cos(a * 9) * t
            vs.append((math.sin(a) * r, math.cos(a) * r * .85, -.92 * t))
    for i in range(S):
        for j in range(R):
            q = i * (R + 1) + j
            fs.append([q, q + 1, q + R + 2, q + R + 1])
    o = mesh("cape", cape, vs, fs, mat("cape", rough=.6, attr=True), tint=lambda p, n: mix(robe, "#fff6e4", step(-.83, -.85, p[2])))
    d = o.modifiers.new("t", "SOLIDIFY")
    d.thickness, d.offset = .03, 0
    inked(o)
    ring(cape, (0, -.05, .0), .27, .26, .075, "#fff6e4", n=44)
    c.sway(cape, .04, .03, .05, .7)
    c.head = "head"
    head = c.bone("head", b, (0, -.04, .52))
    soft(head, (0, 0, .24), (.31, .29, .29), lambda p: cheeks(lin(gold), p, .21, .16, .065, "#ff9f6a"), det=6)
    c.eyes2(head, .120, -.255, .265, .082, yaw=.34, iris="#6a4a14", lines="#2e1a12")
    c.mouth(head, -.285, .150, .065)
    for x, z in ((-.10, .50), (.10, .50), (0, .52), (-.05, .60), (.05, .60), (0, .69)):
        o = bone("hex", head, (x, -.10, z))
        o.rotation_euler = (-.25, 0, 0)
        outline_shape(o, (0, 0, 0), [(math.sin(q * math.pi / 3) * .062, math.cos(q * math.pi / 3) * .062) for q in range(6)], .06, "#ffa51f", w=.010)
    for s in (-1, 1):
        antenna(c, head, s, (s * .20, 0, .44), .20, dark, dark, .020, .55, .08, .0, .038)
        _beewing(c, b, s, (s * .22, .22, .42), (.17, .05, .36), 1.15)
        c.leg(s, b, (s * .14, -.04, -.42), .04, .055, dark, (.060, .110, .045), dark, toe=.05, foot_z=.04)
        limb(b, [(s * .26, -.16, .30), (s * .42, -.26, .20), (s * .44, -.27, .34 if s > 0 else .06)], [.044, .040, .026], dark, n=14, seg=12, w=.012)
        limb(b, [(s * .27, -.17, .10), (s * .40, -.28, .02), (s * .30, -.36, -.08)], [.042, .038, .024], dark, n=14, seg=12, w=.012)
    st = c.bone("staff", b, (.44, -.22, .20))
    limb(st, [(0, 0, -.62), (0, 0, .26)], [.024, .024], "#a9672f", n=6, seg=10, w=.011)
    outline_shape(st, (0, 0, .36), [(math.sin(q * math.pi / 3) * .115, math.cos(q * math.pi / 3) * .115) for q in range(6)], .08, "#ffb52e", w=.012)
    c.sway(st, 0, .05)
    c.crown = ("head", (0, 0, .80))
    return c


def _fox_head(c, head, k=1.0, fur="#f5b942", pale="#fff6e4", dark="#4a2c10"):
    def hc(p):
        x, z = abs(p.x) / k, p.z / k - .30
        q = mix(fur, pale, step(E, -E, z + .02 + .62 * max(0, .20 - x) - .10 * step(.2, .4, x)) * (p.y < 0))
        return cheeks(q, p, .33 * k, .20 * k, .075 * k)
    soft(head, (0, 0, .30 * k), (.47 * k, .41 * k, .37 * k), hc, snout(.13 * k), det=6)
    c.eyes2(head, .180 * k, -.355 * k, .35 * k, .098 * k, yaw=.38, iris="#6a3f1f", lines=dark)
    _nose(head, (0, -.535 * k, .21 * k), (.060 * k, .042 * k, .042 * k), "#2a1810")
    c.mouth(head, -.515 * k, .13 * k, .08 * k, cat=True)


def dandelet():
    c = Critter(1.75, .56, "#4a2c10")
    b = c.b["hips"]
    b.location.z = .42
    fur, pale = "#f5b942", "#fff6e4"
    soft(b, (0, 0, .06), (.33, .30, .40), lambda p: mix(fur, pale, step(E, -E, oval(p.x, p.z, 0, .20, .16, .20) * .15) * (p.y < 0)), pear(.12), det=6)
    c.head = "head"
    head = c.bone("head", b, (0, -.03, .38))
    _fox_head(c, head)
    for s in (-1, 1):
        ear(c, head, s, (s * .27, .02, .52), (.16, .085, .25), lambda p: mix(fur, "#8a4f1c", step(.36, .40, p.z)), "#a8642a", .28, .88, wave=.5)
    c.sit(b, .12, .10, .42, .075, fur, pale, y=-.24, haunch=.155, hx=.25)
    t = c.bone("tail", b, (.12, .24, -.18))
    limb(t, [(0, 0, 0), (.24, .08, .0), (.40, .08, .18), (.40, .06, .42)], [.065, .070, .062, .040], fur, n=26)
    puff(c, t, (.41, .04, .66), .30, lag=.8)
    c.sway(t, .05, .08, .20, .8)
    c.crown = ("head", (0, 0, 1.00))
    return c


def _slim_fox(c, b, head, fur, pale, dark):
    def hc(p):
        return cheeks(mix(fur, pale, step(.0, -.03, p.z - .04 + .16 * step(-.1, -.4, p.y) * 0) * step(.1, -.05, p.y)), p, .17, .05, .055)
    soft(head, (0, -.02, .10), (.25, .29, .23), hc, lambda n, p: snout(.24, .60, -.2, .5)(n, p), det=6)
    c.eyes2(head, .125, -.235, .145, .075, yaw=.50, iris="#6a3f1f", lines=dark)
    _nose(head, (0, -.545, .06), (.046, .036, .036), "#2a1810")
    c.mouth(head, -.500, -.005, .060, cat=True)
    for s in (-1, 1):
        e = ear(c, head, s, (s * .13, .06, .26), (.095, .06, .17), lambda p: mix(fur, "#3a2010", step(.20, .23, p.z)), "#a8642a", .22, .88, wave=.6)
        puff(c, e, (0, 0, .42), .10, n=12)


def puffpaw():
    c = Critter(1.72, .80, "#4a2c10")
    fur, pale = "#f0ae3c", "#fff6e4"
    b = quad(c, (.27, .52, .27), .72, lambda p: mix(fur, "#ffd98a", step(-.08, -.16, p.z)), (.42, .070), "#d9942c", pale, .15, (-.32, .34), (.085, .115, .065))
    neck = c.bone("neck", b, (0, -.38, .12))
    limb(neck, [(0, .04, -.06), (0, -.06, .12), (0, -.10, .28)], [.19, .155, .15], lambda p: mix(fur, pale, step(E, -E, abs(p.x) - .08) * (p.y < -.06)), n=20, seg=30)
    c.head = "head"
    _slim_fox(c, b, c.bone("head", neck, (0, -.12, .30)), fur, pale, "#4a2c10")
    t = c.bone("tail", b, (0, .46, .08))
    limb(t, [(0, 0, 0), (0, .18, .06), (0, .28, .24), (0, .26, .46)], [.060, .068, .062, .036], fur, n=24)
    puff(c, t, (0, .26, .66), .22, lag=.8)
    c.sway(t, .08, 0, .25, .8)
    c.crown = ("head", (0, 0, .82))
    return c


def galefluff():
    c = Critter(1.55, .86, "#2a3048")
    fur, white = "#f0ae3c", "#ffffff"
    b = quad(c, (.34, .54, .33), .64, lambda p: mix("#d3daf0", white, step(-.30, .0, p.z)), (.22, .065), white, white, .18, (-.32, .34), (.08, .11, .06), woolly(40, .06))
    c.head = "head"
    _slim_fox(c, b, c.bone("head", b, (0, -.50, .22)), fur, "#fff6e4", "#2a3048")
    t = c.bone("tail", b, (0, .46, .08))
    limb(t, [(0, 0, 0), (0, .24, .02), (0, .46, .20), (0, .50, .52), (0, .40, .70)], [.11, .19, .235, .20, .06], lambda p: mix("#dfe5f7", white, step(.0, .3, p.z)), n=40, seg=30)
    c.sway(t, .12, 0, .30, .8)
    c.crown = ("head", (0, 0, .82))
    return c


def inchrose():
    c = Critter(1.10, .82, "#1f3a18")
    c.side_yaw, c.front_yaw = 1.15, .75
    b = c.b["hips"]
    green = "#8bd45e"

    def ringed(p):
        return mix(green, "#5fae48", step(.6, .95, math.sin((p.y * 1.0 + p.z * .6) * 42)))
    body = c.bone("body", b, (0, 0, 0))
    limb(body, [(0, .86, .12), (0, .62, .12), (0, .38, .36), (0, .14, .52), (0, -.12, .36), (0, -.32, .13), (0, -.50, .14)], [.10, .125, .13, .135, .13, .13, .13], ringed, n=90, seg=26)
    for y in (-.30, -.40, -.50):
        for s in (-1, 1):
            limb(body, [(s * .07, y, .10), (s * .14, y - .02, .05), (s * .11, y - .05, .012)], [.026, .021, .010], "#3f7a2c", n=8, seg=8, w=.009)
    for y in (.80, .66):
        for s in (-1, 1):
            soft(body, (s * .08, y, .035), (.045, .045, .035), "#5fae48", det=3, w=.010)
    neck = c.bone("neck", b, (0, -.48, .14))
    limb(neck, [(0, 0, 0), (0, -.12, .12), (0, -.14, .28)], [.13, .12, .11], green, n=16, seg=24)
    c.sway(neck, .10, 0, .05)
    c.head = "head"
    head = c.bone("head", neck, (0, -.14, .34))

    def bud(n, p):
        u = max(0.0, n.z)
        k = 1 - .62 * u ** 1.6
        return Vector((p.x * k, p.y * k, p.z * (1 + .5 * u ** 3)))
    soft(head, (0, 0, .16), (.255, .235, .25), lambda p: cheeks(mix("#f0608d", "#ff9ab8", step(.0, .4, .5 + .5 * math.cos(math.atan2(p.x, -p.y) * 5))), p, .165, .10, .05), bud, det=6)
    c.eyes2(head, .100, -.200, .185, .072, yaw=.34, iris="#8a2a4a", lines="#4a1530")
    c.mouth(head, -.225, .085, .055)
    for k in range(6):
        o = bone("s", head, (0, 0, -.06))
        o.rotation_euler = (0, 0, k / 6 * math.tau + .5)
        leaf(o, (0, -.05, 0), (.85, 0, 0), (.095, .02, .24), "#5fae48", .85, cup=-.04, w=.010, det=3)
    c.wavers.append((neck, (0, 1, 0), .30, 0))

    def creeps(bones, step_, stride, beat):
        if step_ is not None:
            g = math.sin(step_ * math.tau)
            bones["body"].scale = (1, 1 - .13 * g, 1 + .22 * g)
            bones["neck"].location.y += .066 * g
            bones["neck"].location.z += .03 * g
            bones["neck"].rotation_euler.x += .15 * g
    c.creeps = creeps
    c.crown = ("head", (0, 0, .56))
    return c


def cocoonrose():
    c = Critter(1.70, .44, "#4a1530")
    b = c.b["hips"]
    b.location.z = .92
    red, pale = "#d93a6d", "#f58fbb"

    def spin(n, p):
        k = (1 - abs(n.z) ** 2.2 * .45)
        return Vector((p.x * k, p.y * k, p.z)) + n * .022 * math.sin(p.z * 17 + math.atan2(n.x, -n.y) * 1.0)

    def col(p):
        a = math.atan2(p.x, -p.y)
        k = mix(red, pale, step(-.15, .15, math.sin(p.z * 17 + a - .4)))
        k = mix(k, "#6fb84e", step(-.52, -.56, p.z + .05 * math.sin(a * 3)))
        k = mix(k, "#ffd9c8", step(E, -E, oval(p.x, p.z, 0, .02, .25, .155) * .15) * (p.y < 0))
        return cheeks(k, p, .19, -.03, .05)
    soft(b, (0, 0, 0), (.40, .37, .70), col, spin, det=6)
    c.eyes2(b, .110, -.355, .045, .070, yaw=.26, iris="#8a2a4a", lines="#4a1530")
    c.mouth(b, -.385, -.055, .055)
    limb(b, [(0, 0, .66), (0, 0, .84), (.01, 0, 1.0)], [.018, .014, .012], "#ffffff", n=6, seg=8, w=.009)
    lf = leaf(b, (.02, 0, .62), (0, .9, 0), (.08, .025, .24), "#6fb84e", .8)
    c.b["leaf"] = lf
    c.wavers.append((lf, (0, 1, 0), .6, 0))
    c.sway(lf, 0, .15)
    c.crown = ("hips", (0, 0, .82))
    return c


_UP = [(.0, .02), (.10, .30), (.42, .58), (.76, .56), (.80, .30), (.56, .04), (.22, -.06)]
_DOWN = [(.0, -.02), (.20, .02), (.46, -.06), (.56, -.30), (.38, -.50), (.14, -.40)]


def monarose():
    c = Critter(1.72, .86, "#4a0f24")
    b = c.b["hips"]
    b.location.z = 1.0
    red, rim = "#f0506f", "#8d1f3f"

    def up(p):
        d = math.hypot(p.x - .52, p.z - .36)
        k = mix(red, "#ff8aa0", step(.17, .15, d))
        a = math.atan2(p.z - .36, p.x - .52)
        k = mix(k, rim, step(.05, .03, abs((d / .075 - a / math.tau) % 1 - .5) * .16 + .02) * step(.15, .14, d))
        return mix(k, rim, step(.50, .56, p.z) * step(.2, .3, p.x) * .8)

    def down(p):
        return mix(red, "#d93a5f", step(.5, .9, math.sin(math.atan2(p.z, p.x) * 9)))
    for s in (-1, 1):
        w = wing(c, b, s, (s * .06, .06, .06), _UP, .045, up, .30, .18)
        wing(c, b, s, (s * .06, .09, .0), _DOWN, .045, down, .20, .18)
        antenna(c, b, s, (s * .07, 0, .44), .30, rim, rim, .018, .30, .10, .5, .036)
    limb(b, [(0, 0, .12), (0, 0, -.12), (0, 0, -.42)], [.105, .10, .05], lambda p: mix(rim, "#b03050", step(.2, .8, math.sin(p.z * 42))), n=30, seg=20)
    c.head = "head"
    head = c.bone("head", b, (0, -.03, .20))
    soft(head, (0, 0, .13), (.20, .19, .19), lambda p: cheeks(mix("#b03050", "#ffd9c8", step(E, -E, oval(p.x, p.z, 0, .11, .155, .125) * .12) * (p.y < 0)), p, .12, .07, .04), det=5)
    c.eyes2(head, .080, -.165, .14, .062, yaw=.32, iris="#8a2a4a", lines="#4a0f24")
    c.mouth(head, -.190, .06, .045)
    _six(b, .06, -.07, .06, .20, "#4a0f24", .020, .05)
    c.crown = ("head", (0, 0, .62))
    return c


def _candle(par, r, h, top="#ffffff", body="#ffedc4", drips=7):
    def drip(a):
        return h * (.74 + .10 * math.sin(a * drips) + .05 * math.sin(a * 3 + 1))
    return lambda p: mix(body, top, step(-.012, .012, p.z - drip(math.atan2(p.x, p.y)))), lambda n, p: squarish(5)(n, p)


def wickling():
    c = Critter(1.80, .48, "#4a2c10")
    c.wave_up = .08
    b = c.b["hips"]
    b.location.z = .20
    col, shape = _candle(b, .32, 1.10)
    soft(b, (0, 0, .56), (.34, .31, .56), lambda p: cheeks(lin(col(p)) if isinstance(col(p), str) else col(p), p, .235, .43, .07), lambda n, p: shape(n, p) + Vector((n.x, n.y, 0)) * .02 * step(-.01, .02, p.z - .24), det=6)
    c.eyes2(b, .140, -.300, .57, .092, yaw=.26, iris="#6a3f1f", lines="#4a2c10")
    c.mouth(b, -.325, .43, .070)
    limb(b, [(0, 0, 1.08), (0, 0, 1.20)], [.022, .020], "#3a2418", n=4, seg=8, w=.009)
    flame(c, b, (0, 0, 1.16), 1.15)
    for s in (-1, 1):
        c.arm(s, b, (s * .31, -.03, .52), .32, [.070, .066, .064], "#ffedc4", "nub", None, rest=(.75, -.10, .45))
        c.leg(s, b, (s * .14, 0, -.02), .07, .085, "#ffedc4", (.10, .13, .075), "#ffedc4", toe=.03, foot_z=.03)
    c.reach = 1.1
    c.crown = ("hips", (0, 0, 1.58))
    return c


def lanternkin():
    c = Critter(1.80, .58, "#33200f")
    b = c.b["hips"]
    b.location.z = .30
    wood, dark = "#e2b476", "#5a3a22"
    soft(b, (0, 0, .04), (.52, .44, .085), wood, squarish(5), det=5)
    soft(b, (0, 0, 1.18), (.40, .34, .085), wood, squarish(4), det=5)
    ring(b, (0, 0, 1.33), .10, .02, .03, dark, n=30)
    limb(b, [(-.11, 0, 1.24), (-.10, 0, 1.36), (0, 0, 1.42), (.10, 0, 1.36), (.11, 0, 1.24)], [.028] * 3, dark, n=24, seg=10)
    for x in (-.40, .40):
        for y in (-.32, .32):
            limb(b, [(x, y, .10), (x * .92, y * .92, 1.12)], [.038, .034], dark, n=4, seg=10)
    soft(b, (0, -.02, .36), (.20, .18, .27), lambda p: cheeks(mix("#ffedc4", "#ffffff", step(-.01, .01, p.z - .53 - .03 * math.sin(math.atan2(p.x, p.y) * 7))), p, .13, .27, .045), squarish(5), det=5)
    c.eyes2(b, .085, -.180, .36, .062, yaw=.24, iris="#6a3f1f", lines="#4a2c10")
    c.mouth(b, -.200, .265, .048)
    limb(b, [(0, -.02, .62), (0, -.02, .68)], [.016, .015], "#3a2418", n=3, seg=8, w=.008)
    flame(c, b, (0, -.02, .65), .95)
    glass(b, (0, 0, .62), (.40, .33, .52), squarish(5), behind="#7a5638", rim=.0)
    for s in (-1, 1):
        c.leg(s, b, (s * .20, 0, -.02), .13, .075, wood, (.09, .12, .07), wood, toe=.03, foot_z=.03)
    c.wavers.append((c.b["tilt"], (0, 1, 0), .14, 0))
    c.crown = ("hips", (0, 0, 1.48))
    return c


def chandelord():
    c = Critter(1.85, .78, "#33200f")
    b = c.b["hips"]
    b.location.z = .86
    gold, wax = "#e6b03c", "#ffedc4"
    limb(b, [(0, 0, -.34), (0, 0, .0), (0, 0, .40), (0, 0, .58)], [.12, .21, .235, .235],
         lambda p: cheeks(mix(mix(wax, "#ffffff", step(-.012, .012, p.z - .50 - .04 * math.sin(math.atan2(p.x, p.y) * 7))), gold, step(.075, .06, abs(p.z + .08))), p, .165, .21, .05), n=50, seg=36)
    c.eyes2(b, .100, -.215, .33, .078, yaw=.28, iris="#6a3f1f", lines="#4a2c10")
    c.mouth(b, -.240, .205, .060)
    flame(c, b, (0, 0, .74), .95)

    def gem(par, at, k=1.0):
        g = c.bone(f"gem{len(c.b)}", par, at)
        outline_shape(g, (0, 0, -.09 * k), [(0, -.09 * k), (.05 * k, 0), (0, .09 * k), (-.05 * k, 0)], .05 * k, "#d8f1ff", w=.010)
        c.sway(g, .15, .22, 0, len(c.b) * .7)
    gem(b, (0, 0, -.44), 1.5)
    for i, (a, L, up) in enumerate(((1.57, .62, .30), (-1.57, .62, .30), (.75, .46, -.02), (-.75, .46, -.02), (2.6, .46, .06), (-2.6, .46, .06))):
        s = 1 if a > 0 else -1
        r = c.bone(f"branch{i}", b, (0, 0, -.14))
        x, y = math.sin(a), -math.cos(a)
        limb(r, [(x * .10, y * .10, 0), (x * L * .6, y * L * .6, -.12), (x * L, y * L, .02), (x * L, y * L, up)], [.034, .032, .032, .034], gold, n=24, seg=10, w=.011)
        soft(r, (x * L, y * L, up), (.085, .085, .035), gold, det=4, w=.011)
        limb(r, [(x * L, y * L, up + .03), (x * L, y * L, up + .16)], [.045, .042], wax, n=4, seg=12, w=.011)
        flame(c, r, (x * L, y * L, up + .18), .48, lag=i)
        gem(r, (x * L * .8, y * L * .8, -.12), .85)
        c.sway(r, 0, .03 * s, 0, i)
        if i < 2:
            c.wavers.append((r, (0, -s, 0), .26, s))
    c.crown = ("hips", (0, 0, 1.06))
    return c


def glowgrub():
    c = Critter(1.15, .82, "#4a2c10")
    c.side_yaw, c.front_yaw = 1.05, .62
    b = c.b["hips"]
    b.location.z = .32
    names = []
    for k in range(5, 0, -1):
        r = .26 - .025 * k
        g = c.bone(f"seg{k}", b, (0, -.38 + k * .235, -.035 * k + .02))
        names.append(f"seg{k}")
        soft(g, (0, 0, 0), (r, r * .82, r), lambda p, r=r: mix("#ffb868", "#ffe6ad", step(-r * .3, r * .6, p.z)), det=5, emit=.10)
        for s in (-1, 1) if k <= 3 else ():  # a grub's six legs are all at the front
            c.leg(s, g, (s * r * .55, -.03, -r * .75), .05, .034, "#a5642b", (.036, .055, .028), "#8a4f22", phase=k * .3, toe=.02, foot_z=.01)
    c.head = "head"
    head = c.bone("head", b, (0, -.48, .20))
    soft(head, (0, 0, 0), (.36, .33, .33), lambda p: cheeks(mix("#ffc27a", "#ffe6ad", step(-.25, .15, p.z)), p, .25, -.07, .075, "#ff8f86"), det=6)
    c.eyes2(head, .150, -.285, .055, .098, yaw=.38, iris="#6a3f1f", lines="#4a2c10")
    c.mouth(head, -.325, -.085, .085)
    for s in (-1, 1):
        antenna(c, head, s, (s * .13, 0, .29), .24, "#c9772f", "#ff9a4a", .024, .35, .06, .7, .045)
    crawler(c, names[::-1], .055)
    c.crown = ("head", (0, 0, .56))
    return c


def ashcoon():
    c = Critter(1.80, .46, "#1a1416")
    b = c.b["hips"]
    b.location.z = .88
    ash, hot = "#6e6263", "#ff8a2b"

    def cracks(p):
        d = 9
        for ps in (((-.20, .38), (-.10, .26), (-.18, .14)), ((.12, .40), (.20, .28), (.12, .16)), ((-.12, -.24), (-.02, -.34), (-.10, -.46)), ((.20, -.22), (.12, -.32), (.18, -.42))):
            for (x0, z0), (x1, z1) in zip(ps, ps[1:]):
                t = max(0, min(1, ((p.x - x0) * (x1 - x0) + (p.z - z0) * (z1 - z0)) / ((x1 - x0) ** 2 + (z1 - z0) ** 2)))
                d = min(d, math.hypot(p.x - x0 - t * (x1 - x0), p.z - z0 - t * (z1 - z0)))
        return d if p.y < 0 else 9
    soft(b, (0, 0, 0), (.42, .38, .74), lambda p: mix(mix("#4a4042", ash, step(-.6, .1, p.z)), hot, step(.030, .016, cracks(p))), lambda n, p: Vector((p.x * (1 - .22 * n.z ** 4), p.y * (1 - .22 * n.z ** 4), p.z)), det=6, rough=.6)
    c.eyes2(b, .135, -.350, .0, .100, yaw=.28, iris="#ff7a1a", white="#ffe08a", lines="#ffb13d", pupil=.40)
    c.mouth(b, -.385, -.135, .06, c="#ffb13d")
    st = c.bone("stem", b, (0, 0, .70))
    limb(st, [(0, 0, 0), (0, 0, .13), (.05, 0, .24)], [.055, .045, .055], "#3a3032", n=10)
    c.sway(st, 0, .10)
    c.wavers.append((st, (0, 1, 0), .5, 0))
    c.crown = ("hips", (0, 0, .96))
    return c


def embermoth():
    c = Critter(1.45, .86, "#4a1a0a")
    b = c.b["hips"]
    b.location.z = .72
    red, orange, gold = "#e0523a", "#ff9a4a", "#ffd257"
    pts = [(.0, -.10), (.10, .16), (.42, .30), (.76, .20), (.84, -.04), (.62, -.24), (.26, -.28)]

    def wc(p):
        d = math.hypot((p.x - .42) / .42, (p.z - .02) / .26)
        return mix(mix(gold, orange, step(1.02, .88, d)), "#e0702a", step(.7, .95, math.sin(math.atan2(p.z, p.x) * 11)) * step(.9, .8, d))
    for s in (-1, 1):
        w = c.bone(f"wing{s}", b, (s * .08, .06, .10), (0, 0, s * .15))
        for i in range(8):
            a = .20 + i * .20
            leaf(w, (s * (.45 + .36 * math.sin(a + .12)) - s * .06, .03, .02 + .24 * math.cos(a)), (0, s * (a - .05), 0), (.075, .035, .22), (gold, "#ffb13d")[i % 2], .8, w=.011)
        flat(w, (0, 0, 0), pts, .045, wc, s)
        c.wings.append((w, s, .40))
        a = c.bone(f"antler{s}", b, (s * .07, 0, .50), (0, s * .40, 0))
        limb(a, [(0, 0, 0), (0, 0, .16), (s * .05, 0, .30)], [.026, .024, .020], red, n=8, seg=8, w=.010)
        for z, q in ((.10, .9), (.18, .9), (.25, .8)):
            for e in (-1, 1):
                limb(a, [(0, 0, z), (e * .08 * q, 0, z + .05)], [.020, .017], red, n=3, seg=8, w=.010)
        c.sway(a, .08, s * .08)
        c.wavers.append((a, (0, s, 0), .5, s))
    limb(b, [(0, 0, .10), (0, 0, -.12), (0, 0, -.38)], [.16, .155, .08], lambda p: mix(red, orange, step(-.1, .3, math.sin(p.z * 36))), n=30, seg=24)
    soft(b, (0, -.02, .16), (.21, .18, .10), "#fff3df", woolly(16, .05), det=5)
    c.head = "head"
    head = c.bone("head", b, (0, -.03, .24))
    soft(head, (0, 0, .14), (.215, .20, .195), lambda p: cheeks(lin(red), p, .14, .07, .045, "#ffb08a"), det=5)
    c.eyes2(head, .088, -.170, .155, .070, yaw=.34, iris="#7a2a14", lines="#4a1a0a")
    c.mouth(head, -.200, .065, .05)
    _six(b, .10, -.12, .02, .20, "#7a2a14", .024, .06)
    c.crown = ("head", (0, 0, .62))
    return c


def chilipip():
    c = Critter(1.80, .52, "#4a0f10")
    c.wave_up = .12
    b = c.b["hips"]
    b.location.z = .86
    red = "#ee3b33"

    def col(p):
        k = mix("#c42a2a", red, step(-.55, -.1, p.z))
        k = mix(k, "#ff9a8a", step(E, -E, math.hypot(p.x * 1.1, (p.z + .28) * .75) - .185) * (p.y < 0))
        return cheeks(k, p, .27, .10, .07, "#ff8f86")
    soft(b, (0, 0, 0), (.40, .36, .60), col, lambda n, p: Vector((p.x * (1 - .38 * max(0, -n.z) ** 1.5), p.y * (1 - .38 * max(0, -n.z) ** 1.5), p.z)), det=6, coat=.6, rough=.3)
    c.eyes2(b, .150, -.330, .22, .100, yaw=.32, iris="#7a1a14", lines="#4a0f10")
    c.mouth(b, -.365, .085, .075)
    cap = c.bone("cap", b, (0, 0, .52))
    soft(cap, (0, 0, 0), (.30, .27, .12), "#5fae48", lambda n, p: Vector((p.x * (1 + .16 * math.cos(math.atan2(n.x, n.y) * 6) * (1 - n.z)), p.y * (1 + .16 * math.cos(math.atan2(n.x, n.y) * 6) * (1 - n.z)), p.z - .05 * (1 - max(0, n.z)))), det=5)
    limb(cap, [(0, 0, .08), (.02, 0, .24), (.12, 0, .36)], [.055, .042, .050], "#5fae48", n=14)
    c.sway(cap, 0, .06)
    t = c.bone("tail", b, (.10, .22, -.36))
    limb(t, [(0, 0, 0), (.24, .10, -.10), (.44, .10, .02), (.54, .08, .20)], [.12, .115, .08, .025], red, n=26, rough=.3)
    c.sway(t, .04, .08, .25, .8)
    for s in (-1, 1):
        c.arm(s, b, (s * .34, -.03, .08), .42, [.080, .072, .066], "#c42a2a", "nub", None, rest=(.40, -.12))
        c.leg(s, b, (s * .13, 0, -.52), .22, .082, "#c42a2a", (.105, .15, .08), "#c42a2a", toe=.04, foot_z=.05)
    c.crown = ("hips", (0, 0, .94))
    return c
