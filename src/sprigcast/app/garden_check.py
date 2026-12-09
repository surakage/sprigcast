"""The Garden check pop-up: how SprigCast and your streams are doing, at a glance.

The header's Garden check pill opens it. The main window hands it a snapshot (a plain dict, see
`GardenSnapshot`) once a second while it's open; "Check again" asks for one at once.

    ┌ (sloth) Garden check                                   × ┐
    │         All good · Light as a leaf                       │
    │ [CPU] [Memory] [GPU] [Disk free]                         │
    │ [Frames dropped] [Render time] [Upload] [Recording]      │
    │ Stream health                                            │
    │ ● Twitch   Horizontal · 4015 kbps · 0 dropped      Good  │
    │ Things we checked                                        │
    │ (✓ Mic heard) (✓ Camera on) (! Disk has room) …          │
    │                          [Last streams] [Check again] [Done] │
    └──────────────────────────────────────────────────────────┘
"""

from __future__ import annotations

import html

from collections.abc import Callable
from dataclasses import dataclass, field

import shiboken6
from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from sprigcast.app import pop_look, theme
from sprigcast.core.lang import tr, tt

LEVEL_COLOURS = {"good": theme.ACCENT, "warning": theme.WARN, "bad": theme.BAD, "idle": theme.LABEL}
MOODS = {  # level -> (the line under the title, the sloth picture)
    "good": ("All good · Light as a leaf", "happy"),
    "warning": ("A few bumps · worth a look", "napping"),
    "bad": ("Something needs a look", "trouble"),
}


@dataclass
class GardenSnapshot:
    """Everything the pop-up shows. Numbers are None when they can't be read (they show as "–")."""

    cpu: float | None = None  # % of the whole PC, SprigCast only
    ram_mb: float | None = None  # with its helpers (page and capture programs)
    own_ram_mb: float | None = None  # the main program alone: what the log's "Task Manager" figure is
    gpu: float | None = None
    disk_gb: float | None = None  # free space where recordings go
    dropped: int = 0  # frames the streams dropped and the recording is short of, so far
    due: int = 0  # the frames they should have had, so far (0: nothing running)
    word: str = "Smooth"  # the status word (app/health_word.py): how things are going over the last seconds
    word_cause: str = ""
    disk_hours: float | None = None  # hours of recording the free space holds at the recording's settings
    render_ms: float | None = None
    upload_kbps: int | None = None  # while live: what every place is sent, added up
    recording: str = ""  # "1:55:04" while recording
    rows: list[tuple[str, str, str, str]] = field(default_factory=list)  # (name, detail, level, word)
    checks: list[tuple[str, bool | None, str]] = field(default_factory=list)  # (label, ok, tooltip); None: just quiet
    overload: str = ""  # "The encoder can't keep up with the stream." when it can't (output/encoder_load.py)

    def level(self) -> str:
        """How things are going now. Not "a frame was ever dropped": one dropped frame an hour ago kept this at
        "A few bumps" for the rest of the stream (user 2026-12-03: nothing told to streamers may mislead)."""
        levels = [r[2] for r in self.rows] + ["warning" for _label, ok, _tip in self.checks if ok is False]
        if self.overload or self.word == "Busy":
            levels.append("warning")
        if self.word == "Struggling":
            levels.append("bad")
        if "bad" in levels:
            return "bad"
        return "warning" if "warning" in levels else "good"

    def dropped_share(self) -> float:
        return self.dropped / self.due if self.due else 0.0


def share_text(share: float) -> str:
    """0.0004 -> "<0.1%", 0.023 -> "2.3%"."""
    return "0%" if share <= 0 else "<0.1%" if share < 0.001 else f"{share:.1%}"


RECORD_SOME, RECORD_LOSS = 0.01, 0.05  # a recording short of this share of its frames: Busy, Trouble


def recording_row(recording) -> tuple[str, str, str]:
    """(level, word, detail) for the recording's row: by the share of its frames the file is short of (dropped
    and left out), not "any frame dropped": 3 frames in an hour said Busy, and 264 left out said nothing."""
    short = int(getattr(recording, "dropped", 0) or 0) + int(getattr(recording, "eased", 0) or 0)
    try:
        share = float(recording.short_share())
    except Exception:  # noqa: BLE001 (an old session without it)
        share = 0.0
    detail = f"{short} dropped" + (f" ({share_text(share)})" if short else "")
    if share >= RECORD_LOSS:
        return "bad", "Trouble", detail
    if share >= RECORD_SOME:
        return "warning", "Busy", detail
    return "good", "Good", detail


