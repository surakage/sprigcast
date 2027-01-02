"""The Critter Catch window (user 2026-12-25: "a critter catch window ... to make it easier to track"): Tools › Plugins ›
Critter Catch, or the leaf's right-click menu.

    Now       the critter on screen or when the next one comes, the game's controls, this month's top Keepers
    Viewers   everyone who caught one or picked a partner; the one picked: their partner and their 151
    Guide     all 151: search, rarity and type; the one picked: its page

The facts are critter_book's (no Qt there, so the phone app can show the same). Light: a page is made when it's first
picked, pictures are read only for the tiles on screen, and one look a second runs only while the window is open."""

from __future__ import annotations

import logging
import time
from collections import OrderedDict

from PySide6.QtCore import QAbstractListModel, QModelIndex, QRectF, QSize, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QColor, QDesktopServices, QFont, QIcon, QImage, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import (
    QAbstractButton,
    QBoxLayout,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListView,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QStackedWidget,
    QStyle,
    QStyledItemDelegate,
    QVBoxLayout,
    QWidget,
)

from sprigcast import critter_book, critter_types, partners
from sprigcast.app import a11y
from sprigcast.app import platform_logos, theme
from sprigcast.app.card import BOX_HEIGHT, combo, flat_bar_row, flat_section
from sprigcast.app.empty import EmptyState
from sprigcast.app.rail_window import RailWindow, bar_note, edge_page
from sprigcast.core.lang import tr, tt

log = logging.getLogger(__name__)

SIDE_W, SIDE_NARROW = 340, 320  # the picked critter's page
LIST_W, LIST_NARROW = 340, 262  # the viewers' list
NARROW = 1000  # a window under this has its rail folded to icons, and less side by side
TILE = QSize(124, 134)
ART = 84
ROW_H = 60
LOOK_MS = 1000
KEPT = 220  # pictures kept at tile size (about 28 KB each)
_ART: OrderedDict[tuple, QPixmap] = OrderedDict()


# Pictures ---------------------------------------------------------------------------------------------------------

def art(num: int, size: int, ratio: float, glimmer: bool = False, shape: bool = False) -> QPixmap:
    """A critter's picture `size` px; shape: only its outline filled in, for one not caught yet."""
    key = (num, size, round(ratio, 2), glimmer, shape, theme.PANE_LINE)
    got = _ART.get(key)
    if got is not None:
        _ART.move_to_end(key)
        return got
    px = round(size * ratio)
    image = QImage(str(critter_book.picture(num, glimmer)))
    if not image.isNull():
        image = image.scaled(px, px, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
        if shape:
            image = image.convertToFormat(QImage.Format.Format_ARGB32_Premultiplied)
            p = QPainter(image)
            p.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceIn)
            p.fillRect(image.rect(), QColor(theme.PANE_LINE))
            p.end()
    pixmap = QPixmap.fromImage(image)
    pixmap.setDevicePixelRatio(ratio)
    _ART[key] = pixmap
    while len(_ART) > KEPT:
        _ART.popitem(last=False)
    return pixmap


def _draw_art(p: QPainter, r: QRectF, pixmap: QPixmap) -> None:
    k = pixmap.devicePixelRatio() or 1.0
    w, h = pixmap.width() / k, pixmap.height() / k
    p.drawPixmap(QRectF(r.center().x() - w / 2, r.center().y() - h / 2, w, h), pixmap, QRectF(pixmap.rect()))


def _words(text: str = "", size: int = 14, weight: int = 600, colour: str = "", wrap: bool = False) -> QLabel:
    label = QLabel(text)
    label.setTextFormat(Qt.TextFormat.PlainText)  # (a viewer's name is never read as a web page)
    label.setWordWrap(wrap)
    label.setStyleSheet(f"color: {colour or theme.TEXT}; font-size: {size}px; font-weight: {weight};"
                        " background: transparent; border: none;")
    return label


def _button(name: str, do, colours: str = "") -> QPushButton:
    button = QPushButton(tt(name))
    button.setStyleSheet(theme.button_style(15, "7px 16px") + "QPushButton { font-weight: 800; }" + colours)
    button.setCursor(Qt.CursorShape.PointingHandCursor)
    button.setAutoDefault(False)
    button.clicked.connect(lambda _on=False: do())
    return button


def _search(hint: str, typed) -> QLineEdit:
    box = QLineEdit()
    box.setPlaceholderText(tr(hint))
    box.setAccessibleName(tr(hint))
    box.setClearButtonEnabled(True)
    a11y.name_field(box)  # (Dew, trial 3) its search and clear buttons named for screen readers
    box.setFixedHeight(BOX_HEIGHT)
    box.textChanged.connect(lambda _t: typed())
    return box


def _pick_from(options, picked, name: str, wide: int):
    box = combo(8)
    for value, words in options:
        box.addItem(tt(words), value)
    box.setAccessibleName(tt(name))
    if wide:
        box.setMinimumWidth(wide)
        box.setMaximumWidth(wide + 36)  # (room for a longer language when the row has it)
    box.currentIndexChanged.connect(lambda _i: picked())
    return box


def _clear(layout) -> None:
    while layout.count():
        item = layout.takeAt(0)
        if item.widget() is not None:
            item.widget().hide()
            item.widget().deleteLater()
        elif item.layout() is not None:
            _clear(item.layout())


def percent(part: float) -> str:
    return f"{round(100 * part)}%"


def clock(seconds: int) -> str:
    return f"{seconds // 60}:{seconds % 60:02d}"


