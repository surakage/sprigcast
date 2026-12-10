"""Projectors: a canvas, a bloom, a sprig or one source, full screen on a monitor you choose
(or in a window you can move).

A canvas projector shows the newest frame the engine already renders for that canvas. A bloom,
sprig or source projector uses one of the engine's views ("view:<name>", the same thing the
virtual camera uses), drawn only while the projector is open, about 30 times a second, with no
encoding. Esc, a double-click or the right-click menu closes it.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Callable

from PySide6.QtCore import QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QGuiApplication, QImage, QPainter, QScreen
from PySide6.QtWidgets import QWidget
from sprigcast.app.menu_look import V1Menu
from sprigcast.app.preview import kept_copy
from sprigcast.core.lang import tr, tt

log = logging.getLogger(__name__)


def screen_label(index: int, screen: QScreen) -> str:
    size = screen.geometry()
    main = " · main" if screen is QGuiApplication.primaryScreen() else ""
    return f"Full screen on Screen {index + 1}{main}  ({size.width()}×{size.height()})"


HIDE_POINTER = "projector/hide_pointer"  # Settings → General → Projectors (full-screen ones)
ON_TOP = "projector/on_top"


def hide_pointer() -> bool:
    from PySide6.QtCore import QSettings

    return QSettings().value(HIDE_POINTER, True, type=bool)


def on_top() -> bool:
    from PySide6.QtCore import QSettings

    return QSettings().value(ON_TOP, False, type=bool)


REOPEN = "projector/reopen"  # Settings → General → Projectors → Reopen them next time
OPEN_LIST = "projector/open"  # the pop-outs that were open when SprigCast closed (JSON), kept only with REOPEN on


def reopen() -> bool:
    from PySide6.QtCore import QSettings

    return QSettings().value(REOPEN, False, type=bool)


def describe(projector) -> dict:
    """What it takes to open this pop-out again: what it shows, and the screen it filled or where its window sat."""
    kind, ref = getattr(projector, "target", ("canvas", projector.canvas_id))
    full = projector.isFullScreen()
    screen = projector.screen()
    box = projector.geometry()
    return {"canvas": projector.canvas_id, "kind": kind, "ref": ref,
            "screen": (screen.name() if screen is not None else "") if full else "",
            "window": [] if full else [box.x(), box.y(), box.width(), box.height()]}


def save_open(projectors) -> None:
    """SprigCast is closing: keep the open pop-outs for next time (or forget them when the setting is off)."""
    import json

    from PySide6.QtCore import QSettings

    if reopen():
        QSettings().setValue(OPEN_LIST, json.dumps([describe(p) for p in projectors]))
    else:
        QSettings().remove(OPEN_LIST)


def saved() -> list[dict]:
    """The pop-outs kept by save_open ([] with the setting off, or when what's saved can't be read)."""
    import json

    from PySide6.QtCore import QSettings

    if not reopen():
        return []
    try:
        found = json.loads(QSettings().value(OPEN_LIST, "[]", type=str) or "[]")
    except ValueError:
        return []
    return [d for d in found if isinstance(d, dict)] if isinstance(found, list) else []


def on_a_screen(window: list, screens) -> bool:
    """Whether a saved window ([x, y, w, h]) would still be reachable: a good part of it on some screen."""
    from PySide6.QtCore import QRect

    if len(window) != 4:
        return False
    box = QRect(*(int(v) for v in window))
    return any(s.availableGeometry().intersected(box).width() >= 100
               and s.availableGeometry().intersected(box).height() >= 60 for s in screens)


EMPTY_LOOK_S = 1.0  # how often a picture is looked at for being empty once it has something in it
EMPTY_AGAIN_S = 0.2  # and while it is still empty
NOTE_S = 8.0  # how long after opening an empty projector says why it is black


def empty_picture(data) -> bool:
    """True when a picture (RGBA, premultiplied) is see-through everywhere: what it shows drew nothing. Every
    alpha byte is looked at (a small gold frame in one corner counts), ~1 ms for a 1080p picture."""
    import numpy as np

    alpha = np.frombuffer(data, np.uint8)[3::4]
    return alpha.size == 0 or not alpha.any()


_owner = None  # a hidden window that owns every projector (Windows only)


def own(widget: QWidget) -> None:
    """Give a projector an owner, so Windows never takes it for SprigCast's main window (PC test, 2026-11-20: a
    full-screen projector became the process's main window, and anything asking Windows for SprigCast's window
    got the projector). The owner is a hidden window, not the main window: minimizing SprigCast then doesn't take
    projectors on other screens with it. Owned windows lose their taskbar button, so it's asked for back."""
    import sys

    if sys.platform != "win32":
        return
    global _owner
    try:
        from PySide6.QtGui import QWindow

        if _owner is None:
            _owner = QWindow()
            _owner.setTitle(tt("SprigCast projectors"))
            _owner.create()  # a native window, never shown
        hwnd = int(widget.winId())
        handle = widget.windowHandle()
        if handle is not None:
            handle.setTransientParent(_owner)
        import ctypes

        user32 = ctypes.windll.user32
        user32.GetWindowLongPtrW.restype = ctypes.c_ssize_t
        user32.GetWindowLongPtrW.argtypes = (ctypes.c_void_p, ctypes.c_int)
        user32.SetWindowLongPtrW.restype = ctypes.c_ssize_t
        user32.SetWindowLongPtrW.argtypes = (ctypes.c_void_p, ctypes.c_int, ctypes.c_ssize_t)
        gwl_exstyle, ws_ex_appwindow = -20, 0x00040000
        style = user32.GetWindowLongPtrW(hwnd, gwl_exstyle)
        user32.SetWindowLongPtrW(hwnd, gwl_exstyle, style | ws_ex_appwindow)
    except Exception:  # noqa: BLE001 (a projector always opens, owned or not)
        log.warning("projector: couldn't give it an owner", exc_info=True)


