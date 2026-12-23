"""Trim and Export's vertical layouts (user 2026-12-10, "like a lightweight Shorts/TikTok creator"): Full Screen,
Round Cam + Full Screen and Square Cam + Full Screen.

On the recording's picture you drag the white Game box (what fills the phone screen; always 9:16, so what you see is
what you get) and, for the cam layouts, the cyan Cam box around your facecam (always square). On the 9:16 preview you
drag the cam to move it and pull its corner dot to resize it. `LayoutEditor.layout()` is the dict the export takes:

    {"kind": "full" | "round" | "square",
     "game": (x, y, w, h),        # fractions of the recording's picture
     "cam_src": (x, y, w, h),     # fractions of the recording's picture (cam layouts)
     "cam": (cx, cy, size)}       # cx and size: of the 720 px output width; cy: of its 1280 px height (Root's PR 1673)

Only paints and mouse handling here: one still picture, no video, nothing running while you don't touch it.
"""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QImage, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QHBoxLayout, QVBoxLayout, QWidget

from sprigcast.app import pop_look, theme
from sprigcast.app.card import field_label
from sprigcast.core.lang import tr

KINDS = (("full", "Full Screen"), ("round", "Round Cam"), ("square", "Square Cam"))
SOURCE = (320, 180)  # the recording's picture, in px
PHONE = (126, 224)  # the 9:16 preview, in px
GAME_EDGE = "#ffffff"
CAM_EDGE = "#5fd6e6"
HANDLE = 5  # corner dots' radius
GRAB = 10  # how near a corner counts as grabbing it
SMALLEST = 0.12  # a box is never smaller than this share of the picture's height (cam: of the output width)
OUT_ASPECT = 9 / 16


def default_layout(kind: str = "full", source_aspect: float = 16 / 9) -> dict:
    """The starting boxes: the middle 9:16 strip, full height; the cam from the top-right corner, top of the phone."""
    w = min(1.0, OUT_ASPECT / source_aspect)
    layout = {"kind": kind, "game": ((1 - w) / 2, 0.0, w, 1.0)}
    if kind != "full":
        side_h = 0.32  # of the picture's height
        side_w = side_h / source_aspect
        layout["game"] = ((1 - w) / 2, 0.0, w, 1.0)
        layout["cam_src"] = (1 - side_w - 0.02, 0.04, side_w, side_h)
        layout["cam"] = (0.5, 0.2, 0.44)
    return layout


def _clamp_box(box: QRectF, room: QRectF) -> QRectF:
    """Moved back inside `room` (shrunk first if it's bigger)."""
    if box.width() > room.width() or box.height() > room.height():
        scale = min(room.width() / box.width(), room.height() / box.height())
        box = QRectF(box.x(), box.y(), box.width() * scale, box.height() * scale)
    x = min(max(box.x(), room.left()), room.right() - box.width())
    y = min(max(box.y(), room.top()), room.bottom() - box.height())
    return QRectF(x, y, box.width(), box.height())


class _Drag:
    """What a press grabbed: which box, moving or resizing, and where it started."""

    def __init__(self, which: str, resize: bool, start: QPointF, box: QRectF):
        self.which, self.resize, self.start, self.box = which, resize, start, QRectF(box)


