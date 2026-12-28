"""Tools → Phone Companion (user 2026-12-09): every phone piece in one place. Connect the SprigCast Companion app or
the phone's browser on the home Wi-Fi, see the phones connected, remove one, and where the phone's camera and screen go.

SprigCast serves a small page at http://<this PC>:<port>/phone on the Control API's own port (sprigcast/phone/,
control/web.py). This window shows a QR code of that page with a one-time pairing code in it: the phone trades the
code for its own key once, keeps it, and comes back by itself after that. Phones paired here show in Settings →
Connections with the other paired apps, where Remove signs them out.

The page needs the API to listen on the home network with a password (Settings → Connections: "Let phones and other
computers on my network connect" and "Ask for a password"). When either is off this window offers one button that turns them on; nothing changes until it is
pressed. Closing the window ends the code it showed. Nothing here runs unless the window is open.
"""

from __future__ import annotations

from PySide6.QtCore import QObject, QSettings, Qt, QTimer, Signal
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from sprigcast.app import theme
from sprigcast.app.card import PRIMARY_PILL, CardDialog
from sprigcast.core.lang import label_case, tr

QR_SIZE = 220
# The names the two phone clients pair with: the Companion app (companion/lib/api/client.dart) and the browser page
# (sprigcast/phone/). Other paired apps (Stream Deck, Streamer.bot) stay in Settings → Connections only.
PHONE_NAMES = {"SprigCast Companion": "Companion App", "Phone chat": "Phone Browser"}
# Where to get the Companion app (user 2026-12-13: point people to it once it was on the App Store). Android joins
# here once it is on Google Play.
APP_STORE_URL = "https://apps.apple.com/app/id6845812958"


def page_address(host: str, port: int, code: str = "") -> str:
    """The phone page's address, with the pairing code after # (never sent over the network by the browser)."""
    return f"http://{host}:{port}/phone" + (f"#pair={code}" if code else "")


def needs_turning_on(settings: dict) -> bool:
    """The API must be on, reachable from the home network and behind a password for phones to connect."""
    return not (settings["enabled"] and settings["lan"] and settings["use_password"])


def _open_link(url: str) -> None:
    from sprigcast.core.open_url import open_url

    open_url(url)


class _Code(QObject):
    """Carries a worked-out QR code from the worker back to the window: (its text, its modules)."""

    done = Signal(str, list)


