"""(user 2027-01-01) SprigCast's taskbar icon has a red dot while it is live or recording: the Windows taskbar, the Mac
Dock and the Linux docks that show a window's own icon. The dot is drawn on the app icon itself (one
QApplication.setWindowIcon) for the Dock and docks; the tray icon has its own words.

Windows (Dew, build 18: the log said "on", the taskbar kept the plain S): SprigCast has its own app id, so a pinned
or grouped taskbar button shows the shortcut's icon, never the window's. There the dot is the taskbar's own overlay
(ITaskbarList3.SetOverlayIcon, as a chat app's unread badge), put on the button of the window that owns it, and what
Windows answers is logged."""
from __future__ import annotations

import logging

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPen, QPixmap

log = logging.getLogger(__name__)

RED = "#ef3340"  # a plain red: it's the dot people know from a recording light, at 16 px too
RING = "#ffffff"  # a thin light ring keeps it apart from the S and a dark taskbar
SIZES = (16, 20, 24, 32, 40, 48, 64, 128, 256)  # each drawn whole: Windows picks one, a scaled-down dot goes muddy
def dot_share(side: int) -> float:
    """(Petal) of the icon's side: 44% where it must be that big to be seen (16, 24 px); smaller above, so the S
    keeps reading as SprigCast."""
    return 0.44 if side <= 24 else 0.38 if side <= 32 else 0.34


def dotted(base: QIcon) -> QIcon:
    """The icon with the red dot in its lower right corner, at each size."""
    icon = QIcon()
    for side in SIZES:
        picture = base.pixmap(side, side)
        if picture.isNull():
            continue
        picture = picture.copy()  # (a pixmap from an icon can be shared)
        side = picture.width()  # (an icon made from a small picture gives it at its own size)
        painter = QPainter(picture)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        size = side * dot_share(side)
        ring = max(1.0, side / 20)
        spot = QRectF(side - size - ring / 2, side - size - ring / 2, size, size)
        painter.setPen(QPen(QColor(RING), ring))
        painter.setBrush(QColor(RED))
        painter.drawEllipse(spot)
        painter.end()
        icon.addPixmap(picture)
    return icon


class TaskDot:
    """show(live, recording), asked often by the window: the icon changes only when the dot comes or goes."""

    def __init__(self, app, base: QIcon):
        self.app = app
        self.base = base
        self._dotted: QIcon | None = None  # made the first time it's needed
        self.on = False

    def show(self, live: bool, recording: bool, window=None) -> None:
        """window: the main window, whose taskbar button gets Windows' overlay."""
        on = bool(live or recording)
        if on == self.on:
            return
        self.on = on
        if on and self._dotted is None:
            self._dotted = dotted(self.base)
        self.app.setWindowIcon(self._dotted if on else self.base)
        doing = " and ".join(what for what, yes in (("live", live), ("recording", recording)) if yes)
        log.info("taskbar: the red dot %s", f"is on ({doing})" if on else "is off")
        import sys

        if sys.platform == "win32" and window is not None:
            answer = windows_overlay(int(window.winId()), on, doing)
            if answer == 0:
                log.info("taskbar: Windows took the red dot's %s", "overlay" if on else "removal")
            else:
                log.warning("taskbar: Windows said no to the red dot (%s)", answer)


def overlay_picture(side: int = 32) -> QPixmap:
    """The overlay Windows draws on the button's lower right: the dot alone, whole, with its light ring."""
    picture = QPixmap(side, side)
    picture.fill(Qt.GlobalColor.transparent)
    painter = QPainter(picture)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    ring = max(1.0, side / 12)
    painter.setPen(QPen(QColor(RING), ring))
    painter.setBrush(QColor(RED))
    painter.drawEllipse(QRectF(ring / 2, ring / 2, side - ring, side - ring))
    painter.end()
    return picture


_TASKBAR: list = []  # the ITaskbarList3, made once
_ICON: list = []  # the overlay's HICON, made once


