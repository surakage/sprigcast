"""Look tiles: a plugin's ready-made looks as picture tiles on its Style page, each drawn by the plugin's own painter
(user 2026-12-05, Live Captions mockup: "yes and give the button the new v1 update").

A plugin gets them when it has `looks` ({name: settings}), a `sample(settings, detail)` classmethod and one key every
look sets to its own value (Live Captions' caption_style): that key's drop-down gives way to the tiles. A
`tile_sample(settings, detail)` classmethod draws a shorter line for the tile (two words read at tile size); else
`sample`. Each picture is drawn once when the pop-up opens, cropped to what was painted, over a dark stream
backdrop (a look with no box, Film, needs something behind it in Light too)."""

from __future__ import annotations

import logging
from typing import Any, Callable

from PySide6.QtCore import QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QImage, QLinearGradient, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QAbstractButton, QGridLayout, QWidget

from sprigcast.app import theme

log = logging.getLogger(__name__)

ACROSS = 2  # tiles a row: a 440 px pop-up keeps each look readable
TILE = QSize(176, 92)
SHOT_H = 62  # the picture's part of a tile; the name sits under it


def look_key(looks: dict[str, dict], defaults: dict, choices: dict) -> str | None:
    """The key every look sets to a different value of its own (a choice the plugin offers), or None."""
    if len(looks) < 2:
        return None
    for key in defaults:
        if key not in choices:
            continue
        values = [str(v.get(key)) for v in looks.values() if key in v]
        if len(values) == len(looks) and len(set(values)) == len(values):
            return key
    return None


