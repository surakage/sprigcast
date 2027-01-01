"""Chat back and moderate from the Chat panel: timeout, ban, delete a message, block.

Each platform's own official API, as the account you signed in with, so it only works where that account may do
it (your own chat, or one you moderate). Everything here makes web calls: run it on a worker.

* Twitch: output/twitch_auth.py (Helix). Everything.
* Kick: its public API, with the sign-in kept for Stream details. Sending chat, timeout and ban; Kick's API
  has no block, and deleting one message waits until its endpoint has been checked on a real channel.
* YouTube: the Data API with the YouTube sign-in (its `youtube` permission, already asked for, so no new
  sign-in): sending chat, timeout, ban and delete, in a live chat that sign-in owns or moderates. Its chat is read without the API, so a line is
  found again in the API's list (same author and words) to delete it.

A sign-in made before these were asked for can't do them: NeedsAllow says so, and the panel offers the sign-in.
Nothing here writes names or messages to the log.
"""

from __future__ import annotations

import logging
import re
import threading
import urllib.parse

log = logging.getLogger(__name__)

POWERS = {  # platform -> what SprigCast can do there on a chat line
    "twitch": ("timeout", "ban", "delete", "block"),
    "kick": ("timeout", "ban"),
    "youtube": ("timeout", "ban", "delete"),
}
CAN_SAY = ("twitch", "kick", "youtube")
TIMEOUTS = ((60, "1 minute"), (600, "10 minutes"), (3600, "1 hour"), (86400, "1 day"))
KICK_SAY_SCOPE = "chat:write"
KICK_BAN_SCOPE = "moderation:ban"
KICK_DELETE_SCOPE = "moderation:chat_message:manage"  # DELETE /chat/{message_id}: asked for only once the Kick app
# allows it (service_signin.KICK_DELETE_READY), as a sign-in asking for more than the app allows fails
KICK_TEXT_MAX = 500
YOUTUBE_TEXT_MAX = 200  # liveChatMessages.insert takes up to 200 characters
TIKTOK_TEXT_MAX = 150  # a TikTok LIVE comment (sent through TikFinity, chat/tikfinity_send.py)
KICK_LONGEST_MINUTES = 10080  # a week

_kick_ids: dict[str, int] = {}  # channel name -> broadcaster user id (it never changes)
_kick_lock = threading.Lock()


class ModerationError(Exception):
    """Worded for the person."""


class NeedsAllow(ModerationError):
    """The sign-in doesn't allow this yet: signing in again once does."""

    def __init__(self, platform: str, text: str):
        super().__init__(text)
        self.platform = platform


def length_words(seconds: int) -> str:
    return next((words for length, words in TIMEOUTS if length == seconds), f"{max(1, seconds // 60)} minutes")


# Kick --------------------------------------------------------------------------------------------------


def _kick(scope: str, call, account: str = "kick"):
    """call(token) with the Kick sign-in (account "kick-bot": the Chat Bot's own), when it allows `scope`."""
    from sprigcast.output import stream_details as sd

    try:
        if not sd.allowed(account, scope):
            if account == "kick-bot":
                raise ModerationError("Sign the Kick bot in again (Tools › Chat › Chat Bot).")
            raise NeedsAllow("kick", "Sign in to Kick again once to allow this (Settings › Going Live › Destinations).")
        return sd._with_token(account, call)
    except NeedsAllow:
        raise
    except sd.NeedsSignIn as exc:
        if "said no" in str(exc):  # allowed by the sign-in, refused for this chat
            raise ModerationError("Kick said no. You may not be a moderator in this chat.") from exc
        raise NeedsAllow("kick", str(exc)) from exc
    except sd.DetailsError as exc:
        raise ModerationError(str(exc)) from exc


def _kick_broadcaster(token: str, channel: str) -> int:
    from sprigcast.output import stream_details as sd

    channel = channel.lower()
    with _kick_lock:
        known = _kick_ids.get(channel)
    if known:
        return known
    found = sd._call("GET", f"{sd.KICK_API}/channels?slug={urllib.parse.quote(channel)}", token, who="Kick")
    rows = found.get("data") or []
    try:
        user_id = int(rows[0]["broadcaster_user_id"])
    except (IndexError, KeyError, TypeError, ValueError) as exc:
        raise sd.DetailsError(f"No Kick channel called {channel}.") from exc
    with _kick_lock:
        _kick_ids[channel] = user_id
    return user_id


