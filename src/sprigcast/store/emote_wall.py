"""Emote Wall: every emote your chat posts floats across your stream, drawn by SprigCast itself (no web page).

Add Emote Wall (+ → Plugins → Emote Wall) to the blooms it should show on: it gets its own sprig filling the canvas,
on top of everything else, and stays see-through. Each emote in a chat message (Twitch, YouTube and Kick, plus 7TV,
BetterTTV and FrankerFaceZ when the Chat panel shows them) comes in, moves for a while and fades out.

    Per message     how many of a message's emotes come in (10, 1 to 30)
    On screen       the most at once (50, 1 to 200): past it, the oldest go first
    Show for        how long each one stays (10 s, 2 to 60)
    Size            how big, in canvas pixels (100, 20 to 400)
    Speed           how fast they move (6, 1 to 30)
    Movement        Random mix (each emote picks its own way) or one way for all: Float, Slide, Zoom, Bounce,
                    Spiral, Wobble
    Moving emotes   animated emotes animate (on)
    Twitch, YouTube, Kick   which chats it shows

Light on purpose: chat is read once for the Chat panel and every chat leaf alike, each emote's picture is fetched
once and kept small, nothing is drawn while no emote is on screen, and with the new engine the emotes are a list the
engine draws (no picture painted in Python). Off screen it does nothing.

Apps: {"do": "emotes.burst", "emote": "<picture link>", "count": 40} sends a shower of one emote (a test, or your own
events), {"do": "emotes.clear"} takes every emote off.

A SprigCast store plugin: add it from Tools → Plugin store.
"""

from __future__ import annotations

import bisect
import logging
import math
import random
import re
import threading
import time
import weakref
from collections import deque
from dataclasses import dataclass
from typing import Any

import numpy as np

from sprigcast.chat.feed import CHAT_READERS, FEED
from sprigcast.control.native import ApiError, register_action
from sprigcast.core import drawn, painted
from sprigcast.core import motion
from sprigcast.core.source import Source, register

log = logging.getLogger(__name__)

PLUGIN = {"id": "emote_wall", "name": "Emote Wall", "version": 73, "adds": "Source",
          "platforms": ("twitch", "youtube", "kick", "tiktok"),
          "works_with": "Twitch, YouTube, Kick and TikTok chat (TikTok through TikFinity; 7TV, BetterTTV, "
                        "FrankerFaceZ too)",
          "needs": ("The internet, to fetch the emote pictures",),
          "about": "Every emote your chat posts floats across your stream, drawn by SprigCast: light, no web page.",
          "new": "Speed is Slow, Medium or Fast, and each place is a card with its logo. "
                 "Before: Speed was a number, and seven settings sat under More."}

KIND = "emote_wall"
CHAT_READERS.add(KIND)  # a bloom with an Emote Wall keeps your chats read, as a Chat leaf does
W, H = 1920, 1080
TALL_W, TALL_H = 1080, 1920  # a vertical canvas's own twin (tall_twin), so emotes fly across all of it
_LEAVES: weakref.WeakValueDictionary = weakref.WeakValueDictionary()  # source id -> its leaf (twins and leaders)
SAMPLE_URL = "sprigcast-sample:"  # Simulate's stand-in emotes (Village Critters), never a web address
SAMPLE_CRITTERS = ("moplet", "budling", "bubblit", "pumpkit", "dozebat", "gemko", "hootlet", "kettlekit", "seedlet",
                   "crumbun")
MOVES = ("float", "slide", "zoom", "bounce", "spiral", "wobble")
MOVEMENTS = (("random", "Random Mix"), *((m, m.title()) for m in MOVES))  # one pick (user 2026-12-06: neater)
MOST_FPS = 30  # moving pictures: 30 a second is smooth, and half the work of 60
LOOK_EVERY = 0.1  # seconds between looks at chat
FADE_S = 1.0


@dataclass
class Flying:
    url: str
    born: float
    life: float
    size: float
    move: str
    x: float  # where it starts, in the box's units
    y: float
    dx: float  # its direction (unit vector) or the side it leaves by
    dy: float
    turn: float  # a little random per emote, so a burst doesn't move as one


