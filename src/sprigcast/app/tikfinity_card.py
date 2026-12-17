"""Tools → TikFinity: TikTok chat and events through the TikFinity app (user 2026-12-16: "connection for it should be
in tools like the rest", "when enabled it unlocks the plugins when not it says to download tikfinity and show steps
how to set it up").

Off: what TikFinity is, a Get TikFinity button and the steps to set it up; TikTok plugins stay locked. On: what it
reads, whether it's linked now, and which plugins it unlocked. The switch, the port and how often likes count are all
it holds; the reader is chat/tikfinity.py. Once linked, Settings → Connections lists TikFinity under Connected now.
"""

from __future__ import annotations

from PySide6.QtCore import QSettings, Qt, QTimer, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QSpinBox, QVBoxLayout, QWidget

from sprigcast.app import theme
from sprigcast.app.badged import BadgedGroup
from sprigcast.app.card import CardDialog
from sprigcast.app.live_stage import Switch
from sprigcast.chat import tikfinity
from sprigcast.core.lang import tr, tt

LOOK_MS = 1000  # while the window is open, the badge looks at the link this often (one string compare)
STEPS = (
    "Download TikFinity from its website (Get TikFinity below) and install it. It is free.",
    "Open TikFinity, sign in and connect your TikTok username.",
    "Keep TikFinity open while you're live. It can stay minimized.",
    "Turn on the switch here. SprigCast reads TikFinity on this PC, nothing else to set.",
)


def status_words() -> tuple[str, str]:
    """(badge, line) for the link as it is now."""
    if not tikfinity.enabled():
        return "Off", ""
    state = tikfinity.STATUS[0]
    if state == "live":
        return "Connected", tr("Reading your TikTok LIVE from TikFinity.")
    if state.startswith("waiting"):
        return "Connected", tr("Linked to TikFinity. Your TikTok LIVE ended; it picks up when you go live again.")
    if state.startswith("offline"):
        return "Not connected", tr("TikFinity isn't open on this PC. Open it and SprigCast links on its own.")
    if state == "connecting":
        return "Connecting", ""
    return "On", tr("Links once the Chat panel or a TikTok plugin is in use.")


_UNLOCKED: list[str] = []


def unlocked() -> list[str]:
    """The store plugins that read TikTok (their PLUGIN "platforms" lists it), A-Z. The store's headers are read once."""
    if not _UNLOCKED:
        from sprigcast import plugin_store

        try:
            _UNLOCKED.extend(sorted(p.name for p in plugin_store.catalog() if "tiktok" in p.platforms))
        except Exception:  # noqa: BLE001 (the store can't be read: say nothing rather than something wrong)
            return []
    return list(_UNLOCKED)


