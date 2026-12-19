"""Build the SlothBloom 24/7 garden (garden.json) from SprigCast's own models.

Usage: SprigCast --python -I build_garden.py <out garden.json> <assets folder as the Mac/PC will see it> <music folder>
       [<track> ...]   tracks: file names inside the music folder (none: the playlist is filled in later)
"""
import sys
from importlib import resources
from pathlib import PurePath

from sprigcast.core.scene import SceneCollection, SceneItem, SourceConfig
import importlib
from sprigcast.core.source import source_class
for _k in ("audio_visualizer", "ticker", "local_time", "emote_wall", "chat_walkers", "slide_show"):
    importlib.import_module(f"sprigcast.store.{_k}")

out, assets, music = sys.argv[1], sys.argv[2], sys.argv[3]
tracks = sys.argv[4:]
sep = "\\" if ":" in assets[:3] else "/"
join = lambda *p: sep.join(s.rstrip("/\\") for s in p)

c = SceneCollection.from_json(resources.files("sprigcast.data").joinpath("default_scenes.json").read_text("utf-8"))
c.wrap_blooms()
# A clean garden: no example blooms, no mic or desktop sound (a 24/7 stream must never pick up the room).
c.scenes = []
c.sources = []
c.active_scenes = {}
land = next(x for x in c.canvases if x.width > x.height)
land.width, land.height, land.fps = 1280, 720, 30  # light enough to run all day on the 2018 MacBook
for x in c.canvases:
    if x is not land:
        x.enabled = False


def source(kind, name, **settings):
    cls = source_class(kind)
    config = SourceConfig(id=c.new_source_id(kind), kind=kind, name=name,
                          settings={**(getattr(cls, "defaults", None) or {}), **settings})
    c.sources.append(config)
    return config, cls


bloom = c.new_bloom("Lofi Garden", [land.id])
sprig = c.give_sprig(bloom)

bg, _ = source("image", "Garden background", path=join(assets, "background.png"))
sprig.items.append(SceneItem(source=bg.id, x=0, y=0, scale=1.0))
slides, _ = source("slideshow", "SprigCast slides", folder=join(assets, "slides"), seconds=12.0, shuffle=False,
                   loop=True, width=560, height=340)
sprig.items.append(SceneItem(source=slides.id, x=690, y=150, scale=1.0))

if tracks:
    files = [join(music, t) for t in tracks]
    source("media", "Lofi playlist", path=files[0], playlist=files, shuffle=True, loop_list=True, loop=False,
           plays="open", music_mode=True, volume_db=-6.0)

ticker_words = "\n".join([
    "Welcome to the SlothBloom Lofi Garden: chill beats around the clock",
    "Chat to walk: !jump  !wave  !dance  !sleep  !walker",
    "Points games: !points  !slots  !roulette  !coinflip  !duel @name  !pot",
    "This stream is made with SprigCast, free for Windows, Mac and Linux: sprigcast.slothbloom.com",
    "Music made for SlothBloom",
])
plugins = [
    ("audio_visualizer", "Visualizer", {"style": "bars", "bars": 40, "mirror": True}),
    ("ticker", "Commands ticker", {"messages": ticker_words, "label": "Garden"}),
    ("local_time", "Garden clock", {"show_date": True}),
    ("emote_wall", "Emote wall", {}),
    ("chat_walkers", "Chat Walkers", {"duels": True}),
]
for kind, name, settings in plugins:
    config, cls = source(kind, name, **settings)
    part = c.own_sprig(bloom, config.id, tuple(cls.own_sprig), config.name, getattr(cls, "own_sprig_corner", None),
                       getattr(cls, "own_sprig_height", None), getattr(cls, "own_sprig_band", None))
    part.folder = c.plugins_folder().id
    placed = next(i for i in bloom.items if c.source(i.source).settings.get("scene") == part.id)
    if kind == "audio_visualizer":  # under the slides, clear of the sloth
        placed.x, placed.y, placed.scale = 690.0, 495.0, 0.85
    if kind == "chat_walkers":  # walk on the hill, just above the ticker
        placed.y = -38.0

c.active_scenes[land.id] = bloom.id
c.save(PurePath(out))
print("garden:", out, "sources:", [s.name for s in c.sources])
