"""Stand By on stream (user 2026-12-11): a camera, capture card or phone leaf with Stand By on shows the joke
"Please Stand By" card (core/stand_by.py) in its box instead of its picture, while the stream goes on.

The camera stays open, so it comes back at once (its light stays on): the render thread lets the engine's player
go and drops the pictures Python reads. The card is painted once per size and sent once: a still picture costs
nothing per frame. A phone whose app said it paused (phone.update paused, Privacy Pause) shows it too.
"""

from __future__ import annotations

from typing import Any

import numpy as np

LONGEST = 1920  # the card is painted at most this big on its long side; the engine fits it to the leaf's box
PAUSED: set[str] = set()  # phone leaf codes whose app said it paused (phone.update paused)


def wanted(settings: dict[str, Any] | None) -> bool:
    """Should this leaf show the card now?"""
    if not settings or not isinstance(settings, dict):  # (a plugin's or a test's stand-in may have none)
        return False
    if settings.get("stand_by"):
        return True
    code = settings.get("phone")
    return bool(code) and code in PAUSED


def set_paused(code: str, paused: bool) -> bool:
    """A phone's app said it paused or went on. True when that changed anything."""
    if bool(paused) == (code in PAUSED):
        return False
    (PAUSED.add if paused else PAUSED.discard)(code)
    return True


def card_size(w: int, h: int) -> tuple[int, int]:
    w, h = max(16, int(w)), max(16, int(h))
    scale = min(1.0, LONGEST / max(w, h))
    return max(16, round(w * scale)), max(16, round(h * scale))


def picture(style: str, line: str, w: int, h: int) -> np.ndarray:
    """The card as BGRA rows (the bytes of a premultiplied ARGB32 picture on a little-endian PC)."""
    from sprigcast.core import stand_by

    image = stand_by.paint(style, line, w, h)
    width, height, stride = image.width(), image.height(), image.bytesPerLine()
    rows = np.frombuffer(image.constBits(), dtype=np.uint8, count=stride * height).reshape(height, stride)
    return np.ascontiguousarray(rows[:, :width * 4].reshape(height, width, 4))


def look(settings: dict[str, Any]) -> tuple[str, str]:
    """(style, line) shown now: Bramble's stand_by.shown when there (Surprise Me picks the look each time it goes
    on), else the settings as they are."""
    from sprigcast.core import stand_by

    shown = getattr(stand_by, "shown", None)
    if shown is not None:
        style, line = shown(settings)
        return str(style), str(line or "")
    return str(settings.get("stand_by_style") or "bars"), str(settings.get("stand_by_line") or "")


class Cards:
    """Which leaves show their card, and which card each was last sent (so it's sent once)."""

    def __init__(self) -> None:
        self._sent: dict[str, tuple] = {}

    def showing(self, source_id: str) -> bool:
        return source_id in self._sent

    def frame(self, source_id: str, settings: dict[str, Any], box: tuple[int, int]) -> np.ndarray | None:
        """The card to send now, or None when the one sent is still right."""
        style, line = look(settings)
        w, h = card_size(*box)
        key = (style, line, w, h)
        if self._sent.get(source_id) == key:
            return None
        frame = picture(style, line, w, h)
        self._sent[source_id] = key
        return frame

    def drop(self, source_id: str) -> bool:
        """Stand By went off (or the leaf went): True when it had been showing the card."""
        return self._sent.pop(source_id, None) is not None

    def forget_gone(self, alive) -> None:
        for source_id in [s for s in self._sent if s not in alive]:
            del self._sent[source_id]
