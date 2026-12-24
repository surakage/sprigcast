"""Critter Faces' filters, modelled on a cartoon stand-in for the streamer (user 2026-12-23, Marigold).

    TONE=light|medium|deep python face_filters.py <out dir> [filter[:turned] ...]     sample pictures
    ASSETS=1 TONE=light|deep python face_filters.py <out dir> [filter ...]           the plugin's pictures

With ASSETS the stand-in is cut out (a holdout): only the filter is left, as it sits round a real face, and
<out>/<filter>.json says where the stand-in's eyes were (their middle and the gap between them, in pixels), which
the plugin lines up with the streamer's eyes. TONE=deep there gives the lines drawn on skin (whiskers) in cream,
for the plugin's deep-skin copy. face_pack.py crops and packs them."""
import sys, os, math, random, json
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from forms import *

OUT = sys.argv[1]; WANT = sys.argv[2:]
os.makedirs(OUT, exist_ok=True)
TONES = {"light": ("#f2c4a0", "#d99a76", "#5b3a2a", "#2e1c14", "#f19a92"),
         "medium": ("#c98d62", "#a86c44", "#3a2418", "#1e120c", "#d0706a"),
         "deep": ("#7a4e34", "#5a3624", "#1e1612", "#0c0806", "#a8505a")}
TONE = os.environ.get("TONE", "light"); T = TONES[TONE]
SKIN = lambda p: mix(T[0], T[1], step(.15, -.55, p.z) * .6 + step(.2, .7, abs(p.x)) * .4)
HAIR = lambda p: mix(T[2], T[3], step(.5, -.2, p.z))
HOOD = set()
ASSETS = bool(os.environ.get("ASSETS"))
def _lum(h): r, g, b = (int(h[i:i + 2], 16) / 255 for i in (1, 3, 5)); return .2126 * r + .7152 * g + .0722 * b
# Lines drawn straight on the skin (whiskers) take a colour that stands out from it: dark on light skin, cream on
# deep skin. In the plugin the same pick comes from the skin the camera actually sees.
LINE = "#3a2a30" if _lum(T[0]) > .45 else "#f6efe4"

def scene(turn=0.0, tilt=0.0):
    s = reset(720, 16)
    s.cycles.max_bounces = 0; s.cycles.transparent_max_bounces = 16
    for l in list(bpy.data.lights): bpy.data.lights.remove(l)
    cam = s.camera; cam.data.ortho_scale = 3.3
    cam.location = (0, -10, -.15)
    cam.rotation_euler = (Vector((0, 0, -.15)) - cam.location).to_track_quat("-Z", "Y").to_euler()
    body = bone("body"); head = bone("head", body, (0, 0, 0)); head.rotation_euler = (0, tilt, turn)
    return s, body, head

def person(body, head):
    # shoulders in a SlothBloom-green hoodie, neck, head
    soft(body, (0, .15, -1.95), (1.05, .5, .85), lambda p: mix("#6fae7c", "#3f7a52", step(-1.4, -2.2, p.z)), lambda n, p: Vector((p.x * (1 - .25 * max(0, n.z) ** 2), p.y, p.z * (1 - .25 * max(0, n.z)))), det=6)
    ring(body, (0, .05, -1.16), .3, .26, .07, lambda p: mix("#7fbe8a", "#4f8a5e", .3))   # hood collar
    for s in (-1, 1):
        limb(body, [(s * .12, -.3, -1.2), (s * .14, -.42, -1.45), (s * .13, -.45, -1.7)], [.018] * 3, "#f3efe2", n=12, seg=8)
    soft(body, (0, .05, -.86), (.24, .22, .3), SKIN, det=4)
    soft(head, (0, 0, 0), (.66, .62, .8), SKIN, lambda n, p: Vector((p.x * (1 - .18 * max(0, -n.z) ** 1.5), p.y, p.z)), det=6)
    for s in (-1, 1):
        soft(head, (s * .64, .05, -.02), (.09, .07, .15), SKIN, det=4)  # ears
    def hair(n, p):
        q = Vector(p)
        if n.y < -.15 and n.z < .45: q = q * .82          # tucked behind the face
        return q
    if not HOOD: soft(head, (0, .06, .14), (.72, .7, .82), HAIR, hair, det=6)
    if not HOOD: fr = bone("fringe", head, (-.08, -.5, .58)); fr.rotation_euler = (0, -.32, 0)   # a side-swept fringe
    if not HOOD: soft(fr, (0, 0, 0), (.5, .13, .15), HAIR, lambda n, p: Vector((p.x, p.y, p.z * (1 - .5 * max(0, n.x)))), det=5)
    face(head)

