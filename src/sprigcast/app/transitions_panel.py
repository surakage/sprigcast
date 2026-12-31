"""The Transitions panel: how blooms change on air.

A grid of pill choices (Cut, Fade, Move, Slide, Swipe, Wipe, Leaf, Bloom, Stinger), a little moving picture
of the one picked, and only the settings that one uses. It edits the collection's Transition in place
and calls `changed` after each edit.
"""

from __future__ import annotations

import math
import os
from collections.abc import Callable

from PySide6.QtCore import QElapsedTimer, QObject, QPointF, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QFontMetrics, QIcon, QImage, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import (
    QButtonGroup,
    QDialog,
    QFrame,
    QFileDialog,
    QFormLayout,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QSizeGrip,
    QSizePolicy,
    QSlider,
    QSpinBox,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from sprigcast.app.modal import modal
from sprigcast.app import icons, theme
from sprigcast.app.menu_look import V1Menu
from sprigcast.core.scene import SceneCollection, Transition
from sprigcast.core.lang import tr, tt

KINDS = [  # (kind, label, tooltip)
    ("cut", "Cut", "Swap at once"),
    ("fade", "Fade", "Melt into the next bloom"),
    ("move", "Move", "Glide what both blooms show to its new spot"),
    ("slide", "Slide", "Push the old bloom out"),
    ("swipe", "Swipe", "Slide the new bloom over the old"),
    ("wipe", "Wipe", "Sweep a soft edge across, or follow an image"),
    ("leaf", "Leaf", "Open through a growing leaf"),
    ("bloom", "Bloom", "Open through a flower"),
    ("stinger", "Stinger", "Play a video over the swap"),
]
TIMED = {"fade", "move", "slide", "swipe", "wipe", "leaf", "bloom"}
MOVES = {"slide", "swipe", "wipe"}
SOFT = {"wipe", "leaf", "bloom"}
EASED = {"fade", "move", "slide", "swipe", "wipe", "leaf", "bloom"}  # Easing: how it speeds up and settles (not cut, stinger)
ARROWS = [("left", "←"), ("right", "→"), ("up", "↑"), ("down", "↓")]
VIDEO_FILTER = "Videos (*.webm *.mov *.mp4 *.mkv *.avi *.gif);;All files (*)"
IMAGE_FILTER = "Images (*.png *.jpg *.jpeg *.webp *.bmp)"
MATTES = [("none", "No matte"), ("right", "Matte on the right"), ("below", "Matte below")]
EASINGS = [("smooth", "Smooth"), ("ease_out", "Ease out"), ("ease_in", "Ease in"), ("linear", "Linear"),
           ("spring", "Spring")]
UNMATCHED = [("fade", "Fade"), ("scale", "Scale"), ("slide", "Slide")]  # what only one bloom shows

# The panel sits on a PANEL card (Live's side column, Build's left column, or its own window), so its
# pills use the shared button look and boxes are one step lighter (RAISED), to read as things you can press or type in.
# A soft fall of light from the top, so the pills read as raised (user 2026-11-19: "the buttons feel flat").
LIFT = f"background: {theme.pearl_fill(theme.BUTTON)};"  # (user 2026-12-04: no glow on any button)
PILL_STYLE = theme.button_style(13, "6px 8px")
CHOICE_STYLE = PILL_STYLE
# (0.8 flat, Petal set 10, user OK 2026-12-23) the pop-up's kind tiles: picks, so flat (a thin edge), the picked one
# with a pearl ring; buttons pop, picks don't (user 2026-12-24)
def kind_flat_style() -> str:
    light = theme.mode_in_use == "light"
    return (f"QPushButton {{ background: {theme.PANE_FILL}; color: {theme.TEXT_BRIGHT};"
            f" border: 1px solid {theme.PANE_LINE}; border-radius: 10px; padding: 5px 8px; font-weight: 700;"
            " font-size: 13px; }"
            f"QPushButton:hover {{ background: {theme.RAISED}; }}"
            f"QPushButton:checked {{ border: 2px solid {theme.TEXT_BRIGHT if light else theme.PEARL};"
            f" padding: 4px 7px; background: {theme.PANE_TITLE if light else theme.PANE_FILL}; }}")

# Number boxes as soft pills too, the number centred with room on both sides. No arrow buttons (type,
# scroll or use the arrow keys); setButtonSymbols(NoButtons) can't be used, the app stylesheet then
# shrinks the text to 1 px.
FIELD_STYLE = (
    f"QSpinBox {{ background: {theme.FIELD}; color: {theme.TEXT}; border: 1px solid {theme.FIELD_EDGE};"
    f" border-radius: 13px; padding: 5px 14px; min-height: 14px; }}"
    f"QSpinBox:hover {{ border-color: {theme.BUTTON_EDGE_HOVER}; }}"
    f"QSpinBox:focus {{ border-color: {theme.ACCENT}; }}"
    "QSpinBox::up-button, QSpinBox::down-button { subcontrol-origin: margin; width: 0px; height: 0px; border: none; }"
)
HINT_STYLE = f"color: {theme.LABEL}; font-weight: 700; font-size: 12px; background: transparent;"
HINT_W = 296  # the pop-up's room for the picked kind's line
CHOICE_WIDTH = 64  # a choice pill needs about this much room ("Stinger" plus padding)
NARROW = 280  # below this width labels go above their settings


def short_name(path: str, empty: str = "Choose…") -> str:
    if not path:
        return empty
    name = os.path.basename(path)
    return name if len(name) <= 22 else name[:10] + "…" + name[-10:]


class ElideButton(QPushButton):
    """A button that shows its whole text while there's room, and only then shortens it in the middle to
    the width it really has (a file name cut at 22 letters lost its middle in a pop-up with room to spare,
    2026-11-19). The whole text is always its tool tip's first line."""

    PAD = 30  # the pill's padding, edge and a little air, both sides together

    def __init__(self, text: str = ""):
        super().__init__()
        self.full = ""
        self.set_full(text)

    def set_full(self, text: str, tip: str = "") -> None:
        self.full = text
        self.setToolTip(tr(tip or text))
        self._fit()
        self.updateGeometry()

    def _fit(self) -> None:
        room = max(20, self.width() - self.PAD)
        self.setText(self.fontMetrics().elidedText(self.full, Qt.TextElideMode.ElideMiddle, room))

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._fit()

    def sizeHint(self) -> QSize:  # noqa: N802
        hint = super().sizeHint()
        return QSize(self.fontMetrics().horizontalAdvance(self.full) + self.PAD, hint.height())

    def minimumSizeHint(self) -> QSize:  # noqa: N802
        return QSize(64, super().minimumSizeHint().height())  # a long name never holds the pop-up wide


def cross_button(tip: str, size: int = 30, red: bool = False) -> QPushButton:
    """A round × button in the shared look (theme.make_cross): Close on a pop-up, Remove on a row, Clear on a file."""
    button = theme.make_cross(QPushButton(), size, red=red)
    button.setToolTip(tr(tip))
    button.setAccessibleName(tr(tip))
    return button


def chevron_icon(way: str, colour: str, size: int = 16) -> QIcon:
    """A chevron pointing `way` (left, right, up, down): the pack's left chevron, turned."""
    from PySide6.QtGui import QTransform

    turn = {"left": 0, "up": 90, "right": 180, "down": 270}[way]
    base = icons.icon("chevron-left", colour, size)
    made = QIcon()
    for ratio in (1.0, 1.5, 2.0, 3.0):
        pix = base.pixmap(QSize(size, size), ratio)
        if turn:
            ratio_was = pix.devicePixelRatio()
            pix = pix.transformed(QTransform().rotate(turn), Qt.TransformationMode.SmoothTransformation)
            pix.setDevicePixelRatio(ratio_was)
        made.addPixmap(pix)
    return made


# While live, the Live card's picture only plays when pointed at: no repainting during a stream for show.
QUIET = [False]


def set_quiet(quiet: bool) -> None:
    QUIET[0] = quiet

def chevron_pill(button: QPushButton) -> None:
    """A pick in a Version 1 pop-up: its words, then the chevron at the far end, as the From, To and Transition
    picks draw them (user 2026-12-02: every drop-down arrow the same). pill_words() sets what it says."""
    button.setText("")
    button.setCursor(Qt.CursorShape.PointingHandCursor)
    button.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
    # (the sheet's own height: a fixed height set in code is undone when the sheet is applied)
    button.setStyleSheet(theme.button_style(12, "0px 12px 0px 14px")
                         + "QPushButton { min-height: 32px; max-height: 32px; }"
                         "QPushButton::menu-indicator { image: none; width: 0px; }")
    inside = QHBoxLayout(button)
    inside.setContentsMargins(14, 0, 12, 0)
    inside.setSpacing(10)
    words = QLabel()
    words.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; background: transparent;")
    bold = words.font()
    bold.setWeight(QFont.Weight.Bold)
    words.setFont(bold)
    chevron = QLabel()
    chevron.setPixmap(icons.icon("chevron-down", theme.TEXT, 14).pixmap(14, 14))
    chevron.setStyleSheet("background: transparent;")
    for part in (words, chevron):
        part.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
    inside.addWidget(words)
    inside.addWidget(chevron)
    button.words = words


def ms_box_width(box: QWidget, widest: str = "9999") -> int:
    """A Version 1 number box just wide enough for its longest value in bold, with a 14 px gap each side."""
    bold = QFont(box.font())
    bold.setWeight(QFont.Weight.DemiBold)
    return QFontMetrics(bold).horizontalAdvance(widest) + 2 * 14 + 2 + 8


def pill_words(button: QPushButton, text: str) -> None:
    button.words.setText(text)
    button.setFixedWidth(button.words.fontMetrics().horizontalAdvance(text) + 14 + 10 + 14 + 12 + 8)


PREVIEW_A = ("#2f6e4e", "#1b3d2c")  # the pop-up screen's bloom A: green, top left to bottom right
PREVIEW_B = ("#6c4892", "#34214f")  # and bloom B: purple


class TransitionPicture(QWidget):
    """A small moving picture of the transition: bloom "A" turning into bloom "B", looping.

    It mixes the two pictures the same way the compositor's transition shader does (same edges, same
    softness, same leaf and flower), so what it shows is what goes on air.
    """

    HOLD_A = 450  # ms on A before the change, and on B after it
    HOLD_B = 650
    MAX_PIXELS_WIDE = 360  # the mix's size across, in pixels; painted scaled to the widget
    TICK_MS = 33  # 30 pictures a second: smooth enough for a preview, half the work of 60

    def __init__(self, transition: Callable[[], Transition], parent: QWidget | None = None, wide: bool = False):
        super().__init__(parent)
        self.transition = transition
        self.wide = wide  # a little stream screen (the pop-up) rather than a thin strip
        self.v1 = False  # Version 1's pop-ups (mockups 18, 19): green A, purple B, their letters on chips
        self.setFixedHeight(56 if not wide else self.WIDE_HEIGHT)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self._clock = QElapsedTimer()
        self._timer = QTimer(self)
        self._timer.setInterval(self.TICK_MS)
        self._timer.timeout.connect(self._step)
        self._loops_left = 0
        self.rest = 0.0  # where the picture waits between plays (0 = the A card)
        self.progress = 0.0
        self._scenes: tuple | None = None  # (key, a, b, x, y): A and B as float arrays, and pixel grids
        self._wipe: tuple[str, object] | None = None  # (path, its grey picture at this size)

    def fill(self) -> None:
        """Take whatever room is left (Live's card)."""
        self.setMinimumHeight(36)
        self.setMaximumHeight(16777215)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setToolTip(tr("How blooms change: it plays every few seconds, or point at it"))
        # Play once every few seconds while it's on screen; it rests (and costs nothing) in between.
        self._every = QTimer(self)
        self._every.setInterval(5000)
        self._every.timeout.connect(lambda: self.play(1) if not self._loops_left and not QUIET[0] else None)

    def play(self, loops: int = 2) -> None:
        """Run the picture a couple of times (it rests on the A card in between, costing nothing)."""
        self._loops_left = loops
        self._clock.start()
        if self.isVisible():
            self._timer.start()

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        if hasattr(self, "_every"):
            self._every.start()
        if self.wide:
            self.play(1000)  # the pop-up's screen keeps showing it while open (it stops when hidden)
        if self._loops_left:
            self._timer.start()

    def hideEvent(self, event) -> None:  # noqa: N802
        self._timer.stop()
        if hasattr(self, "_every"):
            self._every.stop()
        super().hideEvent(event)

    # The pop-up's screen keeps one height. It used to follow its own width (16:9), inside a scroll area: when
    # the page was about as tall as the pop-up, the scroll bar coming took width away, the screen got shorter,
    # the page fit, the scroll bar went, the screen got taller... Qt ran that loop inside itself until the
    # stack ran out and SprigCast closed (PC 2026-11-19, the Live card's gear). Its height must never depend
    # on its width.
    WIDE_HEIGHT = 216  # 16:9 of the room in the 480 px pop-up

    def enterEvent(self, event) -> None:  # noqa: N802
        self.play(1)
        super().enterEvent(event)

    def run_ms(self) -> int:
        """How long the change itself plays: its own length, kept long enough to see and short enough
        to loop (a stinger shows its swap over a fixed second)."""
        t = self.transition()
        if t.kind == "cut":
            return 0
        if t.kind == "stinger":
            return 1100
        return max(450, min(2500, t.duration_ms))

    def loop_ms(self) -> int:
        return self.HOLD_A + self.run_ms() + self.HOLD_B

    def progress_at(self, at: float) -> float:
        """Where the change is, `at` ms into a loop: on A, then the change, then on B."""
        run = self.run_ms()
        if run <= 0:
            return 1.0 if at >= self.HOLD_A else 0.0
        return min(1.0, max(0.0, (at - self.HOLD_A) / run))

    def _step(self) -> None:
        cycle, at = divmod(self._clock.elapsed(), self.loop_ms())
        if cycle >= self._loops_left:
            self._timer.stop()
            self._loops_left, self.progress = 0, self.rest
        else:
            self.progress = self.progress_at(at)
        self.update()

    # -- drawing ------------------------------------------------------------------------------------

    def paintEvent(self, _event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        box = QRectF(0, 0, self.width(), self.height())
        radius = 18 if self.wide else 14
        frame = QPainterPath()
        frame.addRoundedRect(box, radius, radius)
        p.setClipPath(frame)
        p.drawImage(box, self.frame(self.progress))
        t = self.transition()
        if self.v1 and t.kind == "stinger":  # (mockup 19) which clip plays, on a chip over the screen
            import os

            clip = os.path.basename(t.stinger.path) if t.stinger.path else ""
            self._chip(p, QPointF(10, 10), tr("Stinger") + (f" · {clip}" if clip else ""))
        # A hairline round the screen, so a dark bloom still has an edge on a dark card.
        p.setPen(QPen(QColor(theme.SECTION_EDGE), 2))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRoundedRect(box, radius, radius)

    def frame(self, progress: float) -> QImage:
        """The picture `progress` (0 .. 1) of the way from A to B, at the widget's size in device pixels."""
        import numpy as np

        dpr = max(1.0, self.devicePixelRatioF())
        # Mixed at most MAX_PIXELS_WIDE across and drawn scaled up: the mix is NumPy on the window's thread, and
        # at full size on the pop-up's screen it ran 60 times a second (a 4 GB AMD E2 laptop froze 8-13 s
        # opening Transition settings, Mikedog151 2026-11-24).
        dpr = min(dpr, self.MAX_PIXELS_WIDE / max(1, self.width()))
        w, h = max(2, round(self.width() * dpr)), max(2, round(self.height() * dpr))
        a, b, x, y = self._pictures(w, h, dpr)
        t = self.transition()
        progress = min(1.0, max(0.0, progress))
        if t.kind == "move":
            return self._move_picture(w, h, dpr, progress, t)
        if t.kind in EASED:  # (user 2026-12-02) Fade and Slide take Move's easings too
            from sprigcast.render.move import ease as eased

            progress = min(1.0, max(0.0, eased(t.easing, progress)))  # (as on air: a spring never overshoots)
        ease = progress if t.kind in EASED else progress * progress * (3 - 2 * progress)
        dx, dy = {"left": (-1, 0), "right": (1, 0), "up": (0, -1), "down": (0, 1)}[t.direction]
        if t.kind in ("cut", "stinger"):
            out = b if progress >= 0.5 else a
        elif t.kind == "fade":
            out = a * (1 - progress) + b * progress
        elif t.kind in ("slide", "swipe"):
            # B comes in from the far side; on slide A leaves ahead of it, on swipe A stays put under it.
            shift_x, shift_y = round(dx * ease * w), round(dy * ease * h)
            out = a.copy() if t.kind == "swipe" else self._shifted(a, shift_x, shift_y)
            if t.kind == "swipe" and 0.0 < ease < 1.0:  # a soft shadow ahead of B's edge, so it reads as on top
                reach = max(4, round(0.04 * max(w, h)))
                pos, size = (x * w, w) if dx else (y * h, h)
                ahead = pos - ease * size if dx + dy > 0 else (1 - ease) * size - pos
                out = out * (1 - 0.35 * np.clip(1 - ahead / reach, 0, 1) * (ahead > 0))[..., None]
            out = self._shifted(b, shift_x - dx * w, shift_y - dy * h, out)
        else:
            if t.kind == "wipe":
                grey = self._wipe_map(t.wipe_image, w, h)
                level = grey if grey is not None else (x * dx + y * dy + max(0, -(dx + dy)))
            else:
                from sprigcast.render.reach import BLOOM_SPIN, LEAF_SPIN, LEAF_TURN, shape_reach

                qx, qy = (x - 0.5) * (w / h), y - 0.5
                if t.kind == "leaf":
                    angle = LEAF_TURN + LEAF_SPIN * progress
                    c, s = math.cos(angle), math.sin(angle)
                    u, v = c * qx + s * qy, -s * qx + c * qy
                    level = np.abs(v) + np.hypot(u, v)
                else:
                    level = np.hypot(qx, qy) / (0.72 + 0.28 * np.cos(5 * np.arctan2(qy, qx) + BLOOM_SPIN * progress))
                level = level / shape_reach(t.kind, (w, h), progress)
            soft = max(t.softness, 0.001)
            edge = progress * (1 + soft)
            # The shader's smoothstep: 1 where the change has reached, 0 where it hasn't yet.
            k = np.clip((level - (edge - soft)) / soft, 0.0, 1.0)
            amount = (1.0 - k * k * (3 - 2 * k))[..., None]
            out = a * (1 - amount) + b * amount
        image = self._image(out)
        image.setDevicePixelRatio(dpr)
        if t.kind == "stinger" and 0.0 < progress < 1.0:
            painter = QPainter(image)
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            self._sweep(painter, QRectF(0, 0, w / dpr, h / dpr), progress)
            painter.end()
        return image

    def _move_picture(self, w: int, h: int, dpr: float, progress: float, t: Transition) -> QImage:
        """Move: the camera box and name bar glide from A's spots to B's, run by render/move.py itself, so
        the easing and what the rest does are exactly what goes on air."""
        from sprigcast.render import move

        lw, lh = w / dpr, h / dpr
        unit = lh / 9 if self.wide else lh / 4

        def rect_piece(key: str, x: float, y: float, rw: float, rh: float) -> move.Piece:
            quad = [(x, y, 0.0, 0.0), (x + rw, y, 1.0, 0.0), (x, y + rh, 0.0, 1.0), (x + rw, y + rh, 1.0, 1.0)]
            return move.Piece(key, key, key, "", quad)

        cam_w, cam_h = (4 * unit, 3 * unit) if self.wide else (1.6 * unit, 1.2 * unit)
        bar_w, bar_h = 5 * unit, 0.9 * unit
        pad = 0.6 * unit if self.wide else 0.5 * unit
        old = [rect_piece("bg_a", 0, 0, lw, lh), rect_piece("label_a", lw * 0.13, 0, lw * 0.5, lh),
               rect_piece("cam", lw - pad - cam_w, lh - pad - cam_h, cam_w, cam_h)]
        new = [rect_piece("bg_b", 0, 0, lw, lh), rect_piece("label_b", lw * 0.37, 0, lw * 0.5, lh),
               rect_piece("cam", pad, pad, cam_w, cam_h)]
        if self.wide:
            old.append(rect_piece("bar", pad, lh - 0.7 * unit - bar_h, bar_w, bar_h))
            new.append(rect_piece("bar", lw - pad - bar_w, lh - 0.7 * unit - bar_h, bar_w, bar_h))
        image = QImage(w, h, QImage.Format.Format_RGBA8888)
        image.setDevicePixelRatio(dpr)
        image.fill(QColor(theme.STAGE_EMPTY))
        p = QPainter(image)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        for draw in move.frame(old, new, progress, t.easing, t.unmatched, (lw, lh)):
            p.setOpacity(draw.opacity)
            (x0, y0, *_), (x1, y1, *_) = draw.quad[0], draw.quad[3]
            box = QRectF(QPointF(x0, y0), QPointF(x1, y1)).normalized()
            if draw.source.startswith("bg_"):
                self._backdrop(p, box, draw.source == "bg_b")
            elif draw.source.startswith("label_"):
                first = draw.source == "label_a"
                self._letter(p, box, "A" if first else "B", theme.SELECT_TEXT if first else theme.ACCENT_TEXT, lh)
            elif draw.source == "cam":
                self._camera(p, box, theme.TEXT_BRIGHT, 0.6)
            else:
                self._name_bar(p, box, theme.TEXT_BRIGHT, 0.45)
        p.end()
        return image

    @staticmethod
    def _shifted(picture, sx: int, sy: int, under=None):
        """`picture` moved by (sx, sy) pixels, over `under` (or over nothing where it has left)."""
        import numpy as np

        h, w = picture.shape[:2]
        out = np.zeros_like(picture) if under is None else under.copy()
        if abs(sx) >= w or abs(sy) >= h:
            return out
        src_x, dst_x = (slice(0, w - sx), slice(sx, w)) if sx >= 0 else (slice(-sx, w), slice(0, w + sx))
        src_y, dst_y = (slice(0, h - sy), slice(sy, h)) if sy >= 0 else (slice(-sy, h), slice(0, h + sy))
        out[dst_y, dst_x] = picture[src_y, src_x]
        return out

    @staticmethod
    def _image(pixels) -> QImage:
        import numpy as np

        data = np.ascontiguousarray(np.clip(pixels, 0, 255).astype(np.uint8))
        h, w = data.shape[:2]
        return QImage(data.data, w, h, w * 4, QImage.Format.Format_RGBA8888).copy()

    def _pictures(self, w: int, h: int, dpr: float):
        """Blooms A and B at this size, as float RGBA arrays, with each pixel's (x, y) from 0 to 1."""
        import numpy as np

        bare = self.v1 and self.transition().kind == "stinger"  # (its own chip names the clip instead)
        key = (w, h, dpr, self.wide, self.v1, bare)
        if self._scenes is None or self._scenes[0] != key:
            pictures = []
            for label, fill, ink, flip in (("A", theme.STAGE_EMPTY, theme.SELECT_TEXT, False),
                                           ("B", theme.ACCENT, theme.ACCENT_TEXT, True)):
                image = QImage(w, h, QImage.Format.Format_RGBA8888)
                image.setDevicePixelRatio(dpr)
                image.fill(QColor(fill))  # _scene paints the backdrop over it
                painter = QPainter(image)
                painter.setRenderHint(QPainter.RenderHint.Antialiasing)
                self._scene(painter, QRectF(0, 0, w / dpr, h / dpr), label, ink, flip)
                painter.end()
                bits = np.frombuffer(image.constBits(), np.uint8, image.sizeInBytes())
                pictures.append(bits.reshape(h, image.bytesPerLine())[:, : w * 4].reshape(h, w, 4).astype(np.float32))
            x = ((np.arange(w, dtype=np.float32) + 0.5) / w)[None, :]
            y = ((np.arange(h, dtype=np.float32) + 0.5) / h)[:, None]
            self._scenes = (key, pictures[0], pictures[1], x, y)
        return self._scenes[1:]

    def _scene(self, p: QPainter, rect: QRectF, label: str, ink: str, flip: bool) -> None:
        """One bloom: its backdrop and letter. On the pop-up's screen (Version 1 mockup 18) A is green and B
        purple, each with its letter on a small dark chip at its top left, which travels with it."""
        self._backdrop(p, rect, flip)
        if self.v1:
            if self.transition().kind != "stinger":
                self._chip(p, QPointF(rect.left() + 10, rect.top() + 10), label)
            return
        # A's letter sits left of centre and B's right of it, so a fade never stacks one on the other.
        spot = QRectF(rect)
        spot.setWidth(rect.width() * 0.5)
        spot.moveCenter(QPointF(rect.left() + rect.width() * (0.62 if flip else 0.38), rect.center().y()))
        self._letter(p, spot, label, ink, rect.height())

    @staticmethod
    def _spots(rect: QRectF, flip: bool) -> tuple[QRectF, QRectF]:
        """Where the camera and the name bar sit on the pop-up's screen: A's spots, or B's with flip."""
        unit = rect.height() / 9
        cam = QRectF(0, 0, 4 * unit, 3 * unit)
        bar = QRectF(0, 0, 5 * unit, 0.9 * unit)
        if flip:
            cam.moveTopLeft(QPointF(rect.left() + 0.6 * unit, rect.top() + 0.6 * unit))
            bar.moveBottomRight(QPointF(rect.right() - 0.6 * unit, rect.bottom() - 0.7 * unit))
        else:
            cam.moveBottomRight(QPointF(rect.right() - 0.6 * unit, rect.bottom() - 0.6 * unit))
            bar.moveBottomLeft(QPointF(rect.left() + 0.6 * unit, rect.bottom() - 0.7 * unit))
        return cam, bar

    def _chip(self, p: QPainter, at: QPointF, text: str) -> None:
        """A small dark label chip (the mockup's "A", "B", "Stinger · clip.webm") with its top left at `at`."""
        p.save()
        font = QFont(self.font())
        font.setPixelSize(12)
        font.setWeight(QFont.Weight.ExtraBold)
        p.setFont(font)
        metrics = QFontMetrics(font)
        h = 22.0
        w = max(h, metrics.horizontalAdvance(text) + 18.0)
        box = QRectF(at.x(), at.y(), w, h)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(0, 0, 0, 115))
        p.drawRoundedRect(box, 9, 9)
        p.setPen(QColor("#ffffff"))
        p.drawText(box, Qt.AlignmentFlag.AlignCenter, text)
        p.restore()

    def _backdrop(self, p: QPainter, rect: QRectF, flip: bool) -> None:
        """A bloom's background: A is the dark stage, B the accent, each with a soft slant of light and a
        faint leaf, so the two never read as one flat block. On the pop-up's screen, the mockup's green A and
        purple B (the same in Dark and Light: they stand for two blooms, not for the app's colors)."""
        if self.v1:
            top, bottom = (PREVIEW_B if flip else PREVIEW_A)
            shade = QLinearGradient(rect.topLeft(), rect.bottomRight())
            shade.setColorAt(0.0, QColor(top))
            shade.setColorAt(1.0, QColor(bottom))
            p.fillRect(rect, shade)
            return
        base = QColor(theme.ACCENT if flip else theme.STAGE_EMPTY)
        shade = QLinearGradient(rect.topLeft(), rect.bottomRight())
        shade.setColorAt(0.0, base.lighter(112 if flip else 128))
        shade.setColorAt(1.0, base.darker(122 if flip else 135))
        p.save()
        p.setPen(Qt.PenStyle.NoPen)
        p.fillRect(rect, shade)
        size = rect.height() * 1.25
        leaf = QRectF(0, 0, size, size)
        leaf.moveCenter(QPointF(rect.right() - size * 0.2, rect.top() + size * 0.16) if not flip
                        else QPointF(rect.left() + size * 0.2, rect.bottom() - size * 0.16))
        p.setOpacity(p.opacity() * 0.08)
        p.setBrush(QColor(theme.ACCENT_TEXT if flip else theme.SELECT_TEXT))
        p.setClipRect(rect)
        p.drawPath(theme.leaf_path(leaf, tilt=-18 if not flip else 162))
        p.restore()

    @staticmethod
    def _camera(p: QPainter, cam: QRectF, ink: str, strength: float) -> None:
        """A camera: a rounded frame with a little head and shoulders in it."""
        p.save()
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(ink))
        base = p.opacity()
        p.setOpacity(base * strength)
        radius = cam.height() * 0.17
        p.drawRoundedRect(cam, radius, radius)
        frame = QPainterPath()
        frame.addRoundedRect(cam, radius, radius)
        p.setClipPath(frame, Qt.ClipOperation.IntersectClip)
        p.setOpacity(base * min(1.0, strength * 1.6))
        head = cam.height() * 0.19
        p.drawEllipse(QPointF(cam.center().x(), cam.top() + cam.height() * 0.4), head, head)
        p.drawEllipse(QPointF(cam.center().x(), cam.bottom() + cam.height() * 0.12), cam.width() * 0.3,
                      cam.height() * 0.42)
        p.restore()

    @staticmethod
    def _name_bar(p: QPainter, bar: QRectF, ink: str, strength: float) -> None:
        """A name bar: a pill with a dot and a line of text."""
        p.save()
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(ink))
        base = p.opacity()
        p.setOpacity(base * strength)
        p.drawRoundedRect(bar, bar.height() / 2, bar.height() / 2)
        p.setOpacity(base * min(1.0, strength * 2.2))
        dot = bar.height() * 0.24
        p.drawEllipse(QPointF(bar.left() + bar.height() / 2, bar.center().y()), dot, dot)
        line = QRectF(bar.left() + bar.height(), bar.center().y() - dot * 0.6, bar.width() * 0.5, dot * 1.2)
        p.drawRoundedRect(line, line.height() / 2, line.height() / 2)
        p.restore()

    def _letter(self, p: QPainter, spot: QRectF, label: str, ink: str, tall: float) -> None:
        """A bloom's letter on a round badge, in the middle of `spot`."""
        p.save()
        font = QFont(self.font())
        font.setBold(True)
        font.setPixelSize(max(12, round(tall * 0.2)) if self.wide else max(10, round(min(tall * 0.36, 20))))
        size = font.pixelSize() * 1.9
        badge = QRectF(0, 0, size, size)
        badge.moveCenter(spot.center())
        base = p.opacity()
        colour = QColor(ink)
        p.setOpacity(base * 0.16)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(colour)
        p.drawEllipse(badge)
        p.setOpacity(base * 0.55)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(colour, max(1.0, size / 28)))
        p.drawEllipse(badge)
        p.setOpacity(base)
        p.setFont(font)
        p.setPen(colour)
        p.drawText(badge, Qt.AlignmentFlag.AlignCenter, tr(label))
        p.restore()

    def _wipe_map(self, path: str, w: int, h: int):
        """The wipe image as grey levels 0 .. 1 at this size (None when there is none or it can't be read)."""
        import numpy as np

        if not path:
            return None
        key = f"{path}|{w}x{h}"
        if self._wipe is None or self._wipe[0] != key:
            image = QImage(path)
            grey = None
            if not image.isNull():
                image = image.scaled(w, h, Qt.AspectRatioMode.IgnoreAspectRatio,
                                     Qt.TransformationMode.SmoothTransformation)
                image = image.convertToFormat(QImage.Format.Format_Grayscale8)
                bits = np.frombuffer(image.constBits(), np.uint8, image.sizeInBytes())
                grey = bits.reshape(h, image.bytesPerLine())[:, :w].astype(np.float32) / 255.0
            self._wipe = (key, grey)
        return self._wipe[1]

    @staticmethod
    def _sweep(p: QPainter, box: QRectF, progress: float) -> None:
        """The stinger stand-in: a slanted band of leaves sweeps across, covering the whole screen at the swap."""
        lean = box.height() * 0.45  # how far the band's edges slant
        width = box.width() + 2 * lean + box.height() * 0.3
        left = box.left() - width - lean + (box.width() + width + 2 * lean) * progress
        band = QPainterPath()
        band.moveTo(left + lean, box.top() - 2)
        band.lineTo(left + width + lean, box.top() - 2)
        band.lineTo(left + width - lean, box.bottom() + 2)
        band.lineTo(left - lean, box.bottom() + 2)
        band.closeSubpath()
        p.save()
        p.setPen(Qt.PenStyle.NoPen)
        shade = QLinearGradient(QPointF(left, box.top()), QPointF(left + width, box.bottom()))
        shade.setColorAt(0.0, QColor(theme.ACCENT_DARK).darker(125))
        shade.setColorAt(1.0, QColor(theme.ACCENT_DARK))
        p.setBrush(shade)
        p.drawPath(band)
        # A lighter stripe on each edge, like the lit rim of a leaf.
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(QColor(theme.ACCENT), max(2.0, box.height() * 0.03)))
        p.drawLine(QPointF(left + lean, box.top() - 2), QPointF(left - lean, box.bottom() + 2))
        p.drawLine(QPointF(left + width + lean, box.top() - 2), QPointF(left + width - lean, box.bottom() + 2))
        p.setClipPath(band, Qt.ClipOperation.IntersectClip)
        size = box.height() * 0.62
        for u, v, scale, tilt in ((0.2, 0.34, 0.8, -28), (0.4, 0.68, 0.7, 20), (0.5, 0.42, 1.15, -8),
                                  (0.68, 0.7, 0.75, 34), (0.82, 0.3, 0.85, -40)):
            leaf = QRectF(0, 0, size * scale, size * scale)
            leaf.moveCenter(QPointF(left + width * u, box.top() + box.height() * v))
            theme.paint_leaf(p, leaf, True, theme.ACCENT, vein=theme.ACCENT_DARK, tilt=tilt,
                             width=max(1.2, size / 34))
        p.restore()



