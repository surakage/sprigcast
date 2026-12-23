"""Read a Twitch channel's chat, live, without signing in.

Twitch chat is IRC over a WebSocket (wss://irc-ws.chat.twitch.tv). Reading needs no account:
the "justinfan" nick is Twitch's built-in read-only guest. So the Chat panel can show any
channel's chat; Connect Twitch only tells it which channel is yours. Runs on Qt's event loop
(no thread), reconnects by itself, and costs next to nothing while chat is quiet.
"""

from __future__ import annotations

import logging
import random
import re

from PySide6.QtCore import QObject, QTimer, QUrl, Signal

from sprigcast.chat import ChatMessage

log = logging.getLogger(__name__)

URL = "wss://irc-ws.chat.twitch.tv:443"
BACKOFF = (2, 4, 8, 15, 30, 60)  # seconds between reconnect tries
# A link that hasn't opened in this long is given up and tried again: a stuck handshake (Wi-Fi coming back after
# sleep) has no time limit of its own, and chat stayed "connecting" until the 7-minute silence check.
CONNECT_LIMIT_S = 30
CHANNEL_RE = re.compile(r"^[a-z0-9_]{2,25}$")
_TWITCH_URL = re.compile(r"^(?:https?://)?(?:www\.|m\.)?twitch\.tv/(?:popout/|embed/)?([A-Za-z0-9_]{2,25})(?:[/?#].*)?$", re.I)


def channel_from_text(text: str) -> str | None:
    """'twitch.tv/name', a Twitch chat pop-out link, '#name' or 'name' -> 'name'; None if it isn't one."""
    text = text.strip()
    match = _TWITCH_URL.match(text)
    if match:
        name = match.group(1).lower()
        return None if name in ("popout", "embed", "directory", "videos", "settings") else name
    name = text.lstrip("#@").lower()
    return name if CHANNEL_RE.match(name) else None


# IRC lines -----------------------------------------------------------------------------

_TAG_ESCAPES = {":": ";", "s": " ", "\\": "\\", "r": "\r", "n": "\n"}


def _unescape(value: str) -> str:
    return re.sub(r"\\(.)?", lambda m: _TAG_ESCAPES.get(m.group(1) or "", m.group(1) or ""), value)


def parse_line(line: str) -> tuple[dict[str, str], str, str, list[str]]:
    """'@tags :prefix COMMAND a b :trailing' -> (tags, prefix, command, params)."""
    tags: dict[str, str] = {}
    if line.startswith("@"):
        raw, _, line = line[1:].partition(" ")
        for part in raw.split(";"):
            key, _, value = part.partition("=")
            tags[key] = _unescape(value)
    prefix = ""
    if line.startswith(":"):
        prefix, _, line = line[1:].partition(" ")
    head, sep, trailing = line.partition(" :")
    params = head.split()
    command = params.pop(0) if params else ""
    if sep:
        params.append(trailing)
    return tags, prefix, command, params


def _emotes(tag: str) -> list[tuple[int, int, str]]:
    """'25:0-4,12-16/1902:6-10' -> [(0, 4, '25'), (6, 10, '1902'), (12, 16, '25')]"""
    found = []
    for group in filter(None, tag.split("/")):
        emote_id, _, spans = group.partition(":")
        for span in filter(None, spans.split(",")):
            start, _, end = span.partition("-")
            try:
                found.append((int(start), int(end), emote_id))
            except ValueError:
                continue
    return sorted(found)


# Cheermotes (user 2026-12-11 "bits icons in chat"): Twitch's own cheer words, drawn as its pictures, the amount
# after them as words ("[icon]100"), as Twitch shows them. The global ones; a channel's own stay words.
CHEER_PREFIXES = frozenset(p.lower() for p in (
    "Cheer", "DoodleCheer", "BibleThump", "cheerwhal", "Corgo", "Scoops", "uni", "ShowLove", "Party", "SeemsGood",
    "Pride", "Kappa", "FrankerZ", "HeyGuys", "DansGame", "EleGiggle", "TriHard", "Kreygasm", "4Head", "SwiftRage",
    "NotLikeThis", "FailFish", "VoHiYo", "PJSalt", "MrDestructoid", "bday", "RIPCheer", "Shamrock", "BitBoss",
    "Streamlabs", "Muxy", "HolidayCheer", "Goal", "Anon", "Charity"))
CHEER_TIERS = (10000, 5000, 1000, 100, 1)
CHEER_URL = "https://d3aqoihi2n8ty8.cloudfront.net/actions/{prefix}/dark/animated/{tier}/2.gif"
_CHEER = re.compile(r"(?<!\S)([A-Za-z][A-Za-z0-9]*?)(\d+)(?!\S)")


