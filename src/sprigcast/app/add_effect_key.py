"""Settings > Hotkeys > Effects > Add (Petal pc-08 HOTKEYS2-SPEC): pick a sprig, where, one of the effects it can do
there, and press its key."""

from __future__ import annotations

from PySide6.QtCore import QRect, QSize, Qt
from PySide6.QtGui import QColor, QFontMetrics, QKeySequence, QPainter, QPen
from PySide6.QtWidgets import QAbstractButton, QComboBox, QGridLayout, QSizePolicy, QWidget

from sprigcast.app import theme
from sprigcast.app.card import CardDialog, combo
from sprigcast.app.effect_keys import EFFECTS, Effect, by_sprig
from sprigcast.app.hotkeys_dialog import KEY_W, HotkeyBox
from sprigcast.app.menu_look import line_icon
from sprigcast.app.settings_cards import Block
from sprigcast.app.settings_parts import CardRow
from sprigcast.core.lang import tr, tt

WIDE = 520
ACROSS = 4


class EffectTile(QAbstractButton):
    """An effect: its line icon over its name, ringed when it's the one picked."""

    TALL, MARK = 76, 20

    def __init__(self, what: str):
        super().__init__()
        self.what = what
        name, icon = EFFECTS[what]
        self.setText(tt(name))
        self.setAccessibleName(self.text())
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedHeight(self.TALL)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self._mark = line_icon(icon, self.MARK)

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(110, self.TALL)

    def paintEvent(self, _event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        picked = self.isChecked()
        warm = self.underMouse() or picked
        p.setBrush(QColor(theme.RAISED if warm else theme.BG))
        p.setPen(QPen(QColor(theme.TEXT_BRIGHT if picked or self.hasFocus() else theme.PANE_LINE), 2 if picked else 1))
        p.drawRoundedRect(self.rect().toRectF().adjusted(1, 1, -1, -1), 11, 11)
        font = self.font()
        font.setWeight(font.Weight.Bold)
        room, flags = self.width() - 10, int(Qt.AlignmentFlag.AlignHCenter | Qt.TextFlag.TextWordWrap)
        for size in (13, 12, 11):  # (a long name in another language: two lines, then smaller, then three)
            font.setPixelSize(size)
            need = QFontMetrics(font).boundingRect(QRect(0, 0, room, 200), flags, self.text())
            if need.width() <= room and need.height() <= 36:
                break
        words = min(need.height(), self.height() - self.MARK - 10)
        gap = 6 if words < 40 else 2
        top = (self.height() - self.MARK - gap - words) // 2
        p.drawPixmap((self.width() - self.MARK) // 2, top, self._mark.pixmap(QSize(self.MARK, self.MARK)))
        p.setFont(font)
        p.setPen(QColor(theme.TEXT_BRIGHT))
        p.drawText(QRect(5, top + self.MARK + gap, room, words + 2), flags, self.text())
        p.end()

    def enterEvent(self, event) -> None:  # noqa: N802
        super().enterEvent(event)
        self.update()

    def leaveEvent(self, event) -> None:  # noqa: N802
        super().leaveEvent(event)
        self.update()


def _pick(name: str) -> QComboBox:
    box = combo()
    box.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
    box.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
    box.setAccessibleName(name)
    return box


class AddEffectKey(CardDialog):
    """modal(AddEffectKey(effects, keys, parent)); accepted: answer() is the action and its key. keys: the keys set
    now, so an effect that has one shows it."""

    MOST = 330  # a pick is as wide as its longest name, up to here

    def __init__(self, effects: list[Effect], keys: dict[str, QKeySequence], parent: QWidget | None = None):
        super().__init__("Add an Effect Key", parent, WIDE + 40)  # (its margins)
        self.flat_shell()
        self._head.setStyleSheet(f"#popHead {{ background: {theme.PANE_TITLE}; border: none;"
                                 f" border-bottom: 1px solid {theme.PANE_LINE}; border-top-left-radius: 17px;"
                                 " border-top-right-radius: 17px; }")
        self._head.layout().setContentsMargins(20, 15, 20, 13)
        self.keys = keys
        self.sprigs = by_sprig(effects)
        self.what = next(iter(EFFECTS))
        self.body.setContentsMargins(20, 6, 20, 6)
        self.body.setSpacing(0)
        self.sprig, self.where = _pick(tt("Sprig")), _pick(tt("Where"))
        self.sprig.addItems(list(self.sprigs))
        self._fit(self.sprig)
        self.box = HotkeyBox(QKeySequence(), tt("Keys||hotkey"), KEY_W)
        self.tiles: dict[str, EffectTile] = {}
        holder = QWidget()
        self.grid = QGridLayout(holder)
        self.grid.setContentsMargins(0, 14, 0, 14)
        self.grid.setSpacing(10)
        for column in range(ACROSS):
            self.grid.setColumnStretch(column, 1)
        rows = [CardRow(tt("Sprig"), self.sprig), CardRow(tt("Where"), self.where), Block(holder, 0, 0),
                CardRow(tt("Keys||hotkey"), self.box)]
        for row in rows:
            row.setMinimumHeight(56)
            self.body.addWidget(row)
        rows[-1].setProperty("last", True)
        self.ok = self.add_buttons("Add")
        self.sprig.currentIndexChanged.connect(self._sprig_picked)
        self.where.currentIndexChanged.connect(self._show_effects)
        self.box.keySequenceChanged.connect(self._ready)
        self._sprig_picked()

    def _fit(self, box: QComboBox) -> None:
        box.ensurePolished()
        widest = max((box.fontMetrics().horizontalAdvance(box.itemText(i)) for i in range(box.count())), default=0)
        box.setFixedWidth(max(110, min(self.MOST, widest + 54)))

    def _sprig_picked(self, *_args) -> None:
        was = self.where.currentText()
        wheres = list(self.sprigs.get(self.sprig.currentText(), {}))
        self.where.blockSignals(True)
        self.where.clear()
        self.where.addItems(wheres)
        self.where.setCurrentIndex(wheres.index(was) if was in wheres else 0)
        self.where.blockSignals(False)
        self._fit(self.where)
        self._show_effects()

    def _here(self) -> dict[str, Effect]:
        return self.sprigs.get(self.sprig.currentText(), {}).get(self.where.currentText(), {})

    def _show_effects(self, *_args) -> None:
        """Only what that sprig can do there."""
        here = [what for what in EFFECTS if what in self._here()]
        for tile in self.tiles.values():
            self.grid.removeWidget(tile)
            tile.setVisible(tile.what in here)
        for at, what in enumerate(here):
            tile = self.tiles.get(what)
            if tile is None:
                tile = self.tiles[what] = EffectTile(what)
                tile.clicked.connect(lambda _on=False, what=what: self.pick(what))
            self.grid.addWidget(tile, *divmod(at, ACROSS))
        self.pick(self.what if self.what in here else here[0] if here else "")

    def pick(self, what: str) -> None:
        self.what = what
        for tile in self.tiles.values():
            tile.setChecked(tile.what == what)
        effect = self._here().get(what)
        kept = self.keys.get(effect.action) if effect is not None else None
        if kept is not None and not kept.isEmpty():  # it has one already: shown, to be changed
            self.box.setKeySequence(kept)
        elif self.box.keySequence() in self.keys.values():
            self.box.clear()  # (that was another effect's own)
        self._ready()

    def _ready(self, *_args) -> None:
        self.ok.setEnabled(not self.box.keySequence().isEmpty() and self.what in self._here())
        self.ok.setToolTip("" if self.ok.isEnabled() else tr("Click, then press the keys. Backspace clears it."))

    def answer(self) -> tuple[Effect, QKeySequence]:
        return self._here()[self.what], self.box.keySequence()