def _n(settings: dict[str, Any], key: str, default: float, low: float, high: float) -> float:
    try:
        return min(high, max(low, float(settings.get(key, default))))
    except (TypeError, ValueError):
        return default


def chosen_moves(settings: dict[str, Any]) -> tuple[str, ...]:
    """The ways emotes may move: one Movement for all, or every way at random (Random Mix). A wall from before
    Movement keeps the ways its old switches left on."""
    movement = settings.get("movement")
    if movement in MOVES:
        return (movement,)
    if movement is None:
        picked = tuple(m for m in MOVES if settings.get(f"move_{m}", True))
        return picked or ("float",)
    return MOVES


def spawn(url: str, now: float, settings: dict[str, Any], size: tuple[int, int], rnd=random) -> Flying:
    """One emote coming in: where from, which way, for how long."""
    w, h = size
    side = _n(settings, "size", 100, 20, 400) * rnd.uniform(0.85, 1.15)
    move = rnd.choice(chosen_moves(settings))
    angle = rnd.uniform(0, 2 * math.pi)
    if move == "float":  # up from the bottom edge
        x, y, dx, dy = rnd.uniform(0.05, 0.95) * w, h + side / 2, 0.0, -1.0
    elif move == "slide":  # across from one side
        left = rnd.random() < 0.5
        x, y = (-side / 2 if left else w + side / 2), rnd.uniform(0.1, 0.9) * h
        dx, dy = (1.0 if left else -1.0), 0.0
    else:  # somewhere on the canvas
        x, y, dx, dy = rnd.uniform(0.1, 0.9) * w, rnd.uniform(0.1, 0.9) * h, math.cos(angle), math.sin(angle)
    return Flying(url, now, _n(settings, "show_for", 10, 2, 60), side, move, x, y, dx, dy, rnd.uniform(-1, 1))


def place(f: Flying, now: float, speed: float, size: tuple[int, int]) -> tuple[float, float, float, float, float]:
    """(centre x, centre y, scale, turn in degrees, opacity) of an emote at this moment."""
    w, h = size
    t = now - f.born
    v = 40.0 * speed  # canvas pixels a second
    x, y, scale, turn = f.x, f.y, 1.0, 0.0
    if f.move == "float":
        x += math.sin(t * 2.0 + f.turn * 3) * f.size * 0.25
        y -= v * t
    elif f.move == "slide":
        x += f.dx * v * 1.5 * t
        y += math.sin(t * 1.5 + f.turn * 3) * f.size * 0.15
    elif f.move == "zoom":
        grow = min(1.0, t / 0.35)
        scale = 0.2 + 1.3 * grow * (2 - grow)  # pops up, settles a little over its size
        x += f.dx * v * 0.3 * t
        y += f.dy * v * 0.3 * t
    elif f.move == "bounce":  # bounces off the edges
        span_x, span_y = max(1.0, w - f.size), max(1.0, h - f.size)
        px = (f.x - f.size / 2 + f.dx * v * 1.5 * t) % (2 * span_x)
        py = (f.y - f.size / 2 + f.dy * v * 1.5 * t) % (2 * span_y)
        x = f.size / 2 + (px if px <= span_x else 2 * span_x - px)
        y = f.size / 2 + (py if py <= span_y else 2 * span_y - py)
    elif f.move == "spiral":
        r = v * 0.6 * t
        a = t * 2.5 * (1 if f.turn >= 0 else -1) + f.turn * math.pi
        x += math.cos(a) * r
        y += math.sin(a) * r
        turn = math.degrees(a) % 360
    elif f.move == "wobble":
        x += f.dx * v * 0.5 * t
        y += f.dy * v * 0.5 * t
        turn = math.sin(t * 6 + f.turn) * 18
        scale = 1.0 + 0.08 * math.sin(t * 9)
    opacity = 1.0
    if t < 0.15:
        opacity = t / 0.15
    elif f.life - t < FADE_S:
        opacity = max(0.0, (f.life - t) / FADE_S)
    return x, y, scale, turn, opacity


