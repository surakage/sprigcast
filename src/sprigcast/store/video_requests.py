"""Video Requests: viewers ask for YouTube videos, SprigCast keeps the list and plays them on stream one after another.

(User 2026-12-08: "viewers add youtube links to a list using redemption, it adds it to a list and i am able to play,
skip, pause or remove from the list, and it places it in a source automatically so u dont have to change the link
manually".)

Asking: a channel point reward you pick (made in Tools > Rewards) on Twitch or Kick, or `!sr` (and your own word, `!vr`)
in Twitch, YouTube and Kick chat, with a YouTube link or a song's name (Find by Name: YouTube's first match). It's
checked first, on a helper thread: it must be a YouTube video that may play outside YouTube, not a live stream, no
longer than Longest Video, not already in the list (or played this stream, with No Repeats), and the viewer may have
only Per Viewer waiting. A refused one is refunded, and chat is told why (Say in Chat). A redemption is kept once its
video starts playing; one you remove is refunded. `!wrongsong` takes the viewer's newest one back.

(User 2026-12-28 "Add all the missing", "make it an overall experience") Chat requests can cost the Chat Bot's own points
(Costs Points): taken when it goes in the list, given back whenever a redemption would be. The Ignore List holds here too.
When nobody has asked, your Backup Playlist plays (YouTube links, or a playlist's link); a request waits for the song
that's on, then goes first.

Playing: + → Plugins → Video Requests puts a sprig of its own on top: the player (a web page leaf, "Video Requests
player", with YouTube's own embed player) and the Now Playing card below it. The next video starts by itself when one
ends; the player shows nothing while the list is empty. Its sound is its own strip on the Sound card, kept out of
VOD-safe places at first (music is often copyrighted on VODs), and heard in your headphones.

You: the item's right-click > Open the List… or its settings > Open the List (Play/Pause, Skip, Remove, Play Now, drag to reorder), hotkeys (Pause or Play, Skip),
mods' `!skip` in chat (Mods Can Skip), the Stream Deck and the Control API: vr.list, vr.add, vr.skip, vr.pause,
vr.resume, vr.remove, vr.move, vr.playNow, vr.clear.

Light: nothing runs while the list is empty but a look every half second at a short list; YouTube checks go on a
helper thread; the player page asks this plugin a tiny local question twice a second while a video plays (no web).
The list is a small file beside your settings (video ids, titles, names).

A SprigCast store plugin: add it from Tools → Plugin store.
"""

from __future__ import annotations

import html
import json
import logging
import random
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from http.server import BaseHTTPRequestHandler
from typing import Any

import numpy as np

from sprigcast import community
from sprigcast.community import number
from sprigcast.control.native import ApiError, register_action
from sprigcast.core import cards, moments, painted
from sprigcast.core.source import Source, register
from sprigcast.events import EVENT_READERS, EVENTS, StreamEvent
from sprigcast.plugin_hooks import live_for_viewers, output_since, register_hotkeys, register_item_menu

log = logging.getLogger(__name__)

PLUGIN = {"id": "video_requests", "name": "Video Requests", "version": 75, "adds": "Source",
          "platforms": ("twitch", "youtube", "kick"),
          "works_with": "Twitch, YouTube and Kick chat, Twitch and Kick channel rewards",
          "needs": ("The internet, to play YouTube videos",),
          "about": "Viewers ask for songs and videos from YouTube, and they play on stream one after another. You play, "
                   "pause, skip and reorder the list.",
          "new": "Song requests: !sr with a song's name or a link on Twitch, YouTube and Kick, !wrongsong to take one "
                 "back, a backup playlist while nobody asks, and requests can cost Chat Bot points."}

KIND = "video_requests"
EVENT_READERS.add(KIND)
PLAYER_NAME = "Video Requests player"
H = cards.H
W = 900
EYEBROW = "Now Playing"
VIDEO_ID = re.compile(r"^[A-Za-z0-9_-]{11}$")
LINK = re.compile(r"(?:https?://)?(?:www\.|m\.|music\.)?(?:youtube\.com/(?:watch\?(?:[^ ]*?&)?v=|shorts/|embed/|live/|v/)"
                  r"|youtube-nocookie\.com/embed/|youtu\.be/)([A-Za-z0-9_-]{11})", re.IGNORECASE)
TIMEOUT = 10
MOST_PLAYED = 200  # video ids remembered for No Repeats (this stream)
KEEP_ERRORS = 3  # a video the player can't play is skipped after this many tries in a row
MOST_BACKUP = 300  # videos kept from the Backup Playlist (YouTube's page of a playlist holds its first 100)
BACKUP_AGAIN_S = 600.0  # a Backup Playlist that couldn't be read is tried again after this long
SONG_WORD, TAKE_BACK = "sr", "wrongsong"  # always heard, beside your own Chat Command
ASK_PLACES = {"twitch": "chat_twitch", "youtube": "chat_requests", "kick": "chat_kick"}  # place -> its switch
PAGE_STALE_S = 6.0  # the player page hasn't asked for this long: it isn't running (hidden, resting, closed)

# Why a request is refused: what chat is told ({name} is the viewer).
REFUSED = {
    "no link": "{name}, that isn't a YouTube video link. Your points are back.",
    "no match": "{name}, I couldn't find a song or video by that name. Your points are back.",
    "not found": "{name}, I couldn't find that video. Your points are back.",
    "not embeddable": "{name}, that video can't play outside YouTube. Your points are back.",
    "player broke": "{name}, YouTube's player couldn't play that video here. Your points are back.",
    "stopped": "{name}, YouTube's player stopped your video partway through, so it was skipped.",
    "live": "{name}, live streams can't be requested. Your points are back.",
    "too long": "{name}, that video is longer than {minutes} minutes. Your points are back.",
    "in list": "{name}, that video is already in the list. Your points are back.",
    "played": "{name}, that video already played this stream. Your points are back.",
    "per viewer": "{name}, you already have {count} waiting. Your points are back.",
    "full": "{name}, the list is full right now. Your points are back.",
    "closed": "{name}, requests are closed right now. Your points are back.",
}
ADDED = "{name} added {title} (#{place} in the list)."
TAKEN_BACK = "{name}, {title} is off the list. Your points are back."
NOTHING_TO_TAKE = "{name}, you have nothing waiting in the list."
HOW_TO = "{name}, type !{word} and a YouTube link."
HOW_TO_NAMES = "{name}, type !{word} and a song's name or a YouTube link."
BACKUP_WORDS = "From the Playlist"
NOW_WORDS = "Requested by {name}"


# The list ------------------------------------------------------------------------------------------------------

class Entry(dict):
    """One request: {"id", "video", "title", "channel", "seconds", "by", "user_id", "platform", "ref", "reward_id",
    "key", "cost", "added"}: "cost" is the Chat Bot points `key` paid. One from the Backup Playlist has "backup" and
    nobody asked for it. A dict, so it's kept and sent as it is."""


