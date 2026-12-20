"""Read a YouTube live stream's chat from just a channel @handle: no Google sign-in, no API key.

It does what the YouTube page itself does, so there's no daily quota and nothing to set up:

1. Open youtube.com/@handle/live. When the channel is live (or has a stream waiting), YouTube
   points that page at the stream's video. Otherwise we look again every minute.
2. Open the stream's pop-out chat page, which holds the first "continuation" token.
3. Ask youtubei/v1/live_chat/get_live_chat with that token, again and again: each answer brings
   the new messages and the next token, plus how long to wait before asking.

This is how chat tools have read YouTube for years, but it isn't an official API, so YouTube can
change it. Everything runs on Qt's event loop (QNetworkAccessManager), no thread.
"""

from __future__ import annotations

import json
import logging
import re

from PySide6.QtCore import QByteArray, QObject, QTimer, QUrl, Signal

from sprigcast.chat import ChatMessage

log = logging.getLogger(__name__)

BASE = "https://www.youtube.com"
AGENT = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
         "Chrome/140.0.0.0 Safari/537.36")
FALLBACK_VERSION = "2.20251101.00.00"
NOT_LIVE_RETRY = 60  # seconds between "is it live yet?" checks (each reads a ~1 MB page)
NOT_LIVE_SLOW = 180  # after half an hour of not live, check less often
POLL_MIN, POLL_MAX = 1.5, 10.0  # seconds between chat polls, whatever YouTube suggests
BACKOFF = (5, 10, 20, 40, 60)
# (Maple 2026-12-20, the 24/7 stream) one channel live twice (horizontal and vertical, each its own broadcast): every
# live stream's chat is read. While one is live, the channel's Live tab is looked at this often for the others.
STREAMS_EVERY = 120  # seconds (each look reads a ~1 MB page, as a "live yet?" check does)
STREAMS_FIRST = 5  # the first look, this soon after chat opens
MOST_ROOMS = 4  # live streams read at once on one channel

_VIDEO_ID = r"[A-Za-z0-9_-]{11}"


def handle_from_text(text: str) -> str | None:
    """'@name', 'youtube.com/@name', a /channel/UC… link, or a video link -> what to look up.

    Returns '@name', 'channel/UC…' or 'v:<video id>' (a specific stream), or None."""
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


def live_page_url(handle: str) -> str:
    return f"{BASE}/{handle}/live"


def video_from_live_page(page: str) -> str | None:
    """The live (or waiting) stream's video id from a channel's /live page, or None if not live."""
    m = re.search(r'<link rel="canonical" href="https://www\.youtube\.com/watch\?v=(' + _VIDEO_ID + ')"', page)
    if m:
        return m.group(1)
    at = page.find('"currentVideoEndpoint"')  # 2026 pages: the live video is the page's current video
    if at >= 0:
        m = re.search(r'"watchEndpoint":\{"videoId":"(' + _VIDEO_ID + ')"', page[at:at + 1500])
        if m:
            return m.group(1)
    m = re.search(r'"liveStreamabilityRenderer":\{"videoId":"(' + _VIDEO_ID + ')"', page)
    return m.group(1) if m else None


def live_videos_from_streams_page(page: str) -> list[str] | None:
    """The live videos on a channel's /streams page (newest first), or None when the page can't be read."""
    data = _initial_data(page)
    if not data:
        return None
    found: list[str] = []

    def walk(node) -> None:
        if isinstance(node, dict):
            for key in ("lockupViewModel", "videoRenderer", "gridVideoRenderer"):
                item = node.get(key)
                if isinstance(item, dict):
                    video = str(item.get("contentId") or item.get("videoId") or "")
                    words = json.dumps(item)
                    live = ("THUMBNAIL_OVERLAY_BADGE_STYLE_LIVE" in words or "BADGE_STYLE_TYPE_LIVE_NOW" in words
                            or '"style": "LIVE"' in words)
                    if live and re.fullmatch(_VIDEO_ID, video) and video not in found:
                        found.append(video)
                    return
            for value in node.values():
                walk(value)
        elif isinstance(node, list):
            for value in node:
                walk(value)

    walk(data)
    return found


def _initial_data(page: str) -> dict:
    m = re.search(r"(?:window\[\"ytInitialData\"\]|var ytInitialData|ytInitialData)\s*=\s*(\{.+?\})\s*;\s*</script>",
                  page, re.S)
    if not m:
        return {}
    try:
        return json.loads(m.group(1))
    except ValueError:
        return {}