class SourceBoxes(QWidget):
    """The recording's picture with the Game box (9:16) and, for the cam layouts, the Cam box (square)."""

    changed = Signal()

    def __init__(self, editor: LayoutEditor, size: tuple[int, int] = SOURCE):
        super().__init__()
        self.editor = editor
        self.setFixedSize(*size)
        self.setMouseTracking(True)
        self._drag: _Drag | None = None

    def picture_rect(self) -> QRectF:
        image = self.editor.image
        aspect = self.editor.source_aspect
        room_w, room_h = self.width(), self.height()
        w, h = (room_w, room_w / aspect) if aspect >= room_w / room_h else (room_h * aspect, room_h)
        del image
        return QRectF((room_w - w) / 2, (room_h - h) / 2, w, h)

    def box(self, which: str) -> QRectF:
        pic = self.picture_rect()
        x, y, w, h = self.editor.state["game" if which == "game" else "cam_src"]
        return QRectF(pic.x() + x * pic.width(), pic.y() + y * pic.height(), w * pic.width(), h * pic.height())

    def _set_box(self, which: str, box: QRectF) -> None:
        pic = self.picture_rect()
        box = _clamp_box(box, pic)
        self.editor.state["game" if which == "game" else "cam_src"] = (
            (box.x() - pic.x()) / pic.width(), (box.y() - pic.y()) / pic.height(),
            box.width() / pic.width(), box.height() / pic.height())
        self.update()
        self.changed.emit()

    def _boxes(self) -> list[str]:
        return ["cam", "game"] if self.editor.state["kind"] != "full" else ["game"]  # the cam's on top

    def _hit(self, at: QPointF) -> tuple[str, bool] | None:
        for which in self._boxes():
            box = self.box(which)
            for corner in (box.topLeft(), box.topRight(), box.bottomLeft(), box.bottomRight()):
                if (corner - at).manhattanLength() <= GRAB:
                    return which, True
            if box.contains(at):
                return which, False
        return None

    def mousePressEvent(self, event) -> None:  # noqa: N802
        hit = self._hit(event.position())
        if hit is not None:
            self._drag = _Drag(hit[0], hit[1], event.position(), self.box(hit[0]))

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        at = event.position()
        drag = self._drag
        if drag is None:
            hit = self._hit(at)
            self.setCursor(Qt.CursorShape.SizeFDiagCursor if hit and hit[1] else
                           Qt.CursorShape.SizeAllCursor if hit else Qt.CursorShape.ArrowCursor)
            return
        moved = at - drag.start
        box = QRectF(drag.box)
        if not drag.resize:
            box.translate(moved)
        else:
            # Resized about its centre, keeping its shape: 9:16 for the game, square for the cam (in pixels).
            pic = self.picture_rect()
            grow = max(moved.x() * (1 if at.x() >= box.center().x() else -1),
                       moved.y() * (1 if at.y() >= box.center().y() else -1))
            aspect = box.width() / box.height()
            h = max(pic.height() * SMALLEST, box.height() + 2 * grow)
            box = QRectF(0, 0, h * aspect, h)
            box.moveCenter(drag.box.center())
        self._set_box(drag.which, box)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        self._drag = None

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        pic = self.picture_rect()
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(theme.RAISED))
        p.drawRoundedRect(QRectF(self.rect()), 10, 10)
        if self.editor.image is not None:
            p.drawImage(pic, self.editor.image)
        dim = QPainterPath()
        dim.addRect(pic)
        keep = QPainterPath()
        for which in self._boxes():
            keep.addRect(self.box(which))
        p.fillPath(dim.subtracted(keep), QColor(0, 0, 0, 140))
        for which in reversed(self._boxes()):
            box = self.box(which)
            colour = QColor(GAME_EDGE if which == "game" else CAM_EDGE)
            p.setPen(QPen(colour, 2))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRect(box)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(colour)
            for corner in (box.topLeft(), box.topRight(), box.bottomLeft(), box.bottomRight()):
                p.drawEllipse(corner, HANDLE - 1, HANDLE - 1)
            words = tr("Game") if which == "game" else tr("Cam")
            font = p.font()
            font.setPixelSize(11)
            font.setBold(True)
            p.setFont(font)
            tag = QRectF(box.left() + 4, box.top() + 4, p.fontMetrics().horizontalAdvance(words) + 14, 16)
            p.drawRoundedRect(tag, 8, 8)
            p.setPen(QColor("#10161a"))
            p.drawText(tag, Qt.AlignmentFlag.AlignCenter, words)
        p.end()