class Queue:
    """The list and the video playing. Changed on the UI thread only; the player page's thread reads `snapshot()`
    under the lock."""

    def __init__(self, path=None):
        self.path = path
        self.lock = threading.RLock()
        self.items: list[dict] = []
        self.now: dict | None = None  # the entry playing, with "started" (time.time())
        self.paused = False
        self.held = False  # the player isn't on air: the video waits (its sound would play unseen)
        self.played: list[str] = []  # video ids played this stream (No Repeats)
        self.seq = 0  # moves on each time the page must load something else (or the same again)
        self.version = 0  # moves on each change, for the window
        self.position = 0.0  # where the player is, seconds (from the page)
        self.duration = 0.0
        self.heard_at = -1e9  # when the page last asked (time.monotonic())
        self.errors = 0

    # kept between runs
    def load(self) -> None:
        data = community.load_json(self.path)
        with self.lock:
            self.items = [Entry(e) for e in data.get("items") or [] if isinstance(e, dict) and VIDEO_ID.match(
                str(e.get("video", "")))]
            now = data.get("now")
            self.now = Entry(now) if isinstance(now, dict) and VIDEO_ID.match(str(now.get("video", ""))) else None
            self.paused = bool(data.get("paused", False))
            self.played = [str(v) for v in data.get("played") or []][-MOST_PLAYED:]

    def save(self) -> None:
        with self.lock:
            data = {"items": list(self.items), "now": self.now, "paused": self.paused, "played": self.played}
            self.version += 1
        community.save_json(self.path, data)

    def snapshot(self) -> dict:
        with self.lock:
            return {"id": self.now["video"] if self.now else "", "seq": self.seq,
                    "paused": self.paused or self.held, "start": float(self.now.get("resume", 0)) if self.now else 0.0}

    def find(self, entry_id: str) -> int:
        return next((i for i, e in enumerate(self.items) if e["id"] == entry_id), -1)

    def asked_by(self, platform: str, user_id: str, name: str) -> list[dict]:
        who = (user_id or name.lower(), platform)
        return [e for e in self.items if (e.get("user_id") or str(e.get("by", "")).lower(), e.get("platform")) == who]

    def waiting_for(self, platform: str, user_id: str, name: str) -> int:
        return len(self.asked_by(platform, user_id, name))


QUEUE = Queue(community.data_file("video-requests.json"))
QUEUE.load()
_SETTINGS: dict[str, Any] = {}
_check_thread = threading.Thread  # a link's check runs on its own thread (tests run it at once)
_later: list = []  # jobs for the UI thread (a checked link, a page report)
_later_lock = threading.Lock()


def _defaults() -> dict[str, Any]:
    return dict(VideoRequestsSource.defaults)


def _setting(settings: dict[str, Any] | None = None) -> dict[str, Any]:
    return {**_defaults(), **(settings if settings is not None else _SETTINGS)}


def video_id(text: str) -> str:
    """The YouTube video id in a link (or a bare id); "" when there's none."""
    text = str(text or "").strip()
    if VIDEO_ID.match(text):
        return text
    found = LINK.search(text)
    return found.group(1) if found else ""


def clock(seconds: float) -> str:
    seconds = max(0, int(seconds))
    return f"{seconds // 3600}:{seconds // 60 % 60:02d}:{seconds % 60:02d}" if seconds >= 3600 else \
        f"{seconds // 60}:{seconds % 60:02d}"


# Checking a link (helper thread) --------------------------------------------------------------------------------

def _get(url: str, most: int = 1_500_000) -> tuple[int, str]:
    request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 SprigCast", "Accept-Language": "en"})
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT) as answer:  # noqa: S310 (YouTube only, below)
            return answer.status, answer.read(most).decode("utf-8", "replace")
    except urllib.error.HTTPError as exc:
        return exc.code, ""


def look_up(video: str) -> dict:
    """What YouTube says about a video: {"ok", "why", "title", "channel", "seconds", "live"}. Its title and whether it
    may be embedded come from YouTube's oEmbed answer (401: it may not; 400/404: no such video); its length from
    its page, when YouTube answers with one (else 0: the player checks it when it starts)."""
    status, body = _get("https://www.youtube.com/oembed?format=json&url="
                        + urllib.parse.quote(f"https://www.youtube.com/watch?v={video}", safe=""))
    if status == 401 or status == 403:
        return {"ok": False, "why": "not embeddable"}
    if status != 200:
        return {"ok": False, "why": "not found"}
    try:
        about = json.loads(body)
    except ValueError:
        about = {}
    out = {"ok": True, "why": "", "title": str(about.get("title") or "A video")[:120],
           "channel": str(about.get("author_name") or "")[:60], "seconds": 0, "live": False}
    try:
        status, page = _get(f"https://www.youtube.com/watch?v={video}&hl=en")
    except Exception:  # noqa: BLE001  (no length: the player checks it)
        return out
    if status == 200:
        length = re.search(r'"lengthSeconds":"(\d+)"', page)
        out["seconds"] = int(length.group(1)) if length else 0
        out["live"] = '"isLiveNow":true' in page or '"isLive":true' in page  # live now (a past stream is fine)
        if re.search(r'"playableInEmbed":false', page):
            out.update(ok=False, why="not embeddable")
    return out


def _said(text: str) -> str:
    """A string as YouTube's page writes it, read."""
    try:
        return str(json.loads(f'"{text}"'))
    except ValueError:
        return ""


def _seconds(length: str) -> int:
    """"1:02:03" -> 3723."""
    total = 0
    for part in length.split(":"):
        total = total * 60 + int(part)
    return total


def matches(page: str) -> list[tuple[str, int]]:
    """The videos on a YouTube search page, best first: [(video id, its seconds)]. A live stream has no length, so it's
    left out."""
    found = []
    for part in page.split('"videoRenderer":{')[1:]:
        video = re.match(r'"videoId":"([A-Za-z0-9_-]{11})"', part)
        length = re.search(r'"lengthText":\{.{0,300}?"simpleText":"([\d:]+)"', part)
        if video and length:
            found.append((video.group(1), _seconds(length.group(1))))
    return found


def find_video(words: str, longest: float) -> tuple[str, int]:
    """YouTube's first match for a song's name that's no longer than `longest` seconds, else its first match, with its
    seconds; ("", 0) when there's none."""
    status, page = _get("https://www.youtube.com/results?hl=en&search_query=" + urllib.parse.quote_plus(words), 3_000_000)
    found = matches(page)[:8] if status == 200 else []
    return next((match for match in found if match[1] <= longest), found[0] if found else ("", 0))


def playlist_videos(page: str) -> list[dict]:
    """The videos on a YouTube playlist's page, in its order: [{"video", "title"}]."""
    found: dict[str, str] = {}
    for part in page.split('"lockupViewModel":{')[1:]:
        video = re.search(r'"contentId":"([A-Za-z0-9_-]{11})","contentType":"LOCKUP_CONTENT_TYPE_VIDEO"', part)
        title = re.search(r'"lockupMetadataViewModel":\{"title":\{"content":"((?:[^"\\]|\\.)*)"', part)
        if video:
            found.setdefault(video.group(1), _said(title.group(1)) if title else "")
    if not found:  # (a page laid out another way still links each video with its place in the playlist)
        for video in re.findall(r'"watchEndpoint":\{"videoId":"([A-Za-z0-9_-]{11})","playlistId"', page):
            found.setdefault(video, "")
    return [{"video": video, "title": title[:120]} for video, title in found.items()]


PLAYLIST = re.compile(r"youtube\.com/\S*[?&]list=([A-Za-z0-9_-]{10,})")


