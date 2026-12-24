"""Accessibility (upgrades list A4): SprigCast's own painted rows and boxes work from the keyboard and tell a screen
reader what they are, like Qt's own buttons do.

    a11y.clickable(row, tr("Tune Mic"), row.click)   # Tab reaches it, Enter or Space clicks it, a green ring shows
    a11y.name_field(search)                          # "Search" for a screen reader, and its little buttons named

Light: one small event filter per painted row (key presses only) and one app-wide ring (FocusRing) that follows
the keyboard. Tab only (TabFocus): a mouse click never steals the focus or leaves a ring.
"""
from __future__ import annotations

import os
from collections.abc import Callable

from PySide6.QtCore import QEvent, QObject, Qt
from PySide6.QtWidgets import (QAbstractButton, QAbstractSpinBox, QApplication, QFrame, QLineEdit, QPlainTextEdit,
                               QTextEdit, QToolButton, QWidget)

from sprigcast.app import theme
from sprigcast.core.lang import tr

ACTIVATE_KEYS = (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space)
RING = 2  # px: the keyboard ring's edge


class _Keys(QObject):
    """Enter/Space click the widget (see clickable); FocusRing shows where the keyboard is."""

    def __init__(self, widget: QWidget, activate: Callable[[], None] | None):
        super().__init__(widget)
        self.widget = widget
        self.activate = activate

    def eventFilter(self, watched, event) -> bool:  # noqa: N802 (Qt naming)
        kind = event.type()
        if kind == QEvent.Type.KeyPress and event.key() in ACTIVATE_KEYS and not event.isAutoRepeat():
            if self.activate is not None:
                self.activate()
                return True
        elif kind == QEvent.Type.FocusIn and not self.widget.accessibleName():
            self.widget.setAccessibleName(self.widget.toolTip())  # its hover words, until a caller names it
        return False


class FocusRing(QObject):
    """One green outline around whatever the keyboard is on, anywhere in the app (Dew, build 9: a row reached with
    Tab looked just like a selected one). Shown only when the focus moved inside one window with no mouse button
    down, so a click, a menu closing or a window coming back never leaves a ring; text boxes are left out (their caret and green edge already show it).

    Light: it follows QApplication.focusChanged (a signal, only when the focus moves) and watches one widget's
    resizes at a time. The ring is a single transparent frame laid over the focused widget."""

    SKIP = (QLineEdit, QTextEdit, QPlainTextEdit, QAbstractSpinBox)

    # (Dew, build 10: a click on Live/Build left the ring on the right panel, then Fit, then Clip: Qt moved the
    # focus after the mouse button was up) the ring needs the last thing the person did to be a key, not the mouse
    KEYS = (QEvent.Type.KeyPress, QEvent.Type.ShortcutOverride)
    POINTER = (QEvent.Type.MouseButtonPress, QEvent.Type.MouseButtonRelease, QEvent.Type.MouseButtonDblClick,
               QEvent.Type.TouchBegin, QEvent.Type.TabletPress, QEvent.Type.Wheel)

    def __init__(self, app: QApplication):
        super().__init__(app)
        self.target: QWidget | None = None
        self.ring: QFrame | None = None
        self.keyed = False  # the last input was a key (Tab, arrows...), not a click
        self._windows: set[int] = set()  # the windows watched for input (ids)
        app.focusChanged.connect(self._moved)
        # Input reaches a window's own QWindow before any widget: watching those (not the whole app, which every
        # widget made in Settings would have run through Python too) sees each key and click once
        app.focusWindowChanged.connect(self._watch_window)
        self._watch_window(app.focusWindow())

    def _watch_window(self, window) -> None:
        if window is not None and id(window) not in self._windows:
            self._windows.add(id(window))
            window.installEventFilter(self)
            window.destroyed.connect(lambda _=None, i=id(window): self._windows.discard(i))

    def _moved(self, old, new) -> None:
        self._release()
        if (isinstance(new, QAbstractButton) and QApplication.mouseButtons() != Qt.MouseButton.NoButton
                and new.focusPolicy() & Qt.FocusPolicy.ClickFocus == Qt.FocusPolicy.ClickFocus):
            # (Dew, build 13: a click on a + left a green ring) a button's own :focus edge in its style shows
            # whenever it holds the focus, so a click must not give it the focus: Tab still reaches it (TabFocus),
            # and the click itself works without focus
            new.setFocusPolicy(Qt.FocusPolicy.TabFocus)
            new.clearFocus()
            return
        if (new is None or not self.keyed or QApplication.mouseButtons() != Qt.MouseButton.NoButton
                or isinstance(new, self.SKIP)):
            return
        if old is None or old.window() is not new.window():
            return  # a window coming back or a menu closing hands the focus back: not the keyboard moving
        if new.focusPolicy() == Qt.FocusPolicy.NoFocus or new.isWindow():
            return
        self.target = new
        new.installEventFilter(self)
        if self.ring is None or not self._alive(self.ring):
            self.ring = QFrame()
            self.ring.setObjectName("a11yRing")
            self.ring.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
            self.ring.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            self.ring.setStyleSheet(f"#a11yRing {{ background: transparent; border: {RING}px solid {ring_colour()};"
                                    " border-radius: 8px; }")
        self.ring.setParent(new)
        self._place()
        self.ring.show()

    def _place(self) -> None:
        if self.ring is not None and self.target is not None:
            self.ring.setGeometry(self.target.rect())
            self.ring.raise_()

    def _release(self) -> None:
        if self.target is not None and self._alive(self.target):
            self.target.removeEventFilter(self)
        self.target = None
        if self.ring is not None and self._alive(self.ring):
            self.ring.hide()
            self.ring.setParent(None)

    @staticmethod
    def _alive(widget) -> bool:
        try:
            widget.objectName()
            return True
        except RuntimeError:  # deleted with its window
            return False

    def eventFilter(self, watched, event) -> bool:  # noqa: N802 (Qt naming)
        kind = event.type()
        if kind in self.KEYS:
            self.keyed = True
        elif kind in self.POINTER:
            self.keyed = False
        if watched is self.target and event.type() in (QEvent.Type.Resize, QEvent.Type.Show):
            self._place()
        elif watched is self.target and event.type() == QEvent.Type.Hide:
            self._release()
        return False