_KICK_LINK = re.compile(r"(?:https?://)?(?:www\.)?(?:[\w-]+\.)+[a-z]{2,}(?:/\S*)?", re.IGNORECASE)
_KICK_PLAIN = re.compile(r"[^\w\s.,!?'\"():;&%#@+=/-]")  # emoji and other symbols
# Kick's own refusals (owner's build 19 stream, 2026-12-18): a channel that blocks links from non-mods, and too many
# symbols. Kick says which in its answer; SprigCast tries once more without them.
KICK_REFUSALS = {"NO_LINKS_ERROR": "links", "MAX_SPECIAL_CHARS_ERROR": "symbols"}


def kick_safe(text: str, drop: set[str]) -> str:
    """The line with what Kick refused taken out: links ("links"), emoji and symbols ("symbols")."""
    if "links" in drop:
        text = _KICK_LINK.sub("", text)
    if "symbols" in drop:
        text = _KICK_PLAIN.sub("", text)
    text = " ".join(text.split())
    return re.sub(r"\s+([.,!?:;])", r"\1", text).strip(" :-")


def _kick_say(channel: str, text: str, account: str = "kick") -> None:
    from sprigcast.output import stream_details as sd

    def post(token: str, words: str) -> None:
        body = {"broadcaster_user_id": _kick_broadcaster(token, channel), "content": words[:KICK_TEXT_MAX],
                "type": "user"}
        reply = sd._call("POST", f"{sd.KICK_API}/chat", token, body, who="Kick")
        sent = reply.get("data") if isinstance(reply.get("data"), dict) else {}
        if sent.get("is_sent") is False:
            raise sd.DetailsError("Kick didn't post it.")

    def call(token: str) -> None:
        drop: set[str] = set()
        words = text
        for _ in range(len(KICK_REFUSALS) + 1):
            try:
                post(token, words)
                if drop:
                    log.info("kick chat: Kick doesn't take %s here, so it was sent without them",
                             " or ".join(sorted(drop)))
                return
            except sd.DetailsError as exc:
                why = {v for k, v in KICK_REFUSALS.items() if k in str(exc)} - drop
                if not why:
                    raise
                drop |= why
                words = kick_safe(text, drop)
                if len(words.split()) < 3:  # nothing worth saying is left
                    raise sd.DetailsError(
                        "Kick doesn't take links from the Chat Bot here. Give this message its own Kick wording, "
                        "or make the bot a moderator on Kick.") from exc

    _kick(KICK_SAY_SCOPE, call, account)


def kick_delete(channel: str, message_id: str) -> bool:
    """Delete one Kick chat line (Auto Mod's spam sweep). False, quietly, when the Kick sign-in doesn't allow it
    yet; raises ModerationError when Kick says no."""
    from sprigcast.output import stream_details as sd

    if not message_id or not sd.allowed("kick", KICK_DELETE_SCOPE):
        return False

    def call(token: str) -> None:
        sd._call("DELETE", f"{sd.KICK_API}/chat/{urllib.parse.quote(str(message_id))}", token, who="Kick")

    _kick(KICK_DELETE_SCOPE, call)
    return True


def _kick_ban(channel: str, user_id: str, seconds: int) -> None:
    from sprigcast.output import stream_details as sd

    try:
        who = int(user_id)
    except ValueError as exc:
        raise ModerationError("Kick didn't say who wrote that.") from exc

    def call(token: str) -> None:
        body: dict = {"broadcaster_user_id": _kick_broadcaster(token, channel), "user_id": who}
        if seconds:  # Kick counts a timeout in minutes; no duration is a ban
            body["duration"] = max(1, min(round(seconds / 60), KICK_LONGEST_MINUTES))
        sd._call("POST", f"{sd.KICK_API}/moderation/bans", token, body, who="Kick")

    _kick(KICK_BAN_SCOPE, call)


# YouTube -----------------------------------------------------------------------------------------------

_yt_chats: dict[str, str] = {}  # video id -> its live chat's id (it never changes)
# (Mike SC-QEEB52) streams whose chat YouTube said has ended (YouTube switched off mid-stream): no more lines
# are sent there, so a timer doesn't keep posting into a closed chat. A stream id is never live again.
_yt_ended: set[str] = set()


