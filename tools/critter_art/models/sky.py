"""Night and stage folk: frogs, owls, bats, raccoons, cats, ghosts, birds, masks."""
from forms import *
from critters import _brows, _dots, _nose, _scarf
from water import _bird_feet
from parts import _fan


def _frog(c, skin, pale, spots=None, glow_=None):
    b = c.b["hips"]
    b.location.z = .56

    def col(p):
        k = mix(mix(skin, "#1f3a18", .25), skin, step(-.4, .1, p.z))
        if spots:
            for x, z, r in ((-.42, .10, .07), (.44, .02, .06), (-.30, .34, .055), (.28, .36, .065), (-.52, -.14, .05), (.50, -.20, .06)):
                k = mix(k, spots, step(.012, -.012, math.hypot(p.x - x, p.z - z) - r) * (p.y < 0))
        if p.y < 0:
            k = mix(k, pale, step(E, -E, oval(p.x, p.z, 0, -.17, .29, .22) * .2))
            if spots:
                k = mix(k, "#d9c06a", step(.014, .006, abs((p.z + .17) % .13 - .065)) * step(.02, -.02, oval(p.x, p.z, 0, -.17, .26, .20) * .2))
        return cheeks(k, p, .42, .16, .08)
    soft(b, (0, 0, 0), (.62, .52, .50), col, lambda n, p: Vector((p.x * (1 + .10 * max(0, -n.z)), p.y, p.z)), det=6, coat=.4)
    for s in (-1, 1):
        soft(b, (s * .30, -.12, .46), (.205, .19, .195), skin, det=5)
        c.eye(b, (s * .30, -.255, .475), .145, s, .12, "#3f5a1c", lines="#1f3a18")
        soft(b, (s * .50, .08, -.30), (.22, .30, .20), skin, det=5)
        c.leg(s, b, (s * .52, -.10, -.40), .03, .09, skin, (.17, .24, .065), mix(skin, "#1f3a18", .25), toe=.10, foot_z=.02)
        limb(b, [(s * .30, -.40, -.10), (s * .33, -.50, -.30), (s * .30, -.52, -.47)], [.080, .070, .060], skin, n=12, seg=14)
        t = bone("toes", b, (s * .30, -.52, -.50))
        t.rotation_euler = (0, 0, s * .35)
        _fan(t, 4, .17, .030, .80, skin, -.005, tip=.038)
    c.mouth(b, -.530, .135, .20, curve=.06)
    lamp = c.bone("lamp", b, (0, -.30, .46))
    soft(lamp, (0, 0, .03), (.075, .07, .07), glow_ or "#ffe14d", det=4, emit=1.0, w=.011)
    c.wavers.append((c.b["tilt"], (0, 1, 0), .14, 0))
    c.crown = ("hips", (0, 0, .70))
    return b


def lumipad():
    c = Critter(1.42, .68, "#1f3a18")
    _frog(c, "#5cb865", "#fff0a0")
    return c


def lanterntoad():
    c = Critter(1.45, .68, "#26301a")
    b = _frog(c, "#7f9a4a", "#fff0a0", "#a9c46a", "#ffb13d")
    for i in range(5):
        a = (i - 2) * .55
        f = c.bone(f"fly{i}", b, (math.sin(a) * .74, -.05 + .1 * (i % 2), .52 + math.cos(a) * .44))
        soft(f, (0, 0, 0), (.040, .040, .046), "#ffd257", det=3, emit=1.5, w=.009)
        for s in (-1, 1):
            soft(f, (s * .05, .01, .035), (.040, .014, .022), "#f4faff", det=3, w=.007)
        c.sway(c.bone(f"flyx{i}", b), 0, 0)
        f.parent = c.b[f"flyx{i}"]
        c.sway(c.b[f"flyx{i}"], .03, .05, .08, i * 1.3)
    return c


def _owl_face(c, b, white, iris, brow, k=1.0, z=.16, y=-.44, heart=True):
    for s in (-1, 1):
        soft(b, (s * .21 * k, y, z), (.235 * k, .10, .25 * k), white, det=5)
        c.eye(b, (s * .205 * k, y - .075, z + .005), .150 * k, s, .22, iris, lines="#2a2142", pupil=.52)
        line(b, [(s * .06 * k, y - .10, z + .27 * k), (s * .21 * k, y - .06, z + .31 * k), (s * .40 * k, y + .05, z + .27 * k)], .030 * k, brow)["brow"] = s
    soft(b, (0, y - .15, z - .12 * k), (.062 * k, .075, .085 * k), "#ffc14d", lambda n, p: Vector((p.x * (1 + .5 * n.z), p.y, p.z)), det=4)