def windows_overlay(hwnd: int, on: bool, words: str):
    """Windows' taskbar overlay on (the dot) or off for the button of window hwnd: 0 when Windows took it, else
    what went wrong (its HRESULT in hex, or the step)."""
    import ctypes
    import uuid
    from ctypes import WINFUNCTYPE, byref, c_long, c_void_p, c_wchar_p, wintypes

    try:
        if not _TASKBAR:
            ole32 = ctypes.windll.ole32
            ole32.CoInitializeEx(None, 2)  # (apartment; Qt's own thread has it already, which is fine)
            clsid = (ctypes.c_byte * 16).from_buffer_copy(uuid.UUID("56FDF344-FD6D-11d0-958A-006097C9A090").bytes_le)
            iid = (ctypes.c_byte * 16).from_buffer_copy(uuid.UUID("EA1AFB91-9E28-4B86-90E9-9E9F8A5EEFAF").bytes_le)
            ptr = c_void_p()
            hr = ole32.CoCreateInstance(byref(clsid), None, 1, byref(iid), byref(ptr)) & 0xFFFFFFFF
            if hr or not ptr.value:
                return f"CoCreateInstance 0x{hr:08X}"
            init = _method(ptr, 3, WINFUNCTYPE(c_long, c_void_p))
            hr = init(ptr) & 0xFFFFFFFF  # HrInit
            if hr:
                return f"HrInit 0x{hr:08X}"
            _TASKBAR.append(ptr)
        ptr = _TASKBAR[0]
        icon = 0
        if on:
            if not _ICON:
                _ICON.append(_hicon(overlay_picture(32)))
            icon = _ICON[0]
            if not icon:
                return "the dot's icon couldn't be made"
        overlay = _method(ptr, 18, WINFUNCTYPE(c_long, c_void_p, wintypes.HWND, wintypes.HICON, c_wchar_p))
        hr = overlay(ptr, hwnd, icon or None, words or None) & 0xFFFFFFFF  # SetOverlayIcon (the words: screen readers)
        return 0 if hr == 0 else f"SetOverlayIcon 0x{hr:08X}"
    except (OSError, AttributeError, ValueError) as exc:
        return f"{type(exc).__name__}: {exc}"


def _method(ptr, index: int, kind):
    """A COM object's method by its place in the vtable."""
    import ctypes

    table = ctypes.cast(ptr, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
    return kind(table[index])


def _hicon(picture: QPixmap) -> int:
    """An HICON of the picture (32-bit with its alpha), made with CreateIconIndirect."""
    import ctypes
    from ctypes import wintypes

    from PySide6.QtGui import QImage

    image = picture.toImage().convertToFormat(QImage.Format.Format_ARGB32)  # BGRA in memory, as a DIB wants
    side_w, side_h = image.width(), image.height()

    class BITMAPINFOHEADER(ctypes.Structure):
        _fields_ = [("biSize", wintypes.DWORD), ("biWidth", wintypes.LONG), ("biHeight", wintypes.LONG),
                    ("biPlanes", wintypes.WORD), ("biBitCount", wintypes.WORD), ("biCompression", wintypes.DWORD),
                    ("biSizeImage", wintypes.DWORD), ("biXPelsPerMeter", wintypes.LONG),
                    ("biYPelsPerMeter", wintypes.LONG), ("biClrUsed", wintypes.DWORD),
                    ("biClrImportant", wintypes.DWORD)]

    class ICONINFO(ctypes.Structure):
        _fields_ = [("fIcon", wintypes.BOOL), ("xHotspot", wintypes.DWORD), ("yHotspot", wintypes.DWORD),
                    ("hbmMask", wintypes.HBITMAP), ("hbmColor", wintypes.HBITMAP)]

    gdi32, user32 = ctypes.windll.gdi32, ctypes.windll.user32
    gdi32.CreateDIBSection.restype = wintypes.HBITMAP
    gdi32.CreateBitmap.restype = wintypes.HBITMAP
    user32.CreateIconIndirect.restype = wintypes.HICON
    header = BITMAPINFOHEADER(ctypes.sizeof(BITMAPINFOHEADER), side_w, -side_h, 1, 32, 0, 0, 0, 0, 0, 0)  # top-down
    bits = ctypes.c_void_p()
    color = gdi32.CreateDIBSection(None, ctypes.byref(header), 0, ctypes.byref(bits), None, 0)
    if not color or not bits.value:
        return 0
    ctypes.memmove(bits, bytes(image.constBits())[: side_w * side_h * 4], side_w * side_h * 4)
    mask = gdi32.CreateBitmap(side_w, side_h, 1, 1, None)
    info = ICONINFO(True, 0, 0, mask, color)
    icon = user32.CreateIconIndirect(ctypes.byref(info)) or 0
    gdi32.DeleteObject(color)
    gdi32.DeleteObject(mask)
    return icon


_DOT: list[TaskDot] = []


def task_dot() -> TaskDot | None:
    """The app's one TaskDot, made from the icon main.py gave the app; None before that."""
    if not _DOT:
        from PySide6.QtWidgets import QApplication

        app = QApplication.instance()
        if app is None or app.windowIcon().isNull():
            return None
        _DOT.append(TaskDot(app, app.windowIcon()))
    return _DOT[0]
