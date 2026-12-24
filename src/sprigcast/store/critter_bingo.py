"""Critter Bingo: free bingo cards of Village Critters in the SprigCast Twitch extension. SprigCast calls a critter
every few seconds on its own scoreboard, every viewer's card marks itself, and the first to press Bingo with a full
line wins Chat Bot points (your "Leaves").

Add Critter Bingo (+ → Plugins → Critter Bingo) to the bloom you play in: it gets its own sprig with the scoreboard
(the critter just called, the ones before it, who has won). Start a game with Start Game on its card, the Stream Deck
or Control API (bingo.start), or let Play Again start the next one by itself. Viewers open the extension on Twitch
(the Bingo tab): every viewer gets their own card for each game, made from the game and their Twitch id, so nobody
can swap theirs and SprigCast can check a Bingo without keeping any cards.

    Card Size        3 x 3, 4 x 4 or 5 x 5 (the middle is free)
    Critters a Game  how many critters can be called in a game (30): fewer, Bingo comes sooner
    Calls Every      seconds between calls (15)
    First Prize      points for the first Bingo (500); the next ones get half the one before
    Winners          how many Bingos end the game (3)
    Play Again       start the next game by itself, after a short break (off)

Cards cost nothing and need no Bits. Prizes need the Chat Bot's points on for Twitch; without them, Bingo still plays
for the fun of it.

A SprigCast store plugin: add it from Tools → Plugin store.
"""

from __future__ import annotations

import logging
import random
import threading
import time
from typing import Any

import numpy as np

from sprigcast import community
from sprigcast.control.native import ApiError, register_action
from sprigcast.core import painted
from sprigcast.core.source import Source, register

log = logging.getLogger(__name__)

PLUGIN = {"id": "critter_bingo", "name": "Critter Bingo", "version": 70, "adds": "Source", "platforms": ("twitch",),
          "works_with": "The SprigCast Twitch extension",
          "about": "Free critter bingo cards in the Twitch extension: SprigCast calls critters, first full line wins points.",
          "new": "New: free bingo cards in the SprigCast Twitch extension."}

KIND = "critter_bingo"
W, H = 560, 330
SIZES = (("3", "3 x 3"), ("4", "4 x 4"), ("5", "5 x 5 (middle free)"))
SHOWN_BEFORE = 6  # the calls before the last one, on the scoreboard
SLEEP_AFTER_S = 15.0  # the scoreboard not drawn this long (not in the bloom on screen): no calls, no new games

_LOCK = threading.Lock()
GAME: dict[str, Any] = {"round": "", "pool": [], "called": [], "winners": [], "next": 0.0, "over": True,
                        "ended": 0.0, "size": 4, "next_wall": 0}
_SETTINGS: dict[str, Any] = {}
_SEEN = [float("-inf")]  # when the scoreboard was last drawn


def _n(settings: dict[str, Any], key: str, default: float, low: float, high: float) -> float:
    try:
        return min(high, max(low, float(settings.get(key, default))))
    except (TypeError, ValueError):
        return default


# Cards: the same numbers here and in the extension (frontend/app.js bingoCard) --------------------------------


def fnv(text: str) -> int:
    """FNV-1a, 32 bits, of the text's UTF-8."""
    h = 0x811C9DC5
    for byte in text.encode("utf-8"):
        h = ((h ^ byte) * 0x01000193) & 0xFFFFFFFF
    return h


def mulberry(seed: int):
    """mulberry32: a tiny random number maker JavaScript can match bit for bit. Numbers in 0..1."""
    state = [seed & 0xFFFFFFFF]

    def imul(a: int, b: int) -> int:
        return (a * b) & 0xFFFFFFFF

    def next_number() -> float:
        state[0] = (state[0] + 0x6D2B79F5) & 0xFFFFFFFF
        a = state[0]
        t = imul(a ^ (a >> 15), 1 | a)
        t = ((t + imul(t ^ (t >> 7), 61 | t)) & 0xFFFFFFFF) ^ t
        return ((t ^ (t >> 14)) & 0xFFFFFFFF) / 4294967296

    return next_number


def pick(items: list, count: int, seed_text: str) -> list:
    """`count` of `items`, in a shuffled order made from seed_text (a partial Fisher-Yates)."""
    rand = mulberry(fnv(seed_text))
    out = list(items)
    count = min(count, len(out))
    for i in range(count):
        j = i + int(rand() * (len(out) - i))
        out[i], out[j] = out[j], out[i]
    return out[:count]


def village_nums() -> list[int]:
    return [num for num, _name, _art in community.village()]


def pool_of(round_id: str, count: int) -> list[int]:
    """The critters a game can call (village numbers)."""
    return pick(village_nums(), count, f"{round_id}:pool")


