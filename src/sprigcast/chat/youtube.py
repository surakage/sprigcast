"""Read your YouTube live chat with YouTube's official API (YouTube Data API v3), signed in with YouTube.

While you're live in SprigCast and signed in to YouTube (Settings › Going Live › Destinations):

1. liveBroadcasts.list (1 unit) finds your live broadcasts and each one's chat. A channel can be live twice
   (horizontal and vertical, each its own broadcast): every live broadcast's chat is read.
2. liveChatMessages.streamList reads each chat. YouTube closes every stream after about 10 seconds and each one
   costs 5 units, so a busy chat costs about 30 units a minute. A quiet chat (no lines for a few streams in a row)
   waits QUIET_PAUSE_S between streams, about a third of that.

Every SprigCast shares one daily YouTube limit (10,000 units unless Google raised it). Nothing is read off air or
signed out. When YouTube says the limit is used up, chat waits until YouTube's next day (midnight Pacific) and says
so. A video link (v:<id>) reads that stream's chat (videos.list, 1 unit) instead of your own.

Everything that talks to YouTube runs on a worker thread; signals reach the window's thread.
"""

from __future__ import annotations

import datetime as _dt
import json
import logging
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

from PySide6.QtCore import QObject, QTimer, Signal

from sprigcast.chat import ChatMessage
from sprigcast.core.lang import tr

log = logging.getLogger(__name__)

STREAM_URL = "https://youtube.googleapis.com/youtube/v3/liveChat/messages/stream"
LIVE_CHECK_S = 30  # off air: are you live yet? (asks SprigCast, not YouTube: free)
FIND_EVERY_S = 60  # live, but no YouTube broadcast found yet: liveBroadcasts.list (1 unit) this often
REFIND_S = 300  # while reading: look for your other live broadcasts this often (1 unit)
QUIET_AFTER = 3  # streams in a row without a line: the chat is quiet
QUIET_PAUSE_S = 20.0  # a quiet chat's wait between streams (each stream costs 5 units, ~10 s long)
STREAM_TIMEOUT_S = 40  # one read of a stream (YouTube ends each after ~10 s, with a 30 s deadline)
BACKOFF = (5, 10, 20, 40, 60)
MOST_ROOMS = 4  # live broadcasts read at once
SIGN_IN = "Sign in with YouTube to read chat"
# (Alder 2026-12-28, the 24/7 stream: two chats read all day would use the whole shared limit) a saved switch that
# stops reading YouTube chat, checked before the first read; sending lines (the Chat Bot, timed messages) still works
OFF_SETTING = "chat/youtube_read_off"
OFF_WORDS = "Reading YouTube chat is off on this computer"

_VIDEO_ID = r"[A-Za-z0-9_-]{11}"
_BADGES = (("isChatOwner", "broadcaster"), ("isChatModerator", "moderator"), ("isVerified", "verified"),
           ("isChatSponsor", "member"))
_paused_until = 0.0  # time.time() YouTube's limit was used up until: shared by every reader


def handle_from_text(text: str) -> str | None:
    """'@name', 'youtube.com/@name', a /channel/UC… link, or a video link -> what the Chat panel keeps.

    Returns '@name', 'channel/UC…' or 'v:<video id>' (a specific stream), or None. Only a video link changes what is
    read: otherwise it's your own channel's chat, the one you're signed in with."""
    text = text.strip()
    if not text:
        return None
    m = re.search(r"(?:youtube\.com/(?:watch\?(?:.*&)?v=|live/|shorts/)|youtu\.be/)(" + _VIDEO_ID + ")", text)
    if m:
        return "v:" + m.group(1)
    m = re.search(r"youtube\.com/channel/(UC[A-Za-z0-9_-]{22})", text)
    if m:
        return "channel/" + m.group(1)
    m = re.search(r"youtube\.com/(@[\w.\-·]{3,30})", text)
    if m:
        return m.group(1)
    if re.fullmatch(r"UC[A-Za-z0-9_-]{22}", text):
        return "channel/" + text
    if re.fullmatch(r"@?[\w.\-·]{3,30}", text):
        return "@" + text.lstrip("@")
    return None


