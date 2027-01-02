"""Command palette: Ctrl+K, type a few letters, Enter. Every action, scene, setting and dock in one list.

`rank()` is a forgiving matcher: letters must appear in order, and matches at the start of words or
in a row score higher ("gl" finds "Go live", "set str" finds "Settings: Stream").
"""

from __future__ import annotations

import re

from collections.abc import Callable
from dataclasses import dataclass

from PySide6.QtCore import QRectF, QSettings, QSize, Qt
from PySide6.QtGui import QColor, QFont, QFontMetrics, QKeyEvent, QPainter
from PySide6.QtWidgets import (
    QDialog,
    QFrame,
    QGraphicsDropShadowEffect,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QStyle,
    QStyledItemDelegate,
    QVBoxLayout,
    QWidget,
)

from sprigcast.app import a11y
from sprigcast.app import icons, theme
from sprigcast.core.lang import tr, tt

RECENT_KEY = "palette/recent"
RECENT_MAX = 8
RECENT_ROLE = Qt.ItemDataRole.UserRole + 1
ROW_HEIGHT = 38
GROUP_WORDS = {"Scene": "Bloom", "Dock": "Panel"}  # what the chips say: SprigCast's words for them
# (0.7, petal/pc-07 s19) each row's tile: the pack's icon in its own colour (app/icon_pack.py)
GROUP_ICONS = {"Scene": "bloom", "Action": "star", "Settings": "gear", "Dock": "layers", "Panel": "layers", "Add": "add",
               "Sprig": "sprig", "Mode": "eye", "File": "folder", "Sound": "sound", "Canvas": "layers", "Edit": "edit"}
TITLE_ICONS = (("record", "record"), ("go live", "live"), ("end stream", "live"), ("replay", "replay"),
               ("clip", "clipplay"), ("search", "search"))  # a few commands get their own
# The groups, in sections (petal/pc-07 s19): what's left over is a command
SECTIONS = (("commands", "Commands"), ("blooms", "Blooms and Sprigs"), ("settings", "Settings"))
SECTION_OF = {"Scene": "blooms", "Sprig": "blooms", "Settings": "settings"}
HEADER_ROLE = Qt.ItemDataRole.UserRole + 2  # a section's heading row (not picked, not run)
MORE_ROLE = Qt.ItemDataRole.UserRole + 3  # "· N More": opens its section (small screens)
SECTION_ROLE = Qt.ItemDataRole.UserRole + 4
HEADER_HEIGHT = 28


@dataclass
class Command:
    title: str
    group: str  # "Scene", "Action", "Settings", "Dock", "Add", "Sprig", "Mode", "File"
    run: Callable[[], None]
    shortcut: str = ""
    checked: bool | None = None  # for on/off commands: shows a tick when on
    where: str = ""  # the right side's words, when the group's own aren't right ("Sprig · in Gaming")
    also: str = ""  # other words it is found by, never shown ("stats" for All the Numbers)

    @property
    def key(self) -> str:
        return f"{self.group}:{self.title}"


def score(text: str, query: str) -> float | None:
    """How well query matches text (higher is better), or None when it doesn't."""
    query = "".join(query.lower().split())
    if not query:
        return 0.0
    low = text.lower()
    # (Dew, overnight 01-02: "snap" found App Split and Light Settings, never Snapping) the letters matched where
    # they come first, so a real word further on lost to loose letters early on: the word itself, whole, wins
    words = [m.start() for m in re.finditer(r"\b\w", low)]
    whole = next((i for i in words if low.startswith(query, i)), None)
    if whole is not None:
        return 10.0 + 4.5 * len(query) - 0.02 * whole - 0.01 * len(text)
    total, pos, last = 0.0, 0, -2
    for ch in query:
        i = low.find(ch, pos)
        if i < 0:
            return None
        gain = 1.0
        if i == 0 or not low[i - 1].isalnum():
            gain += 2.0  # start of a word
        if i == last + 1:
            gain += 1.5  # right after the previous letter
        total += gain - 0.02 * (i - pos)  # small cost for skipping letters
        pos, last = i + 1, i
    return total - 0.01 * len(text)  # shorter titles win ties


def matched(text: str, query: str) -> list[int]:
    """Where query's letters fall in text, as score() finds them (for the indigo letters); [] when it doesn't."""
    query = "".join(query.lower().split())
    low, pos, out = text.lower(), 0, []
    whole = next((m.start() for m in re.finditer(r"\b\w", low) if low.startswith(query, m.start())), None) if query else None
    if whole is not None:  # (as score() finds it: the word itself)
        return list(range(whole, whole + len(query)))
    for ch in query:
        i = low.find(ch, pos)
        if i < 0:
            return []
        out.append(i)
        pos = i + 1
    return out


