"""(V1 mockups 46-47) A drop-down's choices laid out as rows (or tiles) on the card, the picked one lit with a ✓.

    [ 🔍 Find a window              ]
    ╭──────────────────────────────╮
    │ ▭ Palworld                 ✓ │   picked: the pick's fill and edge
    │   Palworld.exe               │
    ╰──────────────────────────────╯
    ╭──────────────────────────────╮
    │ ▭ Discord                    │
    │   Discord.exe                │
    ╰──────────────────────────────╯

The QComboBox stays as the model, hidden: its items, data, current index and signals are what the dialog and its
tests read, so nothing about how a choice is kept changes. ComboRows draws its items and keeps the two in step:
a click picks the combo's item; a change in the combo (code, a reload) lights the row. The list is made again when
the combo's items change (a window list read again).
"""

from __future__ import annotations

from typing import Callable

from PySide6.QtCore import QEvent, QObject, QPointF, QRectF, QSize, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QFontMetrics, QIcon, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (QAbstractButton, QComboBox, QFrame, QGridLayout, QHBoxLayout, QLabel, QLineEdit,
                               QPushButton, QScrollArea, QVBoxLayout, QWidget)

from sprigcast.app import a11y
from sprigcast.app import icons, theme
from sprigcast.core.lang import tr, tt

ROW_H = 50  # two lines
ONE_LINE_H = 40
GAP = 8


