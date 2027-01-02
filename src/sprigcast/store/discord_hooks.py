"""Discord: your chat, clips, screenshots and a going-live post in your Discord channels, through webhooks.

Add it from Tools → Plugin store. Its page in Tools → Plugins has three steps, each with its own channel:

    Going Live   a post when you go live: your words, a ping (none, @here, @everyone or one role) and your channel
                 links. Only the platforms you're signed in to show (Twitch, YouTube, Kick, TikTok); the rest stay
                 hidden. When the stream ends, the same post says so and how long it ran.
    Chat         your chat, a few lines at a time, while you're live (or always). Nobody in chat can ping your
                 server: every mention is sent as plain words.
    Clips        each clip you save and each screenshot, as a file in the channel.

A channel is linked with Connect (Discord's own page: pick the server and channel, SprigCast gets that channel's
webhook), or by pasting a webhook address (Discord: channel settings › Integrations › Webhooks › Copy Webhook URL).
A webhook address works like a password: it's kept encrypted on this computer only, never in the garden, a backup
or the log, and it's never shown on stream.

Discord lets a webhook post a few times a second and take files up to 10 MB on most servers (more on boosted ones):
chat goes out at most once every 2 seconds, and a clip too big for the channel is posted as its name and size.
Nothing is sent while you're live only to Twitch's Test Only (no viewers see it).

From an app, a hotkey or the Stream Deck:
    {"do": "discord.get"}                      {"on", "live", "chat", "clips", ..., "mod_log"}: what's linked and on
    {"do": "discord.post", "text": "Hello"}    a message in the Going Live channel

A SprigCast store plugin: add it from Tools → Plugin store.
"""

from __future__ import annotations

import calendar
import json
import logging
import queue
import re
import threading
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path
from typing import Any

from sprigcast import community
from sprigcast.core.lang import tr
from sprigcast.control.native import ApiError, register_action
from sprigcast.plugin_hooks import (
    live_for_viewers,
    register_event_watcher,
    register_on_clip,
    register_on_screenshot,
)

log = logging.getLogger(__name__)

PLUGIN = {"id": "discord_hooks", "name": "Discord", "version": 1, "adds": "Tool",
          "platforms": ("twitch", "youtube", "kick", "tiktok"), "sign_in": False,
          "works_with": "Discord, with Twitch, YouTube, Kick and TikTok",
          "about": "Your chat, clips, screenshots and a going-live post with your channel links, in your Discord."}

FILE = "discord.json"
HOOKS = ("live_hook", "chat_hook", "media_hook", "alerts_hook", "recap_hook", "mod_hook")
SECRETS = {key: f"discord/{key.replace('_hook', '')}_webhook" for key in HOOKS}  # QSettings, encrypted
WEBHOOK = re.compile(r"^https://(?:(?:ptb|canary)\.)?discord(?:app)?\.com/api/(?:v\d+/)?webhooks/(\d{5,25})/([\w-]{20,200})/?$")
PLACES = ("twitch", "youtube", "kick", "tiktok")
PLACE_NAMES = {"twitch": "Twitch", "youtube": "YouTube", "kick": "Kick", "tiktok": "TikTok"}
TEXT_MAX = 2000  # Discord's longest message
FILE_MAX = 10 * 1024 * 1024  # what most servers take (a boosted one takes more: a 413 then says so)
FILES_MAX = 10  # files a message
CHAT_EVERY_S = 2.0  # one chat post at most this often (Discord: about 5 posts in 2 s for a webhook)
LOOK_EVERY_MS = 1000
UPDATE_EVERY_S = 120
PICTURE_AFTER_S = 300  # Twitch's preview of a stream is grey for its first few minutes  # while live, how often the title and game are read again (Update the Post)
CLIPS_EVERY_S = 60  # Twitch's clips read this often while live
CLIPS_AFTER_S = 600  # and for this long after, for a clip made at the end
LATE_S = 600  # turned on (or SprigCast opened) this long after going live: no going-live post
TIMEOUT = 20
CLIENT_ID = "1584379315246731380"  # the "SprigCast" Discord app (the sign-in's own), public
AUTH = "https://discord.com/oauth2/authorize"
PORT = 51588  # the address registered with Discord (the sign-in's own)


def _user_agent() -> str:
    try:
        from sprigcast import __version__
    except Exception:  # noqa: BLE001
        __version__ = "0"
    return f"SprigCast/{__version__} (+https://slothbloom.com)"


# Settings ---------------------------------------------------------------------------------------------------------

