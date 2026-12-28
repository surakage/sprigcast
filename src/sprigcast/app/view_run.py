"""Viewers › Points & Games › Run Now (Petal pc-08 view-run-*.png): Poll, Bet, Giveaway and Viewer Queue as one card
each, Counters under them. Each part shows only once its code is in SprigCast (VIEWERS-SPEC: hidden until built)."""

from __future__ import annotations

from PySide6.QtWidgets import QVBoxLayout, QWidget

from sprigcast.app import theme
from sprigcast.app.moderation_pages import CARD_GAP, words
from sprigcast.core.lang import tr


class RunNowPage(QWidget):
    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setStyleSheet("background: transparent;")
        box = QVBoxLayout(self)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(CARD_GAP)
        box.addWidget(words(tr("Polls, bets, giveaways and the viewer queue come here."), 14, 600, theme.MUTED))
        box.addStretch(1)
