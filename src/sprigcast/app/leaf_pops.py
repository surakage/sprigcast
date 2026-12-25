"""V1 pop-ups for the Chat Box and Gradient leaves (Petal's mockups 49, 50 and 53).

Chat Box: Settings | Style as one pill. Settings has the Look tiles (2 x 2, each a small drawing of the look) and
Box (Size W x H, Hide After, Platform Colors, Animated Emotes). Style has Colors (Text, Bubble, Background as
colour pills), Text and Shape (Font, Text Size, Corners) and Style Rules, folded, with a reset beside it.

Gradient: the gradient itself as a strip on top, Looks (six ready-made ones as tiles), Colors (Start, Middle, End
as colour pills; Middle may be none) and Shape (Round | Straight; Angle only for Straight, as round ignores it;
Size W x H).

values() gives the same keys as sources/chat.py DEFAULTS and store/gradient.py GradientSource.defaults.
"""

from __future__ import annotations

import logging
from typing import Any

from PySide6.QtCore import QRectF, QSize, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QFontMetricsF, QImage, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (
    QAbstractButton,
    QButtonGroup,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QSizePolicy,
    QSlider,
    QSpinBox,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from sprigcast.app import theme
from sprigcast.app.menu_look import V1Menu
from sprigcast.app.card import CardDialog, combo, section_title
from sprigcast.app.card import section as card_section
from sprigcast.app.live_stage import Switch
from sprigcast.app.media_dialog import Choice
from sprigcast.core import style
from sprigcast.core.lang import tr, tt

log = logging.getLogger(__name__)

NUMBER_STYLE = (  # (mockup 48, user 2026-12-03) the number big, bold and in the middle of its box
    f"QSpinBox {{ background: {theme.FIELD}; border: 1px solid {theme.FIELD_EDGE}; border-radius: 10px;"
    f" padding: 6px 4px; color: {theme.TEXT_BRIGHT}; font-size: 15px; font-weight: 700; }}"
    f"QSpinBox:focus {{ border-color: {theme.ACCENT}; }}"
    "QSpinBox::up-button, QSpinBox::down-button { subcontrol-origin: margin; width: 0px; height: 0px; border: none; }"
)
TILE_RADIUS = 12


def field_label(text: str) -> QLabel:
    """(user 2026-12-03 "clean up the text") a name above its box, crisp: the brightest ink in Dark, the deepest
    in Light, never a faded grey."""
    label = QLabel(tt(text))
    label.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; font-weight: 700; background: transparent;")
    return label


def crisp_pill(choice: QWidget) -> QWidget:
    """A Choice pill's words in bold, so the one not picked reads as clearly as the lit one."""
    choice.setStyleSheet(choice.styleSheet() + " #segmented QPushButton, #segmented QPushButton:checked"
                         " { font-weight: 700; }")
    for chip in choice.findChildren(QPushButton):
        from sprigcast.app.segmented import room_for_bold

        room_for_bold(chip)
    return choice


def lit_fill() -> QColor:
    """A picked tile's fill: the pick colour in Dark; in Light a soft green, so dark words stay readable on it."""
    return QColor(theme.SELECT_BG)  # (user 2026-12-03 "Switch to gray") the gray pick in both modes


def _card(title: str = "") -> tuple[QFrame, QVBoxLayout]:
    return card_section(tt(title) if title else "", 10)


def _number(value: Any, low: int, high: int, suffix: str = "", width: int | None = None) -> QSpinBox:
    """A number in its own box: (user 2026-12-03 "sized and center properly") as wide as its widest value and
    no wider, the number in the middle."""
    box = QSpinBox()
    box.setRange(low, high)
    box.setSuffix(suffix)
    try:
        box.setValue(int(value))
    except (TypeError, ValueError):
        box.setValue(low)
    box.setStyleSheet(NUMBER_STYLE)
    if width is None:
        from PySide6.QtGui import QFontMetrics

        bold = QFont(box.font())
        bold.setPixelSize(15)
        bold.setWeight(QFont.Weight.Bold)
        widest = max(QFontMetrics(bold).horizontalAdvance(f"{n}{suffix}") for n in (low, high))
        width = max(64, widest + 4 * 2 + 2 + 18)  # its padding, its edge, a little air each side
    box.setFixedSize(width, 36)
    box.setAlignment(Qt.AlignmentFlag.AlignCenter)
    return box


def _size_row(width: Any, height: Any) -> tuple[QHBoxLayout, QSpinBox, QSpinBox]:
    """W x H, two snug boxes and a quiet ×."""
    row = QHBoxLayout()
    row.setSpacing(10)
    w, h = _number(width, 1, 7680, width=84), _number(height, 1, 7680, width=84)
    w.setAccessibleName(tr("Width"))
    h.setAccessibleName(tr("Height"))
    times = QLabel("×")
    times.setStyleSheet(f"color: {theme.MUTED}; background: transparent;")
    row.addWidget(w)
    row.addWidget(times)
    row.addWidget(h)
    return row, w, h


def _switch_row(box: QVBoxLayout, text: str, on: bool, tip: str = "") -> Switch:
    row = QHBoxLayout()
    row.setSpacing(12)
    name = QLabel(tt(text))
    name.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; font-weight: 700; background: transparent;")
    switch = Switch()
    switch.setChecked(bool(on))
    switch.setCursor(Qt.CursorShape.PointingHandCursor)
    switch.setAccessibleName(tt(text))
    if tip:
        name.setToolTip(tr(tip))
        switch.setToolTip(tr(tip))
    row.addWidget(name, 1)
    row.addWidget(switch)
    box.addLayout(row)
    return switch


def _labelled(text: str, widget: QWidget | None = None, layout=None) -> QVBoxLayout:
    """A small name above its box (mockups 49-53: labels above, never squeezed beside)."""
    col = QVBoxLayout()
    col.setSpacing(6)
    col.addWidget(field_label(text))
    if widget is not None:
        col.addWidget(widget)
    if layout is not None:
        col.addLayout(layout)
    return col


def _qcolor(text: str) -> QColor:
    from sprigcast.app.color_picker import color_of

    return color_of(text)


def _checker(p: QPainter, rect: QRectF, cell: float = 5.0) -> None:
    p.save()
    p.setClipRect(rect, Qt.ClipOperation.IntersectClip)  # inside any rounded clip already set
    p.fillRect(rect, QColor("#ffffff"))
    y = rect.top()
    row = 0
    while y < rect.bottom():
        x = rect.left() + (cell if row % 2 else 0)
        while x < rect.right():
            p.fillRect(QRectF(x, y, cell, cell), QColor("#c8c8c8"))
            x += cell * 2
        y += cell
        row += 1
    p.restore()


class ColorPill(QPushButton):
    """(mockups 49, 50) A colour as a round dot and its code in a raised pill; a click opens the colour picker.
    A see-through colour shows Clear over a checker. optional: it may be none (shown as None; right-click to
    clear it)."""

    def __init__(self, value: str, on_change=None, optional: bool = False, parent: QWidget | None = None,
                 alpha: bool = True):
        super().__init__(parent)
        self.optional = optional
        self.alpha = alpha  # False: a solid colour only, the picker shows no Opacity (a Twitch reward's colour)
        self.on_change = on_change
        self._value = str(value or "").strip()
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAutoDefault(False)
        self.setFixedHeight(38)
        self.setMinimumWidth(104)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setStyleSheet(theme.button_style(17, "6px 6px 6px 38px")
                           + f"QPushButton {{ text-align: left; font-size: 13px; font-weight: 700; color: {theme.TEXT_BRIGHT};"
                           " min-height: 24px; max-height: 24px; }")  # pinned, or the app's min-height squares it
        self.clicked.connect(self._pick)
        if optional:
            self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
            self.customContextMenuRequested.connect(self._menu)
        self._show()

    def value(self) -> str:
        return self._value

    def set_value(self, value: str) -> None:
        self._value = str(value or "").strip()
        self._show()

    def _show(self) -> None:
        color = _qcolor(self._value) if self._value else QColor()
        if not self._value:
            text = tr("None")
        elif color.isValid() and color.alpha() == 0:
            text = tr("Clear")
        else:
            from sprigcast.app.color_picker import hex_of

            text = hex_of(color, alpha=False) if color.isValid() else self._value
        self.setText(text)
        self.setToolTip(tr("Pick a color") + (f" ({self._value})" if self._value else ""))
        self.update()

    def _pick(self) -> None:
        from sprigcast.app.color_picker import hex_of, pick_color

        current = _qcolor(self._value) if self._value else QColor("#ffffff")
        picked = pick_color(current if current.isValid() else QColor("#ffffff"), self, tr("Color"), alpha=self.alpha)
        if picked.isValid():
            self.set_value(hex_of(picked, alpha=self.alpha))
            if self.on_change:
                self.on_change()

    def _menu(self, pos) -> None:
        menu = V1Menu("", self)
        menu.addAction(tt("No Color")).triggered.connect(self._clear)
        menu.exec(self.mapToGlobal(pos))

    def _clear(self) -> None:
        self.set_value("")
        if self.on_change:
            self.on_change()

    def paintEvent(self, event) -> None:  # noqa: N802
        super().paintEvent(event)
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        dot = QRectF(10, (self.height() - 22) / 2, 22, 22)
        clip = QPainterPath()
        clip.addEllipse(dot)
        color = _qcolor(self._value) if self._value else QColor()
        if not self._value:
            p.setPen(QPen(QColor(theme.BUTTON_EDGE), 1.5, Qt.PenStyle.DashLine))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawEllipse(dot.adjusted(1, 1, -1, -1))
        else:
            p.save()
            p.setClipPath(clip)
            if color.alpha() < 255:
                _checker(p, dot, 4)
            p.fillRect(dot, color)
            p.restore()
            p.setPen(QColor(theme.BUTTON_EDGE))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawEllipse(dot)
        p.end()


class _Tile(QAbstractButton):
    """A checkable tile: a drawing on top, its name under it; the picked one has a green edge and a lit name."""

    def __init__(self, name: str, draw, size: QSize, picture_height: int, parent: QWidget | None = None):
        super().__init__(parent)
        self.name = name
        self.draw = draw
        self.picture_height = picture_height
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedHeight(size.height())
        self.setMinimumWidth(size.width())
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setAccessibleName(name)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover)  # repainted as the mouse comes and goes

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(self.minimumWidth(), self.height())


