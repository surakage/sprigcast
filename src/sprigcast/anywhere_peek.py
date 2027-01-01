"""Peek at your stream from a phone linked from anywhere (user 2027-01-01, phase 2; Petal Phone's board P7).

peek.get answers with a small JPEG of what's on air in each shape (wide and tall) and the sound meters' last peak
per sound. The phone asks only while its Peek screen is open, every PEEK_S at most (Cypress: about 35 KB every 2
seconds, never stored, skipped when the phone falls behind), so nothing is drawn or sent while nobody looks.
The pictures come from screenshot.take's own grab (the engine's next finished frame), never saved to disk.
"""

from __future__ import annotations

import base64
import logging
import time
from typing import Any

log = logging.getLogger(__name__)

WIDTH = 320          # a tall canvas is as wide, so both fit a phone's screen side by side
QUALITY = 55         # about 12-20 KB each at 320 wide
MOST_BYTES = 48_000  # each picture, after encoding; above it the quality steps down
PEEK_S = 2.0
_levels: dict[str, float] = {}
_last = {"at": 0.0}


def remember(levels: dict[str, tuple[float, float]]) -> None:
    """The meters' latest reading (peak dB per sound), kept for the next peek. Cheap: called ~15 times a second."""
    for sid, level in levels.items():
        _levels[sid] = float(level[0])


def jpeg(png_b64: str, quality: int = QUALITY) -> tuple[str, int, int]:
    """A screenshot's PNG as a smaller JPEG (base64), stepping the quality down until it fits MOST_BYTES."""
    from PySide6.QtCore import QBuffer, QByteArray, QIODevice
    from PySide6.QtGui import QImage

    image = QImage.fromData(base64.b64decode(png_b64), "PNG")
    if image.isNull():
        return "", 0, 0
    image = image.convertToFormat(QImage.Format.Format_RGB888)
    data = QByteArray()
    while True:
        data = QByteArray()
        buffer = QBuffer(data)
        buffer.open(QIODevice.OpenModeFlag.WriteOnly)
        image.save(buffer, "JPG", quality)
        if len(data) <= MOST_BYTES or quality <= 20:
            break
        quality -= 15
    return base64.b64encode(bytes(data)).decode("ascii"), image.width(), image.height()


def _answer(out: Any) -> dict[str, Any]:
    shots = []
    for shot in (out or {}).get("shots", []):
        picture, w, h = jpeg(shot.get("png", "")) if shot.get("png") else ("", 0, 0)
        if picture:
            shots.append({"shape": shot.get("shape"), "bloom": shot.get("bloom"), "jpeg": picture,
                          "width": w, "height": h})
    return {"shots": shots, "meters": {sid: round(db, 1) for sid, db in _levels.items()},
            "every": PEEK_S}


def get(api, data: dict[str, Any]) -> Any:
    from sprigcast.control.native import ApiError

    now = time.monotonic()
    if now - _last["at"] < PEEK_S * 0.75:
        raise ApiError("too_soon", "Peek updates every 2 seconds.")
    _last["at"] = now
    shot = api.screenshot_take({"shape": "both", "width": WIDTH, "save": False, "data": True})
    if hasattr(shot, "map"):
        return shot.map(_answer)
    return _answer(shot)


def register_actions() -> None:
    from sprigcast.control.native import register_action

    register_action("peek.get", "A small picture of what's on air in each shape (JPEG, 320 wide) and the sound "
                    "meters' last peaks, for a phone's Peek screen (every 2 seconds at most).", {}, get)
