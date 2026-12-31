"""A chat command's box in a plugin's settings: a fixed "!" in front, the word after it (Petal 12-31).

Most plugins save the word alone ("quiz"), a few save it with its "!" ("!tts"). Both boxes look the same, "!!quiz" can't
be typed or pasted, and what's saved keeps the form it had.
"""

from __future__ import annotations

import logging

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QLabel, QLineEdit, QStyle, QStyleOptionFrame

log = logging.getLogger(__name__)
KEYS = ("command", "chat_command", "reel_command", "idea_command")


class CommandBox(QLineEdit):
    def __init__(self, value: str, default: str):
        super().__init__()
        self.kept = False  # True: it's saved with its "!"
        # One saved without the "!" its plugin looks for answers to the bare word: shown and kept as it is
        self.bare = default.startswith("!") and bool(value.strip()) and not value.strip().startswith("!")
        self.default_kept = default.startswith("!")
        if self.bare:
            log.info("a chat command is saved as %r, without its !: only that bare word answers", value)
        self.mark = QLabel("!", self)
        self.mark.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.mark.setStyleSheet("background: transparent; border: none; padding: 0px;")
        self.mark.setVisible(not self.bare)
        self.textChanged.connect(self._clean)
        self.setText(value)

    def setText(self, value: str) -> None:  # noqa: N802
        value = str(value)
        if self.bare:
            super().setText(value)
            return
        said = value.strip()
        self.kept = said.startswith("!") or (not said and self.default_kept)
        super().setText(said.lstrip("!") if self.kept else value)

    def text(self) -> str:
        word = super().text()
        return f"!{word}" if self.kept and word and not self.bare else word

    def _clean(self, _words: str) -> None:
        """A "!" typed or pasted is the one already there."""
        word = super().text()
        if self.bare or not word.lstrip().startswith("!"):
            return
        fresh = word.lstrip().lstrip("!")
        at = self.cursorPosition() - (len(word) - len(fresh))
        super().setText(fresh)
        self.setCursorPosition(max(0, at))

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._place()

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        self._place()

    def _place(self) -> None:
        if self.bare:
            return
        self.ensurePolished()
        self.mark.setFont(self.font())
        wide = self.fontMetrics().horizontalAdvance("!") + 1
        if self.textMargins().left() != wide:
            self.setTextMargins(wide, 0, 0, 0)
        option = QStyleOptionFrame()
        self.initStyleOption(option)
        room = self.style().subElementRect(QStyle.SubElement.SE_LineEditContents, option, self)
        self.mark.setGeometry(room.x() + 2, 0, wide, self.height())  # (Qt draws its words 2 px in)