def _youtube(call, account: str = "youtube", video: str = ""):
    """call(token) with the YouTube sign-in (account "youtube-bot": the Chat Bot's own), worded errors. A chat
    YouTube says has ended is remembered for `video` (youtube_ended)."""
    from sprigcast.output import stream_details as sd

    try:
        return sd._with_token(account, call)
    except sd.ChatEnded as exc:
        if video and video not in _yt_ended:
            _yt_ended.add(video)
            log.info("chat: a YouTube stream's chat ended; no more lines go there")
        raise ModerationError(str(exc)) from exc
    except sd.DetailsError as exc:
        raise ModerationError(str(exc)) from exc


def youtube_ended(video: str) -> bool:
    """True once YouTube said this stream's chat has ended."""
    return video in _yt_ended


def _youtube_chat_id(token: str, video: str) -> str:
    from sprigcast.output import stream_details as sd

    if video not in _yt_chats:
        found = sd._yt(token, "GET", f"videos?part=liveStreamingDetails&id={urllib.parse.quote(video)}")
        items = found.get("items") or [{}]
        chat = str((items[0].get("liveStreamingDetails") or {}).get("activeLiveChatId") or "")
        if not chat:
            raise ModerationError("That YouTube stream has no live chat right now.")
        _yt_chats[video] = chat
    return _yt_chats[video]


def youtube_one_per_chat(videos: list[str], account: str = "youtube") -> list[str]:
    """The live streams to post a line in so each live chat gets it once: two streams that share one chat (Maple
    2026-12-26: a horizontal and a vertical broadcast) count as one, the first kept. Asks YouTube only for a stream
    not seen before (the same look-up a send does, kept after); when that can't be done the stream stays in, so a
    line is never lost. A helper thread."""
    videos = [v for v in videos if v not in _yt_ended]
    if len(videos) < 2:
        return list(videos)

    def call(token: str) -> None:
        for video in videos:
            try:
                _youtube_chat_id(token, video)
            except Exception as exc:  # noqa: BLE001 (the send itself words it for the streamer)
                log.info("chat: a YouTube stream's chat wasn't found (%s)", type(exc).__name__)

    if any(v not in _yt_chats for v in videos):
        try:
            _youtube(call, account)
        except Exception:  # noqa: BLE001
            log.info("chat: YouTube's chats couldn't be compared, each stream gets the line")
    kept, chats = [], set()
    for video in videos:
        chat = _yt_chats.get(video) or f"video:{video}"
        if chat not in chats:
            chats.add(chat)
            kept.append(video)
    return kept


def _youtube_say(video: str, text: str, account: str = "youtube") -> None:
    """Post `text` in the live video's chat as the YouTube sign-in (liveChatMessages.insert)."""
    from sprigcast.output import stream_details as sd

    if not video:
        raise ModerationError("SprigCast hasn't found the YouTube stream's chat yet.")
    if video in _yt_ended:
        raise ModerationError("That YouTube stream has ended, so its chat is closed.")

    def call(token: str) -> None:
        snippet = {"liveChatId": _youtube_chat_id(token, video), "type": "textMessageEvent",
                   "textMessageDetails": {"messageText": text[:YOUTUBE_TEXT_MAX]}}
        sd._yt(token, "POST", "liveChat/messages?part=snippet", {"snippet": snippet})

    _youtube(call, account, video)


def _youtube_ban(video: str, user_id: str, seconds: int) -> str:
    from sprigcast.output import stream_details as sd

    if not user_id:
        raise ModerationError("YouTube didn't say who wrote that.")

    def call(token: str) -> None:
        snippet: dict = {"liveChatId": _youtube_chat_id(token, video), "type": "temporary" if seconds else "permanent",
                         "bannedUserDetails": {"channelId": user_id}}
        if seconds:
            snippet["banDurationSeconds"] = int(seconds)
        made = sd._yt(token, "POST", "liveChat/bans?part=snippet", {"snippet": snippet})
        return str((made or {}).get("id") or "")

    return str(_youtube(call) or "")