LOW_DISK_GB = 10.0  # free space that is low when the recording's bitrate isn't known
LOW_DISK_HOURS = 2.0  # free space that holds less recording than this is low


def recording_hours(free_gb: float | None, kbps: float | None) -> float | None:
    """Hours of recording `free_gb` holds at `kbps` (video and sound), or None when either isn't known."""
    if free_gb is None or not kbps:
        return None
    return free_gb * 2**30 * 8 / 1000 / kbps / 3600  # free_gb is GiB (as Explorer counts)


def disk_low(free_gb: float | None, hours: float | None) -> bool:
    """Too little room to record: under LOW_DISK_HOURS at the recording's bitrate. 10 GB is 20 minutes at 70 Mbps
    and 9 hours at 2.5 Mbps, so a fixed 10 GB said "room" or "no room" whatever the recording needed."""
    if hours is not None:
        return hours < LOW_DISK_HOURS
    return free_gb is not None and free_gb < LOW_DISK_GB


def _tile(label: str, parent: QWidget | None = None) -> tuple[QFrame, QLabel]:
    """Styled by the page (ROW_STYLE): three style sheets of its own per tile were 24 for the eight.
    Made as children of where they end up, like everything on the page: a part made on its own and put in after
    gets the page's look handed to it on the spot, one wait for Python's lock each while live (22 of them were
    most of the 53-67 ms this pop-up stood still as it opened, PC 2026-11-19)."""
    tile = QFrame(parent)
    tile.setObjectName("gardenTile")
    box = QVBoxLayout(tile)
    box.setContentsMargins(14, 10, 14, 12)
    box.setSpacing(2)
    tile.setMinimumHeight(62)  # never squashed to a bar when the pop-up is short
    small = QLabel(tt(label), tile)
    small.setObjectName("tileName")
    big = QLabel("–", tile)
    big.setObjectName("tileValue")
    big.setProperty("tone", "bright")
    box.addWidget(small)
    box.addWidget(big)
    return tile, big


def _section(text: str, parent: QWidget | None = None) -> QLabel:
    label = QLabel(tt(text), parent)
    label.setObjectName("gardenSection")  # styled by the page (ROW_STYLE)
    return label


def _card(title: str, parent: QWidget) -> tuple[QFrame, QVBoxLayout]:
    """A titled section card, like Settings' sections: the title inside, the body under it."""
    card = QFrame(parent)
    card.setObjectName("gardenCard")  # styled by the page (ROW_STYLE)
    box = QVBoxLayout(card)
    box.setContentsMargins(16, 12, 16, 14)
    box.setSpacing(8)
    box.addWidget(_section(tr(title), card))
    return card, box


def _restyle(widget: QWidget, name: str, value: str) -> None:
    """A new value for a property the page's style picks colours by, shown straight away."""
    widget.setProperty(name, value)
    style = widget.style()
    style.unpolish(widget)
    style.polish(widget)


# (V1) Every check is the same quiet pill; the dot before its words says how it went.
CHIP_OK = CHIP_QUIET = CHIP_WARN = (
    f"color: {theme.TEXT}; background: {theme.RAISED}; border: 1px solid {theme.SECTION_EDGE};"
    " border-radius: 14px; padding: 0 12px; font-weight: 600;")
CHIP_DOTS = {"ok": theme.ACCENT, "warn": theme.WARN, "quiet": theme.LABEL}


