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
from typing import Any

import numpy as np

from sprigcast import art_packs
from sprigcast.core import hurry, pacing

log = logging.getLogger(__name__)

UNIT = 110 * 0.0112  # pixels in a critter's film for one unit of its drawing (200 units square)
OWN = ("stand",)  # moves only some films have, always packed last: a rebuilt critter's own standing loop
MOST = 5  # films kept: a critter or two and the Baskets in use
MOST_BYTES = 48 * 2**20  # ...and their pictures together (a big critter and the honey Basket are ~44 MB); past it the
# longest unused goes first, but never one drawn in the last RECENT_S (it would be read again for every picture)
RECENT_S = 3.0
WAIT_S = 2.0  # the longest a picture is waited for; then the stage draws without it
QUIET_S = 60.0  # nobody has drawn from a film for this long: it's let go, whoever asked for it (an Acorn Toss special's
# critters were kept for the rest of the stream: up to 72 MB, measured 2026-12-24). Read again in well under a second.
# (Hemlock 2026-12-25: Critter Catch held up to 208 MB on air; a film was kept at its full size however small the
# leaf drew it.) A film is kept at about the size it is drawn: one of these shares of its own size, each a whole
# number of eighths so a picture cut on a grid of 8 keeps whole pixels. Half size is a quarter of the memory, and
# far less to scale for every picture drawn.
SHRINKS = (0.375, 0.5, 0.75)
GRID = 8
WEAK_MOST = 0.5  # on a weak or older PC (engine_level.light) a film is never kept above half size
_WEAK: list = []
_INDEX: dict[str, Any] = {}
_FILMS: OrderedDict[tuple[str, bool], "Film"] = OrderedDict()
_LOCK = threading.Lock()


def folder():
    return art_packs.folder("critters/stage")


def _here(pack: str) -> None:
    if pack == "critters":
        _INDEX.clear()


art_packs.on_ready(_here)


def info(name: str) -> dict[str, Any] | None:
    """What stage.json says of a critter ("moplet") or a Basket ("basket-jar"): size, foot, actions; a critter's tall
    and half (its half width), in its film's pixels."""
    if not _INDEX:
        try:
            _INDEX.update(json.loads((folder() / "stage.json").read_text(encoding="utf-8")))
        except (OSError, ValueError):
            _INDEX["-"] = None
    return _INDEX.get(name)


def _weak() -> bool:
    if not _WEAK:
        from sprigcast.core import engine_level

        _WEAK.append(engine_level.light())
    return _WEAK[0]


def shrink_for(drawn: float) -> float:
    """The share of its own size a film is kept at when one of its pixels is drawn `drawn` screen pixels wide: the
    smallest of SHRINKS that still covers it (1.0: its own size)."""
    most = WEAK_MOST if _weak() else 1.0
    for share in SHRINKS:
        if drawn <= share * 1.04 or share >= most:
            return share
    return 1.0


