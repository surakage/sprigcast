"""The window's notes (Version 1): the bottom status bar is gone, and what it said shows in a small card that floats
at the bottom middle of the window while there is something to say, then gets out of the way.

Everything that called statusBar().showMessage() still does: the status bar stays as Qt's own message holder (hidden,
so it takes no height), and the card follows its messageChanged. Lasting notes (the old-engine warning) sit in the
same card for as long as they are shown. One QLabel and a frame, no shadow, blur or animation: light on the PC.
"""

from __future__ import annotations

from PySide6.QtCore import QEvent, QObject, Qt
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QMainWindow, QVBoxLayout, QWidget

from sprigcast.app import theme

MARGIN = 16  # from the window's bottom edge
MAX_WIDTH = 640  # long notes wrap rather than cross the whole window


class Notes(QFrame):
    def __init__(self, window: QMainWindow):
        super().__init__(window)
        self.window_ = window
        self.setObjectName("windowNotes")
        self.setStyleSheet(f"#windowNotes {{ background: {theme.PANEL}; border: 1px solid {theme.EDGE_STRONG};"
                           f" border-radius: 16px; }}"
                           f"#windowNotes QLabel {{ color: {theme.TEXT}; background: transparent; }}")
        column = QVBoxLayout(self)
        column.setContentsMargins(16, 9, 16, 9)
        column.setSpacing(4)
        self.message = QLabel()
        self.message.setWordWrap(True)
        self.message.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.message.setTextInteractionFlags(Qt.TextInteractionFlag.NoTextInteraction)
        column.addWidget(self.message)
        self.lasting = QHBoxLayout()
        self.lasting.setSpacing(12)
        column.addLayout(self.lasting)
        self._kept: list[QWidget] = []
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip("")
        bar = window.statusBar()
        bar.messageChanged.connect(self._said)
        bar.hide()  # Qt still holds the message and its timeout; it just takes no room
        bar.setMaximumHeight(0)
        window.installEventFilter(self)
        self.hide()

    def add_lasting(self, widget: QWidget) -> None:
        """A note that stays while it's shown (the old-engine warning): it shows and hides itself."""
        self._kept.append(widget)
        self.lasting.addWidget(widget)
        widget.installEventFilter(self)
        self._refresh()

    def text(self) -> str:
        return self.message.text()

    def _said(self, text: str) -> None:
        self.message.setText(text)
        self._refresh()

    def _refresh(self) -> None:
        said = bool(self.message.text())
        self.message.setVisible(said)
        showing = said or any(not w.isHidden() for w in self._kept)
        if showing:
            self._place()
            self.show()
            self.raise_()
        else:
            self.hide()

    def _place(self) -> None:
        window = self.window_
        width = min(MAX_WIDTH, max(200, window.width() - 2 * MARGIN))
        self.setFixedWidth(width)
        self.adjustSize()
        self.move((window.width() - self.width()) // 2, window.height() - self.height() - MARGIN)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802 (Qt naming)
        if event.button() == Qt.MouseButton.LeftButton:  # read it: a click puts it away
            self.window_.statusBar().clearMessage()

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:  # noqa: N802 (Qt naming)
        kind = event.type()
        if watched is self.window_ and kind == QEvent.Type.Resize and self.isVisible():
            self._place()
        elif watched in self._kept and kind in (QEvent.Type.Show, QEvent.Type.Hide, QEvent.Type.HideToParent,
                                                QEvent.Type.ShowToParent):
            self._refresh()
        return False


def notes_of(window) -> Notes | None:
    return getattr(window, "notes", None)
