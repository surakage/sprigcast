"""Newt, river dragon, firebird, jellyfish, spirit cat."""
from forms import *
from critters import _brows, _dots, _nose


def rillnewt():
    c = Critter(1.25, .74, "#143a5c")
    c.side_yaw, c.front_yaw = 1.15, .72
    b = c.b["hips"]
    b.location.z = .74
    blue, light = "#4db4f2", "#c4e8ff"

    def bc(p):
        k = mix(light, blue, step(-.10, .0, p.z - .02 * math.sin(p.y * 8)))
        for y in (-.05, .18, .41, .62):
            k = mix(k, "#ffd257", step(.045, .030, math.hypot(p.y - y, p.z - .05 - .03 * math.sin(y * 9))) * step(.05, .09, abs(p.x)))
        return k
    c.head = "head"
    head = c.bone("head", b, (0, -.52, .10))
    soft(head, (0, 0, 0), (.37, .34, .34), lambda p: cheeks(mix(blue, light, step(E, -E, math.hypot(p.x, (p.z + .24) * 1.2) - .24) * (p.y < 0)), p, .25, -.07, .07), det=6, coat=.4)
    c.eyes2(head, .165, -.29, .065, .098, yaw=.38, iris="#1f6fb0", lines="#143a5c")
    c.mouth(head, -.335, -.08, .085)
    limb(b, [(0, -.36, .06), (0, -.05, .0), (0, .30, .04)], [.20, .235, .19], bc, n=40, seg=36)
    t = c.bone("tail", b, (0, .28, .04))
    limb(t, [(0, 0, 0), (0, .24, .10), (0, .46, .16), (0, .62, .10)], [.19, .15, .10, .05], blue, n=30, seg=30)
    fin = lambda p: mix("#7fd0ff", "#d8f3ff", step(-.05, .2, p.z))
    crest = bone("crest", t, (0, .10, .14))
    crest.rotation_euler = (0, 0, math.pi / 2)
    flat(crest, (0, 0, 0), [(-.45, .02), (-.30, .20), (0, .12), (.28, .26), (.58, .22), (.62, .0), (.30, -.03), (0, -.02)], .03, fin)
    c.sway(t, .08, 0, .30, .8)
    for s in (-1, 1):  # a newt's four short legs, out to the sides: four toes in front, five behind
        for k, y in enumerate((-.22, .22)):
            f = c.bone(f"limb{s}{k}", b, (s * .15, y, -.06), (0, -s * .25, 0))
            limb(f, [(0, 0, 0), (s * .15, -.03, -.05), (s * .17, -.06, -.20)], [.070, .060, .050], blue, n=14, seg=14)
            t_ = bone("toes", f, (s * .17, -.06, -.20))
            t_.rotation_euler = (0, 0, s * .5)
            parts_fan(t_, 4 + k, .15, .024, .75, light, -.02, tip=.028)
            c.sway(f, .10, s * .12, 0, k)
            c.wavers.append((f, (0, -s, 0), 1.3 if k == 0 else .3, s))
    c.crown = ("head", (0, 0, .44))
    return c