def youtube_message_id(items: list, message_id: str, user_id: str, text: str) -> str:
    """The API's id for a chat line read from the page: the same id if the API has it, else the newest line by
    the same author with the same words. "" when it isn't there (too old, or already gone)."""
    for item in items:
        if item.get("id") == message_id:
            return message_id
    for item in reversed(items):
        snippet, author = item.get("snippet") or {}, item.get("authorDetails") or {}
        words = snippet.get("displayMessage") or (snippet.get("textMessageDetails") or {}).get("messageText") or ""
        if author.get("channelId") == user_id and words.strip() == text.strip():
            return str(item.get("id") or "")
    return ""


def _youtube_delete(video: str, message_id: str, user_id: str, text: str) -> None:
    from sprigcast.output import stream_details as sd

    def call(token: str) -> None:
        chat = _youtube_chat_id(token, video)
        found = sd._yt(token, "GET", f"liveChat/messages?liveChatId={urllib.parse.quote(chat)}"
                                     "&part=snippet,authorDetails&maxResults=2000")
        wanted = youtube_message_id(found.get("items") or [], message_id, user_id, text)
        if not wanted:
            raise ModerationError("YouTube no longer has that message.")
        sd._yt(token, "DELETE", f"liveChat/messages?id={urllib.parse.quote(wanted)}")

    _youtube(call)


# Any platform ------------------------------------------------------------------------------------------


def say(platform: str, channel: str, text: str, as_bot: bool = False) -> None:
    """Say `text` in `channel`'s chat as the signed-in account. Raises ModerationError worded for the person.
    YouTube: `channel` is the live video's id, as for act(). as_bot (YouTube, Kick): as the Chat Bot's own
    account (chat_bot.sign_in_bot), not yours."""
    if platform == "tiktok":  # TikFinity's chatbot posts it, as your TikTok account (no bot account there)
        from sprigcast.chat import tikfinity_send

        if tikfinity_send.ready() and (why := tikfinity_send.blocked()):
            tikfinity_send.lost(why)
            raise ModerationError(why)
        if not tikfinity_send.say(text):
            raise ModerationError("Turn on Send TikTok Chat in Tools › Chat › TikFinity to write in TikTok chat.")
        log.info("tiktok chat: message queued for TikFinity (%d characters)", len(text))  # no words
        return
    if platform == "youtube":
        _youtube_say(channel, text, "youtube-bot" if as_bot else "youtube")
        log.info("youtube chat: message sent%s", " as the bot" if as_bot else "")  # no words or names
        return
    if platform == "kick":
        _kick_say(channel, text, "kick-bot" if as_bot else "kick")
        log.info("kick chat: message sent%s (%d characters)", " as the bot" if as_bot else "", len(text))  # no words
        return
    from sprigcast.output import twitch_auth

    try:
        twitch_auth.send_chat(channel, text)
    except twitch_auth.TwitchAuthError as exc:
        raise ModerationError(str(exc)) from exc
    log.info("twitch chat: message sent (%d characters)", len(text))  # no words
    return ""


def unban(platform: str, channel: str, *, user_id: str = "", ban_id: str = "") -> None:
    """Undo a ban (Auto Mod's ban log). YouTube needs the ban's id that act() returned. Raises ModerationError."""
    if platform == "youtube":
        if not ban_id:
            raise ModerationError("YouTube didn't give that ban an id, so unban them in YouTube Studio.")
        from sprigcast.output import stream_details as sd

        _youtube(lambda token: sd._yt(token, "DELETE", f"liveChat/bans?id={urllib.parse.quote(ban_id)}"))
    elif platform == "kick":
        from sprigcast.output import stream_details as sd

        try:
            who = int(user_id)
        except ValueError as exc:
            raise ModerationError("Kick didn't say who that was.") from exc
        if not channel:
            raise ModerationError("SprigCast isn't reading that Kick chat right now.")

        def call(token: str) -> None:
            body = {"broadcaster_user_id": _kick_broadcaster(token, channel), "user_id": who}
            sd._call("DELETE", f"{sd.KICK_API}/moderation/bans", token, body, who="Kick")

        _kick(KICK_BAN_SCOPE, call)
    elif platform == "twitch":
        from sprigcast.output import twitch_auth

        if not channel:
            raise ModerationError("SprigCast isn't reading that Twitch chat right now.")
        try:
            twitch_auth.moderate(channel, "unban", user_id=user_id)
        except twitch_auth.NeedsReconnect as exc:
            raise NeedsAllow("twitch", str(exc)) from exc
        except twitch_auth.TwitchAuthError as exc:
            raise ModerationError(str(exc)) from exc
    else:
        raise ModerationError("SprigCast can't do that on this platform yet.")
    log.info("%s chat: unban done", platform)  # no names


