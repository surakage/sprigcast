"""Chat Walkers: everyone who chats walks along the bottom of your stream as a Village Critter.

Add Chat Walkers (+ → Plugins → Chat Walkers): it gets a sprig of its own filling the canvas, on top, see-through.
While you're live, each viewer who chats (Twitch, YouTube and Kick: any chat the Chat panel reads) walks in as a
Village Critter with their name over it, wanders left and right, stops now and then, and walks off after Idle
minutes (10) without chatting. At most Most walkers (25) at once: past that, the quietest one makes room.

A new chatter gets a Common critter of their own (the same one every stream). Chat:
    !jump                 a hop
    !wave, !dance, !sleep a little wiggle, a dance, a nap ("z z z")
    !walker               which critter you are, and how many you can pick from
    !walker Moplet        walk as another critter: with Only caught critters on (the default), one in your Critter
                          Catch Field Journal (a Glimmer only once you caught that Glimmer)
    !duel @name [stake]   a duel: they type !accept, the two bump, one wins. With the chat bot's Points on, the winner
                          takes the stake from the loser (Duels, off; Most Stake 100; a minute per viewer)
    !royale [entry]       (you or a mod; Battle Royale, off) viewers type !join, pairs bump round by round, the last
                          walker standing wins every entry (sprigcast/walker_arena.py)
Chat bubbles: what a walker says shows over them for a few seconds (Show chat bubbles, on), only for lines up to
Bubble Limit letters (40): longer ones walk quietly, so the bottom never fills with text.
Hide These Accounts: bots never walk (Nightbot, StreamElements, Streamlabs, Moobot, Fossabot, Sery_Bot, your own
SprigCast chat bot), plus any names you add.

The critters are the 151 Village Critters of Critter Catch (the same pictures, shrunk once to walker size). Picks
are kept in a small file beside your settings (platform ids, names and critter numbers only).

Light: each picture is shrunk once and kept; names and bubbles are drawn once; walkers move 15 times a second as
a list the engine draws (no picture painted in Python); nothing at all is drawn without walkers, and off air no
walker comes.

Apps: {"do": "walkers.get"} (who's walking), {"do": "walkers.test", "count": 10} (made-up walkers, even off air),
{"do": "walkers.clear"}.

A SprigCast store plugin: add it from Tools → Plugin store.
"""

from __future__ import annotations

import json
import logging
import math
import random
import time
import weakref
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np

from sprigcast import community, extension_link, walker_arena
from sprigcast.chat.feed import CHAT_READERS, FEED
from sprigcast.community import number
from sprigcast.control.native import ApiError, register_action
from sprigcast.core import drawn, painted
from sprigcast.core.source import Source, register
from sprigcast.plugin_hooks import output_since

log = logging.getLogger(__name__)

PLUGIN = {"id": "chat_walkers", "name": "Chat Walkers", "version": 11, "adds": "Source",
          "platforms": ("twitch", "youtube", "kick"),
          "works_with": "Twitch, YouTube and Kick chat; Critter Catch for picking critters",
          "about": "Everyone who chats walks along the bottom of your stream as a Village Critter.",
          "new": "Duels with stakes (!duel @name 50, then !accept) and Battle Royale (!royale, then !join), drawn on stream; chat bots never walk, and only short lines get a bubble."}

KIND = "chat_walkers"
CHAT_READERS.add(KIND)  # a bloom with walkers keeps your chats read, as a Chat leaf does
W, H = 1920, 1080
TALL_W, TALL_H = 1080, 1920  # a vertical canvas's own twin (tall_twin), so walkers walk its whole bottom
_LEADERS: weakref.WeakValueDictionary = weakref.WeakValueDictionary()  # source id -> its leaf (twins follow it)
FPS = 15
SPRITE = 72  # walker picture height, canvas pixels (at Size 100%), its see-through border cut off
FLOOR = 18  # gap under the walkers' feet
SPEED = 40.0  # canvas pixels a second at a walk
BUBBLE_S = 5.0
# (user 2026-12-08, walkers mockup) accounts that never walk: the usual chat bots (your own bot is added by name)
BOTS = ("nightbot", "streamelements", "streamlabs", "moobot", "fossabot", "sery_bot", "wizebot", "botrix",
        "soundalerts", "kofistreambot", "pokemoncommunitygame", "commanderroot")
_OWN_BOT = {"name": "", "at": -1e9}
DUEL_COOLDOWN_S = 60.0
MOST_PICKS = 5000
ASSETS = Path(__file__).resolve().parent / "assets" / "critters"
EMOTES = ("jump", "wave", "dance", "sleep")
PICKED = "{name}, you're walking as {critter} now!"
NOT_YOURS = "{name}, catch {critter} in Critter Catch first, then it can walk for you."
WHO = "{name}, you're walking as {critter}. You can pick from {count} critter{s} with !walker <name>."
NO_SUCH = "{name}, there's no Village Critter called {wanted}."


@dataclass(frozen=True)
class Kind:
    num: int
    name: str
    rarity: str


_VILLAGE: list[Kind] = []


def _assets() -> Path:
    if (ASSETS / "village.json").exists():
        return ASSETS
    from sprigcast import (
        plugin_store,  # installed in the plugins folder: the art stays with SprigCast
    )

    return plugin_store.STORE_DIR / "assets" / "critters"


