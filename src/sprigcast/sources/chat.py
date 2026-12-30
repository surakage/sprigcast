"""Chat on your stream: the same mixed chat as the Chat panel, drawn straight onto the canvas.

No browser and no overlay site: lines come from the shared chat feed (chat/feed.py) that the chat
hub fills, and are drawn with Pillow into a box you size and place like any other source. Put it in
a bloom on both canvases and set its size per shape (tall and narrow for vertical, say). It only
redraws when chat changes, and sleeps with the rest when nothing on screen shows it.

Animated emotes move (user 2026-11-27): the box's words and bubbles are drawn once per change as before, and
ANIMATE_PER_S times a second only the moving emotes are pasted onto a copy of that picture, so a moving chat costs a
copy and a few small pastes, not a redraw. With SprigCast's engine drawing, the box goes to the graphics card once a
change and only each emote's next picture after that (ChatBox.listed; SPRIGCAST_CHAT_PAINTED=1 pastes them). Only while one is on screen; "animate_emotes" off keeps them still.

Settings: width, height, size, hide_after (seconds, 0 = never), platform_marks, animate_emotes. Style tab (core/style.py):
chat_look (LOOKS: Garden card = bubbles, Clean outline = outlined text and no bubbles, Minimal = no bubbles or
marks and tight lines, Big text = cards at one and a half times the size), font, text_color, bubble_color,
background_color, corners (the bubbles') and custom_look (text, card = the bubbles, font, size, corners, border;
hide: marks).

Platform marks (user 2026-12-06, like their StreamBridge chat): each message starts with its platform's official
logo (Twitch, YouTube, Kick) in its own colour, drawn once per size from app/platform_logos.py's shapes. A platform
without a logo keeps the coloured bar.
"""

from __future__ import annotations

import logging
import math
import os
import re
import threading
import time
import urllib.request
import zlib
from collections import OrderedDict
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np

from sprigcast.chat import PLATFORMS, ChatMessage, readable_colour
from sprigcast.chat.feed import FEED, Line
from sprigcast.core import drawn, painted, style
from sprigcast.core.source import Source, register
from sprigcast.sources.color import parse_color

log = logging.getLogger(__name__)

DEFAULTS = {
    "width": 480,
    "height": 640,
    "font": "segoeui.ttf",
    "size": 26,
    "text_color": "#ffffffff",
    "bubble_color": "#0e1311c8",  # a soft dark bubble behind each message ("#00000000" = none)
    "background_color": "#00000000",  # the whole box ("#00000000" = see-through)
    "hide_after": 0,  # seconds before a message fades away; 0 keeps them
    "platform_marks": True,  # the platform's logo before each message (a coloured bar where it has none)
    "animate_emotes": True,  # animated emotes move (off: their first picture)
    "corners": "round",  # the bubbles'
    "chat_look": "card",
    "custom_look": "",
}
# On-stream looks (user 2026-11-27, redone 2026-12-08 from the Chat Styles sheet, mockup 174): the same chat, many
# ways. Each new look keeps the newest line at the bottom and fades old ones out at the top instead of stopping.
@dataclass(frozen=True)
class Look:
    name: str
    card: str = "dark"  # dark (a soft dark card), none, light (a speech bubble), tag, pixel, post (brass frame)
    marks: bool = True  # the platform's logo
    grow: float = 1.0  # text size, times the Size setting
    outline: bool = False  # a full outline on the words (no card)
    edge: bool = False  # a platform-coloured edge down the card's left side
    name_line: bool = False  # the name on its own line, the message under it
    avatar: bool = False  # the chatter's walker critter beside each message
    divider: bool = False  # a thin line under each message
    full: bool = False  # cards as wide as the box (False: as wide as their words)
    fade: bool = False  # old messages fade out at the top instead of stopping where one won't fit
    shade: bool = False  # a soft dark fade behind the box, darkest on the left
    pixel: bool = False  # the pixel font
    ticker: bool = False  # one line that runs along the box


LOOKS = {
    "big": Look("Big Text", grow=1.5),
    "card": Look("Leaf Bubbles", edge=True, full=True, fade=True),
    "critter": Look("Critter Speech", card="light", name_line=True, avatar=True, full=True, fade=True),
    "lines": Look("Clean Lines", card="none", name_line=True, divider=True, full=True, fade=True, shade=True),
    "minimal": Look("Minimal", card="none"),  # logos too (Dew's sweep 35; the Platform Logos switch still hides them)
    "outline": Look("Clean Outline", card="none", outline=True),
    "pixel": Look("Night Canopy Pixel", card="pixel", full=True, fade=True, pixel=True),
    "post": Look("Village Post", card="post", name_line=True, full=True, fade=True),
    "tags": Look("Name Tags", card="tag", full=True, fade=True),
    "ticker": Look("Ticker", ticker=True),  # (was Bottom Ticker: it can sit at the top too)
}
TILE_ORDER = ("card", "lines", "critter", "tags", "pixel", "post", "ticker", "outline", "minimal")  # the Chat pop-up
FADE_SHARE = 0.16  # how much of the box's top the oldest lines fade out over
TICKER_SLIDE_S = 0.45  # Ticker: how long a new message takes to slide in (then it stands still)
TICKER_FPS = 60
TICKER_HOLD_S = 1.2  # Ticker: a message longer than the bar rests on its first words this long ...
TICKER_READ_PX_S = 120  # ... then glides at this reading pace (px a second at 1080p) to rest on its last word
LEAF = (79, 216, 143, 255)
GOLD = (244, 204, 99, 255)
_LOGOS: dict[tuple[str, int], Any] = {}


def platform_logo(platform: str, side: int):
    """The platform's official logo in its colour, side x side, as a Pillow picture (None: no logo for it, or no
    way to draw one here). Drawn once per platform and size."""
    key = (platform, side)
    if key in _LOGOS:
        return _LOGOS[key]
    logo = None
    try:
        from PIL import Image
        from PySide6.QtCore import QByteArray, QRectF, Qt
        from PySide6.QtGui import QColor, QImage, QPainter
        from PySide6.QtSvg import QSvgRenderer

        from sprigcast.app.platform_logos import LOGOS, TILES

        if platform in LOGOS:
            colour = TILES.get(platform, ("", "#ffffff"))[1]
            if QColor(colour).lightness() < 40:
                colour = "#ffffff"
            image = QImage(side, side, QImage.Format.Format_RGBA8888)
            image.fill(Qt.GlobalColor.transparent)
            p = QPainter(image)
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            if platform == "youtube":  # its play mark is white, not a hole
                p.fillRect(QRectF(side * 0.36, side * 0.33, side * 0.32, side * 0.34), QColor("#ffffff"))
            svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">'
                   f'<path fill="{colour}" d="{LOGOS[platform]}"/></svg>')
            QSvgRenderer(QByteArray(svg.encode())).render(p, QRectF(0, 0, side, side))
            p.end()
            logo = Image.frombytes("RGBA", (side, side), bytes(image.constBits())[: side * side * 4])
    except Exception:  # noqa: BLE001 (no Qt here: the bar is drawn instead)
        log.debug("chat: no %s logo", platform, exc_info=True)
    _LOGOS[key] = logo
    return logo


TWITCH_EMOTE = "https://static-cdn.jtvnw.net/emoticons/v2/{id}/default/dark/2.0"
CHECK_EVERY = 0.2  # seconds between looks at the feed
PAINTED = os.environ.get("SPRIGCAST_CHAT_PAINTED", "") == "1"  # moving emotes painted into the box, as before
ANIMATE_PER_S = 15  # how often moving emotes move on
MOVING_SIDE = 56  # an animated emote's pictures are kept at most this tall...
MOVING_FRAMES = 40  # ...and at most this many of them (a longer one skips pictures evenly)
MOVING_KEEP = 40  # animated emotes kept moving; the ones used longest ago go back to their first picture
MOVING_SHOWN = 30  # moving at once in one box; any more show their first picture
NOTICE_TEXT = (191, 243, 214, 255)
NOTICE_BUBBLE = (29, 52, 40, 220)


# Emote pictures: fetched off the render thread, kept small ---------------------------------------

class Moving:
    """An animated emote: its pictures (RGBA) and how long each shows."""

    def __init__(self, frames: list, seconds: list[float]):
        self.frames = frames
        self.ends: list[float] = []
        total = 0.0
        for s in seconds:
            total += max(0.02, s)
            self.ends.append(total)
        self.total = total
        self.width, self.height = frames[0].width, frames[0].height

    def at(self, now: float):
        """The picture showing at this time (every box and canvas shows the same one)."""
        from bisect import bisect_right

        return self.frames[min(len(self.frames) - 1, bisect_right(self.ends, now % self.total))]


