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

from PySide6.QtCore import QPoint, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QGuiApplication, QImage, QPainter, QPen, QScreen
from PySide6.QtWidgets import QFrame, QHBoxLayout, QPushButton, QWidget
from sprigcast.app import icons, theme
from sprigcast.app.labels import literal
from sprigcast.app.menu_look import NOTE, V1Menu, line_icon
from sprigcast.app.preview import kept_copy
from sprigcast.core.lang import tr, tt

log = logging.getLogger(__name__)


HIDE_POINTER = "projector/hide_pointer"  # Settings → General → Editing (full-screen ones)
ON_TOP = "projector/on_top"


def hide_pointer() -> bool:
    from PySide6.QtCore import QSettings

    return QSettings().value(HIDE_POINTER, True, type=bool)


def on_top() -> bool:
    from PySide6.QtCore import QSettings

    return QSettings().value(ON_TOP, False, type=bool)


REOPEN = "projector/reopen"  # Settings → General → Editing → Reopen them next time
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


BAR_HIDE_MS = 1800  # the hover bar goes this long after the mouse stops
FIT, ORIGINAL = "fit", "original"


class HoverBar(QFrame):
    """(Petal's Build pop-ups s15) What it shows, Size, On Top, Full Screen and a red ×, along the top while the mouse
    moves. A plain child widget, made on the first move: nothing is drawn on the picture itself."""

    def __init__(self, projector: "Projector"):
        super().__init__(projector)
        self.projector = projector
        self.setObjectName("projectorBar")
        # (0.8 flat, Petal set 4) one panel, one edge, its parts split by lines (it was four pills), the red round ×
        self.setStyleSheet(f"#projectorBar {{ background: {theme.PANEL}; border: 1px solid {theme.EDGE_STRONG};"
                           " border-radius: 12px; }")
        row = QHBoxLayout(self)
        row.setContentsMargins(4, 4, 6, 4)
        row.setSpacing(0)
        self.showing = self._button("", projector.showing_menu)
        self.size_pick = self._button("", projector.size_menu)
        self.top = QPushButton()
        self.top.setCheckable(True)
        self.top.setIcon(icons.icon("pack:pin", theme.TEXT, 16))
        self.top.setCursor(Qt.CursorShape.PointingHandCursor)
        self.top.setToolTip(tt("Stays above other windows"))
        self.top.clicked.connect(lambda on: projector.set_on_top(on))
        self.screen_pick = self._button(tt("Full Screen"), projector.screens_menu)
        self.top.setMinimumHeight(30)
        self.top.setStyleSheet(self._part_style() +  # on = green words and pin, off = plain ink
                               f"QPushButton:checked {{ color: {theme.ACCENT}; }}")
        close = QPushButton()
        close.setToolTip(tt("Close  (Esc)"))
        close.setAccessibleName(tt("Close"))
        close.setCursor(Qt.CursorShape.PointingHandCursor)
        theme.make_cross(close, 30, red=True)
        close.clicked.connect(projector.close)
        for i, widget in enumerate((self.showing, self.size_pick, self.top, self.screen_pick)):
            if i:
                row.addWidget(self._split())
            row.addWidget(widget)
        row.addSpacing(6)
        row.addWidget(close)
        self.hide()

    @staticmethod
    def _part_style() -> str:
        """A part of the flat bar: no pill of its own, the row's hover shade when the mouse is on it."""
        return (f"QPushButton {{ background: transparent; border: none; border-radius: 8px; padding: 4px 12px;"
                f" color: {theme.TEXT_BRIGHT}; font-weight: 700; min-height: 22px; }}"
                f"QPushButton:hover {{ background: {theme.SELECT_BG}; }}"
                "QPushButton::menu-indicator { image: none; width: 0; }")

    @staticmethod
    def _split() -> QFrame:
        line = QFrame()
        line.setFixedSize(1, 20)
        line.setStyleSheet(f"background: {theme.PANE_LINE}; border: none;")
        return line

    def _button(self, words: str, fill) -> QPushButton:
        from sprigcast.app.between_blooms import PickButton

        button = PickButton(stretch=False)  # words, then the soft chevron, like every SprigCast drop-down
        button.setStyleSheet(self._part_style())
        button.setMinimumHeight(30)
        button.show_text(words)
        button.clicked.connect(lambda: self._drop(button, fill))
        return button

    @staticmethod
    def _tile(name: str):
        return icons.icon(f"pack:{name}", theme.TEXT, 16).pixmap(16, 16)

    def _drop(self, button: QPushButton, fill) -> None:
        menu = V1Menu("", self)
        menu.set_flat()
        fill(menu)
        self.projector.menu_open = True
        menu.exec(button.mapToGlobal(QPoint(0, button.height() + 4)))
        menu.deleteLater()
        self.projector.menu_open = False
        self.projector.bar_later()

    def refresh(self) -> None:
        p = self.projector
        self.showing.show_text(p.showing_words(), self._tile("bloom" if p.target[0] == "bloom" else "monitor"))
        self.size_pick.show_text(tt("Fit") if p.fit == FIT else tt("Original"))
        self.top.setText(tt("On Top"))
        self.top.setChecked(p.on_top)
        self.top.setIcon(icons.icon("pack:pin", theme.ACCENT if p.on_top else theme.TEXT, 16))
        self.screen_pick.show_text(tt("Full Screen") if p.isFullScreen() else tt("In a Window"), self._tile("monitor"))
        self.adjustSize()
        self.move(max(8, (p.width() - self.width()) // 2), 16)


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
        self.host = None  # the main window: switching what it shows asks it (set by open_projector)
        self.target = ("canvas", canvas_id)
        self.on_top = on_top()
        self.fit = FIT
        self.zones = "Off"  # safe zones drawn over a vertical canvas, only on this screen
        self.menu_open = False
        self.bar: HoverBar | None = None
        self._bar_timer = QTimer(self)
        self._bar_timer.setSingleShot(True)
        self._bar_timer.timeout.connect(self._bar_hide)
        self.setMouseTracking(True)
        QTimer.singleShot(int(NOTE_S * 1000) + 50, self, self.update)  # the note goes, frames or not
        self.setWindowTitle(tt("{title} · SprigCast projector", title=title))
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent)
        self.pointer_hidden = screen is not None and hide_pointer()
        self._cursor()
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
        scale = min(self.width() / w, self.height() / h) if self.fit == FIT else 1 / self.devicePixelRatioF()
        dw, dh = w * scale, h * scale
        rect = QRectF((self.width() - dw) / 2, (self.height() - dh) / 2, dw, dh)
        if dw < self.width() - 0.5 or dh < self.height() - 0.5:  # bars at the sides or top and bottom
            p.fillRect(self.rect(), QColor("#000000"))
        if abs(dw - w) > 0.5 or abs(dh - h) > 0.5:
            p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        p.drawImage(rect, image)
        if self.zones != "Off" and h > w:
            self._draw_zones(p, rect, w, h)
        p.end()

    def _draw_zones(self, p: QPainter, rect: QRectF, w: int, h: int) -> None:
        """Where the vertical apps draw over the stream: only on this screen, never in the picture sent out."""
        from sprigcast.app import safe_zones

        sx, sy = rect.width() / w, rect.height() / h
        p.setPen(QPen(QColor(255, 210, 90, 220), 2, Qt.PenStyle.DashLine))
        for _label, x, y, zw, zh in safe_zones.zones(self.zones, w, h):
            box = QRectF(rect.left() + x * sx, rect.top() + y * sy, zw * sx, zh * sy)
            p.fillRect(box, QColor(255, 200, 60, 46))
            p.drawRect(box.adjusted(1, 1, -1, -1))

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
        font.setPixelSize(max(9, int(size * 0.6)))
        p.setFont(font)
        p.setPen(QColor("#6f7d76"))
        p.drawText(QRectF(rect.left(), middle + line, rect.width(), line), Qt.AlignmentFlag.AlignCenter,
                   tr("This note goes away in a few seconds"))

    def keyPressEvent(self, event) -> None:  # noqa: N802
        if event.key() == Qt.Key.Key_Escape:
            self.close()
            return
        super().keyPressEvent(event)

    def mouseDoubleClickEvent(self, _event) -> None:  # noqa: N802
        self.close()

    # The hover bar

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        super().mouseMoveEvent(event)
        if self.bar is None:
            self.bar = HoverBar(self)
        if not self.bar.isVisible():
            self.bar.refresh()
            self.bar.show()
            self.bar.raise_()
            if self.pointer_hidden:
                self.unsetCursor()
        self.bar_later()

    def bar_later(self) -> None:
        self._bar_timer.start(BAR_HIDE_MS)

    def _bar_hide(self) -> None:
        if self.bar is None:
            return
        if self.menu_open or self.bar.underMouse():
            self.bar_later()
            return
        self.bar.hide()
        self._cursor()

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        if self.bar is not None and self.bar.isVisible():
            self.bar.refresh()

    def _cursor(self) -> None:
        self.setCursor(Qt.CursorShape.BlankCursor if self.pointer_hidden else Qt.CursorShape.ArrowCursor)

    # What the bar and the right-click change (this projector only)

    def set_on_top(self, on: bool) -> None:
        self.on_top = on
        full = self.isFullScreen()
        self.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, on)  # this hides the window: show it again
        self.showFullScreen() if full else self.show()
        if self.bar is not None:
            self.bar.refresh()

    def set_fit(self, fit: str) -> None:
        self.fit = fit
        self.update()
        if self.bar is not None:
            self.bar.refresh()

    def set_zones(self, choice: str) -> None:
        self.zones = choice
        self.update()

    def set_pointer_hidden(self, hidden: bool) -> None:
        self.pointer_hidden = hidden
        self._cursor()

    def go_full(self, screen: QScreen | None) -> None:
        """Fill `screen` (one projector a screen: one already there closes), or None: back in a window."""
        if screen is None:
            if self.isFullScreen():
                self.showNormal()
                self.resize(960, 540)
        else:
            for other in list(getattr(self.host, "projectors", [])):
                if other is not self and other.isFullScreen() and other.screen() is screen:
                    other.close()
            handle = self.windowHandle()
            if handle is not None:
                handle.setScreen(screen)
            self.setGeometry(screen.geometry())
            self.showFullScreen()
        if self.bar is not None:
            self.bar.refresh()

    def show_instead(self, kind: str, ref: str, canvas_id: str) -> None:
        """Show something else here: a new projector takes this one's place, size and choices."""
        if self.host is None or (kind, ref) == self.target:
            return
        screen = self.screen() if self.isFullScreen() else None
        box = self.geometry()
        if screen is not None:
            self.close()  # (one a screen)
        new = self.host.open_projector(canvas_id, screen, kind, ref)
        if screen is None:
            new.setGeometry(box)
        new.fit, new.pointer_hidden = self.fit, self.pointer_hidden
        new._cursor()
        if new.on_top != self.on_top:
            new.set_on_top(self.on_top)
        if screen is None:
            self.close()

    # Menus (the bar's drop-downs are parts of the right-click)

    def showing_menu(self, menu) -> None:
        menu.setToolTipsVisible(True)
        menu.heading(tr("Showing"))
        host = self.host
        if host is None:
            return
        for canvas in host.collection.canvases:
            vertical = canvas.height > canvas.width
            act = menu.addAction(line_icon("phone" if vertical else "monitor"),
                                 f"{tt('Canvas')} · {canvas.id.capitalize()}")
            act.setCheckable(True)
            act.setChecked(self.target == ("canvas", canvas.id))
            act.setToolTip(tr("What goes out on that canvas"))
            act.triggered.connect(lambda _=False, c=canvas.id: self.show_instead("canvas", c, c))
        for kind, label, icon in (("show", "A Bloom", "bloom"), ("part", "A Sprig", "sprig")):
            scenes = [sc for sc in host.collection.scenes if sc.kind == kind]
            sub = menu.addMenu(line_icon(icon), tt(label))
            sub.setEnabled(bool(scenes))
            now = next((sc for sc in scenes if self.target == ("bloom", sc.id)), None)
            if now is not None:
                sub.menuAction().setProperty(NOTE, now.name)
            from sprigcast.app.menu_look import twin_names

            names = twin_names(scenes, host.collection.canvases[0].id)  # (Petal, build 16 row 24: two alike rows)
            for sc in sorted(scenes, key=lambda x: names[x.id].lower()):
                act = sub.addAction(literal(names[sc.id]))  # (an & in a name stays an &)
                act.setCheckable(True)
                act.setChecked(sc is now)
                canvas = sc.canvas if host.collection.canvas(sc.canvas) is not None else self.canvas_id
                act.triggered.connect(lambda _=False, i=sc.id, c=canvas: self.show_instead("bloom", i, c))

    def screens_menu(self, menu) -> None:
        menu.heading(tr("Screens"))
        mine = self.screen() if self.isFullScreen() else None
        for i, screen in enumerate(QGuiApplication.screens()):
            name = tr("Screen {n}", n=i + 1)
            if screen is QGuiApplication.primaryScreen():
                name = f"{name} · {tr('Main')}"
            act = menu.addAction(name)
            act.setProperty(NOTE, f"{screen.geometry().width()}×{screen.geometry().height()}")
            act.setCheckable(True)
            act.setChecked(screen is mine)
            act.triggered.connect(lambda _=False, sc=screen: self.go_full(sc))
        menu.addSeparator()
        window = menu.addAction(tt("In a Window"))
        window.setCheckable(True)
        window.setChecked(mine is None)
        window.triggered.connect(lambda: self.go_full(None))

    def size_menu(self, menu) -> None:
        for fit, label, tip in ((FIT, "Fit", "The whole picture, as big as this fits"),
                                (ORIGINAL, "Original", "One picture pixel a screen pixel")):
            act = menu.addAction(tt(label))
            act.setToolTip(tr(tip))
            act.setCheckable(True)
            act.setChecked(self.fit == fit)
            act.triggered.connect(lambda _=False, f=fit: self.set_fit(f))
        menu.setToolTipsVisible(True)

    def showing_words(self) -> str:
        """What it shows: a canvas says the bloom on it now and its shape (Gaming · Horizontal)."""
        if self.target[0] != "canvas" or self.host is None:
            return self.title
        live = self.host.collection.active_scenes.get(self.canvas_id)
        name = next((sc.name for sc in self.host.collection.scenes if sc.id == live), "")
        return f"{name} · {self.title}" if name else self.title

    def vertical(self) -> bool:
        canvas = self.host.collection.canvas(self.canvas_id) if self.host is not None else None
        return canvas is not None and canvas.height > canvas.width

    def _menu(self, pos) -> None:
        """(Petal's Build pop-ups s15) Everything the bar does, and more, at the cursor."""
        from sprigcast.app import safe_zones

        menu = V1Menu("", self)
        menu.set_flat()  # (0.8 flat, Petal set 4) one-edge panels with tinted title bars, sub-menus too
        menu.setToolTipsVisible(True)
        self.showing_menu(menu)
        menu.addSeparator()
        full = menu.addMenu(line_icon("monitor"), tt("Full Screen On"))
        full.menuAction().setProperty(NOTE, tr("Screen {n}", n=QGuiApplication.screens().index(self.screen()) + 1)
                                      if self.isFullScreen() and self.screen() in QGuiApplication.screens()
                                      else tt("In a Window"))
        self.screens_menu(full)
        top = menu.addAction(line_icon("pin"), tt("Always On Top"))
        top.setCheckable(True)
        top.setChecked(self.on_top)
        top.triggered.connect(self.set_on_top)
        size = menu.addMenu(line_icon("pack:place-fit"), tt("Size"))
        size.menuAction().setProperty(NOTE, tt("Fit") if self.fit == FIT else tt("Original"))
        self.size_menu(size)
        if self.vertical():  # the apps' buttons only sit over vertical video
            zones = menu.addMenu(line_icon("safe-zone"), tt("Safe Zones"))
            zones.menuAction().setProperty(NOTE, tt(self.zones))
            zones.menuAction().setToolTip(tr("Where TikTok, Shorts and Reels draw over your stream (only you see these)"))
            for choice in safe_zones.CHOICES:
                act = zones.addAction(tt(choice))
                act.setCheckable(True)
                act.setChecked(choice == self.zones)
                act.triggered.connect(lambda _=False, c=choice: self.set_zones(c))
        hide = menu.addAction(line_icon("eye-off"), tt("Hide Mouse Pointer"))
        hide.setCheckable(True)
        hide.setChecked(self.pointer_hidden)
        hide.triggered.connect(self.set_pointer_hidden)
        menu.addSeparator()
        close = menu.addAction(icons.icon("close", theme.MUTED, 17), tt("Close"))
        close.setProperty(NOTE, "Esc")
        close.triggered.connect(self.close)
        self.menu_open = True
        menu.exec(self.mapToGlobal(pos))
        menu.deleteLater()
        self.menu_open = False

    def closeEvent(self, event) -> None:  # noqa: N802
        self.on_closed(self)
        super().closeEvent(event)
