"""The fields behind a critter battle, built in Blender: 4 seasons x dawn, day, dusk and night (user 2026-12-26: "is it
possible to add life to these or 3D render it while still keeping it lightweight?").

    python battle_scenes.py <Poly Haven folder> <out dir> [season-time ...]        (a Python with Blender's bpy and numpy)

It borrows Pond Cast's scene kit (tools/fish_art/pond_scenes.py: its ground, Poly Haven trees, grass, flowers, ferns and
sky) and swaps the pond for a meadow with a worn patch where each critter stands, seen from the battle overlay's camera.
The two patches land where src/sprigcast/critter_backdrop.py puts the critters (STANDS across, GROUND down), so they
stand on them. Falling snow, petals, leaves, fireflies and stars are not rendered: the app draws them moving on top.
Poly Haven's models, ground pictures and skies are CC0 (listed in tools/fish_art/SOURCES.md and this folder's
BATTLE-SOURCES.md). DRAFT=1 is quick.
"""

from __future__ import annotations

import math
import os
import random
import sys
from pathlib import Path

HAVEN, OUT, WANT = Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3:]
KIT = Path(__file__).resolve().parents[1] / "fish_art" / "pond_scenes.py"
source = KIT.read_text("utf-8")
kit: dict = {"__name__": "pond_scenes", "__file__": str(KIT)}
sys.argv = [str(KIT), str(HAVEN), str(OUT)]
exec(compile(source[:source.index("\nfor spot in SPOTS:")], str(KIT), "exec"), kit)  # everything but its own run
bpy, np, Vector, Image = kit["bpy"], kit["np"], kit["Vector"], kit["Image"]

DRAFT = bool(os.environ.get("DRAFT"))
WIDE, HIGH, SAMPLES = (768, 360, 16) if DRAFT else (1152, 540, 32)
SEASONS, TIMES = ("winter", "spring", "summer", "fall"), ("dawn", "day", "dusk", "night")
STANDS, GROUND = (0.276, 0.724), 0.75  # from critter_backdrop.py
EYE, LOOK_AT, FOV = (0.0, 6.4, -34.0), (0.0, 4.6, 12.0), 30.0  # game units: x across, y up, z away
FLAT = 2.0  # the meadow's height near the critters (Pond Cast's ground paints grass above about 1.6)
kit.update(EYE=EYE, LOOK_AT=LOOK_AT, FOV=FOV, BLUR=0.0, WIDE=WIDE, HIGH=HIGH, SAMPLES=SAMPLES)


def on_ground(share_x, share_y, height=FLAT):
    """The game point on the meadow seen at this share of the picture across and down."""
    eye, at = np.array(EYE), np.array(LOOK_AT)
    ahead = (at - eye) / np.linalg.norm(at - eye)
    right = np.array([1.0, 0.0, 0.0])
    up = np.cross(ahead, right)  # game axes: x right, y up, z away
    up = up if up[1] > 0 else -up
    half = math.tan(math.radians(FOV) / 2)
    ray = ahead + right * (2 * share_x - 1) * half * WIDE / HIGH - up * (2 * share_y - 1) * half
    k = (height - eye[1]) / ray[1]
    return eye + ray * k


SPOTS = [on_ground(x, GROUND) for x in STANDS]


def worn(x, z):
    """1 on the bare patch under a critter, 0 well away from it."""
    near = np.zeros_like(np.asarray(x, dtype=float))
    for s in SPOTS:
        near = np.maximum(near, np.exp(-(((np.asarray(x) - s[0]) / 8.5) ** 2 + ((np.asarray(z) - s[2]) / 4.6) ** 2) ** 2))
    return near


def field(x, z):
    """Flat round the critters, a gentle rise behind them, hills far off."""
    x, z = np.asarray(x, dtype=float), np.asarray(z, dtype=float)
    back = np.clip((z - 30) / 90, 0, 1)
    hills = (np.sin(x * 0.045 + 0.8) * 0.5 + 0.5) * 5 * back ** 1.4 + np.sin(x * 0.11) * np.cos(z * 0.07) * 1.2 * back
    sides = np.clip((np.abs(x) - 40) / 50, 0, 1) ** 2 * 5
    return FLAT + 0.35 * np.sin(x * 0.13) * np.cos(z * 0.17) + hills + sides - 1.0 * worn(x, z)


def shore(x, z):
    """Pond Cast's "how far from the water": here, how far from a critter's patch (grass stays off it)."""
    return 2.0 - 1.6 * worn(x, z)


kit.update(bank=field, shore=shore, path=lambda x, z: 0 * np.asarray(x, dtype=float))


def rocks(season, level, rng):
    mossy = list(kit["haven"]("rock_moss_set_01").values())
    bare = [*kit["haven"]("namaqualand_boulder_05").values(), *kit["haven"]("namaqualand_boulder_02").values()]
    if season == "winter":
        for m in {m for d in (*mossy, *bare) for m in d.materials}:
            kit["dress"](m, season, snow=0.22)
    for x, z, size in ((-44, -6, 2.4), (-38, 16, 1.6), (41, 4, 2.2), (47, 22, 1.5), (-12, 34, 1.4), (18, 38, 1.8), (-6, -24, 0.9), (30, -20, 1.1)):
        data = rng.choice(mossy + bare[:1])
        wide = max(v.co.x for v in data.vertices) - min(v.co.x for v in data.vertices)
        kit["put"](data, (x, z, level(x, z) - size * 0.14), (0, 0, rng.uniform(0, math.tau)), size * 2.3 / wide)
    for s in SPOTS:  # pebbles round each patch
        for _ in range(16):
            a, r = rng.uniform(0, math.tau), rng.uniform(0.9, 1.3)
            x, z = s[0] + 7.2 * r * math.cos(a), s[2] + 3.9 * r * math.sin(a)
            kit["put"](rng.choice(mossy), (x, z, level(x, z) - 0.05), (rng.uniform(-0.3, 0.3), 0, rng.uniform(0, math.tau)), rng.uniform(0.012, 0.035))