def moonhoot():
    c = Critter(1.82, .66, "#2a2142")
    b = c.b["hips"]
    b.location.z = .82
    p1, p2, pale = "#7f6cc0", "#4d3f8a", "#cfc2f2"

    def col(p):
        k = lin(p1)
        if p.y < 0:
            k = mix(k, pale, step(E, -E, oval(p.x, p.z, 0, -.32, .33, .36) * .3))
            for x, z in ((-.12, -.22), (.12, -.22), (0, -.36), (-.12, -.50), (.12, -.50)):
                k = mix(k, p1, step(.020, .010, abs(p.z - z - .6 * abs(p.x - x) + .02)) * step(.065, .055, abs(p.x - x)))
        return k
    soft(b, (0, 0, 0), (.56, .50, .72), col, lambda n, p: Vector((p.x * (1 + .06 * n.z), p.y, p.z)), det=6)
    _owl_face(c, b, "#fbf8ff", "#6a55b8", p2, 1.08, .32, -.40)
    for s in (-1, 1):
        ear(c, b, s, (s * .36, .02, .56), (.14, .09, .22), p2, None, .40, .88, sway=.08)
        w = c.bone(f"wing{s}", b, (s * .53, .02, .14), (0, -s * .08, 0))
        for k in range(3):
            soft(w, (s * (.07 - .015 * k), .05 * k, -.26 - .09 * k), (.085, .20, .36 - .03 * k), p2, lambda n, p: Vector((p.x, p.y + .10 * max(0, -n.z), p.z)), det=5)
        c.wings.append((w, s, 1.7))
    _bird_feet(c, b, .17, -.08, -.66, .08, owl=True)
    c.crown = ("hips", (0, 0, .92))
    return c


def eclipsowl():
    c = Critter(1.50, .82, "#1c1838")
    b = c.b["hips"]
    b.location.z = .74
    p1, p2, pale = "#6a5ab0", "#332b66", "#c9bdf0"
    soft(b, (0, 0, 0), (.38, .35, .55), lambda p: mix(p1, pale, step(E, -E, oval(p.x, p.z, 0, -.24, .22, .27) * .22) * (p.y < 0)), det=6)
    _owl_face(c, b, "#fbf8ff", "#6a55b8", p2, .80, .24, -.27)

    def night(p):
        k = lin(p2)
        for i in range(9):
            x, z = .15 + .07 * i, -.05 + .16 * math.sin(i * 2.3)
            k = mix(k, "#fff3b0", step(.022, .010, math.hypot(p.x - x, p.z - z)))
        return k
    pts = [(0, .10), (.28, .30), (.62, .26), (.80, .02), (.74, -.22), (.58, -.16), (.50, -.34), (.36, -.24), (.24, -.38), (.12, -.22), (0, -.16)]
    for s in (-1, 1):
        ear(c, b, s, (s * .24, .02, .42), (.12, .08, .19), p2, None, .42, .88, sway=.08)
        wing(c, b, s, (s * .30, .06, .12), pts, .045, night, .65, .15, n=4)
    _bird_feet(c, b, .13, -.06, -.50, .08, k=.9, owl=True)
    c.crown = ("hips", (0, 0, .78))
    return c


def dozebat():
    c = Critter(1.82, .56, "#2a1638")
    b = c.b["hips"]
    b.location.z = .82
    p1, p2 = "#8a5fae", "#5d3a80"

    def col(p):
        k = lin(p1)
        a = math.atan2(p.x, -p.y)
        if p.z < .16 - .10 * math.cos(a * 1):
            k = mix(p2, "#7a4fa0", step(.5, .95, math.cos(a * 9)))
        return cheeks(k, p, .30, .27, .07, "#ff9fc0")
    soft(b, (0, 0, 0), (.50, .45, .74), col, lambda n, p: p + Vector((n.x, n.y, 0)) * .022 * step(.12, .02, p.z), det=6)
    c.eyes2(b, .170, -.360, .40, .105, yaw=.36, iris="#5d3a80", lines="#2a1638")
    _nose(b, (0, -.425, .315), (.045, .032, .030), "#4a2a5a")
    c.mouth(b, -.440, .245, .07)
    for s in (-1, 1):
        ear(c, b, s, (s * .27, .02, .60), (.15, .085, .22), p1, "#ffb3cf", .22, .80, wave=.5)
        # its wings, folded round it like a blanket; one opens to wave
        w = c.bone(f"wing{s}", b, (s * .44, -.02, .20))
        soft(w, (s * .02, -.06, -.36), (.10, .34, .46), p2, lambda n, p: Vector((p.x, p.y, p.z - .06 * max(0, -n.z))), det=5)
        folded = [o for o in w.children_recursive if o.type == "MESH"]
        pts = [(0, .10), (.22, .30), (.50, .38), (.80, .20), (.78, -.10), (.64, -.04), (.54, -.24), (.40, -.12), (.27, -.30), (.13, -.16), (0, -.20)]
        flat(w, (-s * .10, .0, .02), pts, .035, lambda p: mix(p2, "#a06ec4", step(.03, .012, min(abs(p.z - .75 * (abs(p.x) - .30) - .14), abs(p.z + .20 * abs(p.x) - .22)))), s, n=4)
        c.unfold[s] = (folded, [o for o in w.children_recursive if o.type == "MESH" and o not in folded])
        c.wings.append((w, s, .12))
        c.leg(s, b, (s * .14, -.04, -.70), .03, .08, p2, (.12, .16, .070), "#3f2459", toe=.05, foot_z=.02)
    c.crown = ("hips", (0, 0, .92))
    return c


