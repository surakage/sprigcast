"""The Chat panel: one place for chat, whatever it comes from.

It shows one of two things, and switching never adds another panel:

* **Your chats, mixed**: type your channel name for Twitch and YouTube ("Chat from"), and
  SprigCast reads each one's public chat as a guest (chat/twitch.py, youtube.py) into one
  list, each line marked with its platform's colour. No sign-ins or keys, so it works for anyone.
  Connecting Twitch fills in the Twitch name by itself.
* **A chat link**: any web page that shows chat (a pop-out chat, StreamBridge, Streamer.bot,
  a multi-chat overlay), shown in the panel itself.

Pasting a twitch.tv or youtube.com link reads that chat natively instead.

    ┌ Chat ───────────────────── ↗  × ┐
    │ [Twitch] [YouTube] +      ⛨   ⋯ │
    │ ▍mossy  hi chat!                │
    │ ▍fern   that leaf tho 🌿        │
    └─────────────────────────────────┘
"""

from __future__ import annotations

import html
import json
import logging
import re
from collections import OrderedDict, deque
from collections.abc import Callable
from dataclasses import dataclass

from PySide6.QtCore import QPoint, QPointF, QSettings, QSize, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QAction, QColor, QIcon, QPainter, QPixmap, QTextDocument
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMenu,
    QPushButton,
    QStackedWidget,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from sprigcast.app import chat_lines, icons, theme
from sprigcast.app.chat_connect import ConnectPage, FixBar, LogosFold, SourceChip, link_button
from sprigcast.app.menu_look import V1Menu
from sprigcast.chat import PLATFORMS, ChatMessage, name_for, readable_colour
from sprigcast.chat.extra_emotes import EXTRA
from sprigcast.chat.hub import EXTRA_SETTING
from sprigcast.core.lang import tr, tt

log = logging.getLogger(__name__)
KEY = "chat"  # the panel's key in app/panels.py
SOURCE = "chat/source"  # "chat" (your channels, mixed) | "link" | "" (nothing picked yet); "twitch" = old "chat"
LINK = "chat/link"
NAMES = "chat/names"  # {"twitch": "", "youtube": "@handle"}; an empty Twitch name = your account
OLD_CHANNEL = "chat/twitch_channel"  # before YouTube: a Twitch channel picked by hand
HINTS = {"twitch": "your Twitch name", "youtube": "@your YouTube handle", "kick": "your Kick name"}
KEEP = 300  # messages kept on screen
FLUSH_MS = 100  # new lines are drawn together this often
MENU_READY_MS = 5000  # after the panel is made: its ⋯ menu made ready (ChatPanel._ready_menu)
EMOTE_CACHE = 600  # distinct emote pictures handed to the page before it starts over (long streams stay flat)
DRAWN_MOST = 8000  # emotes and logos drawn before it starts over: Qt keeps about 1.2 KB for each, its line gone or not
EMOTE_KEEP = 400  # pictures kept in memory across a start-over, newest used first, so it fetches nothing again
EMOTE_FETCHES = 4  # pictures downloading at once; the rest wait their turn (one request each is UI-thread work)
EMOTE_URL = "https://static-cdn.jtvnw.net/emoticons/v2/{id}/default/dark/2.0"  # sharp on a 4K screen too
EMOTE_SIZE = 22
MOVING_MS = 100  # how often animated emotes in the panel move on (only while one is on the page and it's shown)
MOVING_FRAMES = 30  # pictures kept of one animated emote (a longer one skips pictures evenly)
MOVING_KEEP = 40  # animated emotes kept moving; the ones used longest ago go back to their first picture
USER_LINK = "chatuser:"  # a name's link: opens the chatter's card, never a page
MARK_SIZE = 16  # the platform logo that starts each line when several chats are mixed

URL_RE = re.compile(r"(https?://[^\s<]+)")
LOOK = "chat/look"  # how the panel draws lines: "classic" | "bubbles" | "compact" | "big"
LOOKS = (("classic", "Classic"), ("bubbles", "Bubbles"), ("compact", "Compact"), ("big", "Big text"))
SHOWS = (("times", "chat/show_times", "Times", True), ("logos", "chat/show_logos", "Platform logos", True),
         ("badges", "chat/show_badges", "Badges", True), ("colors", "chat/name_colors", "Name colors", True),
         ("moving", "chat/animate_emotes", "Animated emotes", True),
         ("extra", EXTRA_SETTING, "7TV, BTTV and FFZ emotes", True))
BUBBLE_INSET = 4  # a bubble's gap to the panel's sides
BUBBLE_PAD = 5  # room above and below the words inside a bubble (Look.spacing leaves 16 px between lines: 6 px gap)
BUBBLE_RADIUS = 12


@dataclass(frozen=True)
class Look:
    """How the Chat panel draws its lines (menu → Look). Only the panel: the on-stream chat has its own Style tab."""

    style: str = "classic"
    times: bool = True  # the time each line came in
    logos: bool = True  # the platform logo, when several chats are mixed
    badges: bool = True  # the dots for you, mods and VIPs, and the First tag
    colors: bool = True  # each chatter's own name colour (off: every name in one colour)
    moving: bool = True  # animated emotes move (off: their first picture)
    extra: bool = True  # 7TV, BetterTTV and FrankerFaceZ words become pictures (chat/extra_emotes.py)

    @classmethod
    def saved(cls) -> "Look":
        settings = QSettings()
        style = str(settings.value(LOOK, "classic") or "classic")
        shows = {field: _flag(settings.value(key, default)) for field, key, _, default in SHOWS}
        return cls(style if style in dict(LOOKS) else "classic", **shows)

    def save(self) -> None:
        settings = QSettings()
        settings.setValue(LOOK, self.style)
        for field, key, _, _ in SHOWS:
            settings.setValue(key, getattr(self, field))

    @property
    def margin(self) -> str:
        return {"bubbles": "16px 16px", "compact": "1px 0", "big": "5px 0"}.get(self.style, "3px 0")

    @property
    def spacing(self) -> tuple[int, int]:  # (above and below, each side) of a line, in px
        return {"bubbles": (16, 16), "compact": (1, 0), "big": (5, 0)}.get(self.style, (3, 0))

    @property
    def font_px(self) -> int:  # 0: the panel's own size
        return {"compact": 11, "big": 18}.get(self.style, 0)

    @property
    def mark(self) -> int:
        return 22 if self.style == "big" else MARK_SIZE

    @property
    def emote(self) -> int:
        return {"compact": 18, "big": 30}.get(self.style, EMOTE_SIZE)


def _flag(value) -> bool:
    return value is True or str(value).lower() in ("true", "1")


def clock(at: float) -> str:
    """'9:05' (12-hour, no AM/PM: chat moves fast enough that the half of the day is never in doubt)."""
    import time

    t = time.localtime(at)
    return f"{t.tm_hour % 12 or 12}:{t.tm_min:02d}"

CHIP_STYLE = theme.button_style(15, "7px 16px")
# (user 2026-12-03: "chat looks flat, the colors don't differentiate where chat is, the input to send") the box
# you type in is a field you can see: the fields' own fill and edge, words bright, the edge green while typing.
FIELD_STYLE = (
    f"QLineEdit {{ background: {theme.FIELD}; border: 1px solid {theme.FIELD_EDGE}; border-radius: 14px;"
    f" padding: 7px 12px; color: {theme.TEXT_BRIGHT}; font-weight: 600; placeholder-text-color: {theme.LABEL}; }}"
    f"QLineEdit:focus {{ border-color: {theme.ACCENT}; }}"
)
# ...and the messages sit in a card of their own, a step off the panel with its edge, so the chat reads as one place
# (0.8 flat layout) the chat lines sit on the pane itself: no well, no card in the card
WELL_STYLE = "QStackedWidget#chatWell { background: transparent; border: none; }"


GO_STYLE = (
    f"QPushButton {{ background: {theme.GO_FILL}; color: {theme.ACCENT_TEXT}; border: 1px solid {theme.GO_RIM};"
    f" border-radius: 15px; padding: 7px 15px; font-weight: 700; }}"  # (Petal) 31 high: a 15 px radius past half the height draws square
    f"QPushButton:hover {{ background: {theme.GO_FILL_HOVER}; }}"
)


def mentions(text: str, names: frozenset[str]) -> bool:
    """Does the line say one of your names ("@surakage", "Surakage")?"""
    if not names:
        return False
    words = {w.lstrip("@").strip(".-").lower() for w in re.findall(r"@?[\w.-]+", text)}
    return not words.isdisjoint(names)


def message_html(message: ChatMessage, mark: bool = False, names: frozenset[str] = frozenset(),
                 look: Look = Look()) -> str:
    """One chat line as rich text: coloured name, then the words with emotes and links.
    `mark`: start with the platform's logo, for when several chats are mixed.
    `names`: your own names, so lines that mention you stand out.
    `look`: the panel's Look (menu → Look)."""
    # (a light theme: the chatter's color as its darker twin, so it reads on the pale panel)
    colour = theme.ink_on(readable_colour(message.color, message.user), theme.PANEL) if look.colors else theme.TEXT
    size = f"font-size:{look.font_px}px" if look.font_px else ""  # on a span: Qt drops it from <p>
    start = ""
    if look.times and message.at:
        start = f"<span style='color:{theme.MUTED}'>{clock(message.at)}</span>&nbsp; "
    if mark and look.logos and message.platform in PLATFORMS:
        start += (f"<img src='platform:{message.platform}' width={look.mark} height={look.mark} align=middle"
                 f" alt='{PLATFORMS[message.platform][0]}'>&nbsp;")
    if message.notice:
        margin = look.margin if look.style == "bubbles" else "6px 0"
        return (f"<p style='margin:{margin}'><span style='{size}'>{start}<span style='color:{theme.SELECT_TEXT};"
                f" background:{theme.SELECT_BG};'>&nbsp;✿ {_body(message, look.emote)}&nbsp;</span></span></p>")
    name = (f"<a href='{USER_LINK}' style='text-decoration:none'><span style='color:{colour}; font-weight:600'>"
            f"{html.escape(message.user)}</span></a>")  # a click opens their card (ChatView.user_asked)
    marks = ""
    if not look.badges:
        pass
    elif "broadcaster" in message.badges:
        marks = f"<span style='color:{theme.LIVE_TEXT}'>● </span>"
    elif "moderator" in message.badges:
        marks = f"<span style='color:{theme.ACCENT}'>● </span>"
    elif "vip" in message.badges:
        marks = f"<span style='color:{theme.INFO}'>● </span>"
    elif "member" in message.badges or "subscriber" in message.badges or "og" in message.badges:
        marks = ""
    if look.badges and "first" in message.badges:  # a first-time chatter: a small tag, so you can welcome them
        marks += (f"<span style='color:{theme.SELECT_TEXT}; background:{theme.SELECT_BG}; font-size:11px;"
                  f" font-weight:700'>&nbsp;First&nbsp;</span> ")
    body = _body(message, look.emote)
    if message.action:
        body = f"<span style='color:{colour}'><i>{body}</i></span>"
    if mentions(message.text, names):  # ChatView also washes the whole line soft green
        body = f"<span style='color:{theme.SELECT_TEXT}'>{body}</span>"
    return f"<p style='margin:{look.margin}'><span style='{size}'>{start}{marks}{name}&nbsp; {body}</span></p>"


def _body(message: ChatMessage, emote: int = EMOTE_SIZE) -> str:
    text, out, at = message.text, [], 0
    for start, end, emote_id in message.emotes:
        if start < at or end >= len(text):
            continue
        out.append(_words(text[at:start]))
        wide = round(emote * message.ratios.get(emote_id, 1.0))  # (most are square; many 7TV ones are wide)
        out.append(f"<img src='emote:{html.escape(emote_id)}' width={wide} height={emote}"
                   f" title='{html.escape(text[start:end + 1])}' style='vertical-align: middle'>")
        at = end + 1
    out.append(_words(text[at:]))
    return "".join(out)


def _words(text: str) -> str:
    parts = URL_RE.split(text)
    return "".join(
        f"<a href='{html.escape(p)}' style='color:{theme.ACCENT}'>{html.escape(p)}</a>" if i % 2 else html.escape(p)
        for i, p in enumerate(parts)
    )


FOLD_UNDER = 332  # a panel narrower than this has its logos in one, with a count
QUICK_TIMEOUT = 600  # the hover bar's timeout: 10 minutes
QUICK_STYLE = (
    f"QFrame#chatQuick {{ background: {theme.RAISED}; border: none; border-radius: 8px; }}"
    "QFrame#chatQuick QPushButton { background: transparent; border: none; border-radius: 7px;"
    " min-width: 26px; max-width: 26px; min-height: 22px; max-height: 22px; padding: 0px; }"
    f"QFrame#chatQuick QPushButton:hover {{ background: {theme.RAISED_HOVER}; }}"
)