def village() -> list[Kind]:
    if not _VILLAGE:
        rows = json.loads((_assets() / "village.json").read_text("utf-8"))
        _VILLAGE.extend(Kind(int(r[0]), str(r[1]), str(r[2])) for r in rows)
    return _VILLAGE


def find(text: str) -> Kind | None:
    wanted = str(text or "").strip().lower().lstrip("#")
    for kind in village():
        if kind.name.lower() == wanted or (wanted.isdigit() and kind.num == int(wanted)):
            return kind
    return None


def _has(mask: str, num: int) -> bool:
    try:
        return bool((int(mask or "0", 16) >> num) & 1)
    except ValueError:
        return False


class Journals:
    """Critter Catch's Field Journals, read from its file (only when that file changed)."""

    def __init__(self, path=None):
        self.path = path
        self._stamp: float | None = None
        self.keepers: dict[str, dict] = {}

    def keeper(self, key: str) -> dict:
        path = self.path
        if path is not None:
            try:
                stamp = path.stat().st_mtime if path.exists() else 0.0
            except OSError:
                stamp = 0.0
            if stamp != self._stamp:
                self._stamp = stamp
                self.keepers = dict(community.load_json(path).get("keepers") or {})
        return self.keepers.get(key) or {}

    def caught(self, key: str, kind: Kind, glimmer: bool = False) -> bool:
        keeper = self.keeper(key)
        return _has(keeper.get("g" if glimmer else "v", ""), kind.num)

    def count(self, key: str) -> int:
        try:
            return int(self.keeper(key).get("v") or "0", 16).bit_count()
        except ValueError:
            return 0


class Picks:
    """Who walks as which critter: key -> {"name", "num", "g"}. Kept between streams."""

    def __init__(self, path=None):
        self.path = path
        self.rows: dict[str, dict] = dict(community.load_json(path).get("picks") or {})

    def save(self) -> None:
        community.save_json(self.path, {"picks": self.rows})

    def of(self, key: str, name: str, rnd=random) -> tuple[int, bool]:
        row = self.rows.get(key)
        if row is None:
            commons = [k for k in village() if k.rarity == "common"] or village()
            row = self.set(key, name, rnd.choice(commons).num, False)
        return int(row.get("num", 1)), bool(row.get("g", False))

    def set(self, key: str, name: str, num: int, glimmer: bool) -> dict:
        if key not in self.rows and len(self.rows) >= MOST_PICKS:
            self.rows.pop(next(iter(self.rows)))
        row = self.rows[key] = {"name": name, "num": num, "g": glimmer}
        self.save()
        return row


JOURNALS = Journals(community.data_file("critter-catch.json"))
PICKS = Picks(community.data_file("chat-walkers.json"))


@dataclass
class Walker:
    key: str
    name: str
    num: int
    glimmer: bool
    x: float
    heading: float  # -1 left, 1 right
    seen: float  # time.monotonic() of their last chat line
    state: str = "walk"  # walk, idle, or an emote: jump, wave, dance, sleep
    until: float = 0.0  # when the state ends
    started: float = 0.0
    bubble: str = ""
    bubble_until: float = 0.0
    duel_at: float = field(default=-DUEL_COOLDOWN_S)


def _settled(w: Walker, now: float, rnd=random) -> None:
    """The walker's next plain state once an emote, a walk or a rest is over."""
    if w.state in ("walk", "idle") and now < w.until:
        return
    if w.state == "walk" and rnd.random() < 0.4:
        w.state, w.until = "idle", now + rnd.uniform(1.5, 5.0)
    else:
        w.state, w.until = "walk", now + rnd.uniform(3.0, 9.0)
        if rnd.random() < 0.35:
            w.heading = -w.heading
    w.started = now


def step(w: Walker, now: float, dt: float, width: float, rnd=random) -> None:
    """Moves one walker on by dt seconds: walking turns at the edges."""
    if w.state in EMOTES:
        if now < w.until:
            return  # an emote stays put
        w.state, w.until = "walk", 0.0
    _settled(w, now, rnd)
    if w.state == "walk":
        w.x += w.heading * SPEED * dt
        half = SPRITE / 2
        if w.x < half:
            w.x, w.heading = half, 1.0
        elif w.x > width - half:
            w.x, w.heading = width - half, -1.0


def pose(w: Walker, now: float) -> tuple[float, float, bool]:
    """(lift in pixels, turn in degrees, facing right) at this moment."""
    t = max(0.0, now - w.started)
    lift, turn, right = 0.0, 0.0, w.heading > 0
    if w.state == "walk":
        lift = abs(math.sin(t * 9.0)) * 4.0  # a little bob per step
    elif w.state == "jump":
        p = min(1.0, t / 0.8)
        lift = math.sin(p * math.pi) * SPRITE * 0.9
    elif w.state == "wave":
        turn = math.sin(t * 14.0) * 12.0
    elif w.state == "dance":
        lift = abs(math.sin(t * 7.0)) * 14.0
        right = int(t * 4) % 2 == 0
    elif w.state == "sleep":
        turn = 8.0
    return lift, turn, right