# YouTube's answers ---------------------------------------------------------------------------


def _author(item: dict) -> dict:
    return item.get("authorDetails") or {} if isinstance(item, dict) else {}


def _money(micros) -> float:
    try:
        return int(micros) / 1_000_000
    except (TypeError, ValueError):
        return 0.0


def message_from_api(item: dict) -> ChatMessage | None:
    """One liveChatMessage (text, Super Chat, membership...) -> ChatMessage, or None for things we skip."""
    snippet = item.get("snippet") or {} if isinstance(item, dict) else {}
    kind = snippet.get("type")
    who = _author(item)
    user = str(who.get("displayName") or "").lstrip("@") or "someone"
    badges = tuple(name for key, name in _BADGES if who.get(key))
    text = str((snippet.get("textMessageDetails") or {}).get("messageText") or "")
    message = ChatMessage(platform="youtube", user=user, text=text, id=str(item.get("id") or ""),
                          user_id=str(who.get("channelId") or snippet.get("authorChannelId") or ""), badges=badges,
                          picture=str(who.get("profileImageUrl") or ""))
    if kind == "textMessageEvent":
        message.text = text or str(snippet.get("displayMessage") or "")
        return message if message.text else None
    if kind == "superChatEvent":
        details = snippet.get("superChatDetails") or {}
        amount, comment = str(details.get("amountDisplayString") or ""), str(details.get("userComment") or "")
        message.notice, message.kind, message.amount = True, "Super Chat", amount
        message.text = f"{user} sent {amount}" + (f": {comment}" if comment else "")
        return message
    if kind == "superStickerEvent":
        amount = str((snippet.get("superStickerDetails") or {}).get("amountDisplayString") or "")
        message.notice, message.kind, message.amount = True, "Super Chat", amount
        message.text = f"{user} sent {amount}"
        return message
    if kind == "newSponsorEvent":
        message.notice, message.kind, message.count = True, "Member", 1
        message.text = f"{user}: " + ("upgraded their membership" if (snippet.get("newSponsorDetails") or {})
                                      .get("isUpgrade") else "became a member")
        return message
    if kind == "memberMilestoneChatEvent":
        details = snippet.get("memberMilestoneChatDetails") or {}
        months, comment = int(details.get("memberMonth") or 0), str(details.get("userComment") or "")
        message.notice, message.kind, message.count = True, "Member", 1
        message.text = f"{user}: member for {months} month{'' if months == 1 else 's'}" + (f"  {comment}" if comment else "")
        return message
    if kind == "membershipGiftingEvent":
        count = int((snippet.get("membershipGiftingDetails") or {}).get("giftMembershipsCount") or 1)
        message.notice, message.kind, message.count = True, "Gift Memberships", count
        message.text = f"{user} gifted {count} membership{'' if count == 1 else 's'}"
        return message
    return None