def card_of(round_id: str, uid: str, pool: list[int], size: int) -> list[int]:
    """A viewer's card, row by row (0: the free middle of a 5 x 5)."""
    cells = size * size - (1 if size == 5 else 0)
    chosen = pick(pool, cells, f"{round_id}:{uid}")
    if size == 5:
        chosen.insert(12, 0)
    return chosen


def has_bingo(card: list[int], called: set[int], size: int) -> bool:
    marked = [n == 0 or n in called for n in card]
    lines = [[r * size + c for c in range(size)] for r in range(size)]
    lines += [[r * size + c for r in range(size)] for c in range(size)]
    lines += [[i * size + i for i in range(size)], [i * size + size - 1 - i for i in range(size)]]
    return any(all(marked[i] for i in line) for line in lines)


# The game -------------------------------------------------------------------------------------------------------


def prize_for(settings: dict[str, Any], place: int) -> int:
    """Points for the `place`th Bingo (1 = first): half the one before."""
    return int(_n(settings, "prize", 500, 0, 10_000_000)) >> max(0, place - 1)


def start(settings: dict[str, Any] | None = None, now: float | None = None) -> str:
    settings = {**CritterBingoSource.defaults, **(settings or _SETTINGS)}
    now = time.monotonic() if now is None else now
    size = int(_n(settings, "size", 4, 3, 5))
    cells = size * size - (1 if size == 5 else 0)
    count = int(_n(settings, "pool", 30, 12, 80))
    round_id = f"{random.randrange(36**6):06x}"
    pool = pool_of(round_id, max(count, cells))
    if len(pool) < cells:
        return "Critter Bingo needs the Village Critters (Critter Catch's art)."
    with _LOCK:
        GAME.update(round=round_id, pool=pool, called=[], winners=[], over=False, ended=0.0, size=size,
                    next=now + 6.0, next_wall=int(time.time() + 6))
    log.info("critter bingo: a game started")
    if settings.get("say_chat", True):
        community.say("Critter Bingo is starting! Open the SprigCast extension under the video for your free card.")
    return ""


def call(settings: dict[str, Any], now: float) -> int | None:
    """The next critter called (its number), or None when every one is out."""
    with _LOCK:
        left = [n for n in GAME["pool"] if n not in GAME["called"]]
        if GAME["over"] or not left:
            return None
        num = random.choice(left)
        GAME["called"].append(num)
        gap = _n(settings, "call_s", 15, 5, 120)
        GAME["next"] = now + gap
        GAME["next_wall"] = int(time.time() + gap)
        return num


def end(now: float, why: str = "") -> None:
    with _LOCK:
        if GAME["over"]:
            return
        GAME.update(over=True, ended=now, next_wall=0)
    log.info("critter bingo: a game ended%s", f" ({why})" if why else "")


def tick(_api=None, now: float | None = None) -> None:
    """Every second on the UI thread: the next call when it's time; Play Again's next game."""
    settings = dict(_SETTINGS)
    now = time.monotonic() if now is None else now
    if not settings or now - _SEEN[0] > SLEEP_AFTER_S:
        return
    if not GAME["over"] and now >= GAME["next"]:
        if call(settings, now) is None:
            end(now, "every critter called")
    elif GAME["over"] and settings.get("again", False) and GAME["round"]:
        if now - GAME["ended"] >= _n(settings, "again_s", 60, 15, 3600):
            start(settings, now)


_TIMER = community.every(1000, tick)


def from_viewer(key: str, name: str, round_id: str, now: float | None = None) -> str:
    """Bingo pressed in the Twitch extension (extension_acts, the UI thread): the card is checked. What to tell
    the viewer."""
    settings = {**CritterBingoSource.defaults, **_SETTINGS}
    if not _SETTINGS:
        return "Critter Bingo isn't on screen right now."
    now = time.monotonic() if now is None else now
    uid = key.partition(":")[2]
    with _LOCK:
        if round_id != GAME["round"]:
            return "That card is from another game. Your new card is up now."
        if GAME["over"]:
            return "This game is over. Watch for the next one!"
        if any(w[0] == key for w in GAME["winners"]):
            return "You already got Bingo this game!"
        card = card_of(GAME["round"], uid, GAME["pool"], GAME["size"])
        if not has_bingo(card, set(GAME["called"]), GAME["size"]):
            return "Not yet: you need a full line (across, down or corner to corner)."
        GAME["winners"].append((key, str(name)[:40]))
        place = len(GAME["winners"])
        last = place >= int(_n(settings, "winners", 3, 1, 20))
    prize = prize_for(settings, place)
    given = 0
    if prize:
        from sprigcast import chat_bot

        given = chat_bot.reward(key, prize, name, "Critter Bingo")
    if settings.get("say_chat", True):
        won = f" and wins {given:,} points" if given else ""
        community.say(f"BINGO! {name} got a full line{won}!")
    if last:
        end(now, "enough winners")
    log.info("critter bingo: a viewer got Bingo (place %d)", place)
    places = {1: "first", 2: "second", 3: "third"}
    return f"BINGO! You're {places.get(place, f'number {place}')}" + (f" and won {given:,} points!" if given else "!")