def _bat(c, p1, wingpaint, ears, z=.94, belly="#c9a0e6"):
    b = c.b["hips"]
    b.location.z = z
    soft(b, (0, 0, 0), (.37, .34, .38), lambda p: cheeks(mix(p1, belly, step(E, -E, oval(p.x, p.z, 0, -.19, .17, .15) * .16) * (p.y < 0)), p, .25, .02, .06, "#ff9fc0"), det=6)
    c.eyes2(b, .140, -.295, .105, .092, yaw=.36, iris="#5d3a80", lines="#2a1638")
    _nose(b, (0, -.350, .035), (.036, .026, .025), "#4a2a5a")
    c.mouth(b, -.350, -.035, .062)
    pts = [(0, .08), (.20, .30), (.48, .40), (.82, .22), (.80, -.06), (.66, .0), (.56, -.20), (.42, -.08), (.28, -.26), (.14, -.12), (0, -.12)]
    for s in (-1, 1):
        ears(s, b)
        wing(c, b, s, (s * .28, .08, .06), pts, .04, wingpaint, .60, .15, n=4)
        q = c.bone(f"leg{s}", b, (s * .11, 0, -.33))
        limb(q, [(0, 0, 0), (0, 0, -.13)], [.034, .030], "#5d3a80", n=5, seg=10, w=.012)
        for a in (-.5, 0, .5):  # hooked toes to hang by
            limb(q, [(0, 0, -.12), (math.sin(a) * .05, -.05, -.155), (math.sin(a) * .075, -.075, -.20)], [.020, .017, .007], "#2a1638", n=8, seg=8, w=.009)
        c.legs.append((q, c.bone(f"foot{s}", q, (0, 0, -.13)), 0.0 if s > 0 else .5))
    c.crown = ("hips", (0, 0, .78))
    return b


def lullaflap():
    c = Critter(1.45, .82, "#2a1638")
    p1, p2 = "#8a5fae", "#6d4496"
    _bat(c, p1, lambda p: mix(p2, "#8a5fae", step(.75, .95, math.sin(math.atan2(p.z - .3, p.x) * 11))), lambda s, b: ear(c, b, s, (s * .20, .02, .30), (.115, .07, .18), p1, "#ffb3cf", .25, .15, wave=.4))
    return c


def dreamwing():
    c = Critter(1.50, .86, "#241438")
    p1 = "#7a5ab8"

    def rainbow(p):
        d = math.hypot(p.x + .1, p.z - .55)
        cols = ("#3a2a6a", "#5fb0e6", "#c98af0", "#4fd0c0", "#7a5ab8")
        q = d / .16
        i = int(q) % 5
        return mix(cols[i], cols[(i + 1) % 5], step(.90, 1.0, q % 1))
    _bat(c, p1, rainbow, lambda s, b: ear(c, b, s, (s * .20, .02, .30), (.12, .07, .22), "#3a2a6a", "#9a7ae0", .25, .88, wave=.4), belly="#7fd9cc")
    return c


def _raccoon(c, G="#a5a8b8", D="#3a3552", tail=True):
    """The bandit family: the raccoon's own head and ringed tail."""
    c.reach = 1.12
    b = c.b["hips"]
    b.location.z = .46
    c.head = "head"
    head = c.bone("head", b, (0, -.02, .42))
    soft(b, (0, 0, .08), (.36, .32, .40), lambda p: mix(G, "#f3f1fb", step(.235, .215, math.hypot(p.x, (p.z - .02) * .72)) * step(-.03, -.06, p.y)), pear(.18), det=6)

    def hc(p):
        x, z = abs(p.x), p.z - .44
        k = lin(G)
        if p.y > 0:
            return k
        k = mix(k, "#ffffff", step(.05, -.05, math.hypot((x - .25) / .23, (z - .21 + .20 * (x - .25)) / .085) - 1))
        k = mix(k, "#ffffff", step(E, -E, math.hypot(x * .86, (z + .22) * 1.15) - .25))
        k = mix(k, D, step(.04, -.04, math.hypot((x - .31) / .27, (z + .33 * (x - .24)) / (.185 - .10 * max(0, x - .3))) - 1))
        k = mix(k, D, step(E, -E, x - .05 - .03 * max(0, z)) * step(.10, .13, z) * .9)
        return cheeks(k, p, .34, .20)
    soft(head, (0, 0, .44), (.60, .50, .49), hc, snout(.12), det=6)
    c.eyes2(head, .215, -.420, .455, .150, yaw=.36, lines="#ffffff")
    ball("nose", head, (0, -.635, .305), (.075, .052, .054), mat("nose", "#1d141c", rough=.2, coat=1), det=4)
    c.mouth(head, -.610, .205, .095, cat=True)
    for s in (-1, 1):
        ear(c, head, s, (s * .38, .02, .72), (.18, .085, .22), lambda p: mix(G, D, step(.27, .30, p.z)), "#ffb3bd", .42, .45)
        c.leg(s, b, (s * .18, 0, -.19), .17, .13, G, (.135, .20, .088), D, foot_z=.04)
    t = c.bone("tail", b, (.16, .24, -.14), (0, 0, -.2))
    c.sway(t, .10, .06, .28, .8)

    def tc(p):
        k = p.x * .8 + max(0, p.z)
        return mix(G, D, step(-.02, .02, abs((k / .27) % 1 - .5) - .25)) if k < .93 else lin(D)
    limb(t, [(0, 0, 0), (.24, .10, -.04), (.46, .14, .12), (.54, .12, .40), (.46, .08, .68), (.36, .06, .82)], [.10, .16, .19, .19, .15, .08], tc, n=110, seg=30)
    c.crown = ("head", (0, 0, .94))
    return b, head


