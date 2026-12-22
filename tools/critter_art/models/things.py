"""Paper, kettles, clover, ferns, cones, tulips, jam, crickets, bricks, seals."""
from forms import *
from beasts import _acorn_hat
from critters import _brows, _dots, _nose
from sky import _cat_head, _mask_face


def _sit(o, z):
    """Flattens the bottom of a pot, so it sits."""
    for v in o.data.vertices:
        v.co.z = max(v.co.z, z)


def ancestree():
    c = Critter(1.85, .72, "#33200f")
    b = c.b["hips"]
    b.location.z = .20
    bark = "#8a5a36"
    limb(b, [(0, 0, .10), (0, 0, .30), (0, 0, .62), (0, 0, 1.04)], [.29, .235, .22, .25], lambda p: mix(bark, "#6d4429", step(.6, .95, math.sin(math.atan2(p.x, p.y) * 8 + p.z * 2))), n=50, seg=56)
    m = c.bone("face", b, (0, -.24, .56))
    _mask_face(m, (0, 0, 0), .95, "#d98a4e", "#ffd257", "smile")
    c.eyes2(m, .080, -.058, .045, .050, yaw=.10, iris="#5a2f14", lines="#2a1a14")
    limb(b, [(-.70, 0, 1.06), (0, 0, 1.00), (.70, 0, 1.06)], [.055, .085, .055], bark, n=24, seg=14)
    top = c.bone("top", b, (0, 0, 1.12))
    soft(top, (0, 0, .24), (.66, .54, .32), lambda p: mix("#43923a", "#84cf5c", step(.0, .45, p.z)), woolly(26, .09, lambda d, p: Vector((p.x, p.y, max(p.z, -.20)))), det=6)
    c.sway(top, 0, .05, 0, .5)
    for i, (x, y, wood, look) in enumerate(((-.62, -.06, "#e8694e", "wow"), (.62, -.06, "#8fb5dd", "sad"), (-.36, -.30, "#8fb5dd", "smile"), (.36, -.30, "#e6a35a", "smile"))):
        h = c.bone(f"hang{i}", b, (x, y, 1.06))
        limb(h, [(0, 0, 0), (0, 0, -.12)], [.010, .010], "#5a3a22", n=2, seg=6, w=.006)
        _mask_face(h, (0, -.02, -.26 if i < 2 else -.20), .56, wood, "#fff0c8", look)
        c.sway(h, .05, .14, 0, i * 1.3)
        c.wavers.append((h, (0, -1 if x > 0 else 1, 0), .75 if i < 2 else .3, 1 if x > 0 else -1))
    for s in (-1, 1):
        k = len(c.legs)
        c.leg(s, b, (s * .16, -.02, .04), .08, .12, bark, None)
        f = c.legs[k][1]
        for x, y in ((s * .34, -.04), (s * .06, -.28)):
            limb(f, [(0, 0, .03), (x * .6, y * .6, -.08), (x, y, -.17)], [.115, .085, .04], bark, n=10, seg=14)
    c.crown = ("top", (0, 0, .62))
    return c


def _paper(par, faces, col, w=.016, line_=None):
    """Folded paper: flat faces, each its own shade. faces: lists of points."""
    vs, fs, shade = [], [], []
    for pts, c in faces:
        fs.append(list(range(len(vs), len(vs) + len(pts))))
        vs += [tuple(p) for p in pts]
        shade += [c or col] * len(pts)
    m = mat("paper", rough=.75, attr=True)
    o = mesh("paper", par, vs, fs, m, smooth=False)
    t = o.data.color_attributes.new("tint", "FLOAT_COLOR", "POINT")
    for i, c in enumerate(shade):
        t.data[i].color = (*lin(c), 1)
    d = o.modifiers.new("thick", "SOLIDIFY")
    d.thickness, d.offset = .018, 0
    # its ink: every fold and edge as a thin dark line
    seen = set()
    for pts, _c in faces:
        for a, b in zip(pts, [*pts[1:], pts[0]], strict=True):
            key = frozenset((tuple(round(v, 3) for v in a), tuple(round(v, 3) for v in b)))
            if key in seen:
                continue
            seen.add(key)
            tube("edge", par, [a, b], [w * .8, w * .8], mat("ink2", INK, rough=.8), n=2, seg=6)
    return o


P1, P2, P3 = "#fffaf0", "#eadfca", "#d3c3a6"


def _stamp(par, at, rot, r=.07, col="#e0475a"):
    o = bone("stamp", par, at)
    o.rotation_euler = rot
    outline_shape(o, (0, 0, 0), [(-r, -r * 1.1), (r, -r * 1.1), (r, r * 1.1), (-r, r * 1.1)], .012, col, w=.008)


def origamouse():
    c = Critter(1.25, .80, INK)
    c.side_yaw, c.front_yaw = 1.05, .75
    b = c.b["hips"]
    b.location.z = .16
    nose, back, top = (0, -.80, .18), (0, .52, .02), (0, .0, .62)
    L, R, BL, BR = (.36, -.10, .0), (-.36, -.10, .0), (.30, .50, .0), (-.30, .50, .0)
    _paper(b, [((nose, L, top), P1), ((nose, top, R), P1), ((L, BL, top), P2), ((R, top, BR), P2), ((BL, BR, top), P3), ((nose, R, BR, BL, L), P3)], P1)
    for s in (-1, 1):
        e = c.bone(f"ear{s}", b, (s * .13, -.16, .54), (-.05, s * .20, 0))
        _paper(e, [(((-.10, 0, 0), (.10, 0, 0), (s * .03, .02, .44)), "#ffd0d6" if s else P1), (((-.10, 0, 0), (s * .03, .02, .44), (0, .10, .04)), P1), (((.10, 0, 0), (0, .10, .04), (s * .03, .02, .44)), P2)], P1)
        c.sway(e, .10, s * .10)
        c.wavers.append((e, (0, s, 0), .6, s))
        c.eye(b, (s * .185, -.40, .27), .072, s, .75, "#5a3218", lines=INK)
        soft(b, (s * .20, -.34, .16), (.012, .05, .035), "#ffb3bd", det=3, w=0)
        _stamp(b, (s * .318, .20, .20), (0, 0, s * 1.62), .075)
        for z in (.0, .05):
            line(b, [(s * .07, -.70, .17 + z), (s * .28, -.72, .16 + z * 1.8)], .007, INK, 5)
    soft(b, (0, -.80, .18), (.050, .045, .045), "#ff8fa9", det=3, w=.010)
    c.mouth(b, -.70, .12, .05)
    t = c.bone("tail", b, (0, .50, .06))
    limb(t, [(0, 0, 0), (0, .16, .02), (0, .30, .14), (0, .42, .16)], [.034, .032, .028, .022], P1, n=20, seg=10)
    c.sway(t, .05, 0, .30, .8)
    c.crown = ("hips", (0, -.1, .92))
    return c


