"""File > Recordings > Trim and Export (C1, creator list 2026-12-09): cut the start and end off a recording or a
replay and save it as an MP4, as it is or cropped to vertical for Shorts, Reels and TikTok.

The cutting is Root's sprigcast.output.trim: "As Recorded" copies without re-encoding (seconds, no CPU), "Vertical"
makes a 720x1280 clip on a worker: Full Screen, or a round or square facecam over it (app/vertical_layout.py). This
window picks the times, the shape and the layout, shows the picture at the start (one frame, read on a worker when a
slider is let go), and reports progress.
"""

from __future__ import annotations

import logging
from pathlib import Path

import threading
import time

from PySide6.QtCore import QObject, QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QImage, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import (QAbstractButton, QFrame, QHBoxLayout, QLabel, QLineEdit, QProgressBar, QPushButton,
                               QSizePolicy, QSlider,
                               QVBoxLayout, QWidget)

from sprigcast.app import icons, pop_look, theme
from sprigcast.app.card import CardDialog, FIELD_STYLE, field_label, section
from sprigcast.core.lang import tr, tt

log = logging.getLogger(__name__)

PICTURE = (640, 360)  # (Petal's Build pop-ups s16) the big picture; Vertical draws its boxes on it
SMALL_PICTURE = (560, 315)  # on a screen under 1240 px wide (Play Clip and Whole Recording turn to icons)
SIDE = 300  # the Shape and Layout column
EDGE = 14  # (0.8 flat) the panes' left edge: bars, rows and the stage
BAR_TALL = 40  # a pane's tinted title bar
LAYOUT_ROW = 40
STRIP_FRAMES = 12  # pictures along the film strip, read once on a worker
STRIP_TALL = 54
HANDLE_YELLOW = "#f2c230"  # the start and end handles, bright on both themes (theme.WARN is brown in Light)
PLAY_FPS = 15  # Play Clip: the clip in the big picture, light (no sound; your own player has that)
POLL_MS = 200
VIDEOS = "Videos (*.mp4 *.mkv *.mov *.flv *.ts);;All files (*)"


def clock(seconds: float) -> str:
    """0:07, 12:30, 1:02:03."""
    whole = max(0, int(round(seconds)))
    hours, rest = divmod(whole, 3600)
    minutes, secs = divmod(rest, 60)
    return f"{hours}:{minutes:02d}:{secs:02d}" if hours else f"{minutes}:{secs:02d}"


def frame_at(src: Path, seconds: float, size: tuple[int, int] = PICTURE) -> QImage | None:
    """The picture at `seconds` (decoded on from the keyframe before it), fitted into size. None if unreadable.
    Run on a worker: it opens and decodes the file."""
    import av

    try:
        with av.open(str(src)) as f:
            video = next((s for s in f.streams if s.type == "video"), None)
            if video is None:
                return None
            f.seek(int(max(0.0, seconds) * 1_000_000), any_frame=False, backward=True)
            for count, frame in enumerate(f.decode(video)):
                # (Dew, 0.7 test build 4: the Record menu's Last Recording was black) the keyframe before
                # `seconds` can be the file's first frame, black before the garden draws: decode on to the time
                # asked for (a keyframe's gap at most, ~300 frames)
                if frame.time is not None and frame.time + 0.02 < seconds and count < 300:
                    continue
                import numpy as np

                # (Lichen, 0.7-3) at 854 wide the decoder's rows are padded: the array isn't C-contiguous and
                # QImage refused its buffer (BufferError), so Trim said "No picture"
                picture = np.ascontiguousarray(frame.to_ndarray(format="rgb24"))
                h, w = picture.shape[:2]
                image = QImage(picture.data, w, h, 3 * w, QImage.Format.Format_RGB888).copy()
                return image.scaled(*size, Qt.AspectRatioMode.KeepAspectRatio,
                                    Qt.TransformationMode.SmoothTransformation)
    except Exception:  # noqa: BLE001 - a picture we can't read: the window works without it
        log.debug("trim: no picture at %.1f s in %s", seconds, src, exc_info=True)
    return None


def parse_clock(text: str) -> float | None:
    """1:41, 1:02:03, or plain seconds; None when it isn't a time."""
    parts = text.strip().split(":")
    try:
        numbers = [float(p) for p in parts]
    except ValueError:
        return None
    if not numbers or len(numbers) > 3 or any(n < 0 for n in numbers):
        return None
    seconds = 0.0
    for n in numbers:
        seconds = seconds * 60 + n
    return seconds


