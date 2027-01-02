"""TikTok LIVE chat and events through TikFinity (user 2026-12-16: "a simple way to integrate it within sprigcast").

SprigCast has no TikTok chat of its own (TikTok has no public LIVE API, #431). TikFinity's desktop app reads your
TikTok LIVE and shares every event on a small WebSocket on the same PC (ws://127.0.0.1:21213 by default). This
reader listens to it, so TikTok chat shows in the Chat panel and chat sources, and follows, subs, gifts, shares and
like milestones go out as stream events (Alerts, Goal tracker, apps). It only reads; writing in TikTok chat is
chat/tikfinity_send.py (its own switch). No sign-in, no key.

Off unless you turn it on in Tools → TikFinity (app/tikfinity_card.py; user 2026-12-16: "connection for it should
be in tools like the rest"). While it's off, plugins for TikTok stay locked and that window shows how to get
TikFinity. Once it's linked, Settings → Connections lists it under Connected now. Light, like the other readers:
* it runs only while the hub wants chat (the Chat panel on screen, a chat source, a plugin that wants events);
* one WebSocket on Qt's event loop, no thread;
* TikFinity closed is a quiet status ("offline: TikFinity isn't open") and a slow retry, never a dialog.

TikFinity's frames are JSON {"event": "<name>", "data": {...}} with TikTok-Live-Connector's fields (uniqueId,
nickname, userId, profilePictureUrl; comment; giftName, giftType, repeatCount, repeatEnd, diamondCount; likeCount,
totalLikeCount; subMonth). Newer ones put the viewer under data["user"]; both are read.

Accurate on purpose: a gift streak (giftType 1) is sent again and again while it grows, then once more with
repeatEnd: it counts once, at its end. Likes come in floods of small taps: only each LIKE_STEP-th like of the stream
becomes an event ("likes", amount = the milestone). A viewer's follow or share counts once a session.
"""

from __future__ import annotations

import json
import logging
import os
import sys
import time

from PySide6.QtCore import QObject, QSettings, QTimer, QUrl, Signal

from sprigcast.chat import ChatMessage

log = logging.getLogger(__name__)

PORT = 21213
ON_SETTING = "tikfinity/on"
PORT_SETTING = "tikfinity/port"
DOWNLOAD = "https://tikfinity.zerody.one/"
LIKE_STEP_SETTING = "tikfinity/like_step"
LIKE_STEP = 100  # an event at every 100th like of the stream
CHANNEL = "TikFinity"  # the hub's name for TikTok: there's no channel to type, TikFinity knows it
# seconds between tries while TikFinity is closed: (Dew, 12-31 logs) closed all day it was a try a minute, some 1,600
# a day, so the wait grows to a few minutes; opening Tools → TikFinity or going live tries at once (poke())
BACKOFF = (2, 5, 10, 20, 30, 60, 120, 180)
QUICK_RETRY = 1
NOT_OPEN = "TikFinity isn't open"  # the reader's word while its app is closed
SEEN_KEPT = 500
# (user 2026-12-30 "start using gifts") gifts to pick from on a Punishments card: TikTok's long-standing ones, with
# their coins as TikTok listed them (TikTok can change these; the box also takes any name typed), then any other
# gift seen on your LIVEs (GIFTS_SEEN, kept on this PC)
GIFTS = (("Rose", 1), ("TikTok", 1), ("GG", 1), ("Ice Cream Cone", 1), ("Finger Heart", 5), ("Rosa", 10),
         ("Perfume", 20), ("Doughnut", 30), ("Hand Heart", 100), ("Confetti", 100), ("Corgi", 299),
         ("Money Gun", 500), ("Galaxy", 1000), ("Lion", 29999))
# (Canopy Climb thread, 12-31: TikTok's own gift list) names this list once had wrong, so a gift already picked
# under the old name still plays: old -> TikTok's
GIFT_ALIASES = {"hand hearts": "hand heart"}


def gift_key(name: str) -> str:
    """A gift's name to compare by: small letters, single spaces, a streak's " ×10" dropped, an old name mended."""
    plain = " ".join(str(name or "").rsplit(" ×", 1)[0].lower().split())
    return GIFT_ALIASES.get(plain, plain)


GIFTS_SEEN = "tikfinity/gifts_seen"  # QSettings: "Name=coins" a line, the gifts heard (at most GIFTS_KEPT)
GIFTS_KEPT = 200