def extension_view(now: float, wall: float) -> dict | None:
    """For the extension's Bingo tab: the game (its id makes each card), what's called, who won."""
    with _LOCK:
        if not GAME["round"]:
            return None
        return {"round": GAME["round"], "count": len(GAME["pool"]), "size": GAME["size"],
                "called": list(GAME["called"]), "winners": [w[1] for w in GAME["winners"]][:10],
                "over": GAME["over"], "next": 0 if GAME["over"] else GAME["next_wall"]}


# The scoreboard -------------------------------------------------------------------------------------------------


def _art(num: int):
    from PySide6.QtGui import QImage

    critter = next((c for c in community.village() if c[0] == num), None)
    path = community.sample_art(critter[2]) if critter else ""
    return (QImage(path), critter[1]) if path else (None, critter[1] if critter else "")


def _color(text: str, default: str):
    """"#rrggbb" or "#rrggbbaa" (SprigCast's colour boxes keep the see-through last; Qt reads it first)."""
    from PySide6.QtGui import QColor

    text = str(text or default).strip()
    if len(text) == 9 and text.startswith("#"):
        color = QColor(text[:7])
        color.setAlpha(int(text[7:], 16))
        return color
    color = QColor(text)
    return color if color.isValid() else _color(default, default)


def paint_board(view: dict, settings: dict[str, Any], detail: float = 1.0):
    from PySide6.QtCore import QRectF, Qt
    from PySide6.QtGui import QColor, QFont

    image, p = painted.canvas(W, H, detail)
    try:
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(_color(settings.get("card_color"), "#151c19e8"))
        p.drawRoundedRect(QRectF(0, 0, W, H), 26, 26)
        accent = _color(settings.get("accent_color"), "#f5c842")

        def text(x, y, w, h, words, size, color, weight=QFont.Weight.Bold, align=Qt.AlignmentFlag.AlignLeft):
            font = QFont("Nunito")
            font.setPixelSize(size)
            font.setWeight(weight)
            p.setFont(font)
            p.setPen(QColor(color))
            p.drawText(QRectF(x, y, w, h), int(align | Qt.AlignmentFlag.AlignVCenter), words)

        text(26, 14, 300, 40, "CRITTER BINGO", 30, accent, QFont.Weight.Black)
        called = view.get("called") or []
        status = "Game over" if view.get("over") else (f"Call {len(called)} of {view.get('count', 0)}" if called
                                                        else "Starting…")
        text(W - 236, 14, 210, 40, status, 22, "#cfe3d6", align=Qt.AlignmentFlag.AlignRight)
        # the critter just called, big, in a gold ring
        p.setBrush(QColor(255, 255, 255, 18))
        p.setPen(Qt.PenStyle.NoPen)
        p.drawEllipse(QRectF(26, 66, 170, 170))
        if called:
            art, name = _art(called[-1])
            if art is not None and not art.isNull():
                p.drawImage(QRectF(40, 80, 142, 142), art)
            text(206, 92, W - 230, 50, name, 40, "#ffffff", QFont.Weight.Black)
            text(206, 140, W - 230, 30, "just called: mark it on your card", 20, "#9fb8a8")
        else:
            text(206, 104, W - 230, 60, "Get your free card\nin the SprigCast extension", 22, "#ffffff")
        # the calls before it
        before = list(reversed(called[:-1]))[:SHOWN_BEFORE]
        for i, num in enumerate(before):
            x = 206 + i * 56
            p.setBrush(QColor(255, 255, 255, 22))
            p.setPen(Qt.PenStyle.NoPen)
            p.drawEllipse(QRectF(x, 182, 50, 50))
            art, _ = _art(num)
            if art is not None and not art.isNull():
                p.drawImage(QRectF(x + 4, 186, 42, 42), art)
        winners = view.get("winners") or []
        line = ("Bingo: " + ", ".join(winners[:4])) if winners else "Open the SprigCast extension under the video to play"
        p.setBrush(QColor(0, 0, 0, 70))
        p.drawRoundedRect(QRectF(18, H - 76, W - 36, 56), 18, 18)
        text(36, H - 76, W - 72, 56, line, 22, accent if winners else "#cfe3d6")
    finally:
        p.end()
    return image