def chat_setup(page: str) -> tuple[str, str, str | None, list]:
    """From the pop-out chat page: (api key, client version, first continuation, actions already there).

    Picks the "Live chat" view (every message) over "Top chat" (YouTube's filtered one)."""
    key = re.search(r'"INNERTUBE_API_KEY"\s*:\s*"([^"]+)"', page)
    version = re.search(r'"INNERTUBE_CLIENT_VERSION"\s*:\s*"([^"]+)"', page)
    renderer = _initial_data(page).get("contents", {}).get("liveChatRenderer", {})
    continuation = None
    try:
        items = (renderer["header"]["liveChatHeaderRenderer"]["viewSelector"]["sortFilterSubMenuRenderer"]
                 ["subMenuItems"])
        continuation = items[-1]["continuation"]["reloadContinuationData"]["continuation"]
    except (KeyError, IndexError, TypeError):
        pass
    if continuation is None:
        continuation, _ = _next(renderer.get("continuations", []))
    if continuation is None:
        m = re.search(r'"continuation"\s*:\s*"([^"]{20,})"', page)
        continuation = m.group(1) if m else None
    return (key.group(1) if key else "", version.group(1) if version else FALLBACK_VERSION, continuation,
            renderer.get("actions", []))


def _next(continuations: list) -> tuple[str | None, float]:
    for entry in continuations or []:
        for kind in ("invalidationContinuationData", "timedContinuationData", "reloadContinuationData",
                     "liveChatReplayContinuationData"):
            data = entry.get(kind)
            if data and data.get("continuation"):
                return data["continuation"], float(data.get("timeoutMs", 5000)) / 1000
    return None, 5.0


def parse_chat_response(data: dict) -> tuple[list, str | None, float]:
    """get_live_chat's answer -> (actions, next continuation or None when chat ended, seconds to wait)."""
    chat = data.get("continuationContents", {}).get("liveChatContinuation", {})
    continuation, wait = _next(chat.get("continuations", []))
    return chat.get("actions", []), continuation, min(max(wait, POLL_MIN), POLL_MAX)


def _runs(runs: list, emotes: list, images: dict) -> str:
    text = ""
    for run in runs or []:
        if "text" in run:
            text += run["text"]
            continue
        emoji = run.get("emoji")
        if not emoji:
            continue
        if emoji.get("isCustomEmoji"):
            label = (emoji.get("shortcuts") or [":" + emoji.get("emojiId", "emoji")[-8:] + ":"])[0]
            thumbs = emoji.get("image", {}).get("thumbnails") or []
            key = "yt-" + re.sub(r"[^\w-]", "", emoji.get("emojiId", ""))[-48:]
            if thumbs and key != "yt-":
                images[key] = thumbs[0].get("url", "")
                emotes.append((len(text), len(text) + len(label) - 1, key))
            text += label
        else:
            text += emoji.get("emojiId", "")  # a normal emoji is just the character
    return text


def _simple(value: dict | None) -> str:
    if not value:
        return ""
    if "simpleText" in value:
        return value["simpleText"]
    return "".join(r.get("text", "") for r in value.get("runs", []))


_BADGES = {"OWNER": "broadcaster", "MODERATOR": "moderator", "VERIFIED": "verified"}


def _photo(body: dict) -> str:
    """The chatter's picture (authorPhoto's biggest), for chat cards."""
    photos = (body.get("authorPhoto") or {}).get("thumbnails") or []
    photo = str((photos[-1] or {}).get("url") or "") if photos and isinstance(photos[-1], dict) else ""
    return "https:" + photo if photo.startswith("//") else photo