def url() -> str:
    """Where TikFinity listens: SPRIGCAST_TIKFINITY_URL (tests), else 127.0.0.1 on the saved port."""
    found = os.environ.get("SPRIGCAST_TIKFINITY_URL")
    if found:
        return found
    try:
        port = int(QSettings().value(PORT_SETTING, PORT) or PORT)
    except (TypeError, ValueError):
        port = PORT
    return f"ws://127.0.0.1:{port if 0 < port < 65536 else PORT}/"


def like_step() -> int:
    try:
        return max(10, int(QSettings().value(LIKE_STEP_SETTING, LIKE_STEP) or LIKE_STEP))
    except (TypeError, ValueError):
        return LIKE_STEP


# TikFinity's desktop app (the one with the events WebSocket) is Windows only, so on Mac and Linux SprigCast offers
# none of this: no Tools entry, no TikTok in chat or the Chat Bot (Lichen 2026-12-17, user: "make sure they all use
# there correct wording"; platform parity rule: each system shows only what works there).
SUPPORTED = sys.platform == "win32"
_READERS: list = []  # the TikTok readers made (weak), for poke()
STATUS = ["off"]  # the reader's last word: "off", "connecting", "live", "waiting: ...", "offline: ..."
# "live" above only means TikFinity's link is open (its app is running). A TikTok LIVE is going when TikTok events
# come through it: the last one's time.monotonic() (Dew, build 21: a timed message went to TikTok with no LIVE)
LAST_EVENT = [0.0]
LIVE_QUIET_S = 600  # no chat, likes, gifts or viewers for this long: not live (or too quiet to talk to)
_CHANGED: list = []  # called after the switch moves (the app reads chats again)


def enabled() -> bool:
    """Is the TikFinity link turned on (Tools → TikFinity)? Cheap: QSettings only (the plugin lists ask)."""
    if not SUPPORTED:
        return False
    value = QSettings().value(ON_SETTING, False)
    return value in (True, "true", "1", 1)


def set_enabled(on: bool) -> None:
    QSettings().setValue(ON_SETTING, bool(on))
    if not on:
        STATUS[0] = "off"
    for fn in list(_CHANGED):
        try:
            fn()
        except Exception:  # noqa: BLE001 (one listener's mistake doesn't stop the others)
            log.exception("tikfinity switch listener failed")


def on_changed(fn) -> None:
    if fn not in _CHANGED:
        _CHANGED.append(fn)


def poke() -> None:
    """Try TikFinity now, not at the end of a long wait: the streamer opened Tools → TikFinity or went live."""
    for ref in list(_READERS):
        reader = ref()
        if reader is not None:
            try:
                reader.poke()
            except RuntimeError:  # (its Qt side is gone)
                pass


def tiktok_live(now: float | None = None) -> bool:
    """A TikTok LIVE is going now (from SprigCast, TikTok LIVE Studio or the phone): TikTok's events came through
    TikFinity in the last LIVE_QUIET_S."""
    now = time.monotonic() if now is None else now
    return STATUS[0] == "live" and LAST_EVENT[0] > 0 and now - LAST_EVENT[0] < LIVE_QUIET_S


def linked() -> bool:
    """Reading TikFinity right now (Settings → Connections' Connected now)."""
    return enabled() and (STATUS[0] == "live" or STATUS[0].startswith("waiting"))


# TikFinity frames -> SprigCast -------------------------------------------------------------------------------

def _person(data: dict) -> dict:
    """The viewer's fields, flat (older frames) or under "user" (newer)."""
    user = data.get("user")
    return {**data, **user} if isinstance(user, dict) else data


def _name(person: dict) -> str:
    return str(person.get("nickname") or person.get("uniqueId") or "someone").strip()[:60] or "someone"


def _int(value, default: int = 0) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _id(person: dict) -> str:
    return str(person.get("userId") or person.get("uniqueId") or "")


def _badges(person: dict) -> tuple[str, ...]:
    """Badges as the other places name them, from TikTok's userIdentity (seen live 2026-12-16) or the flat flags."""
    who = person.get("userIdentity") if isinstance(person.get("userIdentity"), dict) else {}
    out = []
    if who.get("isAnchor"):
        out.append("broadcaster")
    if person.get("isModerator") or who.get("isModeratorOfAnchor"):
        out.append("moderator")
    if person.get("isSubscriber") or who.get("isSubscriberOfAnchor"):
        out.append("subscriber")
    return tuple(out)


def _is_own_echo(data: dict) -> bool:
    """A chat line from your own account that SprigCast just posted (TikFinity sends each one back)."""
    person = _person(data)
    who = person.get("userIdentity") or data.get("userIdentity") or {}
    if isinstance(who, dict) and who.get("isAnchor") is False:
        return False
    from sprigcast.chat import tikfinity_send

    return tikfinity_send.is_echo(str(data.get("comment") or ""))


