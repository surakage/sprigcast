"""The status drop-down (0.8 flat, Petal pc-07 s8 / pc-08 set 6): the quick view under the header's status pill.

Top: the status word (Smooth, Busy, Struggling: health_word's own judgement, never a new one), the live and recording
times, and the judge's one line saying why. Destinations: one flat row per place (logo, size and frame rate or the
problem, kbps, a dot). This Computer: CPU, Graphics, Memory and Disk in one row split by lines. The foot: a place's
settings when a place has a problem, and Open Garden Check for the full picture.

Everything shown is read from what the window already measures (main_window._status_now); a number that can't be
read is a dash. It reads once a second while open, and nothing while closed.
"""

from __future__ import annotations

from collections import deque
from collections.abc import Callable

from PySide6.QtCore import QPoint, Qt, QTimer
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QVBoxLayout, QWidget

from sprigcast.app import health_cause, status_mark, theme
from sprigcast.core.lang import tr, tt

WIDTH = 460  # (Petal set 6) the panel's width
EDGE = 24  # bars, rows and the numbers start here
ROW_H = 50
DROP_WINDOW_S = 60  # "dropping frames" when a place lost frames within this many seconds
UPLOAD_SHORT_S = 1.0  # more than this waiting to upload: the upload is short


def _grouped(value: float) -> str:
    return f"{round(value):,}"


def size_words(size: str, fps) -> str:
    """"1280x720", 60 -> "720p · 60 fps"; whatever can't be read is left out."""
    bits = []
    try:
        bits.append(f"{int(str(size).lower().replace('×', 'x').split('x')[1])}p")
    except (IndexError, ValueError):
        pass
    try:
        bits.append(tr("{fps} fps", fps=round(float(fps))))
    except (TypeError, ValueError):
        pass
    return " · ".join(bits)


class PlaceWatch:
    """Remembers each place's dropped frames over the last minute, to say "Dropping Frames" only while it is."""

    def __init__(self):
        self.seen: dict[str, deque[int]] = {}

    def dropping(self, key: str, dropped: int) -> bool:
        history = self.seen.setdefault(key, deque(maxlen=DROP_WINDOW_S))
        history.append(int(dropped))
        return len(history) > 1 and history[-1] > history[0]


_SAID: dict[str, str] = {}  # each place's last "can't go live" reason, logged once a change


def place_line(name: str, service: str | None, stats: dict | None, kbps: float | None = None,
               target: float | None = None, dropping: bool = False, output_id: str = "", issue: str = "") -> dict:
    """One Destinations row from a streamer's stats(): its sub line, rate and level (good, watch, bad). issue: not
    sending, what stops it going live (destinations.problem), as the Destinations card says it (Petal, build 16:
    Twitch said Ready with no stream key)."""
    if stats is None:  # switched on, not sending
        if _SAID.get(output_id) != issue:  # (log rule, user 12-31) once a change: what the list says and why
            _SAID[output_id] = issue
            if issue:
                import logging

                logging.getLogger(__name__).info("status: %s can't go live yet: %s", name, issue)
        return {"name": name, "service": service, "sub": tt(issue or "Ready"), "rate": "",
                "level": "watch" if issue else "off", "id": output_id}
    problems = []
    if dropping:
        problems.append(tt("Dropping Frames"))
    if float(stats.get("backlog_s") or 0.0) > UPLOAD_SHORT_S:
        problems.append(tt("Upload Is Short"))
    if kbps and target and kbps < 0.9 * target:
        rate = tr("{value} of {value2} kbps", value=_grouped(kbps), value2=_grouped(target))
    elif kbps:
        rate = tr("{value} kbps", value=_grouped(kbps))
    else:
        rate = "—"
    level = "bad" if dropping else "watch" if problems else "good"
    return {"name": name, "service": service, "rate": rate, "level": level, "id": output_id,
            "sub": " · ".join(problems) if problems else size_words(stats.get("size", ""), stats.get("fps"))}


def _hairline() -> QFrame:
    line = QFrame()
    line.setFixedHeight(1)
    line.setStyleSheet(f"background: {theme.PANE_LINE}; border: none;")
    return line


class _Bar(QFrame):
    """A tinted 40 px title bar with a quiet note at its right."""

    def __init__(self, title: str):
        super().__init__()
        self.setObjectName("sdBar")
        self.setFixedHeight(40)
        self.setStyleSheet(f"#sdBar {{ background: {theme.PANE_TITLE}; border: none;"
                           f" border-top: 1px solid {theme.PANE_LINE}; border-bottom: 1px solid {theme.PANE_LINE}; }}"
                           " #sdBar QLabel { background: transparent; border: none; }")
        row = QHBoxLayout(self)
        row.setContentsMargins(EDGE, 0, 20, 0)
        words = QLabel(tt(title))
        words.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; font-weight: 800; font-size: {theme.SECTION_TITLE_PX - 1}px;")
        row.addWidget(words)
        row.addStretch(1)
        self.note = QLabel()
        self.note.setStyleSheet(f"color: {theme.MUTED}; font-size: 12px; font-weight: 600;")
        row.addWidget(self.note)


