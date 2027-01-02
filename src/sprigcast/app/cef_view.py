"""A CEF page (native/pages SprigCastPages) shown in SprigCast's window: web panels, and Interact for page leaves.

The page lives in SprigCastPages like every page leaf; this widget only shows its newest picture (the same shared
memory block the engine reads, opened again here so each reader keeps its own place) and hands it the mouse and
keys. Light: a timer looks for a new picture 30 times a second only while the widget is on screen, and a page
that didn't change costs one counter read.
"""

from __future__ import annotations

import logging
import sys
from typing import Any

from PySide6.QtCore import QPointF, QRect, Qt, QTimer
from PySide6.QtGui import QCursor, QImage, QPainter
from PySide6.QtWidgets import QLabel, QScrollArea, QVBoxLayout, QWidget

from sprigcast.app import theme
from sprigcast.core.lang import tr

log = logging.getLogger(__name__)

TICK_MS = 33
# CEF's modifier flags (cef_event_flags_t)
SHIFT, CONTROL, ALT, LEFT, MIDDLE, RIGHT, COMMAND = 1 << 1, 1 << 2, 1 << 3, 1 << 4, 1 << 5, 1 << 6, 1 << 7

# Chromium's cursor types (cef_cursor_type_t) SprigCast shows; the rest are the arrow
CURSORS = {1: Qt.CursorShape.CrossCursor, 2: Qt.CursorShape.PointingHandCursor, 3: Qt.CursorShape.IBeamCursor,
           4: Qt.CursorShape.WaitCursor, 5: Qt.CursorShape.WhatsThisCursor, 6: Qt.CursorShape.SizeHorCursor,
           7: Qt.CursorShape.SizeVerCursor, 8: Qt.CursorShape.SizeFDiagCursor, 9: Qt.CursorShape.SizeBDiagCursor,
           10: Qt.CursorShape.SizeVerCursor, 11: Qt.CursorShape.SizeBDiagCursor, 12: Qt.CursorShape.SizeFDiagCursor,
           13: Qt.CursorShape.SizeHorCursor, 14: Qt.CursorShape.SizeVerCursor, 15: Qt.CursorShape.SizeHorCursor,
           16: Qt.CursorShape.SizeBDiagCursor, 17: Qt.CursorShape.SizeFDiagCursor, 18: Qt.CursorShape.SizeHorCursor,
           19: Qt.CursorShape.SizeVerCursor, 31: Qt.CursorShape.SizeAllCursor, 32: Qt.CursorShape.BusyCursor,
           36: Qt.CursorShape.ForbiddenCursor, 37: Qt.CursorShape.OpenHandCursor, 38: Qt.CursorShape.ClosedHandCursor}

K = Qt.Key
# Qt keys -> Windows virtual-key codes (what Chromium goes by on every system)
VK = {K.Key_Backspace: 0x08, K.Key_Tab: 0x09, K.Key_Backtab: 0x09, K.Key_Return: 0x0D, K.Key_Enter: 0x0D,
      K.Key_Shift: 0x10, K.Key_Control: 0x11, K.Key_Alt: 0x12, K.Key_Pause: 0x13, K.Key_CapsLock: 0x14,
      K.Key_Escape: 0x1B, K.Key_Space: 0x20, K.Key_PageUp: 0x21, K.Key_PageDown: 0x22, K.Key_End: 0x23,
      K.Key_Home: 0x24, K.Key_Left: 0x25, K.Key_Up: 0x26, K.Key_Right: 0x27, K.Key_Down: 0x28, K.Key_Insert: 0x2D,
      K.Key_Delete: 0x2E, K.Key_Meta: 0x5B, K.Key_Menu: 0x5D, K.Key_Semicolon: 0xBA, K.Key_Colon: 0xBA,
      K.Key_Equal: 0xBB, K.Key_Plus: 0xBB, K.Key_Comma: 0xBC, K.Key_Less: 0xBC, K.Key_Minus: 0xBD,
      K.Key_Underscore: 0xBD, K.Key_Period: 0xBE, K.Key_Greater: 0xBE, K.Key_Slash: 0xBF, K.Key_Question: 0xBF,
      K.Key_QuoteLeft: 0xC0, K.Key_AsciiTilde: 0xC0, K.Key_BracketLeft: 0xDB, K.Key_BraceLeft: 0xDB,
      K.Key_Backslash: 0xDC, K.Key_Bar: 0xDC, K.Key_BracketRight: 0xDD, K.Key_BraceRight: 0xDD,
      K.Key_Apostrophe: 0xDE, K.Key_QuoteDbl: 0xDE}