def sneakit():
    c = Critter(1.75, .60, "#3a2027")
    G, D = "#a5a8b8", "#3a3552"
    b, _head = _raccoon(c)
    bis = bone("biscuit", b, (0, -.44, .10))
    soft(bis, (0, 0, 0), (.145, .045, .145), "#ffd98a", det=5)
    for x, z in ((-.05, .05), (.06, .04), (0, -.05), (-.07, -.05), (.07, -.05)):
        soft(bis, (x, -.045, z), (.020, .012, .020), "#7a4a26", det=2, w=0)
    for s in (-1, 1):
        c.arm(s, b, (s * .28, -.08, .28), .42, [.092, .084, .076], G, "nub", D, cuff=.72, rest=(-.30, -.72, .45))
    return c


def trinketking():
    c = Critter(1.85, .68, "#3a2027")
    G, D = "#a5a8b8", "#3a3552"
    b, head = _raccoon(c)
    for s in (-1, 1):
        c.arm(s, b, (s * .28, -.04, .30), .46, [.092, .084, .076], G, "hand", D, .98, cuff=.72)
    cape = c.bone("cape", b, (0, .04, .40))
    vs, fs, S, R = [], [], 36, 14
    for i in range(S + 1):
        a = -1.9 + 3.8 * i / S
        for j in range(R + 1):
            t = j / R
            r = .33 + .30 * t ** .8 + .025 * math.cos(a * 9) * t
            vs.append((math.sin(a) * r, math.cos(a) * r * .85, -.78 * t))
    for i in range(S):
        for j in range(R):
            q = i * (R + 1) + j
            fs.append([q, q + 1, q + R + 2, q + R + 1])
    o = mesh("cape", cape, vs, fs, mat("cape", rough=.6, attr=True), tint=lambda p, n: mix("#e0475a", "#ffc93a", step(-.68, -.70, p[2])))
    d = o.modifiers.new("t", "SOLIDIFY")
    d.thickness, d.offset = .03, 0
    inked(o)
    c.sway(cape, .04, .03, .05, .7)
    beads(b, (0, -.02, .42), .335, .315, .042, ("#ffc93a", "#5fb0e6", "#ff7a9a", "#7ccf58"), 18, .05)
    crown = c.bone("king", head, (0, -.02, .86))
    ring(crown, (0, 0, .02), .25, .22, .042, "#ffc93a", n=50)
    for k in range(9):
        a = k / 9 * math.tau
        o = bone("j", crown, (math.sin(a) * .25, -math.cos(a) * .22, .04))
        o.rotation_euler = (0, 0, a)
        leaf(o, (0, 0, 0), (0, 0, 0), (.045, .022, .17), "#eef3f7", .3, w=.010, det=3)
    st = c.bone("fork", b, (.54, -.18, .12))
    limb(st, [(0, 0, -.52), (.02, 0, .30), (.03, 0, .52)], [.024, .022, .024], "#dfe6ee", n=10, seg=10, w=.011)
    for x in (-.07, .03, .13):
        limb(st, [(.03, 0, .52), (x, 0, .60), (x, 0, .78)], [.020, .019, .016], "#dfe6ee", n=6, seg=8, w=.010)
    c.sway(st, 0, .05)
    c.crown = ("head", (0, 0, 1.12))
    return c


def _cat_head(c, head, fur, pale, iris, k=1.0, inner="#ffb3cf", tip=None, paint=None, lines="#241438", nose="#ff8fa9"):
    def hc(p):
        z = p.z / k - .30
        q = lin(fur) if isinstance(fur, str) else fur(p)
        q = mix(q, pale, step(E, -E, math.hypot(p.x / k * .85, (z + .14) * 1.2) - .175) * (p.y < 0))
        if paint and p.y < .1:
            q = paint(p, q)
        return cheeks(q, p, .33 * k, .20 * k, .07 * k)
    soft(head, (0, 0, .30 * k), (.45 * k, .40 * k, .37 * k), hc, snout(.05 * k), det=6)
    c.eyes2(head, .175 * k, -.345 * k, .345 * k, .108 * k, yaw=.36, iris=iris, lines=lines)
    soft(head, (0, -.442 * k, .235 * k), (.036 * k, .024 * k, .026 * k), nose, det=3, w=.010)
    c.mouth(head, -.435 * k, .165 * k, .072 * k, cat=True, c=lines)
    for s in (-1, 1):
        ear(c, head, s, (s * .26 * k, .02, .53 * k), (.155 * k, .08 * k, .20 * k), tip or fur, inner, .26, .90, wave=.55)
        for z in (.0, -.055):
            line(head, [(s * .24 * k, -.385 * k, .22 * k + z * k), (s * .47 * k, -.39 * k, .24 * k + z * 1.6 * k)], .008, lines, 6)