def face(head):
    for s in (-1, 1):
        eye(head, (s * .24, -.55, .06), .095)
        line(head, [(s * .13, -.6, .27), (s * .24, -.62, .3), (s * .35, -.59, .26)], .018, "#3a2418")
        if not HOOD: soft(head, (s * .37, -.5, -.18), (.1, .03, .06), T[4], det=3, w=0)      # blush
    soft(head, (0, -.64, -.1), (.06, .05, .06), lambda p: mix(T[0], T[1], .3 + step(-.07, -.15, p.z) * .7), det=3, w=.008)
    line(head, [(-.14, -.6, -.34), (0, -.64, -.4), (.14, -.6, -.34)], .02, "#7a3030")

def feye(par, loc, r, **k):
    """An eye a filter draws round itself (sloth, fox, mask): in the plugin's pictures it is a hole, so the
    streamer's own eye shows through."""
    if ASSETS:
        return None  # face_pack.py cuts a hole there with an ink ring, so the streamer's own eye shows
    return eye(par, loc, r, **k)

# ---------------------------------------------------------------- the filters ----
def shell(head, inside, out=1.02, back=.9, col="#ffffff", w=.012, det=6):
    """A skin over the head's own shape: where inside(direction) it sits just over the face, elsewhere it hides
    inside the head. A painted patch that follows the face's curve."""
    def shape(n, p):
        return Vector(p) * (out if inside(n) else back)
    return soft(head, (0, 0, 0), (.66, .62, .8), col, shape, det=det, w=w)

def front(n, cx, cz, rx, rz):
    """Inside an oval on the front of the head, as seen by the camera (n: a direction from the head's middle)."""
    return n.y < -.2 and ((n.x - cx) / rx) ** 2 + ((n.z - cz) / rz) ** 2 < 1

def sloth(head):
    """Sloth Face, in the look of our own critter sloths (Mosslow, Moplet): a smooth light-brown hood round a cream
    face, soft rounded brown patches round the eyes, a small brown nose, a little smile and pink cheeks."""
    FUR = lambda p: mix("#a37650", "#7e5634", step(.3, -.7, p.z) * .6)
    soft(head, (0, .06, .08), (.78, .72, .9), FUR, lambda n, p: Vector(p) * (.8 if front(n, 0, -.06, .68, .74) else 1.0), det=7, w=.016)
    shell(head, lambda n: front(n, 0, -.06, .74, .8), out=1.014, col="#f6e3c4", w=.0, det=7)
    for s in (-1, 1):  # rounded eye patches, a little lower on the outside, like the critters'
        b = bone("patch", head, (s * .25, -.6, .02)); b.rotation_euler = (0, s * .35, 0)
        soft(b, (0, 0, 0), (.15, .04, .12), "#7a5236", det=5, w=0)
        feye(head, (s * .24, -.66, .05), .095)
        soft(head, (s * .38, -.56, -.2), (.1, .03, .065), "#ff9f95", det=3, w=0)   # cheeks (opaque, show on every skin)
    soft(head, (0, -.69, -.12), (.07, .045, .05), lambda p: mix("#4a2a1a", "#2a160c", step(-.1, -.16, p.z)), det=4, w=.01)
    for s in (-1, 1):  # small leaf ears like Mosslow's
        e = bone("ear", head, (s * .42, .0, .62))
        leaf(e, (0, 0, 0), (-.05, s * .5, 0), (.1, .045, .34), lambda p: mix("#8b6240", "#7cc152", step(.14, .26, p.z)), .85, w=.014)

