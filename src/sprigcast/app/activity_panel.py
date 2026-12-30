"""Activity: the built-in tab beside Chat (Version 1). Follows, subs, gift subs, raids, cheers, Super Chats and
memberships from the chats you read, newest first, each on a small card: the platform's logo, what it was, who and how
much, and how long ago. Filter by platform with the pills at the top; ⋯ clears the list.

It is fed by the same chat readers as the Chat tab (chat/hub.py). Follows aren't in Twitch or YouTube chat, so for
your own channel the hub looks them up with your sign-in (chat/follows.py); Kick's come through its chat relay.
"""

from __future__ import annotations

import time
from dataclasses import dataclass

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QButtonGroup,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from sprigcast.app import theme
from sprigcast.app.menu_look import V1Menu
from sprigcast.chat import PLATFORMS, ChatMessage
from sprigcast.core.lang import tr, tt

KEY = "activity"
KEEP = 200  # events kept (oldest go first)
AGE_TICK_MS = 30_000  # the "2m" ages are redrawn this often, only while the tab shows

PILL_STYLE = (
    f"QPushButton {{ background: transparent; color: {theme.MUTED}; border: none; border-radius: 12px;"
    f" padding: 4px 10px; font-weight: 600; }}"
    f"QPushButton:hover {{ background: {theme.RAISED}; }}"
    + theme.pick_checked("QPushButton")  # the brand's silver pick (user 2026-12-10)
)


@dataclass
class Event:
    platform: str
    kind: str
    detail: str
    at: float


def event_from(message: ChatMessage) -> Event | None:
    """What the Activity tab shows for a chat message, or None for a plain line."""
    if not message.kind:
        return None
    detail = message.text if message.notice else f"{message.user} · {message.amount}".strip(" ·")
    if message.kind == "Super Chat" and message.amount:
        said = message.text.split(": ", 1)[1] if ": " in message.text else ""
        detail = f"{message.user} · {message.amount}" + (f" “{said}”" if said else "")
    kind = "Subscriber" if message.kind == "Follow" and message.platform == "youtube" else message.kind  # YouTube's word
    return Event(message.platform, kind, detail, message.at or time.time())


