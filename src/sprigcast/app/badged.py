"""A section card with a small badge at the right of its title: "Expert" on Video's Sent out at, the server's
state on Connections' Remote control."""

from __future__ import annotations

from PySide6.QtWidgets import QFrame, QGroupBox, QHBoxLayout, QLabel, QWidget

from sprigcast.app import theme
from sprigcast.core.lang import tr


TITLE_BAND = 26  # a flat section's title line (Settings' QGroupBox margin-top, less its hairline)


class StatusChip(QFrame):
    """(Soft Panels, Petal) the quiet status chip: a dot (or its Color-Blind mark) and the word, a 1 px edge, no fill."""

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("statusChip")
        self.setStyleSheet(f"QFrame#statusChip {{ background: transparent; border: 1px solid {theme.PANE_LINE};"
                           f" border-radius: 11px; }}"
                           f"QLabel {{ background: transparent; border: none; color: {theme.LABEL};"
                           f" font-size: 12px; font-weight: 700; }}")
        row = QHBoxLayout(self)
        row.setContentsMargins(9, 2, 10, 2)
        row.setSpacing(6)
        self.dot = QLabel()
        self.dot.setFixedSize(8, 8)
        self.word = QLabel()
        row.addWidget(self.dot)
        row.addWidget(self.word)
        self.setFixedHeight(22)
        self.on = False
        self._dot()

    def set_on(self, on: bool) -> None:
        self.on = on
        self._dot()

    def _dot(self) -> None:
        from sprigcast.app import status_mark

        status_mark.show(self.dot, "on" if self.on else "off", theme.ACCENT if self.on else theme.MUTED, 8)

    def setText(self, text: str) -> None:  # noqa: N802 (as the plain badge)
        self.word.setText(text)

    def text(self) -> str:
        return self.word.text()


class BadgedGroup(QGroupBox):
    def __init__(self, title: str, badge: str, colour: str | None = None, parent: QWidget | None = None,
                 chip: bool = False):
        super().__init__(tr(title), parent)
        if chip:
            self.badge = StatusChip(self)
        else:
            self.badge = QLabel(self)
            # (0.8 flat) a quiet status: words only, on the title's line above its hairline
            self.badge.setStyleSheet(f"background: transparent; color: {colour or theme.INFO}; border: none;"
                                     f" padding: 2px 0px; font-size: 12px; font-weight: 700;")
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
        right = self.width()
        band = TITLE_BAND  # (0.8 flat) the title's line above the section's hairline
        corner = getattr(self, "corner", None)
        if corner is not None:
            corner.move(right - corner.width(), max(0, (band - corner.height()) // 2))
            right -= corner.width() + 10
        self.badge.move(right - self.badge.width(), max(0, (band - self.badge.height()) // 2))

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._place()