def cheer_emotes(text: str) -> tuple[list[tuple[int, int, str]], dict[str, str]]:
    """'Cheer100 hype' -> ([(0, 4, 'cheer-cheer-100')], {'cheer-cheer-100': url}): the word becomes the picture of its
    tier and the number stays."""
    emotes, images = [], {}
    for m in _CHEER.finditer(text):
        prefix, amount = m.group(1).lower(), int(m.group(2))
        if prefix not in CHEER_PREFIXES or amount < 1:
            continue
        tier = next(t for t in CHEER_TIERS if amount >= t)
        key = f"cheer-{prefix}-{tier}"  # (the Chat panel takes letters, digits, _ and - only)
        emotes.append((m.start(1), m.end(1) - 1, key))
        images[key] = CHEER_URL.format(prefix=prefix, tier=tier)
    return emotes, images


# Twitch's USERNOTICE msg-id -> the Activity tab's title for it.
TWITCH_KINDS = {"sub": "Sub", "resub": "Sub", "subgift": "Gift Subs", "submysterygift": "Gift Subs",
                "anonsubgift": "Gift Subs", "anonsubmysterygift": "Gift Subs", "giftpaidupgrade": "Sub",
                "primepaidupgrade": "Sub", "raid": "Raid", "announcement": "Announcement",
                "bitsbadgetier": "Cheer", "communitypayforward": "Gift Subs", "standardpayforward": "Gift Subs"}
# The notices that are one new sub each. A gift of five comes as "submysterygift" (counted 0) and then five
# "subgift" lines (1 each), so a Goal tracker counts five, not ten.
ONE_EACH = {"sub", "resub", "subgift", "anonsubgift", "giftpaidupgrade", "primepaidupgrade"}


def message_from_line(line: str) -> ChatMessage | None:
    """A chat message or announced event from one IRC line, or None for everything else."""
    tags, prefix, command, params = parse_line(line)
    if command not in ("PRIVMSG", "USERNOTICE"):
        return None
    text = params[1] if len(params) > 1 else ""
    login = prefix.split("!", 1)[0]
    user = tags.get("display-name") or tags.get("login") or login
    badges = tuple(b.split("/", 1)[0] for b in tags.get("badges", "").split(",") if b)
    if tags.get("first-msg") == "1":  # their first message ever in this chat
        badges += ("first",)
    action = text.startswith("\x01ACTION ") and text.endswith("\x01")
    if action:
        text = text[len("\x01ACTION "):-1]
    message = ChatMessage(
        platform="twitch", user=user, text=text, color=tags.get("color", ""), id=tags.get("id", ""),
        user_id=tags.get("user-id", ""), badges=badges, emotes=[] if action else _emotes(tags.get("emotes", "")),
        action=action, reward=tags.get("custom-reward-id", ""),
    )
    if command == "USERNOTICE":  # subs, gift subs, raids: Twitch writes the sentence for us
        message.notice = True
        message.event = tags.get("msg-id", "")  # a raid's user-id is the raider's channel
        message.emotes = []
        system = tags.get("system-msg", "")
        message.text = f"{system}  {text}".strip() if text else system
        if not message.text:
            return None
        message.kind = TWITCH_KINDS.get(tags.get("msg-id", ""), "Notice")
        message.count = 1 if tags.get("msg-id", "") in ONE_EACH else 0
    elif tags.get("bits", "").isdigit():  # a cheer stays a chat line; the Activity tab lists it too
        bits = int(tags["bits"])
        message.kind = "Cheer"
        message.amount = f"{bits} bit{'s' if bits != 1 else ''}"
        message.count = bits
        cheers, images = cheer_emotes(message.text)
        if cheers:
            taken = {i for start, end, _ in message.emotes for i in range(start, end + 1)}
            cheers = [c for c in cheers if not taken & set(range(c[0], c[1] + 1))]
            message.emotes = sorted([*message.emotes, *cheers])
            message.images.update(images)
    return message


# The reader ---------------------------------------------------------------------------