def emote_urls(message, settings: dict[str, Any]) -> list[str]:
    """The pictures of a chat message's emotes, in order, at most Per message of them."""
    from sprigcast.sources.chat import emote_url

    if message.notice or not settings.get(f"platform_{message.platform}", True):
        return []
    most = int(_n(settings, "per_message", 10, 1, 30))
    found = []  # (where in the message, link): emotes and plain emoji in the order they were typed
    for start, _end, key in message.emotes:
        url = emote_url(message, key)
        if url:
            found.append((start, url))
    if settings.get("plain_emoji", True):  # 😂 🔥 ❤️ typed in chat (user 2026-12-06 "plain as well")
        taken = [(a, b) for a, b, _ in message.emotes]
        for m in EMOJI.finditer(message.text or ""):
            if not any(a <= m.start() <= b for a, b in taken):
                found.append((m.start(), EMOJI_URL + m.group(0)))
    return [url for _, url in sorted(found, key=lambda f: f[0])][:most]


EMOJI_URL = "sprigcast-emoji:"  # a plain emoji typed in chat, drawn from the system's emoji font (never fetched)
_MOD = "(?:\uFE0F|[\U0001F3FB-\U0001F3FF])*"  # colour variant and skin tones
_ONE = "(?:[\U0001F300-\U0001FAFF]|[\u2600-\u27BF\u2B05-\u2B07\u2934\u2935]\uFE0F|[\u2B50\u2B55\u2764])"
EMOJI = re.compile(f"[\U0001F1E6-\U0001F1FF]{{2}}|{_ONE}{_MOD}(?:\u200D{_ONE}{_MOD})*")  # flags, or one emoji
EMOJI_FONTS = ["Segoe UI Emoji", "Apple Color Emoji", "Noto Color Emoji", "Twemoji", "EmojiOne Color"]
EMOJI_PX = 112


def paint_emoji(text: str):
    """One plain emoji as a picture, from the system's emoji font, or None when this computer has no font for it
    (then it isn't shown rather than a box)."""
    from PySide6.QtCore import QRectF, Qt
    from PySide6.QtGui import QFont, QFontMetrics, QImage, QPainter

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
    return image


class _Pictures:
    """url -> QImage(s) of an emote, made once from the chat leaf's emote cache (fetched off the render thread)."""

    def __init__(self):
        self._made: dict[tuple[str, bool], tuple[list, object]] = {}  # (url, animate) -> (QImages, Moving or None)
        self._no_font: set[str] = set()  # plain emoji this computer has no font for

    def get(self, url: str, animate: bool):
        from sprigcast.sources.chat import EMOTES, Moving

        key = (url, animate)
        made = self._made.get(key)
        if made is not None:
            return made
        if url.startswith(SAMPLE_URL):  # a Simulate burst: a Village Critter's picture, nothing fetched
            from PySide6.QtGui import QImage

            from sprigcast.community import sample_art

            image = QImage(sample_art(url[len(SAMPLE_URL):]))
            made = self._made[key] = ([image], None) if not image.isNull() else None
            return made
        if url.startswith(EMOJI_URL):  # a plain emoji: drawn once from the emoji font, nothing fetched
            if url in self._no_font:
                return None
            image = paint_emoji(url[len(EMOJI_URL):])
            if image is None:
                self._no_font.add(url)
                return None
            made = self._made[key] = ([image], None)
            return made
        picture = EMOTES.get(url)
        if picture is None:
            return None
        frames = picture if isinstance(picture, Moving) else None
        images = [_qimage(p) for p in (frames.frames if frames and animate else
                                      [frames.frames[0] if frames else picture])]
        out = (images, frames if animate else None)
        self._made[key] = out
        if len(self._made) > 300:
            self._made.pop(next(iter(self._made)))
        return out


def _qimage(pil):
    from PySide6.QtGui import QImage

    rgba = pil.convert("RGBA")
    return QImage(rgba.tobytes(), rgba.width, rgba.height, rgba.width * 4, QImage.Format.Format_RGBA8888).copy()


PICTURES = _Pictures()