def read_backup(text: str) -> list[dict]:
    """The Backup Playlist's lines as videos (helper thread): a video's link is that video, a playlist's link all of its
    page's. YouTube's own endless mixes (RD…) have no page, so their link is the video in it."""
    out: list[dict] = []
    for line in text.replace(",", "\n").splitlines():
        playlist, video = PLAYLIST.search(line), video_id(line)
        if playlist and not playlist.group(1).startswith("RD"):
            status, page = _get(f"https://www.youtube.com/playlist?list={playlist.group(1)}&hl=en", 6_000_000)
            videos = playlist_videos(page) if status == 200 else []
            log.info("video requests: a backup playlist read (%d videos)", len(videos))
            out += videos
        elif video:
            out.append({"video": video, "title": ""})
    seen: set[str] = set()
    return [v for v in out if not (v["video"] in seen or seen.add(v["video"]))][:MOST_BACKUP]


def rules_refuse(video: str, settings: dict[str, Any], platform: str = "", user_id: str = "", name: str = "",
                 about: dict | None = None, mine: bool = False, named: bool = False) -> str:
    """Why this request can't go in the list ("" it can). about: what look_up said (None: not looked up yet). mine:
    you added it yourself (the window, the API): only the list's own rules apply. named: asked by a song's name, not
    looked for yet."""
    if not named and not VIDEO_ID.match(video or ""):
        return "no link"
    if about is not None:
        if not about.get("ok"):
            return str(about.get("why") or "not found")
        if about.get("live"):
            return "live"
        most = number(settings, "max_minutes", 10, 1, 600) * 60
        if not mine and about.get("seconds") and about["seconds"] > most:
            return "too long"
    with QUEUE.lock:
        if any(e["video"] == video for e in QUEUE.items) or (QUEUE.now and QUEUE.now["video"] == video):
            return "in list"
        if mine:
            return ""
        if settings.get("no_repeats", True) and video in QUEUE.played:
            return "played"
        if len(QUEUE.items) >= int(number(settings, "list_max", 30, 1, 500)):
            return "full"
        if QUEUE.waiting_for(platform, user_id, name) >= int(number(settings, "per_viewer", 2, 1, 50)):
            return "per viewer"
    return ""


def _open(settings: dict[str, Any]) -> bool:
    return not settings.get("only_live", True) or live_for_viewers() is not None


# Asking: rewards and chat ---------------------------------------------------------------------------------------

REWARD = community.OwnReward("Request a Video", 500, "Paste a YouTube link", key="video_requests", ask_text=True)
KICK_REWARD = community.KickReward("Request a Video", 500, "Paste a YouTube link", key="video_requests:kick",
                                   ask_text=True)


def _reward_for(platform: str):
    return KICK_REWARD if platform == "kick" else REWARD


def _reply(platform: str, text: str, settings: dict[str, Any]) -> None:
    if not text or not settings.get("say_replies", True):
        return
    try:
        if platform == "twitch":
            community.say(text)
        else:
            from sprigcast import chat_bot

            chat_bot.say(text, (platform,))
    except Exception:  # noqa: BLE001
        log.debug("video requests: chat reply not sent", exc_info=True)


POINTS_BACK = " Your points are back."


def _paid_words(text: str, paid: bool) -> str:
    return text if paid else text.replace(POINTS_BACK, "")


def _refuse(why: str, request: dict, settings: dict[str, Any], points: bool | None = None) -> None:
    """points: the request was paid with channel points (they go back). None: it was if it has a redemption ref.
    A request by !vr in chat or the Control API cost nothing, so its reply says nothing about points (Lichen b16)."""
    if request.get("ref"):
        _reward_for(request["platform"]).settle(request["ref"], False)
    paid = bool(request.get("ref")) if points is None else points
    text = _paid_words(REFUSED.get(why, REFUSED["not found"]), paid)
    count = int(number(settings, "per_viewer", 2, 1, 50))
    _reply(request["platform"], community.words(text, name=request["by"],
                                                minutes=int(number(settings, "max_minutes", 10, 1, 600)),
                                                count=count), settings)
    log.info("video requests: a request refused (%s)", why)


def song_name(text: str) -> str:
    """The words to look for when what was typed holds no YouTube link; "" for another site's link or nothing much."""
    words = " ".join(str(text or "").split())[:100]
    return "" if len(words) < 2 or re.search(r"://|\bwww\.|\.com/", words, re.IGNORECASE) else words


def request(text: str, by: str, platform: str = "", user_id: str = "", ref: str = "", reward_id: str = "",
            mine: bool = False, settings: dict[str, Any] | None = None, key: str = "", cost: int = 0) -> str:
    """Someone asked for a video, by its link or its name (UI thread). Checked here by the list's rules, then by YouTube
    on a helper thread; added (or refused) back on the UI thread. "" while it's being checked, else why it was refused
    at once. key, cost: the Chat Bot points it takes from them once it's in the list."""
    settings = _setting(settings)
    asked = {"by": str(by or "Someone")[:40], "platform": platform, "user_id": user_id, "ref": ref,
             "reward_id": reward_id, "key": key, "cost": max(0, int(cost)) if key else 0}
    video = video_id(text)
    name = song_name(text) if settings.get("find_names", True) else ""
    why = "" if mine or _open(settings) else "closed"
    why = why or rules_refuse(video, settings, platform, user_id, asked["by"], mine=mine,
                              named=bool(name and not video))
    if why:
        _refuse(why, asked, settings)
        return why
    longest = float("inf") if mine else number(settings, "max_minutes", 10, 1, 600) * 60

    def check() -> None:
        found = video
        try:
            about = look_up(video) if video else None
            if about is None or (name and VIDEO_ID.match(name) and about.get("why") == "not found"):
                found, seconds = find_video(name, longest)  # (an 11-letter song name reads like a video's id)
                about = look_up(found) if found else {"ok": False, "why": "no match"}
                if about.get("ok") and not about.get("seconds"):
                    about = {**about, "seconds": seconds}  # (the video's own page didn't say)
        except Exception as exc:  # noqa: BLE001  (YouTube didn't answer: a link goes in, the player checks it)
            log.info("video requests: YouTube didn't answer (%s)", type(exc).__name__)
            about = {"ok": True, "title": "A video", "channel": "", "seconds": 0, "live": False} if found else \
                {"ok": False, "why": "no match"}
        with _later_lock:
            _later.append(lambda: _checked(found, about, asked, mine))

    _check_thread(target=check, name="sprigcast-video-check", daemon=True).start()
    return ""


def _checked(video: str, about: dict, asked: dict, mine: bool) -> str:
    """Back on the UI thread with YouTube's answer: in the list, or refused."""
    settings = _setting()
    _CHECKING.discard(asked.get("key", ""))
    why = rules_refuse(video, settings, asked["platform"], asked["user_id"], asked["by"], about, mine,
                       named=not about.get("ok"))
    if why:
        _refuse(why, asked, settings)
        return why
    if asked.get("cost"):
        from sprigcast import viewer_requests

        if told := viewer_requests.charge(asked["key"], asked["cost"], asked["platform"]):
            _reply(asked["platform"], f"@{asked['by']} {told}", settings)
            return "points"
    entry = Entry(id=uuid.uuid4().hex[:10], video=video, title=about.get("title") or "A video",
                  channel=about.get("channel", ""), seconds=int(about.get("seconds") or 0), added=time.time(), **asked)
    with QUEUE.lock:
        QUEUE.items.append(entry)
        place = len(QUEUE.items)
    QUEUE.save()
    log.info("video requests: a video added (%d waiting)", place)
    if not mine:
        _reply(asked["platform"], community.words(ADDED, name=asked["by"], title=entry["title"], place=place),
               settings)
    return ""