class TwitchChat(QObject):
    """Joins one channel and emits each message. `start(channel)` / `stop()`."""

    message = Signal(object)  # ChatMessage
    deleted = Signal(str)  # a message id a moderator removed
    cleared = Signal(str)  # a user id whose messages were cleared (timeout/ban), "" = whole chat
    status = Signal(str)  # "connecting", "live", "offline: why"
    platform = "twitch"

    def __init__(self, parent: QObject | None = None):
        super().__init__(parent)
        self.channel = ""
        self.room = ""  # the channel's Twitch id, once Twitch has said it
        self.socket = None
        self._tries = 0
        self._wanted = False
        self._retry = QTimer(self)
        self._retry.setSingleShot(True)
        self._retry.timeout.connect(self._open)
        self._quiet = QTimer(self)  # Twitch PINGs about every 5 minutes; silence for 7 means a dead link
        self._quiet.setSingleShot(True)
        self._quiet.setInterval(7 * 60 * 1000)
        self._quiet.timeout.connect(lambda: self._dropped("no word from Twitch"))
        self._connecting = QTimer(self)
        self._connecting.setSingleShot(True)
        self._connecting.setInterval(CONNECT_LIMIT_S * 1000)
        self._connecting.timeout.connect(lambda: self._dropped("Twitch chat didn't answer"))

    def start(self, channel: str) -> None:
        channel = channel.lower().lstrip("#")
        if self._wanted and channel == self.channel:
            return
        self.stop()
        self.channel, self._wanted, self._tries, self.room = channel, True, 0, ""
        self._open()

    def stop(self) -> None:
        self._wanted = False
        self._retry.stop()
        self._quiet.stop()
        self._connecting.stop()
        if self.socket is not None:
            socket, self.socket = self.socket, None
            try:
                socket.disconnected.disconnect()
            except (RuntimeError, TypeError):
                pass
            socket.close()
            socket.deleteLater()

    def _open(self) -> None:
        from PySide6.QtWebSockets import QWebSocket

        if not self._wanted:
            return
        self.status.emit("connecting")
        self.socket = socket = QWebSocket()
        socket.connected.connect(self._on_connected)
        # Only the link open now: an old one's late "disconnected" closed the new link too
        socket.disconnected.connect(lambda s=socket: self._dropped("disconnected") if s is self.socket else None)
        socket.textMessageReceived.connect(self._on_text)
        socket.open(QUrl(URL))
        self._connecting.start()

    def _on_connected(self) -> None:
        self._connecting.stop()
        nick = f"justinfan{random.randint(10000, 99999)}"
        for line in ("CAP REQ :twitch.tv/tags twitch.tv/commands", "PASS SCHMOOPIIE", f"NICK {nick}",
                     f"JOIN #{self.channel}"):
            self.socket.sendTextMessage(line)
        self._quiet.start()

    def _dropped(self, why: str) -> None:
        if self.socket is not None:
            socket, self.socket = self.socket, None
            try:
                socket.disconnected.disconnect()
            except (RuntimeError, TypeError):
                pass
            socket.abort()
            socket.deleteLater()
        self._quiet.stop()
        self._connecting.stop()
        if not self._wanted:
            return
        wait = BACKOFF[min(self._tries, len(BACKOFF) - 1)]
        self._tries += 1
        log.info("twitch chat (%s); retrying in %d s", why, wait)  # no names
        self.status.emit(f"offline: {why}")
        self._retry.start(wait * 1000)

    def _on_text(self, payload: str) -> None:
        self._quiet.start()
        for line in payload.split("\r\n"):
            if line:
                self.handle_line(line)

    def handle_line(self, line: str) -> None:
        tags, _, command, params = parse_line(line)
        if command == "PING":
            if self.socket is not None:
                self.socket.sendTextMessage("PONG :" + (params[-1] if params else "tmi.twitch.tv"))
        elif command == "RECONNECT":  # Twitch is restarting a server: hop to another one now
            self._tries = 0
            self._dropped("Twitch asked to reconnect")
        elif command == "ROOMSTATE" or command == "JOIN":
            self._tries = 0
            if tags.get("room-id"):
                self.room = tags["room-id"]  # the channel's id: its 7TV, BetterTTV and FrankerFaceZ emotes
            self.status.emit("live")
        elif command == "CLEARMSG":
            if tags.get("target-msg-id"):
                self.deleted.emit(tags["target-msg-id"])
        elif command == "CLEARCHAT":
            self.cleared.emit(tags.get("target-user-id", ""))
        elif command == "NOTICE" and "msg_channel_suspended" in tags.get("msg-id", ""):
            self.status.emit("offline: channel not found")
        else:
            message = message_from_line(line)
            if message is not None:
                self.message.emit(message)


# One reader per channel for plugins (Random Clip Player's raid clips, Break & End Guard's raid picks): each had
# its own link to the same chat, so a wake dropped and logged every link (Maple, Mac build 9: each drop twice).
_listening: dict[str, tuple[TwitchChat, list]] = {}


class Listening:
    """What listen() hands back: give it to unlisten() when done."""

    def __init__(self, channel: str, slot) -> None:
        self.channel, self.slot = channel, slot


def listen(channel: str, slot) -> Listening:
    """Call `slot(message)` for each message in `channel`'s chat, sharing one link with other plugins."""
    channel = channel.lower().lstrip("#")
    reader, slots = _listening.get(channel) or (None, [])
    if reader is None:
        reader = TwitchChat()
        reader.message.connect(lambda m, c=channel: [s(m) for s in list(_listening.get(c, (None, []))[1])])
        _listening[channel] = (reader, slots)
        reader.start(channel)
    slots.append(slot)
    return Listening(channel, slot)


def unlisten(handle: Listening | None) -> None:
    if handle is None:
        return
    reader, slots = _listening.get(handle.channel) or (None, [])
    if handle.slot in slots:
        slots.remove(handle.slot)
    if reader is not None and not slots:
        reader.stop()
        reader.deleteLater()
        _listening.pop(handle.channel, None)
