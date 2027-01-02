"""All the Numbers: how SprigCast, this PC and every place are doing, refreshed once a second while it is open.

Version 0.7 (petal/pc-07 README s17): a header (the status word and the live time), a This PC card and a Picture
card, each with a line of its last 30 seconds, an Each Place table (one row per place, then the recording) and a
footer with Copy Numbers (for reports) and Open Garden Check. It draws only while open: closed, the window only
adds two numbers a second to the two short lines (`remember`), which costs nothing.
"""

from __future__ import annotations

import shutil
import sys
from collections import deque
from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QGuiApplication, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (QFrame, QHBoxLayout, QLabel, QPushButton, QSizePolicy, QVBoxLayout,
                               QWidget)

from sprigcast.app import theme
from sprigcast.core.lang import tr, tt

MAC = sys.platform == "darwin"  # (Maple, build 9) a Mac isn't a PC
LINUX = sys.platform.startswith("linux")
HISTORY_S = 30  # the two lines show this many seconds
WIDE = 900  # the card's width; narrower on a small screen (fit)

try:
    import psutil
except ImportError:  # optional: the panel just leaves out the whole-PC CPU
    psutil = None


def _good() -> str:
    return theme.ACCENT


def _watch() -> str:
    # WARN is brown in Light (for words on a light card); the numbers keep a yellow that reads on both
    return "#e2b52c" if theme.mode_in_use != "light" else "#c9971a"


def _grouped(value: float) -> str:
    return f"{int(round(value)):,}"


def _gb(megabytes: float, per: int = 1000) -> str:
    return tr("{value} GB", value=format(megabytes / per, ".1f")) if megabytes >= per else \
        tr("{value} MB", value=format(megabytes, ".0f"))


class Line(QWidget):
    """The last 30 seconds as a line with a soft fill under it; `limit` draws a dashed line (the frame budget)."""

    def __init__(self, colour: str, parent: QWidget | None = None):
        super().__init__(parent)
        self.colour = colour
        self.values: list[float] = []
        self.limit: float | None = None
        self.points = HISTORY_S  # how many readings make the 30 seconds
        self.floor = 10.0  # the top of the scale is at least this
        self.setMinimumHeight(96)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

    def set_values(self, values, limit: float | None = None) -> None:
        self.values = [max(0.0, float(v)) for v in values]
        self.limit = limit
        self.update()

    def paintEvent(self, _event) -> None:  # noqa: N802 (Qt naming)
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect()).adjusted(1, 6, -1, -1)
        if len(self.values) < 2:
            p.setPen(QColor(theme.MUTED))
            p.drawText(r, Qt.AlignmentFlag.AlignCenter, tt("Filling in the Last 30 Seconds"))
            return
        top = max([self.floor, *(self.values), (self.limit or 0) * 1.15]) * 1.15
        step = r.width() / max(1, self.points - 1)
        left = r.right() - step * (len(self.values) - 1)  # newest on the right; a short history starts part way
        points = [QPointF(left + i * step, r.bottom() - r.height() * v / top) for i, v in enumerate(self.values)]
        line = QPainterPath(points[0])
        for point in points[1:]:
            line.lineTo(point)
        fill = QPainterPath(line)
        fill.lineTo(points[-1].x(), r.bottom())
        fill.lineTo(points[0].x(), r.bottom())
        fill.closeSubpath()
        soft = QColor(self.colour)
        soft.setAlphaF(0.22 if theme.mode_in_use != "light" else 0.16)
        p.fillPath(fill, soft)
        if self.limit:
            y = r.bottom() - r.height() * self.limit / top
            dash = QPen(QColor(theme.MUTED), 1, Qt.PenStyle.DashLine)
            p.setPen(dash)
            p.drawLine(QPointF(r.left(), y), QPointF(r.right(), y))
        pen = QPen(QColor(self.colour), 2.2)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        p.setPen(pen)
        p.drawPath(line)


class _Value(QLabel):
    def say(self, text: str, colour: str = "", tip: str = "") -> None:
        self.setText(text)
        style = f"color: {colour or theme.TEXT_BRIGHT}; font-weight: 800; background: transparent;"
        if self.styleSheet() != style:
            self.setStyleSheet(style)
        self.setToolTip(tip)


