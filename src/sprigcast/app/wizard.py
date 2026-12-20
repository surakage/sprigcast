"""The Optimize for this PC wizard: what you use SprigCast for, a quick check of the PC, then suggestions.

Offered once at first start and any time from Settings → Optimize for this PC (or the command palette).
The checks and suggestions themselves live in app/optimize.py; this is only the window around them.
"""

from __future__ import annotations

import logging
import queue
import threading

from PySide6.QtCore import QPointF, QRect, QRectF, QSize, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPen
from PySide6.QtWidgets import (
    QDoubleSpinBox,
    QFrame,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QStackedWidget,
    QStyledItemDelegate,
    QVBoxLayout,
    QWidget,
)

from sprigcast.app import optimize, theme
from sprigcast.app.card import CardWindow
from sprigcast.core.lang import machine_words, tr, tt

log = logging.getLogger(__name__)
from sprigcast.core.scene import SceneCollection

TITLE_STYLE = f"font-size: 15pt; font-weight: 800; color: {theme.TEXT_BRIGHT};"
KICKER_STYLE = f"color: {theme.LABEL}; font-size: 10pt; font-weight: 700;"  # the small line above a title


# The upload box: a rounded field like Settings' (the plain spin box was the last square input here, user
# 2026-11-19). No arrow buttons: type, scroll or use the arrow keys.
UPLOAD_FIELD_STYLE = (
    f"QDoubleSpinBox {{ background: {theme.FIELD}; color: {theme.TEXT}; border: 1px solid {theme.FIELD_EDGE};"
    f" border-radius: 13px; padding: 6px 14px; min-height: 16px; }}"
    f"QDoubleSpinBox:hover {{ border-color: {theme.BUTTON_EDGE_HOVER}; }}"
    f"QDoubleSpinBox:focus {{ border-color: {theme.ACCENT}; }}"
    "QDoubleSpinBox::up-button, QDoubleSpinBox::down-button { subcontrol-origin: margin; width: 0px; height: 0px;"
    " border: none; }"
)
LIST_STYLE = (f"QListWidget {{ background: {theme.SECTION}; border: 1px solid {theme.SECTION_EDGE};"
              f" border-radius: 16px; padding: 8px; }}"
              "QListWidget::item { padding: 5px 6px; border: none; background: transparent; }")


def _label(text: str, style: str = "") -> QLabel:
    label = QLabel(tr(text))
    label.setWordWrap(True)
    if style:
        label.setStyleSheet(style)
    return label


def _room_colour(pct: int | None) -> str:
    if pct is None:
        return theme.MUTED
    from sprigcast.app.optimize import GREEN_PCT

    return theme.ACCENT if pct <= GREEN_PCT else theme.WARN if pct <= 85 else theme.BAD


class LeafChoice(QPushButton):
    """A yes/no choice drawn as a card with a leaf: an outline when off, a filled green leaf when on.

    Checkable like a QCheckBox (isChecked, setChecked, toggled), with a title and a line explaining it.
    """

    HEIGHT = 64

    def __init__(self, title: str, detail: str):
        super().__init__()
        self.title, self.detail = title, detail
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAccessibleName(tr(title))
        self.setAccessibleDescription(detail)
        self.setToolTip(tr(detail))
        self._height = 0
        self._set_height(self.HEIGHT)

    def _set_height(self, height: int) -> None:
        if height == self._height:
            return
        self._height = height
        # Sized in the style sheet too: the app's QPushButton rule would otherwise shrink it to a text button
        self.setStyleSheet(f"QPushButton {{ background: transparent; border: none; padding: 0;"
                           f" min-height: {height}px; max-height: {height}px; }}")
        self.updateGeometry()

    def _fonts(self) -> tuple[QFont, QFont]:
        title = QFont(self.font())
        title.setBold(True)
        detail = QFont(self.font())
        if detail.pointSizeF() > 0:
            detail.setPointSizeF(detail.pointSizeF() * 0.9)
        return title, detail

    def _needed(self, width: int) -> int:
        """Tall enough for the title and every line of the explanation at this width: with Linux's larger fonts
        a fixed 64 cut the bottom off each explanation's second line (Ubuntu test PC, row 86)."""
        title, detail = self._fonts()
        room = max(40, width - 2 - 76)
        lines = QFontMetrics(detail).boundingRect(0, 0, room, 10_000, Qt.TextFlag.TextWordWrap, tr(self.detail))
        return max(self.HEIGHT, 1 + 10 + max(20, QFontMetrics(title).height()) + lines.height() + 6)

    def sizeHint(self) -> QSize:
        return QSize(420, self._height)

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._set_height(self._needed(self.width()))

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        on, enabled = self.isChecked(), self.isEnabled()
        p.setPen(QPen(QColor(theme.ACCENT if on and enabled else theme.EDGE_STRONG), 1.2))
        p.setBrush(QColor(theme.SELECT_BG if on and enabled else theme.RAISED_HOVER if self.underMouse()
                          else theme.CARD))
        p.drawRoundedRect(r, 14, 14)
        # The tick box, the same leaf-cut box as every QCheckBox
        cx, cy, size = r.left() + 32, r.center().y(), 22
        theme.paint_tick_box(p, QRectF(cx - size / 2, cy - size / 2, size, size), on, enabled)
        # Title and explanation
        text_left = r.left() + 62
        title, detail = self._fonts()
        title_h = max(20, QFontMetrics(title).height())
        p.setFont(title)
        p.setPen(QColor(theme.TEXT_BRIGHT if enabled else theme.MUTED))
        p.drawText(QRectF(text_left, r.top() + 10, r.width() - 76, title_h),
                   Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, tr(self.title))
        p.setFont(detail)
        p.setPen(QColor(theme.MUTED))
        p.drawText(QRectF(text_left, r.top() + 10 + title_h, r.width() - 76, r.height() - 14 - title_h),
                   Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop | Qt.TextFlag.TextWordWrap, tr(self.detail))