# Real emotes for Simulate and the Preview (user 2026-12-06: "not defaults"): what chat used lately, else the
# channel's 7TV / BTTV / FFZ list, else Twitch's well-known emotes; Village Critters only when none can be had.
_SEEN: dict[str, deque] = {p: deque(maxlen=40) for p in ("twitch", "youtube", "kick", "tiktok")}
TWITCH_KNOWN = ("25", "354", "425618", "41", "86", "1902", "245", "81274", "58765", "28087", "64138")


def seen(platform: str, url: str) -> None:
    """An emote chat used on this platform (kept a while for Simulate and the Preview)."""
    kept = _SEEN.get(platform)
    if kept is not None and url not in kept:
        kept.append(url)


def real_emotes(platform: str, most: int = 30) -> list[str]:
    """Links of real emotes from this platform: chat's latest first, then the channel's own list, then (Twitch)
    its well-known ones. Never fetches here: pictures load on the emote cache's helper thread."""
    out = list(reversed(_SEEN.get(platform, ())))
    try:
        from sprigcast.chat.extra_emotes import EXTRA

        listed = [e.url for e in EXTRA.emotes(platform).values()]
        random.Random(len(listed)).shuffle(listed)  # the same few each time, not always the list's first
        out += [u for u in listed[:most] if u not in out]
    except Exception:  # noqa: BLE001 (no list yet: the rest still works)
        pass
    if platform == "twitch":
        from sprigcast.sources.chat import TWITCH_EMOTE

        out += [TWITCH_EMOTE.format(id=i) for i in TWITCH_KNOWN]
    return out[:most]
_bursts: list[tuple[int, str, int]] = []  # (number, picture link, how many) asked for by apps, the last few kept
_bursts_lock = threading.Lock()
_burst_count = [0]
_clear = [0]


