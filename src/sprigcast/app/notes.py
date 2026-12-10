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
TITLE_LINE = 26  # the canvas title line along the top of the canvas card (preview.canvas_rect's 24 px and a gap)


class Notes(QFrame):
    def __init__(self, window: QMainWindow):
        super().__init__(window)
        self.window_ = window
        self.setObjectName("windowNotes")
        # (V1, user 2026-12-03) a raised pill like the app's buttons, the words bright and bold: it was a flat card
        # in the window's own colour with grey words, and always 640 px wide, however short the note
        # (user 2026-12-09) the one look every note and pop-up wears (app/notice.py): the card and the kind's disc
        from sprigcast.app import notice

        self.setStyleSheet(notice.card_style("windowNotes") +
                           f"#windowNotes QLabel {{ color: {theme.TEXT_BRIGHT}; background: transparent;"
                           " font-size: 14px; font-weight: 700; }")
        column = QVBoxLayout(self)
        column.setContentsMargins(14, 10, 20, 10)
        column.setSpacing(4)
        said = QHBoxLayout()
        said.setSpacing(10)
        self.mark = notice.disc("info", 24)
        said.addWidget(self.mark, 0, Qt.AlignmentFlag.AlignTop)
        self.message = QLabel()
        self.message.setWordWrap(True)
        self.message.setAlignment(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft)
        self.message.setTextInteractionFlags(Qt.TextInteractionFlag.NoTextInteraction)
        said.addWidget(self.message, 1)
        column.addLayout(said)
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
        self.mark.setVisible(said)
        showing = said or any(not w.isHidden() for w in self._kept)
        if showing:
            self._place()
            self.show()
            self.raise_()
        else:
            self.hide()

    def _place(self) -> None:
        window = self.window_
        room = min(MAX_WIDTH, max(160, window.width() - 2 * MARGIN))
        self.message.ensurePolished()  # measured in its 14 px bold, not the plain font it has before it's styled
        want = max([self.message.fontMetrics().horizontalAdvance(line) + 4 for line in self.message.text().splitlines()]
                   or [0])
        want = max([want, *(w.sizeHint().width() for w in self._kept if not w.isHidden())])
        margins = self.layout().contentsMargins()
        if self.message.text():
            want += self.mark.width() + 10  # the kind's disc and its gap
        width = max(160, min(room, want + margins.left() + margins.right() + 2))
        self.setFixedWidth(width)  # as wide as its words
        # As tall as its lines at that width: adjustSize() asked the wrapping label for its height at its narrowest
        # (112 px), so a one-line note stood 174 px tall over the preview and its buttons (Lichen, Ubuntu 1280x800)
        self.layout().activate()
        self.setFixedHeight(max(self.minimumSizeHint().height(), self.layout().totalHeightForWidth(width)))
        # At the top of the canvas card when the window names one: never over Sound's faders under the card
        # (Build: "Offline. Last stream 0:00:09" covered the Music fader; PC, V1 build 3), and never over the
        # buttons along the card's foot (Live's Both strip; Lichen, Ubuntu V1 build 11). Else the window's foot.
        anchor = getattr(window, "notes_anchor", lambda: None)()
        if anchor is not None and anchor.isVisible() and anchor.width() >= self.width() + 2 * MARGIN:
            from PySide6.QtCore import QPoint

            top = anchor.mapTo(window, QPoint(anchor.width() // 2, 0))
            # under the canvas's own title line ("Horizontal 1920×1080"), never over it (Lichen, 0.6 test build 5)
            self.move(top.x() - self.width() // 2, top.y() + MARGIN + TITLE_LINE)
            return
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