class _NumbersCard(QFrame):
    """This PC or Picture: a title with its note, four label/value rows, then the line and what it shows."""

    def __init__(self, title: str, rows: list[str], caption: str, colour: str):
        super().__init__()
        self.setObjectName("numbersCard")
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        # (0.8 flat, Petal pc-08 set 2) no card: a tinted title bar, flat value rows split by lines, then the line
        self.bar = QFrame()
        self.bar.setObjectName("numbersBar")
        self.bar.setFixedHeight(BAR_TALL)
        head = QHBoxLayout(self.bar)
        head.setContentsMargins(EDGE, 0, EDGE, 0)
        head.setSpacing(10)
        self.title = QLabel(tt(title))
        self.note = QLabel("")
        head.addWidget(self.title)
        head.addWidget(self.note)
        head.addStretch(1)
        outer.addWidget(self.bar)
        self.labels: dict[str, QLabel] = {}
        self.values: dict[str, _Value] = {}
        self.lines: list[QFrame] = []
        for name in rows:
            line = QFrame()
            line.setObjectName("numbersRow")
            line.setFixedHeight(ROW_TALL)
            cells = QHBoxLayout(line)
            cells.setContentsMargins(0, 0, 0, 0)
            cells.setSpacing(12)
            label = QLabel(tt(name))
            value = _Value("—")
            value.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            cells.addWidget(label, 1)
            cells.addWidget(value)
            row = QHBoxLayout()
            row.setContentsMargins(EDGE, 0, EDGE, 0)
            row.addWidget(line)
            outer.addLayout(row)
            self.labels[name], self.values[name] = label, value
            self.lines.append(line)
        box = QVBoxLayout()
        box.setContentsMargins(EDGE, 12, EDGE, 12)
        box.setSpacing(8)
        outer.addLayout(box, 1)
        self.line = Line(colour)
        box.addWidget(self.line, 1)
        foot = QHBoxLayout()
        self.caption = QLabel(tt(caption))
        self.aside = QLabel("")
        self.aside.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        foot.addWidget(self.caption)
        foot.addStretch(1)
        foot.addWidget(self.aside)
        box.addLayout(foot)

    def restyle(self) -> None:
        self.setStyleSheet(f"#numbersCard {{ background: transparent; border: none; }}"
                           f"#numbersBar {{ background: {theme.PANE_TITLE}; border: none; border-bottom: 1px solid"
                           f" {theme.PANE_LINE}; }}"
                           f"#numbersRow {{ background: transparent; border: none; border-bottom: 1px solid"
                           f" {theme.PANE_LINE}; }}")
        self.title.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; font-weight: 800; font-size: {theme.SECTION_TITLE_PX - 1}px;"
                                 " background: transparent;")
        for quiet in (self.note, self.caption, self.aside):
            quiet.setStyleSheet(f"color: {theme.MUTED}; background: transparent;")
        for label in self.labels.values():
            label.setStyleSheet(f"color: {theme.TEXT}; background: transparent;")


PLACE_COLUMNS = ("Place", "Sent / Dropped", "Send Buffer", "Waiting on Network", "Bitrate", "Data Written")
COLUMN_WIDTHS = (120, 90, 140, 130, 100)  # the numbers columns, so the head and the rows line up
EDGE = 22  # (0.8 flat) one left edge: the bars' words, the rows and the foot
BAR_TALL, ROW_TALL = 40, 38


class _PlaceRow(QFrame):
    def __init__(self):
        super().__init__()
        self.setObjectName("placeRow")
        self.setFixedHeight(40)
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(10)
        self.logo = QLabel()
        self.logo.setFixedSize(24, 24)
        self.name = QLabel("")
        row.addWidget(self.logo)
        row.addWidget(self.name, 1)
        self.cells: list[_Value] = []
        for width in COLUMN_WIDTHS:
            cell = _Value("")
            cell.setFixedWidth(width)
            cell.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            row.addWidget(cell)
            self.cells.append(cell)

    last = False  # the table's last row: the foot's line is under it already

    def set_last(self, on: bool) -> None:
        if on != self.last:
            self.last = on
            self.restyle()

    def restyle(self) -> None:
        # (0.8 flat) a flat line split from the next by a hairline, no card
        under = "none" if self.last else f"1px solid {theme.PANE_LINE}"
        self.setStyleSheet(f"#placeRow {{ background: transparent; border: none; border-bottom: {under}; }}")
        self.name.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; font-weight: 800; background: transparent;")