def bunny(head):
    """Bunny, after a real rabbit: long ears with pink insides and dark-edged tips, a split lip under a small
    pink nose, puffy whisker pads, long whiskers, two front teeth."""
    for s in (-1, 1):
        e = bone("ear", head, (s * .2, .05, .72)); e.rotation_euler = (-.08, s * .2, 0)
        soft(e, (0, 0, .45), (.14, .06, .48), lambda p: mix("#f6f2ec", "#cfc6ba", step(.0, .95, p.z) * .5), lambda n, p: Vector((p.x * (1 - .35 * max(0, n.z)), p.y, p.z)), det=5)
        soft(e, (0, -.05, .43), (.075, .02, .36), lambda p: mix("#f5a9bd", "#e88aa4", step(.2, .7, p.z)), det=4, w=0)
    for s in (-1, 1):
        soft(head, (s * .075, -.68, -.2), (.09, .05, .075), lambda p: mix("#ffffff", "#e9e4dc", step(-.17, -.27, p.z)), det=4, w=.008)
        for dz in (-.15, -.2, -.25):
            line(head, [(s * .14, -.69, -.19), (s * .38, -.66, dz + .02), (s * .62, -.55, dz - .03)], .007, LINE)
    soft(head, (0, -.72, -.1), (.055, .035, .04), lambda p: mix("#f48aa6", "#d8607e", step(-.08, -.14, p.z)), lambda n, p: Vector((p.x * (1 - .45 * max(0, -n.z)), p.y, p.z)), det=4, w=.008)
    line(head, [(0, -.735, -.14), (0, -.74, -.2)], .008, "#8a4a5a")
    for s in (-1, 1):
        soft(head, (s * .028, -.72, -.33), (.026, .02, .045), "#fffdf6", squarish(4), det=3, w=.006)

def bear(head):
    """Bear Cub, after a real brown bear cub: small round ears set wide with darker insides, a tan muzzle that
    sticks out, a big black nose, fluffy brown cheeks."""
    FUR = lambda p: mix("#8c5a36", "#5a3820", step(.5, .3, p.z))
    for s in (-1, 1):
        soft(head, (s * .5, .1, .66), (.17, .1, .16), FUR, det=4)
        soft(head, (s * .5, .0, .64), (.09, .04, .085), "#4a2c18", det=3, w=0)
    hood = soft(head, (0, .04, .06), (.74, .7, .88), FUR, lambda n, p: Vector(p) * (.8 if front(n, 0, -.05, .7, .78) else 1.0), det=6)
    fur(hood, int(os.environ.get("FUR", "7000")), .12, lambda p: mix("#9a6a42", "#4a2e1a", step(.3, -.6, p.z)), lay=.6, thick=.012, seed=5, curl=.3)
    soft(head, (0, -.66, -.2), (.22, .12, .15), lambda p: mix("#e0b88c", "#b88a60", step(-.2, -.35, p.z)), det=5, w=.012)
    soft(head, (0, -.79, -.13), (.1, .055, .065), lambda p: mix("#2a2a30", "#0c0c10", step(-.1, -.18, p.z)), lambda n, p: Vector((p.x * (1 - .35 * max(0, -n.z)), p.y, p.z)), det=4, w=.01)
    soft(head, (-.03, -.84, -.1), (.025, .008, .012), "#ffffff", det=2, w=0)
    line(head, [(0, -.79, -.2), (0, -.78, -.27)], .009, "#2a1a14")
    line(head, [(-.1, -.75, -.3), (0, -.78, -.27), (.1, -.75, -.3)], .012, "#2a1a14")