def origaminx():
    c = Critter(1.80, .82, INK)
    c.side_yaw, c.front_yaw = 1.05, .68
    b = c.b["hips"]
    b.location.z = .62
    F, Bk = -.40, .46
    a, d = .24, .17
    top0, top1 = (0, F, .44), (0, Bk, .34)
    _paper(b, [(((d, F, 0), (d, Bk, 0), (a, .02, .22)), P2), (((d, F, 0), (a, .02, .22), top0), P1), ((top0, (a, .02, .22), top1), P1), (((a, .02, .22), (d, Bk, 0), top1), P3),
               (((-d, F, 0), (-a, .02, .22), (-d, Bk, 0)), P2), (((-d, F, 0), top0, (-a, .02, .22)), P1), ((top0, top1, (-a, .02, .22)), P1), (((-a, .02, .22), top1, (-d, Bk, 0)), P3),
               (((d, F, 0), top0, (-d, F, 0)), P2), (((d, Bk, 0), (-d, Bk, 0), top1), P2), (((d, F, 0), (-d, F, 0), (-d, Bk, 0), (d, Bk, 0)), P3)], P1)
    for s in (-1, 1):
        _stamp(b, (s * .235, -.10, .24), (0, 0, s * 1.35), .075)
        for y, ph in ((-.30, 0), (.34, .5)):
            q = c.bone(f"leg{s}{ph}", b, (s * .15, y, .02))
            _paper(q, [(((0, -.10, 0), (0, .10, 0), (s * .02, .0, -.62)), P1), (((0, -.10, 0), (s * .02, .0, -.62), (s * .05, 0, 0)), P2), (((0, .10, 0), (s * .05, 0, 0), (s * .02, .0, -.62)), P3)], P1)
            c.legs.append((q, c.bone(f"foot{s}{ph}", q, (0, 0, -.60)), (0 if s > 0 else .5) + ph))
    c.head = "head"
    n = c.bone("head", b, (0, -.36, .36))
    top, chin, nose = (0, -.02, .62), (0, -.18, .02), (0, -.50, .20)
    _paper(n, [((top, (.20, -.12, .34), nose), P1), (((.20, -.12, .34), chin, nose), P2), ((top, nose, (-.20, -.12, .34)), P1), (((-.20, -.12, .34), nose, chin), P2),
               ((top, (0, .10, .0), (.20, -.12, .34)), P2), (((0, .10, .0), chin, (.20, -.12, .34)), P3), ((top, (-.20, -.12, .34), (0, .10, .0)), P2), (((0, .10, .0), (-.20, -.12, .34), chin), P3)], P1)
    for s in (-1, 1):
        e = c.bone(f"ear{s}", n, (s * .08, .0, .52), (-.05, s * .16, 0))
        _paper(e, [(((-.075, 0, 0), (.075, 0, 0), (0, .02, .50)), "#ffd0d6"), (((-.075, 0, 0), (0, .02, .50), (0, .08, 0)), P1), (((.075, 0, 0), (0, .08, 0), (0, .02, .50)), P2)], P1)
        limb(e, [(0, .02, .48), (s * .03, .02, .60)], [.012, .010], INK, n=3, seg=6, w=0)
        c.sway(e, .10, s * .08)
        c.wavers.append((e, (0, s, 0), .6, s))
        c.eye(n, (s * .130, -.235, .345), .072, s, .62, "#5a3218", lines=INK)
    soft(n, (0, -.50, .20), (.042, .036, .036), "#33191a", det=3, w=.008)
    c.mouth(n, -.445, .125, .05)
    t = c.bone("tail", b, (0, .46, .32))
    _paper(t, [(((0, 0, .02), (.05, .12, .02), (0, .26, -.20)), P1), (((0, 0, .02), (0, .26, -.20), (-.05, .12, .02)), P2)], P1)
    c.sway(t, .1, 0, .2, .8)
    c.sway(n, .05, 0, .04, .5)
    c.crown = ("head", (0, 0, 1.10))
    return c


def foldrake():
    c = Critter(1.60, .84, INK)
    b = c.b["hips"]
    b.location.z = .30
    F = -.20
    _paper(b, [(((0, F, .72), (.17, 0, .74), (.10, 0, .12), (0, F * .8, .06)), P1), (((0, F, .72), (0, F * .8, .06), (-.10, 0, .12), (-.17, 0, .74)), P2),
               (((.17, 0, .74), (0, .16, .70), (0, .12, .10), (.10, 0, .12)), P3), (((-.17, 0, .74), (-.10, 0, .12), (0, .12, .10), (0, .16, .70)), P3)], P1)
    for z in (.24, .36, .48, .60):
        line(b, [(-.09, F * .62 - .035, z + .02), (0, F * .97 - .02, z), (.09, F * .62 - .035, z + .02)], .009, "#c98a5a", 6)
    c.head = "head"
    h = c.bone("head", b, (0, -.02, .74))
    top, chin = (0, .0, .50), (0, -.20, .0)
    _paper(h, [((top, (.24, .0, .34), (0, -.26, .26)), P2), ((top, (0, -.26, .26), (-.24, .0, .34)), P2), (((.24, .0, .34), chin, (0, -.26, .26)), P1), (((-.24, .0, .34), (0, -.26, .26), chin), P1),
               ((top, (0, .20, .25), (.24, 0, .34)), P3), ((top, (-.24, 0, .34), (0, .20, .25)), P3), (((.24, 0, .34), (0, .20, .25), chin), P3), (((-.24, 0, .34), chin, (0, .20, .25)), P3)], P1)
    c.eyes2(h, .100, -.180, .275, .066, yaw=.50, iris="#8a4f1c", lines=INK)
    soft(h, (0, -.27, .20), (.034, .028, .028), "#33191a", det=3, w=.008)
    c.mouth(h, -.265, .13, .045)
    for s in (-1, 1):
        e = c.bone(f"horn{s}", h, (s * .13, .02, .40), (0, s * .20, 0))
        _paper(e, [(((-.06, 0, 0), (.07, 0, -.03), (s * .04, .02, .32)), P2), (((-.06, 0, 0), (s * .04, .02, .32), (0, .07, 0)), P3), (((.07, 0, -.03), (0, .07, 0), (s * .04, .02, .32)), P1)], P1)
        w = c.bone(f"wing{s}", b, (s * .13, .06, .66), (0, 0, s * .18))
        A, tip = (0, 0, 0), [(s * .60, .02, .46), (s * .68, .0, .10), (s * .52, .02, -.14), (s * .28, .0, -.16)]
        cols = ("#f3cfa0", P1, "#f3cfa0", P2)
        fold = [(s * .22, -.06, .16), *tip[:1], tip[1], tip[2], tip[3]]
        _paper(w, [((A, fold[k], fold[k + 1]), cols[k]) for k in range(4)], P1)
        c.wings.append((w, s, .55))
        q = c.bone(f"leg{s}", b, (s * .08, 0, .14))
        _paper(q, [(((-.05, 0, 0), (.05, 0, 0), (s * .06, -.10, -.42)), P1), (((-.05, 0, 0), (s * .06, -.10, -.42), (0, .06, 0)), P3), (((.05, 0, 0), (0, .06, 0), (s * .06, -.10, -.42)), P2)], P1)
        c.legs.append((q, c.bone(f"foot{s}", q, (0, 0, -.4)), 0.0 if s > 0 else .5))
    t = c.bone("tail", b, (.04, .12, .16))
    _paper(t, [(((0, 0, .06), (.38, .10, .0), (.02, .02, -.08)), P2), (((.34, .09, .0), (.62, .10, .16), (.60, .10, -.06)), "#f3cfa0")], P1)
    c.sway(t, 0, .10, .2, .8)
    for i, (x, z) in enumerate(((-.60, 1.12), (.66, 1.12), (-.68, .30), (.72, .52))):
        o = c.bone(f"bit{i}", b, (x, .0, z), (0, .4 * i, 0))
        _paper(o, [(((-.045, 0, -.045), (.045, 0, -.045), (.045, 0, .045), (-.045, 0, .045)), P1)], P1, .010)
        c.sway(o, .3, .4, .2, i)
    c.crown = ("head", (0, 0, .82))
    return c