class StatsPanel(QWidget):
    """The inside of the All the Numbers card. refresh() fills it; remember() keeps the two lines going."""

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.cpu_history: deque[float] = deque(maxlen=HISTORY_S // 2)  # the meter reads every 2 s
        self.frame_history: deque[float] = deque(maxlen=HISTORY_S)
        self.on_close = None  # set by the card
        self.on_garden_check = None  # set by the window: opens Garden Check
        self.text_now = ""  # the numbers as Copy Numbers copies them
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)  # (0.8 flat) areas split by lines, edge to edge
        # Header: dot, title, the status pill, how often it refreshes, the red Close.
        self.head_bar = QFrame()
        self.head_bar.setObjectName("statsHead")
        head = QHBoxLayout(self.head_bar)
        head.setContentsMargins(EDGE, 12, 16, 12)
        head.setSpacing(12)
        self.dot = QLabel()
        self.dot.setFixedSize(12, 12)
        self.heading = QLabel(tt("All the Numbers"))
        self.status = QLabel("")
        self.status.setObjectName("statsStatus")
        self.refreshes = QLabel(tr("Refreshes once a second."))  # (Petal) hints are sentences
        self.close_button = QPushButton()
        theme.make_cross(self.close_button, 30, red=True)
        self.close_button.setToolTip(tt("Close"))
        self.close_button.clicked.connect(lambda: self.on_close() if self.on_close else None)
        for w in (self.dot, self.heading, self.status, self.refreshes):
            head.addWidget(w, 0, Qt.AlignmentFlag.AlignVCenter)
        head.addStretch(1)
        head.addWidget(self.close_button, 0, Qt.AlignmentFlag.AlignVCenter)
        outer.addWidget(self.head_bar)
        cards = QHBoxLayout()
        cards.setSpacing(0)
        self.pc = _NumbersCard("This Mac" if MAC else "This PC",
                               ["SprigCast CPU", "SprigCast Memory", "Free Space for Recordings", "GPU → CPU Copies"],
                               "CPU, Last 30 Seconds", theme.JOB_HUES["info"])
        self.pc.note.setText(tt("SprigCast Only"))
        self.pc.line.floor = 10.0
        self.pc.line.points = HISTORY_S // 2
        self.picture = _NumbersCard("Picture", ["Render", "Late Render Ticks", "Encoding per Frame", "Previews"],
                                    "Time per Frame, Last 30 Seconds", theme.ACCENT)
        cards.addWidget(self.pc, 1)
        self.split = QFrame()  # the line between the two
        self.split.setFixedWidth(1)
        cards.addWidget(self.split)
        cards.addWidget(self.picture, 1)
        outer.addLayout(cards)
        # Each Place
        self.places = QFrame()
        self.places.setObjectName("placesCard")
        pbox = QVBoxLayout(self.places)
        pbox.setContentsMargins(0, 0, 0, 0)
        pbox.setSpacing(0)
        self.places_title = QLabel(tt("Each Place"))
        self.places_title.setFixedHeight(BAR_TALL)
        self.places_title.setIndent(0)  # (a label with a border indents 4 px: one left edge with the bars beside)
        pbox.addWidget(self.places_title)
        table = QVBoxLayout()
        table.setContentsMargins(EDGE, 0, EDGE, 0)
        table.setSpacing(0)
        pbox.addLayout(table)
        self.columns = _PlaceRow()
        self.columns.setObjectName("placeHead")
        self.columns.setFixedHeight(30)
        self.columns.logo.hide()
        self.columns.name.setText(tt(PLACE_COLUMNS[0]))
        for cell, name in zip(self.columns.cells, PLACE_COLUMNS[1:]):
            cell.setText(tt(name))
        table.addWidget(self.columns)
        self.rows_box = QVBoxLayout()
        self.rows_box.setSpacing(0)
        table.addLayout(self.rows_box)
        self.rows: list[_PlaceRow] = []
        self.none = QLabel(tt("Not Streaming or Recording"))
        self.none.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.none.setFixedHeight(40)
        table.addWidget(self.none)
        outer.addWidget(self.places)
        # Footer: a bar with a line over it
        self.foot_bar = QFrame()
        self.foot_bar.setObjectName("statsFoot")
        foot = QHBoxLayout(self.foot_bar)
        foot.setContentsMargins(EDGE, 12, 16, 12)
        foot.setSpacing(10)
        self.hint = QLabel(tr("Ctrl+Shift+S opens this. Draws only while open."))
        self.copy = QPushButton(tt("Copy Numbers"))
        self.copy.setToolTip(tr("Every number here as text, to paste into a report"))
        self.copy.clicked.connect(self.copy_numbers)
        self.garden = QPushButton(tt("Open Garden Check"))
        self.garden.setToolTip(tr("Garden Check: what to change, and how the last streams went"))
        self.garden.clicked.connect(lambda: self.on_garden_check() if self.on_garden_check else None)
        foot.addWidget(self.hint, 1)
        foot.addWidget(self.copy)
        foot.addWidget(self.garden)
        outer.addWidget(self.foot_bar)
        self.restyle()

    # The window ---------------------------------------------------------------------------------------------

    def remember(self, cpu: float | None = None, frame_ms: float | None = None) -> None:
        """One more point on the lines (the meter's SprigCast CPU every 2 s, the engine's frame time every second).
        Kept while closed so the lines are full when it opens; nothing is drawn."""
        if cpu is not None:
            self.cpu_history.append(float(cpu))
        if frame_ms is not None:
            self.frame_history.append(float(frame_ms))

    def restyle(self) -> None:
        """Colours for the theme in use: when it opens, so a theme change since is followed."""
        self.heading.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; font-weight: 800; font-size: 20px;"
                                   " background: transparent;")
        self.status.setStyleSheet(f"#statsStatus {{ color: {theme.TEXT_BRIGHT}; font-weight: 800; background: "
                                  f"{theme.RAISED}; border: 1px solid {theme.SECTION_EDGE}; border-radius: 12px;"
                                  " padding: 3px 12px; }")
        for quiet in (self.refreshes, self.hint, self.none):
            quiet.setStyleSheet(f"color: {theme.MUTED}; background: transparent;")
        for card in (self.pc, self.picture):
            card.restyle()
        self.pc.line.colour = theme.JOB_HUES["info"]
        self.picture.line.colour = theme.ACCENT
        line = theme.PANE_LINE
        self.head_bar.setStyleSheet(f"#statsHead {{ background: transparent; border: none; border-bottom: 1px solid {line}; }}")
        self.foot_bar.setStyleSheet(f"#statsFoot {{ background: transparent; border: none; border-top: 1px solid {line}; }}")
        self.split.setStyleSheet(f"background: {line}; border: none;")
        self.places.setStyleSheet(f"#placesCard {{ background: transparent; border: none; border-top: 1px solid {line}; }}")
        self.places_title.setStyleSheet(f"background: {theme.PANE_TITLE}; color: {theme.TEXT_BRIGHT}; font-weight: 800;"
                                        f" font-size: {theme.SECTION_TITLE_PX - 1}px; padding: 0px {EDGE}px;"
                                        f" border: none; border-bottom: 1px solid {line};")
        self.columns.setStyleSheet(f"#placeHead {{ background: transparent; border: none; border-bottom: 1px solid {line}; }}")
        self.columns.name.setStyleSheet(f"color: {theme.MUTED}; font-weight: 700; background: transparent;")
        for cell in self.columns.cells:
            cell.setStyleSheet(f"color: {theme.MUTED}; font-weight: 700; background: transparent;")
        for row in self.rows:
            row.restyle()
        self.copy.setStyleSheet(theme.button_style(radius=17, padding="8px 18px") + theme.CANCEL_COLORS)
        self.garden.setStyleSheet(theme.button_style(radius=17, padding="8px 18px") + theme.INFO_COLORS)

    def refresh(self, engine_stats, outputs: list, recordings_folder: Path, resources: dict | None = None,
                word: str = "Smooth", clock: str = "", canvas=None, drawing_fps: int = 60) -> None:
        """engine_stats: the last Stats event (or None). outputs: (label, Recorder or Streamer[, service]).
        resources: the window's meter sample (SprigCast with its helpers). word: the status word (Smooth, Busy,
        Struggling). clock: "Live 1:24:08" or "Recording 0:12:00", "" offline. canvas: the main canvas."""
        lines = [f"SprigCast {tt('All the Numbers')}"]
        # Header
        level = {"Busy": "watch", "Struggling": "bad"}.get(word, "good")
        colour = {"watch": _watch(), "bad": theme.BAD}.get(level, _good())
        from sprigcast.app import status_mark

        status_mark.show(self.dot, level, colour, 12)
        self.status.setText(" · ".join(x for x in (tt(word), clock) if x) or tt(word))
        lines.append(" · ".join(x for x in (word, clock) if x))
        # This PC
        resources = resources or {}
        pc = self.pc.values
        cpu = resources.get("cpu")
        if cpu is not None:
            pc["SprigCast CPU"].say(tr("{value}%", value=format(cpu, ".0f")),
                                    tip=tr("SprigCast and its helpers, as a share of the whole Mac" if MAC else
                                           "SprigCast and its helpers, as a share of the whole PC"))
            from sprigcast.app.resources import memory_tip

            pc["SprigCast Memory"].say(_gb(resources.get("ram_mb", 0.0), 1024), tip=memory_tip(resources))
        else:
            pc["SprigCast CPU"].say("—", theme.MUTED)
            pc["SprigCast Memory"].say("—", theme.MUTED)
        whole = psutil.cpu_percent() if psutil else None  # since the last call (the last refresh): cheap
        self.pc.aside.setText(tt("Whole Mac {value}%" if MAC else "Whole PC {value}%", value=format(whole, ".0f"))
                              if whole is not None else "")
        free = None
        try:
            folder = recordings_folder if recordings_folder.exists() else Path(recordings_folder.anchor or Path.home())
            free = shutil.disk_usage(folder).free / 2**30  # GB as File Explorer counts them (GiB)
        except (OSError, ValueError):
            pass
        if free is not None:
            pc["Free Space for Recordings"].say(tr("{free} GB", free=format(free, ".0f" if free >= 10 else ".1f")),
                                                _watch() if free < 10 else "", tip=str(recordings_folder))
        else:
            pc["Free Space for Recordings"].say("—", theme.MUTED)
        readbacks = getattr(engine_stats, "readbacks", 0) if engine_stats is not None else None
        if getattr(self, "_no_card", None) is None:
            from sprigcast.render.native_bridge import _software_here

            self._no_card = _software_here()  # (Lichen, 0.7-3) no graphics card: nothing is copied from one
            for part in (self.pc.labels["GPU → CPU Copies"], pc["GPU → CPU Copies"]):
                part.setVisible(not self._no_card)
        if self._no_card:
            pc = {k: v for k, v in pc.items() if k != "GPU → CPU Copies"}
        elif readbacks is not None:
            pc["GPU → CPU Copies"].say(tr("{value} a Second", value=format(readbacks, ".0f")), _good(),
                                       tip=tr("Pictures copied from the graphics card: the previews you can see "
                                              "and the outputs"))
        else:
            pc["GPU → CPU Copies"].say("—", theme.MUTED)
        self.pc.line.set_values(self.cpu_history)
        lines += [f"{self.pc.title.text()}:"] + [f"  {self.pc.labels[k].text()}: {v.text()}" for k, v in pc.items()]
        if self.pc.aside.text():
            lines.append(f"  {self.pc.aside.text()}")
        # Picture
        if canvas is not None:
            self.picture.note.setText(f"{canvas.width}×{canvas.height} · {drawing_fps} fps")
        budget = 1000 / max(1, drawing_fps)
        pic = self.picture.values
        if engine_stats is not None:
            slow = engine_stats.render_ms > budget
            pic["Render"].say(tr("{value} ms of {value2}", value=format(engine_stats.render_ms, ".1f"),
                                 value2=format(budget, ".1f")), _watch() if slow else "",
                              tip=tr("{fps} fps: the time to draw every canvas once, of the time one frame has",
                                     fps=format(engine_stats.fps, ".0f")))
            late = int(engine_stats.dropped_ticks)
            pic["Late Render Ticks"].say(_grouped(late), _watch() if late else _good(),
                                         tip=tr("Frames the drawing fell a whole frame behind, since SprigCast opened"))
            eased = int(getattr(engine_stats, "preview_fps", 0) or 0)
            pic["Previews"].say(tr("Eased to {fps} a Second", fps=eased) if eased else tt("Full Speed"),
                                tip=tr("Previews slowed so the stream and the recording keep every frame") if eased
                                else "")
        else:
            for name in ("Render", "Late Render Ticks", "Previews"):
                pic[name].say("—", theme.MUTED, tip=tr("Starting Preview…"))
        encodes = []
        for entry in outputs:
            try:
                encodes.append((entry[1].stats()["encode_ms"], entry[0]))
            except Exception:  # noqa: BLE001 (an output that just ended)
                continue
        if encodes:
            worst, who = max(encodes)
            pic["Encoding per Frame"].say(tr("{value} ms", value=format(worst, ".1f")),
                                          _watch() if worst > 0.6 * budget else "",
                                          tip=(tr("The slowest output: {name}", name=who) + " · " if len(encodes) > 1 else "")
                                          + tr("On average, since it started"))
        else:
            pic["Encoding per Frame"].say("—", theme.MUTED, tip=tr("Only while streaming or recording"))
        self.picture.line.set_values(self.frame_history, budget)
        self.picture.aside.setText(tr("Dashed: {value} ms a Frame", value=format(budget, ".1f")))
        lines += [f"{self.picture.title.text()} {self.picture.note.text()}:"]
        lines += [f"  {self.picture.labels[k].text()}: {v.text()}" for k, v in pic.items()]
        # Each Place
        lines.append(f"{tt('Each Place')}:")
        self._fill_places(outputs, lines)
        self.text_now = "\n".join(lines)

    def _fill_places(self, outputs: list, lines: list[str]) -> None:
        from sprigcast.app import icons, platform_logos

        while len(self.rows) < len(outputs):
            row = _PlaceRow()
            row.restyle()
            self.rows_box.addWidget(row)
            self.rows.append(row)
        for i, row in enumerate(self.rows):
            row.setVisible(i < len(outputs))
            row.set_last(i == len(outputs) - 1)
        self.none.setVisible(not outputs)
        self.columns.setVisible(bool(outputs))  # no heads over nothing
        if not outputs:
            lines.append(f"  {self.none.text()}")
        for row, entry in zip(self.rows, outputs):
            label, job = entry[0], entry[1]
            service = entry[2] if len(entry) > 2 else None
            recording = service is None and label.startswith(("Recording", tt("Recording")))
            try:
                st = job.stats()
            except Exception:  # noqa: BLE001
                continue
            ratio = max(2.0, row.devicePixelRatioF())
            if recording:
                row.logo.setPixmap(icons.tile_pixmap("record", "red", 24, ratio))
            else:
                row.logo.setPixmap(platform_logos.tile(service, 24, letters=(label[:1] or "?").upper(),
                                                       ratio=ratio))
            row.name.setText(label)
            row.name.setToolTip(tr("{value} at {value2} fps", value=st["size"], value2=st["fps"]))
            sent, dropped, pct = st["frames"], st["dropped"], st["dropped_pct"]
            drop_colour = _good() if not dropped else (_watch() if pct <= 1 else theme.BAD)
            row.cells[0].setTextFormat(Qt.TextFormat.RichText)
            row.cells[0].say(f"{_grouped(sent)} / <span style='color:{drop_colour}'>{_grouped(dropped)}</span>",
                             tip=tr("Since it started: {value}% of the frames dropped", value=format(pct, ".1f")))
            if recording:
                row.cells[1].say("—", theme.MUTED, tip=tr("A recording has no send buffer"))
            else:
                backlog = st.get("backlog_s", 0.0)
                row.cells[1].say(tr("{value} s", value=format(backlog, ".1f")), _watch() if backlog > 1.0 else "",
                                 tip=tr("Waiting to upload"))
            wait, stall = st["network_pct"], st["longest_stall_s"]
            # a recording waits on the disk, not the network: said in its cell, so the column never misleads
            row.cells[2].say(tr("{value}% Disk", value=format(wait, ".0f")) if recording
                             else tr("{value}%", value=format(wait, ".0f")),
                             _watch() if stall > 1.0 or wait >= 3 else "",
                             tip=tr("Waiting on the disk" if recording else "Waiting on the network")
                             + " " + tr("since it started") + " · " + tr("longest {value} s", value=format(stall, ".2f")))
            pilot = getattr(job, "autopilot", None)
            kbps = None
            try:
                kbps = job.measure_kbps()
            except Exception:  # noqa: BLE001 (an output without its own measure)
                pass
            if pilot is not None:
                row.cells[3].say(tr("Auto-Pilot {value}", value=_grouped(pilot.current_kbps)),
                                 _watch() if pilot.lowered else "",
                                 tip=tr("{value} of {value2} kbps", value=_grouped(pilot.current_kbps),
                                        value2=_grouped(pilot.target_kbps))
                                 + (", " + tr("lowered {value}×", value=pilot.steps_down) if pilot.steps_down else ""))
            elif kbps:
                row.cells[3].say(tr("{value} kbps", value=_grouped(kbps)), tip=tr("Over the last few seconds"))
            else:
                row.cells[3].say("—", theme.MUTED)
            row.cells[4].say(_gb(st["megabytes"]))
            lines.append(f"  {label} ({st['size']} at {st['fps']} fps): " + ", ".join(
                f"{tt(name)} {cell.text() if i else f'{_grouped(sent)} / {_grouped(dropped)}'}"
                for i, (name, cell) in enumerate(zip(PLACE_COLUMNS[1:], row.cells))))

    def copy_numbers(self) -> None:
        QGuiApplication.clipboard().setText(self.text_now)
        self.copy.setText(tt("Copied"))
        QTimer.singleShot(1500, self.copy, lambda: self.copy.setText(tt("Copy Numbers")))  # (gone with the button)

    def fit(self, room_width: int | None, room_height: int | None = None) -> None:
        """The card's size for the screen: WIDE, or what a small screen has room for; on a short screen (1024x768,
        1366x768 with a taskbar) the two lines are lower, so the card never runs past the screen."""
        width = WIDE if room_width is None else max(860, min(WIDE, room_width - 32))
        self.setFixedWidth(width - 2)
        self.refreshes.setVisible(width >= 760)
        short = room_height is not None and room_height < 860
        for card in (self.pc, self.picture):
            card.line.setMinimumHeight(56 if short else 96)
            card.line.setMaximumHeight(56 if short else 16777215)


