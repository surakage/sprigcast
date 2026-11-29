"""Clone: the same source again, with filters of its own.

Add Clone (+ → Plugins → Clone) and pick what it shows: a camera, a capture, a video, anything with a picture.
The Clone is that picture a second time. Its filters are its own, and the first one's filters don't come along:
a sharp camera with a blurred, bigger Clone behind it, a game with a small black-and-white Clone in a corner.

It's light: the source still runs once and its picture is kept once. The Clone only draws it again. Sound stays
with the first one. A Clone whose source was removed shows nothing until you pick another.

A SprigCast store plugin: add it from Tools → Plugin store.
"""

from __future__ import annotations

from typing import Any

from sprigcast.core.scene import CLONE_KIND, PART_KIND
from sprigcast.core.source import Source, register

PLUGIN = {"id": "clone", "name": "Clone", "version": 1, "adds": "Source",
          "about": "The same camera, capture or video again, with filters of its own."}

SOUND_ONLY = ("audio_input", "audio_output", "app_audio")


def _sources(collection) -> list[tuple[str, str]]:
    """What a Clone can show, A-Z: every source with a picture (a sprig is placed again from Sprigs instead)."""
    if collection is None:
        return []
    found = [(s.id, s.name) for s in collection.sources if s.kind not in (CLONE_KIND, PART_KIND, *SOUND_ONLY)]
    return sorted(found, key=lambda pair: pair[1].casefold())


@register(CLONE_KIND)
class CloneSource(Source):
    """Holds the choice only: both engines draw the picked source's picture in its place (SceneCollection.clones)."""

    label = "Clone"
    defaults = {"source": ""}
    choices = {"source": _sources}
    preview = True  # the pop-up shows the picked source live
    stop_may_wait = False

    def __init__(self, source_id: str, settings: dict[str, Any]):
        super().__init__(source_id, settings)

    @property
    def size(self) -> tuple[int, int]:
        return 1, 1  # the engine gives it its source's size (render/engine.py _sizes)
