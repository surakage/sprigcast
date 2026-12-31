"""What SprigCast's chat games share (Tier Vote, Picture Peek, Letter Race, Pond Cast): reading the chat
SprigCast already has, Leaves through the Chat Bot, monthly boards that start again on the 1st and keep each
viewer's best, and the card's frame. No Qt at import (the card helpers import it when they draw).
"""

from __future__ import annotations

import logging
import re
from typing import Any, Callable, Iterable

log = logging.getLogger(__name__)

PLACES = ("twitch", "youtube", "kick", "tiktok")  # TikTok chat comes and goes through the TikFinity app
PLACE_COLORS = {"twitch": "#9146ff", "youtube": "#ff2d48", "kick": "#3ccf12"}
MODS = {"moderator", "broadcaster", "owner"}
# TikTok is off unless a game turns it on and lists it: TikFinity lets only two lines out every fifteen seconds.
PLACE_DEFAULTS = {"play_twitch": True, "play_youtube": True, "play_kick": True, "play_tiktok": False}
PLACE_LABELS = {"play_twitch": "Twitch", "play_youtube": "YouTube", "play_kick": "Kick", "play_tiktok": "TikTok"}
LOOK_DEFAULTS = {"text_color": "#f2f7f3", "card_color": "#151c19e8", "accent_color": "#8fd16a", "font": ""}


def key_of(message) -> str:
    return f"{message.platform}:{getattr(message, 'user_id', '') or str(message.user).lower()}"


def is_mod(message) -> bool:
    return bool(MODS & set(getattr(message, "badges", ()) or ()))


def plain(text: str) -> str:
    """Lowercase letters, digits and single spaces: how guesses and answers are compared."""
    text = re.sub(r"[^a-z0-9 ]+", " ", str(text or "").lower().replace("&", " and "))
    return " ".join(w for w in text.split() if w not in ("the", "a", "an"))


class ChatReader:
    """New chat lines since the last look (the first look only marks where chat is), from the places that play."""

    def __init__(self):
        self.version = -1
        self.seen: float | None = None

    def reset(self) -> None:
        self.version, self.seen = -1, None

    def new(self, feed, settings: dict[str, Any]) -> list:
        if feed.version == self.version:
            return []
        self.version, lines = feed.snapshot()
        if self.seen is None:
            self.seen = max((line.at for line in lines), default=0.0)
            return []
        out, newest = [], self.seen
        for line in lines:
            if line.at <= self.seen:
                continue
            newest = max(newest, line.at)
            message = line.message
            if message.notice or getattr(message, "ignored", "") or message.platform not in PLACES \
                    or not settings.get(f"play_{message.platform}", PLACE_DEFAULTS[f"play_{message.platform}"]):
                continue
            out.append(message)
        self.seen = newest
        return out


def places(settings: dict[str, Any]) -> tuple[str, ...]:
    on = tuple(p for p in PLACES if settings.get(f"play_{p}", PLACE_DEFAULTS[f"play_{p}"]))
    try:
        from sprigcast import chat_extras

        live = chat_extras.live_places()
    except Exception:  # noqa: BLE001
        live = None
    return on if live is None else tuple(p for p in on if p in live)


def say(text: str, settings: dict[str, Any], where: Iterable[str] | None = None, what: str = "chat game") -> None:
    if not text:
        return
    try:
        from sprigcast import chat_bot

        chat_bot.say(text, tuple(where) if where is not None else places(settings), what=what)
    except Exception:  # noqa: BLE001
        log.debug("chat game: nothing said", exc_info=True)


def named(names: list[str], most: int = 6) -> str:
    """"Fern, Ivy and 3 more": a chat line's names, however many answered."""
    more = len(names) - most
    return ", ".join(names[:most]) + (f" and {more} more" if more > 0 else "")