def section_of(group: str) -> str:
    """commands, blooms or settings, for a command's group (its English name or the words shown for it)."""
    for english, section in SECTION_OF.items():
        if group in (english, tr(english)):
            return section
    return "commands"


def where_words(command: "Command") -> str:
    """The right side's words: where the thing lives (Bloom, Sprig, Settings › Recording, Tools ...)."""
    section = section_of(command.group)
    if section == "settings":
        prefix = tr("Settings: {label}", label="")
        label = command.title[len(prefix):] if command.title.startswith(prefix) else command.title
        return f"{tt('Settings')} › {tt(label)}"
    if command.where:
        return command.where
    english = next((g for g in (*GROUP_WORDS, *GROUP_ICONS) if command.group in (g, tr(g))), command.group)
    return tt(GROUP_WORDS.get(english, english))


SECTION_TILES = {"settings": "orange", "blooms": None}  # Settings' gears in the header's orange; blooms their own


def icon_name(command: "Command") -> tuple[str, str]:
    """(the pack's icon, its tile's colour) for a row."""
    from sprigcast.app import icon_pack

    english = next((g for g in GROUP_ICONS if command.group in (g, tr(g))), "")
    name = GROUP_ICONS.get(english, "star")
    section = section_of(command.group)
    if section == "commands":
        low = command.title.lower()
        name = next((icon for words, icon in TITLE_ICONS if words in low), name)
    kind = SECTION_TILES.get(section) or icon_pack.KIND.get(name, "slate")
    return name, kind


def rank(commands: list[Command], query: str, recent: list[str] | None = None) -> list[Command]:
    """Matching commands, best first. With no query: recent ones first, then the rest in order."""
    recent = recent or []
    if not query.strip():
        order = {key: i for i, key in enumerate(recent)}
        groups: dict[str, int] = {}
        for c in commands:
            groups.setdefault(c.group, len(groups))
        # recent first, then each group in its place, A-Z inside it (Dew's sweep 38: blooms came in garden order)
        return sorted(commands, key=lambda c: (order.get(c.key, len(order)), groups[c.group], c.title.lower()))
    scored = []
    for i, c in enumerate(commands):
        s = score(f"{c.group} {c.title}", query)
        own = score(c.title, query)
        other = score(c.also, query) if c.also else None
        found = [v for v in (s, own, other) if v is not None]
        best = max(found) if found else None
        if best is not None:
            bonus = 0.5 if c.key in recent else 0.0
            scored.append((-(best + bonus), i, c))
    return [c for *_, c in sorted(scored)]


STYLE = f"""
QDialog#palette {{ background: transparent; }}
QFrame#paletteCard {{ background: {theme.PANE_FILL}; border: 1px solid {theme.PANE_LINE}; border-radius: 14px; }}
QLineEdit#paletteSearch {{ background: {theme.FIELD}; border: 2px solid {theme.FIELD_EDGE};
                          border-radius: 12px; padding: 9px 12px; font-size: 13pt; color: {theme.TEXT_BRIGHT}; }}
QLineEdit#paletteSearch:focus {{ border: 2px solid {theme.HEADER_HUES["search"]}; }}
QListWidget#paletteList {{ background: transparent; border: none; outline: none; padding: 0px; margin: 0px; }}
QListWidget#paletteList::item {{ margin: 0px; padding: 0px; border: none; }}
QLabel#paletteHint {{ color: {theme.MUTED}; font-weight: 600; }}
QFrame#paletteRule {{ background: {theme.PANE_LINE}; }}
{theme.SCROLL_BARS}
"""


SHADOW = 24  # the card's shadow blur
SHADOW_DROP = 8  # and how far it drops
WIDTHS = ((1800, 720), (1300, 640), (0, 560))  # (screen at least this wide, the card): big, normal, small
SMALL_ROWS = 3  # on a short screen a section shows this many, then "· N More"


def _width_for(screen_width: int) -> int:
    return next(w for least, w in WIDTHS if screen_width >= least)