class GardenCheckPage(QWidget):
    """The pop-up's page: a "now" view (tiles, stream health, checks) and the last streams' health."""

    # Whose numbers each tile shows, named on it: "CPU" next to "GPU" read as the same kind of number, but one was
    # SprigCast's and the other the whole graphics card's, games included.
    TILES = (("cpu", "SprigCast CPU"), ("ram", "SprigCast memory"), ("gpu", "GPU, all apps"), ("disk", "Disk free"),
             ("dropped", "Frames dropped"), ("render", "Render time"), ("upload", "Upload"), ("recording", "Recording"))

    def __init__(self, snapshot: Callable[[], GardenSnapshot], records: list, open_logs: Callable[[], None] | None = None,
                 parent: QWidget | None = None, make_lighter: Callable[[], str] | None = None, fill: bool = True,
                 copies: Callable[[], list[tuple[str, str, str]]] | None = None,
                 share: Callable[[str], None] | None = None):
        """fill False: the numbers, rows and checks are filled when "now" is first shown (opened on the last
        streams, filling them as well was 150 ms of the open on the PC while live, 2026-11-18)."""
        super().__init__(parent)
        from sprigcast.app.empty import ArtPicture

        self.snapshot = snapshot
        self.make_lighter = make_lighter  # the one tap: returns what it did, in words
        # Copies that can share one source: [(copy id, copy name, original name)], and Share for one of them.
        self.copies, self.share = copies, share
        self.setMinimumWidth(620)
        self.setStyleSheet(ROW_STYLE)  # the stream health rows' look, once for all of them
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(16)
        head = QHBoxLayout()
        head.setSpacing(14)
        self.sloth = ArtPicture("happy", 64, height=64, parent=self)
        self.sloth.hide()  # (V1 mockup: the title alone; the picture is kept for the level it shows elsewhere)
        words = QVBoxLayout()
        words.setSpacing(2)
        title = QLabel(tt("Garden check"), self)
        title.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; font-size: 22px; font-weight: 900; background: transparent;")
        self.mood = QLabel("", self)
        self.mood.setObjectName("gardenMood")
        self.mood.hide()  # (user 2026-12-08 "tighten that gap") empty, it still held a line under the title
        words.addStretch(1)
        words.addWidget(title)
        words.addWidget(self.mood)
        words.addStretch(1)
        head.addLayout(words, 1)

        # The same × as every other pop-up (transitions_panel.cross_button), made as the page's child (see _tile).
        self.close_button = theme.make_cross(QPushButton(self), 30, red=True)
        self.close_button.setToolTip(tr("Close"))
        self.close_button.setAccessibleName(tr("Close"))
        head.addWidget(self.close_button, 0, Qt.AlignmentFlag.AlignTop)
        root.addLayout(head)

        self.stack = QStackedWidget(self)
        root.addWidget(self.stack, 1)
        now = self._now = QWidget(self.stack)
        body = QVBoxLayout(now)
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(12)
        grid = QGridLayout()
        grid.setSpacing(10)
        self.values: dict[str, QLabel] = {}
        self._shown: dict[str, tuple[str, str]] = {}
        for i, (key, label) in enumerate(self.TILES):
            tile, value = _tile(label, now)
            grid.addWidget(tile, i // 4, i % 4)
            self.values[key] = value
        body.addLayout(grid)
        health, health_box = _card(tt("Stream health"), now)
        self._health_card = health  # the rows are made as its children
        self.rows = QVBoxLayout()
        self.rows.setSpacing(0)
        health_box.addLayout(self.rows)
        health_box.addWidget(self._overload_bar(health))
        body.addWidget(health)
        checked, checked_box = _card(tt("Things we checked"), now)
        self._checked = checked
        from sprigcast.app.live_panel import FlowLayout

        self.checks = FlowLayout(spacing=8)  # wraps like words: a second row never lands on the first
        checked_box.addLayout(self.checks)
        body.addWidget(checked)
        shared, self._copies_box = _card(tt("Copies that can share one page"), now)
        self._copies_card = shared
        shared.hide()
        body.addWidget(shared)
        body.addStretch(1)
        # (Dew's clip scan, 2026-12-03) 832 px tall, it ran past a 768 or 800 px screen with Done out of reach: the
        # view scrolls once the screen is shorter than it
        self._now_scroll = scroll = QScrollArea(self.stack)
        scroll.setObjectName("gardenNowScroll")
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setStyleSheet("#gardenNowScroll, #gardenNowScroll > QWidget > QWidget { background: transparent; }")
        now.setObjectName("gardenNow")
        scroll.setWidget(now)
        self.stack.addWidget(scroll)
        # The last few streams: made when first shown (made with the rest, it was 148 ms of the PC's 207 ms open
        # of the Garden check while live, 2026-11-18, for a view most opens never show).
        self._records, self._open_logs, self._health = records, open_logs, None

        buttons = QHBoxLayout()
        buttons.setSpacing(10)
        self.history = QPushButton(tt("Last streams"), self)
        self.history.setStyleSheet(pop_look.PLAIN_PILL)
        self.history.setCursor(Qt.CursorShape.PointingHandCursor)
        self.history.setToolTip(tr("Dropped frames, reconnects, peak memory and hitches from your last few streams"))
        self.history.clicked.connect(lambda: self.show_view("health" if self.stack.currentIndex() == 0 else "now"))
        buttons.addWidget(self.history)
        self.again = QPushButton(tt("Check again"), self)
        self.again.setStyleSheet(pop_look.PLAIN_PILL)
        self.again.setCursor(Qt.CursorShape.PointingHandCursor)
        self.again.clicked.connect(self.refresh)
        buttons.addWidget(self.again)
        buttons.addStretch(1)
        self.done = QPushButton(tt("Done"), self)
        self.done.setStyleSheet(pop_look.GO_PILL)
        self.done.setCursor(Qt.CursorShape.PointingHandCursor)
        buttons.addWidget(self.done)
        root.addLayout(buttons)
        self._filled = False
        if fill:
            self.refresh()

    @property
    def page(self):
        """The last streams' HealthPage, made the first time it's wanted."""
        if self._health is None:
            from sprigcast.app.health_page import HealthPage

            self._health = HealthPage(self._records, self._open_logs, fill_later=True)
            self._health.filled.connect(self._fit_health)
            self.stack.addWidget(self._health)
        return self._health

    def show_view(self, view: str, fill: bool = True) -> None:
        """"now" or "health" (the last streams). `fill`: False leaves an unfilled "now" for the caller to fill."""
        self.stack.setCurrentWidget(self.page if view == "health" else self.stack.widget(0))
        if view != "health" and not self._filled and fill:
            self.refresh()
        self.history.setText((tt("Back to now") if view == "health" else tt("Last streams")))
        if view == "health":
            self.mood.hide()  # how things go right now: not a past stream's line
            self._fit_health()

    def refresh(self, in_parts: bool = False) -> None:
        """`in_parts`: the tiles now, the rows a tick later and the chips a tick after that (the pop-up's first
        fill: every call into Qt waits for the old engine's frame while live, and all of it in one go was 94 ms of
        the window standing still, PC 2026-11-19)."""
        try:
            snap = self.snapshot()
        except Exception:  # a number that can't be read this second shows next second
            return
        self.show_snapshot(snap, in_parts=in_parts)
        self._filled = True

    def show_snapshot(self, s: GardenSnapshot, in_parts: bool = False) -> None:
        level = s.level()
        line, picture = MOODS[level]
        if getattr(self, "_level", None) != level:  # once a second: restyle only when the mood changes
            self._level = level
            self.mood.setText(tr(line))
            self.mood.setVisible(level != "good")  # (V1: all well says nothing; a bump or trouble still says so)
            _restyle(self.mood, "level", level)  # coloured by the page's style (ROW_STYLE)
            self.sloth.set_art(picture)

        shown = self._shown  # what each tile says and its tone, kept here: no asking Qt each second

        def put(key: str, text: str, tone: str = "bright") -> None:
            if shown.get(key) == (text, tone):
                return
            was = shown.get(key, ("–", "bright"))
            shown[key] = (text, tone)
            label = self.values[key]
            if was[0] != text:
                label.setText(tr(text))
            if was[1] != tone:  # re-polishes: only when the colour changes
                _restyle(label, "tone", tone)

        put("cpu", f"{s.cpu:.1f}%" if s.cpu is not None else "–")
        put("ram", f"{s.ram_mb:.0f} MB" if s.ram_mb is not None else "–")
        # (Dew's app sweep 12-08: 1330 MB here, 438 MB in the log) the tile counts the helpers too: said in its tip
        if s.ram_mb is not None and s.own_ram_mb is not None:
            tip = tr("SprigCast {own} MB, its helpers (web pages, captures) {helpers} MB",
                     own=format(s.own_ram_mb, ".0f"), helpers=format(max(0.0, s.ram_mb - s.own_ram_mb), ".0f"))
            if self.values["ram"].toolTip() != tip:
                self.values["ram"].setToolTip(tip)
        put("gpu", f"{s.gpu:.0f}%" if s.gpu is not None else "–")
        put("disk", f"{s.disk_gb:.0f} GB" if s.disk_gb is not None else "–",
            "warn" if disk_low(s.disk_gb, s.disk_hours) else "bright")
        share = s.dropped_share()
        put("dropped", f"{s.dropped} ({share_text(share)})" if s.dropped else "0",
            "warn" if share >= RECORD_SOME else "bright")
        put("render", f"{s.render_ms:.1f} ms" if s.render_ms is not None else "–")
        put("upload", f"{s.upload_kbps / 1000:.1f} Mbps" if s.upload_kbps else "Not live",
            "muted" if s.upload_kbps is None else "bright")
        put("recording", s.recording or "Off", "live" if s.recording else "muted")
        self._show_overload(s.overload)

        # Rows and chips are made again only when what they say changes, not every second.
        lists = (tuple(s.rows), tuple(s.checks))
        before = getattr(self, "_lists", None)
        if before == lists:
            return
        self._lists = lists
        if before is not None and before[1] == lists[1] and len(before[0]) == len(lists[0]) and lists[0]:
            # Live, each place's line says its kbps: the same rows with new words, changed in place. Made again
            # each second they were 110-160 ms a second on the PC while live (2026-11-18).
            for parts, old_row, new_row in zip(self._row_parts, before[0], lists[0]):
                self._update_row(parts, old_row, new_row)
            return
        self._row_parts: list[tuple[QLabel, QLabel, QLabel, QLabel]] = []
        if in_parts:
            QTimer.singleShot(0, self, lambda: (
                self._make_rows(s), QTimer.singleShot(0, self, lambda: self._make_chips(s))))
            return
        self._make_rows(s)
        self._make_chips(s)

    def _make_rows(self, s: GardenSnapshot) -> None:
        if (tuple(s.rows), tuple(s.checks)) != self._lists:
            return  # a later second's lists are in already
        self._row_parts = []
        while self.rows.count():
            widget = self.rows.takeAt(0).widget()
            if widget is not None:
                widget.setParent(None)
                widget.deleteLater()
        for i, (name, detail, row_level, word) in enumerate(s.rows):
            row = self._row(name, tr(detail), row_level, word, first=i == 0, parent=self._health_card)
            self._row_parts.append(row.parts)
            self.rows.addWidget(row)  # shown with the rest when the layout next runs: once, not once per row
        if not s.rows:
            none = QLabel(tr("No places to stream yet."), self._health_card)
            none.setStyleSheet(f"color: {theme.LABEL}; font-weight: 600; background: transparent; padding: 6px 0;")
            self.rows.addWidget(none)

    def _make_chips(self, s: GardenSnapshot) -> None:
        if (tuple(s.rows), tuple(s.checks)) != self._lists:
            return
        while self.checks.count():
            widget = self.checks.takeAt(0).widget()
            if widget is not None:
                widget.setParent(None)
                widget.deleteLater()
        for label, ok, tip in s.checks:
            state = "ok" if ok else "warn" if ok is False else "quiet"
            chip = QLabel(self._checked)
            chip.setTextFormat(Qt.TextFormat.RichText)
            chip.setText(f'<span style="color:{CHIP_DOTS[state]}">●</span>&nbsp;&nbsp;{html.escape(tr(label))}')
            chip.setAccessibleName(tr(label))
            chip.setObjectName("checkChip")  # styled by the page (ROW_STYLE), not a style sheet of its own
            chip.setProperty("state", state)
            chip.setToolTip(tr(tip))
            self.checks.addWidget(chip)
        self._make_copies()
        self._fit()

    def _make_copies(self) -> None:
        """The copies card: each copy with Share, made when the page fills and after each Share."""
        box = self._copies_box
        while box.count() > 1:  # the title stays
            item = box.takeAt(1)
            widget = item.widget()
            if widget is not None:
                widget.setParent(None)
                widget.deleteLater()
        try:
            copies = self.copies() if self.copies is not None and self.share is not None else []
        except Exception:  # noqa: BLE001 - the card just isn't shown
            copies = []
        self._copies_card.setVisible(bool(copies))
        for copy_id, name, original in copies:
            row = QWidget(self._copies_card)
            line = QHBoxLayout(row)
            line.setContentsMargins(0, 4, 0, 4)
            line.setSpacing(10)
            what = QLabel(name, row)
            what.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; font-weight: 700; background: transparent;")
            same = QLabel(tr("Same page as {original}", original=original), row)
            same.setStyleSheet(f"color: {theme.LABEL}; font-weight: 600; background: transparent;")
            button = QPushButton(tt("Share"), row)
            button.setStyleSheet(theme.SMALL_PILL_STYLE)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.setAccessibleName(tr("Share {name}", name=name))
            button.clicked.connect(lambda _=False, c=copy_id: self._share(c))
            line.addWidget(what)
            line.addWidget(same, 1)
            line.addWidget(button)
            box.addWidget(row)

    def _share(self, copy_id: str) -> None:
        if self.share is not None:
            self.share(copy_id)
        self._make_copies()
        self._fit()

    def _fit(self) -> None:
        """The pop-up grows to hold what was just filled in: it was sized while empty, and squashed the tiles,
        the rows and the second row of chips (PC 2026-11-22). Measured on the "now" view itself after a layout
        pass: the chips wrap, so their height hangs on the width, which Qt's size hints up the chain miss."""
        window = self.window()
        if window is self:
            return

        def grow() -> None:
            if not shiboken6.isValid(self) or self.stack.currentIndex() != 0:
                return
            now, view = self._now, self._now_scroll.viewport()
            need = now.layout().totalHeightForWidth(now.width()) if now.layout().hasHeightForWidth() else -1
            need = max(need, now.layout().totalMinimumSize().height())
            short = need - view.height()
            if short > 0:
                window.resize(window.width(), window.height() + short)
                now.layout().activate()
            # Then exactly to the last card: Qt's estimate for the wrapped chips can run a little tall.
            last = self._copies_card if self._copies_card.isVisibleTo(now) else self._checked
            slack = view.height() - last.geometry().bottom() - 1
            if slack > 0:
                window.resize(window.width(), window.height() - slack)
            from sprigcast.app.card import keep_on_screen, screen_room

            # Never past 92% of a short screen's free part, as every pop-up (fit_window): grown to the screen's
            # whole height it was placed under the menu bar and its bottom ran off a 1024 x 768 Mac (2026-12-04).
            room = screen_room(window)
            if room is not None and not room.isEmpty() and window.height() > round(room.height() * 0.92):
                window.setMinimumHeight(0)
                window.resize(window.width(), round(room.height() * 0.92))
            window.setMinimumHeight(window.height())  # dragged smaller later, nothing is squashed

            keep_on_screen(window)  # a short screen: no taller than it, the view scrolls

        width = max(window.width(), window.sizeHint().width())
        if window.width() < width:
            window.resize(width, window.height())
        QTimer.singleShot(0, self, grow)

    def _fit_health(self) -> None:
        """The pop-up grows to hold Last streams once its tiles and places are in: they are made a tick after the
        page shows, in a pop-up already sized, and were squashed to thin bars with the numbers cut in half (user
        2026-11-28). It never shrinks here: Back to now keeps its room."""
        window = self.window()
        if window is self:
            return

        def grow() -> None:
            page = self._health
            if not shiboken6.isValid(self) or page is None or self.stack.currentWidget() is not page:
                return
            layout = page.layout()
            layout.activate()
            need = layout.totalHeightForWidth(page.width()) if layout.hasHeightForWidth() else -1
            need = max(need, layout.totalMinimumSize().height())
            short = need - page.height()
            if short > 0:
                window.resize(window.width(), window.height() + short)
                from sprigcast.app.card import keep_on_screen

                keep_on_screen(window)

        QTimer.singleShot(0, self, grow)

    def _overload_bar(self, parent: QWidget | None = None) -> QFrame:
        """Shown while the encoder can't keep up: says so, with one tap to make encoding lighter."""
        bar = self.overload_bar = QFrame(parent)
        bar.setObjectName("overloadBar")
        bar.setStyleSheet(f"#overloadBar {{ background: {theme.RAISED}; border-radius: 14px; }}")
        line = QHBoxLayout(bar)
        line.setContentsMargins(14, 10, 10, 10)
        line.setSpacing(12)
        self.overload_text = QLabel("", bar)
        self.overload_text.setWordWrap(True)
        self.overload_text.setStyleSheet(f"color: {theme.WARN}; font-weight: 600; background: transparent;")
        line.addWidget(self.overload_text, 1)
        self.lighter = QPushButton(tt("Make it lighter"), bar)
        self.lighter.setStyleSheet(theme.PILL_STYLE)
        self.lighter.setCursor(Qt.CursorShape.PointingHandCursor)
        self.lighter.setToolTip(tr("A faster encoder preset, with no look-ahead or B-frames"))
        self.lighter.clicked.connect(self._lighter_clicked)
        line.addWidget(self.lighter)
        self._lightened = ""  # what the tap did: shown instead of the warning from then on
        bar.hide()
        return bar

    def _show_overload(self, text: str) -> None:
        if self._lightened:
            return
        if self.overload_text.text() != text:
            self.overload_text.setText(tr(text))
        self.lighter.setVisible(self.make_lighter is not None)
        self.overload_bar.setVisible(bool(text))

    def _lighter_clicked(self) -> None:
        if self.make_lighter is None:
            return
        self._lightened = self.make_lighter() or "Already as light as it goes."
        self.overload_text.setText(tr(self._lightened))
        self.overload_text.setStyleSheet(f"color: {theme.ACCENT}; font-weight: 600; background: transparent;")
        self.lighter.hide()
        self.overload_bar.show()

    @staticmethod
    def _row(name: str, detail: str, level: str, word: str, first: bool,
             parent: QWidget | None = None) -> QWidget:
        """One place's line. Styled by the page's ROW_STYLE (object names and a "level" property): five style
        sheets of its own per row made the first open 140 ms on the PC while live (2026-11-18)."""
        from sprigcast.app.live_stage import Elided

        level = level if level in LEVEL_COLOURS else "idle"
        row = QFrame(parent)  # a child of the page from the start (see _tile)
        row.setObjectName("healthRow")
        row.setProperty("ruled", not first)  # a line above every row but the first
        line = QHBoxLayout(row)
        line.setContentsMargins(2, 8, 2, 8)
        line.setSpacing(12)
        dot = QLabel("●", row)
        dot.setObjectName("healthDot")
        dot.setProperty("level", level)
        from sprigcast.app import platform_logos

        service = name.strip().lower()
        if platform_logos.has_logo(service):  # (V1) a place wears its official logo; its state is the word at the end
            dot.setText("")
            dot.setPixmap(platform_logos.mark(service, 18))
        title = Elided(name, row)
        title.setObjectName("healthTitle")
        # (V1) as wide as its words, so its canvas follows right after; a long name ends in "…"
        title.setFixedWidth(min(170, max(60, title.fontMetrics().horizontalAdvance(name) + 14)))
        # Fixed, not Elided's usual Ignored: a layout gives an Ignored label no room at all, which drew the
        # name over its detail.
        title.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Preferred)
        info = Elided(detail, row)  # one line: a long one (reconnects, auto-pilot) ends in "…", the whole of it on hover
        info.setObjectName("healthInfo")
        info.setMinimumWidth(0)
        state = QLabel(tr(word), row)
        state.setObjectName("healthState")
        state.setProperty("level", level)
        line.addWidget(dot)
        line.addWidget(title)
        line.addWidget(info, 1)
        line.addWidget(state)
        row.parts = (dot, title, info, state)
        return row

    @staticmethod
    def _update_row(parts: tuple[QLabel, QLabel, QLabel, QLabel], old: tuple, new: tuple) -> None:
        """A row's words and colour from `old` to `new` (name, detail, level, word), changing only what differs."""
        dot, title, info, state = parts
        if not all(shiboken6.isValid(w) for w in parts):
            return
        name, detail, level, word = new
        if name != old[0]:
            title.setText(name)
        if detail != old[1]:
            info.setText(tr(detail))
        if word != old[3]:
            state.setText(tr(word))
        if level != old[2]:
            level = level if level in LEVEL_COLOURS else "idle"
            _restyle(dot, "level", level)
            _restyle(state, "level", level)


