"""Record My Screen (R2, user 2026-12-09): one click from the menu or tray records the main display and the mic.

It uses the streamer's own recording settings (format, quality, folder, canvases). For the length of the recording,
each recorded canvas gets a "Record My Screen" bloom with the screen in it, fitted to the canvas, and that bloom goes
on screen. When the recording stops, the blooms and their leaves are taken out again and the blooms that were on
screen before come back. Nothing of it stays in the garden: a garden saved mid-recording, or SprigCast closed while
recording, is tidied at the next start (tidy).

The garden's own mics are recorded as always (sound sources play everywhere). With no mic at all in the garden,
the computer's default mic is added for the recording only.

MainWindow.record_my_screen() starts it (or stops it when it's the one recording); MainWindow tidies after each stop.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field

log = logging.getLogger(__name__)

MARK = "record_screen"  # in the settings of every source this adds
PREFIX = "record-screen"  # the start of the id of every bloom and sprig this adds
NAME = "Record My Screen"
MIC_KIND = "audio_input"


@dataclass
class Session:
    before: dict[str, str] = field(default_factory=dict)  # canvas id -> the bloom on screen before
    blooms: list[str] = field(default_factory=list)  # the blooms this put on screen


def is_ours(config) -> bool:
    return bool((getattr(config, "settings", None) or {}).get(MARK))


def _ours_scene(scene) -> bool:
    return str(getattr(scene, "id", "")).startswith(PREFIX)


def add(collection, canvas_ids: list[str], monitor: int = 1) -> Session:
    """Put a Record My Screen bloom on screen on each of these canvases. Returns what to undo afterwards."""
    from sprigcast.core.scene import PART_KIND, Scene, SceneItem, SourceConfig

    remove(collection)  # never two at once
    screen = SourceConfig(id=collection.new_source_id("display_capture"), kind="display_capture", name="My Screen",
                          settings={"monitor": int(monitor), "cursor": True, MARK: True})
    collection.sources.append(screen)
    if not any(c.kind == MIC_KIND for c in collection.sources):
        collection.sources.append(SourceConfig(id=collection.new_source_id(MIC_KIND), kind=MIC_KIND, name="Mic",
                                               settings={"device": "default", "volume_db": 0.0, "muted": False,
                                                         MARK: True}))
    session = Session()
    for canvas_id in canvas_ids:
        canvas = collection.canvas(canvas_id)
        sprig = Scene(id=collection.new_id(f"{PREFIX}-sprig"), name=NAME, canvas=canvas.id, kind="part",
                      items=[SceneItem(source=screen.id, bounds="fit",
                                       bounds_size=(float(canvas.width), float(canvas.height)))])
        collection.scenes.append(sprig)
        placement = SourceConfig(id=collection.new_id("part-src"), kind=PART_KIND, name=NAME,
                                 settings={"scene": sprig.id, MARK: True})
        collection.sources.append(placement)
        # (Lichen b4) the other canvases' blooms are its twins, so Blooms lists Record My Screen once, not per canvas
        bloom = Scene(id=collection.new_id(PREFIX), name=NAME, canvas=canvas.id, overlay=False,
                      items=[SceneItem(source=placement.id)],
                      linked_to=session.blooms[0] if session.blooms else None)
        collection.scenes.append(bloom)
        before = collection.active_scenes.get(canvas.id)
        if before:
            session.before[canvas.id] = before
        collection.active_scenes[canvas.id] = bloom.id
        session.blooms.append(bloom.id)
    log.info("record my screen: screen %d on %s%s", monitor, ", ".join(canvas_ids) or "no canvas",
             "" if any(c.kind == MIC_KIND and not is_ours(c) for c in collection.sources) else ", default mic added")
    return session


def remove(collection, session: Session | None = None) -> list[str]:
    """Take out every bloom, sprig and leaf this added, and put back the blooms that were on screen. Returns the
    ids taken out."""
    scenes = [s.id for s in collection.scenes if _ours_scene(s)]
    sources = [c.id for c in collection.sources if is_ours(c)]
    if not scenes and not sources:
        return []
    gone = set(scenes) | set(sources)
    collection.scenes = [s for s in collection.scenes if s.id not in gone]
    for scene in collection.scenes:  # just in case one was copied elsewhere
        scene.items = [item for item in scene.items if item.source not in gone]
    collection.sources = [c for c in collection.sources if c.id not in gone]
    known = {s.id for s in collection.scenes}
    for canvas_id, scene_id in list(collection.active_scenes.items()):
        if scene_id in gone or scene_id not in known:
            back = (session.before.get(canvas_id) if session else None)
            if back is None or back not in known:
                back = next((s.id for s in collection.scenes if s.canvas == canvas_id and s.kind == "show"), None)
            if back is None:
                collection.active_scenes.pop(canvas_id, None)
            else:
                collection.active_scenes[canvas_id] = back
    return sorted(gone)


def tidy(collection) -> list[str]:
    """At start: Record My Screen blooms left from before (a garden saved mid-recording) go."""
    gone = remove(collection)
    if gone:
        log.info("record my screen: removed %d leftover piece(s)", len(gone))
    return gone
