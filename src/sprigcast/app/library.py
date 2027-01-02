"""Build's left rail: every bloom and sprig, grouped in folders you can fold away.

    ⌕ Find a bloom or sprig
    Blooms  your scenes                    (+)
      ▾ ● Main Scenes                  on Live
          ▭ Starting soon
          ▭ Just Chatting                    ●
      ▸ ● Extras                             4
    ❧ Sprigs  scenes you reuse             (+)
      ▾ ● Nested Blooms                      3
          ❧ Webcam frame                  in 4

Scenes live here; what's inside the one you picked is listed on the right, so the two never mix.
The main window fills the tree (it owns the folders, menus and drag and drop rules); this file only
draws it and filters it.
"""

from __future__ import annotations

from PySide6.QtCore import QEvent, QModelIndex, QPersistentModelIndex, QPointF, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import (
    QColor,
    QPainterPath,
    QIcon,
    QFont,
    QFontMetrics,
    QPainter,
    QPen,
)
from PySide6.QtWidgets import (
    QAbstractItemView,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QStyle,
    QStyledItemDelegate,
    QStyleOptionViewItem,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from sprigcast.app import icons, theme
from sprigcast.app.menu_look import line_icon
from sprigcast.core.lang import tr, tt

ROLE_ID = Qt.ItemDataRole.UserRole  # a bloom's or sprig's scene id
ROLE_FOLDER = Qt.ItemDataRole.UserRole + 1  # a folder's id; "" on the Blooms heading, PART_ROOT on Sprigs
ROLE_ROW = Qt.ItemDataRole.UserRole + 30  # "heading", "folder", "bloom" or "sprig"
ROLE_NAME = Qt.ItemDataRole.UserRole + 31  # the name alone
ROLE_UNUSED = Qt.ItemDataRole.UserRole + 38  # a sprig no bloom uses yet: drawn dimmed
ROLE_TAG = Qt.ItemDataRole.UserRole + 32  # on the right: "on Live" (an icon), "⇄"
ROLE_COLOUR = Qt.ItemDataRole.UserRole + 33  # folder dot, or a bloom's swatch before it has a picture
ROLE_ON_AIR = Qt.ItemDataRole.UserRole + 34  # a bloom on air gets a pink dot
LIVE_NOW = [False]  # (Petal, build 16) pink LIVE only while live: offline the bloom shown on Live gets a quiet grey tag


def set_live_now(on: bool) -> None:
    LIVE_NOW[0] = bool(on)
ROLE_SOURCE_KIND = Qt.ItemDataRole.UserRole + 37  # sound rows: the source's kind; sprigs: what they show
ROLE_NOTE = Qt.ItemDataRole.UserRole + 36  # headings: the quiet words after the title
# (Petal left-column-final) the open bloom's own rows: "item" (a sprig in it), "inner" (a thing in a group), "add"
ROLE_ICON = Qt.ItemDataRole.UserRole + 40  # the line icon's name
ROLE_SHOWN = Qt.ItemDataRole.UserRole + 41  # its eye: shown or hidden
ROLE_LOCK = Qt.ItemDataRole.UserRole + 42  # locked in place
ROLE_GROUP = Qt.ItemDataRole.UserRole + 43  # a group (two or more things): it opens
ROLE_BLOOM = Qt.ItemDataRole.UserRole + 44  # the bloom the row is in
ROLE_PLACED = Qt.ItemDataRole.UserRole + 45  # an inner row: its group's placement id in the bloom
ROLE_OPEN = Qt.ItemDataRole.UserRole + 46  # a bloom being edited: lit, its LIVE and menu shown
ROLE_UNFOLDED = Qt.ItemDataRole.UserRole + 47  # a group shown open (its arrow points down)
ROLE_TICK = Qt.ItemDataRole.UserRole + 48  # (Petal ONE-PANEL-SPEC) while making a group: ticked or not (None: no box)
ROLE_COUNT = Qt.ItemDataRole.UserRole + 49  # a group: how many things it holds
ROLE_UNGROUP = Qt.ItemDataRole.UserRole + 50  # the actions row: a group is picked, so Group reads Ungroup
BLOOM_H, ITEM_H, ADD_H = 38, 32, 32  # (Petal ONE-PANEL-SPEC) Add: the open bloom's quiet Add a Sprig and Group
GROUPING_H = 86  # while making a group: the name, then Cancel and Group N
LEVEL_STEP = 20  # one level deeper: the next guide line
NARROW_ROW = 230  # a row narrower than this (1024) folds its eye away
NAME_ROOM = 72  # (a narrow column) the row's icons give way before its name is cut under this
PART_ROOT = "~sprigs"
SOUND_ROOT = "~sound"  # the Sound heading: mics, desktop sound and pages with sound, shared by both shapes
SPRIG_MIME = "application/x-sprigcast-sprig"  # a sprig dragged out of the library: its part id

HEAD_GAP = 20  # room above each heading: the gap between the Blooms and Sprigs cards
HEADING_H, FOLDER_H, ROW_H = 44 + HEAD_GAP, 28, 30  # (Petal's lighter column, user 12-25: 30 px rows, 20 px tiles)
CARD_PAD = 7  # (Petal folder cards) the rows sit 1 px edge + 6 px in from the card's sides, painted by the delegate
CARD_CAP = 10  # a card's rounded foot under its last row
CARD_GAP = 10  # between one card and the next
CARD_TOP = 6  # under a card's bar, over its first row
TILE = 20  # a sprig's kind tile
PLUS = 26  # the round + on a heading
INDENT = 14
CARDS = False  # (user 2026-12-28) the blooms are a plain list on the column, no card behind them
CARD_BAR = 34  # (Petal) a folder card's bar
HEAD_BAR = 42  # the Blooms card's own head, as every card on Build and Live


def heading_item(title: str, note: str, folder_key: str) -> QTreeWidgetItem:
    item = QTreeWidgetItem([title])
    item.setData(0, ROLE_ROW, "heading")
    item.setData(0, ROLE_FOLDER, folder_key)
    item.setData(0, ROLE_NAME, title)
    item.setData(0, ROLE_NOTE, note)
    item.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsDropEnabled)
    return item


def plus_rect(rect) -> QRectF:
    r = QRectF(rect)
    return QRectF(r.right() - PLUS - 6, r.center().y() - PLUS / 2, PLUS, PLUS)


def end_item() -> QTreeWidgetItem:
    """The foot of the last card under a heading (Petal folder cards): no name, never picked or dragged."""
    item = QTreeWidgetItem([""])
    item.setData(0, ROLE_ROW, "end")
    item.setFlags(Qt.ItemFlag.ItemIsEnabled)
    return item


def _row_rect(option) -> QRectF:
    """A row from its card's left padding to its right (the tree indents nothing itself)."""
    width = option.widget.viewport().width() if option.widget else option.rect.right()
    pad = CARD_PAD if CARDS else 0  # (Petal 12-28) a plain list: the arrows sit under the title's first letter
    return QRectF(pad, option.rect.y(), max(0, width - 2 * pad), option.rect.height())


def name_left(tree, item) -> int:
    """Where a row's name starts, as the delegate draws it: where renaming in place puts its text box."""
    depth, parent = 0, item.parent()
    while parent is not None:
        depth, parent = depth + 1, parent.parent()
    x = CARD_PAD + 4 + max(0, depth - 1) * INDENT + 10
    row = item.data(0, ROLE_ROW)
    if row == "folder":
        return int(x + 16 + 14)
    if row == "bloom":
        return int(x)  # (user 12-26) no bloom picture
    return int(x + TILE + 8)


def lock_ink() -> str:
    """A locked sprig's amber lock: the deeper one the sound levels have on a light theme."""
    return theme.WARN if theme.mode_of(theme.theme_in_use) == "light" else "#d9a420"


def _row_font(font: QFont) -> QFont:
    font = theme.colour_emoji(QFont(font))
    font.setWeight(QFont.Weight.Bold)
    return font


def _tag_width(index, font: QFont) -> int:
    """The room at a row's right end: its on-air dot, its mark or quiet words, or a folder's count."""
    used = 16 if index.data(ROLE_ON_AIR) else 0
    tag = index.data(ROLE_TAG) or ""
    if tag == "on Live":
        used += 22
    elif tag:
        small = QFont(font)
        small.setPixelSize(11)
        used += QFontMetrics(small).horizontalAdvance(tr(tag)) + 10
    elif index.data(ROLE_ROW) == "folder":
        small = QFont(font)
        small.setPixelSize(12)
        used += QFontMetrics(small).horizontalAdvance(str(_count(index))) + 10
    return used


def _count(index) -> int:
    """A folder's count: the rows in it (blooms or sprigs, not its own folders)."""
    model = index.model()
    return sum(1 for i in range(model.rowCount(index)) if model.index(i, 0, index).data(ROLE_ROW) != "folder")


def _name_x(index, width: float) -> float:
    depth, parent = 0, index.parent()
    while parent.isValid():
        depth, parent = depth + 1, parent.parent()
    x = CARD_PAD + 4 + max(0, depth - 1) * INDENT + 10
    row = index.data(ROLE_ROW)
    if row == "folder":
        return x + 16 + 14
    if row == "bloom":
        return x
    return x + TILE + 8


