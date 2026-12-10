"""Accessibility (upgrades list A4): SprigCast's own painted rows and boxes work from the keyboard and tell a screen
reader what they are, like Qt's own buttons do.

    a11y.clickable(row, tr("Tune Mic"), row.click)   # Tab reaches it, Enter or Space clicks it, a green ring shows
    a11y.name_field(search)                          # "Search" for a screen reader, and its little buttons named

Light: one small event filter per widget (key presses, focus in/out, resize only) and a ring that exists only
while the widget has the keyboard. Tab only (TabFocus): a mouse click never leaves a ring or steals the focus.
"""
from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import QEvent, QObject, Qt
from PySide6.QtWidgets import QFrame, QLineEdit, QToolButton, QWidget

from sprigcast.app import theme
from sprigcast.core.lang import tr

ACTIVATE_KEYS = (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space)
RING = 2  # px: the keyboard ring's edge


class _Keys(QObject):
    """Enter/Space click the widget; the ring follows the keyboard focus (see clickable)."""

    def __init__(self, widget: QWidget, activate: Callable[[], None] | None):
        super().__init__(widget)
        self.widget = widget
        self.activate = activate
        self.ring: QFrame | None = None

    def eventFilter(self, watched, event) -> bool:  # noqa: N802 (Qt naming)
        kind = event.type()
        if kind == QEvent.Type.KeyPress and event.key() in ACTIVATE_KEYS and not event.isAutoRepeat():
            if self.activate is not None:
                self.activate()
                return True
        elif kind == QEvent.Type.FocusIn:
            if not self.widget.accessibleName():
                self.widget.setAccessibleName(self.widget.toolTip())  # its hover words, until a caller names it
            if event.reason() in (Qt.FocusReason.TabFocusReason, Qt.FocusReason.BacktabFocusReason,
                                  Qt.FocusReason.ShortcutFocusReason):
                self._show_ring()
        elif kind == QEvent.Type.FocusOut:
            self._hide_ring()
        elif kind == QEvent.Type.Resize and self.ring is not None:
            self.ring.setGeometry(self.widget.rect())
        return False

    def _show_ring(self) -> None:
        if self.ring is None:
            self.ring = QFrame(self.widget)
            self.ring.setObjectName("a11yRing")
            self.ring.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
            self.ring.setStyleSheet(f"#a11yRing {{ background: transparent; border: {RING}px solid {theme.ACCENT};"
                                    " border-radius: 10px; }")
        self.ring.setGeometry(self.widget.rect())
        self.ring.raise_()
        self.ring.show()

    def _hide_ring(self) -> None:
        if self.ring is not None:
            self.ring.deleteLater()  # gone while unused: nothing kept for every row of every card
            self.ring = None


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
