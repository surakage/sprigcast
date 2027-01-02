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


def _bolt_tile(size: int):
    """Optimize's own tile: the bolt (as on its Set Up for This PC rows) on the violet of the icon pack's tiles."""
    from PySide6.QtGui import QPixmap

    from sprigcast.app import icon_pack, icons

    light, mid, rim = icon_pack.TILE["violet"]
    ratio = 2.0
    pix = QPixmap(int(size * ratio), int(size * ratio))
    pix.setDevicePixelRatio(ratio)
    pix.fill(Qt.GlobalColor.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setPen(QPen(QColor(rim), 1.6))
    from PySide6.QtGui import QLinearGradient

    fill = QLinearGradient(0, 0, 0, size)
    fill.setColorAt(0, QColor(light))
    fill.setColorAt(1, QColor(mid))
    p.setBrush(fill)
    p.drawRoundedRect(QRectF(1, 1, size - 2, size - 2), size * 0.28, size * 0.28)
    inner = int(size * 0.62)
    p.drawPixmap(int((size - inner) / 2), int((size - inner) / 2), icons.pixmap("bolt", rim, inner))
    p.end()
    return pix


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
        # (Petal 0.7 opt-result) every stage a raised tile; the picked one outlined in green
        p.setPen(QPen(QColor(theme.ACCENT), 2) if on else Qt.PenStyle.NoPen)
        p.setBrush(QColor(theme.SELECT_BG if on else theme.RAISED_HOVER if self.underMouse() else theme.RAISED))
        p.drawRoundedRect(r, 14, 14)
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
    """How much of something a quality takes, as a raised row: its name, the share in its colour, a bar over the
    green, amber and red bands (the same GREEN_PCT and 85% Optimize judges by) and what it is measured against."""

    H = 84  # (0.8 flat) a cell of a 2x2 grid split by lines
    line_right = False
    line_bottom = False

    def __init__(self, title: str):
        super().__init__()
        self.title, self.pct, self.caption = tr(title), None, ""  # "Mac room used" on a Mac (Maple, build 21)
        self.setMinimumSize(QSize(200, self.H))
        self.setFixedHeight(self.H)

    def set(self, pct: int | None, caption: str, title: str | None = None) -> None:
        self.pct, self.caption = pct, caption
        if title is not None:
            self.title = tr(title)
        self.setAccessibleName(tr("{title}: {caption}", title=self.title, caption=caption))
        self.update()

    def paintEvent(self, _event) -> None:
        from sprigcast.app.optimize import GREEN_PCT

        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect())
        p.setPen(Qt.PenStyle.NoPen)
        line = QColor(theme.PANE_LINE)  # (0.8 flat, Petal set 5) no raised box: the grid's own lines
        if self.line_right:
            p.fillRect(QRectF(r.right() - 1, r.top(), 1, r.height()), line)
        if self.line_bottom:
            p.fillRect(QRectF(r.left(), r.bottom() - 1, r.width(), 1), line)
        inner = r.adjusted(24, 12, -20, -13)  # (flat_section bars put their words 24 px in)
        font = QFont(self.font())
        font.setBold(True)
        p.setFont(font)
        line = QFontMetrics(font).height()
        colour = QColor(_room_colour(self.pct))
        p.setPen(QColor(theme.TEXT_BRIGHT))
        p.drawText(QRectF(inner.left(), inner.top(), inner.width(), line),
                   int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter), self.title)
        p.setPen(colour)
        p.drawText(QRectF(inner.left(), inner.top(), inner.width(), line),
                   int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter),
                   "?" if self.pct is None else f"{self.pct}%")
        bar = QRectF(inner.left(), inner.top() + line + 9, inner.width(), 10)
        p.setPen(Qt.PenStyle.NoPen)
        for start, end, band in ((0, GREEN_PCT, theme.ACCENT), (GREEN_PCT, 85, theme.WARN), (85, 100, theme.BAD)):
            faint = QColor(band)
            faint.setAlpha(46)
            p.setBrush(faint)
            p.drawRoundedRect(QRectF(bar.left() + bar.width() * start / 100, bar.top(),
                                     bar.width() * (end - start) / 100, bar.height()), 5, 5)
        if self.pct is not None:
            p.setBrush(colour)
            p.drawRoundedRect(QRectF(bar.left(), bar.top(), max(bar.height(), bar.width() * min(self.pct, 100) / 100),
                                     bar.height()), 5, 5)
        font.setBold(False)
        p.setFont(font)
        p.setPen(QColor(theme.LABEL))
        p.drawText(QRectF(inner.left(), bar.bottom() + 8, inner.width(), line),
                   int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter),
                   QFontMetrics(font).elidedText(tr(self.caption), Qt.TextElideMode.ElideRight, int(inner.width())))
        p.end()


