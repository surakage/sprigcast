"""One list of filters for everything that plays one for a while (Streamer Punishments, Sprouts): a sprig's own
filters first, then the ready-made ones, which SprigCast adds itself, off, the first time they play.
(user 2026-12-29: "rename them all properly, n find a way to make it integrate neatly")
"""

from __future__ import annotations

from sprigcast.core.filters import filter_kind, shown_name
from sprigcast.core.lang import tt

# ready-made: what a saved line calls it (never changes) -> the filter it is. Its name on screen is the filter's own
READY = {"blackout": "blackout", "pixelate": "pixelate", "roll": "barrel_roll", "freeze": "freeze", "flip": "hang"}
READY_OF = {kind: effect for effect, kind in READY.items()}
PLAYED_ONLY = ("move", "move_value", "move_camera")  # these do nothing by being switched on
SOUNDS = ("audio_input", "audio_output", "app_audio")


def ready_name(effect: str) -> str:
    """A ready-made one's name, in English ("blackout" -> "Curtain")."""
    from sprigcast import effects

    effects.load_all()  # (these are among the built-in ones; loaded once)
    info = filter_kind(READY.get(effect, ""))
    return info.label if info is not None else effect


def ready_for(source_kind: str, own: list[tuple[str, str, str]]) -> list[tuple[str, str]]:
    """(effect, name) of the ready-made ones a sprig can still be given: not one it has itself, none for a sound."""
    if source_kind in SOUNDS:
        return []
    had = {kind for _key, _name, kind in own}
    return [(effect, tt(ready_name(effect))) for effect, kind in READY.items()
            if kind not in had and filter_kind(kind) is not None]


def sprigs(collection) -> list[tuple[str, str, list[tuple[str, str, str]], str]]:
    """(id, name, its filters as (what picks it, name, kind), what it is): the garden's sprigs, those with filters
    first, A to Z."""
    def named(flt) -> str:
        info = filter_kind(flt.kind)
        if info is not None and shown_name(flt.kind, flt.name or info.label) == info.label:
            return tt(info.label)  # its default name, today's or an old one
        return shown_name(flt.kind, str(flt.name or "")) or flt.kind

    def picks(source) -> list:
        return [f for f in source.filters if f.kind not in PLAYED_ONLY]

    out, placed = [], {}
    for source in getattr(collection, "sources", None) or ():
        if source.kind == "scene":
            part = collection.part_of(source)
            if part is not None:
                placed.setdefault(part.id, (part.name, source))
            continue
        out.append((source.id, source.name, [(f.id, named(f), f.kind) for f in picks(source)], source.kind))
    for sprig, (name, source) in placed.items():  # by kind: each place it's in has a filter of its own
        out.append((sprig, name, [(f.kind, named(f), f.kind) for f in picks(source)], "scene"))
    return sorted(out, key=lambda row: (not row[2], row[1].lower()))


def on_canvases(collection) -> dict[str, set[str]]:
    """{canvas: the sprigs its blooms show, however deep}, by the ids `sprigs` gives. Canvases that are off aren't in."""
    out = {c.id: set() for c in getattr(collection, "canvases", None) or () if c.enabled}
    configs = {s.id: s for s in getattr(collection, "sources", None) or ()}
    for canvas, shown in out.items():
        stack = [scene for scene in collection.scenes if scene.canvas == canvas and scene.kind != "part"]
        walked = set()
        while stack:
            scene = stack.pop()
            if scene.id in walked:
                continue
            walked.add(scene.id)
            for item in scene.items:
                config = configs.get(item.source)
                part = collection.part_of(config) if config is not None else None
                shown.add(part.id if part is not None else item.source)
                if part is not None:
                    stack.append(collection.shape_for(part, canvas))
    return out