class TrimPicture(QLabel):
    """The picture at the play line (As Recorded; Vertical shows it with its boxes instead)."""

    def __init__(self, size: tuple[int, int] = PICTURE):
        super().__init__()
        self.setFixedSize(*size)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setStyleSheet(f"background: #000000; border-radius: 12px; color: {theme.LABEL};")
        self.image: QImage | None = None

    def show_image(self, image: QImage | None) -> None:
        self.image = image
        self.setText("" if image is not None else tr("No picture"))
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        if self.image is None:
            super().paintEvent(event)
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        path = QPainterPath()
        path.addRoundedRect(QRectF(self.rect()), 12, 12)
        p.fillPath(path, QColor("#000000"))
        p.setClipPath(path)
        image = self.image.scaled(self.width(), self.height(), Qt.AspectRatioMode.KeepAspectRatio,
                                  Qt.TransformationMode.SmoothTransformation)
        p.drawImage(int((self.width() - image.width()) / 2), int((self.height() - image.height()) / 2), image)
        p.end()


class FilmStrip(QWidget):
    """The recording along a strip of pictures: yellow handles for the start and end, a white play line. Drag a
    handle to trim, anywhere else to move the play line."""

    moved = Signal(str, float)  # "start" | "end" | "play", seconds
    let_go = Signal(str)

    def __init__(self, length: float):
        super().__init__()
        self.length = max(0.001, length)
        self.start, self.end, self.play = 0.0, length, 0.0
        self.pictures: list[QImage | None] = [None] * STRIP_FRAMES
        self._dragging: str | None = None
        self.setFixedHeight(STRIP_TALL + 8)
        self.setMinimumWidth(320)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def _x(self, seconds: float) -> float:
        room = self._room()
        return room.left() + room.width() * min(1.0, max(0.0, seconds / self.length))

    def _seconds(self, x: float) -> float:
        room = self._room()
        return min(self.length, max(0.0, (x - room.left()) / max(1.0, room.width()) * self.length))

    def _room(self) -> QRectF:
        return QRectF(10, 4, self.width() - 20, STRIP_TALL)

    def set_times(self, start: float, end: float, play: float | None = None) -> None:
        self.start, self.end = start, end
        if play is not None:
            self.play = play
        self.update()

    def paintEvent(self, _event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        room = self._room()
        outer = QPainterPath()
        outer.addRoundedRect(QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), 12, 12)
        p.fillPath(outer, QColor(theme.RAISED))
        p.setPen(QPen(QColor(theme.SECTION_EDGE), 1))
        p.drawPath(outer)
        step = room.width() / STRIP_FRAMES
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        for i, picture in enumerate(self.pictures):
            cell = QRectF(room.left() + i * step + 1.5, room.top() + 3, step - 3, room.height() - 6)
            tile = QPainterPath()
            tile.addRoundedRect(cell, 4, 4)
            p.save()
            p.setClipPath(tile)
            if picture is None:
                p.fillPath(tile, QColor(theme.CARD))
            else:
                scaled = picture.scaled(int(cell.width()) + 1, int(cell.height()) + 1,
                                        Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                                        Qt.TransformationMode.SmoothTransformation)
                p.drawImage(QPointF(cell.center().x() - scaled.width() / 2, cell.center().y() - scaled.height() / 2),
                            scaled)
            p.restore()
        x0, x1 = self._x(self.start), self._x(self.end)
        dim = QColor(0, 0, 0, 120)  # outside the clip: dimmed
        p.fillRect(QRectF(room.left(), room.top(), x0 - room.left(), room.height()), dim)
        p.fillRect(QRectF(x1, room.top(), room.right() - x1, room.height()), dim)
        yellow = QColor(HANDLE_YELLOW)
        p.setPen(QPen(yellow, 3))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRoundedRect(QRectF(x0, room.top() - 1, max(2.0, x1 - x0), room.height() + 2), 6, 6)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(yellow)
        for x in (x0, x1):
            p.drawRoundedRect(QRectF(x - 5, room.top() + 4, 10, room.height() - 8), 4, 4)
        xp = self._x(self.play)
        p.setBrush(QColor("#ffffff"))
        p.drawRoundedRect(QRectF(xp - 1.5, room.top() - 2, 3, room.height() + 4), 1.5, 1.5)
        p.end()

    def _which(self, x: float) -> str:
        near = 12
        to_start, to_end = abs(x - self._x(self.start)), abs(x - self._x(self.end))
        if min(to_start, to_end) <= near:
            return "start" if to_start <= to_end else "end"
        return "play"

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if not self.isEnabled():
            return
        self._dragging = self._which(event.position().x())
        self.moved.emit(self._dragging, self._seconds(event.position().x()))

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if self._dragging is not None:
            self.moved.emit(self._dragging, self._seconds(event.position().x()))
        else:
            self.setCursor(Qt.CursorShape.SizeHorCursor if self._which(event.position().x()) != "play"
                           else Qt.CursorShape.PointingHandCursor)

    def mouseReleaseEvent(self, _event) -> None:  # noqa: N802
        if self._dragging is not None:
            self.let_go.emit(self._dragging)
        self._dragging = None


