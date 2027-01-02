"""Pop-ups that let go once they're closed.

A dialog run with .exec() stays a child of the window it was opened from. Most were freed once nothing in Python
held them any more, but any that something still held (a timer still queued, a closure kept by a page, a hook)
stayed for the rest of the session: on 2026-11-17 every Settings visit kept ~1,500 widgets and every Filters visit
another dialog. OBS deletes its properties and settings windows on close; modal() does the same for ours.
"""

from __future__ import annotations

import logging

log = logging.getLogger(__name__)


def modal(dialog, keep: bool = False) -> int:
    """dialog.exec(), then delete it once control returns to the window's event loop. Reading its answers right
    after (dialog.values(), dialog.account) is fine: it's only deleted later. keep: a card built ahead to be shown
    again (message.prepare) stays, hidden."""
    from sprigcast.app.theme import ui_burst

    ui_burst()  # showing it lays out and polishes every widget: Python's lock comes back quickly meanwhile
    from sprigcast.app import privacy

    if privacy.hidden():  # Settings → General → Privacy: kept out of screen captures like the main window
        privacy.apply_to(dialog, True)
    global _depth
    watch = _CloseWatch.start(dialog) if _depth == 0 else None  # one watch covers pop-ups opened from pop-ups
    _depth += 1
    _time_showing(dialog)
    _keep_on_screen(dialog)
    _check_names_soon(dialog)
    try:
        return dialog.exec()
    finally:
        _depth -= 1
        if watch is not None:
            watch.stop()
        delete = None if keep else getattr(dialog, "deleteLater", None)  # stand-ins in tests may not have it
        if delete is not None:
            delete()
        if _depth == 0:
            if delete is not None:
                _count_closed_soon()
            if _closing is not None:
                _close_when_free()


STILL_HELD = 3  # this many closed windows of one kind: something keeps them, and each opening adds one
_told_held: dict[str, int] = {}


def _count_closed_soon() -> None:
    from PySide6.QtCore import QCoreApplication, QTimer

    app = QCoreApplication.instance()
    if app is not None:
        QTimer.singleShot(3000, app, count_closed)


def count_closed() -> None:
    """Says in the log which closed pop-ups are still held (each keeps its memory, up to 6 MB for a big one)."""
    from PySide6.QtWidgets import QApplication, QDialog

    held: dict[str, int] = {}
    for window in QApplication.topLevelWidgets():
        if isinstance(window, QDialog) and not window.isVisible():
            held[type(window).__name__] = held.get(type(window).__name__, 0) + 1
    for name, count in held.items():
        if count >= max(STILL_HELD, 2 * _told_held.get(name, 0)):  # (again only when it has doubled)
            _told_held[name] = count
            log.info("pop-ups: %d closed %s still held in memory", count, name)


def over_popup(window) -> None:
    """A window that isn't modal, opened from inside a modal pop-up (a plugin's settings, Plugins, Settings): Qt
    blocks every window outside that pop-up, so it showed but took no clicks until the pop-up closed (user
    2026-12-28, build 7: the Filter Gallery "impossible to access ... until i close the plugin page"). It belongs to
    the pop-up while that is open, so it takes clicks, and goes back to being a window of its own, where it was,
    once the pop-up closes (the pop-up is deleted then and would take it along)."""
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QApplication

    over = QApplication.activeModalWidget()
    if over is None or over is window or window.isAncestorOf(over):
        return
    flags = window.windowFlags() | Qt.WindowType.Window
    window.setParent(over, flags)
    finished = getattr(over, "finished", None)
    if finished is None:
        return

    def free(*_args) -> None:
        import shiboken6

        if not shiboken6.isValid(window) or window.parentWidget() is not over:
            return
        at, shown = window.geometry(), window.isVisible()
        window.setParent(None, flags)
        window.setGeometry(at)
        if shown:
            window.show()

    finished.connect(free)


_ALONGSIDE: dict[str, object] = {}  # name -> the one open window of that name (alongside)