class PhonePreview(QWidget):
    """The 9:16 picture the export makes: the Game box filling it, the cam (round or square) over it. Drag the cam
    to move it; pull its corner dot to resize it."""

    changed = Signal()

    def __init__(self, editor: LayoutEditor):
        super().__init__()
        self.editor = editor
        self.room = getattr(editor, "phone_size", PHONE)
        self.setFixedSize(self.room[0] + 12, self.room[1] + 12)
        self.setMouseTracking(True)
        self._drag: _Drag | None = None

    def screen(self) -> QRectF:  # noqa: D102 - the phone's picture, inside its black edge
        return QRectF(6, 6, *self.room)

    def cam_rect(self) -> QRectF:
        screen = self.screen()
        cx, cy, size = self.editor.state.get("cam", (0.5, 0.2, 0.44))
        side = size * screen.width()
        return QRectF(screen.x() + cx * screen.width() - side / 2, screen.y() + cy * screen.height() - side / 2,
                      side, side)

    def _set_cam(self, rect: QRectF) -> None:
        screen = self.screen()
        rect = _clamp_box(rect, screen)
        self.editor.state["cam"] = ((rect.center().x() - screen.x()) / screen.width(),
                                    (rect.center().y() - screen.y()) / screen.height(), rect.width() / screen.width())
        self.update()
        self.changed.emit()

    def _handle(self) -> QPointF:
        return self.cam_rect().bottomRight() + QPointF(3, 3)

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if self.editor.state["kind"] == "full":
            return
        at = event.position()
        if (self._handle() - at).manhattanLength() <= GRAB + 2:
            self._drag = _Drag("cam", True, at, self.cam_rect())
        elif self.cam_rect().contains(at):
            self._drag = _Drag("cam", False, at, self.cam_rect())

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        at = event.position()
        drag = self._drag
        if drag is None:
            if self.editor.state["kind"] != "full":
                near = (self._handle() - at).manhattanLength() <= GRAB + 2
                self.setCursor(Qt.CursorShape.SizeFDiagCursor if near else
                               Qt.CursorShape.SizeAllCursor if self.cam_rect().contains(at) else
                               Qt.CursorShape.ArrowCursor)
            return
        moved = at - drag.start
        rect = QRectF(drag.box)
        if drag.resize:
            side = max(self.screen().width() * SMALLEST * 2, rect.width() + max(moved.x(), moved.y()))
            rect = QRectF(rect.x(), rect.y(), side, side)  # grows from its top-left corner, like a phone editor
        else:
            rect.translate(moved)
        self._set_cam(rect)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        self._drag = None

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("#000000"))
        p.drawRoundedRect(QRectF(self.rect()), 16, 16)
        screen = self.screen()
        p.save()
        clip = QPainterPath()
        clip.addRoundedRect(screen, 11, 11)
        p.setClipPath(clip)
        image = self.editor.image
        state = self.editor.state
        if image is not None:
            p.drawImage(screen, image, self.editor.image_rect(state["game"]))
        else:
            p.fillRect(screen, QColor(theme.RAISED))
        if state["kind"] != "full":
            cam = self.cam_rect()
            shape = QPainterPath()
            if state["kind"] == "round":
                shape.addEllipse(cam)
            else:
                shape.addRoundedRect(cam, cam.width() * 24 / 316, cam.width() * 24 / 316)
            if image is not None:
                p.save()
                p.setClipPath(shape)
                p.drawImage(cam, image, self.editor.image_rect(state["cam_src"]))
                p.restore()
            p.setPen(QPen(QColor("#ffffff"), 2.5))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawPath(shape)
        p.restore()
        if state["kind"] != "full":
            cam = self.cam_rect()
            p.setPen(QPen(QColor(CAM_EDGE), 1, Qt.PenStyle.DashLine))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRect(cam.adjusted(-3, -3, 3, 3))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(CAM_EDGE))
            p.drawEllipse(self._handle(), HANDLE, HANDLE)
        p.end()