def message_from_item(item: dict) -> ChatMessage | None:
    """One chat item (text, Super Chat, membership...) -> ChatMessage, or None for things we skip."""
    for kind, body in item.items():
        if kind not in ("liveChatTextMessageRenderer", "liveChatPaidMessageRenderer",
                        "liveChatMembershipItemRenderer", "liveChatPaidStickerRenderer",
                        "liveChatSponsorshipsGiftPurchaseAnnouncementRenderer"):
            continue
        emotes: list = []
        images: dict = {}
        text = _runs(body.get("message", {}).get("runs", []), emotes, images)
        user = _simple(body.get("authorName")).lstrip("@") or "someone"
        badges = []
        for badge in body.get("authorBadges", []):
            renderer = badge.get("liveChatAuthorBadgeRenderer", {})
            icon = renderer.get("icon", {}).get("iconType")
            if icon in _BADGES:
                badges.append(_BADGES[icon])
            elif renderer.get("customThumbnail"):
                badges.append("member")
        message = ChatMessage(platform="youtube", user=user, text=text, id=body.get("id", ""),
                              user_id=body.get("authorExternalChannelId", ""), badges=tuple(badges),
                              emotes=emotes, images=images, picture=_photo(body))
        if kind in ("liveChatPaidMessageRenderer", "liveChatPaidStickerRenderer"):
            amount = _simple(body.get("purchaseAmountText"))
            message.notice, message.emotes = True, []
            message.text = f"{user} sent {amount}" + (f": {text}" if text else "")
            message.kind, message.amount = "Super Chat", amount
        elif kind == "liveChatMembershipItemRenderer":
            message.notice, message.emotes = True, []
            header = _simple(body.get("headerSubtext")) or "became a member"
            message.text = f"{user}: {header}" + (f"  {text}" if text else "")
            message.kind = "Member"
            message.count = 1
        elif kind == "liveChatSponsorshipsGiftPurchaseAnnouncementRenderer":
            header = body.get("header", {}).get("liveChatSponsorshipsHeaderRenderer", {})
            message.user = _simple(header.get("authorName")).lstrip("@") or user
            message.notice, message.emotes = True, []
            message.text = f"{message.user} {_simple(header.get('primaryText'))}".strip()
            message.kind = "Gift Memberships"
            given = re.search(r"\d[\d,]*", _simple(header.get("primaryText")))  # "Sent 5 … gift memberships"
            message.count = int(given.group().replace(",", "")) if given else 1
        elif not text:
            return None
        return message
    return None


def _number(text: str) -> float:
    """The first number in YouTube's words ("Gifted 5 memberships", "$1,234.50", "Member for 3 months")."""
    m = re.search(r"\d[\d,]*(?:\.\d+)?", text or "")
    try:
        return float(m.group(0).replace(",", "")) if m else 0.0
    except ValueError:
        return 0.0


def event_from_item(item: dict):
    """A chat item that is a stream event (a new member, a membership milestone, gifted memberships, a Super Chat or
    Super Sticker) -> StreamEvent for alerts; None for everything else (plain chat, a gift received)."""
    from sprigcast.events import StreamEvent

    for kind, body in item.items():
        if not isinstance(body, dict):
            continue
        user = _simple(body.get("authorName")).lstrip("@")
        photos = (body.get("authorPhoto") or {}).get("thumbnails") or []
        photo = str((photos[-1] or {}).get("url") or "") if photos and isinstance(photos[-1], dict) else ""
        photo = "https:" + photo if photo.startswith("//") else photo
        common = {"platform": "youtube", "user": user, "user_id": str(body.get("authorExternalChannelId") or ""),
                  "id": "yt-" + str(body.get("id") or ""), "picture": photo} if body.get("id") else None
        if common is None:
            continue
        if kind == "liveChatMembershipItemRenderer":
            milestone = _simple(body.get("headerPrimaryText"))  # "Member for 6 months": a milestone
            message = _runs(body.get("message", {}).get("runs", []), [], {})
            if milestone:
                months = int(_number(milestone)) * (12 if "year" in milestone.lower() else 1)
                return StreamEvent(kind="resub", tier="1", amount=max(1, months), text=message, **common)
            return StreamEvent(kind="sub", tier="1", text=message, **common)
        if kind == "liveChatSponsorshipsGiftPurchaseAnnouncementRenderer":
            header = body.get("header", {}).get("liveChatSponsorshipsHeaderRenderer", {})
            gifter = _simple(header.get("authorName")).lstrip("@") or user
            count = int(_number(_simple(header.get("primaryText"))))
            return StreamEvent(kind="gift", tier="1", amount=max(1, count), **{**common, "user": gifter})
        if kind in ("liveChatPaidMessageRenderer", "liveChatPaidStickerRenderer"):
            money = _simple(body.get("purchaseAmountText"))
            message = _runs(body.get("message", {}).get("runs", []), [], {})
            return StreamEvent(kind="cheer", amount=max(1, round(_number(money))), money=money, text=message,
                               **common)
    return None


def _push(event) -> None:
    if event is not None:
        from sprigcast.events import EVENTS

        EVENTS.push(event)  # the same id twice (a reconnect reading chat again) shows once