def heard(event: StreamEvent) -> str | None:
    """A redemption of your picked reward (UI thread). What happened, or None when it isn't ours."""
    if event.kind != "redeem" or not _SETTINGS:
        return None
    reward = _reward_for(event.platform)
    if not reward.id or event.reward_id != reward.id:
        return None
    if why := community.gated(event, KIND, reward):
        return why
    return request(event.text, event.user, event.platform, event.user_id, event.ref, event.reward_id) or "checking"


def _heard(event: StreamEvent) -> None:
    heard(event)


EVENTS.listen(_heard)

_CHECKING: set[str] = set()  # whose chat request YouTube is being asked about now: one at a time each


def from_viewer(key: str, by: str, text: str, platform: str, user_id: str = "") -> str:
    """A viewer asks without a reward (chat, the Twitch extension, the phone app): "" while it's being checked, else why
    not (a REFUSED word, or "busy": their last one is still being checked)."""
    settings = _setting()
    if key in _CHECKING:
        return "busy"
    _CHECKING.add(key)
    why = request(text, by, platform, user_id, key=key, cost=int(number(settings, "points_cost", 0, 0, 1_000_000)))
    if why:
        _CHECKING.discard(key)
    return why


def take_back(platform: str, user_id: str, name: str) -> dict | None:
    """`!wrongsong`: a viewer's newest waiting request comes off the list, and what they paid goes back."""
    with QUEUE.lock:
        mine = QUEUE.asked_by(platform, user_id, name)
        if not mine:
            return None
        entry = mine[-1]
        QUEUE.items.remove(entry)
    _settle(entry, False)
    QUEUE.save()
    return entry


def viewer_view(most: int = 5) -> dict:
    """What viewers may see (the Twitch extension, the phone app): the one playing, who's next and what asking costs."""
    settings = _setting()
    now = current()
    return {"open": _open(settings), "cost": int(number(settings, "points_cost", 0, 0, 1_000_000)),
            "names": bool(settings.get("find_names", True)), "waiting": len(QUEUE.items),
            "now": {k: now[k] for k in ("title", "by", "length", "backup")} if now else None,
            "next": [{k: e[k] for k in ("title", "by", "length")} for e in queue()[:most]]}


def _how_to(message, settings: dict[str, Any]) -> None:
    """`!sr` on its own: how to ask."""
    text = HOW_TO_NAMES if settings.get("find_names", True) else HOW_TO
    _reply(message.platform, community.words(text, name=message.user, word=SONG_WORD), settings)


_SEEN: list = [-1, None]  # chat FEED version and the time of the newest line read (None: not read yet)


def read_chat(settings: dict[str, Any]) -> None:
    """`!sr <link or name>` (and your own word) where Chat Requests is on, `!wrongsong`, and mods' `!skip`."""
    from sprigcast.chat_bot import viewer_key
    from sprigcast.chat.feed import FEED

    if FEED.version == _SEEN[0]:
        return
    _SEEN[0], lines = FEED.snapshot()
    if _SEEN[1] is None:  # what chat said before it was added isn't asked now
        _SEEN[1] = max((line.at for line in lines), default=0.0)
        return
    newest = _SEEN[1]
    asks = {"!" + str(settings.get("chat_command") or "vr").strip().lstrip("!").lower(), "!" + SONG_WORD}
    for line in lines:
        if line.at <= _SEEN[1]:
            continue
        newest = max(newest, line.at)
        message = line.message
        if message.notice or getattr(message, "ignored", "") not in ("", "own"):
            continue
        words = message.text.strip().split(None, 1)
        first = words[0].lower() if words else ""
        on = bool(settings.get(ASK_PLACES.get(message.platform, ""), False))
        if first in asks and on:
            if len(words) > 1:
                from_viewer(viewer_key(message), message.user, words[1], message.platform, message.user_id)
            else:
                _how_to(message, settings)
        elif first == "!" + TAKE_BACK and (gone := take_back(message.platform, message.user_id, message.user)):
            _reply(message.platform, community.words(_paid_words(TAKEN_BACK, _paid(gone)), name=message.user,
                                                     title=gone.get("title") or "A video"), settings)
        elif first == "!" + TAKE_BACK and on:
            _reply(message.platform, community.words(NOTHING_TO_TAKE, name=message.user), settings)
        elif first == "!skip" and settings.get("mods_skip", True) and QUEUE.now is not None \
                and set(message.badges) & {"moderator", "broadcaster", "owner"}:
            skip()
    _SEEN[1] = newest


# Playing ----------------------------------------------------------------------------------------------------------

def _paid(entry: dict) -> bool:
    return bool(entry.get("ref") or entry.get("cost"))


def _settle(entry: dict | None, keep: bool) -> None:
    """What a request was paid with is kept, or goes back: its redemption, or its Chat Bot points. Once."""
    if not entry or entry.get("settled") or not _paid(entry):
        return
    entry["settled"] = True
    if entry.get("ref"):
        _reward_for(entry.get("platform", "")).settle(entry["ref"], keep)
    elif not keep:
        from sprigcast import viewer_requests

        viewer_requests.give_back(entry["key"], int(entry["cost"]), str(entry.get("by") or ""))


def _settle_now(keep: bool) -> None:
    _settle(QUEUE.now, keep)


# The Backup Playlist: "text" is what was last read (None: nothing yet), "videos" what it held, "order" those still to
# play this time round, "bad" the ones YouTube's player refused, "tried" when it was last read (time.monotonic()).
_BACKUP: dict[str, Any] = {"text": None, "videos": [], "order": [], "bad": set(), "tried": -1e9, "last": ""}
_PLAYER: list = [False]  # the player's leaf is in the garden and on air


def _backup_read(text: str) -> None:
    _BACKUP.update(text=text, videos=[], order=[], bad=set(), tried=time.monotonic())

    def read() -> None:
        try:
            videos = read_backup(text)
        except Exception as exc:  # noqa: BLE001  (offline: tried again in a while)
            log.info("video requests: the backup playlist wasn't read (%s)", type(exc).__name__)
            videos = []

        def done() -> None:
            if _BACKUP["text"] == text:
                _BACKUP.update(videos=videos, order=[])

        with _later_lock:
            _later.append(done)

    _check_thread(target=read, name="sprigcast-video-playlist", daemon=True).start()


def _backup_wanted(settings: dict[str, Any]) -> bool:
    return bool(settings.get("backup_on") and str(settings.get("backup_list") or "").strip() and _open(settings))


def _backup_next() -> dict | None:
    """The Backup Playlist's next video, while it's on, you're live (Only While Live) and the player is on air."""
    settings = _setting()
    if not _PLAYER[0] or not _backup_wanted(settings):
        return None
    text = str(settings["backup_list"]).strip()
    if text != _BACKUP["text"] or (not _BACKUP["videos"] and time.monotonic() - _BACKUP["tried"] > BACKUP_AGAIN_S):
        _backup_read(text)
        return None
    _BACKUP["order"] = [v for v in _BACKUP["order"] if v["video"] not in _BACKUP["bad"]]
    if not _BACKUP["order"]:
        order = [v for v in _BACKUP["videos"] if v["video"] not in _BACKUP["bad"]]
        if settings.get("backup_shuffle", True):
            random.shuffle(order)
            if len(order) > 1 and order[0]["video"] == _BACKUP["last"]:  # never the same one twice running
                order.append(order.pop(0))
        _BACKUP["order"] = order
    if not _BACKUP["order"]:
        return None
    video = _BACKUP["order"].pop(0)
    _BACKUP["last"] = video["video"]
    return Entry(id=uuid.uuid4().hex[:10], video=video["video"], title=video["title"], channel="", seconds=0, by="",
                 user_id="", platform="", ref="", reward_id="", backup=True, added=time.time())


