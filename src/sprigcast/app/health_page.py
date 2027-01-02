"""The Stream health pop-up: how a recent stream went, at a glance (app/health.py keeps the numbers)."""

from __future__ import annotations

from typing import Callable

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QComboBox, QGridLayout, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from sprigcast.app import theme
from sprigcast.app.health import HealthRecord, duration
from sprigcast.core.lang import tr, tt

SOFTER_SAY_S = 30  # auto-pilot under the set bitrate this long in all: the place's line says how long

LEVEL_COLOURS = {"good": theme.ACCENT, "warning": theme.WARN, "bad": theme.BAD}


# The page's look in one style sheet, picked by object names and a "level" property: three style sheets per tile
# and two per place were the Last streams page's 253 ms on the PC while live (2026-11-18).
PAGE_STYLE = (
    # (Dew's sweep 42) tiles with the same visible edge as Garden Check's own
    f"#healthTile {{ background: {theme.RAISED}; border: 1px solid {theme.SECTION_EDGE}; border-radius: 16px; }}"
    f"#healthBig {{ color: {theme.TEXT_BRIGHT}; font-size: 20px; font-weight: 700; background: transparent; }}"
    + "".join(f'#healthBig[level="{lv}"] {{ color: {colour}; }}' for lv, colour in LEVEL_COLOURS.items())
    + f"#healthSmall, #healthNote {{ color: {theme.MUTED}; background: transparent; }}"
    "#healthVerdict { font-size: 15px; font-weight: 600; background: transparent; }"
    f"#healthPlace {{ color: {theme.TEXT}; font-weight: 600; background: transparent; }}"
)


_STYLE: str | None = None


def _page_style() -> str:
    """PAGE_STYLE and the rounded drop-down's look, put together once."""
    global _STYLE
    if _STYLE is None:
        from sprigcast.app.starter import combo_style

        _STYLE = PAGE_STYLE + combo_style()
    return _STYLE


def when(started: str) -> str:
    """'2026-12-07 17:18' -> 'Dec 7, 5:18 PM' (Dew's sweep 42: the stored stamp read like a log line)."""
    from datetime import datetime

    try:
        at = datetime.strptime(started.strip()[:16], "%Y-%m-%d %H:%M")
    except ValueError:
        return started
    hour = at.hour % 12 or 12
    return f"{at:%b} {at.day}, {hour}:{at:%M} {'AM' if at.hour < 12 else 'PM'}"


def place_parts(name: str) -> tuple[str, str]:
    """'Kick (horizontal)' -> ('kick', 'Horizontal'): the place's logo stands in for its name (brand rule).
    A name that doesn't start with a known place stays as it is, with no logo."""
    from sprigcast.app import platform_logos

    first, _, rest = name.partition(" ")
    service = first.lower()
    if not platform_logos.has_logo(service):
        return "", name
    rest = rest.strip()
    test = rest.endswith(") test")  # (Dew, overnight 01-02: "(horizontal) test") a bandwidth test run
    if test:
        rest = rest[:-len(" test")]
    if rest.startswith("(") and rest.endswith(")"):
        rest = rest[1:-1]
    rest = (rest[:1].upper() + rest[1:]) if rest else ""
    if test:
        rest = tr("{canvas}, bandwidth test", canvas=rest) if rest else tr("Bandwidth test")
    return service, rest


def _tile(value: str, label: str, level: str = "") -> QWidget:
    tile = QWidget()
    tile.setObjectName("healthTile")  # styled by the page (PAGE_STYLE)
    box = QVBoxLayout(tile)
    box.setContentsMargins(16, 12, 16, 12)
    box.setSpacing(2)
    big = QLabel(tr(value))
    big.setObjectName("healthBig")
    if level:
        big.setProperty("level", level)
    small = QLabel(tr(label))
    small.setObjectName("healthSmall")
    box.addWidget(big)
    box.addWidget(small)
    # Never squashed to a bar with its number cut in half when the window is short for it (user 2026-11-28).
    tile.setMinimumHeight(max(62, box.sizeHint().height()))
    return tile