def row_height(index, width: float, font: QFont) -> int:
    """(Petal's lighter column) 30 px, taller only when the name wraps: names are always whole, never "..."."""
    base = FOLDER_H if index.data(ROLE_ROW) == "folder" else ROW_H
    name = index.data(ROLE_NAME) or index.data(Qt.ItemDataRole.DisplayRole) or ""
    metrics = QFontMetrics(_row_font(font))
    room = int(width - 2 - 10 - _name_x(index, width) - _tag_width(index, font))
    if room <= 20 or metrics.horizontalAdvance(name) <= room:
        return base
    high = metrics.boundingRect(0, 0, room, 10000, int(Qt.TextFlag.TextWordWrap), name).height()
    return max(base, high + 10)


class LibraryDelegate(QStyledItemDelegate):
    """Draws headings, folders, blooms and sprigs. Indentation is drawn here, not by the tree."""

    plus_clicked = Signal(str)  # the heading's ROLE_FOLDER: "" for blooms, PART_ROOT for sprigs
    icon_clicked = Signal(str, QModelIndex)  # "arrow", "eye", "gear", "lock", "trash" or "menu" on a tree row

    def sizeHint(self, option, index) -> QSize:  # noqa: N802
        row = index.data(ROLE_ROW)
        if row == "heading":  # the Blooms card's top room under its bar, or the Sprigs card's bar while searching
            if index.data(ROLE_FOLDER) == PART_ROOT:
                return QSize(option.rect.width(), CARD_GAP + CARD_BAR + CARD_TOP)
            return QSize(option.rect.width(), 0)  # (user 2026-12-28 "take away the card": no card room)
        if row == "end":  # (a card's foot once; the blooms are a plain list now)
            return QSize(option.rect.width(), 0)
        if row == "folder":  # (Petal) a folder is a card of its own: the foot of the card above, a gap, its bar
            v = self._view()
            open_ = v is not None and v.isExpanded(index)
            return QSize(option.rect.width(), (CARD_CAP if self._card_open_before(index) else 0) + CARD_GAP
                         + CARD_BAR + (CARD_TOP if open_ else 0))
        if row in ("bloom", "item", "inner", "add"):  # (Petal) even rows, a long name ends in "..."
            return QSize(option.rect.width(), {"bloom": BLOOM_H, "add": ADD_H}.get(row, ITEM_H) + 1)
        if row == "grouping":  # the name box, Cancel and Group N (widgets on the row)
            return QSize(option.rect.width(), GROUPING_H)
        view = self.parent()
        width = view.viewport().width() - 2 * CARD_PAD if isinstance(view, QTreeWidget) else option.rect.width()
        return QSize(option.rect.width(), row_height(index, width, option.font))

    # (Petal, user 12-27) the Blooms card, then each folder a card of its own: one tree, the cards painted per row

    def _view(self):
        view = self.parent()
        return view if isinstance(view, QTreeWidget) else None

    def _shown(self, index: QModelIndex) -> bool:
        view = self._view()
        return view is None or not view.isRowHidden(index.row(), index.parent())

    def _card_open_before(self, index: QModelIndex) -> bool:
        """Whether the card above this row is open (its rows end here and want a foot): the shown row before it
        is a bloom or sprig, or an open folder."""
        view = self._view()
        r = index.row() - 1
        while r >= 0:
            prev = index.sibling(r, 0)
            if self._shown(prev):
                if prev.data(ROLE_ROW) == "folder":
                    return view is not None and view.isExpanded(prev)
                return prev.data(ROLE_ROW) != "end"
            r -= 1
        return False

    def loose_rows(self, heading: QModelIndex) -> bool:
        """The Blooms card holds rows of its own (blooms in no folder, shown)."""
        model = heading.model()
        for i in range(model.rowCount(heading)):
            child = model.index(i, 0, heading)
            if child.data(ROLE_ROW) in ("folder", "end"):
                return False
            if self._shown(child):
                return True
        return False

    @staticmethod
    def _width(option) -> float:
        return option.widget.viewport().width() if option.widget else option.rect.right()

    def _paint_body(self, p: QPainter, option, top: float, height: float) -> None:
        """(user 2026-12-28 "take away the card and only have the blooms listed") no card behind the rows: the
        list sits on the column's own background."""
        if height <= 0 or not CARDS:
            return
        w = self._width(option)
        p.fillRect(QRectF(0, top, w, height), QColor(theme.PANE_FILL))
        p.fillRect(QRectF(0, top, 1, height), QColor(theme.PANE_LINE))
        p.fillRect(QRectF(w - 1, top, 1, height), QColor(theme.PANE_LINE))

    def _paint_foot(self, p: QPainter, option, top: float) -> None:
        """The card's rounded foot, CARD_CAP high (none without cards)."""
        if not CARDS:
            return
        w = self._width(option)
        p.save()
        p.setClipRect(QRectF(0, top, w, CARD_CAP))
        p.setPen(QPen(QColor(theme.PANE_LINE), 1))
        p.setBrush(QColor(theme.PANE_FILL))
        p.drawRoundedRect(QRectF(0.5, top - CARD_CAP, w - 1, 2 * CARD_CAP - 0.5), CARD_CAP, CARD_CAP)
        p.restore()

    def bar_rect(self, option, index) -> QRectF:
        """A folder's (or the Sprigs card's) bar inside its row."""
        top = option.rect.y()
        if index.data(ROLE_ROW) == "folder" and self._card_open_before(index):
            top += CARD_CAP
        return QRectF(0.5, top + CARD_GAP + 0.5, self._width(option) - 1, CARD_BAR - 1)

    def _paint_card_bar(self, p: QPainter, option, index, title: str, count: int, open_: bool) -> None:
        bar = self.bar_rect(option, index)
        path = QPainterPath()
        r = 11
        if open_:  # rounded top only, a line under it
            path.moveTo(bar.left(), bar.bottom() + 0.5)
            path.lineTo(bar.left(), bar.top() + r)
            path.arcTo(QRectF(bar.left(), bar.top(), 2 * r, 2 * r), 180, -90)
            path.lineTo(bar.right() - r, bar.top())
            path.arcTo(QRectF(bar.right() - 2 * r, bar.top(), 2 * r, 2 * r), 90, -90)
            path.lineTo(bar.right(), bar.bottom() + 0.5)
        else:
            path.addRoundedRect(bar, r, r)
        p.setPen(QPen(QColor(theme.PANE_LINE), 1))
        p.setBrush(QColor(theme.PANE_TITLE))
        p.drawPath(path)
        if open_:
            p.fillRect(QRectF(0, bar.bottom(), self._width(option), 1), QColor(theme.PANE_LINE))
            self._paint_body(p, option, bar.bottom() + 1, CARD_TOP)
        mid = bar.center().y()
        arrow = QRectF(11, mid - 7, 14, 14)
        if open_:
            icons.paint_icon(p, arrow, "chevron-down", theme.MUTED, 1.6)
        else:
            self._paint_closed(p, arrow)
        x = 36
        if index.data(ROLE_ROW) == "folder":  # its colour: a click on it picks another
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(index.data(ROLE_COLOUR) or theme.MUTED))
            p.drawEllipse(QRectF(x, mid - 3.5, 7, 7))
            x += 15
        right = bar.right() - 10
        if index.data(ROLE_TAG) == "on Live":
            icons.paint_icon(p, QRectF(right - 14, mid - 7, 14, 14), "broadcast", theme.ACCENT, 1.5)
            right -= 22
        small = QFont(option.font)
        small.setPixelSize(12)
        small.setWeight(QFont.Weight.ExtraBold)
        words = str(count)
        width = QFontMetrics(small).horizontalAdvance(words)
        p.setFont(small)
        p.setPen(QColor(theme.MUTED))
        p.drawText(QRectF(right - width, bar.y(), width, bar.height()), Qt.AlignmentFlag.AlignVCenter, words)
        right -= width + 10
        font = QFont(option.font)
        font.setPixelSize(14)
        font.setWeight(QFont.Weight.ExtraBold)
        p.setFont(font)
        p.setPen(QColor(theme.TEXT_BRIGHT))
        room = right - x
        p.drawText(QRectF(x, bar.y(), room, bar.height()), Qt.AlignmentFlag.AlignVCenter,
                   QFontMetrics(font).elidedText(title, Qt.TextElideMode.ElideRight, int(room)))

    @staticmethod
    def _depth(index: QModelIndex) -> int:
        depth, parent = 0, index.parent()
        while parent.isValid():
            depth, parent = depth + 1, parent.parent()
        return depth

    def helpEvent(self, event, view, option, index) -> bool:  # noqa: N802
        """(Petal, build 16) the bloom's ON / LIVE tag says what it means."""
        if event is not None and index.isValid() and index.data(ROLE_ON_AIR):
            spot = self.geometry(option, index).get("live")
            if spot is not None and spot.contains(QPointF(event.pos())):
                from PySide6.QtWidgets import QToolTip

                QToolTip.showText(event.globalPos(), tr("This is the bloom viewers see when you go live"), view)
                return True
        if event is not None and index.isValid():
            under = QStyleOptionViewItem(option)  # (as a click: Qt's option doesn't say the row is picked)
            if view is not None and view.selectionModel() is not None and view.selectionModel().isSelected(index):
                under.state |= QStyle.StateFlag.State_Selected
            spot = self.geometry(under, index).get("gear")
            if spot is not None and spot.adjusted(-2, -6, 2, 6).contains(QPointF(event.pos())):
                from PySide6.QtWidgets import QToolTip

                QToolTip.showText(event.globalPos(), tr("Settings"), view)
                return True
        if event is not None and index.isValid() and not index.data(Qt.ItemDataRole.ToolTipRole):
            # (Dew, build 17 trial 2: "Sound check (label) (Vert..." in the vertical list) a name cut with … shows whole
            # in its tooltip
            box = self.geometry(option, index).get("name")
            name = index.data(ROLE_NAME) or index.data(Qt.ItemDataRole.DisplayRole) or ""
            if box is not None and name and box.contains(QPointF(event.pos())):
                font = QFont(option.font)
                font.setPixelSize(14 if index.data(ROLE_ROW) == "bloom" else 13)
                font.setWeight(QFont.Weight.ExtraBold)
                if QFontMetrics(font).horizontalAdvance(name) > box.width():
                    from PySide6.QtWidgets import QToolTip

                    QToolTip.showText(event.globalPos(), name, view)
                    return True
        return super().helpEvent(event, view, option, index)

    def paint(self, p: QPainter, option, index) -> None:
        p.save()
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        # The tree indents children itself; draw from the viewport's left edge so rows line up.
        full = _row_rect(option)
        row = index.data(ROLE_ROW)
        name = index.data(ROLE_NAME) or index.data(Qt.ItemDataRole.DisplayRole) or ""
        tag = index.data(ROLE_TAG) or ""
        selected = bool(option.state & QStyle.StateFlag.State_Selected)
        hover = bool(option.state & QStyle.StateFlag.State_MouseOver)
        font = theme.colour_emoji(QFont(option.font))
        font.setWeight(QFont.Weight.Bold)  # (V1 mockup 10) every name in bold, the picked one in its green
        rect = QRectF(option.rect)
        if row == "heading":
            if index.data(ROLE_FOLDER) == PART_ROOT:  # while searching: the sprigs found, in a card of their own
                model = index.model()
                found = sum(1 for i in range(model.rowCount(index)) if model.index(i, 0, index).data(ROLE_ROW) == "sprig"
                            and self._shown(model.index(i, 0, index)))  # the ones found, not every sprig
                self._paint_card_bar(p, option, index, tr("Sprigs"), found, True)
            else:
                self._paint_body(p, option, rect.y(), rect.height())
            p.restore()
            return
        if row == "end":
            if rect.height() > 0:
                self._paint_foot(p, option, rect.y())
            p.restore()
            return
        if row == "folder":
            if self._card_open_before(index):
                self._paint_foot(p, option, rect.y())
            view = self._view()
            self._paint_card_bar(p, option, index, name, _count(index), view is not None and view.isExpanded(index))
            p.restore()
            return
        self._paint_body(p, option, rect.y(), rect.height())
        if row == "grouping":  # its widgets paint it
            p.restore()
            return
        if row in ("bloom", "item", "inner", "add"):
            self._paint_tree_row(p, option, index, row, name, selected, hover, font)
            p.restore()
            return
        if selected or (hover and row != "folder"):  # (Petal's lighter column) a flat band, edge to edge
            band = QColor(theme.RAISED)
            if not selected:
                band.setAlphaF(0.55)
            p.fillRect(QRectF(option.rect), band)
            if selected:  # the picked one's green edge (wider in High contrast)
                edge = 3 if theme.colors_in_use == "contrast" else 2
                p.fillRect(QRectF(option.rect.x(), option.rect.y(), edge, option.rect.height()),
                           QColor(theme.SELECT_EDGE))
        x = full.x() + 4 + max(0, self._depth(index) - 1) * INDENT
        r = QRectF(x, full.y(), full.right() - x - 2, full.height())
        x = r.x() + 10
        mid = r.center().y()
        text_colour = QColor(theme.TEXT_BRIGHT if selected else theme.TEXT)
        if row == "folder":  # (Petal's lighter column) a quiet line: its arrow, its colour dot, the name, a count
            open_ = bool(option.state & QStyle.StateFlag.State_Open)
            arrow = QRectF(x - 3, mid - 7, 14, 14)
            if open_:
                icons.paint_icon(p, arrow, "chevron-down", theme.MUTED, 1.6)
            else:
                self._paint_closed(p, arrow)
            x += 16
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(index.data(ROLE_COLOUR) or theme.MUTED))
            p.drawEllipse(QRectF(x, mid - 3.5, 7, 7))  # its colour: a click on it picks another
            x += 14
            font.setWeight(QFont.Weight.DemiBold)
            text_colour = QColor(theme.LABEL if not selected else theme.TEXT_BRIGHT)
        elif row == "bloom":
            # (user 12-26 "remove the preview, this draws resources that is not needed or used") no picture
            if selected:
                font.setWeight(QFont.Weight.Bold)
        elif row == "sound":
            from sprigcast.app.build_stage import paint_kind_icon

            paint_kind_icon(p, QRectF(x, mid - TILE / 2, TILE, TILE), index.data(ROLE_SOURCE_KIND) or "audio_input",
                            selected=selected)
            x += TILE + 8
            if selected:
                font.setWeight(QFont.Weight.Bold)
        else:  # sprig: an icon for what it shows (camera, chat, game...), in sprig green
            # (user 12-26 "these icons too for sprigs") a plain line icon of what it shows, in the row's ink
            from sprigcast.app.build_stage import kind_tile

            tile = kind_tile(index.data(ROLE_SOURCE_KIND) or "scene")
            drawn = tile[0] if tile is not None and tile[0] is not None else "layers"
            inner = TILE - 2
            line_icon(drawn, inner, theme.TEXT_BRIGHT if selected else theme.LABEL).paint(
                p, round(x + 1), round(mid - inner / 2), inner, inner)
            x += TILE + 8
            if selected:
                font.setWeight(QFont.Weight.Bold)
        right = r.right() - 10
        if index.data(ROLE_ON_AIR):
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(theme.LIVE if LIVE_NOW[0] else theme.MUTED))
            p.drawEllipse(QRectF(right - 8, mid - 4, 8, 8))
            right -= 16
        if tag == "on Live":  # a folder shown on Live: its mark, not words
            icons.paint_icon(p, QRectF(right - 14, mid - 7, 14, 14), "broadcast", theme.ACCENT, 1.5)
            right -= 22
        elif tag:
            small = QFont(option.font)
            small.setPixelSize(11)
            metrics = QFontMetrics(small)
            width = metrics.horizontalAdvance(tag)
            p.setFont(small)
            p.setPen(QColor(theme.MUTED))
            p.drawText(QRectF(right - width, r.y(), width, r.height()), Qt.AlignmentFlag.AlignVCenter, tr(tag))
            right -= width + 10
        elif row == "folder":  # how many it holds, quiet at the end
            small = QFont(option.font)
            small.setPixelSize(12)
            words = str(_count(index))
            width = QFontMetrics(small).horizontalAdvance(words)
            p.setFont(small)
            p.setPen(QColor(theme.MUTED))
            p.drawText(QRectF(right - width, r.y(), width, r.height()), Qt.AlignmentFlag.AlignVCenter, words)
            right -= width + 10
        if index.data(ROLE_UNUSED) and not selected:
            text_colour = QColor(theme.MUTED)
        p.setPen(text_colour)
        # (Petal's lighter column, user 12-25) the whole name, wrapped onto more lines when it's long, never "…"
        p.setFont(font)
        p.drawText(QRectF(x, r.y(), right - x, r.height()),
                   int(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft) | int(Qt.TextFlag.TextWordWrap), name)
        p.restore()

    # (Petal left-column-final, user 12-27) a bloom, then its sprigs on a guide line, a group's things on another --

    @staticmethod
    def _levels(index: QModelIndex) -> tuple[int, int]:
        """(folder depth, row level): a bloom is level 0, a sprig in it 1, a thing in a group 2."""
        level, up = 0, index
        while up.isValid() and up.data(ROLE_ROW) in ("item", "inner", "add"):
            level, up = level + 1, up.parent()
        folders, up = 0, up.parent() if up.isValid() else up
        while up.isValid() and up.data(ROLE_ROW) == "folder":
            folders, up = folders + 1, up.parent()
        return folders, level

    def geometry(self, option, index) -> dict[str, QRectF]:
        """Where a tree row's parts are: its band, arrow, eye, icon, name and the icons at its right end."""
        full = _row_rect(option)
        folders, level = self._levels(index)
        row = index.data(ROLE_ROW)
        x0 = full.x()  # (folders are cards of their own now: no step in)
        h = full.height() - 1
        top = full.y()
        mid = top + h / 2
        out: dict[str, QRectF] = {}
        narrow = full.width() < NARROW_ROW - 10  # (the column's width, not the row's after its steps in)
        if row == "bloom":
            out["band"] = QRectF(x0, top, full.right() - x0, h)
            out["arrow"] = QRectF(x0 + 2, mid - 7, 14, 14)
            # (Petal, 1024) a narrow column: tighter gaps, so a picked (bolder) name still reads whole beside LIVE
            name_at, right = (x0 + 42, full.right() - 6) if narrow else (x0 + 48, full.right() - 8)
            out["icon"] = QRectF(x0 + (20 if narrow else 24), mid - 8, 16, 16)
            hovered = bool(option.state & QStyle.StateFlag.State_MouseOver)
            if index.data(ROLE_OPEN) and (not narrow or hovered):  # (Petal, 1024) its name first: menu on hover
                out["menu"] = QRectF(right - 20, mid - 10, 20, 20)
                right -= 26
            if index.data(ROLE_ON_AIR):
                f = QFont(option.font)
                f.setPixelSize(10)
                f.setWeight(QFont.Weight.Black)
                word = tr("LIVE") if LIVE_NOW[0] else tr("ON")
                pill = max(38, QFontMetrics(f).horizontalAdvance(word) + 14)  # (fr "EN DIRECT": its words whole)
                if right - name_at - pill - 6 >= NAME_ROOM:
                    out["live"] = QRectF(right - pill, mid - 8, pill, 16)
                    right -= pill + (4 if narrow else 6)
                else:  # (a narrow column) the name first: on air is a dot
                    out["dot"] = QRectF(right - 10, mid - 4, 8, 8)
                    right -= 16
            out["name"] = QRectF(name_at, top, right - name_at, h)
            return out
        guide = x0 + 8 + (level - 1) * LEVEL_STEP  # each level's guide line under its arrow
        out["guide"] = QRectF(guide, top, 2, full.height())
        x = guide + 8
        out["band"] = QRectF(x, top, full.right() - x, h)
        if row == "add":  # (Petal ONE-PANEL-SPEC; user 12-28 "a little less intrusive") two quiet words, no pills
            f = _row_font(option.font)
            f.setPixelSize(12)
            f.setWeight(QFont.Weight.Bold)
            m = QFontMetrics(f)
            sprig = tt("Add a Sprig")
            group = tt("Ungroup") if index.data(ROLE_UNGROUP) else tt("Group")
            left = x + 10
            out["sprig_icon"] = QRectF(left, mid - 5.5, 11, 11)
            out["sprig"] = QRectF(left + 16, top, m.horizontalAdvance(sprig) + 4, h)
            out["sprig_hit"] = QRectF(left - 6, top + 3, out["sprig"].right() - left + 12, h - 6)
            gx = out["sprig"].right() + 18
            out["group_icon"] = QRectF(gx, mid - 6.5, 13, 13)
            out["group"] = QRectF(gx + 18, top, m.horizontalAdvance(group) + 4, h)
            if out["group"].right() > full.right() - 4:  # (Petal, 1024 / longer words) the words whole: no Group icon
                gx = out["sprig"].right() + 12
                out["group_icon"] = QRectF()
                out["group"] = QRectF(gx, top, m.horizontalAdvance(group) + 4, h)
            if out["group"].right() > full.right() - 4:  # still short: no plus either, the words stay whole
                left = x + 4
                out["sprig_icon"] = QRectF()
                out["sprig"] = QRectF(left, top, m.horizontalAdvance(sprig) + 4, h)
                out["sprig_hit"] = QRectF(left - 4, top + 3, out["sprig"].width() + 8, h - 6)
                gx = out["sprig"].right() + 12
                out["group"] = QRectF(gx, top, m.horizontalAdvance(group) + 4, h)
            out["group_hit"] = QRectF(gx - 6, top + 3, out["group"].right() - gx + 12, h - 6)
            return out
        state = option.state
        picked = bool(state & QStyle.StateFlag.State_Selected)
        hidden = index.data(ROLE_SHOWN) is False
        # (Petal, 1024) a narrow column: no empty arrow slot, and the eye moves to the row's end, shown only on the
        # picked, hovered or hidden rows, so the names read whole
        if index.data(ROLE_GROUP):
            out["arrow"] = QRectF(x + 3, mid - 7, 14, 14)
            cx = x + 21
        else:
            cx = x + (6 if narrow else 21)
        if index.data(ROLE_TICK) is not None:  # making a group: a tick box where the eye was
            out["tick"] = QRectF(cx, mid - 8, 16, 16)
            cx += 24
        elif not narrow:
            out["eye"] = QRectF(cx - 2, mid - 10, 20, 20)
            cx += 24
        out["icon"] = QRectF(cx, mid - 8, 16, 16)
        name_x = cx + 24
        right = full.right() - 6
        if index.data(ROLE_COUNT) and not picked:  # a group: how many (picked: its things are right below, name first)
            out["count"] = QRectF(right - 22, mid - 9, 22, 18)
            right -= 26
        if index.data(ROLE_LOCK):  # a status: it stays, the name gives way first
            out["lock"] = QRectF(right - 20, mid - 10, 20, 20)
            right -= 24
        if picked and not narrow and right - name_x - 24 >= NAME_ROOM:  # (narrow: Remove is on right-click)
            out["trash"] = QRectF(right - 20, mid - 10, 20, 20)
            right -= 24
            if "lock" not in out and right - name_x - 24 >= NAME_ROOM:
                out["lock"] = QRectF(right - 20, mid - 10, 20, 20)
                right -= 24
        # (user 2027-01-02 "an easier way to access the settings other than right clicking"; Petal B1 + row 37) a
        # picked sprig's gear, left of its lock and bin, and at 1024 too, where the bin waits on right-click
        if (picked and index.data(ROLE_ROW) == "item" and index.data(ROLE_TICK) is None
                and right - name_x - 24 >= NAME_ROOM - (24 if narrow else 0)):
            out["gear"] = QRectF(right - 20, mid - 10, 20, 20)
            right -= 24
        if narrow and index.data(ROLE_TICK) is None and (picked or hidden or state & QStyle.StateFlag.State_MouseOver):
            out["eye"] = QRectF(right - 20, mid - 10, 20, 20)
            right -= 24
        out["name"] = QRectF(name_x, top, right - name_x - 2, h)
        return out

    def _paint_tree_row(self, p: QPainter, option, index, row: str, name: str, selected: bool, hover: bool,
                        font: QFont) -> None:
        g = self.geometry(option, index)
        band = g["band"]
        # (Petal ONE-PANEL-SPEC, user 12-28 "improve how we select") the one bright row is what you're changing; the
        # open bloom keeps its green flower; a ticked row (making a group) gets a quiet band
        ticked = index.data(ROLE_TICK) is True
        lit = selected and row != "add"
        if lit:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(theme.PICK_FILL))
            p.drawRoundedRect(band.adjusted(0.5, 0.5, -0.5, -0.5), 9, 9)
        elif ticked or (hover and row != "add"):
            fill = QColor(theme.RAISED)
            if not ticked:
                fill.setAlphaF(0.5)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(fill)
            p.drawRoundedRect(band.adjusted(0.5, 0.5, -0.5, -0.5), 8, 8)
        if "guide" in g:  # the line down the open bloom's (or group's) things, and the ones further out
            p.setPen(Qt.PenStyle.NoPen)
            # (Petal) a group's things hang on a green line; while ticking, the open bloom's line is green too
            green = row == "inner"
            p.setBrush(QColor(theme.ACCENT if green else theme.PANE_LINE))
            up, guide = index.parent(), g["guide"]
            p.drawRect(guide)
            p.setBrush(QColor(theme.PANE_LINE))  # the lines further out are the bloom's: never green
            step = LEVEL_STEP
            x = guide.x() - step
            while up.isValid() and up.data(ROLE_ROW) in ("item", "inner") and x > 0:
                p.drawRect(QRectF(x, guide.y(), 2, guide.height()))
                x -= step
                up = up.parent()
        muted = QColor(theme.MUTED)
        shown = index.data(ROLE_SHOWN) is not False
        ink = QColor(theme.PICK_TEXT if lit else theme.TEXT)
        if row in ("item", "inner") and not shown:
            ink = muted
        if "arrow" in g:
            # (user 2026-12-29) a folded open bloom's arrow points right too: it pointed down over no sprigs
            view = self._view()
            shown_open = index.data(ROLE_OPEN) and (view is None or view.isExpanded(index)) if row == "bloom" \
                else index.data(ROLE_UNFOLDED)
            if not shown_open:
                self._paint_closed(p, g["arrow"], theme.PICK_TEXT if lit else None)
            else:
                icons.paint_icon(p, g["arrow"], "chevron-down", theme.PICK_TEXT if lit else theme.MUTED, 1.8)
        if row == "bloom":
            icon = icons.pixmap("bloom", theme.PICK_TEXT if lit else theme.ACCENT if index.data(ROLE_OPEN) else theme.TEXT, 16)
            p.drawPixmap(g["icon"].toRect(), icon)
        elif row == "add":
            self._paint_actions(p, option, index, g, font)
            return
        else:
            if "tick" in g:
                box = g["tick"].adjusted(0.5, 0.5, -0.5, -0.5)
                if ticked:
                    p.setPen(Qt.PenStyle.NoPen)
                    p.setBrush(QColor(theme.ACCENT))
                    p.drawRoundedRect(box, 4, 4)
                    pen = QPen(QColor("#10231a"), 2.2)
                    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
                    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
                    p.setPen(pen)
                    c = box.center()
                    p.drawPolyline([QPointF(c.x() - 4, c.y()), QPointF(c.x() - 1, c.y() + 3), QPointF(c.x() + 4, c.y() - 3)])
                else:
                    p.setPen(QPen(QColor(theme.PICK_TEXT if lit else theme.MUTED), 1.4))
                    p.setBrush(Qt.BrushStyle.NoBrush)
                    p.drawRoundedRect(box, 4, 4)
            if "count" in g:
                small = QFont(font)
                small.setPixelSize(12)
                small.setWeight(QFont.Weight.ExtraBold)
                p.setFont(small)
                p.setPen(QColor(theme.PICK_TEXT if lit else theme.MUTED))
                p.drawText(g["count"], Qt.AlignmentFlag.AlignCenter, str(index.data(ROLE_COUNT)))
            if "eye" in g:
                eye = icons.pixmap("eye" if shown else "eye-off",
                                   theme.PICK_TEXT if lit else theme.TEXT if shown else theme.MUTED, 15)
                p.drawPixmap(QRectF(g["eye"].center().x() - 7.5, g["eye"].center().y() - 7.5, 15, 15).toRect(), eye)
            line_icon(index.data(ROLE_ICON) or "layers", 16,
                      theme.PICK_TEXT if lit else theme.TEXT_BRIGHT if shown else theme.MUTED).paint(
                p, g["icon"].toRect())
            if "lock" in g:
                locked = bool(index.data(ROLE_LOCK))
                lock = icons.pixmap("lock" if locked else "unlock", theme.PICK_TEXT if lit else lock_ink() if locked else theme.MUTED, 15)
                p.drawPixmap(QRectF(g["lock"].center().x() - 7.5, g["lock"].center().y() - 7.5, 15, 15).toRect(), lock)
            if "gear" in g:
                gear = icons.pixmap("gear", theme.PICK_TEXT if lit else theme.TEXT, 15)
                p.drawPixmap(QRectF(g["gear"].center().x() - 7.5, g["gear"].center().y() - 7.5, 15, 15).toRect(), gear)
            if "trash" in g:
                bin_ = icons.pixmap("trash", theme.PICK_TEXT if lit else theme.BAD, 15)  # (on the bright row: its ink)
                p.drawPixmap(QRectF(g["trash"].center().x() - 7.5, g["trash"].center().y() - 7.5, 15, 15).toRect(), bin_)
        live = LIVE_NOW[0]
        if "live" in g:
            pill = g["live"]
            # (Petal, build 16) on the picked row the tag takes the row's own ink: the grey ON was pale on pale in
            # Dark and dark on dark in Light, and the pink LIVE gets an edge of it so it stands off the fill
            if live:
                p.setPen(QPen(QColor(theme.PICK_TEXT), 1) if lit else Qt.PenStyle.NoPen)
                p.setBrush(QColor(theme.LIVE))
            else:  # (Petal) offline or only recording: "ON", the bloom viewers see once you go live, in grey
                p.setPen(QPen(QColor(theme.PICK_TEXT if lit else theme.MUTED), 1))
                p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(pill.adjusted(0.5, 0.5, -0.5, -0.5) if not live or lit else pill, 8, 8)
            small = QFont(font)
            small.setPixelSize(10)
            small.setWeight(QFont.Weight.Black)
            p.setFont(small)
            p.setPen(QColor("#ffffff" if live else theme.PICK_TEXT if lit else theme.LABEL))
            p.drawText(pill, Qt.AlignmentFlag.AlignCenter, tr("LIVE") if live else tr("ON"))
        if "dot" in g:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(theme.LIVE if live else theme.MUTED))
            p.drawEllipse(g["dot"])
        if "menu" in g:
            icons.paint_icon(p, g["menu"].adjusted(3, 3, -3, -3), "menu", theme.PICK_TEXT if lit else theme.MUTED, 1.8)
        font.setWeight(QFont.Weight.ExtraBold if lit else QFont.Weight.Bold)
        if row == "bloom":
            font.setPixelSize(14)
        elif row == "add":
            font.setPixelSize(13)
        else:
            font.setPixelSize(13)
        p.setFont(font)
        p.setPen(ink)
        box = g["name"]
        p.drawText(box, int(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft),
                   QFontMetrics(font).elidedText(name, Qt.TextElideMode.ElideRight, int(box.width())))

    def _paint_actions(self, p: QPainter, option, index, g: dict, font: QFont) -> None:
        """Under the open bloom's sprigs: "+ Add a Sprig" and "Group" (or "Ungroup"), quiet words, brighter under the
        pointer (user 12-28: "make these buttons a little less intrusive")."""
        at = self._hover_at if self._hover_index == QPersistentModelIndex(index) else None
        f = QFont(font)
        f.setPixelSize(12)
        f.setWeight(QFont.Weight.Bold)
        p.setFont(f)
        over_sprig = at is not None and g["sprig_hit"].contains(at)
        over_group = at is not None and g["group_hit"].contains(at)
        group_off = not index.data(ROLE_UNGROUP) and (index.data(ROLE_COUNT) or 0) < 2
        over_group = over_group and not group_off
        for hit, over in (("sprig_hit", over_sprig), ("group_hit", over_group)):
            if over:
                band = QColor(theme.RAISED)
                band.setAlphaF(0.6)
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(band)
                p.drawRoundedRect(g[hit], 7, 7)
        green = QColor(theme.ACCENT)
        if not over_sprig:
            green.setAlphaF(0.85)
        if not g["sprig_icon"].isEmpty():
            p.drawPixmap(g["sprig_icon"].toRect(), _bold_plus(green.name(), 11, 2.2))
        p.setPen(green)
        p.drawText(g["sprig"], int(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft), tt("Add a Sprig"))
        ink = QColor(theme.TEXT if over_group else theme.MUTED)
        if not index.data(ROLE_UNGROUP) and (index.data(ROLE_COUNT) or 0) < 2:  # dim: nothing to group yet
            ink.setAlphaF(0.45)
        if not g["group_icon"].isEmpty():
            line_icon("layers", 13, ink.name()).paint(p, g["group_icon"].toRect())
        p.setPen(ink)
        p.drawText(g["group"], int(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft),
                   tt("Ungroup") if index.data(ROLE_UNGROUP) else tt("Group"))

    _hover_index = None
    _hover_at = None

    @staticmethod
    def _paint_closed(p: QPainter, r: QRectF, ink: str | None = None) -> None:
        """A folded folder's arrow: the open one's chevron turned to point right."""
        p.save()
        p.translate(r.center())
        p.rotate(-90)
        p.translate(-r.center())
        icons.paint_icon(p, r, "chevron-down", ink or theme.MUTED, 1.6)
        p.restore()

    @staticmethod
    def _paint_heading(p: QPainter, r: QRectF, title: str, note: str, sprigs: bool, font: QFont, hover: bool) -> None:
        big = QFont(font)
        big.setPixelSize(17)
        big.setWeight(QFont.Weight.Bold)
        x = r.x() + 6
        if sprigs:
            icons.paint_icon(p, QRectF(x, r.center().y() - 9, 18, 18), "sprig", theme.ACCENT)
            x += 22
        p.setPen(QColor(theme.TEXT_BRIGHT))
        p.setFont(big)
        p.drawText(QRectF(x, r.y(), r.width(), r.height()), Qt.AlignmentFlag.AlignVCenter, tr(title))
        x += QFontMetrics(big).horizontalAdvance(title) + 8
        small = QFont(font)
        small.setPixelSize(11)
        p.setFont(small)
        p.setPen(QColor(theme.MUTED))
        p.drawText(QRectF(x, r.y() + 2, r.right() - x - PLUS - 12, r.height()), Qt.AlignmentFlag.AlignVCenter, tr(note))
        plus = plus_rect(r)
        theme.paint_button(p, plus, plus.height() / 2, hover)
        p.setPen(QPen(QColor(theme.TEXT), 1.6))
        c = plus.center()
        p.drawLine(int(c.x() - 5), int(c.y()), int(c.x() + 5), int(c.y()))
        p.drawLine(int(c.x()), int(c.y() - 5), int(c.x()), int(c.y() + 5))

    def editorEvent(self, event, model, option, index) -> bool:  # noqa: N802
        """The round + on a heading adds a bloom or a sprig; a tree row's eye, lock, bin, arrow and menu; the open
        bloom's Add a Sprig and Group; a tick box while making a group (a click anywhere on the row ticks it)."""
        row = index.data(ROLE_ROW)
        if row == "add" and event.type() == QEvent.Type.MouseButtonRelease and event.button() == Qt.MouseButton.LeftButton:
            g = self.geometry(option, index)
            for part, hit in (("add_sprig", "sprig_hit"), ("group", "group_hit")):
                if g[hit].contains(event.position()):
                    self.icon_clicked.emit(part, QModelIndex(index))
                    return True
            return True
        if (row in ("item", "inner") and index.data(ROLE_TICK) is not None
                and event.type() in (QEvent.Type.MouseButtonPress, QEvent.Type.MouseButtonRelease,
                                     QEvent.Type.MouseButtonDblClick)):
            if event.type() == QEvent.Type.MouseButtonRelease and event.button() == Qt.MouseButton.LeftButton:
                self.icon_clicked.emit("tick", QModelIndex(index))
            return True  # (no picking or dragging while ticking)
        if (row in ("bloom", "item", "inner") and event.type() == QEvent.Type.MouseButtonRelease
                and event.button() == Qt.MouseButton.LeftButton
                and not event.modifiers() & (Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier)):
            # (user 2026-12-28, build 7: "these icons when press does nothing") Qt hands a click's option over without
            # saying the row is picked or under the mouse, and the lock and the bin are only there on a picked row
            under = QStyleOptionViewItem(option)
            under.state |= QStyle.StateFlag.State_MouseOver
            tree = self.parent()
            if tree is not None and tree.selectionModel() is not None and tree.selectionModel().isSelected(index):
                under.state |= QStyle.StateFlag.State_Selected
            g = self.geometry(under, index)
            for part in ("arrow", "eye", "gear", "lock", "trash", "menu"):
                # (Petal B1) the gear 24 px wide (its row's icons sit 24 px apart, so a press between two never
                # lands on the lock or bin) and taller than the rest
                if part not in g:
                    continue
                hit = g[part].adjusted(-2, -6, 2, 6) if part == "gear" else g[part].adjusted(-3, -3, 3, 3)
                if hit.contains(event.position()):
                    self.icon_clicked.emit(part, QModelIndex(index))
                    return True
        if (event.type() == QEvent.Type.MouseButtonRelease and event.button() == Qt.MouseButton.LeftButton
                and index.data(ROLE_ROW) == "heading"):
            full = _row_rect(option).adjusted(0, HEAD_GAP + 4, 0, 0)
            if plus_rect(full).adjusted(-4, -4, 4, 4).contains(event.position()):
                self.plus_clicked.emit(index.data(ROLE_FOLDER) or "")
                return True
        return False