class CommandPalette(QDialog):
    """A floating search box near the top of the window. Enter runs, Esc closes, arrows move, Tab goes to the
    next section. Typed: Commands / Blooms and Sprigs / Settings, the best section first. Empty: Recent, then all."""

    def __init__(self, commands: list[Command], parent: QWidget | None = None):
        super().__init__(parent, Qt.WindowType.FramelessWindowHint | Qt.WindowType.Popup
                         | Qt.WindowType.NoDropShadowWindowHint)
        self.setObjectName("palette")
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setStyleSheet(STYLE)
        self.commands = commands
        self.ran: Command | None = None
        self.recent = [str(k) for k in (QSettings().value(RECENT_KEY, []) or [])]
        self.opened: set[str] = set()  # sections opened past "· N More"
        outer = QVBoxLayout(self)
        # Room for the whole shadow (its blur on every side, plus its drop below). A shadow wider than the window
        # asked Windows to redraw past its edge, and it refused ("UpdateLayeredWindowIndirect failed ... dirty
        # -5", PC 2026-11-26, as the list changed size while typing).
        outer.setContentsMargins(SHADOW + 2, SHADOW + 2, SHADOW + 2, SHADOW + SHADOW_DROP + 2)
        card = QFrame()
        card.setObjectName("paletteCard")
        # (0.8 flat, Petal set 15) no drawn shadow, the 1 px edge alone; the rows run edge to edge with hairlines
        outer.addWidget(card)
        layout = QVBoxLayout(card)
        layout.setContentsMargins(1, 14, 1, 10)
        layout.setSpacing(10)
        self.search = QLineEdit()
        self.search.setObjectName("paletteSearch")
        self.search.setPlaceholderText(tt("Type a Command, Bloom or Setting…"))
        self.search.addAction(icons.icon("search", theme.MUTED, 16), QLineEdit.ActionPosition.LeadingPosition)
        a11y.name_field(self.search)  # (Dew, trial 3) its search and clear buttons named for screen readers
        self.search.textChanged.connect(self._filter)
        self.search.installEventFilter(self)
        search_line = QHBoxLayout()
        search_line.setContentsMargins(14, 0, 14, 0)
        search_line.addWidget(self.search)
        layout.addLayout(search_line)
        self.list = QListWidget()
        self.list.setObjectName("paletteList")
        self.list.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.list.setItemDelegate(_RowPainter(self.list))
        self.list.setMouseTracking(True)
        self.list.setFrameShape(QFrame.Shape.NoFrame)
        self.list.setContentsMargins(0, 0, 0, 0)
        self.list.itemActivated.connect(lambda item: self._run(item))
        self.list.itemClicked.connect(lambda item: self._run(item))
        layout.addWidget(self.list)
        rule = QFrame()
        rule.setObjectName("paletteRule")
        rule.setFixedHeight(1)
        layout.addWidget(rule)
        foot = QHBoxLayout()
        foot.setContentsMargins(18, 0, 18, 0)
        self.hint = QLabel(tt("↑↓ Move  ·  Enter Run  ·  Tab Next Group  ·  Esc Close"))
        self.hint.setObjectName("paletteHint")
        self.opens = QLabel(tt("Ctrl+K Opens This"))
        self.opens.setObjectName("paletteHint")
        foot.addWidget(self.hint)
        foot.addStretch(1)
        foot.addWidget(self.opens)
        layout.addLayout(foot)
        room = self._room()
        self.small = room is not None and room.height() < 860
        self.setFixedWidth(_width_for(room.width() if room is not None else 1920) + 2 * (SHADOW + 2))
        # (Lichen, 0.7-3 at 1085 wide) the two hints ran into each other: the long one drops a part, then the
        # Ctrl+K one goes, so they never touch
        room_w = self.width() - 2 * (SHADOW + 2) - 48
        def fits() -> bool:
            opens = 0 if self.opens.isHidden() else self.opens.sizeHint().width()
            return self.hint.sizeHint().width() + 24 + opens <= room_w
        if not fits():
            self.hint.setText(tt("↑↓ Move  ·  Enter Run  ·  Esc Close"))
        if not fits():
            self.opens.hide()
        self._filter("")

    def _room(self):
        from PySide6.QtGui import QGuiApplication

        parent = self.parentWidget()
        screen = (parent.window().screen() if parent is not None else None) or QGuiApplication.primaryScreen()
        return screen.availableGeometry() if screen is not None else None

    def open(self) -> None:
        """Placed on the window's screen before it shows: moving a shown pop-up to another screen remakes its
        window, which could lose it. Shown, not opened as a window-modal dialog: a pop-up needs no modality, and
        Windows spent the first click after a modal one closed on giving the main window back, so the 🔍 button
        missed every other click (PC 2026-11-26, build 45740776996)."""
        self.adjustSize()
        self.place()
        self.show()
        self.raise_()
        self.activateWindow()

    def showEvent(self, event) -> None:  # noqa: N802
        self.place()
        self.search.setFocus()
        super().showEvent(event)

    def place(self) -> None:
        """Near the top of the window, centered, and wholly on the screen the window is (mostly) on. Centered on a
        window that ran off a screen's edge, it opened partly on the next monitor (x -1260) and Windows refused to
        draw it ("UpdateLayeredWindowIndirect failed", PC 2026-11-25)."""
        from PySide6.QtGui import QGuiApplication

        parent = self.parentWidget()
        if parent is None:
            return
        window = parent.window()
        top = window.mapToGlobal(window.rect().topLeft())
        middle = window.mapToGlobal(window.rect().center())
        screen = QGuiApplication.screenAt(middle) or window.screen() or QGuiApplication.primaryScreen()
        if screen is None:
            return
        if self.screen() is not screen and not self.isVisible():
            self.setScreen(screen)
        room = screen.availableGeometry()
        width = min(self.width(), room.width())
        height = min(max(self.height(), self.sizeHint().height()), room.height())
        x = top.x() + (window.width() - width) // 2
        y = top.y() + 70
        x = min(max(x, room.left()), room.left() + room.width() - width)
        y = min(max(y, room.top()), room.top() + room.height() - height)
        self.move(x, y)

    def eventFilter(self, obj, event) -> bool:  # noqa: N802
        if obj is self.search and isinstance(event, QKeyEvent) and event.type() == QKeyEvent.Type.KeyPress:
            key = event.key()
            if key in (Qt.Key.Key_Down, Qt.Key.Key_Up, Qt.Key.Key_PageDown, Qt.Key.Key_PageUp):
                step = {Qt.Key.Key_Down: 1, Qt.Key.Key_Up: -1, Qt.Key.Key_PageDown: 8, Qt.Key.Key_PageUp: -8}[key]
                self._step(step)
                return True
            if key == Qt.Key.Key_Tab:
                self.next_group()
                return True
            if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
                self._run(self.list.currentItem())
                return True
            if key == Qt.Key.Key_Escape:
                self.reject()
                return True
        return super().eventFilter(obj, event)

    def _pickable(self, row: int) -> bool:
        item = self.list.item(row)
        return item is not None and bool(item.flags() & Qt.ItemFlag.ItemIsSelectable)

    def _step(self, step: int) -> None:
        """Up or down to the next row that can run (headings are skipped)."""
        rows = [i for i in range(self.list.count()) if self._pickable(i)]
        if not rows:
            return
        now = self.list.currentRow()
        at = rows.index(now) if now in rows else -1
        self.list.setCurrentRow(rows[max(0, min(len(rows) - 1, at + (step if at >= 0 else 1)))])

    def next_group(self) -> None:
        """Tab: the first row of the next section (round to the first). On "· N More", Tab opens that section."""
        item = self.list.currentItem()
        if item is not None and item.data(MORE_ROLE):
            self._run(item)
            return
        now = self.list.currentRow()
        heads = [i for i in range(self.list.count()) if self.list.item(i).data(HEADER_ROLE)]
        later = [h for h in heads if h > now] or heads[:1]
        if later:
            first = next((i for i in range(later[0], self.list.count()) if self._pickable(i)), None)
            if first is not None:
                self.list.setCurrentRow(first)

    def shown(self) -> list[Command]:
        """The commands listed, in order (headings and "· N More" left out); [None] for "Nothing matches"."""
        out = []
        for i in range(self.list.count()):
            item = self.list.item(i)
            if item.data(HEADER_ROLE) or item.data(MORE_ROLE):
                continue
            out.append(item.data(Qt.ItemDataRole.UserRole))
        return out

    def _heading(self, words: str) -> None:
        item = QListWidgetItem(tt(words))  # (0.8 flat) a Title Case heading between hairlines, not small capitals
        item.setData(HEADER_ROLE, True)
        item.setFlags(Qt.ItemFlag.NoItemFlags)
        item.setSizeHint(QSize(0, HEADER_HEIGHT))
        self.list.addItem(item)

    def _row(self, command: Command, query: str, recent: bool) -> None:
        item = QListWidgetItem(tr(command.title))
        item.setData(Qt.ItemDataRole.UserRole, command)
        item.setData(RECENT_ROLE, recent)
        item.setData(SECTION_ROLE, query)  # the typed words, for the indigo letters
        item.setSizeHint(QSize(0, ROW_HEIGHT))
        self.list.addItem(item)

    def _filter(self, text: str, keep_open: bool = False) -> None:
        self.list.clear()
        if not keep_open:
            self.opened = set()  # new words: every section starts short again
        matches = rank(self.commands, text, self.recent)[:60]
        groups: dict[str, list[Command]] = {}
        if not text.strip():
            recent = [c for c in matches if c.key in self.recent]
            if recent:
                groups["recent"] = recent
            matches = [c for c in matches if c.key not in self.recent]
        seen: set[tuple[str, str]] = set()
        for command in matches:  # best first, so each section's order (and the sections') follows the best
            twice = (section_of(command.group), command.title.lower())  # a menu's copy of a command listed already
            if twice in seen:
                continue
            seen.add(twice)
            groups.setdefault(section_of(command.group), []).append(command)
        if not text.strip():  # nothing typed: Recent, then the sections in their own order
            order = ["recent", *(key for key, _ in SECTIONS)]
            groups = {key: groups[key] for key in order if key in groups}
        words = dict(SECTIONS, recent="Recent")
        cap = SMALL_ROWS if self.small else (8 if text.strip() else 5)
        for section, found in groups.items():
            self._heading(words[section])
            limit = len(found) if section in self.opened or len(found) <= cap + 1 else cap
            for command in found[:limit]:
                self._row(command, text, section == "recent")
            if limit < len(found):
                more = QListWidgetItem(tt("{n} More ›", n=len(found) - limit))
                more.setData(MORE_ROLE, section)
                more.setSizeHint(QSize(0, HEADER_HEIGHT + 2))
                self.list.addItem(more)
        if not matches and not groups:
            item = QListWidgetItem(tr("Nothing matches"))
            item.setFlags(Qt.ItemFlag.NoItemFlags)
            item.setSizeHint(QSize(0, ROW_HEIGHT))
            self.list.addItem(item)
        first = next((i for i in range(self.list.count()) if self._pickable(i)), -1)
        self.list.setCurrentRow(first)
        room = self._room()
        most = min((room.height() - 260) if room is not None else 560, 11 * ROW_HEIGHT)  # never past the screen
        height = 0
        for i in range(self.list.count()):  # whole rows only: never half a row at the bottom
            row = self.list.item(i).sizeHint().height()
            if height + row > most:
                break
            height += row
        self.list.setFixedHeight(max(ROW_HEIGHT, height) + 6)
        card = self.list.parentWidget()
        card.layout().invalidate()  # it kept the taller list's height
        margins = self.layout().contentsMargins()
        self.setFixedHeight(card.sizeHint().height() + margins.top() + margins.bottom())  # as tall as what it lists: no gap above the footer

    def _run(self, item: QListWidgetItem | None) -> None:
        if item is not None and item.data(MORE_ROLE):  # "· N More": the whole section
            self.opened.add(item.data(MORE_ROLE))
            row = self.list.row(item)
            self._filter_keep(row)
            return
        command = item.data(Qt.ItemDataRole.UserRole) if item is not None else None
        if command is None:
            return
        self.ran = command
        self.recent = [command.key] + [k for k in self.recent if k != command.key][: RECENT_MAX - 1]
        QSettings().setValue(RECENT_KEY, self.recent)
        self.accept()
        command.run()

    def _filter_keep(self, row: int) -> None:
        """After "· N More": the list again with that section whole, the pick where the More row was."""
        self._filter(self.search.text(), keep_open=True)
        if self._pickable(row):
            self.list.setCurrentRow(row)