def alongside(name: str, make):
    """A window that stays open beside the main window and the others (user 2026-12-27: "Voice and filter should
    be able to work together ... they should go hand in hand"): not modal, deleted once closed, and opened once:
    asked again while it shows, it comes to the front. make() builds it."""
    from PySide6.QtCore import Qt

    from sprigcast.app import privacy
    from sprigcast.app.theme import ui_burst

    was = _ALONGSIDE.get(name)
    try:
        if was is not None and was.isVisible():
            was.raise_()
            was.activateWindow()
            return was
    except RuntimeError:  # (closed: Qt already deleted it)
        pass
    ui_burst()
    dialog = make()
    if privacy.hidden():
        privacy.apply_to(dialog, True)
    dialog.setWindowModality(Qt.WindowModality.NonModal)
    dialog.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
    _keep_on_screen(dialog)
    _ALONGSIDE[name] = dialog
    over_popup(dialog)
    dialog.show()
    return dialog


SLOW_SHOW_MS = 0.0  # every pop-up: once each was fast, Dew had no time to compare builds by (build 15)


_NAMES_CHECKED: set = set()


def _check_names_soon(dialog) -> None:
    """(Petal, build 16 + log rule, user 12-31) once a pop-up shows, once for each kind: a button with no words and
    no name, or a box with no name, is read as nothing by a screen reader. The log says which."""
    try:
        from PySide6.QtCore import QTimer

        QTimer.singleShot(0, dialog, lambda: _check_names(dialog))
    except Exception:  # noqa: BLE001 (stand-ins in tests)
        pass


def _check_names(dialog) -> None:
    from PySide6.QtWidgets import QAbstractButton, QAbstractSpinBox, QComboBox, QLineEdit, QPlainTextEdit

    try:
        key = (type(dialog).__name__, str(dialog.windowTitle()))
    except Exception:  # noqa: BLE001
        return
    if key in _NAMES_CHECKED:
        return
    _NAMES_CHECKED.add(key)
    unnamed = []
    boxes = (QAbstractSpinBox, QComboBox, QLineEdit, QPlainTextEdit)
    for widget in (w for kind in (QAbstractButton, *boxes) for w in dialog.findChildren(kind)):
        if not widget.isVisibleTo(dialog) or widget.accessibleName():
            continue
        if isinstance(widget, QLineEdit) and isinstance(widget.parentWidget(), boxes):
            continue  # (a number box's or drop-down's own line: the box is what's read)
        if isinstance(widget, QAbstractButton) and (widget.text().strip() or widget.toolTip().strip()):
            continue
        unnamed.append(widget.objectName() or type(widget).__name__)
    if unnamed:
        log.info("pop-up %s (%s): %d controls have no name for screen readers: %s", key[0], key[1], len(unnamed),
                 ", ".join(unnamed[:4]))


def _time_showing(dialog) -> None:
    """Log a pop-up that took long to come up: from exec() to its first turn of events. That part is Qt's own
    (making the window, styling and laying it out, telling screen readers), with no Python of ours to point at:
    Settings spent ~300 ms there each open on the PC (2026-11-20), "it was at modal.py:30" all the log said."""
    import time

    try:
        from PySide6.QtCore import QTimer
    except ImportError:
        return
    started = time.perf_counter()

    def shown() -> None:
        took = 1000 * (time.perf_counter() - started)
        if took >= SLOW_SHOW_MS:
            try:
                from PySide6.QtGui import QAccessible

                reader = "on" if QAccessible.isActive() else "off"
            except Exception:  # noqa: BLE001
                reader = "?"
            try:  # (Dew, build 16: every plugin's pop-up is a SettingsDialog: its title says which one it was)
                title = str(dialog.windowTitle() or getattr(dialog, "objectName", lambda: "")() or "")[:40]
            except Exception:  # noqa: BLE001
                title = ""
            log.info("pop-up %s%s took %.0f ms to come up (screen reader support %s)", type(dialog).__name__,
                     f" ({title})" if title else "", took, reader)

    QTimer.singleShot(0, shown)