# (V1: "Off" and "Not live" read as plainly as the numbers; nothing on a tile looks faded)
TONES = {"bright": theme.TEXT_BRIGHT, "warn": theme.WARN, "muted": theme.TEXT_BRIGHT, "live": theme.LIVE_TEXT}
ROW_STYLE = (
    f"#gardenTile {{ background: {theme.RAISED}; border: 1px solid {theme.SECTION_EDGE}; border-radius: 14px; }}"
    f"#tileName {{ color: {theme.LABEL}; font-size: 13px; font-weight: 700; background: transparent; }}"
    "#tileValue { font-size: 20px; font-weight: 800; background: transparent; }"
    + "".join(f'#tileValue[tone="{tone}"] {{ color: {colour}; }}' for tone, colour in TONES.items())
    + f"#gardenCard {{ background: {theme.SECTION}; border: 1px solid {theme.SECTION_EDGE}; border-radius: 16px; }}"
    + f"#gardenSection {{ color: {theme.TEXT_BRIGHT}; font-size: 15px; font-weight: 800; background: transparent; }}"
    "#gardenMood { font-weight: 600; background: transparent; }"
    + "".join(f'#gardenMood[level="{lv}"] {{ color: {colour}; }}' for lv, colour in LEVEL_COLOURS.items())
    +
    "#healthRow { background: transparent; border: none; }"
    f'#healthRow[ruled="true"] {{ border-top: 1px solid {theme.EDGE}; }}'
    "#healthDot { background: transparent; font-size: 10px; }"
    f"#healthTitle {{ color: {theme.TEXT_BRIGHT}; font-weight: 700; background: transparent; }}"
    f"#healthInfo {{ color: {theme.LABEL}; font-weight: 600; background: transparent; }}"
    "#healthState { font-weight: 800; background: transparent; }"
    + "".join(f'#healthDot[level="{lv}"], #healthState[level="{lv}"] {{ color: {colour}; }}'
              for lv, colour in LEVEL_COLOURS.items())
    + "#checkChip { min-height: 28px; max-height: 28px; }"
    + "".join(f'#checkChip[state="{state}"] {{ {style} }}'
              for state, style in (("ok", CHIP_OK), ("warn", CHIP_WARN), ("quiet", CHIP_QUIET)))
)