def _backup_title(entry: dict) -> None:
    """A backup video given by its own link has no title yet: YouTube is asked as it starts."""
    def ask() -> None:
        try:
            about = look_up(entry["video"])
        except Exception:  # noqa: BLE001  (no title: the card stays away)
            return

        def told() -> None:
            now = QUEUE.now
            if now is None or now["id"] != entry["id"]:
                return
            if not about.get("ok"):
                _BACKUP["bad"].add(entry["video"])
                next_video()
                return
            now["title"], now["seconds"] = about.get("title") or "", int(about.get("seconds") or 0)
            NOW_SHOWN["since"] = time.monotonic()
            QUEUE.save()

        with _later_lock:
            _later.append(told)

    _check_thread(target=ask, name="sprigcast-video-title", daemon=True).start()


def _start(entry: dict | None) -> None:
    with QUEUE.lock:
        QUEUE.now = None if entry is None else Entry({**entry, "started": time.time()})
        QUEUE.seq += 1
        QUEUE.position = QUEUE.duration = 0.0
        if entry is not None and not entry.get("backup"):
            QUEUE.played = [*[v for v in QUEUE.played if v != entry["video"]], entry["video"]][-MOST_PLAYED:]
    if entry is not None:
        NOW_SHOWN["since"] = time.monotonic()
        log.info("video requests: a video started (%d waiting)", len(QUEUE.items))
    QUEUE.save()
    if entry is not None and entry.get("backup") and not entry.get("title"):
        _backup_title(entry)


def next_video() -> None:
    """The one playing is done: the next in the list starts (unless paused), else your Backup Playlist's next, else
    the player goes quiet."""
    _start(_take_next())


def _take_next() -> dict | None:
    with QUEUE.lock:
        if QUEUE.paused:
            return None
        if QUEUE.items:
            return QUEUE.items.pop(0)
    return _backup_next()


def skip() -> dict | None:
    """Skip the one playing (its redemption is kept: it played). The next one starts."""
    if QUEUE.now is None:
        if QUEUE.items and not QUEUE.paused:
            next_video()
        return QUEUE.now
    _settle_now(True)
    QUEUE.errors = 0
    next_video()
    return QUEUE.now


def pause(paused: bool | None = None) -> bool:
    """Pause or play (None: the other one). Paused, the video holds where it is and none starts."""
    with QUEUE.lock:
        QUEUE.paused = (not QUEUE.paused) if paused is None else bool(paused)
        if QUEUE.now is not None:
            QUEUE.now["resume"] = QUEUE.position
    if not QUEUE.paused and QUEUE.now is None and QUEUE.items:
        next_video()
    QUEUE.save()
    return QUEUE.paused


def remove(entry_id: str, refund: bool | None = None) -> bool:
    """Take one off the list (or stop the one playing). Its points go back (Refund Removed)."""
    settings = _setting()
    refund = settings.get("refund_removed", True) if refund is None else refund
    if QUEUE.now is not None and QUEUE.now["id"] == entry_id:
        _settle_now(not refund)
        next_video()
        return True
    with QUEUE.lock:
        at = QUEUE.find(entry_id)
        if at < 0:
            return False
        entry = QUEUE.items.pop(at)
    _settle(entry, not refund)
    QUEUE.save()
    return True


def move(entry_id: str, to: int) -> bool:
    """Put one at this place in the list (0 = next)."""
    with QUEUE.lock:
        at = QUEUE.find(entry_id)
        if at < 0:
            return False
        entry = QUEUE.items.pop(at)
        QUEUE.items.insert(max(0, min(len(QUEUE.items), int(to))), entry)
    QUEUE.save()
    return True


def play_now(entry_id: str) -> bool:
    """This one starts now; the one playing ends (kept: it played)."""
    with QUEUE.lock:
        at = QUEUE.find(entry_id)
        if at < 0:
            return False
        entry = QUEUE.items.pop(at)
        QUEUE.paused = False
    if QUEUE.now is not None:
        _settle_now(True)
    _start(entry)
    return True


def clear() -> int:
    """Empty the list (the one playing goes on). Each one's points go back."""
    with QUEUE.lock:
        gone, QUEUE.items = list(QUEUE.items), []
    for entry in gone:
        _settle(entry, False)
    QUEUE.save()
    return len(gone)


def queue() -> list[dict]:
    """The list, next first: each {"id", "video", "title", "channel", "seconds", "length", "by", "platform"}."""
    with QUEUE.lock:
        return [{k: e.get(k) for k in ("id", "video", "title", "channel", "seconds", "by", "platform")}
                | {"length": clock(e.get("seconds") or 0) if e.get("seconds") else ""} for e in QUEUE.items]


def current() -> dict | None:
    """The one playing: the queue() fields plus "position" and "duration" (seconds), "paused" and "backup" (it's from
    your Backup Playlist); None when none."""
    with QUEUE.lock:
        now = QUEUE.now
        if now is None:
            return None
        seconds = QUEUE.duration or float(now.get("seconds") or 0)
        return {**{k: now.get(k) for k in ("id", "video", "title", "channel", "by", "platform")},
                "seconds": int(seconds), "length": clock(seconds) if seconds else "", "position": QUEUE.position,
                "duration": seconds, "paused": QUEUE.paused, "backup": bool(now.get("backup"))}


def version() -> int:
    """Moves on each change (the window looks at it to know when to fill its list again)."""
    return QUEUE.version


# The player page's reports (its own thread) -> the UI thread
def page_report(what: str, video: str, code: int = 0, position: float = 0.0, duration: float = 0.0) -> None:
    with QUEUE.lock:
        QUEUE.heard_at = time.monotonic()
        if not QUEUE.now or QUEUE.now["video"] != video:
            return
        if what == "time":
            QUEUE.position, QUEUE.duration = max(0.0, position), max(0.0, duration)
            return
    with _later_lock:
        _later.append(lambda: _reported(what, video, code, duration))


def _reported(what: str, video: str, code: int, duration: float) -> None:
    if not QUEUE.now or QUEUE.now["video"] != video:
        return
    settings = _setting()
    if what == "playing":
        QUEUE.errors = 0
        most = number(settings, "max_minutes", 10, 1, 600) * 60
        # its length wasn't known when a viewer asked (yours and the Backup Playlist's may be any length)
        if duration and QUEUE.now.get("platform") and duration > most + 2 and not QUEUE.now.get("played"):
            asked = dict(QUEUE.now)
            _settle_now(False)
            _refuse("too long", {**asked, "ref": ""}, settings, points=_paid(asked))
            next_video()
            return
        if duration:
            QUEUE.duration = duration
        QUEUE.now["played"] = True  # any request, paid or not: an error from here on stopped it partway
        _settle_now(True)
        return
    if what == "ended":
        _settle_now(True)
        next_video()
        return
    if what == "error":
        QUEUE.errors += 1
        log.info("video requests: the player couldn't play a video (YouTube error %d)", code)
        if code in (100, 101, 150, 2, 5) or QUEUE.errors >= KEEP_ERRORS:
            asked = dict(QUEUE.now or {})
            if asked.get("backup"):  # your own playlist's: passed over from now on, nobody to tell
                _BACKUP["bad"].add(video)
                QUEUE.errors = 0
                next_video()
                return
            # 2/100: no such video; 101/150: its owner won't let it play outside YouTube; 5: YouTube's HTML5
            # player broke (Lichen, build 15: at 44-49 s, in Firefox too), so not the video's fault
            why = "not found" if code in (2, 100) else "not embeddable" if code in (101, 150) else "player broke"
            if why == "player broke" and (asked.get("played") or asked.get("settled")):
                why = "stopped"  # it had played (by points, !vr or the Control API): any points stay spent
            _settle_now(False)
            if asked:
                _refuse(why, {**asked, "ref": ""}, settings, points=_paid(asked) and why != "stopped")
            QUEUE.errors = 0
            next_video()


