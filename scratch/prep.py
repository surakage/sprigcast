import json, sys
from PySide6.QtWidgets import QApplication
app = QApplication([])
app.setOrganizationName("Slothbloom"); app.setApplicationName("SprigCast")
from PySide6.QtCore import QSettings
from sprigcast.app import getting_started
from sprigcast.app.main import config_dir, load_collection
from sprigcast.core.gardens import Shelf, blank_garden
from sprigcast.core.scene import SourceConfig
from sprigcast.core.source import source_class, known_kinds
from sprigcast import plugin_store
import sprigcast.plugins as plugins
PRICE, OWN = "price" in sys.argv[1:], "own" in sys.argv[1:]
shelf = Shelf(config_dir())
path = shelf.garden_file(); path.parent.mkdir(parents=True, exist_ok=True)
garden = load_collection(path)
restore = {}
if OWN:  # someone's own PC: a garden of its own, put back afterwards (--own-garden); their settings untouched
    restore = {"garden": shelf.index.garden, "installed": []}
    garden = blank_garden(garden)
else:  # a cloud runner: first-start pop-ups answered, the light-PC sizes testers use
    s = QSettings()
    s.setValue(getting_started.DONE, True)
    for k in ("general/optimized", "tour/offered", "sharing/asked"):
        s.setValue(k, True)
    s.sync()
    for c in garden.canvases:
        c.width, c.height = (1920, 1080) if c.width >= c.height else (1080, 1920); c.fps = 10
folder = config_dir() / "plugins"; folder.mkdir(parents=True, exist_ok=True)
for p in plugin_store.catalog():
    if OWN and plugin_store.installed_version(folder, p.id) is not None:
        continue  # already theirs: left as it is
    plugin_store.install(folder, p)
    if OWN:
        restore["installed"].append(p.id)
report = plugins.load_plugins(folder)
canvas = next(c for c in garden.canvases if c.enabled)
shown = garden.active_scenes.get(canvas.id) or next((b.id for b in garden.scenes_for(canvas.id)), None)
bloom = garden.scene(shown) if shown else garden.new_bloom("Plugins", [canvas.id])
if OWN:
    garden.new_bloom("Quiet", [canvas.id])
added, priced = [], {}
for kind in known_kinds():
    cls = source_class(kind)
    mod = sys.modules.get(getattr(cls, "__module__", ""))
    if not getattr(mod, "PLUGIN", None) or "plugin" not in getattr(cls, "__module__", ""):
        continue
    size = getattr(cls, "own_sprig", None)
    if not size or callable(getattr(cls, "place_new", None)):
        continue
    cfg = SourceConfig(id=garden.new_source_id(kind), kind=kind, name=mod.PLUGIN.get("name", kind),
                       settings=dict(getattr(cls, "defaults", {}) or {}))
    garden.sources.append(cfg)
    part = garden.own_sprig(bloom, cfg.id, tuple(size), cfg.name)
    part.folder = garden.plugins_folder().id
    added.append(kind)
    if PRICE:  # a bloom of its own too, so it can go on air alone
        alone = garden.new_bloom("Price " + kind, [canvas.id])
        garden.own_sprig(alone, cfg.id, tuple(size), cfg.name).folder = garden.plugins_folder().id
        priced[kind] = {"bloom": alone.name, "source": cfg.id, "name": cfg.name}
if PRICE:  # the control: an empty bloom measured the same way, so switching itself isn't billed to a plugin
    priced["(empty bloom)"] = {"bloom": garden.new_bloom("Price (empty bloom)", [canvas.id]).name, "source": "",
                               "name": "(empty bloom)"}
if OWN:
    entry = shelf.add_garden("Soak test (removed afterwards)", garden)
    restore["made"] = entry.id
    shelf.index.garden = entry.id
    shelf.save()
else:
    garden.save(path)
print("SOAK-PREP " + json.dumps({"config": str(config_dir()), "bloom": bloom.name, "plugins": added,
                                  "failed": report.failed, "priced": priced, "restore": restore}))