def kettlekit():
    c = Critter(1.68, .70, "#4a2410")
    b = c.b["hips"]
    b.location.z = .06
    pot, dark, fur = "#e58a4a", "#a5522a", "#f3a653"
    body = limb(b, [(0, 0, .16), (0, 0, .42), (0, 0, .74)], [.56, .54, .34], lambda p: mix(mix("#c96f36", pot, step(.0, .5, p.z)), dark, max(step(.020, .010, abs(p.z - .30)), step(.020, .010, abs(p.z - .74)))), n=40, seg=60)
    _sit(body, .06)
    for k in range(12):
        a = k / 12 * math.tau
        soft(b, (math.sin(a) * .565, -math.cos(a) * .565, .40), (.026,) * 3, dark, det=2, w=0)
    sp = c.bone("spout", b, (.44, -.04, .44))
    limb(sp, [(0, 0, 0), (.22, 0, .10), (.32, 0, .30), (.46, 0, .40)], [.12, .085, .065, .070], fur, n=26, seg=18)
    soft(sp, (.49, 0, .42), (.055, .06, .05), dark, det=3, w=.011)
    hd = c.bone("handle", b, (-.48, 0, .50))
    limb(hd, [(.02, 0, -.14), (-.18, 0, -.10), (-.24, 0, .10), (-.12, 0, .24), (.06, 0, .16)], [.050] * 2, dark, n=30, seg=12)
    c.sway(sp, 0, .05)
    c.wavers.append((sp, (0, -1, 0), .45, 0))
    lid = c.bone("head", b, (0, -.02, .74))
    ring(lid, (0, .02, .04), .34, .33, .050, dark, n=56)

    def stripes(p, k):
        return mix(k, "#b8652f", step(.020, .008, abs(p.x) - .02 - .10 * max(0, p.z - .50)) * step(.46, .50, p.z))
    c.head = "head"
    _cat_head(c, lid, fur, "#fff0d6", "#5a8a3a", .96, inner="#ffb8a0", paint=stripes, lines="#4a2410", nose="#4a2410")
    soft(lid, (0, .0, .66), (.20, .18, .06), pot, det=4, w=.012)
    soft(lid, (0, .0, .74), (.055, .055, .055), dark, det=3, w=.012)
    c.sway(lid, .02, .04, 0, .5)
    c.crown = ("head", (0, 0, .92))
    return c


def steamtabby():
    c = Critter(1.80, .56, "#4a2410")
    b = c.b["hips"]
    b.location.z = .48
    fur, dark, pale = "#f3a653", "#b8652f", "#fff0d6"

    def body(p):
        k = mix(fur, dark, step(.022, .010, abs((p.z + .1) % .17 - .085)) * step(.18, .24, abs(p.x)))
        return mix(k, pale, step(E, -E, oval(p.x, p.z, 0, -.06, .19, .27) * .2) * (p.y < 0))
    soft(b, (0, 0, .06), (.36, .33, .46), body, pear(.14), det=6)
    ring(b, (0, -.02, .40), .26, .24, .042, "#8a4a28", n=44)
    soft(b, (0, -.29, .34), (.060, .035, .060), "#ffc93a", det=4, w=.010, coat=.8)
    c.head = "head"
    head = c.bone("head", b, (0, -.03, .42))
    _cat_head(c, head, fur, pale, "#5a8a3a", 1.0, inner="#ffb8a0", lines="#4a2410", nose="#4a2410",
              paint=lambda p, k: mix(k, dark, max(step(.020, .008, abs(p.x) - .02 - .10 * max(0, p.z - .52)) * step(.48, .52, p.z), step(.020, .010, abs(p.z - .30 - .10 * abs(p.x))) * step(.34, .38, abs(p.x)))))
    c.sit(b, .125, .08, .48, .080, lambda p: mix(fur, dark, step(.022, .010, abs((p.z + .1) % .15 - .075))), pale, hx=.27)
    t = c.bone("tail", b, (.20, .22, -.24), (0, 0, -.2))
    limb(t, [(0, 0, 0), (.22, .06, -.02), (.36, .06, .14), (.42, .04, .32)], [.08, .085, .080, .075], lambda p: mix(fur, dark, step(.03, .015, abs(p.z % .14 - .07)) * step(.0, .05, p.z)), n=30)
    o = bone("whistle", t, (.47, .04, .46))
    o.rotation_euler = (0, .35, 0)
    limb(o, [(0, 0, -.10), (0, 0, .16)], [.085, .070], "#a5522a", n=8, seg=20)
    soft(o, (0, -.075, .05), (.030, .02, .045), "#4a2410", det=3, w=0)
    ring(o, (0, 0, .17), .055, .055, .022, "#ffc93a", n=24, w=.010)
    c.sway(t, .04, .08, .20, .8)
    c.crown = ("head", (0, 0, .98))
    return c


def _clover(c, par, at, k=1.0):
    s = c.bone("clover", par, at)
    limb(s, [(0, 0, 0), (.02, 0, .10 * k), (0, 0, .18 * k)], [.020, .018, .016], "#5a9a3c", n=8, seg=8, w=.010)
    for q in range(4):
        a = q / 4 * math.tau + math.pi / 4
        o = bone("lobe", s, (math.sin(a) * .10 * k, 0, .27 * k + math.cos(a) * .10 * k))
        o.rotation_euler = (0, a, 0)
        flat(o, (0, 0, 0), [(0, -.10 * k), (.10 * k, .02 * k), (.06 * k, .10 * k), (0, .06 * k), (-.06 * k, .10 * k), (-.10 * k, .02 * k)], .028, lambda p: mix("#5fae48", "#a5e07a", step(.03, .0, abs(p.x))), w=.011)
    c.sway(s, .06, .14, 0, .6)
    return s


def _mouse(c, bodycol, k=1.0):
    b = c.b["hips"]
    b.location.z = .44
    fur, pink = "#dcd6cf", "#ffb9c4"
    soft(b, (0, 0, .06), (.34, .31, .40), bodycol, pear(.14), det=6)
    c.head = "head"
    head = c.bone("head", b, (0, -.03, .36))
    soft(head, (0, 0, .29), (.42, .38, .36), lambda p: cheeks(mix(fur, "#fbf8f4", step(E, -E, math.hypot(p.x * .85, (p.z - .16) * 1.2) - .17) * (p.y < 0)), p, .30, .19, .07), snout(.10), det=6)
    c.eyes2(head, .165, -.325, .335, .096, yaw=.36, iris="#5a3a32", lines="#33282a")
    soft(head, (0, -.49, .225), (.052, .040, .042), "#ff7f9a", det=4, w=.010)
    c.mouth(head, -.475, .145, .070, cat=True)
    for s in (-1, 1):
        ear(c, head, s, (s * .31, .04, .38), (.215, .06, .13), fur, pink, .55, .0, wave=.45)
        for z in (.0, -.055):
            line(head, [(s * .18, -.42, .20 + z), (s * .40, -.44, .22 + z * 1.6)], .008, "#33282a", 6)
        c.leg(s, b, (s * .17, -.05, -.30), .04, .10, fur, (.115, .165, .075), pink, foot_z=.03)
        c.arm(s, b, (s * .23, -.17, .20), .26, [.058, .050, .044], fur, "nub", pink, .62, cuff=.90, rest=(-.18, -.62, .42))
    t = c.bone("tail", b, (.16, .24, -.24), (0, 0, -.2))
    limb(t, [(0, 0, 0), (.22, .04, -.02), (.32, .04, .12), (.46, .02, .26)], [.034, .032, .028, .020], pink, n=24, seg=10)
    c.sway(t, .04, .08, .28, .8)
    _clover(c, head, (0, 0, .62), k)
    c.crown = ("head", (0, 0, 1.02))
    return b, head