class Verdicts:
    """Right or wrong, told to each viewer in the chat they answered in (user 2026-12-30 "all plugin games give feed
    back if right or wrong"). One answer gets its own words; answers that come close together share a line, so a busy
    chat isn't flooded and no platform's limit is met. The words never hold the answer."""

    EVERY_S = {"youtube": 60.0, "tiktok": 15.0}  # YouTube lines cost quota, TikFinity lets two out every 15 seconds
    WHAT = "right or wrong"  # chat_bot.ANSWER_LINES: YouTube gives these a small share of the day's lines

    def __init__(self, every_s: float = 4.0):
        self.every_s = every_s
        self.waiting: dict[str, dict[str, dict[str, str]]] = {}  # place -> the many words -> {name: their own words}
        self.said_at: dict[str, float] = {}
        self.told: dict[tuple[str, str, str], float] = {}

    def add(self, place: str, name: str, alone: str, many: str, now: float = 0.0, once_s: float = 0.0) -> None:
        """`alone`: the line when nobody else answered; `many`: the shared one, with {names}. `once_s`: say this to
        them again only after so long."""
        if once_s:
            who = (place, name, many)
            if now - self.told.get(who, float("-inf")) < once_s:
                return
            if len(self.told) > 500:
                self.told.clear()
            self.told[who] = now
        self.waiting.setdefault(place, {}).setdefault(many, {})[name] = alone

    def clear(self) -> None:
        """The puzzle is over: what wasn't said yet is about an answer everyone now knows."""
        self.waiting.clear()

    def tell(self, settings: dict[str, Any], now: float) -> None:
        for place in list(self.waiting):
            if now - self.said_at.get(place, float("-inf")) < self.EVERY_S.get(place, self.every_s):
                continue
            kinds = self.waiting.pop(place)
            self.said_at[place] = now
            say(" ".join(next(iter(who.values())) if len(who) == 1 else many.replace("{names}", named(list(who)))
                         for many, who in kinds.items()), settings, (place,), what=self.WHAT)


def reward(key: str, name: str, leaves: int, settings: dict[str, Any], why: str) -> int:
    if not settings.get("give_leaves", True) or leaves <= 0:
        return 0
    try:
        from sprigcast import chat_bot

        return chat_bot.reward(key, leaves, name, why)
    except Exception:  # noqa: BLE001
        log.debug("chat game: no Leaves given", exc_info=True)
        return 0


def spend(key: str, amount: int) -> bool:
    """Take a Chat Bot points entry fee (True with nothing to pay, or when Points are off)."""
    if amount <= 0:
        return True
    try:
        from sprigcast import chat_bot

        if not chat_bot.load()["points"]["enabled"]:
            return True
        if chat_bot.spend(key, amount):
            chat_bot.save_points()
            return True
        return False
    except Exception:  # noqa: BLE001
        return True


def live_now() -> bool:
    from sprigcast.plugin_hooks import output_since

    return output_since("stream") is not None


class Board:
    """A game's boards, per Twitch account: this month's (key -> {"name", "score", "plays", "first"}, starts again
    each month, the winner kept) and each viewer's best single round (key -> {"name", "best", "at"}, never reset)."""

    def __init__(self, path=None, load: Callable[[Any], dict] | None = None,
                 save: Callable[[Any, dict], None] | None = None):
        self.path, self._save = path, save
        data = (load(path) if load and path is not None else {}) or {}
        self.month = str(data.get("month") or "")
        self.rows: dict[str, dict] = dict(data.get("rows") or {})
        self.best: dict[str, dict] = dict(data.get("best") or {})
        self.winners: list[dict] = list(data.get("winners") or [])[-24:]
        self.extra: dict[str, Any] = dict(data.get("extra") or {})  # a game's own kept things (a dex, a deck)

    def save(self) -> None:
        if self._save is not None and self.path is not None:
            self._save(self.path, {"month": self.month, "rows": self.rows, "best": self.best,
                                   "winners": self.winners[-24:], "extra": self.extra})

    def turn_month(self, month: str, monthly: bool = True) -> dict | None:
        if not self.month:
            self.month = month
            return None
        if month == self.month or not monthly:
            return None
        winner = None
        if self.rows:
            key, row = min(self.rows.items(), key=lambda kv: (-kv[1].get("score", 0), kv[1].get("first", 0)))
            winner = {"month": self.month, "key": key, "name": row.get("name", ""), "score": row.get("score", 0)}
            self.winners.append(winner)
        self.month, self.rows = month, {}
        self.save()
        return winner

    def add(self, key: str, name: str, score: int, now: float) -> None:
        """One round's score for a viewer: onto this month's board, and their best if it beats it."""
        row = self.rows.setdefault(key, {"name": name, "score": 0, "plays": 0, "first": now})
        row.update(name=name, score=row["score"] + int(score), plays=row["plays"] + 1)
        best = self.best.get(key)
        if best is None or int(score) > int(best.get("best", 0)):
            self.best[key] = {"name": name, "best": int(score), "at": now}

    def ranked(self) -> list[tuple[str, dict]]:
        return sorted(self.rows.items(), key=lambda kv: (-kv[1].get("score", 0), kv[1].get("first", 0)))

    def rank(self, key: str) -> int:
        return next((i for i, (k, _) in enumerate(self.ranked(), 1) if k == key), 0)

    def top(self, count: int = 10) -> list[dict]:
        return [{"name": r["name"], "score": r["score"]} for _k, r in self.ranked()[:count]]