class LookTile(_Tile):
    """(mockup 49) A chat look: a raised tile with a small dark picture of the look, its name under it."""

    def paintEvent(self, _event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        on = self.isChecked()
        # (0.8 flat, Petal 423) as the picked kind in Add a Sound: only the picked look has a box (raised, a 2 px
        # bright edge); the others lie flat on the pane, lit on hover, ringed green when they have the keyboard
        if on or self.underMouse() or self.hasFocus():
            edge = theme.TEXT_BRIGHT if on else theme.ACCENT if self.hasFocus() else theme.PANE_LINE
            p.setPen(QPen(QColor(edge), 2 if on else 1))
            p.setBrush(QColor(theme.RAISED))
            p.drawRoundedRect(r.adjusted(0.5, 0.5, -0.5, -0.5), TILE_RADIUS, TILE_RADIUS)
        well = QRectF(r.left() + 9, r.top() + 9, r.width() - 18, self.picture_height)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("#0e1311"))
        p.drawRoundedRect(well, 8, 8)
        self.draw(p, well)
        font = QFont(self.font())
        font.setPixelSize(13)
        font.setWeight(QFont.Weight.Bold)
        while font.pixelSize() > 9 and QFontMetricsF(font).horizontalAdvance(tt(self.name)) > r.width() - 10:
            font.setPixelSize(font.pixelSize() - 1)  # a long name gets a little smaller, never cut
        p.setFont(font)
        p.setPen(QColor(theme.TEXT_BRIGHT))
        p.drawText(QRectF(r.left(), well.bottom() + 4, r.width(), r.bottom() - well.bottom() - 6),
                   Qt.AlignmentFlag.AlignCenter, tt(self.name))
        p.end()