# The player page: a tiny local web page with YouTube's embed player ----------------------------------------------

PAGE = """<!doctype html><html><head><meta charset="utf-8"><title>Video Requests</title><style>
html, body {{ margin: 0; height: 100%; background: transparent; overflow: hidden; }}
#p {{ width: 100%; height: 100%; display: block; visibility: hidden; }}
</style></head><body><div id="p"></div><script>
var player = null, cur = "", seq = -1;
function q(v) {{ return encodeURIComponent(v); }}
function send(ev, extra) {{ fetch("/vr/report?ev=" + ev + "&id=" + q(cur) + (extra || ""), {{cache: "no-store"}})
  .catch(function () {{}}); }}
function onYouTubeIframeAPIReady() {{
  player = new YT.Player("p", {{ width: "100%", height: "100%",
    playerVars: {{ autoplay: 1, controls: 0, rel: 0, modestbranding: 1, playsinline: 1, iv_load_policy: 3,
                  disablekb: 1, fs: 0, origin: location.origin }},
    events: {{ onReady: function () {{ poll(); }},
      onStateChange: function (e) {{
        if (e.data === 0) send("ended");
        else if (e.data === 1) send("playing", "&d=" + Math.round(player.getDuration() || 0));
      }},
      onError: function (e) {{ send("error", "&code=" + e.data); }} }} }});
}}
function poll() {{
  var t = cur && player.getCurrentTime ? player.getCurrentTime() : 0, d = cur && player.getDuration ? player.getDuration() : 0;
  fetch("/vr/now?id=" + q(cur) + "&t=" + t.toFixed(1) + "&d=" + d.toFixed(1), {{cache: "no-store"}})
  .then(function (r) {{ return r.json(); }}).then(function (n) {{
    var box = document.getElementById("p");
    if (n.seq !== seq) {{
      seq = n.seq; cur = n.id;
      if (cur) {{ player.loadVideoById({{videoId: cur, startSeconds: n.start || 0}}); }}
      else {{ player.stopVideo(); }}
    }}
    box.style.visibility = cur ? "visible" : "hidden";
    if (cur) {{
      var state = player.getPlayerState();
      if (n.paused && state === 1) player.pauseVideo();
      else if (!n.paused && state === 2) player.playVideo();
      player.setVolume(n.volume);
    }}
  }}).catch(function () {{}}).then(function () {{ setTimeout(poll, cur ? 500 : 1500); }});
}}
</script><script src="https://www.youtube.com/iframe_api"></script></body></html>"""

_server_lock = threading.Lock()
_server: list = [None]


class _Page(BaseHTTPRequestHandler):
    def do_GET(self) -> None:  # noqa: N802 (http.server's name)
        where = urllib.parse.urlsplit(self.path)
        ask = urllib.parse.parse_qs(where.query)

        def one(key: str, default: str = "") -> str:
            return (ask.get(key) or [default])[0]

        def num(key: str) -> float:
            try:
                value = float(one(key, "0"))
            except ValueError:
                return 0.0
            return value if value == value else 0.0

        if where.path == "/vr":
            self._answer(PAGE.format().encode(), "text/html; charset=utf-8")
        elif where.path == "/vr/now":
            video = one("id")
            if video:
                page_report("time", video, position=num("t"), duration=num("d"))
            else:
                with QUEUE.lock:
                    QUEUE.heard_at = time.monotonic()
            answer = {**QUEUE.snapshot(), "volume": int(number(_setting(), "volume", 60, 0, 100))}
            self._answer(json.dumps(answer).encode(), "application/json")
        elif where.path == "/vr/report" and one("ev") in ("ended", "playing", "error"):
            page_report(one("ev"), one("id"), code=int(num("code")), duration=num("d"))
            self._answer(b"{}", "application/json")
        else:
            self.send_error(404)

    def _answer(self, body: bytes, kind: str) -> None:
        self.send_response(200)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args) -> None:  # quiet: no video ids in the log
        pass


def page_address() -> str:
    """The player page's address (starts serving it, on 127.0.0.1). YouTube's player wants a named site, so it's
    localhost, not the bare IP."""
    with _server_lock:
        if _server[0] is None:
            from sprigcast.core.local_http import LocalServer

            _server[0] = LocalServer(("127.0.0.1", 0), _Page)
            _server[0].name = "video requests page"
            _server[0].daemon_threads = True
            threading.Thread(target=_server[0].serve_forever, name="video-requests-page", daemon=True).start()
            log.info("video requests: player page on port %d", _server[0].server_address[1])
        return f"http://localhost:{_server[0].server_address[1]}/vr"


def _stop_page() -> None:
    with _server_lock:
        server, _server[0] = _server[0], None
    if server is not None:
        server.stop_soon()  # (off the window thread: shutdown waits up to half a second)


def place_video_requests(collection, scene, config) -> None:
    """A new Video Requests: a sprig of its own on top of what's being edited, in the Plugins folder, with the player
    (a web page leaf) and the Now Playing card under it."""
    from sprigcast.core.scene import PART_KIND, Scene, SceneItem, SourceConfig

    player = SourceConfig(id=collection.new_source_id("browser"), kind="browser", name=PLAYER_NAME,
                          settings={"url": page_address(), "width": 1280, "height": 720, "audio_to_mixer": True,
                                    "monitor": True, "vod": False, "keep_running": False})
    collection.sources.append(player)
    config.settings["player"] = player.id

    def items(canvas_id: str) -> list:
        canvas = collection.canvas(canvas_id)
        wide = canvas.width >= canvas.height
        w = canvas.width * (0.5 if wide else 0.9)
        h = w * 9 / 16
        x, y = (canvas.width - w) / 2, canvas.height * (0.12 if wide else 0.25)
        card_h = canvas.height * (0.1 if wide else 0.06)
        k = card_h / H
        return [SceneItem(source=player.id, x=x, y=y, bounds="fit", bounds_size=(w, h)),
                SceneItem(source=config.id, x=x, y=y + h + canvas.height * 0.02, scale=k)]

    blooms = collection.linked_with(scene.id) if scene.kind == "show" else [scene]
    part = Scene(id=collection.new_id("part"), name=config.name, canvas=scene.canvas, kind="part",
                 items=items(scene.canvas))
    try:
        part.folder = collection.plugins_folder().id
    except Exception:  # noqa: BLE001
        pass
    collection.scenes.append(part)
    for bloom in blooms[1:]:
        if bloom.canvas != scene.canvas:
            shape = collection.add_shape(part, bloom.canvas, collection.new_id("part"))
            shape.items = items(bloom.canvas)
    for bloom in blooms:
        placement = SourceConfig(id=collection.new_id("part-src"), kind=PART_KIND, name=config.name,
                                 settings={"scene": part.id})
        collection.sources.append(placement)
        bloom.items.append(SceneItem(source=placement.id))  # last is on top


# The Now Playing card -----------------------------------------------------------------------------------------------

NOW_SHOWN: dict[str, float] = {"since": -1e9}


