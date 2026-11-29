"""WrapRow: a row that stacks its parts when there isn't room for them side by side."""

from __future__ import annotations

from PySide6.QtCore import QEvent, QSize
from PySide6.QtWidgets import QBoxLayout, QLayout, QWidget


class WrapRow(QWidget):
    """A row of buttons and notes that stacks them, one under another, when there isn't room for them side by
    side. "Connect Account (recommended)" and "Not connected" side by side made the Stream page wider than its
    window with Linux's larger fonts (Ubuntu Sans 11, 2026-11-29); so did the chat's two buttons in Spanish."""

    def __init__(self, spacing: int = 12):
        super().__init__()
        self.box = QBoxLayout(QBoxLayout.Direction.LeftToRight, self)
        self.box.setContentsMargins(0, 0, 0, 0)
        self.box.setSpacing(spacing)
        self.box.setSizeConstraint(QLayout.SizeConstraint.SetNoConstraint)  # minimumSizeHint below decides

    def _shown(self) -> list[QWidget]:
        items = (self.box.itemAt(i).widget() for i in range(self.box.count()))
        return [w for w in items if w is not None and not w.isHidden()]

    def _across(self) -> int:
        shown = self._shown()
        return sum(w.sizeHint().width() for w in shown) + self.box.spacing() * max(0, len(shown) - 1)

    def minimumSizeHint(self) -> QSize:  # noqa: N802
        """As narrow as its widest part: the rest go under it."""
        hint = super().minimumSizeHint()
        widest = max((w.minimumSizeHint().width() for w in self._shown()), default=0)
        return QSize(widest, hint.height())

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._refit()

    def event(self, event) -> bool:
        if event.type() == QEvent.Type.LayoutRequest:  # a part shown, hidden or given new words
            self._refit()
        return super().event(event)

    def _refit(self) -> None:
        wanted = (QBoxLayout.Direction.LeftToRight if self.width() >= self._across()
                  else QBoxLayout.Direction.TopToBottom)
        if self.box.direction() != wanted:
            self.box.setDirection(wanted)
            self.updateGeometry()
