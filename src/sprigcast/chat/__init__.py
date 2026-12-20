"""Chat from the places you stream to, as one list of plain messages.

Each platform has a reader that turns its own public chat into `ChatMessage`s: chat/twitch.py,
chat/youtube.py and chat/kick.py (through SprigCast's relay for Kick's official API), and TikTok through the
TikFinity app on your PC (chat/tikfinity.py; off until you turn it on, read only). Every reader needs only a channel name: no sign-in, no API key,
nothing tied to one person's account, so it works the same for anyone who installs SprigCast.
The Chat panel (app/chat_panel.py) only ever sees `ChatMessage`, and mixes every reader into one list.

A reader is a QObject with `platform`, `channel`, `start(name)`, `stop()` and the signals
`message(ChatMessage)`, `deleted(message id)`, `cleared(user id, "" = everyone)` and
`status(str)`: "connecting", "live", "waiting: <why>" (e.g. not live yet) or "offline: <why>".
"""

from __future__ import annotations

import colorsys
import zlib
from dataclasses import dataclass, field


@dataclass
class ChatMessage:
    platform: str  # "twitch", "youtube", "kick" or "tiktok" (through TikFinity)
    user: str  # the name to show
    text: str
    color: str = ""  # the chatter's own name colour, "#rrggbb", if the platform has one
    id: str = ""  # the platform's message id, so a moderator's delete can remove it here too
    user_id: str = ""
    badges: tuple[str, ...] = ()  # "broadcaster", "moderator", "vip", "subscriber", ...
    emotes: list[tuple[int, int, str]] = field(default_factory=list)  # (start, end inclusive, emote id)
    images: dict[str, str] = field(default_factory=dict)  # emote id -> picture URL (platforms without a template)
    ratios: dict[str, float] = field(default_factory=dict)  # emote id -> width / height, for those that aren't square
    action: bool = False  # "/me waves"
    notice: bool = False  # subs, raids and other events the platform announces
    amount: str = ""  # a cheer's bits, for the Activity tab ("100 bits")
    kind: str = ""  # what the event is, for the Activity tab: "Sub", "Gift Subs", "Raid", "Cheer", "Super Chat"...
    count: int = 0  # how much it adds to a Goal tracker: 1 a sub or follow, 5 for five gifted subs, 100 for 100 bits
    at: float = 0.0  # when it arrived here (time.time()), for the Chat panel's times
    reward: str = ""  # Twitch: the channel point reward this message redeems (one that asks for text)
    event: str = ""  # Twitch: what an announced event is ("raid", "sub", "subgift"...: its msg-id)
    room: str = ""  # YouTube: the live video whose chat it came from (a channel can be live twice: horizontal + vertical)
    ignored: str = ""  # why the Ignore List leaves this account out ("bot", "your bot", "own", "listed"), "" if not
    picture: str = ""  # the chatter's profile picture URL when the platform sends one (YouTube, Kick); Twitch's is read


PLATFORMS = {  # key -> (label, colour of its mark in the mixed list)
    "twitch": ("Twitch", "#a970ff"),
    "youtube": ("YouTube", "#ff5a52"),
    "kick": ("Kick", "#53fc18"),
    "tiktok": ("TikTok", "#25f4ee"),  # read through the TikFinity app (chat/tikfinity.py), never written to
}


def make_reader(platform: str, parent=None):
    """A reader for one platform (imports it only when it's used)."""
    if platform == "twitch":
        from sprigcast.chat.twitch import TwitchChat

        return TwitchChat(parent)
    if platform == "youtube":
        from sprigcast.chat.youtube import YouTubeChat

        return YouTubeChat(parent)
    if platform == "kick":
        from sprigcast.chat.kick import KickChat

        return KickChat(parent)
    if platform == "tiktok":
        from sprigcast.chat.tikfinity import TikFinityChat

        return TikFinityChat(parent)
    raise KeyError(platform)


def name_for(platform: str, text: str) -> str | None:
    """What the person typed (a name, @handle or link) -> the name that platform's reader takes."""
    if platform == "twitch":
        from sprigcast.chat.twitch import channel_from_text

        return channel_from_text(text)
    if platform == "youtube":
        from sprigcast.chat.youtube import handle_from_text

        return handle_from_text(text)
    if platform == "kick":
        from sprigcast.chat.kick import slug_from_text

        return slug_from_text(text)
    return None


# Name colours ------------------------------------------------------------------------------

# Names with no colour of their own get one of these, always the same one for the same name.
NAME_COLOURS = ("#7fd6a2", "#9cc9ff", "#f2b880", "#d8a6ff", "#f5d76e", "#7fe0d6", "#ff9fb8", "#b9e27a")


def readable_colour(colour: str, name: str) -> str:
    """The chatter's colour, lifted if it would vanish on a dark background; a steady pick if they have none.
    Plain Python (no Qt), so the chat source can use it on the render thread too."""
    if not colour:
        return NAME_COLOURS[zlib.crc32(name.lower().encode()) % len(NAME_COLOURS)]
    raw = colour.lstrip("#")
    if len(raw) != 6:
        return NAME_COLOURS[0]
    try:
        r, g, b = (int(raw[i:i + 2], 16) / 255 for i in (0, 2, 4))
    except ValueError:
        return NAME_COLOURS[0]
    if 0.2126 * r + 0.7152 * g + 0.0722 * b < 0.4:  # how bright it looks (blue looks darkest)
        h, _, s = colorsys.rgb_to_hls(r, g, b)
        r, g, b = colorsys.hls_to_rgb(h, 0.72, min(s, 0.85))
    return "#{:02x}{:02x}{:02x}".format(*(round(v * 255) for v in (r, g, b)))