def gift_done(data: dict) -> bool:
    """A streak gift counts at its end (repeatEnd); any other gift as it comes."""
    return _int(data.get("giftType"), 0) != 1 or bool(data.get("repeatEnd"))


def gift_choices() -> list[tuple[str, int]]:
    """(name, coins for one) to pick from: GIFTS, then gifts seen on your LIVEs, cheapest first."""
    known = dict(GIFTS)
    for line in str(QSettings().value(GIFTS_SEEN, "") or "").splitlines():
        name, _, coins = line.rpartition("=")
        if name.strip() and name.strip() not in known:
            known[name.strip()] = _int(coins, 0)
    return sorted(known.items(), key=lambda pair: (pair[1], pair[0].lower()))


def remember_gift(name: str, coins_each: int) -> None:
    """A gift heard on a LIVE joins gift_choices() (once; a rare write, never on every gift)."""
    name = " ".join(str(name or "").split())[:40]
    if not name or name in dict(GIFTS) or name in _REMEMBERED:
        return
    _REMEMBERED.add(name)
    settings = QSettings()
    lines = [line for line in str(settings.value(GIFTS_SEEN, "") or "").splitlines() if line.strip()]
    if any(line.rpartition("=")[0].strip() == name for line in lines):
        return
    settings.setValue(GIFTS_SEEN, "\n".join([*lines, f"{name}={max(0, int(coins_each))}"][-GIFTS_KEPT:]))


_REMEMBERED: set[str] = set()


def gift_coins(data: dict) -> tuple[int, int]:
    """(how many, coins in all) of one finished gift."""
    count = max(1, _int(data.get("repeatCount"), 1))
    return count, max(0, _int(data.get("diamondCount"), 0)) * count


def _kind_of_social(event: str, data: dict) -> str:
    """"follow", "share" or "" (TikTok's "social" frames say which in displayType)."""
    if event in ("follow", "share"):
        return event
    if event == "social":
        shown = str(data.get("displayType") or data.get("label") or "").lower()
        return "follow" if "follow" in shown else "share" if "share" in shown else ""
    return ""



EMOTE_WORD = "[emote]"  # where a TikTok emote sits in a chat line's text (shown as words if its picture can't load)


def _with_emotes(comment: str, data: dict) -> tuple[str, list[tuple[int, int, str]], dict[str, str]]:
    """A TikTok chat line's text with its subscriber emotes put in, their (start, end, key) marks and pictures."""
    found = []
    raw = data.get("emotes") if isinstance(data.get("emotes"), list) else []
    if data.get("emoteImageUrl"):  # an emote sent on its own
        raw = [*raw, {"emoteId": data.get("emoteId"), "emoteImageUrl": data.get("emoteImageUrl"),
                      "placeInComment": len(comment)}]
    for e in raw:
        url = str((e or {}).get("emoteImageUrl") or "") if isinstance(e, dict) else ""
        if url.startswith("https://"):
            found.append((max(0, min(len(comment), _int(e.get("placeInComment"), len(comment)))),
                          f"tt{e.get('emoteId') or len(found)}", url))
    text, marks, images, at = "", [], {}, 0
    def joined(text: str, more: str) -> str:  # words and emotes kept a space apart
        return text + (" " if text and more and not text.endswith(" ") and not more.startswith(" ") else "") + more

    for place, key, url in sorted(found, key=lambda f: f[0]):
        text = joined(text, comment[at:place])
        if text and not text.endswith(" "):
            text += " "
        marks.append((len(text), len(text) + len(EMOTE_WORD) - 1, key))
        images[key] = url
        text += EMOTE_WORD
        at = place
    return joined(text, comment[at:]), marks, images

