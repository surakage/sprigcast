"""Lists as cards (user 2026-12-27, on Tier Vote's settings: "redesign the settings so that it does not look clunky
and a long list... maybe something similar like punishment"; Petal pc-08 TIER-VOTE-SPEC, which the user called "a lot
better"): every entry of a list is a card, three across, the last one a dashed "+ Add"; a card opens in the same panel
to its name and its items as picture tiles, five across.

The card pieces (Card, Short, Lines, number) began in Streamer Punishments (app/punishment_cards.py), which still
uses them from here, so the two look the same.

A plugin asks for it with
    list_cards = {"lists": {"title": "Lists", "icon": "pack:layers", "new": "New List", "most": 12,
                            "count": ("{n} items", "1 item"), "picture": picture_of, "keep": keep_picture}}
The setting stays the plugin's own text, one entry a line: `Name | item, item, item` (a ":" for the "|" is read too).
A line is written again only when its entry is changed here, so every other line stays exactly as it was typed.
`picture(name, item)` gives an item's picture file (or ""), `keep(name, item, file)` keeps a picked one and gives
the file kept; without them the tiles are names only.
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QImage, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import (
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from sprigcast.app import icons, theme
from sprigcast.app.card import FIELD_STYLE
from sprigcast.app.press_room import give_room
from sprigcast.core.lang import tr, tt

log = logging.getLogger(__name__)

ACROSS = 3  # cards in a line
CARD_H = 96  # a card with an icon over its words (Punishments)
LIST_CARD_H = 68  # a list's card: its icon beside its words
TILES_ACROSS, TILE_H = 5, 84
NAME_MOST, ITEM_MOST = 40, 28
PICTURE_TYPES = (".png", ".jpg", ".jpeg", ".webp")


class Lines(QWidget):
    """The setting's text, held for the pop-up (its cards write it)."""

    textChanged = Signal(str)  # noqa: N815 (Qt's name, so the form treats it like a text box)

    def __init__(self, text: str):
        super().__init__()
        self._text = str(text or "")
        self.hide()

    def text(self) -> str:
        return self._text

    def setText(self, text: str) -> None:  # noqa: N802
        if text != self._text:
            self._text = str(text or "")
            self.textChanged.emit(self._text)


