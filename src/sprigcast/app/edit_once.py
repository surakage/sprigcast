"""The edit-once line (user 2026-12-16, "build up their blooms with less hassle"): over Build's canvas while a sprig
that other blooms show too is being edited, so nobody is surprised that a change here shows everywhere, with one
button to make a copy only this bloom shows. Worked out only when the sprig being edited changes."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton

from sprigcast.app import icons, theme
from sprigcast.core.lang import tr

INFO = theme.JOB_HUES["info"]  # Information blue: it tells, it doesn't warn
NAMES_SHOWN = 3  # blooms named in the tooltip before "and N more"


class EditOnceLine(QFrame):
    copy_here = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("editOnce")
        self.setStyleSheet(
            f"#editOnce {{ background: {theme.mix(theme.PANEL, INFO, 0.12)}; border: 1px solid"
            f" {theme.mix(theme.CARD_EDGE, INFO, 0.55)}; border-radius: 14px; }}"
            "#editOnce QLabel { background: transparent; }")
        row = QHBoxLayout(self)
        row.setContentsMargins(12, 6, 8, 6)
        row.setSpacing(10)
        mark = QLabel()
        mark.setPixmap(icons.icon("info", INFO, 16).pixmap(16, 16))
        row.addWidget(mark)
        self.words = QLabel()
        self.words.setWordWrap(True)
        self.words.setStyleSheet(f"color: {theme.TEXT}; font-size: 13px;")
        row.addWidget(self.words, 1)
        self.button = QPushButton(tr("Copy Just for This Bloom"))
        self.button.setStyleSheet(theme.button_style(12, "5px 12px"))
        self.button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.button.setToolTip(tr("Make a copy of this sprig that only this bloom shows. The others keep the original."))
        self.button.clicked.connect(self.copy_here.emit)
        row.addWidget(self.button, 0, Qt.AlignmentFlag.AlignVCenter)
        self.hide()

    def show_for(self, name: str, others: list[str], here: str | None) -> None:
        """`others`: the other blooms showing the sprig; `here`: the bloom being built, when it shows it too."""
        if not others:
            self.hide()
            return
        if here:
            text = tr("\"{name}\" also shows in {n} other blooms. A change here changes them too.",
                      name=name, n=len(others)) if len(others) > 1 else tr(
                "\"{name}\" also shows in {bloom}. A change here changes it too.", name=name, bloom=others[0])
        elif len(others) > 1:
            text = tr("\"{name}\" shows in {n} blooms. A change here changes all of them.", name=name, n=len(others))
        else:  # (Dew, build 19) not "shows in 1 blooms": the bloom by name
            text = tr("\"{name}\" shows in {bloom}. A change here changes it there too.", name=name, bloom=others[0])
        self.words.setText(text)
        names = ", ".join(others[:NAMES_SHOWN])
        if len(others) > NAMES_SHOWN:
            names = tr("{names} and {n} more", names=names, n=len(others) - NAMES_SHOWN)
        self.words.setToolTip(names)
        self.button.setVisible(bool(here))
        self.show()