_CHAT_TILES: dict[str, QImage] = {}
_CHAT_WAITING: list = []  # tiles to repaint once the pictures being drawn are back
_chat_drawing = False
_CHAT_BACKS: list = []


def _chat_frame(key: str):
    """A real little chat in the look (sources/chat.py draws it): two short lines. Pillow work: off the window's
    thread (drawn in the first paint it held the window 317 ms on the PC, build 9, Dew 2026-12-12)."""
    import time

    from sprigcast.chat import ChatMessage
    from sprigcast.chat.feed import Line
    from sprigcast.sources.chat import ChatBox

    now = time.monotonic()
    lines = [Line(ChatMessage("twitch", "Moplet", "hi garden!", color="#c9a6ff"), now),
             Line(ChatMessage("kick", "Hootlet", "LET'S GO", color="#ffd27f"), now)]
    ticker = key == "ticker"
    box = ChatBox({"chat_look": key, "width": 300 if ticker else 180, "height": 34 if ticker else 120,
                   "size": 13, "hide_after": 0})
    return box.draw(lines, now) if not ticker else box.frame(0.0) if box.draw(lines, 0.0) is not None else None


def _to_image(frame) -> QImage:
    h, w = frame.shape[:2]
    return QImage(frame.data, w, h, w * 4, QImage.Format.Format_RGBA8888).copy()


def _chat_tile_picture(key: str) -> QImage:
    """The look's little picture, made once a run (here and now: tests, or a tile drawn before the worker)."""
    if key not in _CHAT_TILES:
        _CHAT_TILES[key] = _to_image(_chat_frame(key))
    return _CHAT_TILES[key]


