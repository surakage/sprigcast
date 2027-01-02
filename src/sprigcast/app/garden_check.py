"""The Garden check pop-up: how SprigCast and your streams are doing, at a glance.

The header's Garden check pill opens it. The main window hands it a snapshot (a plain dict, see
`GardenSnapshot`) once a second while it's open; "Check again" asks for one at once.

    ┌ [♥] Garden Check                                      × ┐
    │ (sloth) 2 Things to Fix · Everything Else Is Good        │
    │ Needs a Look                                             │
    │ [▣] Disk Almost Full · 4 GB Left      [Pick Another Drive]│
    │ Stream Health                                            │
    │ ● Twitch   Horizontal · 4015 kbps · 0 dropped      Good  │
    │ All Good                                                 │
    │ ✓ Mic Heard │ ✓ Camera On │ ✓ Disk Has Room │ …          │
    │ Numbers  CPU 8% · Memory 410 MB · 0 Dropped            ⌄ │
    │ [Last Streams] [Check Again]                      [Done] │
    └──────────────────────────────────────────────────────────┘

(0.8 flat, Petal pc-08 set 14) Stream Doctor's findings and their one-click fixes are the "Needs a Look" rows, so the
one window answers both "how is it going" and "what should I fix"; the eight numbers fold away under "Numbers".
"""

from __future__ import annotations

import html

from collections.abc import Callable
from dataclasses import dataclass, field

import shiboken6
from PySide6.QtCore import QSettings, QSize, Qt, QTimer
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

from sprigcast.app import health_cause, pop_look, theme
from sprigcast.app.menu_look import line_mark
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
    """One number's cell under "Numbers": flat, split from its neighbours by the page's lines.
    Styled by the page (ROW_STYLE): three style sheets of its own per tile were 24 for the eight.
    Made as children of where they end up, like everything on the page: a part made on its own and put in after
    gets the page's look handed to it on the spot, one wait for Python's lock each while live (22 of them were
    most of the 53-67 ms this pop-up stood still as it opened, PC 2026-11-19)."""
    tile = QFrame(parent)
    tile.setObjectName("gardenTile")
    box = QVBoxLayout(tile)
    box.setContentsMargins(20, 8, 12, 10)
    box.setSpacing(1)
    tile.setMinimumHeight(56)  # never squashed to a bar when the pop-up is short
    small = QLabel(tt(label), tile)
    small.setObjectName("tileName")
    big = QLabel("–", tile)
    big.setObjectName("tileValue")
    big.setProperty("tone", "bright")
    box.addWidget(small)
    box.addWidget(big)
    return tile, big


def _section(text: str, parent: QWidget | None = None) -> QLabel:
    """A group's tinted title bar, edge to edge between two hairlines."""
    label = QLabel(tt(text), parent)
    label.setObjectName("gardenSection")  # styled by the page (ROW_STYLE)
    label.setIndent(0)  # (Petal 417) a label with an edge indents its words 4 px by itself: one left edge
    return label


def _card(title: str, parent: QWidget) -> tuple[QFrame, QVBoxLayout]:
    """A flat group: its title bar over its rows, which bring their own side room so their lines reach the edges."""
    card = QFrame(parent)
    card.setObjectName("gardenCard")  # styled by the page (ROW_STYLE)
    outer = QVBoxLayout(card)
    outer.setContentsMargins(0, 0, 0, 0)
    outer.setSpacing(0)
    card.bar = _section(tr(title), card)
    outer.addWidget(card.bar)
    box = QVBoxLayout()
    box.setContentsMargins(0, 0, 0, 0)
    box.setSpacing(0)
    outer.addLayout(box)
    return card, box


def _restyle(widget: QWidget, name: str, value: str) -> None:
    """A new value for a property the page's style picks colours by, shown straight away."""
    widget.setProperty(name, value)
    style = widget.style()
    style.unpolish(widget)
    style.polish(widget)


# Every check is one flat cell; the mark before its words says how it went.
CHECK_MARKS = {"ok": ("✓", theme.ACCENT), "warn": ("!", theme.WARN), "quiet": ("•", theme.LABEL)}
CHECK_COLUMNS = 4
NAME_COLUMN = 132  # Stream Health: the places' names ("Instagram Live" and the like fit)
# The Stream Doctor area each check belongs to: its tile when the check fails.
CHECK_AREAS = {"Mic heard": "Audio", "Mic quiet": "Audio", "Mic muted": "Audio", "Desktop sound": "Audio", "Disk has room": "Disk", "Upload has room": "Upload",
               "Encoder has room": "Encoder", "GPU encoder": "Encoder", "CPU encoding": "Encoder", "Camera on": "Sources"}