class StatsStrip(QWidget):
    """The slim line along the bottom: render speed and what SprigCast uses. Click it (or Ctrl+Shift+S)
    for every number, in a card that opens above it and closes when you click anywhere else."""

    def __init__(self, render: QLabel, usage: QLabel, panel: StatsPanel, parent: QWidget | None = None):
        super().__init__(parent)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip(tr("Click for all the numbers (Ctrl+Shift+S)"))
        row = QHBoxLayout(self)
        row.setContentsMargins(8, 0, 4, 0)
        row.setSpacing(14)
        for label in (render, usage):
            label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
            row.addWidget(label)
        self.more = QLabel("▴")
        self.more.setStyleSheet(f"color: {theme.MUTED};")
        row.addWidget(self.more)
        self.panel = panel
        self.card = QFrame(self, Qt.WindowType.Popup)
        self.card.setObjectName("statsCard")
        inner = QVBoxLayout(self.card)
        inner.setContentsMargins(1, 1, 1, 6)  # (0.8 flat) the panel's bars and lines reach the card's edge
        inner.addWidget(panel)
        panel.on_close = self.card.hide
        self.on_open = None  # set by the window: fill the numbers before the card shows
        # Version 1: the strip itself is gone with the status bar; the card opens under this widget (the status
        # pill, or the header in Build), right-aligned, when the window gives one.
        self.anchor = None

    def is_open(self) -> bool:
        return self.card.isVisible()

    def toggle(self) -> None:
        if self.card.isVisible():
            self.card.hide()
            return
        from sprigcast.app.card import screen_room

        self.card.setStyleSheet(f"#statsCard {{ background: {theme.PANEL}; border: 1px solid {theme.EDGE_STRONG};"
                                " border-radius: 16px; }")
        self.panel.restyle()
        under = self.anchor() if callable(self.anchor) else None
        room = screen_room(under if under is not None else self)
        self.panel.fit(room.width() if room is not None else None, room.height() if room is not None else None)
        if self.on_open is not None:
            self.on_open()
        self.card.adjustSize()
        if under is not None:
            # centred under the status pill (it sits in the middle of the header), then kept on the screen
            corner = under.mapToGlobal(under.rect().bottomLeft())
            x, y = corner.x() + (under.width() - self.card.width()) // 2, corner.y() + 8
        else:
            corner = self.mapToGlobal(self.rect().topRight())
            x, y = corner.x() - self.card.width(), corner.y() - self.card.height() - 8
        if room is not None:  # wholly on the screen
            x = max(room.left() + 8, min(x, room.right() - self.card.width() - 8))
            y = max(room.top() + 8, min(y, room.bottom() - self.card.height() - 8))
        self.card.move(x, y)
        self.card.show()

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802 (Qt naming)
        if event.button() == Qt.MouseButton.LeftButton:
            self.toggle()