def message_from(event: str, data: dict) -> ChatMessage | None:
    """One TikFinity frame -> a ChatMessage for the Chat panel (chat lines, and gift/follow/sub/share notices for
    the Activity tab), or None. Gifts in the middle of a streak and likes are left out."""
    person = _person(data)
    name, uid = _name(person), _id(person)
    if event in ("chat", "emote"):
        # (user 2026-12-27 "allow emote wall to pull from tiktok too") a subscriber's emotes: inside a chat line
        # (TikTok-Live-Connector's emotes, each {emoteId, emoteImageUrl, placeInComment}), or one sent alone (the
        # "emote" event: emoteId, emoteImageUrl). Each sits in the text as EMOTE_WORD, marked as an emote with its
        # picture, the way YouTube's are; plain emoji typed in chat stay text.
        text, emotes, images = _with_emotes(str(data.get("comment") or ""), data)
        text = text.strip() if not emotes else text
        if not text.strip():
            return None
        return ChatMessage(platform="tiktok", user=name, text=text[:500], id=str(data.get("msgId") or ""),
                           user_id=uid, badges=_badges(person), emotes=[e for e in emotes if e[1] < 500],
                           images=images, picture=str(person.get("profilePictureUrl") or ""))
    social = _kind_of_social(event, data)
    if social == "follow":
        return ChatMessage(platform="tiktok", user="", text=f"{name} followed", notice=True, kind="Follow", count=1,
                           user_id=uid)
    if social == "share":
        return ChatMessage(platform="tiktok", user="", text=f"{name} shared the LIVE", notice=True, kind="Share",
                           user_id=uid)
    if event == "subscribe":
        months = _int(data.get("subMonth"), 1)
        text = f"{name} subscribed" + (f" for {months} months" if months > 1 else "")
        return ChatMessage(platform="tiktok", user="", text=text, notice=True, kind="Sub", count=1, user_id=uid)
    if event == "gift" and gift_done(data):
        count, coins = gift_coins(data)
        gift = str(data.get("giftName") or "a gift")
        text = f"{name} sent {gift}" + (f" ×{count}" if count > 1 else "")
        return ChatMessage(platform="tiktok", user="", text=text, notice=True, kind="Gift", user_id=uid,
                           amount=f"{coins:,} coins" if coins else "", count=coins)  # (a TikTok Coins goal)
    return None


