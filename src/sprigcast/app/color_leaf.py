"""The Color sprig's settings: one color, or a gradient (user 2026-12-28 "remove gradient plugin and integrate it with
the color sprig").

Fill is Solid, Straight or Round. Solid shows its color alone; the other two show the ready-made looks, the Start,
Middle and End colors, and for Straight its angle. More holds the size and another color in some blooms.

values() gives sources/color.py's keys, with the per-bloom ones (by_bloom.ByBloom).
"""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import QRectF, QSize, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QFontMetrics, QImage, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import QHBoxLayout, QSizePolicy, QWidget

from sprigcast.app import theme
from sprigcast.app.card import CardDialog
from sprigcast.app.leaf_pops import ColorPill, _checker, _number, _qcolor, _size_row, _Tile
from sprigcast.app.leaf_shell import LeafShell, leaf_name
from sprigcast.app.live_stage import Switch
from sprigcast.app.segmented import Segmented
from sprigcast.core.lang import tr, tt
from sprigcast.sources.color import (
    ANGLE,
    END,
    FILLS,
    LOOKS,
    MOST_PIXELS,
    gradient_picture,
    is_gradient,
)

PILL_W = 150


def color_image(settings: dict[str, Any], width: int, height: int) -> QImage:
    """The color or gradient as sources/color.py draws it, in the shape of width x height."""
    if not is_gradient(settings):
        image = QImage(2, 2, QImage.Format.Format_ARGB32)
        image.fill(_qcolor(str(settings.get("color", "") or "#000000")))
        return image
    frame = gradient_picture({**settings, "width": max(1, width), "height": max(1, height)})
    h, w = frame.shape[:2]
    return QImage(frame.data, w, h, w * 4, QImage.Format.Format_RGBA8888).copy()


def color_dot(settings: dict[str, Any]) -> QPixmap:
    """The color or gradient as a small round dot (the inspector's row)."""
    dot = QPixmap(28, 28)
    dot.setDevicePixelRatio(2)
    dot.fill(Qt.GlobalColor.transparent)
    p = QPainter(dot)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    circle = QPainterPath()
    circle.addEllipse(QRectF(1, 1, 12, 12))
    p.setClipPath(circle)
    p.drawImage(QRectF(1, 1, 12, 12), color_image(settings, 12, 12))
    p.setClipping(False)
    p.setPen(QColor(theme.PANE_LINE))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawEllipse(QRectF(1, 1, 12, 12))
    p.end()
    return dot