# Failed checks the doctor says in full itself (the same reading: app/ready.py for mics, the free space for the
# disk): its row stands for both. The others stay their own row, as the doctor's row may be about something else.
SAME_AS_DOCTOR = ("Mic heard", "Disk has room")
# The tile a "Needs a Look" row wears, by the doctor's area: (the pack's icon, its colour).
AREA_TILES = {"Keys": ("lock", "amber"), "Upload": ("out", "blue"), "Encoder": ("gear", "slate"),
              "GPU": ("monitor", "violet"), "Audio": ("mic", "green"), "Sources": ("vcam", "teal"),
              "Disk": ("folder", "amber"), "PC": ("monitor", "slate"), "Places": ("dest", "blue")}
NUMBERS_OPEN = "garden_check/numbers_open"  # QSettings: "Numbers" left unfolded
FIX_BUTTON = (theme.button_style(14, "0px 14px") + theme.APPLY_COLORS
              + "QPushButton { min-height: 26px; max-height: 26px; font-weight: 800; }")


class GardenCheckPage(QWidget):
    """The pop-up's page: a "now" view (tiles, stream health, checks) and the last streams' health."""

    # Whose numbers each tile shows, named on it: "CPU" next to "GPU" read as the same kind of number, but one was
    # SprigCast's and the other the whole graphics card's, games included.
    TILES = (("cpu", "SprigCast CPU"), ("ram", "SprigCast Memory"), ("gpu", "GPU, all apps"), ("disk", "Disk free"),
             ("dropped", "Frames dropped"), ("render", "Render time"), ("upload", "Upload"), ("recording", "Recording"))

    def __init__(self, snapshot: Callable[[], GardenSnapshot], records: list, open_logs: Callable[[], None] | None = None,
                 parent: QWidget | None = None, make_lighter: Callable[[], str] | None = None, fill: bool = True,
                 copies: Callable[[], list[tuple[str, str, str]]] | None = None,
                 share: Callable[[str], None] | None = None, gather: Callable[[], object] | None = None):
        """fill False: the numbers, rows and checks are filled when "now" is first shown (opened on the last
        streams, filling them as well was 150 ms of the open on the PC while live, 2026-11-18).
        gather: what Stream Doctor looks at (a doctor.Checkup), read when the page opens and on Check Again."""
        super().__init__(parent)
        from sprigcast.app.empty import ArtPicture

        self.snapshot = snapshot
        self.make_lighter = make_lighter  # the one tap: returns what it did, in words
        # Copies that can share one source: [(copy id, copy name, original name)], and Share for one of them.
        self.copies, self.share = copies, share
        self.gather = gather
        self._findings: list = []  # Stream Doctor's, from the last look
        self._busy = None  # who else has the CPU: looked up off this thread, then the doctor looks once more
        self._busy_waiting = False
        self._looked = gather is None  # Stream Doctor's first look is in: every row is there
        self._needs_key = None
        self._head_key = None
        self._checks_now: list[tuple[str, bool | None, str]] = []
        self.setMinimumWidth(720)  # four checks to a row, each with room for its words
        self.setStyleSheet(ROW_STYLE)  # every row's and cell's look, once for all of them
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        bar = QFrame(self)
        bar.setObjectName("gardenHead")
        head = QHBoxLayout(bar)
        head.setContentsMargins(20, 12, 14, 12)
        head.setSpacing(12)
        mark = QLabel(bar)
        from sprigcast.app.rail_window import title_icon

        mark.setPixmap(title_icon("health"))  # (Petal, build 16) a plain line icon, as every window's title
        mark.setFixedSize(30, 30)
        head.addWidget(mark)
        title = QLabel(tt("Garden check"), bar)
        title.setObjectName("gardenTitle")
        head.addWidget(title, 1)  # (Petal 417) no red × here: Done in the foot closes it, as every flat pop-up
        root.addWidget(bar)

        self.stack = QStackedWidget(self)
        root.addWidget(self.stack, 1)
        now = self._now = QWidget(self.stack)
        body = QVBoxLayout(now)
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(0)
        # How it's going, in a few words, on the well shade: the sloth, the count and what the rest is like.
        summary = QFrame(now)
        summary.setObjectName("gardenSummary")
        top = QHBoxLayout(summary)
        top.setContentsMargins(20, 10, 20, 10)
        top.setSpacing(14)
        self.sloth = ArtPicture("happy", 44, height=44, parent=summary)
        top.addWidget(self.sloth)
        words = QVBoxLayout()
        words.setSpacing(1)
        self.headline = QLabel("", summary)
        self.headline.setObjectName("gardenHeadline")
        self.mood = QLabel("", summary)
        self.mood.setObjectName("gardenMood")
        self.mood.setWordWrap(True)  # a busy PC's cause is a whole sentence, and made the page wider than the pop-up
        words.addWidget(self.headline)
        words.addWidget(self.mood)
        top.addLayout(words, 1)
        body.addWidget(summary)
        # Stream Doctor's problems, each with its one-click fix when it has one, and the checks that failed.
        self._needs, self._needs_box = _card("Needs a Look", now)
        self._needs.hide()
        body.addWidget(self._needs)
        health, health_box = _card(tt("Stream health"), now)
        self._health_card = health  # the rows are made as its children
        self.rows = QVBoxLayout()
        self.rows.setSpacing(0)
        health_box.addLayout(self.rows)
        health_box.addWidget(self._overload_bar(health))
        body.addWidget(health)
        checked, checked_box = _card("All Good", now)
        self._checked = checked
        self.checks = QGridLayout()  # four to a row, split by lines
        self.checks.setContentsMargins(0, 0, 0, 0)
        self.checks.setSpacing(0)
        checked_box.addLayout(self.checks)
        body.addWidget(checked)
        self._tips, self._tips_box = _card("Good to Know", now)
        self._tips.hide()
        body.addWidget(self._tips)
        shared, self._copies_box = _card(tt("Copies that can share one page"), now)
        self._copies_card = shared
        shared.hide()
        body.addWidget(shared)
        # The eight numbers fold away: the row says the three that matter, a click shows them all.
        self.fold = QPushButton(now)
        self.fold.setObjectName("gardenFold")
        self.fold.setCheckable(True)
        self.fold.setCursor(Qt.CursorShape.PointingHandCursor)
        self.fold.setAccessibleName(tr("Numbers"))
        self.fold.setToolTip(tr("Show or hide all the numbers"))
        self.fold.setFixedHeight(40)
        line = QHBoxLayout(self.fold)
        line.setContentsMargins(20, 0, 16, 0)
        line.setSpacing(12)
        name = QLabel(tt("Numbers"), self.fold)
        name.setObjectName("foldName")
        self.numbers = QLabel("", self.fold)
        self.numbers.setObjectName("foldNumbers")
        self._chevron = QLabel(self.fold)
        self._chevron.setFixedSize(16, 16)
        for part in (name, self.numbers, self._chevron):
            part.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        line.addWidget(name)
        line.addWidget(self.numbers, 1)
        line.addWidget(self._chevron)
        body.addWidget(self.fold)
        self._tiles = QFrame(now)
        self._tiles.setObjectName("gardenTiles")
        grid = QGridLayout(self._tiles)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setSpacing(0)
        self.values: dict[str, QLabel] = {}
        self._shown: dict[str, tuple[str, str]] = {}
        for i, (key, label) in enumerate(self.TILES):
            tile, value = _tile(label, self._tiles)
            tile.setProperty("last", i % 4 == 3)  # no line at the pop-up's own edge
            tile.setProperty("ruled", i >= 4)
            tile.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)  # four equal columns
            grid.setColumnStretch(i % 4, 1)
            grid.addWidget(tile, i // 4, i % 4)
            self.values[key] = value
        body.addWidget(self._tiles)
        self.fold.setChecked(QSettings().value(NUMBERS_OPEN, False, type=bool))
        self._show_fold()
        self.fold.clicked.connect(self._fold_clicked)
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

        foot = QFrame(self)
        foot.setObjectName("gardenFoot")
        buttons = QHBoxLayout(foot)
        buttons.setContentsMargins(20, 12, 20, 12)
        buttons.setSpacing(10)
        self.history = QPushButton(tt("Last streams"), foot)
        self.history.setStyleSheet(pop_look.PLAIN_PILL)
        self.history.setCursor(Qt.CursorShape.PointingHandCursor)
        self.history.setToolTip(tr("Dropped frames, reconnects, peak memory and hitches from your last few streams"))
        self.history.clicked.connect(lambda: self.show_view("health" if self.stack.currentIndex() == 0 else "now"))
        buttons.addWidget(self.history)
        self.again = QPushButton(tt("Check again"), foot)
        self.again.setStyleSheet(pop_look.PLAIN_PILL)
        self.again.setCursor(Qt.CursorShape.PointingHandCursor)
        self.again.clicked.connect(self._check_again)
        buttons.addWidget(self.again)
        buttons.addStretch(1)
        self.done = QPushButton(tt("Done"), foot)
        self.done.setStyleSheet(pop_look.CLOSE_PILL)  # (Petal set 14) slate: it closes, nothing is saved
        self.done.setCursor(Qt.CursorShape.PointingHandCursor)
        buttons.addWidget(self.done)
        root.addWidget(foot)
        self._filled = False
        if fill:
            self.refresh()

    def _show_fold(self) -> None:
        from sprigcast.app import icons

        opened = self.fold.isChecked()
        self._tiles.setVisible(opened)
        self._chevron.setPixmap(icons.pixmap("chevron-up" if opened else "chevron-down", theme.LABEL, 16))

    def _fold_clicked(self) -> None:
        QSettings().setValue(NUMBERS_OPEN, self.fold.isChecked())
        self._show_fold()
        self._fit()

    def _check_again(self) -> None:
        self.refresh()
        self.look_over()

    def look_over(self) -> None:
        """Stream Doctor's look, now: once straight away, and once more when the worker knows who else has the CPU
        (two looks a second apart, off this thread)."""
        if self.gather is None:
            return
        from sprigcast.app import busy_pc
        from sprigcast.core import workers

        self._busy = workers.run(lambda: busy_pc.heavy_apps(limit=5, with_use=True), name="garden-busy")
        self._busy_waiting = True
        self._examine()

    def _examine(self) -> None:
        from sprigcast.app import doctor

        try:
            checkup = self.gather()
            busy = self._busy
            if checkup.busy_apps is None and busy is not None and busy.done() and busy.exception() is None:
                checkup.busy_apps = busy.result()
            self._findings = doctor.examine(checkup)
        except Exception:  # noqa: BLE001 (a look that can't be taken now is taken on Check Again)
            self._first_look_done()
            return
        self._make_needs()
        self._first_look_done()

    def _first_look_done(self) -> None:
        if not self._looked:
            self._looked = True
            self._fit()

    def _trouble(self) -> tuple[list, list, list[tuple[str, str]]]:
        """(the doctor's problems, its tips, the failed checks no problem of the doctor's already covers)."""
        problems = [f for f in self._findings if f.level in ("bad", "warning")]
        tips = [f for f in self._findings if f.level == "info"]
        areas = {f.area for f in problems}
        failed = [(label, tip) for label, ok, tip in self._checks_now
                  if ok is False and not (label in SAME_AS_DOCTOR and CHECK_AREAS[label] in areas)]
        return problems, tips, failed

    def _make_needs(self) -> None:
        """The "Needs a Look" and "Good to Know" rows, made again only when what they say changes."""
        problems, tips, failed = self._trouble()
        key = (tuple((f.level, f.area, f.text) for f in problems + tips), tuple(failed))
        if key == self._needs_key:
            return
        self._needs_key = key
        if getattr(self, "_chips_from", None) is not None:  # (what the doctor found decides some of All Good too)
            self._make_chips(self._chips_from)
        for box in (self._needs_box, self._tips_box):
            while box.count():
                widget = box.takeAt(0).widget()
                if widget is not None:
                    widget.hide()
                    widget.deleteLater()
        for f in problems:
            self._needs_box.addWidget(self._need_row(self._needs, f.area, f.level, tr(f.title), tr(f.fix), f.act,
                                                     first=self._needs_box.count() == 0))
        for label, tip in failed:
            head, _, tail = tr(tip or label).partition(": ")
            self._needs_box.addWidget(self._need_row(self._needs, CHECK_AREAS.get(label, ""), "warning", head, tail[:1].upper() + tail[1:],
                                                     None, first=self._needs_box.count() == 0))
        for f in tips:
            self._tips_box.addWidget(self._need_row(self._tips, f.area, "info", tr(f.title), tr(f.fix), f.act,
                                                    first=self._tips_box.count() == 0))
        self._needs.setVisible(bool(problems or failed))
        self._tips.setVisible(bool(tips))
        self._show_headline()
        self._fit()

    @staticmethod
    def _need_row(parent: QWidget, area: str, level: str, title: str, fix: str, act, first: bool) -> QFrame:
        """One thing to look at: its area's tile, what's wrong over what to do, and its one-click fix if it has one."""
        from sprigcast.core.lang import machine_words

        row = QFrame(parent)
        row.setObjectName("needRow")
        row.setProperty("ruled", not first)
        line = QHBoxLayout(row)
        line.setContentsMargins(20, 8, 20, 8)
        line.setSpacing(12)
        mark = QLabel(row)
        line_mark(mark, AREA_TILES.get(area, ("health", "amber"))[0], 22)  # (user 12-26) plain line icons
        mark.setFixedSize(30, 30)
        if area:
            mark.setToolTip(machine_words(tr(area)) if area == "PC" else tr(area))
        line.addWidget(mark, 0, Qt.AlignmentFlag.AlignTop)
        words = QVBoxLayout()
        words.setSpacing(1)
        name = QLabel(title, row)
        name.setObjectName("needTitle")
        name.setProperty("level", level)
        name.setWordWrap(True)
        name.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        words.addWidget(name)
        if fix:
            what = QLabel(fix, row)
            what.setObjectName("needFix")
            what.setWordWrap(True)
            what.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            words.addWidget(what)
        line.addLayout(words, 1)
        if act is not None:
            button_words, run = act
            button = QPushButton(tt(button_words), row)
            button.setStyleSheet(FIX_BUTTON)
            button.setFixedHeight(28)
            button.setCursor(Qt.CursorShape.PointingHandCursor)

            def fixed() -> None:
                run()
                button.setText(tr("Done"))
                button.setEnabled(False)

            button.clicked.connect(fixed)
            line.addWidget(button)
        return row

    def _show_headline(self, s: GardenSnapshot | None = None) -> None:
        """"2 Things to Fix" over "Everything Else Is Good": counted from the rows under "Needs a Look", so the
        words and the list never disagree."""
        if s is None:
            s = getattr(self, "_last", None)
            if s is None:
                return
        self._last = s
        problems, _tips, failed = self._trouble()
        fix = sum(1 for f in problems if f.level == "bad")
        check = len(problems) - fix + len(failed) + (1 if s.overload and not self._lightened else 0)
        # The rest: the places' own rows and the status word (a failed check or the encoder is counted above).
        rest = [r[2] for r in s.rows] + (["bad"] if s.word == "Struggling" else ["warning"] if s.word == "Busy" else [])
        rest_level = "bad" if "bad" in rest else "warning" if "warning" in rest else "good"
        level = "bad" if fix or rest_level == "bad" else "warning" if check or rest_level == "warning" else "good"
        key = (fix, check, rest_level, s.word_cause)
        if key == self._head_key:
            return
        self._head_key = key
        if fix or check:
            many = tr("{n} Things to Fix", n=fix) if fix > 1 else tr("1 Thing to Fix") if fix else ""
            more = tr("{n} Things to Check", n=check) if check > 1 else tr("1 Thing to Check") if check else ""
            head = many + (tr(", {n} to Check", n=check) if fix and check else more if not fix else "")
            sub = tr("Everything Else Is Good") if rest_level == "good" else health_cause.said(s.word_cause) or tr(MOODS[rest_level][0])
        else:
            head = tr({"good": "All Good", "warning": "A Few Bumps", "bad": "Something Needs a Look"}[rest_level])
            sub = tr("Light as a Leaf") if rest_level == "good" else health_cause.said(s.word_cause) or tr("Worth a Look")
        self.headline.setText(head)
        self.mood.setText(sub)
        self.mood.setVisible(bool(sub))
        _restyle(self.headline, "level", level)
        self.sloth.set_art(MOODS[level][1])

    @property
    def page(self):
        """The last streams' HealthPage, made the first time it's wanted."""
        if self._health is None:
            from sprigcast.app.health_page import HealthPage

            self._health = HealthPage(self._records, self._open_logs, fill_later=True)
            self._health.filled.connect(self._fit_health)
            # (as "now") on a screen shorter than the page it scrolls: capped to the screen, the pop-up had squashed
            # the tiles below their height
            self._health_scroll = scroll = QScrollArea(self.stack)
            scroll.setObjectName("gardenHealthScroll")
            scroll.setWidgetResizable(True)
            scroll.setFrameShape(QFrame.Shape.NoFrame)
            scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
            scroll.setStyleSheet("#gardenHealthScroll, #gardenHealthScroll > QWidget > QWidget"
                                 " { background: transparent; }")
            scroll.setWidget(self._health)
            self.stack.addWidget(scroll)
        return self._health

    def show_view(self, view: str, fill: bool = True) -> None:
        """"now" or "health" (the last streams). `fill`: False leaves an unfilled "now" for the caller to fill."""
        if view == "health":
            self.page  # (made the first time)
        self.stack.setCurrentWidget(self._health_scroll if view == "health" else self.stack.widget(0))
        if view != "health" and not self._filled and fill:
            self.refresh()
        self.history.setText((tt("Back to now") if view == "health" else tt("Last streams")))
        if view == "health":
            self._fit_health()

    def refresh(self, in_parts: bool = False) -> None:
        """`in_parts`: the tiles now, the rows a tick later and the chips a tick after that (the pop-up's first
        fill: every call into Qt waits for the old engine's frame while live, and all of it in one go was 94 ms of
        the window standing still, PC 2026-11-19)."""
        try:
            snap = self.snapshot()
        except Exception:  # a number that can't be read this second shows next second
            return
        first = not self._filled
        self.show_snapshot(snap, in_parts=in_parts)
        self._filled = True
        if first and self.gather is not None:
            # Stream Doctor's look a tick after the rest (in parts: after the chips), never in the open itself.
            QTimer.singleShot(0, self, lambda: QTimer.singleShot(0, self, lambda: QTimer.singleShot(0, self, self.look_over)))
        elif self._busy_waiting and self._busy is not None and self._busy.done():
            self._busy_waiting = False
            self._examine()

    def show_snapshot(self, s: GardenSnapshot, in_parts: bool = False) -> None:
        self._checks_now = s.checks
        self._show_headline(s)  # once a second: its words and colour change only when what they count does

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
            from sprigcast.app.resources import memory_tip

            tip = memory_tip({"ram_mb": s.ram_mb, "own_ram_mb": s.own_ram_mb})
            if self.values["ram"].toolTip() != tip:
                self.values["ram"].setToolTip(tip)
                self.values["ram"].parentWidget().setToolTip(tip)  # its name too, not the number alone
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
        numbers = "  ·  ".join((f"CPU {s.cpu:.0f}%" if s.cpu is not None else "CPU –",
                                f"Memory {s.ram_mb:.0f} MB" if s.ram_mb is not None else "Memory –",
                                f"{s.dropped} Dropped"))
        if shown.get("numbers") != numbers:
            shown["numbers"] = numbers
            self.numbers.setText(tr(numbers))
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
                widget.hide()  # (in place, not loose: a moment as a window of its own, Dew b16)
                widget.deleteLater()
        for i, (name, detail, row_level, word) in enumerate(s.rows):
            row = self._row(name, tr(detail), row_level, word, first=i == 0, parent=self._health_card)
            self._row_parts.append(row.parts)
            self.rows.addWidget(row)  # shown with the rest when the layout next runs: once, not once per row
        if not s.rows:
            none = QLabel(tr("No places to stream yet."), self._health_card)
            none.setStyleSheet(f"color: {theme.LABEL}; font-weight: 600; background: transparent; padding: 10px 20px;")
            self.rows.addWidget(none)

    def _make_chips(self, s: GardenSnapshot) -> None:
        if (tuple(s.rows), tuple(s.checks)) != self._lists:
            return
        while self.checks.count():
            widget = self.checks.takeAt(0).widget()
            if widget is not None:  # hidden where it is, then gone: taken out of its page while showing, it was a
                widget.hide()  # window of its own for a moment (Dew, build 16: "a stray window shows: QLabel checkChip")
                widget.deleteLater()
        self._chips_from = s
        # A check that failed is a row under "Needs a Look" (or the doctor's own row for it): never under "All Good".
        # Nor a quiet one the doctor has a problem with: "Mic Quiet" sat under All Good while Needs a Look said the
        # mic had heard nothing (Lichen, Linux build 15).
        trouble = {f.area for f in getattr(self, "_findings", ()) or () if f.level in ("bad", "warning")}
        passed = [(label, ok, tip) for label, ok, tip in s.checks if ok is not False
                  and not (ok is None and CHECK_AREAS.get(label) and {CHECK_AREAS[label], tr(CHECK_AREAS[label])} & trouble)]
        for i, (label, ok, tip) in enumerate(passed):
            state = "ok" if ok else "quiet"
            mark, colour = CHECK_MARKS[state]
            chip = QLabel(self._checked)
            chip.setTextFormat(Qt.TextFormat.RichText)
            chip.setText(f'<span style="color:{colour}; font-weight:900">{mark}</span>&nbsp;&nbsp;{html.escape(tt(label))}')
            chip.setAccessibleName(tr(label))
            chip.setObjectName("checkChip")  # styled by the page (ROW_STYLE), not a style sheet of its own
            chip.setIndent(0)
            chip.setProperty("state", state)
            chip.setProperty("last", i % CHECK_COLUMNS == CHECK_COLUMNS - 1)
            chip.setProperty("ruled", i >= CHECK_COLUMNS)
            chip.setToolTip(tr(tip))
            chip.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)  # four equal columns
            self.checks.addWidget(chip, i // CHECK_COLUMNS, i % CHECK_COLUMNS)
        for i in range(len(passed), -(-len(passed) // CHECK_COLUMNS) * CHECK_COLUMNS):
            blank = QLabel(self._checked)  # the last row's empty cells: its lines run to the edge like the rest
            blank.setObjectName("checkChip")
            blank.setProperty("last", i % CHECK_COLUMNS == CHECK_COLUMNS - 1)
            blank.setProperty("ruled", i >= CHECK_COLUMNS)
            blank.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
            self.checks.addWidget(blank, i // CHECK_COLUMNS, i % CHECK_COLUMNS)
        for column in range(CHECK_COLUMNS):
            self.checks.setColumnStretch(column, 1)
        self._checked.setVisible(bool(passed))
        self._make_needs()
        self._make_copies()
        self._fit()

    def _make_copies(self) -> None:
        """The copies card: each copy with Share, made when the page fills and after each Share."""
        box = self._copies_box
        while box.count():
            item = box.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.hide()
                widget.deleteLater()
        try:
            copies = self.copies() if self.copies is not None and self.share is not None else []
        except Exception:  # noqa: BLE001 - the card just isn't shown
            copies = []
        self._copies_card.setVisible(bool(copies))
        for copy_id, name, original in copies:
            row = QWidget(self._copies_card)
            line = QHBoxLayout(row)
            line.setContentsMargins(20, 6, 20, 6)
            line.setSpacing(10)
            what = QLabel(name, row)
            what.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; font-weight: 700; background: transparent;")
            same = QLabel(tr("Same page as {original}", original=original), row)
            same.setStyleSheet(f"color: {theme.LABEL}; font-weight: 600; background: transparent;")
            button = QPushButton(tt("Share"), row)
            button.setStyleSheet(FIX_BUTTON)
            button.setFixedHeight(28)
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
            last = self._tiles if self._tiles.isVisibleTo(now) else self.fold
            slack = view.height() - last.geometry().bottom() - 1
            if slack > 0 and self._looked:  # (Stream Doctor's rows still to come: it would shrink, then grow again)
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
            if self._looked:
                QSettings().setValue(SIZE_KEY, window.size())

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
            if not shiboken6.isValid(self) or page is None or self.stack.currentWidget() is not self._health_scroll:
                return
            layout = page.layout()
            layout.activate()
            need = layout.totalHeightForWidth(page.width()) if layout.hasHeightForWidth() else -1
            need = max(need, layout.totalMinimumSize().height())
            short = need - page.height()
            # (Hemlock 12-25) opened on Last streams at 1024 x 768 it kept a narrower size and Done was cut at the right
            wide = max(window.width(), window.minimumSizeHint().width())
            if short > 0 or wide > window.width():
                window.resize(wide, window.height() + max(0, short))
                from sprigcast.app.card import keep_on_screen

                keep_on_screen(window)

        QTimer.singleShot(0, self, grow)

    def _overload_bar(self, parent: QWidget | None = None) -> QFrame:
        """Shown while the encoder can't keep up: says so, with one tap to make encoding lighter."""
        bar = self.overload_bar = QFrame(parent)
        bar.setObjectName("overloadBar")
        bar.setStyleSheet(f"#overloadBar {{ background: transparent; border: none;"
                          f" border-top: 1px solid {theme.PANE_LINE}; }}")
        line = QHBoxLayout(bar)
        line.setContentsMargins(20, 8, 20, 8)
        line.setSpacing(12)
        self.overload_text = QLabel("", bar)
        self.overload_text.setWordWrap(True)
        self.overload_text.setStyleSheet(f"color: {theme.WARN}; font-weight: 600; background: transparent;")
        line.addWidget(self.overload_text, 1)
        self.lighter = QPushButton(tt("Make it lighter"), bar)
        self.lighter.setStyleSheet(FIX_BUTTON)
        self.lighter.setFixedHeight(28)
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
        self._show_headline()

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
        line.setContentsMargins(20, 8, 20, 8)
        line.setSpacing(12)
        dot = QLabel("●", row)
        dot.setObjectName("healthDot")
        dot.setFixedWidth(18)  # a dot takes a logo's room, so every name starts at one place
        dot.setAlignment(Qt.AlignmentFlag.AlignCenter)
        dot.setProperty("level", level)
        from sprigcast.app import platform_logos

        service = name.strip().lower()
        if platform_logos.has_logo(service):  # (V1) a place wears its official logo; its state is the word at the end
            dot.setText("")
            dot.setPixmap(platform_logos.tile(service, 18))
        state = QLabel(tr(word), row)
        state.setObjectName("healthState")
        state.setProperty("level", level)
        line.addWidget(dot)
        probe = QLabel(name, row)
        probe.setObjectName("healthTitle")
        if probe.fontMetrics().horizontalAdvance(name) + 14 <= NAME_COLUMN:
            # (Petal 417) every name in one column, so the details line up under each other
            probe.deleteLater()
            title = Elided(name, row)
            title.setObjectName("healthTitle")
            title.setFixedWidth(NAME_COLUMN)
            # Fixed, not Elided's usual Ignored: a layout gives an Ignored label no room at all, which drew the
            # name over its detail.
            title.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Preferred)
            info = Elided(detail, row)  # one line: a long one ends in "…", the whole of it on hover
            info.setObjectName("healthInfo")
            info.setMinimumWidth(0)
            line.addWidget(title)
            line.addWidget(info, 1)
        else:
            # (Petal 417) a name is never cut: a long one takes the row's width, its details whole on a line under it
            title = probe
            title.setWordWrap(True)
            info = QLabel(detail, row)
            info.setObjectName("healthInfo")
            info.setWordWrap(True)
            words = QVBoxLayout()
            words.setSpacing(1)
            words.addWidget(title)
            words.addWidget(info)
            line.addLayout(words, 1)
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
LINE = theme.PANE_LINE
ROW_STYLE = (
    f"#gardenHead {{ background: transparent; border: none; border-bottom: 1px solid {LINE}; }}"
    f"#gardenTitle {{ color: {theme.TEXT_BRIGHT}; font-size: 20px; font-weight: 900; background: transparent; }}"
    f"#gardenFoot {{ background: transparent; border: none; border-top: 1px solid {LINE}; }}"
    f"#gardenSummary {{ background: {theme.BG}; border: none; }}"  # the well shade: a readout, not a field
    "#gardenHeadline { font-size: 18px; font-weight: 900; background: transparent; }"
    f'#gardenHeadline[level="good"] {{ color: {theme.TEXT_BRIGHT}; }}'
    f'#gardenHeadline[level="warning"] {{ color: {theme.WARN}; }}'
    f'#gardenHeadline[level="bad"] {{ color: {theme.BAD}; }}'
    f"#gardenMood {{ color: {theme.LABEL}; font-weight: 600; background: transparent; }}"
    "#gardenCard { background: transparent; border: none; }"
    f"#gardenSection {{ background: {theme.PANE_TITLE}; color: {theme.TEXT_BRIGHT}; font-size: 14px; font-weight: 800;"
    f" padding: 8px 20px; border: none; border-top: 1px solid {LINE}; border-bottom: 1px solid {LINE}; }}"
    f"#gardenTiles {{ background: transparent; border: none; border-top: 1px solid {LINE}; }}"
    f"#gardenTile {{ background: transparent; border: none; border-right: 1px solid {LINE}; }}"
    f'#gardenTile[ruled="true"] {{ border-top: 1px solid {LINE}; }}'
    f'#gardenTile[last="true"] {{ border-right: none; }}'
    f"#tileName {{ color: {theme.LABEL}; font-size: 13px; font-weight: 700; background: transparent; }}"
    "#tileValue { font-size: 18px; font-weight: 800; background: transparent; }"
    + "".join(f'#tileValue[tone="{tone}"] {{ color: {colour}; }}' for tone, colour in TONES.items())
    + f"#gardenFold {{ background: transparent; border: none; border-top: 1px solid {LINE}; border-radius: 0px; }}"
    f"#gardenFold:hover {{ background: {theme.PANE_TITLE}; }}"
    f"#foldName {{ color: {theme.TEXT_BRIGHT}; font-size: 14px; font-weight: 800; background: transparent; }}"
    f"#foldNumbers {{ color: {theme.LABEL}; font-weight: 600; background: transparent; }}"
    "#healthRow, #needRow { background: transparent; border: none; }"
    f'#healthRow[ruled="true"], #needRow[ruled="true"] {{ border-top: 1px solid {LINE}; }}'
    "#healthDot { background: transparent; font-size: 10px; }"
    f"#healthTitle {{ color: {theme.TEXT_BRIGHT}; font-weight: 700; background: transparent; }}"
    f"#healthInfo {{ color: {theme.LABEL}; font-weight: 600; background: transparent; }}"
    "#healthState { font-weight: 800; background: transparent; }"
    + "".join(f'#healthDot[level="{lv}"], #healthState[level="{lv}"] {{ color: {colour}; }}'
              for lv, colour in LEVEL_COLOURS.items())
    + f"#needTitle {{ color: {theme.TEXT_BRIGHT}; font-weight: 800; background: transparent; }}"
    f'#needTitle[level="bad"] {{ color: {theme.BAD}; }}'
    f"#needFix {{ color: {theme.LABEL}; font-weight: 600; background: transparent; }}"
    f"#checkChip {{ color: {theme.TEXT_BRIGHT}; font-weight: 700; background: transparent; border: none;"
    f" border-right: 1px solid {LINE}; padding: 10px 12px 10px 20px; }}"
    '#checkChip[last="true"] { border-right: none; }'
    f'#checkChip[ruled="true"] {{ border-top: 1px solid {LINE}; }}'
)


SIZE_KEY = "garden_check/size"
USUAL = QSize(760, 640)  # before it was ever opened


def garden_check_popup(snapshot: Callable[[], GardenSnapshot], records: list, parent: QWidget | None = None,
                       open_logs: Callable[[], None] | None = None, view: str = "now",
                       make_lighter: Callable[[], str] | None = None,
                       copies: Callable[[], list[tuple[str, str, str]]] | None = None,
                       share: Callable[[str], None] | None = None, gather: Callable[[], object] | None = None):
    """The pop-up, refreshed once a second while it's open. `view`: "now" or "health" (the last streams).
    gather: what Stream Doctor looks at (doctor.Checkup); its findings are the "Needs a Look" rows."""
    from sprigcast.app.card import screen_room
    from sprigcast.app.transitions_panel import PopUp

    pop = PopUp(tt("Garden check"), parent, bare=True)  # the page has its own title bar and buttons
    pop.flat()
    # Filled a tick after it's put in the pop-up: its rows made in the same go as the pop-up were 75-101 ms of the
    # open on the PC while live (2026-11-18), and the pop-up's style reached every row as it was put in.
    # Made as the stack's child from the start: made on its own and put in after, Qt went through every tile and
    # label again to hand them the pop-up's look (62 ms in add_tab on the PC while live, 2026-11-19).
    pop.garden = GardenCheckPage(snapshot, records, open_logs, make_lighter=make_lighter, fill=False,
                                 parent=pop.stack, copies=copies, share=share, gather=gather)
    pop.add_tab("garden", tt("Garden check"), pop.garden)
    pop.show_tab("garden")
    pop.garden.done.clicked.connect(pop.accept)
    pop.garden.show_view(view, fill=False)
    if view != "health":
        QTimer.singleShot(0, pop.garden, lambda: None if pop.garden._filled else pop.garden.refresh(in_parts=True))
        # As big as it ended up last time: it opened short, then grew as its rows came (Dew, build 12)
        last = QSettings().value(SIZE_KEY)
        last = last if isinstance(last, QSize) and last.isValid() else USUAL
        room = screen_room(parent if parent is not None else pop)
        if room is not None and not room.isEmpty():
            last = last.boundedTo(QSize(room.width() - 24, round(room.height() * 0.92)))
        pop.resize(last.expandedTo(QSize(pop.sizeHint().width(), 0)))
    pop.timer = QTimer(pop)
    pop.timer.timeout.connect(lambda: pop.garden.refresh() if pop.garden.stack.currentIndex() == 0 else None)
    pop.timer.start(1000)
    # Gone when closed: a closed one used to stay, its timer rebuilding hidden rows every second for good.
    pop.finished.connect(lambda _result: (pop.timer.stop(), pop.deleteLater()))
    return pop