class LayoutEditor(QWidget):
    """The Layout pick, the recording with its boxes, and the 9:16 preview, side by side."""

    changed = Signal()

    def __init__(self, parent: QWidget | None = None, own_kind_row: bool = True,
                 source_size: tuple[int, int] = SOURCE, place_pictures: bool = True,
                 phone_size: tuple[int, int] = PHONE):
        """place_pictures False: the host window puts self.source, self.phone and self.hint where it wants them
        (Trim and Export: the boxes on its big picture, the phone in its Layout card)."""
        from sprigcast.app.segmented import Segmented

        super().__init__(parent)
        self.image: QImage | None = None
        self.source_aspect = 16 / 9
        self.state = default_layout("full")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)
        self.kind = Segmented([(key, tr(words)) for key, words in KINDS], "full")
        self.kind.picked.connect(self.set_kind)
        if own_kind_row:  # otherwise the window places self.kind itself
            layout.addWidget(field_label("Layout"))
            row = QHBoxLayout()
            row.addWidget(self.kind)
            row.addStretch(1)
            layout.addLayout(row)
        self.phone_size = phone_size
        self.source = SourceBoxes(self, source_size)
        self.hint = pop_look.text("", pop_look.NOTE)
        self.phone = PhonePreview(self)
        if place_pictures:
            pictures = QHBoxLayout()
            pictures.setSpacing(16)
            left = QVBoxLayout()
            left.setSpacing(6)
            left.addWidget(pop_look.text(tr("Your recording: drag the boxes"), pop_look.NOTE, wrap=False))
            left.addWidget(self.source)
            self.hint.setFixedWidth(SOURCE[0])
            left.addWidget(self.hint)
            left.addStretch(1)
            pictures.addLayout(left)
            pictures.addWidget(self.phone, 0, Qt.AlignmentFlag.AlignTop)
            pictures.addStretch(1)
            layout.addLayout(pictures)
        for part in (self.source, self.phone):
            part.changed.connect(self._changed)
        self.set_kind("full")

    def set_image(self, image: QImage | None, source_aspect: float | None = None) -> None:
        """The picture at the start (and the recording's own shape, when the picture is only a thumbnail)."""
        self.image = image
        aspect = source_aspect or (image.width() / image.height() if image is not None and image.height() else None)
        if aspect and abs(aspect - self.source_aspect) > 1e-3:
            self.source_aspect = aspect
            self.state = {**default_layout(self.state["kind"], aspect), "kind": self.state["kind"]}
        self.source.update()
        self.phone.update()

    def image_rect(self, box: tuple) -> QRectF:
        x, y, w, h = box
        image = self.image
        return QRectF(x * image.width(), y * image.height(), w * image.width(), h * image.height())

    def set_kind(self, kind) -> None:
        kind = kind if kind in dict(KINDS) else "full"
        if kind != "full" and "cam" not in self.state:
            fresh = default_layout(kind, self.source_aspect)
            self.state.update(cam_src=fresh["cam_src"], cam=fresh["cam"])
        self.state["kind"] = kind
        if self.kind.value() != kind:
            self.kind.set_value(kind)
        self.hint.setText(tr("The white box fills the phone screen. Drag it, or pull a corner to zoom in.") if kind == "full"
                          else tr("Put the cyan box around your facecam. On the phone, drag the cam or pull its dot to "
                                  "resize it."))
        self.source.update()
        self.phone.update()
        self._changed()

    def _changed(self) -> None:
        self.changed.emit()

    def layout_dict(self) -> dict:
        """What the export takes (see this file's top)."""
        state = self.state
        out = {"kind": state["kind"], "game": tuple(round(v, 4) for v in state["game"])}
        if state["kind"] != "full":
            out["cam_src"] = tuple(round(v, 4) for v in state["cam_src"])
            out["cam"] = tuple(round(v, 4) for v in state["cam"])
        return out
