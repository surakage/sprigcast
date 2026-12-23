"""Critter Catch's stage films: every critter larger than Chat Walkers shows it, with the moves a catch needs, and the
three Baskets in 3D (user 2026-12-23: "match the new design and animation ... create the 3d baskets").

Drawn in Blender (tools/critter_art/models: stage_poses.py, basket.py, stage_pack.py) and kept as small AV1 films in
store/assets/critters/stage: colour on the left half, the cut-out on the right. A film is read once, on a thread of its
own, when its critter comes out or a Basket is thrown; at() waits for a picture that isn't read yet. Only what's on
screen is kept (rest() lets go of the rest).
"""

from __future__ import annotations

import json
import logging
import threading
import time
from collections import OrderedDict
from pathlib import Path
from typing import Any

import numpy as np

log = logging.getLogger(__name__)

FOLDER = Path(__file__).resolve().parent / "store" / "assets" / "critters" / "stage"
UNIT = 110 * 0.0112  # pixels in a critter's film for one unit of its drawing (200 units square)
MOST = 5  # films kept: a critter or two and the Baskets in use
WAIT_S = 2.0  # the longest a picture is waited for; then the stage draws without it
_INDEX: dict[str, Any] = {}
_FILMS: OrderedDict[tuple[str, bool], "Film"] = OrderedDict()
_LOCK = threading.Lock()


def info(name: str) -> dict[str, Any] | None:
    """What stage.json says of a critter ("moplet") or a Basket ("basket-jar"): size, foot, actions; a critter's tall
    and half (its half width), in its film's pixels."""
    if not _INDEX:
        try:
            _INDEX.update(json.loads((FOLDER / "stage.json").read_text(encoding="utf-8")))
        except (OSError, ValueError):
            _INDEX["-"] = None
    return _INDEX.get(name)


class Film:
    """Every picture of every move, each cut to what it shows."""

    def __init__(self, name: str, glimmer: bool, known: dict[str, Any]):
        self.name, self.glimmer, self.known = name, glimmer, known
        self.first: dict[str, tuple[int, int]] = {}  # a move's first picture, and how many it has
        n = 0
        for action, count in known["actions"]:
            self.first[action] = (n, count)
            n += count
        self.pictures: list[tuple[Any, float, float]] = []  # (QImage, its left and top from the feet)
        self.done = False
        self.used = time.monotonic()
        self._more = threading.Condition()
        threading.Thread(target=self._load, name="critter-stage", daemon=True).start()

    def count(self, action: str) -> int:
        return self.first[action][1]

    def at(self, action: str, i: int) -> tuple[Any, float, float] | None:
        """A move's i-th picture (its last one, past the end) and where it goes from the feet, in the film's pixels."""
        first, count = self.first[action]
        i = first + max(0, min(count - 1, int(i)))
        self.used = time.monotonic()
        with self._more:
            self._more.wait_for(lambda: len(self.pictures) > i or self.done, WAIT_S)
            return self.pictures[i] if len(self.pictures) > i else None

    def _load(self) -> None:
        try:
            self._read()
        except Exception:  # noqa: BLE001 (a damaged file: the critter's still picture stands in)
            log.warning("critter catch: %s's film couldn't be read", self.name, exc_info=True)
        with self._more:
            self.done = True
            self._more.notify_all()

    def _read(self) -> None:
        import av
        from PySide6.QtGui import QImage

        from sprigcast import critter_models, critter_rig

        table = None
        if self.glimmer:
            drawn = critter_rig.rig(self.name)
            pairs = critter_rig._palette(drawn) if drawn is not None else []
            table = critter_models.recolouring(pairs) if pairs else None
        wide, high = self.known["size"]
        foot_x, foot_y = self.known["foot"]
        with av.open(str(FOLDER / f"{self.name}.webm")) as film:
            film.streams.video[0].thread_type = "AUTO"
            for frame in film.decode(video=0):
                whole = frame.to_ndarray(format="bgr24")
                alpha = whole[:, wide:, 1]
                seen = alpha > 6  # (less is the film's own faint noise)
                rows, cols = np.flatnonzero(seen.any(axis=1)), np.flatnonzero(seen.any(axis=0))
                if not len(rows):
                    rows = cols = np.array([0])
                y0, y1, x0, x1 = int(rows[0]), int(rows[-1]) + 1, int(cols[0]), int(cols[-1]) + 1
                cut = np.empty((y1 - y0, x1 - x0, 4), np.uint8)
                cut[..., :3] = whole[y0:y1, x0:x1]
                cut[..., 3] = np.where(seen[y0:y1, x0:x1], alpha[y0:y1, x0:x1], 0)
                if table is not None:
                    cut[..., :3] = critter_models.recolour(cut, table)
                image = QImage(cut.data, x1 - x0, y1 - y0, (x1 - x0) * 4, QImage.Format.Format_ARGB32)
                image = image.convertToFormat(QImage.Format.Format_ARGB32_Premultiplied)
                with self._more:
                    self.pictures.append((image, x0 - foot_x, y0 - foot_y))
                    self._more.notify_all()


def film(name: str, glimmer: bool = False) -> Film | None:
    """A critter's or a Basket's film, its reading begun; None when it has none (its still picture is shown)."""
    known = info(name)
    if known is None:
        return None
    key = (name, glimmer)
    with _LOCK:
        kept = _FILMS.get(key)
        if kept is None:
            kept = _FILMS[key] = Film(name, glimmer, known)
            while len(_FILMS) > MOST:
                _FILMS.popitem(last=False)
        _FILMS.move_to_end(key)
        return kept if not kept.done or kept.pictures else None


def rest(idle_s: float = 0.0) -> None:
    """Lets go of the films nobody has drawn from for idle_s seconds."""
    now = time.monotonic()
    with _LOCK:
        for key in [k for k, f in _FILMS.items() if now - f.used >= idle_s]:
            del _FILMS[key]
