"""Smart links for web page leaves (user 2026-12-16): a pasted link from a known streaming service is recognised,
so the new leaf gets a fitting name, size and sound setting without typing (OBS asks for 800 x 600 every time).

recognise(link) -> PageKind or None. Only the address is looked at (scheme-less links too); nothing is fetched.
A size of None means "the canvas" (overlays built for the whole screen). The streamer can change everything after.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from urllib.parse import urlsplit


@dataclass(frozen=True)
class PageKind:
    name: str  # the leaf's name ("Alerts", "Twitch Chat")
    service: str  # who makes the page, for the hint ("Streamlabs")
    size: tuple[int, int] | None  # None: the canvas's size
    sound: str  # "sprigcast" | "speakers" | "off" (web_page_dialog.SOUND_CHOICES)


CHAT = (400, 700)
ALERT_BOX = (800, 600)
GOAL = (600, 200)
LIST = (400, 600)

# (host pattern, path pattern, kind): the first that matches wins; hosts match with or without "www.".
_RULES: tuple[tuple[str, str, PageKind], ...] = (
    # Streamlabs widgets
    (r"streamlabs\.com", r"/alert-box/", PageKind("Alerts", "Streamlabs", ALERT_BOX, "sprigcast")),
    (r"streamlabs\.com", r"/widgets/chat-box", PageKind("Chat", "Streamlabs", CHAT, "off")),
    (r"streamlabs\.com", r"/widgets/event-list", PageKind("Event List", "Streamlabs", LIST, "off")),
    (r"streamlabs\.com", r"/widgets/[a-z-]*goal", PageKind("Goal", "Streamlabs", GOAL, "off")),
    (r"streamlabs\.com", r"/widgets/media-share", PageKind("Media Share", "Streamlabs", None, "sprigcast")),
    (r"streamlabs\.com", r"/widgets/", PageKind("Streamlabs Widget", "Streamlabs", None, "sprigcast")),
    # StreamElements overlays are built for the whole canvas
    (r"streamelements\.com", r"/overlay/", PageKind("StreamElements Overlay", "StreamElements", None, "sprigcast")),
    # Sound Alerts, TikFinity, Streamer.bot, Pixel Chat
    (r"source\.soundalerts\.com", r"", PageKind("Sound Alerts", "Sound Alerts", None, "sprigcast")),
    (r"tikfinity\.zerody\.one", r"/widget/", PageKind("TikFinity", "TikFinity", None, "sprigcast")),
    (r"pixelchat\.tv", r"", PageKind("Chat", "Pixel Chat", CHAT, "off")),
    # Platform chats and alerts
    (r"(dashboard\.)?twitch\.tv", r"/popout/[^/]+/chat|/embed/[^/]+/chat",
     PageKind("Twitch Chat", "Twitch", CHAT, "off")),
    (r"dashboard\.twitch\.tv", r"/widgets/alerts", PageKind("Twitch Alerts", "Twitch", None, "sprigcast")),
    (r"(studio\.)?youtube\.com", r"/live_chat|/chat", PageKind("YouTube Chat", "YouTube", CHAT, "off")),
    (r"kick\.com", r"/popout/[^/]+/chat", PageKind("Kick Chat", "Kick", CHAT, "off")),
    (r"(youtube\.com|youtube-nocookie\.com|youtu\.be)", r"", PageKind("YouTube Video", "YouTube", None, "sprigcast")),
)


def recognise(link: str) -> PageKind | None:
    text = (link or "").strip()
    if not text or text in ("https://", "http://"):
        return None
    if "://" not in text:
        text = "https://" + text
    try:
        parts = urlsplit(text)
    except ValueError:
        return None
    host = (parts.hostname or "").lower()
    if host.startswith("www."):
        host = host[4:]
    path = parts.path or "/"
    for host_rule, path_rule, kind in _RULES:
        if re.fullmatch(host_rule, host) and (not path_rule or re.search(path_rule, path)):
            return kind
    return None


def hint(kind: PageKind, size: tuple[int, int]) -> str:
    """The line under the link: what was recognised and what was set."""
    from sprigcast.core.lang import tr

    sound = {"sprigcast": tr("sound In SprigCast"), "speakers": tr("sound on Speakers Only"),
             "off": tr("sound Off")}[kind.sound]
    return tr("Looks like a {service} page: named “{name}”, {w} × {h}, {sound}. Change anything you like.",
              service=kind.service, name=kind.name, w=size[0], h=size[1], sound=sound)
