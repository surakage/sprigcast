"""Settings → Connections: let Streamer.bot, Stream Deck and other apps control SprigCast, and pair the SprigCast
Twitch extension (extension_card.py).

The server speaks OBS's WebSocket (version 5), so in those apps you add SprigCast as if it were OBS:
host 127.0.0.1, this port and this password.
"""

from __future__ import annotations

from PySide6.QtCore import QSettings, Qt, QTimer
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import (
    QCheckBox,
    QFormLayout,
    QFrame,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from sprigcast.app import theme
from sprigcast.app.badged import BadgedGroup
from sprigcast.app.live_stage import Switch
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
from sprigcast.control.protocol import new_password
from sprigcast.core.lang import tr, tt

FIELD_H = 38  # server, port and password share one height
GAP = 16  # between the cards
RIGHT_LEAST = 320  # Connected Now and Paired Devices: below this beside Remote Control, they go under it


def page_style() -> str:
    """One sheet for the page: the address box, the fields with their names above, and the app rows."""
    t = theme
    return (
        f"QFrame#connAddress {{ background: {t.RAISED}; border: 1px solid {t.SECTION_EDGE}; border-radius: 12px; }}"
        f"QLabel#connUrl {{ color: {t.TEXT_BRIGHT}; {t.MONO_CSS}"
        f" font-size: 14px; font-weight: 700; }}"
        f"QLabel#fieldName {{ color: {t.LABEL}; font-size: 12px; }}"
        f"QSpinBox::up-button, QSpinBox::down-button {{ width: 0px; border: none; }}"
        f"QLabel#appTile {{ background: {t.RAISED}; color: {t.ACCENT}; border-radius: 8px; font-size: 11px;"
        f" font-weight: 700; }}"
        f"QLabel#appName {{ color: {t.TEXT_BRIGHT}; font-size: 14px; font-weight: 600; }}"
        f"QLabel#appNote {{ color: {t.TEXT}; }}"
        f"QLabel#appOn {{ color: {t.ACCENT}; font-weight: 600; }}"
        f"QFrame#appLine {{ background: {t.SECTION_EDGE}; border: none; max-height: 1px; min-height: 1px; }}"
        f"QFrame#appRow {{ background: {t.RAISED}; border: 1px solid {t.SECTION_EDGE}; border-radius: 10px; }}"
        f"QLabel#appDot {{ background: {t.ACCENT}; border-radius: 4px; }}"
        f"QFrame#pairPanel {{ background: {_tint(t.ACCENT, 0.14)}; border: 1px solid {t.ACCENT}; border-radius: 12px; }}"
        f"QLabel#pairCode {{ color: {t.TEXT_BRIGHT}; {t.MONO_CSS} font-size: 26px; font-weight: 700;"
        f" letter-spacing: 4px; }}"
        f"QLabel#pairTitle {{ color: {t.TEXT_BRIGHT}; font-weight: 600; }}"
        f"QLabel#pairNote {{ color: {t.TEXT}; }}"
        f"QLabel#formName {{ color: {t.TEXT_BRIGHT}; }}"
    )


def _tint(colour: str, amount: float) -> str:
    """The accent faintly over the card, so the code panel reads green in both looks (light: never dark green)."""
    from PySide6.QtGui import QColor

    c = QColor(colour)
    return f"rgba({c.red()}, {c.green()}, {c.blue()}, {round(amount * 255)})"


def _stacked(name: str, field) -> QVBoxLayout:
    """A small name over its field, so the parts of one address read left to right."""
    col = QVBoxLayout()
    col.setSpacing(6)
    label = QLabel(tr(name))
    label.setObjectName("fieldName")
    col.addWidget(label)
    if isinstance(field, QWidget):
        col.addWidget(field)
    else:
        col.addLayout(field)
    return col


def _pill(text: str) -> QPushButton:
    button = QPushButton(tt(text))
    button.setStyleSheet(theme.PILL_STYLE)
    button.setCursor(Qt.CursorShape.PointingHandCursor)
    button.setMinimumWidth(78)
    return button


OBS_STYLE = "OBS-style connection"


def initials(name: str) -> str:
    """Two letters for an app's little tile: "Stream Deck" SD, "StreamBridge" SB, "phone" PH."""
    import re

    words = re.findall(r"[A-Za-z0-9]+", name)
    if len(words) >= 2:
        return (words[0][0] + words[1][0]).upper()
    word = words[0] if words else "?"
    humps = re.findall(r"[A-Z]", word[1:])
    return (word[0] + (humps[0] if humps else word[1:2])).upper()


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


def _app_row(name: str, note: str, *right: QWidget, dot: bool = False) -> QWidget:
    """One app on a rounded line (V1 mockup 38): a green dot when it's connected now, its name, then a small note
    beside it ("OBS-style connection", "Paired Nov 18")."""
    row = QFrame()
    row.setObjectName("appRow")
    line = QHBoxLayout(row)
    line.setContentsMargins(14, 8, 10, 8)
    line.setSpacing(10)
    if dot:
        mark = QLabel()
        mark.setObjectName("appDot")
        mark.setFixedSize(8, 8)
        line.addWidget(mark, 0, Qt.AlignmentFlag.AlignVCenter)
    title = QLabel(name)
    title.setObjectName("appName")
    title.setTextFormat(Qt.TextFormat.PlainText)  # a paired app chose its own name
    line.addWidget(title, 0, Qt.AlignmentFlag.AlignVCenter)
    small = QLabel(tr(note))
    small.setObjectName("appNote")
    small.setMinimumWidth(0)
    line.addWidget(small, 1, Qt.AlignmentFlag.AlignVCenter)
    for widget in right:
        line.addWidget(widget, 0, Qt.AlignmentFlag.AlignVCenter)
    return row


def _connected() -> QLabel:
    label = QLabel(tr("\u25cf  Connected"))
    label.setObjectName("appOn")
    return label


def _line() -> QWidget:
    """The gap between two rows (each row is its own rounded line now)."""
    gap = QWidget()
    gap.setFixedHeight(8)
    return gap


def _empty(rows: QVBoxLayout) -> None:
    while rows.count():
        item = rows.takeAt(0)
        if item.widget() is not None:
            item.widget().deleteLater()


def paired_on(added: str) -> str:
    """"Paired Nov 18" from the day it was saved (YYYY-MM-DD); as saved if it's anything else."""
    from datetime import date

    try:
        day = date.fromisoformat(added)
    except ValueError:
        return f"Paired {added}".strip()
    return f"Paired {day.strftime('%b')} {day.day}"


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
        ago = "just now"
    elif seconds < 3600:
        ago = f"{int(seconds // 60)} min ago"
    elif seconds < 86400:
        ago = f"{int(seconds // 3600)} h ago"
    elif seconds < 2 * 86400:
        ago = "yesterday"
    else:
        local = when.astimezone()
        ago = f"{local.strftime('%b')} {local.day}"
        if local.year != now.astimezone().year:
            ago += f", {local.year}"
    return f"Last seen {ago}"


class ConnectionsPage(QWidget):
    def __init__(self, server=None, parent: QWidget | None = None):
        super().__init__(parent)
        self.server = server
        s = saved_settings()

        self.setStyleSheet(page_style())
        self._seen_timer = QTimer(self, interval=SEEN_MS)
        self._seen_timer.timeout.connect(self._seen_tick)
        main = self.remote = BadgedGroup(tt("Remote control"), "", theme.SELECT_TEXT)
        self.status = main.badge  # "On · 2 apps connected", left of the switch in the title
        box = QVBoxLayout(main)
        box.setSpacing(14)
        self.enabled = Switch()  # a whole feature on or off: a switch, at the right of the title (mockup 38)
        self.enabled.setChecked(s["enabled"])
        self.enabled.setToolTip(tr("Let apps control SprigCast: stream tools, control decks and bots can switch"
                                   " blooms, mute sounds and go live"))
        self.enabled.setAccessibleName(tr("Let apps control SprigCast"))
        main.set_corner(self.enabled)

        # The address apps type in, then the server, port and password that make it up.
        block = self.block = QWidget()
        bl = QVBoxLayout(block)
        bl.setContentsMargins(0, 0, 0, 0)
        bl.setSpacing(14)
        address = QFrame()
        address.setObjectName("connAddress")
        top = QHBoxLayout(address)
        top.setContentsMargins(14, 6, 8, 6)
        top.setSpacing(10)
        self.dot = QLabel()
        self.dot.setFixedSize(8, 8)
        top.addWidget(self.dot, 0, Qt.AlignmentFlag.AlignVCenter)
        self.address = QLabel()
        self.address.setObjectName("connUrl")
        self.address.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.address.setMinimumWidth(0)
        top.addWidget(self.address, 1)
        self.copy = _pill(tr("Copy"))
        self.copy.setToolTip(tr("Copy the address, port and password for the app you're connecting"))
        self.copy.clicked.connect(self._copy)
        top.addWidget(self.copy)
        bl.addWidget(address)

        self.port = QSpinBox()
        self.port.setRange(1024, 65535)
        self.port.setFixedHeight(FIELD_H)
        self.port.setValue(s["port"])
        self.password = QLineEdit(s["password"])
        self.password.setEchoMode(QLineEdit.EchoMode.Password)
        self.password.setCursorPosition(0)  # a long one starts at its start, not scrolled to its end
        self.password.setFixedHeight(FIELD_H)
        self.show_password = _pill(tr("Show"))
        self.show_password.setCheckable(True)
        self.show_password.toggled.connect(self._reveal)
        self.new_password = _pill(tr("New"))
        self.new_password.setToolTip(tr("Make a new password (apps using the old one need the new one)"))
        self.new_password.clicked.connect(lambda: self.password.setText(new_password()))
        server_box = QLineEdit("127.0.0.1")
        server_box.setReadOnly(True)
        server_box.setFixedHeight(FIELD_H)
        # Each box as wide as what it holds (user 2026-12-03): the address, five numbers, the password.
        from sprigcast.app.card import FIELD_SIDES, _metrics, snug_number

        server_box.setFixedWidth(_metrics(server_box).horizontalAdvance("127.0.0.1") + FIELD_SIDES + 6)
        snug_number(self.port, "65535", least=0)
        self._fit_password()
        self.password.textChanged.connect(self._fit_password)
        form = QFormLayout()  # names on the left, boxes at their own width (user 2026-12-02: not stretched)
        form.setLabelAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        form.setFormAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
        form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.FieldsStayAtSizeHint)
        form.setHorizontalSpacing(24)
        form.setVerticalSpacing(12)
        pw = QHBoxLayout()
        pw.setSpacing(8)
        pw.addWidget(self.password)
        pw.addWidget(self.show_password)
        pw.addWidget(self.new_password)
        pw.addStretch(1)
        for name, field in (("Server", server_box), ("Port", self.port), ("Password", pw)):
            label = QLabel(tt(name))
            label.setObjectName("formName")
            form.addRow(label, field)
        bl.addLayout(form)
        self.use_password = QCheckBox(tt("Ask for a password"))
        self.use_password.setChecked(s["use_password"])
        bl.addWidget(self.use_password)
        self.obs_door = QCheckBox(tt("OBS-style connection"))
        self.obs_door.setToolTip(tr("Apps made for OBS (Streamer.bot, THSV StreamBridge) connect as they would to OBS"))
        self.obs_door.setChecked(s["obs_door"])
        bl.addWidget(self.obs_door)
        self.lan = QCheckBox(tt("Let phones and other computers on my network connect"))
        self.lan.setToolTip(tr("Only needed when the app runs on another device. Keep a password on."))
        self.lan.setChecked(s["lan"])
        bl.addWidget(self.lan)
        self.web_door = QCheckBox(tt("Allow web links"))
        self.web_door.setToolTip(tr("For buttons and scripts that can only open a link. Always needs the password."))
        self.web_door.setChecked(s["web_door"])
        bl.addWidget(self.web_door)
        box.addWidget(block)
        box.addStretch(1)
        self.use_password.toggled.connect(lambda on: [w.setEnabled(on) for w in (self.password, self.show_password, self.new_password)])
        self.use_password.toggled.emit(self.use_password.isChecked())
        self.enabled.toggled.connect(block.setEnabled)
        block.setEnabled(self.enabled.isChecked())

        now = self.connected_card = QGroupBox(tt("Connected now"))
        now_box = QVBoxLayout(now)
        self.connected_rows = QVBoxLayout()
        self.connected_rows.setSpacing(0)
        now_box.addLayout(self.connected_rows)
        now_box.addStretch(1)
        self._apps_shown: list | None = None

        pair_card = self._pair_card()
        from sprigcast.app.extension_card import ExtensionCard

        self.extension_card = ExtensionCard()
        for signal in (self.enabled.toggled, self.use_password.toggled, self.lan.toggled, self.obs_door.toggled,
                       self.web_door.toggled):
            signal.connect(self._refresh)
        self.port.valueChanged.connect(self._refresh)
        self.password.textChanged.connect(self._refresh)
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

        # Remote Control on the left; what's connected and the paired devices stacked on the right (mockup 38),
        # the Twitch extension under them across the page. A narrow window puts them under each other.
        self.grid = QGridLayout(self)
        self.grid.setContentsMargins(0, 0, 0, 0)
        self.grid.setHorizontalSpacing(GAP)
        self.grid.setVerticalSpacing(GAP)
        self._cards = (main, now, pair_card, self.extension_card)
        from PySide6.QtWidgets import QSizePolicy

        for card in self._cards:  # the page takes the window's width; _lay_out picks one or two columns for it
            card.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self._columns = 0
        self._lay_out(2)
        self._saved_password = s["password"]
        self._refresh()
        self.set_expert(False)

    def _lay_out(self, columns: int) -> None:
        if columns == self._columns:
            return
        self._columns = columns
        main, now, pair, extension = self._cards
        for card in self._cards:
            self.grid.removeWidget(card)
        if columns == 2:
            self.grid.addWidget(main, 0, 0, 2, 1)
            self.grid.addWidget(now, 0, 1)
            self.grid.addWidget(pair, 1, 1)
            self.grid.addWidget(extension, 2, 0, 1, 2)
            self.grid.setColumnStretch(0, 11)
            self.grid.setColumnStretch(1, 9)
            self.grid.setRowStretch(0, 0)
            self.grid.setRowStretch(1, 1)
            self.grid.setRowStretch(2, 0)
            self.grid.setRowStretch(3, 0)
        else:
            for row, card in enumerate(self._cards):
                self.grid.addWidget(card, row, 0, 1, 2)
            self.grid.setRowStretch(1, 0)
            self.grid.setRowStretch(2, 0)
            self.grid.setRowStretch(3, 0)

    def _right_need(self) -> int:
        """Connected Now and Paired Devices at their full width: a device row never cuts its name or Remove."""
        now, pair = self._cards[1:3]
        return max(RIGHT_LEAST, now.sizeHint().width(), pair.sizeHint().width())

    def two_columns_fit(self, width: int) -> bool:
        return width >= self._cards[0].minimumSizeHint().width() + GAP + self._right_need()

    def minimumSizeHint(self):  # noqa: N802
        from PySide6.QtCore import QSize

        least = max(card.minimumSizeHint().width() for card in self._cards)
        return QSize(least, super().minimumSizeHint().height())

    def resizeEvent(self, event) -> None:  # noqa: N802
        two = self.two_columns_fit(event.size().width())
        self._lay_out(2 if two else 1)
        self.grid.setColumnMinimumWidth(0, self._cards[0].minimumSizeHint().width() if two else 0)
        self.grid.setColumnMinimumWidth(1, self._right_need() if two else 0)
        super().resizeEvent(event)

    def set_expert(self, on: bool) -> None:
        """LAN and web links are expert rows, unless one is already on (then it's shown, never hidden while on)."""
        self.lan.setVisible(on or self.lan.isChecked())
        self.web_door.setVisible(on or self.web_door.isChecked())

    # Pair a device ---------------------------------------------------------------------

    def _pair_card(self) -> QFrame:
        """Pair a device: a 6-digit code for 2 minutes instead of the password, and the devices paired so far.
        The + in the title makes a code; the code shows in its own panel under the devices (mockup 39)."""
        from PySide6.QtCore import QSize

        from sprigcast.app import icons
        from sprigcast.app.live_stage import ADD_TILE

        card = BadgedGroup(tt("Paired devices"), "")
        box = QVBoxLayout(card)
        box.setSpacing(12)
        self.pair_button = QPushButton()
        self.pair_button.setObjectName("pairAdd")
        self.pair_button.setIcon(icons.tile_icon("add", theme.TOOL_TILES["add"], ADD_TILE))
        self.pair_button.setIconSize(QSize(ADD_TILE, ADD_TILE))
        self.pair_button.setFixedSize(ADD_TILE + 4, ADD_TILE + 4)
        self.pair_button.setStyleSheet("QPushButton#pairAdd { background: transparent; border: none; padding: 0; }")
        self.pair_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.pair_button.setToolTip(tr("Pair a device"))
        self.pair_button.setAccessibleName(tr("Pair a device"))
        self.pair_button.clicked.connect(self._pair)
        card.set_corner(self.pair_button)
        self.device_rows = QVBoxLayout()
        self.device_rows.setSpacing(0)
        box.addLayout(self.device_rows)

        panel = self.pair_panel = QFrame()
        panel.setObjectName("pairPanel")
        line = QHBoxLayout(panel)
        line.setContentsMargins(18, 10, 12, 10)
        line.setSpacing(18)
        self.pair_code = QLabel()
        self.pair_code.setObjectName("pairCode")
        self.pair_code.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.pair_code.hide()
        line.addWidget(self.pair_code, 0, Qt.AlignmentFlag.AlignVCenter)
        words = QVBoxLayout()
        words.setSpacing(2)
        self.pair_title = QLabel(tr("Type it in the app"))
        self.pair_title.setObjectName("pairTitle")
        self.pair_title.setWordWrap(True)
        words.addWidget(self.pair_title)
        self.pair_note = QLabel()
        self.pair_note.setObjectName("pairNote")
        self.pair_note.setWordWrap(True)
        words.addWidget(self.pair_note)
        line.addLayout(words, 1)
        self.pair_again = _pill(tr("New code"))
        self.pair_again.clicked.connect(self._pair)
        line.addWidget(self.pair_again, 0, Qt.AlignmentFlag.AlignVCenter)
        panel.hide()
        box.addWidget(panel)
        self._pair_timer = QTimer(self, interval=1000)
        self._pair_timer.timeout.connect(self._pair_tick)
        self._paired_count = len(self._pairing.devices) if self._pairing else 0
        self._fill_devices()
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
        self.pair_code.setText(tr("{value} {value2}", value=code[:3], value2=code[3:]))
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
            self._pair_done(f"Paired with {pairing.devices[-1].name}")
            return
        locked = pairing.locked_seconds()
        if locked:
            self._pair_done(f"Too many wrong codes · try again in {locked} s")
            return
        left = pairing.seconds_left()
        if not left:
            self._pair_done("Code ran out")
            return
        self.pair_note.setText(tr("Code works for {value}:{value2}", value=left // 60, value2=format(left % 60, '02d')))

    def _pair_done(self, note: str) -> None:
        """The code is gone: the panel says why, and New Code makes another."""
        self._pair_timer.stop()
        self.pair_code.hide()
        self.pair_note.hide()
        self.pair_title.setText(tr(note))
        self.pair_panel.show()

    def _fill_devices(self) -> None:
        _empty(self.device_rows)
        self._seen_labels: dict[str, QLabel] = {}
        pairing = self._pairing
        self.pair_button.setEnabled(pairing is not None)
        devices = sorted(pairing.devices, key=lambda d: d.name.lower()) if pairing else []
        if not devices:
            none = QLabel(tr("None yet"))
            none.setStyleSheet(f"color: {theme.TEXT}")
            self.device_rows.addWidget(none)
        sessions = getattr(self.server, "sessions", None) or []
        sessions = list(sessions.values()) if isinstance(sessions, dict) else list(sessions)
        here = {getattr(s, "key", "") for s in sessions}
        for at, device in enumerate(devices):
            if at:
                self.device_rows.addWidget(_line())
            remove = _pill(tr("Remove"))
            remove.setStyleSheet(theme.REMOVE_PILL)  # (user 2026-12-02: Remove buttons are red)
            remove.setToolTip(tr("It can't connect any more (pair it again to bring it back)"))
            remove.clicked.connect(lambda _=False, d=device.id: self._remove_device(d))
            if device.key in here:
                right = [_connected(), remove]
            else:
                seen = QLabel(last_seen(getattr(device, "last_seen", "")))
                seen.setObjectName("appNote")
                self._seen_labels[device.id] = seen
                right = [seen, remove]
            self.device_rows.addWidget(_app_row(device.name, paired_on(device.added), *right, dot=device.key in here))

    def _seen_tick(self) -> None:
        """"Last seen 2 min ago" moves on (the server keeps each device's last_seen current, and tells nobody)."""
        self._fill_connected()  # TikFinity linking or dropping tells nobody either
        pairing = self._pairing
        for device in (pairing.devices if pairing else []):
            label = self._seen_labels.get(device.id)
            if label is not None:
                label.setText(last_seen(getattr(device, "last_seen", "")))

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        self._seen_tick()
        self._seen_timer.start()

    def hideEvent(self, event) -> None:  # noqa: N802
        super().hideEvent(event)
        self._seen_timer.stop()

    def _fill_connected(self) -> None:
        """The apps connected now (made again only when the list changed)."""
        apps = connected_apps(self.server)
        if apps == self._apps_shown:
            return
        paired_before = {a for a in (self._apps_shown or []) if a[1] == "Paired device"}
        self._apps_shown = apps
        _empty(self.connected_rows)
        if not apps:
            none = QLabel(tr("No apps yet"))
            none.setStyleSheet(f"color: {theme.TEXT}")
            self.connected_rows.addWidget(none)
        for at, (name, note) in enumerate(apps):
            if at:
                self.connected_rows.addWidget(_line())
            self.connected_rows.addWidget(_app_row(name, note, dot=True))
        if {a for a in apps if a[1] == "Paired device"} != paired_before:
            self._fill_devices()  # its row says Connected

    def _remove_device(self, device_id: str) -> None:
        pairing = self._pairing
        key = next((d.key for d in pairing.devices if d.id == device_id), "") if pairing else ""
        if pairing is not None and pairing.remove(device_id):
            self.server.drop_key(key)
            self._paired_count = len(self._pairing.devices)
            self._fill_devices()

    def _fit_password(self, *_args) -> None:
        """As wide as the password, shown or hidden (its dots are wider than letters), never cut short."""
        from sprigcast.app.card import FIELD_SIDES, _metrics

        metrics = _metrics(self.password)
        text = self.password.text() or "x" * 16
        dots = metrics.horizontalAdvance("\u25cf" * len(text))
        self.password.setFixedWidth(max(metrics.horizontalAdvance(text), dots) + FIELD_SIDES + 8)

    def _reveal(self, on: bool) -> None:
        self.password.setEchoMode(QLineEdit.EchoMode.Normal if on else QLineEdit.EchoMode.Password)
        self.show_password.setText("Hide" if on else "Show")

    def connect_text(self) -> str:
        host = "127.0.0.1"
        lines = [f"Address: ws://{host}:{self.port.value()}{NATIVE_PATH}", f"Server: {host}", f"Port: {self.port.value()}"]
        lines.append(f"Password: {self.password.text()}" if self.use_password.isChecked() else "Password: none")
        if self.web_door.isChecked():
            lines.insert(1, f"Web links: http://{host}:{self.port.value()}/api")
        return "\n".join(lines)

    def _refresh(self, *_args) -> None:
        self.address.setText(tr("ws://127.0.0.1:{value}{NATIVE_PATH}", value=self.port.value(), NATIVE_PATH=NATIVE_PATH))
        server = self.server
        on = self.enabled.isChecked() and server is not None and server.listening
        self.dot.setStyleSheet(f"background: {theme.ACCENT if on else theme.MUTED}; border-radius: 4px;")
        if not self.enabled.isChecked():
            text = "Off"
        elif server is None or not server.listening:
            error = getattr(server, "error", "")
            text = tr("Couldn't start: {error}. Try another port.", error=error) if error else "Starts when you press Apply"
        else:
            count = len(server.sessions)
            # Whole sentences, so each language says it its own way (tester row 108: it stayed English)
            text = (tr("On · no apps connected") if count == 0 else tr("On · 1 app connected") if count == 1
                    else tr("On · {count} apps connected", count=count))
        self.remote.set_badge(text)
        self._fill_connected()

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