def account_board(name: str) -> Board:
    """A Board kept per Twitch account (plugins-data/accounts/twitch-<login>/<name>), like the other plugins'."""
    from sprigcast import community

    def make(obj, path):
        Board.__init__(obj, path, community.load_json, community.save_json)

    board = Board(community.account_file(name), community.load_json, community.save_json)
    return community.board(name, board, make)


def turn_month(board: Board, settings: dict[str, Any], game: str, now_wall: float) -> None:
    from sprigcast import community

    winner = board.turn_month(community.month_of(now_wall), bool(settings.get("monthly_reset", True)))
    if winner and settings.get("say_winner", True):
        say(f"{winner['name']} won {game} for {community.month_name(winner['month'])} with {winner['score']:,}!",
            settings)


def extension_rows(data: dict) -> list[tuple[str, int]]:
    """This month's board from a Board file, for the Twitch extension."""
    rows = sorted((data.get("rows") or {}).values(), key=lambda r: (-r.get("score", 0), r.get("first", 0)))
    return [(r.get("name", ""), r.get("score", 0)) for r in rows]


# The card -------------------------------------------------------------------------------------------------------

class Pen:
    """A painter's text and colour helpers in a game card's look."""

    def __init__(self, p, settings: dict[str, Any]):
        from PySide6.QtGui import QColor

        from sprigcast.core.style import qcolor

        self.p = p
        self.text_color = qcolor(str(settings.get("text_color") or "#f2f7f3"))
        self.accent = qcolor(str(settings.get("accent_color") or "#8fd16a"))
        self.gold = QColor("#f2b84b")
        self.dim = QColor(self.text_color.red(), self.text_color.green(), self.text_color.blue(), 200)
        self.family = str(settings.get("font") or "") or "Nunito"

    def font(self, size: float, weight=None):
        from PySide6.QtGui import QFont

        f = QFont(self.family)
        f.setPixelSize(max(1, round(size)))
        f.setWeight(weight if weight is not None else QFont.Weight.Bold)
        return f

    def width(self, words: str, size: float, weight=None) -> float:
        from PySide6.QtGui import QFontMetricsF

        return QFontMetricsF(self.font(size, weight)).horizontalAdvance(words)

    def fit(self, words: str, size: float, room: float, weight=None) -> float:
        while size > 10 and self.width(words, size, weight) > room:
            size -= 1
        return size

    def short(self, words: str, size: float, room: float, weight=None) -> str:
        """The words, with their end cut to "…" when they'd need to be smaller than `size` to fit."""
        if self.width(words, size, weight) <= room:
            return words
        while words and self.width(words + "…", size, weight) > room:
            words = words[:-1]
        return words.rstrip(" _-") + "…"

    def text(self, rect, words: str, size: float, color=None, align=None, weight=None, fit: bool = True) -> None:
        from PySide6.QtCore import Qt

        if fit:
            size = self.fit(words, size, rect.width(), weight)
            words = self.short(words, size, rect.width(), weight)  # at the smallest size it ends in "…", never spills
        self.p.setFont(self.font(size, weight))
        self.p.setPen(color if color is not None else self.text_color)
        align = align if align is not None else Qt.AlignmentFlag.AlignLeft
        self.p.drawText(rect, int(align | Qt.AlignmentFlag.AlignVCenter), words)