def cascadrake():
    c = Critter(1.85, .72, "#12304f")
    c.side_yaw, c.front_yaw = 1.05, .80
    b = c.b["hips"]
    blue, light = "#3f9be8", "#bfe4ff"

    def bc(p):
        return mix(blue, "#2f7ecb", step(.3, .8, math.sin(p.y * 16 + p.z * 16)) * .5)
    limb(b, [(.0, .95, .52), (.02, .86, .24), (.0, .52, .18), (.0, .10, .20), (0, -.16, .30)], [.08, .17, .20, .22, .15], bc, n=70, seg=40)
    neck = c.bone("neck", b, (0, -.12, .30))
    limb(neck, [(0, -.02, -.02), (0, -.12, .20), (0, .06, .50), (0, .06, .78), (0, -.08, .96)], [.14, .225, .205, .185, .20],
         lambda p: mix(bc(p), light, step(E, -E, abs(p.x) - .10) * step(.05, -.03, p.y - .06 * math.sin(p.z * 5) + .06)), n=60, seg=40)
    c.sway(neck, .04, 0, .03, .5)
    c.head = "head"
    head = c.bone("head", neck, (0, -.12, 1.02))
    soft(head, (0, -.10, .06), (.27, .40, .23), lambda p: cheeks(mix(blue, light, step(-.02, -.05, p.z + .06 * step(-.2, -.4, p.y))), p, .20, -.0, .06),
         lambda n, p: Vector((p.x * (1 - .25 * max(0, -n.y)), p.y, p.z * (1 - .30 * max(0, -n.y)))), det=6)
    c.eyes2(head, .165, -.30, .165, .095, yaw=.55, iris="#1f6fb0", lines="#12304f")
    for s in (-1, 1):
        ball("nostril", head, (s * .06, -.475, .095), (.018, .012, .014), mat("n", "#12304f"), det=2)
        line(head, [(s * .12, -.44, .02), (s * .30, -.52, .08), (s * .42, -.50, -.04), (s * .50, -.46, .02)], .012, "#eaf7ff", 14)
        a = c.bone(f"antler{s}", head, (s * .13, .06, .24), (-.25, s * .40, 0))
        limb(a, [(0, 0, 0), (0, 0, .16), (s * .05, .02, .34)], [.036, .032, .026], light, n=10, seg=10, w=.012)
        limb(a, [(0, 0, .12), (-s * .08, 0, .24)], [.028, .024], light, n=6, seg=10, w=.012)
        limb(a, [(0, 0, .20), (s * .13, 0, .26)], [.026, .022], light, n=6, seg=10, w=.012)
        c.sway(a, .05, s * .05)
        c.wavers.append((a, (0, s, 0), .50, s))
    c.mouth(head, -.500, -.045, .075)
    foam = c.bone("foam", head, (0, .22, .06))
    for x, y, z, r in ((0, .08, .10, .15), (.16, .02, 0, .13), (-.16, .02, 0, .13), (0, .16, -.10, .15), (.10, .20, .06, .11), (-.10, .20, .06, .11)):
        soft(foam, (x, y, z), (r, r, r), "#f4fbff", det=4, w=.012)
    c.sway(foam, .05, .05, .05, .9)
    t = c.bone("tip", b, (0, .95, .54))
    for a in (-.5, 0, .5):
        leaf(t, (0, 0, -.02), (-.2 + a, a * .6, 0), (.07, .03, .26), light, .7)
    c.sway(t, .2, .1, .1, .8)

    def creeps(bones, step_, stride, beat):
        if step_ is not None:
            g = math.sin(step_ * math.tau)
            bones["neck"].rotation_euler.x += .13 * g
            bones["head"].rotation_euler.x -= .12 * g
            bones["hips"].rotation_euler.z += .08 * math.cos(step_ * math.tau)
    c.creeps = creeps
    c.crown = ("head", (0, 0, .62))
    return c


from parts import _fan as parts_fan