def dusklet():
    c = Critter(1.80, .54, "#241438")
    b = c.b["hips"]
    b.location.z = .46
    up, low = "#d98a9a", "#8a55b8"
    fade = lambda p, z0: mix(low, up, step(z0 - .3, z0 + .3, p.z))
    soft(b, (0, 0, .06), (.35, .32, .44), lambda p: mix(fade(p, .15), "#f0cbe0", step(E, -E, oval(p.x, p.z, 0, -.06, .19, .25) * .2) * (p.y < 0)), pear(.14), det=6)
    c.head = "head"
    head = c.bone("head", b, (0, -.03, .42))
    _cat_head(c, head, lambda p: fade(p, .12), "#f6d9e0", "#7a3a8a", inner="#ffb86a")
    soft(head, (0, -.30, .60), (.060, .040, .060), "#ffb13d", det=4, emit=.6, w=.010)
    c.sit(b, .125, .10, .46, .080, low, "#5a357f", hx=.27)
    t = c.bone("tail", b, (.20, .24, -.22), (0, 0, -.2))
    limb(t, [(0, 0, 0), (.24, .08, .0), (.40, .06, .20), (.36, .02, .50)], [.08, .11, .115, .04], lambda p: mix(low, "#5a357f", step(.1, .4, p.z)), n=30)
    c.sway(t, .05, .08, .22, .8)
    c.crown = ("head", (0, 0, .96))
    return c


def _cat4(c, fur, pale, iris, tailc, legc, body, **k):
    b = quad(c, (.27, .50, .27), .60, body, (.30, .078), legc, legc, .16, (-.30, .33), (.095, .125, .070))
    c.head = "head"
    head = c.bone("head", b, (0, -.46, .10))
    _cat_head(c, head, fur, pale, iris, .88, **k)
    t = c.bone("tail", b, (0, .46, .08))
    limb(t, [(0, 0, 0), (0, .20, .04), (0, .32, .24), (0, .22, .50)], [.070, .085, .085, .050], tailc, n=28)
    c.sway(t, .10, 0, .28, .8)
    c.crown = ("head", (0, 0, .88))
    return b, head


def gloamcat():
    c = Critter(1.42, .82, "#241438")
    p1, p2, fog = "#7a4fb0", "#5a357f", "#b9a9cf"
    _b, head = _cat4(c, p1, "#e6d6f5", "#e0b83c", lambda p: mix(p2, fog, step(.05, .35, p.z)), lambda p: mix(fog, p2, step(-.28, .0, p.z)), lambda p: mix(p2, p1, step(-.2, .1, p.z)), inner="#c9a0e6")
    ring(head, (0, .03, .02), .25, .23, .035, "#ffd257", n=40, tilt=.04)
    o = bone("fang", head, (0, -.26, -.06))
    outline_shape(o, (0, 0, 0), [(-.05, .06), (.05, .06), (.03, -.02), (-.02, -.09)], .035, "#ffd257", w=.010)
    return c


def nocturnyx():
    c = Critter(1.42, .82, "#10142e")
    n1, n2 = "#3a4a8f", "#252f66"
    stars = [(-.30, .10), (-.16, .02), (-.02, .12), (.12, .03), (.27, .11), (.38, .0)]

    def body(p):
        k = mix(n2, n1, step(-.2, .15, p.z))
        d = 9
        for (y0, z0), (y1, z1) in zip(stars, stars[1:]):
            t = max(0, min(1, ((p.y - y0) * (y1 - y0) + (p.z - z0) * (z1 - z0)) / ((y1 - y0) ** 2 + (z1 - z0) ** 2)))
            d = min(d, math.hypot(p.y - y0 - t * (y1 - y0), p.z - z0 - t * (z1 - z0)))
        k = mix(k, "#8fa5e6", step(.014, .006, d) * step(.08, .14, abs(p.x)))
        for y, z in stars:
            k = mix(k, "#fff3b0", step(.034, .022, math.hypot(p.y - y, p.z - z)) * step(.08, .14, abs(p.x)))
        return k

    def moon(p, k):
        x, z = p.x, p.z - .48
        return mix(k, "#ffe27a", step(E, -E, math.hypot(x, z) - .070) * step(-E, E, math.hypot(x - .035, z - .02) - .062))
    _cat4(c, n1, "#8fa5e6", "#ffd23f", lambda p: mix(n2, n1, step(.0, .4, p.z)), n2, body, inner="#6f82cc", paint=moon, lines="#0c0f24", nose="#ffd23f")
    return c


def quiltghost():
    c = Critter(1.62, .64, "#2d2a40")
    b = c.b["hips"]
    b.location.z = .82
    cols = ("#ffb3cc", "#a9d9f5", "#ffe08a", "#f5a3b5", "#8fc7ec", "#f2d06b")

    def quilt(p):
        a = math.atan2(p.x, -p.y)
        u, v = a / .52 + 6.5, (p.z + 2) / .25
        k = lin(cols[(int(u) * 2 + int(v) * 3) % 6])
        e = min(abs(u % 1 - 0), abs(u % 1 - 1), abs(v % 1), abs(v % 1 - 1))
        k = mix(k, "#8d6d86", step(.055, .025, e) * step(-.2, .2, math.sin((p.z * 60 if min(u % 1, 1 - u % 1) < .055 else a * 40))) * .8)
        if p.y < 0:
            q = squarish(4)
            d = (abs(p.x / .31) ** 4 + abs((p.z - .22) / .27) ** 4) ** .25 - 1
            k = mix(k, "#f7f5ff", step(.04, -.04, d))
            k = mix(k, "#ffb1c4", .8 * step(.07, .045, math.hypot(abs(p.x) - .22, (p.z - .08) * 1.25)))
        return k
    soft(b, (0, 0, 0), (.60, .50, .60), quilt, bell(.60, .50, .70, 8, .06, .06), det=6)
    c.eyes2(b, .125, -.450, .27, .100, yaw=.24, iris="#4a4470", bead=True, lines="#2d2a40")
    c.mouth(b, -.490, .10, .075)
    for s in (-1, 1):
        c.arm(s, b, (s * .54, -.06, .04), .30, [.115, .100, .090], "#a9d9f5" if s < 0 else "#ffe08a", "nub", None, rest=(.65, -.10, .8))
    c.crown = ("hips", (0, 0, .72))
    return c


