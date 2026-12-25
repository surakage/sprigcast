"""Build's left rail: every bloom and sprig, grouped in folders you can fold away.

    ⌕ Find a bloom or sprig
    Blooms  your scenes                    (+)
      ▾ ● Main Scenes                  on Live
          ▭ Starting soon
          ▭ Just Chatting                    ●
      ▸ ● Extras                             4
    ❧ Sprigs  scenes you reuse             (+)
      ▾ ● Nested Scenes                      3
          ❧ Webcam frame                  in 4

Scenes live here; what's inside the one you picked is listed on the right, so the two never mix.
The main window fills the tree (it owns the folders, menus and drag and drop rules); this file only
draws it and filters it.
"""

from __future__ import annotations

from PySide6.QtCore import QEvent, QModelIndex, QRectF, QSize, Qt, Signal
from PySide6.QtGui import (
    QColor,
    QFont,
    QFontMetrics,
    QImage,
    QPainter,
    QPainterPath,
    QPen,
)
from PySide6.QtWidgets import (
    QAbstractItemView,
    QFrame,
    QHBoxLayout,
    QLineEdit,
    QPushButton,
    QSizePolicy,
    QStyle,
    QStyledItemDelegate,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from sprigcast.app import icons, theme
from sprigcast.core.lang import tr, tt

ROLE_ID = Qt.ItemDataRole.UserRole  # a bloom's or sprig's scene id
ROLE_FOLDER = Qt.ItemDataRole.UserRole + 1  # a folder's id; "" on the Blooms heading, PART_ROOT on Sprigs
ROLE_ROW = Qt.ItemDataRole.UserRole + 30  # "heading", "folder", "bloom" or "sprig"
ROLE_NAME = Qt.ItemDataRole.UserRole + 31  # the name alone
ROLE_UNUSED = Qt.ItemDataRole.UserRole + 38  # a sprig no bloom uses yet: drawn dimmed
ROLE_TAG = Qt.ItemDataRole.UserRole + 32  # on the right: "on Live" (an icon), "⇄"
ROLE_COLOUR = Qt.ItemDataRole.UserRole + 33  # folder dot, or a bloom's swatch before it has a picture
ROLE_ON_AIR = Qt.ItemDataRole.UserRole + 34  # a bloom on air gets a pink dot
ROLE_THUMB = Qt.ItemDataRole.UserRole + 35  # a bloom's last on-air picture (QImage)
ROLE_SOURCE_KIND = Qt.ItemDataRole.UserRole + 37  # sound rows: the source's kind; sprigs: what they show
ROLE_NOTE = Qt.ItemDataRole.UserRole + 36  # headings: the quiet words after the title
PART_ROOT = "~sprigs"
SOUND_ROOT = "~sound"  # the Sound heading: mics, desktop sound and pages with sound, shared by both shapes
SPRIG_MIME = "application/x-sprigcast-sprig"  # a sprig dragged out of the library: its part id

HEAD_GAP = 20  # room above each heading: the gap between the Blooms and Sprigs cards
HEADING_H, FOLDER_H, ROW_H = 44 + HEAD_GAP, 28, 30  # (Petal's lighter column, user 12-25: 30 px rows, 20 px tiles)
CARD_PAD = 0  # (V1: the list sits in a card that pads it already)
SWATCH = (28, 16)
TILE = 20  # a sprig's kind tile
SWATCH_FROM = 210  # rows narrower than this draw no swatch: see swatch_fits
PLUS = 26  # the round + on a heading
INDENT = 14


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


def swatch_fits(row_width: float) -> bool:
    """Whether bloom rows have room for their small picture. In the narrow library of a small window (a 1024x768
    screen) they don't: the picture left names cut to "Starting ..." and "Gam..." (Dew row 64), so there the
    names get its room."""
    return row_width >= SWATCH_FROM


def _row_rect(option) -> QRectF:
    """A row from its card's left padding to its right (the tree indents nothing itself)."""
    width = option.widget.viewport().width() if option.widget else option.rect.right()
    return QRectF(CARD_PAD, option.rect.y(), max(0, width - 2 * CARD_PAD), option.rect.height())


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
        return int(x + (SWATCH[0] + 8 if swatch_fits(tree.viewport().width() - 2 * CARD_PAD) else 0))
    return int(x + TILE + 8)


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
        return x + (SWATCH[0] + 8 if swatch_fits(width) else 0)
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

    def sizeHint(self, option, index) -> QSize:  # noqa: N802
        row = index.data(ROLE_ROW)
        if row == "heading":  # (V1: the Blooms | Sprigs tabs above the list are the headings now)
            return QSize(option.rect.width(), 0)
        view = self.parent()
        width = view.viewport().width() - 2 * CARD_PAD if isinstance(view, QTreeWidget) else option.rect.width()
        return QSize(option.rect.width(), row_height(index, width, option.font))

    @staticmethod
    def _depth(index: QModelIndex) -> int:
        depth, parent = 0, index.parent()
        while parent.isValid():
            depth, parent = depth + 1, parent.parent()
        return depth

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
        if row == "heading":  # (V1: no height, nothing drawn: the tabs above the list stand in for it)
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
            if swatch_fits(full.width()):
                self._paint_swatch(p, QRectF(x, mid - SWATCH[1] / 2, *SWATCH), index.data(ROLE_COLOUR),
                                   index.data(ROLE_THUMB))
                x += SWATCH[0] + 8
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
            from sprigcast.app.build_stage import paint_kind_icon

            paint_kind_icon(p, QRectF(x, mid - TILE / 2, TILE, TILE), index.data(ROLE_SOURCE_KIND) or "scene",
                            index.data(ROLE_COLOUR), selected=selected, sprig=True)
            x += TILE + 8
            if selected:
                font.setWeight(QFont.Weight.Bold)
        right = r.right() - 10
        if index.data(ROLE_ON_AIR):
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(theme.LIVE))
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

    @staticmethod
    def _paint_closed(p: QPainter, r: QRectF) -> None:
        """A folded folder's arrow: the open one's chevron turned to point right."""
        p.save()
        p.translate(r.center())
        p.rotate(-90)
        p.translate(-r.center())
        icons.paint_icon(p, r, "chevron-down", theme.MUTED, 1.6)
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

    @staticmethod
    def _paint_swatch(p: QPainter, r: QRectF, colour: str | None, image: QImage | None) -> None:
        path = QPainterPath()
        path.addRoundedRect(r, 6, 6)
        p.save()
        p.setClipPath(path)
        base = QColor(theme.STAGE_EMPTY)
        if colour:  # a quiet wash of the folder's colour, so twenty swatches don't shout
            tint = QColor(colour)
            base = QColor(int(base.red() * 0.7 + tint.red() * 0.3), int(base.green() * 0.7 + tint.green() * 0.3),
                          int(base.blue() * 0.7 + tint.blue() * 0.3))
        p.fillRect(r, base)
        if isinstance(image, QImage) and not image.isNull():
            size = QSize(image.width(), image.height()).scaled(r.size().toSize(),
                                                                Qt.AspectRatioMode.KeepAspectRatioByExpanding)
            p.drawImage(QRectF(r.center().x() - size.width() / 2, r.center().y() - size.height() / 2,
                               size.width(), size.height()), image)
        p.restore()

    def editorEvent(self, event, model, option, index) -> bool:  # noqa: N802
        """The round + on a heading adds a bloom or a sprig."""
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
        depth, parent = 0, item.parent()
        while parent is not None:
            depth, parent = depth + 1, parent.parent()
        rect = self.visualItemRect(item)
        x = CARD_PAD + 4 + max(0, depth - 1) * INDENT + 10 + 16
        return QRectF(x - 6, rect.center().y() - 9.5, 19, 19)

    def mousePressEvent(self, event) -> None:  # noqa: N802
        self.holding = event.button() == Qt.MouseButton.LeftButton
        super().mousePressEvent(event)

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

    def startDrag(self, actions) -> None:  # noqa: N802 (Qt naming)
        from sprigcast.app.drag import start_drag

        current = self.currentItem()
        if len(self.selectedItems()) > 1 and current is not None:
            self.clearSelection()  # a drag moves one row, the one under the mouse, as it always did
            current.setSelected(True)
        self.dragging = True  # the list isn't rebuilt meanwhile: Qt's drop reads the rows it dragged (SC-XJR3BE)
        try:
            start_drag(self, actions)  # not Qt's own: it held Python's lock for the whole drag
        finally:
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

    def set_thumb(self, scene_id: str, image: QImage) -> None:
        """A fresh picture for one bloom's swatch, without rebuilding the list."""
        stack = [self.invisibleRootItem()]
        while stack:
            item = stack.pop()
            if item.data(0, ROLE_ROW) == "bloom" and item.data(0, ROLE_ID) == scene_id:
                item.setData(0, ROLE_THUMB, image)
                return
            stack.extend(item.child(i) for i in range(item.childCount()))

    def dropEvent(self, event) -> None:  # noqa: N802 (Qt naming)
        super().dropEvent(event)
        self.dropped.emit()