class HealthPage(QWidget):
    filled = Signal()  # a stream's tiles and places were just put in: the window may need to grow for them

    def __init__(self, records: list[HealthRecord], open_logs: Callable[[], None] | None = None,
                 parent: QWidget | None = None, fill_later: bool = False):
        """fill_later: the verdict, tiles and places a tick after the page is made (and shown)."""
        super().__init__(parent)
        self.records = records
        self.setStyleSheet(_page_style())
        self.setMinimumWidth(580)
        box = QVBoxLayout(self)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(14)
        if not records:
            empty = QLabel(tr("No streams yet. Go live and this fills in when you end."))
            empty.setObjectName("healthNote")
            box.addWidget(empty)
            return
        self.pick = QComboBox()
        self.pick.addItems([f"{when(r.started)}  ·  {duration(r.seconds)}" for r in records])
        box.addWidget(self.pick)
        # Hidden or shown only once it's in the page: shown with no parent yet, it opened as a window of its own
        # (made, styled, then taken in again), 90-133 ms of Last streams on the PC while live (2026-11-18).
        # (Its look is in the page's style too: one of its own was 95 ms.)
        self.pick.setVisible(len(records) > 1)
        self.verdict = QLabel()
        self.verdict.setObjectName("healthVerdict")
        box.addWidget(self.verdict)
        self.tiles = QGridLayout()
        self.tiles.setSpacing(10)
        for column in range(3):
            self.tiles.setColumnStretch(column, 1)  # equal columns, so the second row's tiles match the first
        box.addLayout(self.tiles)
        self.places = QVBoxLayout()
        self.places.setSpacing(6)
        box.addLayout(self.places)
        self.more = None
        if open_logs is not None:
            # (user 2026-12-08) in the empty spot beside Hitches, not on a line of its own under the places
            more = self.more = QPushButton(tt("Open the full report"), self)
            more.setStyleSheet(theme.LINK_STYLE)
            more.setCursor(Qt.CursorShape.PointingHandCursor)
            more.setToolTip(tr("Every 5 seconds of the stream, in the Logs folder"))
            more.clicked.connect(open_logs)
        # (user's Windows picture 2026-12-08) the Garden Check page is taller than a stream's lines: spare room
        # went between the drop-down, the verdict and the tiles as big gaps. It goes under everything now.
        box.addStretch(1)
        self.pick.currentIndexChanged.connect(self.show_record)
        if fill_later:
            # The page shows (its drop-down and the stack's switch to it), then its tiles and lines next tick:
            # both in one go were 81-90 ms of opening Last stream on the PC while live (2026-11-18).
            from PySide6.QtCore import QTimer

            QTimer.singleShot(0, self, lambda: self.show_record(self.pick.currentIndex()))
        else:
            self.show_record(0)

    def show_record(self, index: int) -> None:
        r = self.records[index]
        level, line = r.verdict()
        self.verdict.setText(tr("<span style=\"color:{value}\">●</span>&nbsp;&nbsp;{line}", value=LEVEL_COLOURS[level], line=line))
        while self.tiles.count():
            widget = self.tiles.takeAt(0).widget()
            if widget is not self.more:
                widget.deleteLater()
        came_back = r.comebacks
        tiles = [
            (duration(r.seconds), "Length", ""),
            # red only when a place lost over 1% (what makes the stream rough), amber for a few
            (f"{r.dropped}", "Dropped frames", ("bad" if r.lossy else "warning") if r.dropped else "good"),
            # Come-backs, not tries: 77 tries over two outages were 5 reconnects (user's stream, 2026-11-27). A
            # stream kept before come-backs were counted says what it has: tries.
            (f"{r.reconnects if came_back is None else came_back}",
             "Reconnect tries" if came_back is None else "Reconnects",
             ("bad" if level == "bad" else "warning") if r.reconnects else "good"),  # a quick blip isn't red
            (f"{r.peak_mb} MB" if r.peak_mb else "–", "Peak memory", ""),
            # amber only past what counts as a bump (HealthRecord.stuttered); one stutter an hour is nothing to fix
            (f"{r.hitches}", "Hitches", "warning" if r.stuttered else "good" if not r.hitches else ""),
        ]
        for i, (value, label, lv) in enumerate(tiles):
            tile = _tile(value, label, lv)
            tile.setToolTip({
                "Dropped frames": "Frames that never reached a place, over every place that was live",
                "Hitches": "Seconds when a tenth or more of the frames were drawn late (a stutter); one now and then is nothing to fix",
                "Peak memory": "The most memory SprigCast and its helpers (web pages, captures) used during the stream" if r.peak_all
                else "The most memory SprigCast's main program held during the stream, without its helpers",
                "Reconnects": f"Times a place came back after dropping ({r.reconnects} tries in all)",
                "Reconnect tries": "Every try to get back while a place was down",
            }.get(label, ""))
            # five tiles: three, then two, every tile the same size (user 2026-12-08: the last one stretched wide
            # was "way too long, too much space")
            tile.setMinimumHeight(max(tile.minimumHeight(), tile.sizeHint().height()))  # never squashed: the page scrolls
            self.tiles.addWidget(tile, i // 3, i % 3)
        if self.more is not None:
            self.tiles.addWidget(self.more, len(tiles) // 3, len(tiles) % 3, Qt.AlignmentFlag.AlignCenter)
        while self.places.count():
            item = self.places.takeAt(0)
            if item.widget() is not None:
                item.widget().deleteLater()
        for p in r.places:
            share = "under 0.1%" if p.dropped_pct < 0.1 else f"{p.dropped_pct:.1f}%"
            bits = [f"{p.dropped} dropped" + (f" ({share})" if p.dropped else "")]
            if p.reconnects and p.comebacks >= 0:
                down = f", down {duration(p.offline_s)}" if p.offline_s > 0 else ""
                tries = f"{p.reconnects} {'try' if p.reconnects == 1 else 'tries'}"
                bits.append(f"{p.comebacks} reconnect{'' if p.comebacks == 1 else 's'} ({tries}{down})")
            elif p.reconnects:
                bits.append(f"{p.reconnects} reconnect tries")
            if p.stopped_after:
                bits.append(f"stopped after {duration(p.stopped_after)}")
            if p.steps_down:
                softer = (f", picture softer for {duration(p.lowered_s)} (the connection)"
                          if p.lowered_s >= SOFTER_SAY_S else "")
                bits.append(f"bitrate dipped to {p.lowest_kbps} of {p.target_kbps} kbps{softer}")
            row = QHBoxLayout()
            service, words = place_parts(p.name)
            if service:
                from sprigcast.app import platform_logos

                logo = QLabel()
                logo.setPixmap(platform_logos.tile(service, 18, ratio=max(2.0, self.devicePixelRatioF())))
                logo.setToolTip(p.name)
                logo.setAccessibleName(p.name)
                row.addWidget(logo)
                row.addSpacing(6)
            name = QLabel(words)
            name.setObjectName("healthPlace")
            name.setVisible(bool(words))
            note = QLabel("  ·  ".join(bits))
            note.setObjectName("healthNote")
            note.setWordWrap(True)
            row.addWidget(name)
            row.addSpacing(10)
            row.addWidget(note, 1)
            holder = QWidget()
            holder.setLayout(row)
            row.setContentsMargins(4, 0, 4, 0)
            self.places.addWidget(holder)
        self.filled.emit()


def health_popup(records: list[HealthRecord], parent: QWidget | None = None,
                 open_logs: Callable[[], None] | None = None):
    from sprigcast.app.transitions_panel import PopUp

    pop = PopUp(tr("Stream health"), parent)
    pop.page = HealthPage(records, open_logs)
    pop.add_tab("health", tr("Health"), pop.page)
    pop.show_tab("health")
    return pop