def event_from(event: str, data: dict):
    """One TikFinity frame that is a stream event -> StreamEvent; None for the rest (chat, likes, joins...).
    Likes go through Likes (milestones) instead."""
    from sprigcast.events import StreamEvent

    person = _person(data)
    name, uid = _name(person), _id(person)
    common = {"platform": "tiktok", "picture": str(person.get("profilePictureUrl") or "")}
    msg = str(data.get("msgId") or "")
    social = _kind_of_social(event, data)
    if social:
        return StreamEvent(kind=social, user=name, user_id=uid, id=f"tiktok-{social}-{msg}" if msg else "", **common)
    if event == "subscribe":
        months = _int(data.get("subMonth"), 1)
        if months > 1:
            return StreamEvent(kind="resub", user=name, user_id=uid, tier="1", amount=months,
                               id=f"tiktok-sub-{msg}" if msg else "", **common)
        return StreamEvent(kind="sub", user=name, user_id=uid, tier="1", id=f"tiktok-sub-{msg}" if msg else "",
                           **common)
    if event == "gift":
        if not gift_done(data):
            return None
        count, coins = gift_coins(data)
        gift = str(data.get("giftName") or "Gift")
        if data.get("giftName"):
            remember_gift(gift, coins // count)
        # Like Kick's Kicks and YouTube's Super Chats: a "cheer" whose money says what it was worth
        return StreamEvent(kind="cheer", user=name, user_id=uid, amount=coins,
                           money=f"{coins:,} coin{'s' if coins != 1 else ''}",
                           reward=f"{gift} ×{count}" if count > 1 else gift,
                           id=f"tiktok-gift-{msg}" if msg else "", **common)
    return None


class Likes:
    """Each like_step-th like of the stream -> one "likes" event (amount = the milestone, user = who reached it).
    A flood of taps costs one comparison each; a jump over several milestones is one event, at the highest."""

    def __init__(self, step: int = LIKE_STEP):
        self.step = max(1, step)
        self.total = 0
        self.reached = 0

    def heard(self, data: dict):
        from sprigcast.events import StreamEvent

        total = _int(data.get("totalLikeCount"), 0)
        self.total = total if total > 0 else self.total + max(0, _int(data.get("likeCount"), 0))
        milestone = self.total // self.step * self.step
        if milestone <= self.reached or milestone <= 0:
            return None
        first = self.reached == 0 and self.total > self.step * 2  # joined a LIVE already running: no event for the past
        self.reached = milestone
        if first:
            return None
        person = _person(data)
        return StreamEvent(kind="likes", platform="tiktok", user=_name(person), user_id=_id(person), amount=milestone,
                           id=f"tiktok-likes-{milestone}", picture=str(person.get("profilePictureUrl") or ""))


class TikFinityChat(QObject):
    """The hub's reader for TikTok (see chat/__init__.py): start(name) opens TikFinity's WebSocket."""

    message = Signal(object)
    deleted = Signal(str)
    cleared = Signal(str)
    status = Signal(str)
    platform = "tiktok"

    def __init__(self, parent: QObject | None = None):
        super().__init__(parent)
        self.status.connect(lambda state: STATUS.__setitem__(0, state))
        self.channel = ""
        self.room = ""
        self.socket = None
        self._wanted = False
        self._tries = 0
        self._why = ""
        self._reading = False
        self._ended = False
        self._seen: list[str] = []
        self._once: set[tuple[str, str]] = set()  # (follow|share, viewer): once a session
        self.likes = Likes(like_step())
        self._retry = QTimer(self)
        self._retry.setSingleShot(True)
        self._retry.timeout.connect(self._open)
        import weakref

        _READERS[:] = [r for r in _READERS if r() is not None] + [weakref.ref(self)]

    def poke(self) -> None:
        """Waiting for TikFinity: try now, and from the shortest wait again."""
        if self._wanted and not self._reading and self.socket is None:
            self._retry.stop()
            self._tries = 0
            self._open()

    def start(self, name: str) -> None:
        if self._wanted and name == self.channel:
            return
        self.stop()
        self.channel, self._wanted, self._tries, self._why = name or CHANNEL, True, 0, ""
        self._open()

    def stop(self) -> None:
        self._wanted = False
        self._retry.stop()
        self._close()
        STATUS[0] = "off"

    def _close(self) -> None:
        self._reading = False
        if self.socket is not None:
            socket, self.socket = self.socket, None
            for signal in (socket.connected, socket.disconnected, socket.textMessageReceived):
                try:
                    signal.disconnect()
                except (RuntimeError, TypeError):
                    pass
            socket.abort()
            socket.deleteLater()

    def _open(self) -> None:
        from PySide6.QtWebSockets import QWebSocket

        if not self._wanted:
            return
        self.status.emit("connecting")
        self.socket = QWebSocket()
        self.socket.connected.connect(self._connected)
        self.socket.disconnected.connect(self._disconnected)
        self.socket.textMessageReceived.connect(self.handle_text)
        self.socket.open(QUrl(url()))

    def _connected(self) -> None:
        self._reading, self._tries, self._why = True, 0, ""
        log.info("tiktok chat: connected to TikFinity")
        self.status.emit("live")

    def _disconnected(self) -> None:
        was_reading = self._reading
        self._failed("TikFinity closed the link" if was_reading else NOT_OPEN,
                     QUICK_RETRY if was_reading else 0)

    def handle_text(self, payload: str) -> None:
        try:
            frame = json.loads(payload)
        except ValueError:
            return
        if not isinstance(frame, dict):
            return
        event = str(frame.get("event") or "")
        data = frame.get("data") if isinstance(frame.get("data"), dict) else {}
        if event == "streamEnd":
            LAST_EVENT[0] = 0.0
            self.likes = Likes(like_step())
            self._ended = True
            self.status.emit("waiting: your TikTok LIVE ended")
            return
        if event not in ("config", ""):
            LAST_EVENT[0] = time.monotonic()
        if self._ended and event not in ("config", ""):
            self._ended = False  # a new LIVE: reading again
            self.status.emit("live")
        if event == "chat" and _is_own_echo(data):
            return  # a line SprigCast just posted through TikFinity (chat/tikfinity_send.py), coming back
        msg = str(data.get("msgId") or "")
        if msg:
            key = f"{event}:{msg}"
            if key in self._seen:
                return
            self._seen = (self._seen + [key])[-SEEN_KEPT:]
        social = _kind_of_social(event, data)
        if social:
            who = (social, _id(_person(data)) or _name(_person(data)))
            if who in self._once:
                return
            if len(self._once) > 5000:
                self._once.clear()
            self._once.add(who)
        from sprigcast.events import EVENTS

        stream_event = self.likes.heard(data) if event == "like" else event_from(event, data)
        if stream_event is not None:
            EVENTS.push(stream_event)
        message = message_from(event, data)
        if message is not None:
            self.message.emit(message)

    def _failed(self, why: str, wait: int = 0) -> None:
        self._close()
        if not self._wanted or self._retry.isActive():
            return
        if not wait:
            wait = BACKOFF[min(self._tries, len(BACKOFF) - 1)]
            self._tries += 1
        if why != self._why:
            log.info("tiktok chat: %s; trying again in %d s", why, wait)
            self._why = why
        self.status.emit(f"offline: {why}")
        self._retry.start(wait * 1000)