COMBO_STYLE = (  # Live's type drop-down: a soft pill, the name on the left and a drawn chevron on the right
    theme.button_style(19, "0", extra=f"color: {theme.TEXT_BRIGHT}; min-height: 36px; max-height: 36px;")
)


class KindPick(QPushButton):
    """Live's type drop-down. The name is its own label, padded off the round end: a menu button's
    stylesheet padding isn't honoured on every style, which left the name in the corner."""

    def __init__(self):
        super().__init__()
        self.setStyleSheet(COMBO_STYLE)
        self.name = QLabel(self)
        self.name.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.name.setStyleSheet(f"background: transparent; color: {theme.TEXT_BRIGHT}; font-weight: 600;")
        from sprigcast.app import icons

        chevron = QLabel(self)
        chevron.setPixmap(icons.pixmap("chevron-down", theme.MUTED, 16))
        chevron.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        chevron.setStyleSheet("background: transparent;")
        inside = QHBoxLayout(self)
        inside.setContentsMargins(22, 0, 18, 0)
        inside.setSpacing(12)
        inside.addWidget(self.name, 1)
        inside.addWidget(chevron)

    def setText(self, text: str) -> None:  # noqa: N802
        self.name.setText(tr(text))

    def text(self) -> str:
        return self.name.text()