def card_words(settings: dict[str, Any]) -> tuple[str, str]:
    now = current()
    if now is None:
        return "", ""
    if now["backup"]:
        return now["title"], BACKUP_WORDS if now["title"] else ""
    return now["title"] or "A video", community.words(str(settings.get("now_words") or NOW_WORDS), name=now["by"])


def paint_fitted(big: str, small: str, settings: dict[str, Any], detail: float = 1.0):
    look = cards.look_of(settings)
    shown = cards.Words(big, small, badge="clip", eyebrow=EYEBROW)
    return cards.paint(cards.house(shown, look, 30, 40), shown, detail=detail, look=look)


@register(KIND)
class VideoRequestsSource(Source):
    label = "Video Requests"
    defaults = {"only_live": True, "chat_twitch": False, "chat_requests": True, "chat_kick": False,
                "chat_command": "vr", "find_names": True, "max_minutes": 10, "per_viewer": 2, "list_max": 30,
                "no_repeats": True, "refund_removed": True, "mods_skip": True, "say_replies": True, "points_cost": 0,
                "backup_on": False, "backup_list": "", "backup_shuffle": True,
                "volume": 60, "show_for": 8, "now_words": NOW_WORDS,
                "text_color": "#f2f7f3", "card_color": "#151c19e0", "accent_color": "#4fd88f", "font": "",
                "text_scale": 100, "corners": "leaf", "custom_look": ""}
    ranges = {"max_minutes": (1, 600, 1, "min"), "per_viewer": (1, 50, 1, "videos"), "list_max": (1, 500, 1, "videos"),
              "volume": (0, 100, 5, "%"), "show_for": (0, 600, 1, "s"), "points_cost": (0, 1_000_000, 10, "points")}
    cards = (("Requests", ("only_live", "max_minutes", "per_viewer", "list_max", "no_repeats", "refund_removed")),
             ("Chat", (*ASK_PLACES.values(), "chat_command", "find_names", "points_cost", "mods_skip", "say_replies")),
             ("Backup Playlist", ("backup_on", "backup_list", "backup_shuffle")),
             ("Playing", ("volume", "show_for", "now_words")))
    labels = {"only_live": "Only While Live", "chat_twitch": "Twitch", "chat_requests": "YouTube", "chat_kick": "Kick",
              "chat_command": "Your Own Command", "find_names": "Find by Name", "max_minutes": "Longest Video",
              "per_viewer": "Most per Viewer", "list_max": "Longest List", "no_repeats": "No Repeats",
              "refund_removed": "Refund Removed", "mods_skip": "Mods Can Skip", "say_replies": "Say in Chat",
              "points_cost": "Points Each", "reward_id": "Twitch Reward", "kick_reward_id": "Kick Reward",
              "backup_on": "Play When Nobody Asks", "backup_list": "YouTube Links", "backup_shuffle": "Shuffle",
              "volume": "Volume", "show_for": "Show Card For", "now_words": "Card Words"}
    shows_when = {"backup_list": ("backup_on", (True,)), "backup_shuffle": ("backup_on", (True,))}
    # (user 2026-12-27) short steps of cards. Quick Start: where chat asks, and your list.
    step_tabs = {"Quick Start": "Start", "The List": "List", "Points Cost": "Points", "Backup Playlist": "Backup",
                 "Playing": "Playing"}
    steps = (("Quick Start", ("reward_id", "kick_reward_id", *ASK_PLACES.values(), "chat_command", "only_live",
                              "open_list")),
             ("The List", ("max_minutes", "per_viewer", "list_max", "no_repeats", "find_names", "mods_skip",
                           "say_replies")),
             ("Points Cost", ("points_cost", "refund_removed")),
             ("Backup Playlist", ("backup_on", "backup_shuffle", "backup_list")),
             ("Playing", ("volume", "show_for", "now_words")))
    step_bars = {"chat_twitch": "Chat Asks With !sr", "max_minutes": "Limits", "no_repeats": "Rules",
                 "points_cost": "Chat Bot Points"}
    place_cards = tuple(ASK_PLACES.values())
    row_places = {"chat_twitch": "twitch", "chat_requests": "youtube", "chat_kick": "kick"}
    switch_cards = {"no_repeats": "refresh", "find_names": "search", "mods_skip": "people", "say_replies": "chat"}
    number_only = ("max_minutes", "per_viewer", "list_max", "show_for", "points_cost")
    long_text = ("now_words", "backup_list")
    placeholders = {"backup_list": "https://www.youtube.com/playlist?list=…"}
    off_at_zero = {"show_for": ("Hide the Card After a While", 8), "points_cost": ("Chat Requests Cost Points", 100)}
    reward_picks = {"reward_id": ("twitch", lambda: REWARD), "kick_reward_id": ("kick", lambda: KICK_REWARD)}
    row_buttons = {"open_list": ("Song and Video List", "Open", lambda _values, dialog: _open_from_settings(dialog))}
    hints = {"refund_removed": "Points Back When You Remove One",
             "backup_list": "A Playlist or One Video per Line. A Playlist Gives Its First 100",
             "chat_command": "Works Beside !sr"}
    sleeps = True
    keeps_picture = True
    sharp = True
    channel_order = painted.Frame.channel_order
    place_new = staticmethod(lambda collection, scene, config: place_video_requests(collection, scene, config))

    @staticmethod
    def starts_with(_collection) -> dict[str, Any]:
        """A new one takes requests from every chat (one from before asks on YouTube only, as it did)."""
        return {"chat_twitch": True, "chat_kick": True}

    @classmethod
    def sample(cls, settings: dict[str, Any], detail: float = 1.0):
        """The Now Playing card with a stand-in video (the pop-up's Preview)."""
        s = {**cls.defaults, **settings}
        return paint_fitted("Lofi Beats to Stream To", community.words(str(s.get("now_words") or NOW_WORDS),
                                                                       name=community.SAMPLE_NAMES[1]), s, detail)

    def __init__(self, source_id: str, settings: dict[str, Any]):
        super().__init__(source_id, settings)
        self._frame = painted.Frame()
        self._card = painted.Aside(self._frame)
        self._hidden_key: tuple | None = None
        self._w = W
        self.status = "ok"

    @property
    def size(self) -> tuple[int, int]:
        return self._w, H

    def update(self, settings: dict[str, Any]) -> None:
        super().update(settings)
        self._hidden_key = None
        self._card.forget()

    def sleep(self) -> None:
        self._frame.release()

    def video_frame(self) -> np.ndarray | None:
        settings = {**self.defaults, **self.settings}
        show_for = number(settings, "show_for", 8, 0, 600)
        big, small = card_words(settings)
        gone = not big or (show_for and time.monotonic() - NOW_SHOWN["since"] >= show_for)
        self.status = "playing" if QUEUE.now else "waiting for requests"
        if gone:
            key = ("hidden", self._w)
            if key == self._hidden_key:
                return None
            self._hidden_key = key
            self._card.drop()
            self._frame.release()
            return painted.clear_frame(self._w, H)
        self._hidden_key = None
        key = (big, small, NOW_SHOWN["since"], cards.look_of(settings).key, self.detail)
        frame = self._card.picture(key, paint_fitted, big, small, dict(settings), self.detail)
        if frame is not None:
            self._w = self._card.width(frame)
        return frame


# Every half second on the UI thread ---------------------------------------------------------------------------------

