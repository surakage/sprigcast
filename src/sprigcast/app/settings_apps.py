"""Settings → Connections → Apps: a card for each app people link most, with what's really known about it now.
Settings → Sound: a card for each page of the Sound window (Tools → Sound), so sound is still found here."""

from __future__ import annotations

from PySide6.QtCore import QSize, Qt, QTimer, Signal
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QVBoxLayout, QWidget

from sprigcast.app import icons, theme
from sprigcast.core.lang import tr, tt

LOOK_MS = 1500  # while the cards show, who's connected is read again this often (a few names in memory)


def known_apps() -> list[tuple[str, str, str]]:
    """(key, name, icon): the ones this system has. TikFinity's own app is Windows only."""
    from sprigcast.chat import tikfinity

    apps = [("streamdeck", "Stream Deck", "grip"), ("streambridge", "StreamBridge", "plug"),
            ("tikfinity", "TikFinity", "tiktok"), ("streamerbot", "Streamer.bot", "refresh")]
    return [app for app in apps if app[0] != "tikfinity" or tikfinity.SUPPORTED]


def app_state(key: str, name: str, server) -> tuple[bool, str]:
    """(connected, words). An app that connects the OBS way never says its name, so it's told apart from the others
    only as "an OBS-style app": never shown as this one when it can't be known."""
    from sprigcast.app.connections_page import OBS_STYLE, connected_apps

    now = connected_apps(server)
    said = [n for n, _how in now]
    if any(_same(name, n) for n in said):
        return True, tr("Connected")
    pairing = getattr(server, "pairing", None)
    if any(_same(name, d.name) for d in (pairing.devices if pairing is not None else [])):
        return False, tr("Paired, not connected now")
    if key in ("streambridge", "streamerbot") and any(how == OBS_STYLE for _n, how in now):
        return False, tr("An OBS-style app is connected")
    if key == "streamdeck" and "SprigCast app" in said:
        return False, tr("An app on this PC is connected")
    return False, tr("Not connected")


def _same(name: str, said: str) -> bool:
    def bare(text: str) -> str:
        return "".join(c for c in text.lower() if c.isalnum())

    return bare(name) in bare(said)


class AppCard(QFrame):
    clicked = Signal(str)

    def __init__(self, key: str, name: str, icon: str, parent: QWidget | None = None):
        super().__init__(parent)
        self.key, self.app = key, name
        self.setObjectName("placeCard")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        row = QHBoxLayout(self)
        row.setContentsMargins(14, 11, 14, 11)
        row.setSpacing(12)
        tile = QLabel()
        if icon == "tiktok":
            from sprigcast.app import platform_logos

            tile.setPixmap(platform_logos.tile("tiktok", 38))
        else:
            tile.setPixmap(icons.tile_icon(icon, size=38).pixmap(QSize(38, 38)))
        tile.setFixedSize(38, 38)
        row.addWidget(tile)
        words = QVBoxLayout()
        words.setSpacing(0)
        title, self.state = QLabel(name), QLabel()
        title.setObjectName("tileName")
        self.state.setObjectName("tileNote")
        self.state.setWordWrap(True)
        words.addWidget(title)
        words.addWidget(self.state)
        row.addLayout(words, 1)
        more = QLabel("›")
        more.setStyleSheet(f"color: {theme.LABEL}; font-size: 22px; font-weight: 800; background: transparent;")
        more.setFixedWidth(more.sizeHint().width())
        row.addWidget(more)

    def show_state(self, on: bool, words: str) -> None:
        words = tt(words)
        if self.state.text() == words:
            return
        self.state.setText(words)
        self.state.setProperty("good", "true" if on else "false")
        self.state.style().unpolish(self.state)
        self.state.style().polish(self.state)
        self.setAccessibleName(f"{self.app}, {words}")

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton and self.rect().contains(event.pos()):
            self.clicked.emit(self.key)

    def keyPressEvent(self, event) -> None:  # noqa: N802
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
            self.clicked.emit(self.key)
            return
        super().keyPressEvent(event)


class AppCards(QWidget):
    opened = Signal(str)

    def __init__(self, server=None, parent: QWidget | None = None):
        from sprigcast.app.settings_window import CardColumns

        super().__init__(parent)
        self.server = server
        from sprigcast.app.card import section_title
        from sprigcast.app.extension_card import ExtensionCard

        col = QVBoxLayout(self)
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(10)
        # (Settings 0.8, user OK 12-23) two groups: the apps on this computer, and what your viewers get
        col.addWidget(section_title("Apps on This Computer"))
        grid = CardColumns()
        self.cards = [AppCard(*app) for app in known_apps()]
        for card in self.cards:
            card.clicked.connect(self.opened)
            grid.add(card)
        col.addWidget(grid)
        col.addSpacing(8)
        col.addWidget(section_title("For Your Viewers"))
        self.extension_card = ExtensionCard()  # moved here from Remote Control: it pairs, it controls nothing
        self.extension_card.setTitle(tt("Twitch Extension"))
        col.addWidget(self.extension_card)
        col.addStretch(1)
        self._timer = QTimer(self, interval=LOOK_MS)
        self._timer.timeout.connect(self.refresh)
        self.refresh()

    def refresh(self) -> None:
        for card in self.cards:
            card.show_state(*app_state(card.key, card.app, self.server))

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        self.refresh()
        self._timer.start()

    def hideEvent(self, event) -> None:  # noqa: N802
        super().hideEvent(event)
        self._timer.stop()


SOUND_PAGES = (  # (the Sound window's page, its name, its icon there, what it holds)
    ("devices", "Devices", "mic", "Mic, desktop sound and push to talk"),
    ("split", "App Split", "appsound", "Apps in channels, each with its own volume"),
    ("loudness", "Loudness", "speaker", "How loud viewers hear you"),
    ("sounds", "All Sounds", "mixer", "Volume, balance and delay of every sound"),
    ("ducking", "Ducking", "chat", "Lower other sounds while you talk"),
    ("tracks", "Tracks", "layers", "What each recording track keeps"))


class SoundCards(QWidget):
    opened = Signal(str)

    def __init__(self, parent: QWidget | None = None):
        from sprigcast.app.settings_window import CardColumns

        super().__init__(parent)
        col = QVBoxLayout(self)
        col.setContentsMargins(0, 0, 0, 0)
        grid = CardColumns()
        self.cards = {}
        for key, name, icon, holds in SOUND_PAGES:
            card = self.cards[key] = AppCard(key, tt(name), icon)
            card.show_state(False, holds)
            card.clicked.connect(self.opened)
            grid.add(card)
        col.addWidget(grid)
        col.addStretch(1)
