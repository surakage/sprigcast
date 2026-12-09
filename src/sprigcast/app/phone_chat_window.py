"""Tools → Phone Chat (user 2026-12-09): read your chat and answer it from your phone on the home Wi-Fi.

SprigCast serves a small page at http://<this PC>:<port>/phone on the Control API's own port (sprigcast/phone/,
control/web.py). This window shows a QR code of that page with a one-time pairing code in it: the phone trades the
code for its own key once, keeps it, and comes back by itself after that. Phones paired here show in Settings →
Connections with the other paired apps, where Remove signs them out.

The page needs the API to listen on the home network with a password (Settings → Connections: "Let phones and other
computers on my network connect" and "Ask for a password"). When either is off this window offers one button that turns them on; nothing changes until it is
pressed. Closing the window ends the code it showed. Nothing here runs unless the window is open.
"""

from __future__ import annotations

from PySide6.QtCore import QSettings, Qt, QTimer
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QVBoxLayout

from sprigcast.app import theme
from sprigcast.app.card import PRIMARY_PILL, CardDialog
from sprigcast.core.lang import tr

QR_SIZE = 220


def page_address(host: str, port: int, code: str = "") -> str:
    """The phone page's address, with the pairing code after # (never sent over the network by the browser)."""
    return f"http://{host}:{port}/phone" + (f"#pair={code}" if code else "")


def needs_turning_on(settings: dict) -> bool:
    """The API must be on, reachable from the home network and behind a password for phones to connect."""
    return not (settings["enabled"] and settings["lan"] and settings["use_password"])