def _trimmed(image: QImage) -> QImage:
    """The image cut to what was painted (its non-clear pixels), so a tile shows the words, not the empty band."""
    if image.isNull():
        return image
    rgba = image.convertToFormat(QImage.Format.Format_ARGB32)
    try:
        import numpy as np

        bits = rgba.constBits()
        alpha = np.frombuffer(bits, dtype=np.uint8, count=rgba.sizeInBytes()).reshape(
            rgba.height(), rgba.bytesPerLine() // 4, 4)[:, : rgba.width(), 3]
        rows, cols = np.nonzero(alpha.max(axis=1))[0], np.nonzero(alpha.max(axis=0))[0]
    except Exception:  # noqa: BLE001  (no numpy: the whole picture)
        return image
    if not len(rows) or not len(cols):
        return image
    pad = 4
    top, bottom = max(0, rows[0] - pad), min(rgba.height(), rows[-1] + pad + 1)
    left, right = max(0, cols[0] - pad), min(rgba.width(), cols[-1] + pad + 1)
    return image.copy(int(left), int(top), int(right - left), int(bottom - top))


def picture(cls, settings: dict, detail: float = 0.5) -> QImage:
    """One look's tile picture from the plugin's own painter (nothing listened to or started)."""
    draw = getattr(cls, "tile_sample", None) or getattr(cls, "sample", None)
    try:
        image = draw({**getattr(cls, "defaults", {}), **settings}, detail)
    except Exception:  # noqa: BLE001
        log.exception("look tile: %s couldn't draw a sample", getattr(cls, "__name__", cls))
        return QImage()
    return _trimmed(image) if isinstance(image, QImage) else QImage()


class LookTile(QAbstractButton):
    """A look: its picture on a dark stream backdrop, its name under it; the picked one wears the accent edge."""

    def __init__(self, name: str, image: QImage, parent: QWidget | None = None):
        super().__init__(parent)
        self.name = name
        self.image = image
        self.setCheckable(True)
        self.setAutoExclusive(False)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip(name)
        self.setAccessibleName(name)
        self.setMinimumSize(120, TILE.height())

    def sizeHint(self) -> QSize:
        return TILE

    def paintEvent(self, _event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        r = QRectF(self.rect()).adjusted(1.5, 1.5, -1.5, -1.5)
        outline = QPainterPath()
        outline.addRoundedRect(r, 12, 12)
        p.setClipPath(outline)
        shot = QRectF(r.left(), r.top(), r.width(), SHOT_H)
        sky = QLinearGradient(shot.topLeft(), shot.bottomRight())
        sky.setColorAt(0, QColor("#35584a"))
        sky.setColorAt(1, QColor("#16261e"))
        p.fillRect(shot, sky)
        if not self.image.isNull():
            room = shot.adjusted(10, 8, -10, -8)
            iw, ih = self.image.width(), self.image.height()
            k = min(room.width() / iw, room.height() / ih)
            w, h = iw * k, ih * k
            p.drawImage(QRectF(room.center().x() - w / 2, room.center().y() - h / 2, w, h), self.image)
        strip = QRectF(r.left(), shot.bottom(), r.width(), r.bottom() - shot.bottom())
        p.fillRect(strip, QColor(theme.SELECT_BG if self.isChecked() else theme.RAISED))
        font = QFont(self.font())
        font.setPixelSize(14)
        font.setWeight(QFont.Weight.ExtraBold)
        p.setFont(font)
        p.setPen(QColor(theme.TEXT_BRIGHT))
        p.drawText(strip.adjusted(10, 0, -8, 0), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, self.name)
        p.setClipping(False)
        if self.isChecked():
            edge, width = QColor(theme.ACCENT), 2.5
        elif self.underMouse():
            edge, width = QColor(theme.ACCENT).darker(140), 1.5
        else:
            edge, width = QColor(theme.BUTTON_RIM), 1.5
        p.setPen(QPen(edge, width))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRoundedRect(r, 12, 12)
        if self.hasFocus():
            p.setPen(QPen(QColor(theme.ACCENT), 1, Qt.PenStyle.DashLine))
            p.drawRoundedRect(r.adjusted(3, 3, -3, -3), 9, 9)
        p.end()

    def enterEvent(self, event) -> None:  # noqa: N802
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802
        self.update()
        super().leaveEvent(event)


class LookTiles(QWidget):
    """The looks, two a row; `picked(name)` when one is clicked. `pick(value)` marks the look whose key has it."""

    picked = Signal(str)

    def __init__(self, cls, looks: dict[str, dict], key: str, first: Any = None, parent: QWidget | None = None):
        super().__init__(parent)
        self.key = key
        self.looks = looks
        names = list(looks)
        if first is not None:  # the plugin's own look leads (Leaf), the rest A-Z as given
            names.sort(key=lambda n: str(looks[n].get(key)) != str(first))
        grid = QGridLayout(self)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setSpacing(10)
        self.tiles: dict[str, LookTile] = {}
        for i, name in enumerate(names):
            tile = LookTile(name, picture(cls, looks[name]))
            tile.clicked.connect(lambda _=False, n=name: self._clicked(n))
            self.tiles[name] = tile
            grid.addWidget(tile, i // ACROSS, i % ACROSS)
        for column in range(ACROSS):
            grid.setColumnStretch(column, 1)

    def _clicked(self, name: str) -> None:
        self._mark(name)
        self.picked.emit(name)

    def _mark(self, name: str | None) -> None:
        for n, tile in self.tiles.items():
            tile.setChecked(n == name)

    def pick(self, value: Any) -> None:
        self._mark(next((n for n, v in self.looks.items() if str(v.get(self.key)) == str(value)), None))


def tiles(dialog, cls, key: str, value: Any, use: Callable[[dict], None]) -> LookTiles:
    """The tiles, with the plugin's default look first."""
    made = LookTiles(cls, dialog.looks, key, first=getattr(cls, "defaults", {}).get(key))
    made.pick(value)
    made.picked.connect(lambda name: use(dialog.looks[name]))
    return made


def tiles_card(dialog, cls, key: str, value: Any, use: Callable[[dict], None]):
    """The Looks card for a pop-up's Style page: the tiles, with the plugin's default look first."""
    from sprigcast.app.card import section as card_section
    from sprigcast.core.lang import tt

    frame, box = card_section(tt("Looks"), 10)
    made = tiles(dialog, cls, key, value, use)
    box.addWidget(made)
    return frame, made