class _RowPainter(QStyledItemDelegate):
    """Draws a row: the tile, the title (typed letters in indigo, a tick when on), then key caps or where it
    lives on the right. Headings: small capitals. "· N More": quiet words."""

    def paint(self, painter: QPainter, option, index) -> None:
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = option.rect  # (0.8 flat) rows run edge to edge, the pick a flat band
        command = index.data(Qt.ItemDataRole.UserRole)
        font = QFont(option.font)
        if index.data(HEADER_ROLE) or index.data(MORE_ROLE):
            small = QFont(font)
            small.setWeight(QFont.Weight.ExtraBold)
            selected = bool(option.state & QStyle.StateFlag.State_Selected)
            if selected:
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(QColor(theme.pick_gray()))
                painter.drawRect(QRectF(rect))
            if index.data(HEADER_ROLE):
                small.setWeight(QFont.Weight.Bold)
                painter.setPen(QColor(theme.PANE_LINE))
                if index.row() > 0:
                    painter.drawLine(rect.left(), rect.top(), rect.right(), rect.top())
                painter.drawLine(rect.left(), rect.bottom(), rect.right(), rect.bottom())
            painter.setFont(small)
            painter.setPen(QColor(theme.ACCENT if index.data(MORE_ROLE) else theme.TEXT_BRIGHT))
            painter.drawText(rect.adjusted(18, 0, 0, 0), Qt.AlignmentFlag.AlignVCenter, index.data())
            painter.restore()
            return
        selected = bool(option.state & QStyle.StateFlag.State_Selected)
        hovered = bool(option.state & QStyle.StateFlag.State_MouseOver)
        if selected or hovered:
            painter.setPen(Qt.PenStyle.NoPen)
            # (Dew's sweep 38) the house's gray pick, not green: green is for go and add
            painter.setBrush(QColor(theme.pick_gray()) if selected else QColor(theme.RAISED))
            painter.drawRect(QRectF(rect))
        if command is None:
            painter.setPen(QColor(theme.MUTED))
            painter.drawText(rect.adjusted(14, 0, 0, 0), Qt.AlignmentFlag.AlignVCenter, index.data())
            painter.restore()
            return
        x = rect.left() + 18
        name, kind = icon_name(command)
        ratio = max(1.0, painter.device().devicePixelRatioF())
        tile = icons.tile_pixmap(name, kind, 26, ratio)
        painter.drawPixmap(QRectF(x, rect.center().y() - 13, 26, 26), tile, QRectF(tile.rect()))
        x += 38
        right = rect.right() - 18
        small = QFont(font)
        small.setPointSizeF(max(7.0, font.pointSizeF() * 0.85))
        small.setWeight(QFont.Weight.Bold)
        if True:  # (0.8 flat, as the menus) a shortcut is quiet words ("Ctrl+Shift+D"), no key caps
            words = command.shortcut or where_words(command)
            painter.setFont(small)
            painter.setPen(QColor(theme.MUTED))
            width = QFontMetrics(small).horizontalAdvance(words)
            painter.drawText(QRectF(right - width, rect.top(), width, rect.height()), Qt.AlignmentFlag.AlignVCenter,
                             words)
            right -= width + 8
        if command.checked:  # the picked ✓ on the right, as in every V1 menu
            painter.setFont(small)
            painter.setPen(QColor(theme.TEXT_BRIGHT))
            width = QFontMetrics(small).horizontalAdvance("✓")
            painter.drawText(QRectF(right - width, rect.top(), width, rect.height()), Qt.AlignmentFlag.AlignVCenter,
                             "✓")
            right -= width + 10
        title_font = QFont(font)
        title_font.setPointSizeF(font.pointSizeF() * 1.05)
        title_font.setWeight(QFont.Weight.Bold)
        painter.setFont(title_font)
        title = tt(command.title)  # Title Case, as every menu and button (same letters, so the matches line up)
        tick = ""
        room = right - 12 - x
        metrics = QFontMetrics(title_font)
        shown = metrics.elidedText(tick + title, Qt.TextElideMode.ElideRight, room)
        hits = {i + len(tick) for i in matched(title, str(index.data(SECTION_ROLE) or ""))}
        # (Petal set 15) the typed letters in the house green
        ink, lit = QColor(theme.SELECT_TEXT if selected else theme.TEXT_BRIGHT), QColor(theme.ACCENT)
        at = float(x)
        for i, ch in enumerate(shown):
            painter.setPen(lit if i in hits and not (ch == "…" and i == len(shown) - 1) else ink)
            painter.drawText(QRectF(at, rect.top(), room, rect.height()), Qt.AlignmentFlag.AlignVCenter, ch)
            at += metrics.horizontalAdvance(ch)
        painter.restore()

    @staticmethod
    def _cap(painter, font, text, right, rect) -> int:
        """One key as a key cap: its edge, its word."""
        metrics = QFontMetrics(font)
        width = max(metrics.horizontalAdvance(text) + 14, metrics.height() + 6)
        height = metrics.height() + 6
        box = QRectF(right - width, rect.center().y() - height / 2 + 0.5, width, height)
        painter.setPen(QColor(theme.EDGE_STRONG))
        painter.setBrush(QColor(theme.RAISED))
        painter.drawRoundedRect(box, 6, 6)
        painter.setFont(font)
        painter.setPen(QColor(theme.TEXT_BRIGHT))
        painter.drawText(box, Qt.AlignmentFlag.AlignCenter, text)
        return int(box.left())