class Film:
    """Every picture of every move, each cut to what it shows. shrink: kept at this share of its size (at() still
    answers in the film's own pixels: a picture is drawn image.width() / shrink of them wide)."""

    def __init__(self, name: str, glimmer: bool, known: dict[str, Any], stand: bool = False, shrink: float = 1.0):
        self.name, self.glimmer, self.known = name, glimmer, known
        self.shrink = shrink if 0 < shrink < 1 else 1.0
        self.first: dict[str, tuple[int, int]] = {}  # a move's first picture, and how many it has
        n = 0
        for action, count in known["actions"]:
            if action in OWN and not stand:
                break  # (packed last: reading stops before them)
            self.first[action] = (n, count)
            n += count
        self.most = n  # pictures read
        self.pictures: list[tuple[Any, float, float]] = []  # (QImage, its left and top from the feet)
        self.done = False
        self.bytes = 0  # its pictures so far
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
            if hurry.on() and len(self.pictures) <= i and not self.done:
                hurry.missed()  # the window's thread: painted again once it's read
                return None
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
        _trim()  # (its size is known only now)

    def _read(self) -> None:
        import av
        from PySide6.QtCore import Qt
        from PySide6.QtGui import QImage

        from sprigcast import critter_models, critter_rig
        from sprigcast.core.frames import picture_array

        table = None
        if self.glimmer:
            drawn = critter_rig.rig(self.name)
            pairs = critter_rig._palette(drawn) if drawn is not None else []
            table = critter_models.recolouring(pairs) if pairs else None
        wide, high = self.known["size"]
        foot_x, foot_y = self.known["foot"]
        with av.open(str(folder() / f"{self.name}.webm")) as film:
            critter_models.two_threads(film.streams.video[0])
            for frame in film.decode(video=0):
                if len(self.pictures) >= self.most:
                    break
                whole = picture_array(frame, format="bgr24")
                alpha = whole[:, wide:, 1]
                seen = alpha > 6  # (less is the film's own faint noise)
                rows, cols = np.flatnonzero(seen.any(axis=1)), np.flatnonzero(seen.any(axis=0))
                if not len(rows):
                    rows = cols = np.array([0])
                y0, y1, x0, x1 = int(rows[0]), int(rows[-1]) + 1, int(cols[0]), int(cols[-1]) + 1
                if self.shrink < 1:  # cut on a grid of 8 from the frame's corner: every picture shrinks to whole
                    y0, x0 = y0 // GRID * GRID, x0 // GRID * GRID  # pixels on one grid, so the film doesn't shiver
                    y1, x1 = min(high, -(-y1 // GRID) * GRID), min(wide, -(-x1 // GRID) * GRID)
                cut = np.empty((y1 - y0, x1 - x0, 4), np.uint8)
                cut[..., :3] = whole[y0:y1, x0:x1]
                cut[..., 3] = np.where(seen[y0:y1, x0:x1], alpha[y0:y1, x0:x1], 0)
                if table is not None:
                    cut[..., :3] = critter_models.recolour(cut, table)
                image = QImage(cut.data, x1 - x0, y1 - y0, (x1 - x0) * 4, QImage.Format.Format_ARGB32)
                image = image.convertToFormat(QImage.Format.Format_ARGB32_Premultiplied)
                if self.shrink < 1:
                    image = image.scaled(max(1, round((x1 - x0) * self.shrink)), max(1, round((y1 - y0) * self.shrink)),
                                         Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation)
                with self._more:
                    self.pictures.append((image, x0 - foot_x, y0 - foot_y))
                    self.bytes += image.sizeInBytes()
                    self._more.notify_all()


def film(name: str, glimmer: bool = False, stand: bool = False, shrink: float = 1.0) -> Film | None:
    """A critter's or a Basket's film, its reading begun; None when it has none (its still picture is shown).
    shrink: kept at this share of its size (shrink_for; Film.shrink says which it got).
    stand: with its own standing loop too, when it has one (OWN). Only Critter Catch draws that, and it's most of
    such a film's pictures (Pilfurr: 27.8 MB with it, 17 without), so nobody else reads or keeps it."""
    known = info(name)
    if known is None:
        return None
    stand = stand and any(action in OWN for action, _count in known["actions"])
    key = (name, glimmer, True) if stand else (name, glimmer)
    if 0 < shrink < 1:
        key = (*key, shrink)
    with _LOCK:
        kept = _FILMS.get(key)
        if kept is None:
            kept = _FILMS[key] = Film(name, glimmer, known, stand, shrink)
            while len(_FILMS) > MOST:
                _FILMS.popitem(last=False)
        _FILMS.move_to_end(key)
        _trim_locked()
        _watch_locked()
        return kept if not kept.done or kept.pictures else None


def _trim() -> None:
    with _LOCK:
        _trim_locked()


def _trim_locked() -> None:
    """Past MOST_BYTES, lets go of the longest unused films not drawn in the last RECENT_S."""
    now = time.monotonic()
    held = sum(f.bytes for f in _FILMS.values())
    for key in list(_FILMS):
        if held <= MOST_BYTES:
            break
        f = _FILMS[key]
        if now - f.used >= RECENT_S:
            held -= f.bytes
            del _FILMS[key]


_SOON: list[threading.Timer] = []
_WATCH: list[threading.Timer] = []


def _watch_locked() -> None:
    """One sleeping timer while any film is kept; none at all once they're gone."""
    if _WATCH and _WATCH[0].is_alive():
        return
    timer = threading.Timer(QUIET_S / 2, _quiet)
    timer.daemon = True
    timer.name = "critter-stage-quiet"
    _WATCH[:] = [timer]
    timer.start()


def _quiet() -> None:
    rest(QUIET_S)
    with _LOCK:
        _WATCH.clear()
        if _FILMS:
            _watch_locked()


def rest_soon(after_s: float = RECENT_S) -> None:
    """rest(2.0) a little later: a leaf going off air lets go of the films nobody draws, once the last pictures are
    a couple of seconds old (a film another Critter Catch leaf still draws stays)."""
    with _LOCK:
        if _SOON and _SOON[0].is_alive():
            return
        timer = threading.Timer(after_s, rest, (2.0,))
        timer.daemon = True
        _SOON[:] = [timer]
    timer.start()


def rest(idle_s: float = 0.0) -> None:
    """Lets go of the films nobody has drawn from for idle_s seconds (0: every film, whatever its clock says)."""
    now = time.monotonic()
    with _LOCK:
        gone = [_FILMS.pop(k) for k in [k for k, f in _FILMS.items() if idle_s <= 0 or now - f.used >= idle_s]]
    if sum(f.bytes for f in gone) >= 2 * 2**20:
        gone.clear()
        pacing.give_back_freed_later("critter films put away")


def held() -> int:
    """Bytes of pictures its films hold: Chat Walkers' strips make room for them (critter_rig.strip)."""
    with _LOCK:
        return sum(f.bytes for f in _FILMS.values())
