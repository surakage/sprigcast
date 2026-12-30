"""Which sources have a picture, and the newest one of each that Python still has. The engine (Sapwood) draws them; these
are what it is given again when it has to start over (render/engine.py _engine_again), so a leaf that sends its picture
once (an image, words) doesn't come back empty."""

from __future__ import annotations


class Pictures:
    def __init__(self):
        self._pictures: dict[str, tuple | None] = {}  # source id -> (frame, channel order, layout), None: only known of
        self.effects: dict = {}  # item key or source id -> VideoEffects, as the engine draws them (_sync_filters)
        self.split_sources: frozenset = frozenset()  # sources whose filters differ by canvas

    def put(self, source_id: str, frame, order: str, layout) -> None:
        self._pictures[source_id] = (frame, order, layout)

    def seen(self, source_id: str) -> None:
        """It has a picture, which its own player keeps: nothing to hold here."""
        self._pictures[source_id] = None

    def let_go(self, source_id: str) -> None:
        """The engine keeps this one (a source at rest): only that there is one is remembered."""
        if source_id in self._pictures:
            self._pictures[source_id] = None

    def forget(self, source_id: str) -> None:
        self._pictures.pop(source_id, None)

    def __contains__(self, source_id: str) -> bool:
        return source_id in self._pictures

    def waiting(self) -> list[tuple[str, tuple]]:
        return [(source_id, one) for source_id, one in self._pictures.items() if one is not None]

    def clear(self) -> None:
        self._pictures.clear()
