"""Room to press round a small button (Petal 01-02: 32 px to hit, the drawing as it was).

A clear widget lies behind the button, a little bigger than it: a press there is a press on the button. It's under
everything else on the same row, so a button or box beside it keeps its own presses."""

from __future__ import annotations

from PySide6.QtCore import QEvent, QObject, QRect, Qt
from PySide6.QtWidgets import QAbstractButton, QWidget

LEAST = 32


class _Room(QWidget):
    def __init__(self, button: QAbstractButton):
        super().__init__(button.parentWidget())
        self.button = button
        self.setObjectName("pressRoom")
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground)
        self.setCursor(button.cursor())

    def paintEvent(self, _event) -> None:  # noqa: N802 - nothing of its own, whatever the page's style sheet says
        return

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton and self.button.isEnabled():
            self.button.setDown(True)
            event.accept()
        else:
            event.ignore()

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if event.button() != Qt.MouseButton.LeftButton or not self.button.isDown():
            event.ignore()
            return
        event.accept()
        self.button.setDown(False)
        if self.rect().contains(event.position().toPoint()):
            self.button.click()


class _Keeper(QObject):
    """Keeps the room behind its button: same parent, same middle, shown and hidden with it."""

    MOVES = (QEvent.Type.Move, QEvent.Type.Resize, QEvent.Type.ParentChange, QEvent.Type.ShowToParent,
             QEvent.Type.HideToParent)

    def __init__(self, button: QAbstractButton):
        super().__init__(button)
        self.room: _Room | None = None
        button.installEventFilter(self)
        self._place(button)

    def _place(self, button: QAbstractButton) -> None:
        home = button.parentWidget()
        if home is None:
            return
        if self.room is None:
            self.room = _Room(button)
            self.room.destroyed.connect(self._gone)
        elif self.room.parentWidget() is not home:
            self.room.setParent(home)
        at = button.geometry()
        grow_w, grow_h = max(0, LEAST - at.width() + 1) // 2, max(0, LEAST - at.height() + 1) // 2
        self.room.setGeometry(at.adjusted(-grow_w, -grow_h, grow_w, grow_h).intersected(
            QRect(0, 0, max(home.width(), at.right() + 1), max(home.height(), at.bottom() + 1))))
        self.room.lower()
        self.room.setVisible(not button.isHidden())

    def _gone(self, *_) -> None:
        self.room = None

    def eventFilter(self, button, event) -> bool:  # noqa: N802
        if event.type() in self.MOVES:
            self._place(button)
        return False


def give_room(button: QAbstractButton) -> QAbstractButton:
    button.press_room = _Keeper(button)
    return button