@register(KIND)
class EmoteWallSource(Source):
    label = "Emote Wall"
    defaults = {"per_message": 10, "on_screen": 50, "show_for": 10, "size": 100, "speed": 6, "animate": True,
                "movement": "random",
                "platform_twitch": True, "platform_youtube": True, "platform_kick": True, "platform_tiktok": True,
                "plain_emoji": True}
    ranges = {"per_message": (1, 30, 1, ""), "on_screen": (1, 200, 1, "emotes"), "show_for": (2, 60, 1, "s"),
              "size": (20, 400, 5, "px")}
    choices = {"movement": MOVEMENTS, "speed": ((3, "Slow"), (6, "Medium"), (12, "Fast"))}
    kept_choices = {"speed": {n: "Your Own Speed" for n in range(1, 31)}}  # (a number saved before stays as it is)
    # (user 2026-12-05 "all plugins need a v1 makeover") titled cards on Settings, units beside the boxes;
    # (user 2026-12-06 "single selection or random selection, make it neater") Movement is one drop-down
    cards = (
        ("Emotes", ("per_message", "on_screen", "show_for", "size", "speed")),
        ("Movement", ("movement",)),
        ("Platforms", ("platform_twitch", "platform_youtube", "platform_kick", "platform_tiktok", "plain_emoji")),
    )
    card_switches = {"Movement": "animate"}
    shows_when = {"movement": ("animate", (True,))}
    # (user 2026-12-06 "Movement is written too many times") the tab says Movement; the card's switch says
    # "Move Them" and the drop-down needs no name of its own
    labels = {"movement": "How They Move", "animate": "Move Them", "per_message": "Most From One Message",
              "on_screen": "Most On Screen", "show_for": "Each Stays For", "plain_emoji": "Plain Emoji Too"}
    # (user 2026-12-27 "Looks good" on Petal's plugins12) Quick Start: the four places and how many at once
    number_only = ("on_screen",)
    steps = (("Quick Start", ("platform_twitch", "platform_youtube", "platform_kick", "platform_tiktok", "on_screen")),
             ("Emotes", ("per_message", "show_for", "size", "plain_emoji", "animate", "movement", "speed")))
    step_bars = {"on_screen": "How Many", "animate": "Movement"}
    place_cards = ("platform_twitch", "platform_youtube", "platform_kick", "platform_tiktok")
    sleeps = True
    own_sprig = (W, H)  # added from + → Plugins, it gets its own sprig filling the canvas, on top
    tall_twin = (TALL_W, TALL_H)  # on a vertical canvas: a twin with its leader's settings, the canvas's shape
    channel_order = painted.Frame.channel_order

    @classmethod
    def sample(cls, settings: dict[str, Any], detail: float = 1.0, simulation: str | None = None):
        """Emotes on their way across (the pop-up's Preview and its Simulate pick), Village Critters standing in for
        chat's emotes."""
        import random as _random

        from PySide6.QtCore import QRectF
        from PySide6.QtGui import QImage

        from sprigcast.community import sample_art

        s = {**cls.defaults, **settings}
        rnd = _random.Random(7)  # the same picture every time
        speed = _n(s, "speed", 6, 1, 30)
        image, p = painted.canvas(W, H, detail)
        platforms = [simulation.split(":")[0]] if simulation else ["twitch", "kick", "youtube"]
        ready = [PICTURES.get(u, False) for p in platforms for u in real_emotes(p, 12)]  # loaded ones only
        pictures = [got[0][0] for got in ready if got and got[0]][:12]
        if not pictures:  # none loaded yet (they load in the background for the next look): Village Critters
            pictures = [QImage(sample_art(n)) for n in ("moplet", "budling", "bubblit", "pumpkit", "dozebat", "gemko")]
        pictures = [q for q in pictures if not q.isNull()]
        for i in range(12 if pictures else 0):
            f = spawn("", 0.0, s, (W, H), rnd)
            x, y, scale, turn, opacity = place(f, f.life * rnd.uniform(0.25, 0.6), speed, (W, H))
            if opacity <= 0:
                continue
            art = pictures[i % len(pictures)]
            side = f.size * scale
            p.save()
            p.translate(x, y)
            p.rotate(turn)
            p.setOpacity(opacity)
            p.drawImage(QRectF(-side / 2, -side / 2, side, side), art)
            p.restore()
        p.end()
        return image

    @classmethod
    def simulations(cls, settings: dict[str, Any]) -> list[tuple[str, str, str]]:
        return [(f"{p}:chat", "Emotes in Chat", p) for p in ("twitch", "youtube", "kick", "tiktok")]

    def simulate(self, simulation: str) -> bool:
        """A burst of critters flies across as chat's emotes would: no chat read or sent."""
        if simulation not in {sid for sid, _, _ in self.simulations(self.settings)}:
            return False
        urls = real_emotes(simulation.split(":")[0])
        for leaf in [self, *(v for v in list(_LEAVES.values()) if v.follows == self.id)]:  # its vertical twin too
            leaf._sample_burst(urls)
        return True

    def _sample_burst(self, urls: list[str]) -> None:
        """Ten emotes fly: that platform's real ones (real_emotes), or Village Critters when it has none yet."""
        now = time.monotonic()
        room = min(10, max(0, int(_n(self._look, "on_screen", 50, 1, 500)) - len(self._flying)))
        rnd = random.Random()
        picks = [rnd.choice(urls) for _ in range(room)] if urls else \
            [f"{SAMPLE_URL}{name}" for name in SAMPLE_CRITTERS[:room]]
        for url in picks:
            self._flying.append(spawn(url, now, self._look, self.size))
        self._empty_sent = False

    def __init__(self, source_id: str, settings: dict[str, Any]):
        super().__init__(source_id, settings)
        self._flying: list[Flying] = []
        self._seen_at = time.monotonic()  # chat lines from before this aren't shown
        self._version = -1
        self._next_look = 0.0
        self._last = 0.0
        self._empty_sent = False
        self._bursts_seen = _burst_count[0]
        self._clear_seen = _clear[0]
        self.status = "waiting for emotes in chat"
        _LEAVES[source_id] = self

    @property
    def follows(self) -> str:
        """The leaf this vertical twin follows ('' for a leaf of its own)."""
        return str(self.settings.get("follows") or "")

    @property
    def _look(self) -> dict[str, Any]:
        """Its settings: a twin's are its leader's, so changing the leaf changes both canvases."""
        leader = _LEAVES.get(self.follows) if self.follows else None
        return leader.settings if leader is not None else self.settings

    @property
    def size(self) -> tuple[int, int]:
        return (TALL_W, TALL_H) if self.follows else (W, H)

    def wake(self) -> None:
        self._seen_at = time.monotonic()  # what chat said while it was off screen stays unsaid
        self._flying.clear()
        self._empty_sent = False
        self._bursts_seen = _burst_count[0]

    def sleep(self) -> None:
        self._flying.clear()

    def _take_chat(self, now: float) -> None:
        if now < self._next_look:
            return
        self._next_look = now + LOOK_EVERY
        if _clear[0] != self._clear_seen:
            self._clear_seen = _clear[0]
            self._flying.clear()
        with _bursts_lock:
            asked = [(url, count) for n, url, count in _bursts if n > self._bursts_seen]
            self._bursts_seen = _burst_count[0]
        for url, count in asked:
            for _ in range(count):
                self._flying.append(spawn(url, now, self._look, self.size))
        if FEED.version != self._version:
            self._version, lines = FEED.snapshot()
            for line in lines:
                if line.at <= self._seen_at or getattr(line.message, "ignored", ""):  # Ignore List: no emotes
                    continue
                for url in emote_urls(line.message, self._look):
                    seen(line.message.platform, url)
                    self._flying.append(spawn(url, now, self._look, self.size))
            if lines:
                self._seen_at = max(self._seen_at, lines[-1].at)
        most = int(_n(self._look, "on_screen", 50, 1, 200))
        self._flying = [f for f in self._flying if now - f.born < f.life][-most:]  # the oldest go first

    def video_frame(self) -> np.ndarray | drawn.Drawn | None:
        now = time.monotonic()
        self._take_chat(now)
        if not self._flying:
            self.status = "waiting for emotes in chat"
            if self._empty_sent:
                return None
            self._empty_sent = True
            return painted.clear_frame(*self.size)
        if now - self._last < 1.0 / motion.fps(MOST_FPS) - 0.002:
            return None
        self._last, self._empty_sent = now, False
        self.status = f"{len(self._flying)} on screen"
        d = drawn.Drawn(*self.size)
        speed = _n(self._look, "speed", 6, 1, 30)
        animate = bool(self._look.get("animate", True))
        for f in self._flying:
            got = PICTURES.get(f.url, animate)
            if got is None:
                continue
            images, moving = got
            index = 0
            if moving is not None and len(images) > 1:
                index = min(len(images) - 1, bisect.bisect_right(moving.ends, now % moving.total))
            image = images[min(index, len(images) - 1)]
            x, y, scale, turn, opacity = place(f, now, speed, self.size)
            if opacity <= 0:
                continue
            ih, iw = image.height(), image.width()
            side = f.size * scale
            w, h = (side * iw / ih, side) if ih >= iw else (side, side * ih / iw)
            d.save()
            d.translate(x, y)
            if turn:
                d.rotate(turn)
            d.opacity(opacity)
            d.image(f"emote:{f.url}:{index}", image, -w / 2, -h / 2, w, h)
            d.restore()
        return d if drawn.wanted() else d.picture()


# Apps ----------------------------------------------------------------------------------------------------------


def _burst(api, data):
    url = str(data.get("emote") or "")
    if not url.startswith("https://"):
        raise ApiError("bad_request", "emote: a picture link starting with https://")
    try:
        count = max(1, min(150, int(data.get("count", 40))))
    except (TypeError, ValueError):
        count = 40
    if not any(s.kind == KIND for s in api.col.sources):
        raise ApiError("not_found", "Add Emote Wall first (+ → Plugins → Emote Wall).")
    with _bursts_lock:
        _burst_count[0] += 1
        _bursts.append((_burst_count[0], url, count))
        del _bursts[:-20]
    return {"sent": count}


def _clear_all(api, data):
    _clear[0] += 1
    return {}


register_action("emotes.burst", "Send a shower of one emote across the Emote Wall.",
                {"emote": "a picture link (https)", "count": "?how many (default 40)"}, _burst)
register_action("emotes.clear", "Take every emote off the Emote Wall.", {}, _clear_all)