class Library(QFrame):
    """Build's left card (V1): the search box, the Blooms | Sprigs tabs with their Add, and the list of the tab
    you're on. While you search, matches from both show."""

    tab_picked = Signal(str)  # Blooms ("") or Sprigs (PART_ROOT) clicked by the user: Build opens one of that kind

    def rows_need(self) -> int:
        """(0.8) the height that shows every row of the tab you're on without scrolling: the search, the tabs and
        each shown row, so the list under it in the same column can take the rest."""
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
        lay = self.layout()
        m = lay.contentsMargins()
        above = sum(lay.itemAt(k).sizeHint().height() + lay.spacing() for k in range(lay.count())
                    if lay.itemAt(k).widget() is not tree and not (lay.itemAt(k).widget() and lay.itemAt(k).widget().isHidden()))
        return m.top() + m.bottom() + above + rows + 2 * tree.frameWidth() + 6

    def __init__(self, tree: LibraryTree):
        super().__init__()
        self.tree = tree
        self.tab = ""  # "" Blooms, PART_ROOT Sprigs (a heading's ROLE_FOLDER)
        self.setObjectName("libraryCard")
        self.setStyleSheet(theme.flat_pane("libraryCard"))  # (0.8) a flat pane: no edge or corners
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 10, 0, 8)  # (Petal's lighter column) the rows' bands reach the pane's edges
        layout.setSpacing(10)
        head = self.head = QVBoxLayout()  # the search and the tabs keep their side room
        head.setSpacing(10)
        self.search = QLineEdit()
        self.search.setPlaceholderText(tr("Search"))  # the long words when they fit: see _fit_search_words
        self.search.setClearButtonEnabled(True)
        # Never the window's first focus: Build opened with its caret blinking here, a repaint every 0.5 s all day
        # (Mac idle check 2026-12-06). A click or Ctrl+F still puts you in it.
        self.search.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        self.search.addAction(icons.icon("search", theme.TEXT, 16), QLineEdit.ActionPosition.LeadingPosition)
        from sprigcast.app import a11y

        a11y.name_field(self.search, tr("Search Blooms and Sprigs"))
        self.search.setStyleSheet(
            f"QLineEdit {{ background: {theme.FIELD}; border: 1px solid {theme.EDGE_STRONG}; border-radius: 10px;"
            f" padding: 5px 10px; color: {theme.TEXT}; }}"
            f"QLineEdit:focus {{ border-color: {theme.ACCENT}; }}")
        head.addWidget(self.search)
        row = QHBoxLayout()
        row.setSpacing(10)
        pill = self.tabs_pill = QFrame()
        pill.setObjectName("libraryTabs")
        self.small = None
        self.tabs_row = row
        tabs = QHBoxLayout(pill)
        tabs.setContentsMargins(3, 3, 3, 3)
        tabs.setSpacing(2)
        self.tab_buttons: dict[str, QPushButton] = {}
        for key, words in (("", "Blooms"), (PART_ROOT, "Sprigs")):
            button = QPushButton(tr(words))
            button.setCheckable(True)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.clicked.connect(lambda _=False, k=key: self._tab_clicked(k))
            tabs.addWidget(button, 1)
            self.tab_buttons[key] = button
        # (Lichen, Ubuntu build 15: the + still came out 13 px wide) the tabs give way, never the +: the pill takes
        # what's left beside it, its tabs share that, and the + always keeps its 30 px
        pill.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        for button in self.tab_buttons.values():
            button.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        row.addWidget(pill, 1)
        self.add = QPushButton()
        self.add.setIcon(icons.press_tile_icon("add", theme.TOOL_TILES["add"], 26))
        self.add.setIconSize(QSize(26, 26))
        self.add.setFixedSize(30, 30)
        self.add.setStyleSheet(theme.BARE_ICON_STYLE)
        self.add.setCursor(Qt.CursorShape.PointingHandCursor)
        self.add.clicked.connect(lambda: tree.delegate.plus_clicked.emit(self.tab))
        row.addWidget(self.add)
        head.addLayout(row)
        layout.addLayout(head)
        layout.addWidget(tree, 1)
        tree.currentItemChanged.connect(lambda now, _before: self._follow(now))
        self.set_small(False)
        self.set_tab("")

    def set_small(self, small: bool) -> None:
        """The small list (a half-screen window): less edge and padding, so the tabs and Add still fit whole."""
        self.asked_small = small
        small = small or not self._room_for_wide()
        if small == self.small:
            return
        self.small = small
        pad = 4 if small else 10
        side = 8 if small else 12
        self.layout().setContentsMargins(0, 12 if small else 12, 0, 8)
        self.head.setContentsMargins(side, 0, side, 0)
        self.tabs_row.setSpacing(6 if small else 10)
        self.tabs_pill.setStyleSheet(
            f"#libraryTabs {{ background: {theme.CHROME}; border: 1px solid {theme.EDGE}; border-radius: 14px; }}"
            f"#libraryTabs QPushButton {{ background: transparent; border: 1px solid transparent; border-radius: 11px;"
            f" padding: 0 {pad}px; min-height: 30px; max-height: 30px; color: {theme.SEG_TEXT}; font-weight: 700; }}"
            f"#libraryTabs QPushButton:hover {{ color: {theme.TEXT}; }}"
            # (user 2026-12-04) the same silver pick as Live | Build
            + theme.pick_checked("#libraryTabs QPushButton"))

    def _room_for_wide(self) -> bool:
        """Blooms | Sprigs with their roomy padding and the Add tile fit the card's width: with the desktop's own
        type (Ubuntu 24.04 GNOME, the narrow column at 1280, Lichen build 14) they didn't, and Qt squeezed the Add
        tile to a sliver. Then the small list's padding is used, which fits."""
        if self.width() <= 0:
            return True
        # the tabs' own type: the desktop's button font can be wider than the card's (Cantarell, Lichen build 15)
        def width(font: QFont, text: str) -> int:
            bold = QFont(font)
            bold.setWeight(QFont.Weight.Bold)
            return QFontMetrics(bold).horizontalAdvance(text)

        tabs = sum(max(width(self.font(), b.text()), width(b.font(), b.text())) + 2 * 10 + 2
                   for b in self.tab_buttons.values())
        need = 12 + (3 + tabs + 2 + 3 + 2) + 10 + self.add.width() + 12  # edges, the pill and its Add
        return need <= self.width()

    def resizeEvent(self, event) -> None:  # noqa: N802 (Qt naming)
        super().resizeEvent(event)
        if self.small is not None:
            self.set_small(getattr(self, "asked_small", False))
        self._fit_tab_words()
        self._fit_search_words()

    def _fit_search_words(self) -> None:
        """(Petal's lighter column) "Search Blooms and Sprigs" when it fits whole, else "Search" (never cut: Lichen,
        1280, "Find a bloom or s…")."""
        long = tr("Search Blooms and Sprigs")
        room = self.search.width() - 2 * 10 - 30  # its sides and the search icon
        words = long if QFontMetrics(self.search.font()).horizontalAdvance(long) <= room else tr("Search")
        if self.search.placeholderText() != words:
            self.search.setPlaceholderText(words)

    def _fit_tab_words(self) -> None:
        """Even the small padding too tight (a desktop's wider type): Blooms | Sprigs a little smaller, down to 70%,
        so their words show whole beside the + rather than cut (brand: no clipping)."""
        if self.width() <= 0 or not self.tab_buttons:
            return
        from PySide6.QtWidgets import QApplication

        buttons = list(self.tab_buttons.values())
        own = QApplication.font(buttons[0])  # the buttons' type before any shrinking (follows a new text size)
        base = own.pointSizeF()
        if base <= 0:
            return
        margins = self.head.contentsMargins()
        pad = 4 if self.small else 10
        room = (self.width() - margins.left() - margins.right() - self.tabs_row.spacing() - self.add.width()
                - 3 - 3 - 2 * (len(buttons) - 1) - 2)  # the pill's edges and its tabs' spacing
        size = base
        while size > base * 0.7:
            font = QFont(own)
            font.setPointSizeF(size)
            font.setWeight(QFont.Weight.Bold)
            words = QFontMetrics(font)
            if sum(words.horizontalAdvance(b.text()) + 2 * pad + 2 + 2 for b in buttons) <= room:
                break
            size -= 0.5
        for button in buttons:
            if size >= base:  # room: the app's own type again (a later text size change reaches them)
                if button.testAttribute(Qt.WidgetAttribute.WA_SetFont):
                    button.setFont(QFont())
            elif abs(button.font().pointSizeF() - size) > 0.01:
                font = QFont(own)
                font.setPointSizeF(size)
                button.setFont(font)

    def _tab_clicked(self, key: str) -> None:
        self.set_tab(key)
        self.tab_picked.emit(key)

    def set_tab(self, key: str) -> None:
        """Show Blooms ("") or Sprigs (PART_ROOT)."""
        from sprigcast.app.inline_rename import finish_rename

        if key != self.tab:
            finish_rename(self.tree)  # its row is about to be hidden
        self.tab = key
        for k, button in self.tab_buttons.items():
            button.setChecked(k == key)
        name = tt("New sprig") if key == PART_ROOT else tt("New bloom")
        self.add.setToolTip(name)
        self.add.setAccessibleName(name)
        self.apply_filter()

    def _follow(self, item: QTreeWidgetItem | None) -> None:
        """The list's current row is on the other tab (a sprig opened from a bloom's leaf): go to that tab."""
        while item is not None and item.parent() is not None:
            item = item.parent()
        if item is not None and item.data(0, ROLE_ROW) == "heading":
            key = item.data(0, ROLE_FOLDER) or ""
            if key in self.tab_buttons and key != self.tab and not self.search.text().strip():
                self.set_tab(key)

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
                # One tab's list at a time; a search looks through both. (A heading neither tab owns stays.)
                head.setHidden(not words and key in self.tab_buttons and key != self.tab)
        finally:
            self.tree.blockSignals(False)

    def _filter(self, item: QTreeWidgetItem, words: str) -> bool:
        row = item.data(0, ROLE_ROW)
        if row in ("bloom", "sprig", "sound"):
            match = not words or words in (item.data(0, ROLE_NAME) or "").lower()
            item.setHidden(not match)
            return match
        any_match = False
        for i in range(item.childCount()):
            any_match = self._filter(item.child(i), words) or any_match
        if row == "folder":
            item.setHidden(bool(words) and not any_match)
            if words and any_match:
                item.setExpanded(True)
        return any_match
