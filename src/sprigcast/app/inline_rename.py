"""Rename in place: a name box over a row's name, as in a file browser.

Enter or clicking away saves, Esc keeps the old name. Used by the library (blooms, sprigs, folders) and Leaves.
The pop-up that asks for a name stays for making new things, where a name and settings are picked together.
"""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import QRect, Qt, QTimer
from PySide6.QtWidgets import QAbstractItemView, QLineEdit

from sprigcast.app import theme

NAME_CAP = 200  # the same cap as the pop-up's name box


def _style() -> str:
    return (f"QLineEdit#inlineRename {{ background: {theme.FIELD}; color: {theme.TEXT_BRIGHT};"
            f" border: 1px solid {theme.ACCENT}; border-radius: 8px; padding: 0px 6px;"
            f" selection-background-color: {theme.SELECT_BG}; selection-color: {theme.SELECT_TEXT}; }}")


class InlineRename(QLineEdit):
    """The name box. on_done(new name) is called once, only for a name that is new and not blank."""

    def __init__(self, view: QAbstractItemView, rect: QRect, text: str, on_done: Callable[[str], None]):
        super().__init__(text, view.viewport())
        self.setObjectName("inlineRename")
        self.setStyleSheet(_style())
        self.setMaxLength(NAME_CAP)
        self.setAccessibleName("Name")
        self.original, self.on_done, self.view, self.done = text, on_done, view, False
        self.had_focus = False  # a menu that asked for the rename may still be handing the focus back
        self.setGeometry(rect)
        self.selectAll()
        self.show()
        self.setFocus(Qt.FocusReason.OtherFocusReason)
        QTimer.singleShot(0, self, self._take_focus)
        view.verticalScrollBar().valueChanged.connect(self._scrolled)

    def _take_focus(self) -> None:
        if not self.done and not self.hasFocus():
            self.setFocus(Qt.FocusReason.OtherFocusReason)
            self.selectAll()

    def focusInEvent(self, event) -> None:  # noqa: N802 (Qt naming)
        super().focusInEvent(event)
        self.had_focus = True

    def _scrolled(self, *_) -> None:
        self.finish(True)  # the row moved away from under the box: keep what was typed

    def keyPressEvent(self, event) -> None:  # noqa: N802 (Qt naming)
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.finish(True)
            return
        if event.key() == Qt.Key.Key_Escape:
            self.finish(False)
            return
        super().keyPressEvent(event)

    def focusOutEvent(self, event) -> None:  # noqa: N802 (Qt naming)
        super().focusOutEvent(event)
        if self.had_focus and event.reason() != Qt.FocusReason.PopupFocusReason:  # its own right-click menu
            self.finish(True)

    def finish(self, save: bool) -> None:
        if self.done:
            return
        self.done = True
        name = self.text().strip()
        try:
            self.view.verticalScrollBar().valueChanged.disconnect(self._scrolled)
        except (RuntimeError, TypeError):
            pass
        if self.view.isVisible():
            self.view.setFocus(Qt.FocusReason.OtherFocusReason)  # keys go back to the list (arrows, F2)
        self.hide()
        self.deleteLater()
        if save and name and name != self.original:
            QTimer.singleShot(0, lambda: self.on_done(name))  # after the box is gone: saving rebuilds the list


def start(view: QAbstractItemView, rect: QRect, text: str, on_done: Callable[[str], None]) -> InlineRename | None:
    """A name box over `rect` (in the view's viewport), or None when the row isn't on screen."""
    if not view.isVisible() or rect.isEmpty() or not view.viewport().rect().intersects(rect):
        return None
    for old in view.viewport().findChildren(InlineRename):
        old.finish(True)
    return InlineRename(view, rect, text, on_done)