class ChangeRow(QFrame):
    """One change on "What Changes": what it becomes, what it is now, and its switch (Petal 0.7: a switch in place of
    the old tick list). The switch sets the change's tick in the wizard's change_list, which Apply reads."""

    def __init__(self, item: QListWidgetItem, change):
        from sprigcast.app.live_stage import Switch

        super().__init__()
        self.item, self.change = item, change
        self.setObjectName("changeRow")
        self.setStyleSheet(f"#changeRow {{ background: transparent; border: none; border-radius: 0px;"
                           f" border-bottom: 1px solid {theme.PANE_LINE}; }} QLabel {{ background: transparent; }}")
        row = QHBoxLayout(self)
        row.setContentsMargins(24, 10, 20, 10)
        row.setSpacing(14)
        words = QVBoxLayout()
        words.setSpacing(2)
        self.what = _label(change.label, f"color: {theme.TEXT_BRIGHT}; font-weight: 700;")
        self.what.setWordWrap(True)
        words.addWidget(self.what)
        if change.now:
            self.was = _label(tr("Now: {now}", now=tr(change.now)), f"color: {theme.LABEL};")
            self.was.setWordWrap(True)
            words.addWidget(self.was)
        row.addLayout(words, 1)
        self.switch = Switch()
        self.switch.setCursor(Qt.CursorShape.PointingHandCursor)
        self.switch.setToolTip(tr("Off: this stays as it is"))
        self.switch.setChecked(item.checkState() == Qt.CheckState.Checked)
        self.switch.toggled.connect(self._toggled)
        row.addWidget(self.switch, 0, Qt.AlignmentFlag.AlignVCenter)

    def _toggled(self, on: bool) -> None:
        self.item.setCheckState(Qt.CheckState.Checked if on else Qt.CheckState.Unchecked)

    def follow(self) -> None:
        """The tick changed elsewhere (a test, the list): the switch shows it."""
        self.switch.blockSignals(True)
        self.switch.setChecked(self.item.checkState() == Qt.CheckState.Checked)
        self.switch.blockSignals(False)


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
    """A row on "Checking Your PC" (Petal 0.7 opt-check): a raised row with a round mark (a green tick when done,
    ⋯ while it checks), the check's name, and what it found in a column beside it (under it when narrow)."""

    TILE = 18  # (0.8 flat, Petal set 15-b) a small mark, not a disc
    NAME_W = 270  # the name column; what it found starts after it
    GAP = 0  # (0.8 flat) rows touch, a hairline between them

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

    def _row_width(self, option) -> int:
        view = self.parent()
        return view.viewport().width() if view is not None else option.rect.width()

    def _columns(self, option) -> tuple[int, int, bool]:
        """(the name's width, what it found's width, side by side)."""
        inner = max(160, self._row_width(option) - self.TILE - 64)
        side = inner >= self.NAME_W + 200
        return (self.NAME_W, inner - self.NAME_W, True) if side else (inner, inner, False)

    def sizeHint(self, option, index) -> QSize:  # noqa: N802
        label, result, _done = self._lines(index)
        name_w, found_w, side = self._columns(option)
        key = (label, result, name_w, found_w, option.font.key())
        cache = self.__dict__.setdefault("_sizes", {})
        size = cache.get(key)
        if size is None:  # (Maple, Mac build 22: Optimize held 348 ms opening, each row measured over and over)
            name, found = self._fonts(option)
            line = QFontMetrics(name).height()
            said = QFontMetrics(found).boundingRect(QRect(0, 0, found_w, 10_000), Qt.TextFlag.TextWordWrap,
                                                    result).height() if result else 0
            height = max(line, said) if side else line + (2 + said if result else 0)
            if len(cache) > 200:
                cache.clear()
            size = cache[key] = QSize(self._row_width(option), max(self.TILE, height) + 30 + self.GAP)
        return QSize(size)

    def paint(self, p: QPainter, option, index) -> None:
        label, result, done = self._lines(index)
        name, found = self._fonts(option)
        r = QRectF(option.rect).adjusted(0, 0, 0, -self.GAP)
        p.save()
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        # (0.8 flat, Petal set 15-b) flat rows between hairlines that run edge to edge; a green tick when done,
        # three quiet dots while it checks
        p.setPen(QPen(QColor(theme.PANE_LINE), 1))
        p.drawLine(QPointF(r.left(), r.bottom() - 0.5), QPointF(r.right(), r.bottom() - 0.5))
        p.setPen(Qt.PenStyle.NoPen)
        tile = QRectF(r.x() + 20, r.y() + (r.height() - self.TILE) / 2, self.TILE, self.TILE)
        c = tile.center()
        if done:
            pen = QPen(QColor(theme.ACCENT), 2.2)
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
            p.setPen(pen)
            p.drawPolyline([QPointF(c.x() - 6, c.y() + 0.5), QPointF(c.x() - 1.5, c.y() + 5),
                            QPointF(c.x() + 6.5, c.y() - 5)])
        else:  # still checking: three dots
            p.setBrush(QColor(theme.MUTED))
            for dx in (-5, 0, 5):
                p.drawEllipse(QPointF(c.x() + dx, c.y()), 1.5, 1.5)
        x = tile.right() + 14
        name_w, found_w, side = self._columns(option)
        line = QFontMetrics(name).height()
        top = r.y() + 15
        p.setFont(name)
        p.setPen(QColor(theme.TEXT_BRIGHT))
        p.drawText(QRectF(x, top, name_w, line), int(Qt.AlignmentFlag.AlignVCenter), label)
        if result:
            p.setFont(found)
            p.setPen(QColor(theme.LABEL))
            box = (QRectF(x + name_w, top, found_w, r.bottom() - top - 12) if side else
                   QRectF(x, top + line + 2, found_w, r.bottom() - top - line - 14))
            p.drawText(box, int(Qt.TextFlag.TextWordWrap), result)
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
def _rounded(value, places: int, unit: str = "") -> str:
    """A reading for the log, rounded with its unit (the graphics card showed as 12.857142857142858%); "not read"
    when there was none (not "not read%", Ubuntu build 37)."""
    return "not read" if value is None else f"{round(float(value), places)}{unit}"