def hearthaunt():
    c = Critter(1.70, .72, "#2d1a30")
    b = c.b["hips"]
    b.location.z = .80
    red, gold = "#a93a5a", "#ffc93a"
    soft(b, (0, .04, .02), (.44, .36, .62), lambda p: cheeks(mix("#dcdcf2", "#ffffff", step(-.7, -.2, p.z)), p, .24, .16, .065, "#ffb1c4"), bell(.44, .36, .74, 7, .07, .10), det=6)
    c.eyes2(b, .125, -.325, .32, .095, yaw=.28, iris="#4a4470", bead=True, lines="#2d2a40")
    c.mouth(b, -.355, .155, .075)
    limb(b, [(-.74, 0, .70), (0, 0, .70), (.74, 0, .70)], [.050] * 2, gold, n=20, seg=14)
    for s in (-1, 1):
        soft(b, (s * .78, 0, .70), (.085, .085, .085), gold, det=4)
        cur = c.bone(f"curtain{s}", b, (s * .50, -.05, .66))
        vs, fs, S, R = [], [], 48, 20
        for j in range(R + 1):
            t = j / R
            pinch = 1 - .34 * math.exp(-((t - .52) / .16) ** 2)
            for i in range(S):
                a = i / S * math.tau
                f = 1 + .16 * math.cos(a * 8)
                vs.append((s * .06 * (1 - pinch) * 3 + math.sin(a) * .22 * pinch * f, math.cos(a) * .17 * pinch * f, -1.34 * t))
        for j in range(R):
            for i in range(S):
                fs.append([j * S + i, j * S + (i + 1) % S, (j + 1) * S + (i + 1) % S, (j + 1) * S + i])
        fs += [list(range(S))[::-1], [R * S + i for i in range(S)]]
        o = mesh("curtain", cur, vs, fs, mat("cur", rough=.6, attr=True), tint=lambda p, n: mix(mix(red, "#7a2342", step(.2, .9, math.cos(math.atan2(p[0] - s * .1, p[1]) * 8))), gold, step(-1.24, -1.27, p[2])))
        bm = bmesh.new()
        bm.from_mesh(o.data)
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
        bm.to_mesh(o.data)
        bm.free()
        inked(o)
        ring(cur, (s * .07, 0, -.70), .165, .135, .032, gold, n=36)
        c.sway(cur, .02, .05, 0, .6)
        c.wavers.append((cur, (0, -s, 0), .32, s))
    k = c.bone("key", b, (0, -.40, -.18))
    limb(k, [(math.sin(i / 16 * math.tau) * .065, 0, math.cos(i / 16 * math.tau) * .065) for i in range(17)], [.022] * 2, gold, n=30, seg=8, w=.010)
    limb(k, [(0, 0, -.07), (0, 0, -.27)], [.022, .022], gold, n=4, seg=8, w=.010)
    for z in (-.20, -.26):
        limb(k, [(0, 0, z), (.07, 0, z)], [.018, .018], gold, n=3, seg=8, w=.009)
    c.sway(k, 0, .14, 0, .9)
    c.crown = ("hips", (0, 0, .86))
    return c


def _beak(par, y, z, k=1.0, col="#ffb13d"):
    soft(par, (0, y, z), (.075 * k, .115 * k, .060 * k), col, lambda n, p: Vector((p.x * (1 - .6 * max(0, -n.y)), p.y, p.z * (1 - .5 * max(0, -n.y)))), det=4)


def echick():
    c = Critter(1.35, .54, "#5a3a14")
    b = c.b["hips"]
    b.location.z = .62
    gold = "#ffd84d"
    soft(b, (0, 0, 0), (.50, .46, .48), lambda p: cheeks(mix("#f0b435", gold, step(-.4, .0, p.z)), p, .33, -.05, .08, "#ff9f6a"), woolly(60, .035), det=6)
    c.eyes2(b, .180, -.415, .09, .108, yaw=.36, iris="#5a3a14", lines="#5a3a14")
    _beak(b, -.50, -.015, 1.1, "#ff8a2b")
    cap = c.bone("cap", b, (0, 0, .20))

    def shell(n, p):
        return Vector((p.x, p.y, max(p.z, .055 * (abs(((math.atan2(n.x, n.y) * 9 / math.tau) % 1) - .5) * 4 - 1)))) if n.z < .25 else p
    soft(cap, (0, 0, 0), (.485, .455, .36), "#fffaf0", shell, det=6)
    limb(cap, [(0, 0, .34), (.01, 0, .42), (.05, 0, .46)], [.045, .040, .040], "#a9672f", n=8, seg=12)
    c.sway(cap, 0, .05, 0, .5)
    for s in (-1, 1):
        w = c.bone(f"wing{s}", b, (s * .45, -.02, .04), (0, -s * .25, 0))
        soft(w, (s * .05, 0, -.15), (.085, .17, .20), "#f0b435", lambda n, p: Vector((p.x, p.y + .07 * max(0, -n.z), p.z)), det=5)
        c.wings.append((w, s, 1.9))
    _bird_feet(c, b, .16, -.05, -.44, .07, "#ff9a3d")
    c.crown = ("hips", (0, 0, .70))
    return c