def event_from_api(item: dict):
    """A liveChatMessage that is a stream event (a new member, a milestone, gifted memberships, a Super Chat or Super
    Sticker) -> StreamEvent for alerts; None for everything else."""
    from sprigcast.events import StreamEvent

    snippet = item.get("snippet") or {} if isinstance(item, dict) else {}
    kind, who = snippet.get("type"), _author(item)
    if not item.get("id"):
        return None
    common = {"platform": "youtube", "user": str(who.get("displayName") or "").lstrip("@"),
              "user_id": str(who.get("channelId") or ""), "id": "yt-" + str(item["id"]),
              "picture": str(who.get("profileImageUrl") or "")}
    if kind == "newSponsorEvent":
        return StreamEvent(kind="sub", tier="1", **common)
    if kind == "memberMilestoneChatEvent":
        details = snippet.get("memberMilestoneChatDetails") or {}
        return StreamEvent(kind="resub", tier="1", amount=max(1, int(details.get("memberMonth") or 1)),
                           text=str(details.get("userComment") or ""), **common)
    if kind == "membershipGiftingEvent":
        count = int((snippet.get("membershipGiftingDetails") or {}).get("giftMembershipsCount") or 1)
        return StreamEvent(kind="gift", tier="1", amount=max(1, count), **common)
    if kind in ("superChatEvent", "superStickerEvent"):
        details = snippet.get("superChatDetails") or snippet.get("superStickerDetails") or {}
        money = str(details.get("amountDisplayString") or "")
        return StreamEvent(kind="cheer", amount=max(1, round(_money(details.get("amountMicros")))), money=money,
                           text=str(details.get("userComment") or ""), **common)
    return None


def stream_objects(chunks):
    """The answers in a streamed JSON array ('[{...},{...}]', sent a piece at a time) as each one is complete."""
    decoder = json.JSONDecoder()
    buffer = ""
    for chunk in chunks:
        buffer += chunk.decode("utf-8", "replace") if isinstance(chunk, (bytes, bytearray)) else chunk
        while True:
            buffer = buffer.lstrip(" \r\n\t[,]")
            if not buffer:
                break
            try:
                value, end = decoder.raw_decode(buffer)
            except ValueError:
                break  # the rest of this answer is still on its way
            buffer = buffer[end:]
            if isinstance(value, dict):
                yield value


def next_youtube_day(now: float | None = None) -> float:
    """When YouTube's daily limit starts again: the next midnight Pacific, as time.time()."""
    try:
        from zoneinfo import ZoneInfo

        pacific = ZoneInfo("America/Los_Angeles")
    except Exception:  # noqa: BLE001 (no time zone data on this PC: build 8 on Windows, 2026-12-28): UTC-8
        pacific = _dt.timezone(_dt.timedelta(hours=-8))
    here = _dt.datetime.fromtimestamp(time.time() if now is None else now, pacific)
    midnight = _dt.datetime.combine(here.date() + _dt.timedelta(days=1), _dt.time(0), pacific)
    return midnight.timestamp()


def paused_words(until: float) -> str:
    """'YouTube's daily limit is used up. YouTube chat is paused until 2:00 AM.' in this computer's own time."""
    when = _dt.datetime.fromtimestamp(until).strftime("%I:%M %p").lstrip("0")
    return tr("YouTube's daily limit is used up. YouTube chat is paused until {time}.", time=when)


def quota_paused() -> float:
    """time.time() YouTube chat waits until, or 0 when it isn't waiting."""
    return _paused_until if _paused_until > time.time() else 0.0


def _quota_out() -> None:
    global _paused_until
    _paused_until = next_youtube_day()
    from sprigcast.output import stream_details

    log.info("youtube chat: YouTube's daily limit is used up: paused until its next day (this SprigCast used about "
             "%d units since it opened: %s)", stream_details.youtube_spent_total(), stream_details.youtube_spent_words())


def _is_quota(text: str) -> bool:
    low = (text or "").lower().replace(" ", "")
    return "quotaexceeded" in low or "dailylimit" in low


def _push(event) -> None:
    if event is not None:
        from sprigcast.events import EVENTS

        EVENTS.push(event)  # the same id twice (a reconnect reading chat again) shows once


def reading_off() -> bool:
    """The saved switch (OFF_SETTING) or SPRIGCAST_YOUTUBE_CHAT=off: YouTube chat isn't read at all."""
    import os

    if os.environ.get("SPRIGCAST_YOUTUBE_CHAT", "").strip().lower() == "off":
        return True
    from PySide6.QtCore import QSettings

    return str(QSettings().value(OFF_SETTING, False)).lower() in ("true", "1", "yes")


def _live() -> bool:
    return sending_to_youtube()