def cloverbit():
    c = Critter(1.80, .56, "#33282a")
    _mouse(c, lambda p: mix("#dcd6cf", "#fbf8f4", step(E, -E, oval(p.x, p.z, 0, -.02, .19, .24) * .2) * (p.y < 0)))
    return c


def fortunouse():
    c = Critter(1.80, .56, "#33282a")

    def jumper(p):
        k = lin("#6cc25a")
        for x, z in ((-.18, .16), (.20, .02), (-.05, -.12), (-.26, -.14), (.10, .24), (.24, -.22)):
            k = mix(k, "#3f9a45", step(.012, -.012, math.hypot(p.x - x, p.z - z) - .055))
        return k
    b, head = _mouse(c, jumper, 1.08)
    limb(b, [(math.sin(a) * .13, -.36 - .02 * math.cos(a), .16 - math.cos(a) * .15) for a in [q * .28 - 2.0 for q in range(15)]], [.034] * 2, "#c3c9d6", n=30, seg=12, w=.011)
    lady = bone("bug", head, (.33, -.20, .08))
    soft(lady, (0, 0, 0), (.062, .05, .055), lambda p: mix("#e0353f", "#2a1a1a", max(step(.012, .004, abs(p.x)), step(.004, -.004, math.hypot(abs(p.x) - .028, p.z - .006) - .012))), det=4, w=.010)
    coin = c.bone("coin", b, (-.36, -.16, -.16))
    soft(coin, (0, 0, 0), (.075, .025, .075), "#c3c9d6", det=4, w=.011)
    line(coin, [(0, -.026, -.035), (0, -.030, .035)], .010, "#5a5f6b", 4)
    c.sway(coin, 0, .15)
    return c


def _beetle(c, plant):
    """A real beetle's build: head, collar and two shut wing cases with a seam, low on six short jointed legs."""
    c.side_yaw, c.front_yaw = 1.05, .66
    b = c.b["hips"]
    b.location.z = .47
    green, dark, vein = "#3fa86f", "#1f5a42", "#a5e07a"

    def col(p):
        k = mix(dark, mix("#2c8558", green, step(-.05, .30, p.z)), step(-.13, -.10, p.z))
        if p.z > -.10:
            k = mix(k, dark, step(.022, .010, abs(p.x)))
            u = (p.y + .55 * abs(p.x) + 1) % .20 - .10  # veins, as on a fern
            k = mix(k, vein, step(.016, .006, abs(u)) * step(.05, .07, abs(p.x)) * step(.02, .10, p.z))
        return k
    soft(b, (0, .16, 0), (.47, .56, .40), col, lambda n, p: Vector((p.x * (1 + .06 * n.y), p.y, max(p.z, -.24))), det=6)
    soft(b, (0, -.30, .02), (.36, .22, .29), lambda p: mix(dark, "#2f7a55", step(.0, .2, p.z)), det=5)
    c.head = "head"
    head = c.bone("head", b, (0, -.50, .10))
    soft(head, (0, 0, .06), (.32, .27, .27), lambda p: cheeks(lin("#2a6b4e"), p, .21, -.0, .055, "#5fc48f", .7), det=6)
    c.eyes2(head, .130, -.205, .075, .092, yaw=.38, iris="#2f7a55", lines="#c9f0d6")
    c.mouth(head, -.265, -.055, .065, c="#c9f0d6")
    drop = c.bone("dew", b, (.30, -.10, .30))
    soft(drop, (0, 0, 0), (.045, .035, .050), "#d8f4ff", lambda n, p: Vector((p.x * (1 - .7 * max(0, n.z)), p.y, p.z * (1 + .7 * max(0, n.z)))), det=4, w=.009, coat=1)
    for s in (-1, 1):
        antenna(c, head, s, (s * .14, -.10, .26), .16, dark, dark, .018, .55, .10, .3, .030)
        for y, dy, ph in ((-.34, -.12, 0), (.04, .02, .5), (.42, .14, 0)):
            c.bug_leg(s, b, (s * .34, y, -.14), .24, .33, dy, .046, dark, ph)
    c.belly_up = .90
    plant(head)
    c.sway(head, .03, .03, 0, .4)
    c.crown = ("head", (0, 0, .92))
    return b


def fernbeetle():
    c = Critter(1.72, .64, "#0f3024")

    def plant(head):
        f = c.bone("fern", head, (0, .04, .24))
        limb(f, [(0, 0, 0), (.02, 0, .24), (.04, 0, .46), (.18, 0, .64), (.36, 0, .56), (.34, 0, .38), (.22, 0, .40), (.24, 0, .50)], [.060, .056, .052, .050, .046, .040, .034, .028], "#8bd45e", n=70, seg=14)
        c.sway(f, .05, .14, 0, .6)
        c.wavers.append((f, (0, 1, 0), .45, 0))
    _beetle(c, plant)
    return c


def frondrhino():
    c = Critter(1.80, .64, "#0f3024")

    def plant(head):
        f = c.bone("fern", head, (0, .0, .22))
        limb(f, [(0, 0, 0), (0, 0, .36), (.02, 0, .70), (.12, 0, .82), (.17, 0, .74), (.10, 0, .70)], [.050, .042, .034, .030, .026, .020], "#5fae48", n=50, seg=12)
        for k in range(8):
            z = .10 + k * .078
            for s in (-1, 1):
                leaf(f, (s * .02, 0, z), (0, s * (1.05 - .04 * k), 0), (.045, .022, .25 - .022 * k), ("#4f9d40", "#6fc254")[k % 2], .6, w=.010, det=3)
        c.sway(f, .05, .10, 0, .6)
        c.wavers.append((f, (0, 1, 0), .40, 0))
    _beetle(c, plant)
    return c


def _scales(p, c0="#9a5f38", c1="#6d3f22"):
    """A pine cone's scales, as paint."""
    a = math.atan2(p.x, -p.y) * 9 / math.tau * 2
    v = p.z / .105
    row = math.floor(v)
    u = (a + .5 * (row % 2)) % 1 - .5
    return mix(c0, c1, step(.30, .12, (v % 1) - .55 * (1 - 4 * u * u) + .25))