def fox(head):
    """Fox, after a real red fox: tall pointed ears, black on the back and tips, white tufts inside; orange
    cheeks fanning out to white ruffs, a white muzzle and chin, a black nose."""
    ORANGE = lambda p: mix("#e8742c", "#b8501c", step(.3, -.4, p.z))
    for s in (-1, 1):
        e = bone("ear", head, (s * .4, .04, .62)); e.rotation_euler = (0, s * .42, 0)
        soft(e, (0, .01, .22), (.2, .07, .28), lambda p: mix("#e8742c", "#2a1a1a", step(.3, .42, p.z)), lambda n, p: Vector((p.x * (1 - .92 * max(0, n.z)), p.y, p.z)), det=5)
        soft(e, (0, -.05, .17), (.12, .02, .17), lambda p: mix("#fbf6ee", "#e6dccd", step(.05, .25, p.z)), lambda n, p: Vector((p.x * (1 - .9 * max(0, n.z)), p.y, p.z)), det=4, w=0)
    shell(head, lambda n: front(n, 0, .05, .85, .55) and not front(n, 0, -.3, .3, .3), out=1.012, col=ORANGE)
    shell(head, lambda n: front(n, 0, -.36, .34, .34), out=1.016, col=lambda p: mix("#ffffff", "#e8e0d4", step(-.3, -.6, p.z)))
    for s in (-1, 1):
        feye(head, (s * .24, -.6, .05), .085, iris="#c8781e")
    soft(head, (0, -.72, -.11), (.07, .045, .05), lambda p: mix("#2a2228", "#0a0608", step(-.1, -.16, p.z)), lambda n, p: Vector((p.x * (1 - .4 * max(0, -n.z)), p.y, p.z)), det=4, w=.01)
    for s in (-1, 1):
        for dz in (-.12, -.18):
            line(head, [(s * .1, -.71, -.16), (s * .34, -.66, dz), (s * .56, -.55, dz - .04)], .006, "#2a1a1a")

def flowers(head):
    """Marigold Crown: a ring of marigolds and leaves on the hair."""
    rnd = random.Random(3)
    n = 9
    for i in range(n):
        a = -1.25 + i / (n - 1) * 2.5
        at = (math.sin(a) * .64, -math.cos(a) * .42 + .05, .62 + math.cos(a) * .06)
        f = bone("f", head, at); f.rotation_euler = (1.25 * math.cos(a) , 0, a * .9)
        k = .14 if i % 2 == 0 else .11
        col = ("#ffb11f", "#e06a12") if i % 2 == 0 else ("#ffd23a", "#f08a1a")
        for j in range(12):
            leaf(f, (0, 0, 0), (math.pi / 2 - .25, 0, j / 12 * math.tau), (k * .42, .02, k), lambda p, c=col: mix(c[0], c[1], .3), tip=.3, w=.008, det=3)
        soft(f, (0, -.03, 0), (k * .38, k * .3, k * .38), "#c2470a", det=3, w=.008)
        if i < n - 1:
            b = a + 1.25 / (n - 1)
            leaf(head, (math.sin(b) * .66, -math.cos(b) * .42 + .1, .62), (.4, 0, b + 1.2 + rnd.uniform(-.3, .3)), (.05, .015, .16), lambda p: mix("#6fbf5a", "#2f7a3a", .4), w=.008, det=3)

def glasses(head):
    """Round Specs: big round frames in sunflower yellow."""
    for s in (-1, 1):
        ring(head, (s * .25, -.72, .06), .16, .16, .022, "#ffc53a", n=48, tilt=0)
    # rings lie flat by default; rebuild them upright
def glasses2(head):
    g = bone("g", head, (0, -.72, .06)); g.rotation_euler = (math.pi / 2, 0, 0)
    for s in (-1, 1):
        ring(g, (s * .26, 0, 0), .17, .17, .024, lambda p: mix("#ffd25a", "#d9921a", step(.05, -.12, p.y)), n=48)
        soft(g, (s * .26, 0, .0), (.16, .16, .005), "#cfeaf588", det=4, w=0) if False else None
    limb(g, [(-.1, 0, 0), (0, .04, 0), (.1, 0, 0)], [.02] * 3, "#d9921a", n=12, seg=8)
    for s in (-1, 1):
        limb(head, [(s * .43, -.7, .08), (s * .6, -.45, .1), (s * .65, -.1, .08)], [.018] * 3, "#d9921a", n=12, seg=8)

def hearts(head):
    """Heart Eyes: pink heart frames, little hearts floating up."""
    g = bone("g", head, (0, -.74, .06))
    for s in (-1, 1):
        pts = [(math.sin(t) ** 3 * .17, (13 * math.cos(t) - 5 * math.cos(2 * t) - 2 * math.cos(3 * t) - math.cos(4 * t)) / 16 * .17) for t in [i / 40 * math.tau for i in range(40)]]
        outline_shape(g, (s * .26, 0, 0), pts, .05, lambda p: mix("#ff6f9c", "#d23a6c", step(.05, -.15, p.z)), w=.012)
    limb(g, [(-.1, 0, .03), (0, -.01, .05), (.1, 0, .03)], [.02] * 3, "#d23a6c", n=12, seg=8)
    for s in (-1, 1):
        soft(head, (s * .37, -.5, -.18), (.12, .03, .07), "#ff8fae", det=3, w=0)