class TimeBox(QLineEdit):
    """A Start or End time: snug to its widest value, the number centred; Enter or leaving it sets it."""

    def __init__(self, widest: str):
        super().__init__()
        self.setStyleSheet(FIELD_STYLE + "QLineEdit { font-weight: 800; }")
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setFixedWidth(self.fontMetrics().horizontalAdvance(widest) + 44)
        self.setMinimumHeight(34)


class LayoutTile(QAbstractButton):
    """A layout (Full Screen, Round Cam, Square Cam): a small phone with it, and its name beside."""

    def __init__(self, kind: str, words: str):
        super().__init__()
        self.kind = kind
        self.words = words
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover, True)
        self.setFixedHeight(LAYOUT_ROW)  # (0.8 flat, Petal pc-08) a flat row over a hairline
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        self.setAccessibleName(words)

    def paintEvent(self, _event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        on, enabled = self.isChecked(), self.isEnabled()
        full = QRectF(self.rect())
        p.setPen(Qt.PenStyle.NoPen)
        if enabled and (on or self.underMouse()):  # the picked row raised, the one under the pointer lit
            p.setBrush(QColor(theme.RAISED if on else theme.SELECT_BG))
            p.drawRect(full.adjusted(0, 0, 0, -1))
        p.setBrush(QColor(theme.PANE_LINE))
        p.drawRect(QRectF(full.x(), full.bottom() - 1, full.width(), 1))
        box = full.adjusted(EDGE - 2, 0, -EDGE, -1)
        phone = QRectF(0, 0, 14, 24)
        phone.moveCenter(QPointF(box.left() + 9, box.center().y()))
        game = QColor("#4b5a8c" if enabled else theme.BUTTON_OFF_EDGE)
        cam = QColor(theme.ACCENT if enabled else theme.MUTED)
        p.setBrush(game)
        p.drawRoundedRect(phone, 3, 3)
        if self.kind == "round":
            p.setBrush(cam)
            p.drawEllipse(QPointF(phone.center().x(), phone.top() + 6), 4, 4)
        elif self.kind == "square":
            p.setBrush(cam)
            p.drawRoundedRect(QRectF(phone.left() + 2, phone.top() + 2, 10, 8), 2, 2)
        p.setPen(QColor(theme.TEXT_BRIGHT if enabled else theme.MUTED))
        font = self.font()
        font.setPixelSize(13)
        font.setBold(True)
        p.setFont(font)
        words = QRectF(box.left() + 30, box.top(), box.width() - 52, box.height())
        p.drawText(words, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                   p.fontMetrics().elidedText(self.words, Qt.TextElideMode.ElideRight, int(words.width())))
        if on and enabled:  # (Petal pc-08) the picked row's ✓ at the right
            p.setPen(QColor(theme.ACCENT))
            p.drawText(QRectF(box.right() - 18, box.top(), 18, box.height()),
                       Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, "✓")
        p.end()


class ShapeTile(QAbstractButton):
    """As Recorded or Vertical 9:16: a small frame of that shape over its name."""

    def __init__(self, shape: str, words: str):
        super().__init__()
        self.shape = shape
        self.words = words
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedHeight(80)
        self.setAccessibleName(words)

    def paintEvent(self, _event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        on = self.isChecked()
        box = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        p.setPen(QPen(QColor(theme.TEXT_BRIGHT if on else theme.SECTION_EDGE), 2 if on else 1))
        p.setBrush(QColor(theme.RAISED))
        p.drawRoundedRect(box, 12, 12)
        frame = QRectF(0, 0, 46, 26) if self.shape == "horizontal" else QRectF(0, 0, 17, 30)
        frame.moveCenter(QPointF(box.center().x(), box.top() + 26))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("#4b5a8c"))
        p.drawRoundedRect(frame, 4, 4)
        p.setPen(QColor(theme.TEXT_BRIGHT))
        font = self.font()
        font.setPixelSize(14)
        font.setBold(True)
        p.setFont(font)
        p.drawText(QRectF(box.left(), box.bottom() - 32, box.width(), 26), Qt.AlignmentFlag.AlignCenter, self.words)
        p.end()


def _pane_section(title: str, top_line: bool = False, margins=(EDGE, 10, EDGE, 12)):
    """(0.8 flat, Petal pc-08) a part of the side pane: a tinted title bar over a hairline, its contents under it.
    Returns (the part, the layout under the bar, the bar)."""
    frame = QWidget()
    frame.setStyleSheet("background: transparent;")
    outer = QVBoxLayout(frame)
    outer.setContentsMargins(0, 0, 0, 0)
    outer.setSpacing(0)
    bar = QFrame()
    bar.setObjectName("trimBar")
    top = f" border-top: 1px solid {theme.PANE_LINE};" if top_line else ""
    bar.setStyleSheet(f"#trimBar {{ background: {theme.PANE_TITLE}; border: none;{top}"
                      f" border-bottom: 1px solid {theme.PANE_LINE}; }}")
    bar.setFixedHeight(BAR_TALL + (1 if top_line else 0))
    line = QHBoxLayout(bar)
    line.setContentsMargins(EDGE, 0, EDGE, 0)
    line.setSpacing(8)
    words = QLabel(tt(title))
    words.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; font-size: 14px; font-weight: 800; background: transparent;")
    line.addWidget(words)
    outer.addWidget(bar)
    box = QVBoxLayout()
    box.setContentsMargins(*margins)
    box.setSpacing(10)
    outer.addLayout(box)
    return frame, box, bar


class _Frames(QObject):
    strip = Signal(int, object)  # film strip picture i
    played = Signal(float, object)  # Play Clip: (seconds, picture), or (-1, None) when it ends


def _slider(most: int) -> QSlider:
    """Start and End are kept here (whole seconds): the strip, the boxes and the export all read them."""
    slider = QSlider(Qt.Orientation.Horizontal)
    slider.setRange(0, most)
    return slider


class TrimWindow(CardDialog):
    """(Petal's Build pop-ups s16) A big picture with a film strip under it (yellow start and end, a white play
    line), Start / End boxes and the Length, Play Clip and Whole Recording; Shape and Layout cards at the right."""

    def __init__(self, src: Path, parent: QWidget | None = None, length: float | None = None):
        from sprigcast.app.segmented import Segmented
        from sprigcast.app.vertical_layout import KINDS, LayoutEditor
        from sprigcast.output import trim

        from sprigcast.app.card import screen_room

        room = screen_room(parent) if parent is not None else None
        self.small = room is not None and room.width() < 1240
        self.big = SMALL_PICTURE if self.small else PICTURE
        super().__init__(tt("Trim and Export"), parent, width=self.big[0] + 2 * EDGE + 1 + SIDE + 12)
        # (0.8 flat, Petal pc-08) the head bar: the trim mark, the title, the file's name on a tag; Cancel closes
        self.flat_shell(("film", "yellow"))
        self.body.setContentsMargins(0, 0, 0, 0)
        self.body.setSpacing(0)
        self.src = Path(src)
        self.length = trim.duration(self.src) if length is None else float(length)
        self._job = None
        self._picture_job = None
        self._stop = False
        self._share = 0.0
        self._play_stop: threading.Event | None = None
        self.made: Path | None = None
        self._frames = _Frames(self)
        self._frames.strip.connect(self._strip_picture, Qt.ConnectionType.QueuedConnection)
        self._frames.played.connect(self._played, Qt.ConnectionType.QueuedConnection)
        top = self._head.layout()
        top.setStretchFactor(self.heading, 0)
        name = QLabel(self.src.name)
        name.setStyleSheet(pop_look.TAG + "QLabel { padding: 3px 10px; font-weight: 800; }")
        name.setToolTip(str(self.src))
        top.addWidget(name)
        top.addStretch(1)

        columns = QHBoxLayout()
        columns.setContentsMargins(0, 0, 0, 0)
        columns.setSpacing(0)
        left_card = QWidget()
        left_card.setStyleSheet("background: transparent;")
        left = QVBoxLayout(left_card)
        left.setContentsMargins(EDGE, EDGE, EDGE, 12)
        left.setSpacing(10)
        self.layout_editor = LayoutEditor(own_kind_row=False, source_size=self.big, place_pictures=False,
                                          phone_size=(112, 199))
        # the stage: black, as a player's, with the picture (or the boxes, for Vertical) in the middle
        stage = QFrame()
        stage.setObjectName("trimStage")
        stage.setStyleSheet("#trimStage { background: #000000; border-radius: 12px; }")
        stage.setMinimumSize(*self.big)
        stage_box = QVBoxLayout(stage)
        stage_box.setContentsMargins(0, 0, 0, 0)
        self.picture = TrimPicture(self.big)
        stage_box.addStretch(1)
        stage_box.addWidget(self.picture, 0, Qt.AlignmentFlag.AlignHCenter)
        stage_box.addWidget(self.layout_editor.source, 0, Qt.AlignmentFlag.AlignHCenter)
        stage_box.addStretch(1)
        self.layout_editor.source.hide()
        self.stage_hint = QLabel(stage)
        self.stage_hint.setStyleSheet("QLabel { background: rgba(8, 12, 10, 200); color: #ffffff; font-weight: 800;"
                                      " font-size: 13px; border-radius: 9px; padding: 5px 10px; }")
        self.stage_hint.hide()
        self.stage = stage
        left.addWidget(stage, 1)
        most = max(1, int(self.length))
        self.start_slider, self.end_slider = _slider(most), _slider(most)
        self.end_slider.setValue(most)
        self.strip = FilmStrip(self.length)
        self.strip.moved.connect(self._strip_moved)
        self.strip.let_go.connect(self._strip_let_go)
        left.addWidget(self.strip)
        times = QHBoxLayout()
        times.setSpacing(8)
        widest = clock(self.length) if self.length >= 600 else "00:00"
        self.start_box, self.end_box = TimeBox(widest), TimeBox(widest)
        for words, box in (("Start", self.start_box), ("End", self.end_box)):
            times.addWidget(field_label(words))
            times.addWidget(box)
            times.addSpacing(4)
        self.start_box.editingFinished.connect(lambda: self._typed(self.start_box, self.start_slider))
        self.end_box.editingFinished.connect(lambda: self._typed(self.end_box, self.end_slider))
        times.addWidget(field_label("Length"))
        self.length_words = QLabel()
        self.length_words.setStyleSheet(pop_look.NAME)
        times.addWidget(self.length_words)
        times.addStretch(1)

        def small_button(words: str, icon: str, tip: str) -> QPushButton:
            button = QPushButton("" if self.small else tt(words))
            button.setIcon(icons.icon(f"pack:{icon}", theme.TEXT, 15))
            button.setStyleSheet(theme.button_style(14, "6px 10px" if self.small else "6px 14px"))
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.setToolTip(tr(tip) if not self.small else f"{tt(words)}: {tr(tip)}")
            button.setAccessibleName(tt(words))
            return button

        self.play_button = small_button("Play Clip", "play", "Plays the clip here, without sound")
        self.play_button.clicked.connect(self._play_or_stop)
        self.whole_button = small_button("Whole Recording", "undo", "Start and End back at the very start and end")
        self.whole_button.clicked.connect(self._whole)
        times.addWidget(self.play_button)
        times.addWidget(self.whole_button)
        left.addLayout(times)
        for slider in (self.start_slider, self.end_slider):
            slider.valueChanged.connect(self._times_changed)
        columns.addWidget(left_card, 1)
        split = QFrame()
        split.setFixedWidth(1)
        split.setStyleSheet(f"background: {theme.PANE_LINE}; border: none;")
        columns.addWidget(split)

        right = QVBoxLayout()
        right.setSpacing(0)
        right.setContentsMargins(0, 0, 0, 0)
        shape_card, shape_box, _bar = _pane_section("Shape")
        self.shape = Segmented([("horizontal", tr("As Recorded")), ("vertical", tr("Vertical 9:16"))], "horizontal")
        self.shape.hide()  # the one place the pick lives; the tiles show it
        tiles = QHBoxLayout()
        tiles.setSpacing(10)
        self.shape_tiles = {}
        for key, words in (("horizontal", tr("As Recorded")), ("vertical", tr("Vertical 9:16"))):
            tile = ShapeTile(key, words)
            tile.clicked.connect(lambda _=False, k=key: (self.shape.set_value(k), self._shape_picked(k)))
            self.shape_tiles[key] = tile
            tiles.addWidget(tile)
        shape_box.addLayout(tiles)
        shape_box.addWidget(self.shape)
        self.shape_note = pop_look.text("", pop_look.NOTE)
        self.shape_note.setFixedWidth(SIDE - 2 * EDGE)
        shape_box.addWidget(self.shape_note)
        self.shape.picked.connect(self._shape_picked)
        right.addWidget(shape_card)
        layout_card, layout_box, layout_bar = _pane_section("Layout", top_line=True, margins=(0, 0, 0, 0))
        self.layout_label = layout_card
        self.vertical_only_tag = QLabel(tt("Vertical Only"))  # in the bar, after Layout
        self.vertical_only_tag.setStyleSheet(f"color: {theme.MUTED}; font-size: 12px; font-weight: 700;"
                                             " background: transparent;")
        layout_bar.layout().addWidget(self.vertical_only_tag)
        layout_bar.layout().addStretch(1)
        # (Petal pc-08) the phone shows only while Vertical 9:16 is picked: As Recorded makes no phone picture
        phone_row = QHBoxLayout()
        phone_row.setContentsMargins(EDGE, 10, EDGE, 10)
        self.layout_editor.phone.setToolTip(tr("On the phone: drag the cam, or pull its dot to resize it"))
        phone_row.addWidget(self.layout_editor.phone, 0, Qt.AlignmentFlag.AlignHCenter)
        self.phone_holder = QWidget()
        self.phone_holder.setStyleSheet("background: transparent;")
        self.phone_holder.setLayout(phone_row)
        layout_box.addWidget(self.phone_holder)
        kinds = QVBoxLayout()
        kinds.setSpacing(0)
        self.layout_tiles = {}
        for key, words in KINDS:
            tile = LayoutTile(key, tr(words))
            tile.clicked.connect(lambda _=False, k=key: self.layout_editor.set_kind(k))
            self.layout_tiles[key] = tile
            kinds.addWidget(tile)
        layout_box.addLayout(kinds)
        self.layout_editor.kind.hide()
        self.layout_editor.changed.connect(lambda: self._kind_shown(self.layout_editor.state.get("kind", "full")))
        layout_box.addWidget(self.layout_editor.kind)
        self.layout_editor.hint.hide()
        self.vertical_only = pop_look.text(tr("Pick Vertical 9:16 above to use these."), pop_look.NOTE)
        self.vertical_only.setContentsMargins(EDGE, 10, EDGE, 0)
        layout_box.addWidget(self.vertical_only)
        layout_box.addWidget(self.layout_editor)  # holds nothing of its own now: it shows with Vertical
        self.layout_editor.setFixedHeight(0)
        self._phone_parts = (self.layout_editor.phone,)
        right.addWidget(layout_card)
        right.addStretch(1)
        side = QWidget()
        side.setFixedWidth(SIDE)
        side.setLayout(right)
        columns.addWidget(side)
        self.body.addLayout(columns)
        self.progress = QProgressBar()
        self.progress.setRange(0, 100)
        self.progress.setTextVisible(False)
        self.progress.setFixedHeight(6)
        self.progress.hide()
        self.body.addWidget(self.progress)
        self.export_button = self.add_buttons("Export Clip")
        self.export_button.clicked.disconnect()
        self.export_button.clicked.connect(self._export_or_stop)
        self.export_button.setText(tt("Export Clip"))
        self._go_style = self.export_button.styleSheet()
        foot = pop_look.text(tr("Saves beside the recording as an MP4."), pop_look.NOTE, wrap=False)
        self.button_row.insertWidget(0, foot)
        self.foot_edge(EDGE)  # (Petal, set 3) the foot sentence starts on the stage's edge
        self._poll = QTimer(self, interval=POLL_MS)
        self._poll.timeout.connect(self._check_job)
        self.layout_editor.set_kind("full")
        self._shape_picked("horizontal")
        self._times_changed()
        self._read_picture()
        self._read_strip()

    # The strip, the boxes and Play Clip -----------------------------------------------------------------------

    def _read_strip(self) -> None:
        from sprigcast.core import workers

        length, src, frames = self.length, self.src, self._frames

        def read():
            for i in range(STRIP_FRAMES):
                picture = frame_at(src, length * (i + 0.5) / STRIP_FRAMES, (128, 72))
                frames.strip.emit(i, picture)

        workers.run(read, name="trim-strip")

    def _strip_picture(self, i: int, picture) -> None:
        if 0 <= i < len(self.strip.pictures):
            self.strip.pictures[i] = picture
            self.strip.update()

    def _strip_moved(self, which: str, seconds: float) -> None:
        if which == "start":
            self.start_slider.setValue(int(min(seconds, self.end_slider.value() - 1)))
            self.strip.play = float(self.start_slider.value())
        elif which == "end":
            self.end_slider.setValue(int(max(seconds, self.start_slider.value() + 1)) if seconds < self.length - 0.5
                                     else self.end_slider.maximum())
            self.strip.play = self.times()[1]
        else:
            self.strip.play = seconds
        self.strip.update()

    def _strip_let_go(self, _which: str) -> None:
        self._read_picture(self.strip.play)

    def _typed(self, box: TimeBox, slider: QSlider) -> None:
        seconds = parse_clock(box.text())
        if seconds is not None:
            slider.setValue(int(min(self.length, seconds)))
            self.strip.play = float(slider.value())
            self._read_picture(self.strip.play)
        self._times_changed()

    def _whole(self) -> None:
        self.start_slider.setValue(0)
        self.end_slider.setValue(self.end_slider.maximum())
        self.strip.play = 0.0
        self._read_picture(0.0)

    def _play_or_stop(self) -> None:
        if self._play_stop is not None:
            self._play_stop.set()
            return
        from sprigcast.core import workers

        start, end = self.times()
        stop = self._play_stop = threading.Event()
        frames, src = self._frames, self.src
        size = (PICTURE[0], PICTURE[1])

        def play():
            import av

            try:
                with av.open(str(src)) as f:
                    video = next((s for s in f.streams if s.type == "video"), None)
                    if video is None:
                        return
                    f.seek(int(start * 1_000_000), any_frame=False, backward=True)
                    began, last = time.monotonic(), -1.0
                    for frame in f.decode(video):
                        if stop.is_set():
                            break
                        at = float(frame.time) if frame.time is not None else start
                        if at < start:
                            continue
                        if at > end:
                            break
                        if at - last < 1 / PLAY_FPS:
                            continue
                        last = at
                        wait = (at - start) - (time.monotonic() - began)
                        if wait > 0:
                            time.sleep(wait)
                        picture = frame.to_ndarray(format="rgb24")
                        h, w = picture.shape[:2]
                        image = QImage(picture.data, w, h, 3 * w, QImage.Format.Format_RGB888).scaled(
                            *size, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
                        frames.played.emit(at, image)
            except Exception:  # noqa: BLE001 (a file it can't read: the play just ends)
                log.debug("trim: play stopped", exc_info=True)
            finally:
                frames.played.emit(-1.0, None)

        self.play_button.setText(tt("Stop"))
        workers.run(play, name="trim-play")

    def _played(self, at: float, image) -> None:
        if at < 0:
            self._play_stop = None
            self.play_button.setText(tt("Play Clip"))
            return
        self.strip.play = at
        self.strip.update()
        self.picture.show_image(image)
        if self.shape.value() == "vertical":
            self.layout_editor.set_image(image)

    def _kind_shown(self, kind) -> None:
        for key, tile in self.layout_tiles.items():
            tile.setChecked(key == kind)
        self._place_hint()

    def _place_hint(self) -> None:
        """Vertical: how to move the boxes, on the picture's bottom-left corner."""
        if not hasattr(self, "stage_hint"):
            return
        vertical = self.shape.value() == "vertical"
        kind = self.layout_editor.state.get("kind", "full")
        self.stage_hint.setText(tr("Drag the White Box · Pull a Corner to Zoom") if kind == "full"
                                else tr("Put the Cyan Box Around Your Facecam"))
        self.stage_hint.setVisible(vertical)
        self.stage_hint.adjustSize()
        self.stage_hint.move(12, max(0, self.stage.height() - self.stage_hint.height() - 12))

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._place_hint()

    # Picking -------------------------------------------------------------------------------------------------

    def times(self) -> tuple[float, float]:
        start, end = float(self.start_slider.value()), float(self.end_slider.value())
        if end >= self.length - 0.5:
            end = self.length  # the slider's last step is the very end, not a second short of it
        return start, end

    def _times_changed(self) -> None:
        start, end = self.times()
        self.start_box.setText(clock(start))
        self.end_box.setText(clock(end))
        ok = end > start
        self.length_words.setText(clock(end - start) if ok else tr("End Before Start"))
        self.length_words.setStyleSheet(pop_look.NAME if ok else pop_look.NAME.replace(theme.TEXT_BRIGHT, theme.WARN))
        self.length_words.setToolTip("" if ok else tr("The end must come after the start"))
        self.export_button.setEnabled(ok or self._job is not None)
        self.strip.set_times(start, end)

    def _shape_picked(self, shape) -> None:
        vertical = shape == "vertical"
        for key, tile in self.shape_tiles.items():
            tile.setChecked(key == shape)
        self.layout_editor.setVisible(vertical)
        self.layout_editor.source.setVisible(vertical)  # the picture with its boxes, in the picture's place
        for part in self._phone_parts:
            part.setEnabled(vertical)
            if not vertical:  # (greyed: it shows what Vertical would make, not what As Recorded makes)
                from PySide6.QtWidgets import QGraphicsOpacityEffect

                faded = QGraphicsOpacityEffect(part)
                faded.setOpacity(0.35)
                part.setGraphicsEffect(faded)
            else:
                part.setGraphicsEffect(None)
        for tile in self.layout_tiles.values():
            tile.setEnabled(vertical)
            tile.setToolTip("" if vertical else tr("Vertical Only"))
        self.vertical_only.setVisible(not vertical)
        self.vertical_only_tag.setVisible(not vertical)
        self.phone_holder.setVisible(vertical)
        self.picture.setVisible(not vertical)
        self._place_hint()
        self.shape_note.setText(tr("Made at 720x1280 for Shorts, Reels and TikTok. Takes about as long as the clip.")
                                if vertical else tr("Copied as it is: ready in seconds, no work for your PC. It may "
                                                     "start a second or two early (at the nearest keyframe)."))

    def _read_picture(self, at: float | None = None) -> None:
        from sprigcast.core import workers

        start = self.times()[0] if at is None else at
        self._picture_job = workers.run(frame_at, self.src, start, (PICTURE[0] * 2, PICTURE[1] * 2),
                                        name="trim-picture")
        QTimer.singleShot(50, self, self._picture_ready)

    def _picture_ready(self) -> None:
        job = self._picture_job
        if job is None:
            return
        if not job.done():
            QTimer.singleShot(50, self, self._picture_ready)
            return
        self._picture_job = None
        image = None if job.exception() else job.result()
        self.picture.show_image(image)
        self.layout_editor.set_image(image)

    # Exporting -----------------------------------------------------------------------------------------------

    def _export_or_stop(self) -> None:
        if self._job is not None:
            self._stop = True
            self.export_button.setEnabled(False)
            return
        from sprigcast.core import workers
        from sprigcast.output import trim

        start, end = self.times()
        self._stop, self._share = False, 0.0

        def progress(share: float) -> None:
            self._share = share

        cancel = lambda: self._stop  # noqa: E731
        if self.shape.value() == "vertical":
            layout = self.layout_editor.layout_dict()
            self._job = workers.run(lambda: trim.trim_vertical(self.src, start, end, progress=progress, cancel=cancel,
                                                               layout=layout), name="trim")
        else:
            self._job = workers.run(lambda: trim.trim_copy(self.src, start, end, progress=progress, cancel=cancel),
                                    name="trim")
        if self._play_stop is not None:
            self._play_stop.set()
        self.export_button.setText(tt("Stop"))
        self.export_button.setStyleSheet(pop_look.CLOSE_PILL)
        for part in self._while_exporting():
            part.setEnabled(False)
        self.progress.setValue(0)
        self.progress.show()
        self._poll.start()

    def _check_job(self) -> None:
        job = self._job
        if job is None:
            return
        self.progress.setValue(int(self._share * 100))
        if not job.done():
            return
        self._poll.stop()
        self._job = None
        from sprigcast.output import trim

        error = job.exception()
        if error is None:
            self.made = job.result()
            self._saved(self.made)
            self.accept()
            return
        self.progress.hide()
        self.export_button.setText(tt("Export Clip"))
        self.export_button.setStyleSheet(self._go_style)
        self.export_button.setEnabled(True)
        for part in self._while_exporting():
            part.setEnabled(True)
        self._shape_picked(self.shape.value())
        if not isinstance(error, trim.Cancelled):
            self.shape_note.setText(tr("Couldn't export: {why}", why=str(error) or type(error).__name__))
            self.shape_note.setStyleSheet(pop_look.NOTE.replace(f"color: {theme.LABEL}", f"color: {theme.WARN}"))

    def _while_exporting(self) -> tuple:
        """What can't change while the clip is being made."""
        return (self.start_slider, self.end_slider, self.shape, self.layout_editor, self.strip, self.start_box,
                self.end_box, self.play_button, self.whole_button, *self.shape_tiles.values(),
                *self.layout_tiles.values(), self.layout_editor.source, self.layout_editor.phone)

    def _saved(self, made: Path) -> None:
        window = self.parent()
        note = getattr(window, "_saved_note", None)
        if note is not None:
            note(tr("Clip saved"), file=str(made))

    def reject(self) -> None:
        if self._play_stop is not None:
            self._play_stop.set()
        if self._job is not None:  # closing while it works stops it (the part-made file is removed)
            self._stop = True
        super().reject()


def ask_trim(window, folder: Path) -> TrimWindow | None:
    """File > Recordings > Trim and Export: pick a recording or replay, then the trim window."""
    from PySide6.QtWidgets import QFileDialog

    from sprigcast.app.modal import modal

    path, _ = QFileDialog.getOpenFileName(window, tt("Trim and Export"), str(folder), VIDEOS)
    if not path:
        return None
    card = TrimWindow(Path(path), window)
    modal(card)
    return card