class Crowd:
    """The walkers on stream and what chat asked of them. Used on the render thread only."""

    def __init__(self):
        self.walkers: dict[str, Walker] = {}
        self.seen_at: float | None = None  # chat lines up to here are done
        self.version = -1
        self.last = 0.0

    def clear(self) -> None:
        self.walkers.clear()

    def come(self, key: str, name: str, now: float, settings: dict[str, Any], rnd=random) -> Walker:
        w = self.walkers.get(key)
        if w is None:
            most = int(number(settings, "most_walkers", 25, 1, 100))
            while len(self.walkers) >= most:
                del self.walkers[min(self.walkers, key=lambda k: self.walkers[k].seen)]
            num, glimmer = PICKS.of(key, name, rnd)
            edge = rnd.random() < 0.5
            w = Walker(key, name, num, glimmer, x=SPRITE / 2 if edge else W - SPRITE / 2,
                       heading=1.0 if edge else -1.0, seen=now, until=now + rnd.uniform(3.0, 8.0), started=now)
            self.walkers[key] = w
        w.name, w.seen = name, now
        return w

    def read_chat(self, settings: dict[str, Any], now: float, live: bool) -> None:
        if FEED.version == self.version:
            return
        self.version, lines = FEED.snapshot()
        if self.seen_at is None:  # what chat said before it was added doesn't bring walkers now
            self.seen_at = max((line.at for line in lines), default=0.0)
            return
        newest = self.seen_at
        for line in lines:
            if line.at <= self.seen_at:
                continue
            newest = max(newest, line.at)
            message = line.message
            if message.notice or not live or not message.user:
                continue
            key = f"{message.platform}:{message.user_id or message.user.lower()}"
            boss = bool(set(getattr(message, "badges", ()) or ()) & {"moderator", "broadcaster", "owner"})
            heard(self, key, message.user, message.text, now, settings, boss=boss)
        self.seen_at = newest

    def tidy(self, settings: dict[str, Any], now: float) -> None:
        idle_s = number(settings, "idle_minutes", 10, 1, 240) * 60
        for key in [k for k, w in self.walkers.items() if now - w.seen > idle_s]:
            del self.walkers[key]


def own_bot(now: float) -> str:
    """Your SprigCast chat bot's login (lower case), looked up at most once a minute; "" when there is none."""
    if now - _OWN_BOT["at"] >= 60.0:
        _OWN_BOT["at"] = now
        try:
            from sprigcast import chat_bot

            _OWN_BOT["name"] = str(chat_bot.bot_account() or "").strip().lower()
        except Exception:  # noqa: BLE001  (no bot, or no chat bot in this copy)
            _OWN_BOT["name"] = ""
    return _OWN_BOT["name"]


def hidden(name: str, settings: dict[str, Any], now: float = 0.0) -> bool:
    """A bot or an account you listed: it never walks (Hide These Accounts)."""
    who = name.strip().lstrip("@").lower()
    if not who:
        return True
    if settings.get("hide_bots", True) and (who in BOTS or who == own_bot(now)):
        return True
    extra = str(settings.get("hidden_accounts") or "").replace(";", ",").replace("\n", ",")
    return who in {n.strip().lstrip("@").lower() for n in extra.split(",") if n.strip()}


def heard(crowd: Crowd, key: str, name: str, text: str, now: float, settings: dict[str, Any], rnd=random,
          boss: bool = False) -> str:
    """One chat line: a walker comes (or stays), and a command does its thing. What it did, for tests."""
    if hidden(name, settings, now):
        return "hidden"
    w = crowd.come(key, name, now, settings, rnd)
    text = text.strip()
    if not text.startswith("!"):
        limit = int(number(settings, "bubble_letters", 40, 5, 200))
        if settings.get("bubbles", True) and len(text) <= limit:  # longer lines walk quietly (user 2026-12-08)
            w.bubble, w.bubble_until = text, now + BUBBLE_S
        return "chat"
    words = text[1:].split()
    command = words[0].lower() if words else ""
    walker_word = str(settings.get("command") or "walker").strip().lstrip("!").lower()
    if command in EMOTES:
        w.state, w.started = command, now
        w.until = now + {"jump": 0.8, "wave": 2.0, "dance": 3.0, "sleep": 5.0}[command]
        if command == "sleep":
            w.bubble, w.bubble_until = "z z z", now + 5.0
        return command
    if command == walker_word:
        return pick(w, " ".join(words[1:]), settings)
    def say(line: str) -> None:
        _say(settings, line)

    arena = walker_arena.ARENA
    if command == "duel" and settings.get("duels", False) and len(words) > 1:
        other = next((o for o in crowd.walkers.values()
                      if o.name.lower() == words[1].lstrip("@").lower() and o is not w), None)
        if other is None:
            return "no duel"
        stake = int(words[2]) if len(words) > 2 and words[2].isdigit() else 0
        return walker_arena.challenge(arena, w.key, w.name, other.key, other.name, stake, now, settings, say)
    if command == "accept" and arena.mode == "duel":
        done = walker_arena.accept(arena, w.key, now, say)
        if done == "fight":  # face each other for the bump
            other = crowd.walkers.get(arena.fighters[0])
            if other is not None:
                w.x = max(SPRITE / 2, min(W - SPRITE / 2, other.x + SPRITE * 0.8))
                other.heading, w.heading = 1.0, -1.0
        return done
    if command == "royale" and settings.get("royale", False) and boss:
        entry = int(words[1]) if len(words) > 1 and words[1].isdigit() else 0
        return walker_arena.open_royale(arena, entry, now, settings, say)
    if command == "join" and arena.mode == "royale":
        return walker_arena.join(arena, w.key, w.name, say)
    return "chat"