class DiscordHooks:
    """Its Settings on the plugin's page in Tools → Plugins (a Tool plugin: nothing on screen)."""

    kind = "discord_hooks"
    label = "Discord"
    on_key = "on"
    unshown = ("on",)  # the On switch at the pop-up's top right and on its card
    defaults = {
        "on": True,
        "live_on": True, "live_words": "{name} is live! {title}", "live_ping": "", "live_role": "", "live_update": True,
        "twitch_link": True, "youtube_link": True, "kick_link": True, "tiktok_link": True, "live_ended": True,
        "chat_on": False, "chat_live_only": True, "chat_skip_commands": True, "chat_skip_bots": True,
        "clips_on": True, "shots_on": True, "twitch_clips": True, "clip_words": "🎬 {clipper} clipped {title}",
        "clips_skip_bots": True, "twitch_picture": True,
        "alerts_on": False, "alerts_follows": False, "alerts_subs": True, "alerts_raids": True, "alerts_cheers": True,
        "recap_on": False, "mod_on": False,
    }
    secrets = dict(SECRETS)
    labels = {"live_on": "Post When I Go Live", "live_hook": "Webhook", "live_words": "Message",
              "live_ping": "Ping", "live_role": "Role ID",
              "twitch_link": "Twitch Link", "youtube_link": "YouTube Link", "kick_link": "Kick Link",
              "tiktok_link": "TikTok Link", "twitch_picture": "Stream Preview", "live_ended": "Say When It Ends", "live_update": "Update the Post",
              "chat_on": "Send Chat", "chat_hook": "Webhook", "chat_live_only": "Only While Live",
              "chat_skip_commands": "Skip Commands", "chat_skip_bots": "Skip Bots", "clips_skip_bots": "Skip Bots",
              "twitch_clips": "Send Viewers' Twitch Clips", "clip_words": "Clip Message",
              "clips_on": "Send Clips", "shots_on": "Send Screenshots", "media_hook": "Webhook",
              "alerts_on": "Post Alerts", "alerts_hook": "Webhook", "alerts_follows": "Follows",
              "alerts_subs": "Subs and Gifts", "alerts_raids": "Raids", "alerts_cheers": "Cheers and Tips",
              "recap_on": "Post a Recap When I End", "recap_hook": "Webhook",
              "mod_on": "Post Mod Actions", "mod_hook": "Webhook"}
    choices = {"live_ping": (("", "No One"), ("here", "@here"), ("everyone", "@everyone"), ("role", "A Role"))}
    placeholders = {**{key: "https://discord.com/api/webhooks/…" for key in HOOKS}, "live_role": "123456789012345678"}
    hints = {"live_role": "Server Settings › Roles › right-click the role › Copy Role ID",
             "chat_skip_commands": "Lines Starting With !",
             "live_words": "{name} {title} {game} {link} {twitch} {youtube} {kick} {tiktok}",
             "live_update": "When the Title or Game Changes",
             "chat_skip_bots": "Nightbot, StreamElements, Your Chat Bot…", "clips_skip_bots": "Clips Made by Bots",
             "twitch_clips": "Clips Made While You're Live", "clip_words": "{clipper} {title} {name} {game}",
             "recap_on": "Length, Chat, Follows, Subs, Raids, Cheers, Clips and the VOD",
             "twitch_picture": "A Picture of Your Twitch Stream",
             "mod_on": "Use a Channel Only Your Mods See"}
    short_text = ("live_role",)
    # (user 2027-01-01 "so it does not become overwhelming", the UI review) each step opens on its one switch; its
    # channel and choices show once it's on, so a step you don't use is one line
    steps = (("Going Live", ("live_on", "live_pick", "live_hook", "live_words", "live_ping", "live_role",
                             "twitch_link", "youtube_link", "kick_link", "tiktok_link", "twitch_picture", "live_update",
                             "live_ended")),
             ("Clips", ("clips_on", "twitch_clips", "shots_on", "media_pick", "media_hook", "clip_words",
                        "clips_skip_bots")),
             ("Chat", ("chat_on", "chat_pick", "chat_hook", "chat_live_only", "chat_skip_commands", "chat_skip_bots")),
             ("Alerts", ("alerts_on", "alerts_pick", "alerts_hook", "alerts_follows", "alerts_subs", "alerts_raids",
                         "alerts_cheers")),
             ("Recap", ("recap_on", "recap_pick", "recap_hook")),
             ("Mod Log", ("mod_on", "mod_pick", "mod_hook")))
    shows_when = {
        **{k: ("live_on", (True,)) for k in ("live_pick", "live_hook", "live_words", "live_ping", "twitch_link",
                                             "youtube_link", "kick_link", "tiktok_link", "twitch_picture", "live_update",
                                             "live_ended")},
        "live_role": ("live_ping", ("role",)),
        **{k: (("clips_on", "twitch_clips", "shots_on"), (True,)) for k in ("media_pick", "media_hook")},
        **{k: (("clips_on", "twitch_clips"), (True,)) for k in ("clip_words", "clips_skip_bots")},
        **{k: ("chat_on", (True,)) for k in ("chat_pick", "chat_hook", "chat_live_only", "chat_skip_commands",
                                             "chat_skip_bots")},
        **{k: ("alerts_on", (True,)) for k in ("alerts_pick", "alerts_hook", "alerts_follows", "alerts_subs",
                                               "alerts_raids", "alerts_cheers")},
        **{k: ("recap_on", (True,)) for k in ("recap_pick", "recap_hook")},
        **{k: ("mod_on", (True,)) for k in ("mod_pick", "mod_hook")},
    }

    @staticmethod
    def linked_places() -> set[str]:
        """(user 2027-01-01) a link shows only for a platform you're linked to; the rest stay hidden."""
        return set(channel_links())

    @classmethod
    def load_settings(cls) -> dict[str, Any]:
        return settings()

    @classmethod
    def save_settings(cls, values: dict[str, Any]) -> None:
        save(values)
        SECRET_CACHE.clear()  # the pop-up saved any webhook typed just before this
        window = _window()
        step = getattr(window, "_chat_sources_changed", None)
        if step is not None:  # chat is read (Chat panel closed too) while Send Chat is on
            try:
                step()
            except Exception:
                log.debug("discord: chat reading couldn't be rechecked", exc_info=True)


TOOL = DiscordHooks
_SAVED: dict[str, Any] = {}


def _file() -> Path | None:
    return community.data_file(FILE)


def settings() -> dict[str, Any]:
    """Its settings with the defaults, read again when the file changes."""
    path = _file()
    try:
        at = path.stat().st_mtime_ns if path is not None else None
    except OSError:
        at = None
    if _SAVED.get("at", ...) != at or "values" not in _SAVED:
        read: Any = {}
        if at is not None:
            try:
                read = json.loads(path.read_text("utf-8"))
            except (OSError, ValueError):
                log.warning("discord: its settings couldn't be read; it starts from its defaults")
        read = read if isinstance(read, dict) else {}
        _SAVED.update(at=at, values={k: read.get(k, v) if type(read.get(k, v)) is type(v) else v
                                     for k, v in DiscordHooks.defaults.items()})
    return dict(_SAVED["values"])


def save(values: dict[str, Any]) -> None:
    kept = {k: values[k] for k in DiscordHooks.defaults if k in values}
    kept = {**settings(), **kept}
    path = _file()
    if path is not None:
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            aside = path.with_suffix(".json.new")
            aside.write_text(json.dumps(kept, indent=1), "utf-8")
            aside.replace(path)
        except OSError:
            log.warning("discord: its settings couldn't be saved", exc_info=True)
    _SAVED.pop("at", None)
    _SAVED["values"] = kept
    log.info("discord: settings saved (going live %s, chat %s, clips %s, screenshots %s)",
             _word(kept, "live_on", "live_hook"), _word(kept, "chat_on", "chat_hook"),
             _word(kept, "clips_on", "media_hook"), _word(kept, "shots_on", "media_hook"))


def _word(values: dict, switch: str, hook: str) -> str:
    """"on", "off" or "on, no channel" for the log (never the address)."""
    if not values.get(switch):
        return "off"
    return "on" if webhook(hook) else "on, no channel"


SECRET_CACHE: dict[str, str] = {}