def sending_to_youtube() -> bool:
    """Live, and one of the places being sent to is YouTube (its own place, or a custom server on youtube.com).
    Streaming to Twitch only asks YouTube nothing. When the places can't be told yet, any stream counts.
    The window's thread only."""
    from sprigcast.chat_extras import live_places
    from sprigcast.plugin_hooks import output_since

    if output_since("stream") is None:
        return False
    places = live_places()
    return places is None or "youtube" in places


class YouTubeChat(QObject):
    """Reads your YouTube chat while you're live and signed in; waits (asking YouTube nothing) otherwise."""

    message = Signal(object)
    deleted = Signal(str)
    cleared = Signal(str)
    status = Signal(str)
    platform = "youtube"
    _found_signal = Signal(object, str)  # [(video, chat id)] or None, why
    _items = Signal(str, object, bool)  # video, items, fresh
    _room_over = Signal(str, str)  # video, why

    def __init__(self, parent: QObject | None = None):
        super().__init__(parent)
        self.channel = ""
        self.channel_id = ""  # your channel's YouTube id, once a broadcast was found (for its 7TV emotes)
        self.chats: dict[str, str] = {}  # video id -> its live chat id, for each broadcast read now
        self._stops: dict[str, threading.Event] = {}
        self._wanted = False
        self._finding = False
        self._tries = 0
        self._seen_ids: list[str] = []
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._step)
        self._found_signal.connect(self._found)
        self._items.connect(self._handle)
        self._room_over.connect(self._over)

    @property
    def room(self) -> str:
        """Your channel's YouTube id (for its 7TV emotes)."""
        return self.channel_id or (self.channel[len("channel/"):] if self.channel.startswith("channel/UC") else "")

    @property
    def video(self) -> str:
        return next(iter(self.chats), "")

    @property
    def videos(self) -> list[str]:
        """Every live stream whose chat is read now."""
        return list(self.chats)

    def start(self, handle: str) -> None:
        if self._wanted and handle == self.channel:
            return
        self.stop()
        self.channel, self._wanted, self._tries = handle, True, 0
        self.status.emit("connecting")
        self._step()

    def check_now(self) -> None:
        """You just went live: look for your broadcast right away."""
        if self._wanted and not self.chats and not self._finding:
            self._timer.start(0)

    def stop(self) -> None:
        self._wanted = False
        self._timer.stop()
        for video in list(self.chats):
            self._drop(video)

    # Finding your live broadcasts -----------------------------------------------------------------

    def _step(self) -> None:
        if not self._wanted or self._finding:
            return
        from sprigcast.output import stream_details

        if reading_off():
            self._stop_rooms()
            self.status.emit("offline: " + tr(OFF_WORDS))
            self._timer.start(LIVE_CHECK_S * 1000)
            return
        until = quota_paused()
        if until:
            self._stop_rooms()
            self.status.emit("offline: " + paused_words(until))
            self._timer.start(int(max(5.0, until - time.time() + 5) * 1000))
            return
        if not stream_details.account("youtube"):
            self._stop_rooms()
            self.status.emit("offline: " + tr(SIGN_IN))
            self._timer.start(LIVE_CHECK_S * 1000)
            return
        if not _live():
            self._stop_rooms()
            self.status.emit("waiting: " + tr("not live yet"))
            self._timer.start(LIVE_CHECK_S * 1000)
            return
        self._finding = True
        wanted = self.channel

        def run():
            try:
                self._found_signal.emit(_find(wanted), "")
            except Exception as exc:  # noqa: BLE001 (signed out, offline, the limit): tried again later
                self._found_signal.emit(None, str(exc) or type(exc).__name__)

        threading.Thread(target=run, name="youtube-chat-find", daemon=True).start()

    def _found(self, found, why: str) -> None:
        self._finding = False
        if not self._wanted:
            return
        if found is None:
            if _is_quota(why):
                _quota_out()
                self._step()
                return
            wait = BACKOFF[min(self._tries, len(BACKOFF) - 1)]
            self._tries += 1
            log.info("youtube chat: couldn't look for your live stream (%s); trying again in %d s",
                     why.split(".")[0][:120], wait)
            self.status.emit("offline: " + (tr(SIGN_IN) if "sign in" in why.lower() else tr("couldn't reach YouTube")))
            self._timer.start(wait * 1000)
            return
        self._tries = 0
        live: dict[str, str] = {}
        for video, chat in found:  # two broadcasts that share one chat (horizontal + vertical) are read once
            if chat not in live.values() and len(live) < MOST_ROOMS:
                live[video] = chat
        for video in [v for v in self.chats if v not in live]:
            self._drop(video)
        for video, chat in live.items():
            if video not in self.chats:
                self._add(video, chat)
        if self.chats:
            self.status.emit("live")
            self._timer.start(REFIND_S * 1000)
        else:
            self.status.emit("waiting: " + tr("YouTube stream not started"))
            self._timer.start(FIND_EVERY_S * 1000)

    # Reading one chat ------------------------------------------------------------------------------

    def _add(self, video: str, chat: str) -> None:
        stop = threading.Event()
        self.chats[video], self._stops[video] = chat, stop
        if len(self.chats) > 1:
            log.info("youtube chat: reading another live stream on this channel too (%d now)", len(self.chats))
        threading.Thread(target=self._read, args=(video, chat, stop), name="youtube-chat", daemon=True).start()

    def _drop(self, video: str) -> None:
        self.chats.pop(video, None)
        stop = self._stops.pop(video, None)
        if stop is not None:
            stop.set()

    def _stop_rooms(self) -> None:
        for video in list(self.chats):
            self._drop(video)

    def _read(self, video: str, chat: str, stop: threading.Event) -> None:
        """A worker: one stream after another until stopped, the stream ends or the day's limit is used up."""
        page, fresh, quiet, tries = None, False, 0, 0
        while not stop.is_set():
            try:
                lines, page, ended = self._one_stream(video, chat, page, fresh, stop)
            except _QuotaOut:
                self._room_over.emit(video, "quota")
                return
            except PermissionError:
                self._room_over.emit(video, "sign in")
                return
            except _Ended:
                self._room_over.emit(video, "ended")
                return
            except Exception as exc:  # noqa: BLE001 (offline, YouTube trouble): a pause, then on
                tries += 1
                if tries > len(BACKOFF):
                    self._room_over.emit(video, type(exc).__name__)
                    return
                log.info("youtube chat: a read failed (%s); trying again in %d s", type(exc).__name__,
                         BACKOFF[tries - 1])
                stop.wait(BACKOFF[tries - 1])
                continue
            tries, fresh = 0, True  # the first stream is what chat already held: shown, no alerts
            if ended:
                self._room_over.emit(video, "ended")
                return
            quiet = 0 if lines else quiet + 1
            if quiet >= QUIET_AFTER:
                stop.wait(QUIET_PAUSE_S)

    def _one_stream(self, video: str, chat: str, page: str | None, fresh: bool, stop) -> tuple[int, str | None, bool]:
        from sprigcast.output import stream_details as sd

        query = {"liveChatId": chat, "part": "id,snippet,authorDetails", "maxResults": "500"}
        if page:
            query["pageToken"] = page
        tokens = sd._access("youtube")
        try:
            response = self._open(f"{STREAM_URL}?{urllib.parse.urlencode(query)}", tokens["access_token"])
        except PermissionError:
            tokens = sd._refresh("youtube", tokens)
            response = self._open(f"{STREAM_URL}?{urllib.parse.urlencode(query)}", tokens["access_token"])
        lines, ended = 0, False
        with response:
            for answer in stream_objects(iter(lambda: response.read1(65536), b"")):
                if stop.is_set():
                    break
                items = [i for i in answer.get("items") or [] if isinstance(i, dict)]
                lines += len(items)
                if items:
                    self._items.emit(video, items, fresh)
                page = str(answer.get("nextPageToken") or page or "") or None
                ended = ended or bool(answer.get("offlineAt"))
        return lines, page, ended

    @staticmethod
    def _open(url: str, token: str):
        from sprigcast.output.oauth_loopback import HEADERS

        request = urllib.request.Request(url, headers={"Authorization": f"Bearer {token}",
                                                       "Accept": "application/json", **HEADERS})
        from sprigcast.output import stream_details

        stream_details.youtube_spent(5, "chat")  # (liveChatMessages.streamList, Google's quota table)
        try:
            return urllib.request.urlopen(request, timeout=STREAM_TIMEOUT_S)
        except urllib.error.HTTPError as exc:
            if exc.code == 401:
                raise PermissionError("token rejected") from exc
            reason = (exc.read() or b"").decode("utf-8", "replace")
            if _is_quota(reason):
                raise _QuotaOut() from exc
            low = reason.lower().replace(" ", "")
            if "livechatended" in low or "livechatnotfound" in low or exc.code == 404:
                raise _Ended() from exc
            raise

    def _handle(self, video: str, items: list, fresh: bool) -> None:
        if video not in self.chats:
            return
        for item in items:
            snippet = item.get("snippet") or {}
            kind = snippet.get("type")
            if kind == "messageDeletedEvent":
                self.deleted.emit(str((snippet.get("messageDeletedDetails") or {}).get("deletedMessageId") or ""))
                continue
            if kind == "userBannedEvent":
                banned = ((snippet.get("userBannedDetails") or {}).get("bannedUserDetails") or {}).get("channelId")
                if banned:
                    self.cleared.emit(str(banned))
                continue
            message = message_from_api(item)
            if message is None or message.id in self._seen_ids:
                continue
            self._seen_ids.append(message.id)
            del self._seen_ids[:-1000]
            message.room = video
            self.message.emit(message)
            if message.notice and fresh:  # members, milestones, gifts and Super Chats are stream events too
                _push(event_from_api(item))

    def _over(self, video: str, why: str) -> None:
        if self.chats.get(video) is None:
            return
        self._drop(video)
        if why == "quota":
            _quota_out()
        elif why == "sign in":
            self.status.emit("offline: " + tr(SIGN_IN))
        if self._wanted and not self._finding:
            self._timer.start(0 if why in ("quota", "ended") and not self.chats else 5000)