MENU_STYLE = (  # its list: as wide as the drop-down, each name with room around it
    f"QMenu {{ padding: 8px; }}"
    f"QMenu::item {{ padding: 9px 22px 9px 14px; border-radius: 10px; }}"
    f"QMenu::indicator {{ width: 0; height: 0; }}"  # no tick gutter: the one in use is green instead
    f"QMenu::item:checked {{ color: {theme.SELECT_TEXT}; font-weight: 600; }}"
)


class ChevronSpin(QSpinBox):
    """A number box with clean up and down chevrons on its right end (click the top or bottom half)."""

    ARROWS = 34  # the width the chevrons take on the right

    _chevrons: dict[float, QPixmap] = {}  # by screen scale: both chevrons drawn once, not on every paint

    @classmethod
    def _chevron_pixmap(cls, ratio: float) -> QPixmap:
        pix = cls._chevrons.get(ratio)
        if pix is None:
            from sprigcast.app import icons

            pix = QPixmap(round(16 * ratio), round(30 * ratio))
            pix.setDevicePixelRatio(ratio)
            pix.fill(Qt.GlobalColor.transparent)
            p = QPainter(pix)
            icons.paint_icon(p, QRectF(0, 0, 16, 16), "chevron-up", theme.MUTED, 1.6)
            icons.paint_icon(p, QRectF(0, 14, 16, 16), "chevron-down", theme.MUTED, 1.6)
            p.end()
            cls._chevrons[ratio] = pix
        return pix

    def paintEvent(self, event) -> None:  # noqa: N802
        super().paintEvent(event)
        # Painted every time the box repaints (73 ms of the Hotkeys open, PC 2026-11-18, while live): one picture.
        p = QPainter(self)
        p.drawPixmap(self.width() - self.ARROWS + 8, round(self.height() / 2) - 15,
                     self._chevron_pixmap(self.devicePixelRatioF()))
        p.end()

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.position().x() >= self.width() - self.ARROWS:
            self.stepBy(1 if event.position().y() < self.height() / 2 else -1)
            event.accept()
            return
        super().mousePressEvent(event)