def webhook(key: str) -> str:
    """The webhook address kept for "live_hook", "chat_hook" or "media_hook", "" if none or not a Discord one."""
    if key not in SECRET_CACHE:
        try:
            from sprigcast.app.settings_dialog import read_secret

            value = read_secret(SECRETS[key]).strip()
        except Exception:  # noqa: BLE001 (no Qt settings: tests)
            value = ""
        SECRET_CACHE[key] = value if WEBHOOK.match(value) else ""
        if value and not SECRET_CACHE[key]:
            log.warning("discord: the %s webhook isn't a Discord webhook address; nothing goes there",
                        key.replace("_hook", ""))
    return SECRET_CACHE[key]


def _window():
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance()
    for widget in app.topLevelWidgets() if app is not None else ():
        if hasattr(widget, "collection") and hasattr(widget, "_chat_sources_changed"):
            return widget
    return None


# Channel links ----------------------------------------------------------------------------------------------------

def channel_links() -> dict[str, str]:
    """{platform: your channel's address} for each platform SprigCast knows your channel on (signed in)."""
    out: dict[str, str] = {}
    try:
        from sprigcast.output import stream_details
    except Exception:  # noqa: BLE001
        return out
    try:
        login = stream_details.account("twitch")
        if re.fullmatch(r"\w{2,25}", login or ""):
            out["twitch"] = f"https://twitch.tv/{login}"
    except Exception:  # noqa: BLE001
        pass
    try:
        if stream_details.account("youtube"):  # signed in: the handle it named your chat with
            from sprigcast.app.chat_panel import saved_names

            handle = str(saved_names().get("youtube") or "").strip()
            if re.fullmatch(r"@[\w.\-]{3,30}", handle):
                out["youtube"] = f"https://youtube.com/{handle}/live"
    except Exception:  # noqa: BLE001
        pass
    try:
        slug = stream_details.account("kick")
        if re.fullmatch(r"[\w\-]{2,40}", slug or "") and slug != "Kick":
            out["kick"] = f"https://kick.com/{slug}"
    except Exception:  # noqa: BLE001
        pass
    try:
        found = re.search(r"@([\w.]{2,24})\)?$", stream_details.account("tiktok") or "")  # "Name (@handle)"
        if found:
            out["tiktok"] = f"https://www.tiktok.com/@{found.group(1)}/live"
    except Exception:  # noqa: BLE001
        pass
    return out


# Posting ----------------------------------------------------------------------------------------------------------

class Post:
    """One message for a webhook: words, files, who may be pinged; edit: the id of an earlier post to change."""

    def __init__(self, what: str, hook: str, text: str = "", files: list[Path] | None = None,
                 mentions: dict | None = None, edit: str = "", done=None, make=None, embeds: list | None = None):
        self.what, self.hook, self.text, self.files = what, hook, text[:TEXT_MAX], list(files or ())[:FILES_MAX]
        self.make = make  # make() -> the words, on the sender's thread (it may read the network); None: not sent
        self.mentions = mentions if mentions is not None else {"parse": []}
        self.edit, self.done = edit, done
        self.embeds = embeds  # None: left as they are (an edit keeps the post's picture)


class Sender:
    """Posts one at a time on a thread of its own, waiting out Discord's limits (429) as it asks."""

    def __init__(self):
        self._jobs: queue.Queue[Post] = queue.Queue(maxsize=200)
        self._thread: threading.Thread | None = None
        self.sent = self.failed = 0

    def send(self, post: Post) -> bool:
        if not post.hook:
            return False
        try:
            self._jobs.put_nowait(post)
        except queue.Full:
            log.warning("discord: %s not sent, 200 posts are already waiting (is the internet on?)", post.what)
            return False
        if self._thread is None or not self._thread.is_alive():
            self._thread = threading.Thread(target=self._run, name="discord", daemon=True)
            self._thread.start()
        return True

    def _run(self) -> None:
        while True:
            try:
                post = self._jobs.get(timeout=30)
            except queue.Empty:
                return  # quiet: the thread ends, the next post starts another
            try:
                found = self.deliver(post)
            except Exception:  # noqa: BLE001 (never the address in the log: it's a password)
                log.warning("discord: %s couldn't be sent", post.what, exc_info=False)
                found = None
            if post.done is not None:
                try:
                    post.done(found)
                except Exception:
                    log.debug("discord: a post's follow-up failed", exc_info=True)

    def deliver(self, post: Post, tries: int = 3) -> dict | None:
        """The post sent (its message, with id) or None. A file too big for the channel goes as its name and size."""
        if post.make is not None:
            made = post.make()
            if made is None:
                return None
            post = Post(post.what, post.hook, made, post.files, post.mentions, post.edit, embeds=post.embeds)
        for _ in range(tries):
            status, body, wait = _request(post)
            if status in (200, 204):
                self.sent += 1
                log.info("discord: %s sent", post.what)
                return body if isinstance(body, dict) else {}
            if status == 429:  # Discord says how long to wait
                time.sleep(min(30.0, max(0.5, wait)))
                continue
            if status == 413 and post.files:
                sizes = ", ".join(f"{p.name} ({_size(p)})" for p in post.files)
                log.info("discord: %s too big for the channel (%s); sending its name instead", post.what, sizes)
                post = Post(post.what, post.hook, _joined(post.text, f"Too big for this channel: {sizes}"),
                            mentions=post.mentions)
                continue
            self.failed += 1
            if status in (401, 403, 404):
                log.warning("discord: %s refused (%s): the webhook was deleted or its address is wrong. Connect the "
                            "channel again", post.what, status)
            else:
                log.warning("discord: %s not sent (Discord answered %s%s)", post.what, status or "nothing",
                            f": {body.get('message')}" if isinstance(body, dict) and body.get("message") else "")
            return None
        self.failed += 1
        log.warning("discord: %s not sent: Discord kept asking to slow down", post.what)
        return None


def _size(path: Path) -> str:
    try:
        return f"{path.stat().st_size / 1_048_576:.1f} MB"
    except OSError:
        return "?"


def _joined(*parts: str) -> str:
    return "\n".join(p for p in parts if p)[:TEXT_MAX]