class _QuotaOut(Exception):
    pass


class _Ended(Exception):
    pass


def _find(wanted: str) -> list[tuple[str, str]]:
    """[(video id, live chat id)] of the broadcasts to read: your live ones, or the linked stream's (v:<id>)."""
    from sprigcast.output import stream_details as sd

    def call(token: str) -> list[tuple[str, str]]:
        if wanted.startswith("v:"):
            found = sd._yt(token, "GET", f"videos?part=liveStreamingDetails&id={urllib.parse.quote(wanted[2:])}")
            items = found.get("items") or [{}]
            chat = str((items[0].get("liveStreamingDetails") or {}).get("activeLiveChatId") or "")
            return [(wanted[2:], chat)] if chat else []
        found = sd._yt(token, "GET", "liveBroadcasts?part=snippet&broadcastStatus=active&broadcastType=all"
                                     f"&maxResults={MOST_ROOMS}")
        out = []
        for item in found.get("items") or []:
            snippet = item.get("snippet") or {} if isinstance(item, dict) else {}
            chat = str(snippet.get("liveChatId") or "")
            if chat and item.get("id"):
                out.append((str(item["id"]), chat))
        return out

    try:
        return sd._with_token("youtube", call)
    except sd.DetailsError as exc:
        if "daily limit" in str(exc).lower():
            raise RuntimeError("quotaExceeded") from exc
        raise