class OptimizeWizard(CardWindow):
    """Three pages: Start, Checking, Suggestions. ``chosen`` holds the ticked changes after Apply."""

    MARGINS = (4, 4, 4, 4)  # (0.8 flat, Petal 409) no drawn shadow round a flat window, just its 1 px edge

    def paintEvent(self, event) -> None:  # noqa: N802
        """(0.8 flat) no shadow."""

    def __init__(self, collection: SceneCollection, waiting_fps: dict[str, int] | None = None,
                 first_run: bool = False, parent: QWidget | None = None, run_in_thread: bool = True,
                 one_click: bool = False):
        # one_click (user 2026-12-01: Optimize and Auto setup are one thing): no questions. It checks the PC for
        # what this path does (its places, recording if it records) and shows what it sets and why (page 3);
        # Adjust opens the hands-on suggestions (page 2), Apply sets them; Cancel, × or Escape changes nothing.
        super().__init__("Optimize for this PC", parent, (760, 640))
        self.one_click = one_click
        self.setMinimumSize(640, 560)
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
        self.go.setProperty("enterPresses", True)  # (card.EnterRule: Enter presses it)
        self.go.clicked.connect(self._next)
        # (Petal 0.7 opt-result) Test Again in the footer; (Petal set 5) sky blue: it runs a test, as Optimize Again
        self.test_again = QPushButton(tt("Test again"))
        self.test_again.setStyleSheet(theme.APPLY_COLORS)
        self.test_again.setAutoDefault(False)
        self.test_again.setCursor(Qt.CursorShape.PointingHandCursor)
        self.test_again.setToolTip(tr("Measure the upload again now (about 20 seconds)"))
        self.test_again.clicked.connect(self.test_upload_again)
        self.card.setStyleSheet(f"#windowCard {{ background: {theme.PANEL}; border: 1px solid {theme.EDGE_STRONG};"
                                " border-radius: 18px; }")
        foot = QWidget()  # (0.8 flat) the foot bar over its hairline
        foot.setObjectName("optFoot")
        foot.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        foot.setStyleSheet(f"#optFoot {{ background: transparent; border: none;"
                           f" border-top: 1px solid {theme.PANE_LINE}; }}")
        buttons = QHBoxLayout(foot)
        buttons.setContentsMargins(20, 12, 20, 12)
        buttons.addWidget(self.test_again)
        buttons.addWidget(self.back)
        buttons.addStretch(1)
        buttons.addWidget(self.cancel)
        buttons.addWidget(self.go)
        root = QVBoxLayout(self.card)
        root.setContentsMargins(1, 1, 1, 1)  # the hairlines run edge to edge, inside the card's edge
        root.setSpacing(0)
        # (Petal 0.7) the window's own title with its bolt tile, over Checking and the result (Start has its own)
        from sprigcast.app import pop_look

        self.head = QWidget()  # (0.8 flat) the head bar: the tile, then the name, over a hairline
        self.head.setObjectName("optHead")
        self.head.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.head.setStyleSheet(f"#optHead {{ background: transparent; border: none;"
                                f" border-bottom: 1px solid {theme.PANE_LINE}; }}")
        head = QHBoxLayout(self.head)
        head.setContentsMargins(20, 12, 20, 12)
        head.setSpacing(12)
        mark = QLabel()
        from sprigcast.app.rail_window import title_icon

        mark.setPixmap(title_icon("bolt"))  # (Petal, build 16) a plain line icon, as every window's title
        mark.setStyleSheet("background: transparent;")
        head.addWidget(mark)
        head.addWidget(pop_look.title("Optimize"))
        head.addStretch(1)
        root.addWidget(self.head)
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
        root.addWidget(foot)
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
            QTimer.singleShot(0, self, self.start_checks)  # not after the window has gone

    # Pages -------------------------------------------------------------------------

    LATER = frozenset({"best_card", "change_list", "change_rows", "changes_card", "chips", "columns", "done_note",
                       "follows", "grow_label", "headline", "memory_gauge", "notes", "now_gauge", "pc_gauge",
                       "stage_title", "stages", "upload", "upload_gauge", "upload_label", "upload_row"})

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
        stand_in = self.pages.widget(2)
        self.pages.insertWidget(2, self._result_page())
        self.pages.removeWidget(stand_in)
        stand_in.deleteLater()


    def _start_page(self, first_run: bool) -> QWidget:
        page = QWidget()
        box = QVBoxLayout(page)
        box.setContentsMargins(20, 14, 20, 14)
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
        uses_box.addWidget(_label(tr("Click a sprig to turn it on or off."), theme.MUTED_STYLE))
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
        box.setSpacing(0)
        from sprigcast.app import card as cards

        # (0.8 flat, Petal set 15-b) a tinted bar with how far it's got ("4 of 6"), flat rows, the bar of
        # progress along the foot of the list, edge to edge
        checking, inner = cards.flat_section(machine_words("Checking Your PC", title=True), spacing=0,
                                             margins=(0, 0, 0, 0))
        count_row = cards.flat_bar_row(checking)
        count_row.addStretch(1)
        self.check_count = QLabel("")
        self.check_count.setStyleSheet(f"color: {theme.MUTED}; background: transparent; font-weight: 600;")
        count_row.addWidget(self.check_count)
        self.check_list = QListWidget()
        self.check_list.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.check_list.setSelectionMode(QListWidget.SelectionMode.NoSelection)
        self.check_list.setStyleSheet("QListWidget { background: transparent; border: none; padding: 0; }"
                                      " QListWidget::item { border: none; background: transparent; }")
        self.check_list.setItemDelegate(CheckRow(self.check_list))
        self.check_list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.check_list.setResizeMode(QListWidget.ResizeMode.Adjust)
        # (2026-12-04) the list card as tall as its rows, never stretched past the bottom of the page: stretched, its
        # lower edge ran off under the buttons and looked cut off
        self.check_list.setSizeAdjustPolicy(QListWidget.SizeAdjustPolicy.AdjustToContents)
        self.check_list.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Maximum)
        self.check_list.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        inner.addWidget(self.check_list)
        self.progress = QProgressBar()
        self.progress.setTextVisible(False)
        self.progress.setFixedHeight(4)
        self.progress.setStyleSheet(f"QProgressBar {{ background: {theme.PANE_LINE}; border: none; border-radius: 0px; }}"
                                    f"QProgressBar::chunk {{ background: {theme.ACCENT}; border-radius: 0px; }}")
        self.progress.valueChanged.connect(lambda _v: self._say_count())
        box.addWidget(checking)
        box.addStretch(1)
        # (Petal 15-b) the bar of progress sits on the foot bar's line, so the page reads as one filled panel
        box.addWidget(self.progress)
        return page

    def _say_count(self) -> None:
        bar = self.progress
        if bar.maximum() > 0:
            self.check_count.setText(tr("{done} of {all}", done=bar.value(), all=bar.maximum()))

    SIDE_BY_SIDE = 1000  # What Changes beside the other two cards from this page width; under them below it

    def _result_page(self) -> QWidget:
        """What it sets (Petal 0.7 opt-result): Best For This PC (the stages, picked one outlined), At This Setting
        (the gauges, real readings only) and What Changes (a switch per change), side by side when there's room."""
        from PySide6.QtWidgets import QBoxLayout, QGridLayout

        from sprigcast.app import card as cards

        page = QWidget()
        self.columns = QBoxLayout(QBoxLayout.Direction.LeftToRight, page)
        self.columns.setContentsMargins(0, 0, 0, 0)
        self.columns.setSpacing(0)
        left = QVBoxLayout()
        left.setSpacing(0)

        def part(title: str, margins, spacing: int, first: bool):
            """(0.8 flat, Petal set 5) a tinted title bar (40 px) over its contents, no card."""
            frame, box = cards.flat_section(title, spacing=spacing, margins=margins)
            if first:  # (the head's hairline is over it)
                frame.bar.setStyleSheet(frame.bar.styleSheet().replace(f"border-top: 1px solid {theme.PANE_LINE};",
                                                                        ""))
            return frame, box, cards.flat_bar_row(frame)

        self.best_card, best, top = part(machine_words("Best for This PC", title=True), (24, 12, 20, 14), 10, True)
        top.addStretch(1)
        self.grow_label = _label("", KICKER_STYLE)
        self.grow_label.setWordWrap(False)
        top.addWidget(self.grow_label)
        row = QHBoxLayout()
        row.setSpacing(10)
        self.stages: list[StageButton] = []
        for index, (name, step) in enumerate(optimize.STAGES):
            button = StageButton(index, name, step)
            button.clicked.connect(lambda _=False, st=step: self._pick(st))
            row.addWidget(button)
            self.stages.append(button)
        best.addLayout(row)
        ends = QHBoxLayout()
        ends.addWidget(_label(tr("‹ Lighter"), f"color: {theme.LABEL}; font-weight: 700;"))
        self.stage_title = _label("", f"color: {theme.TEXT_BRIGHT}; font-weight: 700;")
        self.stage_title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        ends.addWidget(self.stage_title, 1)
        ends.addWidget(_label(tr("Sharper ›"), f"color: {theme.LABEL}; font-weight: 700;"))
        best.addLayout(ends)
        chips, self.chips = _chips_box()
        best.addWidget(chips)
        self.headline = _label("", f"color: {theme.LABEL};")
        best.addWidget(self.headline)
        self.follows = self.headline  # one line under the stages says what fits this PC, and why
        left.addWidget(self.best_card)

        at, at_box, _bar = part("At This Setting", (0, 0, 0, 0), 0, False)
        grid = QGridLayout()
        grid.setHorizontalSpacing(0)
        grid.setVerticalSpacing(0)
        self.pc_gauge = Gauge("Processor")  # what this setting takes: of the CPU (x264) or the graphics card
        self.upload_gauge = Gauge("Upload")
        self.now_gauge = Gauge("Graphics Card")  # the other one, as busy as it is now (only when it was read)
        self.memory_gauge = Gauge("Memory")
        for n, gauge in enumerate((self.pc_gauge, self.now_gauge, self.upload_gauge, self.memory_gauge)):
            gauge.line_right, gauge.line_bottom = n % 2 == 0, True  # (a 2x2 grid split by lines)
            grid.addWidget(gauge, n // 2, n % 2)
        at_box.addLayout(grid)
        # Upload speed: the number to type over (the test runs again from Test Again below)
        self.upload_row = QWidget()
        upload = QHBoxLayout(self.upload_row)
        upload.setContentsMargins(24, 10, 20, 12)
        upload.setSpacing(12)
        upload.addWidget(cards.field_label("Upload Speed"))
        self.upload = QDoubleSpinBox()
        self.upload.setRange(0, 1000)
        self.upload.setDecimals(1)
        self.upload.setSpecialValueText("–")  # not tested: the words beside it say so
        self.upload.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.upload.setStyleSheet(UPLOAD_FIELD_STYLE)
        # (Petal 0.7) snug to its number, centred, the unit outside the box
        self.upload.setFixedWidth(QFontMetrics(self.upload.font()).horizontalAdvance("100.0") + 44)
        self.upload.setProperty("snug", True)
        self.upload.setToolTip(tr("Change it to see what fits: a speed test site such as speedtest.net shows it."))
        self.upload.valueChanged.connect(self._upload_changed)
        upload.addWidget(self.upload)
        upload.addWidget(_label("Mbps", f"color: {theme.LABEL}; font-weight: 700;"))
        upload.addSpacing(6)
        self.upload_label = QLabel("")
        self.upload_label.setStyleSheet(theme.MUTED_STYLE)
        self.upload_label.setWordWrap(True)
        upload.addWidget(self.upload_label, 1)
        at_box.addWidget(self.upload_row)
        left.addWidget(at)
        left.addStretch(1)
        self.columns.addLayout(left, 3)
        self._split = QFrame()  # (0.8 flat) the panes split by one line
        self._split.setFixedWidth(1)
        self._split.setStyleSheet(f"background: {theme.PANE_LINE}; border: none;")
        self.columns.addWidget(self._split)

        self.changes_card, changes, _bar = part("What Changes", (0, 0, 0, 0), 0, True)
        self.change_rows = QVBoxLayout()
        self.change_rows.setSpacing(0)
        changes.addLayout(self.change_rows)
        # (Petal set 5) the why on the well shade, under the rows
        self.notes = _label("", f"color: {theme.TEXT}; background: {theme.BG}; padding: 12px 20px 12px 24px;"
                                f" border-bottom: 1px solid {theme.PANE_LINE};")
        self.notes.setWordWrap(True)
        changes.addWidget(self.notes)
        self.done_note = _label("", theme.MUTED_STYLE + "; padding: 8px 20px 8px 24px;")
        changes.addWidget(self.done_note)
        changes.addStretch(1)
        side = QVBoxLayout()
        side.setSpacing(0)
        side.addWidget(self.changes_card)
        side.addStretch(1)
        self.columns.addLayout(side, 2)
        # The ticks Apply reads: one item per change, never shown (the switches set them)
        self.change_list = QListWidget(page)
        self.change_list.hide()
        self.change_list.itemChanged.connect(self._tick_changed)
        page.installEventFilter(self)
        return page

    def eventFilter(self, watched, event) -> bool:  # noqa: N802
        from PySide6.QtCore import QEvent

        if event.type() == QEvent.Type.Resize and watched is self.pages.widget(2) and self._later_built:
            self._lay_columns(watched.width())
        return super().eventFilter(watched, event)

    def _lay_columns(self, width: int) -> None:
        from PySide6.QtWidgets import QBoxLayout

        side = width >= self.SIDE_BY_SIDE
        wanted = QBoxLayout.Direction.LeftToRight if side else QBoxLayout.Direction.TopToBottom
        if self.columns.direction() != wanted:
            self.columns.setDirection(wanted)
            if side:
                self._split.setMinimumSize(1, 0)
                self._split.setMaximumSize(1, 16777215)
            else:  # one above the other: the line runs across
                self._split.setMinimumSize(0, 1)
                self._split.setMaximumSize(16777215, 1)
            self.columns.setStretch(0, 3 if side else 0)
            self.columns.setStretch(2, 2 if side else 0)  # (1 is the line between)

    def _tick_changed(self, _item) -> None:
        for n in range(self.change_rows.count()):
            row = self.change_rows.itemAt(n).widget()
            if isinstance(row, ChangeRow):
                row.follow()
        self._say_restart()

    def _say_restart(self) -> None:
        waits = any(change.fps or change.size for change in self._ticked())
        self.done_note.setText(tr("The canvas changes after a restart.") if waits else "")
        self.done_note.setVisible(waits)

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
        self.pages.setCurrentIndex(0)
        self._show_buttons()
        self._fit_height()

    def _show_buttons(self) -> None:
        page = self.pages.currentIndex()
        self.head.setVisible(page != 0)
        # Optimize from the menu starts with the checks: there is no Start page to go back to
        self.back.setVisible(page == 2 and not self.one_click)
        self.back.setText(tr("Back"))
        self.go.setVisible(page != 1)
        self.test_again.setVisible(page == 2 and self.profile.wants_stream)
        if page == 0:
            self.go.setText(tr("Check my PC"))
            self.go.setStyleSheet(theme.PRIMARY_STYLE)
            self.go.setEnabled(self.wants_stream.isChecked() or self.wants_record.isChecked())
        elif page == 2:
            # (Petal 0.7) the button says what it does; green as every Save. Cancel, × and Escape change nothing
            self.go.setText(machine_words("Set for This PC", title=True))
            self.go.setStyleSheet(theme.SAVE_COLORS)
            self.go.setEnabled(bool(self.plan and self.plan.changes))
            self.cancel.setText(tt("Not now"))
        self.cancel.setVisible(True)

    def _next(self) -> None:
        if self.pages.currentIndex() == 0:
            self.start_checks()
        elif self.pages.currentIndex() == 2:
            self._apply()

    def start_checks(self) -> None:
        self.profile = optimize.PcProfile(wants_stream=self.wants_stream.isChecked(),
                                          wants_record=self.wants_record.isChecked())
        self.profile.extra["test_upload"] = self.test_upload.isChecked()
        if not self.one_click and self.test_upload.isChecked() and self.wants_stream.isChecked():
            from PySide6.QtCore import QSettings

            QSettings().setValue(optimize.TWITCH_TEST_OK, True)  # the first page said what the test does
        self.profile.extra[optimize.SAMPLES] = []
        self._sampled = 0.0
        self._sample_load()
        self.profile.extra["collection"] = self.collection  # the upload check streams to Twitch when a key is set
        from PySide6.QtCore import QSettings

        self.profile.extra["proven_kbps"] = optimize.load_proven(QSettings())  # what your last clean stream carried
        self.profile.extra["stream_history"] = optimize.load_history(QSettings())  # what the last streams did
        self.check_list.clear()
        self._rows.clear()
        self._pending = list(optimize.CHECKS)
        self.progress.setRange(0, len(self._pending))
        self.progress.setValue(0)
        self._say_count()
        self._widen()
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
                self._say_count()
                continue
            if check.key == "upload" and not self._twitch_test_asked():
                self.profile.extra["no_twitch_test"] = True  # Cloudflare's speed test instead, this time
            label = check.label_for(self.profile)
            self._labels[check.key] = label
            self._rows[check.key] = QListWidgetItem(tr("⋯   {label}", label=label), self.check_list)
            # (Dew, build 12: "Upload speed (a short hidden test stream to" was cut) what it does stands in the column
            # its result comes in, not in the name
            name, _, note = tr(label).partition(" (")
            self._rows[check.key].setData(Qt.ItemDataRole.UserRole, (name, note[:1].upper() + note[1:].rstrip(")"), False))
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

    def _twitch_test_asked(self) -> bool:
        """The hidden Twitch test stream runs only once the streamer has said yes: asked once, before it starts,
        when Optimize runs with no first page (Dew, build 18: step 7 of 7 streamed to Twitch by itself). The first
        page's "Test my upload speed" says it and counts as the yes."""
        if not optimize._twitch_set_up(self.profile):
            return True
        from PySide6.QtCore import QSettings

        kept = QSettings()
        if not self.one_click or kept.value(optimize.TWITCH_TEST_OK, False, type=bool):
            return True
        from sprigcast.app import message

        yes = message.confirm(self, "Test your upload with Twitch?",
                              "Optimize can send a hidden 8-second test stream to Twitch (viewers never see it) to "
                              "measure what your upload carries there. Without it, a speed test to Cloudflare is used.",
                              "Test with Twitch", "Use a speed test", danger=False, log_as="optimize: Twitch test stream")
        log.info("optimize: the hidden Twitch test stream %s", "is allowed from now on" if yes else "was declined: "
                 "Cloudflare's speed test instead, and asked again next time")
        if yes:
            kept.setValue(optimize.TWITCH_TEST_OK, True)
        return yes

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
        self._rows[check.key].setData(Qt.ItemDataRole.UserRole, (tr(label).partition(" (")[0], tr(str(result)), True))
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
        seen = optimize.history_note(p.extra.get("stream_history") or [])
        if seen:  # what the stream history says, and any limit it puts on the plan (docs/log-lines.md)
            log.info("optimize: %s", seen)
        try:
            optimize.save_last_check(p)  # (user 12-25, Petal) My Setup's This Computer bar says it
        except Exception:  # noqa: BLE001  never in the way of the plan
            log.debug("optimize: last check not kept", exc_info=True)
        self.upload_row.setVisible(self.profile.wants_stream)
        self.upload.blockSignals(True)
        self.upload.setValue((self.profile.upload_kbps or 0) / 1000)
        self.upload.blockSignals(False)
        self._show_upload_source()
        self.profile.extra.pop(optimize.QUALITY, None)
        self._fill_plan()
        self._widen()
        self.pages.setCurrentIndex(2)
        self._show_buttons()
        self._fit_height()

    def _widen(self) -> None:
        """The three cards side by side where the screen has room. From the checks on, so the window doesn't jump
        wider when the results come (Dew, build 12); it stays centred on where it was."""
        room = self.screen().availableGeometry() if self.screen() is not None else None
        wide = 1240 if room is None else min(1240, room.width() - 24)
        # (Dew, build 13: the results landed 75 px left of the checks) held at that width: as it showed, the window
        # took its narrower natural width, and grew (and moved) only when the results came
        self.setMinimumWidth(max(self.minimumWidth(), wide))
        more = wide - self.width()
        if more <= 0:
            return
        self.resize(wide, self.height())
        if self.isVisible():
            from sprigcast.app.card import keep_on_screen

            self.move(self.x() - more // 2, self.y())
            keep_on_screen(self)

    def _show_upload_source(self, typed: bool = False) -> None:
        source = self.profile.extra.get("upload_source")
        if typed:
            text = "Typed in."
        elif source:
            text = f"Measured with {'a hidden Twitch test stream' if source == 'Twitch' else 'a speed test'}."
        else:
            text = "Not measured: type it in, or test again." if not self.profile.upload_kbps else ""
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
            self.profile.extra["measured_kbps"] = probe.upload_kbps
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
            grow = "You Picked"
        elif optimize.upload_is_the_limit(self.profile, self.collection):
            grow = "Your Upload Can Carry"  # the PC isn't what holds it back (user 2026-11-19)
        else:
            grow = "Your PC Can Grow To"
        # (Petal 0.7) the key for the green tiles: a green dot and its words, in Title Case
        self.grow_label.setText(f"<span style='color:{theme.ACCENT}'>●</span>&nbsp; "
                                + machine_words(tt(grow), title=True))
        p = self.profile
        encoder = tr("Graphics Card") if p.hardware else tr("Processor")
        self.stage_title.setText(tr("{name} · {value} · {kbps} kbps · {encoder}", name=name,
                                    value=optimize.step_text(quality), kbps=kbps, encoder=encoder))
        pc, upload = optimize.room(p, self.collection, quality)
        # What this setting takes, of the part that encodes, next to what is running now (optimize.room)
        self.pc_gauge.set(pc, "With What's Running Now", title=encoder)
        other = None if p.hardware else p.extra.get(optimize.GPU_BUSY)
        if p.hardware:
            other = p.extra.get(optimize.BUSY)
        self.now_gauge.setVisible(other is not None)  # only a reading that was taken (accuracy rule)
        if other is not None:
            self.now_gauge.set(round(float(other)), "In Use Now, Before This Setting",
                               title="Processor" if p.hardware else "Graphics Card")
        memory = p.extra.get(optimize.MEMORY_USED)
        self.memory_gauge.setVisible(memory is not None)
        if memory is not None:
            free = p.memory_gb * (100 - float(memory)) / 100
            self.memory_gauge.set(round(float(memory)), tr("{value} GB Free", value=format(free, ".0f")))
        self.upload_gauge.setVisible(p.wants_stream)
        self.upload_row.setVisible(p.wants_stream)
        usable = optimize.usable_upload(p)
        proven = (usable or 0) > (p.upload_kbps or 0)
        self.upload_gauge.set(upload, (f"Of {usable / 1000:.1f} Mbps" + (" (your streams)" if proven else ""))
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
        self.headline.setText(self._why())
        self.change_list.blockSignals(True)
        self.change_list.clear()
        for change in self.plan.changes:
            item = QListWidgetItem(tr("{label}\nNow: {now}", label=change.label, now=change.now), self.change_list)
            item.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(Qt.CheckState.Checked)
            item.setData(Qt.ItemDataRole.UserRole, change)
        self.change_list.blockSignals(False)
        _clear(self.change_rows)
        for n in range(self.change_list.count()):
            item = self.change_list.item(n)
            self.change_rows.addWidget(ChangeRow(item, item.data(Qt.ItemDataRole.UserRole)))
        if not self.plan.changes:
            pc, upload = optimize.room(self.profile, self.collection, self.plan.quality)
            # "Everything already fits" sat under "over its limit ... expect missed frames" when the stream was
            # already at the lightest stage (Lichen, Ubuntu VM, 0.6 build 5): nothing to change isn't "fits".
            fits = pc <= optimize.GREEN_PCT and (upload or 0) <= optimize.GREEN_PCT
            self.change_rows.addWidget(_label(tr("Everything already fits this PC. Nothing to change.") if fits else
                                              tr("Nothing left for Optimize to lower: these are already the "
                                                 "lightest settings it uses."), f"color: {theme.TEXT};"))
            self.change_rows.itemAt(0).widget().setWordWrap(True)
        self.notes.setText("\n".join(self.plan.notes))
        self.notes.setVisible(bool(self.plan.notes))
        self._say_restart()
        QTimer.singleShot(0, self, self._fit_height)  # once the chips and notes just changed are laid out

    def _why(self) -> str:
        """Why this quality: what holds it there (the PC or the upload), and when nothing green is left, what helps."""
        quality = self.plan.quality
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
        if not self.plan.changes:
            why += " " + tr("Your settings already match.")
        return machine_words(why)

    def _ticked(self) -> list:
        return [self.change_list.item(i).data(Qt.ItemDataRole.UserRole)
                for i in range(self.change_list.count())
                if self.change_list.item(i).checkState() == Qt.CheckState.Checked
                and self.change_list.item(i).data(Qt.ItemDataRole.UserRole) is not None]

    def _apply(self) -> None:
        self.chosen = self._ticked()
        measured = self.profile.extra.get("measured_kbps")
        if measured:  # kept only now: a cancelled Optimize keeps nothing it measured
            optimize.remember_measured(measured)
            log.info("optimize: the measured upload %s kbps (%s) is kept for the Stream doctor", measured,
                     self.profile.extra.get("upload_source") or "?")
        self.accept()

    def done(self, result: int) -> None:
        self._timer.stop()
        self._retest_timer.stop()
        super().done(result)