def _request(post: Post) -> tuple[int, Any, float]:
    """(status, JSON answer, seconds to wait on a 429). Never raises for an HTTP answer."""
    found = WEBHOOK.match(post.hook)
    if not found:
        return 404, {}, 0.0
    hook_id, token = found.groups()
    base = f"https://discord.com/api/v10/webhooks/{hook_id}/{token}"
    payload = {"content": post.text, "allowed_mentions": post.mentions}
    if post.embeds is not None:
        payload["embeds"] = post.embeds
    headers = {"User-Agent": _user_agent()}
    if post.edit:
        url, method = f"{base}/messages/{post.edit}", "PATCH"
    else:
        url, method = f"{base}?wait=true", "POST"
    if post.files:
        boundary = uuid.uuid4().hex
        parts = [_part(boundary, 'name="payload_json"', "application/json", json.dumps(payload).encode())]
        for i, path in enumerate(post.files):
            name = re.sub(r'["\r\n\\]', "_", path.name)
            parts.append(_part(boundary, f'name="files[{i}]"; filename="{name}"', "application/octet-stream",
                               path.read_bytes()))
        data = b"".join(parts) + f"--{boundary}--\r\n".encode()
        headers["Content-Type"] = f"multipart/form-data; boundary={boundary}"
    else:
        data = json.dumps(payload).encode()
        headers["Content-Type"] = "application/json"
    request = urllib.request.Request(url, data=data, method=method, headers=headers)
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT) as reply:
            raw = reply.read()
            return reply.status, (json.loads(raw) if raw else {}), 0.0
    except urllib.error.HTTPError as exc:
        raw = exc.read() or b"{}"
        try:
            body = json.loads(raw)
        except ValueError:
            body = {}
        wait = float((body.get("retry_after") if isinstance(body, dict) else 0) or exc.headers.get("Retry-After") or 1)
        return exc.code, body, wait
    except (urllib.error.URLError, OSError, ValueError):
        return 0, {}, 0.0


def _part(boundary: str, disposition: str, kind: str, data: bytes) -> bytes:
    head = f"--{boundary}\r\nContent-Disposition: form-data; {disposition}\r\nContent-Type: {kind}\r\n\r\n"
    return head.encode() + data + b"\r\n"


SENDER = Sender()


# Going live -------------------------------------------------------------------------------------------------------

FILL_INS = ("name", "title", "game", "link", "twitch", "youtube", "kick", "tiktok")
CLIP_FILL_INS = ("clipper", "title", "name", "game", "url")
LAST_ABOUT: dict[str, str] = {}  # what stream_about() read last: a saved clip's words use it (no wait)


def fill(words: str, about: dict[str, str]) -> str:
    """{name}, {title}... filled in; one not known now is left out, with the spaces and marks around it."""
    def one(found):
        key = found.group(1).lower()
        return str(about.get(key) or "") if key in about or key in FILL_INS or key in CLIP_FILL_INS else found.group(0)

    text = re.sub(r"\{(\w+)\}", one, str(words or ""))
    text = re.sub(r"[ \t]*([:\-·|])[ \t]*$", "", re.sub(r"[ \t]{2,}", " ", text), flags=re.M)  # "Live: " with no title
    return text.strip()


def stream_about(links: dict[str, str] | None = None) -> dict[str, str]:
    """What the fill-ins say now: your name, the stream's title and game (Twitch, else Kick), your links.
    Waits on the network: the sender's thread only."""
    links = channel_links() if links is None else links
    about = {p: links[p] for p in PLACES if p in links}
    about["link"] = next((links[p] for p in PLACES if p in links), "")
    try:
        from sprigcast.output import stream_details

        for place in ("twitch", "kick", "youtube", "tiktok"):
            name = stream_details.account(place) if place in links else ""
            if name:
                about["name"] = re.sub(r"\s*\(@[\w.]+\)$", "", name)  # TikTok's "Name (@handle)"
                break
        for place in ("twitch", "kick"):
            if place in links:
                details = stream_details.load(place)
                about.update(title=str(details.title or "").strip(), game=str(details.category or "").strip())
                break
    except Exception as exc:  # noqa: BLE001 (the post still goes, without the title)
        log.info("discord: the stream's title couldn't be read (%s)", type(exc).__name__)
    LAST_ABOUT.clear()
    LAST_ABOUT.update(about)
    return about


def live_text(values: dict[str, Any], links: dict[str, str] | None = None,
              about: dict[str, str] | None = None) -> tuple[str, dict]:
    """The going-live post's words and who it may ping."""
    links = channel_links() if links is None else links
    about = {**{p: links[p] for p in PLACES if p in links}, **(about or {})}
    ping, mentions = "", {"parse": []}
    role = str(values.get("live_role") or "").strip()
    if values.get("live_ping") in ("here", "everyone"):
        ping, mentions = f"@{values['live_ping']}", {"parse": ["everyone"]}
    elif values.get("live_ping") == "role" and re.fullmatch(r"\d{5,25}", role):
        ping, mentions = f"<@&{role}>", {"parse": [], "roles": [role]}
    words = " ".join(p for p in (ping, fill(str(values.get("live_words") or ""), about)) if p)
    lines = [f"{PLACE_NAMES[p]}: {links[p]}" for p in PLACES if p in links and values.get(f"{p}_link", True)]
    return _joined(words, *lines), mentions


def stream_picture(links: dict[str, str] | None = None) -> str:
    """(user 2027-01-01 "All three") Twitch's live preview of your stream; a new address each time, or Discord
    shows the picture it kept. "" without Twitch linked."""
    links = channel_links() if links is None else links
    login = str(links.get("twitch") or "").rstrip("/").rsplit("/", 1)[-1].lower()
    if not re.fullmatch(r"\w{2,25}", login):
        return ""
    return f"https://static-cdn.jtvnw.net/previews-ttv/live_user_{login}-1280x720.jpg?t={int(time.time())}"


def ended_words(seconds: float) -> str:
    seconds = max(0, round(seconds))
    hours, rest = divmod(seconds, 3600)
    minutes = rest // 60
    ran = f"{hours}h {minutes}m" if hours else f"{minutes}m" if minutes else "under a minute"
    return f"Stream ended · {ran}"