def sky(season, part):
    """Pond Cast's sky and sun, with a dawn (sun low on the left, pink) and a dusk (low on the right, orange)."""
    s = bpy.context.scene
    world = bpy.data.worlds.new("sky")
    s.world = world
    world.use_nodes = True
    nodes, links = world.node_tree.nodes, world.node_tree.links
    low = part in ("dawn", "dusk")
    name = "qwantani_sunset" if low else "kloofendal_overcast" if season == "winter" else "kloofendal_48d_partly_cloudy"
    picture = nodes.new("ShaderNodeTexEnvironment")
    picture.image = bpy.data.images.load(str(HAVEN / f"{name}_puresky.hdr"), check_existing=True)
    turn = nodes.new("ShaderNodeMapping")
    turn.inputs["Rotation"].default_value = (0, 0, math.radians({"dawn": 150, "dusk": 40}.get(part, 60)))
    where = nodes.new("ShaderNodeTexCoord")
    links.new(where.outputs["Generated"], turn.inputs[0])
    links.new(turn.outputs[0], picture.inputs[0])
    tint = nodes.new("ShaderNodeMixRGB")
    tint.blend_type, tint.inputs[0].default_value = "MULTIPLY", 1
    links.new(picture.outputs[0], tint.inputs[1])
    links.new(tint.outputs[0], nodes["Background"].inputs[0])
    tint.inputs[2].default_value = {"dawn": (0.96, 0.86, 0.92, 1), "day": (1, 1, 1, 1), "dusk": (1, 0.82, 0.66, 1),
                                    "night": (0.2, 0.32, 0.8, 1)}[part]
    if season == "winter" and low:
        tint.inputs[2].default_value = (0.9, 0.86, 0.96, 1)
    nodes["Background"].inputs[1].default_value = {"dawn": 1.3, "day": 0.75, "dusk": 1.5, "night": 0.4}[part]
    sun = bpy.data.lights.new("sun", "SUN")
    sun.energy, sun.color, sun.angle, way = {
        "dawn": (3.2, (1.0, 0.72, 0.62), 0.03, (0.75, 0.45, -0.42)),
        "day": (1.7 if season == "winter" else 3.6, (1.0, 0.95, 0.86) if season != "fall" else (1.0, 0.88, 0.70), 0.03, (0.4, 0.45, -0.8)),
        "dusk": (4.2, (1.0, 0.58, 0.30), 0.03, (-0.78, 0.35, -0.4)),
        "night": (1.5, (0.55, 0.70, 1.0), 0.03, (-0.45, 0.3, -0.8)),
    }[part]
    o = bpy.data.objects.new("sun", sun)
    o.rotation_euler = Vector(way).to_track_quat("-Z", "Y").to_euler()
    s.collection.objects.link(o)
    return [o]


def finish(path, season, part):
    """The far haze, as Pond Cast does, then the picture the app ships (webp is made by the packer)."""
    image = Image.open(path).convert("RGB")
    haze = Image.new("L", (1, HIGH))
    for y in range(HIGH):
        haze.putpixel((0, y), int(max(0, 1 - y / (HIGH * 0.42)) ** 1.6 * (40 if part == "night" else 60)))
    air = {"dawn": (236, 206, 214), "day": (226, 234, 242) if season == "winter" else (214, 232, 238),
           "dusk": (250, 186, 130), "night": (18, 26, 54)}[part]
    Image.composite(Image.new("RGB", image.size, air), image, haze.resize(image.size)).save(path)


def look(season):
    kit["begin"]()
    rng = random.Random(f"battle-{season}")
    level = kit["ground"]("garden", season)
    rocks(season, level, rng)
    before = set(bpy.data.objects)
    kit["woods"]("garden", season, level, rng)
    for o in [o for o in bpy.data.objects if o not in before]:  # an open meadow: trees only far off and at the sides
        x, z = o.location.x, o.location.y
        if (z < 48 and abs(x) < 50) or (abs(x) < 50 and rng.random() < 0.55):
            bpy.data.objects.remove(o)
    kit["meadow"]("garden", season, level, rng)
    for part in TIMES:
        if WANT and f"{season}-{part}" not in WANT:
            continue
        made = sky(season, part)
        path = OUT / f"{season}-{part}.png"
        bpy.context.scene.render.filepath = str(path)
        bpy.ops.render.render(write_still=True)
        finish(path, season, part)
        for o in made:
            bpy.data.objects.remove(o)
        print("made", path.stem, flush=True)


OUT.mkdir(parents=True, exist_ok=True)
for season in SEASONS:
    if not WANT or any(w.startswith(season) for w in WANT):
        look(season)