def arena(now: float | None = None) -> dict[str, Any]:
    """The duel or Battle Royale running now, for the picture (walker_arena.Arena.state): mode "" when none."""
    return walker_arena.ARENA.state(time.monotonic() if now is None else now)


def settle_arena(crowd: Crowd, settings: dict[str, Any], now: float, rnd=random) -> None:
    """Move the duel or Battle Royale on, and pose its walkers: the winner hops, the knocked out nap."""
    before = (walker_arena.ARENA.phase, walker_arena.ARENA.round)
    walker_arena.tick(walker_arena.ARENA, now, lambda line: _say(settings, line), rnd)
    a = walker_arena.ARENA
    if (a.phase, a.round) == before or not a.mode:
        return
    for key in a.out:
        w = crowd.walkers.get(key)
        if w is not None and w.state != "sleep":
            w.state, w.started, w.until = "sleep", now, now + walker_arena.DONE_S
    if a.phase == "done" and a.winner in crowd.walkers:
        w = crowd.walkers[a.winner]
        w.state, w.started, w.until = "jump", now, now + 1.4


def pick(w: Walker, wanted: str, settings: dict[str, Any]) -> str:
    current = find(str(w.num))
    if not wanted:
        count = len(village()) if not settings.get("only_caught", True) else JOURNALS.count(w.key)
        _say(settings, community.words(WHO, name=w.name, critter=current.name if current else "a critter",
                                       count=count, s="" if count == 1 else "s"))
        return "who"
    glimmer = wanted.lower().endswith(" glimmer") or wanted.lower().startswith("glimmer ")
    plain = wanted.lower().replace("glimmer", "").strip()
    kind = find(plain)
    if kind is None:
        _say(settings, community.words(NO_SUCH, name=w.name, wanted=plain[:30]))
        return "no such"
    if settings.get("only_caught", True) and not JOURNALS.caught(w.key, kind, glimmer):
        _say(settings, community.words(NOT_YOURS, name=w.name,
                                       critter=f"{kind.name} Glimmer" if glimmer else kind.name))
        return "not caught"
    w.num, w.glimmer = kind.num, glimmer
    PICKS.set(w.key, w.name, kind.num, glimmer)
    _say(settings, community.words(PICKED, name=w.name, critter=f"{kind.name} Glimmer" if glimmer else kind.name))
    return "picked"


def _say(settings: dict[str, Any], text: str) -> None:
    if settings.get("chat_replies", True):
        community.say(text)


# Pictures (made once, kept) ------------------------------------------------------------------------------------


class _Pictures:
    def __init__(self):
        self.sprites: dict[tuple, Any] = {}
        self.words: dict[tuple, Any] = {}

    def sprite(self, num: int, glimmer: bool, side: int, right: bool):
        key = (num, glimmer, side, right)
        made = self.sprites.get(key)
        if made is None:
            from PySide6.QtCore import Qt
            from PySide6.QtGui import QImage

            kind = find(str(num))
            image = QImage(str(_assets() / f"{kind.name.lower() if kind else ''}{'-glimmer' if glimmer else ''}.webp"))
            if image.isNull():
                return None
            image = _trimmed(image).scaledToHeight(side, Qt.TransformationMode.SmoothTransformation)
            if not right:  # the art faces right; a left-walker is its mirror
                image = image.flipped(Qt.Orientation.Horizontal) if hasattr(image, "flipped") else \
                    image.mirrored(True, False)
            made = self.sprites[key] = image
            if len(self.sprites) > 400:
                self.sprites.pop(next(iter(self.sprites)))
        return made

    def label(self, text: str, size: int, bubble: bool, colours: tuple[str, str]):
        key = (text, size, bubble, colours)
        made = self.words.get(key)
        if made is None:
            made = self.words[key] = _paint_words(text, size, bubble, colours)
            if len(self.words) > 300:
                self.words.pop(next(iter(self.words)))
        return made


def _trimmed(image):
    """The picture without its see-through border, so the name sits right over the critter's head."""
    from PySide6.QtGui import QImage

    image = image.convertToFormat(QImage.Format.Format_RGBA8888)
    alpha = np.frombuffer(image.constBits(), np.uint8).reshape(image.height(), image.bytesPerLine())
    alpha = alpha[:, 3:image.width() * 4:4]
    rows, cols = np.flatnonzero(alpha.max(axis=1) > 8), np.flatnonzero(alpha.max(axis=0) > 8)
    if not len(rows) or not len(cols):
        return image
    return image.copy(int(cols[0]), int(rows[0]), int(cols[-1] - cols[0] + 1), int(rows[-1] - rows[0] + 1))


def _paint_words(text: str, size: int, bubble: bool, colours: tuple[str, str]):
    """A name tag (outlined words) or a chat bubble (words on a rounded card), drawn once."""
    from PySide6.QtCore import QRectF, Qt
    from PySide6.QtGui import (
        QColor,
        QFont,
        QFontMetricsF,
        QImage,
        QPainter,
        QPainterPath,
        QPen,
    )

    font = QFont()
    font.setPixelSize(size)
    font.setBold(True)
    metrics = QFontMetricsF(font)
    pad = size * 0.5 if bubble else 3.0
    w = max(8, int(metrics.horizontalAdvance(text) + pad * 2 + 2))
    h = max(8, int(metrics.height() + pad * (1.2 if bubble else 2)))
    image = QImage(w, h, QImage.Format.Format_RGBA8888_Premultiplied)
    image.fill(Qt.GlobalColor.transparent)
    p = QPainter(image)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    text_colour, card_colour = QColor(colours[0]), QColor(colours[1])
    if bubble:
        p.setBrush(card_colour)
        p.setPen(Qt.PenStyle.NoPen)
        p.drawRoundedRect(QRectF(0, 0, w, h), h / 2.4, h / 2.4)
        p.setPen(text_colour)
        p.setFont(font)
        p.drawText(QRectF(0, 0, w, h), Qt.AlignmentFlag.AlignCenter, text)
    else:  # outlined, so a name reads over any game
        path = QPainterPath()
        path.addText(pad, pad + metrics.ascent(), font, text)
        p.setPen(QPen(QColor(0, 0, 0, 200), max(2.0, size / 6), Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap,
                      Qt.PenJoinStyle.RoundJoin))
        p.drawPath(path)
        p.fillPath(path, text_colour)
    p.end()
    return image