def look_now(api) -> None:
    settings = community.settings_of(api, KIND, VideoRequestsSource.defaults)
    _SETTINGS.clear()
    with _later_lock:
        jobs = list(_later)
        _later.clear()
    if settings is None:
        _CHECKING.clear()  # (their answers were let go with the jobs above)
        if _server[0] is not None:
            _stop_page()
        return
    _SETTINGS.update(settings)
    REWARD.ensure(picked=settings.get("reward_id"))
    KICK_REWARD.ensure(picked=settings.get("kick_reward_id"))
    for job in jobs:
        try:
            job()
        except Exception:  # noqa: BLE001
            log.warning("video requests: a job failed", exc_info=True)
    read_chat(settings)
    _keep_player(api, settings)
    if QUEUE.now is not None and QUEUE.now.get("backup") and not _backup_wanted(settings):
        next_video()  # switched off, or you went off air
    if QUEUE.now is None and (entry := _take_next()) is not None:
        _start(entry)


def _keep_player(api, settings: dict[str, Any]) -> None:
    """The player leaf shows this run's page (its port changes each time SprigCast opens)."""
    player = next((s for s in api.col.sources if s.id == settings.get("player") and s.kind == "browser"), None) \
        or next((s for s in api.col.sources if s.kind == "browser" and s.name == PLAYER_NAME), None)
    if player is None:
        QUEUE.held = _PLAYER[0] = False
        return
    try:
        from sprigcast.plugin_hooks import on_air_sources

        QUEUE.held = player.id not in on_air_sources(api.col)
    except Exception:  # noqa: BLE001
        QUEUE.held = False
    _PLAYER[0] = not QUEUE.held
    address = page_address()
    if str(player.settings.get("url") or "") != address:
        try:
            api.source_set({"source": player.id, "settings": {"url": address}})
        except ApiError as exc:
            log.info("video requests: the player's page didn't change: %s", exc.message)


_TIMER = community.every(500, look_now)
_STREAM: list = [None]


def _stream_changed(api=None) -> None:
    """A new stream: No Repeats starts again."""
    since = output_since("stream")
    if since is not None and since != _STREAM[0]:
        with QUEUE.lock:
            QUEUE.played = []
        QUEUE.save()
    _STREAM[0] = since


_STREAM_TIMER = community.every(5000, _stream_changed)


# Apps, hotkeys and the leaf's menu -------------------------------------------------------------------------------

def _need(api) -> None:
    if api is not None and not any(s.kind == KIND for s in api.col.sources):
        raise ApiError("not_found", "Add Video Requests first (+ → Plugins → Video Requests).")


def _state() -> dict:
    return {"now": current(), "list": queue(), "paused": QUEUE.paused}


def _entry(data: dict) -> str:
    entry = str((data or {}).get("entry") or "")
    if not entry:
        raise ApiError("bad_request", "entry: the id of a request (from vr.list)")
    return entry


def _api_add(api, data):
    _need(api)
    link = str((data or {}).get("link") or "")
    if not video_id(link):
        raise ApiError("bad_request", "link: a YouTube video link")
    why = request(link, str((data or {}).get("user") or "You"), mine=True)
    if why:
        raise ApiError("not_allowed", f"Not added: {why}.")
    return {"checking": True, **_state()}


def _api_remove(api, data):
    _need(api)
    if not remove(_entry(data)):
        raise ApiError("not_found", "No request with that id.")
    return _state()


def _api_move(api, data):
    _need(api)
    try:
        index = int((data or {}).get("index") or 0)
    except (TypeError, ValueError):
        raise ApiError("bad_request", "index must be a whole number (0 is the top).") from None
    if not move(_entry(data), index):
        raise ApiError("not_found", "No request with that id.")
    return _state()


def _api_play_now(api, data):
    _need(api)
    if not play_now(_entry(data)):
        raise ApiError("not_found", "No request with that id.")
    return _state()


def _simple(fn):
    def run(api, _data):
        _need(api)
        fn()
        return _state()

    return run


register_action("vr.list", "Video Requests: the one playing and the list, next first.", {},
                lambda api, _data: (_need(api), _state())[1])
register_action("vr.add", "Add a YouTube video to the Video Requests list (checked first).",
                {"link": "string", "user": "?string"}, _api_add)
register_action("vr.skip", "Skip the video playing; the next one starts.", {}, _simple(skip))
register_action("vr.pause", "Pause Video Requests (the video holds; none starts).", {}, _simple(lambda: pause(True)))
register_action("vr.resume", "Play Video Requests again.", {}, _simple(lambda: pause(False)))
register_action("vr.remove", "Take a request off the list (its points go back).", {"entry": "string"}, _api_remove)
register_action("vr.move", "Move a request to a place in the list (0 = next).", {"entry": "string", "index": "integer"},
                _api_move)
register_action("vr.playNow", "Play this request now.", {"entry": "string"}, _api_play_now)
register_action("vr.clear", "Empty the list (the video playing goes on; points go back).", {}, _simple(clear))

HOTKEYS = {"vr:pause": ("Video Requests: pause or play", lambda: pause(None)),
           "vr:skip": ("Video Requests: skip", skip)}


def _hotkeys(collection):
    if not any(s.kind == KIND for s in collection.sources):
        return []
    return [(hid, label) for hid, (label, _fn) in HOTKEYS.items()]


def _run_hotkey(api, hid):
    entry = HOTKEYS.get(hid)
    if entry is None:
        return None
    entry[1]()
    return None


register_hotkeys(_hotkeys, _run_hotkey)


def _menu(api, source, add):
    if source is None or source.kind != KIND:
        return
    add("Open the List…", lambda: _open_window(api))  # (user 2026-12-15 "why is video request under tools")
    add("Pause or Play", lambda: pause(None))
    add("Skip", skip)


register_item_menu(_menu)


def _open_window(api) -> None:
    """Open the List…: the list, Play/Pause, Skip, Play Now, Remove and the rules (app/video_requests_window.py)."""
    from sprigcast.app.video_requests_window import open_video_requests

    # api.host is the window's control view (WindowHost), not the window: the card needs the window itself, as its
    # parent and for its settings, else Qt refuses it and Tools says "That plugin hit a problem" (user, 2026-12-14).
    open_video_requests(getattr(api.host, "w", None) or api.host)


def _open_from_settings(dialog=None) -> None:
    """The settings pop-up's Open the List: the window it sits over (the main window) holds the list."""
    from PySide6.QtWidgets import QApplication

    from sprigcast.app.video_requests_window import open_video_requests

    window = dialog.parentWidget() if dialog is not None else None
    while window is not None and not hasattr(window, "collection"):
        window = window.parentWidget()
    if window is None:
        window = next((w for w in QApplication.topLevelWidgets() if hasattr(w, "collection")), None)
    if window is not None:
        open_video_requests(window)


# (user 2026-12-15 "why is video request under tools") the list belongs with its item, not in Tools: it opens from
# the item's right-click menu (_menu) and from its settings (row_buttons), so Tools stays SprigCast's own tools.


# Right-click > Preview (user 2026-12-22): this plugin's own moments ---------------------------------------------


def _moment(settings, moment, _gone, detail, _size):
    title = "Lofi Beats to Stream To, Eight Hours of Rain in the Canopy" if moment == "long" else "Lofi Beats to Stream To"
    return paint_fitted(title, community.words(str(settings.get("now_words") or NOW_WORDS),
                                               name=community.SAMPLE_NAMES[1]), settings, detail)


moments.add(VideoRequestsSource, (("now", "Request Playing"), ("long", "Long Video Name")), _moment)