class Live:
    """Watches going live and stopping, once a second on the UI thread."""

    def __init__(self):
        self.since: float | None = None  # the stream announced (output_since), or None
        self.seen: float | None = None  # the stream seen last look, announced or not
        self.post_id = ""
        self.text = ""
        self.hook = ""
        self.checked_at = 0.0  # the last look for a new title or game
        self.checking = False
        self.pictured = False

    def look(self, values: dict[str, Any], now: float | None = None) -> None:
        now = time.monotonic() if now is None else now
        since = live_for_viewers()
        if since is not None and since != self.seen:
            self.seen = since
            if values.get("on") and values.get("live_on") and (hook := webhook("live_hook")):
                if now - since <= LATE_S:
                    self._announce(values, hook, since, now)
                else:
                    log.info("discord: live for %d min already: no going-live post", (now - since) // 60)
        elif since is None and self.seen is not None:
            began, self.seen = self.seen, None
            RECAP.finish(values, now - began)
            if self.since is not None and self.post_id and values.get("live_ended"):
                SENDER.send(Post("the stream's end", self.hook, _joined(self.text, "", ended_words(now - began)),
                                 mentions={"parse": []}, edit=self.post_id))
            self.since, self.post_id = None, ""
        elif (since is not None and self.post_id and not self.pictured and not self.checking and self.since == since
              and now - since >= PICTURE_AFTER_S):
            self.pictured = True
            if values.get("twitch_picture") and (picture := stream_picture()):
                SENDER.send(Post("the going-live post's picture", self.hook, self.text, mentions={"parse": []},
                                 edit=self.post_id, embeds=[{"image": {"url": picture}, "color": 0x9146FF}]))
        elif (since is not None and self.post_id and values.get("live_update") and not self.checking
              and now - self.checked_at >= UPDATE_EVERY_S):
            self._update(values, now)

    def _announce(self, values: dict[str, Any], hook: str, since: float, now: float) -> None:
        self.since, self.hook, self.post_id, self.checked_at, self.pictured = since, hook, "", now, False
        _text, mentions = live_text(values, about={})  # who it pings: known now; the words are made as it goes

        def make(at=since):
            text, _m = live_text(values, about=stream_about())
            if self.since == at:
                self.text = text
            return text

        def keep(found, at=since):
            if found and self.since == at:
                self.post_id = str(found.get("id") or "")

        SENDER.send(Post("the going-live post", hook, "", mentions=mentions, done=keep, make=make))

    def _update(self, values: dict[str, Any], now: float) -> None:
        """(user 2027-01-01 "update the message for going live") a new title or game changes the post too."""
        self.checked_at, self.checking = now, True
        post_id, at = self.post_id, self.since

        def make():
            text, _m = live_text(values, about=stream_about())
            if text == self.text or self.since != at:
                return None  # nothing new: nothing sent
            self.text = text
            return text

        def done(_found):
            self.checking = False

        if not SENDER.send(Post("the going-live post's new title", self.hook, "", mentions={"parse": []},
                                edit=post_id, make=make, done=done)):
            self.checking = False


LIVE = Live()


# Chat -------------------------------------------------------------------------------------------------------------

_MARKS = re.compile(r"([\\*_~`|>\[\]])")  # bold, lists, quotes and [words](link) stay plain words


def chat_line(message) -> str:
    """One chat line as Discord shows it: the platform, the name in bold, the words with Discord's marks undone."""
    place = PLACE_NAMES.get(getattr(message, "platform", ""), "")
    name = _MARKS.sub(r"\\\1", str(getattr(message, "user", "") or "?"))
    text = _MARKS.sub(r"\\\1", " ".join(str(getattr(message, "text", "") or "").split()))
    if getattr(message, "action", False):
        text = f"*{text}*"
    return f"{place + ' · ' if place else ''}**{name}**: {text}"[:TEXT_MAX]


class Chat:
    """Collects new chat lines from the shared feed and sends them a few at a time."""

    def __init__(self):
        self.last_at: float | None = None  # the newest line taken (its arrival, time.monotonic())
        self.waiting: list[str] = []
        self.sent_at = 0.0
        self.version = -1

    def look(self, values: dict[str, Any], now: float | None = None) -> None:
        from sprigcast.chat.feed import FEED

        now = time.monotonic() if now is None else now
        on = values.get("on") and values.get("chat_on") and (not values.get("chat_live_only") or live_for_viewers())
        if FEED.version != self.version:
            self.version, lines = FEED.snapshot()
            first = self.last_at is None  # what chat already held when SprigCast or this plugin started: not sent
            fresh = [line for line in lines if first or line.at > self.last_at]
            self.last_at = max([self.last_at or 0.0, *(line.at for line in lines[-1:])])
            if not first and live_for_viewers() is not None:
                RECAP.add("chat", sum(1 for line in fresh if not line.message.notice and not line.message.kind))
            if on and not first:
                self.waiting += [chat_line(line.message) for line in fresh if self.wanted(line.message, values)]
        if not on:
            self.waiting.clear()
            return
        if self.waiting and now - self.sent_at >= CHAT_EVERY_S and (hook := webhook("chat_hook")):
            text, self.waiting = self.take(self.waiting)
            self.sent_at = now
            SENDER.send(Post("chat", hook, text))

    @staticmethod
    def wanted(message, values: dict[str, Any]) -> bool:
        if getattr(message, "notice", False) or getattr(message, "kind", ""):
            return False  # events
        if getattr(message, "ignored", "") not in ("", "own"):  # the Ignore List (your own lines still go)
            return False
        if values.get("chat_skip_bots") and is_bot(getattr(message, "user", "")):
            return False
        text = str(getattr(message, "text", "") or "").strip()
        return bool(text) and not (values.get("chat_skip_commands") and text.startswith("!"))

    @staticmethod
    def take(lines: list[str]) -> tuple[str, list[str]]:
        """As many lines as one message holds, and the rest."""
        out, used = [], 0
        for i, line in enumerate(lines):
            if out and used + len(line) + 1 > TEXT_MAX:
                return "\n".join(out), lines[i:][-200:]
            out.append(line)
            used += len(line) + 1
        return "\n".join(out), []


CHAT = Chat()


def look_now() -> None:
    values = settings()
    try:
        LIVE.look(values)
    except Exception:  # noqa: BLE001
        log.warning("discord: the going-live check failed", exc_info=True)
    try:
        CHAT.look(values)
    except Exception:  # noqa: BLE001
        log.warning("discord: the chat check failed", exc_info=True)
    try:
        now = time.monotonic()
        ALERTS.flush(values.get("on") and values.get("alerts_on") and webhook("alerts_hook"), "alerts", now)
        MODS.flush(values.get("on") and values.get("mod_on") and webhook("mod_hook"), "mod actions", now)
    except Exception:  # noqa: BLE001
        log.warning("discord: the alerts or mod log check failed", exc_info=True)
    try:
        TWITCH_CLIPS.look(values)
    except Exception:  # noqa: BLE001
        log.warning("discord: the Twitch clips check failed", exc_info=True)


class Batch:
    """Lines waiting for one post, sent at most every CHAT_EVERY_S. add() is safe from any thread."""

    def __init__(self):
        self._lock = threading.Lock()
        self.waiting: list[dict] = []
        self.sent_at = 0.0

    def add(self, item: dict, same: tuple = ()) -> None:
        """same: the fields that make it one with the last one waiting (five gift subs from one viewer)."""
        with self._lock:
            last = self.waiting[-1] if self.waiting else None
            if same and last is not None and all(last.get(k) == item.get(k) for k in same):
                last["count"] = int(last.get("count") or 1) + int(item.get("count") or 1)
                return
            self.waiting.append(item)
            del self.waiting[:-200]

    def flush(self, hook: str, what: str, now: float) -> None:
        with self._lock:
            if not hook:
                self.waiting.clear()
                return
            if not self.waiting or now - self.sent_at < CHAT_EVERY_S:
                return
            lines, self.waiting = [item["line"](item) for item in self.waiting], []
            self.sent_at = now
        text, rest = Chat.take(lines)
        SENDER.send(Post(what, hook, text))
        if rest:
            with self._lock:
                self.waiting[:0] = [{"line": lambda item: item["text"], "text": t} for t in rest]


# Alerts --------------------------------------------------------------------------------------------------------

GROUPS = {"Follow": "follows", "Sub": "subs", "Gift Subs": "subs", "Member": "subs", "Gifted Members": "subs",
          "Raid": "raids", "Cheer": "cheers", "Super Chat": "cheers", "Kicks": "cheers", "Gift": "cheers"}
MARKS = {"follows": "💚", "subs": "⭐", "raids": "🚀", "cheers": "💎"}


def alert_line(item: dict) -> str:
    count = int(item.get("count") or 1)
    more = item["amount"] or (f"{count}" if count > 1 else "")
    return (f"{MARKS[item['group']]} {item['place'] + ' · ' if item['place'] else ''}**{item['user']}** · "
            f"{item['kind']}{' · ' + more if more else ''}")


def on_event(_api, message) -> None:
    """(user 2027-01-01 "All three") an event while live: into the recap's counts and the Alerts channel."""
    if live_for_viewers() is None:
        return
    group = GROUPS.get(str(getattr(message, "kind", "") or ""))
    if group is None:
        return
    count = max(1, int(getattr(message, "count", 0) or 0))
    RECAP.add(group, count if group in ("subs",) else 1)
    values = settings()
    if not (values.get("on") and values.get("alerts_on") and values.get(f"alerts_{group}")):
        return
    ALERTS.add({"line": alert_line, "group": group, "kind": str(message.kind),
                "place": PLACE_NAMES.get(getattr(message, "platform", ""), ""),
                "user": _MARKS.sub(r"\\\1", str(getattr(message, "user", "") or "Someone")),
                "amount": _MARKS.sub(r"\\\1", str(getattr(message, "amount", "") or "")),
                "count": count if message.kind == "Gift Subs" else 1},
               same=("kind", "user", "place") if message.kind == "Gift Subs" else ())


ALERTS = Batch()


def _chat_wanted(_collection) -> bool:
    values = settings()
    return bool(values.get("on") and (
        (values.get("chat_on") and webhook("chat_hook")) or (values.get("alerts_on") and webhook("alerts_hook"))
        or (values.get("recap_on") and webhook("recap_hook"))))


register_event_watcher(on_event, wants=_chat_wanted)  # keeps your chats read while they're sent or counted


# Recap ---------------------------------------------------------------------------------------------------------

class Recap:
    """What happened this stream, counted while live and posted once when it ends."""

    def __init__(self):
        self._lock = threading.Lock()
        self.stream: float | None = None
        self.counts: dict[str, int] = {}

    def add(self, what: str, n: int = 1) -> None:
        since = live_for_viewers()
        with self._lock:
            if since != self.stream:
                self.stream, self.counts = since, {}
            self.counts[what] = self.counts.get(what, 0) + n

    def finish(self, values: dict[str, Any], seconds: float) -> None:
        with self._lock:
            counts, self.counts, self.stream = self.counts, {}, None
        hook = webhook("recap_hook")
        if values.get("on") and values.get("recap_on") and hook:
            text, began = recap_text(counts, seconds, LAST_ABOUT.get("title", "")), time.time() - seconds
            twitch = "twitch" in channel_links()
            SENDER.send(Post("the stream recap", hook, text,
                             make=(lambda: _joined(text, last_vod(began))) if twitch else None))


def recap_text(counts: dict[str, int], seconds: float, title: str = "") -> str:
    def said(n: int, one: str, many: str) -> str:
        return f"{n:,} {one if n == 1 else many}"

    ran = ended_words(seconds).removeprefix("Stream ended · ")
    parts = [said(counts[k], one, many) for k, one, many in (
        ("chat", "chat message", "chat messages"), ("follows", "new follower", "new followers"),
        ("subs", "sub", "subs"), ("raids", "raid", "raids"), ("cheers", "cheer", "cheers"),
        ("clips", "clip", "clips")) if counts.get(k)]
    return _joined(f"📋 **Stream recap** · {ran}", _MARKS.sub(r"\\\1", title), " · ".join(parts))


def last_vod(began: float) -> str:
    """(user 2027-01-01 "All three") the Twitch VOD of the stream that just ended, or "" (VODs off, not signed in).
    Waits on the network: the sender's thread only."""
    try:
        from sprigcast.output import twitch_auth

        rows = twitch_auth.helix_get(lambda uid: f"/videos?user_id={uid}&type=archive&first=1").get("data") or []
    except Exception as exc:  # noqa: BLE001 (the recap still goes, without it)
        log.info("discord: no VOD for the recap (%s)", type(exc).__name__)
        return ""
    for row in rows:
        url, made = str(row.get("url") or ""), str(row.get("created_at") or "")
        try:
            when = calendar.timegm(time.strptime(made, "%Y-%m-%dT%H:%M:%SZ"))
        except ValueError:
            continue
        if url.startswith("https://www.twitch.tv/videos/") and when >= began - 600:
            return f"▶️ {url}"
    return ""


RECAP = Recap()


# Mod Log -------------------------------------------------------------------------------------------------------

def mod_line(item: dict) -> str:
    row = item["row"]
    who = {"sprigcast": "Auto Mod", "you": "You"}.get(row.get("by"), row.get("mod") or "A mod")
    length = f" {row['seconds']}s" if row.get("seconds") else ""
    place = PLACE_NAMES.get(row.get("place", ""), "")
    parts = [f"🛡️ {place + ' · ' if place else ''}**{_MARKS.sub(r'\\\1', row.get('user') or '-')}**",
             f"{row.get('action', '?')}{length}", _MARKS.sub(r"\\\1", row.get("why") or ""), f"by {who}"]
    return " · ".join(p for p in parts if p)


def on_mod(row: dict) -> None:
    values = settings()
    if values.get("on") and values.get("mod_on"):
        MODS.add({"line": mod_line, "row": row})


MODS = Batch()
try:
    from sprigcast.chat import mod_log as _mod_log

    _mod_log.listen(on_mod)
except Exception:  # noqa: BLE001 (an older SprigCast without it)
    log.debug("discord: no moderation log to follow", exc_info=True)



# Clips and screenshots --------------------------------------------------------------------------------------------

def _files_fit(paths: list[Path]) -> tuple[list[Path], list[Path]]:
    fits, big = [], []
    for path in paths:
        try:
            (fits if path.stat().st_size <= FILE_MAX else big).append(path)
        except OSError:
            continue
    return fits, big


def on_clip(_api, paths: list) -> None:
    values = settings()
    if paths and live_for_viewers() is not None:
        RECAP.add("clips")
    hook = webhook("media_hook")
    if not (values.get("on") and values.get("clips_on") and hook and paths):
        return
    fits, big = _files_fit([Path(p) for p in paths][:1])  # the first canvas's clip (horizontal)
    note = f"Too big for Discord: {', '.join(f'{p.name} ({_size(p)})' for p in big)}" if big else ""
    about = {**LAST_ABOUT, "clipper": LAST_ABOUT.get("name") or my_name(), "url": ""}
    SENDER.send(Post("a clip", hook, _joined(fill(str(values.get("clip_words") or ""), about), note), files=fits))


def on_screenshot(_api, shots: list[dict]) -> None:
    values = settings()
    hook = webhook("media_hook")
    if not (values.get("on") and values.get("shots_on") and hook):
        return
    fits, _big = _files_fit([Path(s["path"]) for s in shots if s.get("path")])
    if fits:
        SENDER.send(Post("a screenshot", hook, "📸", files=fits))


def is_bot(name: str) -> bool:
    """(user 2027-01-01 "ignore bot accounts for chat and clips") a known chat bot or one of your own Chat Bots."""
    try:
        from sprigcast import ignored

        who = ignored.clean(name)
        return bool(who) and (who in ignored.KNOWN_BOTS or who in ignored.bot_names().values())
    except Exception:  # noqa: BLE001
        return False


def my_name() -> str:
    """Your name on the first platform you're linked to (no network)."""
    try:
        from sprigcast.output import stream_details

        for place in PLACES:
            if name := stream_details.account(place):
                return re.sub(r"\s*\(@[\w.]+\)$", "", name)
    except Exception:  # noqa: BLE001
        pass
    return ""


class TwitchClips:
    """(user 2027-01-01 "a auto check for clips taken during live ... twitch only") the clips anyone makes of your
    Twitch stream while you're live, posted by their link (Discord plays it). Twitch is read once a minute while
    live and for 10 minutes after. Kick and YouTube have no way for an app to list a channel's clips."""

    def __init__(self):
        self.started: float | None = None  # time.time() the stream started
        self.until = 0.0  # time.monotonic() to stop looking (10 minutes after the stream)
        self.seen: set[str] = set()
        self.asked_at = -1e9
        self.asking = False

    def look(self, values: dict[str, Any], now: float | None = None) -> None:
        now = time.monotonic() if now is None else now
        since = live_for_viewers()
        if since is not None:
            started = time.time() - (now - since)
            if self.started is None or abs(started - self.started) > 30:  # a new stream
                self.started, self.seen = started, set()
            self.until = now + CLIPS_AFTER_S
        elif self.started is None or now > self.until:
            self.started = None
            return
        hook = webhook("media_hook")
        if not (values.get("on") and values.get("twitch_clips") and hook and "twitch" in channel_links()):
            return
        if self.asking or now - self.asked_at < CLIPS_EVERY_S:
            return
        self.asked_at, self.asking = now, True
        threading.Thread(target=self._ask, args=(dict(values), hook, self.started), name="discord-clips",
                         daemon=True).start()

    def _ask(self, values: dict[str, Any], hook: str, started: float) -> None:
        try:
            for clip in self.fresh(started):
                creator = str(clip.get("creator_name") or "")
                if values.get("clips_skip_bots") and is_bot(creator):
                    log.info("discord: a Twitch clip by a bot left out")
                    continue
                about = {**LAST_ABOUT, "clipper": creator or "Someone", "title": str(clip.get("title") or "").strip(),
                         "url": str(clip.get("url") or "")}
                words = fill(str(values.get("clip_words") or ""), about)
                SENDER.send(Post("a Twitch clip", hook, _joined(words, about["url"])))
                RECAP.add("clips")
        except Exception as exc:  # noqa: BLE001
            log.info("discord: Twitch's clips couldn't be read (%s)", type(exc).__name__)
        finally:
            self.asking = False

    def fresh(self, started: float) -> list[dict]:
        """Clips of this stream not sent yet, oldest first (Twitch's answer, read as the signed-in account)."""
        from sprigcast.output import twitch_auth

        since = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(started - 60))
        rows = twitch_auth.helix_get(lambda uid: f"/clips?broadcaster_id={uid}&started_at={since}&first=20")
        out = []
        for row in sorted(rows.get("data") or [], key=lambda r: str(r.get("created_at") or "")):
            key = str(row.get("id") or "")
            if key and key not in self.seen and str(row.get("url") or "").startswith("https://"):
                self.seen.add(key)
                out.append(row)
        return out