class ColorView(QWidget):
    """The color or gradient at the top of the well, over a checker where it's see-through."""

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setFixedHeight(104)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setAccessibleName(tr("Preview"))
        self.settings: dict[str, Any] = {}

    def show_settings(self, settings: dict[str, Any]) -> None:
        self.settings = dict(settings)
        self.update()

    def paintEvent(self, _event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        path = QPainterPath()
        path.addRoundedRect(r, 8, 8)
        p.setClipPath(path)
        _checker(p, r, 8)
        p.drawImage(r, color_image(self.settings, round(r.width()), round(r.height())))
        p.end()


class GradientTile(_Tile):
    """A ready-made gradient: a rounded swatch of it, its name under; the picked one has a green edge."""

    def words_font(self) -> QFont:
        font = QFont(self.font())
        font.setPixelSize(11)
        font.setWeight(QFont.Weight.Bold)
        return font

    def lines(self) -> int:
        """1, or 2 when its name is wider than the tile (French "Coucher de soleil")."""
        return 1 if QFontMetrics(self.words_font()).horizontalAdvance(tt(self.name)) <= self.minimumWidth() else 2

    def paintEvent(self, _event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        side = min(self.width() - 4, 52)
        swatch = QRectF((self.width() - side) / 2, 2, side, self.picture_height)
        path = QPainterPath()
        path.addRoundedRect(swatch, 8, 8)
        p.save()
        p.setClipPath(path)
        self.draw(p, swatch)
        p.restore()
        if self.isChecked():
            p.setPen(QPen(QColor(theme.ACCENT), 2))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(swatch.adjusted(-1, -1, 1, 1), 9, 9)
        p.setFont(self.words_font())
        p.setPen(QColor(theme.TEXT_BRIGHT))
        p.drawText(QRectF(0, swatch.bottom() + 4, self.width(), self.height() - swatch.bottom() - 4),
                   Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop | Qt.TextFlag.TextWordWrap, tt(self.name))
        p.end()


def _same(a: Any, b: Any) -> bool:
    if isinstance(a, str) and isinstance(b, str):
        if not a.strip() or not b.strip():
            return a.strip() == b.strip()
        return _qcolor(a) == _qcolor(b)
    return a == b


class ColorCard(CardDialog):
    """The Color sprig's pop-up. blooms: the blooms it can have another color in (by_bloom.bloom_list)."""

    def __init__(self, settings: dict[str, Any], blooms: list[tuple[str, str]], parent: QWidget | None = None):
        from sprigcast.app.by_bloom import ByBloom

        super().__init__(tt("Color"), parent, width=640)
        shell = LeafShell(self, "color")
        self.view = ColorView()
        shell.picture(self.view)

        self.fill = Segmented(list(FILLS), settings["fill"] if is_gradient(settings) else "solid")
        self.fill.setAccessibleName(tt("Fill"))
        self.fill.picked.connect(lambda _v: self._changed())
        shell.row(tt("Fill"), self.fill)

        looks = QHBoxLayout()
        looks.setSpacing(2)
        self.look_tiles: dict[str, GradientTile] = {}
        for name, look in LOOKS.items():
            def draw(p: QPainter, r: QRectF, look=look) -> None:
                _checker(p, r, 5)
                p.drawImage(r, color_image(look, 160, 110))

            tile = GradientTile(name, draw, QSize(58, 60), 36)
            tile.setAccessibleName(tt(name))
            tile.clicked.connect(lambda _=False, v=look: self._use_look(v))
            self.look_tiles[name] = tile
            looks.addWidget(tile, 1)
        for tile in self.look_tiles.values():
            tile.setFixedHeight(46 + 14 * max(t.lines() for t in self.look_tiles.values()))
        self.looks_row = QWidget()
        self.looks_row.setStyleSheet("background: transparent;")
        looks.setContentsMargins(12, 10, 12, 8)
        self.looks_row.setLayout(looks)
        shell.rows_box.addWidget(self.looks_row)

        middle = str(settings.get("middle_color", "") or "").strip()
        self.solid, self.start, self.middle, self.end = (
            ColorPill(value, self._changed) for value in (
                str(settings.get("color", "#000000ff")), str(settings.get("color", "#000000ff")), middle,
                str(settings.get("end_color", END))))
        for name, pill in (("Color", self.solid), ("Start", self.start), ("Middle", self.middle), ("End", self.end)):
            pill.setAccessibleName(tt(name))
            pill.setFixedWidth(PILL_W)
        self.solid_row = shell.row(tt("Color"), self.solid)
        self.middle_on = Switch()
        self.middle_on.setChecked(bool(middle))
        self.middle_on.setCursor(Qt.CursorShape.PointingHandCursor)
        self.middle_on.setAccessibleName(tt("Middle"))
        self.middle_on.toggled.connect(self._middle_switched)
        both = QHBoxLayout()
        both.setSpacing(12)
        both.addWidget(self.middle_on)
        both.addWidget(self.middle)
        self.angle = _number(settings.get("angle", ANGLE), 0, 360, "°")
        self.angle.setAccessibleName(tt("Angle"))
        self.angle.valueChanged.connect(lambda _v: self._changed())
        self.color_rows = [shell.row(tt("Start"), self.start), shell.row(tt("Middle"), both),
                           shell.row(tt("End"), self.end)]
        self.angle_row = shell.row(tt("Angle"), self.angle)

        size, self.width_box, self.height_box = _size_row(1, 1)
        for box, key, usual in ((self.width_box, "width", 1920), (self.height_box, "height", 1080)):
            box.setRange(1, MOST_PIXELS)
            try:
                box.setValue(int(settings.get(key, usual)))
            except (TypeError, ValueError, OverflowError):  # a saved size that isn't one: the usual size
                box.setValue(usual)
            box.valueChanged.connect(lambda _v: self._changed())
        shell.more_row(tt("Size"), size)
        self.by_bloom = ByBloom("color", blooms, settings)
        self.by_bloom.setStyleSheet(f"#{self.by_bloom.objectName()} {{ background: transparent; border: none; }}")
        self.by_bloom.layout().setContentsMargins(0, 0, 0, 0)
        shell.more_layout().addWidget(self.by_bloom)
        shell.name(leaf_name() or tt("Color"))
        shell.finish(["Size", "Another Color in Some Blooms"])
        self.yes = self.add_buttons(tr("Save"))
        self.foot_edge(16)
        self._show()

    def _use_look(self, look: dict[str, Any]) -> None:
        self.fill.set_value(look["fill"])
        self.start.set_value(look["color"])
        self.end.set_value(look["end_color"])
        self.middle.set_value(look["middle_color"])
        self.middle_on.blockSignals(True)
        self.middle_on.setChecked(bool(look["middle_color"]))
        self.middle_on.blockSignals(False)
        self.angle.setValue(look.get("angle", self.angle.value()))
        self._show()

    def _middle_switched(self, on: bool) -> None:
        if on and not self.middle.value():  # starts half way between the two: nothing changes until it's picked
            a, b = _qcolor(self.start.value()), _qcolor(self.end.value())
            half = [round((x + y) / 2) for x, y in zip(a.getRgb(), b.getRgb(), strict=True)]
            self.middle.set_value("#" + "".join(f"{v:02x}" for v in half))
        self._show()

    def _changed(self) -> None:
        gradient = self.fill.value() != "solid"
        # Solid and Start are the same color: picked in one, it is there when the fill changes
        if gradient and self.start.isHidden():
            self.start.set_value(self.solid.value())
        elif not gradient and self.solid.isHidden():
            self.solid.set_value(self.start.value())
        self._show()

    def _show(self) -> None:
        values = self.values()
        gradient = is_gradient(values)
        self.solid_row.setVisible(not gradient)
        self.solid.setVisible(not gradient)
        self.start.setVisible(gradient)
        for row in (self.looks_row, *self.color_rows):
            row.setVisible(gradient)
        self.angle_row.setVisible(values["fill"] == "straight")  # round has no angle
        self.middle.setVisible(self.middle_on.isChecked())
        self.view.show_settings(values)
        for name, tile in self.look_tiles.items():
            look = LOOKS[name]
            tile.setChecked(gradient and all(_same(values.get(k), v) for k, v in look.items()))
        if self.isVisible():
            QTimer.singleShot(0, self, self.adjustSize)

    def values(self) -> dict[str, Any]:
        fill = self.fill.value()
        out = {"fill": fill, "color": (self.solid if fill == "solid" else self.start).value(),
               "middle_color": self.middle.value() if self.middle_on.isChecked() else "", "end_color": self.end.value(),
               "angle": self.angle.value(), "width": self.width_box.value(), "height": self.height_box.value()}
        return {**out, **self.by_bloom.values()}