class PickRow(QAbstractButton):
    """One choice: its icon, its name (bold) and a muted line under it; picked, it wears the pick's fill, edge and
    a ✓ at the right."""

    def __init__(self, icon: QIcon, title: str, detail: str = "", parent: QWidget | None = None):
        super().__init__(parent)
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.row_icon, self.title, self.detail = icon, title, detail
        self.setFixedHeight(ROW_H if detail else ONE_LINE_H)
        self.setAccessibleName(f"{title}, {detail}" if detail else title)
        self.setToolTip(f"{title}\n{detail}" if detail else "")

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(160, self.height())

    def enterEvent(self, event) -> None:  # noqa: N802
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802
        self.update()
        super().leaveEvent(event)

    def paintEvent(self, _event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        on = self.isChecked()
        r = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        if on:
            p.setPen(QPen(QColor(theme.SELECT_EDGE), 1.5))
            p.setBrush(QColor(theme.SELECT_BG))
        else:
            p.setPen(QPen(QColor(theme.ACCENT), 1.5) if self.hasFocus() else Qt.PenStyle.NoPen)
            p.setBrush(QColor(theme.RAISED_HOVER if self.underMouse() else theme.RAISED))
        p.drawRoundedRect(r, 12, 12)
        x = r.left() + 14
        if not self.row_icon.isNull():
            pix = self.row_icon.pixmap(16, 16)
            if on:  # the icon in the picked row's ink, so it shows on the picked fill (Light's deep green)
                pix = QPixmap(pix)
                tint = QPainter(pix)
                tint.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceIn)
                tint.fillRect(pix.rect(), QColor(theme.SELECT_TEXT))
                tint.end()
            p.drawPixmap(int(x), int(r.center().y() - 8), pix)
            x += 16 + 12
        right = r.right() - (34 if on else 12)
        bold = QFont(self.font())
        bold.setWeight(QFont.Weight.ExtraBold)  # (user 2026-12-03) names that pop off the row
        p.setFont(bold)
        ink = QColor(theme.SELECT_TEXT if on else theme.TEXT_BRIGHT)
        p.setPen(ink)
        title = QFontMetrics(bold).elidedText(self.title, Qt.TextElideMode.ElideRight, int(right - x))
        if self.detail:
            p.drawText(QRectF(x, r.top() + 7, right - x, 19), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                       title)
            small = QFont(self.font())
            small.setPixelSize(11)
            small.setWeight(QFont.Weight.Bold)
            p.setFont(small)
            p.setPen(QColor(theme.SELECT_TEXT if on else theme.LABEL))
            detail = QFontMetrics(small).elidedText(self.detail, Qt.TextElideMode.ElideMiddle, int(right - x))
            p.drawText(QRectF(x, r.top() + 26, right - x, 16), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                       detail)
        else:
            p.drawText(QRectF(x, r.top(), right - x, r.height()), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                       title)
        if on:  # the ✓
            p.setPen(QPen(ink, 1.8, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
            cx, cy = r.right() - 20, r.center().y()
            p.drawPolyline([QPointF(cx - 5, cy), QPointF(cx - 1.5, cy + 3.5), QPointF(cx + 5, cy - 4)])
        p.end()


def _held(combo: QComboBox, rows: QWidget) -> QComboBox:
    """A combo in no window of its own goes with the rows that show it (it outlived every closed pop-up, its list too)."""
    if combo.parentWidget() is None:
        combo.setParent(rows)
    return combo


class ComboRows(QWidget):
    """The combo's items as rows (columns=1) or tiles (columns=2).

    texts(index) -> (title, detail): what a row says (default: the item's text); group(index) -> a key, with
    groups = [(key, header or "")] for the order they show in and a small header over each; find: a search box's
    placeholder (None: no search); visible: rows shown before the list scrolls (0: all); on_look: called when
    the search box is clicked into (a window list read again, as opening the drop-down did)."""

    def __init__(self, combo: QComboBox, texts: Callable[[int], tuple[str, str]] | None = None, columns: int = 1,
                 groups: list[tuple[str, str]] | None = None, group: Callable[[int], str] | None = None,
                 find: str | None = None, visible: int = 0, on_look: Callable[[], None] | None = None,
                 parent: QWidget | None = None):
        super().__init__(parent)
        self.combo = _held(combo, self)
        combo.hide()
        self.texts = texts or (lambda i: (combo.itemText(i), ""))
        self.columns = columns
        self.groups = groups
        self.group = group
        self.visible = visible
        self.on_look = on_look
        self.shows: Callable[[int], bool] | None = None  # which items are listed (None: all); see show_only
        self.rows: dict[int, PickRow] = {}
        self.setStyleSheet("background: transparent;")
        col = QVBoxLayout(self)
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(10)
        self.find_box: QLineEdit | None = None
        if find is not None:
            from sprigcast.app.card import FIELD_STYLE

            self.find_box = QLineEdit()
            self.find_box.setPlaceholderText(tr(find))
            self.find_box.setAccessibleName(tr(find))
            self.find_box.setStyleSheet(FIELD_STYLE)
            self.find_box.setMinimumHeight(34)
            self.find_box.setClearButtonEnabled(True)
            self.find_box.addAction(icons.icon("search", theme.TEXT, 14), QLineEdit.ActionPosition.LeadingPosition)
            a11y.name_field(self.find_box)  # (Dew, trial 3) its search and clear buttons named for screen readers
            self.find_box.textChanged.connect(lambda _t: self._filter())
            self.find_box.installEventFilter(self)
            col.addWidget(self.find_box)
        self.holder = QWidget()
        self.holder.setStyleSheet("background: transparent;")
        self.grid = QGridLayout(self.holder)
        self.grid.setContentsMargins(0, 0, 6 if visible else 0, 0)
        self.grid.setHorizontalSpacing(10)
        self.grid.setVerticalSpacing(GAP)
        if visible:
            self.scroller = QScrollArea()
            self.scroller.setWidgetResizable(True)
            self.scroller.setFrameShape(QFrame.Shape.NoFrame)
            self.scroller.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
            self.scroller.setStyleSheet(theme.CLEAR_SCROLL)
            self.scroller.setWidget(self.holder)
            col.addWidget(self.scroller)
        else:
            col.addWidget(self.holder)
        self.none_found = QLabel(tr("Nothing matches."))
        self.none_found.setStyleSheet(f"color: {theme.LABEL}; background: transparent;")
        self.none_found.hide()
        col.addWidget(self.none_found)
        model = combo.model()
        for signal in (model.rowsInserted, model.rowsRemoved, model.modelReset):
            signal.connect(lambda *_: self._later())
        combo.currentIndexChanged.connect(lambda *_: self._light())
        self._pending = False
        self.rebuild()

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:  # noqa: N802
        if watched is self.find_box and event.type() == QEvent.Type.FocusIn and self.on_look is not None:
            QTimer.singleShot(0, self, self.on_look)
        return super().eventFilter(watched, event)

    def _later(self) -> None:
        if not self._pending:
            self._pending = True
            QTimer.singleShot(0, self, self.rebuild)

    def _items(self) -> list[int]:
        """The combo's real items (separators and empty rows left out), in the order they show."""
        items = [i for i in range(self.combo.count()) if self.combo.itemData(i) is not None
                 and (self.shows is None or self.shows(i))]
        current = self.combo.currentIndex()
        order = [key for key, _ in self.groups] if self.groups and self.group else []

        def place(i: int) -> tuple:
            group = (order.index(self.group(i)) if self.group(i) in order else len(order)) if order else 0
            # (mockup 46) in a long list the picked one comes first, so it shows without scrolling
            return group, bool(self.visible) and i != current

        items.sort(key=place)
        return items

    def show_only(self, shows: Callable[[int], bool] | None) -> None:
        """List only the items shows(index) keeps (None: every item), e.g. capture cards alone."""
        self.shows = shows
        self.rebuild()

    def rebuild(self) -> None:
        self._pending = False
        # (user's screen recording, 2026-12-03) the camera list is filled again whenever the cameras are looked up;
        # it jumped back to the top while being scrolled. The same rows: only the pick is lit again. Different
        # rows: made again, kept where they were scrolled to.
        items = self._items()
        same = [(i, self.combo.itemText(i), self.texts(i)) for i in items]
        if getattr(self, "_made_for", None) == same and self.rows:
            self._light()
            return
        self._made_for = same
        scroll = self.scroller if isinstance(getattr(self, "scroller", None), QScrollArea) else None
        kept = scroll.verticalScrollBar().value() if scroll is not None else 0
        while self.grid.count():
            item = self.grid.takeAt(0)
            if item.widget() is not None:
                item.widget().hide()
                item.widget().deleteLater()
        self.rows = {}
        self.headers: list[tuple[QLabel, str]] = []
        at, seen = 0, None
        for i in items:
            if self.groups and self.group:
                key = self.group(i)
                header = dict(self.groups).get(key, "")
                if key != seen and header:
                    if at % self.columns:
                        at += self.columns - at % self.columns
                    label = QLabel(tt(header))
                    label.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; font-weight: 700; background: transparent;"
                                        " padding: 4px 2px 0 2px;")
                    self.grid.addWidget(label, at // self.columns, 0, 1, self.columns)
                    self.headers.append((label, key))
                    at += self.columns
                seen = key
            title, detail = self.texts(i)
            row = PickRow(self.combo.itemIcon(i), title, detail)
            row.clicked.connect(lambda _=False, i=i: self._pick(i))
            self.grid.addWidget(row, at // self.columns, at % self.columns)
            self.rows[i] = row
            at += 1
        for c in range(self.columns):
            self.grid.setColumnStretch(c, 1)
        self._light()
        self._filter()
        if scroll is not None and kept:
            QTimer.singleShot(0, self, lambda: scroll.verticalScrollBar().setValue(kept))

    def _pick(self, index: int) -> None:
        self.combo.setCurrentIndex(index)
        self._light()

    def _light(self) -> None:
        current = self.combo.currentIndex()
        for i, row in self.rows.items():
            row.setChecked(i == current)

    def _filter(self) -> None:
        text = self.find_box.text().strip().casefold() if self.find_box is not None else ""
        shown = 0
        for row in self.rows.values():
            keep = not text or text in f"{row.title} {row.detail}".casefold()
            if row.isHidden() == keep:
                row.setVisible(keep)
            shown += keep
        for label, key in getattr(self, "headers", []):
            label.setVisible(not text)
        self.none_found.setVisible(bool(self.rows) and not shown)
        if self.visible:
            one = (ROW_H if any(r.detail for r in self.rows.values()) else ONE_LINE_H) + GAP
            rows = -(-max(1, shown) // self.columns)
            self.scroller.setFixedHeight(int(min(self.visible, rows) * one - GAP + (one * 0.4 if rows > self.visible else 0)))


class ComboSegments(QFrame):
    """A short combo as one pill of choices side by side (Find it again: Exact Title | Same App)."""

    def __init__(self, combo: QComboBox, texts: Callable[[int], str] | None = None, parent: QWidget | None = None):
        """texts(index): a button's shorter text (Frame Rate: "60" for "60 fps"); default: the item's text."""
        from sprigcast.app.segmented import room_for_bold

        super().__init__(parent)
        self.combo = _held(combo, self)
        combo.hide()
        # (user 2026-12-10: Phone Screen's Shape "does not follow the brand style") the brand's quick picks: the
        # same field and silver pick as Segmented (segmented.py), so every pill of choices looks alike
        from sprigcast.app.segmented import segmented_style

        self.setObjectName("segmented")
        self.setStyleSheet(segmented_style())
        row = QHBoxLayout(self)
        row.setContentsMargins(3, 3, 3, 3)
        row.setSpacing(2)
        self.buttons: list[QPushButton] = []
        for i in range(combo.count()):
            b = QPushButton(texts(i) if texts else tt(combo.itemText(i)))
            b.setAccessibleName(combo.itemText(i))
            b.setCheckable(True)
            b.setAutoDefault(False)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            room_for_bold(b)  # (the picked one is bolder: its words never lose their edges)
            b.clicked.connect(lambda _=False, i=i: combo.setCurrentIndex(i))
            self.buttons.append(b)
            row.addWidget(b)
        combo.currentIndexChanged.connect(lambda *_: self._light())
        self._light()

    def _light(self) -> None:
        for i, b in enumerate(self.buttons):
            b.setChecked(i == self.combo.currentIndex())


__all__ = ["ComboRows", "ComboSegments", "PickRow"]