def summary(transition: Transition) -> str:
    """What the Live chip says: the kind, and its length when it has one."""
    label = tr(dict((k, name) for k, name, _tip in KINDS)[transition.kind])
    if transition.kind in TIMED:
        return f"{label} · {transition.duration_ms:g} ms"  # (as the mockup's chip: "Fade · 300 ms")
    return label


class _LengthRead(QObject):
    """Carries a stinger clip's length from the worker that read it to the window's thread."""

    done = Signal(str, object)


class LinedForm(QWidget):
    """(0.8 flat, Petal set 10) a form's rows with a hairline between each, side to side, and one on top."""

    line_on_top = True

    def paintEvent(self, event) -> None:  # noqa: N802
        form = self.layout()
        if not isinstance(form, QFormLayout):
            return
        rows = []
        for i in range(form.rowCount()):
            item = form.itemAt(i, QFormLayout.ItemRole.FieldRole) or form.itemAt(i, QFormLayout.ItemRole.SpanningRole)
            widget = item.widget() if item is not None else None
            if widget is not None and widget.isVisible():
                rows.append(widget.geometry())
        if not rows:
            return
        p = QPainter(self)
        colour = QColor(theme.PANE_LINE)
        if self.line_on_top:
            p.fillRect(QRectF(0, 0, self.width(), 1), colour)
        gap = form.verticalSpacing() / 2
        for above in rows[:-1]:
            p.fillRect(QRectF(0, above.bottom() + gap, self.width(), 1), colour)
        p.end()


