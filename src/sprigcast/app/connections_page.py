"""Settings → Connections (Petal pc-08 settings2/connections, user 12-29 "they look good"): the apps on this computer, the
SprigCast Twitch extension, Remote Control (Streamer.bot, Stream Deck and other apps control SprigCast), the paired
devices and what's connected now, a card each.

The server speaks OBS's WebSocket (version 5), so in those apps you add SprigCast as if it were OBS:
host 127.0.0.1, this port and this password.
"""

from __future__ import annotations

from PySide6.QtCore import QSettings, Qt, QTimer, Signal
from PySide6.QtGui import QGuiApplication, QPainter, QPalette
from PySide6.QtWidgets import QHBoxLayout, QLabel, QLineEdit, QPushButton, QStyle, QStyleOptionFrame, QVBoxLayout, QWidget

from sprigcast.app import icons, theme
from sprigcast.app.control_server import (
    ENABLED,
    LAN,
    LOCAL_KEY,
    NATIVE_PATH,
    OBS_DOOR,
    PASSWORD,
    PORT,
    USE_PASSWORD,
    WEB_DOOR,
    save_secret,
    saved_settings,
)
from sprigcast.app.extension_card import ExtensionLink, status_words
from sprigcast.app.live_stage import Elided, Switch
from sprigcast.app.settings_cards import Block, PageCards, SetCard, held, line, number
from sprigcast.app.settings_parts import CardRow
from sprigcast.control.protocol import new_password
from sprigcast.core.lang import day_words, tr, tt

LOOK_MS = 1500  # who's connected is read again this often, only while the page shows (a few names in memory)


def _pill(text: str, colors: str = "") -> QPushButton:
    button = QPushButton(tt(text))
    button.setStyleSheet(theme.SMALL_PILL_STYLE + colors)
    button.setCursor(Qt.CursorShape.PointingHandCursor)
    button.setAutoDefault(False)
    return button


class HiddenLine(QLineEdit):
    """A password: while hidden it shows eight dots, however long it is (none cut at the box's edge)."""

    DOTS = 8

    def paintEvent(self, event) -> None:  # noqa: N802
        if self.echoMode() != QLineEdit.EchoMode.Password or self.hasFocus() or not self.text():
            super().paintEvent(event)
            return
        option = QStyleOptionFrame()
        self.initStyleOption(option)
        p = QPainter(self)
        self.style().drawPrimitive(QStyle.PrimitiveElement.PE_PanelLineEdit, option, p, self)
        inside = self.style().subElementRect(QStyle.SubElement.SE_LineEditContents, option, self).adjusted(2, 0, -2, 0)
        p.setPen(option.palette.color(QPalette.ColorRole.Text))
        dot = chr(self.style().styleHint(QStyle.StyleHint.SH_LineEdit_PasswordCharacter, option, self))
        p.drawText(inside, Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, dot * self.DOTS)
        p.end()


OBS_STYLE = "OBS-style connection"


def connected_apps(server) -> list[tuple[str, str]]:
    """(name, how it's connected) for each app connected now, A-Z. An app made for OBS never says who it is; one
    that paired is known by the name it gave then."""
    if server is None:
        return linked_apps()
    sessions = getattr(server, "sessions", None) or []
    sessions = list(sessions.values()) if isinstance(sessions, dict) else list(sessions)
    pairing = getattr(server, "pairing", None)
    names = {d.key: d.name for d in pairing.devices} if pairing is not None else {}
    apps = []
    for session in sessions:
        if hasattr(session, "identified"):  # control.protocol.Session: the OBS-style door
            apps.append(("App made for OBS", OBS_STYLE))
        else:
            key = getattr(session, "key", "")
            apps.append((names[key], "Paired device") if key in names else ("SprigCast app", "On this PC"))
    return sorted(apps + linked_apps(), key=lambda a: a[0].lower())


def linked_apps() -> list[tuple[str, str]]:
    """Apps SprigCast reads from itself, while linked now: TikFinity (Tools → TikFinity)."""
    from sprigcast.chat import tikfinity

    return [("TikFinity", "TikTok chat and events")] if tikfinity.linked() else []


def paired_on(added: str) -> str:
    """"Paired Nov 18" from the day it was saved (YYYY-MM-DD); as saved if it's anything else."""
    from datetime import date

    try:
        day = date.fromisoformat(added)
    except ValueError:
        return tr("Paired {date}", date=added).strip()
    return tr("Paired {date}", date=day_words(day))