class LibraryTree(QTreeWidget):
    """The tree itself. Blooms and sprigs can be dragged to reorder them or into and out of folders;
    after a drop, `dropped` fires and the main window reads the new order back from the rows."""

    dropped = Signal()
    dot_clicked = Signal(str, object)  # a folder's id and the global point under its dot: pick a colour
    let_go = Signal()  # the mouse button came up on the list (a click, not a drag)
    drag_ended = Signal()  # a drag that started on the list is over (dropped or called off)
    escaped = Signal()  # Esc on the list
    restacked = Signal(str, str, list)  # sprigs dragged into a new order: the bloom, the group ("": the bloom's own), ids

    def __init__(self):
        super().__init__()
        self.setObjectName("library")
        self.setHeaderHidden(True)
        self.setRootIsDecorated(False)
        self.setIndentation(0)  # the delegate indents
        self.setMouseTracking(True)
        self.setUniformRowHeights(False)
        self.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)
        # (user 2026-12-17) Shift picks down the line, Ctrl (Cmd on Mac) picks one more: several go at once
        self.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.setDefaultDropAction(Qt.DropAction.MoveAction)
        self.setDropIndicatorShown(True)
        self.setExpandsOnDoubleClick(False)
        self.invisibleRootItem().setFlags(Qt.ItemFlag.ItemIsEnabled)  # nothing lands at the very top level
        self.delegate = LibraryDelegate(self)
        self.setItemDelegate(self.delegate)
        self.setStyleSheet(
            "#library { background: transparent; border: none; outline: none; padding: 0px; }"
            "#library::item, #library::item:hover, #library::item:selected { background: transparent; }"
            "#library::branch { background: transparent; image: none; border: none; }")
        self.itemClicked.connect(self._toggle_folder)
        # True while the left button is held on a row: a press may become a drag, so the main window waits
        # for the release before opening the row (else dragging a sprig opened it first: PC, 2026-11-20)
        self.holding = False
        self.dragging = False  # a row being dragged (startDrag): the main window holds off rebuilding the list

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        """The open bloom's Add a Sprig and Group brighten under the pointer (the delegate keeps where it is)."""
        index = self.indexAt(event.position().toPoint())
        was = self.delegate._hover_index
        if index.isValid() and index.data(ROLE_ROW) == "add":
            self.delegate._hover_index, self.delegate._hover_at = QPersistentModelIndex(index), event.position()
            self.viewport().update(self.visualRect(index))
        elif was is not None:
            self.delegate._hover_index = self.delegate._hover_at = None
            if was.isValid():
                self.viewport().update(self.visualRect(QModelIndex(was)))
        super().mouseMoveEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802
        self.delegate._hover_index = self.delegate._hover_at = None
        self.viewport().update()
        super().leaveEvent(event)

    def keyPressEvent(self, event) -> None:  # noqa: N802
        """Esc while ticking sprigs for a group stops it (`escaped`)."""
        if event.key() == Qt.Key.Key_Escape:
            self.escaped.emit()
        super().keyPressEvent(event)

    def content_height(self) -> int:
        """Every shown row's height: the Blooms card hugs it, and scrolls only when the column is shorter."""
        rows = 0
        todo = [self.topLevelItem(i) for i in range(self.topLevelItemCount())]
        while todo:
            item = todo.pop()
            if item is None or item.isHidden():
                continue
            index = self.indexFromItem(item)
            rows += self.itemDelegate().sizeHint(self.viewOptions() if hasattr(self, "viewOptions") else
                                                  QStyleOptionViewItem(), index).height()
            if item.isExpanded():
                todo.extend(item.child(i) for i in range(item.childCount()))
        return rows + 2 * self.frameWidth()

    def sizeHint(self) -> QSize:  # noqa: N802 (Qt naming)
        return QSize(super().sizeHint().width(), self.content_height())

    def minimumSizeHint(self) -> QSize:  # noqa: N802 (Qt naming)
        return QSize(super().minimumSizeHint().width(), 60)

    def scrollContentsBy(self, dx: int, dy: int) -> None:  # noqa: N802 (Qt naming)
        # The rows sit on a see-through viewport, so Qt's quick shift of the old pixels left ghost rows
        # while scrolling (user's recording, 2026-12-03): draw the whole view fresh instead
        super().scrollContentsBy(dx, dy)
        self.viewport().update()

    def resizeEvent(self, event) -> None:  # noqa: N802 (Qt naming)
        super().resizeEvent(event)
        if event.oldSize().width() != event.size().width():
            self.scheduleDelayedItemsLayout()  # a long name wraps onto another line at the new width

    def event(self, event) -> bool:  # noqa: D102
        handled = theme.view_activation(self, event)  # no repaint when a pop-up takes the focus
        return super().event(event) if handled is None else handled

    def _toggle_folder(self, item: QTreeWidgetItem | None, _column: int) -> None:
        """One click opens or folds a folder (there's no arrow to aim for)."""
        if item is None:  # the row went while it was clicked (the list was made again): PC, 2026-11-19 16:47
            return
        if item.data(0, ROLE_ROW) == "folder":
            item.setExpanded(not item.isExpanded())

    def dot_rect(self, item: QTreeWidgetItem) -> QRectF:
        """Where a folder's colour dot is drawn (a little larger, so it's easy to hit)."""
        rect = self.visualItemRect(item)
        option = QStyleOptionViewItem()
        option.rect = rect
        option.widget = self
        bar = self.delegate.bar_rect(option, self.indexFromItem(item))
        return QRectF(36 + 3.5 - 9.5, bar.center().y() - 9.5, 19, 19)

    def mousePressEvent(self, event) -> None:  # noqa: N802
        self.holding = event.button() == Qt.MouseButton.LeftButton
        super().mousePressEvent(event)

    def mouseDoubleClickEvent(self, event) -> None:  # noqa: N802
        """(Dew, build 7) a sprig's double-click didn't rename: the first click's pick builds the list again, so Qt's
        own double-click (the row pressed first) found no row. The row under the mouse now, then."""
        heard = []
        catch = lambda *_a: heard.append(True)  # noqa: E731
        self.itemDoubleClicked.connect(catch)
        try:
            super().mouseDoubleClickEvent(event)
        finally:
            self.itemDoubleClicked.disconnect(catch)
        item = self.itemAt(event.position().toPoint())
        if not heard and item is not None and event.button() == Qt.MouseButton.LeftButton:
            self.itemDoubleClicked.emit(item, 0)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        item = self.itemAt(event.position().toPoint())
        if (event.button() == Qt.MouseButton.LeftButton and item is not None
                and item.data(0, ROLE_ROW) == "folder" and self.dot_rect(item).contains(event.position())):
            self.dot_clicked.emit(item.data(0, ROLE_FOLDER), event.globalPosition().toPoint())
            event.accept()
        else:
            super().mouseReleaseEvent(event)
        if self.holding:
            self.holding = False
            self.let_go.emit()

    def selectionCommand(self, index, event=None):  # noqa: N802 (Qt naming)
        """(user 2026-12-28, build 7: "ungroup and group does not work") Add a Sprig, Group and the making-a-group row
        act on what's picked, so a press on them leaves the pick alone: Qt cleared it, and Ungroup found no group."""
        from PySide6.QtCore import QItemSelectionModel

        if index.isValid() and index.data(ROLE_ROW) in ("add", "grouping"):
            return QItemSelectionModel.SelectionFlag.NoUpdate
        return super().selectionCommand(index, event)

    # Dragging sprigs into order (user 2026-12-28, build 7: "cant drag and drop the sprigs to put then in order") ---------

    _drop_at: tuple | None = None  # while a sprig is dragged: (its place among its neighbours, the line's y, its x)

    def _drop_place(self, y: float) -> tuple | None:
        """Where the dragged sprig would go with the mouse at y: anywhere over its own neighbours counts, an open
        group's things as part of the group. None off its bloom (or, for a group's thing, off its group)."""
        moving = self.currentItem()
        home = moving.parent() if moving is not None else None
        if home is None:
            return None
        kind = moving.data(0, ROLE_ROW)
        blocks = []  # each neighbour's top and bottom, the things it shows open included
        for n in range(home.childCount()):
            row = home.child(n)
            if row.data(0, ROLE_ROW) != kind or row.isHidden():
                continue
            last = row
            while last.isExpanded() and last.childCount():
                last = last.child(last.childCount() - 1)
            blocks.append((self.visualItemRect(row).top(), self.visualItemRect(last).bottom() + 1))
        if not blocks:
            return None
        slack = ITEM_H  # a little past either end still means first or last
        if not blocks[0][0] - slack <= y <= blocks[-1][1] + slack:
            return None
        at = sum(1 for top, bottom in blocks if y > (top + bottom) / 2)
        line = blocks[at][0] if at < len(blocks) else blocks[-1][1]
        left = 8 + LEVEL_STEP * (2 if kind == "inner" else 1)
        return at, line, left

    def _restacking(self) -> bool:
        moving = self.currentItem()
        return self.dragging and moving is not None and moving.data(0, ROLE_ROW) in ("item", "inner")

    def paintEvent(self, event) -> None:  # noqa: N802 (Qt naming)
        super().paintEvent(event)
        if self._drop_at is not None:  # where the sprig would land
            _at, y, left = self._drop_at
            p = QPainter(self.viewport())
            p.fillRect(QRectF(left, max(0, y - 1), self.viewport().width() - left - 6, 3), QColor(theme.ACCENT))
            p.end()

    def dragLeaveEvent(self, event) -> None:  # noqa: N802 (Qt naming)
        super().dragLeaveEvent(event)
        self._drop_at = None
        self.viewport().update()

    def startDrag(self, actions) -> None:  # noqa: N802 (Qt naming)
        from sprigcast.app.drag import start_drag

        current = self.currentItem()
        if len(self.selectedItems()) > 1 and current is not None:
            self.clearSelection()  # a drag moves one row, the one under the mouse, as it always did
            current.setSelected(True)
        if current is not None and current.data(0, ROLE_ROW) in ("item", "inner"):
            self.setDropIndicatorShown(False)  # (its own line, between its neighbours: paintEvent)
        self.dragging = True  # the list isn't rebuilt meanwhile: Qt's drop reads the rows it dragged (SC-XJR3BE)
        try:
            start_drag(self, actions)  # not Qt's own: it held Python's lock for the whole drag
        finally:
            self.setDropIndicatorShown(True)
            self._drop_at = None
            self.viewport().update()
            self.dragging = False
            self.holding = False
            self.drag_ended.emit()

    def mimeData(self, items):  # noqa: N802 (Qt naming)
        """A dragged sprig also carries its id, so the canvas or Inside can take it."""
        data = super().mimeData(items)
        sprigs = [i for i in items if i.data(0, ROLE_ROW) == "sprig"]
        if data is not None and len(sprigs) == 1:
            data.setData(SPRIG_MIME, str(sprigs[0].data(0, ROLE_ID)).encode())
        return data

    def _drop_fits(self, event) -> bool:
        """(Petal) a bloom or folder never lands in a bloom. (A bloom's sprigs: _drop_place.)"""
        moving = self.currentItem()
        target = self.itemAt(event.position().toPoint())
        if moving is None or target is None:
            return True
        where = self.dropIndicatorPosition()
        parent = target if where == QAbstractItemView.DropIndicatorPosition.OnItem else target.parent()
        kind = moving.data(0, ROLE_ROW)
        if kind in ("bloom", "sprig", "folder"):
            return parent is None or parent.data(0, ROLE_ROW) in ("heading", "folder")
        return False

    def dragMoveEvent(self, event) -> None:  # noqa: N802 (Qt naming)
        super().dragMoveEvent(event)  # (it scrolls the list at its edges)
        if self._restacking():
            self._drop_at = self._drop_place(event.position().y())
            if self._drop_at is None:
                event.ignore()
            else:
                event.setDropAction(Qt.DropAction.MoveAction)
                event.accept()
            self.viewport().update()
            return
        if event.isAccepted() and not self._drop_fits(event):
            event.ignore()

    def dropEvent(self, event) -> None:  # noqa: N802 (Qt naming)
        if self._restacking():  # the order is told, not the rows moved: the list is made again from it
            place, moving = self._drop_place(event.position().y()), self.currentItem()
            self._drop_at = None
            self.stopAutoScroll()
            self.setState(QAbstractItemView.State.NoState)
            if place is None:
                event.ignore()
                return
            home, kind = moving.parent(), moving.data(0, ROLE_ROW)
            rows = [home.child(n) for n in range(home.childCount())]
            rows = [row for row in rows if row.data(0, ROLE_ROW) == kind and not row.isHidden()]
            ids = [row.data(0, ROLE_ID) for row in rows]
            was = next(n for n, row in enumerate(rows) if row is moving)
            ids.insert(place[0] - (place[0] > was), ids.pop(was))
            event.setDropAction(Qt.DropAction.MoveAction)
            event.accept()
            self.restacked.emit(moving.data(0, ROLE_BLOOM), moving.data(0, ROLE_PLACED) or "", ids)
            return
        if not self._drop_fits(event):
            event.ignore()
            return
        super().dropEvent(event)
        self.dropped.emit()