class TransitionsPanel(QWidget):
    """Edits `transition` in place; calls changed() after every edit."""

    PICTURE_H, PICTURE_LEAST = 96, 48  # the pop-up's picture, and the least of it in a short window

    def __init__(self, transition: Transition, changed: Callable[[], None],
                 probe: Callable[[str], float | None] | None = None, parent: QWidget | None = None,
                 collection: SceneCollection | None = None, compact: bool = False, wide: bool = False,
                 pop: bool = False, bare: bool = False):
        """pop: Live's pop-up under the Blooms chip (V1 mockup): the A-to-B picture first, the nine choices,
        Duration with a short box at the right, then Between Blooms under a rule.
        bare: only the picked kind's own rows (a switch's page in Between Blooms picks the kind from a drop-down)."""
        super().__init__(parent)
        self.pop = pop
        self.on_shape: Callable[[], None] | None = None  # Live's pop-up re-fits when a stinger's column comes or goes
        self.compact = compact  # Live's short card: the type and length here, the rest in a pop-up
        self.transition = transition
        self.changed = changed
        self.probe = probe
        self._length_in = _LengthRead(self)  # a clip's length, read on a worker (_probe_soon)
        self._length_in.done.connect(self._length_read)
        self.collection = collection
        self._narrow = 180 if compact else NARROW  # Live's card keeps labels beside their settings
        self._updating = False
        self.bare = bare
        if pop:
            # (V1 mockups 17-19) One column; a stinger's clips get a second column at the right, under "Clips".
            columns = QHBoxLayout(self)
            columns.setContentsMargins(0, 0, 0, 0)
            columns.setSpacing(0)  # (0.8 flat, Petal set 10) the Clips column meets the line between them
            root = QVBoxLayout()
            columns.addLayout(root, 1)
            self.side = QWidget()
            side = QHBoxLayout(self.side)
            side.setContentsMargins(0, 0, 0, 0)
            side.setSpacing(0)
            rule = QFrame()
            rule.setFixedWidth(1)
            rule.setStyleSheet(f"background: {theme.PANE_LINE};")
            side.addWidget(rule)
            self.side_box = QVBoxLayout()
            self.side_box.setContentsMargins(0, 0, 0, 0)
            self.side_box.setSpacing(0)
            clips = QLabel(tt("Clips"))  # (Petal set 10) a tinted title bar, edge to edge
            clips.setFixedHeight(40)
            clips.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; font-weight: 800; font-size: 14px; padding: 0 16px;"
                                f" background: {theme.PANE_TITLE}; border-bottom: 1px solid {theme.PANE_LINE};"
                                " border-top-right-radius: 15px;")
            self.side_box.addWidget(clips)
            self.side_box.addStretch(1)
            side.addLayout(self.side_box, 1)
            columns.addWidget(self.side, 1)
            self.side.hide()
        else:
            root = QVBoxLayout(self)
        self.root_box = root
        root.setContentsMargins(*((0, 0, 0, 0) if pop else (8, 8, 8, 8)))
        root.setSpacing(12)
        self.setStyleSheet(FIELD_STYLE + (f"QLabel {{ color: {theme.MUTED}; }}" if compact else ""))

        grid = QGridLayout()
        grid.setSpacing(6)
        self.grid = grid
        self._columns = 0
        self.kinds = QButtonGroup(self)
        self.kinds.setExclusive(True)
        self.kind_buttons: dict[str, QPushButton] = {}
        for i, (kind, label, tip) in enumerate(KINDS):
            button = QPushButton(tt(label))
            button.setCheckable(True)
            button.setToolTip(tr(tip))
            button.setStyleSheet(kind_flat_style() if pop else CHOICE_STYLE)
            button.setMinimumHeight(30 if pop else 28)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            self.kinds.addButton(button)
            self.kind_buttons[kind] = button
            button.clicked.connect(lambda _=False, k=kind: self._pick(k))
        choices = QWidget()  # the nine pills; on Live's short card a drop-down takes their place
        choices.setLayout(grid)
        if pop:
            grid.setContentsMargins(0, 0, 0, 0)  # (mockup) the nine choices as wide as the picture above them
        self.choices = choices
        root.addWidget(choices)
        choices.setVisible(not compact and not bare)  # once it has a parent: shown before, Windows flashes it as a
        # window of its own while SprigCast starts (user, build 14: "the blinking screen bug again")
        self.kind_hint: QLabel | None = None
        if pop and not bare:  # what the picked kind does, in its own tooltip's words
            self.kind_hint = QLabel("")
            self.kind_hint.setAlignment(Qt.AlignmentFlag.AlignHCenter)
            self.kind_hint.setStyleSheet(HINT_STYLE)
            root.addWidget(self.kind_hint)
        self._reflow(3)
        self.kind_pick: QPushButton | None = None
        if compact:
            self.kind_pick = KindPick()
            self.kind_pick.setCursor(Qt.CursorShape.PointingHandCursor)
            self.kind_pick.setToolTip(tr("How blooms change on air"))
            menu = V1Menu("", self.kind_pick)
            menu.setProperty("menuPlain", True)  # a list of names: no job tiles
            menu.setStyleSheet(MENU_STYLE)
            menu.aboutToShow.connect(lambda: menu.setMinimumWidth(self.kind_pick.width()))
            picks = {}
            for kind, label, tip in KINDS:
                action = menu.addAction(tt(label), lambda k=kind: self.set_kind(k))
                action.setToolTip(tr(tip))
                action.setCheckable(True)
                picks[kind] = action
            menu.aboutToShow.connect(lambda: [a.setChecked(k == self.transition.kind) for k, a in picks.items()])
            self.kind_pick.setMenu(menu)

        self.picture = TransitionPicture(lambda: self.transition, wide=wide)
        if bare:
            self.picture.hide()  # (kept: the rows still play it when they change)
        elif pop:
            self.picture.v1 = True
            self.picture.setFixedHeight(self.PICTURE_H)
            root.insertWidget(0, self.picture)  # (V1) the picture leads, the choices under it
        elif not compact:
            root.addWidget(self.picture)  # Live's card puts it last, in whatever room is left

        form = QFormLayout()
        form.setContentsMargins(0, 0, 0, 0)
        form.setHorizontalSpacing(12)
        form.setVerticalSpacing(8)
        form.setLabelAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        self.form = form
        if self.kind_pick is not None:
            root.addWidget(self.kind_pick)  # the name alone says what it is: no "Type" label

        self.length = ChevronSpin() if compact else QSpinBox()
        self.length.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.length.setRange(50, 5000)
        self.length.setSingleStep(50)
        self.length.setSuffix(" ms")
        self.length.valueChanged.connect(self._edit)
        self.length_row: QWidget = self.length  # what the form holds for it (shown and hidden with its kind)
        if pop:  # just the number in its box, "ms" beside it, every row starting on one line
            self.length.setButtonSymbols(QSpinBox.ButtonSymbols.NoButtons)
            self.length.setSuffix("")
            self.length_row = QWidget()
            line = QHBoxLayout(self.length_row)
            line.setContentsMargins(0, 0, 0, 0)
            line.setSpacing(10)
            line.addWidget(self.length)
            line.addWidget(self._hint("ms"))
            line.addStretch(1)
        form.addRow((tt("Duration") if compact or pop else tr("Length")), self.length_row)
        if compact:
            self.length.setStyleSheet(FIELD_STYLE.replace("padding: 6px 14px", f"padding: 9px {ChevronSpin.ARROWS}px 9px 14px")
                                      .replace("border-radius: 13px", "border-radius: 19px")
                                      + "QSpinBox { font-weight: 600; }")
            self.length.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
            # Room for the longest value ("5000 ms") but not more, so the card stays narrow enough for a
            # 1024-wide screen with Linux's wider fonts (row 96).
            self.length.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
            self.length.setMinimumWidth(self.length.fontMetrics().horizontalAdvance("5000 ms")
                                        + ChevronSpin.ARROWS + 14 + 6)
        if pop:
            self.length.setStyleSheet(f"QSpinBox {{ background: {theme.FIELD}; border: 1px solid {theme.FIELD_EDGE};"
                                      f" border-radius: 16px; padding: 7px 14px; color: {theme.TEXT_BRIGHT};"
                                      " font-weight: 600; }")
            self.length.setAlignment(Qt.AlignmentFlag.AlignCenter)
            self.length.setFixedWidth(ms_box_width(self.length))

        arrows = QWidget()
        row = QHBoxLayout(arrows)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(4)
        self.directions = QButtonGroup(self)
        self.direction_buttons: dict[str, QPushButton] = {}
        if pop:  # (V1 mockup 18) a dark strip of four chevrons, the picked one lit
            strip = QFrame()
            strip.setObjectName("wayStrip")
            strip.setStyleSheet(
                f"#wayStrip {{ background: {theme.FIELD}; border: 1px solid {theme.FIELD_EDGE}; border-radius: 14px; }}"
                "#wayStrip QPushButton { background: transparent; border: none; border-radius: 10px; padding: 0;"
                " min-height: 30px; max-height: 30px; min-width: 38px; max-width: 38px; }"
                f"#wayStrip QPushButton:hover {{ background: {theme.RAISED}; }}"
                + theme.pick_checked("#wayStrip QPushButton"))  # the brand's silver pick (user 2026-12-10)
            inside = QHBoxLayout(strip)
            inside.setContentsMargins(4, 4, 4, 4)
            inside.setSpacing(2)
            row.addWidget(strip)
        for name, arrow in ARROWS:
            button = QPushButton("" if pop else tt(arrow))
            button.setCheckable(True)
            button.setToolTip(tr("Move {name}", name=tr(name)))
            self.directions.addButton(button)
            self.direction_buttons[name] = button
            button.clicked.connect(lambda _=False, d=name: self._direction(d))
            if pop:
                from PySide6.QtCore import QSize

                button.setIcon(chevron_icon(name, theme.TEXT))
                button.setIconSize(QSize(16, 16))
                # on the silver pick the chevron turns dark, as the pick's words do
                button.toggled.connect(lambda on, b=button, n=name: b.setIcon(
                    chevron_icon(n, theme.PICK_TEXT if on else theme.TEXT)))
                button.setCursor(Qt.CursorShape.PointingHandCursor)
                button.setAccessibleName(tr(name))
                inside.addWidget(button)
            else:
                button.setStyleSheet(CHOICE_STYLE)
                row.addWidget(button)
        row.addStretch(1)
        self.way_row = arrows
        form.addRow(tt("Way"), arrows)

        # How it speeds up and settles (every timed transition but a stinger); Move: what only one bloom shows.
        self.easing = self._pick_pill(EASINGS, "How it speeds up and settles", self._set_easing)
        form.addRow(tt("Easing"), self.easing)
        self.unmatched = self._pick_pill(UNMATCHED, "What only one of the two blooms shows", self._set_unmatched)
        others: str | QWidget = tt("Others")
        unmatched_row: QWidget = self.unmatched
        if pop:  # (Petal set 10) what it's about, quiet beside the pick
            others = self.others_label = QLabel(tt("Others"))
            unmatched_row = QWidget()
            two = QHBoxLayout(unmatched_row)
            two.setContentsMargins(0, 0, 0, 0)
            two.setSpacing(12)
            two.addWidget(self.unmatched)
            two.addWidget(self._hint(tt("Not in both")))
            two.addStretch(1)
        self.unmatched_row = unmatched_row
        form.addRow(others, unmatched_row)

        self.softness = QSlider(Qt.Orientation.Horizontal)
        self.softness.setRange(0, 100)
        self.softness.valueChanged.connect(self._edit)
        form.addRow(tt("Edge"), self.softness)

        self.wipe_image = self._file_row(IMAGE_FILTER, tr("Line"), self._set_wipe_image)
        form.addRow(tt("Image"), self.wipe_image)

        self.clip = self._file_row(VIDEO_FILTER, tr("None yet") if pop else tr("Choose…"), self._set_clip)
        form.addRow(tt("Horizontal") if pop else tt("Clip"), self.clip)  # (V1 mockup: Horizontal and Vertical)
        self.tall_clip = self._file_row(VIDEO_FILTER, tt("Same clip"), self._set_tall_clip)
        self.tall_clip.setToolTip(tr("Its own clip for vertical canvases"))
        form.addRow(tt("Vertical"), self.tall_clip)
        cut_row = QWidget()
        cut_layout = QHBoxLayout(cut_row)
        cut_layout.setContentsMargins(0, 0, 0, 0)
        cut_layout.setSpacing(10)
        self.cut_at = QSpinBox()
        self.cut_at.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.cut_at.setMinimumWidth(96)
        self.cut_at.setRange(0, 9999 if pop else 20000)  # (user 2026-12-02: four numbers at most)
        self.cut_at.setSingleStep(50)
        self.cut_at.setSuffix(" ms")
        self.cut_at.setToolTip(tr("When the blooms swap, while the clip covers the screen"))
        self.cut_at.valueChanged.connect(self._edit)
        self.clip_length = QLabel("")
        self.clip_length.setStyleSheet(theme.MUTED_STYLE)
        if pop:  # just the number, then "ms", how long the clip is, and when to swap
            self.cut_at.setAlignment(Qt.AlignmentFlag.AlignCenter)
            self.cut_at.setSuffix("")
            self.cut_at.setButtonSymbols(QSpinBox.ButtonSymbols.NoButtons)
            self.cut_at.setStyleSheet(f"QSpinBox {{ color: {theme.TEXT_BRIGHT}; font-weight: 600; padding: 7px 14px; }}")
            self.cut_at.setFixedWidth(ms_box_width(self.cut_at))
            self.clip_length.setStyleSheet(HINT_STYLE)
            cut_layout.setSpacing(6)
            cut_layout.addWidget(self.cut_at)
            cut_layout.addSpacing(4)
            cut_layout.addWidget(self._hint("ms"))
            cut_layout.addWidget(self.clip_length)
            cut_layout.addSpacing(6)
            cut_layout.addWidget(self._hint(tt("While the clip covers the screen")), 1)
        else:
            cut_layout.addWidget(self.cut_at)
            cut_layout.addWidget(self.clip_length, 1)
        form.addRow(tt("Swap at"), cut_row)
        self.matte = QPushButton()  # a pill with a little menu, like the other choices
        self.matte.setStyleSheet(PILL_STYLE)
        self.matte.setToolTip(tr("A track matte clip: picture in one half, black and white matte in the other"))
        self._build_matte_menu()
        from sprigcast.app.live_stage import LabeledSwitch

        # switches, not tick boxes (user 2026-12-03: toggles instead of tick boxes everywhere)
        self.matte_only = LabeledSwitch(tt("Hide picture"), words_first=pop)
        self.matte_only.setToolTip(tr("Swap through the matte without showing the picture half"))
        self.matte_only.toggled.connect(self._edit)
        self.matte_row: QWidget = self.matte
        if pop:  # (mockup) the Matte pick and Hide picture side by side
            self.matte.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)
            self.matte.setCursor(Qt.CursorShape.PointingHandCursor)
            chevron_pill(self.matte)  # the same chevron at the end as every other pick (user 2026-12-02)
            self.matte_row = QWidget()
            matte_layout = QHBoxLayout(self.matte_row)
            matte_layout.setContentsMargins(0, 0, 0, 0)
            matte_layout.setSpacing(10)
            matte_layout.addWidget(self.matte)
            matte_layout.addStretch(1)
            matte_layout.addWidget(self.matte_only)  # (Petal set 10) at the row's right
            form.addRow(tt("Matte"), self.matte_row)
        else:
            form.addRow(tt("Matte"), self.matte)
            form.addRow("", self.matte_only)
        sound = QWidget()
        sound_layout = QHBoxLayout(sound)
        sound_layout.setContentsMargins(0, 0, 0, 0)
        self.volume = QSlider(Qt.Orientation.Horizontal)
        self.volume.setRange(-40, 6)
        self.volume.setToolTip(tr("Clip volume (dB)"))
        self.volume.valueChanged.connect(self._edit)
        self.mute = LabeledSwitch(tt("Mute"), words_first=pop)
        self.mute.toggled.connect(self._edit)
        if pop:  # (mockup) a short slider, its level in dB, then Mute
            self.volume.setMinimumWidth(150)
            self.volume_db = QLabel("")
            self.volume_db.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            self.volume_db.setFixedWidth(self.volume_db.fontMetrics().horizontalAdvance("−40 dB") + 6)
            self.volume_db.setStyleSheet(f"color: {theme.LABEL}; font-weight: 700; font-size: 12px;"
                                         " background: transparent;")
            self.volume.valueChanged.connect(lambda v: self.volume_db.setText(f"{v:+d} dB".replace("-", "−")
                                                                             .replace("+", "") if v else "0 dB"))
            sound_layout.setSpacing(10)
            sound_layout.addWidget(self.volume, 1)
            sound_layout.addWidget(self.volume_db)
            sound_layout.addSpacing(6)
            sound_layout.addWidget(self.mute)
        else:
            sound_layout.addWidget(self.volume, 1)
            sound_layout.addWidget(self.mute)
        form.addRow(tt("Sound"), sound)
        if pop:
            self.form_box = LinedForm()
            form.setContentsMargins(*((0, 0, 0, 0) if bare else (16, 10, 16, 10)))
            form.setVerticalSpacing(20)
            self.form_box.setObjectName("formBox")
            self.form_box.setStyleSheet("#formBox { background: transparent; }")
            self.form_box.setLayout(form)
            root.addWidget(self.form_box)
            self._form_at = root.indexOf(self.form_box)
        else:
            root.addLayout(form)
        self.more_button: QPushButton | None = None
        self.clip_note: QLabel | None = None
        if compact:
            # Everything deeper (direction, edge, images, stinger clips and sound) lives in a pop-up.
            self.clip_note = QLabel("")
            self.clip_note.setStyleSheet(theme.MUTED_STYLE)
            form.insertRow(1, "Clip", self.clip_note)
            # Direction, edge, wipe image, stinger clips and sound: the gear on the card's title opens them.
        self.rules_button: QPushButton | None = None
        if collection is not None:
            # The table of bloom-to-bloom rules opens in its own pop-up: there's no room for it here.
            rules = QWidget()
            row = QGridLayout(rules)
            row.setContentsMargins(0, 0, 0, 0)
            row.setHorizontalSpacing(16 if compact else 8)
            row.setVerticalSpacing(8)
            label = QLabel(tt("Between blooms") if pop else tr("Between blooms"))
            label.setToolTip(tr("Give particular switches their own transition, like a stinger into BRB"))
            self.rules_count = QLabel("")
            self.rules_count.setStyleSheet(theme.MUTED_STYLE)
            if compact:
                label.setStyleSheet(theme.MUTED_STYLE)
            self.rules_button = QPushButton(tt("Edit"))
            self.rules_button.setStyleSheet(PILL_STYLE)
            if pop:
                # Version 1: the pencil tile alone, no button behind it, like every other Edit (user 2026-12-02)
                self.rules_button.setToolTip(tr("Edit the transitions for particular switches"))
                theme.edit_icon(self.rules_button)
                label.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; font-weight: 700; background: transparent;")
            self.rules_button.setCursor(Qt.CursorShape.PointingHandCursor)
            self.rules_button.clicked.connect(self.open_rules)
            # Its width never holds the panel open: resizeEvent moves the count and Edit under it instead.
            label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
            self.rules_label = label
            self.rules_grid = row
            self._rules_split: bool | None = None
            self._place_rules(False)
            self.rules_gap = QWidget()  # the space above it goes when it hides
            self.rules_gap.setFixedHeight(4)
            if pop:  # a rule between the transition's own settings and the bloom-to-bloom table
                self.rules_gap.setFixedHeight(1)
                self.rules_gap.setStyleSheet(f"background: {theme.PANE_LINE};")
                row.setContentsMargins(16, 10, 12, 10)  # (Petal set 10) the foot row, the line edge to edge
            root.addWidget(self.rules_gap)
            root.addWidget(rules)
            self.rules_row = rules
            self.show_rule_count()
        if pop:  # (V1 mockup) labels in the full ink and bold, one column of them, every setting starting beside it
            wide = 0
            for i in range(form.rowCount()):
                item = form.itemAt(i, QFormLayout.ItemRole.LabelRole)
                if item is None or item.widget() is None:
                    continue
                name = item.widget()
                (name if isinstance(name, QLabel) else self.others_label).setStyleSheet(
                    f"color: {theme.TEXT}; font-weight: 700; background: transparent;")
                field = form.itemAt(i, QFormLayout.ItemRole.FieldRole)
                if field is not None and field.widget() is not None:  # level with the middle of its field
                    name.setMinimumHeight(field.widget().sizeHint().height())
                name.ensurePolished()
                wide = max(wide, name.sizeHint().width())
            for i in range(form.rowCount()):
                item = form.itemAt(i, QFormLayout.ItemRole.LabelRole)
                if item is not None and item.widget() is not None:
                    item.widget().setMinimumWidth(wide + 8)
            for pill in (self.easing, self.unmatched):
                pill.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)
                form.setAlignment(pill, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
            if self.rules_button is not None:
                self.rules_count.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; font-weight: 700; background: transparent;")
        if pop and not bare:  # (0.8 flat, Petal set 10) the picture and the choices padded; the rows below them
            # run edge to edge with a line between each
            root.setSpacing(0)
            top = QWidget()
            top_box = QVBoxLayout(top)
            top_box.setContentsMargins(14, 14, 14, 12)
            top_box.setSpacing(10)
            for part in (self.picture, self.choices, self.kind_hint):
                root.removeWidget(part)
                top_box.addWidget(part)
            root.insertWidget(0, top)
            self._form_at = root.indexOf(self.form_box)
        root.addStretch(1)
        self.load(transition)

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        if not hasattr(self, "form"):
            return
        self._reflow(3)  # nine choices: three full rows of three
        wrap = QFormLayout.RowWrapPolicy.WrapAllRows if self.width() < self._narrow else QFormLayout.RowWrapPolicy.DontWrapRows
        if self.form.rowWrapPolicy() != wrap:
            self.form.setRowWrapPolicy(wrap)
        if self.rules_button is not None:
            # A narrow card puts the count and Edit under "Between blooms" instead of clipping them.
            one_line = (self.rules_label.sizeHint().width() + self.rules_count.sizeHint().width()
                        + self.rules_button.sizeHint().width() + 2 * self.rules_grid.horizontalSpacing())
            margins = self.layout().contentsMargins()
            self._place_rules(self.width() - margins.left() - margins.right() < one_line)

    def _place_rules(self, split: bool) -> None:
        if split == self._rules_split:
            return
        self._rules_split = split
        grid = self.rules_grid
        for widget in (self.rules_label, self.rules_count, self.rules_button):
            grid.removeWidget(widget)
        row = 1 if split else 0
        grid.addWidget(self.rules_label, 0, 0, 1, 4 if split else 1)
        grid.addWidget(self.rules_count, row, 0 if split else 1)
        grid.addWidget(self.rules_button, row, 3)
        for c in range(4):
            grid.setColumnStretch(c, 0)
        # The label's width is ignored, so it never holds the card open (a fixed one clipped Live's card, PC
        # 2026-11-25). On one line it takes the spare room, so its words show (with none, "1 active" sat there
        # with no name); split, the count fills and Edit stays at the far end.
        grid.setColumnStretch(0 if not split else 2, 1)

    def _reflow(self, columns: int) -> None:
        """Lay the choices out in `columns` equal columns: four on a wide card, fewer on a narrow one."""
        if columns == self._columns:
            return
        self._columns = columns
        for button in self.kind_buttons.values():
            self.grid.removeWidget(button)
        for i, button in enumerate(self.kind_buttons.values()):
            self.grid.addWidget(button, i // columns, i % columns)
        for c in range(4):
            self.grid.setColumnStretch(c, 1 if c < columns else 0)

    @staticmethod
    def _hint(text: str) -> QLabel:
        """A few small quiet words beside or under a setting."""
        hint = QLabel(text)
        hint.setStyleSheet(HINT_STYLE)
        return hint

    def _pick_pill(self, choices: list[tuple[str, str]], tip: str, chosen: Callable[[str], None]) -> QPushButton:
        """A pill with a little menu of choices (like Matte), the current one ticked."""
        pill = QPushButton()
        pill.setStyleSheet(PILL_STYLE)
        pill.setToolTip(tr(tip))
        pill.setCursor(Qt.CursorShape.PointingHandCursor)
        menu = V1Menu("", pill)
        menu.setProperty("menuPlain", True)  # a list of names: no job tiles
        menu.setStyleSheet(MENU_STYLE)
        pill.choices = choices
        pill.actions_by_value = {}
        for value, label in choices:
            action = menu.addAction(tt(label), lambda v=value: chosen(v))
            action.setCheckable(True)
            pill.actions_by_value[value] = action
        pill.setMenu(menu)
        if self.pop:
            chevron_pill(pill)
        return pill

    @staticmethod
    def _show_pick(pill: QPushButton, value: str) -> None:
        words = tr(dict(pill.choices).get(value, pill.choices[0][1]))
        if hasattr(pill, "words"):
            pill_words(pill, words)
        else:
            pill.setText(words + "  ▾")
        for v, action in pill.actions_by_value.items():
            action.setChecked(v == value)

    def _set_easing(self, value: str) -> None:
        self.transition.easing = value
        self._show_pick(self.easing, value)
        self.picture.play(1)
        self.changed()

    def _set_unmatched(self, value: str) -> None:
        self.transition.unmatched = value
        self._show_pick(self.unmatched, value)
        self.picture.play(1)
        self.changed()

    def _build_matte_menu(self) -> None:
        menu = V1Menu("", self.matte)
        menu.setProperty("menuPlain", True)  # a list of names: no job tiles
        for value, label in MATTES:
            menu.addAction(tt(label), lambda v=value: self._set_matte(v))
        self.matte.setMenu(menu)

    def _show_matte(self, value: str) -> None:
        words = tt(dict(MATTES).get(value, MATTES[0][1]))
        if hasattr(self.matte, "words"):
            pill_words(self.matte, words)
        else:
            self.matte.setText(words + "  ▾")

    def _set_matte(self, value: str) -> None:
        self.transition.stinger.matte = value
        self._show_matte(value)
        self._edit()

    def _file_row(self, file_filter: str, empty: str, chosen: Callable[[str], None]) -> QWidget:
        row = QWidget()
        layout = QHBoxLayout(row)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)
        pick = ElideButton(empty)
        pick.setStyleSheet(PILL_STYLE)
        pick.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        clear = cross_button(tr("Clear"), 28)
        layout.addWidget(pick, 1)
        choose = None
        if self.pop:  # (mockup) the file's name in a field, the × that lets it go, then Choose…
            layout.setSpacing(6)
            pick.setStyleSheet(
                f"QPushButton {{ background: {theme.FIELD}; border: 1px solid {theme.FIELD_EDGE}; border-radius: 10px;"
                f" padding: 7px 10px; color: {theme.TEXT_BRIGHT}; font-weight: 600; text-align: left; }}"
                f"QPushButton:hover {{ border-color: {theme.BUTTON_EDGE_HOVER}; }}")  # (darkest ink in Light)
            choose = QPushButton(tt("Choose…"))
            choose.setStyleSheet(theme.SMALL_PILL_STYLE + "QPushButton { font-weight: 700; }")
            choose.setCursor(Qt.CursorShape.PointingHandCursor)
            theme.make_cross(clear, 26)
        layout.addWidget(clear)
        if choose is not None:  # the × right beside the name it clears
            layout.addWidget(choose)
        row.pick, row.clear, row.empty = pick, clear, empty

        def browse() -> None:
            path, _ = QFileDialog.getOpenFileName(self, tr("Choose file"), "", tr(file_filter))
            if path:
                chosen(path)

        pick.clicked.connect(browse)
        if choose is not None:
            choose.clicked.connect(browse)
        clear.clicked.connect(lambda: chosen(""))
        return row

    @staticmethod
    def _show_file(row: QWidget, path: str) -> None:
        row.pick.set_full(os.path.basename(path) if path else row.empty, path)
        row.clear.setVisible(bool(path))

    # Loading and saving ----------------------------------------------------------------

    def load(self, transition: Transition) -> None:
        """Show another collection's transition (after opening a file)."""
        self.transition = transition
        self._updating = True
        t, s = transition, transition.stinger
        self.kind_buttons[t.kind].setChecked(True)
        self._show_kind()
        self.direction_buttons[t.direction].setChecked(True)
        self.length.setValue(t.duration_ms)
        self.softness.setValue(round(t.softness * 100))
        self.cut_at.setValue(s.cut_ms)
        self._show_matte(s.matte)
        self._show_pick(self.easing, t.easing)
        self._show_pick(self.unmatched, t.unmatched)
        self.matte_only.setChecked(s.matte_only)
        self.volume.setValue(round(s.volume_db))
        self.mute.setChecked(s.muted)
        if self.pop:
            v = self.volume.value()
            self.volume_db.setText(f"{v:+d} dB".replace("-", "−").replace("+", "") if v else "0 dB")
        self._show_file(self.wipe_image, t.wipe_image)
        self._show_file(self.clip, s.path)
        self._show_file(self.tall_clip, s.vertical_path)
        self._updating = False
        self._show_clip_length()
        self._show_rows()
        self.show_rule_count()

    def _show_rows(self) -> None:
        kind = self.transition.kind
        stinger = kind == "stinger"
        rows = {
            self.length_row: kind in TIMED,
            self.way_row: kind in MOVES and not (kind == "wipe" and self.transition.wipe_image),
            self.softness: kind in SOFT,
            self.easing: kind == "move" or kind in EASED, self.unmatched_row: kind == "move",
            self.wipe_image: kind == "wipe",
            self.clip: stinger, self.tall_clip: stinger, self.cut_at.parentWidget(): stinger,
            self.matte_row: stinger, self.volume.parentWidget(): stinger,
        }
        if not self.pop:  # (the pop-up keeps it beside the Matte pick, as the mockup)
            rows[self.matte_only] = stinger and self.transition.stinger.matte != "none"
        else:
            self.matte_only.setEnabled(self.transition.stinger.matte != "none")  # only a matte clip has a picture half
        if self.compact:
            rows = {widget: False for widget in rows}
            rows[self.length_row] = kind in TIMED
            rows[self.clip_note] = stinger
            self.clip_note.setText(short_name(self.transition.stinger.path, tr("None yet")))
        for widget, shown in rows.items():
            self.form.setRowVisible(widget, shown)
        self._rows_shown = any(rows.values())
        if self.pop and not self.bare:
            self._place_form(stinger)

    @property
    def wants_wide(self) -> bool:
        """Live's pop-up: a stinger's clips sit in a second column (mockup 19), so the card is wider."""
        return self.pop and not self.bare and self.transition.kind == "stinger"

    def _place_form(self, side: bool) -> None:
        """The settings under the choices, or (a stinger) in the column at the right, under "Clips"."""
        in_side = self.side_box.indexOf(self.form_box) >= 0
        if side == in_side:
            return
        if side:
            self.root_box.removeWidget(self.form_box)
            self.side_box.insertWidget(1, self.form_box)
        else:
            self.side_box.removeWidget(self.form_box)
            self.root_box.insertWidget(self._form_at, self.form_box)
        if not self.pop:
            self.form_box.layout().setVerticalSpacing(19 if side else 8)  # level with the choices beside it
        self.form_box.line_on_top = not side  # under Clips the bar's own line is there
        self.side.setVisible(side)
        if self.on_shape is not None:
            self.on_shape()

    def has_rows(self) -> bool:
        """Whether the picked kind shows any rows of its own (a Cut has none)."""
        return getattr(self, "_rows_shown", True)

    def _show_clip_length(self) -> None:
        path = self.transition.stinger.path
        if getattr(self, "_probed", (None, None))[0] != path:  # opening the file once per clip is enough
            self._probed = (path, None)
            if self.probe and path:
                self._probe_soon(path)
        seconds = self._probed[1]
        self.clip_length.setText((tr("of {seconds} s", seconds=format(seconds, '.1f')) if seconds else ""))
        if seconds:
            self.cut_at.setMaximum(max(0, int(seconds * 1000)))

    def _probe_soon(self, path: str) -> None:
        """The clip's length read on a worker: opening the video on the window's thread held start-up 5-18 s on a
        4 GB PC with a cold disk (Mike, build 20, stinger.probe under _show_clip_length)."""
        from sprigcast.core import workers

        carrier = self._length_in
        probe = self.probe

        def read() -> None:
            try:
                seconds = probe(path)
            except Exception:  # noqa: BLE001 (unreadable: no length shown)
                seconds = None
            try:
                carrier.done.emit(path, seconds)
            except RuntimeError:  # the panel closed meanwhile
                pass
        workers.run(read, name="stinger length")

    def _length_read(self, path: str, seconds) -> None:
        if self.transition.stinger.path != path:
            return  # another clip picked meanwhile: its own read answers
        self._probed = (path, seconds)
        self._show_clip_length()

    def show_rule_count(self) -> None:
        if self.collection is None:
            return
        rules = self.collection.transition_rules
        count = len(rules)
        if self.pop:  # (V1 mockup) "2 set"
            self.rules_count.setText(tt("{count} set", count=count) if count else tr("None"))
            return
        if not self.compact:
            self.rules_count.setText((tr("{count} rule{value}", count=count, value='s' if count != 1 else '') if count else tr("None")))
            return
        # Live's card shows the row only once there is a rule (user 2026-11-25: "hide it when no rules"); the
        # gear's pop-up has the Between blooms tab to add the first one, and so does a bloom's "Comes in with".
        self.rules_row.setVisible(bool(count))
        self.rules_gap.setVisible(bool(count))
        # Live's card: a small green "N active" chip (the rules themselves are under Edit).
        self.rules_count.setText((tr("{count} active", count=count) if count else tr("None")))
        self.rules_count.setStyleSheet(
            f"color: {theme.ACCENT}; background: {theme.SELECT_BG}; border-radius: 11px; padding: 0 10px;"
            " font-weight: 600; font-size: 12px;" if count else theme.MUTED_STYLE)
        self.rules_count.setFixedHeight(22)
        self.rules_count.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)

    def popup(self, tab: str = "transition"):
        """Live's short card: its "Transition" pop-up with every setting. tab="rules": the Between Blooms pop-up
        (V1 mockups 20 and 21), the same one from Build and from Live's transition pop-up.

        Built fresh each time, so bloom names are current.
        """
        if tab == "rules":
            return self.rules_dialog()
        dialog = PopUp(tr("Transitions"), self)
        # The tab is made when it's first shown (2026-11-18 pop-up sweep: building it up front was slow).
        def edited() -> None:
            self.load(self.transition)
            self.changed()

        def make_panel() -> QWidget:
            panel = dialog.panel = TransitionsPanel(self.transition, edited, self.probe, wide=True)
            panel.layout().setContentsMargins(0, 0, 0, 0)
            return scrolled(panel)

        dialog.add_tab_later("transition", "Transition", make_panel)
        dialog.show_tab("transition")
        dialog.setMinimumSize(460, 380)
        dialog.resize(520, 640)
        return dialog

    def rules_dialog(self):
        from sprigcast.app.between_blooms import BetweenBloomsDialog

        def rules_edited() -> None:
            self.show_rule_count()
            self.changed()

        return BetweenBloomsDialog(self.collection, rules_edited, self.probe, self.window())

    def settings_dialog(self) -> "PopUp":
        return self.popup("transition")

    def open_settings(self) -> None:
        dialog = self.settings_dialog()
        modal(dialog)
        self.load(self.transition)
        self.show_rule_count()

    def open_rules(self) -> None:
        dialog = self.rules_dialog()
        modal(dialog)
        self.show_rule_count()

    def set_kind(self, kind: str) -> None:
        """Pick a kind from elsewhere (the Live screen's transition chip)."""
        self.kind_buttons[kind].setChecked(True)
        self._pick(kind)

    def _show_kind(self) -> None:
        if self.kind_pick is not None:
            label = dict((k, name) for k, name, _tip in KINDS)[self.transition.kind]
            self.kind_pick.setText(tr(label))
        if self.kind_hint is not None:
            words = tt(dict((k, tip) for k, _name, tip in KINDS)[self.transition.kind])
            # (wrapping only when it must: a wrapping label asks for a second line's room even with one)
            self.kind_hint.ensurePolished()
            self.kind_hint.setWordWrap(self.kind_hint.fontMetrics().horizontalAdvance(words) > HINT_W)
            self.kind_hint.setText(words)

    def _pick(self, kind: str) -> None:
        self.transition.kind = kind
        self._show_kind()
        self._show_rows()
        self.picture.play()
        self.changed()

    def _direction(self, direction: str) -> None:
        self.transition.direction = direction
        self.picture.play(1)
        self.changed()

    def _edit(self) -> None:
        if self._updating:
            return
        t, s = self.transition, self.transition.stinger
        t.duration_ms = self.length.value()
        t.softness = self.softness.value() / 100
        s.cut_ms = self.cut_at.value()
        s.matte_only = self.matte_only.isChecked()
        s.volume_db = float(self.volume.value())
        s.muted = self.mute.isChecked()
        self._show_rows()
        self.changed()

    def _set_wipe_image(self, path: str) -> None:
        self.transition.wipe_image = path
        self._show_file(self.wipe_image, path)
        self._show_rows()
        self.changed()

    def _set_clip(self, path: str) -> None:
        from sprigcast.core.convert import vertical_twin

        s = self.transition.stinger
        old = s.path
        s.path = path
        self._show_file(self.clip, path)
        # Its vertical video beside it ("x-vertical.webm") fills the vertical slot, as an OBS import does (PC,
        # 2026-12-04: night-canopy-stinger-vertical.webm had to be set by hand). One chosen by hand is kept.
        if not s.vertical_path or s.vertical_path == vertical_twin(old):
            twin = vertical_twin(path)
            if twin != s.vertical_path:
                s.vertical_path = twin
                self._show_file(self.tall_clip, twin)
        seconds = self.probe(path) if (self.probe and path) else None
        if seconds and s.cut_ms > seconds * 1000:
            s.cut_ms = int(seconds * 500)  # a cut point past the end: start from the middle
        self._updating = True
        self.cut_at.setMaximum(20000)
        self.cut_at.setValue(s.cut_ms)
        self._updating = False
        self._show_clip_length()
        self.changed()

    def _set_tall_clip(self, path: str) -> None:
        self.transition.stinger.vertical_path = path
        self._show_file(self.tall_clip, path)
        self.changed()