def chorusparrow():
    c = Critter(1.80, .66, "#33200f")
    b = c.b["hips"]
    b.location.z = .60
    brown, pale, dark = "#b98a5a", "#f3dcb8", "#6b4128"
    soft(b, (0, 0, 0), (.62, .50, .46), lambda p: mix(brown, pale, step(E, -E, oval(p.x, p.z, 0, -.12, .40, .27) * .3) * (p.y < 0)), pear(.06), det=6)
    ring(b, (0, -.01, .32), .43, .36, .055, "#e0475a", n=60)
    for i, (x, z, crest) in enumerate(((-.36, .48, "#ff5d5d"), (.36, .48, "#4f8fe0"), (0, .74, "#ffc93a"))):
        h = c.bone(f"head{i}", b, (x, -.04 + (.08 if i == 2 else 0), z))
        if i == 2:
            limb(h, [(0, .02, -.36), (0, 0, -.1)], [.17, .15], dark, n=6, seg=18)
        soft(h, (0, 0, 0), (.235, .22, .215), lambda p: cheeks(mix(dark, pale, step(E, -E, math.hypot(p.x * .9, (p.z + .09) * 1.2) - .125) * (p.y < 0)), p, .155, -.05, .045), det=5)
        c.eyes2(h, .092, -.185, .045, .064, yaw=.34, iris="#5a3218", lines="#ffe6c4")
        _beak(h, -.245, -.035, .62)
        leaf(h, (0, .02, .18), (-.2, .25, 0), (.055, .03, .20), crest, .8, w=.011)
        c.sway(h, .06, .10, .06, i * 1.2)
        c.wavers.append((h, (0, 1, 0), .22, 0))
    for s in (-1, 1):
        w = c.bone(f"wing{s}", b, (s * .56, .0, .12), (0, -s * .15, 0))
        soft(w, (s * .05, .02, -.20), (.085, .26, .26), dark, lambda n, p: Vector((p.x, p.y + .10 * max(0, -n.z), p.z)), det=5)
        c.wings.append((w, s, 1.8))
    _bird_feet(c, b, .20, -.05, -.42, .07)
    c.crown = ("head2", (0, 0, .42))
    return c


def harmonicrane():
    c = Critter(1.80, .74, "#2a2430")
    c.side_yaw, c.front_yaw = 1.05, .80
    b = c.b["hips"]
    b.location.z = .84
    white, dark = "#ffffff", "#33303c"
    soft(b, (0, .06, 0), (.27, .46, .29), lambda p: mix("#d5d8ea", white, step(-.25, .02, p.z)), lambda n, p: Vector((p.x, p.y, p.z + .06 * n.y)), det=6)
    neck = c.bone("neck", b, (0, -.28, .14))

    def nk(p):
        q = step(.35, .55, math.sin(p.z * 62))
        return mix(white, mix("#e6b03c", "#a9742a", q), step(.10, .13, p.z) * step(.52, .49, p.z))
    limb(neck, [(0, .04, -.06), (0, -.08, .10), (0, -.06, .34), (0, -.06, .56)], [.13, .095, .090, .092], nk, n=60, seg=24)
    c.sway(neck, .06, 0, .05, .5)
    c.head = "head"
    head = c.bone("head", neck, (0, -.07, .60))
    soft(head, (0, 0, .03), (.165, .175, .155), lambda p: cheeks(mix(white, "#e0353f", step(.085, .10, p.z)), p, .115, -.02, .042), det=5)
    c.eyes2(head, .092, -.130, .055, .058, yaw=.52, iris="#5a2424", lines="#2a2430")
    soft(head, (0, -.32, .0), (.036, .20, .034), dark, lambda n, p: Vector((p.x * (1 - .6 * max(0, -n.y)), p.y, p.z * (1 - .6 * max(0, -n.y)))), det=4, w=.012)
    c.wavers.append((neck, (0, 1, 0), .24, 0))
    t = c.bone("tail", b, (0, .44, .06))
    for a in (-.5, -.17, .17, .5):
        leaf(t, (0, 0, 0), (-1.75, 0, a), (.06, .05, .34), dark, .5)
    c.sway(t, .10, 0, .06, .8)
    for s in (-1, 1):
        w = c.bone(f"wing{s}", b, (s * .24, -.06, .12), (0, -s * .10, 0))
        soft(w, (s * .02, .12, -.08), (.05, .32, .17), lambda p: mix(white, "#c9cde0", step(.02, .008, abs((p.z + .4) % .11 - .055))), lambda n, p: Vector((p.x, p.y, p.z * (1 - .4 * max(0, n.y)))), det=5)
        c.wings.append((w, s, 1.3))
    _bird_feet(c, b, .11, .02, -.24, .54, "#ff9a3d", k=.95)
    c.crown = ("head", (0, 0, .28))
    return c