def _bear_head(c, head, fur, pale, k=1.0, shut=False, dark="#33200f", inner="#d9a58a"):
    def hc(p):
        z = p.z / k - .30
        q = mix(fur, pale, step(E, -E, math.hypot(p.x / k * .95, (z + .15) * 1.15) - .165) * (p.y < 0))
        return cheeks(q, p, .30 * k, .19 * k, .07 * k)
    soft(head, (0, 0, .30 * k), (.42 * k, .39 * k, .36 * k), hc, snout(.11 * k), det=6)
    c.eyes2(head, .160 * k, -.330 * k, .355 * k, .098 * k, yaw=.36, iris="#5a3218", lines=dark)
    _nose(head, (0, -.490 * k, .220 * k), (.066 * k, .046 * k, .046 * k))
    c.mouth(head, -.480 * k, .135 * k, .075 * k, cat=True)
    for s in (-1, 1):
        ear(c, head, s, (s * .28 * k, .04, .50 * k), (.125 * k, .07, .10 * k), fur, inner, .45, .0)


def pinecub():
    c = Critter(1.80, .58, "#33200f")
    b = c.b["hips"]
    b.location.z = .54
    fur = "#b07a4a"
    soft(b, (0, 0, .04), (.50, .45, .52), _scales, lambda n, p: Vector((p.x * (1 + .06 * n.z), p.y * (1 + .06 * n.z), min(p.z, .36))) + n * .012 * math.sin(p.z * 60), det=6)
    ring(b, (0, 0, .39), .36, .33, .050, "#7a4526", n=50)
    c.head = "head"
    head = c.bone("head", b, (0, -.02, .42))
    _bear_head(c, head, fur, "#f3dcb8", .98)
    for a in (-.6, .0, .6):
        leaf(head, (a * .06, 0, .64), (.05, a, 0), (.035, .022, .24), "#6fb84e", .8, w=.010, det=3)
    for s in (-1, 1):
        c.arm(s, b, (s * .34, -.16, .40), .26, [.085, .078, .074], fur, "nub", None, rest=(-.25, -.90, .10))
        c.leg(s, b, (s * .20, -.04, -.42), .03, .11, fur, (.14, .18, .080), "#8a5a36", foot_z=.02)
    c.reach = 1.1
    c.crown = ("head", (0, 0, .94))
    return c


def conifurr():
    c = Critter(1.82, .72, "#33200f")
    b = c.b["hips"]
    b.location.z = .56
    fur = "#b07a4a"
    soft(b, (0, 0, .02), (.46, .42, .50), lambda p: mix(fur, "#f3dcb8", step(E, -E, oval(p.x, p.z, 0, -.08, .25, .30) * .25) * (p.y < 0)), pear(.16), det=6)
    c.head = "head"
    head = c.bone("head", b, (0, -.03, .44))
    _bear_head(c, head, fur, "#f3dcb8", 1.0)
    for a in (-.8, -.4, .0, .4, .8):
        leaf(head, (a * .12, .02, .62), (.05, a, 0), (.034, .022, .22), "#5fae48", .8, w=.010, det=3)
    for s in (-1, 1):
        pad = c.bone(f"pad{s}", b, (s * .42, .02, .34), (0, s * .30, 0))
        soft(pad, (s * .02, 0, 0), (.24, .26, .22), _scales, lambda n, p: p + n * .012 * math.sin(p.z * 60), det=5)
        for a in (.2, .6, 1.0, 1.4):
            leaf(pad, (s * .10, 0, .14), (0, s * a, 0), (.028, .020, .28), "#5fae48", .85, w=.009, det=3)
        c.arm(s, b, (s * .44, -.04, .28), .54, [.120, .110, .100], fur, "claws", None, 1.0, rest=(.22, -.18, .86))
        c.leg(s, b, (s * .21, -.04, -.42), .04, .13, fur, (.155, .20, .085), "#8a5a36", foot_z=.03)
    cone = bone("cone", b, (.30, -.40, -.18))
    soft(cone, (0, 0, 0), (.085, .07, .125), _scales, det=4, w=.011)
    c.crown = ("head", (0, 0, .92))
    return c