class Projector(QWidget):
    """One canvas on one screen. screen=None opens a normal window instead of full screen."""

    def __init__(self, canvas_id: str, title: str, screen: QScreen | None,
                 on_closed: Callable[["Projector"], None], view: str | None = None):
        flags = Qt.WindowType.Window | (Qt.WindowType.WindowStaysOnTopHint if on_top() else Qt.WindowType.Widget)
        super().__init__(None, flags)
        self.canvas_id = canvas_id
        self.view = view  # engine view name for a bloom, sprig or source projector; None for a canvas
        self.pending = None  # newest view frame, handed over by the render thread (see take_pending)
        self.on_closed = on_closed
        self._image: QImage | None = None
        self._data = None  # the bytes _image shows in place
        self.title = title
        self.empty = True  # nothing in the picture yet (all see-through): the note below says so
        self._looked = 0.0  # when the picture was last looked at for being empty
        self._opened = time.monotonic()
        QTimer.singleShot(int(NOTE_S * 1000) + 50, self, self.update)  # the note goes, frames or not
        self.setWindowTitle(tt("{title} · SprigCast projector", title=title))
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent)
        blank = screen is not None and hide_pointer()
        self.setCursor(Qt.CursorShape.BlankCursor if blank else Qt.CursorShape.ArrowCursor)
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.customContextMenuRequested.connect(self._menu)
        own(self)  # before it's shown: never SprigCast's main window to Windows
        if screen is not None:
            self.setGeometry(screen.geometry())
            self.showFullScreen()
            handle = self.windowHandle()
            if handle is not None:
                handle.setScreen(screen)
            self.setGeometry(screen.geometry())
        else:
            self.resize(960, 540)
            self.show()

    def pixel_size(self) -> tuple[int, int]:
        dpr = self.devicePixelRatioF()
        return int(self.width() * dpr), int(self.height() * dpr)

    def tap(self, frame) -> None:
        """Render thread: keep only the newest frame (one assignment, so no lock is needed)."""
        self.pending = frame

    def take_pending(self) -> None:
        frame, self.pending = self.pending, None
        if frame is not None:
            self.set_frame(frame.data, frame.width, frame.height)

    def set_frame(self, data: bytes, width: int, height: int) -> None:
        if isinstance(data, bytes):  # bytes never change: the image uses them in place while we hold them
            self._data = data
            self._image = QImage(data, width, height, width * 4, QImage.Format.Format_RGBX8888)
        else:
            own = self._image if self._data is None else None  # (never one showing someone's bytes in place)
            self._data = None
            self._image = kept_copy(own, data, width, height, QImage.Format.Format_RGBX8888)  # no new memory
        now = time.monotonic()
        if now - self._looked >= (EMPTY_AGAIN_S if self.empty else EMPTY_LOOK_S):
            self._looked = now
            self.empty = empty_picture(data)
        self.update()

    def paintEvent(self, _event) -> None:  # noqa: N802
        # Painting holds Python's lock, and a full-screen projector paints ~30 times a second: keep it to
        # one straight copy when the frame already has the screen's size (the stream drops alpha too).
        p = QPainter(self)
        image = self._image
        if image is None or (self.empty and self.view is not None):
            p.fillRect(self.rect(), QColor("#000000"))
            if time.monotonic() - self._opened < NOTE_S:
                self._note(p)
            p.end()
            return
        w, h = image.width(), image.height()
        scale = min(self.width() / w, self.height() / h)
        dw, dh = w * scale, h * scale
        rect = QRectF((self.width() - dw) / 2, (self.height() - dh) / 2, dw, dh)
        if dw < self.width() - 0.5 or dh < self.height() - 0.5:  # bars at the sides or top and bottom
            p.fillRect(self.rect(), QColor("#000000"))
        if abs(dw - w) > 0.5 or abs(dh - h) > 0.5:
            p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        p.drawImage(rect, image)
        p.end()

    def _note(self, p: QPainter) -> None:
        """Why it's black: what it shows has no picture right now (a window capture whose window isn't open, a
        page with nothing on it, a plugin waiting for chat). Only for the first seconds after it opens, so a
        projector captured for the stream never carries it (PC 2026-12-08: black projectors in Build were all
        things with nothing to draw, and looked broken)."""
        rect = self.rect().adjusted(24, 0, -24, 0)
        size = max(11, min(22, self.height() // 30))
        font = QFont(self.font())
        font.setPixelSize(size)
        font.setBold(True)
        p.setFont(font)
        p.setPen(QColor("#e8eef2"))
        line = int(size * 1.6)
        middle = rect.center().y()
        p.drawText(QRectF(rect.left(), middle - line, rect.width(), line), Qt.AlignmentFlag.AlignCenter,
                   tr("Nothing To Show Yet"))
        font.setBold(False)
        font.setPixelSize(max(10, int(size * 0.75)))
        p.setFont(font)
        p.setPen(QColor("#9aa7b0"))
        p.drawText(QRectF(rect.left(), middle, rect.width(), line), Qt.AlignmentFlag.AlignCenter,
                   p.fontMetrics().elidedText(tr("{title} has no picture right now. It shows here once it does.",
                                                 title=self.title), Qt.TextElideMode.ElideMiddle, rect.width()))

    def keyPressEvent(self, event) -> None:  # noqa: N802
        if event.key() == Qt.Key.Key_Escape:
            self.close()
            return
        super().keyPressEvent(event)

    def mouseDoubleClickEvent(self, _event) -> None:  # noqa: N802
        self.close()

    def _menu(self, pos) -> None:
        menu = V1Menu("", self)
        menu.addAction(tt("Close  (Esc)")).triggered.connect(self.close)
        menu.exec(self.mapToGlobal(pos))
        menu.deleteLater()

    def closeEvent(self, event) -> None:  # noqa: N802
        self.on_closed(self)
        super().closeEvent(event)