def mushroom(head):
    """Toadstool Hat: a red cap with cream spots."""
    h = bone("h", head, (0, .04, .6)); h.rotation_euler = (0, .1, 0)
    RX, RY, RZ = .86, .8, .5
    soft(h, (0, 0, 0), (RX, RY, RZ), lambda p: mix("#e8453a", "#a8201e", step(.2, -.1, p.z)), lambda n, p: Vector((p.x, p.y, p.z if n.z > 0 else p.z * .12)), det=6)
    soft(h, (0, 0, -.04), (RX * .96, RY * .96, .05), "#f3e3c4", det=5, w=.01)   # the gills' rim
    for x, z in ((-.45, .3), (.05, .42), (.5, .24), (-.12, .2), (.3, .38), (-.65, .12), (.72, .1)):
        k = max(.0, 1 - (x / RX) ** 2 - (z / RZ) ** 2)
        y = -RY * math.sqrt(k)
        soft(h, (x, y + .02, z), (.1, .03, .08), "#fff4dc", det=3, w=.008)

def mask(head):
    """Leaf Mask: a green masquerade mask with leaf tips and veins."""
    m = bone("m", head, (0, -.64, .07)); m.rotation_euler = (math.pi / 2, 0, 0)
    pts = []
    for i in range(48):
        t = i / 48 * math.tau
        x = math.cos(t) * .5; z = math.sin(t) * .17 * (1 + .5 * math.cos(t) ** 2)
        z -= .06 * (1 - abs(math.cos(t))) * (1 if math.sin(t) > 0 else -1) * -1   # dip over the nose
        pts.append((x, z))
    outline_shape(head, (0, -.66, .07), pts, .05, lambda p: mix("#6cc25a", "#2f7a3a", step(.15, -.05, p.z)), w=.012)
    for s in (-1, 1):
        soft(head, (s * .24, -.7, .07), (.1, .02, .07), "#1d2a20", det=4, w=0)   # eye holes
        feye(head, (s * .24, -.72, .07), .07)
        for k, (dx, dz, r) in enumerate(((.5, .12, .55), (.56, .02, .2), (.48, -.1, -.3))):
            leaf(head, (s * dx, -.66, .07 + dz), (math.pi / 2 - .3, 0, 0) if False else (0, s * (1.0 + r), 0), (.06, .015, .2), lambda p, k=k: mix("#8fd870" if k % 2 else "#4caa50", "#2a6a34", .3), w=.01, det=3)

def sparkle(head):
    """Sparkle Glow: stars and glints around the face, extra rosy cheeks."""
    rnd = random.Random(11)
    tw = globals().get("T_NOW")
    def star(at, k, c):
        if tw is not None:
            k *= .6 + .4 * abs(math.sin(math.tau * .9 * tw + at[0] * 5 + at[2] * 3))
        pts = []
        for i in range(10):
            r = k if i % 2 == 0 else k * .42; t = i / 10 * math.tau
            pts.append((math.sin(t) * r, math.cos(t) * r))
        outline_shape(head, at, pts, .03, c, w=.01)
    for at, k, c in (((-.85, -.75, .55), .13, "#ffd84a"), ((.9, -.75, .3), .1, "#fff1a0"), ((.62, -.75, .95), .08, "#ffd84a"),
                     ((-.6, -.75, 1.0), .07, "#fff1a0"), ((-.95, -.75, -.25), .08, "#ffe680"), ((.95, -.75, -.4), .06, "#ffd84a")):
        star(at, k, c)
    for s in (-1, 1):
        soft(head, (s * .37, -.53, -.18), (.13, .03, .08), "#ff8f9a", det=3, w=0)
        star((s * .42, -.6, -.1), .035, "#ffffff")