TWITCH_CLIPS = TwitchClips()


register_on_clip(on_clip)
register_on_screenshot(on_screenshot)


# Connect: Discord's own server and channel picker makes the webhook -------------------------------------------------

class Connecting:
    """One Connect: the browser to Discord and back, then the helper swaps the code for the webhook (it holds the
    secret). result is ("ok", address, channel name) or ("error", words)."""

    def __init__(self):
        from sprigcast.output.oauth_loopback import Waiter, pkce_pair

        self.verifier, challenge = pkce_pair()
        self.waiter = Waiter(PORT, label="Discord", key=False)
        import urllib.parse

        params = {"response_type": "code", "client_id": CLIENT_ID, "redirect_uri": self.waiter.url,
                  "scope": "webhook.incoming", "code_challenge": challenge, "code_challenge_method": "S256",
                  "state": self.waiter.state}
        self.url = f"{AUTH}?{urllib.parse.urlencode(params)}"
        self.result: tuple | None = None

    def finish(self) -> None:
        from sprigcast.output import service_signin
        from sprigcast.output.oauth_loopback import SignInError

        try:
            code = self.waiter.wait(service_signin.WAIT_SECONDS, None, "Discord")
            # no identity=1: this sign-in never opens or links a SprigCast account (Myrtle 01-01)
            reply = service_signin._swap("discord", code, self.verifier, self.waiter.url, "Discord")
            hook = reply.get("webhook") if isinstance(reply.get("webhook"), dict) else {}
            address = str(hook.get("url") or "")
            if not WEBHOOK.match(address):
                log.warning("discord: Connect came back without a webhook (the sign-in helper needs its update)")
                self.result = ("error", tr("Discord didn't hand back the channel. Paste its webhook instead."))
                return
            log.info("discord: a channel was connected")
            self.result = ("ok", address, str(hook.get("name") or ""))
        except SignInError as exc:
            log.info("discord: Connect didn't finish (%s)", type(exc).__name__)
            self.result = ("error", str(exc))
        except Exception:
            log.warning("discord: Connect failed", exc_info=True)
            self.result = ("error", tr("Connect didn't work. Paste the channel's webhook instead."))