def virtual_key(key: int) -> int:
    if K.Key_A <= key <= K.Key_Z or K.Key_0 <= key <= K.Key_9:
        return int(key)
    if K.Key_F1 <= key <= K.Key_F24:
        return 0x70 + int(key) - int(K.Key_F1)
    return VK.get(key, 0)


def modifiers(mods, buttons=None) -> int:
    flags = 0
    M = Qt.KeyboardModifier
    if mods & M.ShiftModifier:
        flags |= SHIFT
    if mods & M.ControlModifier:
        flags |= COMMAND if sys.platform == "darwin" else CONTROL
    if mods & M.AltModifier:
        flags |= ALT
    if mods & M.MetaModifier and sys.platform == "darwin":
        flags |= CONTROL
    if buttons is not None:
        B = Qt.MouseButton
        if buttons & B.LeftButton:
            flags |= LEFT
        if buttons & B.MiddleButton:
            flags |= MIDDLE
        if buttons & B.RightButton:
            flags |= RIGHT
    return flags


def _button(button) -> int | None:
    B = Qt.MouseButton
    return {B.LeftButton: 0, B.MiddleButton: 1, B.RightButton: 2}.get(button)


class CefView(QWidget):
    """One CEF page in a widget. follow=True: the page takes the widget's size (a web panel; on_resize is told);
    else the widget takes the page's (Interact, inside a scroll area)."""

    def __init__(self, host, source_id: str, follow: bool = True, on_resize=None, parent: QWidget | None = None):
        super().__init__(parent)
        self.host, self.source_id, self.follow, self.on_resize = host, source_id, follow, on_resize
        self.sleeps_hidden = follow  # a web panel's page sleeps while the panel is hidden (a page leaf's: the engine's)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setMouseTracking(True)
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent, False)
        self._slot = None
        self._slot_name = None
        self._image: QImage | None = None
        self._cursor = 0
        self._clicks = (0, 0.0, None)  # (count, when, button): Chromium wants double clicks counted
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)

    # Pictures -----------------------------------------------------------------------------------

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self._timer.start(TICK_MS)
        self.host.pause(self.source_id, False)

    def hideEvent(self, event) -> None:
        super().hideEvent(event)
        self._timer.stop()
        if self.sleeps_hidden:
            self.host.pause(self.source_id, True)

    def _tick(self) -> None:
        name = self.host.shared_name(self.source_id)
        if name != self._slot_name:
            self._close_slot()
            if name:
                from sprigcast.app.browser_helper import FrameSlot, _attach

                try:
                    self._slot = FrameSlot(_attach(name), owner=False)
                    self._slot_name = name
                except (OSError, ValueError):
                    return
        if self._slot is not None:
            try:
                frame = self._slot.read()
            except (TypeError, ValueError):
                frame = None
            if frame is not None:
                h, w = frame.shape[:2]
                image = QImage(frame.data, w, h, w * 4, QImage.Format.Format_RGBA8888).copy()
                if self.follow:
                    image.setDevicePixelRatio(max(1.0, w / max(1, self.width())))
                elif self.size().width() != w or self.size().height() != h:
                    self.setFixedSize(w, h)
                self._image = image
                self.update()
        cursor = getattr(self.host, "cursor_of", lambda _id: 0)(self.source_id)
        if cursor != self._cursor:
            self._cursor = cursor
            self.setCursor(QCursor(CURSORS.get(cursor, Qt.CursorShape.ArrowCursor)))

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        if self._image is None:
            painter.fillRect(self.rect(), Qt.GlobalColor.transparent)
            painter.setPen(Qt.GlobalColor.gray)
            painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, tr("Loading…"))
        else:
            painter.drawImage(QRect(0, 0, self.width(), self.height()), self._image)
        painter.end()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        if self.follow and self.on_resize is not None:
            self.on_resize(max(1, self.width()), max(1, self.height()), self.devicePixelRatioF())

    def _close_slot(self) -> None:
        if self._slot is not None:
            try:
                self._slot.close()
            except Exception:
                log.debug("page view slot", exc_info=True)
        self._slot, self._slot_name = None, None

    def close_view(self) -> None:
        self._timer.stop()
        self._close_slot()

    # Mouse and keys ------------------------------------------------------------------------------

    def _send(self, event: dict[str, Any]) -> None:
        send = getattr(self.host, "input", None)
        if send is not None:
            send(self.source_id, event)

    def _at(self, pos: QPointF) -> tuple[int, int]:
        return round(pos.x()), round(pos.y())

    def mouseMoveEvent(self, event) -> None:
        x, y = self._at(event.position())
        self._send({"type": "move", "x": x, "y": y, "mods": modifiers(event.modifiers(), event.buttons())})

    def leaveEvent(self, event) -> None:
        self._send({"type": "leave", "x": 0, "y": 0, "mods": 0})
        super().leaveEvent(event)

    def mousePressEvent(self, event) -> None:
        import time

        button = _button(event.button())
        if button is None:
            return
        self.setFocus()
        count, when, last = self._clicks
        now = time.monotonic()
        count = count + 1 if last == button and now - when < 0.45 else 1
        self._clicks = (count, now, button)
        x, y = self._at(event.position())
        self._send({"type": "down", "x": x, "y": y, "button": button, "clicks": min(count, 3),
                    "mods": modifiers(event.modifiers(), event.buttons())})

    def mouseDoubleClickEvent(self, event) -> None:
        self.mousePressEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        button = _button(event.button())
        if button is None:
            return
        x, y = self._at(event.position())
        self._send({"type": "up", "x": x, "y": y, "button": button, "clicks": min(self._clicks[0], 3),
                    "mods": modifiers(event.modifiers(), event.buttons())})

    def wheelEvent(self, event) -> None:
        x, y = self._at(event.position())
        delta = event.angleDelta()
        self._send({"type": "wheel", "x": x, "y": y, "dx": delta.x(), "dy": delta.y(),
                    "mods": modifiers(event.modifiers(), event.buttons())})
        event.accept()

    def focusInEvent(self, event) -> None:
        self._send({"type": "focus", "on": True})
        super().focusInEvent(event)

    def focusOutEvent(self, event) -> None:
        self._send({"type": "focus", "on": False})
        super().focusOutEvent(event)

    def focusNextPrevChild(self, forward: bool) -> bool:
        return False  # Tab moves inside the page, not out of it

    def _key(self, event, kind: str) -> None:
        native = event.nativeScanCode()
        if sys.platform == "win32":
            native = (native << 16) | 1 | ((1 << 30 | 1 << 31) if kind == "up" else 0)
        base = {"type": "key", "code": virtual_key(event.key()), "native": native,
                "mods": modifiers(event.modifiers())}
        self._send({**base, "kind": kind})
        text = event.text()
        if kind == "down" and text and (text.isprintable() or text in "\r\t"):
            for ch in text:
                self._send({**base, "kind": "char", "char": ord(ch) if ord(ch) < 0x10000 else 0})
        elif kind == "down" and event.key() in (K.Key_Return, K.Key_Enter):
            self._send({**base, "kind": "char", "char": 13})

    def keyPressEvent(self, event) -> None:
        self._key(event, "down")

    def keyReleaseEvent(self, event) -> None:
        self._key(event, "up")