def age(seconds: float) -> str:
    seconds = max(0, int(seconds))
    if seconds < 60:
        return tr("now")
    if seconds < 3600:
        return tr("{value}m", value=seconds // 60)
    if seconds < 86400:
        return tr("{value}h", value=seconds // 3600)
    return tr("{value}d", value=seconds // 86400)


class EventCard(QFrame):
    def __init__(self, event: Event):
        from sprigcast.app import platform_logos

        super().__init__()
        self.item = event  # (not self.event: that is QWidget.event)
        self.setObjectName("activityCard")
        self.setStyleSheet(f"#activityCard {{ background: {theme.RAISED}; border: 1px solid {theme.CARD_EDGE};"
                           f" border-radius: 12px; }}")
        row = QHBoxLayout(self)
        row.setContentsMargins(12, 9, 12, 9)
        row.setSpacing(12)
        logo = QLabel()
        logo.setPixmap(platform_logos.mark(event.platform, 22, 2.0))
        logo.setStyleSheet("background: transparent;")
        logo.setAlignment(Qt.AlignmentFlag.AlignTop)
        row.addWidget(logo)
        words = QVBoxLayout()
        words.setSpacing(1)
        title = QLabel(tt(event.kind))
        title.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; background: transparent; font-weight: 700;")
        detail = QLabel(event.detail)
        detail.setWordWrap(True)
        detail.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)  # wraps to the card
        detail.setMinimumWidth(1)
        detail.setStyleSheet(f"color: {theme.MUTED}; background: transparent; font-size: 12px;")
        detail.setTextFormat(Qt.TextFormat.PlainText)
        words.addWidget(title)
        words.addWidget(detail)
        row.addLayout(words, 1)
        self.when = QLabel(age(time.time() - event.at))
        self.when.setStyleSheet(f"color: {theme.MUTED}; background: transparent; font-size: 12px;")
        self.when.setAlignment(Qt.AlignmentFlag.AlignTop)
        row.addWidget(self.when)
        self.setToolTip(f"{PLATFORMS.get(event.platform, (event.platform,))[0]} · {time.strftime('%H:%M', time.localtime(event.at))}")

    def tick(self) -> None:
        self.when.setText(age(time.time() - self.item.at))


class ActivityPanel(QWidget):
    """The Activity tab's body: platform pills and ⋯ in a dark strip, then the event cards."""

    def __init__(self):
        super().__init__()
        self.events: list[Event] = []
        self.only = ""  # "" for every platform, or one platform key
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(10)
        strip = QFrame()
        strip.setObjectName("activitySource")
        strip.setStyleSheet(f"#activitySource {{ background: {theme.CHROME}; border: 1px solid {theme.CARD_EDGE};"
                            f" border-radius: 14px; }}")
        top = QHBoxLayout(strip)
        top.setContentsMargins(6, 5, 6, 5)
        top.setSpacing(4)
        self.pills = QButtonGroup(self)
        self.pills.setExclusive(True)
        self.pill_row = QHBoxLayout()
        self.pill_row.setSpacing(2)
        top.addLayout(self.pill_row)
        top.addStretch(1)
        self.more = QPushButton("⋯")
        self.more.setToolTip(tr("More"))
        self.more.setStyleSheet(PILL_STYLE)
        self.more.setCursor(Qt.CursorShape.PointingHandCursor)
        self.more.clicked.connect(self._open_menu)
        top.addWidget(self.more)
        root.addWidget(strip)
        self._pill("", tt("All"))
        for platform in PLATFORMS:
            self._pill(platform, "")
        self._show_mine()
        self.pills.buttons()[0].setChecked(True)

        self.list_box = QWidget()
        self.list = QVBoxLayout(self.list_box)
        self.list.setContentsMargins(0, 0, 0, 0)
        self.list.setSpacing(8)
        self.list.addStretch(1)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)  # cards wrap to the width
        scroll.setStyleSheet(theme.CLEAR_SCROLL)
        scroll.setWidget(self.list_box)
        root.addWidget(scroll, 1)
        self.notes: dict[str, str] = {}  # platform -> why its follows can't be seen
        self.note = QLabel()
        self.note.setWordWrap(True)
        self.note.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.note.setMinimumWidth(1)
        self.note.setStyleSheet(f"color: {theme.MUTED}; background: transparent; font-size: 12px; padding: 0 6px;")
        self.note.hide()
        root.insertWidget(1, self.note)
        # An older Twitch sign-in can't read follows (MissingScope): one click signs in again over it, places and
        # settings kept (Mikedog151's export 2026-12-09-1754: the note said so, but nothing did it)
        self.reconnect = QPushButton(tr("Connect Twitch again"))
        self.reconnect.setCursor(Qt.CursorShape.PointingHandCursor)
        self.reconnect.setStyleSheet("QPushButton { background: #1f9e98; color: #ffffff; border: none; "
                                     "border-radius: 6px; padding: 4px 10px; font-size: 12px; margin: 2px 6px; }"
                                     "QPushButton:hover { background: #25b3ac; }")  # Reconnect's teal (one per job)
        self.reconnect.setToolTip(tr("Sign in to Twitch again, so SprigCast may read your follows. Your places and "
                                     "settings stay."))
        self.reconnect.clicked.connect(self._reconnect_twitch)
        self.reconnect.hide()
        root.insertWidget(2, self.reconnect, 0, Qt.AlignmentFlag.AlignLeft)
        self.empty = QLabel(tr("Follows, subs, raids, cheers and Super Chats show up here."))
        self.empty.setWordWrap(True)
        self.empty.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.empty.setMinimumWidth(1)
        self.empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty.setStyleSheet(f"color: {theme.MUTED}; background: transparent;")
        self.list.insertWidget(0, self.empty)
        self.timer = QTimer(self)
        self.timer.setInterval(AGE_TICK_MS)
        self.timer.timeout.connect(self._tick)

    def _show_mine(self) -> None:
        """(user 12-30) a pill for each platform you're signed in to, whose chat you read, or that sent something."""
        from sprigcast.app import shown_places
        from sprigcast.chat import tikfinity

        gone = shown_places.chat_hidden() | (set() if tikfinity.enabled() else {"tiktok"})
        gone -= {e.platform for e in self.events}
        if self.only in gone:  # signed out of the one picked: back to All
            self.pills.buttons()[0].setChecked(True)
            self.show_only("")
        shown_places.show_mine({b.property("platform"): b for b in self.pills.buttons()}, gone)

    def _pill(self, platform: str, text: str) -> None:
        from PySide6.QtCore import QSize

        from sprigcast.app import platform_logos

        button = QPushButton(text)
        button.setCheckable(True)
        button.setStyleSheet(PILL_STYLE)
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        button.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        if platform:
            from PySide6.QtGui import QIcon

            button.setIcon(QIcon(platform_logos.tile(platform, 18)))
            button.setIconSize(QSize(18, 18))
            button.setToolTip(PLATFORMS[platform][0])
            button.setAccessibleName(PLATFORMS[platform][0])
        button.setProperty("platform", platform)
        button.clicked.connect(lambda _=False, p=platform: self.show_only(p))
        self.pills.addButton(button)
        self.pill_row.addWidget(button)

    def _open_menu(self) -> None:
        menu = V1Menu("", self)
        theme.rounded_menus(menu)
        from sprigcast.app.menu_look import danger

        clear = danger(menu.addAction(tt("Clear")))  # (Dew, V1 build 9) red with its trash icon, as V1's Remove rows
        clear.setEnabled(bool(self.events))
        clear.triggered.connect(self.clear)
        menu.exec(self.more.mapToGlobal(self.more.rect().bottomLeft()))
        menu.deleteLater()

    def set_note(self, platform: str, text: str) -> None:
        """Why a platform's follows can't be seen (for example an older Twitch sign-in), or "" once they can."""
        if text:
            self.notes[platform] = text
        else:
            self.notes.pop(platform, None)
        self.note.setText("\n".join(tr(t) for t in sorted(set(self.notes.values()))))
        self.note.setVisible(bool(self.notes))
        self.reconnect.setVisible("twitch" in self.notes and "Connect Twitch again" in self.notes["twitch"])

    def _reconnect_twitch(self) -> None:
        from sprigcast.app.modal import modal
        from sprigcast.app.twitch_connect import TwitchConnectDialog

        modal(TwitchConnectDialog(self.window()))  # a new sign-in starts follows again (chat/follows.py)

    def add(self, message: ChatMessage) -> None:
        """A chat message from the readers: kept and shown when it is an event."""
        event = event_from(message)
        if event is None:
            return
        self.events.append(event)
        del self.events[:-KEEP]
        for pill in self.pills.buttons():
            if pill.property("platform") == event.platform:
                pill.show()
        if not self.only or self.only == event.platform:
            self._insert(event)

    def _cards(self) -> list[EventCard]:
        return [self.list.itemAt(i).widget() for i in range(self.list.count())
                if isinstance(self.list.itemAt(i).widget(), EventCard)]

    def _insert(self, event: Event) -> None:
        self.empty.hide()
        self.list.insertWidget(0, EventCard(event))  # newest on top
        for card in self._cards()[KEEP:]:
            self._drop(card)

    def _drop(self, card: EventCard) -> None:
        self.list.removeWidget(card)
        card.hide()
        card.deleteLater()

    def show_only(self, platform: str) -> None:
        self.only = platform
        for card in self._cards():
            self._drop(card)
        shown = [e for e in self.events if not platform or e.platform == platform]
        for event in shown:
            self._insert(event)
        self.empty.setVisible(not shown)

    def clear(self) -> None:
        self.events.clear()
        self.show_only(self.only)

    def _tick(self) -> None:
        for card in self._cards():
            card.tick()

    def showEvent(self, event) -> None:  # noqa: N802 (Qt naming)
        super().showEvent(event)
        self._show_mine()
        self._tick()
        self.timer.start()

    def hideEvent(self, event) -> None:  # noqa: N802 (Qt naming)
        self.timer.stop()
        super().hideEvent(event)