def scrolled(widget: QWidget) -> QScrollArea:
    scroll = QScrollArea()
    scroll.setWidgetResizable(True)
    scroll.setFrameShape(QFrame.Shape.NoFrame)
    scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    scroll.setStyleSheet(theme.CLEAR_SCROLL)
    scroll.setWidget(widget)
    return scroll


TAB_STYLE = CHOICE_STYLE.replace("padding: 6px 8px", "padding: 7px 16px")


class PopUpGrip(QSizeGrip):
    """The pop-up's bottom right corner: drag to resize. Three short strokes, drawn here (the app's style
    sheet leaves a plain size grip blank)."""

    def __init__(self, parent: QWidget):
        super().__init__(parent)
        self.setFixedSize(16, 16)
        self.setToolTip(tr("Drag to resize"))

    def paintEvent(self, _event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        pen = QPen(QColor(theme.BUTTON_EDGE_HOVER if self.underMouse() else theme.BUTTON_EDGE), 1.6)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        p.setPen(pen)
        w, h = self.width() - 2.0, self.height() - 2.0
        for inset in (3.0, 7.5, 12.0):
            p.drawLine(QPointF(w, inset), QPointF(inset, h))
        p.end()

    def enterEvent(self, event) -> None:  # noqa: N802
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802
        self.update()
        super().leaveEvent(event)


class PopUp(QDialog):
    """A rounded, raised pop-up card with pill tabs along the top. Drag it by any empty spot."""

    _flat = False

    def paintEvent(self, event) -> None:  # noqa: N802
        if not self._flat:  # a flat pop-up has its 1 px edge only
            theme.paint_card_shadow(self, self._card)

    def flat(self) -> None:
        """(0.8 flat, Petal pc-08) no drawn shadow and no room inside the card: the page's own bars and hairlines
        run edge to edge, inside the card's 1 px edge (as CardDialog.flat_shell)."""
        self._flat = True
        self.layout().setContentsMargins(4, 4, 4, 4)
        self._card.layout().setContentsMargins(1, 1, 1, 1)
        self._card.layout().setSpacing(0)
        self._card.setStyleSheet(f"#popCard {{ background: {theme.PANEL}; border: 1px solid {theme.EDGE_STRONG};"
                                 " border-radius: 18px; }" + theme.v1_controls())

    def __init__(self, title: str, parent: QWidget | None = None, bare: bool = False):
        """bare: no title row and no Done button (the page brings its own)."""
        super().__init__(parent, Qt.WindowType.Dialog | Qt.WindowType.FramelessWindowHint)
        self.setWindowTitle(tt(title))
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(20, 14, 20, 26)  # room for the shadow
        card = QFrame()
        card.setObjectName("popCard")
        card.setStyleSheet(f"#popCard {{ background: {theme.PANEL}; border: 1px solid {theme.EDGE_STRONG};"
                           " border-radius: 24px; }" + theme.v1_controls())  # the mockups' knob and tick box
        self._card = card  # its shadow: drawn once per size, under it (paintEvent, theme.paint_card_shadow)
        outer.addWidget(card)
        layout = QVBoxLayout(card)
        layout.setContentsMargins(20, 16, 20, 18)
        layout.setSpacing(14)
        head = QHBoxLayout()
        head.setSpacing(6)
        # (V1 pass, user 2026-12-03) the same title as every card pop-up: Title Case, 22 px, the heaviest weight
        name = self.title_label = QLabel(tt(title))
        font = name.font()
        font.setPixelSize(22)
        font.setWeight(font.Weight.Black)
        name.setFont(font)
        name.setStyleSheet(f"color: {theme.TEXT_BRIGHT};")
        head.addWidget(name)
        head.addSpacing(10)
        self.tab_row = QHBoxLayout()
        self.tab_row.setSpacing(6)
        head.addLayout(self.tab_row)
        head.addStretch(1)
        close = cross_button(tr("Close"), red=True)
        close.clicked.connect(self.accept)
        head.addWidget(close)
        if not bare:
            layout.addLayout(head)
        else:
            self._head = head  # kept (unused), so the tab row it holds stays alive
            for unused in (name, close):  # still its children, so they go with it
                unused.setParent(self)
                unused.hide()
        self.stack = QStackedWidget()
        layout.addWidget(self.stack, 1)
        self.done_button = done = QPushButton(tt("Done"), self)
        done.setStyleSheet(theme.PRIMARY_STYLE)
        done.clicked.connect(self.accept)
        if not bare:
            layout.addWidget(done, 0, Qt.AlignmentFlag.AlignRight)
        else:
            done.hide()
        self.tabs: dict[str, QPushButton] = {}
        self._later: dict[str, Callable[[], None]] = {}  # add_tab_later: makes the page if it isn't yet
        self._group = QButtonGroup(self)
        self._drag = None
        self.grip = PopUpGrip(card)  # no window frame to pull on: its corner resizes it
        self.setMinimumSize(360, 260)

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._place_grip()
        if self.isVisible():
            # A pop-up that grows once shown (Garden check's tiles fill in) is kept wholly on its screen: it grew
            # from where it was centred and its bottom ran past a small screen's edge (Mac, 1024 wide, 2026-12-04).
            from sprigcast.app.card import keep_on_screen

            QTimer.singleShot(0, self, lambda: keep_on_screen(self))

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        from sprigcast.app import size_limits

        if self.layout() is not None:  # never narrower than its page needs (Garden Check's four checks: 720 px)
            self.setMinimumWidth(max(self.minimumWidth(), self.layout().minimumSize().width()))
        size_limits.on_show(self)  # (user 12-27) a smallest and largest size to drag its corner to
        self.grip.setVisible(self.minimumSize() != self.maximumSize())  # a pop-up of one fixed size has none
        self._place_grip()
        from sprigcast.app.card import fit_window

        fit_window(self)  # (user 2026-12-03) its words never cut, never taller than the screen

    def _place_grip(self) -> None:
        card, grip = self._card, self.grip
        grip.move(card.width() - grip.width() - 7, card.height() - grip.height() - 7)
        grip.raise_()

    def add_tab(self, key: str, label: str, page: QWidget) -> None:
        button = QPushButton(tt(label), self)
        button.setCheckable(True)
        button.setStyleSheet(TAB_STYLE)
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        index = self.stack.addWidget(page)
        button.clicked.connect(lambda: self.stack.setCurrentIndex(index))
        self._group.addButton(button)
        self.tab_row.addWidget(button)
        self.tabs[key] = button
        for b in self.tabs.values():  # one page needs no tabs
            b.setVisible(len(self.tabs) > 1)

    def add_tab_later(self, key: str, label: str, make: Callable[[], QWidget]) -> None:
        """A tab whose page is made by make() the first time it's shown."""
        holder = QWidget()
        box = QVBoxLayout(holder)
        box.setContentsMargins(0, 0, 0, 0)
        self.add_tab(key, tr(label), holder)

        def made() -> None:
            if box.count() == 0:
                box.addWidget(make())
        self.tabs[key].clicked.connect(made)
        self._later[key] = made

    def show_tab(self, key: str) -> None:
        key = key if key in self.tabs else next(iter(self.tabs))
        if key in self._later:
            self._later[key]()
        button = self.tabs[key]
        button.setChecked(True)
        button.click()

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if self._drag is not None and event.buttons() & Qt.MouseButton.LeftButton:
            self.move(event.globalPosition().toPoint() - self._drag)
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        self._drag = None
        super().mouseReleaseEvent(event)


