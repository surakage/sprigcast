"""One window with its pages in a rail on the left (0.7): Sound, Plugins, Phone & Guests and the like. It looks like
Settings: the same rail, cards and rows, folded to icon tiles on a narrow window.

Light: only the page it opens on is made, each other when it's first picked, and the window is let go when it closes.
Everything saves by itself; Done closes."""

from __future__ import annotations

import logging
import time

from PySide6.QtCore import QSize, Qt, QTimer
from PySide6.QtGui import QColor, QGuiApplication, QPainter
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QScrollArea,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from sprigcast.app import icons, theme
from sprigcast.core.lang import tt

log = logging.getLogger(__name__)

RAIL_ROW = 52
FILL_AFTER_MS = 30  # the window shows first, then its page is made
GUTTER = 14  # beside the cards, where a long page's scroll bar goes
RULE = "—"  # in PAGES: a thin line between two groups of pages
HEADING = "#"  # in PAGES: (HEADING, "Start") names the group of pages under it (the Chat window's five groups)


def heading(name: str) -> tuple[str, str]:
    return (HEADING, name)


def _is_page(entry) -> bool:
    return entry != RULE and not (isinstance(entry, tuple) and entry[0] == HEADING)


class _Rule(QWidget):
    """The thin line between two groups in the rail."""

    def __init__(self):
        super().__init__()
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)

    def paintEvent(self, _event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor(theme.PANE_LINE))  # (0.8 flat) the panes' own line
        painter.end()


def edge_page() -> tuple[QWidget, QWidget]:
    """(0.8 flat) an EDGE_PAGES page: (the scroll to return from page_<key>, the page inside to fill), both clear,
    no inset, no scroll bar room: its tinted bars and flat rows run to the pane's edges."""
    from PySide6.QtWidgets import QScrollArea, QVBoxLayout

    page = QWidget()
    page.setObjectName("edgePage")
    page.setStyleSheet("#edgePage { background: transparent; }")
    box = QVBoxLayout(page)
    box.setContentsMargins(0, 0, 0, 0)
    box.setSpacing(0)
    scroll = QScrollArea()
    scroll.setWidgetResizable(True)
    scroll.setFrameShape(QScrollArea.Shape.NoFrame)
    scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    scroll.setStyleSheet("QScrollArea { background: transparent; }")
    scroll.viewport().setStyleSheet("background: transparent;")
    scroll.setWidget(page)
    return scroll, page


def bar_note(text: str) -> "QLabel":
    """A quiet count or note at the right of a flat bar (4 Installed, 2 Paired)."""
    from PySide6.QtWidgets import QLabel

    note = QLabel(text)
    note.setStyleSheet(f"color: {theme.MUTED}; font-weight: 700; background: transparent; border: none; padding: 0px;")
    return note


def title_icon(icon, size: int = 24):
    """A window title's plain line icon: "line:name", a tile's (name, colour) or a tile's name, drawn as the icon
    pack's outline in the bright text ink."""
    from sprigcast.app import icon_pack

    name = icon[0] if isinstance(icon, tuple) else str(icon).removeprefix("line:")
    drawn = (f"outline:{name}" if name in icon_pack.KIND
             else f"outline:{icon_pack.APP_NAMES[name]}" if name in icon_pack.APP_NAMES else name)
    return icons.pixmap(drawn, theme.TEXT_BRIGHT, size)