class StageButton(QPushButton):
    """One Seed-to-Bloom stage: a leaf that grows with the stage, its name and its size and fps."""

    def __init__(self, index: int, name: str, step: tuple[int, int]):
        super().__init__()
        self.index, self.name, self.step = index, name, step
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMinimumWidth(90)
        self.setAccessibleName(tr("{name}: {value}", name=name, value=optimize.step_text(step)))
        self.reached = False  # at or below the chosen stage: drawn in green
        self.suggested = False
        # Sized in the style sheet too: the app's QPushButton rule would otherwise shrink it to a text button
        self.setStyleSheet("QPushButton { background: transparent; border: none; padding: 0;"
                           " min-height: 108px; max-height: 108px; }")
        self.setFixedHeight(108)  # the layout keeps it too: squeezed, the names ran into Lighter and Sharper

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect()).adjusted(2, 2, -2, -2)
        on = self.isChecked()
        if on:
            p.setPen(QPen(QColor(theme.ACCENT), 1.2))
            p.setBrush(QColor(theme.SELECT_BG))
            p.drawRoundedRect(r, 12, 12)
        elif self.underMouse():
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(theme.RAISED))
            p.drawRoundedRect(r, 12, 12)
        colour = QColor(theme.SELECT_TEXT if on else theme.ACCENT if self.reached else "#5d6b64")
        size = 18 + self.index * 5  # the leaf grows stage by stage
        cx, base = r.center().x(), r.top() + 14 + 42
        p.setPen(QPen(colour, 1.8, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.drawLine(QPointF(cx, base), QPointF(cx, base - size * 0.45))
        # A sprout: one leaf up and to the right, and from the second stage on a smaller one to the left
        theme.paint_leaf(p, QRectF(cx, base - size * 1.15, size * 0.6, size * 0.7), False, colour, width=1.8)
        if self.index:
            theme.paint_leaf(p, QRectF(cx - size * 0.45, base - size * 0.72, size * 0.45, size * 0.47), False,
                             colour, width=1.8, mirror=True)
        font = p.font()
        font.setBold(True)
        p.setFont(font)
        p.setPen(colour)
        p.drawText(QRectF(r.left(), base + 4, r.width(), 18), Qt.AlignmentFlag.AlignCenter, self.name)
        font.setBold(False)
        font.setPointSizeF(font.pointSizeF() * 0.85)
        p.setFont(font)
        p.setPen(QColor(theme.MUTED))
        short, fps = self.step
        text = f"{short}p · {fps}" + ("  ★" if self.suggested else "")
        p.drawText(QRectF(r.left(), base + 22, r.width(), 16), Qt.AlignmentFlag.AlignCenter, tr(text))


class Gauge(QWidget):
    """A half-ring that fills with how much of something a quality takes: green, yellow when tight, red."""

    def __init__(self, title: str):
        super().__init__()
        self.title, self.pct, self.caption = tr(title), None, ""  # "Mac room used" on a Mac (Maple, build 21)
        self.setMinimumSize(QSize(200, 136))
        self.setFixedHeight(136)

    def set(self, pct: int | None, caption: str) -> None:
        self.pct, self.caption = pct, caption
        self.setAccessibleName(tr("{title}: {caption}", title=self.title, caption=caption))
        self.update()

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w = self.width()
        radius = min(w / 2 - 14, 68)
        box = QRectF(w / 2 - radius, 10, radius * 2, radius * 2)
        pen = QPen(QColor(theme.RAISED), 12, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
        p.setPen(pen)
        p.drawArc(box, 180 * 16, -180 * 16)
        if self.pct is not None:
            pen.setColor(QColor(_room_colour(self.pct)))
            p.setPen(pen)
            p.drawArc(box, 180 * 16, int(-180 * 16 * min(self.pct, 100) / 100))
        font = p.font()
        font.setPointSizeF(font.pointSizeF() * 1.7)
        font.setBold(True)
        p.setFont(font)
        p.setPen(QColor(theme.TEXT_BRIGHT))
        big = "?" if self.pct is None else f"{self.pct}%"
        p.drawText(QRectF(0, 10 + radius - 30, w, 34), Qt.AlignmentFlag.AlignCenter, tr(big))
        font.setPointSizeF(font.pointSizeF() / 1.7)
        font.setBold(False)
        p.setFont(font)
        p.setPen(QColor(theme.MUTED))
        p.drawText(QRectF(0, 10 + radius + 10, w, 18), Qt.AlignmentFlag.AlignCenter, tr(self.title))
        p.drawText(QRectF(0, 10 + radius + 28, w, 18), Qt.AlignmentFlag.AlignCenter, tr(self.caption))




def _chip(text: str, colour: str) -> QLabel:
    """A fact as a raised pill (V1 look): a coloured dot and the words, bright and 600 weight, never faded."""
    chip = QLabel(f"<span style='color:{colour}'>●</span>&nbsp; {text}")
    chip.setObjectName("optimizeChip")
    chip.setStyleSheet(f"#optimizeChip {{ background: {theme.RAISED}; border: 1px solid {theme.EDGE};"
                       f" border-radius: 14px; padding: 6px 14px; color: {theme.TEXT_BRIGHT}; font-weight: 600; }}")
    return chip


def _chips_box() -> tuple[QWidget, "FlowLayout"]:
    """Chips that wrap to the window's width: three to a grid row ran a long processor name past the edge and
    cut the chips and the second gauge off (user's PC, 2026-12-03)."""
    from sprigcast.app.live_panel import FlowLayout

    holder = QWidget()
    flow = FlowLayout(holder, spacing=8)
    flow.setContentsMargins(0, 0, 0, 0)
    return holder, flow


def _clear(layout) -> None:
    while layout.count():
        item = layout.takeAt(0)
        if item.widget():
            item.widget().deleteLater()


class CheckRow(QStyledItemDelegate):
    """A row on "Checking your PC": a tile with a tick (done) or a clock (still checking), the check's name in
    bold and what it found under it, in the V1 look (the plain list read faint on Windows)."""

    TILE = 28

    def _lines(self, index) -> tuple[str, str, bool]:
        data = index.data(Qt.ItemDataRole.UserRole)
        if isinstance(data, tuple):
            return data
        return str(index.data() or ""), "", False

    def _fonts(self, option) -> tuple[QFont, QFont]:
        name = QFont(option.font)
        name.setWeight(QFont.Weight.Bold)
        found = QFont(option.font)
        found.setWeight(QFont.Weight.DemiBold)
        return name, found

    def _text_width(self, option) -> int:
        view = self.parent()
        width = view.viewport().width() if view is not None else option.rect.width()
        return max(120, width - self.TILE - 40)

    def sizeHint(self, option, index) -> QSize:  # noqa: N802
        label, result, _done = self._lines(index)
        width = self._text_width(option)
        key = (label, result, width, option.font.key())
        cache = self.__dict__.setdefault("_sizes", {})
        size = cache.get(key)
        if size is None:  # (Maple, Mac build 22: Optimize held 348 ms opening, each row measured over and over)
            name, found = self._fonts(option)
            height = QFontMetrics(name).height()
            if result:
                height += 2 + QFontMetrics(found).boundingRect(QRect(0, 0, width, 10_000),
                                                             Qt.TextFlag.TextWordWrap, result).height()
            if len(cache) > 200:
                cache.clear()
            size = cache[key] = QSize(width, max(self.TILE, height) + 16)
        return QSize(size)

    def paint(self, p: QPainter, option, index) -> None:
        from sprigcast.app import icons

        label, result, done = self._lines(index)
        name, found = self._fonts(option)
        r = option.rect
        p.save()
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        tile = QRectF(r.x() + 8, r.y() + 8, self.TILE, self.TILE)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(theme.ACCENT if done else theme.RAISED))
        p.drawRoundedRect(tile, 8, 8)
        if done:
            pen = QPen(QColor(theme.ACCENT_TEXT), 2.4)
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
            p.setPen(pen)
            c = tile.center()
            p.drawPolyline([QPointF(c.x() - 6, c.y() + 0.5), QPointF(c.x() - 1.5, c.y() + 5),
                            QPointF(c.x() + 6.5, c.y() - 5)])
        else:
            icons.paint_icon(p, tile.adjusted(6, 6, -6, -6), "clock", theme.LABEL)
        x = tile.right() + 14
        width = self._text_width(option)
        p.setFont(name)
        p.setPen(QColor(theme.TEXT_BRIGHT))
        line = QFontMetrics(name).height()
        p.drawText(QRectF(x, r.y() + 8, width, line), Qt.AlignmentFlag.AlignVCenter, label)
        if result:
            p.setFont(found)
            p.setPen(QColor(theme.LABEL))
            p.drawText(QRectF(x, r.y() + 10 + line, width, r.height() - line - 10),
                       int(Qt.TextFlag.TextWordWrap), result)
        p.restore()


def _check_on_worker(check: optimize.Check, profile: optimize.PcProfile, results: queue.Queue) -> None:
    """One check, on a worker. It holds no window: a worker holding one could free its Qt objects off the
    UI thread when the window closed first (heap corruption on Windows)."""
    try:
        result = check.run(profile)
    except Exception as exc:  # one failed check never stops the rest
        result = f"Couldn't check ({exc})"
    results.put((check, result))


def _upload_on_worker(check: optimize.Check, probe: optimize.PcProfile, results: queue.Queue) -> None:
    """Test again: the upload check alone, filling a profile of its own that comes back through the queue."""
    try:
        result = check.run(probe)
    except Exception as exc:
        result = f"Couldn't check ({exc})"
    results.put((probe, result))


SET_UP = "Optimize"  # the Paths menu's name for it (user 2026-12-01: one word; one feature, not two)
GROUP_ICONS = {"Video": "monitor", "Stream": "broadcast", "Recording": "record", "Encoder": "gear"}


def _rounded(value, places: int, unit: str = "") -> str:
    """A reading for the log, rounded with its unit (the graphics card showed as 12.857142857142858%); "not read"
    when there was none (not "not read%", Ubuntu build 37)."""
    return "not read" if value is None else f"{round(float(value), places)}{unit}"


class OptimizeWizard(CardWindow):
    """Three pages: Start, Checking, Suggestions. ``chosen`` holds the ticked changes after Apply."""

    def __init__(self, collection: SceneCollection, waiting_fps: dict[str, int] | None = None,
                 first_run: bool = False, parent: QWidget | None = None, run_in_thread: bool = True,
                 one_click: bool = False):
        # one_click (user 2026-12-01: Optimize and Auto setup are one thing): no questions. It checks the PC for
        # what this path does (its places, recording if it records) and shows what it sets and why (page 3);
        # Adjust opens the hands-on suggestions (page 2), Apply sets them; Cancel, × or Escape changes nothing.
        super().__init__("Optimize for this PC", parent, (680, 620))
        self.one_click = one_click
        self.setMinimumSize(640, 600)
        self.collection = collection
        self.waiting_fps = waiting_fps or {}
        self.run_in_thread = run_in_thread
        self.profile = optimize.PcProfile()
        self.loads = None  # callable: {draw_ms, fps, target, gpu} right now (the main window gives it)
        self._sampled = 0.0
        self.plan: optimize.Plan | None = None
        self.chosen: list[optimize.Change] = []
        self._results: queue.Queue = queue.Queue()
        self._rows: dict[str, QListWidgetItem] = {}
        self._labels: dict[str, str] = {}  # each check's label as shown for this run (Check.label_for)
        self._pending: list[optimize.Check] = []

        self.pages = QStackedWidget()
        self.pages.addWidget(self._start_page(first_run))
        self.pages.addWidget(self._check_page())
        # (Mikedog151, SC-LYWWRD: 4.5 s to open on a 4 GB PC that was paging) the suggestions and Auto setup's done
        # page are made when first needed, after the checks: opening shows only Checking (or Start)
        self._later_built = False
        self.pages.addWidget(QWidget())
        self.pages.addWidget(QWidget())

        self.back = QPushButton(tt("Back"))
        self.back.clicked.connect(self._back)
        self.cancel = QPushButton((tr("Not now") if first_run else tr("Cancel")))
        self.cancel.clicked.connect(self.reject)
        self.cancel.setStyleSheet(theme.CANCEL_COLORS)  # (user 2026-12-03) Cancel is slate
        for quiet in (self.back, self.cancel):
            quiet.setAutoDefault(False)  # only Apply is the green one: Cancel turned green once it had the focus
        self.go = QPushButton(tt("Check my PC"))
        self.go.setStyleSheet(theme.PRIMARY_STYLE)
        self.go.setDefault(True)
        self.go.clicked.connect(self._next)
        buttons = QHBoxLayout()
        buttons.addWidget(self.back)
        buttons.addStretch(1)
        buttons.addWidget(self.cancel)
        buttons.addWidget(self.go)
        root = QVBoxLayout(self.card)
        root.setContentsMargins(22, 20, 22, 18)
        root.setSpacing(14)
        # The pages scroll on a short screen instead of the window growing past it: on a 1600x900 all-in-one the
        # suggestions needed 895 px of an 860 px screen, so Windows put Apply under the taskbar (Mikedog151,
        # 2026-11-23, "Unable to set geometry ... OptimizeWizard").
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.scroll.setStyleSheet("QScrollArea { background: transparent; }")
        self.scroll.viewport().setStyleSheet("background: transparent")
        self.scroll.setWidget(self.pages)
        root.addWidget(self.scroll, 1)
        root.addLayout(buttons)
        self._timer = QTimer(self)
        self._timer.setInterval(100)
        self._timer.timeout.connect(self._poll)
        self._retest: queue.Queue = queue.Queue()
        self._retest_timer = QTimer(self)
        self._retest_timer.setInterval(100)
        self._retest_timer.timeout.connect(self._retest_poll)
        self._show_buttons()
        if one_click:
            self.wants_stream.setChecked(any(o.enabled and o.type == "stream" for o in collection.outputs))
            self.wants_record.setChecked(bool(collection.recording.canvases))
            if not (self.wants_stream.isChecked() or self.wants_record.isChecked()):
                self.wants_stream.setChecked(True)
            QTimer.singleShot(0, self.start_checks)

    # Pages -------------------------------------------------------------------------

    LATER = frozenset({"_spacer", "change_list", "chips", "details_button", "done_changes", "done_facts", "done_note",
                       "done_pc", "done_rows", "done_title", "done_upload", "done_why", "follows", "grow_label",
                       "headline", "notes", "pc_gauge", "stage_title", "stages", "test_again", "upload",
                       "upload_gauge", "upload_label", "upload_row"})

    def __getattr__(self, name: str):
        """A part of the suggestions or done page asked for before they're made: both are made then."""
        if name in OptimizeWizard.LATER and not self.__dict__.get("_later_built", True):
            self._build_later()
            return getattr(self, name)
        raise AttributeError(name)

    def _build_later(self) -> None:
        if self._later_built:
            return
        self._later_built = True
        for index, make in ((2, self._result_page), (3, self._done_page)):
            stand_in = self.pages.widget(index)
            self.pages.insertWidget(index, make())
            self.pages.removeWidget(stand_in)
            stand_in.deleteLater()


    def _start_page(self, first_run: bool) -> QWidget:
        page = QWidget()
        box = QVBoxLayout(page)
        box.setContentsMargins(0, 0, 0, 0)
        from sprigcast.app.empty import ArtPicture

        self.welcome_art = ArtPicture("welcome", 240 if first_run else 170)
        box.addWidget(self.welcome_art, 0, Qt.AlignmentFlag.AlignHCenter)
        box.addSpacing(4)
        box.addWidget(_label((tr("Welcome to SprigCast") if first_run else tr("Optimize for this PC")), TITLE_STYLE))
        box.addWidget(_label(tr("SprigCast checks your PC and suggests stream and recording settings that fit it. "
                             "Takes about 15 seconds. Nothing changes until you press Apply.")))
        box.addSpacing(8)
        # (user 2026-12-04 "break up the sections") the choices in their own titled card
        from sprigcast.app import card as cards

        uses, uses_box = cards.section("What Do You Use SprigCast For?", spacing=6)
        uses_box.addWidget(_label(tr("Tap a leaf to turn it on or off."), theme.MUTED_STYLE))
        box.addWidget(uses)
        self.wants_stream = LeafChoice(
            "Stream", "Go live on Twitch, YouTube and the rest. Picks a size, frame rate and bitrate each site "
            "takes and your upload can carry.")
        self.wants_record = LeafChoice(
            "Record and save replays", "Save videos and clips to this PC. They get more quality than a stream, "
            "since nothing is uploaded.")
        self.test_upload = LeafChoice(
            "Test my upload speed", "A hidden 8-second Twitch test stream (viewers never see it), or Cloudflare's "
            "speed test if Twitch isn't set up. Your past clean streams count too.")
        for check in (self.wants_stream, self.wants_record, self.test_upload):
            check.setChecked(True)
            uses_box.addWidget(check)
        self.wants_stream.toggled.connect(self.test_upload.setEnabled)
        for check in (self.wants_stream, self.wants_record):
            check.toggled.connect(self._show_buttons)
        box.addStretch(1)
        return page

    def _check_page(self) -> QWidget:
        page = QWidget()
        box = QVBoxLayout(page)
        box.setContentsMargins(0, 0, 0, 0)
        box.addWidget(_label(tr("Checking your PC…"), TITLE_STYLE))
        self.check_list = QListWidget()
        self.check_list.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.check_list.setSelectionMode(QListWidget.SelectionMode.NoSelection)
        self.check_list.setStyleSheet(LIST_STYLE)
        self.check_list.setItemDelegate(CheckRow(self.check_list))
        self.check_list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.check_list.setResizeMode(QListWidget.ResizeMode.Adjust)
        box.addSpacing(8)
        # (2026-12-04) the list card as tall as its rows, never stretched past the bottom of the page: stretched, its
        # lower edge ran off under the buttons and looked cut off
        self.check_list.setSizeAdjustPolicy(QListWidget.SizeAdjustPolicy.AdjustToContents)
        self.check_list.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Maximum)
        self.check_list.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        box.addWidget(self.check_list)
        box.addSpacing(8)
        self.progress = QProgressBar()
        self.progress.setTextVisible(False)
        self.progress.setMaximumHeight(6)
        box.addWidget(self.progress)
        box.addStretch(1)
        return page

    def _result_page(self) -> QWidget:
        page = QWidget()
        box = QVBoxLayout(page)
        box.setContentsMargins(0, 0, 0, 0)
        self.headline = _label("", f"color: {theme.LABEL};")
        # Upload speed: its own titled card, with the number to type over and the test to run again by hand.
        self.upload_row = QGroupBox(tt("Upload speed"))
        upload = QHBoxLayout(self.upload_row)
        upload.setSpacing(12)
        self.upload = QDoubleSpinBox()
        self.upload.setRange(0, 1000)
        self.upload.setDecimals(1)
        self.upload.setSuffix(" Mbps")
        self.upload.setSpecialValueText(tr("Not tested"))
        self.upload.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.upload.setStyleSheet(UPLOAD_FIELD_STYLE)
        self.upload.setFixedWidth(150)
        self.upload.setToolTip(tr("Change it to see what fits: a speed test site such as speedtest.net shows it."))
        self.upload.valueChanged.connect(self._upload_changed)
        upload.addWidget(self.upload)
        self.upload_label = QLabel("")
        self.upload_label.setStyleSheet(theme.MUTED_STYLE)
        upload.addWidget(self.upload_label, 1)
        self.test_again = QPushButton(tt("Test again"))
        self.test_again.setAutoDefault(False)
        self.test_again.setCursor(Qt.CursorShape.PointingHandCursor)
        self.test_again.setToolTip(tr("Measure the upload again now (about 20 seconds)"))
        self.test_again.clicked.connect(self.test_upload_again)
        upload.addWidget(self.test_again)

        intro = QVBoxLayout()
        intro.setSpacing(2)
        self.grow_label = _label("", KICKER_STYLE)
        intro.addWidget(self.grow_label)
        self.stage_title = _label("", TITLE_STYLE.replace("15pt", "20pt"))
        intro.addWidget(self.stage_title)
        intro.addWidget(self.headline)
        box.addLayout(intro)

        card = QFrame()
        card.setObjectName("qualityCard")
        card.setStyleSheet(f"#qualityCard {{ background: {theme.PANEL}; border: 1px solid {theme.EDGE};"
                           " border-radius: 12px; }")
        inner = QVBoxLayout(card)
        inner.setContentsMargins(12, 10, 12, 10)
        inner.setSpacing(4)
        row = QHBoxLayout()
        row.setSpacing(6)
        self.stages: list[StageButton] = []
        for index, (name, step) in enumerate(optimize.STAGES):
            button = StageButton(index, name, step)
            button.clicked.connect(lambda _=False, st=step: self._pick(st))
            row.addWidget(button)
            self.stages.append(button)
        inner.addLayout(row)
        ends = QHBoxLayout()
        ends.addWidget(_label(tr("Lighter"), f"color: {theme.MUTED}; font-size: 8pt;"))
        ends.addStretch(1)
        ends.addWidget(_label(tr("Sharper"), f"color: {theme.MUTED}; font-size: 8pt;"))
        inner.addLayout(ends)
        box.addWidget(card)

        gauges = QHBoxLayout()
        self.pc_gauge = Gauge("PC room used")
        self.upload_gauge = Gauge("Upload used")
        gauges.addWidget(self.pc_gauge)
        gauges.addWidget(self.upload_gauge)
        box.addLayout(gauges)

        chips, self.chips = _chips_box()
        box.addWidget(chips)
        box.addSpacing(8)
        box.addWidget(self.upload_row)
        box.addSpacing(4)
        self.follows = self.headline  # one line under the title says what fits this PC

        self.details_button = QPushButton(tt("Fine-tune each setting"))
        self.details_button.setCheckable(True)
        self.details_button.setAutoDefault(False)
        self.details_button.toggled.connect(self._toggle_details)
        details_row = QHBoxLayout()
        details_row.addWidget(self.details_button)
        details_row.addStretch(1)
        box.addLayout(details_row)
        self.change_list = QListWidget()
        self.change_list.setWordWrap(True)
        self.change_list.setSpacing(4)
        self.change_list.setSelectionMode(QListWidget.SelectionMode.NoSelection)
        self.change_list.setStyleSheet(LIST_STYLE)
        self.change_list.setMinimumHeight(150)
        self.change_list.setVisible(False)
        box.addWidget(self.change_list, 1)
        self.notes = _label("", f"{theme.NOTE_STYLE} padding: 8px 10px;")
        box.addWidget(self.notes)
        self._spacer = QWidget()
        box.addWidget(self._spacer, 1)
        return page

    def _toggle_details(self, shown: bool) -> None:
        self.change_list.setVisible(shown)
        self._spacer.setVisible(not shown)
        self._fit_height()

    def _fit_height(self) -> None:
        """The window is at least as tall as what it shows (the list of changes, a second row of places): at
        its starting height those squeezed the stages and gauges into each other."""
        room = self._room()
        if self.minimumHeight() > room:
            self.setMinimumHeight(room)
        if self.height() > room:
            self.resize(self.width(), room)
        if self.pages.currentIndex() != 2:
            return
        self.card.layout().activate()
        _, top, _, bottom = self.MARGINS
        # what the pages need shown whole, not what the scroll area around them can shrink to
        whole = self.pages.minimumSizeHint().height() - self.scroll.minimumSizeHint().height()
        needed = self.card.layout().minimumSize().height() + max(0, whole) + top + bottom
        wide, shown = self.scroll.width(), self.scroll.viewport().height()
        if wide > 0 and shown > 0:  # laid out: grow by what the pages lack at this width (no scroll bar once all fits)
            needed = max(needed, self.height() + self.pages.heightForWidth(wide) - shown)
        needed = min(needed, self._room())  # never taller than the screen: the pages scroll instead
        self.setMinimumHeight(max(min(600, self._room()), needed))
        if self.height() < self.minimumHeight():
            self.resize(self.width(), self.minimumHeight())

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        self._fit_height()  # on its screen now: a short one gets a shorter window

    def _room(self) -> int:
        """How tall the window can be on its screen."""
        screen = self.screen()
        return screen.availableGeometry().height() if screen is not None else 10_000

    # Flow ------------------------------------------------------------------------------

    def _back(self) -> None:
        page = self.pages.currentIndex()
        if page == 3:  # Adjust: the hands-on suggestions, as they were ticked
            self.pages.setCurrentIndex(2)
        elif page == 2 and self.one_click:  # back to what it sets, with any ticks changed
            self.chosen = self._ticked()
            self._fill_done()
            self.pages.setCurrentIndex(3)
        else:
            self.pages.setCurrentIndex(0)
        self._show_buttons()
        self._fit_height()

    def _show_buttons(self) -> None:
        page = self.pages.currentIndex()
        self.back.setVisible(page in (2, 3))
        self.back.setText(tr("Adjust") if page == 3 else tr("Back"))
        self.go.setVisible(page != 1)
        if page == 0:
            self.go.setText(tr("Check my PC"))
            self.go.setEnabled(self.wants_stream.isChecked() or self.wants_record.isChecked())
        elif page == 2:
            self.go.setText(tr("Apply"))
            self.go.setEnabled(bool(self.plan and self.plan.changes))
        elif page == 3:
            # (Maple, Mac build 21) this page's button sets the changes, so it says so; Cancel, × and Escape leave
            # without them
            self.go.setText(tr("Apply"))
            self.go.setEnabled(True)
        self.cancel.setVisible(True)

    def _next(self) -> None:
        if self.pages.currentIndex() == 0:
            self.start_checks()
        elif self.pages.currentIndex() == 2:
            self._apply()
        elif self.pages.currentIndex() == 3:
            self.accept()

    def start_checks(self) -> None:
        self.profile = optimize.PcProfile(wants_stream=self.wants_stream.isChecked(),
                                          wants_record=self.wants_record.isChecked())
        self.profile.extra["test_upload"] = self.test_upload.isChecked()
        self.profile.extra[optimize.SAMPLES] = []
        self._sampled = 0.0
        self._sample_load()
        self.profile.extra["collection"] = self.collection  # the upload check streams to Twitch when a key is set
        from PySide6.QtCore import QSettings

        self.profile.extra["proven_kbps"] = optimize.load_proven(QSettings())  # what your last clean stream carried
        self.check_list.clear()
        self._rows.clear()
        self._pending = list(optimize.CHECKS)
        self.progress.setRange(0, len(self._pending))
        self.progress.setValue(0)
        self.pages.setCurrentIndex(1)
        self._show_buttons()
        self._run_next()

    def _sample_load(self) -> None:
        """One reading a second while the checks run, taken here on the UI thread: the worker never holds a window."""
        import time

        now = time.monotonic()
        if self.loads is None or now - self._sampled < 1.0:
            return
        self._sampled = now
        try:
            reading = self.loads()
        except Exception:  # noqa: BLE001
            reading = None
        if reading:
            self.profile.extra.setdefault(optimize.SAMPLES, []).append(dict(reading))

    def _run_next(self) -> None:
        while self._pending:
            check = self._pending.pop(0)
            if not check.when(self.profile):
                self.progress.setMaximum(self.progress.maximum() - 1)
                continue
            label = check.label_for(self.profile)
            self._labels[check.key] = label
            self._rows[check.key] = QListWidgetItem(tr("⋯   {label}", label=label), self.check_list)
            self._rows[check.key].setData(Qt.ItemDataRole.UserRole, (tr(label), "", False))
            if check.background and self.run_in_thread:
                # the worker gets the check, the profile and the queue: never this window (see _check_on_worker)
                threading.Thread(target=_check_on_worker, args=(check, self.profile, self._results), daemon=True,
                                 name=f"optimize-{check.key}").start()
                self._timer.start()
            else:
                self._run_check(check)
                self._poll()
            return
        self._timer.stop()
        self.show_plan()

    def _run_check(self, check: optimize.Check) -> None:
        _check_on_worker(check, self.profile, self._results)

    def _poll(self) -> None:
        self._sample_load()
        try:
            check, result = self._results.get_nowait()
        except queue.Empty:
            return
        label = self._labels.get(check.key, check.label)
        self._rows[check.key].setText(tr("✓   {label}:  {result}", label=label, result=result))
        self._rows[check.key].setData(Qt.ItemDataRole.UserRole, (tr(label), tr(str(result)), True))
        self.progress.setValue(self.progress.value() + 1)
        self._run_next()

    def show_plan(self) -> None:
        self._build_later()
        p = self.profile
        if p.hardware:
            x264 = "x264 not timed (graphics card encoder)"
        else:
            x264 = f"x264 {p.x264_ms_720:.1f} ms/720p frame" if p.x264_ms_720 is not None else "x264 couldn't be timed"
        log.info("optimize: %s, %d threads, %.0f GB, %s, %s, upload %s kbps (%s)",
                 p.cpu_name or "CPU", p.threads, p.memory_gb, p.codec, x264, p.upload_kbps,
                 p.extra.get("upload_source") or "not tested")
        log.info("optimize: load now: CPU %s in use, graphics card %s, a frame takes %s to draw, %s of frames "
                 "on time (%d readings); held to %s", *(_rounded(p.extra.get(k), n, unit) for k, n, unit in (
                     (optimize.BUSY, 1, "%"), (optimize.GPU_BUSY, 1, "%"), (optimize.DRAW_MS, 1, " ms"),
                     (optimize.DRAWN, 2, ""))),
                 len(p.extra.get(optimize.SAMPLES) or ()), optimize.measured_limits(p))
        if p.intel_mac:
            # Row 217 (Mac build 36): "held to (1080, 60, [])" above is the load alone; the pick said 720p60
            # with nothing saying why.
            log.info("optimize: an Intel Mac: held to 720p60 at most (its small graphics chip draws every picture "
                     "and it slows down as it heats up)")
        if p.extra.get("proven_kbps"):
            log.info("optimize: your last clean stream carried %s kbps", p.extra["proven_kbps"])
        self.upload_row.setVisible(self.profile.wants_stream)
        self.upload.blockSignals(True)
        self.upload.setValue((self.profile.upload_kbps or 0) / 1000)
        self.upload.blockSignals(False)
        self._show_upload_source()
        self.profile.extra.pop(optimize.QUALITY, None)
        self._fill_plan()
        if self.one_click:
            self.chosen = self._ticked()  # the suggestions Apply would take; applied when the page closes
            self._fill_done()
            self.pages.setCurrentIndex(3)
            self._show_buttons()
            self._fit_height()
            return
        self.pages.setCurrentIndex(2)
        self._show_buttons()
        self._fit_height()

    def _show_upload_source(self, typed: bool = False) -> None:
        source = self.profile.extra.get("upload_source")
        if typed:
            text = "Typed in"
        elif source:
            text = f"Measured with {'a hidden Twitch test stream' if source == 'Twitch' else 'a speed test'}"
        else:
            text = "Not measured: type it in, or test again" if not self.profile.upload_kbps else ""
        self.upload_label.setText(tr(text))

    def test_upload_again(self) -> None:
        """Run only the upload test again, by hand. On a worker that holds a profile of its own and a queue,
        never this window (see _check_on_worker)."""
        if not self.test_again.isEnabled():
            return
        check = next((c for c in optimize.CHECKS if c.key == "upload"), None)
        if check is None:
            return
        self.test_again.setEnabled(False)
        self.test_again.setText(tr("Testing…"))
        self.upload_label.setText(tr("Measuring your upload…"))
        probe = optimize.PcProfile()
        probe.extra["collection"] = self.collection
        if self.run_in_thread:
            threading.Thread(target=_upload_on_worker, args=(check, probe, self._retest), daemon=True,
                             name="optimize-upload-again").start()
            self._retest_timer.start()
        else:
            _upload_on_worker(check, probe, self._retest)
            self._retest_poll()

    def _retest_poll(self) -> None:
        try:
            probe, _result = self._retest.get_nowait()
        except queue.Empty:
            return
        self._retest_timer.stop()
        self.test_again.setEnabled(True)
        self.test_again.setText(tr("Test again"))
        if probe.upload_kbps:
            self.profile.upload_kbps = probe.upload_kbps
            self.profile.extra["upload_source"] = probe.extra.get("upload_source")
            log.info("optimize: upload tested again: %s kbps (%s)", probe.upload_kbps, probe.extra.get("upload_source"))
            self.upload.blockSignals(True)
            self.upload.setValue(probe.upload_kbps / 1000)
            self.upload.blockSignals(False)
            self._show_upload_source()
            self._fill_plan()
            self._show_buttons()
        else:  # offline, or the test site didn't answer: what was there stays
            self.upload_label.setText(tr("Couldn't measure: type it in, or test again"))

    def _upload_changed(self, mbps: float) -> None:
        self.profile.upload_kbps = int(mbps * 1000) or None
        self._show_upload_source(typed=True)
        self._fill_plan()
        self._show_buttons()

    def _pick(self, step: tuple[int, int]) -> None:
        if self.plan is None:
            return
        if step == self.plan.recommended:
            self.profile.extra.pop(optimize.QUALITY, None)  # back on the suggestion: it follows the upload again
        else:
            self.profile.extra[optimize.QUALITY] = step
        self._fill_plan()
        self._show_buttons()

    def _fill_quality(self) -> None:
        quality = self.plan.quality
        chosen = [n for n, st in optimize.STAGES].index(optimize.STAGE_NAME[quality])
        for button in self.stages:
            button.setChecked(button.step == quality)
            button.reached = button.index <= chosen
            button.suggested = button.step == self.plan.recommended
            button.update()
        name = optimize.STAGE_NAME[quality]
        kbps = optimize.STEP_KBPS[quality]
        streams = optimize.stream_steps(self.profile, self.collection, quality,
                                        optimize._budget(self.profile, self.collection))
        at_quality = [k for _, step, k in streams if step == quality]
        if at_quality:
            kbps = at_quality[0]  # what Apply sets, not the step's usual number
        if quality != self.plan.recommended:
            grow = "YOU PICKED"
        elif optimize.upload_is_the_limit(self.profile, self.collection):
            grow = "YOUR UPLOAD CAN CARRY"  # the PC isn't what holds it back (user 2026-11-19)
        else:
            grow = "YOUR PC CAN GROW TO"
        self.grow_label.setText(tr(grow))
        self.stage_title.setText(tr("{name}  <span style='font-size:13pt; font-weight:normal; color:{SELECT_TEXT}'>{value} · {kbps} kbps</span>", name=name, SELECT_TEXT=theme.SELECT_TEXT, value=optimize.step_text(quality), kbps=kbps))
        pc, upload = optimize.room(self.profile, self.collection, quality)
        self.pc_gauge.set(pc, "Graphics-card encoder" if self.profile.hardware else "CPU encoder")
        self.upload_gauge.setVisible(self.profile.wants_stream)
        usable = optimize.usable_upload(self.profile)
        proven = (usable or 0) > (self.profile.upload_kbps or 0)
        self.upload_gauge.set(upload, (f"of {usable / 1000:.1f} Mbps" + (" (your streams)" if proven else ""))
                              if upload is not None else "Type your speed below")
        _clear(self.chips)
        from sprigcast.output.stream import SERVICES

        chips = []
        for output, step, _ in optimize.stream_steps(self.profile, self.collection, quality):
            service = SERVICES.get(output.service or "custom", SERVICES["custom"])
            limit = step != quality
            text = f"{service.label} · {step[0]}p{step[1]}" + (", its limit" if limit else "")
            chips.append(_chip(text, theme.WARN if limit else theme.ACCENT))
        if self.profile.wants_record:
            rec = self.plan.recording
            chips.append(_chip(f"Recordings · {rec[0]}p{rec[1]}", theme.ACCENT))
        for chip in chips:
            self.chips.addWidget(chip)

    def _fill_plan(self) -> None:
        self.plan = optimize.plan(self.profile, self.collection, self.waiting_fps)
        self._fill_quality()
        light = self.profile.weak_reasons
        headline = machine_words(f"Kept light for this PC: {', '.join(light)}.") if light else ""
        if not self.plan.changes:
            headline += (" " if headline else "") + "Your settings already match."
        self.headline.setText(headline)
        self.headline.setVisible(bool(headline))
        self.change_list.clear()
        for change in self.plan.changes:
            item = QListWidgetItem(tr("{label}\nNow: {now}", label=change.label, now=change.now), self.change_list)
            item.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(Qt.CheckState.Checked)
            item.setData(Qt.ItemDataRole.UserRole, change)
        if not self.plan.changes:
            QListWidgetItem(tr("Your settings already fit this PC. Nothing to change."), self.change_list)
        self.notes.setText("\n".join(self.plan.notes))
        self.notes.setVisible(bool(self.plan.notes))
        QTimer.singleShot(0, self, self._fit_height)  # once the chips and notes just changed are laid out

    def _done_page(self) -> QWidget:
        page = QWidget()
        box = QVBoxLayout(page)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(10)
        box.addWidget(_label(tt("Set For This PC"), KICKER_STYLE))
        self.done_title = _label("", TITLE_STYLE.replace("15pt", "20pt"))
        box.addWidget(self.done_title)
        self.done_why = _label("", f"color: {theme.LABEL};")
        box.addWidget(self.done_why)
        # (user 2026-12-04 "break up the sections") the PC as checked and its gauges in one titled card
        from sprigcast.app import card as cards

        this_pc, pc_box = cards.section("This PC", spacing=10)
        facts, self.done_facts = _chips_box()  # this PC as it was checked: processor, memory, encoder, upload
        pc_box.addWidget(facts)
        gauges = QHBoxLayout()
        self.done_pc = Gauge("PC room used")
        self.done_upload = Gauge("Upload used")
        gauges.addWidget(self.done_pc)
        gauges.addWidget(self.done_upload)
        pc_box.addLayout(gauges)
        box.addWidget(this_pc)
        self.done_changes = QGroupBox(tt("What changed"))
        self.done_rows = QVBoxLayout(self.done_changes)
        self.done_rows.setSpacing(10)
        box.addWidget(self.done_changes)
        self.done_note = _label("", f"{theme.NOTE_STYLE} padding: 8px 10px;")
        box.addWidget(self.done_note)
        box.addStretch(1)
        return page

    def _fill_done(self) -> None:
        """Auto setup's last page: the quality it picked and why, the PC it checked, and each change (was → now)."""
        from sprigcast.app import icons

        quality = self.plan.quality
        kbps = optimize.STEP_KBPS[quality]
        streams = [k for _, step, k in optimize.stream_steps(self.profile, self.collection, quality,
                                                             optimize._budget(self.profile, self.collection))
                   if step == quality]
        kbps = streams[0] if streams else kbps
        self.done_title.setText(tr("{name}  <span style='font-size:13pt; font-weight:normal; color:{SELECT_TEXT}'>{value} · {kbps} kbps</span>", name=optimize.STAGE_NAME[quality], SELECT_TEXT=theme.SELECT_TEXT, value=optimize.step_text(quality), kbps=kbps))
        if optimize.upload_is_the_limit(self.profile, self.collection):
            why = tr("The sharpest your upload carries smoothly.")
        else:
            why = tr("The sharpest this PC runs smoothly, with room left for your game.")
        light = self.profile.weak_reasons
        busy = optimize.measured_limits(self.profile)[2]
        if busy and not optimize.upload_is_the_limit(self.profile, self.collection):
            # measured, so no promise of room that isn't there
            why = tr("The sharpest this PC runs smoothly right now: {value}.", value=tr(" and ").join(busy))
        pc_now, upload_now = optimize.room(self.profile, self.collection, quality)
        if pc_now > optimize.GREEN_PCT or (upload_now or 0) > optimize.GREEN_PCT:
            # Optimize steps down until both gauges are green; still past green means what is already running
            # (or the upload) leaves no green setting, and "room left for your game" would mislead (user 2026-12-03).
            if pc_now > optimize.GREEN_PCT:
                why = tr("Even the lightest setting can't keep this PC in the green: {value}. Closing other apps or "
                         "capping your game's frame rate brings it back.",
                         value=tr(" and ").join(busy) if busy else tr("it is near its limit"))
            else:
                why = tr("Even the lightest setting can't keep your upload in the green. Fewer places at once, or "
                         "a faster connection, brings it back.")
        lightest = optimize.STAGES[0][1]
        if pc_now > 100:
            # Row 203 (Ubuntu build 36): "runs smoothly" sat next to a red 225% gauge. Past full, say so. At the
            # lightest stage already, "a lower stage helps" isn't there to take (Lichen, Ubuntu VM, 0.6 build 5).
            why = (tr("This PC is over its limit even at the lightest setting: expect missed frames. Closing other "
                      "apps helps.") if tuple(quality) == lightest else
                   tr("This PC is over its limit at this setting: expect missed frames. A lower stage or closing "
                      "other apps helps."))
        if light:
            why += " " + tr("Kept light: {value}.", value=", ".join(light))
        self.done_why.setText(why)
        _clear(self.done_facts)
        p = self.profile
        facts = [p.cpu_name or tr("Processor"), f"{p.memory_gb:.0f} GB" if p.memory_gb else "",
                 tr("Graphics-card encoder") if p.hardware else tr("CPU encoder")]
        if p.extra.get(optimize.BUSY) is not None:
            facts.append(tr("CPU {value}% In Use Now", value=format(p.extra[optimize.BUSY], ".0f")))
        if p.extra.get(optimize.GPU_BUSY) is not None:
            facts.append(tr("Graphics Card {value}% In Use Now", value=format(p.extra[optimize.GPU_BUSY], ".0f")))
        usable = optimize.usable_upload(p)
        if p.wants_stream and usable:
            facts.append(tr("Upload {value} Mbps", value=f"{usable / 1000:.1f}"))
        for fact in filter(None, facts):
            self.done_facts.addWidget(_chip(fact, theme.ACCENT))
        pc, upload = optimize.room(p, self.collection, quality)
        self.done_pc.set(pc, "Graphics-card encoder" if p.hardware else "CPU encoder")
        self.done_upload.setVisible(p.wants_stream)
        self.done_upload.set(upload, f"of {usable / 1000:.1f} Mbps" if upload is not None and usable else "Not tested")
        while self.done_rows.count():
            item = self.done_rows.takeAt(0)
            if item.layout():
                while item.layout().count():
                    inner = item.layout().takeAt(0)
                    if inner.widget():
                        inner.widget().deleteLater()
            if item.widget():
                item.widget().deleteLater()
        for change in self.chosen:
            row = QHBoxLayout()
            row.setSpacing(12)
            mark = QLabel()
            mark.setPixmap(icons.pixmap(GROUP_ICONS.get(change.group, "bolt"), theme.ACCENT, 18))
            mark.setFixedWidth(22)
            row.addWidget(mark, 0, Qt.AlignmentFlag.AlignTop)
            words = QVBoxLayout()
            words.setSpacing(1)
            words.addWidget(_label(tr(change.label), f"color: {theme.TEXT_BRIGHT}; font-weight: bold;"))
            if change.now:
                words.addWidget(_label(tr("was {value}", value=tr(change.now)), f"color: {theme.LABEL};"))
            row.addLayout(words, 1)
            self.done_rows.addLayout(row)
        if not self.chosen:
            # "Everything already fits" sat under "over its limit ... expect missed frames" when the stream was
            # already at the lightest stage (Lichen, Ubuntu VM, 0.6 build 5): nothing to change isn't "fits".
            fits = pc_now <= optimize.GREEN_PCT and (upload_now or 0) <= optimize.GREEN_PCT
            self.done_rows.addWidget(_label(tr("Everything already fits this PC. Nothing to change.") if fits else
                                            tr("Nothing left for Optimize to lower: these are already the lightest "
                                               "settings it uses."), f"color: {theme.TEXT};"))
        waits = any(change.fps or change.size for change in self.chosen)
        self.done_note.setText(tr("The canvas changes after a restart.") if waits else "")
        self.done_note.setVisible(waits)

    def _ticked(self) -> list:
        return [self.change_list.item(i).data(Qt.ItemDataRole.UserRole)
                for i in range(self.change_list.count())
                if self.change_list.item(i).checkState() == Qt.CheckState.Checked
                and self.change_list.item(i).data(Qt.ItemDataRole.UserRole) is not None]

    def _apply(self) -> None:
        self.chosen = self._ticked()
        self.accept()

    def done(self, result: int) -> None:
        self._timer.stop()
        self._retest_timer.stop()
        super().done(result)