def _mask_face(par, at, k, wood, paint, look="smile", yaw=0.0):
    """A carved wooden mask."""
    o = bone("mask", par, at)
    o.rotation_euler = (0, 0, yaw)

    def col(p):
        x, z = p.x / k, p.z / k
        q = mix(wood, "#ffffff", .10 * step(.3, .9, math.sin(z * 40)))
        q = mix(q, paint, step(.018, .008, abs(math.hypot(x, z * .8) - .165)) * .9)
        ey = min(math.hypot((abs(x) - .085) / .050, (z - .045) / (.018 if look != "wow" else .036)), 9) - 1
        q = mix(q, "#2a1a14", step(.12, -.12, ey))
        if look == "wow":
            m = math.hypot(x / .045, (z + .095) / .055) - 1
        else:
            up = 1 if look == "smile" else -1
            m = abs(z + .10 - up * 2.4 * x * x + up * .02) / .014 - 1 if abs(x) < .085 else 9
        return mix(q, "#2a1a14", step(.3, -.3, m))
    soft(o, (0, 0, 0), (.215 * k, .07 * k, .265 * k), col, lambda n, p: Vector((p.x * (1 - .12 * max(0, -n.z)), p.y, p.z)), det=6)
    return o


def masquelet():
    c = Critter(1.70, .52, "#0f3a38")
    b = c.b["hips"]
    b.location.z = 1.0
    ghost = "#d9f7ee"

    def tear(n, p):
        u = max(0.0, n.z)
        k = 1 - .50 * u ** 1.6
        return Vector((p.x * k, p.y * k, p.z * (1 + .55 * u ** 3)))
    soft(b, (0, 0, 0), (.44, .39, .52), lambda p: mix("#9fdccd", ghost, step(-.5, .0, p.z)), lambda n, p: tear(n, bell(.44, .39, .58, 6, .06, .04)(n, p)), det=6, emit=.08)
    m = c.bone("face", b, (-.04, -.42, -.02))
    _mask_face(m, (0, 0, 0), 1.25, "#d98a4e", "#e0475a", "smile")
    for s, col in ((-1, "#ff5d5d"), (1, "#ffc93a")):
        leaf(m, (s * .13, .02, .26), (0, s * .45, 0), (.055, .025, .28), col, .7, w=.011)
    c.eyes2(m, .105, -.075, .055, .062, yaw=.10, iris="#12857f", lines="#2a1a14")
    c.sway(m, .03, .06, 0, .7)
    for s in (-1, 1):
        c.arm(s, b, (s * .36, -.14, -.06), .30, [.085, .078, .074], ghost, "nub", None, rest=(-.25, -1.05, .10))
    c.crown = ("hips", (0, 0, .82))
    return c


def totemask():
    c = Critter(1.85, .56, "#0f3a38")
    b = c.b["hips"]
    b.location.z = .88
    ghost = "#d9f7ee"
    soft(b, (0, .04, 0), (.44, .36, .70), lambda p: mix("#9fdccd", ghost, step(-.7, -.1, p.z)), lambda n, p: (lambda q: Vector((q.x * (1 - .45 * max(0, n.z) ** 1.5), q.y * (1 - .35 * max(0, n.z) ** 1.5), q.z * (1 + .1 * max(0, n.z)))))(bell(.44, .36, .82, 7, .05, .08)(n, p)), det=6, emit=.08)
    for i, (z, k, wood, pc, look) in enumerate(((.42, .78, "#e6a35a", "#e0475a", "smile"), (.0, .92, "#e8694e", "#ffd257", "wow"), (-.45, .92, "#8fb5dd", "#3a5f9a", "sad"))):
        m = c.bone(f"face{i}", b, (0, -.34 + (.06 if i == 0 else 0), z))
        _mask_face(m, (0, 0, 0), k, wood, pc, look)
        c.sway(m, .02, .05 * (-1) ** i, 0, i)
    for z, r in ((.20, .33), (-.22, .42)):
        beads(b, (0, .02, z), r, r * .86, .040, ("#ff7a9a", "#ffd257", "#5fb0e6", "#7ccf58"), 18, .03)
    c.eyes2(c.b["face0"], .066, -.045, .035, .040, yaw=.1, iris="#5a2f14", lines="#2a1a14")
    top = c.bone("plume", b, (0, 0, .72))
    for a, col in ((-.40, "#ff5d5d"), (0, "#e0353f"), (.45, "#ffc93a")):
        leaf(top, (0, 0, 0), (0, a, 0), (.055, .025, .30), col, .7, w=.011)
    c.sway(top, .06, .10, 0, .6)
    for s in (-1, 1):
        c.arm(s, b, (s * .38, -.04, .06), .42, [.080, .072, .068], ghost, "nub", None, rest=(.45, -.10, .8))
    c.crown = ("hips", (0, 0, 1.02))
    return c