class _PlaceRow(QFrame):
    def __init__(self):
        super().__init__()
        self.setObjectName("sdPlace")
        self.setFixedHeight(ROW_H)
        self.setStyleSheet(f"#sdPlace {{ background: transparent; border: none;"
                           f" border-bottom: 1px solid {theme.PANE_LINE}; }} #sdPlace QLabel {{ background: transparent; }}")
        row = QHBoxLayout(self)
        row.setContentsMargins(EDGE, 0, 20, 0)
        row.setSpacing(10)
        self.logo = QLabel()
        self.logo.setFixedSize(28, 28)
        row.addWidget(self.logo)
        col = QVBoxLayout()
        col.setSpacing(1)
        col.addStretch(1)
        self.name = QLabel()
        self.name.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; font-size: 14px; font-weight: 800;")
        self.sub = QLabel()
        col.addWidget(self.name)
        col.addWidget(self.sub)
        col.addStretch(1)
        row.addLayout(col, 1)
        self.rate = QLabel()
        self.rate.setStyleSheet(f"color: {theme.MUTED}; font-size: 13px; font-weight: 700;")
        row.addWidget(self.rate)
        self.dot = QLabel()
        self.dot.setFixedSize(9, 9)
        row.addWidget(self.dot)

    def show_line(self, line: dict) -> None:
        from sprigcast.app import platform_logos

        ratio = max(2.0, self.devicePixelRatioF())
        self.logo.setPixmap(platform_logos.tile(line.get("service"), 28, letters=(line["name"][:1] or "?").upper(),
                                                ratio=ratio))
        self.name.setText(line["name"])
        bad = line["level"] in ("bad", "watch")
        ink = theme.BAD if line["level"] == "bad" else theme.WARN if line["level"] == "watch" else theme.LABEL
        self.sub.setStyleSheet(f"color: {ink}; font-size: 12px; font-weight: {800 if bad else 600};")
        self.sub.setText(line["sub"])
        self.rate.setText(line["rate"])
        colour = {"bad": theme.BAD, "watch": theme.WARN, "good": theme.ACCENT}.get(line["level"], theme.MUTED)
        status_mark.show(self.dot, line["level"], colour, 9)  # (Color-Blind friendly: a check, ! or x)
        self.dot.setVisible(line["level"] != "off")  # not sending: no dot to read