SEEN_MS = 30_000  # "Last seen" is worked out again this often, and only while the page is on screen


def last_seen(seen: str, now=None) -> str:
    """"Last seen 2 min ago" from a paired device's last_seen (UTC, "2026-11-19T15:29:50Z"); "" when never."""
    from datetime import datetime, timezone

    try:
        when = datetime.fromisoformat(seen.replace("Z", "+00:00"))
    except (AttributeError, ValueError):
        return ""
    if when.tzinfo is None:
        when = when.replace(tzinfo=timezone.utc)
    now = now or datetime.now(timezone.utc)
    seconds = max(0.0, (now - when).total_seconds())  # (a clock set back never reads "in the future")
    if seconds < 60:
        ago = tr("just now")
    elif seconds < 3600:
        ago = tr("{n} min ago", n=int(seconds // 60))
    elif seconds < 86400:
        ago = tr("{n} h ago", n=int(seconds // 3600))
    elif seconds < 2 * 86400:
        ago = tr("yesterday")
    else:
        local = when.astimezone()
        ago = day_words(local, year=local.year != now.astimezone().year)
    return tr("Last seen {when}", when=ago)


class OpenRow(CardRow):
    """An app or a device: its picture, its name, how it is now, and a chevron. The whole line is pressed."""

    pressed = Signal()

    def __init__(self, name: str, lead: QWidget):
        self.state = Elided()
        self.state.setObjectName("cardRowSay")
        self.state.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.state.setMinimumWidth(60)
        super().__init__(name, lead=lead)
        self.units = 1.0
        self.label.setWordWrap(False)  # (a device chose its own name)
        more = QLabel()
        more.setPixmap(icons.icon("chevron-right", theme.MUTED, 17).pixmap(17, 17))
        self.layout().addWidget(self.state, 1)
        self.layout().addWidget(more)
        for label in (self.label, self.state, more, lead):
            label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)

    def show_state(self, on: bool, words: str) -> None:
        if self.state.text() == words:
            return
        # the bold look first, then the words: measured in the plain font and drawn bold, right-aligned, the line
        # was cut on the left ("n app on this PC is connected": Dew, build 16)
        self.state.setStyleSheet(f"color: {theme.ACCENT if on else theme.MUTED}; font-weight: 700;")
        self.state.ensurePolished()
        self.state.setText("")
        self.state.setText(words)
        self.setToolTip(words)  # (whole, when the row is too narrow for it: the label lets the mouse through)
        self.setAccessibleName(f"{self.label.text()}, {words}")

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton and self.rect().contains(event.pos()):
            self.pressed.emit()

    def keyPressEvent(self, event) -> None:  # noqa: N802
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
            self.pressed.emit()
            return
        super().keyPressEvent(event)


def _lead(icon: str) -> QLabel:
    """An app's own logo when there is one, else its line icon."""
    from sprigcast.app.menu_look import line_mark

    label = QLabel()
    label.setFixedSize(26, 26)
    if icon == "tiktok":
        from sprigcast.app import platform_logos

        label.setPixmap(platform_logos.tile("tiktok", 26))
    else:
        line_mark(label, icon, 20)
    return label


class ExtensionLines(ExtensionLink, SetCard):
    """The SprigCast extension on your Twitch channel: its code and Connect, or Disconnect once it's paired."""

    def __init__(self):
        SetCard.__init__(self, "plug", "Twitch Extension")
        self.code = QLineEdit()
        self.code.setPlaceholderText(tr("6-letter code"))
        self.code.setAccessibleName(tr("Twitch extension code"))
        self.code.setMaxLength(12)  # "K7M-2QX" and spaces are fine: the link keeps the letters
        self.code.setFixedWidth(128)
        self.connect_button = _pill("Connect", theme.SAVE_COLORS)
        self.connect_button.setToolTip(tr("Pair SprigCast with the extension on your channel"))
        self.disconnect_button = _pill("Disconnect", theme.REMOVE_COLORS)
        self.disconnect_button.setToolTip(tr("The extension shows nothing new until you connect again"))
        self.code_row = line("Code", held(self.code, self.connect_button))
        self.paired_row = line("Your Channel", self.disconnect_button)
        self.add(self.code_row, self.paired_row)
        self.start_link()

    def refresh(self) -> None:
        paired, words = status_words()
        self.set_say(tr("Connected") if paired else tr("Points and leaderboards on your channel"))
        self.head.setToolTip(tr(
            "While you're live, viewers see your leaderboards, Chat Bot points and commands in the SprigCast"
            " extension on Twitch." if paired else
            "Show viewers your leaderboards, Chat Bot points and commands on Twitch: add the SprigCast extension"
            " to your channel, get a code on its setup page, type it here and press Connect."))
        self.code_row.setVisible(not paired)
        self.paired_row.setVisible(paired)
        for row in (self.code_row, self.paired_row):
            row.set_sub(tr(words) if words else "", need=True)


class ConnectionsPage(PageCards):
    opened = Signal(str)  # an app with a window of its own (TikFinity)

    def __init__(self, server=None, parent: QWidget | None = None):
        super().__init__(parent=parent)
        self.server = server
        s = saved_settings()
        self._expert = False
        self._saved_password = s["password"]
        self._devices_shown: list | None = None
        self._apps_shown: list | None = None

        self.extension_card = ExtensionLines()
        self.apps_card = self._apps_card()
        self.remote = self._remote_card(s)
        self.pair_card = self._pair_card()
        self.connected_card = SetCard("link", "Connected Now")
        self.none_now = line("No Apps Yet")
        self.none_now.label.setObjectName("cardRowSay")
        self.connected_card.add(self.none_now)
        self.arrange([self.apps_card, self.extension_card], [self.remote], [self.pair_card, self.connected_card])

        if server is not None:
            import weakref

            import shiboken6

            page = weakref.ref(self)

            def clients_changed(_count) -> None:
                # Settings closed and deleted this page: the server outlives it (a "destroyed" hook didn't
                # always run first, and the next app connecting hit a deleted spin box).
                alive = page()
                if alive is not None and shiboken6.isValid(alive):
                    alive._refresh()

            server.on_clients_changed = clients_changed
        self._timer = QTimer(self, interval=LOOK_MS)  # (the server keeps last_seen current, and tells nobody)
        self._timer.timeout.connect(self._look)
        self.set_expert(False)
        self._refresh()

    # Apps ------------------------------------------------------------------------------

    def _apps_card(self) -> SetCard:
        from sprigcast.app.settings_apps import known_apps

        card = SetCard("window", "Apps on This Computer")
        self.apps: dict[str, OpenRow] = {}
        for key, name, icon in known_apps():
            row = self.apps[key] = OpenRow(name, _lead(icon))
            row.pressed.connect(lambda k=key: self._app_pressed(k))
            card.add(row)
        return card

    def _app_pressed(self, key: str) -> None:
        """TikFinity has a window of its own; the rest connect through Remote Control: the ways to do that."""
        if key == "tikfinity":
            self.opened.emit(key)
            return
        from PySide6.QtCore import QPoint

        menu = self.app_menu(key)
        menu.aboutToHide.connect(menu.deleteLater)
        row = self.apps[key]
        menu.popup(row.mapToGlobal(QPoint(max(0, row.width() - menu.sizeHint().width()), row.height())))

    def app_menu(self, key: str):
        from sprigcast.app.menu_look import V1Menu, row_icon

        menu = V1Menu("", self)
        menu.setProperty("menuPlain", True)
        if not self.enabled.isChecked():
            menu.addAction(row_icon("live"), tt("Turn On Remote Control"), lambda: self.enabled.setChecked(True))
        menu.addAction(row_icon("copy"), tt("Copy Address and Password"), self._copy)
        if self._pairing is not None:
            menu.addAction(row_icon("link"), tt("Pair With a Code"), self._pair)
        return menu

    # Remote Control ----------------------------------------------------------------------

    def _remote_card(self, s: dict) -> SetCard:
        self.enabled = Switch()
        self.enabled.setChecked(s["enabled"])
        self.enabled.setToolTip(tr("Let apps control SprigCast: stream tools, control decks and bots can switch"
                                   " blooms, mute sounds and go live"))
        self.enabled.setAccessibleName(tr("Let apps control SprigCast"))
        card = SetCard("globe", "Remote Control", "", self.enabled)
        self.address = QLineEdit()
        self.address.setReadOnly(True)
        self.address.setFixedWidth(150)
        self.copy = _pill("Copy")
        self.copy.setToolTip(tr("Copy the address, port and password for the app you're connecting"))
        self.copy.clicked.connect(self._copy)
        self.use_password = Switch()
        self.use_password.setChecked(s["use_password"])
        self.password = HiddenLine(s["password"])
        self.password.setEchoMode(QLineEdit.EchoMode.Password)
        self.password.setCursorPosition(0)  # a long one starts at its start, not scrolled to its end
        self.password.setMinimumWidth(110)
        self.password.setAccessibleName(tr("Password"))
        self.show_password = _pill("Show")
        self.show_password.setCheckable(True)
        self.show_password.toggled.connect(self._reveal)
        self.new_password = _pill("New")
        self.new_password.setToolTip(tr("Make a new password (apps using the old one need the new one)"))
        self.new_password.clicked.connect(lambda: self.password.setText(new_password()))
        self.port = number(s["port"], 1024, 65535, "Port", 76)
        self.obs_door = Switch()
        self.obs_door.setChecked(s["obs_door"])
        server_box = QLineEdit("127.0.0.1")
        server_box.setReadOnly(True)
        server_box.setFixedWidth(110)
        self.lan = Switch()
        self.lan.setChecked(s["lan"])
        self.web_door = Switch()
        self.web_door.setChecked(s["web_door"])
        self.password_row = line("Password", held(self.password, self.show_password, self.new_password))
        self.server_row = line("Server", server_box)
        self.lan_row = line("Phones on My Network", self.lan,
                            tip="Only needed when the app runs on another device. Keep a password on.")
        self.web_row = line("Web Links", self.web_door,
                            tip="For buttons and scripts that can only open a link. Always needs the password.")
        card.add(line("Address", held(self.address, self.copy)), line("Ask for a Password", self.use_password),
                 self.password_row, line("Port", self.port),
                 line("OBS-Style Connection", self.obs_door,
                      tip="Apps made for OBS (Streamer.bot, THSV StreamBridge) connect as they would to OBS"),
                 self.server_row, self.lan_row, self.web_row)
        for signal in (self.enabled.toggled, self.use_password.toggled, self.lan.toggled, self.obs_door.toggled,
                       self.web_door.toggled, self.port.valueChanged, self.password.textChanged):
            signal.connect(self._refresh)
        return card

    def set_expert(self, on: bool) -> None:
        """The server, LAN and web links are expert rows; one that's on is shown, never hidden while on."""
        self._expert = on
        self.server_row.setVisible(on)
        self.lan_row.setVisible(on or self.lan.isChecked())
        self.web_row.setVisible(on or self.web_door.isChecked())

    # Paired devices ----------------------------------------------------------------------

    def _pair_card(self) -> SetCard:
        """A 6-digit code for 2 minutes instead of the password, and the devices paired so far."""
        self.pair_button = _pill("Add", theme.SAVE_COLORS)
        self.pair_button.setIcon(icons.icon("plus", theme.PICK_TEXT if theme.mode_in_use == "light" else "#0c2b1a", 14))
        self.pair_button.setToolTip(tr("Pair a device"))
        self.pair_button.setAccessibleName(tr("Pair a device"))
        self.pair_button.clicked.connect(self._pair)
        card = SetCard("phone", "Paired Devices", "", self.pair_button)
        self.device_rows: list[OpenRow] = []
        inner = QWidget()
        across = QHBoxLayout(inner)
        across.setContentsMargins(0, 0, 0, 0)
        across.setSpacing(16)
        self.pair_code = QLabel()
        self.pair_code.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; {theme.MONO_CSS} font-size: 26px; font-weight: 700;"
                                     " letter-spacing: 3px; background: transparent;")
        self.pair_code.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        across.addWidget(self.pair_code)
        words = QVBoxLayout()
        words.setSpacing(1)
        self.pair_title, self.pair_note = QLabel(), QLabel()
        self.pair_title.setObjectName("cardRowName")
        self.pair_note.setObjectName("cardRowSub")
        for label in (self.pair_title, self.pair_note):
            label.setWordWrap(True)
            words.addWidget(label)
        across.addLayout(words, 1)
        self.pair_again = _pill("New Code")
        self.pair_again.clicked.connect(self._pair)
        across.addWidget(self.pair_again)
        self.pair_panel = Block(inner)
        self.pair_panel.hide()
        self.none_paired = line("None Yet")
        self.none_paired.label.setObjectName("cardRowSay")
        card.add(self.pair_panel, self.none_paired)
        self._pair_timer = QTimer(self, interval=1000)
        self._pair_timer.timeout.connect(self._pair_tick)
        self._paired_count = len(self._pairing.devices) if self._pairing else 0
        return card

    @property
    def _pairing(self):
        return getattr(self.server, "pairing", None)

    def _pair(self) -> None:
        if self._pairing is None:
            return
        if self._pairing.locked_seconds():
            self._pair_tick()
            return
        code = self._pairing.start()
        self._paired_count = len(self._pairing.devices)
        self.pair_code.setText(f"{code[:3]} {code[3:]}")
        self.pair_code.show()
        self.pair_title.setText(tr("Type it in the app"))
        self.pair_note.show()
        self.pair_panel.show()
        self._pair_timer.start()
        self._pair_tick()

    def _pair_tick(self) -> None:
        pairing = self._pairing
        if pairing is None:
            return
        if len(pairing.devices) > self._paired_count:  # an app used the code
            self._paired_count = len(pairing.devices)
            self._fill_devices()
            self._pair_done(tr("Paired with {name}", name=pairing.devices[-1].name))
            return
        locked = pairing.locked_seconds()
        if locked:
            self._pair_done(tr("Too many wrong codes · try again in {n} s", n=locked))
            return
        left = pairing.seconds_left()
        if not left:
            self._pair_done(tr("Code ran out"))
            return
        self.pair_note.setText(tr("Code works for {value}:{value2}", value=left // 60, value2=format(left % 60, '02d')))

    def _pair_done(self, note: str) -> None:
        """The code is gone: the line says why, and New Code makes another."""
        self._pair_timer.stop()
        self.pair_code.hide()
        self.pair_note.hide()
        self.pair_title.setText(note)
        self.pair_panel.show()

    def _here(self) -> set[str]:
        sessions = getattr(self.server, "sessions", None) or []
        sessions = list(sessions.values()) if isinstance(sessions, dict) else list(sessions)
        return {getattr(s, "key", "") for s in sessions}

    def _fill_devices(self) -> None:
        """A line for each paired device (made again only when the list changed), and how each is now."""
        pairing = self._pairing
        self.pair_button.setEnabled(pairing is not None)
        devices = sorted(pairing.devices, key=lambda d: d.name.lower()) if pairing else []
        if [d.id for d in devices] != self._devices_shown:
            self._devices_shown = [d.id for d in devices]
            _clear(self.pair_card, self.device_rows)
            self.device_rows = []
            for device in devices:
                row = OpenRow(device.name, _lead(_device_icon(device.name)))
                row.pressed.connect(lambda i=device.id, r=row: self._device_pressed(i, r))
                self.device_rows.append(row)
            self.pair_card.add(*self.device_rows)
            self.none_paired.setVisible(not devices)
            count = len(devices)
            self.pair_card.set_say("" if not count else tr("{n} paired", n=count))
        here = self._here()
        for row, device in zip(self.device_rows, devices, strict=True):
            on = device.key in here
            row.show_state(on, tr("Connected") if on else last_seen(getattr(device, "last_seen", "")) or tr("Not connected"))
            row.setToolTip(paired_on(device.added))

    def device_menu(self, device_id: str):
        from sprigcast.app.menu_look import V1Menu, danger

        menu = V1Menu("", self)
        device = next((d for d in self._pairing.devices if d.id == device_id), None) if self._pairing else None
        if device is None:
            return menu
        menu.heading(paired_on(device.added))
        action = menu.addAction(tt("Remove"), lambda: self._remove_device(device_id))
        action.setToolTip(tr("It can't connect any more (pair it again to bring it back)"))
        danger(action)
        return menu

    def _device_pressed(self, device_id: str, row: OpenRow) -> None:
        from PySide6.QtCore import QPoint

        menu = self.device_menu(device_id)
        menu.aboutToHide.connect(menu.deleteLater)
        menu.popup(row.mapToGlobal(QPoint(max(0, row.width() - menu.sizeHint().width()), row.height())))

    def _remove_device(self, device_id: str) -> None:
        pairing = self._pairing
        key = next((d.key for d in pairing.devices if d.id == device_id), "") if pairing else ""
        if pairing is not None and pairing.remove(device_id):
            self.server.drop_key(key)
            self._paired_count = len(self._pairing.devices)
            self._fill_devices()

    # What's connected now ----------------------------------------------------------------

    def _fill_connected(self) -> None:
        """The apps connected now (their lines are made again only when the list changed)."""
        apps = connected_apps(self.server)
        if apps == self._apps_shown:
            return
        self._apps_shown = apps
        _clear(self.connected_card, [r for r in self.connected_card.rows if r is not self.none_now])
        for name, how in apps:
            row = line("", say=tr(how))
            row.label.setText(name)  # (a paired app chose its own name)
            self.connected_card.add(row)
        self.none_now.setVisible(not apps)
        self.connected_card.set_say("" if not apps else tr("1 app") if len(apps) == 1 else tr("{n} apps", n=len(apps)))

    def _look(self) -> None:
        from sprigcast.app.settings_apps import app_state

        self._fill_connected()
        self._fill_devices()
        for key, row in self.apps.items():
            on, words = app_state(key, row.label.text(), self.server)
            row.show_state(on, words)

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        self._look()
        self._timer.start()

    def hideEvent(self, event) -> None:  # noqa: N802
        super().hideEvent(event)
        self._timer.stop()

    # Remote Control's words and saving -----------------------------------------------------

    def _reveal(self, on: bool) -> None:
        self.password.setEchoMode(QLineEdit.EchoMode.Normal if on else QLineEdit.EchoMode.Password)
        self.show_password.setText(tt("Hide") if on else tt("Show"))

    def connect_text(self) -> str:
        host = "127.0.0.1"
        lines = [f"Address: ws://{host}:{self.port.value()}{NATIVE_PATH}", f"Server: {host}", f"Port: {self.port.value()}"]
        lines.append(f"Password: {self.password.text()}" if self.use_password.isChecked() else "Password: none")
        if self.web_door.isChecked():
            lines.insert(1, f"Web links: http://{host}:{self.port.value()}/api")
        return "\n".join(lines)

    def status(self) -> str:
        """Whether apps can connect now, and how many are."""
        server = self.server
        if not self.enabled.isChecked():
            return tr("Off")
        if server is None or not server.listening:
            error = getattr(server, "error", "")
            return tr("Couldn't start: {error}. Try another port.", error=error) if error else \
                tr("Starts when you press Apply")
        count = len(server.sessions)
        # Whole sentences, so each language says it its own way (tester row 108: it stayed English)
        return tr("On · no apps connected") if count == 0 else tr("On · 1 app connected") if count == 1 else \
            tr("On · {count} apps connected", count=count)

    def _refresh(self, *_args) -> None:
        self.address.setText(f"127.0.0.1:{self.port.value()}")
        self.address.setToolTip(f"ws://127.0.0.1:{self.port.value()}{NATIVE_PATH}")
        on = self.enabled.isChecked()
        self.remote.hold(not on)
        self.password_row.setEnabled(on and self.use_password.isChecked())
        self.remote.set_say(self.status(), on and bool(getattr(self.server, "error", "")))
        self._look()

    def _copy(self) -> None:
        QGuiApplication.clipboard().setText(self.connect_text())
        self.copy.setText(tr("Copied"))
        QTimer.singleShot(1500, self.copy, lambda: self.copy.setText(tr("Copy")))  # not after Settings closes

    def apply(self) -> None:
        q = QSettings()
        q.setValue(ENABLED, self.enabled.isChecked())
        q.setValue(PORT, self.port.value())
        q.setValue(USE_PASSWORD, self.use_password.isChecked())
        password = self.password.text().strip() or new_password()
        save_secret(PASSWORD, password)  # encrypted for this Windows user
        if password != self._saved_password:  # apps on this PC get a new key with the new password
            q.remove(LOCAL_KEY)
            self._saved_password = password
        q.setValue(LAN, self.lan.isChecked())
        q.setValue(OBS_DOOR, self.obs_door.isChecked())
        q.setValue(WEB_DOOR, self.web_door.isChecked())
        QTimer.singleShot(0, self, self._refresh)  # the server restarts once Settings is applied


def _clear(card: SetCard, rows: list) -> None:
    for row in rows:
        card.rows.remove(row)
        card.rows_box.removeWidget(row)
        row.hide()
        row.deleteLater()


def _device_icon(name: str) -> str:
    low = name.lower()
    return "keyboard" if "deck" in low else "phone" if any(w in low for w in ("phone", "pixel", "galaxy", "companion", "ipad")) \
        else "link"
