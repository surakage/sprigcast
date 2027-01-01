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
from sprigcast.chat import tikfinity, tikfinity_send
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


SEND_STEPS = (
    "In TikFinity's Chatbot page, turn on Enable the Chatbot and Allow Streamer.bot to push messages to TikFinity.",
    "In TikFinity's Setup, leave the Streamer.bot Connection on 127.0.0.1 and the port below (8080 unless changed).",
    "Close Streamer.bot if it's open: SprigCast answers TikFinity in its place.",
    "Keep a Streamer.bot action on TikFinity's chat or alert events (any action). TikFinity links to SprigCast "
    "the first time one runs, so the link comes back by itself with the first TikTok chat of a LIVE.",
)


def send_words() -> str:
    """One line on writing in TikTok chat, as it is now."""
    if not tikfinity_send.wanted():
        return tr("Off: commands and timed messages skip TikTok.")
    state = tikfinity_send.STATUS[0]
    if state == "connected":
        return tr("TikFinity is linked. Commands and timed messages can answer in TikTok chat.")
    if state == "waiting":
        return tr("Waiting for TikFinity. While you're live it links by itself with the first TikTok chat or alert "
                  "(replies wait for it). Off-air, click Test Connection in TikFinity's Streamer.bot setup.")
    if state.startswith("error"):
        return tr("Port {port} is taken, so SprigCast can't answer TikFinity. Close Streamer.bot or pick another port "
                  "here and in TikFinity.", port=tikfinity_send.port())
    return ""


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

        # On: writing in TikTok chat (its own switch: it takes Streamer.bot's port)
        self.send = QWidget()
        send = QVBoxLayout(self.send)
        send.setContentsMargins(0, 4, 0, 0)
        send.setSpacing(8)
        top = QHBoxLayout()
        title = QLabel(tt("Send TikTok Chat"))
        title.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; font-weight: 600;")
        top.addWidget(title)
        top.addStretch(1)
        self.send_switch = Switch()
        self.send_switch.setAccessibleName(tr("Send TikTok chat through TikFinity"))
        self.send_switch.setChecked(tikfinity_send.wanted())
        self.send_switch.toggled.connect(self._send_switched)
        top.addWidget(self.send_switch)
        send.addLayout(top)
        about = QLabel(tr("Lets the Chat Bot's commands and timed messages answer in TikTok chat, posted by TikFinity's "
                          "chatbot. Each line fits TikTok's {limit} characters, at most {count} every {secs} seconds.",
                          limit=tikfinity_send.TEXT_MAX, count=tikfinity_send.RATE_COUNT,
                          secs=int(tikfinity_send.RATE_S)))
        about.setWordWrap(True)
        about.setStyleSheet(f"color: {theme.TEXT}")
        send.addWidget(about)
        self.send_steps = QWidget()
        lines = QVBoxLayout(self.send_steps)
        lines.setContentsMargins(0, 0, 0, 0)
        lines.setSpacing(6)
        for n, step in enumerate(SEND_STEPS, 1):
            line = QLabel(f"<b>{n}.</b>&nbsp; {tr(step)}")
            line.setWordWrap(True)
            line.setStyleSheet(f"color: {theme.TEXT_BRIGHT}")
            lines.addWidget(line)
        send.addWidget(self.send_steps)
        self.send_line = QLabel()
        self.send_line.setWordWrap(True)
        self.send_line.setStyleSheet(f"color: {theme.MUTED}")
        send.addWidget(self.send_line)
        port_row = QHBoxLayout()
        label = QLabel(tt("Streamer.bot Port"))
        label.setStyleSheet(f"color: {theme.TEXT}")
        port_row.addWidget(label)
        self.send_port = QSpinBox()
        self.send_port.setRange(1024, 65535)
        self.send_port.setValue(tikfinity_send.port())
        self.send_port.setToolTip(tr("The port in TikFinity's Streamer.bot Connection (8080 unless you changed it)"))
        self.send_port.editingFinished.connect(lambda: tikfinity_send.set_port(self.send_port.value()))
        port_row.addWidget(self.send_port)
        port_row.addStretch(1)
        send.addLayout(port_row)
        box.addWidget(self.send)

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
            if on else
            "Get TikTok chat, gifts, follows, subs, shares and likes in SprigCast through the free TikFinity app."
            " TikTok plugins unlock once this is on."))
        self.setup.setVisible(not on)
        names = unlocked()
        self.plugins.setText(tr("Unlocked for TikTok: {names}.", names=", ".join(names)) if on and names else "")
        self.plugins.setVisible(on and bool(names))
        self.line.setText(line)
        self.line.setVisible(bool(line))
        self.options.setVisible(on)
        self.send.setVisible(on)
        sending = tikfinity_send.wanted()
        if self.send_switch.isChecked() != sending:
            self.send_switch.blockSignals(True)
            self.send_switch.setChecked(sending)
            self.send_switch.blockSignals(False)
        self.send_steps.setVisible(on and sending and tikfinity_send.STATUS[0] != "connected")
        self.send_line.setText(send_words())

    def _send_switched(self, on: bool) -> None:
        tikfinity_send.set_wanted(on)
        self.refresh()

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
        tikfinity.poke()  # (Dew 12-31) looking at it: try TikFinity now, not at the end of a few minutes' wait
        self.refresh()
        self._look.start()

    def hideEvent(self, event) -> None:  # noqa: N802
        super().hideEvent(event)
        self._look.stop()


class TikFinityWindow(CardDialog):
    """Tools → TikFinity: the card on its own, left open beside the app while TikFinity is set up."""

    def __init__(self, parent: QWidget | None = None):
        super().__init__(tt("TikFinity"), parent, width=580)
        # (0.8 flat, Hemlock 12-25) head bar and foot bar, Done only; the card a flat section whose switch sits on
        # its title's line (it sat on the old rounded card's corner)
        self.flat_shell(("chat", "teal"))
        self.card = TikFinityCard()
        self.card.setObjectName("tikCard")
        self.card.setStyleSheet(
            f"QGroupBox#tikCard {{ background: transparent; border: none; border-bottom: 1px solid {theme.PANE_LINE};"
            " border-radius: 0px; margin-top: 27px; padding: 0px 0px 12px 0px; font-weight: 800; }"
            "QGroupBox#tikCard::title { subcontrol-origin: margin; subcontrol-position: top left; left: 0px;"
            f" top: 4px; padding: 0px; color: {theme.TEXT_BRIGHT}; font-weight: 800; background: transparent; }}")
        self.body.addWidget(self.card)
        self.done_button = self.add_buttons("Done", cancel=None, close=True)


def open_tikfinity(window) -> TikFinityWindow:
    card = getattr(window, "_tikfinity_window", None)
    if card is None:
        card = window._tikfinity_window = TikFinityWindow(window)
    card.card.refresh()
    card.show()
    card.raise_()
    card.activateWindow()
    return card