def _bird_feet(c, b, x, y, z, long, col="#ffb13d", k=1.0, owl=False, web=False):
    """Three toes in front and one behind, each with a claw. An owl swings its outer toe back; a swan's are webbed."""
    for s in (-1, 1):
        q = c.bone(f"leg{s}", b, (s * x, y, z))
        limb(q, [(0, 0, 0), (0, 0, -long)], [.042 * k, .038 * k], col, n=5, seg=10, w=.012)
        f = c.bone(f"foot{s}", q, (0, 0, -long - .02))
        toes = [(-s * .42, .15), (s * .25, .15), (s * 1.75, .12), (math.pi, .09)] if owl else [(-.62, .14), (0, .165), (.62, .14), (math.pi, .085)]
        if web:
            soft(f, (0, -.085 * k, -.012), (.095 * k, .085 * k, .014), mix(col, "#ffffff", .18), lambda n, p: Vector((p.x * (1 - .7 * max(0, n.y)), p.y, p.z)), det=4, w=.012)
        for a, L in toes:
            u, v = math.sin(a), -math.cos(a)
            limb(f, [(0, 0, 0), (u * L * .6 * k, v * L * .6 * k, .004), (u * L * k, v * L * k, -.006)], [.032 * k, .029 * k, .025 * k], col, n=6, seg=10, w=.012)
            limb(f, [(u * L * k, v * L * k, -.004), (u * (L + .05) * k, v * (L + .05) * k, -.018)], [.018 * k, .006 * k], "#4a3a34", n=4, seg=8, w=.008)
        c.legs.append((q, f, 0.0 if s > 0 else .5))


def pyrelark():
    c = Critter(1.55, .82, "#5a1a16")
    b = c.b["hips"]
    b.location.z = .66
    red, gold, pink = "#ff7a45", "#ffd257", "#ff6f8d"

    def col(p):
        k = mix(red, "#ff9a4a", step(-.2, .4, p.z))
        if p.y < 0:
            k = mix(k, gold, step(E, -E, math.hypot(p.x * 1.05, (p.z + .10) * .8) - .21))
        return cheeks(k, p, .20, .36, .06, "#ff5d7a")
    soft(b, (0, 0, .10), (.33, .30, .50), col, lambda n, p: Vector((p.x * (1 - .10 * n.z), p.y * (1 - .06 * n.z), p.z)), det=6)
    c.eyes2(b, .120, -.265, .435, .082, yaw=.32, iris="#7a2a14", lines="#5a1a16")
    soft(b, (0, -.335, .33), (.050, .085, .045), "#ffb13d", lambda n, p: Vector((p.x * (1 - .5 * max(0, -n.y)), p.y, p.z)), det=4, w=.012)
    for s in (-1, 1):
        w = c.bone(f"wing{s}", b, (s * .27, .06, .20))
        feathers(w, s, 6, .95, 2.05, (.115, .035, .60), (pink, "#ff8a4a", pink, "#ffa04a", pink, "#ff8a4a"), grow=.18)
        feathers(w, s, 5, 1.05, 1.95, (.10, .035, .36), (gold, "#ffc14d"), y=-.05)
        soft(w, (s * .06, 0, .0), (.15, .10, .13), red, det=4)
        c.wings.append((w, s, .75))
    crest = c.bone("crest", b, (0, .02, .56))
    for k, (a, L) in enumerate(((-.45, .24), (.0, .34), (.45, .24))):
        leaf(crest, (a * .1, 0, -.03), (-.15, a, 0), (.065, .035, L), (pink, "#ff4f6d", pink)[k], .8)
    c.sway(crest, .10, .12, 0, .6)
    t = c.bone("tail", b, (0, .16, -.32))
    for a, col_ in ((-.65, pink), (.65, pink), (-.33, "#ff8a4a"), (.33, "#ff8a4a"), (0, gold)):
        leaf(t, (0, 0, 0), (math.pi - .55, a, 0), (.085, .035, .42 if a else .48), col_, .3)
    c.sway(t, .14, .10, 0, .8)
    _bird_feet(c, b, .11, -.06, -.36, .08, k=.8)
    c.crown = ("hips", (0, 0, .92))
    return c