class RailWindow(QDialog):
    TITLE = ""
    ICON = "sprig"
    PAGES: tuple = ()  # (key, name, icon), RULE or heading(name); page "x" is made by page_x()
    ROW_H = RAIL_ROW  # a page's row in the rail (a long rail asks for less: it fits with no scrolling)
    SIZE = (1180, 720)
    COMPACT_BELOW = 1000
    # (Petal, build 16) a narrow window keeps the rail's words, one line each in a slimmer rail that scrolls, instead
    # of folding to icons (Chat's sixteen icons told nothing apart and hid Bot Account below)
    KEEP_WORDS = False
    NARROW_SIDE = 170

    EDGE_PAGES: frozenset = frozenset()  # pages with no inset: they draw their own tinted bars to the edge

    def __init__(self, page: str = "", parent: QWidget | None = None):
        from sprigcast.app import settings_window as sw
        from sprigcast.app.settings_parts import style as parts_style

        theme.ui_burst()
        super().__init__(parent)
        from sprigcast.app.card import enter_rule

        enter_rule(self)  # (Petal, build 16) Enter does Save or nothing
        self.setWindowTitle(tt(self.TITLE))
        self.setObjectName("settingsWindow")  # Settings' one style sheet
        self._short = self._size_to_screen(parent)
        self.setStyleSheet(sw.window_style() + parts_style() + (sw.SHORT_STYLE if self._short else ""))
        self._sw = sw
        self.keys = [p[0] for p in self.PAGES if _is_page(p)]
        self._headings: list[QListWidgetItem] = []
        self._built: dict[str, QWidget] = {}
        self._compact: bool | None = None

        self.rail = QListWidget()  # (a list, so keys and screen readers work)
        self.rail.setObjectName("settingsNav")
        self.rail.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.rail.setCursor(Qt.CursorShape.PointingHandCursor)
        self.rail.setIconSize(QSize(sw.NAV_ICON, sw.NAV_ICON))
        # (Lichen b4) on a short screen a long rail (One Chat's fifteen pages) was cut at the bottom: it scrolls then
        self.rail.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.rail.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.stack = QStackedWidget()
        self._holders: dict[str, QWidget] = {}
        for entry in self.PAGES:
            if isinstance(entry, tuple) and entry[0] == HEADING:  # a group's name: quiet words, never picked
                row = QListWidgetItem(self.rail)
                row.setFlags(Qt.ItemFlag.NoItemFlags)
                row.setSizeHint(QSize(0, 24))
                row.setText(tt(entry[1]))
                font = self.rail.font()
                font.setPixelSize(12)
                font.setWeight(font.Weight.ExtraBold)
                row.setFont(font)
                row.setForeground(QColor(theme.MUTED))
                self._headings.append(row)
                continue
            if entry == RULE:
                row = QListWidgetItem(self.rail)
                row.setFlags(Qt.ItemFlag.NoItemFlags)
                row.setSizeHint(QSize(0, 27))  # the item sheet's padding, margin and edge (26) leave the line 1 px
                self.rail.setItemWidget(row, self._rule_widget())
                continue
            self._add_rail_row(entry)
        self.rail.currentItemChanged.connect(self._picked)
        self.stack.currentChanged.connect(lambda _i: QTimer.singleShot(0, self, self._fit_texts))

        self._side = QWidget()
        self._side.setObjectName("settingsSide")
        self._side.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        side = self._side_box = QVBoxLayout(self._side)
        side.setSpacing(10)
        side.addWidget(self.rail, 1)

        top = QHBoxLayout()
        top.setSpacing(12)
        title = self.heading = sw.heading(tt(self.TITLE), 24)
        mark = QLabel()
        # (Petal, build 16) every window's title has a plain line icon, as Chat's: no coloured tiles beside some
        mark.setPixmap(title_icon(self.ICON))
        mark.setStyleSheet("background: transparent;")
        top.addWidget(mark)  # (0.8 flat, Petal pc-08) the window's tile, then its name, as every flat head
        top.addWidget(title)
        top.addStretch(1)
        self.top = top

        self.foot = QHBoxLayout()
        self.foot.setSpacing(10)
        self.foot.addStretch(1)
        self.done_button = QPushButton(tt("Done"))
        self.done_button.setStyleSheet(theme.REMOVE_PILL + theme.CANCEL_COLORS + sw.FOOT_STYLE)
        self.done_button.setMinimumWidth(104)
        self.done_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.done_button.setAutoDefault(False)
        self.done_button.clicked.connect(self.accept)
        self.foot.addWidget(self.done_button)

        # (0.8 flat, Petal pc-08) the head, the rail, the page and the foot are flat panes to the window's edge, one
        # hairline between them: the window's own fill is the line's colour and shows in the 1 px gaps (as Settings).
        # Without the panes that fill was the page's whole background.
        edge, high = (18, 8) if self._short else (24, 12)
        head_bar, body, foot_bar = (QWidget() for _ in range(3))
        for bar, name, inside, margins in ((head_bar, "settingsBar", top, (edge, high, edge, high)),
                                           (body, "railPage", None, (16, 10 if self._short else 14, 24 - GUTTER, 10)),
                                           (foot_bar, "settingsBar", self.foot, (edge, high, edge, high))):
            bar.setObjectName(name)
            bar.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
            if inside is None:
                inside = self._page_box = QVBoxLayout()
                self._page_margins = margins
                inside.addWidget(self.stack)
            inside.setContentsMargins(*margins)
            bar.setLayout(inside)
        self.setStyleSheet(self.styleSheet() + f"#railPage {{ background: {theme.PANE_FILL}; border: none; }}")
        middle = QHBoxLayout()
        middle.setSpacing(1)
        middle.addWidget(self._side)
        middle.addWidget(body, 1)
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(1)
        root.addWidget(head_bar)
        root.addLayout(middle, 1)
        root.addWidget(foot_bar)

        self._first = page if page in self.keys else self.keys[0]
        self.rail.blockSignals(True)
        self.rail.setCurrentItem(self._row_of(self._first))
        self.rail.blockSignals(False)
        self.stack.setCurrentWidget(self._holders[self._first])
        self.stack.currentChanged.connect(lambda _i: self._page_edge())
        self._page_edge()
        self._set_compact(self.width() < self.COMPACT_BELOW)

    def _page_edge(self) -> None:
        """(0.8 flat, Petal set 4) a page in EDGE_PAGES runs to the pane's edges (tinted bars, flat rows edge to
        edge); the others keep the pane's inset."""
        key = next((k for k, h in self._holders.items() if h is self.stack.currentWidget()), "")
        self._page_box.setContentsMargins(*((0, 0, 0, 0) if key in self.EDGE_PAGES else self._page_margins))

    def _add_rail_row(self, entry: tuple, at: int | None = None) -> None:
        """A page's line in the rail and its empty holder. Its icon: a pack name, or (name, tile colour)."""
        key, name, icon = entry
        icon, kind = icon if isinstance(icon, tuple) else (icon, None)
        from sprigcast.app.menu_look import LIST_ICON, line_icon

        tile = line_icon(icon, LIST_ICON)  # (user 12-26) plain line icons; the picked row's in its own ink
        row = QListWidgetItem(tile, tt(name))
        if at is None:
            self.rail.addItem(row)
        else:
            self.rail.insertItem(at, row)
        row.setData(Qt.ItemDataRole.UserRole, key)
        row.setSizeHint(QSize(0, self.ROW_H))
        holder = self._holders[key] = QWidget()
        QVBoxLayout(holder).setContentsMargins(0, 0, 0, 0)
        self.stack.addWidget(holder)

    def make_page(self, key: str) -> QWidget:
        """Page "x" is made by page_x() (a window with pages of its own making can say otherwise)."""
        return getattr(self, f"page_{key}")()

    def _size_to_screen(self, parent) -> bool:
        """The mockup's size, never past the app it opens from or its screen. True on a short screen."""
        screen = (parent.screen() if parent is not None else None) or QGuiApplication.primaryScreen()
        room = screen.availableGeometry() if screen is not None else None
        width, height = self.SIZE
        if room is not None:
            width, height = min(width, room.width() - 40), min(height, room.height() - 60)
        window = parent.window() if parent is not None else None
        if window is not None and window.isVisible() and not (window.isMaximized() or window.isFullScreen()):
            width, height = min(width, window.width()), min(height, window.height())
        self.resize(max(width, 720), max(height, 480))
        return room is not None and room.height() < 900

    # Pages ---------------------------------------------------------------------------------------------------

    def _row_of(self, key: str) -> QListWidgetItem | None:
        return next((self.rail.item(i) for i in range(self.rail.count())
                     if self.rail.item(i).data(Qt.ItemDataRole.UserRole) == key), None)

    def current_page(self) -> str:
        row = self.rail.currentItem()
        return str(row.data(Qt.ItemDataRole.UserRole) or "") if row is not None else ""

    def open_page(self, key: str) -> None:
        """Show a page (made now if it's the first time)."""
        row = self._row_of(key)
        if row is None:
            return
        if self.rail.currentItem() is not row:
            self.rail.setCurrentItem(row)
        else:
            self._show(key)

    def _picked(self, row, _before=None) -> None:
        if row is not None and row.data(Qt.ItemDataRole.UserRole):
            self._show(str(row.data(Qt.ItemDataRole.UserRole)))

    def _show(self, key: str) -> None:
        self.ensure(key)
        self.stack.setCurrentWidget(self._holders[key])
        self._say_page()
        self.page_shown(key)
        QTimer.singleShot(0, self, self._fit_page)

    def _say_page(self) -> None:
        """"Sound"; with the rail folded to its icons, the open page's name after it, as Settings (Dew, build 12)."""
        page = next((tt(p[1]) for p in self.PAGES if _is_page(p) and p[0] == self.current_page()), "")
        folded = self._compact and not self.KEEP_WORDS  # (a rail that keeps its words names the page itself)
        self.heading.setText(f"{tt(self.TITLE)} › {page}" if folded and page else tt(self.TITLE))

    def page_shown(self, key: str) -> None:
        """For a window that has something to start or stop with a page."""

    def ensure(self, key: str) -> QWidget:
        """The page, made now if it isn't yet."""
        made = self._built.get(key)
        if made is None:
            began = time.perf_counter()
            made = self._built[key] = self.make_page(key)
            self._holders[key].layout().addWidget(made)
            self._sw.line_up_labels(made)
            took = 1000 * (time.perf_counter() - began)
            if took >= 100:
                log.info("%s: the %s page took %.0f ms to make", self.TITLE.lower(), key, took)
        return made

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        from sprigcast.app import size_limits

        size_limits.on_show(self)  # (user 12-27: the Plugins window shrank till it clipped) smallest + largest size
        if self._first:
            first, self._first = self._first, ""
            QTimer.singleShot(FILL_AFTER_MS, self, lambda: self._fill_first(first))
        from sprigcast.app.card import fit_window

        fit_window(self)

    def hideEvent(self, event) -> None:  # noqa: N802
        super().hideEvent(event)
        if self.isWindow() and not event.spontaneous():  # closed: hand its memory back, as the other big windows (U3)
            from sprigcast.core import pacing

            pacing.popup_closed(type(self).__name__)

    def _fill_first(self, first: str) -> None:
        # Closed before its first page was made: made then, Phone & Guests left a pairing window behind each time,
        # with a timer still running (Hemlock 2026-12-25)
        if self.isVisible() and self.current_page() == first:
            self._show(first)

    def _fit_texts(self) -> None:
        from sprigcast.app.card import fit_texts

        page = self.stack.currentWidget()
        if page is not None and self.isVisible():
            fit_texts(page)

    def keyPressEvent(self, event) -> None:  # noqa: N802
        from sprigcast.app.card import takes_enter

        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and takes_enter(self.focusWidget()):
            event.accept()  # Enter stays in a box that takes it
            return
        super().keyPressEvent(event)

    # A narrow window folds the rail to its icon tiles, like Settings -----------------------------------------------

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        if event.size().width() < self.COMPACT_BELOW:
            self._set_compact(True)
        QTimer.singleShot(0, self, self._fit_page)  # the full rail, or icons when the open page needs the room

    def _page_short(self) -> int:
        """How many px the open page's rows are wider than its pane: rows that don't scroll sideways are cut at
        the right edge by that much."""
        holder = self.stack.currentWidget()
        if holder is None:
            return 0
        short = 0
        for scroll in holder.findChildren(QScrollArea):
            inner = scroll.widget()
            if inner is None or not scroll.isVisible() or scroll.horizontalScrollBarPolicy() != Qt.ScrollBarPolicy.ScrollBarAlwaysOff:
                continue
            short = max(short, inner.minimumSizeHint().width() - scroll.viewport().width())
        return short

    def _fit_page(self) -> None:
        """(Lichen, 0.7 build 5: Chat > Your AI at 1085 px wide was cut on its right, "This computer has 8 GB", the
        AI Replies switch, Longest Reply) the window was wide enough for the full rail but not for the rail and
        that page: the rail goes to icons whenever the open page's rows don't fit beside the full one, and comes
        back once the window is as wide as that page needed."""
        if self.width() < self.COMPACT_BELOW or not self.isVisible():
            return
        if self.layout() is not None:
            self.layout().activate()  # measured on the panes as they'll be at this width, not as they were
        key = self.current_page()
        needs = self.__dict__.setdefault("_page_needs", {})
        if not self._compact:
            short = self._page_short()
            if short > 0:
                needs[key] = self.width() + short  # the window width at which this page fits beside the full rail
                self._set_compact(True)
                if self.KEEP_WORDS:
                    QTimer.singleShot(0, self, self._check_narrow)
        elif self.width() >= needs.get(key, 0):
            self._set_compact(False)
            QTimer.singleShot(0, self, self._fit_page)  # (a page never measured beside the full rail: measured now)

    def _check_narrow(self) -> None:
        """Beside the slim rail a page's rows still have to fit: one cut at the right edge is a fault to fix in that
        page (wrap it or stack its columns), said once a page and width in the log."""
        if not self.isVisible() or not self._compact:
            return
        if self.layout() is not None:
            self.layout().activate()
        short = self._page_short()
        said = self.__dict__.setdefault("_cut_said", set())
        if short > 0 and (self.current_page(), self.width()) not in said:
            said.add((self.current_page(), self.width()))
            log.warning("%s: page %s is cut %d px at the right beside the slim rail (window %d px wide)",
                        self.TITLE, self.current_page(), short, self.width())

    def rail_sheet(self, narrow: bool) -> str:
        """The rail's own style: a window can give its rows less padding; narrow, the words are 12 px."""
        return "#settingsNav { font-size: 12px; } #settingsNav::item { padding: 2px 6px; margin: 1px 0px; }" \
            if narrow else ""

    def _narrow_side(self) -> int:
        """The slim rail: as wide as its longest name needs at 12 px with an 18 px icon, at least NARROW_SIDE."""
        from PySide6.QtGui import QFont, QFontMetrics

        font = QFont(self.rail.font())
        font.setPixelSize(12)
        font.setWeight(QFont.Weight.Bold)
        metrics = QFontMetrics(font)
        widest = max((metrics.horizontalAdvance(tt(p[1])) for p in self.PAGES if _is_page(p)), default=0)
        bar = self.rail.verticalScrollBar().sizeHint().width()
        # the icon and its gap, the row's padding and edge, the side's margins, the scroll bar and a little air
        return max(self.NARROW_SIDE, widest + 18 + 8 + 2 * 6 + 2 + 2 * 8 + bar + 6)

    def _set_narrow(self, narrow: bool) -> None:
        self._compact = narrow
        self.rail.setStyleSheet(self.rail_sheet(narrow))
        icon = 18 if narrow else self._sw.NAV_ICON
        self.rail.setIconSize(QSize(icon, icon))
        side = self._narrow_side() if narrow else max(self._sw.SIDE_WIDTH, self._widest_row())
        self._side.setFixedWidth(side)
        self._side_box.setContentsMargins(*((8, 12, 8, 14) if narrow else (12, 12, 12, 14)))
        self._say_page()
        log.info("%s: the rail keeps its words at %d px (window %d px wide)", self.TITLE, side, self.width())

    def _widest_row(self) -> int:
        """(Lichen b4) the rail is as wide as its longest page name needs, so "Levels & Leaderboards" is never cut
        (Ubuntu's font is wider than the one the rail's width was set with)."""
        from PySide6.QtGui import QFontMetrics

        self.rail.ensurePolished()  # (the style sheet's font, not the default one)
        font = self.rail.font()
        font.setWeight(font.Weight.Bold)  # (#settingsNav words are 700)
        metrics = QFontMetrics(font)
        widest = max((metrics.horizontalAdvance(tt(p[1])) for p in self.PAGES if _is_page(p)), default=0)
        # the icon and the gap after it, the row's padding and edge, the side's margins, and a scroll bar's room
        bar = self.rail.verticalScrollBar().sizeHint().width()
        return widest + self._sw.NAV_ICON + 12 + 2 * 10 + 2 + 2 * 12 + bar + 10

    def swap_row_widget(self, row: QListWidgetItem, widget: QWidget | None) -> None:
        """Put a widget on a rail row (or take it off), and remove the old one for good: one left behind keeps
        drawing over the rail at its last place."""
        old = self.rail.itemWidget(row)
        if widget is None:
            self.rail.removeItemWidget(row)
        else:
            self.rail.setItemWidget(row, widget)
        if old is not None and old is not widget:
            old.hide()
            old.setParent(None)
            old.deleteLater()

    def _rule_widget(self) -> QWidget:
        """The line a group's name turns into in the icons-only rail."""
        return _Rule()

    def _set_compact(self, compact: bool) -> None:
        if compact == self._compact:
            return
        if self.KEEP_WORDS:
            self._set_narrow(compact)
            return
        self._compact = compact
        side = self._sw.SIDE_COMPACT if compact else max(self._sw.SIDE_WIDTH, self._widest_row())
        self._side.setFixedWidth(side)
        extra = side - self._sw.SIDE_WIDTH
        if extra > 0 and not getattr(self, "_widened", False):
            # the window grows by what the wider rail takes, so its pages keep the width they were made for
            self._widened = True
            screen = self.screen()
            most = screen.availableGeometry().width() - 40 if screen is not None else self.width() + extra
            if self.width() + extra <= most:
                self.resize(self.width() + extra, self.height())
        self._side_box.setContentsMargins(*((10, 12, 10, 14) if compact else (12, 12, 12, 14)))
        # icons only: the groups' names go, and (Petal, One Chat) a short line parts each group from the next
        for at, row in enumerate(self._headings):
            row.setHidden(compact and at == 0)
            if compact and at == 0:  # hidden: no line widget left drawing where the row used to be
                row.setData(Qt.ItemDataRole.UserRole + 1, row.text())
                row.setText("")
            elif compact:
                row.setData(Qt.ItemDataRole.UserRole + 1, row.text())
                row.setText("")
                row.setSizeHint(QSize(0, 27))
                self.swap_row_widget(row, self._rule_widget())
            else:
                self.swap_row_widget(row, None)
                row.setText(row.data(Qt.ItemDataRole.UserRole + 1) or row.text())
                row.setSizeHint(QSize(0, 24))
        self._say_page()
        for entry in (p for p in self.PAGES if _is_page(p)):
            row, name = self._row_of(entry[0]), tt(entry[1])
            row.setText("" if compact else name)
            row.setToolTip(name if compact else "")
            row.setData(Qt.ItemDataRole.AccessibleTextRole, name)