class PhoneChatWindow(CardDialog):
    def __init__(self, window, lan_address=None) -> None:
        super().__init__("Phone Companion", window, width=440)
        self.window_ = window
        if lan_address is None:
            from sprigcast.app.phone_server import lan_address
        self._lan_address = lan_address
        self.add_close()
        intro = self.intro = QLabel(tr("Run your stream, chat, camera and screen from your phone, on the same Wi-Fi as this PC."))
        intro.setWordWrap(True)
        intro.setStyleSheet(theme.MUTED_STYLE + "; background: transparent;")
        self.body.addWidget(intro)
        self.get_app = QLabel(tr("Get the Companion app: <a href=\"{url}\" style=\"color: {accent};\">iPhone (App "
                                 "Store)</a>", url=APP_STORE_URL, accent=theme.ACCENT))
        if self.get_app.text().startswith("Get the Companion app"):  # (Petal) Title Case like the labels around it
            self.get_app.setText(self.get_app.text().replace("Get the Companion app", "Get the Companion App", 1))
        self.get_app.setStyleSheet(theme.MUTED_STYLE + "; background: transparent;")
        self.get_app.setTextInteractionFlags(Qt.TextInteractionFlag.TextBrowserInteraction)
        self.get_app.linkActivated.connect(_open_link)
        self.body.addWidget(self.get_app)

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

        # Windows Firewall, a Public network or a VPN keeping phones out: said here too, with the fix
        from sprigcast.app.phone_camera import phone_ports
        from sprigcast.app.reach_note import ReachNote

        self.reach = ReachNote(lambda: [*phone_ports(), *([self.server.port] if self.server is not None else [])])
        self.body.addWidget(self.reach)

        # Your Phones: the phones paired here, each with Remove and its Camera From Anywhere switch
        self.phones_frame = self.section("Your Phones")
        self.phones_box = QVBoxLayout()
        self.phones_box.setSpacing(8)
        self.phones_frame.addLayout(self.phones_box)
        self.phones_card = self.phones_frame.parentWidget()
        # With a phone linked already, the window opens on it: the code only comes when another is to be added
        self.add_phone = QPushButton(tr("Add Another Phone"))
        self.add_phone.setStyleSheet(PRIMARY_PILL + theme.SAVE_COLORS)
        self.add_phone.setCursor(Qt.CursorShape.PointingHandCursor)
        self.add_phone.setAutoDefault(False)
        self.add_phone.clicked.connect(self._add_another)
        self.add_phone.hide()
        self.phones_frame.addWidget(self.add_phone, 0, Qt.AlignmentFlag.AlignLeft)

        tips = QLabel(tr("The phone's browser has chat only. For its camera or screen, + Add → Phone Camera or "
                         "Phone Screen (Wi-Fi)."))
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
        self._unfinished: set[str] = set()  # leaves switched on here with their phone away: it takes the key at home
        self._look_timer = QTimer(self, interval=1000)  # who's connected, and each switch's state, as they change
        self._look_timer.timeout.connect(self._look)
        self.finished.connect(self._closed)
        self._show_state()
        self._fill_phones()
        if not self.on_card.isHidden():
            self.reach.look()
            if self.phones():
                self.body.removeWidget(self.phones_card)
                self.body.insertWidget(self.body.indexOf(self.off_card), self.phones_card)
                self.pairing.cancel()  # no code to use while none shows
                self._timer.stop()
                self.on_card.hide()
                self.add_phone.show()
        self._look_timer.start()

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
                                     "then open Phone Companion again."))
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
        self._draw_qr(page_address(host, server.port, code))
        self.address.setText(page_address(host, server.port))
        self.code.setText(f"{code[:3]} {code[3:]}")
        self._timer.start()
        self._tick()

    def _draw_qr(self, text: str) -> None:
        """The QR code worked out on a worker (1.3 s on the window's thread on an AMD E2 laptop, Beta 0.6 build 5),
        then drawn here. The code's digits show at once, so it can be typed meanwhile."""
        from sprigcast.core import workers
        from sprigcast.core.qr import encode

        self.qr.clear()
        self._qr_text = text
        carrier = getattr(self, "_qr_in", None)
        if carrier is None:
            carrier = self._qr_in = _Code(self)
            carrier.done.connect(self._qr_ready, Qt.ConnectionType.QueuedConnection)

        def work() -> None:
            modules = encode(text)
            try:
                carrier.done.emit(text, modules)
            except RuntimeError:  # the window closed meanwhile
                pass
        workers.run(work, name="phone QR code")

    def _qr_ready(self, text: str, modules: list) -> None:
        if text != getattr(self, "_qr_text", None):
            return  # a newer code was asked for meanwhile
        from sprigcast.app.phone_camera import qr_picture

        self.qr.setPixmap(qr_picture(text, QR_SIZE - 16, modules))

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
        self.code_note.setText(label_case(tr("Code works for {value}:{value2}", value=left // 60,
                                             value2=format(left % 60, "02d"))))

    def phones(self) -> list:
        """The paired phones (the app and the browser page), newest first."""
        pairing = self.pairing
        return [d for d in reversed(pairing.devices) if d.name in PHONE_NAMES] if pairing is not None else []

    def _here(self) -> set[str]:
        """The keys of the phones connected now."""
        sessions = getattr(self.server, "sessions", None) or []
        sessions = list(sessions.values()) if isinstance(sessions, dict) else list(sessions)
        return {getattr(s, "key", "") for s in sessions}

    def _camera_leaves(self) -> list:
        """This garden's Phone Camera leaves (not Phone Screen: a screen is only sent at home)."""
        from sprigcast.app.phone_camera import is_phone, phone_kind

        sources = getattr(getattr(self.window_, "collection", None), "sources", None) or []
        return [s for s in sources if is_phone(s) and phone_kind(s.settings) != "screen"]

    def leaf_of(self, device):
        """The Phone Camera leaf this phone sends to: the last one it used, or the only one there is. None: not
        known yet."""
        leaves = self._camera_leaves()
        own = next((s for s in leaves if s.settings["phone"] == device.feeds), None)
        apps = [d for d in self.phones() if PHONE_NAMES[d.name] == "Companion App"]
        return own or (leaves[0] if len(leaves) == 1 and len(apps) == 1 else None)

    @staticmethod
    def _away_state(leaf) -> str:
        from sprigcast.app import phone_away

        return phone_away._away.state(leaf.settings["phone"])["state"] if phone_away._away is not None else "off"

    def _signature(self) -> tuple:
        """What the rows show: they're drawn again only when it changes."""
        here = self._here()
        rows = []
        for device in self.phones():
            leaf = self.leaf_of(device)
            rows.append((device.id, device.key in here, leaf.name if leaf is not None else "",
                         self._away_state(leaf) if leaf is not None else ""))
        return tuple(rows)

    def _look(self) -> None:
        if self._signature() != self._shown:
            self._fill_phones()
            self.adjustSize()
        phones = {d.key for d in self.phones()}
        self.reach.refresh(bool(phones & self._here()))

    def _away_row(self, box: QVBoxLayout, device, connected: bool) -> None:
        """Camera From Anywhere for this phone (user 2026-12-22): the same switch as in the app's Camera tab."""
        from sprigcast.app import phone_away
        from sprigcast.app.live_stage import LabeledSwitch

        leaf = self.leaf_of(device)
        state = self._away_state(leaf) if leaf is not None else phone_away.OFF
        switch = LabeledSwitch(tr("Camera From Anywhere"))
        switch.setCursor(Qt.CursorShape.PointingHandCursor)
        switch.setChecked(state != phone_away.OFF)
        switch.setEnabled(leaf is not None)
        code = leaf.settings["phone"] if leaf is not None else ""
        if state == phone_away.OFF or connected:
            self._unfinished.discard(code)
        if leaf is None:
            words = tr("Pick a sprig in the app's Camera tab once, then switch this on.")
        elif state == phone_away.OFF:
            words = tr("Send this phone's camera to “{leaf}” over mobile data or any Wi-Fi.", leaf=leaf.name)
        elif code in self._unfinished:
            words = tr("Open the app on your home Wi-Fi once to finish.")
        else:
            words = f"{leaf.name}: {phone_away.state_words(state)}"
        note = QLabel(words)
        note.setWordWrap(True)
        note.setStyleSheet(theme.MUTED_STYLE + "; background: transparent;")
        switch.setToolTip(words)
        switch.toggled.connect(lambda on, c=code, here=connected: self._set_away(c, on, here))
        box.addWidget(switch)
        box.addWidget(note)

    def _set_away(self, code: str, on: bool, connected: bool) -> None:
        from sprigcast.app import phone_away

        if on:
            phone_away.away().turn_on(code)
            if not connected:
                self._unfinished.add(code)
        else:
            phone_away.away().turn_off(code)
        QTimer.singleShot(0, self, self._look)  # (the switch was just clicked: not deleted under its own click)

    def _fill_phones(self) -> None:
        from sprigcast.app.connections_page import last_seen

        while self.phones_box.count():
            item = self.phones_box.takeAt(0)
            if item.widget() is not None:
                item.widget().deleteLater()
        here = self._here()
        phones = self.phones()
        self._shown = self._signature()
        if not phones:
            none = QLabel(tr("None yet."))
            none.setStyleSheet(theme.MUTED_STYLE + "; background: transparent;")
            self.phones_box.addWidget(none)
        for device in phones:
            row = QHBoxLayout()
            row.setSpacing(10)
            name = QLabel(tr(PHONE_NAMES[device.name]))
            name.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; background: transparent; font-weight: 700;")
            note = QLabel(tr("Connected") if device.key in here else last_seen(getattr(device, "last_seen", "")))
            note.setStyleSheet(theme.MUTED_STYLE + "; background: transparent;")
            remove = QPushButton(tr("Remove"))
            remove.setStyleSheet(theme.REMOVE_PILL)
            remove.setCursor(Qt.CursorShape.PointingHandCursor)
            remove.setAutoDefault(False)
            remove.setToolTip(tr("It can't connect any more (connect it again to bring it back)"))
            remove.clicked.connect(lambda _=False, d=device.id: self._remove(d))
            row.addWidget(name)
            row.addWidget(note)
            row.addStretch(1)
            row.addWidget(remove)
            holder = QWidget()
            holder.setStyleSheet("background: transparent;")
            row.setContentsMargins(0, 0, 0, 0)
            box = QVBoxLayout(holder)
            box.setContentsMargins(0, 0, 0, 0)
            box.setSpacing(6)
            box.addLayout(row)
            if PHONE_NAMES[device.name] == "Companion App" and self._camera_leaves():
                self._away_row(box, device, device.key in here)
            self.phones_box.addWidget(holder)

    def _remove(self, device_id: str) -> None:
        pairing = self.pairing
        key = next((d.key for d in pairing.devices if d.id == device_id), "") if pairing else ""
        if pairing is not None and pairing.remove(device_id):
            if hasattr(self.server, "drop_key"):
                self.server.drop_key(key)
            self._paired = len(pairing.devices)
            self._fill_phones()
            self.adjustSize()

    def _connected(self, name: str) -> None:
        self._timer.stop()
        self._paired = len(self.pairing.devices)
        self.pairing.cancel()
        self.qr.clear()
        self.joined.setText("\u2713 " + tr("{name} is connected.", name=tr(PHONE_NAMES.get(name, name))))
        self.on_card.hide()
        self._fill_phones()
        self.joined_card.show()
        self.adjustSize()

    def _add_another(self) -> None:
        self.add_phone.hide()
        self.joined_card.hide()
        self.on_card.show()
        self._new_code()
        self.adjustSize()

    def _closed(self) -> None:
        self._timer.stop()
        self._look_timer.stop()
        if self.pairing is not None:
            self.pairing.cancel()  # the code on screen stops working with the window


def open_phone_chat(window) -> PhoneChatWindow:
    """From the main window's Tools menu (Tools → Phone Companion)."""
    from sprigcast.app.modal import modal

    card = PhoneChatWindow(window)
    modal(card)
    return card