def garden_check_popup(snapshot: Callable[[], GardenSnapshot], records: list, parent: QWidget | None = None,
                       open_logs: Callable[[], None] | None = None, view: str = "now",
                       make_lighter: Callable[[], str] | None = None,
                       copies: Callable[[], list[tuple[str, str, str]]] | None = None,
                       share: Callable[[str], None] | None = None):
    """The pop-up, refreshed once a second while it's open. `view`: "now" or "health" (the last streams)."""
    from sprigcast.app.transitions_panel import PopUp

    pop = PopUp(tt("Garden check"), parent, bare=True)  # the page has its own title (with the sloth) and buttons
    # Filled a tick after it's put in the pop-up: its rows made in the same go as the pop-up were 75-101 ms of the
    # open on the PC while live (2026-11-18), and the pop-up's style reached every row as it was put in.
    # Made as the stack's child from the start: made on its own and put in after, Qt went through every tile and
    # label again to hand them the pop-up's look (62 ms in add_tab on the PC while live, 2026-11-19).
    pop.garden = GardenCheckPage(snapshot, records, open_logs, make_lighter=make_lighter, fill=False,
                                 parent=pop.stack, copies=copies, share=share)
    pop.add_tab("garden", tt("Garden check"), pop.garden)
    pop.show_tab("garden")
    pop.garden.done.clicked.connect(pop.accept)
    pop.garden.close_button.clicked.connect(pop.accept)
    pop.garden.show_view(view, fill=False)
    if view != "health":
        QTimer.singleShot(0, pop.garden, lambda: None if pop.garden._filled else pop.garden.refresh(in_parts=True))
    pop.timer = QTimer(pop)
    pop.timer.timeout.connect(lambda: pop.garden.refresh() if pop.garden.stack.currentIndex() == 0 else None)
    pop.timer.start(1000)
    # Gone when closed: a closed one used to stay, its timer rebuilding hidden rows every second for good.
    pop.finished.connect(lambda _result: (pop.timer.stop(), pop.deleteLater()))
    return pop
