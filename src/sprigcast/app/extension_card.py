"""Tools → Twitch Extension (and the same card in Settings → Connections): pair the SprigCast Twitch extension
(extension_link), no plugin needed. The extension's setup page on Twitch sends streamers to Tools → Twitch Extension.

Not paired: the 6-letter code from the extension's setup page on Twitch, and Connect. Paired: what viewers see, and
Disconnect. Chat Walkers' own Twitch Extension card pairs the same link; whichever is used, both show it paired.
"""

from __future__ import annotations

import time

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QHBoxLayout, QLabel, QLineEdit, QPushButton, QSizePolicy, QVBoxLayout, QWidget

from sprigcast import extension_link
from sprigcast.app import theme
from sprigcast.app.badged import BadgedGroup
from sprigcast.app.card import CardDialog
from sprigcast.core.lang import tr, tt

WAIT_MS = 300  # Connect takes a moment: the card looks again this often
WAIT_S = 15.0  # and gives up looking after this long (the link says why on its own)
PLAIN = ("connected", "not connected: get a code from the extension's setup page")  # said by the badge alone


def _pill(text: str, style: str | None = None) -> QPushButton:
    button = QPushButton(tt(text))
    button.setStyleSheet(style or theme.PILL_STYLE)
    button.setCursor(Qt.CursorShape.PointingHandCursor)
    button.setMinimumWidth(78)
    return button


def status_words() -> tuple[bool, str]:
    """(paired, a line to show or "") from the link: a plain "connected" or "not connected" goes in the badge only."""
    link = extension_link.LINK
    link.auth()  # the saved key, read once a run: paired shows as paired off air too
    status = link.status
    return status.startswith("connected"), "" if status in PLAIN else status[:1].upper() + status[1:]


class ExtensionCard(BadgedGroup):
    def __init__(self, parent: QWidget | None = None):
        super().__init__(tt("Twitch extension"), "", theme.SELECT_TEXT, parent)
        box = QVBoxLayout(self)
        box.setSpacing(12)
        self.about = QLabel()
        self.about.setWordWrap(True)
        self.about.setStyleSheet(f"color: {theme.TEXT}")
        box.addWidget(self.about)

        self.code_row = QWidget()
        row = QHBoxLayout(self.code_row)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(8)
        self.code = QLineEdit()
        self.code.setPlaceholderText(tr("6-letter code"))  # (Lichen, build 19: the long one was cut; the card says where it comes from)
        self.code.setAccessibleName(tr("Twitch extension code"))
        self.code.setMaxLength(12)  # "K7M-2QX" and spaces are fine: the link keeps the letters
        self.code.returnPressed.connect(self._connect)
        row.addWidget(self.code, 1)
        self.connect_button = _pill("Connect", theme.PILL_STYLE + theme.SAVE_COLORS)  # (Petal 12-23) a connect job: green
        self.connect_button.setToolTip(tr("Pair SprigCast with the extension on your channel"))
        self.connect_button.clicked.connect(self._connect)
        row.addWidget(self.connect_button)
        box.addWidget(self.code_row)

        self.disconnect_button = _pill("Disconnect", theme.REMOVE_PILL)
        self.disconnect_button.setToolTip(tr("The extension shows nothing new until you connect again"))
        self.disconnect_button.clicked.connect(self._disconnect)
        self.disconnect_button.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)  # its own width
        bottom = QHBoxLayout()
        bottom.setSpacing(8)
        self.line = QLabel()
        self.line.setWordWrap(True)
        self.line.setStyleSheet(f"color: {theme.WARN}")
        bottom.addWidget(self.line, 1)
        bottom.addStretch(0)  # with no line shown, Disconnect still keeps to the right at its own width
        bottom.addWidget(self.disconnect_button, 0, Qt.AlignmentFlag.AlignTop)
        box.addLayout(bottom)

        self._wait = QTimer(self, interval=WAIT_MS)
        self._wait.timeout.connect(self._waited)
        self._until = 0.0
        self.refresh()

    def refresh(self) -> None:
        paired, line = status_words()
        self.set_badge("Connected" if paired else "Not Connected")
        self.about.setText(tr(
            "While you're live, viewers see your leaderboards, Chat Bot points and commands in the SprigCast"
            " extension on Twitch." if paired else
            "Show viewers your leaderboards, Chat Bot points and commands on Twitch: add the SprigCast extension"
            " to your channel, get a code on its setup page, type it here and press Connect."))
        self.code_row.setVisible(not paired)
        self.disconnect_button.setVisible(paired)
        self.line.setText(tr(line))
        self.line.setVisible(bool(line))

    def _connect(self) -> None:
        extension_link.LINK.pair(self.code.text())
        self._until = time.monotonic() + WAIT_S
        self.refresh()
        self._wait.start()

    def _waited(self) -> None:
        if extension_link.LINK.status.startswith("connecting") and time.monotonic() < self._until:
            return
        self._wait.stop()
        if extension_link.LINK.status == "connected":
            self.code.clear()
        self.refresh()

    def _disconnect(self) -> None:
        extension_link.LINK.forget()
        self.refresh()

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        self.refresh()  # paired in Chat Walkers' card meanwhile, or the helper said something new


class ExtensionWindow(CardDialog):
    """Tools → Twitch Extension: the pairing card on its own, left open beside the app while you get a code on Twitch."""

    def __init__(self, parent: QWidget | None = None):
        super().__init__(tt("Twitch Extension"), parent, width=580)
        self.add_close()
        self.card = ExtensionCard()
        self.card.setTitle(tr("Pair With Your Channel"))  # the window's heading already says "Twitch Extension"
        self.body.addWidget(self.card)


def open_twitch_extension(window) -> ExtensionWindow:
    """Tools → Twitch Extension: one window (not modal), so the code can be read off the Twitch page meanwhile."""
    card = getattr(window, "_extension_window", None)
    if card is None:
        card = window._extension_window = ExtensionWindow(window)
    card.card.refresh()
    card.show()
    card.raise_()
    card.activateWindow()
    return card