class QuickBar(QFrame):
    """Reply, Pin, Time Out and the line's menu, on the name's line of the message under the mouse. Only what the
    platform and your sign-in allow shows; Delete, Ban and the rest are in the menu."""

    acted = Signal(object, str, int)  # a ChatMessage, "reply" / "pin" / "timeout" / "menu", seconds

    def __init__(self, parent: QWidget):
        super().__init__(parent)
        self.setObjectName("chatQuick")
        self.setStyleSheet(QUICK_STYLE)
        self.message: ChatMessage | None = None
        row = QHBoxLayout(self)
        row.setContentsMargins(2, 0, 2, 0)
        row.setSpacing(0)
        self.buttons: dict[str, QPushButton] = {}
        for action, icon, tip in (("reply", "reply", "Reply"), ("pin", "pin", "Pin"),
                                  ("timeout", "clock", "Timeout 10 minutes"), ("menu", "dots", "More")):
            button = QPushButton(self)
            button.setIcon(icons.icon(f"outline:{icon}", theme.TEXT, 15))
            button.setIconSize(QSize(15, 15))
            button.setToolTip(tr(tip))
            button.setAccessibleName(tr(tip))
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.clicked.connect(lambda _=False, a=action: self._press(a))
            row.addWidget(button)
            self.buttons[action] = button
        self.hide()

    def show_for(self, message: ChatMessage, powers, reply: bool = False) -> None:
        """Fit the buttons to this line's sender."""
        self.message = message
        shown = {"reply": reply, "pin": message.platform == "twitch" and "delete" in powers and bool(message.id),
                 "timeout": "timeout" in powers, "menu": True}
        for action, button in self.buttons.items():
            button.setVisible(shown[action])
        self.adjustSize()

    def _press(self, action: str) -> None:
        if self.message is not None:
            self.acted.emit(self.message, action, QUICK_TIMEOUT if action == "timeout" else 0)


