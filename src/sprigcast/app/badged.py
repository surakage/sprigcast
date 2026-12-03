"""A section card with a small badge at the right of its title: "Expert" on Video's Sent out at, the server's
state on Connections' Remote control."""

from __future__ import annotations

from PySide6.QtWidgets import QGroupBox, QLabel, QWidget

from sprigcast.app import theme
from sprigcast.core.lang import tr


class BadgedGroup(QGroupBox):
    def __init__(self, title: str, badge: str, colour: str | None = None, parent: QWidget | None = None):
        super().__init__(tr(title), parent)
        self.badge = QLabel(self)
        self.badge.setStyleSheet(f"background: {theme.SELECT_BG}; color: {colour or theme.INFO}; border-radius: 8px;"
                                 f" padding: 2px 9px; font-size: 11px; font-weight: 600;")
        self.corner: QWidget | None = None
        self.set_badge(badge)

    def set_corner(self, widget: QWidget) -> None:
        """A control at the far right of the title (Remote Control's on/off switch, Paired Devices' +); the badge
        sits just left of it."""
        widget.setParent(self)
        self.corner = widget
        widget.show()
        self._place()

    def set_badge(self, text: str) -> None:
        self.badge.setText(tr(text))
        self.badge.setVisible(bool(text))
        self.badge.adjustSize()
        self._place()

    def _place(self) -> None:
        right = self.width() - 16
        corner = getattr(self, "corner", None)
        if corner is not None:
            corner.move(right - corner.width(), 15 + max(0, (self.badge.height() - corner.height()) // 2))
            right -= corner.width() + 10
            self.badge.move(right - self.badge.width(), 15 + max(0, (corner.height() - self.badge.height()) // 2))
            return
        self.badge.move(right - self.badge.width(), 12)

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._place()