def level_words(level: int) -> str:
    return tr("Lv {n}", n=level)


class TypeBadge(QWidget):
    """A type's round picture and its name."""

    def __init__(self, kind: str):
        super().__init__()
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(6)
        if kind in critter_types.TYPES:  # (a Plain move has no picture)
            mark = QLabel()
            mark.setPixmap(QIcon(str(critter_types.icon(kind))).pixmap(QSize(20, 20)))
            mark.setStyleSheet("background: transparent;")
            row.addWidget(mark)
        row.addWidget(_words(tt(f"{kind}||type"), 13, 700, theme.TEXT_BRIGHT))
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)


class Art(QWidget):
    """One critter's picture on its soft round stage."""

    def __init__(self, size: int):
        super().__init__()
        self.setFixedSize(size, size)
        self.what: tuple | None = None

    def show_critter(self, num: int | None, glimmer: bool = False, shape: bool = False) -> None:
        what = (num, glimmer, shape) if num else None
        if what != self.what:
            self.what = what
            self.update()

    def paintEvent(self, _event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        p.setPen(QPen(QColor(theme.PANE_LINE), 1))
        p.setBrush(QColor(theme.PANE_TITLE))
        p.drawRoundedRect(r, 16, 16)
        if self.what:
            num, glimmer, shape = self.what
            _draw_art(p, r, art(num, self.width() - 20, self.devicePixelRatioF(), glimmer, shape))
        p.end()


class Bar(QWidget):
    """A thin bar: how full, 0 to 1."""

    def __init__(self, colour: str, high: int = 10):
        super().__init__()
        self.colour, self.share = colour, 0.0
        self.setFixedHeight(high)

    def set_share(self, share: float) -> None:
        share = max(0.0, min(1.0, share))
        if share != self.share:
            self.share = share
            self.update()

    def paintEvent(self, _event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        round_ = r.height() / 2
        p.setPen(QPen(QColor(theme.FIELD_EDGE), 1))
        p.setBrush(QColor(theme.FIELD))
        p.drawRoundedRect(r, round_, round_)
        if self.share > 0:
            clip = QPainterPath()
            clip.addRoundedRect(r, round_, round_)
            p.setClipPath(clip)
            p.fillRect(QRectF(r.left(), r.top(), r.width() * self.share, r.height()), QColor(self.colour))
        p.end()


# Lists drawn a row at a time: 151 tiles or 5,000 viewers cost what's on screen ------------------------------------

class _Rows(QAbstractListModel):
    def __init__(self, name):
        super().__init__()
        self.rows: list = []
        self._name = name

    def rowCount(self, _parent=QModelIndex()) -> int:  # noqa: N802, B008 (Qt's own signature)
        return len(self.rows)

    def data(self, index, role=Qt.ItemDataRole.DisplayRole):
        if not index.isValid() or index.row() >= len(self.rows):
            return None
        if role == Qt.ItemDataRole.UserRole:
            return self.rows[index.row()]
        if role in (Qt.ItemDataRole.DisplayRole, Qt.ItemDataRole.AccessibleTextRole):
            return self._name(self.rows[index.row()])
        return None

    def fill(self, rows: list) -> None:
        self.beginResetModel()
        self.rows = rows
        self.endResetModel()


def _font(widget, px: int, weight) -> QFont:
    font = QFont(widget.font())
    font.setPixelSize(px)
    font.setWeight(weight)
    return font


class _TileLook(QStyledItemDelegate):
    """A critter's tile: its picture, name and number. In a viewer's book one not caught is an outline."""

    def sizeHint(self, _option, _index) -> QSize:  # noqa: N802
        return self.parent().gridSize()

    def paint(self, p: QPainter, option, index) -> None:
        view: CritterGrid = self.parent()
        num = index.data(Qt.ItemDataRole.UserRole)
        have = view.have is None or num in view.have
        glimmer = num in view.glimmers
        r = QRectF(option.rect).adjusted(4, 4, -4, -4)
        p.save()
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        picked = bool(option.state & QStyle.StateFlag.State_Selected)
        over = bool(option.state & QStyle.StateFlag.State_MouseOver)
        p.setPen(QPen(QColor(theme.ACCENT if picked else theme.BUTTON_RIM if over else theme.PANE_LINE),
                      2 if picked else 1))
        p.setBrush(QColor(theme.SELECT_BG if picked else theme.RAISED if have else theme.PANE_FILL))
        p.drawRoundedRect(r, 14, 14)
        _draw_art(p, QRectF(r.left(), r.top() + 4, r.width(), ART),
                  art(num, ART, view.devicePixelRatioF(), glimmer, not have))
        ink = theme.SELECT_TEXT if picked else theme.TEXT_BRIGHT if have else theme.MUTED
        p.setPen(QColor(ink))
        p.setFont(_font(view, 13, QFont.Weight.ExtraBold))
        p.drawText(QRectF(r.left() + 2, r.top() + ART + 4, r.width() - 4, 18), Qt.AlignmentFlag.AlignCenter,
                   partners.name_of(num))
        p.setPen(QColor(theme.SELECT_TEXT if picked else theme.MUTED))
        p.setFont(_font(view, 12, QFont.Weight.DemiBold))
        level = view.levels.get(num)
        under = f"{num:03d}" + (f"  ·  {level_words(level)}" if level else "")
        p.drawText(QRectF(r.left() + 2, r.top() + ART + 21, r.width() - 4, 16), Qt.AlignmentFlag.AlignCenter, under)
        if glimmer:  # a gold star: they have its Glimmer
            p.setPen(QColor(theme.WARN))
            p.setFont(_font(view, 16, QFont.Weight.ExtraBold))
            p.drawText(QRectF(r.right() - 24, r.top() + 4, 20, 20), Qt.AlignmentFlag.AlignCenter, "★")
        p.restore()


class CritterGrid(QListView):
    """Critters as tiles, as many across as fit."""

    picked = Signal(int)

    def __init__(self):
        super().__init__()
        self.have: set[int] | None = None  # a viewer's caught ones; None: the guide, every one in full
        self.glimmers: set[int] = set()
        self.levels: dict[int, int] = {}
        self._rows = _Rows(lambda num: partners.name_of(num))
        self.setModel(self._rows)
        self.setItemDelegate(_TileLook(self))
        self.setViewMode(QListView.ViewMode.IconMode)
        self.setMovement(QListView.Movement.Static)
        self.setResizeMode(QListView.ResizeMode.Adjust)
        self.setUniformItemSizes(True)
        self.setGridSize(TILE)
        self.setMouseTracking(True)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setVerticalScrollMode(QListView.ScrollMode.ScrollPerPixel)
        self.verticalScrollBar().setSingleStep(40)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setStyleSheet("QListView { background: transparent; border: none; outline: none; }" + theme.SCROLL_BARS)
        self.selectionModel().currentChanged.connect(self._current)

    def _current(self, now, _before) -> None:
        num = now.data(Qt.ItemDataRole.UserRole)
        if num:
            self.picked.emit(num)

    def shown(self) -> list[int]:
        return self._rows.rows

    def fill(self, nums: list[int], have=None, glimmers=(), levels=None) -> None:
        self.have = None if have is None else set(have)
        self.glimmers, self.levels = set(glimmers), dict(levels or {})
        if nums != self._rows.rows:
            self._rows.fill(list(nums))
        self.viewport().update()

    def pick(self, num: int) -> None:
        if num in self._rows.rows:
            self.setCurrentIndex(self._rows.index(self._rows.rows.index(num)))

    def resizeEvent(self, event) -> None:  # noqa: N802
        """The tiles share the row's width, so no empty strip is left at its end."""
        room = self.viewport().width() - self.style().pixelMetric(QStyle.PixelMetric.PM_ScrollBarExtent) - 4  # (Qt's own)
        across = max(1, room // TILE.width())
        size = QSize(max(TILE.width(), room // across), TILE.height())
        if size != self.gridSize():
            self.setGridSize(size)
        super().resizeEvent(event)


class _ViewerLook(QStyledItemDelegate):
    """A viewer's row: their partner (or their place), their name and how many they caught."""

    def sizeHint(self, _option, _index) -> QSize:  # noqa: N802
        return QSize(100, ROW_H)

    def paint(self, p: QPainter, option, index) -> None:
        row = index.data(Qt.ItemDataRole.UserRole)
        view = self.parent()
        r = QRectF(option.rect)
        p.save()
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        picked = bool(option.state & QStyle.StateFlag.State_Selected)
        if picked or option.state & QStyle.StateFlag.State_MouseOver:
            p.fillRect(r, QColor(theme.SELECT_BG if picked else theme.RAISED))
        p.fillRect(QRectF(r.left(), r.bottom() - 1, r.width(), 1), QColor(theme.PANE_LINE))
        ratio = view.devicePixelRatioF()
        spot = QRectF(r.left() + 14, r.top() + 8, 44, 44)
        if row["partner"]:
            _draw_art(p, spot, art(row["partner"][0], 44, ratio, row["partner"][1]))
            logo = platform_logos.tile(row["place"], 18)
            p.drawPixmap(QRectF(spot.right() - 14, spot.bottom() - 15, 18, 18), logo, QRectF(logo.rect()))
        else:
            logo = platform_logos.tile(row["place"], 32)
            p.drawPixmap(QRectF(spot.center().x() - 16, spot.center().y() - 16, 32, 32), logo, QRectF(logo.rect()))
        words = r.adjusted(72, 0, -12, 0)
        p.setPen(QColor(theme.SELECT_TEXT if picked else theme.TEXT_BRIGHT))
        p.setFont(_font(view, 14, QFont.Weight.ExtraBold))
        name = p.fontMetrics().elidedText(row["name"], Qt.TextElideMode.ElideRight, int(words.width()))
        p.drawText(QRectF(words.left(), r.top() + 10, words.width(), 20), Qt.AlignmentFlag.AlignVCenter, name)
        p.setPen(QColor(theme.SELECT_TEXT if picked else theme.MUTED))
        p.setFont(_font(view, 13, QFont.Weight.DemiBold))
        under = p.fontMetrics().elidedText(viewer_line(row), Qt.TextElideMode.ElideRight, int(words.width()))
        p.drawText(QRectF(words.left(), r.top() + 31, words.width(), 18), Qt.AlignmentFlag.AlignVCenter, under)
        p.restore()


def viewer_line(row: dict) -> str:
    caught = tr("{n} of {all} caught", n=row["caught"], all=len(critter_book.entries()))
    if not row["partner"]:
        return caught
    return f"{caught}  ·  {level_words(row['partner'][2])}"


# A critter's page --------------------------------------------------------------------------------------------------

class CritterPage(QScrollArea):
    """Everything the guide knows about one critter."""

    go = Signal(int)  # a form of its family was pressed

    def __init__(self):
        super().__init__()
        self.num = 0
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setStyleSheet("QScrollArea { background: transparent; }" + theme.SCROLL_BARS)
        self.viewport().setStyleSheet("background: transparent;")
        self.page = QWidget()
        self.page.setObjectName("critterPage")
        self.page.setStyleSheet("#critterPage { background: transparent; }")
        self.box = QVBoxLayout(self.page)
        self.box.setContentsMargins(20, 16, 20, 16)
        self.box.setSpacing(10)
        self.setWidget(self.page)

    def show_critter(self, num: int) -> None:
        row = critter_book.entry(num)
        if row is None:
            return
        self.num = num
        _clear(self.box)
        extra = critter_book.more(num)
        inside = self.width() - 42
        head = QHBoxLayout()
        head.setSpacing(14)
        picture = Art(120)
        picture.show_critter(num)
        head.addWidget(picture, 0, Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
        side = QVBoxLayout()
        side.setSpacing(4)
        side.addWidget(_words(row["name"], 20, 900, theme.TEXT_BRIGHT))
        side.addWidget(_words(f"{num:03d}  ·  {tt(dict(critter_book.RARITIES)[row['rarity']])}", 13, 700, theme.LABEL))
        side.addWidget(_words(tt(row["stage"]), 13, 700, theme.LABEL))
        for kind in row["types"]:
            side.addWidget(TypeBadge(kind))
        side.addStretch(1)
        head.addLayout(side)
        head.addStretch(1)
        self.box.addLayout(head)
        self.box.addWidget(_words(row["entry"], 14, 500, theme.TEXT, wrap=True))
        count = critter_book.caught_by(num)
        self.caught = _words(tr("Caught by {n} viewers", n=count) if count != 1 else tr("Caught by 1 viewer"), 14, 800,
                             theme.ACCENT)
        self.box.addWidget(self.caught)

        low, high = extra["wild"]
        facts = [("Found Wild", tr("Lv {low} to {high}", low=low, high=high) if low != high else level_words(low)),
                 ("Kind", row["kind"]), ("Height||critter", tr("{n} cm", n=row["height"]) if row["height"] else ""),
                 ("Weight||critter", tr("{n} kg", n=row["weight"]) if row["weight"] else ""),
                 ("Home||critter", row["home"]), ("Snack", row["snack"])]
        grid = QGridLayout()
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(5)
        grid.setColumnMinimumWidth(0, 90)
        grid.setColumnStretch(1, 1)
        for at, (name, words) in enumerate((n, w) for n, w in facts if w):
            grid.addWidget(_words(tt(name), 13, 700, theme.MUTED), at, 0, Qt.AlignmentFlag.AlignTop)
            grid.addWidget(_words(words, 13, 700, theme.TEXT_BRIGHT, wrap=True), at, 1)
        self._part("Facts", grid)
        for title, kinds in (("Strong Against", extra["strong"]), ("Weak To", extra["weak"])):
            if kinds:
                badges = QGridLayout()
                badges.setHorizontalSpacing(10)
                badges.setVerticalSpacing(6)
                for at, kind in enumerate(kinds):
                    badges.addWidget(TypeBadge(kind), at // 3, at % 3)
                badges.setColumnStretch(3, 1)
                self._part(title, badges)
        if len(extra["family"]) > 1:
            line = QHBoxLayout()
            line.setSpacing(6)
            each = (inside - 12) // 3
            for form, at in extra["family"]:
                line.addWidget(self._form(form, at, each))
            line.addStretch(1)
            self._part("Family", line)
        moves = QGridLayout()
        moves.setHorizontalSpacing(12)
        moves.setVerticalSpacing(5)
        moves.setColumnMinimumWidth(0, 46)
        moves.setColumnStretch(1, 1)
        for at, (level, move, kind) in enumerate(extra["moves"]):
            moves.addWidget(_words(level_words(level), 13, 700, theme.MUTED), at, 0)
            moves.addWidget(_words(move, 13, 700, theme.TEXT_BRIGHT), at, 1)
            moves.addWidget(TypeBadge(kind), at, 2)
        self._part("Moves It Learns", moves)
        web = _button("Open Its Web Page", lambda: QDesktopServices.openUrl(QUrl(partners.guide_link(num))),
                      theme.INFO_COLORS)
        self.box.addSpacing(4)
        self.box.addWidget(web, 0, Qt.AlignmentFlag.AlignLeft)
        self.box.addStretch(1)
        self.verticalScrollBar().setValue(0)

    def _part(self, title: str, layout) -> None:
        line = QFrame()
        line.setFixedHeight(1)
        line.setStyleSheet(f"background: {theme.PANE_LINE}; border: none;")
        self.box.addWidget(line)
        self.box.addWidget(_words(tt(title), 14, 900, theme.TEXT_BRIGHT))
        self.box.addLayout(layout)

    def _form(self, num: int, at: int | None, wide: int) -> QWidget:
        form = FormTile(num, tr("Grows at {n}", n=at) if at else tt("Full Grown"), num == self.num, wide)
        form.clicked.connect(lambda _on=False: self.go.emit(num))
        return form


class FormTile(QAbstractButton):
    """A form of a critter's family: its picture, its name and when it grows. A press opens its page."""

    def __init__(self, num: int, under: str, here: bool, wide: int):
        super().__init__()
        self.num, self.under, self.here = num, under, here
        self.setText(partners.name_of(num))
        self.setAccessibleName(f"{self.text()}, {under}")
        self.setFixedSize(wide, 108)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def paintEvent(self, _event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        r = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        lit = self.underMouse() or self.hasFocus()
        p.setPen(QPen(QColor(theme.ACCENT if self.here else theme.BUTTON_RIM if lit else theme.PANE_LINE),
                      2 if self.here else 1))
        p.setBrush(QColor(theme.RAISED))
        p.drawRoundedRect(r, 12, 12)
        _draw_art(p, QRectF(r.left(), r.top() + 4, r.width(), 60), art(self.num, 60, self.devicePixelRatioF()))
        for words, top, px, weight, ink in ((self.text(), 66, 12, QFont.Weight.ExtraBold, theme.TEXT_BRIGHT),
                                            (self.under, 83, 11, QFont.Weight.DemiBold, theme.MUTED)):
            p.setPen(QColor(ink))
            p.setFont(_font(self, px, weight))
            p.drawText(QRectF(r.left(), r.top() + top, r.width(), 16), Qt.AlignmentFlag.AlignCenter, words)
        p.end()

    def enterEvent(self, event) -> None:  # noqa: N802
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802
        self.update()
        super().leaveEvent(event)


# The window --------------------------------------------------------------------------------------------------------

def _split(left: QWidget, right: QWidget, fixed: QWidget) -> QHBoxLayout:
    """Two parts of a page with the panes' hairline between them; `fixed` keeps its width (_reflow sets it)."""
    row = QHBoxLayout()
    row.setContentsMargins(0, 0, 0, 0)
    row.setSpacing(0)
    line = QFrame()
    line.setFixedWidth(1)
    line.setStyleSheet(f"background: {theme.PANE_LINE}; border: none;")
    row.addWidget(left, 0 if left is fixed else 1)
    row.addWidget(line)
    row.addWidget(right, 0 if right is fixed else 1)
    return row


def _pane() -> tuple[QWidget, QVBoxLayout]:
    pane = QWidget()
    box = QVBoxLayout(pane)
    box.setContentsMargins(0, 0, 0, 0)
    box.setSpacing(0)
    return pane, box


class CritterWindow(RailWindow):
    TITLE = "Critter Catch"
    ICON = ("bug", "green")
    PAGES = (("now", "Now", "target"), ("viewers", "Viewers", "people"), ("guide", "Guide", ("bug", "green")))
    EDGE_PAGES = frozenset({"now", "viewers", "guide"})

    def __init__(self, window, page: str = "", parent: QWidget | None = None):
        self.window_ = window
        self.viewer = ""  # the viewer picked, by key
        self._seen: tuple = ()
        self._month: tuple | None = None
        super().__init__(page, parent if parent is not None else window)
        self._look = QTimer(self, interval=LOOK_MS)
        self._look.timeout.connect(self.look)
        self._look.start()

    def page_shown(self, key: str) -> None:
        self._reflow()
        self.look()

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._reflow()

    def _reflow(self) -> None:
        """A narrow window: what sits side by side on a wide one goes one above the other, nothing is cut."""
        narrow = self.width() < NARROW
        for name, wide in (("critter", SIDE_NARROW if narrow else SIDE_W), ("viewer_list", LIST_NARROW if narrow else LIST_W)):
            part = getattr(self, name, None)
            if part is not None and part.maximumWidth() != wide:
                part.setFixedWidth(wide)
        way = QBoxLayout.Direction.TopToBottom if narrow else QBoxLayout.Direction.LeftToRight
        for name in ("guide_tools", "controls", "partner_line"):
            row = getattr(self, name, None)
            if row is not None and row.direction() != way:
                row.setDirection(way)

    def look(self) -> None:
        """Once a second: Now follows the game; the viewers only when a catch or a partner changed."""
        key = self.current_page()
        if key not in self._built:
            return
        if key == "now":
            self.fill_now()
        elif key == "viewers" and critter_book.version() != self._seen:
            self.fill_viewers()

    def done(self, result: int) -> None:
        self._look.stop()
        super().done(result)

    # Critter Guide -------------------------------------------------------------------------------------------------

    def page_guide(self) -> QWidget:
        left, box = _pane()
        tools = self.guide_tools = QBoxLayout(QBoxLayout.Direction.LeftToRight)
        tools.setContentsMargins(20, 12, 20, 8)
        tools.setSpacing(10)
        self.guide_search = _search("Name, number or type", self.fill_guide)
        self.guide_rarity = _pick_from((("", "Any Rarity"), *critter_book.RARITIES), self.fill_guide, "Rarity", 138)
        self.guide_type = _pick_from((("", "Any Type"), *((t, f"{t}||type") for t in critter_types.TYPES)), self.fill_guide, "Type",
                                     124)
        tools.addWidget(self.guide_search, 1)
        both = QHBoxLayout()
        both.setSpacing(10)
        both.addWidget(self.guide_rarity)
        both.addWidget(self.guide_type)
        both.addStretch(1)
        tools.addLayout(both)
        box.addLayout(tools)
        self.guide_note = _words("", 13, 700, theme.MUTED)
        self.guide_note.setContentsMargins(22, 0, 20, 4)
        box.addWidget(self.guide_note)
        self.grid = CritterGrid()
        inset = QHBoxLayout()
        inset.setContentsMargins(16, 0, 6, 8)
        inset.addWidget(self.grid)
        box.addLayout(inset, 1)
        self.critter = CritterPage()
        self.grid.picked.connect(self.critter.show_critter)
        self.critter.go.connect(self.open_critter)
        page = QWidget()
        page.setLayout(_split(left, self.critter, self.critter))
        self._reflow()
        self.fill_guide()
        self.grid.pick(1)
        return page

    def fill_guide(self) -> None:
        if not hasattr(self, "grid"):
            return
        found = critter_book.guide(self.guide_search.text(), self.guide_rarity.currentData(), self.guide_type.currentData())
        self.grid.fill(found)
        total = len(critter_book.entries())
        self.guide_note.setText(tr("All {n} critters", n=total) if len(found) == total else
                                tr("{n} of {all} critters", n=len(found), all=total) if found else
                                tr("No critter matches. Try another name or type."))
        if self.critter.num in found:
            self.grid.blockSignals(True)
            self.grid.pick(self.critter.num)
            self.grid.blockSignals(False)

    def open_critter(self, num: int) -> None:
        """The guide at this critter, from any page."""
        self.open_page("guide")
        if num not in self.grid.shown():
            for box in (self.guide_rarity, self.guide_type):
                box.setCurrentIndex(0)
            self.guide_search.clear()
        self.grid.pick(num)

    # Viewers -------------------------------------------------------------------------------------------------------

    def page_viewers(self) -> QWidget:
        left, box = _pane()
        tools = QVBoxLayout()
        tools.setContentsMargins(14, 12, 14, 10)
        tools.setSpacing(8)
        self.viewer_search = _search("Find a viewer", self.fill_viewers)
        self.viewer_sort = _pick_from(critter_book.SORTS, self.fill_viewers, "Sort", 0)
        tools.addWidget(self.viewer_search)
        tools.addWidget(self.viewer_sort)
        box.addLayout(tools)
        self.people = QListView()
        self.people_rows = _Rows(lambda row: f"{row['name']}, {viewer_line(row)}")
        self.people.setModel(self.people_rows)
        self.people.setItemDelegate(_ViewerLook(self.people))
        self.people.setUniformItemSizes(True)
        self.people.setMouseTracking(True)
        self.people.setFrameShape(QFrame.Shape.NoFrame)
        self.people.setVerticalScrollMode(QListView.ScrollMode.ScrollPerPixel)
        self.people.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.people.setStyleSheet(f"QListView {{ background: transparent; border: none; border-radius: 0px; border-top: 1px solid {theme.PANE_LINE};"
                                  " outline: none; }" + theme.SCROLL_BARS)
        self.people.selectionModel().currentChanged.connect(self._viewer_picked)
        box.addWidget(self.people, 1)

        right, page = _pane()
        self.partner_box = QWidget()
        about = QVBoxLayout(self.partner_box)
        about.setContentsMargins(24, 14, 20, 14)
        about.setSpacing(8)
        self.viewer_name = _words("", 20, 900, theme.TEXT_BRIGHT, wrap=True)
        about.addWidget(self.viewer_name)
        self.partner_line = QBoxLayout(QBoxLayout.Direction.LeftToRight)
        self.partner_line.setSpacing(16)
        about.addLayout(self.partner_line)
        page.addWidget(self.partner_box)
        frame, inside = flat_section("Field Journal", spacing=0, margins=(16, 8, 6, 8))
        bar = flat_bar_row(frame)
        bar.addStretch(1)
        self.journal_note = bar_note("")
        bar.addWidget(self.journal_note)
        self.journal = CritterGrid()
        self.journal.clicked.connect(lambda at: self.open_critter(at.data(Qt.ItemDataRole.UserRole)))
        self.journal.setToolTip(tr("Click a critter to open it in the guide"))
        inside.addWidget(self.journal)
        page.addWidget(frame, 1)

        self.viewer_list = left
        self._reflow()
        self.viewer_stack = QStackedWidget()
        together = QWidget()
        together.setLayout(_split(left, right, left))
        self.viewer_stack.addWidget(together)
        empty, nobody = _pane()
        nobody.addStretch(1)
        nobody.addWidget(EmptyState("Viewers show here once they pick a starter critter or catch one.",
                                    title="No Viewers Yet"))
        nobody.addStretch(1)
        self.viewer_stack.addWidget(empty)
        self.fill_viewers()
        return self.viewer_stack

    def fill_viewers(self) -> None:
        if not hasattr(self, "viewer_stack"):
            return
        self._seen = critter_book.version()
        words = self.viewer_search.text()
        rows = critter_book.viewers(words, self.viewer_sort.currentData())
        self.viewer_stack.setCurrentIndex(0 if rows or words else 1)
        keys = [r["key"] for r in rows]
        self.people.selectionModel().blockSignals(True)
        at = self.people.verticalScrollBar().value()
        self.people_rows.fill(rows)
        if self.viewer not in keys:
            self.viewer = keys[0] if keys else ""
        if self.viewer:
            self.people.setCurrentIndex(self.people_rows.index(keys.index(self.viewer)))
        self.people.verticalScrollBar().setValue(at)
        self.people.selectionModel().blockSignals(False)
        self.people.viewport().update()
        self.fill_viewer(rows[keys.index(self.viewer)] if self.viewer else None)

    def _viewer_picked(self, now, _before) -> None:
        row = now.data(Qt.ItemDataRole.UserRole)
        if row:
            self.viewer = row["key"]
            self.fill_viewer(row)

    def fill_viewer(self, row: dict | None) -> None:
        _clear(self.partner_line)
        got = critter_book.book(row["key"]) if row else {"caught": [], "glimmers": [], "levels": {}, "partner": None}
        total = len(critter_book.entries())
        self.journal.fill([r["num"] for r in critter_book.entries()], got["caught"], got["glimmers"], got["levels"])
        note = tr("{n} of {all}", n=len(got["caught"]), all=total)
        if got["glimmers"]:
            note += f"  ·  ★ {len(got['glimmers'])}"
        self.journal_note.setText(note)
        self.viewer_name.setText(row["name"] if row else tr("No viewer by that name."))
        if row is None:
            return
        partner = got["partner"]
        both = QHBoxLayout()  # their partner and its line stay together; the stats go under them when it's narrow
        both.setSpacing(16)
        self.partner_line.addLayout(both, 1)
        if partner:
            picture = Art(104)
            picture.show_critter(partner["num"], partner["glimmer"])
            both.addWidget(picture, 0, Qt.AlignmentFlag.AlignTop)
        words = QVBoxLayout()
        words.setSpacing(5)
        if row["title"]:
            words.addWidget(_words(tt(row["title"]), 13, 800, theme.ACCENT))
        if not partner:
            words.addWidget(_words(tr("No partner yet. They pick one by typing !starter in chat."), 14, 600, theme.MUTED,
                                   wrap=True))
            words.addStretch(1)
            both.addLayout(words, 1)
            return
        words.addWidget(_words(f"{partners.name_of(partner['num'], partner['glimmer'])}  ·  {level_words(partner['level'])}",
                               15, 800, theme.TEXT_BRIGHT))
        into, need = partner["xp"]
        bar = Bar(theme.ACCENT)
        bar.set_share(into / need if need else 1.0)
        bar.setAccessibleName(tr("{n} of {all} XP to the next level", n=into, all=need))
        words.addWidget(bar)
        after = tr("Grows into {name} at Lv {n}", name=partners.name_of(partners.next_form(partner["num"])),
                   n=partner["at"]) if partner["at"] else tr("Full grown")
        words.addWidget(_words(f"{after}  ·  {tr('Bond {n}', n=partner['bond'])}", 13, 700, theme.LABEL, wrap=True))
        words.addStretch(1)
        both.addLayout(words, 1)
        side = QGridLayout()
        side.setHorizontalSpacing(12)
        side.setVerticalSpacing(5)
        for at, (stat, value) in enumerate(zip(partners.STAT_WORDS, partner["stats"])):
            side.addWidget(_words(tt(stat), 13, 700, theme.MUTED), at, 0)
            side.addWidget(_words(str(value), 13, 800, theme.TEXT_BRIGHT), at, 1)
        for at, (move, *_more) in enumerate(partner["moves"]):
            side.addWidget(_words(move, 13, 700, theme.TEXT_BRIGHT), at, 3)
        side.setColumnMinimumWidth(2, 8)
        side.setRowStretch(4, 1)
        side.setColumnStretch(4, 1)
        self.partner_line.addLayout(side)

    # Now -----------------------------------------------------------------------------------------------------------

    def page_now(self) -> QWidget:
        self.now_stack = QStackedWidget()
        scroll, page = edge_page()
        box = page.layout()
        first, inside = flat_section("On Screen", spacing=12, margins=(24, 16, 20, 16))
        first.bar.setStyleSheet(first.bar.styleSheet().replace(f"border-top: 1px solid {theme.PANE_LINE};", ""))
        bar = flat_bar_row(first)
        bar.addStretch(1)
        self.live_note = bar_note("")
        bar.addWidget(self.live_note)
        row = QHBoxLayout()
        row.setSpacing(18)
        self.now_art = Art(140)
        row.addWidget(self.now_art, 0, Qt.AlignmentFlag.AlignTop)
        words = QVBoxLayout()
        words.setSpacing(6)
        self.now_name = _words("", 20, 900, theme.TEXT_BRIGHT, wrap=True)
        self.now_line = _words("", 14, 700, theme.LABEL, wrap=True)
        self.now_health = Bar(theme.ACCENT, 12)
        self.now_caught = _words("", 14, 700, theme.ACCENT, wrap=True)
        for part in (self.now_name, self.now_line, self.now_health, self.now_caught):
            words.addWidget(part)
        words.addStretch(1)
        row.addLayout(words, 1)
        inside.addLayout(row)
        box.addWidget(first)

        controls, inside = flat_section("Controls", spacing=10, margins=(24, 14, 20, 14))
        row = self.controls = QBoxLayout(QBoxLayout.Direction.LeftToRight)
        row.setSpacing(10)
        self.which = combo(14)
        self.which.addItem(tt("Any Critter"), "")
        for entry in critter_book.entries():
            self.which.addItem(f"{entry['num']:03d}  {entry['name']}", entry["name"])
        self.which.setFixedWidth(220)
        self.which.setAccessibleName(tt("Critter to Send"))
        self.send = _button("Send a Critter", self.send_critter, theme.APPLY_COLORS)
        self.leave = _button("End Visit", lambda: self.control("end"))
        self.pause = _button("Pause Visits", lambda: self.control("resume" if self.paused else "pause"))
        self.paused = False
        presses = QHBoxLayout()
        presses.setSpacing(10)
        for part in (self.send, self.leave, self.pause):
            presses.addWidget(part)
        presses.addStretch(1)
        row.addWidget(self.which)
        row.addLayout(presses, 1)
        inside.addLayout(row)
        self.control_note = _words("", 13, 600, theme.MUTED, wrap=True)
        inside.addWidget(self.control_note)
        box.addWidget(controls)

        stream, inside = flat_section("This Stream", spacing=0, margins=(24, 14, 20, 14))
        self.counts = {}
        row = QHBoxLayout()
        row.setSpacing(36)
        for key, name in (("visits", "Visits"), ("caught", "Catches"), ("glimmers", "Glimmers")):
            pair = QVBoxLayout()
            pair.setSpacing(0)
            self.counts[key] = _words("0", 24, 900, theme.TEXT_BRIGHT)
            pair.addWidget(self.counts[key])
            pair.addWidget(_words(tt(name), 13, 700, theme.MUTED))
            row.addLayout(pair)
        row.addStretch(1)
        row.addWidget(_button("Show Recap On Stream", self.recap), 0, Qt.AlignmentFlag.AlignVCenter)
        inside.addLayout(row)
        box.addWidget(stream)

        month, self.month_box = flat_section("Top Keepers This Month", spacing=0, margins=(24, 8, 20, 12))
        box.addWidget(month)
        box.addStretch(1)
        self.now_stack.addWidget(scroll)
        missing, nothing = _pane()
        nothing.addStretch(1)
        # (Petal, build 18 B4) it named three menus to walk: a button goes there
        nothing.addWidget(EmptyState("Get it from the Plugin Store, then add it to a bloom with + Add.",
                                     action="Get Critter Catch", on_action=self._get_critter_catch, green=True,
                                     title="Critter Catch Isn't Added Yet"))
        nothing.addStretch(1)
        self.now_stack.addWidget(missing)
        self.fill_now()
        return self.now_stack

    def _get_critter_catch(self) -> None:
        window = self.window_
        log.info("critter window: Get Critter Catch pressed, so the Plugin Store opens on it")
        self.close()
        if window is not None and hasattr(window, "open_plugins"):
            QTimer.singleShot(0, window, lambda: window.open_plugins("store", "Critter Catch"))

    def leaf_settings(self) -> dict | None:
        """The Critter Catch leaf's settings, or None with none in this garden."""
        cc = critter_book.game()
        col = getattr(self.window_, "collection", None)
        found = [s for s in getattr(col, "sources", []) if s.kind == critter_book.KIND]
        return {**cc.CritterCatchSource.defaults, **found[0].settings} if cc is not None and found else None

    def fill_now(self) -> None:
        got = critter_book.now_playing()
        settings = self.leaf_settings()
        self.now_stack.setCurrentIndex(1 if got is None or settings is None else 0)
        if got is None or settings is None:
            return
        here = got["critter"]
        self.paused = got["paused"]
        self.live_note.setText(tt("Live") if got["live"] else tt("Not Live"))
        self.now_art.show_critter(here["num"] if here else None, bool(here and here["glimmer"]))
        self.now_health.setVisible(bool(here))
        if here:
            self.now_name.setText(f"{partners.name_of(here['num'], here['glimmer'])}  ·  {level_words(here['level'])}")
            self.now_line.setText(tr("Leaves in {time}  ·  Health {n}", time=clock(here["left"]), n=percent(here["health"])))
            self.now_health.set_share(here["health"])
            self.now_caught.setText(tr("Caught by {names}", names=", ".join(here["caught_by"])) if here["caught_by"]
                                    else tr("Nobody has caught it yet"))
        else:
            self.now_name.setText(tt("No Critter Out"))
            if got["paused"]:
                line = tr("Visits are paused.")
            elif got["next"] is not None and got["live"]:
                line = tr("The next one comes in about {time}.", time=clock(got["next"]))
            else:
                line = tr("Critters visit by themselves while you're live.")
            self.now_line.setText(line)
            self.now_caught.setText("")
        self.send.setEnabled(not here)
        self.which.setEnabled(not here)
        self.leave.setEnabled(bool(here))
        self.pause.setText(tt("Resume Visits") if got["paused"] else tt("Pause Visits"))
        self.control_note.setText(tr("One critter visits at a time.") if here else
                                  tr("It walks in on every bloom that shows Critter Catch."))
        for key, label in self.counts.items():
            label.setText(f"{got[key]:,}")
        if got["top"] != self._month:
            self._month = got["top"]
            _clear(self.month_box)
            for at, (name, count) in enumerate(got["top"], 1):
                line = QWidget()
                row = QHBoxLayout(line)
                row.setContentsMargins(0, 6, 0, 6)
                row.setSpacing(12)
                place = _words(str(at), 15, 900, theme.MUTED)
                place.setFixedWidth(22)
                row.addWidget(place)
                row.addWidget(_words(name, 14, 800, theme.TEXT_BRIGHT, wrap=True), 1)
                row.addWidget(_words(tr("{n} caught", n=f"{count:,}"), 14, 700, theme.LABEL))
                self.month_box.addWidget(line)
            if not got["top"]:
                self.month_box.addWidget(_words(tr("Nobody has caught one this month yet."), 14, 600, theme.MUTED))

    def control(self, what: str, which: str = "") -> None:
        """What a moderator's !catch does: spawn, end, pause, resume."""
        cc, settings = critter_book.game(), self.leaf_settings()
        if cc is None or settings is None:
            return
        log.info("critter catch window: %s", what)
        cc.boss_command(what, which, settings, time.monotonic())
        self.fill_now()

    def send_critter(self) -> None:
        self.control("spawn", self.which.currentData() or "")

    def recap(self) -> None:
        cc = critter_book.game()
        if cc is not None:
            cc.show_recap()


def open_critters(window, page: str = "") -> CritterWindow:
    """One window, not modal, so it can stay open beside the stream."""
    from shiboken6 import isValid

    card = getattr(window, "_critter_window", None)
    if card is None or not isValid(card):
        card = window._critter_window = CritterWindow(window, page)
        card.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
    elif page:
        card.open_page(page)
    card.show()
    card.raise_()
    card.activateWindow()
    return card
