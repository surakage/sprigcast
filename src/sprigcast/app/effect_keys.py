"""The effects a hotkey can play (Spin, Freeze, the flips, Mosaic, Curtain, Glide…), read from their action ids: which
effect, on which sprig, in which bloom. Settings > Hotkeys lists only those with a key (Petal pc-08 HOTKEYS2-SPEC, user
12-29 "Looks way better"): every camera in every bloom had seven lines of its own on the Plugins tab."""

from __future__ import annotations

from dataclasses import dataclass, field

from sprigcast.core.lang import tr, tt
from sprigcast.plugin_hooks import PREFIX

# what an action id says -> its name and its line icon, in the order the Add pop-up shows them
EFFECTS = {
    "spin": ("Spin", "refresh"), "freeze": ("Freeze", "pause"), "sideways": ("Flip Sideways", "flip-h"),
    "upside_down": ("Upside Down", "flip-v"), "pixelate": ("Mosaic", "thirds"), "blackout": ("Curtain", "hide"),
    "show": ("Show Again", "eye"), "move": ("Glide", "glide"), "move-back": ("Glide Back", "previous"),
    "move-toggle": ("There or Back", "in"), "move-value": ("Slide", "slide"), "move-value-back": ("Slide Back", "previous"),
    "move-camera": ("Pan & Zoom", "panzoom"), "move-camera-back": ("Pan & Zoom Back", "previous")}


def split(action: str) -> tuple[str, str] | None:
    """An effect's action id as (effect, what it's on: a sprig's id, or "bloom id/source id"); None for any other."""
    head, _, rest = action.removeprefix(PREFIX).partition(":")
    if head == "roll":
        what, on = "spin", rest
    elif head == "freeze":
        what, on = "freeze", rest.partition(":")[2]
    elif head == "hang":
        on, _, what = rest.partition(":")[2].rpartition(":")
    elif head == "hide":
        what, _, on = rest.partition(":")
    else:
        what, on = head, rest
    return (what, on) if what in EFFECTS and on else None


@dataclass
class Effect:
    """One thing a hotkey can do to one sprig."""

    action: str
    what: str  # a key of EFFECTS
    name: str  # the sprig's
    kind: str  # its source kind, for its icon
    where: str  # the bloom's name, or "Every Bloom"
    order: tuple  # Every Bloom first, then the blooms as they're listed
    label: str = ""  # the action's own words, found by a search too
    words: str = field(default="", repr=False)

    def __post_init__(self) -> None:
        self.words = f"{self.name} {tt(EFFECTS[self.what][0])} {EFFECTS[self.what][0]} {self.where} {self.label}".lower()

    @property
    def line(self) -> str:
        return f"{tt(EFFECTS[self.what][0])} · {self.where}"


def read(collection, actions: list[tuple[str, str]]) -> tuple[list[Effect], list[tuple[str, str]]]:
    """The effects among these actions, by sprig and bloom, and whatever isn't one."""
    sources = {s.id: s for s in collection.sources}
    parts = {p.id: p for p in collection.parts()}
    scenes = {s.id: (at, s) for at, s in enumerate(collection.scenes)}
    main = collection.canvases[0].id if collection.canvases else ""
    found, others = [], []
    for action, label in actions:
        said = split(action)
        if said is None:
            others.append((action, label))
            continue
        what, on = said
        scene_id, slash, source_id = on.partition("/")
        if not slash:
            part = parts.get(on)
            if part is None:
                others.append((action, label))
                continue
            inside = [sources[i.source].kind for i in part.items if i.source in sources]
            kind = inside[0] if len(inside) == 1 else "scene"  # (a sprig holding one thing is that thing)
            found.append(Effect(action, what, part.name, kind, tt("Every Bloom"), (-1, on), label))
            continue
        at, scene = scenes.get(scene_id, (0, None))
        source = sources.get(source_id)
        if scene is None or source is None:
            others.append((action, label))
            continue
        where = scene.name
        if scene.canvas != main and not where.lower().endswith(f"({scene.canvas})"):
            where = f"{where} ({scene.canvas})"
        if scene.kind == "part":
            where = tr("Inside {name}", name=where)
        found.append(Effect(action, what, source.name, source.kind, where, (at, on), label))
    ranks = {what: n for n, what in enumerate(EFFECTS)}
    found.sort(key=lambda e: (e.name.casefold(), e.name, e.order, ranks[e.what]))
    return found, others


def by_sprig(effects: list[Effect]) -> dict[str, dict[str, dict[str, Effect]]]:
    """What the Add pop-up offers: {sprig name: {where: {effect: Effect}}}. Two of the same name in one bloom are told
    apart by a number, so neither is lost."""
    out: dict[str, dict[str, dict[str, Effect]]] = {}
    places: dict[tuple, str] = {}
    for effect in effects:
        wheres = out.setdefault(effect.name, {})
        key = (effect.name, effect.order)
        if key not in places:
            where, n = effect.where, 2
            while where in wheres:
                where, n = f"{effect.where} {n}", n + 1
            places[key] = where
        wheres.setdefault(places[key], {})[effect.what] = effect
    return out