PICTURES = _Pictures()
_ASKED: list[tuple[str, int]] = []  # ("test", n) / ("clear", 0) from apps, done on the next frame
_SHOWN: list[dict] = []  # who's walking, for walkers.get (written on the render thread)


@register(KIND)
class ChatWalkersSource(Source):
    label = "Chat Walkers"
    defaults = {"most_walkers": 25, "idle_minutes": 10, "size": 100, "bubbles": True, "names": True,
                "command": "walker", "only_caught": True, "duels": False, "chat_replies": True,
                "royale": False, "duel_max_stake": walker_arena.STAKE_DEFAULT, "royale_join_s": walker_arena.JOIN_DEFAULT,
                "bubble_letters": 40, "hide_bots": True, "hidden_accounts": "",
                "text_color": "#f2f7f3", "card_color": "#151c19e0", "extension_code": ""}
    cards = (("Walkers", ("most_walkers", "idle_minutes", "size", "names", "bubbles", "bubble_letters", "text_color",
                           "card_color")),
             ("Hide These Accounts", ("hide_bots", "hidden_accounts")),
             ("Chat", ("command", "only_caught", "duels", "royale", "duel_max_stake", "royale_join_s", "chat_replies")),
             ("Twitch Extension", ("extension_code",)))
    placeholders = {"extension_code": "The 6-letter code from the extension's setup page",
                    "hidden_accounts": "Names, split by commas"}
    ranges = {"most_walkers": (1, 100, 1, ""), "idle_minutes": (1, 240, 1, "min"), "size": (40, 250, 5, "%"),
              "duel_max_stake": (0, 100000, 10, ""), "royale_join_s": (10, 300, 5, "s"),
              "bubble_letters": (5, 200, 5, "letters")}
    labels = {"royale": "Battle Royale", "duel_max_stake": "Most Stake", "royale_join_s": "Join Time",
              "bubble_letters": "Bubble Limit", "hide_bots": "Hide Chat Bots", "hidden_accounts": "Also Hide"}
    shows_when = {"duel_max_stake": ("duels", (True,)), "royale_join_s": ("royale", (True,)),
                  "bubble_letters": ("bubbles", (True,))}
    sleeps = True
    own_sprig = (W, H)  # added from + → Plugins, it gets its own sprig filling the canvas, on top
    tall_twin = (TALL_W, TALL_H)  # on a vertical canvas: a twin following this one, drawn the canvas's shape
    channel_order = painted.Frame.channel_order

    @classmethod
    def sample(cls, settings: dict[str, Any], detail: float = 1.0, simulation: str | None = None):
        """A few critters walking with their names, one saying something (the pop-up's Preview): no chat read."""
        from sprigcast.community import SAMPLE_NAMES

        s = {**cls.defaults, **settings}
        side = int(SPRITE * number(s, "size", 100, 40, 250) / 100)
        colours = (str(s.get("text_color") or "#f2f7f3"), str(s.get("card_color") or "#151c19e0"))
        floor = H - FLOOR
        gap = int(side * 1.6)  # a walker and its name tag each
        d = drawn.Drawn(W, H)
        for i, name in enumerate(SAMPLE_NAMES):
            kind = find(name)
            sprite = PICTURES.sprite(kind.num, False, side, i % 2 == 0) if kind else None
            if sprite is None:
                continue
            x = gap * (i + 0.5)  # close together at the left, so the Preview can show them big (Dew, V1 build 9)
            sw, sh = sprite.width(), sprite.height()
            top = floor - sh
            d.image(f"walker:{kind.num}:0:{side}:{int(i % 2 == 0)}", sprite, x - sw / 2, top, sw, sh)
            y = top
            if s.get("names", True):
                tag = PICTURES.label(name, max(12, side // 5), False, colours)
                y -= tag.height()
                d.image(f"walker-name:{name}:{side}:{colours}", tag, x - tag.width() / 2, y, tag.width(), tag.height())
            if i == 1 and s.get("bubbles", True):
                bubble = PICTURES.label("hi chat!", max(12, side // 5), True, colours)
                y -= bubble.height() + 4
                d.image(f"walker-bubble:hi:{side}:{colours}", bubble, x - bubble.width() / 2, y, bubble.width(),
                        bubble.height())
        band = min(H, int(side * 3.4) + 60)  # the walkers' strip along the bottom, so they read in a small card
        wide = min(W, max(gap * len(SAMPLE_NAMES), band * 2))  # only the walkers, not the whole width
        return d.paint().copy(0, H - band, wide, band)

    @classmethod
    def simulations(cls, settings: dict[str, Any]) -> list[tuple[str, str, str]]:
        return [(f"{p}:chat", "Chatters Walk In", p) for p in ("twitch", "youtube", "kick")]

    def simulate(self, simulation: str) -> bool:
        """Five made-up walkers come in (as walkers.test): no chat read or said, no pick saved."""
        if simulation not in {sid for sid, _, _ in self.simulations(self.settings)}:
            return False
        _ASKED.append(("test", 5))
        return True

    def __init__(self, source_id: str, settings: dict[str, Any]):
        super().__init__(source_id, settings)
        self.crowd = Crowd()
        self._empty_sent = False
        self._drew_at = 0.0
        self.status = "waiting for chat (while you're live)"
        if not self.follows:
            _LEADERS[source_id] = self

    @property
    def follows(self) -> str:
        """The leaf this vertical twin follows ('' for a leaf of its own)."""
        return str(self.settings.get("follows") or "")

    @property
    def size(self) -> tuple[int, int]:
        return (TALL_W, TALL_H) if self.follows else (W, H)

    def wake(self) -> None:
        self.crowd.seen_at = None  # what chat said while it was off screen brings nobody
        self._empty_sent = False

    def sleep(self) -> None:
        self.crowd.clear()

    def _asked(self, now: float) -> None:
        while _ASKED:
            what, count = _ASKED.pop(0)
            if what == "clear":
                self.crowd.clear()
            else:
                rnd = random.Random()
                for i in range(count):
                    self.crowd.come(f"test:{i}", f"Tester{i + 1}", now, self.settings, rnd)

    def _extension_picks(self, now: float) -> None:
        """Walkers viewers picked in the Twitch extension (it checked their Field Journal)."""
        picks = extension_link.LINK.picks
        while picks:
            got = picks.pop(0)
            user, kind = str(got.get("user") or ""), find(str(got.get("num") or ""))
            if not user.isdigit() or kind is None:
                continue
            key = f"twitch:{user}"
            glimmer = bool(got.get("glimmer"))
            name = str(got.get("name") or user)[:40]
            PICKS.set(key, name, kind.num, glimmer)
            w = self.crowd.walkers.get(key)
            if w is not None:
                w.num, w.glimmer = kind.num, glimmer
            log.info("chat walkers: a viewer picked a walker in the Twitch extension")

    def video_frame(self) -> np.ndarray | drawn.Drawn | None:
        now = time.monotonic()
        if self.follows:
            return self._follow(now)
        return self._lead(now, W, H)

    def _lead(self, now: float, width: int, height: int, squeeze: float = 1.0):
        """Read chat, walk the crowd (laid out 1920 wide) and draw it on a width x height picture."""
        if now - self.crowd.last < 1.0 / FPS - 0.002:
            return None
        dt = min(0.25, now - self.crowd.last) if self.crowd.last else 0.0
        self.crowd.last = now
        settings = self.settings
        self._asked(now)
        self._extension_picks(now)
        live = output_since("stream") is not None
        self.crowd.read_chat(settings, now, live)
        settle_arena(self.crowd, settings, now)
        self.crowd.tidy(settings, now)
        walkers = list(self.crowd.walkers.values())
        _SHOWN[:] = [{"name": w.name, "critter": (find(str(w.num)).name if find(str(w.num)) else ""),
                      "glimmer": w.glimmer} for w in walkers]
        if not walkers:
            self.status = "waiting for chat (while you're live)" if live else _off_air_words()
            if self._empty_sent:
                return None
            self._empty_sent = True
            return painted.clear_frame(width, height)
        self._empty_sent = False
        self.status = f"{len(walkers)} walking"
        for w in walkers:
            step(w, now, dt, W)
        return paint_walkers(walkers, settings, now, width, height, squeeze)

    def _follow(self, now: float):
        """A vertical canvas's twin (tall_twin): its leader's walkers, along the bottom of a tall picture, their
        walk squeezed to its width. Reads no chat and steps nobody: the leader does. A twin whose leader isn't on
        any bloom (Chat Walkers added only to a vertical bloom: Dew, build 51) leads itself instead."""
        leader = _LEADERS.get(self.follows)
        if leader is None:
            return self._lead(now, TALL_W, TALL_H, TALL_W / W)
        if now - self._drew_at < 1.0 / FPS - 0.002:
            return None
        self._drew_at = now
        walkers = list(leader.crowd.walkers.values())
        self.status = leader.status
        if not walkers:
            if self._empty_sent:
                return None
            self._empty_sent = True
            return painted.clear_frame(TALL_W, TALL_H)
        self._empty_sent = False
        return paint_walkers(walkers, leader.settings, now, TALL_W, TALL_H, TALL_W / W)


_CROWN_HOLDER: list = [0.0, -1.0, ""]  # [next look (time.monotonic()), file time, holder key or name]
_CROWN_PICTURES: dict = {}


def crown_holder(now: float | None = None) -> str:
    """Who holds the Fan Crown now, as "twitch:<id>" (or "name:<lower name>"), read from Fan Crown's own file every
    few seconds (user 2026-12-08: the holder's walker wears a crown). "" when nobody holds it or it isn't added."""
    t = time.monotonic() if now is None else now
    if t < _CROWN_HOLDER[0]:
        return _CROWN_HOLDER[2]
    _CROWN_HOLDER[0] = t + 3.0
    path = community.data_file("fan_crown.json")
    try:
        stamp = path.stat().st_mtime if path is not None and path.exists() else 0.0
    except OSError:
        stamp = 0.0
    if stamp != _CROWN_HOLDER[1]:
        _CROWN_HOLDER[1] = stamp
        holder = community.load_json(path).get("holder") or {} if stamp else {}
        uid, name = str(holder.get("id") or ""), str(holder.get("name") or "")
        _CROWN_HOLDER[2] = f"twitch:{uid}" if uid else (f"name:{name.lower()}" if name else "")
    return _CROWN_HOLDER[2]


def wears_crown(w, holder: str) -> bool:
    return bool(holder) and (w.key == holder or holder == f"name:{w.name.lower()}")


def _crown_picture(side: int):
    """A small gold crown (three points, a band, three gems), drawn once per walker size."""
    from PySide6.QtCore import QPointF, QRectF, Qt
    from PySide6.QtGui import QColor, QImage, QPainter, QPen, QPolygonF

    cw = max(12, round(side * 0.42))
    if cw in _CROWN_PICTURES:
        return _CROWN_PICTURES[cw]
    ch = round(cw * 0.72)
    image = QImage(cw, ch, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(Qt.GlobalColor.transparent)
    p = QPainter(image)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    m = cw * 0.06
    w, h = cw - 2 * m, ch - 2 * m
    body = QPolygonF([QPointF(m, m + h), QPointF(m, m + h * 0.3), QPointF(m + w * 0.25, m + h * 0.6),
                      QPointF(m + w * 0.5, m), QPointF(m + w * 0.75, m + h * 0.6), QPointF(m + w, m + h * 0.3),
                      QPointF(m + w, m + h)])
    p.setPen(QPen(QColor("#6b4a12"), max(1.0, cw * 0.05)))
    p.setBrush(QColor("#f4cc63"))
    p.drawPolygon(body)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor("#ffe8a3"))
    p.drawRect(QRectF(m + w * 0.06, m + h * 0.74, w * 0.88, h * 0.1))
    for gx, colour in ((0.25, "#ff6b5b"), (0.5, "#5ec8f2"), (0.75, "#4fd88f")):
        p.setBrush(QColor(colour))
        p.drawEllipse(QPointF(m + w * gx, m + h * 0.62), cw * 0.06, cw * 0.06)
    p.end()
    _CROWN_PICTURES[cw] = image
    return image


def paint_walkers(walkers: list, settings: dict[str, Any], now: float, width: int, height: int,
                  squeeze: float = 1.0):
    """The walkers on a width x height picture, along its bottom; squeeze maps their x (laid out 1920 wide)."""
    side = int(SPRITE * number(settings, "size", 100, 40, 250) / 100)
    colours = (str(settings.get("text_color") or "#f2f7f3"), str(settings.get("card_color") or "#151c19e0"))
    floor = height - FLOOR
    d = drawn.Drawn(width, height)
    holder = crown_holder(now)
    for w in sorted(walkers, key=lambda v: v.seen):  # the latest chatter on top
        x = w.x * squeeze
        lift, turn, right = pose(w, now)
        sprite = PICTURES.sprite(w.num, w.glimmer, side, right)
        if sprite is None:
            continue
        sw, sh = sprite.width(), sprite.height()
        top = floor - sh - lift
        d.save()
        d.translate(x, top + sh / 2)
        if turn:
            d.rotate(turn)
        d.image(f"walker:{w.num}:{int(w.glimmer)}:{side}:{int(right)}", sprite, -sw / 2, -sh / 2, sw, sh)
        if wears_crown(w, holder):  # (user 2026-12-08) the Fan Crown holder's critter wears a crown
            crown = _crown_picture(side)
            d.image(f"walker-crown:{crown.width()}", crown, -crown.width() / 2, -sh / 2 - crown.height() * 0.55,
                    crown.width(), crown.height())
        d.restore()
        y = top - (_crown_picture(side).height() * 0.55 if wears_crown(w, holder) else 0)
        if settings.get("names", True):
            tag = PICTURES.label(w.name[:25], max(12, side // 5), False, colours)
            y -= tag.height()
            d.image(f"walker-name:{w.name}:{side}:{colours}", tag, x - tag.width() / 2, y, tag.width(), tag.height())
        if w.bubble and now < w.bubble_until:
            bubble = PICTURES.label(w.bubble, max(12, side // 5), True, colours)
            y -= bubble.height() + 4
            bx = max(0.0, min(width - bubble.width(), x - bubble.width() / 2))
            d.image(f"walker-bubble:{w.bubble}:{side}:{colours}", bubble, bx, y, bubble.width(), bubble.height())
    return d if drawn.wanted() else d.picture()

def _off_air_words() -> str:
    """Off air is normal (V1 build 9 showed it as a problem): say when walkers come, and the Twitch extension's step."""
    extension_link.LINK.auth()  # the saved key (read once a run), so a paired extension says so after a restart
    if extension_link.LINK.status == "connected":
        return "Waiting: walkers come when you go live (Twitch extension paired)"
    return "Waiting: walkers come when you go live. Twitch extension: paste its code in Twitch Extension, then Connect"


# Twitch extension ----------------------------------------------------------------------------------------------


def connect_extension(values: dict[str, Any], secrets: dict[str, str], dialog=None) -> None:
    """Connect: swaps the setup page's code for this channel's key, then says how it went."""
    link = extension_link.LINK
    link.pair(str(values.get("extension_code") or ""))
    _tell_when_done(dialog, time.monotonic() + 15.0)


def disconnect_extension(values: dict[str, Any], secrets: dict[str, str], dialog=None) -> None:
    extension_link.LINK.forget()
    _tell(dialog, "Disconnected. The extension shows nothing new until you connect again.")


def _tell_when_done(dialog, until: float) -> None:
    from PySide6.QtCore import QTimer

    status = extension_link.LINK.status
    if status.startswith("connecting") and time.monotonic() < until:
        QTimer.singleShot(300, lambda: _tell_when_done(dialog, until))
        return
    _tell(dialog, "Connected! While you're live, viewers see your walkers and boards in the extension."
          if status == "connected" else status[:1].upper() + status[1:] + ".")


def _tell(dialog, text: str) -> None:
    from sprigcast.app import message
    from sprigcast.core.lang import tr

    message.information(dialog, tr("Twitch Extension"), tr(text))


ChatWalkersSource.card_buttons = {"Twitch Extension": (("Connect", connect_extension),
                                                       ("Disconnect", disconnect_extension))}


def extension_card_status() -> tuple[bool, str]:
    """(linked, words) for the Twitch Extension card: plain "Connected" when paired, else what the link says."""
    extension_link.LINK.auth()  # the saved key, read once a run: paired shows as connected off air too (Dew, V1 b10)
    status = extension_link.LINK.status
    return status.startswith("connected"), "" if status == "connected" else status[:1].upper() + status[1:]


ChatWalkersSource.card_status = {"Twitch Extension": extension_card_status}

_EXTENSION_KINDS = frozenset(extension_link.KINDS)


def extension_look(api) -> None:
    """Every 5 s on the UI thread: while live with Chat Walkers added, the extension hears what changed."""
    if api is None or output_since("stream") is None or not extension_link.LINK.auth():
        return
    found: dict[str, dict] = {}
    for source in api.col.sources:
        if source.kind in _EXTENSION_KINDS and source.kind not in found:
            found[source.kind] = source.settings
    if KIND not in found:
        return
    monthly = {kind: bool(settings.get("monthly_reset", True)) for kind, settings in found.items()}
    extension_link.LINK.tick(set(found), monthly, live=_live_parts(found))


def _loaded(kind: str):
    """The plugin's module as SprigCast loaded it (its added copy), or None. Never `sprigcast.store.<kind>`: importing
    that ran a second copy of the plugin beside the loaded one, with its own timer and state (PC live 2026-12-07:
    "break guard: viewer raid picks open" said twice, by sprigcast_plugin_break_guard and sprigcast.store.break_guard),
    so breaks, ads, the ending and raid picks could each run twice."""
    import sys

    from sprigcast.core.source import source_class

    try:
        return sys.modules.get(source_class(kind).__module__)
    except Exception:  # noqa: BLE001 (not loaded: its tab shows nothing)
        return None


def _live_parts(found: dict[str, dict]) -> dict:
    """Streamer Punishments' and Break & End Guard's state now, for the extension's tabs (only those added)."""
    import time

    now_mono, now_wall = time.monotonic(), time.time()
    out: dict = {}
    if "punishments" in found and (p := _loaded("punishments")) is not None:
        settings = {**p.PunishmentsSource.defaults, **found["punishments"]}
        menu = [[e.name, e.cost, "effect"] for e in p.parse_effects(settings.get("effects", ""))]
        menu += [[x.title, x.cost, "exercise"] for x in p.parse_exercises(settings.get("exercises", ""))]
        out["punish"] = extension_link.punish_view(menu, p.TRACK.now, list(p.TRACK.owed), dict(p.TRACK.totals),
                                                   now_mono, now_wall)
    if "break_guard" in found and (b := _loaded("break_guard")) is not None:
        settings = {**b.BreakGuardSource.defaults, **found["break_guard"]}
        g = b.GUARD
        with g.lock:
            guard = {"next_break": g.next_break if g.break_until is None else None, "break_until": g.break_until,
                     "end_at": g.end_at if not g.ended else None, "step": g.finish_step, "raid": g.raiding}
            picks = list(g.picks)
        cost = int(settings.get("raid_pick_cost", 500) or 500) if settings.get("viewer_raid_picks", False) else None
        out["stream"] = extension_link.stream_view(guard, picks, cost, now_mono, now_wall)
    return out


_EXTENSION_TIMER = community.every(5000, extension_look)


# Apps ----------------------------------------------------------------------------------------------------------


def _need(api) -> None:
    if not any(s.kind == KIND for s in api.col.sources):
        raise ApiError("not_found", "Add Chat Walkers first (+ → Plugins → Chat Walkers).")


def _get(api, data):
    _need(api)
    return {"walkers": list(_SHOWN)}


def _test(api, data):
    _need(api)
    try:
        count = max(1, min(100, int(data.get("count", 10))))
    except (TypeError, ValueError):
        count = 10
    _ASKED.append(("test", count))
    return {"sent": count}


def _clear(api, data):
    _need(api)
    _ASKED.append(("clear", 0))
    return {}


register_action("walkers.get", "Who's walking now, and as which critter.", {}, _get)
register_action("walkers.test", "Made-up walkers come in (even off air), to see how it looks.",
                {"count": "?how many (default 10)"}, _test)
register_action("walkers.clear", "Every walker walks off.", {}, _clear)