def _keep_on_screen(dialog) -> None:
    """Once it's up, no bigger than its screen's free part and wholly on it (card.keep_on_screen): Settings is
    1060 px wide, more than some small screens have."""
    try:
        from PySide6.QtCore import QTimer
        from PySide6.QtWidgets import QWidget
    except ImportError:
        return
    if not isinstance(dialog, QWidget):
        return  # a stand-in (tests)
    from sprigcast.app.card import keep_on_screen

    QTimer.singleShot(0, dialog, lambda: keep_on_screen(dialog))


_depth = 0  # pop-ups open through modal() right now (one opened from another counts twice)
_closing = None  # the main window, once its × was clicked while a pop-up was up
_going = None  # the same window between its last pop-up closing and its own close being asked


WM_CLOSE = 0x0010
WM_SYSCOMMAND, SC_CLOSE = 0x0112, 0xF060
WM_ENABLE = 0x000A
_WATCHED = frozenset((WM_CLOSE, WM_SYSCOMMAND, WM_ENABLE))
import ctypes as _ctypes  # noqa: E402

_MSG_AT = _ctypes.sizeof(_ctypes.c_void_p)  # MSG: hwnd (a pointer), then the message number


def _main_window():
    from PySide6.QtWidgets import QApplication

    # Asked of the class, never the window: Settings makes its pages when an attribute it doesn't have yet is
    # asked for, so hasattr(window, ...) built every page at once each time Settings opened (1.1 to 1.2 s with
    # the scene held, PC 2026-11-19).
    return next((w for w in QApplication.topLevelWidgets() if hasattr(type(w), "request_close")), None)


def is_open() -> bool:
    """True while a pop-up shown through modal() is up."""
    return _depth > 0


def closing() -> bool:
    """True while the main window waits for its pop-ups to close so it can close: nothing new should open."""
    return _closing is not None or _going is not None


def close_main_after(dialog, window) -> None:
    """The main window's × was clicked while `dialog` was open: cancel every pop-up, inner first, then close the
    window the usual way once the last one has really returned (PC, 2026-11-20: Windows drops that click while
    a pop-up is up, so closing waited until it was closed by hand: 92 s; with Filters open the first try was
    lost because the window was asked to close from inside the pop-up's own loop)."""
    global _closing
    from PySide6.QtCore import QTimer

    log.info("main window closed while a pop-up was open: closing the pop-up first")
    _closing = window
    _cancel_all(dialog)
    if _depth == 0:  # not opened through modal() (tests, or a stand-in): nothing will say when it's done
        QTimer.singleShot(0, _close_when_free)


def _cancel(widget) -> None:
    reject = getattr(widget, "reject", None) or getattr(widget, "close", None)
    if reject is not None:
        try:
            reject()
        except Exception:  # noqa: BLE001 (a pop-up that won't cancel still mustn't stop the window closing)
            log.exception("couldn't cancel a pop-up while closing")


def _cancel_all(dialog, left: int = 10) -> None:
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QApplication

    still = QApplication.activeModalWidget()
    if still is not None and still is not _closing and left > 0:
        _cancel(still)  # the innermost first: a message box over Filters, then Filters
        QTimer.singleShot(0, lambda: _cancel_all(dialog, left - 1))
    elif dialog is not None and dialog.isVisible():
        _cancel(dialog)


def _close_when_free(left: int = 50) -> None:
    """Close the window from the top level: once no pop-up is up, a turn of the window's own loop later."""
    global _closing, _going
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QApplication

    window = _closing
    if window is None:
        return
    still = QApplication.activeModalWidget()
    if (still is not None and still is not window or _depth > 0) and left > 0:
        if still is not None and still is not window:
            _cancel(still)
        QTimer.singleShot(20, lambda: _close_when_free(left - 1))
        return
    _closing = None
    from shiboken6 import isValid

    if isValid(window):
        # Still "closing" until the window has really been asked: Get started returned here, the first-run steps
        # went on in the same turn, saw nothing closing and opened Optimize and the Starter kit into a window
        # on its way out, and the close ran into its 20 s limit (sim PC, build 22).
        _going = window
        QTimer.singleShot(0, lambda: _close_now(window))


