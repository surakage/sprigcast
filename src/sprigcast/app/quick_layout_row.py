"""Quick Layout buttons over Build's canvas (user 2026-12-16 "get live faster"; mockup 289/4): "Layouts" and one
pill per layout (core/quick_layouts.LAYOUTS), each laying out the camera and the game or screen in one click. On a
narrow canvas the pills fold into one "Layouts" pill that opens the same choices as a menu. Shown only while what
you're editing has a camera or a main picture to lay out."""

from __future__ import annotations

from PySide6.QtCore import QSize, Qt, QTimer, Signal
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QWidget

from sprigcast.app import icons, theme
from sprigcast.core.lang import tr, tt


class QuickLayoutRow(QWidget):
    picked = Signal(str)  # a layout's key

    def __init__(self, parent=None):
        from sprigcast.core import quick_layouts

        super().__init__(parent)
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(6)
        self.label = QLabel(tt("Layouts"))
        self.label.setStyleSheet(f"color: {theme.LABEL}; background: transparent; font-size: 13px;")
        row.addWidget(self.label)
        self.pills: list[QPushButton] = []
        for key, label, tip in quick_layouts.LAYOUTS:
            pill = self._pill(tt(label))
            pill.setToolTip(tr(tip))
            pill.clicked.connect(lambda _=False, k=key: self.picked.emit(k))
            row.addWidget(pill)
            self.pills.append(pill)
        # the folded form: one pill with a menu of the same layouts
        self.folded = self._pill(tt("Layouts"))
        self.folded.setIcon(icons.icon("chevron-down", theme.TEXT_BRIGHT))
        self.folded.setIconSize(QSize(12, 12))
        self.folded.setLayoutDirection(Qt.LayoutDirection.RightToLeft)  # the chevron after the word
        self.folded.setToolTip(tr("Lay out the camera and the game or screen in one click"))
        self.folded.clicked.connect(self._open_menu)
        self.folded.hide()
        row.addWidget(self.folded)
        self.short = False
        self.set_short(True)  # (user 12-26 "why is this here?") always the one small pill, on every screen

    @staticmethod
    def _pill(text: str) -> QPushButton:
        pill = QPushButton(text)
        pill.setStyleSheet(theme.SMALL_PILL_STYLE)
        pill.setCursor(Qt.CursorShape.PointingHandCursor)
        pill.setFixedHeight(32)
        pill.setAutoDefault(False)
        return pill

    def set_short(self, short: bool) -> None:
        """Always folded into one pill now (user 12-26): the row over the canvas stays quiet at every size."""
        short = True
        if short == self.short:
            return
        self.short = short
        self.label.setVisible(not short)
        for pill in self.pills:
            pill.setVisible(not short)
        self.folded.setVisible(short)
        self.updateGeometry()

    def _open_menu(self) -> None:
        from sprigcast.app.menu_look import V1Menu
        from sprigcast.core import quick_layouts

        menu = V1Menu("", self)
        menu.setToolTipsVisible(True)
        for key, label, tip in quick_layouts.LAYOUTS:
            act = menu.addAction(tt(label))
            act.setToolTip(tr(tip))
            act.triggered.connect(lambda _=False, k=key: QTimer.singleShot(0, self, lambda: self.picked.emit(k)))
        theme.ui_burst()
        menu.exec(self.folded.mapToGlobal(self.folded.rect().bottomLeft()))
        menu.deleteLater()