def connect(key: str, dialog) -> None:
    """A step's Connect: opens Discord, and once it comes back fills that step's Webhook box (saved on Save)."""
    from PySide6.QtCore import QTimer, QUrl
    from PySide6.QtGui import QDesktopServices

    from sprigcast.output.oauth_loopback import SignInError

    try:
        flow = Connecting()
        flow.waiter.start()
    except (OSError, SignInError):
        # (Myrtle 01-01) the account's Link Discord and SlothBloom AI answer on the same address
        _tell(dialog, tr("Finish the other Discord sign-in first, then try Connect again."))
        return
    QDesktopServices.openUrl(QUrl(flow.url))
    threading.Thread(target=flow.finish, name="discord-connect", daemon=True).start()

    def check(left: int = 600) -> None:  # every half second, at most 5 minutes
        if flow.result is None:
            if left > 0:
                QTimer.singleShot(500, dialog, lambda: check(left - 1))
            return
        if flow.result[0] == "ok":
            box = getattr(dialog, "secret_fields", {}).get(key)
            if box is not None:
                box.setText(flow.result[1])
        else:
            _tell(dialog, flow.result[1])

    QTimer.singleShot(500, dialog, check)


def _tell(dialog, words: str) -> None:
    try:
        from sprigcast.app.message import information

        information(dialog, "Discord", words)
    except Exception:  # noqa: BLE001
        log.info("discord: %s", words)


