"""Critter Faces' Sparkle Glow, modelled round a cartoon head. What else is worn is photographed: face_worn.py.

    TONE=light|medium|deep python face_filters.py <out dir> [filter[:turned] ...]     sample pictures
    ASSETS=1 python face_filters.py <out dir> sparkle                                 the plugin's picture

With ASSETS the head is cut out (a holdout): only the filter is left, as it sits round a real face, and
<out>/<filter>.json says where the head's eyes were (their middle and the gap between them, in pixels), which the
plugin lines up with the streamer's eyes. face_pack.py crops and packs it."""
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
    soft(head, (0, .06, .14), (.72, .7, .82), HAIR, hair, det=6)
    fr = bone("fringe", head, (-.08, -.5, .58)); fr.rotation_euler = (0, -.32, 0)   # a side-swept fringe
    soft(fr, (0, 0, 0), (.5, .13, .15), HAIR, lambda n, p: Vector((p.x, p.y, p.z * (1 - .5 * max(0, n.x)))), det=5)
    face(head)

def face(head):
    for s in (-1, 1):
        eye(head, (s * .24, -.55, .06), .095)
        line(head, [(s * .13, -.6, .27), (s * .24, -.62, .3), (s * .35, -.59, .26)], .018, "#3a2418")
        soft(head, (s * .37, -.5, -.18), (.1, .03, .06), T[4], det=3, w=0)      # blush
    soft(head, (0, -.64, -.1), (.06, .05, .06), lambda p: mix(T[0], T[1], .3 + step(-.07, -.15, p.z) * .7), det=3, w=.008)
    line(head, [(-.14, -.6, -.34), (0, -.64, -.4), (.14, -.6, -.34)], .02, "#7a3030")

# ---------------------------------------------------------------- the filters ----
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

# The kinds people put on most (user 2026-12-24: "go through [Streamfog] n Snapchat to see the best ones"), our own
# versions: sunglasses, mustaches, crowns, neon horns, holiday hats, cats and lions.


FILTERS = dict(plain=lambda h: None, sparkle=sparkle)
TURN = {"turned": (.42, .2)}
for name in (WANT or FILTERS):
    base = name.split(":")[0]; pose = name.split(":")[1] if ":" in name else ""
    s, body, head = scene(*(TURN.get(pose, (0, 0))))
    if ASSETS and base == "plain":
        continue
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
        json.dump(info, open(os.path.join(OUT, stem + ".json"), "w"))
        shoot(os.path.join(OUT, stem + ".png"))
        continue
    shoot(os.path.join(OUT, name.replace(":", "-") + ("" if TONE == "light" else "@" + TONE) + ".png"))