def _close_now(window) -> None:
    global _going
    from shiboken6 import isValid

    try:
        if isValid(window):
            window.request_close()
    finally:
        _going = None  # asked: it closed, went to the tray, or stayed because the streamer said no


class _CloseWatch:
    """While a pop-up is open on Windows, watches for the main window's close message. Installed only for that
    time: a Python filter on every native message all the time would cost the UI thread.

    It also keeps the main window's frame free. Qt turns a window under a pop-up off as Windows sees it, so its
    title bar didn't drag, snap, maximize or minimize until the pop-up was closed: on a first start, Optimize held
    the window where it opened (user's recording, 2026-11-29). Windows turns it back on at once. Qt still keeps
    clicks and keys inside the window from it while the pop-up is up, and the pop-up stays above it."""

    def __init__(self, dialog, window):
        from PySide6.QtCore import QAbstractNativeEventFilter

        watch = self

        class Filter(QAbstractNativeEventFilter):
            def nativeEventFilter(self, event_type, message):  # noqa: N802 (Qt naming)
                watch.saw(event_type, message)
                return False, 0

        self.dialog, self.window, self.hwnd, self.fired = dialog, window, int(window.winId()), False
        self.stopped = self.freed = False
        self.filter = Filter()

    @classmethod
    def start(cls, dialog) -> _CloseWatch | None:
        import sys

        if sys.platform != "win32":
            return None
        try:
            from PySide6.QtCore import QCoreApplication

            window = _main_window()
            if window is None or window is dialog or not window.isVisible():
                return None
            watch = cls(dialog, window)
            QCoreApplication.instance().installNativeEventFilter(watch.filter)
            watch.free_frame_soon()  # once the pop-up is up and Qt has turned the window off
            return watch
        except Exception:  # noqa: BLE001 (a pop-up always opens, watched or not)
            return None

    def saw(self, event_type, message) -> None:
        try:
            if self.fired or bytes(event_type) != b"windows_generic_MSG":
                return
            # (Dew, build 6 log 2026-12-28) this runs in Python for every Windows message while a pop-up is up, and
            # a busy page showed it held the window: read the message number alone, the whole MSG only for ours
            addr = int(message)
            if _ctypes.c_uint.from_address(addr + _MSG_AT).value not in _WATCHED:
                return
            from ctypes import wintypes

            msg = wintypes.MSG.from_address(addr)
            if msg.message == WM_ENABLE and not msg.wParam and int(msg.hWnd or 0) == self.hwnd:
                self.free_frame_soon()  # Qt turned the window off under the pop-up: its frame is turned back on
                return
            closing = msg.message == WM_CLOSE or (msg.message == WM_SYSCOMMAND and (int(msg.wParam) & 0xFFF0) == SC_CLOSE)
            if closing and int(msg.hWnd or 0) == self.hwnd:
                from PySide6.QtCore import QTimer

                self.fired = True
                QTimer.singleShot(0, lambda: close_main_after(self.dialog, self.window))
        except Exception:  # noqa: BLE001
            pass

    def free_frame_soon(self) -> None:
        """Turn the main window back on for Windows (EnableWindow) a turn of events later, outside Qt's own
        handling of the message that turned it off."""
        from PySide6.QtCore import QTimer

        QTimer.singleShot(0, self.free_frame)

    def free_frame(self) -> None:
        if self.stopped:
            return  # the pop-up has closed: Qt turns the window on itself
        try:
            import ctypes

            user32 = ctypes.windll.user32
            if not user32.IsWindowEnabled(self.hwnd):
                user32.EnableWindow(self.hwnd, True)
                if not self.freed:
                    self.freed = True
                    log.info("pop-up up: the main window can still be moved, snapped, maximized and minimized")
        except Exception:  # noqa: BLE001 (a pop-up works the same without it)
            pass

    def stop(self) -> None:
        self.stopped = True
        try:
            from PySide6.QtCore import QCoreApplication

            QCoreApplication.instance().removeNativeEventFilter(self.filter)
        except Exception:  # noqa: BLE001
            pass