STEP_NAMES = {"live": "Going Live", "chat": "Chat", "media": "Clips", "alerts": "Alerts", "recap": "Recap",
              "mod": "Mod Log"}


def send_test(key: str, dialog) -> None:
    """(user 2027-01-01 "All three") a step's Test: one short post with the Webhook box as it is now, unsaved."""
    from PySide6.QtCore import QTimer

    box = getattr(dialog, "secret_fields", {}).get(key)
    hook = box.text().strip() if box is not None else ""
    if not WEBHOOK.match(hook):
        _tell(dialog, tr("Connect a channel first."))
        return
    result: list = []
    step = key.removesuffix("_hook")
    SENDER.send(Post("a test post", hook, f"✅ SprigCast · {STEP_NAMES.get(step, 'Discord')} posts go here.",
                     done=lambda found: result.append(found is not None)))

    def check(left: int = 120) -> None:  # every half second, at most a minute
        if not result:
            if left > 0:
                QTimer.singleShot(500, dialog, lambda: check(left - 1))
            return
        _tell(dialog, tr("Test sent.") if result[0] else tr("Discord turned it down. Connect the channel again."))

    QTimer.singleShot(500, dialog, check)


DiscordHooks.row_buttons = {
    f"{step}_pick": ("Channel||discord", ("Test", "Connect"),
                     (lambda _values, dialog, k=f"{step}_hook": send_test(k, dialog),
                      lambda _values, dialog, k=f"{step}_hook": connect(k, dialog)))
    for step in STEP_NAMES}


# Timer and actions ------------------------------------------------------------------------------------------------

def _make_timer():
    from PySide6.QtCore import QTimer

    timer = QTimer()
    timer.setInterval(LOOK_EVERY_MS)
    timer.timeout.connect(look_now)
    timer.start()
    return timer


_TIMER = None
try:
    from PySide6.QtWidgets import QApplication as _App

    if _App.instance() is not None:
        _TIMER = _make_timer()
except Exception:  # pragma: no cover
    log.debug("discord: no timer", exc_info=True)


def _get(_api, _args: dict) -> dict:
    values = settings()
    return {"on": bool(values.get("on")),
            "live": bool(values.get("live_on") and webhook("live_hook")),
            "chat": bool(values.get("chat_on") and webhook("chat_hook")),
            "clips": bool(values.get("clips_on") and webhook("media_hook")),
            "screenshots": bool(values.get("shots_on") and webhook("media_hook")),
            "alerts": bool(values.get("alerts_on") and webhook("alerts_hook")),
            "recap": bool(values.get("recap_on") and webhook("recap_hook")),
            "mod_log": bool(values.get("mod_on") and webhook("mod_hook"))}


def _post(_api, args: dict) -> dict:
    text = args.get("text")
    if not isinstance(text, str) or not text.strip():
        raise ApiError("bad_request", '"text" is the message to post')
    hook = webhook("live_hook")
    if not hook:
        raise ApiError("not_found", "Connect the Going Live channel first (Tools > Plugins > Discord).")
    SENDER.send(Post("a message from an app", hook, text.strip()))
    return {"queued": True}


register_action("discord.get", "What the Discord plugin sends: on, and each of live, chat, clips, screenshots, "
                "alerts, recap and mod_log (switched on and linked to a channel).", {}, _get)
register_action("discord.post", "Post a message in the Discord plugin's Going Live channel.",
                {"text": "the message"}, _post)