def _bold_plus(ink: str, size: int, width: float):
    """(user 12-27 19:27Z, Petal left-column-final) the bold plus with no ring: the Blooms card's add and its Add row."""
    from PySide6.QtGui import QPixmap

    scale = 2
    pix = QPixmap(size * scale, size * scale)
    pix.fill(Qt.GlobalColor.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    pen = QPen(QColor(ink), width * scale)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    p.setPen(pen)
    edge, mid, far = width * scale / 2 + 1, size * scale / 2, size * scale - width * scale / 2 - 1
    p.drawLine(QRectF(mid, edge, 0, far - edge).topLeft(), QRectF(mid, edge, 0, far - edge).bottomLeft())
    p.drawLine(QRectF(edge, mid, far - edge, 0).topLeft(), QRectF(edge, mid, far - edge, 0).topRight())
    p.end()
    pix.setDevicePixelRatio(scale)
    return pix


class Library(QFrame):
    """Build's left column (Petal ONE-PANEL-SPEC, user 2026-12-28): one rounded "Blooms" panel, its bar the name and
    the one green +, the search under it, then every bloom in one list (no folders). The open bloom lists its sprigs right
    under it (a group opens to its things), so there's no second list. While you search, sprigs no bloom shows
    are found too."""

    SIDES = (8, 0, 8, 8)  # round its bar and rows, inside the card's thin edge

    def paintEvent(self, _event) -> None:  # noqa: N802
        """(Petal BUILD3-SPEC) one rounded card on the well: its bar, then the plain list."""
        from sprigcast.app.live_stage import CARD_ROUND, paint_card

        paint_card(self, CARD_ROUND, HEAD_BAR)

    tab_picked = Signal(str)  # kept for the tour's old stops: "" Blooms, PART_ROOT every sprig (search / tests)

    def rows_need(self) -> int:
        """The height that shows every row without scrolling: the search, the card's bar and each shown row."""
        tree = self.tree
        rows = 0
        # (known trap: no QTreeWidgetItemIterator) walk the shown rows with topLevelItem()/child()
        todo = [tree.topLevelItem(i) for i in range(tree.topLevelItemCount())]
        while todo:
            item = todo.pop()
            if item is None or item.isHidden():
                continue
            rect = tree.visualItemRect(item)
            rows += rect.height() if rect.height() > 0 else tree.sizeHintForRow(0) or 34
            if item.isExpanded():
                todo.extend(item.child(i) for i in range(item.childCount()))
        m = self.layout().contentsMargins()
        return m.top() + m.bottom() + self.search.sizeHint().height() + 21 + HEAD_BAR + rows

    def __init__(self, tree: LibraryTree):
        super().__init__()
        self.tree = tree
        self.tab = ""  # "" the blooms; PART_ROOT also lists every sprig (the tour, tests)
        self.tab_buttons: dict[str, QPushButton] = {}
        self.small = None
        self.setObjectName("libraryCard")
        self.setStyleSheet("#libraryCard { background: transparent; border: none; }")  # (paintEvent: a rounded card)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(*self.SIDES)
        layout.setSpacing(10)
        self.head = layout
        self.search = QLineEdit()
        self.search.setPlaceholderText(tr("Search"))  # the long words when they fit: see _fit_search_words
        self.search.setClearButtonEnabled(True)
        # Never the window's first focus: Build opened with its caret blinking here, a repaint every 0.5 s all day
        # (Mac idle check 2026-12-06). A click or Ctrl+F still puts you in it.
        self.search.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        self.search.addAction(icons.icon("search", theme.MUTED, 16), QLineEdit.ActionPosition.LeadingPosition)
        from sprigcast.app import a11y

        a11y.name_field(self.search, tr("Search Blooms and Sprigs"))
        self.search.setStyleSheet(
            f"QLineEdit {{ background: {theme.FIELD}; border: 1px solid {theme.EDGE_STRONG}; border-radius: 9px;"
            f" padding: 5px 10px; color: {theme.TEXT}; font-weight: 700; }}"
            f"QLineEdit:focus {{ border-color: {theme.ACCENT}; }}")
        card = self.card = QFrame()
        card.setObjectName("bloomsCard")
        # (Petal folder cards) the card's middle and foot, and each folder's card, are painted by the list's rows
        card.setStyleSheet("#bloomsCard { background: transparent; border: none; } QLabel { background: transparent; }")
        inside = QVBoxLayout(card)
        inside.setContentsMargins(0, 0, 0, 0)
        inside.setSpacing(0)
        bar = self.tabs_pill = QFrame()  # (the tour's old name for what heads the list)
        bar.setObjectName("bloomsBar")
        bar.setFixedHeight(HEAD_BAR)
        self._bar_style(open_=True)
        line = QHBoxLayout(bar)
        line.setContentsMargins(6, 0, 0, 0)
        line.setSpacing(8)
        self.title = QLabel(tr("Blooms"))
        self.title.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; font-size: 15px; font-weight: 900;")
        line.addWidget(self.title, 1)
        self.add = QPushButton()
        self.add.setObjectName("bloomsAdd")
        # (user 12-27 20:57Z "plus is too bulky, it looks misplaced") a quiet green plus in the bar, no green block
        self.add.setIcon(QIcon(_bold_plus(theme.ACCENT, 16, 2.6)))
        self.add.setIconSize(QSize(16, 16))
        self.add.setCursor(Qt.CursorShape.PointingHandCursor)
        self.add.setAutoDefault(False)
        self.add.setStyleSheet(f"#bloomsAdd {{ background: transparent; border: none; border-radius: 6px; padding: 0px;"
                               f" min-width: 28px; max-width: 28px; min-height: 28px; max-height: 28px; }}"
                               f"#bloomsAdd:hover {{ background: {theme.RAISED}; }}")
        self.add.setFixedSize(28, 28)  # (after the style: a style's min/max undo a size set before it)
        name = tt("Add")  # (Petal ONE-PANEL-SPEC) the panel's one +: a sprig, a bloom or the starter kit
        self.add.setToolTip(tr("Add a sprig, a bloom or the starter kit"))
        self.add.setAccessibleName(name)
        self.add.clicked.connect(lambda: tree.delegate.plus_clicked.emit(""))
        line.addWidget(self.add)
        top_line = QHBoxLayout()  # the bar, and room for the list's scroll bar when it shows (the cards end there)
        top_line.setContentsMargins(0, 0, 0, 0)
        top_line.setSpacing(0)
        top_line.addWidget(bar, 1)
        self._bar_room = QWidget()
        self._bar_room.setFixedWidth(0)
        top_line.addWidget(self._bar_room)
        inside.addLayout(top_line)
        # (Petal ONE-PANEL-SPEC) the search lives inside the one panel, under its bar
        room = self.search_room = QFrame()
        room.setObjectName("bloomsSearch")
        room.setStyleSheet("#bloomsSearch { background: transparent; border: none; }")
        room_lay = QHBoxLayout(room)
        room_lay.setContentsMargins(0, 9, 0, 6)
        room_lay.addWidget(self.search)
        inside.addWidget(room)
        tree.verticalScrollBar().rangeChanged.connect(lambda *_: QTimer.singleShot(0, self, self._fit_bar_room))
        self.body = QFrame()
        self.body.setObjectName("bloomsBody")
        self.body.setStyleSheet("#bloomsBody { background: transparent; border: none; }")
        body = QVBoxLayout(self.body)
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(0)
        body.addWidget(tree)
        inside.addWidget(self.body, 1)
        # (Petal) the card ends with its last row, the well under it: the list asks for its rows' height and no
        # more (not Expanding), so the stretch under the card takes what's left
        from PySide6.QtWidgets import QSizePolicy

        tree.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        layout.addWidget(card, 0)
        layout.addStretch(0)
        self._regrow = QTimer(self)
        self._regrow.setSingleShot(True)
        self._regrow.setInterval(0)
        self._regrow.timeout.connect(self._hug_rows)
        model = tree.model()
        for signal in (model.rowsInserted, model.rowsRemoved, model.modelReset, model.dataChanged, tree.expanded,
                       tree.collapsed):
            signal.connect(lambda *_: self._regrow.start())
        self.apply_filter()
        self.set_tab("")

    def _fit_bar_room(self) -> None:
        room = 0  # (Petal 12-28) the + stays on the search box's right edge, whether the list scrolls or not
        if self._bar_room.width() != room:
            self._bar_room.setFixedWidth(room)

    def _hug_rows(self) -> None:
        """The card as tall as its rows (Qt doesn't pass a list's new size hint up by itself)."""
        self.tree.updateGeometry()
        for layout in (self.body.layout(), self.card.layout(), self.layout()):
            layout.invalidate()

    def _bar_style(self, open_: bool) -> None:
        """(user 2026-12-28 "take away the card") the title and the + on the column itself: no bar fill, no edge."""
        if getattr(self, "_bar_open", None) is open_:
            return
        self._bar_open = open_
        self.tabs_pill.setStyleSheet("#bloomsBar { background: transparent; border: none; }")

    def _loose_shown(self) -> bool:
        tree = self.tree
        head = tree.topLevelItem(0) if tree.topLevelItemCount() else None
        return head is not None and tree.delegate.loose_rows(tree.indexFromItem(head))

    def set_small(self, small: bool) -> None:
        """The small list (a half-screen window): a little less side room."""
        self.asked_small = small
        if small == self.small:
            return
        self.small = small
        side = 6 if small else self.SIDES[0]
        self.layout().setContentsMargins(side, 0, side, self.SIDES[3])

    def resizeEvent(self, event) -> None:  # noqa: N802 (Qt naming)
        super().resizeEvent(event)
        self._fit_search_words()

    def _fit_search_words(self) -> None:
        """(Petal's lighter column) "Search Blooms and Sprigs" when it fits whole, else "Search" (never cut: Lichen,
        1280, "Find a bloom or s…")."""
        long = tr("Search Blooms and Sprigs")
        room = self.search.width() - 2 * 10 - 30  # its sides and the search icon
        words = long if QFontMetrics(self.search.font()).horizontalAdvance(long) <= room else tr("Search")
        if self.search.placeholderText() != words:
            self.search.setPlaceholderText(words)

    def set_tab(self, key: str) -> None:
        """"" shows the blooms; PART_ROOT also lists every sprig under them (the tour's old Sprigs stop, tests)."""
        from sprigcast.app.inline_rename import finish_rename

        if key != self.tab:
            finish_rename(self.tree)  # its row is about to be hidden
        self.tab = key
        self.apply_filter()

    def apply_filter(self) -> None:
        """Hide blooms and sprigs whose names don't match, and folders left empty. Call after a refresh."""
        words = self.search.text().strip().lower()
        root = self.tree.invisibleRootItem()
        self.tree.blockSignals(True)  # opening folders to show matches isn't the user folding them
        try:
            for i in range(root.childCount()):
                head = root.child(i)
                self._filter(head, words)
                key = head.data(0, ROLE_FOLDER) or ""
                # Every sprig shows only while searching (so one in no bloom is found) or on the old Sprigs tab
                head.setHidden(key == PART_ROOT and not words and self.tab != PART_ROOT)
        finally:
            self.tree.blockSignals(False)
        self._bar_style(True)  # (the search sits under the bar: its foot is never the panel's end)
        self.tree.doItemsLayout()  # the cards' feet and gaps follow what's shown
        self._regrow.start()  # (rows hidden or opened here send no signal: the card hugs them again)

    def _filter(self, item: QTreeWidgetItem, words: str) -> bool:
        row = item.data(0, ROLE_ROW)
        if row in ("item", "inner"):  # the open bloom's own things: found by name too
            kids = any([self._filter(item.child(i), words) for i in range(item.childCount())])
            match = not words or words in (item.data(0, ROLE_NAME) or "").lower() or kids
            item.setHidden(not match)
            return match
        if row == "add":
            item.setHidden(bool(words))
            return False
        if row == "end":
            return False
        if row in ("bloom", "sprig", "sound"):
            kids = any([self._filter(item.child(i), words) for i in range(item.childCount())])
            match = not words or words in (item.data(0, ROLE_NAME) or "").lower() or kids
            item.setHidden(not match)
            return match
        any_match = False
        for i in range(item.childCount()):
            any_match = self._filter(item.child(i), words) or any_match
        for i in range(item.childCount()):  # a card's foot goes with the last of its rows
            if item.child(i).data(0, ROLE_ROW) == "end":
                item.child(i).setHidden(not any_match)
        if row == "folder":
            item.setHidden(bool(words) and not any_match)
            if words and any_match:
                item.setExpanded(True)
        return any_match