def frame(p, w: int, h: int, settings: dict[str, Any], title: str, right: str = "", bottom: str = "") -> Pen:
    """The card's glass, its title (top left), a line top right and a line along the bottom."""
    from PySide6.QtCore import QRectF, Qt
    from PySide6.QtGui import QColor, QFont, QPainterPath, QPen

    from sprigcast.core.style import qcolor

    pen = Pen(p, settings)
    card = QPainterPath()
    card.addRoundedRect(QRectF(4, 4, w - 8, h - 8), 44, 44)
    p.fillPath(card, qcolor(str(settings.get("card_color") or "#151c19e8")))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.setPen(QPen(QColor(143, 209, 106, 70), 3))
    p.drawPath(card)
    pen.text(QRectF(48, 30, w * 0.55, 70), title, 52, pen.accent, weight=QFont.Weight.Black)
    if right:
        pen.text(QRectF(w * 0.5, 36, w * 0.5 - 48, 60), right, 28, align=Qt.AlignmentFlag.AlignRight)
    if bottom:
        pen.text(QRectF(48, h - 84, w - 96, 50), bottom, 28, pen.dim, weight=QFont.Weight.DemiBold)
    return pen


def panel(p, pen: Pen, rect, lines: list[tuple[str, float, Any]]) -> None:
    """A dark panel over the card with centred lines [(words, size, colour)], for results and waiting."""
    from PySide6.QtCore import QRectF, Qt
    from PySide6.QtGui import QColor, QPainterPath, QPen

    path = QPainterPath()
    path.addRoundedRect(rect, 36, 36)
    p.fillPath(path, QColor(16, 22, 19, 244))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.setPen(QPen(pen.gold, 3))
    p.drawPath(path)
    total = sum(size * 1.45 for _w, size, _c in lines)
    y = rect.y() + (rect.height() - total) / 2
    for words, size, color in lines:
        pen.text(QRectF(rect.x() + 24, y, rect.width() - 48, size * 1.45), words, size, color,
                 Qt.AlignmentFlag.AlignCenter)
        y += size * 1.45


def place_dot(p, x: float, y: float, place: str, size: float = 12) -> None:
    from PySide6.QtCore import QRectF, Qt
    from PySide6.QtGui import QColor

    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(PLACE_COLORS.get(place, "#8fd16a")))
    p.drawRoundedRect(QRectF(x, y, size, size), size / 4, size / 4)


def time_bar(p, rect, share: float, color) -> None:
    """How much of a round is left (1 to 0), as a bar that runs down."""
    from PySide6.QtCore import QRectF, Qt
    from PySide6.QtGui import QColor

    r = rect.height() / 2
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(255, 255, 255, 34))
    p.drawRoundedRect(rect, r, r)
    if share > 0:
        p.setBrush(QColor(color))
        p.drawRoundedRect(QRectF(rect.x(), rect.y(), max(rect.height(), rect.width() * min(1.0, share)), rect.height()), r, r)


def confetti(p, rect, at: float, seed: int = 7) -> None:
    """A short burst over `rect`, `at` seconds in (nothing left after CONFETTI_S)."""
    import math
    import random

    from PySide6.QtCore import QRectF, Qt
    from PySide6.QtGui import QColor

    if not 0 <= at < CONFETTI_S:
        return
    rng = random.Random(seed)
    p.save()
    p.setPen(Qt.PenStyle.NoPen)
    for _ in range(36):
        angle, speed = rng.uniform(-math.pi, 0), rng.uniform(260, 620)
        x = rect.center().x() + math.cos(angle) * speed * at
        y = rect.center().y() + math.sin(angle) * speed * at + 420 * at * at
        color = QColor(rng.choice(("#ff6b6b", "#f2b84b", "#8fd16a", "#6bc5f2", "#b18cf2")))
        color.setAlphaF(max(0.0, min(1.0, (CONFETTI_S - at) / 0.5)))
        p.setBrush(color)
        p.save()
        p.translate(x, y)
        p.rotate(rng.uniform(0, 360) + at * rng.uniform(-400, 400))
        p.drawRoundedRect(QRectF(-7, -4, 14, 8), 2, 2)
        p.restore()
    p.restore()