class PhoneChatWindow(CardDialog):
    def __init__(self, window, lan_address=None) -> None:
        super().__init__("Phone Chat", window, width=440)
        self.window_ = window
        if lan_address is None:
            from sprigcast.app.phone_server import lan_address
        self._lan_address = lan_address
        self.add_close()
        intro = QLabel(tr("Read and answer your chat from your phone, on the same Wi-Fi as this PC."))
        intro.setWordWrap(True)
        intro.setStyleSheet(theme.MUTED_STYLE + "; background: transparent;")
        self.body.addWidget(intro)

        # Off: one button turns the API's home network door on
        self.off_box = QVBoxLayout()
        self.off_box.setSpacing(10)
        self.off_note = QLabel()
        self.off_note.setWordWrap(True)
        self.off_note.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; background: transparent;")
        self.turn_on = QPushButton(tr("Turn On"))
        self.turn_on.setStyleSheet(PRIMARY_PILL)
        self.turn_on.setCursor(Qt.CursorShape.PointingHandCursor)
        self.turn_on.setAutoDefault(False)
        self.turn_on.clicked.connect(self._turn_on)
        self.off_box.addWidget(self.off_note)
        row = QHBoxLayout()
        row.addWidget(self.turn_on)
        row.addStretch(1)
        self.off_box.addLayout(row)
        self.off_frame = self.section("Let Phones Connect")
        self.off_frame.addLayout(self.off_box)
        self.off_card = self.off_frame.parentWidget()

        # On: the QR code, the address and the code
        self.qr = QLabel()
        self.qr.setFixedSize(QR_SIZE, QR_SIZE)
        self.qr.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.qr.setStyleSheet("background: #ffffff; border-radius: 12px;")
        self.address = QLabel()
        self.address.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.address.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.address.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; background: transparent;")
        self.code = QLabel()
        font = self.code.font()
        font.setPixelSize(26)
        font.setWeight(font.Weight.Black)
        self.code.setFont(font)
        self.code.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.code.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; background: transparent; letter-spacing: 2px;")
        self.code_note = QLabel()
        self.code_note.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.code_note.setWordWrap(True)
        self.code_note.setStyleSheet(theme.MUTED_STYLE + "; background: transparent;")
        self.on_frame = self.section("Scan With Your Phone")
        middle = QHBoxLayout()
        middle.addStretch(1)
        middle.addWidget(self.qr)
        middle.addStretch(1)
        self.on_frame.addLayout(middle)
        self.on_frame.addWidget(self.address)
        self.on_frame.addWidget(self.code)
        self.on_frame.addWidget(self.code_note)
        self.on_card = self.on_frame.parentWidget()

        # Connected (user 2026-12-09): once a phone used the code the QR card gives way to this one, and the code
        # ends, so no live code is left on screen. Add Another Phone brings a fresh code back.
        self.joined_frame = self.section("Connected")
        self.joined = QLabel()  # "✓ Galaxy S25 Ultra is connected."
        self.joined.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.joined.setWordWrap(True)
        big = self.joined.font()
        big.setPixelSize(18)
        big.setWeight(big.Weight.ExtraBold)
        self.joined.setFont(big)
        self.joined.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; background: transparent;")
        self.joined_note = QLabel(tr("It comes back by itself from now on. You can close this window."))
        self.joined_note.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.joined_note.setWordWrap(True)
        self.joined_note.setStyleSheet(theme.MUTED_STYLE + "; background: transparent;")
        self.another = QPushButton(tr("Add Another Phone"))
        self.another.setStyleSheet(PRIMARY_PILL + theme.SAVE_COLORS)
        self.another.setCursor(Qt.CursorShape.PointingHandCursor)
        self.another.setAutoDefault(False)
        self.another.clicked.connect(self._add_another)
        self.joined_frame.addWidget(self.joined)
        self.joined_frame.addWidget(self.joined_note)
        row = QHBoxLayout()
        row.addStretch(1)
        row.addWidget(self.another)
        row.addStretch(1)
        self.joined_frame.addLayout(row)
        self.joined_card = self.joined_frame.parentWidget()
        self.joined_card.hide()

        tips = QLabel(tr("No camera? Open the address on the phone and type the code. Remove a phone in "
                         "Settings → Connections."))
        tips.setWordWrap(True)
        tips.setStyleSheet(theme.MUTED_STYLE + "; background: transparent;")
        self.body.addWidget(tips)
        done = self.add_buttons("Done", cancel=None, close=True)
        done.setAutoDefault(False)
        if getattr(self, "_cross", None) is not None:  # Done is the way out: one, not two
            self._cross.hide()

        self._timer = QTimer(self)
        self._timer.setInterval(1000)
        self._timer.timeout.connect(self._tick)
        self._paired = 0
        self.finished.connect(self._closed)
        self._show_state()

    # -----------------------------------------------------------------------------------------------

    @property
    def server(self):
        return getattr(self.window_, "control", None)

    @property
    def pairing(self):
        return getattr(self.server, "pairing", None)

    def _settings(self) -> dict:
        from sprigcast.app.control_server import saved_settings

        return saved_settings()

    def _show_state(self) -> None:
        settings = self._settings()
        off = needs_turning_on(settings) or self.server is None or not self.server.listening
        host = self._lan_address()
        if off:
            self.off_note.setText(tr("Phones connect over your home network with a password. Turn On switches "
                                     "both on in Settings → Connections."))
            self.turn_on.show()
        elif host is None:
            self.off_note.setText(tr("Couldn't find this PC on a home network. Connect it to Wi-Fi or a cable, "
                                     "then open Phone Chat again."))
            self.turn_on.hide()
        self.off_card.setVisible(off or host is None)
        self.on_card.setVisible(not off and host is not None)
        self.joined_card.hide()
        if not off and host is not None:
            self._new_code()

    def _turn_on(self) -> None:
        from sprigcast.app.control_server import (
            ENABLED,
            LAN,
            USE_PASSWORD,
            apply_settings,
        )

        q = QSettings()
        q.setValue(ENABLED, True)
        q.setValue(LAN, True)
        q.setValue(USE_PASSWORD, True)
        if self.server is not None:
            apply_settings(self.server, self.window_)
        self._show_state()

    def _new_code(self) -> None:
        pairing, server, host = self.pairing, self.server, self._lan_address()
        if pairing is None or server is None or host is None:
            return
        if pairing.locked_seconds():
            self.code.setText("")
            self.qr.clear()
            self._timer.start()
            self._tick()
            return
        code = pairing.start()
        self._paired = len(pairing.devices)
        from sprigcast.app.phone_camera import qr_picture

        self.qr.setPixmap(qr_picture(page_address(host, server.port, code), QR_SIZE - 16))
        self.address.setText(page_address(host, server.port))
        self.code.setText(f"{code[:3]} {code[3:]}")
        self._timer.start()
        self._tick()

    def _tick(self) -> None:
        pairing = self.pairing
        if pairing is None:
            self._timer.stop()
            return
        if len(pairing.devices) > self._paired:  # a phone used the code: say so, and end the code
            self._connected(pairing.devices[-1].name)
            return
        locked = pairing.locked_seconds()
        if locked:
            self.code_note.setText(tr("Too many wrong codes. Try again in {value} s.", value=locked))
            if locked <= 1:
                QTimer.singleShot(1100, self, self._new_code)
            return
        left = pairing.seconds_left()
        if not left:  # ran out: a new one while the window is open
            self._new_code()
            return
        self.code_note.setText(tr("Code works for {value}:{value2}", value=left // 60,
                                  value2=format(left % 60, "02d")))

    def _connected(self, name: str) -> None:
        self._timer.stop()
        self._paired = len(self.pairing.devices)
        self.pairing.cancel()
        self.qr.clear()
        self.joined.setText("\u2713 " + tr("{name} is connected.", name=name))
        self.on_card.hide()
        self.joined_card.show()
        self.adjustSize()

    def _add_another(self) -> None:
        self.joined_card.hide()
        self.on_card.show()
        self._new_code()
        self.adjustSize()

    def _closed(self) -> None:
        self._timer.stop()
        if self.pairing is not None:
            self.pairing.cancel()  # the code on screen stops working with the window


def open_phone_chat(window) -> PhoneChatWindow:
    """From the main window's Tools menu."""
    from sprigcast.app.modal import modal

    card = PhoneChatWindow(window)
    modal(card)
    return card