def _want_chat_tiles(keys, tiles) -> None:
    """Draw the looks' pictures not made yet on a worker; the tiles repaint as they come back."""
    global _chat_drawing
    _CHAT_WAITING.extend(tiles)
    missing = [k for k in keys if k not in _CHAT_TILES]
    if not missing:
        _repaint_chat_tiles()
        return
    if _chat_drawing:
        return
    _chat_drawing = True
    from PySide6.QtCore import QObject, Signal

    from sprigcast.core import workers

    class _Back(QObject):
        done = Signal(object)

    back = _Back()  # no parent: the worker may finish after the pop-up closed
    _CHAT_BACKS.append(back)  # kept alive (one small object a run)

    def landed(frames: dict) -> None:
        global _chat_drawing
        _chat_drawing = False
        for key, frame in frames.items():
            if frame is not None and key not in _CHAT_TILES:
                _CHAT_TILES[key] = _to_image(frame)
        _repaint_chat_tiles()

    def job() -> None:
        frames = {}
        try:
            for key in missing:
                try:
                    frames[key] = _chat_frame(key)
                except Exception:  # noqa: BLE001 (that tile is drawn here when it paints, as it used to)
                    log.exception("chat looks: couldn't draw the %s picture", key)
        finally:
            back.done.emit(frames)

    back.done.connect(landed, Qt.ConnectionType.QueuedConnection)
    workers.run(job, name="chat look pictures")


def _repaint_chat_tiles() -> None:
    import shiboken6

    for tile in _CHAT_WAITING:
        if isinstance(tile, QWidget) and shiboken6.isValid(tile):
            tile.update()
    _CHAT_WAITING.clear()


def _draw_chat_look(key: str):
    """The little picture on each chat look tile: the look itself, shrunk to the tile."""

    def draw(p: QPainter, well: QRectF) -> None:
        picture = _CHAT_TILES.get(key) if _chat_drawing else _chat_tile_picture(key)
        if picture is None:
            return  # being drawn on a worker: the dark well until it's back
        p.save()
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        p.setClipRect(well)
        scale = min(well.width() / picture.width(), well.height() / picture.height()) if key == "ticker" else \
            well.width() / picture.width()
        w, h = picture.width() * scale, picture.height() * scale
        p.drawImage(QRectF(well.left() + (well.width() - w) / 2, well.bottom() - h - (well.height() - h) / 2
                           * (key == "ticker"), w, h), picture)
        p.restore()

    return draw


def _gradient():
    """The Gradient plugin's module as the plugin loader loaded it (the class registered for its kind), never a
    second import of sprigcast.store.gradient: that re-registered the kind from another copy (Hemlock, S6)."""
    import sys

    from sprigcast.core.source import source_class

    cls = source_class("gradient")
    return sys.modules.get(cls.__module__) if cls is not None else None


def gradient_image(settings: dict[str, Any], width: int, height: int) -> QImage:
    """The gradient as store/gradient.py draws it, in the shape of width x height."""
    plugin = _gradient()
    if plugin is None:  # the plugin is off: nothing to draw
        img = QImage(max(1, width), max(1, height), QImage.Format.Format_RGBA8888)
        img.fill(0)
        return img
    frame = plugin.picture({**settings, "width": max(1, width), "height": max(1, height)})
    h, w = frame.shape[:2]
    return QImage(frame.data, w, h, w * 4, QImage.Format.Format_RGBA8888).copy()