# Motion ---------------------------------------------------------------------------------------------------------

FPS, BAR_FPS = 30, 10  # pictures a second while something moves, and while only a time bar runs down
CONFETTI_S = 1.8


def moment(seconds: float, rate: float = FPS) -> float:
    """A time rounded to the picture it falls in, so the same moment is never drawn twice."""
    import math

    from sprigcast.core import motion

    rate = motion.fps(rate)
    return round(math.floor(max(0.0, seconds) * rate) / rate, 3)


def ease_out(t: float) -> float:
    return 1 - (1 - max(0.0, min(1.0, t))) ** 3


def pop(t: float) -> float:
    """0 to 1 with a little overshoot: something popping in."""
    t = max(0.0, min(1.0, t))
    return 1 + 2.9 * (t - 1) ** 3 + 1.9 * (t - 1) ** 2


def allowed(state: dict[str, Any], settings: dict[str, Any]) -> bool:
    """Whether a round game may run now: not ended by hand, and live, or started by hand (to try it before a stream)."""
    if state.get("held"):
        return False
    if not settings.get("only_live", True):
        return True
    if live_now():
        state["by_hand"] = False  # from here the stream decides
        return True
    return bool(state.get("by_hand"))


def show_card(source, view: dict[str, Any], playing: bool, paint: Callable, w: int, h: int):
    """A round game's next picture (or None: nothing new), or an empty one with Hide When Not Playing."""
    from sprigcast.core import painted

    settings, card = {**source.defaults, **source.settings}, source._card
    if not playing and settings.get("hide_idle"):
        if card.landed == ("hidden",):
            return None
        card.drop()
        card.landed = ("hidden",)
        return painted.clear_frame(w, h)
    key = (repr(sorted(view.items())), repr(sorted(settings.items())), source.detail)
    return card.picture(key, paint, view, settings, source.detail)


def clock(seconds: float | None) -> str:
    if seconds is None:
        return ""
    s = max(0, int(seconds + 0.999))
    return f"{s // 60}:{s % 60:02d}"


# The plugin side: one timer, controls ---------------------------------------------------------------------------

def controls(kind: str, name: str, actions: dict[str, tuple[str, Callable, str]], defaults: dict[str, Any],
             held: Callable[[], bool] | None = None) -> None:
    """Hotkeys and right-click entries for a game's actions ({do: (about, fn(settings, now), label)}). Each action
    itself is registered by the plugin with a literal register_action line (the app reads those to tell which
    plugin brings an action)."""
    import time

    from sprigcast import community
    from sprigcast.control.native import ApiError
    from sprigcast.plugin_hooks import register_hotkeys, register_item_menu

    def run(fn):
        def go(api, data):
            settings = community.settings_of(api, kind, defaults)
            if settings is None:
                raise ApiError("not_found", f"Add {name} first (+ › Plugins › {name}).")
            fn(settings, time.monotonic())
        return go

    hotkeys = {f"{kind}:{do.split('.', 1)[1]}": (f"{name}: {label.lower()}", run(fn))
               for do, (_about, fn, label) in actions.items()}

    def list_hotkeys(collection):
        if not any(s.kind == kind for s in collection.sources):
            return []
        return [(hid, label) for hid, (label, _fn) in hotkeys.items()]

    def run_hotkey(api, hid):
        entry = hotkeys.get(hid)
        if entry is None:
            return None
        try:
            entry[1](api, {})
        except ApiError as exc:
            return exc.message
        return None

    list_hotkeys.plugin = kind  # (Settings > Hotkeys has a card per plugin)
    register_hotkeys(list_hotkeys, run_hotkey)

    def menu(api, source, add):
        if source is None or source.kind != kind:
            return
        for _do, (_about, fn, label) in actions.items():
            add(label, lambda fn=fn: run(fn)(api, {}))

    register_item_menu(menu)


def need(api, kind: str, name: str, defaults: dict[str, Any]) -> dict[str, Any]:
    from sprigcast import community
    from sprigcast.control.native import ApiError

    settings = community.settings_of(api, kind, defaults)
    if settings is None:
        raise ApiError("not_found", f"Add {name} first (+ › Plugins › {name}).")
    return settings