FILTERS = dict(plain=lambda h: None, sloth=sloth, bunny=bunny, bear=bear, fox=fox, flowers=flowers, glasses=glasses2,
               hearts=hearts, mushroom=mushroom, mask=mask, sparkle=sparkle)
TURN = {"turned": (.42, .2)}
for name in (WANT or FILTERS):
    base = name.split(":")[0]; pose = name.split(":")[1] if ":" in name else ""
    s, body, head = scene(*(TURN.get(pose, (0, 0))))
    HOOD.clear()
    if base in ("sloth", "bear"): HOOD.add(1)
    if ASSETS and base == "plain":
        continue
    if base in ("sloth", "fox") and ASSETS:
        globals()["face"] = lambda h: None   # holes are cut for the streamer's own eyes and mouth
        soft_face = face
        person(body, head); globals()["face"] = soft_face
    elif base in ("sloth", "fox"):
        # these draw their own eyes
        soft_face = face
        globals()["face"] = lambda h: [line(h, [(x * .13, -.6, .27), (x * .24, -.62, .3), (x * .35, -.59, .26)], .018, "#3a2418") for x in (-1, 1)] + [line(h, [(-.14, -.6, -.34), (0, -.64, -.4), (.14, -.6, -.34)], .02, "#7a3030")]
        person(body, head); globals()["face"] = soft_face
    else:
        person(body, head)
    before = {o.name for o in bpy.context.scene.objects}
    FILTERS[base](head)
    if ASSETS:
        for o in bpy.context.scene.objects:
            if o.name in before:
                o.is_holdout = True
        px = 1024; s.render.resolution_x = s.render.resolution_y = px
        k = px / s.camera.data.ortho_scale
        at = lambda v: [px / 2 + v.x * k, px / 2 - (v.z + .15) * k]   # the camera looks straight along +y
        stem = base + ("" if TONE == "light" else "@" + TONE)
        info = {"eyes": [px / 2, px / 2 - (.06 + .15) * k], "gap": .48 * k, "mouth": [px / 2, px / 2 - (-.37 + .15) * k],
                "size": px}
        ears = [o for o in head.children if o.name.startswith("ear")]
        if base in ("sloth", "fox"):
            info["holes"] = True
        if ears:  # each ear its own picture, turned about where it grows from (so it can bounce)
            bpy.context.view_layer.update()
            info["ears"] = []
            mine = {e: set([e] + list(e.children_recursive)) for e in ears}
            parts = [o for o in bpy.context.scene.objects if o.name not in before]
            for i, e in enumerate(sorted(ears, key=lambda e: e.matrix_world.translation.x)):
                for o in parts:
                    o.hide_render = o not in mine[e]
                # whole and close up: the ear's own frame, tip and all, with nothing of the head cut out of it
                spots = [o.matrix_world @ Vector(c) for o in mine[e] if o.type == "MESH" for c in o.bound_box]
                x, z = ((min(v[k] for v in spots) + max(v[k] for v in spots)) / 2 for k in (0, 2))
                wide, cam = s.camera.data.ortho_scale, s.camera
                was = cam.matrix_world.copy()
                size = 1.15 * max(max(v[k] for v in spots) - min(v[k] for v in spots) for k in (0, 2))
                cam.location, cam.rotation_euler, cam.data.ortho_scale = (x, -10, z), (math.pi / 2, 0, 0), size
                held = [o for o in bpy.context.scene.objects if o.is_holdout]
                for o in held:
                    o.hide_render = True
                shoot(os.path.join(OUT, f"{stem}-ear{i}.png"))
                for o in held:
                    o.hide_render = False
                cam.matrix_world, cam.data.ortho_scale = was, wide
                g = e.matrix_world.translation
                info["ears"].append({"pivot": [px / 2 + (g.x - x) * px / size, px / 2 - (g.z - z) * px / size],
                                     "side": -1 if i == 0 else 1})
            for o in parts:
                o.hide_render = any(o in m for m in mine.values())
        json.dump(info, open(os.path.join(OUT, stem + ".json"), "w"))
        shoot(os.path.join(OUT, stem + ".png"))
        continue
    shoot(os.path.join(OUT, name.replace(":", "-") + ("" if TONE == "light" else "@" + TONE) + ".png"))