class Card(QFrame):
    """A punishment's card: its kind's icon in a quiet square, its name and one short line. The empty one adds."""

    clicked = Signal()

    def __init__(self, icon: str, name: str, note: str = "", empty: bool = False, tall: int = CARD_H,
                 middle: bool = False, tail: str = ""):
        super().__init__()
        self.setObjectName("punishCard")
        self.setFixedHeight(tall)
        self.setMinimumWidth(96)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        note += tail
        self.setAccessibleName(f"{name}, {note}" if note else name)
        self.setToolTip(name)
        edge = f"1px dashed {theme.MUTED}" if empty else f"1px solid {theme.EDGE_STRONG}"
        self.setStyleSheet(f"#punishCard {{ background: {'transparent' if empty else theme.RAISED}; border: {edge};"
                           f" border-radius: 12px; }} #punishCard:hover, #punishCard:focus {{ border-color:"
                           f" {theme.ACCENT}; }}")
        box = QVBoxLayout(self)
        box.setContentsMargins(12, 10, 12, 10)
        box.setSpacing(3)
        if empty:  # (user 12-27) a plain green "+ Add", no ring
            box.addWidget(self._add(name), 0, Qt.AlignmentFlag.AlignCenter)
            return
        where = Qt.AlignmentFlag.AlignHCenter if middle else Qt.AlignmentFlag.AlignLeft
        self.icon = QLabel()
        self.icon.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.icon.setPixmap(icons.pixmap(icon, theme.TEXT_BRIGHT, 26 if middle else 16, 2.0))
        self.icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        if middle:
            self.icon.setStyleSheet("background: transparent; border: none;")
            box.addStretch(1)
        else:
            self.icon.setFixedSize(30, 30)
            self.icon.setStyleSheet(f"background: {theme.PANE_FILL}; border: 1px solid {theme.PANE_LINE};"
                                    " border-radius: 8px;")
        box.addWidget(self.icon, 0, where)
        self.words = []
        for text, look in ((name, f"color: {theme.TEXT_BRIGHT}; font-weight: 800; font-size: 14px;"),
                           (note, f"color: {theme.LABEL}; font-weight: 700; font-size: 12px;")):
            if not text:
                continue
            label = Short(text, tail if text == note else "")
            label.setStyleSheet(look + " background: transparent; border: none;")
            label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
            if middle:
                label.setAlignment(Qt.AlignmentFlag.AlignHCenter)
            box.addWidget(label)
            self.words.append(label)
        box.addStretch(1)

    def _add(self, name: str) -> QWidget:
        """The empty card's green plus and its word."""
        holder = QWidget()
        holder.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        holder.setStyleSheet("background: transparent; border: none;")
        line = QHBoxLayout(holder)
        line.setContentsMargins(0, 0, 0, 0)
        line.setSpacing(7)
        self.icon = QLabel()
        plus = QPixmap(26, 26)
        plus.setDevicePixelRatio(2.0)
        plus.fill(Qt.GlobalColor.transparent)
        p = QPainter(plus)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(QPen(QColor(theme.ACCENT), 2.6, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.drawLine(QPointF(6.5, 2.3), QPointF(6.5, 10.7))
        p.drawLine(QPointF(2.3, 6.5), QPointF(10.7, 6.5))
        p.end()
        self.icon.setPixmap(plus)
        word = QLabel(name)
        word.setStyleSheet(f"color: {theme.ACCENT}; font-weight: 800; font-size: 14px;")
        line.addWidget(self.icon)
        line.addWidget(word)
        self.words = [word]
        return holder

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton and self.rect().contains(event.position().toPoint()):
            self.clicked.emit()

    def keyPressEvent(self, event) -> None:  # noqa: N802
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
            self.clicked.emit()
        else:
            super().keyPressEvent(event)


class Short(QLabel):
    """Words that end in "…" when their card hasn't room (the whole name is the card's tooltip). `tail` always
    shows: a long leaf's name is cut, never its seconds."""

    def __init__(self, text: str, tail: str = ""):
        super().__init__(text)
        self.full, self.tail = text.removesuffix(tail), tail

    def minimumSizeHint(self) -> QSize:  # noqa: N802
        return QSize(20, super().minimumSizeHint().height())

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        fm = self.fontMetrics()
        room = event.size().width() - (fm.horizontalAdvance(self.tail) if self.tail else 0)
        self.setText(fm.elidedText(self.full, Qt.TextElideMode.ElideRight, room) + self.tail)


def number(least: int, most: int, unit: str) -> tuple[QSpinBox, QWidget]:
    from sprigcast.app.settings_dialog import _snug_number

    box = QSpinBox()
    box.setRange(least, most)
    _snug_number(box, str(most), "")
    holder = QWidget()
    line = QHBoxLayout(holder)
    line.setContentsMargins(0, 0, 0, 0)
    line.setSpacing(8)
    line.addWidget(box)
    words = QLabel(tr(unit))
    words.setMinimumWidth(40)
    words.setStyleSheet(f"color: {theme.LABEL}; font-weight: 700; background: transparent;")
    line.addWidget(words)
    holder.words = words
    return box, holder


# A list of lists ---------------------------------------------------------------------------------------------------

class Entry:
    """One line of the setting: a name and its items. `raw` is the line as it was, kept until something changes."""

    def __init__(self, raw: str = "", name: str = "", items: list[str] | None = None):
        self.raw, self.name, self.items = raw, name, list(items or [])
        self.good = bool(name)

    def line(self) -> str:
        return self.raw if self.raw else f"{self.name} | {', '.join(self.items)}"

    def touched(self) -> None:
        self.raw = ""


def read(text: str) -> list[Entry]:
    """Every line as an Entry; a line that isn't `Name | items` is kept as it is and has no card."""
    out = []
    for line in str(text or "").splitlines():
        name, _, items = line.partition("|") if "|" in line else line.partition(":")
        names = [i.strip() for i in items.split(",") if i.strip()]
        if name.strip() and names:
            out.append(Entry(line, name.strip(), names))
        elif line.strip():
            bad = Entry(line)
            out.append(bad)
    return out


def write(entries: list[Entry]) -> str:
    return "\n".join(entry.line() for entry in entries if entry.raw or (entry.name and entry.items))


def clean(words: str, most: int) -> str:
    """A name fit for its line: no separator of the line's own, no more than fits a card."""
    for mark in ("|", ",", "\n", "\r"):
        words = words.replace(mark, " ")
    return " ".join(words.split())[:most]


class ListCard(Card):
    """A list's card (Petal: 64 high, a line icon in a quiet square beside its name and count; the name takes two
    lines before it is ever cut)."""

    asked = Signal(object)  # a right-click: where, for its menu

    def __init__(self, icon: str, name: str, note: str):
        QFrame.__init__(self)
        self.setObjectName("punishCard")
        self.setFixedHeight(LIST_CARD_H)  # every card one height: a two-line name still fits
        self.setMinimumWidth(96)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.setAccessibleName(f"{name}, {note}")
        self.setStyleSheet(f"#punishCard {{ background: {theme.RAISED}; border: 1px solid {theme.EDGE_STRONG};"
                           f" border-radius: 12px; }} #punishCard:hover, #punishCard:focus {{ border-color:"
                           f" {theme.ACCENT}; }}")
        line = QHBoxLayout(self)
        line.setContentsMargins(12, 4, 12, 4)
        line.setSpacing(12)
        self.icon = QLabel()
        self.icon.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.icon.setPixmap(icons.pixmap(icon, theme.TEXT_BRIGHT, 16, 2.0))
        self.icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.icon.setFixedSize(30, 30)
        self.icon.setStyleSheet(f"background: {theme.PANE_FILL}; border: 1px solid {theme.PANE_LINE};"
                                " border-radius: 8px;")
        line.addWidget(self.icon, 0, Qt.AlignmentFlag.AlignVCenter)
        words = QVBoxLayout()
        words.setSpacing(0)
        words.addStretch(1)
        title = QLabel(name)
        title.setWordWrap(True)
        title.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; font-weight: 800; font-size: 14px; background: transparent;"
                            " border: none;")
        count = QLabel(note)
        count.setStyleSheet(f"color: {theme.LABEL}; font-weight: 700; font-size: 12px; background: transparent;"
                            " border: none;")
        for label in (title, count):
            label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
            words.addWidget(label)
        words.addStretch(1)
        line.addLayout(words, 1)
        self.words = [title, count]

    def contextMenuEvent(self, event) -> None:  # noqa: N802
        self.asked.emit(event.globalPos())


class Tile(QFrame):
    """An item as a picture tile: its picture (or a quiet picture mark) over its name. The last one adds."""

    clicked = Signal()

    def __init__(self, name: str, file: str = "", add: bool = False):
        super().__init__()
        self.name, self.file, self.add, self.lit = name, file, add, False
        self.setFixedHeight(TILE_H)
        self.setMinimumWidth(64)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.setAccessibleName(name)
        self.setToolTip("" if add else name)
        self._shot: tuple[tuple, QImage] | None = None

    def set_lit(self, lit: bool) -> None:
        if lit != self.lit:
            self.lit = lit
            self.update()

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton and self.rect().contains(event.position().toPoint()):
            self.clicked.emit()

    def keyPressEvent(self, event) -> None:  # noqa: N802
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
            self.clicked.emit()
        else:
            super().keyPressEvent(event)

    def _picture(self, w: int, h: int) -> QImage | None:
        """The picture filling w x h in its own shape (cut at the sides, never stretched), read once per size."""
        key = (self.file, w, h)
        if self._shot is None or self._shot[0] != key:
            image = QImage(self.file) if self.file else QImage()
            if not image.isNull():
                image = image.scaled(w, h, Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                                     Qt.TransformationMode.SmoothTransformation)
                image = image.copy((image.width() - w) // 2, (image.height() - h) // 2, w, h)
            self._shot = (key, image)
        return None if self._shot[1].isNull() else self._shot[1]

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        box = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        path = QPainterPath()
        path.addRoundedRect(box, 10, 10)
        hot = self.lit or self.underMouse() or self.hasFocus()
        if self.add:
            p.setPen(QPen(QColor(theme.ACCENT if hot else theme.MUTED), 1, Qt.PenStyle.DashLine))
            p.drawPath(path)
            font = self.font()
            font.setPixelSize(14)
            font.setWeight(font.Weight.ExtraBold)
            p.setFont(font)
            words = tt("Add")
            wide = p.fontMetrics().horizontalAdvance(words)
            x = box.center().x() - (wide + 18) / 2
            y = box.center().y()
            p.setPen(QPen(QColor(theme.ACCENT), 2.4, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            p.drawLine(QPointF(x + 5, y - 4.5), QPointF(x + 5, y + 4.5))
            p.drawLine(QPointF(x + 0.5, y), QPointF(x + 9.5, y))
            p.setPen(QColor(theme.ACCENT))
            p.drawText(QRectF(x + 18, box.y(), wide + 4, box.height()), Qt.AlignmentFlag.AlignVCenter, words)
            p.end()
            return
        p.fillPath(path, QColor(theme.RAISED))
        band = 24.0
        well = QRectF(box.x() + 4, box.y() + 4, box.width() - 8, box.height() - band - 6)
        ratio = self.devicePixelRatioF()
        shot = self._picture(int(well.width() * ratio), int(well.height() * ratio)) if self.file else None
        inner = QPainterPath()
        inner.addRoundedRect(well, 7, 7)
        if shot is not None:
            p.save()
            p.setClipPath(inner)
            p.drawImage(well, shot)
            p.restore()
        else:  # no picture yet: a quiet picture mark in a darker well
            p.fillPath(inner, QColor(theme.BG))
            mark = icons.pixmap("picture", theme.LABEL, 18, 2.0)
            p.drawPixmap(QPointF(well.center().x() - 9, well.center().y() - 9), mark)
        font = self.font()
        font.setPixelSize(12)
        font.setWeight(font.Weight.Bold)
        p.setFont(font)
        p.setPen(QColor(theme.TEXT_BRIGHT))
        room = QRectF(box.x() + 5, box.bottom() - band, box.width() - 10, band)
        p.drawText(room, Qt.AlignmentFlag.AlignCenter,
                   p.fontMetrics().elidedText(self.name, Qt.TextElideMode.ElideRight, int(room.width())))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(QColor(theme.ACCENT), 2) if hot else QPen(QColor(theme.EDGE_STRONG), 1))
        p.drawPath(path)
        p.end()

    def enterEvent(self, event) -> None:  # noqa: N802
        self.update()

    def leaveEvent(self, event) -> None:  # noqa: N802
        self.update()


def _field(text: str, most: int, name: str) -> QLineEdit:
    box = QLineEdit(text)
    box.setMaxLength(most)
    box.setStyleSheet(FIELD_STYLE)
    box.setFixedWidth(200)
    box.setAccessibleName(name)
    return box


def _line(name: str, control: QWidget) -> QWidget:
    """A row of the opened list: the pop-up's own row (its bold name at the left, its control at the right edge)."""
    from sprigcast.app.settings_parts import SetRow

    row = SetRow(name, control)
    row.setMinimumHeight(48)
    return row


def _rule() -> QFrame:
    rule = QFrame()
    rule.setFixedHeight(1)
    rule.setStyleSheet(f"background: {theme.PANE_LINE}; border: none;")
    return rule


class ListCards(QWidget):
    """The setting's editor: its lists as cards, and the opened one's name and item tiles. It holds the setting's
    text like a text box does (text, setText, textChanged), so the pop-up saves it as before."""

    textChanged = Signal(str)  # noqa: N815 (Qt's name, so the form treats it like a text box)
    own_row = True  # the whole width of its panel, no name beside it

    def __init__(self, text: str, spec: dict[str, Any]):
        super().__init__()
        self.spec = dict(spec)
        self.title = tt(str(spec.get("title") or "Lists"))
        self.most = int(spec.get("most") or 12)
        self.entries = read(text)
        self.opened: Entry | None = None
        self.item: int | None = None  # the pressed tile's place in the opened list
        self._filling = False
        self.setStyleSheet("background: transparent;")
        box = QVBoxLayout(self)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(0)

        # The cards
        self.cards_page = QWidget()
        self.grid = QGridLayout(self.cards_page)
        self.grid.setContentsMargins(0, 6, 0, 8)
        self.grid.setSpacing(10)
        for col in range(ACROSS):
            self.grid.setColumnStretch(col, 1)
        self.cards: list[QWidget] = []
        box.addWidget(self.cards_page)
        self.under = _rule()  # the line over the row that follows the cards
        box.addWidget(self.under)

        # An opened list
        from sprigcast.app.event_list import BACK_ICON

        self.edit_page = QWidget()
        page = QVBoxLayout(self.edit_page)
        page.setContentsMargins(0, 0, 0, 8)
        page.setSpacing(0)
        top = QHBoxLayout()
        top.setContentsMargins(0, 2, 0, 6)
        self.back_link = QPushButton()
        self.back_link.setObjectName("eventBack")
        self.back_link.setCursor(Qt.CursorShape.PointingHandCursor)
        self.back_link.setAutoDefault(False)
        self.back_link.setToolTip(tr("Back to {list}").replace("{list}", self.title))
        self.back_link.setStyleSheet(
            f"#eventBack {{ background: transparent; border: none; padding: 3px 0px 0px 0px; text-align: left;"
            f" color: {theme.TEXT_BRIGHT}; font-weight: 800; font-size: 14px; }}"
            f"#eventBack:hover {{ color: {theme.ACCENT}; }}")
        self.back_link.setFixedHeight(28)
        self.back_link.setIcon(icons.icon("chevron-left", theme.TEXT_BRIGHT, BACK_ICON))
        self.back_link.setIconSize(QSize(BACK_ICON, BACK_ICON))
        self.back_link.clicked.connect(self.back)
        top.addWidget(self.back_link, 1)
        small = theme.button_style(14, "5px 14px")
        self.add_pictures = QPushButton(tt("Add Pictures"))
        self.add_pictures.setStyleSheet(small)
        self.add_pictures.setCursor(Qt.CursorShape.PointingHandCursor)
        self.add_pictures.setAutoDefault(False)
        self.add_pictures.clicked.connect(self._pick_pictures)
        if not callable(self.spec.get("keep")):  # (hidden only: shown before it has a parent, it flashed as a window)
            self.add_pictures.hide()
        top.addWidget(self.add_pictures)
        page.addLayout(top)
        page.addWidget(_rule())
        self.name = _field("", NAME_MOST, tr("Name"))
        self.name.textEdited.connect(self._renamed)
        page.addWidget(_line("Name", self.name))
        page.addWidget(_rule())
        self.tiles_box = QWidget()
        self.tile_grid = QGridLayout(self.tiles_box)
        self.tile_grid.setContentsMargins(0, 10, 0, 10)
        self.tile_grid.setSpacing(8)
        for col in range(TILES_ACROSS):
            self.tile_grid.setColumnStretch(col, 1)
        self.tiles: list[Tile] = []
        page.addWidget(self.tiles_box)

        # The pressed tile's own card
        self.item_card = QFrame()
        self.item_card.setObjectName("itemCard")
        self.item_card.setStyleSheet(f"#itemCard {{ background: {theme.PANE_FILL}; border: 1px solid {theme.PANE_LINE};"
                                     " border-radius: 12px; }")
        inside = QVBoxLayout(self.item_card)
        inside.setContentsMargins(14, 4, 14, 4)
        inside.setSpacing(0)
        bar = QHBoxLayout()
        bar.setContentsMargins(0, 4, 0, 4)
        self.item_title = QLabel()
        self.item_title.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; font-weight: 800; font-size: 14px;"
                                      " background: transparent; border: none;")
        bar.addWidget(self.item_title, 1)
        self.item_bin = QPushButton()
        self.item_bin.setIcon(icons.icon("trash", theme.DANGER if hasattr(theme, "DANGER") else "#ff6b6b", 16))
        self.item_bin.setIconSize(QSize(16, 16))
        self.item_bin.setFixedSize(28, 28)
        self.item_bin.setCursor(Qt.CursorShape.PointingHandCursor)
        self.item_bin.setAutoDefault(False)
        self.item_bin.setToolTip(tr("Remove"))
        self.item_bin.setAccessibleName(tr("Remove"))
        self.item_bin.setStyleSheet("QPushButton { background: transparent; border: none; border-radius: 8px; }"
                                    f" QPushButton:hover {{ background: {theme.RAISED}; }}")
        self.item_bin.clicked.connect(self._remove_item)
        bar.addWidget(give_room(self.item_bin))
        inside.addLayout(bar)
        inside.addWidget(_rule())
        self.item_name = _field("", ITEM_MOST, tr("Name"))
        self.item_name.textEdited.connect(self._item_renamed)
        inside.addWidget(_line("Name", self.item_name))
        self.picture_rule = _rule()
        inside.addWidget(self.picture_rule)
        self.change_picture = QPushButton(tt("Change Picture"))
        self.change_picture.setStyleSheet(small)
        self.change_picture.setCursor(Qt.CursorShape.PointingHandCursor)
        self.change_picture.setAutoDefault(False)
        self.change_picture.clicked.connect(self._pick_picture)
        self.picture_row = _line("Picture", self.change_picture)
        inside.addWidget(self.picture_row)
        for part in (self.picture_rule, self.picture_row):
            part.setVisible(callable(self.spec.get("keep")))
        page.addWidget(self.item_card)
        box.addWidget(self.edit_page)

        self.delete_button = QPushButton(tt("Delete List"))
        self.delete_button.setStyleSheet(theme.REMOVE_PILL)
        self.delete_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.delete_button.setAutoDefault(False)
        self.delete_button.clicked.connect(self.delete)
        self.delete_button.hide()
        self._deal()
        self._turn(False)

    # The setting's text ----------------------------------------------------------------------------------------

    def text(self) -> str:
        return write(self.entries)

    def setText(self, text: str) -> None:  # noqa: N802
        if text != self.text():
            self.entries = read(text)
            self.opened = None
            self._deal()
            self._turn(False)
            self.textChanged.emit(self.text())

    def _changed(self, entry: Entry | None = None) -> None:
        if entry is not None:
            entry.touched()
        self.textChanged.emit(self.text())

    def lists(self) -> list[Entry]:
        return [entry for entry in self.entries if entry.good]

    # The cards -------------------------------------------------------------------------------------------------

    def _count(self, n: int) -> str:
        many, one = self.spec.get("count") or ("{n} items", "1 item")
        return tr(one) if n == 1 else tr(many).replace("{n}", str(n))

    def _deal(self) -> None:
        for card in self.cards:
            self.grid.removeWidget(card)
            card.hide()
            card.deleteLater()
        self.cards = []
        icon = str(self.spec.get("icon") or "pack:layers")
        for entry in self.lists():
            card = ListCard(icon, entry.name, self._count(len(entry.items)))
            card.clicked.connect(lambda e=entry: self.open(e))
            card.asked.connect(lambda where, e=entry: self._menu(e, where))
            self.cards.append(card)
        empty = Card("", tt("Add"), empty=True, tall=LIST_CARD_H)
        empty.clicked.connect(self.add)
        self.cards.append(empty)
        for n, card in enumerate(self.cards):
            self.grid.addWidget(card, *divmod(n, ACROSS))
        self._refit()

    def _menu(self, entry: Entry, where) -> None:
        from sprigcast.app.menu_look import V1Menu, danger

        menu = V1Menu("", self)  # (Petal, build 16 row 22) the shared menu: line icons, a red Delete
        play = self.spec.get("play")
        if callable(play):
            menu.addAction(tt("Play Now"), lambda: play(entry.name))
        menu.addAction(tt("Duplicate"), lambda: self.duplicate(entry))
        at = self.entries.index(entry)
        good = self.lists()
        if good.index(entry) > 0:
            menu.addAction(tt("Move Earlier"), lambda: self.move(entry, -1))
        if good.index(entry) < len(good) - 1:
            menu.addAction(tt("Move Later"), lambda: self.move(entry, 1))
        danger(menu.addAction(tt("Delete"), lambda: self.delete(self.entries[at], ask=True)))
        menu.exec(where)

    def _free_name(self, wanted: str) -> str:
        taken = {entry.name.lower() for entry in self.lists()}
        name, n = wanted, 2
        while name.lower() in taken:
            name, n = f"{wanted[:NAME_MOST - 3]} {n}", n + 1
        return name

    def add(self) -> None:
        entry = Entry("", self._free_name(tr(str(self.spec.get("new") or "New List"))), [])
        self.entries.append(entry)
        self.open(entry)
        self.name.setFocus()
        self.name.selectAll()

    def duplicate(self, entry: Entry) -> None:
        copy = Entry("", self._free_name(entry.name), entry.items)
        self.entries.insert(self.entries.index(entry) + 1, copy)
        keep, picture = self.spec.get("keep"), self.spec.get("picture")
        if callable(keep) and callable(picture):
            for item in entry.items:
                file = picture(entry.name, item)
                if file:
                    keep(copy.name, item, file)
        self._changed()
        self._deal()

    def move(self, entry: Entry, by: int) -> None:
        good = self.lists()
        other = good[good.index(entry) + by]
        a, b = self.entries.index(entry), self.entries.index(other)
        self.entries[a], self.entries[b] = self.entries[b], self.entries[a]
        self._changed()
        self._deal()

    def delete(self, entry: Entry | bool | None = None, ask: bool = False) -> None:
        entry = entry if isinstance(entry, Entry) else self.opened
        if ask and entry is not None:  # (Petal, build 16 row 23) a whole list goes only once you say so
            from sprigcast.app.message import confirm

            if not confirm(self, tr("Delete List"), tr("Delete {name}? Its items go with it.", name=entry.name),
                           tr("Delete"), tr("Keep")):
                return
            log.info("list cards: %r deleted", entry.name)
        if entry in self.entries:
            self.entries.remove(entry)
        self.opened = None
        self._changed()
        self._deal()
        self._turn(False)

    # An opened list ----------------------------------------------------------------------------------------------

    def open(self, entry: Entry) -> None:
        self.opened, self.item = entry, None
        self._filling = True
        self.name.setText(entry.name)
        self._filling = False
        self._deal_tiles()
        self._turn(True)

    def back(self) -> None:
        """Back to the cards. A list left with fewer than two items is still kept (it shows, it can't be played)."""
        entry = self.opened
        if entry is not None and not entry.items and entry.raw == "" and entry in self.entries:
            self.entries.remove(entry)  # a new one nothing was put in
        self.opened = None
        self._changed()
        self._deal()
        self._turn(False)

    def _renamed(self, words: str) -> None:
        if self._filling or self.opened is None:
            return
        name = clean(words, NAME_MOST)
        if name and name != self.opened.name:
            was, self.opened.name = self.opened.name, name
            keep, picture = self.spec.get("keep"), self.spec.get("picture")
            if callable(keep) and callable(picture):  # its pictures go with it
                for item in self.opened.items:
                    file = picture(was, item)
                    if file:
                        keep(name, item, file)
            self._changed(self.opened)
            self._title()

    def _title(self) -> None:
        self.back_link.setText(tr(str(self.spec.get("all") or "All Lists")))

    def _file(self, item: str) -> str:
        picture = self.spec.get("picture")
        if not callable(picture) or self.opened is None:
            return ""
        try:
            return str(picture(self.opened.name, item) or "")
        except Exception:  # noqa: BLE001 (a plugin's own look-up)
            return ""

    def _deal_tiles(self) -> None:
        for tile in self.tiles:
            self.tile_grid.removeWidget(tile)
            tile.hide()
            tile.deleteLater()
        self.tiles = []
        items = self.opened.items if self.opened is not None else []
        for n, item in enumerate(items):
            tile = Tile(item, self._file(item))
            tile.clicked.connect(lambda i=n: self.pick(i))
            self.tiles.append(tile)
        if len(items) < self.most:
            more = Tile(tt("Add"), add=True)
            more.clicked.connect(self.add_item)
            self.tiles.append(more)
        for n, tile in enumerate(self.tiles):
            self.tile_grid.addWidget(tile, *divmod(n, TILES_ACROSS))
        self._show_item()
        self._refit()

    def _show_item(self) -> None:
        items = self.opened.items if self.opened is not None else []
        on = self.item is not None and self.item < len(items)
        self.item_card.setVisible(on)
        for n, tile in enumerate(self.tiles):
            tile.set_lit(on and n == self.item and not tile.add)
        if on:
            self._filling = True
            self.item_title.setText(items[self.item])
            self.item_name.setText(items[self.item])
            self._filling = False

    def pick(self, n: int | None) -> None:
        self.item = n
        self._show_item()
        self._refit()

    def _free_item(self, wanted: str) -> str:
        taken = {item.lower() for item in self.opened.items}
        name, n = wanted, 2
        while name.lower() in taken:
            name, n = f"{wanted[:ITEM_MOST - 3]} {n}", n + 1
        return name

    def add_item(self) -> None:
        if self.opened is None or len(self.opened.items) >= self.most:
            return
        self.opened.items.append(self._free_item(tr("New Item")))
        self._changed(self.opened)
        self.item = len(self.opened.items) - 1
        self._deal_tiles()
        self.item_name.setFocus()
        self.item_name.selectAll()

    def _item_renamed(self, words: str) -> None:
        if self._filling or self.opened is None or self.item is None:
            return
        name = clean(words, ITEM_MOST)
        was = self.opened.items[self.item]
        if not name or name == was or name.lower() in {i.lower() for i in self.opened.items if i != was}:
            return
        self.opened.items[self.item] = name
        keep = self.spec.get("keep")
        file = self._file(was)
        if callable(keep) and file:  # its picture goes with its name
            keep(self.opened.name, name, file)
        self._changed(self.opened)
        tile = self.tiles[self.item]
        tile.name, tile.file = name, self._file(name)
        tile.setAccessibleName(name)
        tile.setToolTip(name)
        tile.update()
        self.item_title.setText(name)

    def _remove_item(self) -> None:
        if self.opened is None or self.item is None:
            return
        del self.opened.items[self.item]
        self._changed(self.opened)
        self.item = None
        self._deal_tiles()

    # Pictures ----------------------------------------------------------------------------------------------------

    def _ask_files(self, many: bool) -> list[str]:
        kinds = tr("Pictures") + " (" + " ".join(f"*{t}" for t in PICTURE_TYPES) + ")"
        if many:
            return QFileDialog.getOpenFileNames(self, tt("Add Pictures"), "", kinds)[0]
        file = QFileDialog.getOpenFileName(self, tt("Change Picture"), "", kinds)[0]
        return [file] if file else []

    def _pick_pictures(self) -> None:
        self.take_pictures(self._ask_files(True))

    def take_pictures(self, files: list[str]) -> int:
        """Each picture becomes an item named after its file (one that's already there gets the picture). Gives how
        many were taken; what is over the most a list holds is left."""
        keep = self.spec.get("keep")
        if self.opened is None or not callable(keep):
            return 0
        taken = 0
        for file in files:
            name = clean(Path(file).stem.replace("_", " "), ITEM_MOST)
            if not name or Path(file).suffix.lower() not in PICTURE_TYPES:
                continue
            here = next((i for i in self.opened.items if i.lower() == name.lower()), None)
            if here is None:
                if len(self.opened.items) >= self.most:
                    continue
                self.opened.items.append(name)
                here = name
            keep(self.opened.name, here, file)
            taken += 1
        if taken:
            self._changed(self.opened)
            self._deal_tiles()
        return taken

    def _pick_picture(self) -> None:
        files = self._ask_files(False)
        if files:
            self.set_picture(files[0])

    def set_picture(self, file: str) -> None:
        keep = self.spec.get("keep")
        if self.opened is None or self.item is None or not callable(keep):
            return
        keep(self.opened.name, self.opened.items[self.item], file)
        tile = self.tiles[self.item]
        tile.file, tile._shot = self._file(tile.name), None
        tile.update()

    def keyPressEvent(self, event) -> None:  # noqa: N802
        from PySide6.QtGui import QGuiApplication, QKeySequence

        keep = self.spec.get("keep")
        if event.matches(QKeySequence.StandardKey.Paste) and self.opened is not None and self.item is not None \
                and callable(keep):  # a copied picture, pasted on the pressed tile
            image = QGuiApplication.clipboard().image()
            if not image.isNull():
                keep(self.opened.name, self.opened.items[self.item], image)
                tile = self.tiles[self.item]
                tile.file, tile._shot = self._file(tile.name), None
                tile.update()
                return
        super().keyPressEvent(event)

    # The pages ---------------------------------------------------------------------------------------------------

    def _others(self, editing: bool) -> None:
        """While a list is open, the rows and panels about every list (`hides`: their settings' keys) step aside,
        so the opened list fits without scrolling. They come back as the pop-up's own rules show them."""
        dialog = self.window()
        rows = getattr(dialog, "rows", None) or {}

        def panel_of(widget):
            up = widget
            while up is not None and not up.property("panelCard"):
                up = up.parentWidget()
            return up

        mine = panel_of(self)
        for key in self.spec.get("hides") or ():
            row = rows.get(key)
            if row is None:
                continue
            panel = panel_of(row)
            if panel is not None and panel is not mine:
                panel.setVisible(not editing)
            elif editing:
                row.setVisible(False)
        if not editing and callable(getattr(dialog, "_show_rows", None)) and rows:
            dialog._show_rows()

    def _turn(self, editing: bool) -> None:
        self.cards_page.setVisible(not editing)
        self.under.setVisible(not editing)
        self.edit_page.setVisible(editing)
        self._others(editing)
        self._title()
        self.foot()
        self._refit()

    def foot(self) -> None:
        """The pop-up's foot, left: its data buttons over the cards, a red Delete List over an opened list."""
        dialog = self.window()
        row = getattr(dialog, "button_row", None)
        editing = self.opened is not None
        if row is not None:
            if row.indexOf(self.delete_button) < 0:
                row.insertWidget(0, self.delete_button)
            for name in ("back_up_button", "restore_button", "clear_button"):
                button = getattr(dialog, name, None)
                if button is not None:
                    button.setVisible(not editing)
        self.delete_button.setVisible(editing and row is not None)

    def hideEvent(self, event) -> None:  # noqa: N802
        super().hideEvent(event)
        if self.opened is not None and not self.isVisibleTo(self.window()):  # another step: back on the cards
            self.back()

    def _refit(self) -> None:
        from PySide6.QtCore import QTimer

        for part in (self.cards_page, self.edit_page, self):
            part.updateGeometry()
        dialog = self.window()
        if dialog is not self and hasattr(dialog, "step_page"):
            from sprigcast.app import plugin_steps

            QTimer.singleShot(0, dialog, lambda: plugin_steps._fit_height(dialog))


def kept_picture(source: str | QImage, to: Path, most: int = 512) -> str:
    """A picked picture kept as a small PNG at `to` (its own shape, no side over `most`): the file kept, or ""."""
    image = source if isinstance(source, QImage) else QImage(str(source))
    if image.isNull():
        return ""
    if max(image.width(), image.height()) > most:
        image = image.scaled(most, most, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
    try:
        to.parent.mkdir(parents=True, exist_ok=True)
        return str(to) if image.save(str(to), "PNG") else ""
    except OSError:
        return ""