class CefInteractWindow(QWidget):
    """Interact for a page leaf on CEF: the same page, at its own size, to click and type in. What you do shows on
    stream too, because it is the very page the stream shows."""

    def __init__(self, host, source_id: str, title: str, parent: QWidget | None = None):
        super().__init__(parent, Qt.WindowType.Window)
        self.host, self.source_id = host, source_id
        self.setWindowTitle(tr("Interact: {title} · SprigCast", title=title))
        self.setObjectName("interactWindow")
        self.setStyleSheet(f"#interactWindow {{ background: {theme.BG}; }}")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 14, 16, 16)
        layout.setSpacing(10)
        note = QLabel(tr("Click and type in the page here. Everything you do shows on stream too."))
        note.setStyleSheet(f"color: {theme.MUTED};")
        layout.addWidget(note)
        self.scroller = QScrollArea()
        self.scroller.setWidgetResizable(False)
        self.scroller.setStyleSheet("QScrollArea { border: none; background: transparent; }")
        layout.addWidget(self.scroller, 1)
        self._was_paused = bool(getattr(host, "_paused", {}).get(source_id))
        self.view = CefView(host, source_id, follow=False)
        self.scroller.setWidget(self.view)
        self.view.setFocus()
        self._title = title
        log.info("interact: %s opened", title)  # (Dew, 2027-01-01: nothing said when it opened or what closed it)

    def size_to(self, w: int, h: int) -> None:
        self.view.setFixedSize(w, h)
        self.resize(min(w + 40, 1400), min(h + 80, 900))

    def closeEvent(self, event) -> None:
        log.info("interact: %s closed", self._title)
        self.view.close_view()
        if self._was_paused:  # back as the engine had it: a page leaf off air sleeps again
            self.host.pause(self.source_id, True)
        windows = getattr(self.host, "_interacting", None)
        if windows is not None and windows.get(self.source_id) is self:
            windows.pop(self.source_id, None)
        super().closeEvent(event)