def act(platform: str, channel: str, action: str, *, user_id: str = "", message_id: str = "",
        seconds: int = 0, text: str = "") -> str:
    """One of POWERS[platform] on a chat line's sender or the line itself. Raises ModerationError.
    YouTube: `channel` is the live video's id, and `text` the line's words (to find it for a delete). Returns
    YouTube's ban id for a ban there (unban() needs it), else ""."""
    if action not in POWERS.get(platform, ()):
        raise ModerationError("SprigCast can't do that on this platform yet.")
    if platform == "youtube":
        if not channel:
            raise ModerationError("SprigCast hasn't found the YouTube stream's chat yet.")
        ban_id = ""
        if action == "delete":
            _youtube_delete(channel, message_id, user_id, text)
        else:
            ban_id = _youtube_ban(channel, user_id, seconds if action == "timeout" else 0)
        log.info("youtube chat: %s done", action)  # in the logbook, no names
        return ban_id
    if platform == "kick":
        _kick_ban(channel, user_id, seconds if action == "timeout" else 0)
        log.info("kick chat: %s done", action)  # in the logbook, no names
        return ""
    from sprigcast.output import twitch_auth

    try:
        twitch_auth.moderate(channel, action, user_id=user_id, message_id=message_id, seconds=seconds)
    except twitch_auth.NeedsReconnect as exc:
        raise NeedsAllow("twitch", str(exc)) from exc
    except twitch_auth.TwitchAuthError as exc:
        raise ModerationError(str(exc)) from exc


def warn(platform: str, channel: str, *, user_id: str, reason: str) -> bool:
    """The platform's own warning (Twitch's: the chatter must accept it before chatting again). True when it was
    given; False where there is none, or the sign-in doesn't allow it yet, and the caller says the warning in chat
    instead. Worker."""
    if platform != "twitch":
        return False
    try:  # Twitch's warnings come with its new permissions (chat/twitch_mod.py, Root's): until that is in, chat
        from sprigcast.chat import twitch_mod
    except ImportError:
        return False
    try:
        twitch_mod.warn(channel, user_id, reason)
    except ModerationError as exc:  # (NeedsAllow too: an older sign-in)
        log.info("twitch chat: its own warning couldn't be given (%s), so it is said in chat", type(exc).__name__)
        return False
    log.info("twitch chat: warning given")  # no names
    return True


# Who wrote it ------------------------------------------------------------------------------------------


def account_made(platform: str, user_id: str) -> str:
    """When a chatter's account was made ("2023-04-01T…"), "" when the platform doesn't say or you aren't signed
    in there. Twitch: Helix users (no extra permission). YouTube: the channel's start (1 quota unit). Worker."""
    if not user_id:
        return ""
    try:
        if platform == "twitch":
            from sprigcast.output import twitch_auth

            found = twitch_auth.helix_get(lambda _me: f"/users?id={urllib.parse.quote(user_id)}")
            return str(((found.get("data") or [{}])[0]).get("created_at") or "")
        if platform == "youtube":
            from sprigcast.output import stream_details as sd

            found = sd._with_token("youtube", lambda token: sd._yt(
                token, "GET", f"channels?part=snippet&id={urllib.parse.quote(user_id)}"))
            return str((((found.get("items") or [{}])[0]).get("snippet") or {}).get("publishedAt") or "")
    except Exception as exc:  # noqa: BLE001  the card just leaves the line out
        log.info("chat: account age not read (%s)", type(exc).__name__)
    return ""


def age_words(made: str, now: float | None = None) -> str:
    """"3 years ago", "5 months ago", "12 days ago", "Today" from an ISO time; "" if it can't be read."""
    import datetime
    import time

    try:
        when = datetime.datetime.fromisoformat(made.replace("Z", "+00:00")).timestamp()
    except ValueError:
        return ""
    days = int(((now if now is not None else time.time()) - when) // 86400)
    if days < 1:
        return "Today"
    for size, word in ((365, "year"), (30, "month"), (1, "day")):
        if days >= size:
            count = days // size
            return f"{count} {word}{'s' if count != 1 else ''} ago"
    return "Today"