class StatusDrop(QFrame):
    """The panel. read() gives {"word", "cause", "clock", "places": [place_line...], "pc": {CPU, Graphics, Memory,
    Disk: (words, tip)}}; open_place(output_id) and open_garden() are the two buttons."""

    def __init__(self, read: Callable[[], dict], open_place: Callable[[str], object],
                 open_garden: Callable[[], object], parent: QWidget | None = None):
        super().__init__(parent, Qt.WindowType.Popup | Qt.WindowType.FramelessWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.read, self.open_place, self.open_garden = read, open_place, open_garden
        self.setFixedWidth(WIDTH)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        card = QFrame()
        card.setObjectName("sdCard")
        card.setStyleSheet(f"#sdCard {{ background: {theme.PANEL}; border: 1px solid {theme.EDGE_STRONG};"
                           " border-radius: 14px; }")
        outer.addWidget(card)
        col = QVBoxLayout(card)
        col.setContentsMargins(1, 1, 1, 1)
        col.setSpacing(0)
        head = QHBoxLayout()
        head.setContentsMargins(EDGE, 14, 20, 4)
        head.setSpacing(10)
        self.dot = QLabel()
        self.dot.setFixedSize(12, 12)
        head.addWidget(self.dot)
        self.word = QLabel()
        self.word.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; font-size: 17px; font-weight: 900; background: transparent;")
        head.addWidget(self.word, 1)
        self.clock = QLabel()
        self.clock.setStyleSheet(f"color: {theme.MUTED}; font-size: 12px; font-weight: 600; background: transparent;")
        head.addWidget(self.clock)
        col.addLayout(head)
        self.cause = QLabel()
        self.cause.setWordWrap(True)
        self.cause.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; font-size: 13px; font-weight: 700; background: transparent;"
                                 f" padding: 0px 20px 10px {EDGE}px;")
        col.addWidget(self.cause)
        self.places_bar = _Bar("Destinations")
        col.addWidget(self.places_bar)
        self.rows_box = QVBoxLayout()
        self.rows_box.setSpacing(0)
        col.addLayout(self.rows_box)
        self.rows: list[_PlaceRow] = []
        self.none = QLabel(tr("No place is switched on."))
        self.none.setStyleSheet(f"color: {theme.MUTED}; font-weight: 600; background: transparent;"
                                f" padding: 12px 20px 12px {EDGE}px;")
        col.addWidget(self.none)
        pc_bar = _Bar("This Computer")  # (Petal set 6) every system's word: never "This PC"
        pc_bar.setStyleSheet(pc_bar.styleSheet().replace(f"border-top: 1px solid {theme.PANE_LINE};", ""))
        col.addWidget(pc_bar)
        numbers = QHBoxLayout()
        numbers.setSpacing(0)
        self.numbers: dict[str, QLabel] = {}
        for at, name in enumerate(("CPU", "Graphics", "Memory", "Disk")):
            cell = QFrame()
            cell.setObjectName("sdCell")
            right = f" border-right: 1px solid {theme.PANE_LINE};" if at < 3 else ""
            cell.setStyleSheet(f"#sdCell {{ background: transparent; border: none;{right} }}"
                               " #sdCell QLabel { background: transparent; border: none; }")
            box = QVBoxLayout(cell)
            box.setContentsMargins(EDGE if at == 0 else 16, 8, 12, 9)
            box.setSpacing(1)
            label = QLabel(tt(name))
            label.setStyleSheet(f"color: {theme.MUTED}; font-size: 12px; font-weight: 600;")
            value = QLabel("—")
            value.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; font-size: 14px; font-weight: 800;")
            box.addWidget(label)
            box.addWidget(value)
            numbers.addWidget(cell, 1)
            self.numbers[name] = value
        col.addLayout(numbers)
        col.addWidget(_hairline())
        foot = QHBoxLayout()
        foot.setContentsMargins(EDGE - 8, 10, 16, 10)
        foot.setSpacing(10)
        from sprigcast.app import pop_look
        from sprigcast.app.card import BAR_BUTTON

        self.place_button = pop_look.button("", pop_look.PLAIN_PILL + BAR_BUTTON + theme.APPLY_COLORS)
        self.place_button.clicked.connect(self._place_pressed)
        foot.addWidget(self.place_button)
        foot.addStretch(1)
        garden = pop_look.button("Open Garden Check", pop_look.PLAIN_PILL + BAR_BUTTON)
        garden.clicked.connect(lambda: (self.hide(), self.open_garden()))
        foot.addWidget(garden)
        col.addLayout(foot)
        self._place_id = ""
        self.timer = QTimer(self)
        self.timer.setInterval(1000)
        self.timer.timeout.connect(self.refresh)

    def _place_pressed(self) -> None:
        self.hide()
        if self._place_id:
            self.open_place(self._place_id)

    def refresh(self) -> None:
        try:
            now = self.read() or {}
        except Exception:  # noqa: BLE001 (a number that couldn't be read this second: the last ones stay)
            import logging

            logging.getLogger(__name__).debug("status drop: couldn't read", exc_info=True)
            return
        word = now.get("word") or "Smooth"
        level = now.get("level") or {"Busy": "warning", "Struggling": "bad"}.get(word, "good")
        colour = theme.LIVE if now.get("on_air") else \
            {"warning": theme.WARN, "bad": theme.BAD}.get(level, theme.ACCENT)  # the pill's own dot, as it draws it
        status_mark.show(self.dot, "live" if now.get("on_air") else level, colour, 12)
        self.word.setText(tt(word) if word in ("Smooth", "Busy", "Struggling") else word)
        self.clock.setText(now.get("clock") or "")
        cause = health_cause.said(now.get("cause") or "")
        self.cause.setText(cause[:1].upper() + cause[1:] if cause else "")
        self.cause.setVisible(bool(cause))
        places = now.get("places") or []
        while len(self.rows) < len(places):
            row = _PlaceRow()
            self.rows_box.addWidget(row)
            self.rows.append(row)
        for row, line in zip(self.rows, places):
            row.show_line(line)
        for at, row in enumerate(self.rows):
            row.setVisible(at < len(places))
        self.none.setVisible(not places)
        live = sum(1 for p in places if p["level"] != "off")
        self.places_bar.note.setText(tr("{n} Live", n=live) if live else tr("{n} On", n=len(places)) if places else "")
        for name, value in self.numbers.items():
            words, tip = (now.get("pc") or {}).get(name, ("—", ""))
            value.setText(words)
            value.setToolTip(tip)
        trouble = next((p for p in places if p["level"] in ("bad", "watch") and p.get("id")), None)
        self._place_id = trouble["id"] if trouble else ""
        self.place_button.setVisible(trouble is not None)
        if trouble is not None:
            self.place_button.setText(tr("{name} Settings", name=trouble["name"]))
        self.adjustSize()

    def open_under(self, anchor: QWidget) -> None:
        """Show it centred under the pill, kept on the pill's screen."""
        self.refresh()
        self.adjustSize()
        at = anchor.mapToGlobal(QPoint(anchor.width() // 2 - self.width() // 2, anchor.height() + 6))
        screen = anchor.screen()
        if screen is not None:
            room = screen.availableGeometry()
            at.setX(max(room.left() + 8, min(at.x(), room.right() - self.width() - 8)))
        self.move(at)
        self.show()
        self.timer.start()

    def hideEvent(self, event) -> None:  # noqa: N802
        self.timer.stop()
        super().hideEvent(event)
