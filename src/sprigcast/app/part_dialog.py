"""The New sprig pop-up: a name, a shape and whether to drop it into the bloom you're on, in one card."""

from __future__ import annotations

from PySide6.QtCore import QRectF, QSize, Qt
from PySide6.QtGui import QColor, QFont, QPainter
from PySide6.QtWidgets import QAbstractButton, QButtonGroup, QHBoxLayout, QLabel, QWidget

from sprigcast.app.modal import modal
from sprigcast.app import theme
from sprigcast.app.card import CardDialog
from sprigcast.app.labels import literal
from sprigcast.app.terms import SHOW
from sprigcast.core.scene import Scene, SceneCollection
from sprigcast.core.lang import tr, tt

EXAMPLES = "Webcam frame, Alerts, Brand bar"


class ShapeTile(QAbstractButton):
    """A pickable tile: the canvas drawn to shape, its name and size."""

    def __init__(self, name: str, width: int, height: int, parent: QWidget | None = None):
        super().__init__(parent)
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.name, self.w, self.h = name, width, height
        self.setFixedHeight(64)
        self.setMinimumWidth(120)

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(150, 64)  # two side by side fit the 460 card's Shape section

    def paintEvent(self, _event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        on = self.isChecked()
        r = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        hover = self.underMouse()
        p.setPen(QColor(theme.ACCENT if on else (theme.BUTTON_EDGE_HOVER if hover else theme.BUTTON_EDGE)))
        p.setBrush(QColor(theme.SELECT_BG if on else (theme.BUTTON_HOVER if hover else theme.BUTTON)))
        p.drawRoundedRect(r, 16, 16)
        box_h = 34.0
        box_w = box_h * self.w / self.h
        if box_w > 44:
            box_w, box_h = 44.0, 44.0 * self.h / self.w
        glyph = QRectF(r.x() + 14 + (44 - box_w) / 2, r.center().y() - box_h / 2, box_w, box_h)
        p.setPen(Qt.PenStyle.NoPen)
        # picked: the glyph and words in the pick's own ink, so they stand off its fill in Light too
        p.setBrush(QColor(theme.SELECT_TEXT if on else theme.LEAF_OFF))
        p.drawRoundedRect(glyph, 4, 4)
        x = r.x() + 14 + 44 + 12
        font = QFont(self.font())
        font.setWeight(QFont.Weight.DemiBold)
        p.setFont(font)
        p.setPen(QColor(theme.SELECT_TEXT if on else theme.TEXT_BRIGHT))
        p.drawText(QRectF(x, r.y() + 12, r.right() - x, 20), Qt.AlignmentFlag.AlignLeft, self.name)
        small = QFont(self.font())
        small.setPixelSize(11)
        p.setFont(small)
        p.setPen(QColor(theme.SELECT_TEXT if on else theme.MUTED))
        p.drawText(QRectF(x, r.y() + 33, r.right() - x, 18), Qt.AlignmentFlag.AlignLeft, f"{self.w}×{self.h}")
        p.end()

    def enterEvent(self, event) -> None:  # noqa: N802
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802
        self.update()
        super().leaveEvent(event)


class NewPartDialog(CardDialog):
    def __init__(self, collection: SceneCollection, show: Scene | None, parent: QWidget | None = None,
                 canvas: str | None = None):
        super().__init__(tt("New sprig"), parent, width=460)
        self.add_close()  # (V1 mockup 45) the red × at the top right; Name and Shape in titled cards
        self.name = self.line_edit(EXAMPLES)
        naming = self.section("Name")
        naming.addWidget(self.name)
        shaping = self.section("Shape")
        shapes = QHBoxLayout()
        shapes.setSpacing(10)
        self.shape_group = QButtonGroup(self)
        self.shape_group.setExclusive(True)
        # (user 2026-12-09) the shape starts on the canvas tab you're on: Vertical picked makes a vertical sprig,
        # not Horizontal to switch every time
        ids = [c.id for c in collection.canvases]
        default = canvas if canvas in ids else show.canvas if show is not None else ids[0]
        for canvas in collection.canvases:
            tile = ShapeTile(canvas.id.capitalize(), canvas.width, canvas.height)
            tile.setProperty("canvas", canvas.id)
            tile.setChecked(canvas.id == default)
            self.shape_group.addButton(tile)
            shapes.addWidget(tile, 1)
        shaping.addLayout(shapes)
        from sprigcast.app.live_stage import Switch

        self.add_to_show = Switch()
        self.add_to_show.setChecked(show is not None)
        # (user 2026-12-02) "Add to this bloom": the bloom's own name in it read like a game's; the switch at the right
        self.add_label = QLabel(tt("Add to this {SHOW}", SHOW=SHOW) if show is not None else "")
        self.add_label.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; font-weight: 700; background: transparent;")
        if show is not None:
            self.add_to_show.setAccessibleName(tr("Add to “{value}”", value=literal(show.name)))
            self.add_label.setToolTip(literal(show.name))
        self.add_row = QWidget()
        row = QHBoxLayout(self.add_row)
        row.setContentsMargins(2, 2, 0, 0)
        row.setSpacing(10)
        row.addWidget(self.add_label)
        row.addStretch(1)
        row.addWidget(self.add_to_show)
        self.add_row.setVisible(show is not None)
        self.body.addWidget(self.add_row)
        # (user 2026-12-03) just "Create", in Save's green (faded until it has a name)
        self.ok = self.add_buttons(tt("Create"))
        from sprigcast.app.card import SAVE_PILL

        self.ok.setStyleSheet(SAVE_PILL)
        self.name.textChanged.connect(lambda text: self.ok.setEnabled(bool(text.strip())))
        self.ok.setEnabled(False)
        self.name.setFocus()

    def values(self) -> tuple[str, str, bool]:
        """(name, canvas id, add to the show)."""
        checked = self.shape_group.checkedButton()
        return (self.name.text().strip(), str(checked.property("canvas")),
                self.add_row.isVisibleTo(self) and self.add_to_show.isChecked())

    @staticmethod
    def ask(collection: SceneCollection, show: Scene | None, parent: QWidget | None = None,
            canvas: str | None = None) -> tuple[str, str, bool] | None:
        dialog = NewPartDialog(collection, show, parent, canvas)
        if not modal(dialog):
            return None
        name, canvas_id, add = dialog.values()
        return (name, canvas_id, add) if name else None