SAMPLE_VIEW = {"round": "sample", "count": 30, "size": 4, "called": [1, 7, 13, 22, 28, 40, 4], "winners": ["Fern"],
               "over": False}


@register(KIND)
class CritterBingoSource(Source):
    label = "Critter Bingo"
    defaults = {"size": "4", "pool": 30, "call_s": 15, "prize": 500, "winners": 3, "again": False, "again_s": 60,
                "say_chat": True, "card_color": "#151c19e8", "accent_color": "#f5c842"}
    ranges = {"pool": (12, 80, 1, ""), "call_s": (5, 120, 1, "s"), "prize": (0, 10_000_000, 50, ""),
              "winners": (1, 20, 1, ""), "again_s": (15, 3600, 5, "s")}
    choices = {"size": SIZES}
    labels = {"size": "Card Size", "pool": "Critters a Game", "call_s": "Calls Every", "prize": "First Prize (points)",
              "winners": "Winners a Game", "again": "Play Again By Itself", "again_s": "Break Between Games",
              "say_chat": "Say It In Chat", "card_color": "Card Color", "accent_color": "Accent Color"}
    cards = (("The Game", ("size", "pool", "call_s")), ("Prizes", ("prize", "winners")),
             ("Play Again", ("again", "again_s", "say_chat")))
    steps = (("The Game", ("size", "pool", "call_s")), ("Prizes", ("prize", "winners")),
             ("Play Again", ("again", "again_s", "say_chat")))
    sleeps = True
    keeps_picture = True
    sharp = True
    own_sprig = (W, H)
    own_sprig_corner = "top_right"
    own_sprig_height = 0.3
    channel_order = painted.Frame.channel_order

    @classmethod
    def sample(cls, settings: dict[str, Any], detail: float = 1.0):
        return paint_board(SAMPLE_VIEW, {**cls.defaults, **settings}, detail)

    @classmethod
    def simulations(cls, settings: dict[str, Any]) -> list[tuple[str, str, str]]:
        return [("twitch:bingo", "A Game With a Winner", "twitch")]

    def simulate(self, simulation: str) -> bool:
        if simulation != "twitch:bingo":
            return False
        start(self.settings)
        with _LOCK:
            GAME["called"] = list(GAME["pool"][:8])
            GAME["winners"] = [("test:1", "Fern")]
        return True

    def __init__(self, source_id: str, settings: dict[str, Any]):
        super().__init__(source_id, settings)
        self._frame = painted.Frame()
        self._card = painted.Aside(self._frame)
        self.status = "no game yet"
        self._remember()

    def _remember(self) -> None:
        _SETTINGS.clear()
        _SETTINGS.update({**self.defaults, **self.settings})

    @property
    def size(self) -> tuple[int, int]:
        return W, H

    def update(self, settings: dict[str, Any]) -> None:
        super().update(settings)
        self._remember()
        self._card.forget()

    def wake(self) -> None:
        self._remember()

    def sleep(self) -> None:
        self._frame.release()

    def video_frame(self) -> np.ndarray | None:
        _SEEN[0] = time.monotonic()
        with _LOCK:
            view = {"round": GAME["round"], "count": len(GAME["pool"]), "called": list(GAME["called"]),
                    "winners": [w[1] for w in GAME["winners"]], "over": GAME["over"]}
        self.status = "no game yet" if not view["round"] else "game over" if view["over"] else "playing"
        key = (view["round"], len(view["called"]), tuple(view["winners"]), view["over"],
               self.settings.get("card_color"), self.settings.get("accent_color"), self.detail)
        return self._card.picture(key, paint_board, view, dict(self.settings), self.detail)


def _need(api) -> None:
    if not any(s.kind == KIND for s in api.col.sources):
        raise ApiError("not_found", "Add Critter Bingo first (+ → Plugins → Critter Bingo).")


def _start(api, data):
    _need(api)
    why = start()
    if why:
        raise ApiError("not_ready", why)
    return {"round": GAME["round"]}


def _call(api, data):
    _need(api)
    num = call({**CritterBingoSource.defaults, **_SETTINGS}, time.monotonic())
    return {"called": num}


def _stop(api, data):
    _need(api)
    end(time.monotonic(), "stopped")
    return {}


def _get(api, data):
    return extension_view(time.monotonic(), time.time()) or {"round": None}


register_action("bingo.start", "Start a game of Critter Bingo.", {}, _start)
register_action("bingo.call", "Call the next critter now.", {}, _call)
register_action("bingo.stop", "End the game of Critter Bingo.", {}, _stop)
register_action("bingo.get", "The game of Critter Bingo now.", {}, _get)