class TikFinityCard(BadgedGroup):
    def __init__(self, parent: QWidget | None = None):
        super().__init__(tt("TikTok Through TikFinity"), "", theme.SELECT_TEXT, parent)
        box = QVBoxLayout(self)
        box.setSpacing(12)
        self.switch = Switch()
        self.switch.setAccessibleName(tr("Read TikTok through TikFinity"))
        self.switch.setChecked(tikfinity.enabled())
        self.switch.toggled.connect(self._switched)
        self.set_corner(self.switch)

        self.about = QLabel()
        self.about.setWordWrap(True)
        self.about.setStyleSheet(f"color: {theme.TEXT}")
        box.addWidget(self.about)

        # Off: how to set it up
        self.setup = QWidget()
        steps = QVBoxLayout(self.setup)
        steps.setContentsMargins(0, 0, 0, 0)
        steps.setSpacing(8)
        for n, step in enumerate(STEPS, 1):
            line = QLabel(f"<b>{n}.</b>&nbsp; {tr(step)}")
            line.setWordWrap(True)
            line.setStyleSheet(f"color: {theme.TEXT_BRIGHT}")
            steps.addWidget(line)
        get = QPushButton(tt("Get TikFinity"))
        get.setStyleSheet(theme.PILL_STYLE)
        get.setCursor(Qt.CursorShape.PointingHandCursor)
        get.setToolTip(tikfinity.DOWNLOAD)
        get.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(tikfinity.DOWNLOAD)))
        row = QHBoxLayout()
        row.addWidget(get)
        row.addStretch(1)
        steps.addLayout(row)
        box.addWidget(self.setup)

        # On: what it unlocked, and its two settings
        self.plugins = QLabel()
        self.plugins.setWordWrap(True)
        self.plugins.setStyleSheet(f"color: {theme.TEXT}")
        box.addWidget(self.plugins)
        self.line = QLabel()
        self.line.setWordWrap(True)
        self.line.setStyleSheet(f"color: {theme.MUTED}")
        box.addWidget(self.line)

        settings = QSettings()
        self.port = QSpinBox()
        self.port.setRange(1024, 65535)
        self.port.setValue(int(settings.value(tikfinity.PORT_SETTING, tikfinity.PORT) or tikfinity.PORT))
        self.port.setToolTip(tr("TikFinity's port (21213 unless you changed it in TikFinity)"))
        self.port.valueChanged.connect(self._port_changed)
        self.likes = QSpinBox()
        self.likes.setRange(10, 100_000)
        self.likes.setSingleStep(50)
        self.likes.setValue(tikfinity.like_step())
        self.likes.setToolTip(tr("A Likes alert each time your LIVE passes this many more likes"))
        self.likes.valueChanged.connect(lambda v: QSettings().setValue(tikfinity.LIKE_STEP_SETTING, int(v)))
        form = QHBoxLayout()
        form.setSpacing(10)
        for name, field in (("Port", self.port), ("Likes Every", self.likes)):
            label = QLabel(tt(name))
            label.setStyleSheet(f"color: {theme.TEXT}")
            form.addWidget(label)
            form.addWidget(field)
            form.addSpacing(8)
        form.addStretch(1)
        self.options = QWidget()
        self.options.setLayout(form)
        form.setContentsMargins(0, 0, 0, 0)
        box.addWidget(self.options)

        self._look = QTimer(self, interval=LOOK_MS)
        self._look.timeout.connect(self.refresh)
        self.refresh()

    def refresh(self) -> None:
        on = tikfinity.enabled()
        if self.switch.isChecked() != on:
            self.switch.blockSignals(True)
            self.switch.setChecked(on)
            self.switch.blockSignals(False)
        badge, line = status_words()
        self.set_badge(badge)
        self.about.setText(tr(
            "SprigCast reads your TikTok LIVE chat, gifts, follows, subs, shares and likes from TikFinity on this PC."
            " Read only: nothing is sent to TikTok." if on else
            "Get TikTok chat, gifts, follows, subs, shares and likes in SprigCast through the free TikFinity app."
            " TikTok plugins unlock once this is on."))
        self.setup.setVisible(not on)
        names = unlocked()
        self.plugins.setText(tr("Unlocked for TikTok: {names}.", names=", ".join(names)) if on and names else "")
        self.plugins.setVisible(on and bool(names))
        self.line.setText(line)
        self.line.setVisible(bool(line))
        self.options.setVisible(on)

    def _switched(self, on: bool) -> None:
        tikfinity.set_enabled(on)
        self.refresh()

    def _port_changed(self, value: int) -> None:
        QSettings().setValue(tikfinity.PORT_SETTING, int(value))
        if tikfinity.enabled():  # link again on the new port
            tikfinity.set_enabled(False)
            tikfinity.set_enabled(True)

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        self.refresh()
        self._look.start()

    def hideEvent(self, event) -> None:  # noqa: N802
        super().hideEvent(event)
        self._look.stop()


class TikFinityWindow(CardDialog):
    """Tools → TikFinity: the card on its own, left open beside the app while TikFinity is set up."""

    def __init__(self, parent: QWidget | None = None):
        super().__init__(tt("TikFinity"), parent, width=580)
        self.add_close()
        self.card = TikFinityCard()
        self.body.addWidget(self.card)


def open_tikfinity(window) -> TikFinityWindow:
    card = getattr(window, "_tikfinity_window", None)
    if card is None:
        card = window._tikfinity_window = TikFinityWindow(window)
    card.card.refresh()
    card.show()
    card.raise_()
    card.activateWindow()
    return card
