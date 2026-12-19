"""Tidy the SprigCast 24/7 Showcase layout in an existing garden: moves and sizes leaves only, nothing removed.

Usage (SprigCast closed):  python3 layout_247.py <garden.json> <24/7 folder> [--apply]
  <24/7 folder>: the folder holding background-1080.png and slides-1080/ (the Mac: ~/SprigCast-247/SlothBloom 24-7)
Without --apply it prints what it would change. With it, the garden is backed up next to itself first.

Layout (1920x1080 canvas, 72 px margins): brand top left (in the background), live timer + clock top right at the
same height, feature slides on the right, Socials and the follower goal in one row under the slides, the music
visualizer under the brand, the sloth on the hill (background), a wandering critter between them, alerts over the
slides, Chat Walkers on the hill and the ticker along the bottom.
"""
import json
import shutil
import sys
import time
from pathlib import Path

garden_path, folder = Path(sys.argv[1]), sys.argv[2].rstrip("/")
apply = "--apply" in sys.argv
g = json.loads(garden_path.read_text("utf-8"))
sources = {s["id"]: s for s in g["sources"]}
scenes = {s["id"]: s for s in g["scenes"]}
changes = []


def by_kind(kind):
    return [s for s in g["sources"] if s["kind"] == kind]


def showcase():
    bloom = next(s for s in g["scenes"] if s["kind"] == "show" and s["name"] == "SprigCast Showcase"
                 and s["canvas"] == "horizontal")
    sprig_src = next(sources[i["source"]] for i in bloom["items"] if sources[i["source"]]["kind"] == "scene"
                     and sources[i["source"]]["name"] == "SprigCast Showcase")
    return bloom, scenes[sprig_src["settings"]["scene"]]


bloom, sprig = showcase()


def place(item, label, **values):
    before = {k: item.get(k) for k in values}
    item.update(values)
    if before != values:
        changes.append(f"{label}: {before} -> {values}")


def leaf(kind):
    """The item of the first leaf of this kind in the Showcase sprig."""
    for item in sprig["items"]:
        if sources.get(item["source"], {}).get("kind") == kind:
            return item
    return None


def plugin_placement(kind):
    """The placement, in the Showcase bloom, of the plugin sprig that holds this kind."""
    for item in bloom["items"]:
        src = sources.get(item["source"], {})
        part = scenes.get(src.get("settings", {}).get("scene", ""))
        if src.get("kind") == "scene" and part and any(sources.get(i["source"], {}).get("kind") == kind
                                                       for i in part["items"]):
            return item
    return None


def setting(source, key, value):
    if source["settings"].get(key) != value:
        changes.append(f"{source['name']} {key}: {source['settings'].get(key)!r} -> {value!r}")
        source["settings"][key] = value


# pictures drawn for 1920x1080 (sharp at scale 1: no more 1280 art blown up 1.5x)
for bg in by_kind("image"):
    if bg["name"] == "Garden background":
        setting(bg, "path", f"{folder}/background-1080.png")
        for part in g["scenes"]:
            for item in part["items"]:
                if item["source"] == bg["id"]:
                    place(item, f"background in {part['name']}", x=0.0, y=0.0, scale=1.0)
for show in by_kind("slideshow"):
    old_w = float(show["settings"].get("width") or 620)
    setting(show, "folder", f"{folder}/slides-1080")
    setting(show, "width", 930)
    setting(show, "height", 570)
    for part in g["scenes"]:
        for item in part["items"]:
            if item["source"] == show["id"]:
                if part["id"] == sprig["id"]:
                    place(item, "slides", x=918.0, y=214.0, scale=1.0)
                else:  # another bloom's own layout (SprigCast Tour): same size on screen as before
                    place(item, f"slides in {part['name']}", scale=round(item["scale"] * old_w / 930, 4))

M, RIGHT = 72, 1848
items = {
    "stream_timer": dict(x=1437.0, y=64.0, scale=0.5),  # 142x110: left of the clock, 24 px gap
    "socials": dict(x=918.0, y=806.0, scale=0.40),  # under the slides, left
    "goal_tracker": dict(x=1450.0, y=806.0, scale=0.71),  # under the slides, right edge 1848
    "critter_catch": dict(x=560.0, y=596.0, scale=0.34),  # between the sloth and the slides, above the hill
    "alerts": dict(x=1113.0, y=232.0, scale=0.6),  # over the top of the slide card, centred on it
}
for kind, values in items.items():
    item = leaf(kind)
    if item is not None:
        place(item, kind, **values)
plugins = {
    "local_time": dict(x=1603.0, y=64.0, scale=0.705),  # top right, 110 tall like the timer, right edge 1848
    "audio_visualizer": dict(x=float(M), y=262.0, scale=0.75),  # under the brand, left
}
for kind, values in plugins.items():
    item = plugin_placement(kind)
    if item is not None:
        place(item, kind, **values)

for soc in by_kind("socials"):  # each line once, with a word to say what to do (the logo already names it)
    setting(soc, "socials", "\n".join([
        "YouTube: @slothbloom: Subscribe",
        "X: @slothbloomhq: Follow on X",
        "TikTok: @slothbloom: Follow",
        "Instagram: @slothbloom: Follow",
        "Discord: discord.gg/56RQ4XqmYh: Join our Discord",  # Socials has no Discord logo yet: the words say it
    ]))

# Lighter for the 2018 MacBook: the canvas draws at the 30 fps it sends (not 60), and the unused vertical canvas
# (no place sends it while Enhanced is held) stops drawing. Turn vertical back on with the Enhanced plan.
for canvas in g["canvases"]:
    if canvas["id"] == "horizontal" and canvas.get("fps") != 30:
        changes.append(f"horizontal canvas fps: {canvas.get('fps')} -> 30")
        canvas["fps"] = 30
    if canvas["id"] == "vertical" and canvas.get("enabled") and not any(
            o.get("canvas") == "vertical" or o.get("enhanced_vertical") for o in g.get("outputs", [])):
        changes.append("vertical canvas: on -> off (nothing sends it)")
        canvas["enabled"] = False

print("\n".join(changes) or "nothing to change")
if apply and changes:
    backup = garden_path.with_name(f"{garden_path.stem}.before-layout-{time.strftime('%Y%m%d-%H%M%S')}.json")
    shutil.copy2(garden_path, backup)
    garden_path.write_text(json.dumps(g, ensure_ascii=False), "utf-8")
    print("backup:", backup, "\nwritten:", garden_path)