def _petal_cup(par, at, r, h, cols, n=6, lean=.30, tip=.55, w=.013):
    for layer in (0, 1):
        for k in range(n // 2):
            a = (k + layer * .5) / (n // 2) * math.tau
            o = bone("petal", par, at)
            o.rotation_euler = (0, 0, a)
            leaf(o, (0, -r * (.62 + .22 * layer), 0), (lean, 0, 0), (r * .85, .045, h * (1 - .08 * layer)), cols[layer], tip, cup=-.08, w=w)


def tulipuff():
    c = Critter(1.80, .52, "#4a1530")
    b = c.b["hips"]
    b.location.z = .62
    limb(b, [(0, 0, -.58), (0, 0, -.2), (0, 0, .02)], [.055, .060, .10], "#5fae48", n=12, seg=14)
    for s in (-1, 1):
        w = c.bone(f"leaf{s}", b, (s * .04, 0, -.50))
        leaf(w, (0, 0, 0), (-.05, s * .75, 0), (.13, .035, .62), lambda p: mix("#4f9438", "#8bd45e", step(.02, .06, abs(p.x))), .85, cup=.05)
        c.sway(w, 0, s * .07)
        c.wavers.append((w, (0, -s, 0), .42, s))
    c.head = "head"
    head = c.bone("head", b, (0, 0, .52))
    soft(head, (0, 0, .04), (.38, .35, .38), lambda p: cheeks(lin("#fffaf0"), p, .26, .0, .07), woolly(46, .035, lambda n, p: p), det=6)
    c.eyes2(head, .140, -.325, .115, .092, yaw=.34, iris="#5a3a32", lines="#4a2a30")
    c.mouth(head, -.365, -.02, .070)
    for s in (-1, 1):
        soft(b, (s * .19, -.36, .40), (.085, .065, .075), "#fffaf0", det=4, w=.012)
    _petal_cup(b, (0, 0, -.02), .34, .56, ("#f58fbb", "#e85f97"), 6, .02, .5)
    c.sway(head, .03, .05, 0, .5)
    c.legs.append((c.bone("stem", b, (0, 0, -.5)), c.bone("stemf", "stem"), 0))
    c.crown = ("head", (0, 0, .50))
    return c


def tuliploft():
    c = Critter(1.80, .46, "#4a1530")
    b = c.b["hips"]
    b.location.z = .56
    soft(b, (0, 0, 0), (.38, .35, .37), lambda p: cheeks(lin("#fffaf0"), p, .26, -.05, .07), woolly(46, .035), det=6)
    c.eyes2(b, .140, -.325, .055, .092, yaw=.34, iris="#5a3a32", lines="#4a2a30")
    c.mouth(b, -.365, -.075, .070)
    for s in (-1, 1):
        c.leg(s, b, (s * .11, 0, -.33), .02, .05, "#5a3a32", (.055, .07, .045), "#5a3a32", toe=.02, foot_z=.02)
    chute = c.bone("chute", b, (0, 0, .62))

    def dome(p):
        a = math.atan2(p.x, -p.y)
        return mix("#ff9ec8", "#e0709f", step(.05, .02, abs(math.sin(a * 4))) * .9)
    soft(chute, (0, 0, .06), (.48, .44, .40), dome, lambda n, p: Vector((p.x, p.y, max(p.z, -.02 + .05 * math.cos(math.atan2(n.x, -n.y) * 8)))) if n.z < .2 else p, det=6)
    limb(chute, [(0, 0, .44), (.03, 0, .56)], [.024, .020], "#5fae48", n=5, seg=10, w=.011)
    lf = leaf(chute, (.03, 0, .54), (0, 1.0, 0), (.075, .025, .26), "#8bd45e", .8)
    for x in (-.40, .40, -.16, .16):
        y = -.05 if abs(x) > .3 else -.36
        limb(chute, [(x, y, .02), (x * .65, y * .75, -.36)], [.012, .012], "#7ccf58", n=4, seg=6, w=.006)
    bug = bone("bug", chute, (.28, -.32, .22))
    soft(bug, (0, 0, 0), (.055, .045, .05), lambda p: mix("#e0353f", "#2a1a1a", step(.010, .004, abs(p.x))), det=3, w=.009)
    c.sway(chute, .05, .10, .04, .6)
    c.sway(lf, 0, .15)
    c.wavers.append((chute, (0, 1, 0), .28, 0))
    c.crown = ("chute", (0, 0, .72))
    return c


def _gingham(p, col="#ff8f9f"):
    u, v = (p.x * 7) % 1 < .5, (p.y * 7) % 1 < .5
    return mix("#fff6f2", col, (.5 if u != v else 1.0 if u else 0))


def jamling():
    c = Critter(1.80, .52, "#3a0f30")
    b = c.b["hips"]
    b.location.z = .02
    jam, light = "#a8348a", "#cf5fb0"
    soft(b, (0, 0, .48), (.44, .38, .50), lambda p: mix(mix("#8a2470", jam, step(.0, .6, p.z)), light, step(.05, .0, abs(p.x + .33)) * step(.1, .2, p.z) * step(.85, .75, p.z)), squarish(4.5), det=6, coat=1, rough=.15)
    lab = bone("label", b, (0, -.385, .44))
    outline_shape(lab, (0, 0, 0), [(-.27, -.17), (.27, -.17), (.27, .17), (-.27, .17)], .02, "#fff6e4", w=.011)
    for x, z in ((-.05, .03), (.05, .03), (0, -.05)):
        soft(lab, (x, -.03, z), (.050, .02, .050), "#7a4fc0", det=3, w=.008)
    leaf(lab, (0, -.03, .06), (0, .5, 0), (.028, .012, .08), "#6fb84e", .8, w=.007, det=2)
    ring(b, (0, 0, .97), .40, .35, .040, "#d6c3e0", n=56)
    c.head = "head"
    head = c.bone("head", b, (0, 0, 1.0))
    soft(head, (0, 0, .28), (.36, .33, .42), lambda p: cheeks(mix(jam, light, step(.1, .6, p.z)), p, .24, .24, .065, "#ff8fc0"), det=6, coat=1, rough=.15)
    c.eyes2(head, .140, -.295, .36, .100, yaw=.32, iris="#5a1a4a", lines="#2a0a22")
    c.mouth(head, -.340, .215, .080)
    lid = c.bone("lid", head, (0, 0, .62))
    soft(lid, (0, 0, .02), (.42, .39, .10), _gingham, lambda n, p: Vector((p.x * (1 + .06 * math.cos(math.atan2(n.x, n.y) * 11)), p.y * (1 + .06 * math.cos(math.atan2(n.x, n.y) * 11)), p.z if n.z > 0 else p.z * .8)), det=6)
    ring(lid, (0, 0, .015), .34, .31, .022, "#e0475a", n=50)
    c.sway(head, .02, .05, 0, .5)
    c.sway(lid, 0, .06, 0, .9)
    for s in (-1, 1):
        d = c.bone(f"drip{s}", head, (s * .28, -.22, .06))
        limb(d, [(0, .04, .04), (s * .04, -.08, -.02), (s * .03, -.12, -.20)], [.075, .070, .060], jam, n=12, seg=14, rough=.2)
        c.wavers.append((d, (0, -s, 0), 1.7, s))
        c.sway(d, .04, s * .06)
    c.crown = ("lid", (0, 0, .20))
    return c


def jamboree():
    c = Critter(1.75, .74, "#3a0f30")
    b = c.b["hips"]
    b.location.z = .02
    jam, light, clay = "#a8348a", "#cf5fb0", "#e0a06a"
    pot = limb(b, [(0, 0, .16), (0, 0, .40), (0, 0, .74)], [.44, .50, .56], lambda p: mix(mix("#c9824a", clay, step(.0, .5, p.z)), "#b8703c", step(.012, .005, abs((p.z + .05) % .20 - .10))), n=30, seg=60)
    _sit(pot, .06)
    ring(b, (0, 0, .80), .56, .52, .075, "#edb27c", n=70)
    lab = bone("label", b, (0, -.545, .36))
    lab.rotation_euler = (.12, 0, 0)
    outline_shape(lab, (0, 0, 0), [(-.20, -.09), (.20, -.09), (.20, .09), (-.20, .09)], .02, "#fff6e4", w=.010)
    line(lab, [(-.12, -.025, 0), (-.06, -.03, .02), (0, -.03, -.015), (.06, -.03, .02), (.12, -.025, 0)], .010, "#7a4fc0", 20)
    c.head = "head"
    head = c.bone("head", b, (0, 0, .84))
    berries = [(-.32, .12, .06), (.36, .10, .055), (.24, .02, .045), (-.20, .0, .045)]
    soft(head, (0, 0, .30), (.50, .46, .48), lambda p: cheeks(mix(mix(jam, light, step(.2, .75, p.z)), "#5a1a6a", max(step(.01, -.01, math.hypot(p.x - x, p.z - z) - r) for x, z, r in berries) * (p.y < 0)), p, .33, .26, .075, "#ff8fc0"), det=6, coat=1, rough=.15)
    c.eyes2(head, .175, -.415, .38, .115, yaw=.34, iris="#5a1a4a", lines="#2a0a22")
    c.mouth(head, -.470, .215, .110)
    cloth = c.bone("cloth", head, (0, 0, .70))
    soft(cloth, (0, .02, .02), (.42, .38, .13), _gingham, lambda n, p: Vector((p.x * (1 + .05 * math.cos(math.atan2(n.x, n.y) * 11)), p.y, max(p.z, -.06))), det=6)
    for a in (.9, 1.4):
        leaf(cloth, (.36, -.10, -.02), (0, a + .3, 0), (.06, .025, .20), "#ff8f9f", .2, w=.011)
    sp = c.bone("spoon", b, (-.44, .02, .74), (0, -.42, 0))
    limb(sp, [(0, 0, -.1), (0, 0, .52)], [.034, .030], "#c98a4a", n=8, seg=12)
    soft(sp, (0, 0, .64), (.115, .05, .155), lambda p: mix("#c98a4a", "#7a2a5a", step(.01, -.01, math.hypot(p.x / .07, (p.z - .64) / .10) - 1) * (p.y < 0)), det=5)
    c.sway(head, .02, .04, 0, .5)
    c.sway(sp, 0, .05, 0, .2)
    c.wavers.append((sp, (0, 1, 0), .35, 0))
    for s in (-1, 1):
        limb(b, [(s * .40, -.42, .92), (s * .42, -.52, .78), (s * .40, -.55, .62)], [.055, .050, .042], jam, n=10, seg=12, rough=.2)
    c.crown = ("cloth", (0, 0, .22))
    return c


def _cricket(c, green, pale, dark, back):
    c.side_yaw, c.front_yaw = 1.05, .72
    b = c.b["hips"]
    b.location.z = .52
    soft(b, (0, .12, 0), (.24, .54, .24), lambda p: mix(pale, mix(green, dark, step(.013, .005, abs((p.y + .5) % .17 - .085)) * .7), step(-.14, -.04, p.z)), lambda n, p: Vector((p.x, p.y, p.z - .06 * n.y)), det=6)
    c.head = "head"
    head = c.bone("head", b, (0, -.44, .16))
    soft(head, (0, 0, 0), (.27, .27, .29), lambda p: cheeks(lin(green), p, .19, -.06, .055), det=6)
    c.eyes2(head, .130, -.215, .05, .090, yaw=.44, iris="#3a2a14", lines="#1f1a10")
    c.mouth(head, -.265, -.085, .070)
    for s in (-1, 1):
        a = c.bone(f"antenna{s}", head, (s * .08, -.04, .25), (.30, s * .12, 0))
        limb(a, [(0, 0, 0), (0, -.10, .32), (s * .05, -.06, .62)], [.018, .016, .013], dark, n=20, seg=8, w=.010)
        c.sway(a, .10, s * .05, 0, .6)
        c.wavers.append((a, (0, s, 0), .5, s))
        for y, ph in ((-.24, 0), (.02, .4)):
            c.bug_leg(s, b, (s * .15, y, -.08), .22, .44, -.06 if ph == 0 else .06, .038, dark, ph)
        q = c.bone(f"thigh{s}", b, (s * .22, .26, .02))
        limb(q, [(0, 0, 0), (s * .06, .16, .16), (s * .07, .30, .28)], [.115, .095, .055], green, n=16, seg=16)
        limb(q, [(s * .07, .30, .28), (s * .08, .38, -.08), (s * .08, .36, -.47)], [.048, .040, .036], dark, n=16, seg=12)
        soft(q, (s * .08, .32, -.49), (.05, .10, .035), dark, det=3, w=.011)
        c.legs.append((q, c.bone(f"tfoot{s}", q), .2 if s > 0 else .7))
    c.belly_up = .96
    back(b)
    c.crown = ("head", (0, 0, .62))
    return b


def sparket():
    c = Critter(1.45, .78, "#26301a")

    def back(b):
        for s in (-1, 1):
            w = c.bone(f"wing{s}", b, (s * .07, -.24, .20), (0, s * .35, 0))
            leaf(w, (0, 0, 0), (-1.45, 0, 0), (.15, .035, .74), lambda p: mix("#a5e07a", "#6fb84e", step(.012, .005, abs(p.x)) + step(.012, .005, abs((p.z + abs(p.x)) % .16 - .08))), .6)
            c.wings.append((w, s, .5))
    _cricket(c, "#7ab84a", "#b8e07a", "#4a7a2a", back)
    return c


def bonfiricket():
    c = Critter(1.60, .78, "#1f1410")

    def back(b):
        for s in (-1, 1):
            leaf(b, (s * .09, -.24, .18), (-1.45, 0, 0), (.13, .035, .72), "#8a5a3a", .6)
        flame(c, b, (0, .10, .12), 2.7, "#ff6a2b", "#ffd257")
        for y, k in ((-.14, 1.3), (.36, 1.4)):
            flame(c, b, (0, y, .14), k, "#ff8a2b", "#ffe37a", y * 5)
    _cricket(c, "#5d4234", "#8a6550", "#3a271e", back)
    return c


def _brick_paint(c0="#d9704a", c1="#a54a2e", mortar="#f0c9a8", hot=False):
    def col(p):
        row = math.floor(p.z / .12 + .5)
        u = (p.y + p.x) / .24 + .5 * (row % 2)
        e = min(abs((p.z / .12 + .5) % 1 - 0), abs((p.z / .12 + .5) % 1 - 1)) * .12
        f = min(u % 1, 1 - u % 1) * .24
        return mix(mix(c1, c0, step(-.2, .15, p.z)), mortar, step(.016, .007, min(e, f)))
    return col


def _box(par, at, r, col, q=7, w=.016, det=5):
    return soft(par, at, r, (lambda p: col(Vector(p) - Vector(at))) if callable(col) else col, squarish(q), det=det, w=w)


def brickling():
    c = Critter(1.15, .84, "#3a1a10")
    c.side_yaw, c.front_yaw = 1.05, .70
    b = c.b["hips"]
    b.location.z = .36
    names = []

    def plain(p):
        k = mix("#b8553a", "#e07a52", step(-.2, .15, p.z))
        return mix(k, "#a54a2e", .6 * step(.50, .60, noise.noise(p * 9 + Vector((3, 1, 2))) * .5 + .5))

    def zig(p):
        return mix(plain(p), "#ffb13d", step(.026, .014, abs(abs(p.z) * .55 - p.y - .03)) * step(.12, .10, abs(p.z)) * step(.1, .15, abs(p.x)))
    for k, (y, r) in enumerate(((.06, .225), (.52, .20))):
        g = c.bone(f"seg{k}", b, (0, y, -.03 * k - .02))
        names.append(f"seg{k}")
        _box(g, (0, 0, 0), (r * 1.15, r * 1.05, r), zig)
        for s in (-1, 1):
            for dy in (-.09, .09):
                c.leg(s, g, (s * r * .7, dy, -r * .9), .05, .034, "#3a1a10", (.042, .055, .03), "#3a1a10", phase=k * .25 + dy, toe=.01, foot_z=.01)
    c.head = "head"
    h = c.bone("head", b, (0, -.44, .07))
    _box(h, (0, 0, 0), (.31, .27, .29), lambda p: cheeks(plain(p), p, .21, -.06, .055, "#ff9f8a"))
    c.eyes2(h, .130, -.262, .055, .088, yaw=.14, iris="#5a1a10", lines="#3a1a10")
    c.mouth(h, -.278, -.085, .080)
    for s in (-1, 1):
        antenna(c, h, s, (s * .10, 0, .27), .17, "#ffb13d", None, .020, .25, .05, .7)
        c.leg(s, h, (s * .20, .0, -.26), .06, .038, "#3a1a10", (.048, .06, .03), "#3a1a10", toe=.01, foot_z=.01)
    crawler(c, names, .06)
    c.crown = ("head", (0, 0, .50))
    return c


def chimnipede():
    c = Critter(1.60, .84, "#3a1a10")
    c.side_yaw, c.front_yaw = 1.05, .70
    b = c.b["hips"]
    b.location.z = .20
    names = []
    br = _brick_paint()
    for k, (y, z, r) in enumerate(((-.26, .52, .17), (-.08, .30, .17), (.14, .12, .165), (.38, .04, .16), (.62, .02, .15), (.84, .04, .14))):
        g = c.bone(f"seg{k}", b, (0, y, z))
        names.append(f"seg{k}")
        _box(g, (0, 0, 0), (r * 1.15, r, r * .92), br)
        if k > 1:
            for s in (-1, 1):
                c.leg(s, g, (s * r * .7, 0, -r * .8), .03, .030, "#3a1a10", (.038, .05, .026), "#3a1a10", phase=k * .2, toe=.01, foot_z=.01)
    for s in (-1, 1):
        limb(c.b["seg5"], [(s * .06, .10, .08), (s * .09, .16, .26)], [.016, .014], "#3a1a10", n=5, seg=8, w=.008)
    c.head = "head"
    h = c.bone("head", b, (0, -.36, .92))

    def face(p):
        k = br(p)
        d = (abs(p.x / .19) ** 4 + abs((p.z + .02) / .19) ** 4) ** .25 - 1
        k = mix(k, "#ffe3c4", step(.06, -.06, d) * (p.y < -.1))
        return cheeks(k, p, .135, -.07, .045)
    _box(h, (0, 0, 0), (.25, .23, .32), face)
    c.eyes2(h, .078, -.232, .035, .064, yaw=.10, iris="#5a1a10", lines="#3a1a10")
    c.mouth(h, -.245, -.075, .058)
    _box(h, (0, 0, .34), (.30, .28, .055), "#8d8f99")
    for x in (-.12, .12):
        limb(h, [(x, 0, .38), (x, 0, .48)], [.062, .058], "#c9683f", n=4, seg=14, w=.012)
    c.sway(h, .04, .05, .04, .5)
    c.wavers.append((h, (0, 1, 0), .26, 0))
    crawler(c, names[1:], .05)
    c.crown = ("head", (0, 0, .58))
    return c


def frostlet():
    c = Critter(1.22, .74, "#2a3048")
    b = c.b["hips"]
    b.location.z = .52
    white = "#ffffff"

    def col(p):
        k = mix("#d3daf0", white, step(-.4, -.05, p.z))
        for x, z, r in ((-.30, .28, .07), (.32, .22, .06), (.10, .40, .05)):
            k = mix(k, "#f3e6d2", step(.012, -.012, math.hypot(p.x - x, p.z - z) - r) * (p.y < 0))
        return cheeks(k, p, .40, -.02, .08)
    soft(b, (0, 0, 0), (.60, .54, .48), col, woolly(80, .035), det=6)
    c.eyes2(b, .205, -.475, .11, .115, yaw=.36, iris="#33405c", bead=True, lines="#2a3048")
    for s in (-1, 1):
        soft(b, (s * .075, -.565, -.07), (.10, .06, .075), "#fbfdff", det=4, w=.011)
        for q in ((-.02, .0), (.03, .015), (.03, -.025)):
            soft(b, (s * (.075 + q[0]), -.625, -.07 + q[1]), (.010, .008, .010), "#2a3048", det=2, w=0)
        for z in (.0, -.06):
            line(b, [(s * .15, -.60, -.06 + z), (s * .42, -.62, -.04 + z * 1.6)], .008, "#2a3048", 6)
        f = c.bone(f"fin{s}", b, (s * .46, -.20, -.32), (0, -s * .2, 0))
        soft(f, (s * .10, -.05, -.06), (.17, .13, .055), "#f4f7ff", lambda n, p, s=s: Vector((p.x, p.y, p.z)), det=4)
        c.sway(f, 0, s * .12)
        c.wavers.append((f, (0, -s, 0), 1.0, s))
    _nose(b, (0, -.615, .0), (.062, .042, .044))
    c.mouth(b, -.600, -.145, .060)
    t = c.bone("tail", b, (.26, .42, -.30), (0, 0, -.5))
    limb(t, [(0, -.04, 0), (0, .16, .02)], [.12, .08], white, n=6)
    for s in (-1, 1):
        leaf(t, (0, .14, .03), (-1.2, s * .5, 0), (.085, .035, .24), "#e3eaf9", .4)
    c.sway(t, .15, 0, .12, .8)

    def creeps(bones, step_, stride, beat):
        if step_ is not None:
            g = math.sin(step_ * math.tau)
            bones["hips"].scale = (1 - .04 * g, 1 + .08 * g, 1 - .04 * g)
    c.creeps = creeps
    c.crown = ("hips", (0, 0, .60))
    return c


def glaciseal():
    c = Critter(1.35, .84, "#1c2438")
    c.side_yaw, c.front_yaw = 1.05, .75
    b = c.b["hips"]
    b.location.z = .30
    grey, pale = "#7f8da8", "#c3cde0"

    def bc(p):
        k = mix(pale, grey, step(-.14, .0, p.z))
        for y, z in ((.1, .12), (.32, .06), (.22, .2), (-.12, .16)):
            k = mix(k, "#66738f", step(.012, -.012, math.hypot(p.y - y, p.z - z) - .035))
        return k
    limb(b, [(0, .78, .10), (0, .56, .0), (0, .16, .0), (0, -.22, .12), (0, -.42, .42)], [.10, .20, .29, .27, .20], bc, n=60, seg=36)
    c.head = "head"
    head = c.bone("head", b, (0, -.46, .58))
    soft(head, (0, 0, .02), (.26, .27, .24), lambda p: cheeks(mix(grey, pale, step(E, -E, math.hypot(p.x * .9, (p.z + .08) * 1.2) - .13) * (p.y < 0)), p, .18, -.03, .05), snout(.12), det=6)
    c.eyes2(head, .120, -.215, .07, .088, yaw=.42, iris="#33405c", bead=True, lines="#1c2438")
    _nose(head, (0, -.375, .0), (.052, .036, .038))
    c.mouth(head, -.360, -.07, .055, cat=True)
    for s in (-1, 1):
        for z in (.0, -.045):
            line(head, [(s * .10, -.345, -.03 + z), (s * .29, -.37, -.02 + z * 1.6)], .007, "#1c2438", 6)
        f = c.bone(f"fin{s}", b, (s * .25, -.14, -.02), (0, -s * .25, 0))
        soft(f, (s * .07, .02, -.17), (.055, .11, .20), "#66738f", lambda n, p: Vector((p.x, p.y + .08 * max(0, -n.z), p.z)), det=4)
        c.sway(f, .08, s * .06)
        c.wavers.append((f, (0, -s, 0), 1.3, s))
    t = c.bone("tail", b, (0, .80, .14))
    for s in (-1, 1):
        leaf(t, (0, -.04, 0), (-.75, s * .5, 0), (.08, .035, .28), "#66738f", .4)
    c.sway(t, .20, 0, .10, .8)
    ice = c.bone("ice", b, (0, .22, .22))
    B = [(-.24, -.30, 0), (.24, -.30, 0), (.26, .28, 0), (-.26, .28, 0)]
    M = [(-.17, -.20, .30), (.17, -.20, .28), (.18, .16, .34), (-.18, .16, .32)]
    T = [(-.03, -.08, .56), (.06, .04, .50)]
    c0, c1, c2, c3 = "#e6f7ff", "#bfe6fa", "#d3f0ff", "#a3d6f2"
    _paper(ice, [((B[0], B[1], M[1], M[0]), c1), ((B[1], B[2], M[2], M[1]), c2), ((B[2], B[3], M[3], M[2]), c3), ((B[3], B[0], M[0], M[3]), c1),
                 ((M[0], M[1], T[0]), c0), ((M[1], T[1], T[0]), c2), ((M[1], M[2], T[1]), c1), ((M[2], M[3], T[1]), c3), ((M[3], T[0], T[1]), c0), ((M[3], M[0], T[0]), c2)], c0, .013)

    def creeps(bones, step_, stride, beat):
        if step_ is not None:
            g = math.sin(step_ * math.tau)
            bones["hips"].scale = (1 - .03 * g, 1 + .07 * g, 1 - .03 * g)
            bones["head"].rotation_euler.x += .10 * g
    c.creeps = creeps
    c.crown = ("head", (0, 0, .44))
    return c