class GradientStrip(QWidget):
    """(mockup 49) The gradient on top of its pop-up, a wide rounded strip, redrawn when a setting changes."""

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setFixedHeight(128)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.settings: dict[str, Any] = {}

    def show_settings(self, settings: dict[str, Any]) -> None:
        self.settings = dict(settings)
        self.update()

    def paintEvent(self, _event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        path = QPainterPath()
        path.addRoundedRect(r, 14, 14)
        p.setClipPath(path)
        _checker(p, r, 8)
        if self.settings:
            p.drawImage(r, gradient_image(self.settings, round(r.width()), round(r.height())))
        p.end()


class GradientTile(_Tile):
    """(mockup 49) A ready-made gradient: a rounded swatch of it, its name under; the picked one's name is green."""

    def paintEvent(self, _event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        on = self.isChecked()
        side = min(self.width() - 2, 52)
        swatch = QRectF((self.width() - side) / 2, 2, side, self.picture_height)
        path = QPainterPath()
        path.addRoundedRect(swatch, 10, 10)
        p.save()
        p.setClipPath(path)
        self.draw(p, swatch)
        p.restore()
        if on:
            p.setPen(QPen(QColor(theme.ACCENT), 2))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(swatch.adjusted(-1, -1, 1, 1), 11, 11)
        font = QFont(self.font())
        font.setPixelSize(12)
        font.setWeight(QFont.Weight.Bold)
        p.setFont(font)
        p.setPen(QColor(theme.TEXT_BRIGHT))
        p.drawText(QRectF(0, swatch.bottom() + 4, self.width(), self.height() - swatch.bottom() - 4),
                   Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop, tt(self.name))
        p.end()


def _same(a: Any, b: Any) -> bool:
    if isinstance(a, str) and isinstance(b, str):
        return a.strip().lower() == b.strip().lower()
    try:
        return float(a) == float(b)
    except (TypeError, ValueError):
        return a == b


# Chat Box -------------------------------------------------------------------------------------------------------

def _font_name(file_name: str) -> str:
    return " ".join(w.upper() if w in ("ms", "ui") else w.capitalize() for w in file_name.split())


class ChatBoxDialog(CardDialog):
    """(mockups 49, 50) The Chat Box leaf: Settings | Style. values() gives sources/chat.py's keys."""

    PAGES = ("Settings", "Style")

    def __init__(self, title: str, settings: dict[str, Any], parent: QWidget | None = None, primary: str = "Save"):
        from sprigcast.sources.chat import DEFAULTS, LOOKS

        super().__init__(title, parent, width=640)  # three look tiles a row, whole names
        from sprigcast.app.leaf_shell import LeafShell, leaf_name

        # (0.8 flat, Petal set 11) the leaf shape's bar, well and Name; the user's Look tiles (2026-12-08) and the
        # Settings | Style pages stay as they are, on the right
        shell = self.leaf_shell_parts = LeafShell(self, "chat")
        s = {**DEFAULTS, **{k: v for k, v in settings.items() if k in DEFAULTS}}
        self._opened_with = dict(s)
        self.defaults = dict(DEFAULTS)
        self.looks = LOOKS

        self.page_picker = Choice(tuple((i, name) for i, name in enumerate(self.PAGES)), 0, pill=True)
        crisp_pill(self.page_picker)
        for chip in self.page_picker.group.buttons():
            chip.setMinimumHeight(30)
        self.page_picker.group.idClicked.connect(self._show_page)
        self.pages = QStackedWidget()
        self.pages.addWidget(self._settings_page(s))
        self.pages.addWidget(self._style_page(s))
        right = QWidget()
        inside = QVBoxLayout(right)
        inside.setContentsMargins(16, 12, 16, 12)
        inside.setSpacing(12)
        inside.addWidget(self.page_picker)
        inside.addWidget(self.pages)
        shell.rows_box.addWidget(right)
        from sprigcast.app.card import SECTION_NAME

        for frame in self.pages.findChildren(QFrame):
            if frame.objectName() == SECTION_NAME:  # flat: titles over the rows, no card round them
                frame.setStyleSheet(f"#{SECTION_NAME} {{ background: transparent; border: none; }}")
                frame.layout().setContentsMargins(0, 4, 0, 4)
        shell.name(leaf_name() or tt("Chat"))
        shell.finish([])
        self.ok = self.add_buttons(tr(primary))
        self.foot_edge(16)
        self._show_page(0, fit=False)

    @staticmethod
    def _page() -> tuple[QWidget, QVBoxLayout]:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(12)
        return page, layout

    def _settings_page(self, s: dict[str, Any]) -> QWidget:
        page, layout = self._page()
        card, box = _card("Look")
        grid = QGridLayout()
        grid.setSpacing(10)
        self.look_group = QButtonGroup(self)
        self.look_tiles: dict[str, LookTile] = {}
        from sprigcast.sources.chat import TILE_ORDER

        self._kept_look = s["chat_look"]  # an older look with no tile (Big Text) stays until another is picked
        for i, key in enumerate(TILE_ORDER):  # the Chat Styles sheet's order (mockup 174), then the plain two
            tile = LookTile(self.looks[key].name, _draw_chat_look(key), QSize(118, 104), 66)
            tile.setChecked(key == s["chat_look"])
            self.look_group.addButton(tile)
            self.look_tiles[key] = tile
            grid.addWidget(tile, i // 3, i % 3)
        if s["chat_look"] not in self.looks:
            self.look_tiles["card"].setChecked(True)
        _want_chat_tiles(TILE_ORDER, list(self.look_tiles.values()))
        box.addLayout(grid)
        layout.addWidget(card)

        card, box = _card("Box")
        row = QHBoxLayout()
        row.setSpacing(18)
        size, self.width_box, self.height_box = _size_row(s["width"], s["height"])
        self.look_tiles["ticker"].toggled.connect(self._ticker_shape)
        row.addLayout(_labelled("Size", layout=size))
        self.hide_after = _number(s["hide_after"], 0, 3600, " s", width=84)
        self.hide_after.setToolTip(tr("Seconds before a message fades away. 0 keeps them up."))
        self.hide_after.setAccessibleName(tr("Hide After"))
        row.addLayout(_labelled("Hide After", self.hide_after))
        row.addStretch(1)
        box.addLayout(row)
        self.marks = _switch_row(box, "Platform Colors", s["platform_marks"],
                                 "A small bar in each platform's color: Twitch purple, YouTube red.")
        self.animate = _switch_row(box, "Animated Emotes", s["animate_emotes"],
                                   "Off: each emote shows its first picture.")
        layout.addWidget(card)
        layout.addStretch(1)
        return page

    def _style_page(self, s: dict[str, Any]) -> QWidget:
        page, layout = self._page()
        card, box = _card("Colors")
        grid = QGridLayout()
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(6)
        self.text_color = ColorPill(s["text_color"])
        self.bubble_color = ColorPill(s["bubble_color"])
        self.background_color = ColorPill(s["background_color"])
        for i, (name, pill) in enumerate((("Text", self.text_color), ("Bubble", self.bubble_color),
                                          ("Background", self.background_color))):
            pill.setAccessibleName(tt(name))
            grid.addWidget(field_label(name), 0, i)
            grid.addWidget(pill, 1, i)
        box.addLayout(grid)
        layout.addWidget(card)

        card, box = _card("Text and Shape")
        self.font_box = combo()
        self.font_box.setEditable(True)  # a font file of your own still works
        files = sorted(((name, f) for name, f in style.FONT_FILES.items() if f), key=lambda nf: nf[0])
        for name, file in files:
            self.font_box.addItem(_font_name(name), file)
        at = self.font_box.findData(s["font"])
        if at < 0:
            self.font_box.addItem(str(s["font"]), s["font"])
            at = self.font_box.count() - 1
        self.font_box.setCurrentIndex(at)
        self.font_box.setAccessibleName(tt("Font"))
        box.addLayout(_labelled("Font", self.font_box))
        row = QHBoxLayout()
        row.setSpacing(12)
        self.size_box = _number(s["size"], 8, 200)  # (user 2026-12-03) snug, the number in the middle
        self.size_box.setAccessibleName(tt("Text Size"))
        row.addLayout(_labelled("Text Size", self.size_box))
        self.corners = Choice(style.CORNERS, s["corners"] if s["corners"] in style.CORNER_NAMES else "round", pill=True)
        crisp_pill(self.corners)
        for chip in self.corners.group.buttons():
            chip.setMinimumHeight(28)
        row.addLayout(_labelled("Corners", self.corners), 1)
        box.addLayout(row)
        layout.addWidget(card)

        card, box = _card()
        head = QHBoxLayout()
        head.setSpacing(6)
        head.addWidget(section_title(tt("Style Rules")))
        head.addStretch(1)
        from sprigcast.app import icons

        self.reset = QPushButton()
        self.reset.setIcon(icons.icon("reload", theme.TEXT_BRIGHT, 16))
        self.reset.setIconSize(QSize(16, 16))
        self.reset.setFixedSize(30, 30)
        self.reset.setToolTip(tt("Reset Style"))
        self.reset.setAccessibleName(tt("Reset Style"))
        self.reset.setAutoDefault(False)
        self.reset.setCursor(Qt.CursorShape.PointingHandCursor)
        self.reset.setStyleSheet(f"QPushButton {{ background: {theme.RAISED}; border: 1px solid {theme.EDGE};"
                                 " border-radius: 15px; }"
                                 f"QPushButton:hover {{ background: {theme.RAISED_HOVER}; border-color: {theme.ACCENT}; }}")
        self.reset.clicked.connect(self._reset_style)
        head.addWidget(self.reset)
        self.fold = QPushButton()
        self.fold.setFixedSize(30, 30)
        self.fold.setIconSize(QSize(16, 16))
        self.fold.setAutoDefault(False)
        self.fold.setCursor(Qt.CursorShape.PointingHandCursor)
        self.fold.setStyleSheet("QPushButton { background: transparent; border: none; }")
        self.fold.clicked.connect(lambda: self._show_rules(not self.rules.isVisible()))
        head.addWidget(self.fold)
        box.addLayout(head)
        self.rules = QPlainTextEdit(str(s["custom_look"]))
        self.rules.setFixedHeight(136)
        self.rules.setTabChangesFocus(True)
        # Only rules the pickers above don't have: example colours and a font here read as the chat's own and
        # disagreed with the pickers (Dew, 0.6 test build 4)
        self.rules.setPlaceholderText(tr("Extra rules on top of the choices above, one per line. For example:\n"
                                         "glow: 10 pink\nshadow: off"))
        self.rules.setStyleSheet(f"QPlainTextEdit {{ background: {theme.FIELD}; border: 1px solid {theme.FIELD_EDGE};"
                                 f" border-radius: 10px; padding: 8px; color: {theme.TEXT_BRIGHT}; font-weight: 700;"
                                 f" {theme.MONO_CSS} }} QPlainTextEdit:focus {{ border-color: {theme.ACCENT}; }}")
        self.rules.setAccessibleName(tt("Style Rules"))
        box.addWidget(self.rules)
        self.rules_note = QLabel()
        self.rules_note.setWordWrap(True)
        self.rules_note.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; background: transparent;")
        box.addWidget(self.rules_note)
        self.rules.textChanged.connect(self._check_rules)
        self._check_rules()
        layout.addWidget(card)
        layout.addStretch(1)
        self._show_rules(True)
        return page

    def _show_rules(self, shown: bool) -> None:
        from sprigcast.app import icons

        self.rules.setVisible(shown)
        self.rules_note.setVisible(shown and bool(self.rules_note.text()))
        self.fold.setIcon(icons.icon("chevron-up" if shown else "chevron-down", theme.TEXT_BRIGHT, 16))
        self.fold.setToolTip(tt("Hide") if shown else tt("Show"))
        if self.isVisible():
            QTimer.singleShot(0, self, self.adjustSize)

    def _check_rules(self) -> None:
        problems = style.look_problems(self.rules.toPlainText())
        self.rules_note.setText(tr("Skipped: ") + "; ".join(problems) if problems else "")
        self.rules_note.setVisible(bool(problems) and self.rules.isVisible())

    def _reset_style(self) -> None:
        d = self.defaults
        self.text_color.set_value(d["text_color"])
        self.bubble_color.set_value(d["bubble_color"])
        self.background_color.set_value(d["background_color"])
        self.font_box.setCurrentIndex(max(0, self.font_box.findData(d["font"])))
        self.size_box.setValue(int(d["size"]))
        self.corners.set_value(d["corners"])
        self.rules.setPlainText(str(d["custom_look"]))

    def _show_page(self, index: int, fit: bool = True) -> None:
        for i in range(self.pages.count()):
            self.pages.widget(i).setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Preferred
                                               if i == index else QSizePolicy.Policy.Ignored)
        self.pages.setCurrentIndex(index)
        self.page_picker.set_value(index)
        self.pages.updateGeometry()
        if fit and self.isVisible():
            QTimer.singleShot(0, self, self.adjustSize)

    def _font(self) -> str:
        typed = self.font_box.currentText().strip()
        at = self.font_box.findText(typed)
        return str(self.font_box.itemData(at)) if at >= 0 else typed

    def _ticker_shape(self, on: bool) -> None:
        """Bottom Ticker picked on a tall box: it becomes one wide line; picking a box look on a line makes it tall
        again. A size the streamer set to fit either way stays."""
        w, h = self.width_box.value(), self.height_box.value()
        if on and h > 160:
            self.width_box.setValue(max(w, 1200))
            self.height_box.setValue(64)
        elif not on and h < 120:
            self.width_box.setValue(480)
            self.height_box.setValue(640)

    def values(self) -> dict[str, Any]:
        look = next((k for k, t in self.look_tiles.items() if t.isChecked()), self._kept_look)
        return {
            "width": self.width_box.value(),
            "height": self.height_box.value(),
            "hide_after": self.hide_after.value(),
            "platform_marks": self.marks.isChecked(),
            "animate_emotes": self.animate.isChecked(),
            "chat_look": look,
            "font": self._font() or self.defaults["font"],
            "size": self.size_box.value(),
            "text_color": self.text_color.value() or self.defaults["text_color"],
            "bubble_color": self.bubble_color.value() or "#00000000",
            "background_color": self.background_color.value() or "#00000000",
            "corners": self.corners.value(),
            "custom_look": self.rules.toPlainText(),
        }

    def accept(self) -> None:
        changed = sorted(k for k, v in self.values().items() if v != self._opened_with.get(k))
        log.info("chat box %r: Save, changed %s", self.windowTitle(), ", ".join(changed) or "nothing")
        super().accept()


# Gradient -------------------------------------------------------------------------------------------------------

class GradientDialog(CardDialog):
    """(mockups 49, 53) The Gradient leaf. values() gives store/gradient.py's keys."""

    def __init__(self, title: str, settings: dict[str, Any], parent: QWidget | None = None, primary: str = "Save"):
        plugin = _gradient()
        super().__init__(title, parent, width=440)
        from sprigcast.app.by_bloom import title_icon

        self.add_close(*title_icon("gradient"))
        defaults = plugin.GradientSource.defaults if plugin is not None else {}
        s = {**defaults, **{k: v for k, v in settings.items() if k in defaults}}
        self._opened_with = dict(s)
        self.looks: dict[str, dict] = dict(plugin.GradientSource.looks if plugin is not None else {})

        self.strip = GradientStrip()
        self.body.addWidget(self.strip)

        card, box = _card("Looks")
        row = QHBoxLayout()
        row.setSpacing(4)
        self.look_tiles: dict[str, GradientTile] = {}
        for name, look in self.looks.items():
            def draw(p: QPainter, r: QRectF, look=look) -> None:
                _checker(p, r, 5)
                p.drawImage(r, gradient_image(look, 160, 112))

            tile = GradientTile(name, draw, QSize(46, 64), 36)
            tile.setCheckable(True)
            tile.clicked.connect(lambda _=False, v=look: self._use_look(v))
            self.look_tiles[name] = tile
            row.addWidget(tile, 1)
        box.addLayout(row)
        self.body.addWidget(card)

        card, box = _card("Colors")
        grid = QGridLayout()
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(6)
        self.start = ColorPill(s["start_color"], self._changed)
        self.middle = ColorPill(s["middle_color"], self._changed, optional=True)
        self.end = ColorPill(s["end_color"], self._changed)
        self.middle.setToolTip(tr("Pick a color for the middle, or right-click for none (two colors)."))
        for i, (name, pill) in enumerate((("Start", self.start), ("Middle", self.middle), ("End", self.end))):
            pill.setAccessibleName(tt(name))
            grid.addWidget(field_label(name), 0, i)
            grid.addWidget(pill, 1, i)
        box.addLayout(grid)
        self.body.addWidget(card)

        card, box = _card("Shape")
        SHAPES = getattr(plugin, "SHAPES", (("round", "Round"), ("straight", "Straight")))
        self.shape = Choice(SHAPES, s["shape"] if s["shape"] in dict(SHAPES) else "straight", pill=True)
        crisp_pill(self.shape)
        for chip in self.shape.group.buttons():
            chip.setMinimumHeight(30)
        self.shape.group.idClicked.connect(lambda _i: self._changed())
        box.addWidget(self.shape)
        self.angle_row = QWidget()
        self.angle_row.setStyleSheet("background: transparent;")
        angle_col = QVBoxLayout(self.angle_row)
        angle_col.setContentsMargins(0, 2, 0, 0)
        angle_col.setSpacing(6)
        angle_col.addWidget(field_label("Angle"))
        line = QHBoxLayout()
        line.setSpacing(12)
        self.angle_slider = QSlider(Qt.Orientation.Horizontal)
        self.angle_slider.setRange(0, 360)
        self.angle_slider.setCursor(Qt.CursorShape.PointingHandCursor)
        self.angle_slider.setAccessibleName(tt("Angle"))
        self.angle = _number(s["angle"], 0, 360, "°")
        # (user 2026-12-03 "not centered") the digits in the middle and the ° hanging after them, as a reader sees it
        self.angle.setStyleSheet(NUMBER_STYLE.replace("padding: 6px 4px", "padding: 6px 4px 6px 12px"))
        self.angle.setAccessibleName(tt("Angle"))
        self.angle_slider.setValue(self.angle.value())
        self.angle_slider.valueChanged.connect(self.angle.setValue)
        self.angle.valueChanged.connect(self.angle_slider.setValue)
        self.angle.valueChanged.connect(lambda _v: self._changed())
        line.addWidget(self.angle_slider, 1)
        line.addWidget(self.angle)
        angle_col.addLayout(line)
        box.addWidget(self.angle_row)
        size, self.width_box, self.height_box = _size_row(s["width"], s["height"])
        size.addStretch(1)
        box.addLayout(_labelled("Size", layout=size))
        for number in (self.width_box, self.height_box):
            number.valueChanged.connect(lambda _v: self._changed())
        self.body.addWidget(card)

        self.ok = self.add_buttons(tr(primary))
        self._changed(fit=False)

    def _use_look(self, look: dict) -> None:
        self.shape.set_value(look.get("shape", "straight"))
        self.start.set_value(look.get("start_color", ""))
        self.middle.set_value(look.get("middle_color", ""))
        self.end.set_value(look.get("end_color", ""))
        if "angle" in look:
            self.angle.setValue(int(look["angle"]))
        self._changed()

    def _changed(self, fit: bool = True) -> None:
        values = self.values()
        round_shape = values["shape"] == "round"
        if self.angle_row.isVisible() == round_shape or not self.isVisible():
            self.angle_row.setVisible(not round_shape)  # (mockup 53) round ignores the angle
            if fit and self.isVisible():
                QTimer.singleShot(0, self, self.adjustSize)
        self.strip.show_settings(values)
        for name, tile in self.look_tiles.items():
            look = self.looks[name]
            keys = [k for k in look if not (k == "angle" and look.get("shape") == "round")]
            tile.setChecked(all(_same(values.get(k), look[k]) for k in keys))

    def values(self) -> dict[str, Any]:
        return {
            "shape": self.shape.value(),
            "start_color": self.start.value() or "#00000000",
            "middle_color": self.middle.value(),
            "end_color": self.end.value() or "#00000000",
            "angle": self.angle.value(),
            "width": self.width_box.value(),
            "height": self.height_box.value(),
        }

    def accept(self) -> None:
        changed = sorted(k for k, v in self.values().items() if v != self._opened_with.get(k))
        log.info("gradient %r: Save, changed %s", self.windowTitle(), ", ".join(changed) or "nothing")
        super().accept()