class ChatView(QTextBrowser):
    reply_asked = Signal(object)  # a ChatMessage: start a reply to its sender
    hide_asked = Signal(str)  # a chatter's name: never show them again
    moderate_asked = Signal(object, str, int)  # a ChatMessage, "timeout" / "ban" / "delete" / "block", seconds
    pin_asked = Signal(object)  # a ChatMessage: pin it in its chat
    user_asked = Signal(object)  # a ChatMessage whose sender's name was clicked: show their card

    """The native chat list. Keeps the last KEEP lines; emote pictures load once each.

    Scrolled up to read? New lines don't yank you down: a "New messages" pill appears instead."""

    def __init__(self):
        super().__init__()
        self.setOpenExternalLinks(True)
        self.setFrameShape(QTextBrowser.Shape.NoFrame)
        self.setStyleSheet(f"QTextBrowser {{ background: transparent; color: {theme.TEXT}; border: none; }}")
        self.document().setDocumentMargin(0)
        self.document().setMaximumBlockCount(KEEP)  # the oldest line leaves as a new one comes
        self.messages: deque[ChatMessage] = deque(maxlen=KEEP)
        self.can_reply = lambda message: False  # the panel says which lines can be answered from here
        self.powers = lambda message: ()  # ...and what you may do to a line's sender (chat/moderation.POWERS)
        self.away: dict[str, deque[ChatMessage]] = {}  # platform -> its lines, while they're put away (its logo pressed)
        self.mixed = False  # several chats at once: mark each line with its platform
        self.names: frozenset[str] = frozenset()  # your channel names, lowercase, for mention highlights
        self.look = Look.saved()
        self._urls: dict[str, str] = {}  # emote id -> picture, for platforms that send their own
        self._net = None
        self._asked: set[str] = set()  # emote ids waiting, downloading, or that failed
        self._pictures: OrderedDict[str, object] = OrderedDict()  # emote id -> QImage, newest used last
        self._given = 0  # pictures handed to the page since it last started over
        self._drawn = 0  # emotes and logos drawn since then
        self._queue: deque[QUrl] = deque()
        self._loading = 0
        # Animated emotes: emote id -> (its pictures, when each ends, how long it all takes), newest used last
        self._moving: OrderedDict[str, tuple[list, list[float], float]] = OrderedDict()
        self._moving_at: dict[str, int] = {}  # emote id -> which of its pictures the page has now
        self._move = QTimer(self)
        self._move.setInterval(MOVING_MS)
        self._move.timeout.connect(self._move_on)
        self._relayout = QTimer(self)  # pictures arriving together cost one re-layout, not one each
        self._relayout.setSingleShot(True)
        self._relayout.setInterval(250)
        self._relayout.timeout.connect(self._pictures_arrived)
        # A busy chat (xqc's: dozens of lines a second) is drawn in batches: one document edit, one layout and
        # one scroll per FLUSH_MS, not one each (a line at a time froze the window for 400 ms on 2026-11-18).
        self._pending: list[ChatMessage] = []
        self._flush = QTimer(self)
        self._flush.setSingleShot(True)
        self._flush.setInterval(FLUSH_MS)
        self._flush.timeout.connect(self.flush)
        self.jump = QPushButton(tt("New messages ↓"), self)
        self.jump.setStyleSheet(GO_STYLE.replace("padding: 7px 16px", "padding: 5px 14px")
                                .replace("border-radius: 15px", "border-radius: 13px"))
        self.jump.setCursor(Qt.CursorShape.PointingHandCursor)
        self.jump.clicked.connect(self.to_bottom)
        self.jump.hide()
        self.verticalScrollBar().valueChanged.connect(self._scrolled)
        # Hover a line: Delete, Timeout and Ban at its right (where your sign-in may), no right-click needed.
        self.quick = QuickBar(self.viewport())
        self.quick.acted.connect(self._quick_pressed)
        self.hovered = -1  # the block under the pointer (Classic paints a soft fill behind it)
        self._opened: set[int] = set()  # bots' long lines whose More was pressed
        self._cut_at = 0  # the width bots' lines were last cut for
        self._recut = QTimer(self)
        self._recut.setSingleShot(True)
        self._recut.setInterval(200)
        self._recut.timeout.connect(self._cut_again)
        self.viewport().setMouseTracking(True)
        self._hover_pos = None

    # Hover a line ---------------------------------------------------------------------------

    def _hover_line(self, pos) -> None:
        """Show the quick bar on the line at `pos` (viewport coordinates), or hide it. Never draws waiting lines
        (a busy chat keeps its batches): while lines wait, the bar stays as it is."""
        self._hover_pos = pos
        if pos is None:
            self._hover_block(-1)
            self.quick.hide()
            return
        if self._pending or self.document().blockCount() != len(self.messages):
            return
        block = self.cursorForPosition(pos).block()
        rect = self.document().documentLayout().blockBoundingRect(block)
        top = rect.top() - self.verticalScrollBar().value()
        message = self.messages[block.blockNumber()] if 0 <= block.blockNumber() < len(self.messages) else None
        if message is None or not (top <= pos.y() <= top + rect.height()) or message.notice or not message.user:
            self._hover_block(-1)
            self.quick.hide()
            return
        self._hover_block(block.blockNumber())
        powers = () if "broadcaster" in message.badges else self.powers(message)  # never on the channel's owner
        self.quick.show_for(message, powers, self.can_reply(message))
        x = self.viewport().width() - self.quick.width() - 6
        middle = chat_lines.name_line(self, block) if self.look.style == "classic" else top + rect.height() / 2
        y = round(middle - self.quick.height() / 2)
        self.quick.move(x, max(0, min(y, self.viewport().height() - self.quick.height())))
        self.quick.show()
        self.quick.raise_()

    def _hover_block(self, number: int) -> None:
        if number != self.hovered:
            self.hovered = number
            if self.look.style == "classic":
                self.viewport().update()

    def _quick_pressed(self, message: ChatMessage, action: str, seconds: int) -> None:
        if action == "menu":
            spot = self.quick.buttons["menu"].mapToGlobal(self.quick.buttons["menu"].rect().bottomLeft())
            self._show_line_menu(message, spot)
            return
        self.quick.hide()
        if action == "reply":
            self.reply_asked.emit(message)
        elif action == "pin":
            self.pin_asked.emit(message)
        else:
            self.moderate_asked.emit(message, action, seconds)

    def mousePressEvent(self, event) -> None:  # noqa: N802 (Qt naming)
        pos = event.position().toPoint()
        if event.button() == Qt.MouseButton.LeftButton and self.anchorAt(pos).startswith(chat_lines.MORE_LINK):
            self._opened.add(int(self.anchorAt(pos).removeprefix(chat_lines.MORE_LINK)))
            self._redraw_in_place()
            event.accept()
            return
        if event.button() == Qt.MouseButton.LeftButton and self.anchorAt(pos).startswith(USER_LINK):
            message = self.message_at(pos)
            if message is not None and message.user and not message.notice:
                self.user_asked.emit(message)
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802 (Qt naming)
        if self.anchorAt(event.position().toPoint()).startswith((USER_LINK, chat_lines.MORE_LINK)):
            event.accept()  # never followed as a link: that would empty the chat
            return
        super().mouseReleaseEvent(event)

    def mouseMoveEvent(self, event) -> None:  # noqa: N802 (Qt naming)
        super().mouseMoveEvent(event)
        if not event.buttons():  # not while selecting text
            self._hover_line(event.position().toPoint())

    def leaveEvent(self, event) -> None:  # noqa: N802 (Qt naming)
        super().leaveEvent(event)
        QTimer.singleShot(0, self, self._left)

    def _left(self) -> None:
        from PySide6.QtGui import QCursor

        inside = self.viewport().rect().contains(self.viewport().mapFromGlobal(QCursor.pos()))
        if not inside:
            self._hover_line(None)

    # Right-click a line -------------------------------------------------------------------

    def message_at(self, pos) -> ChatMessage | None:
        """The chat line under a point of the view, or None (between lines, or the page is being redrawn)."""
        self.flush()
        if self.document().blockCount() != len(self.messages):
            return None
        cursor = self.cursorForPosition(pos)
        block = cursor.block()
        rect = self.document().documentLayout().blockBoundingRect(block)
        y = pos.y() + self.verticalScrollBar().value()
        if not (rect.top() <= y <= rect.bottom()):
            return None
        return self.messages[block.blockNumber()]

    def line_menu(self, message: ChatMessage) -> QMenu:
        """One line's menu (Version 1): who it is on top (logo and name), then Reply, Hide and Copy message, then
        the moderation you have there, each with its icon. Made here, shown by contextMenuEvent."""
        from sprigcast.app import icons

        menu = V1Menu("", self)
        icon = lambda name: icons.icon(name, theme.TEXT, 18)  # noqa: E731
        if message.user and not message.notice:
            menu.addAction(self._menu_head(menu, message))
            if self.can_reply(message):
                menu.addAction(icon("reply"), tt("Reply")).triggered.connect(lambda: self.reply_asked.emit(message))
            menu.addAction(icon("eye-off"), tt("Hide")).triggered.connect(lambda: self.hide_asked.emit(message.user))
        menu.addAction(icon("copy"), tt("Copy message")).triggered.connect(
            lambda: QApplication.clipboard().setText((f"{message.user}: {message.text}" if message.user else tr(message.text))))
        if message.user and not message.notice:
            self._moderation(menu, message)
        from sprigcast import plugin_hooks

        extra = []
        plugin_hooks.fill_chat_menu(message, lambda label, fn: extra.append((label, fn)))
        if extra:
            menu.addSeparator()
            for label, fn in extra:
                menu.addAction(tt(label)).triggered.connect(lambda _checked=False, fn=fn: fn())
        return menu

    def _moderation(self, menu: QMenu, message: ChatMessage) -> None:
        """Timeout, Ban, Delete and Block, where the platform and your sign-in have them."""
        from sprigcast.chat import moderation

        from sprigcast.app import icons

        powers = self.powers(message)
        if not powers:
            return

        def ask(action: str, seconds: int = 0):
            return lambda: self.moderate_asked.emit(message, action, seconds)

        menu.addSeparator()
        if "delete" in powers and message.id:
            menu.addAction(icons.icon("trash", theme.TEXT, 18), tt("Delete message")).triggered.connect(ask("delete"))
        if "timeout" in powers:
            lengths = menu.addMenu(icons.icon("clock", theme.TEXT, 18), tt("Timeout"))
            for seconds, words in moderation.TIMEOUTS:
                lengths.addAction(tr(words.capitalize())).triggered.connect(ask("timeout", seconds))
        if "ban" in powers:  # the second step is the "are you sure?"
            menu.addMenu(icons.icon("ban", theme.BAD, 18), tt("Ban")).addAction(tt("Ban for good")).triggered.connect(ask("ban"))
        if "block" in powers:
            menu.addAction(icons.icon("block", theme.BAD, 18), tt("Block")).triggered.connect(ask("block"))

    def _menu_head(self, menu: QMenu, message: ChatMessage):
        """The menu's top row: the platform's logo and the chatter's name in their colour (not clickable)."""
        from PySide6.QtWidgets import QWidgetAction

        from sprigcast.app import platform_logos

        row = QWidget(menu)
        row.setStyleSheet("background: transparent;")
        line = QHBoxLayout(row)
        line.setContentsMargins(12, 6, 12, 6)
        line.setSpacing(8)
        logo = QLabel()
        logo.setPixmap(platform_logos.mark(message.platform, 16, max(2.0, self.devicePixelRatioF())))
        line.addWidget(logo)
        name = QLabel(message.user)
        name.setTextFormat(Qt.TextFormat.PlainText)
        colour = theme.ink_on(readable_colour(message.color, message.user), theme.PANEL)
        name.setStyleSheet(f"color: {colour}; font-weight: 800; background: transparent;")
        line.addWidget(name, 1)
        head = QWidgetAction(menu)
        head.setDefaultWidget(row)  # (left enabled: a disabled row would grey the logo)
        return head

    def contextMenuEvent(self, event) -> None:  # noqa: N802 (Qt naming)
        message = self.message_at(event.pos())
        if message is None:
            return
        self._show_line_menu(message, event.globalPos())

    def _show_line_menu(self, message: ChatMessage, spot) -> None:
        menu = self.line_menu(message)
        theme.rounded_menus(menu)
        menu.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        menu.popup(spot)  # popup(), not exec(): no second event loop inside the click

    def at_bottom(self) -> bool:
        bar = self.verticalScrollBar()
        return bar.value() >= bar.maximum() - 4

    def add(self, message: ChatMessage) -> None:
        """A new line: kept now, drawn with the others that arrive in the same FLUSH_MS."""
        if message.platform in self.away:
            self.away[message.platform].append(message)
            return
        self.messages.append(message)
        self._urls.update(message.images)
        self._pending.append(message)
        if self._moving and not self._move.isActive() and any(k in self._moving for _s, _e, k in message.emotes):
            self._wake_moving()
        if len(self._pending) > KEEP:
            del self._pending[:-KEEP]
        if not self._flush.isActive():
            self._flush.start()

    def _html(self, message: ChatMessage, before: ChatMessage | None) -> str:
        if self.look.style != "classic":
            return message_html(message, self.mixed, self.names, self.look)
        self._cut_at = self.viewport().width()
        room = max(160, self._cut_at - chat_lines.LEFT - chat_lines.RIGHT - (chat_lines.INDENT if self.mixed else 0))
        return chat_lines.line_html(message, before, self._indents(), self.names, self.look, room,
                                    id(message) in self._opened)

    def _indents(self) -> bool:
        """Classic: do lines start with a logo, their words in under the name?"""
        return self.mixed and self.look.logos

    def _redraw_in_place(self) -> None:
        """Every kept line again, with the page where it was."""
        stay, at = self.at_bottom(), self.verticalScrollBar().value()
        self.redraw()
        if not stay:
            self.verticalScrollBar().setValue(at)

    def _cut_again(self) -> None:
        if abs(self.viewport().width() - self._cut_at) > 12 and any(chat_lines.is_bot(m) for m in self.messages):
            self._redraw_in_place()

    def flush(self) -> None:
        """Draw the waiting lines in one go."""
        from PySide6.QtGui import QTextCursor

        self._flush.stop()
        pending, self._pending = self._pending, []
        if not pending:
            return
        stay = self.at_bottom()
        self._drawn += sum(len(m.emotes) + self.mixed for m in pending)
        if self._given > EMOTE_CACHE or (stay and self._drawn > DRAWN_MOST):  # (not while you read further up)
            self._fresh_cache()  # redraws every kept line, the waiting ones included
        else:
            document = self.document()
            cursor = QTextCursor(document)
            cursor.beginEditBlock()  # one change for the whole batch: laid out once
            cursor.movePosition(QTextCursor.MoveOperation.End)
            at = len(self.messages) - len(pending) - 1
            before = self.messages[at] if at >= 0 else None
            for message in pending:
                if not document.isEmpty():
                    cursor.insertBlock(cursor.blockFormat(), cursor.charFormat())
                cursor.insertHtml(self._html(message, before))
                self._wash_with(cursor, message, before)
                before = message
            cursor.endEditBlock()
        if stay:
            self.to_bottom()
        else:
            self.jump.show()
            self._place_jump()

    def _sit_low(self) -> None:
        """Classic: a few lines sit at the bottom, by the box you type in, and new ones push them up."""
        frame = self.document().rootFrame()
        fmt = frame.frameFormat()
        now = fmt.topMargin()
        want = 6.0
        if self.look.style == "classic" and self.messages:
            want = max(want, self.viewport().height() - (self.document().size().height() - now) - 1)
        if abs(want - now) >= 1:
            fmt.setTopMargin(want)
            fmt.setBottomMargin(6 if self.look.style == "classic" else 0)
            frame.setFrameFormat(fmt)

    def to_bottom(self) -> None:
        self._sit_low()
        self.verticalScrollBar().setValue(self.verticalScrollBar().maximum())
        self.jump.hide()

    def _scrolled(self) -> None:
        self.quick.hide()  # the line moved out from under it; the next mouse move finds the new one
        if self.jump.isVisible() and self.at_bottom():
            self.jump.hide()

    def _place_jump(self) -> None:
        self.jump.adjustSize()
        self.jump.move((self.width() - self.jump.width()) // 2, self.height() - self.jump.height() - 10)
        self.jump.raise_()

    def resizeEvent(self, event) -> None:  # noqa: N802 (Qt naming)
        following = self.at_bottom()
        super().resizeEvent(event)
        if self.look.style == "classic" and self._cut_at and abs(self.viewport().width() - self._cut_at) > 12:
            self._recut.start()  # (a bot's two lines are cut for the width)
        if not self.verticalScrollBar().maximum() or self.document().rootFrame().frameFormat().topMargin() > 6:
            self._sit_low()
        if following:  # a smaller window keeps the newest line in sight
            self.verticalScrollBar().setValue(self.verticalScrollBar().maximum())
        if self.jump.isVisible():
            self._place_jump()

    def _fresh_cache(self) -> None:
        """Start the page over (the document keeps every picture it was given), then redraw what's on screen.
        The pictures still in use come straight from memory, so nothing is downloaded again: before this,
        a start-over re-requested every emote on the UI thread and froze the window for 2 s (2026-11-18)."""
        self._given = self._drawn = 0
        self._urls = {k: v for m in self.messages for k, v in m.images.items()}
        self.document().clear()  # also drops the pictures it holds
        self.redraw()

    def remove(self, *, message_id: str = "", user_id: str = "", platform: str = "", everything: bool = False,
               user: str = "") -> None:
        """A moderator deleted a message, timed someone out, or cleared chat (on one platform).
        Only those lines leave the page; the rest isn't rebuilt (a full redraw cost 60 ms on a Twitch clear)."""
        from PySide6.QtGui import QTextCursor

        def goes(m: ChatMessage) -> bool:
            if platform and m.platform != platform:
                return False
            return (everything or bool(message_id and m.id == message_id) or bool(user_id and m.user_id == user_id)
                    or bool(user and not m.notice and m.user.lower() == user))  # a hidden account, by name

        for name, lines in self.away.items():
            self.away[name] = deque((m for m in lines if not goes(m)), maxlen=KEEP)
        self.flush()
        gone = [i for i, m in enumerate(self.messages) if goes(m)]
        if not gone:
            return
        self.quick.hide()  # its line may be the one leaving
        document = self.document()
        old, left = list(self.messages), set(gone)
        nameless = self.look.style == "classic" and any(
            i + 1 < len(old) and i + 1 not in left and chat_lines.together(old[i], old[i + 1], self.names) for i in gone)
        if document.blockCount() != len(self.messages) or len(gone) == len(self.messages) or nameless:
            self.messages = deque((m for m in self.messages if not goes(m)), maxlen=KEEP)
            self.redraw()
            return
        stay = self.at_bottom()
        cursor = QTextCursor(document)
        cursor.beginEditBlock()
        for i in reversed(gone):  # from the bottom up, so the earlier block numbers still hold
            block = document.findBlockByNumber(i)
            cursor.setPosition(block.position())
            if block.next().isValid():
                cursor.setPosition(block.next().position(), QTextCursor.MoveMode.KeepAnchor)
            else:  # the last line: take the break before it instead
                cursor.setPosition(block.previous().position() + block.previous().length() - 1)
                cursor.setPosition(block.position() + block.length() - 1, QTextCursor.MoveMode.KeepAnchor)
            cursor.removeSelectedText()
        cursor.endEditBlock()
        self.messages = deque((m for m in self.messages if not goes(m)), maxlen=KEEP)
        if stay:
            self.to_bottom()

    def put_away(self, platform: str, away: bool) -> None:
        """A platform's lines leave this panel, or come back where they were. Chat on your stream keeps them."""
        if away == (platform in self.away):
            return
        self.flush()
        if away:
            self.away[platform] = deque((m for m in self.messages if m.platform == platform), maxlen=KEEP)
            self.remove(platform=platform, everything=True)
        else:
            back = sorted([*self.messages, *self.away.pop(platform)], key=lambda m: m.at or 0)
            self._urls.update((k, v) for m in back for k, v in m.images.items())
            self.messages = deque(back, maxlen=KEEP)
            self.redraw()

    def redraw(self) -> None:
        self.quick.hide()
        self._pending.clear()  # every kept line is drawn below
        self._flush.stop()
        self.hovered = -1
        self._opened &= {id(m) for m in self.messages}
        lines = list(self.messages)
        self.setHtml("".join(self._html(m, lines[i - 1] if i else None) for i, m in enumerate(lines)))
        self.document().setDocumentMargin(0)
        block = self.document().firstBlock()
        for i, message in enumerate(lines):
            self._wash(block, message, lines[i - 1] if i else None)
            block = block.next()
        self.to_bottom()

    def _washed(self, message: ChatMessage) -> bool:
        """Does the line get the soft green wash? In Bubbles its bubble turns green instead (paintEvent)."""
        return self.look.style != "bubbles" and mentions(message.text, self.names)

    def set_look(self, look: Look) -> None:
        if look != self.look:
            self.look = look
            if not look.moving:
                self._move.stop()
                self._moving_at.clear()
            else:
                self._wake_moving()
            self._fresh_cache()  # starts the page over, so the logos come again at the new size

    def paintEvent(self, event) -> None:  # noqa: N802 (Qt naming)
        """Bubbles: a rounded card behind each line, drawn under the text (the page itself is see-through)."""
        if self.look.style == "bubbles" and self.messages:
            from PySide6.QtCore import QRectF
            from PySide6.QtGui import QPainter

            painter = QPainter(self.viewport())
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            painter.setPen(Qt.PenStyle.NoPen)
            layout, shift = self.document().documentLayout(), -self.verticalScrollBar().value()
            top, bottom = event.rect().top(), event.rect().bottom()
            first = self.cursorForPosition(event.rect().topLeft()).block()  # skip what's scrolled away
            messages = self.messages if self.document().blockCount() == len(self.messages) else ()
            block, number = first, first.blockNumber()
            plain, notice, mention = QColor(theme.RAISED), QColor(theme.SELECT_SOFT), QColor(theme.SELECT_SOFT)
            plain.setAlpha(200)
            dx = BUBBLE_INSET
            while block.isValid():
                box = layout.blockBoundingRect(block).translated(0, shift)
                if box.top() > bottom:
                    break
                text = block.layout().boundingRect().translated(box.topLeft())  # the words, without the margins
                if box.bottom() >= top and text.height() > 0:
                    message = messages[number] if number < len(messages) else None
                    fill = plain
                    if message is not None and message.notice:
                        fill = notice
                    elif message is not None and mentions(message.text, self.names):
                        fill = mention
                    painter.setBrush(fill)
                    bubble = QRectF(dx, text.top() - BUBBLE_PAD, self.viewport().width() - 2 * dx,
                                    text.height() + 2 * BUBBLE_PAD)
                    painter.drawRoundedRect(bubble, BUBBLE_RADIUS, BUBBLE_RADIUS)
                block, number = block.next(), number + 1
            painter.end()
        elif self.look.style == "classic" and self.messages:
            chat_lines.paint(self, event)
        super().paintEvent(event)

    def _wash(self, block, message: ChatMessage, before: ChatMessage | None) -> None:
        """Lines that mention you get a soft green background across the whole width (a new line
        copies the one before it, so every line sets it either way)."""
        from PySide6.QtGui import QTextCursor

        self._wash_with(QTextCursor(block), message, before)

    def _wash_with(self, cursor, message: ChatMessage, before: ChatMessage | None) -> None:
        """The line's wash, and its spacing for the Look (set on the block: a new line copies the one before,
        so the HTML margin alone doesn't hold)."""
        fmt, on = cursor.blockFormat(), self._washed(message)
        if self.look.style == "classic":
            chat_lines.shape(fmt, message, before, self._indents(), self.names)
            cursor.setBlockFormat(fmt)
            return
        vertical, side = self.look.spacing
        changed = (fmt.topMargin(), fmt.bottomMargin(), fmt.leftMargin(), fmt.rightMargin()) != \
            (vertical, vertical, side, side)
        if changed:
            fmt.setTopMargin(vertical)
            fmt.setBottomMargin(vertical)
            fmt.setLeftMargin(side)
            fmt.setRightMargin(side)
        if on:
            fmt.setBackground(QColor(theme.SELECT_SOFT))
        elif fmt.hasProperty(fmt.Property.BackgroundBrush):
            fmt.clearBackground()
        elif not changed:
            return
        cursor.setBlockFormat(fmt)

    def clear_chat(self) -> None:
        self.quick.hide()
        self._pending.clear()
        self._flush.stop()
        self.messages.clear()
        self.clear()
        self.jump.hide()

    def loadResource(self, kind, url: QUrl):  # noqa: N802 (Qt override)
        if url.scheme() in ("chatlogo", "chaticon", "chatevent", "chattag"):
            return chat_lines.picture(url.scheme(), url.path(), max(2.0, self.devicePixelRatioF()))
        if url.scheme() == "platform" and kind == QTextDocument.ResourceType.ImageResource:
            from sprigcast.app import platform_logos

            return platform_logos.mark(url.path(), self.look.mark, max(2.0, self.devicePixelRatioF()))  # logos only (V1)
        if url.scheme() == "emote" and kind == QTextDocument.ResourceType.ImageResource:
            picture = self._pictures.get(url.path())
            if picture is not None:
                self._pictures.move_to_end(url.path())
                self._given += 1
                return self._sharp(picture)
            self._fetch(url)
            return None  # drawn as a blank box until the picture arrives
        return super().loadResource(kind, url)

    def _sharp(self, image):
        """An emote's picture at exactly the size the page draws it on this screen, scaled smoothly here: the
        page's own scaling is the quick kind, and emotes came out pixelated (user 2026-11-27)."""
        ratio = max(1.0, self.devicePixelRatioF())
        height = max(1, round(self.look.emote * ratio))
        if image.height() != height:
            image = image.scaledToHeight(height, Qt.TransformationMode.SmoothTransformation)
        image.setDevicePixelRatio(ratio)
        return image

    def _fetch(self, url: QUrl) -> None:
        emote_id = url.path()
        if emote_id in self._asked or not re.fullmatch(r"[\w-]{1,64}", emote_id):
            return
        self._asked.add(emote_id)
        self._queue.append(url)
        self._next_fetch()

    def _next_fetch(self) -> None:
        from PySide6.QtNetwork import QNetworkAccessManager, QNetworkRequest

        while self._queue and self._loading < EMOTE_FETCHES:
            url = self._queue.popleft()
            address = self._urls.get(url.path()) or EMOTE_URL.format(id=url.path())
            if not address.startswith("https://"):
                continue
            if self._net is None:
                self._net = QNetworkAccessManager(self)
            self._loading += 1
            reply = self._net.get(QNetworkRequest(QUrl(address)))
            reply.finished.connect(lambda reply=reply, url=url: self._fetched(reply, url))

    def _fetched(self, reply, url: QUrl) -> None:
        from PySide6.QtGui import QImage

        self._loading -= 1
        image = QImage()
        data = reply.readAll().data()
        moving = moving_pictures(data)
        if moving is not None:
            image = moving[0][0]
            self._moving[url.path()] = moving
            while len(self._moving) > MOVING_KEEP:  # the one used longest ago shows its first picture from now on
                old, _ = self._moving.popitem(last=False)
                self._moving_at.pop(old, None)
        if moving is not None or image.loadFromData(data):
            image = _fitted(image)
            self._asked.discard(url.path())
            self._pictures[url.path()] = image
            while len(self._pictures) > EMOTE_KEEP:
                self._pictures.popitem(last=False)
            self._given += 1
            self.document().addResource(QTextDocument.ResourceType.ImageResource, url, self._sharp(image))
            self._relayout.start()
        reply.deleteLater()
        self._next_fetch()

    def _pictures_arrived(self) -> None:
        stay = self.at_bottom()
        self.document().markContentsDirty(0, self.document().characterCount())
        self.viewport().update()
        if stay:
            self.to_bottom()
        self._wake_moving()

    # Animated emotes: every MOVING_MS the page is given the picture each one shows now, and painted again. Nothing
    # is laid out again (each keeps its size), and the timer only runs while one is on the page and it's shown.

    def _wake_moving(self) -> None:
        if self.look.moving and self._moving and self.isVisible() and not self._move.isActive():
            self._move.start()

    def showEvent(self, event) -> None:  # noqa: N802 (Qt naming)
        super().showEvent(event)
        self._wake_moving()

    def hideEvent(self, event) -> None:  # noqa: N802 (Qt naming)
        super().hideEvent(event)
        self._move.stop()

    def _move_on(self, now: float | None = None) -> None:
        import time
        from bisect import bisect_right

        used = {k for m in self.messages for _s, _e, k in m.emotes if k in self._moving} if self._moving else ()
        if not used or not self.look.moving or not self.isVisible():
            self._move.stop()  # (a new line with one, or being shown again, starts it)
            return
        now = time.monotonic() if now is None else now
        document, changed = self.document(), False
        for key in used:
            frames, ends, total = self._moving[key]
            at = min(len(frames) - 1, bisect_right(ends, now % total))
            if self._moving_at.get(key) != at:
                self._moving_at[key] = at
                self._moving.move_to_end(key)
                document.addResource(QTextDocument.ResourceType.ImageResource, QUrl(f"emote:{key}"),
                                     self._sharp(frames[at]))
                changed = True
        if changed:
            self.viewport().update()


def _fitted(image):
    """An emote's picture at a size the panel draws (big source pictures aren't kept big)."""
    if image.height() > 4 * EMOTE_SIZE or image.width() > 16 * EMOTE_SIZE:
        return image.scaledToHeight(2 * EMOTE_SIZE, Qt.TransformationMode.SmoothTransformation)
    return image


def moving_pictures(data: bytes) -> tuple[list, list[float], float] | None:
    """An animated emote's bytes (GIF or WebP) -> (its pictures, when each ends in seconds, how long it all
    takes), at most MOVING_FRAMES of them; None when it has one picture or can't be read."""
    from sprigcast.sources.image import _reader

    reader = _reader(data)
    if not reader.supportsAnimation():
        return None
    read: list[tuple[object, float]] = []
    while len(read) < 400:
        image = reader.read()
        if image.isNull():
            break
        read.append((image, max(20, reader.nextImageDelay() or 100) / 1000.0))
    if len(read) < 2:
        return None
    step = -(-len(read) // MOVING_FRAMES)
    frames, ends, total, waited = [], [], 0.0, 0.0
    for i, (image, seconds) in enumerate(read):
        waited += seconds
        if i % step == step - 1 or i == len(read) - 1:
            total += waited
            waited = 0.0
            if image.height() > 2 * EMOTE_SIZE:  # kept at the size they're drawn: 30 of them stay small
                image = image.scaledToHeight(2 * EMOTE_SIZE, Qt.TransformationMode.SmoothTransformation)
            frames.append(image)
            ends.append(total)
    return frames, ends, total


def saved_names() -> dict[str, str]:
    """The channel names typed in "Chat from", by platform (older Twitch-only settings carried over)."""
    settings = QSettings()
    try:
        names = json.loads(str(settings.value(NAMES, "") or "{}"))
    except ValueError:
        names = {}
    names = {k: str(v) for k, v in names.items() if k in PLATFORMS and v} if isinstance(names, dict) else {}
    old = str(settings.value(OLD_CHANNEL, "") or "")
    if old and "twitch" not in names:
        names["twitch"] = old
    return names


def save_names(names: dict[str, str]) -> None:
    """Keep the Chat From names. A YouTube or Kick name you clear stays cleared: signing in there doesn't fill it
    again (service_signin.CHAT_OFF); typing one turns that off."""
    from sprigcast.output import service_signin

    settings = QSettings()
    before = saved_names()
    for service in ("youtube", "kick"):
        if before.get(service) and not names.get(service):
            settings.setValue(service_signin.CHAT_OFF.format(service), True)
        elif names.get(service):
            settings.remove(service_signin.CHAT_OFF.format(service))
    settings.setValue(NAMES, json.dumps({k: v for k, v in names.items() if v}))
    settings.remove(OLD_CHANNEL)



def _scrolls(page: QWidget, buttons) -> QWidget:
    """(Lichen, Ubuntu build 21: Paste a Link's help drawn over its box and cut by Cancel/Use in a short chat
    panel) a form's words keep their own height and scroll when the panel is shorter, so nothing overlaps; its
    Cancel / Use row stays in sight right under them. With room, the form sits in the middle as before."""
    from PySide6.QtWidgets import QFrame, QScrollArea, QSizePolicy

    class _Holder(QWidget):
        """Caps the words' scroll area at the words' own height for this width, so with room there is no
        scroll bar and the words sit together; shorter than that, they scroll and the buttons stay put."""

        def resizeEvent(self, event) -> None:
            lay = page.layout()
            width = max(1, self.width())
            whole = lay.totalHeightForWidth(width) if lay.hasHeightForWidth() else lay.totalSizeHint().height()
            scroll.setMaximumHeight(max(whole, lay.totalMinimumSize().height()) + 2)
            super().resizeEvent(event)

    page.setObjectName("chatForm")
    scroll = QScrollArea()
    scroll.setWidgetResizable(True)
    scroll.setFrameShape(QFrame.Shape.NoFrame)
    scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    scroll.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
    scroll.setStyleSheet("QScrollArea { background: transparent; } QScrollArea > QWidget#qt_scrollarea_viewport,"
                         " #chatForm { background: transparent; }" + theme.SCROLL_BARS)
    scroll.setWidget(page)
    holder = _Holder()
    holder.setObjectName("chatFormHolder")
    holder.setStyleSheet("#chatFormHolder { background: transparent; }")
    box = QVBoxLayout(holder)
    box.setContentsMargins(0, 0, 0, 8)
    box.setSpacing(6)
    box.addStretch(1)
    box.addWidget(scroll, 100)
    buttons.setContentsMargins(8, 0, 8, 0)
    box.addLayout(buttons)
    box.addStretch(2)
    return holder

class _SayLine(QLineEdit):
    """The Message field inside the rounded box: bare itself, the box's edge goes green while you type."""

    def __init__(self, box: QFrame):
        super().__init__()
        self._box = box
        self.setStyleSheet(f"QLineEdit {{ background: transparent; border: none; padding: 0 4px; color: {theme.TEXT_BRIGHT};"
                           f" font-weight: 600; placeholder-text-color: {theme.LABEL}; }}")

    def focusInEvent(self, event) -> None:  # noqa: N802
        super().focusInEvent(event)
        self._typing(True)

    def focusOutEvent(self, event) -> None:  # noqa: N802
        super().focusOutEvent(event)
        self._typing(False)

    def _typing(self, on: bool) -> None:
        self._box.setProperty("typing", on)
        self._box.setStyle(self._box.style())


class ChatPanel(QWidget):
    """The Chat panel's body. Nothing connects or loads until the panel is first shown (activate)."""

    signed_in = Signal(str, object)  # a platform signed in to from here, and its service_signin.Fetched (its key)

    def __init__(self):
        from sprigcast.chat.hub import ChatHub

        super().__init__()
        # The readers live in the hub, shared with chat sources on your stream (sources/chat.py).
        self.hub = ChatHub(self.reading, self)
        self._was_live: set[tuple[str, str]] = set()  # (platform, channel) chats that have read since starting
        self.web = None
        self.active = False
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # Version 1: where chat comes from sits in a dark strip of its own: a dot for how it's reading, then each
        # platform's logo (logos only, its channel in the tooltip), Mod and ⋯ at the right.
        strip = self.source_strip = QFrame()
        strip.setObjectName("chatSource")
        # (0.8 flat layout) a flat line of its own, with the line under it
        strip.setStyleSheet(f"#chatSource {{ background: transparent; border: none; border-bottom: 1px solid {theme.PANE_LINE};"
                            f" border-radius: 0px; }}")
        top = QHBoxLayout(strip)
        top.setContentsMargins(12, 5, 6, 5)
        top.setSpacing(6)
        self.where = QLabel("")
        self.where.setStyleSheet(f"color: {theme.MUTED}; background: transparent;")
        top.addWidget(self.where)
        top.addStretch(1)
        # The logos, the shield and the menu: at the right of the card's own head beside the tabs (panels.PanelCard
        # places them), or here in a window of its own.
        self.head_tools = QWidget()
        self.head_tools.setStyleSheet("background: transparent;")
        tools = self._tools = QHBoxLayout(self.head_tools)
        tools.setContentsMargins(0, 0, 0, 0)
        tools.setSpacing(2)
        self.on_pop: Callable[[], None] | None = None  # the card's Pop Out and Close, in the menu while it's there
        self.on_close: Callable[[], None] | None = None
        self.chips: dict[str, SourceChip] = {}
        self.logos = QHBoxLayout()
        self.logos.setSpacing(3)
        tools.addLayout(self.logos)
        self.fold = LogosFold()
        self.fold.clicked.connect(self._open_fold)
        self.fold.hide()
        tools.addWidget(self.fold)
        self.more = QPushButton()
        self.more.setIcon(icons.icon("outline:dots", theme.TEXT, 18))
        self.more.setIconSize(QSize(18, 18))
        self.more.setAccessibleName(tr("Chat menu"))
        self.more.setToolTip(tr("Channels, look and what's hidden"))
        self.more.setStyleSheet(theme.line_button_style(28))
        self.more.setFixedSize(28, 28)
        self.more.setCursor(Qt.CursorShape.PointingHandCursor)
        self.more.clicked.connect(self._open_menu)
        QTimer.singleShot(MENU_READY_MS, self, lambda: self._ready_menu() if self.isVisible() else None)
        # (Petal pc-08 "Shield button") the shield, the protection level and Home's count, in place of the Mod pill:
        # it opens Moderation's card beside chat
        from sprigcast.app.mod_shield import ShieldButton

        self.mod_toggle = ShieldButton()
        self.mod_toggle.toggled.connect(self._mod_toggled)
        self.mod_toggle.hide()
        self._shield_card = None
        self._shield_tick = QTimer(self, interval=5000)  # the count while the pill shows (reads, no web calls)
        self._shield_tick.timeout.connect(lambda: self.mod_toggle.show_state())
        self.cleared.connect(self._chat_cleared)
        self.mod_toggle.set_short(True)  # (Petal) the shield alone; how many wait still shows beside it
        tools.addWidget(self.mod_toggle)
        tools.addWidget(self.more)
        top.addWidget(self.head_tools)
        root.addWidget(strip)
        self.fix_bar = FixBar()
        self.fix_bar.pressed.connect(self.sign_in)
        root.addWidget(self.fix_bar)

        self.pages = QStackedWidget()
        self.pages.setObjectName("chatWell")
        self.pages.setStyleSheet(WELL_STYLE)
        self.pages.setContentsMargins(4, 0, 4, 0)
        root.addWidget(self.pages, 1)
        self.empty = self._empty_page()
        self.link_page = self._link_page()
        self.names_page = self._names_page()
        self.view = ChatView()
        self.web_holder = QWidget()
        QVBoxLayout(self.web_holder).setContentsMargins(0, 0, 0, 0)
        for page in (self.empty, self.link_page, self.names_page, self.view, self.web_holder):
            self.pages.addWidget(page)
        root.addWidget(self._say_row())
        self.pages.currentChanged.connect(lambda _: self._show_say())

        from sprigcast.output import twitch_auth

        twitch_auth.account_events().changed.connect(self._account_changed)
        from sprigcast.output import stream_details

        self._named: set[str] = set()  # sign-ins already checked this run for a chat to follow
        stream_details.account_events().changed.connect(self._signed_in)
        self.hub.message.connect(self.view.add)
        self.hub.deleted.connect(lambda platform, mid: self.view.remove(platform=platform, message_id=mid))
        self.hub.cleared.connect(lambda platform, uid: self.view.remove(platform=platform, user_id=uid,
                                                                        everything=not uid))
        self.hub.changed.connect(self._hub_changed)
        self.hub.hid.connect(lambda name: self.view.remove(user=name))
        self.view.hide_asked.connect(self.hub.hide)
        self.view.reply_asked.connect(self.reply_to)
        self.view.user_asked.connect(self.show_user)
        self.view.pin_asked.connect(self.pin)
        self.pinned.connect(self._pinned)
        self.view.can_reply = lambda message: self.say_row.isVisibleTo(self) and bool(self._mine(message.platform)) \
            and any(platform == message.platform for platform, _ in self._say_targets())
        self.view.powers = self.powers
        self.view.moderate_asked.connect(self.moderate)
        self.acted.connect(self._acted)
        self.needs_allow.connect(self._offer_allow)

        self._prepare_link()

    def _prepare_link(self) -> None:
        """With a chat link saved, its browser is made now, while the window is still being built.

        Starting the browser engine takes about a second on the window's thread: done when the link was picked
        mid-stream, the window stopped for 1.3 s and the stream hitched (PC, live, 2026-11-21). At start-up
        nobody sees it. No page is loaded until the link is shown. (That the whole window also vanished and came
        back is fixed in WebDockBody: the browser is a window of its own.)
        SPRIGCAST_CHAT_LINK_LATE=1 goes back to making it when first shown."""
        import os
        import time

        from sprigcast.app.custom_docks import WebDockBody, web_engine_available

        if not str(QSettings().value(LINK, "") or "") or os.environ.get("SPRIGCAST_CHAT_LINK_LATE") == "1":
            return
        if not web_engine_available():
            return
        began = time.perf_counter()
        try:
            self.web = WebDockBody("about:blank")
            self.web_holder.layout().addWidget(self.web)
            self.web.ensure_loaded()
        except Exception:  # only a head start: the link still opens the old way
            log.warning("chat: couldn't make the link's browser ahead", exc_info=True)
            return
        log.info("chat: the link's browser was made ahead, before the window (%d ms)",
                 (time.perf_counter() - began) * 1000)

    # The mod bar (Twitch) ---------------------------------------------------------------

    cleared = Signal(str)  # "" once Twitch emptied your chat, else why not (from the worker)

    def _mod_channel(self) -> str:
        """Your Twitch chat, when the panel reads it and you're signed in there; else ""."""
        if self.source()[0] != "chat" or not self._mine("twitch"):
            return ""
        return str(self.hub.names().get("twitch") or self._mine("twitch"))

    def _show_mod_bar(self) -> None:
        channel = self._mod_channel()
        self.mod_toggle.setVisible(bool(channel))
        if channel:
            self.mod_toggle.show_state()
            self._shield_tick.start()
        else:
            self._shield_tick.stop()
            if self.mod_toggle.isChecked():
                self.mod_toggle.setChecked(False)

    def _mod_toggled(self, on: bool) -> None:
        """The shield pressed: its card beside chat, or away again."""
        if not on:
            if self._shield_card is not None and self._shield_card.isVisible():
                self._shield_card.close()
            return
        import time

        if self._shield_card is not None and time.monotonic() - self._shield_card.closed_at < 0.3:
            self.mod_toggle.setChecked(False)  # (the press that closed the card: it stays closed)
            return
        if self._shield_card is None:
            from sprigcast.app.mod_shield import ShieldCard

            self._shield_card = ShieldCard(self._open_moderation, clear_chat=self._clear_chat,
                                           channel=self._mod_channel, parent=self)
            self._shield_card.closed.connect(lambda: self.mod_toggle.setChecked(False))
            self._shield_card.changed.connect(lambda: self.mod_toggle.show_state())
        self._shield_card.place_beside(self)

    def _open_moderation(self) -> None:
        main = self.window()
        go = getattr(main, "open_moderation", None)
        if go is not None:
            go()

    def _clear_chat(self) -> None:
        """The shield card's Clear Chat (it asked "Sure?" already): empties your Twitch chat on a worker."""
        from sprigcast.core import workers
        from sprigcast.output import twitch_auth

        channel = self._mod_channel()
        if not channel:
            return

        def work():
            try:
                twitch_auth.clear_chat(channel)
                self.cleared.emit("")
            except Exception as exc:  # worded for you, or a surprise
                self.cleared.emit(str(exc) or "That didn't work")

        workers.run(work, name="chat-clear")

    def _chat_cleared(self, problem: str) -> None:
        self._say_so(problem or "Chat cleared", bad=bool(problem))
        if not problem:
            from sprigcast.chat import mod_log

            mod_log.note("clear", "twitch", by="you")

    # Chatting back -----------------------------------------------------------------------

    sent = Signal(str)  # "" when sent, else why not (from the sending thread)
    slashed = Signal(str, bool)  # a slash command's note, and whether something went wrong (from the worker)

    def _say_row(self) -> QWidget:
        """A box under the chat to say something on Twitch or Kick as your signed-in account."""
        row = QWidget()
        row.setObjectName("chatSay")
        row.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        row.setStyleSheet(f"#chatSay {{ background: transparent; border-top: 1px solid {theme.PANE_LINE}; }}")
        around = QHBoxLayout(row)
        around.setContentsMargins(8, 9, 8, 9)
        box = QFrame()  # one rounded box: where to send, the words, emoji, Send
        box.setObjectName("chatBox")
        box.setFixedHeight(40)
        box.setStyleSheet(f"#chatBox {{ background: {theme.FIELD}; border: 1px solid {theme.FIELD_EDGE}; border-radius: 20px; }}"
                          f"#chatBox[typing=\"true\"] {{ border-color: {theme.ACCENT}; }}")
        self.say_box = box
        around.addWidget(box)
        layout = QHBoxLayout(box)
        layout.setContentsMargins(6, 0, 5, 0)
        layout.setSpacing(2)
        self._say_on = ""  # the platform a message goes to, when there's more than one to choose from
        self.say_where = QPushButton("")  # its chat's logo: click to change where you're chatting
        self.say_where.setStyleSheet(
            f"QPushButton {{ background: {theme.RAISED}; border: none; border-radius: 14px; padding: 0;"
            " min-width: 46px; max-width: 46px; min-height: 28px; max-height: 28px; }"
            f"QPushButton:hover {{ background: {theme.RAISED_HOVER}; }}")
        self.say_where.setCursor(Qt.CursorShape.PointingHandCursor)
        self.say_where.setToolTip(tr("Choose which chat you're writing in"))
        self.say_where.setIconSize(QSize(38, 20))
        # (user 2026-12-04) a small menu of your chats, All first, rather than stepping through them per click
        self.say_where.clicked.connect(self._open_say_menu)
        self.say_where.hide()
        layout.addWidget(self.say_where)
        self.say = _SayLine(box)
        self.say.setMaxLength(500)
        self.say.returnPressed.connect(self.send)
        layout.addWidget(self.say, 1)
        self.emoji = QPushButton()
        self.emoji.setIcon(icons.icon("outline:smile", theme.LABEL, 18))
        self.emoji.setIconSize(QSize(18, 18))
        self.emoji.setStyleSheet(theme.line_button_style(28))
        self.emoji.setFixedSize(28, 28)
        self.emoji.setCursor(Qt.CursorShape.PointingHandCursor)
        self.emoji.setAccessibleName(tr("Emoji"))
        self.emoji.setToolTip(tr("Emoji"))
        self.emoji.clicked.connect(self._open_emoji)
        layout.addWidget(self.emoji)
        self.say_button = QPushButton(tt("Send"))
        self.say_button.setStyleSheet(GO_STYLE + theme.SAVE_COLORS)  # (Petal) the main button: light green in both themes
        self.say_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.say_button.clicked.connect(self.send)
        layout.addWidget(self.say_button)
        self.sent.connect(self._sent)
        self.slashed.connect(self._slashed)
        self._sending = False
        row.hide()
        self.say_row = row
        return row

    def _mine(self, platform: str) -> str:
        """Your signed-in name on a platform ("" = not signed in). Settings only: no credential store."""
        if platform == "twitch":
            return self._account() or ""
        if platform in ("kick", "youtube"):
            from sprigcast.output import stream_details

            return stream_details.account(platform).lower()
        return ""

    def _say_targets(self) -> list[tuple[str, str]]:
        """(platform, channel) for each chat you can write in: the ones you're signed in to."""
        from sprigcast.chat import moderation

        if self.pages.currentWidget() is not self.view:
            return []
        names = self.hub.names()
        return [(p, names[p]) for p in moderation.CAN_SAY if names.get(p) and self._mine(p)]

    def _say_target(self) -> tuple[str, str] | None:
        """The (platform, channel) a message would go to, or None when there's nowhere to send (with All: the
        first of them)."""
        targets = self._say_targets()
        return next((t for t in targets if t[0] == self._say_on), targets[0] if targets else None)

    def _send_to(self) -> list[tuple[str, str]]:
        """Every (platform, channel) a message goes to: all your chats with All, else the one picked."""
        if self._say_on == "all":
            return self._say_targets()
        target = self._say_target()
        return [target] if target else []

    def _open_say_menu(self) -> None:
        """All, then each chat you can write in (Petal: one you can't isn't in the list). Drawn as the V1 + Add menu:
        each platform's logo on its own colour, roomy rows, your channel name at the right."""
        from sprigcast.app import menu_look

        menu = V1Menu("", self)
        theme.rounded_menus(menu)
        big = menu_look._BigIcons(24)
        big.setParent(menu)
        menu.setStyle(big)
        menu.setStyleSheet(menu_look.MENU_STYLE + "QMenu::item { padding: 8px 29px 8px 7px; }"
                           " QMenu::icon { padding-left: 8px; }")
        menu.setToolTipsVisible(True)
        targets = self._say_targets()
        menu.heading(tt("Send To"))
        if len(targets) > 1:
            act = menu.addAction(self._all_chats_icon(), tt("All Chats"))
            act.setProperty(menu_look.NOTE, str(len(targets)))
            act.setCheckable(True)
            act.setChecked(self._say_on == "all")
            act.triggered.connect(lambda: self._pick_say("all"))
            menu.addSeparator()
        for platform, name in targets:
            act = menu.addAction(self._brand_icon(platform), tr(PLATFORMS[platform][0]))
            act.setCheckable(True)
            act.setProperty(menu_look.NOTE, self._short(name))
            act.setChecked(self._say_on == platform or (self._say_on not in ("all",) and
                                                        (self._say_target() or ("",))[0] == platform))
            act.triggered.connect(lambda _=False, p=platform: self._pick_say(p))
        try:
            menu.exec(self.say_where.mapToGlobal(self.say_where.rect().topLeft()) - QPoint(0, menu.sizeHint().height() + 4))
        finally:
            menu.deleteLater()

    @staticmethod
    def _short(name: str, most: int = 14) -> str:
        """A channel name for a menu row's right, cut with … when it's long so the menu stays narrow."""
        return name if len(name) <= most else name[: most - 1] + "…"

    @staticmethod
    def _brand_icon(platform: str, size: int = 24) -> QIcon:
        """The platform's logo on its own colour (the + Add menu's tiles), sharp at 1x to 3x."""
        from sprigcast.app import platform_logos

        out = QIcon()
        for ratio in (1.0, 2.0, 3.0):
            pix = platform_logos.tile(platform, size, ratio=ratio)
            out.addPixmap(pix, QIcon.Mode.Normal)
            out.addPixmap(pix, QIcon.Mode.Disabled)  # greyed rows keep their colour: the "Soon" pill says why
        return out

    @staticmethod
    def _all_chats_icon(size: int = 24) -> QIcon:
        """All Chats: the chat bubble on the app's green, the same tile shape as the logos."""
        from sprigcast.app import icons, platform_logos

        out = QIcon()
        for ratio in (1.0, 2.0, 3.0):
            pix = QPixmap(platform_logos.tile(None, size, "", theme.ACCENT, theme.ACCENT_TEXT, ratio))
            pix.setDevicePixelRatio(ratio)
            p = QPainter(pix)
            inner = round(size * 0.62)
            off = (size - inner) / 2
            p.drawPixmap(QPointF(off, off), icons.pixmap("pack:chat", theme.ACCENT_TEXT, inner, ratio))
            p.end()
            out.addPixmap(pix)
        return out

    def _pick_say(self, platform: str) -> None:
        self._say_on = platform
        self._show_say()


    def _show_say(self) -> None:
        target = self._say_target()
        self.say_row.setVisible(target is not None)
        if target is None:
            return
        title = PLATFORMS[target[0]][0]
        self.say_where.setVisible(True)  # (user 2026-12-04) always there: it opens the menu of your chats
        every = self._say_on == "all" and len(self._say_targets()) > 1
        self._say_words = (tt("All Chats"), tt("All")) if every else (tr(title), tr(title))
        self._fit_say()
        # One short word in the box: "Chat on Twitch…" was cut in the narrow chat column (user 2026-12-04).
        self.say.setPlaceholderText(tt("Message"))
        self.say.setToolTip("\n".join(tr("Sends to {channel}'s {title} chat as you", channel=name, title=PLATFORMS[p][0])
                                      for p, name in (self._send_to() or [target])))

    _say_words = ("", "")

    def _fit_say(self) -> None:
        """The logo of the chat you write in (All Chats: the bubble) and its chevron; the name is its tooltip's."""
        target = self._say_target()
        if target is None:
            return
        every = self._say_on == "all" and len(self._say_targets()) > 1
        logo = self._all_chats_icon(20) if every else self._brand_icon(target[0], 20)
        out = QIcon()
        for ratio in (1.0, 2.0, 3.0):
            pix = QPixmap(round(38 * ratio), round(20 * ratio))
            pix.setDevicePixelRatio(ratio)
            pix.fill(Qt.GlobalColor.transparent)
            p = QPainter(pix)
            p.drawPixmap(QPointF(0, 0), logo.pixmap(QSize(20, 20), ratio))
            p.drawPixmap(QPointF(25, 4), icons.pixmap("chevron-down", theme.MUTED, 12, ratio))
            p.end()
            out.addPixmap(pix)
        self.say_where.setIcon(out)
        self.say_where.setAccessibleName(self._say_words[0])
        self.say_where.setToolTip(self._say_words[0] + "\n" + tr("Choose which chat you're writing in"))

    def _open_emoji(self) -> None:
        sheet = chat_lines.emoji_menu(self, self._type_emoji)
        spot = self.emoji.mapToGlobal(self.emoji.rect().topRight())
        sheet.move(spot.x() - sheet.width() + 4, spot.y() - sheet.height() - 10)
        sheet.show()

    def _type_emoji(self, sign: str) -> None:
        self.say.insert(sign)
        self.say.setFocus()

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._fit_strip()

    # The head's tools ------------------------------------------------------------------------

    def give_tools(self, on_pop: Callable[[], None], on_close: Callable[[], None]) -> QWidget:
        """The card takes the logos, the shield and the menu into its own head, beside the tabs."""
        self.on_pop, self.on_close = on_pop, on_close
        self._show_strip()
        return self.head_tools

    def take_tools(self) -> None:
        """Off the card (a window of its own, or put away): they come back to the strip over the chat."""
        self.on_pop = self.on_close = None
        self.source_strip.layout().addWidget(self.head_tools)
        self.head_tools.show()
        self._show_strip()

    def _show_strip(self) -> None:
        """The strip over the chat: in the card only when it has words of its own (a pasted link); in a window of
        its own while there's a chat to read. (Petal) With nothing to read, the page's Sign In cards are all there is."""
        chat = self.pages.currentWidget() is not self.empty
        self.source_strip.setVisible(chat and (self.on_pop is None or bool(self.where.text())))

    def _fit_strip(self) -> None:
        """A narrow panel: the logos fold into one with a count."""
        if not hasattr(self, "mod_toggle"):
            return
        folded = len(self.chips) > 1 and self.width() < FOLD_UNDER
        for chip in self.chips.values():
            chip.setVisible(not folded)
        self.fold.setVisible(folded)
        self.fold.show_state(list(self.chips.values()))
        self.emoji.setVisible(self.width() >= 240)

    def _open_fold(self) -> None:
        """The folded logos as a list: a tick on each whose lines show; a click does what its logo does."""
        menu = V1Menu("", self)
        theme.rounded_menus(menu)
        menu.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        for platform, chip in self.chips.items():
            action = menu.addAction(self._brand_icon(platform, 18), chip.name)
            action.setCheckable(True)
            action.setChecked(chip.shown)
            action.setToolTip(chip.toolTip())
            action.triggered.connect(lambda _=False, p=platform: self._chip_pressed(p))
        menu.setToolTipsVisible(True)
        menu.popup(self.fold.mapToGlobal(self.fold.rect().bottomLeft()))

    def send(self) -> None:
        from sprigcast.chat import moderation, slash
        from sprigcast.output import twitch_auth

        target = self._say_target()
        if target is None or self._sending:
            return
        sends = self._send_to() or [target]
        text = self.say.text().strip()
        if not text:
            return
        command = slash.parse(text)  # (user 2026-12-19) /clear, /ban name...: each site's own call, never words
        if command is None and any(p == "twitch" for p, _ in sends) and (
                not self._account() or not twitch_auth.can_send_chat()):
            self.sign_in("twitch")
            return
        video = getattr(self.hub.readers.get("youtube"), "video", "") or ""  # YouTube sends to the live video's chat
        if not video and len(sends) > 1:  # All, before YouTube's live chat is found: the others still go
            sends = [t for t in sends if t[0] != "youtube"]
        reader = self.hub.readers.get("youtube")
        videos = list(getattr(reader, "videos", None) or []) or ([video] if video else [])
        # YouTube live twice (horizontal + vertical broadcasts): your line goes in each one's chat
        sends = [(p, v) for p, name in sends for v in (videos if p == "youtube" else [name])]
        self._sending = True
        self.say.setEnabled(False)
        from sprigcast.core import workers

        if command is not None:
            workers.run(lambda: self.slashed.emit(*slash.run(command, sends)), name="chat-send")
            return
        text = slash.plain(text)  # "//x" sends "/x"

        def work():
            try:
                for where, name in sends:  # All: each chat in turn, stopping at the first that can't take it
                    moderation.say(where, name, text)
                self.sent.emit("")
            except moderation.NeedsAllow as exc:
                self.sent.emit(str(exc))
                self.needs_allow.emit(exc.platform, str(exc))
            except Exception as exc:  # worded for you, or a surprise
                self.sent.emit(str(exc) or "Couldn't send")

        workers.run(work, name="chat-send")

    def _slashed(self, note: str, bad: bool) -> None:
        """A slash command ran (or couldn't): what happened on each place, in the panel's top line."""
        self._sending = False
        self.say.setEnabled(True)
        if not bad:
            self.say.clear()
        self.say.setToolTip(note if bad else "")
        self._say_so(note, bad=bad)
        self.say.setFocus()

    def _sent(self, problem: str) -> None:
        self._sending = False
        self.say.setEnabled(True)
        if problem:
            self.say.setToolTip(tr(problem))
            self._say_so(problem, bad=True)
        else:
            self.say.clear()
            self.say.setToolTip("")
        self.say.setFocus()

    def _say_so(self, text: str, bad: bool = False) -> None:
        """A few words in the panel's top line for five seconds (what was done, or why it wasn't)."""
        self._where(tr("<span style='color:{value}'>●</span> {value2}", value=theme.BAD if bad else theme.ACCENT, value2=html.escape(text)))
        QTimer.singleShot(5000, self, self._show_states)

    # Moderating ---------------------------------------------------------------------------

    acted = Signal(object, str, int, str)  # the ChatMessage, the action, seconds, "" or why not (from the worker)
    needs_allow = Signal(str, str)  # a platform whose sign-in doesn't allow it yet, and the words for that

    def powers(self, message: ChatMessage) -> tuple[str, ...]:
        """What you may do to a line's sender: nothing to yourself, to events, or where you aren't signed in."""
        from sprigcast.chat import moderation

        mine = self._mine(message.platform)
        if (not mine or message.notice or not message.user_id or message.user.lower().lstrip("@") == mine.lstrip("@")
                or "broadcaster" in message.badges):  # never on the channel's owner (you, or whoever's chat it is)
            return ()
        return moderation.POWERS.get(message.platform, ())

    def show_user(self, message: ChatMessage) -> None:
        """The chatter's card, next to the panel: who they are, their lines this stream, and what you can do."""
        from sprigcast.app.chat_user_card import UserCard

        lines = [m for m in self.view.messages if m.platform == message.platform and not m.notice
                 and ((message.user_id and m.user_id == message.user_id) or m.user == message.user)]
        old = getattr(self, "_user_card", None)
        if old is not None:
            try:
                old.close()
            except RuntimeError:  # already closed and gone
                pass
        user_card = UserCard(message, lines, self.powers(message), self.view.can_reply(message), self.window())
        user_card.replied.connect(self.reply_to)
        user_card.hidden.connect(self.hub.hide)
        user_card.moderated.connect(self.moderate)
        user_card.show()
        self._user_card = user_card  # one at a time is plenty; the newest stays referenced

    def moderate(self, message: ChatMessage, action: str, seconds: int = 0) -> None:
        """Timeout, ban, delete or block from a chat line, on a worker; the top line says how it went."""
        from sprigcast.chat import moderation
        from sprigcast.core import workers

        channel = self.hub.names().get(message.platform)
        if message.platform == "youtube":  # YouTube works on the live video's chat (the one the line came from)
            channel = message.room or getattr(self.hub.readers.get("youtube"), "video", "") or ""
        if not channel or action not in self.powers(message):
            return

        def work():
            try:
                moderation.act(message.platform, channel, action, user_id=message.user_id, message_id=message.id,
                               seconds=seconds, text=message.text)
                self.acted.emit(message, action, seconds, "")
            except moderation.NeedsAllow as exc:
                self.acted.emit(message, action, seconds, str(exc))
                self.needs_allow.emit(exc.platform, str(exc))
            except Exception as exc:  # worded for you, or a surprise
                self.acted.emit(message, action, seconds, str(exc) or "That didn't work")

        workers.run(work, name="chat-moderate")

    pinned = Signal(str, str)  # (whose line was pinned, "" or why not), from the worker

    def pin(self, message: ChatMessage) -> None:
        """Pin a Twitch line at the top of chat until the stream ends."""
        from sprigcast.chat import moderation, pins
        from sprigcast.core import workers

        channel = self.hub.names().get(message.platform)
        if message.platform != "twitch" or not channel or not message.id:
            return

        def work():
            try:
                pins.pin(message.id, channel=channel)
                self.pinned.emit(message.user, "")
            except moderation.NeedsAllow as exc:
                self.pinned.emit(message.user, str(exc))
                self.needs_allow.emit(exc.platform, str(exc))
            except Exception as exc:  # worded for you, or a surprise
                self.pinned.emit(message.user, str(exc) or tr("That didn't work"))

        workers.run(work, name="chat-pin")

    def _pinned(self, user: str, problem: str) -> None:
        self._say_so(problem or tr("Pinned {user}'s message", user=user), bad=bool(problem))

    def _acted(self, message: ChatMessage, action: str, seconds: int, problem: str) -> None:
        from sprigcast.chat import mod_log, moderation

        if problem:
            self._say_so(problem, bad=True)
            return
        if action == "delete":
            self.hub._deleted(message.platform, message.id)
        elif action in ("timeout", "ban"):  # the platform says so too; this is at once
            self.hub._cleared(message.platform, message.user_id)
        else:  # blocked: Twitch keeps their lines in your own chat, so they're hidden here as well
            self.hub.hide(message.user)
        done = {"timeout": f"{message.user} timed out for {moderation.length_words(seconds)}",
                "ban": f"{message.user} banned", "delete": f"Deleted {message.user}'s message",
                "block": f"{message.user} blocked"}[action]
        self._say_so(done)
        mod_log.note(action, message.platform, by="you", user=message.user, seconds=seconds)  # Tools > Chat > Moderation

    def _offer_allow(self, platform: str, text: str) -> None:
        """A sign-in from before SprigCast asked for chat or moderation: offer the sign-in that allows it."""
        if platform != "kick":
            self.sign_in(platform)
            return
        from sprigcast.app.signin_dialog import SignInDialog
        from sprigcast.output import service_signin

        if getattr(self, "_allowing", False):
            return
        self._allowing = True
        QSettings().setValue(service_signin.KICK_POWERS, True)  # this and later Kick sign-ins ask for both
        dialog = SignInDialog("kick", self.window(), begin=lambda s: service_signin.begin(s, keep=True),
                              gives=("Chat",))
        try:
            if dialog.exec():
                self._say_so("Kick allowed it. Try again.")
        finally:
            self._allowing = False
            dialog.deleteLater()

    @property
    def readers(self) -> dict[str, object]:
        return self.hub.readers

    @property
    def states(self) -> dict[str, str]:
        return self.hub.states

    # Pages ------------------------------------------------------------------------------

    def _buttons(self, *specs) -> QHBoxLayout:
        row = QHBoxLayout()
        row.setSpacing(8)
        row.addStretch(1)
        for text, style, slot in specs:
            button = QPushButton(tt(text))
            button.setMinimumWidth(button.sizeHint().width())  # never cut a word off
            button.setStyleSheet(style + (theme.CANCEL_COLORS if text == "Cancel" else ""))  # (user 2026-12-03)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.clicked.connect(slot)
            row.addWidget(button)
        return row

    def _empty_page(self) -> QWidget:
        """Connect Your Chat: a card per platform with its Sign In (Petal, user OK 2026-12-29)."""
        from sprigcast.chat import tikfinity

        places = [(p, PLATFORMS[p][0], "Sign In", lambda p=p: self.sign_in(p)) for p in ("twitch", "youtube", "kick")]
        if tikfinity.SUPPORTED:  # TikTok's chat comes through the TikFinity app (Windows only)
            places.append(("tiktok", "TikTok", "Set Up", lambda: self._main("open_tikfinity")))
        return ConnectPage(places, self.ask_link)

    def _main(self, name: str, *args) -> None:
        """Something the main window opens (nothing when the panel stands alone, or is popped out without one)."""
        go = getattr(self.main or self.window(), name, None)
        if go is not None:
            go(*args)

    main = None  # the main window: the panel can be popped out to a window of its own

    def sign_in(self, platform: str) -> None:
        """The one Sign In: chat reads the channel by itself after it, and the key goes to its destination."""
        from sprigcast.app.signin_dialog import SignInDialog
        from sprigcast.output import service_signin

        # pressed here, so its chat is wanted, even if its name was cleared from Channels before
        QSettings().remove(service_signin.CHAT_OFF.format(platform))
        dialog = SignInDialog(platform, self.main or self.window())
        try:
            fetched = dialog.fetched if dialog.exec() else None
        finally:
            dialog.deleteLater()
        if fetched is None:
            return
        QSettings().setValue(SOURCE, "chat")
        self.signed_in.emit(platform, fetched)
        reader = self.hub.readers.get(platform)
        if reader is not None and self.hub.states.get(platform, "").startswith("offline"):
            reader.start(reader.channel)  # it gave up while you were signed out
        self.refresh()

    def _link_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(8, 8, 8, 8)
        layout.setSpacing(10)
        label = QLabel(tr("Chat link"))
        label.setStyleSheet(f"color: {theme.TEXT}; font-weight: 600")
        layout.addWidget(label)
        self.link_field = QLineEdit()
        self.link_field.setPlaceholderText(tr("https://…"))
        self.link_field.setStyleSheet(FIELD_STYLE)
        self.link_field.returnPressed.connect(self._use_link)
        layout.addWidget(self.link_field)
        hint = QLabel(tr("Twitch, YouTube and Kick links read chat natively. Any other page shows here as it is."))
        hint.setWordWrap(True)
        hint.setStyleSheet(f"color: {theme.MUTED}")
        layout.addWidget(hint)
        return _scrolls(page, self._buttons(("Cancel", CHIP_STYLE, self.refresh), ("Use", GO_STYLE + theme.SAVE_COLORS, self._use_link)))

    def _names_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(8, 8, 8, 8)
        layout.setSpacing(10)
        label = QLabel(tr("Chat from"))
        label.setStyleSheet(f"color: {theme.TEXT}; font-weight: 600")
        layout.addWidget(label)
        from sprigcast.app import platform_logos

        self.name_fields: dict[str, QLineEdit] = {}
        for platform, (title, _colour) in PLATFORMS.items():
            if platform == "tiktok":
                continue  # no name to type: Tools → TikFinity turns it on
            row = QHBoxLayout()
            row.setSpacing(8)
            tag = QLabel()  # (Dew's sweep 43) the place's own logo, not a coloured dot
            tag.setPixmap(platform_logos.mark(platform, 20, max(2.0, self.devicePixelRatioF())))
            tag.setToolTip(title)
            tag.setAccessibleName(title)
            tag.setFixedWidth(28)
            tag.setAlignment(Qt.AlignmentFlag.AlignCenter)
            row.addWidget(tag)
            field = QLineEdit()
            field.setStyleSheet(FIELD_STYLE)
            field.setPlaceholderText(tr(HINTS[platform]))
            field.returnPressed.connect(self._use_names)
            row.addWidget(field, 1)
            self.name_fields[platform] = field
            layout.addLayout(row)
        hint = QLabel(tr("Just names: SprigCast reads public chat, no sign-in. Leave any empty."))
        hint.setWordWrap(True)
        hint.setStyleSheet(f"color: {theme.MUTED}")
        layout.addWidget(hint)
        link = link_button(tr("Paste a Chat Link"))
        link.clicked.connect(lambda _=False: self.ask_link())
        layout.addWidget(link, 0, Qt.AlignmentFlag.AlignHCenter)
        return _scrolls(page, self._buttons(("Cancel", CHIP_STYLE, self.refresh), ("Use", GO_STYLE + theme.SAVE_COLORS, self._use_names)))

    # Choosing a source --------------------------------------------------------------------

    def activate(self) -> None:
        """The panel is on screen: start reading (only the first time does anything)."""
        if self.active:
            return
        self.active = True
        self.refresh()
        self._follow_sign_ins()

    def _signed_in(self, service: str) -> None:
        """You signed in to YouTube or Kick (anywhere in the app): its chat joins your chats here."""
        from sprigcast.output import stream_details

        if self.active and service == "kick" and self.hub.names().get("kick"):
            self._show_say()  # Kick's chat can be written in only while you're signed in to it
        if service not in saved_names() or not stream_details.account(service):
            return  # signed out, or a sign-in that named no chat: nothing here changes
        QSettings().setValue(SOURCE, "chat")
        if self.active:
            self.refresh()

    def _follow_sign_ins(self) -> None:
        """Signed in before sign-ins named the chat: look the channel up once, off the UI thread."""
        import threading

        from sprigcast.output import service_signin, stream_details

        names = saved_names()
        todo = [s for s in ("youtube", "kick") if s in PLATFORMS and s not in names and s not in self._named
                and stream_details.account(s)
                and not QSettings().value(service_signin.CHAT_NAMED.format(s), False, type=bool)]
        self._named.update(todo)
        if todo:
            threading.Thread(target=lambda: [service_signin.name_chat_from_sign_in(s) for s in todo],
                             name="chat-follow-sign-in", daemon=True).start()

    def sleep(self) -> None:
        """The panel was taken off every screen: stop reading and free the page until it's shown again."""
        if not self.active:
            return
        self.active = False
        self.hub.want("panel", False)  # chat sources on your stream may still want it
        if self.web is not None:
            self.web.set_url("about:blank")

    def ask_link(self) -> None:
        self.link_field.setText(str(QSettings().value(LINK, "") or ""))
        self.pages.setCurrentWidget(self.link_page)
        self._where(tr("Pick a chat"))
        self.link_field.setFocus()
        self.link_field.selectAll()

    # Hide From Chat ----------------------------------------------------------------------

    def ask_hidden(self) -> None:
        from sprigcast.app.chat_connect import HideFromChat

        dialog = HideFromChat(self.hub, self.main or self.window())
        try:
            dialog.exec()
        finally:
            dialog.deleteLater()

    def open_channels(self) -> None:
        self.ask_names()

    def reply_to(self, message: ChatMessage) -> None:
        """Start a reply: the message box begins with @name (sent like any message, in that line's chat)."""
        if not self.say_row.isVisibleTo(self):
            return
        self._say_on = message.platform
        self._show_say()
        start = f"@{message.user} "
        if not self.say.text().startswith(start):
            self.say.setText(start + self.say.text())
        self.say.setFocus()
        self.say.setCursorPosition(len(self.say.text()))

    def ask_names(self) -> None:
        names = saved_names()
        mine = self._account()
        for platform, field in self.name_fields.items():
            field.setText(names.get(platform, ""))
        if mine:
            self.name_fields["twitch"].setPlaceholderText(tr("{mine} (connected)", mine=mine))
        self.pages.setCurrentWidget(self.names_page)
        self._where(tr("Your channels"))
        self.name_fields["twitch" if not mine else "youtube"].setFocus()

    def _use_names(self) -> None:
        names = {}
        for platform, field in self.name_fields.items():
            text = field.text().strip()
            if not text:
                continue
            name = name_for(platform, text)
            if name is None:
                field.setFocus()
                field.selectAll()
                field.setToolTip(tr("That doesn't look like a channel name"))
                return
            names[platform] = name
        if names.get("twitch") == self._account():
            names["twitch"] = ""  # follow the connected account, even if it's renamed
        save_names(names)
        QSettings().setValue(SOURCE, "chat")
        self.refresh()

    def _use_link(self) -> None:
        from sprigcast.app.custom_docks import normalise_url

        text = self.link_field.text().strip()
        if not text:
            return
        lower = text.lower()
        is_link = "://" in text or "." in text or "/" in text
        platform = next((p for p, host in (("twitch", "twitch.tv"), ("youtube", "youtu"), ("kick", "kick.com")) if host in lower), None) if is_link else "twitch"
        name = name_for(platform, text) if platform else None
        if name:
            names = saved_names()
            names[platform] = "" if platform == "twitch" and name == self._account() else name
            save_names(names)
            QSettings().setValue(SOURCE, "chat")
        else:
            QSettings().setValue(LINK, normalise_url(text))
            QSettings().setValue(SOURCE, "link")
        self.refresh()

    def use_chats(self) -> None:
        QSettings().setValue(SOURCE, "chat")
        if not self.reading():
            self.ask_names()
            return
        self.refresh()

    def use_link(self) -> None:
        if QSettings().value(LINK, ""):
            QSettings().setValue(SOURCE, "link")
            self.refresh()
        else:
            self.ask_link()

    def _account_changed(self, login: str) -> None:
        """Connecting Twitch (here or in Settings) switches the panel to your chats; your channel joins them."""
        if login:
            names = saved_names()
            if names.get("twitch") == login.lower():
                names["twitch"] = ""
                save_names(names)
            QSettings().setValue(SOURCE, "chat")
        if self.active:
            self.refresh()

    def _account(self) -> str | None:
        from sprigcast.output import twitch_auth

        login = twitch_auth.remembered_login()
        if login is None:  # connected before SprigCast remembered it: ask the credential store once
            login = twitch_auth.connected_account() or ""
            QSettings().setValue(twitch_auth.LOGIN_SETTING, login)
        return login.lower() or None

    def reading(self) -> dict[str, str]:
        """Platform -> name for every chat to read (Twitch falls back to your connected account)."""
        names = {p: n for p, n in saved_names().items() if n and p != "tiktok"}
        from sprigcast.chat import tikfinity

        if tikfinity.enabled():  # (user 2026-12-16) TikTok through the TikFinity app, turned on in Tools → TikFinity
            names["tiktok"] = tikfinity.CHANNEL
        if "twitch" not in names:
            mine = self._account()
            if mine:
                names["twitch"] = mine
        return {p: names[p] for p in PLATFORMS if p in names}

    def source(self) -> tuple[str, object]:
        """("chat", {platform: name}) | ("link", url) | ("", "")."""
        settings = QSettings()
        kind = str(settings.value(SOURCE, "") or "")
        link = str(settings.value(LINK, "") or "")
        if kind == "link" and link:
            return "link", link
        names = self.reading()
        if names:
            return "chat", names
        if link:
            return "link", link
        return "", ""

    def refresh(self) -> None:
        if not self.active:
            return
        kind, value = self.source()
        if kind != "link" and self.web is not None:
            self.web.set_url("about:blank")  # free the page's memory; the browser itself stays for later
        self.hub.want("panel", kind == "chat")
        self.hub.refresh()  # names may have changed
        if kind == "chat":
            self._read(value)
        elif kind == "link":
            self._show_link(value)
        else:
            self._where("")
            self.where.setToolTip("")
            self.pages.setCurrentWidget(self.empty)
        self._show_fix()
        if kind != "chat":
            self._show_mod_bar()
        self._show_strip()

    def _read(self, names: dict[str, str]) -> None:
        mixed = len(names) > 1
        mine = frozenset(n.lstrip("@").lower() for n in names.values() if not n.startswith(("v:", "channel/")))
        if mixed != self.view.mixed or mine != self.view.names:
            self.view.mixed, self.view.names = mixed, mine
            self.view.redraw()  # with or without platform marks and mention highlights
        self.pages.setCurrentWidget(self.view)
        self._show_states()
        self._show_mod_bar()

    def reconnecting(self) -> list[str]:
        """Platforms whose chat was reading and has dropped (not ones simply waiting for a stream)."""
        out = []
        for platform, reader in self.hub.readers.items():
            key = (platform, reader.channel)
            state = self.hub.states.get(platform, "connecting")
            if state == "live":
                self._was_live.add(key)
            elif key in self._was_live and not state.startswith("waiting"):
                out.append(platform)
            elif state.startswith("waiting"):
                self._was_live.discard(key)  # the stream ended: nothing to reconnect to
        self._was_live &= {(p, r.channel) for p, r in self.hub.readers.items()}
        return out

    def _hub_changed(self) -> None:
        if self.active and self.pages.currentWidget() is self.view:
            self._show_states()
        self._show_fix()
        self._show_say()

    def needs(self) -> dict[str, tuple[str, bool]]:
        """Platforms that can't be read until you do something, or until tomorrow: platform -> (why, a sign-in fixes it)."""
        state = self.hub.states.get("youtube", "") if "youtube" in self.hub.readers else ""
        if not state.startswith("offline: "):
            return {}
        from sprigcast.chat import youtube
        from sprigcast.output import service_signin

        why = state.split(":", 1)[1].strip()
        if why == tr(youtube.SIGN_IN):
            # (a sign-in YouTube ended leaves no account name behind: that chat was named by one says there was one)
            before = QSettings().value(service_signin.CHAT_NAMED.format("youtube"), False, type=bool)
            return {"youtube": (tr("Signed Out of YouTube") if before else tr("Sign In to Read YouTube Chat"), True)}
        paused = tr("YouTube's daily limit is used up. YouTube chat is paused until {time}.", time="\0").split("\0")[0]
        return {"youtube": (why, False)} if why.startswith(paused) else {}

    def _show_fix(self) -> None:
        """The bar over the chat: what a sign-in fixes first, then a chat that dropped and is coming back (it
        shouldn't look like a quiet one)."""
        bars = []
        if self.pages.currentWidget() is self.view:
            needs = self.needs()
            bars = sorted(((p, why, fixable) for p, (why, fixable) in needs.items()), key=lambda bar: not bar[2])
            bars += [(p, tr("{name} Chat Reconnecting…", name=PLATFORMS[p][0]), False)
                     for p in self.reconnecting() if p not in needs]
        self.fix_bar.say(*(bars[0] if bars else ("", "", False)))

    def _show_states(self) -> None:
        """The top line: a logo per platform read, its dot and, in its tooltip, its channel and how it's going."""
        self.where.setText("")
        self.where.hide()
        if list(self.chips) != list(self.readers):
            self._clear_chips()
            for platform in self.readers:
                chip = self.chips[platform] = SourceChip(platform, PLATFORMS[platform][0])
                chip.clicked.connect(lambda _=False, p=platform: self._chip_pressed(p))
                self.logos.addWidget(chip)
        for platform in [p for p in self.view.away if p not in self.readers]:
            self.view.put_away(platform, False)
        dropped, needs = self.reconnecting(), self.needs()
        for platform, reader in self.readers.items():
            state = self.states.get(platform, "connecting")
            words = {"live": tr("reading chat"), "connecting": tr("connecting…")}.get(state, state.split(":", 1)[-1].strip())
            if state != "live" and platform in dropped:
                words = tr("reconnecting")
            if platform in needs:
                words = needs[platform][0]
            # (a wrong name waits on you too; one that dropped is amber until it's back)
            lost = platform in needs or "not found" in state or (state != "live" and platform in dropped)
            shown = platform not in self.view.away
            title, name = PLATFORMS[platform][0], reader.channel.removeprefix("v:")
            tip = f"{title} ({name}): {words}" + ("" if shown else "\n" + tr("Its lines are put away. Click to show them."))
            self.chips[platform].show_state("needs" if lost else "live" if state == "live" else "", tip, shown)
        self._fit_strip()
        self._show_strip()

    def _chip_pressed(self, platform: str) -> None:
        """Its lines away or back; one that needs you: what fixes it."""
        why = self.needs().get(platform)
        if why is not None and why[1]:
            self.sign_in(platform)
        elif why is None and "not found" in self.states.get(platform, ""):
            self.open_channels()
        else:
            self.view.put_away(platform, platform not in self.view.away)
            self._show_states()

    def _clear_chips(self) -> None:
        self.chips.clear()
        while self.logos.count():
            item = self.logos.takeAt(0)
            if item.widget() is not None:
                item.widget().hide()
                item.widget().deleteLater()

    def _where(self, text: str) -> None:
        """The source strip says something other than which chats are read: no logos then."""
        self._clear_chips()
        self._fit_strip()
        self.where.setText(text)
        self.where.show()
        self._show_strip()

    def _show_link(self, url: str) -> None:
        from sprigcast.app.custom_docks import WebDockBody

        if self.web is None:
            self.web = WebDockBody(url)
            self.web_holder.layout().addWidget(self.web)
        elif self.web.url != url:
            self.web.set_url(url)
        elif self.web.view is not None and self.web.view.url().toString() == "about:blank":
            self.web.set_url(url)
        self.web.ensure_loaded()
        self.pages.setCurrentWidget(self.web_holder)
        host = QUrl(url).host() or url
        port = QUrl(url).port()
        shown = f"{host}:{port}" if port > 0 else host
        self._where(tr("<span style='color:{INFO}'>●</span> Link · {value}", INFO=theme.INFO, value=html.escape(shown)))
        self.where.setToolTip(url)

    # The ⋯ menu -------------------------------------------------------------------------

    def _open_menu(self) -> None:
        # Kept and made ready ahead (_ready_menu), opened with popup() (no second event loop in the click): made,
        # styled and opened in the click it was 151 ms on the PC while live (2026-11-18).
        self._ready_menu()
        self._menu.popup(self.more.mapToGlobal(self.more.rect().bottomLeft()))

    def _ready_menu(self) -> None:
        """The ⋯ menu as it is now, made again only when what it holds changed."""
        import shiboken6

        kind, _ = self.source()
        key = (bool(self.reading()), kind, bool(QSettings().value(LINK, "")), bool(self._account()),
               self.web is not None, len(self.hub.hidden) + len(self.hub.blocked_words), self.view.look,
               self.on_pop is not None)
        menu = getattr(self, "_menu", None)
        if menu is not None and shiboken6.isValid(menu) and self._menu_key == key:
            return
        if menu is not None and shiboken6.isValid(menu):
            menu.deleteLater()
        self._menu, self._menu_key = self.build_menu(), key
        self._menu.ensurePolished()
        self._menu.adjustSize()
        # create(), not winId(): winId() marks it native, which makes its parent and the parent's other
        # children native too, and a native parent window warned "must be a top level window" (PC soak 2026-11-18).
        self._menu.create()

    def build_menu(self) -> QMenu:
        """(Petal) Channels, Look, Add a Page Tab, Hide From Chat, Clear Chat, Pop Out, Close Chat, Chat Settings. A pasted
        link has Your Channels, Change Link and Reload in place of Channels, Look and Clear Chat."""
        from sprigcast.app import menu_look

        menu = V1Menu("", self)
        kind, _ = self.source()

        def entry(icon: str, words: str, run) -> QAction:
            action = menu.addAction(menu_look.line_icon(icon), tt(words))
            action.triggered.connect(lambda _=False: run())
            return action

        if kind == "link":
            entry("people", "Your Channels", self.use_chats)
            entry("link", "Change Link", self.ask_link)
            if self.web is not None:
                entry("refresh", "Reload", self.web.reload)
        else:
            entry("people", "Channels", self.open_channels)
            if kind == "chat":
                look = menu.addMenu(menu_look.line_icon("palette"), tt("Look"))
                self._look_menu(look)
        entry("globe", "Add a Page Tab", lambda: self._main("_edit_custom_docks"))
        count = len(self.hub.hidden) + len(self.hub.blocked_words)
        hide = entry("eye", "Hide From Chat", self.ask_hidden)
        if count:
            hide.setProperty(menu_look.NOTE, str(count))
        if kind == "chat":
            entry("trash", "Clear Chat", self.view.clear_chat)
        menu.addSeparator()
        if self.on_pop is not None:  # in its card on Live or Build: the card's own two
            entry("out", "Pop Out", lambda: self.on_pop and self.on_pop())
            entry("close", "Close Chat", lambda: self.on_close and self.on_close())
            menu.addSeparator()
        entry("gear", "Chat Settings", lambda: self._main("open_chat_bot"))
        return menu

    def _look_menu(self, menu: QMenu) -> None:
        """Classic, Bubbles, Compact or Big text, then what each line shows."""
        from dataclasses import replace

        from PySide6.QtGui import QActionGroup

        look = self.view.look
        group = QActionGroup(menu)
        for key, label in LOOKS:
            action = menu.addAction(tt(label))
            action.setCheckable(True)
            action.setChecked(look.style == key)
            group.addAction(action)
            action.triggered.connect(lambda _=False, k=key: self.use_look(replace(self.view.look, style=k)))
        menu.addSeparator()
        for field, _, label, _ in SHOWS:
            action = menu.addAction(tt(label))
            action.setCheckable(True)
            action.setChecked(getattr(look, field))
            action.toggled.connect(lambda on, f=field: self.use_look(replace(self.view.look, **{f: on})))

    def use_look(self, look: Look) -> None:
        look.save()
        EXTRA.enabled = look.extra  # (lines already here keep the emotes they came with)
        self.view.set_look(look)

    def shutdown(self) -> None:
        self.hub.stop()