_ring: FocusRing | None = None


def ring_colour() -> str:
    """The keyboard ring's colour: the accent, or in High contrast white (Dark) or black (Light) (Petal)."""
    if theme.colors_in_use == "contrast":
        return "#ffffff" if theme.mode_in_use != "light" else "#000000"
    return theme.ACCENT


def show_keyboard_focus(app: QApplication) -> FocusRing | None:
    """Once, at start: the app-wide keyboard ring (see FocusRing). Off with SPRIGCAST_NO_FOCUS_RING=1."""
    global _ring
    if _ring is None and os.environ.get("SPRIGCAST_NO_FOCUS_RING", "0") in ("", "0"):
        _ring = FocusRing(app)
    return _ring


def clickable(widget: QWidget, name: str = "", activate: Callable[[], None] | None = None) -> QWidget:
    """A painted row or box that a mouse clicks: Tab reaches it, Enter/Space run `activate`, a screen reader reads
    `name` (or, left empty, its tool tip). Returns the widget."""
    widget.setFocusPolicy(Qt.FocusPolicy.TabFocus)
    if name:
        widget.setAccessibleName(name)
    keys = _Keys(widget, activate)
    widget.installEventFilter(keys)
    widget._a11y_keys = keys  # (kept with the widget)
    return widget


def name_field(edit: QLineEdit, name: str = "") -> QLineEdit:
    """A text box a screen reader names by its hint (an empty box with a placeholder read as nothing), and its
    search and clear buttons named too. Returns the box."""
    if name or not edit.accessibleName():
        edit.setAccessibleName(name or edit.placeholderText())
    for button in edit.findChildren(QToolButton):
        if button.accessibleName():
            continue
        action = button.defaultAction()
        if action is not None and action.objectName() == "_q_qlineeditclearaction":
            button.setAccessibleName(tr("Clear"))
        else:
            button.setAccessibleName(tr("Search"))
    return edit