class YouTubeChat(QObject):
    """Follows one channel: waits for it to go live, reads chat while it is, then waits again."""

    message = Signal(object)
    deleted = Signal(str)
    cleared = Signal(str)
    status = Signal(str)
    platform = "youtube"

    def __init__(self, parent: QObject | None = None):
        super().__init__(parent)
        self.channel = ""
        self.video = ""
        self._key, self._version, self._continuation = "", FALLBACK_VERSION, None
        self._net = None
        self._reply = None
        self._wanted = False
        self._tries = 0
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._step)
        self._stage = "find"
        self._checks = 0  # "not live yet" checks in a row
        self._seen_ids: list[str] = []  # shared with the other streams' readers (a line is shown once)
        self.rooms: dict[str, YouTubeChat] = {}  # video id -> the reader of another live stream on this channel
        self._streams_reply = None
        self._streams_timer = QTimer(self)
        self._streams_timer.setSingleShot(True)
        self._streams_timer.timeout.connect(self._look_for_streams)

    @property
    def room(self) -> str:
        """The channel's YouTube id, when that is how it was named (for its 7TV emotes)."""
        return self.channel[len("channel/"):] if self.channel.startswith("channel/UC") else ""

    def start(self, handle: str) -> None:
        if self._wanted and handle == self.channel:
            return
        self.stop()
        self.channel, self._wanted, self._tries, self._stage = handle, True, 0, "find"
        self.status.emit("connecting")
        self._step()

    def check_now(self) -> None:
        """You just went live: if this is only waiting for the stream to start, look right away."""
        if self._wanted and self._stage == "find" and self._reply is None and self._timer.isActive():
            self._checks = 0
            self._timer.start(0)

    @property
    def videos(self) -> list[str]:
        """Every live stream whose chat is read now: this one first, then the channel's others."""
        out = [self.video] if self.video and self._stage == "poll" else []
        return out + [v for v, r in self.rooms.items() if r._stage == "poll" and v not in out]

    def stop(self) -> None:
        self._wanted = False
        self._timer.stop()
        self._streams_timer.stop()
        if self._streams_reply is not None:
            reply, self._streams_reply = self._streams_reply, None
            reply.finished.disconnect()
            reply.abort()
            reply.deleteLater()
        for video in list(self.rooms):
            self._drop_room(video)
        if self._reply is not None:
            reply, self._reply = self._reply, None
            reply.finished.disconnect()
            reply.abort()
            reply.deleteLater()

    # The three stages ---------------------------------------------------------------------

    def _step(self) -> None:
        if not self._wanted:
            return
        if self._stage == "find":
            if self.channel.startswith("v:"):
                self.video = self.channel[2:]
                self._stage = "open"
                self._step()
                return
            self._get(live_page_url(self.channel), self._found)
        elif self._stage == "open":
            self._get(f"{BASE}/live_chat?is_popout=1&v={self.video}", self._opened)
        else:
            body = {"context": {"client": {"clientName": "WEB", "clientVersion": self._version, "hl": "en"}},
                    "continuation": self._continuation}
            url = f"{BASE}/youtubei/v1/live_chat/get_live_chat?prettyPrint=false"
            if self._key:
                url += f"&key={self._key}"
            self._post(url, body, self._polled)

    def _found(self, page: str) -> None:
        video = video_from_live_page(page)
        if not video:
            self._checks += 1
            self._wait("not live yet", NOT_LIVE_RETRY if self._checks < 30 else NOT_LIVE_SLOW)
            return
        self._checks = 0
        self._drop_room(video)  # read here from now on (its own stream ended, or this is the one /live shows)
        self.video, self._stage = video, "open"
        self._step()

    def _opened(self, page: str) -> None:
        self._key, self._version, self._continuation, actions = chat_setup(page)
        if not self._continuation:  # a video without live chat (ended, or chat turned off)
            self._stage = "find"
            self._wait("no live chat on this stream", NOT_LIVE_RETRY)
            return
        self._stage, self._tries = "poll", 0
        self.status.emit("live")
        self._handle(actions, fresh=False)  # what chat already held: shown, but no alert for an old Super Chat
        self._timer.start(int(POLL_MIN * 1000))
        if not self.channel.startswith("v:") and not self._streams_timer.isActive():
            self._streams_timer.start(STREAMS_FIRST * 1000)

    def _polled(self, page: str) -> None:
        try:
            data = json.loads(page)
        except ValueError:
            self._failed("YouTube sent something unexpected")
            return
        actions, continuation, wait = parse_chat_response(data)
        self._handle(actions)
        if continuation is None:  # the stream ended: look for the next one
            self._stage = "find"
            self._wait("stream ended", NOT_LIVE_RETRY)
            return
        self._continuation, self._tries = continuation, 0
        self.status.emit("live")
        self._timer.start(int(wait * 1000))

    def _handle(self, actions: list, fresh: bool = True) -> None:
        for action in actions:
            if "addChatItemAction" in action:
                item = action["addChatItemAction"].get("item", {})
                message = message_from_item(item)
                if message is not None and message.id not in self._seen_ids:
                    self._seen_ids.append(message.id)
                    del self._seen_ids[:-1000]
                    message.room = message.room or self.video
                    self.message.emit(message)
                    if message.notice and fresh:  # members, milestones, gifts and Super Chats are stream events too
                        _push(event_from_item(item))
            elif "markChatItemAsDeletedAction" in action:
                self.deleted.emit(action["markChatItemAsDeletedAction"].get("targetItemId", ""))
            elif "markChatItemsByAuthorAsDeletedAction" in action:
                channel = action["markChatItemsByAuthorAsDeletedAction"].get("externalChannelId", "")
                if channel:
                    self.cleared.emit(channel)

    def _wait(self, why: str, seconds: float) -> None:
        self.status.emit(f"waiting: {why}")
        self._timer.start(int(seconds * 1000))

    def _failed(self, why: str) -> None:
        wait = BACKOFF[min(self._tries, len(BACKOFF) - 1)]
        self._tries += 1
        log.info("youtube chat: %s; retrying in %d s", why, wait)  # no names
        if self._tries > 3 and self._stage == "poll":
            self._stage = "open"  # the token may have gone stale: start chat over
        self.status.emit(f"offline: {why}")
        self._timer.start(wait * 1000)

    # The channel's other live streams -------------------------------------------------------------

    def _look_for_streams(self) -> None:
        if not self._wanted or self._streams_reply is not None or self.channel.startswith("v:"):
            return
        if self._stage != "poll":  # this one isn't live: /live finds the next; look again later
            self._streams_timer.start(STREAMS_EVERY * 1000)
            return
        reply = self._streams_reply = self._manager().get(self._request(f"{BASE}/{self.channel}/streams"))

        def finished():
            if self._streams_reply is not reply:
                return
            self._streams_reply = None
            reply.deleteLater()
            from PySide6.QtNetwork import QNetworkReply

            if reply.error() == QNetworkReply.NetworkError.NoError:
                self._streams_found(live_videos_from_streams_page(
                    bytes(reply.readAll().data()).decode("utf-8", "replace")))
            if self._wanted:
                self._streams_timer.start(STREAMS_EVERY * 1000)

        reply.finished.connect(finished)

    def _streams_found(self, live: list[str] | None) -> None:
        """Start reading the live streams found beside this one; stop those no longer live."""
        if not live:  # unread, or nothing marked live (the page lags behind /live): keep what's read
            return
        others = [v for v in live if v != self.video][:MOST_ROOMS - 1]
        for video in [v for v in self.rooms if v not in others]:
            self._drop_room(video)
        for video in others:
            if video not in self.rooms:
                self._add_room(video)

    def _add_room(self, video: str) -> None:
        room = YouTubeChat(self)
        room._seen_ids = self._seen_ids
        room._net = self._manager()
        room.message.connect(self.message)
        room.deleted.connect(self.deleted)
        room.cleared.connect(self.cleared)
        self.rooms[video] = room
        log.info("youtube chat: reading another live stream on this channel too (%d now)", len(self.rooms) + 1)
        room.start("v:" + video)

    def _drop_room(self, video: str) -> None:
        room = self.rooms.pop(video, None)
        if room is not None:
            room.stop()
            room.deleteLater()

    # Network --------------------------------------------------------------------------------

    def _request(self, url: str):
        from PySide6.QtNetwork import QNetworkRequest

        request = QNetworkRequest(QUrl(url))
        request.setRawHeader(b"User-Agent", AGENT.encode())
        request.setRawHeader(b"Accept-Language", b"en-US,en;q=0.9")
        request.setRawHeader(b"Cookie", b"CONSENT=YES+1; SOCS=CAI")  # skip the EU cookie page
        request.setTransferTimeout(15000)
        return request

    def _manager(self):
        if self._net is None:
            from PySide6.QtNetwork import QNetworkAccessManager

            self._net = QNetworkAccessManager(self)
        return self._net

    def _get(self, url: str, done) -> None:
        self._watch(self._manager().get(self._request(url)), done)

    def _post(self, url: str, body: dict, done) -> None:
        from PySide6.QtNetwork import QNetworkRequest

        request = self._request(url)
        request.setHeader(QNetworkRequest.KnownHeaders.ContentTypeHeader, "application/json")
        self._watch(self._manager().post(request, QByteArray(json.dumps(body).encode())), done)

    def _watch(self, reply, done) -> None:
        self._reply = reply

        def finished():
            if self._reply is not reply:
                return
            self._reply = None
            reply.deleteLater()
            from PySide6.QtNetwork import QNetworkReply

            if reply.error() != QNetworkReply.NetworkError.NoError:
                self._failed(reply.errorString())
                return
            done(bytes(reply.readAll().data()).decode("utf-8", "replace"))

        reply.finished.connect(finished)