def lunatide():
    c = Critter(1.75, .66, "#2d2a5a")
    b = c.b["hips"]
    b.location.z = 1.18
    pale, rim = "#e6e8ff", "#a9aef0"

    def col(p):
        k = mix(rim, pale, step(-.20, .02, p.z))
        for x, z, r in ((-.30, .30, .085), (-.12, .37, .075), (.07, .39, .075), (.25, .33, .085)):
            k = mix(k, "#b9bdf5", step(E, -E, abs(math.hypot(p.x - x, p.z - z) - r * .7) - r * .25) * (p.y < 0))
        return cheeks(k, p, .32, -.05, .08, "#ffb1d4")
    soft(b, (0, 0, 0), (.64, .56, .50), col, lambda n, p: Vector((p.x, p.y, p.z)) if n.z > 0 else Vector((p.x * (1 + .06 * -n.z), p.y * (1 + .06 * -n.z), -.20 * min(1, -n.z * 2) + .035 * math.cos(math.atan2(n.x, n.y) * 9) * step(0, .3, -n.z) * step(1, .6, -n.z))), det=6, coat=.5, rough=.3)
    c.eyes2(b, .185, -.505, .05, .105, yaw=.32, iris="#6d6ae0", lines="#2d2a5a")
    c.mouth(b, -.545, -.065, .085)
    for i in range(9):
        a = i / 9 * math.tau + .2
        x, y = math.sin(a) * .40, -math.cos(a) * .32
        t = c.bone(f"tent{i}", b, (x, y, -.12))
        k = .85 + .15 * math.cos(i * 2.1)
        limb(t, [(0, 0, 0), (.05, 0, -.26 * k), (-.05, 0, -.56 * k), (.04, 0, -.86 * k)], [.055, .045, .036, .022], "#c3c6fa", n=30, seg=12, w=.012)
        c.sway(t, .10 * math.cos(i), .13, 0, i * .7)
        if abs(x) > .30:
            c.wavers.append((t, (0, -1 if x > 0 else 1, 0), 1.75 if y < 0 else .3, 1 if x > 0 else -1))
    c.crown = ("hips", (0, 0, .56))
    return c


def wispurr():
    c = Critter(1.55, .62, "#0f5a5a")
    b = c.b["hips"]
    b.location.z = .84
    teal, pale = "#9df2e2", "#e6fff9"

    def col(p):
        k = mix("#62dccb", teal, step(-.62, -.15, p.z))
        if p.y < 0:
            k = mix(k, pale, step(E, -E, math.hypot(p.x * .85, (p.z + .06) * 1.05) - .33))
        return cheeks(k, p, .34, -.04, .08, "#ffa9c0")
    soft(b, (0, 0, 0), (.52, .46, .48), col, bell(.52, .46, .62, 8, .085, .14), det=6, emit=.10)
    c.eyes2(b, .185, -.405, .115, .110, yaw=.34, iris="#12857f", lines="#0f5a5a")
    _nose(b, (0, -.475, .015), (.042, .030, .028), "#0f5a5a")
    c.mouth(b, -.465, -.045, .085, cat=True)
    g = bone("gem", b, (0, -.405, .30))
    g.rotation_euler = (-.55, 0, 0)
    outline_shape(g, (0, 0, 0), [(0, -.10), (.065, 0), (0, .10), (-.065, 0)], .045, "#18a79c", w=.011)
    for s in (-1, 1):
        ear(c, b, s, (s * .30, .02, .30), (.17, .09, .24), teal, "#4fcfc0", .30, .85, wave=.55)
        line(b, [(s * .30, -.40, .0), (s * .52, -.42, .03)], .008, "#0f5a5a", 6)
        line(b, [(s * .30, -.39, -.06), (s * .51, -.40, -.09)], .008, "#0f5a5a", 6)
    t = c.bone("tail", b, (.40, .22, -.30), (0, 0, -.25))
    limb(t, [(0, 0, 0), (.24, .06, .04), (.40, .04, .22), (.38, .02, .42)], [.075, .085, .09, .07], "#62dccb", n=24, emit=.15)
    for a, L in ((-.5, .20), (.05, .30), (.6, .22)):
        leaf(t, (.38, .02, .42), (0, a, 0), (.075, .045, L), "#4fe3d0", .85)
    c.sway(t, .08, .14, .2, .8)
    c.crown = ("hips", (0, 0, .70))
    return c