def moving_from(image) -> Moving | None:
    """An opened GIF or WebP -> Moving, or None when it has one picture."""
    count = min(int(getattr(image, "n_frames", 1) or 1), 400)
    if count < 2:
        return None
    step = -(-count // MOVING_FRAMES)
    frames, seconds, waited = [], [], 0.0
    for i in range(count):
        image.seek(i)  # in order: each picture builds on the one before
        waited += float(image.info.get("duration") or 100) / 1000.0
        if i % step == step - 1 or i == count - 1:
            frame = image.convert("RGBA")
            if frame.height > MOVING_SIDE:
                frame = frame.resize((max(1, round(frame.width * MOVING_SIDE / frame.height)), MOVING_SIDE))
            frames.append(frame)
            seconds.append(waited)
            waited = 0.0
    return Moving(frames, seconds) if len(frames) > 1 else None


class _Emotes:
    """url -> RGBA picture (or Moving). Fetches on one helper thread so drawing never waits on the network."""

    LIMIT = 300

    def __init__(self):
        self._lock = threading.Lock()
        self._done: OrderedDict[str, object] = OrderedDict()  # url -> PIL image (or None: failed)
        self._queue: list[str] = []
        self._worker: threading.Thread | None = None
        self.version = 0  # moves when a picture arrives, so chat boxes redraw

    def get(self, url: str):
        with self._lock:
            if url in self._done:
                self._done.move_to_end(url)
                return self._done[url]
            if url not in self._queue:
                self._queue.append(url)
                if self._worker is None or not self._worker.is_alive():
                    self._worker = threading.Thread(target=self._run, name="chat-emotes", daemon=True)
                    self._worker.start()
        return None

    def _run(self) -> None:
        from io import BytesIO

        from PIL import Image

        while True:
            with self._lock:
                if not self._queue:
                    self._worker = None
                    return
                url = self._queue.pop(0)
            try:
                if url.startswith(EMOJI_URL):  # a plain emoji: drawn from the emoji font here, nothing fetched
                    raise _Emoji(url[len(EMOJI_URL):])
                with urllib.request.urlopen(url, timeout=10) as reply:  # noqa: S310 (https emote CDNs only)
                    image = Image.open(BytesIO(reply.read(6_000_000)))
                    picture = moving_from(image)
                    if picture is None:
                        image.seek(0)
                        picture = image.convert("RGBA")
            except _Emoji as emoji:
                picture = emoji_picture(emoji.text)
            except Exception as exc:  # unreachable, not a picture...
                log.debug("emote %s: %s", url, exc)
                picture = None
            with self._lock:
                self._done[url] = picture
                while len(self._done) > self.LIMIT:
                    self._done.popitem(last=False)
                moving = [u for u, p in self._done.items() if isinstance(p, Moving)]
                for old in moving[:-MOVING_KEEP]:  # (oldest used first) back to one picture: memory stays flat
                    self._done[old] = self._done[old].frames[0]
                self.version += 1


EMOTES = _Emotes()
EMOJI_URL = "sprigcast-emoji:"  # = store.emote_wall.EMOJI_URL: a plain emoji, drawn from the system's emoji font


class _Emoji(Exception):
    def __init__(self, text: str):
        super().__init__(text)
        self.text = text


_MOD = "(?:\uFE0F|[\U0001F3FB-\U0001F3FF])*"  # colour variant and skin tones
_ONE = "(?:[\U0001F300-\U0001FAFF]|[\u2600-\u27BF\u2B05-\u2B07\u2934\u2935]\uFE0F|[\u2B50\u2B55\u2764])"
EMOJI = re.compile(f"[\U0001F1E6-\U0001F1FF]{{2}}|{_ONE}{_MOD}(?:\u200D{_ONE}{_MOD})*")  # flags, or one emoji
EMOJI_FONTS = ["Segoe UI Emoji", "Apple Color Emoji", "Noto Color Emoji", "Twemoji", "EmojiOne Color"]
EMOJI_PX = 112


def emoji_picture(text: str):
    """One plain emoji as an RGBA picture from the system's emoji font (Segoe UI Emoji, Apple Color Emoji, Noto
    Color Emoji), or None when this computer has none for it (then it's left out rather than a box)."""
    from PIL import Image
    from PySide6.QtCore import QRectF, Qt
    from PySide6.QtGui import QFont, QFontMetrics, QImage, QPainter

    try:
        font = QFont()
        font.setFamilies(EMOJI_FONTS)
        font.setPixelSize(int(EMOJI_PX * 0.8))
        if not QFontMetrics(font).inFontUcs4(ord(text[0])):
            return None
        image = QImage(EMOJI_PX, EMOJI_PX, QImage.Format.Format_ARGB32_Premultiplied)
        image.fill(0)
        p = QPainter(image)
        try:
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            p.setFont(font)
            p.drawText(QRectF(0, 0, EMOJI_PX, EMOJI_PX), Qt.AlignmentFlag.AlignCenter, text)
        finally:
            p.end()
    except Exception as exc:  # noqa: BLE001 (no Qt font system here)
        log.debug("emoji %r: %s", text, exc)
        return None
    image = image.convertToFormat(QImage.Format.Format_RGBA8888)
    data = bytes(image.constBits())[: image.sizeInBytes()]
    picture = Image.frombuffer("RGBA", (image.width(), image.height()), data, "raw", "RGBA", image.bytesPerLine(), 1)
    flag = "\U0001F1E6" <= text[0] <= "\U0001F1FF"  # (🖤 and ⚫ are black on purpose: only flags are lit)
    return _lit_if_plain(picture) if flag else picture


def _lit_if_plain(picture):
    """A glyph the emoji font has only in black (flags on Windows: Segoe UI Emoji draws their two letters, no flag)
    is drawn light instead, so it reads on a dark chat card (Dew, build 18: near-black flags). Colour emoji as is."""
    rgba = np.asarray(picture)
    drawn = rgba[..., 3] > 32
    if not drawn.any():
        return picture
    rgb = rgba[..., :3][drawn].astype(np.int16)
    if int((rgb.max(axis=1) - rgb.min(axis=1)).max()) > 24 or int(rgb.max()) > 110:
        return picture  # it has colour (or is light already)
    lit = np.empty_like(rgba)
    lit[..., :3] = (0xF2, 0xF7, 0xF3)
    lit[..., 3] = rgba[..., 3]
    from PIL import Image

    return Image.fromarray(lit, "RGBA")


def emote_url(message: ChatMessage, key: str) -> str | None:
    url = message.images.get(key) or (TWITCH_EMOTE.format(id=key) if message.platform == "twitch" else None)
    return url if url and url.startswith("https://") else None


# Laying out and drawing ---------------------------------------------------------------------

def _pieces(message: ChatMessage) -> list[tuple[str, str]]:
    """The message as ("text", words) and ("emote", url) pieces, words split so they can wrap."""
    text, out, at = message.text, [], 0
    for start, end, key in message.emotes:
        if start < at or end >= len(text):
            continue
        out.append(("text", text[at:start]))
        url = emote_url(message, key)
        out.append(("emote", url) if url else ("text", text[start:end + 1]))
        at = end + 1
    out.append(("text", text[at:]))
    pieces: list[tuple[str, str]] = []
    for kind, value in out:
        if kind == "emote":
            pieces.append((kind, value))
            continue
        for word in value.split(" "):
            # (user 2026-12-17 "chat does not show emoji anymore") a plain emoji typed in chat is a picture from
            # the system's emoji font, as an emote is: the card's own fonts (Nunito, the pixel font) have none, and
            # Pillow has no fallback, so it drew a box
            at = 0
            for found in EMOJI.finditer(word):
                if found.start() > at:
                    pieces.append(("text", word[at:found.start()]))
                pieces.append(("emote", EMOJI_URL + found.group()))
                at = found.end()
            if word[at:]:
                pieces.append(("text", word[at:]))
    return pieces


FONTS_DIR = Path(__file__).resolve().parent.parent / "data" / "fonts"
SERIF_FONTS = ("georgiab.ttf", "georgia.ttf", "/System/Library/Fonts/Supplemental/Georgia Bold.ttf",
               "/System/Library/Fonts/Supplemental/Georgia.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSerif-Bold.ttf",
               "/usr/share/fonts/TTF/DejaVuSerif-Bold.ttf", "DejaVuSerif-Bold.ttf")
CRITTERS = Path(__file__).resolve().parent.parent / "store" / "assets" / "critters"
_AVATARS: OrderedDict[tuple, Any] = OrderedDict()
_PICKS: dict[str, Any] = {"checked": -1e9, "stamp": None, "rows": {}, "commons": None}


def _truetype(files, size: int):
    from PIL import ImageFont

    for name in files:
        try:
            return ImageFont.truetype(str(name), size)
        except OSError:
            continue
    return None


def _walker_num(message: ChatMessage) -> tuple[int, bool]:
    """The critter this chatter walks as in Chat Walkers (their pick), or a steady common one for everyone else."""
    now = time.monotonic()
    if now - _PICKS["checked"] > 5.0:  # their file is looked at once every few seconds at most
        _PICKS["checked"] = now
        try:
            from sprigcast import community

            path = community.data_file("chat-walkers.json")
            stamp = path.stat().st_mtime if path is not None and path.exists() else None
            if stamp != _PICKS["stamp"]:
                _PICKS["stamp"], _PICKS["rows"] = stamp, dict(community.load_json(path).get("picks") or {})
        except Exception:  # noqa: BLE001 (no picks: everyone gets a steady one)
            log.debug("chat: walker picks not read", exc_info=True)
    row = _PICKS["rows"].get(f"{message.platform}:{message.user_id or message.user.lower()}")
    if row:
        return int(row.get("num", 1) or 1), bool(row.get("g", False))
    if _PICKS["commons"] is None:
        import json

        try:
            rows = json.loads((CRITTERS / "village.json").read_text("utf-8"))
            _PICKS["commons"] = [(int(r[0]), str(r[1])) for r in rows if r[2] == "common"] or \
                [(int(r[0]), str(r[1])) for r in rows]
        except (OSError, ValueError, IndexError):
            _PICKS["commons"] = []
    commons = _PICKS["commons"]
    if not commons:
        return 0, False
    return commons[zlib.crc32(message.user.lower().encode()) % len(commons)][0], False


def _critter_file(num: int, glimmer: bool) -> Path | None:
    import json

    if "names" not in _PICKS:
        try:
            _PICKS["names"] = {int(r[0]): str(r[1]) for r in json.loads((CRITTERS / "village.json").read_text("utf-8"))}
        except (OSError, ValueError, IndexError):
            _PICKS["names"] = {}
    name = _PICKS["names"].get(num)
    if not name:
        return None
    for path in (CRITTERS / f"{name.lower()}{'-glimmer' if glimmer else ''}.webp", CRITTERS / f"{name.lower()}.webp"):
        if path.exists():
            return path
    return None


def _profile_picture(message: ChatMessage):
    """(user 2026-12-11 "chat does not pull the viewer profile pictures") the chatter's own profile picture as a PIL
    picture once read (core/avatars.py: Twitch from Helix, YouTube and Kick from what their chat sends), else None:
    asked for once a chatter a run, on a helper, while the critter stands in."""
    from sprigcast.core import avatars

    if not (message.user_id or message.user):
        return None
    picture = avatars.ready(message)
    if picture is None:
        avatars.want(message)
        return None
    from PIL import Image
    from PySide6.QtGui import QImage

    image = picture.convertToFormat(QImage.Format.Format_RGBA8888)
    return Image.frombuffer("RGBA", (image.width(), image.height()), bytes(image.constBits()), "raw", "RGBA",
                            image.bytesPerLine(), 1).copy()


def avatar(message: ChatMessage, side: int, ring: tuple, u: float, own: bool = True):
    """Critter Speech: the chatter's profile picture (own, once read) or their walker critter, in a circle with their
    platform's colour round it. Kept small."""
    from PIL import Image, ImageDraw

    face = _profile_picture(message) if own else None
    if face is not None:
        key = ("face", message.platform, (message.user_id or message.user).lower(), side, ring)
        if key in _AVATARS:
            _AVATARS.move_to_end(key)
            return _AVATARS[key]
        return _ring(face, key, side, ring, u)
    num, glimmer = _walker_num(message)
    key = (num, glimmer, side, ring)
    if key in _AVATARS:
        _AVATARS.move_to_end(key)
        return _AVATARS[key]
    big = side * 3  # drawn three times the size, then shrunk: smooth edges
    out = Image.new("RGBA", (big, big), (0, 0, 0, 0))
    disc = Image.new("L", (big, big), 0)
    ImageDraw.Draw(disc).ellipse((0, 0, big - 1, big - 1), fill=255)
    out.paste((29, 43, 36, 255), mask=disc)
    path = _critter_file(num, glimmer)
    if path is not None:
        try:
            art = Image.open(path).convert("RGBA")
            box = art.getbbox() or (0, 0, art.width, art.height)  # the critter itself, not its empty margin
            art = art.crop(box)
            room = big * 0.72  # inside the ring, centred, whole
            scale = room / max(art.width, art.height)
            art = art.resize((max(1, round(art.width * scale)), max(1, round(art.height * scale))), Image.LANCZOS)
            layer = Image.new("RGBA", (big, big), (0, 0, 0, 0))
            layer.alpha_composite(art, ((big - art.width) // 2, (big - art.height) // 2))
            from PIL import ImageChops

            layer.putalpha(ImageChops.multiply(layer.getchannel("A"), disc))
            out.alpha_composite(layer)
        except OSError:
            log.debug("chat: critter art %s not read", path)
    return _finish(out, key, side, ring, u)


def _ring(face, key, side: int, ring: tuple, u: float):
    """A profile picture cut to the circle."""
    from PIL import Image, ImageChops, ImageDraw

    big = side * 3
    disc = Image.new("L", (big, big), 0)
    ImageDraw.Draw(disc).ellipse((0, 0, big - 1, big - 1), fill=255)
    out = Image.new("RGBA", (big, big), (29, 43, 36, 255))
    out.putalpha(disc)
    layer = face.convert("RGBA").resize((big, big), Image.LANCZOS)
    layer.putalpha(ImageChops.multiply(layer.getchannel("A"), disc))
    out.alpha_composite(layer)
    return _finish(out, key, side, ring, u)


def _finish(out, key, side: int, ring: tuple, u: float):
    from PIL import Image, ImageDraw

    big = out.width
    width = max(3, round(2 * u * 3))
    # The ring's outer edge on the picture's own edge (PIL draws the width inward from the box): nothing of the
    # picture shows outside it (user 2026-12-11: "sticking out at the bottom")
    ImageDraw.Draw(out).ellipse((0, 0, big - 1, big - 1), outline=ring, width=width)
    picture = out.resize((side, side), Image.LANCZOS)
    _AVATARS[key] = picture
    while len(_AVATARS) > 200:
        _AVATARS.popitem(last=False)
    return picture


class ChatBox:
    """Draws chat lines into a width x height RGBA picture, newest at the bottom (or along one line: Bottom Ticker)."""

    PAD, GAP, PX, PY = 14, 8, 12, 7  # outer padding, space between messages, bubble padding

    def __init__(self, settings: dict[str, Any]):
        from sprigcast.sources.text import load_font

        get = lambda key: settings.get(key, DEFAULTS[key])  # noqa: E731
        self.edge = str(settings.get("ticker_edge") or "bottom")  # a Ticker's canvas edge (Collection.fit_tickers)
        self._ticker_newest: int | None = None  # the Ticker's newest message last drawn
        self._ticker_fade: tuple = (0, None)  # how wide the Ticker's fade under its CHAT tab is, and its colour
        self.look_key = str(get("chat_look")) if str(get("chat_look")) in LOOKS else "card"
        L = self.look = LOOKS[self.look_key]
        self.new = L.full or L.ticker  # one of the 2026-12-08 looks (Big Text, Minimal, Clean Outline are the old ones)
        bubbles = L.card != "none"
        if not bubbles and not self.new:  # no card: the lines sit closer, still clear of the box's edges
            self.GAP, self.PX, self.PY = 4, 4, 2
        self.width = max(120, int(get("width")))
        self.height = max(24 if L.ticker else 80, int(get("height")))  # a ticker is one short line
        look = style.resolve({"text_color": get("text_color"), "card_color": get("bubble_color"),
                              "corners": get("corners"), "custom_look": get("custom_look")},
                             {"text_color": DEFAULTS["text_color"], "card_color": DEFAULTS["bubble_color"]})
        self.size = max(10, round(int(get("size")) * look.scale * L.grow))
        u = self.u = self.size / 16  # the mockup's pixels, at this text size
        font_file = str(get("font"))
        if look.font:  # a custom look's font: its Windows file, when it's one SprigCast knows
            font_file = style.FONT_FILES.get(look.font.lower(), font_file) or font_file
        own_font = font_file != DEFAULTS["font"]
        self.text_size = self.size
        if L.pixel and not own_font:
            self.text_size = max(8, round(self.size * 0.62))
            self.font = self.bold = load_font(str(FONTS_DIR / "PressStart2P-Regular.ttf"), self.text_size)
        elif not own_font:  # the app's own Nunito, the same on all three systems (every look: Dew's sweep 36)
            self.font = load_font(str(FONTS_DIR / "Nunito-Bold.ttf"), self.size)
            self.bold = load_font(str(FONTS_DIR / "Nunito-Black.ttf"), self.size)
        else:
            self.font = load_font(font_file, self.size)
            bold_name = font_file.replace(".ttf", "b.ttf") if font_file.endswith(".ttf") else ""
            self.bold = load_font(bold_name, self.size) if bold_name else self.font
        self.name_font, self.name_size = self.bold, self.text_size
        if L.card == "post" and not own_font:  # Village Post: Georgia names, like the card look
            self.name_size = round(self.size * 1.06)
            self.name_font = _truetype(SERIF_FONTS, self.name_size) or self.bold
        small_size = max(8, round(self.text_size * (0.7 if L.pixel else 0.75)))
        self.small_size = small_size
        self.small = load_font(str(FONTS_DIR / ("PressStart2P-Regular.ttf" if L.pixel else "Nunito-Black.ttf")),
                               small_size) if not own_font else load_font(font_file, small_size)
        own_text = parse_color(look.text) != parse_color(DEFAULTS["text_color"])
        own_card = parse_color(look.card) != parse_color(DEFAULTS["bubble_color"])
        self.colour = parse_color(look.text)
        if not own_text:
            self.colour = {"light": (29, 38, 34, 255), "pixel": (232, 255, 233, 255),
                           "post": (239, 231, 210, 255)}.get(L.card, self.colour)
        self.bubble = parse_color(look.card) if bubbles else (0, 0, 0, 0)
        if self.new and bubbles and not own_card:
            self.bubble = {"dark": (18, 26, 22, 230), "tag": (18, 26, 22, 235), "light": (244, 243, 238, 255),
                           "pixel": (11, 20, 16, 255), "post": (24, 33, 23, 242)}[L.card]
        self.background = self._colour(get("background_color"), (0, 0, 0, 0))
        self.marks = bool(get("platform_marks")) and look.shows("marks") and L.marks
        self.edges = bool(get("platform_marks")) and L.edge  # Platform Colors off: no coloured edge either
        self.animate = bool(get("animate_emotes"))
        self._still = None  # the box without its moving emotes, for the engine (listed())
        self._emote_art: dict[tuple, tuple] = {}  # ...and the emotes' pictures at the size they show
        self.scene: tuple | None = None  # (the picture without its moving emotes, as an array too, where they go)
        # Without a card the text needs its own edge to read over a game: a full outline, or a soft one
        self.stroke = (max(2, round(self.size / 11)), (0, 0, 0, 235)) if L.outline else \
            ((max(1, round(self.size / 20)), (0, 0, 0, 150)) if not bubbles else (0, None))
        self.radius = 14.0 if look.corners != "square" else 3.0
        if self.new:
            self.radius = {"dark": 14 * u, "tag": 12 * u, "light": 20 * u, "post": 12 * u, "pixel": 0.0}.get(L.card,
                                                                                                         14 * u)
            if look.corners == "square" and L.card in ("dark", "tag"):
                self.radius = 3.0
        if look.radius is not None:
            self.radius = look.radius
        self.leaf = look.corners == "leaf"
        self.border = (round(look.border_width), parse_color(look.border_color)) if look.border_width and bubbles \
            else None
        self.line_h = round(self.size * 1.32) if not L.pixel else round(self.text_size * 1.9)
        self.logo_side = max(10, round(self.size * (0.8 if L.pixel else 0.95)))
        self.space = self.font.getlength(" ") * (0.5 if L.pixel and not own_font else 1)
        if self.new:  # the mockup's paddings, grown with the text
            self.PAD = round(14 * u)
            self.GAP = round(8 * u)
            self.PX, self.PY = {"dark": (12, 9), "tag": (12, 9), "light": (14, 8), "pixel": (12, 10),
                                "post": (16, 11), "none": (2, 5)}.get(L.card, (12, 9))
            self.PX, self.PY = round(self.PX * u), round(self.PY * u)
        self.tag_h = round(21 * u) if L.card == "tag" else 0
        self.avatar_side = round(40 * u) if L.avatar else 0
        self.edge_w = max(2, round(3 * u)) if self.edges else 0
        self._shade = None

    # Shapes ---------------------------------------------------------------------------------------

    def _shape(self, w: int, h: int):
        """The card's shape as a mask: round, square or leaf (big top-left and bottom-right corners)."""
        from PIL import Image, ImageChops, ImageDraw

        r = max(0, min(round(self.radius), h // 2, w // 2))
        if not self.leaf or r < 2:
            mask = Image.new("L", (w, h), 0)
            ImageDraw.Draw(mask).rounded_rectangle((0, 0, w - 1, h - 1), radius=r, fill=255)
            return mask
        big, small = Image.new("L", (w, h), 0), Image.new("L", (w, h), 0)
        ImageDraw.Draw(big).rounded_rectangle((0, 0, w - 1, h - 1), radius=min(r * 3 // 2, h // 2), fill=255,
                                              corners=(True, False, True, False))
        ImageDraw.Draw(small).rounded_rectangle((0, 0, w - 1, h - 1), radius=max(2, r // 4), fill=255,
                                                corners=(False, True, False, True))
        return ImageChops.darker(big, small)

    @staticmethod
    def _ring(mask, width: int):
        """The inside edge of a shape, `width` pixels thick."""
        from PIL import ImageChops, ImageFilter, ImageOps

        pad = width + 1  # (the edges of the picture count as outside, so the straight sides get a border too)
        inner = ImageOps.expand(mask, border=pad, fill=0).filter(ImageFilter.MinFilter(2 * width + 1))
        return ImageChops.subtract(mask, inner.crop((pad, pad, pad + mask.width, pad + mask.height)))

    def _bubble(self, image, draw, box, h: float, fill) -> None:
        """One message's bubble: round, square or leaf (big top-left and bottom-right corners)."""
        r = max(0, min(round(self.radius), int(h // 2)))
        width, colour = self.border if self.border else (0, None)
        if not self.leaf or r < 2:
            draw.rounded_rectangle(box, radius=r, fill=fill if fill[3] else None, outline=colour, width=width)
            return
        x0, y0, x1, y1 = (round(v) for v in box)
        mask = self._shape(max(1, x1 - x0 + 1), max(1, y1 - y0 + 1))  # one shape: a see-through fill stays even
        if fill[3]:
            image.alpha_composite(_layer(fill, mask), (x0, y0))
        if width:
            image.alpha_composite(_layer(colour, self._ring(mask, width)), (x0, y0))

    def _card(self, image, draw, shadow, box, message: ChatMessage, first: bool) -> None:
        """A new look's card for one message, with its edge, frame or puffs."""
        from PIL import Image, ImageDraw

        L, u = self.look, self.u
        x0, y0, x1, y1 = (round(v) for v in box)
        w, h = max(1, x1 - x0), max(1, y1 - y0)
        platform = parse_color(PLATFORMS.get(message.platform, ("", "#4fd88f"))[1] + "ff")
        if L.card == "pixel":
            drop = max(2, round(4 * u))
            draw.rectangle((x0 + drop, y0 + drop, x1 + drop, y1 + drop), fill=(0, 0, 0, 255))
            draw.rectangle((x0, y0, x1, y1), fill=self.bubble, outline=(46, 90, 67, 255), width=max(2, round(3 * u)))
            inset = max(2, round(3 * u)) + max(1, round(2 * u))
            draw.rectangle((x0 + inset, y0 + inset, x1 - inset, y1 - inset), outline=(79, 216, 143, 85),
                           width=max(1, round(2 * u)))
            if first:
                draw.rectangle((x0, y0, x1, y1), outline=GOLD[:3] + (200,), width=max(2, round(3 * u)))
            return
        mask = self._shape(w, h)
        shadow.paste(255, (x0, y0 + round(4 * u)), mask)
        fill = self.bubble
        if first and L.card in ("dark", "tag"):
            fill = (42, 37, 18, 235)
        if L.card == "post":  # brass-framed note: warm on the left, canopy green on the right
            ramp = Image.linear_gradient("L").rotate(90).resize((w, h))
            warm = Image.new("RGBA", (w, h), (48, 39, 25, 242))
            card = Image.composite(Image.new("RGBA", (w, h), (16, 27, 21, 242)), warm, ramp)
            card.putalpha(Image.composite(card.getchannel("A"), Image.new("L", (w, h), 0), mask))
            image.alpha_composite(card, (x0, y0))
            brass = (139, 113, 58, 255)
            image.alpha_composite(_layer(brass, self._ring(mask, max(2, round(2 * u)))), (x0, y0))
            inset = max(2, round(2 * u)) + max(2, round(3 * u))
            if w > 2 * inset and h > 2 * inset:
                inner = Image.new("L", (w - 2 * inset, h - 2 * inset), 0)
                ImageDraw.Draw(inner).rounded_rectangle((0, 0, inner.width - 1, inner.height - 1),
                                                        radius=max(1, round(self.radius) - inset), fill=255)
                image.alpha_composite(_layer((139, 113, 58, 153), self._ring(inner, max(1, round(u)))),
                                      (x0 + inset, y0 + inset))
            dot = max(3, round(6 * u))
            for cx in (x0 + round(8 * u), x1 - round(8 * u) - dot):
                draw.ellipse((cx, y0 + round(8 * u), cx + dot, y0 + round(8 * u) + dot), fill=(216, 178, 76, 255))
            return
        image.alpha_composite(_layer(fill, mask), (x0, y0))
        if L.card == "light":  # two little cloud puffs float from the critter up to the bubble
            foot = round(self._critter_foot(y0, y1))
            for d, dx, dy in ((12, -9, 2), (6, -17, -1)):
                side, px, py = round(d * u), x0 + round(dx * u), foot - round(dy * u) - round(d * u)
                draw.ellipse((px, py, px + side, py + side), fill=fill)
                shadow.paste(255, (px, py + round(3 * u), px + side, py + side + round(3 * u)))
            return
        edge = GOLD[:3] + (153,) if first else (255, 255, 255, 23 if L.card == "dark" else 28)
        if self.border:
            edge = self.border[1]
        image.alpha_composite(_layer(edge, self._ring(mask, self.border[0] if self.border else max(1, round(u)))),
                              (x0, y0))
        if self.edge_w:
            from PIL import ImageChops

            strip = Image.new("L", (w, h), 0)
            ImageDraw.Draw(strip).rectangle((0, 0, self.edge_w - 1, h), fill=255)
            image.alpha_composite(_layer(GOLD if first else platform, ImageChops.multiply(mask, strip)), (x0, y0))

    def _critter_foot(self, top: float, bottom: float) -> float:
        """Critter Speech: the bottom of a message's critter, beside its bubble's middle (at its foot when short)."""
        return min(bottom, (top + bottom) / 2 + self.avatar_side / 2)

    def _tag(self, image, draw, shadow, x: int, y: int, message: ChatMessage) -> None:
        """Name Tags: the platform-coloured tag with the logo and name, sitting on the card's top edge."""
        u = self.u
        colour = parse_color(PLATFORMS.get(message.platform, ("", "#4fd88f"))[1] + "ff")
        text = (7, 19, 13, 255) if message.platform == "kick" else (255, 255, 255, 255)
        disc = round(17 * u)
        w = round(3 * u) + disc + round(6 * u) + round(self.small.getlength(message.user)) + round(10 * u)
        h = self.tag_h
        shadow.paste(255, (x, y + round(3 * u), x + w, y + h + round(3 * u)))
        draw.rounded_rectangle((x, y, x + w, y + h), radius=h // 2, fill=colour)
        dx, dy = x + round(3 * u), y + (h - disc) // 2
        draw.ellipse((dx, dy, dx + disc, dy + disc), fill=(0, 0, 0, 80))
        logo = platform_logo(message.platform, max(8, round(disc * 0.7))) if self.marks else None
        if logo is not None:
            image.alpha_composite(logo, (dx + (disc - logo.width) // 2, dy + (disc - logo.height) // 2))
        draw.text((dx + disc + round(6 * u), y + h / 2), message.user, font=self.small, fill=text, anchor="lm")

    @staticmethod
    def _colour(value, fallback):
        try:
            return parse_color(str(value))
        except ValueError:
            return fallback

    # Words ----------------------------------------------------------------------------------------

    def _name_colour(self, message: ChatMessage):
        L = self.look
        if L.card == "post" and self.new:
            return (224, 196, 126, 255)
        if L.card == "light":  # the platform's colour, deep enough to read on the pale bubble
            r, g, b, _a = parse_color(PLATFORMS.get(message.platform, ("", "#3f8f62"))[1] + "ff")
            return (round(r * 0.62), round(g * 0.62), round(b * 0.62), 255)
        return parse_color(readable_colour(message.color, message.user) + "ff")

    def _head(self, message: ChatMessage) -> list[tuple[str, str, object, float]]:
        """The logo, a First Chat chip and the name."""
        runs: list[tuple[str, str, object, float]] = []
        if self.marks and platform_logo(message.platform, self.logo_side) is not None:
            runs.append(("logo", message.platform, None, float(self.logo_side)))
        if self.new and "first" in message.badges:
            runs.append(("chip", "First Chat", None, self.small.getlength("First Chat") + 12 * self.u))
        runs.append(("name", message.user + (":" if self.look.pixel else ""), self._name_colour(message),
                     self.name_font.getlength(message.user + (":" if self.look.pixel else ""))))
        return runs

    def _body(self, message: ChatMessage, colour) -> list[tuple[str, str, object, float]]:
        runs = []
        wide = {message.images.get(key): ratio for key, ratio in message.ratios.items()}
        for kind, value in _pieces(message):
            if kind == "emote":
                # As wide as it will be drawn: a wide emote taken as square pushed the words after it out of the
                # bubble. Its picture says once it's here; until then, what its list said (chat/extra_emotes.py).
                picture = EMOTES.get(value)
                ratio = picture.width / max(1, picture.height) if picture is not None else wide.get(value, 1.0)
                runs.append(("emote", value, None, float(max(1, round((self.line_h - 2) * ratio)))))
            else:
                runs.append(("text", value, colour, self.font.getlength(value)))
        return runs

    def _text_colour(self, message: ChatMessage):
        if message.notice:
            return {"none": (191, 216, 203, 255), "light": (244, 243, 238, 255), "pixel": (255, 216, 102, 255),
                    "post": (224, 196, 126, 255), "tag": (242, 247, 243, 255)}.get(self.look.card, NOTICE_TEXT) \
                if self.new else NOTICE_TEXT
        return self._name_colour(message) if message.action else self.colour

    def _gap(self, before) -> float:
        return self.space * (1.6 if before[0] == "name" else 1)

    def _flow(self, runs: list, inner: float, lines: list[list] | None = None) -> list[list]:
        """Runs into lines no wider than `inner`."""
        lines = lines if lines is not None else [[]]
        used = sum(r[3] for r in lines[-1]) + sum(self._gap(r) for r in lines[-1][:-1])
        for run in runs:
            width = run[3]
            gap = self._gap(lines[-1][-1]) if lines[-1] else 0
            if lines[-1] and used + gap + width > inner:
                lines.append([])
                used, gap = 0.0, 0
            if width > inner and run[0] == "text":  # one very long word: cut it to fit
                text = run[1]
                while text and self.font.getlength(text + "…") > inner:
                    text = text[:-1]
                run = ("text", text + "…", run[2], self.font.getlength(text + "…"))
                width = run[3]
            lines[-1].append(run)
            used += gap + width
        return lines

    def _wrap(self, message: ChatMessage, inner: float) -> list[list[tuple[str, str, object, float]]]:
        """Lines of (kind, value, colour/font, width) runs. The name leads the first line (or has its own)."""
        colour = self._text_colour(message)
        if message.notice:
            return self._flow(self._body(message, colour), inner)
        if self.look.card == "tag" and self.new:  # the name is on the tag; a First Chat chip leads the words
            head = [r for r in self._head(message) if r[0] == "chip"]
            return self._flow(head + self._body(message, colour), inner)
        head = self._head(message)
        if self.look.name_line:
            return self._flow(self._body(message, colour), inner, [head, []]) if message.text.strip() else [head]
        return self._flow(head + self._body(message, colour), inner)

    def _runs_at(self, image, draw, ln: list, tx: float, ty: float, placed: list, ticker: bool = False) -> None:
        """Draws one line of runs from (tx, ty)."""
        for i, (kind, value, colour, width) in enumerate(ln):
            if i:
                tx += self._gap(ln[i - 1])
            if kind == "logo":
                logo = platform_logo(value, self.logo_side)
                if logo is not None:
                    image.alpha_composite(logo, (round(tx), round(ty + (self.line_h - width) / 2)))
            elif kind == "chip":
                u, h = self.u, round(self.small_size * 1.45)
                y = round(ty + (self.line_h - h) / 2)
                fill, text = ((244, 204, 99, 255), (58, 42, 0, 255)) if self.look.card == "light" else \
                    ((244, 204, 99, 60), GOLD)
                draw.rounded_rectangle((round(tx), y, round(tx + width), y + h),
                                       radius=0 if self.look.pixel else round(6 * u), fill=fill)
                draw.text((tx + width / 2, y + h / 2), value, font=self.small, fill=text, anchor="mm")
            elif kind == "emote":
                picture = EMOTES.get(value)
                if picture is not None:
                    side = self.line_h - 2
                    width = max(1, round(side * picture.width / max(1, picture.height)))
                    if isinstance(picture, Moving) and self.animate and not ticker and len(placed) < MOVING_SHOWN:
                        placed.append((picture, round(tx), round(ty + 1), width, side))  # pasted by frame()
                    else:
                        still = picture.frames[0] if isinstance(picture, Moving) else picture
                        image.alpha_composite(still.resize((width, side)), (round(tx), round(ty + 1)))
                else:
                    width = self.line_h
            else:
                font = self.name_font if kind == "name" else self.font
                size = self.name_size if kind == "name" else self.text_size
                width_px, edge = self.stroke
                draw.text((tx, ty + self._ink_top(font, size)), value, font=font, fill=colour,
                          stroke_width=width_px, stroke_fill=edge)
            tx += width

    def _ink_top(self, font, size: int) -> float:
        """Where in a line its words start so their capitals sit in the line's middle, whatever the font: Nunito
        sat low and the pixel font high (user 2026-12-08, 0.6 test build 2: "make sure they are centered")."""
        cache = self.__dict__.setdefault("_ink", {})
        key = (id(font), size)
        if key not in cache:
            try:
                top, bottom = font.getbbox("H", anchor="la")[1::2]
                cache[key] = self.line_h / 2 - (top + bottom) / 2 + size * 0.04  # (a hair low for descenders)
            except Exception:  # noqa: BLE001 (a font Pillow can't measure: the old place)
                cache[key] = (self.line_h - size) * 0.35
        return cache[key]

    # Drawing --------------------------------------------------------------------------------------

    @property
    def moving(self) -> bool:
        """Does the picture drawn last move (moving emotes, or a ticker with more than fits)?"""
        if self.scene and self.scene[0] == "ticker":  # only while a new message slides in (and its last step)
            _v0, _v1, slide, hold, glide = self.scene[7]
            return bool(self.scene[6]) and time.monotonic() - self.scene[6] < slide + hold + glide + 2.0 / TICKER_FPS
        return bool(self.scene and self.scene[2])

    @property
    def fps(self) -> float:
        return TICKER_FPS if self.look.ticker else ANIMATE_PER_S

    def _fade_ramp(self, zone: int) -> np.ndarray:
        ramp = self.__dict__.get("_ramp")
        if ramp is None or ramp.shape[1] != zone:
            ramp = self.__dict__["_ramp"] = (np.linspace(0.0, 1.0, zone, dtype=np.float32) ** 1.5)[None, :, None]
        return ramp

    def _fade(self, pixels: np.ndarray) -> None:
        zone = max(1, round(self.height * FADE_SHARE))
        ramp = np.linspace(0.0, 1.0, zone, dtype=np.float32)[:, None]
        pixels[:zone, :, 3] = (pixels[:zone, :, 3] * ramp).astype(np.uint8)

    def frame(self, now: float) -> np.ndarray:
        """The picture drawn last, as it is at `now`: its moving emotes moved on, or the ticker run along. A copy and
        a few small pastes."""
        if self.scene[0] == "ticker":
            _kind, bar, band, (x0, y0), win, shift, started, (v0, v1, slide, hold, glide) = self.scene
            out = bar.copy()
            t = now - started if started else 1e9
            if t < slide:  # sliding in, eased out: quick, then settling
                at = v1 - round((v1 - v0) * (1.0 - t / slide) ** 3)
            elif t < slide + hold:  # a long one rests on its first words
                at = v1
            elif t < slide + hold + glide:  # then glides through, eased in and out, to its last word
                p = (t - slide - hold) / glide
                at = v1 + round((shift - v1) * p * p * (3 - 2 * p))
            else:
                at = shift
            out[y0:y0 + band.shape[0], x0:x0 + win] = band[:, at:at + win]
            zone, fill = self._ticker_fade
            if zone > 1:  # older messages fade into the bar's colour as they reach the CHAT tab
                part = out[y0:y0 + band.shape[0], x0:x0 + zone, :3].astype(np.float32)
                keep = self._fade_ramp(zone)
                out[y0:y0 + band.shape[0], x0:x0 + zone, :3] = (part * keep + fill * (1.0 - keep)).astype(np.uint8)
            return out
        image, pixels, placed = self.scene
        out = pixels.copy()
        for picture, x, y, w, h in placed:
            x1, y1 = min(self.width, x + w), min(self.height, y + h)
            if x < 0 or y < 0 or x1 <= x or y1 <= y:
                continue
            patch = image.crop((x, y, x + w, y + h))
            patch.alpha_composite(picture.at(now).resize((w, h)))
            out[y:y1, x:x1] = self._faded(np.asarray(patch, dtype=np.uint8), y)[:y1 - y, :x1 - x]
        return out

    def _faded(self, patch: np.ndarray, y: int) -> np.ndarray:
        """A bit of the box from row y down, faded as _fade() fades the box there. (The box was faded a second time
        with it, so the oldest words went darker whenever an emote moved up there.)"""
        zone = max(1, round(self.height * FADE_SHARE)) if self.look.fade else 0
        if y >= zone:
            return patch
        patch = patch.copy()
        ramp = np.minimum(1.0, np.arange(y, y + len(patch), dtype=np.float32) / max(1, zone - 1))[:, None]
        patch[:, :, 3] = (patch[:, :, 3] * ramp).astype(np.uint8)
        return patch

    def listed(self, now: float):
        """frame(now) with moving emotes as a list the engine draws (core/drawn.py): the box goes to the graphics
        card once a message, and each emote only when it moves on. (The whole box was copied and sent 15 times a
        second for one small emote.) None while nothing in it moves."""
        if not self.scene or self.scene[0] == "ticker" or not self.scene[2]:
            return None
        image, pixels, placed = self.scene
        zone = max(1, round(self.height * FADE_SHARE)) if self.look.fade else 0
        placed = [(p, x, y, w, h) for p, x, y, w, h in placed if x >= 0 and y >= 0 and x < self.width and y < self.height]
        if self._still is None:
            still = pixels.copy()
            for _p, x, y, w, h in placed:
                if y < zone:  # (it fades together with the card behind it: that bit is painted for each picture)
                    still[y:y + h, x:x + w] = 0
            self._still = _qimage(still)
            here = {id(p) for p, *_box in placed}
            self._emote_art = {key: art for key, art in self._emote_art.items() if key[0] in here}
        d = drawn.Drawn(self.width, self.height)
        d.clip(0, 0, self.width, self.height)
        d.image(f"box:{self._still.cacheKey()}", self._still, 0, 0, self.width, self.height)
        for picture, x, y, w, h in placed:
            shown = picture.at(now)
            key = (id(picture), id(shown), w, h, (x, y) if y < zone else None)
            kept = self._emote_art.get(key)
            if kept is None:
                small = shown.resize((w, h))
                if y < zone:
                    patch = image.crop((x, y, x + w, y + h))
                    patch.alpha_composite(small)
                    small = self._faded(np.asarray(patch, dtype=np.uint8), y)
                kept = self._emote_art[key] = (picture, _qimage(np.asarray(small, dtype=np.uint8)))
            d.image(f"emote:{kept[1].cacheKey()}", kept[1], x, y, w, h)
        return d

    def _base(self):
        from PIL import Image

        if not (self.look.shade and self.background[3] == 0):
            if self.background[3] == 0 or self.look.pixel or self.radius <= 3.0:
                return Image.new("RGBA", (self.width, self.height), self.background)
            # (Dew's sweep 51) the plate behind the box rounded like the cards on it, not a hard-edged block
            from PIL import ImageDraw

            plate = Image.new("RGBA", (self.width, self.height), (0, 0, 0, 0))
            r = max(1, min(round(self.radius * 1.2), self.width // 2, self.height // 2))
            ImageDraw.Draw(plate).rounded_rectangle((0, 0, self.width - 1, self.height - 1), radius=r,
                                                    fill=tuple(self.background))
            return plate
        if self._shade is None:  # Clean Lines: a soft dark fade, darkest on the left, gone on the right
            x = np.linspace(0.0, 1.0, self.width, dtype=np.float32)
            alpha = np.where(x < 0.75, 217 - (217 - 128) * x / 0.75, 128 * (1 - (x - 0.75) / 0.25))
            pixels = np.zeros((self.height, self.width, 4), np.uint8)
            pixels[..., :3] = (10, 14, 12)
            pixels[..., 3] = alpha.clip(0, 255).astype(np.uint8)[None, :]
            self._shade = Image.fromarray(pixels, "RGBA")
        return self._shade.copy()

    def draw(self, lines: list[Line], now: float | None = None) -> np.ndarray:
        from PIL import Image, ImageDraw, ImageFilter

        if self.look.ticker:
            return self._draw_ticker(lines, now)
        L, u = self.look, self.u
        placed: list[tuple] = []
        image = self._base()
        draw = ImageDraw.Draw(image, "RGBA")
        shadow = Image.new("L", (self.width, self.height), 0) if self.new and L.card in ("dark", "tag", "light",
                                                                                          "post") else None
        cards = Image.new("RGBA", (self.width, self.height), (0, 0, 0, 0)) if shadow is not None else image
        card_draw = ImageDraw.Draw(cards, "RGBA")
        left = self.PAD + (self.avatar_side + round(20 * u) if L.avatar else 0) + (6 if self.marks and not self.new
                                                                                 else 0)
        right_full = self.width - self.PAD
        inner = right_full - left - 2 * self.PX - self.edge_w
        texts: list[tuple] = []  # (runs, x, y, centred width): drawn after every card, over their shadows
        y = self.height - self.PAD
        cut = False
        for line in reversed(lines):
            if y <= self.PAD:
                break
            message = line.message
            first = "first" in message.badges and not message.notice
            wrapped = self._wrap(message, right_full - self.PAD - round(24 * u) if message.notice and self.new
                                 else inner)
            if message.notice and self.new:
                event_h = len(wrapped) * self.line_h + round(8 * u)
                top = y - event_h
                cut = top < self.PAD
                self._event(cards, card_draw, wrapped, top, event_h, texts)
                y = top - self.GAP
                if cut:
                    break
                continue
            # the tag sits half over the card's top, and the words start under it: room for all of it (Dew, 0.6
            # test build 2: the words sat on the card's bottom edge)
            lift = self.tag_h + round(3 * u) if self.tag_h and not message.notice else 0
            h = len(wrapped) * self.line_h + 2 * self.PY + lift
            # The top message that doesn't fit whole is drawn cut at the box's top edge, as chat scrolls (main
            # #1363, user 2026-12-08 "lost its top half mid-stream"); looks that fade at the top fade it as well.
            cut = y - h < self.PAD
            top = y - h
            card_top = top + self.tag_h // 2 if lift else top
            x0 = left
            widest = max(sum(r[3] for r in ln) + sum(self._gap(r) for r in ln[:-1]) for ln in wrapped)
            right = right_full if L.full else min(right_full, x0 + widest + 2 * self.PX)
            if self.new and L.card != "none":
                self._card(cards, card_draw, shadow, (x0, card_top, right, y), message, first)
            elif self.new and L.divider:
                card_draw.line((x0, y, right, y), fill=(255, 255, 255, 20), width=max(1, round(u)))
            else:
                bubble = NOTICE_BUBBLE if message.notice and self.bubble[3] else self.bubble
                if bubble[3] or self.border:
                    self._bubble(image, draw, (x0, top, right, y), h, bubble)
                if self.marks and not message.notice and platform_logo(message.platform, self.logo_side) is None \
                        and message.platform in PLATFORMS:
                    mark = parse_color(PLATFORMS[message.platform][1] + "ff")
                    draw.rounded_rectangle((self.PAD, top + 3, self.PAD + 3, y - 3), radius=2, fill=mark)
            if self.tag_h and not message.notice:
                self._tag(cards, card_draw, shadow, x0 + round(12 * u), top + round(3 * u), message)
            if L.avatar and not message.notice:
                side = self.avatar_side
                ring = parse_color(PLATFORMS.get(message.platform, ("", "#4fd88f"))[1] + "ff")
                # beside the bubble's middle (user 2026-12-08: it sat low beside tall bubbles)
                cards.alpha_composite(avatar(message, side, ring, u), (self.PAD, round(self._critter_foot(top, y)
                                                                                         - side)))
            # Name Tags: the words as far under the tag as above the card's bottom (they sat on the edge)
            texts.append((wrapped, x0 + self.PX + self.edge_w, top + lift + self.PY if lift else card_top + self.PY))
            y = top - self.GAP
            if cut:
                break
        if shadow is not None:
            soft = shadow.filter(ImageFilter.GaussianBlur(max(2, round(6 * u))))
            image.alpha_composite(_layer((0, 0, 0, 110), soft))
            image.alpha_composite(cards)
        for entry in texts:
            if len(entry) == 3:
                wrapped, tx, ty = entry
                for ln in wrapped:
                    self._runs_at(image, draw, ln, tx, ty, placed)
                    ty += self.line_h
            else:
                wrapped, ty, centre = entry[0], entry[1], entry[2]
                for ln in wrapped:
                    width = sum(r[3] for r in ln) + sum(self._gap(r) for r in ln[:-1])
                    self._runs_at(image, draw, ln, centre - width / 2, ty, placed)
                    ty += self.line_h
        if cut:  # the cut message stops at the box's padding, like every other edge
            image.paste(self._base().crop((0, 0, self.width, self.PAD)), (0, 0))
            placed = [p for p in placed if p[2] >= self.PAD]
        pixels = np.asarray(image, dtype=np.uint8).copy()
        if L.fade:
            self._fade(pixels)
        self.scene = (image, pixels, placed)
        self._still = None
        return self.frame(time.monotonic() if now is None else now) if placed else pixels

    def _event(self, image, draw, wrapped: list, top: int, h: int, texts: list) -> None:
        """A follow, sub or raid: centred, in the look's own small way."""
        L, u = self.look, self.u
        centre = self.width / 2
        widest = max(sum(r[3] for r in ln) + sum(self._gap(r) for r in ln[:-1]) for ln in wrapped)
        x0, x1 = round(centre - widest / 2 - 12 * u), round(centre + widest / 2 + 12 * u)
        if L.card == "dark":
            draw.rounded_rectangle((x0, top, x1, top + h), radius=h // 2, fill=(15, 26, 20, 230),
                                   outline=(79, 216, 143, 85), width=max(1, round(u)))
        elif L.card == "light":
            draw.rounded_rectangle((x0, top, x1, top + h), radius=h // 2, fill=(0, 0, 0, 102))
        elif L.card == "pixel":
            draw.rectangle((x0, top, x1, top + h), fill=self.bubble, outline=(255, 216, 102, 255),
                           width=max(2, round(2 * u)))
        texts.append((wrapped, top + round(4 * u), centre, None))

    def _draw_ticker(self, lines: list[Line], now: float | None) -> np.ndarray:
        """Ticker: a CHAT tab, then the messages one after another, the newest at the right end."""
        from PIL import Image, ImageChops, ImageDraw

        u, w, h = self.u, self.width, self.height
        if not any(not line.message.notice or line.message.text for line in lines):  # (Dew, 0.6 test build 2) no
            self.scene = ("ticker", np.zeros((h, w, 4), np.uint8), np.zeros((1, 1, 4), np.uint8), (0, 0), 0, 1, False,
                          (0, 0, 0.0, 0.0, 0.0))
            self._ticker_fade = (0, None)
            return self.scene[1].copy()  # messages: no empty CHAT bar on stream
        # the rounded bar alone: the look's box color behind it showed square corners (Dew, 0.6 test build 2)
        bar = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        self.radius = min(16 * u, h / 2)
        # (user 2026-12-08 "a top version and bottom so the box flips to accommodate what side it's on") the bar
        # sits flat on the canvas edge it's at, its round corners and edge line on the side facing in. Which edge
        # comes from where it's placed (Collection.fit_tickers keeps ticker_edge), else the bottom.
        top = self.edge == "top"
        mask = Image.new("L", (w, h), 0)
        ImageDraw.Draw(mask).rounded_rectangle((0, 0, w - 1, h - 1), radius=round(self.radius), fill=255,
                                               corners=(False, False, True, True) if top else (True, True, False, False))
        label_font = self.small
        label_w = round(label_font.getlength("CHAT") + 32 * u)
        tab = Image.new("L", (w, h), 0)
        ImageDraw.Draw(tab).rectangle((0, 0, label_w - 1, h), fill=255)
        bar.alpha_composite(_layer(self.bubble if self.bubble[3] else (18, 26, 22, 240),
                                   ImageChops.subtract(mask, tab)))
        bar.alpha_composite(_layer(LEAF, ImageChops.multiply(mask, tab)))
        ring = self._ring(mask, max(1, round(u)))
        edge = max(1, round(u))  # no line along the canvas edge it sits on: open there, like a tab
        ImageDraw.Draw(ring).rectangle((0, 0, w, edge - 1) if top else (0, h - edge, w, h), fill=0)
        bar.alpha_composite(_layer((79, 216, 143, 85), ring))
        ImageDraw.Draw(bar).text((label_w / 2, h / 2), "CHAT", font=label_font, fill=(7, 19, 13, 255), anchor="mm")
        border = max(1, round(u))
        x0, y0 = label_w + round(4 * u), border
        win = max(1, w - x0 - round(self.radius))
        band_h = max(1, h - 2 * border)
        # (user 2026-12-13 "i just want it to stay still and only move when a message comes in so that i can always
        # see the most recent message") it stands still and moves only when a message comes in. (user 2026-12-16
        # "newest message is cut off need to find the best way for chat to show horizontally") read left to right like
        # any line: the newest sits whole at the right end, older ones before it, fading out under the CHAT tab; a new
        # one slides in from the right, pushing the rest left. (user: "find a way ... without cutting the message")
        # one longer than the bar slides in showing its first words, rests, glides once at reading pace so every word
        # passes, and rests on its last word.
        pad, apart = round(20 * u), round(28 * u + self.space)
        groups: list[tuple[int, list, int]] = []  # newest first: (id of the message, its runs, its width)
        room = 0
        for line in lines[-20:][::-1]:
            message = line.message
            runs = self._body(message, self._text_colour(message))
            if not message.notice:
                runs = self._head(message) + runs
            if not runs:
                continue
            width = math.ceil(sum(r[3] for r in runs) + sum(self._gap(r) for r in runs[:-1]))
            groups.append((id(message), runs, width))
            room += width + apart
            if room > 2 * win + groups[0][2]:  # enough to fill the bar even as the newest slides in
                break
        before = self._ticker_newest
        self._ticker_newest = groups[0][0] if groups else None
        ends: dict[int, int] = {}  # id of each message -> how far its right end is left of the newest one's
        back = 0
        for key, _runs, width in groups:
            ends[key] = back
            back += width + apart
        extra = max(0, groups[0][2] - (win - 2 * pad)) if groups else 0  # how much longer the newest is than the bar
        moved = min(win + extra, ends.get(before, 0)) if before is not None else 0  # how far the one before moves
        shift = max(moved, extra)
        # where the bar looks along the strip: as it was (v0), the newest's first words (v1), its last word (shift)
        v0 = shift - moved
        v1 = max(v0, shift - extra)
        slide = TICKER_SLIDE_S if v1 > v0 else 0.0
        hold, glide = (TICKER_HOLD_S, extra / (TICKER_READ_PX_S * u)) if extra and v1 < shift else (0.0, 0.0)
        fill = self.bubble if self.bubble[3] else (18, 26, 22, 240)
        strip = Image.new("RGBA", (win + shift, band_h), fill)
        draw = ImageDraw.Draw(strip, "RGBA")
        right = win + shift - pad
        for key, runs, width in groups:  # each starts on a whole pixel, so sliding it along draws it the same
            x = right - ends[key] - width
            if x + width < 0:
                break
            self._runs_at(strip, draw, runs, x, (band_h - self.line_h) / 2, [], ticker=True)
        band = np.asarray(strip, dtype=np.uint8)
        pixels = np.asarray(bar, dtype=np.uint8).copy()
        self.scene = ("ticker", pixels, band, (x0, y0), win, shift, time.monotonic() if shift > v0 else 0.0,
                      (v0, v1, slide, hold, glide))
        self._ticker_fade = (min(round(48 * u), win // 4), np.asarray(fill[:3], np.float32))
        return self.frame(time.monotonic() if now is None else now)


def _qimage(pixels: np.ndarray):
    """RGBA pixels as a picture of their own for a Drawn."""
    from PySide6.QtGui import QImage

    high, wide = pixels.shape[:2]
    pixels = np.ascontiguousarray(pixels)
    return QImage(pixels.data, wide, high, 4 * wide, QImage.Format.Format_RGBA8888).convertToFormat(
        QImage.Format.Format_ARGB32_Premultiplied)


def _layer(colour, mask):
    """A picture of one colour in the mask's shape, at the colour's own see-through-ness."""
    from PIL import Image

    layer = Image.new("RGBA", mask.size, colour[:3] + (0,))
    alpha = colour[3]
    layer.putalpha(mask if alpha >= 255 else mask.point(lambda v: v * alpha // 255))
    return layer


SAMPLE_LINES = (  # the sample chat: generic names, one line per main place
    ("twitch", "Moplet", "hi everyone!", "#c9a6ff"),
    ("youtube", "Fernbeetle", "just got here, what did I miss?", "#ff8a80"),
    ("kick", "Hootlet", "LET'S GO", "#ffd27f"),
    ("twitch", "Budling", "that was a great run", "#7fe0a8"),
)


@register("chat")
class ChatSource(Source):
    label = "Chat"
    defaults = DEFAULTS
    choices = {"chat_look": tuple((key, LOOKS[key].name) for key in sorted(LOOKS, key=lambda k: LOOKS[k].name))}
    sleeps = True  # off screen: no drawing at all
    # (user 2026-12-08 "chat to be resize freely so it can shape to any chat border") dragged by its handles on the
    # canvas, it takes any shape and lays its lines out again at that size: these are the keys it's drawn at
    reflows = ("width", "height")

    def __init__(self, source_id: str, settings: dict[str, Any]):
        super().__init__(source_id, settings)
        self._box: ChatBox | None = None
        self._frame: np.ndarray | None = None
        self._seen: tuple | None = None
        self._next = 0.0
        self._aside: tuple | None = None  # (a drawing running on the pictures lane, its box, what it shows)
        self._moved = 0.0  # when its moving emotes last moved on
        self._woke = False  # it slept since it was last drawn: the next box goes to the pictures lane too
        self.status = "waiting for chat"

    def update(self, settings: dict[str, Any]) -> None:
        super().update(settings)
        self._box, self._seen, self._next = None, None, 0.0

    @classmethod
    def sample(cls, settings: dict[str, Any], detail: float = 1.0, simulation: str | None = None):
        """A few made-up lines in this look, at its size and on its edge (Dew, 0.6 test build 4: an empty chat or
        ticker showed nothing in Build, so its look and top/bottom flip couldn't be seen off air)."""
        s = {**DEFAULTS, **settings, "hide_after": 0}
        now = time.monotonic()
        lines = [Line(ChatMessage(place, name, text, color=colour), now) for place, name, text, colour in SAMPLE_LINES]
        box = ChatBox(s)
        frame = box.draw(lines, now)
        return box.frame(0.0) if box.look.ticker else frame

    def wake(self) -> None:
        self._seen, self._next = None, 0.0

    def sleep(self) -> None:
        self._frame = self._aside = None
        self._woke = self._box is not None

    @property
    def size(self) -> tuple[int, int]:
        return (max(120, int(self.settings.get("width", DEFAULTS["width"]))),
                max(24 if self.settings.get("chat_look") == "ticker" else 80,
                    int(self.settings.get("height", DEFAULTS["height"]))))

    def _shown_lines(self, lines: list[Line], now: float) -> list[Line]:
        hide = float(self.settings.get("hide_after", DEFAULTS["hide_after"]) or 0)
        lines = [line for line in lines if not getattr(line.message, "ignored", "")]  # Ignore List: not on stream
        return [line for line in lines if now - line.at < hide] if hide else lines

    def video_frame(self) -> np.ndarray | None:
        now = time.monotonic()
        frame = self._changed(now)
        box = self._box
        moves = drawn.wanted() and not PAINTED
        if frame is not None and moves and box is not None:
            frame = box.listed(now) or frame
        if frame is None and self._aside is None and box is not None and self._frame is not None and box.moving \
                and now - self._moved >= 1.0 / box.fps:
            frame = moves and box.listed(now) or None
            if frame is None:
                frame = self._frame = box.frame(now)  # nothing new in chat: only the moving emotes move on
        if frame is not None:
            self._moved = now
        return frame

    def _changed(self, now: float) -> np.ndarray | None:
        """The box drawn again when chat changed (None: it hasn't, or the drawing is still running)."""
        if self._aside is not None:
            return self._landed()
        if now < self._next:
            return None
        self._next = now + CHECK_EVERY
        version, lines = FEED.version, None
        hide = float(self.settings.get("hide_after", DEFAULTS["hide_after"]) or 0)
        # What decides the picture: the feed, arrived emote pictures, and (when fading) which lines are still young.
        from sprigcast.core import avatars

        faces = avatars.LANDED[0]  # profile pictures arriving redraw the box too
        key = (version, EMOTES.version, int(now // 1) if hide else 0, faces)
        if key == self._seen and self._frame is not None:
            return None
        _, lines = FEED.snapshot()
        shown = self._shown_lines(lines, now)
        visible_key = (version, EMOTES.version, tuple(id(line) for line in shown), faces)
        if visible_key == getattr(self, "_drawn", None) and self._frame is not None:
            self._seen = key
            return None
        if self._box is None:
            self._box = ChatBox(self.settings)
        self.status = "ok" if lines else "waiting for chat"
        # Waking on a bloom switch too (Dew 2026-12-08: 31-106 ms live, 291 ms once, drawn on the render thread):
        # the box appears a frame or two later instead.
        if (self._frame is not None or self._woke) and painted.DRAW_ASIDE:
            self._woke = False
            # Drawn on the pictures lane, not here: wrapping and drawing a full box of messages with emotes on
            # the render thread held its tick each time a message arrived. The box shows the one before until
            # this one lands, a frame or two later.
            from sprigcast.core import workers

            self._aside = (workers.picture(self._box.draw, shown, name="chat drawing"), self._box, key, visible_key)
            return None
        self._frame = self._box.draw(shown)
        self._seen, self._drawn = key, visible_key
        return self._frame

    def _landed(self) -> np.ndarray | None:
        """The picture a worker drew, once it is done (None: still drawing, or it was for an older look)."""
        job, box, key, visible_key = self._aside
        if not job.done():
            return None
        self._aside = None
        if box is not self._box or job.exception() is not None:
            self._next = 0.0  # the settings changed meanwhile, or it failed (logged there): drawn again
            return None
        self._frame = job.result()
        self._seen, self._drawn = key, visible_key
        return self._frame
