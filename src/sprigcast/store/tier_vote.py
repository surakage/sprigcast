"""Tier Vote: chat ranks things together, one at a time, into tiers on your stream (Twitch, YouTube and Kick).

Add Tier Vote (+ → Plugins → Tier Vote): it gets a sprig of its own with the tier list. Lists: one a row, a topic
and its items with commas between (up to 12 items). Each item comes up in turn; chat votes by typing a tier letter (S, A,
B, C, D or F) on its own, or !tier S. When Vote Time ends the item goes to the tier most of chat picked (a tie goes
to the middle of the tied ones) and everyone who picked that tier gets Leaves (Chat Bot points) for reading the room.
After the last item the finished list stays up; Restart On Its Own starts the next list after a pause, else it waits
for you. A month's board counts who matched chat the most; each viewer's best list is kept too.

Controls (right-click, Tools → Hotkeys → Plugins, the Stream Deck's Run action, the phone's deck, apps):
tiervote.get, tiervote.start (the next list now, also before you go live, to try it), tiervote.next (place this item
now), tiervote.stop.
Moderators: !tier start, !tier next, !tier stop.

Light: it reads the chat SprigCast already has once a second, only while the leaf is in your garden. The card draws
30 pictures a second only for the moment something moves, 10 while the time bar runs down, none between lists.

A SprigCast store plugin: add it from Tools → Plugin store.
"""

from __future__ import annotations

import logging
import time
from collections import Counter
from typing import Any

import numpy as np

from sprigcast import community, stream_games as sg
from sprigcast.chat.feed import CHAT_READERS, FEED
from sprigcast.control.native import register_action
from sprigcast.core import painted
from sprigcast.core.source import Source, register

log = logging.getLogger(__name__)

PLUGIN = {"id": "tier_vote", "name": "Tier Vote", "version": 70, "adds": "Source",
          "platforms": ("twitch", "youtube", "kick"),
          "works_with": "Chat on Twitch, YouTube and Kick",
          "about": "Chat ranks things into S to F tiers together, one item at a time, on your stream.",
          "new": "New: chat ranks things into tiers with live vote bars, and the list builds on screen as each one lands."}

KIND = "tier_vote"
CHAT_READERS.add(KIND)
W, H = 1280, 720
TIERS = ("S", "A", "B", "C", "D", "F")
TIER_COLORS = ("#ff6b6b", "#f2b84b", "#f5e06b", "#8fd16a", "#6bc5f2", "#b18cf2")
MOST_ITEMS = 12
SLIDE_S, FLY_S = 0.45, 0.75  # a vote bar growing, and an item flying to its tier
LISTS = ("Snacks | chips, popcorn, cookies, pretzels, fruit, ice cream, candy, cheese\n"
         "Pets | dog, cat, rabbit, hamster, fish, parrot, turtle, snake\n"
         "Seasons and weather | spring, summer, autumn, winter, rain, snow, thunder, fog\n"
         "Breakfast | pancakes, waffles, cereal, toast, eggs, bagel, oatmeal, smoothie\n"
         "Game genres | platformer, puzzle, racing, shooter, farming, horror, rhythm, strategy")


def lists_of(text: str) -> list[tuple[str, list[str]]]:
    out = []
    for line in str(text or "").splitlines():
        topic, _, items = line.partition("|") if "|" in line else line.partition(":")
        names = [i.strip() for i in items.split(",") if i.strip()][:MOST_ITEMS]
        if topic.strip() and len(names) >= 2:
            out.append((topic.strip()[:40], [n[:28] for n in names]))
    return out


def vote_of(text: str) -> str:
    """"S" from "s", "S!", "!tier s"; "" for anything else."""
    words = str(text or "").strip().upper().replace("!TIER", "").strip(" !.?")
    return words if words in TIERS else ""


def winner_of(votes: dict[str, str]) -> str:
    """The tier most picked; a tie goes to the middle of the tied tiers (rounded toward the higher one)."""
    counts = Counter(votes.values())
    if not counts:
        return ""
    most = max(counts.values())
    tied = sorted((TIERS.index(t) for t, n in counts.items() if n == most))
    return TIERS[tied[(len(tied) - 1) // 2]]


class Game:
    def __init__(self):
        self.state = "stopped"  # "voting", "done" (the list stays), "waiting", "stopped"
        self.list_index = -1
        self.topic = ""
        self.items: list[str] = []
        self.at = 0  # the item being voted on
        self.placed: dict[str, list[str]] = {t: [] for t in TIERS}
        self.votes: dict[str, str] = {}
        self.names: dict[str, tuple[str, str]] = {}
        self.ends = 0.0
        self.next_at: float | None = None
        self.matches: dict[str, int] = {}  # this list: key -> items they matched chat on
        self.version = 0
        self.opened = 0.0  # when this item came up
        self.before: dict[str, int] = {}  # the bars before the newest votes, and when those came
        self.voted_at = 0.0
        self.landed: tuple[str, str, float] | None = None  # the item placed last: (item, tier, when)

    def start(self, lists: list[tuple[str, list[str]]], now: float, settings: dict[str, Any]) -> bool:
        if not lists:
            return False
        self.list_index = (self.list_index + 1) % len(lists)
        self.topic, self.items = lists[self.list_index]
        self.at, self.placed, self.matches, self.landed = 0, {t: [] for t in TIERS}, {}, None
        self._open(now, settings)
        return True

    def _open(self, now: float, settings: dict[str, Any]) -> None:
        self.state, self.votes, self.next_at = "voting", {}, None
        self.opened, self.before, self.voted_at = now, {}, now
        self.ends = now + max(5, int(settings.get("vote_s", 20) or 20))
        self.version += 1

    def vote(self, key: str, name: str, place: str, tier: str) -> bool:
        if self.state != "voting" or not tier:
            return False
        changed = self.votes.get(key) != tier
        self.votes[key] = tier  # a viewer can change their mind until time's up
        self.names[key] = (name, place)
        if changed:
            self.version += 1
        return changed

    def place(self, now: float, settings: dict[str, Any]) -> tuple[str, str, list[str]]:
        """Time's up on this item: (item, tier, the keys that matched)."""
        item = self.items[self.at]
        tier = winner_of(self.votes) or "C"
        self.placed[tier].append(item)
        self.landed = (item, tier, now)
        matched = [k for k, t in self.votes.items() if t == tier]
        for key in matched:
            self.matches[key] = self.matches.get(key, 0) + 1
        self.at += 1
        if self.at < len(self.items):
            self._open(now, settings)
        else:
            self.state = "done"
            self.next_at = now + max(5, int(settings.get("next_s", 30) or 30)) \
                if settings.get("auto_restart", True) else None
            if self.next_at is None:
                self.state = "waiting"
            self.version += 1
        return item, tier, matched

    def stop(self) -> None:
        self.state, self.next_at = "stopped", None
        self.version += 1


GAME = Game()
BOARD = sg.account_board("tier_vote.json")
READER = sg.ChatReader()
_STATE = {"held": False}


def _lists(settings: dict[str, Any]) -> list[tuple[str, list[str]]]:
    return lists_of(settings.get("lists") or LISTS)


def _start(settings: dict[str, Any], now: float) -> None:
    sg.turn_month(BOARD, settings, "Tier Vote", time.time())
    if GAME.start(_lists(settings), now, settings) and settings.get("say_rounds", True):
        sg.say(f"Tier Vote: {GAME.topic}! Type S, A, B, C, D or F for each one. First up: {GAME.items[0]}",
               settings)


def _place(settings: dict[str, Any], now: float) -> None:
    item, tier, matched = GAME.place(now, settings)
    leaves = int(settings.get("match_leaves", 5) or 0)
    for key in matched:
        name, _place_ = GAME.names.get(key, (key, ""))
        sg.reward(key, name, leaves, settings, "Tier Vote")
    if GAME.state in ("done", "waiting"):
        for key, count in GAME.matches.items():
            BOARD.add(key, GAME.names.get(key, (key, ""))[0], count, time.time())
        BOARD.save()
        if settings.get("say_rounds", True):
            top = ", ".join(f"{t}: {', '.join(GAME.placed[t])}" for t in TIERS if GAME.placed[t])
            sg.say(f"Chat's {GAME.topic} tier list: {top}"[:480], settings)


def tick(settings: dict[str, Any], now: float) -> None:
    if not sg.allowed(_STATE, settings):
        if GAME.state != "stopped":
            GAME.stop()
        return
    if GAME.state == "stopped":
        _start(settings, now)
    before, changed = dict(Counter(GAME.votes.values())), False
    for message in READER.new(FEED, settings):
        text = message.text.strip()
        low = text.lower()
        if sg.is_mod(message) and low in ("!tier start", "!tier next", "!tier stop"):
            {"!tier start": start_now, "!tier next": next_item, "!tier stop": stop}[low](settings, now)
            before = {}  # another item: its bars start empty
            continue
        changed = GAME.vote(sg.key_of(message), message.user or "Someone", message.platform, vote_of(text)) or changed
    if changed:
        GAME.before, GAME.voted_at = before, now
    if GAME.state == "voting" and now >= GAME.ends:
        _place(settings, now)
    elif GAME.state == "done" and GAME.next_at is not None and now >= GAME.next_at:
        _start(settings, now)


def look_now(api) -> None:
    settings = community.settings_of(api, KIND, TierVoteSource.defaults)
    if settings is None:
        if GAME.state != "stopped":
            GAME.stop()
        READER.reset()
        return
    tick(settings, time.monotonic())


_TIMER = community.every(1000, look_now)


def start_now(settings: dict[str, Any], now: float) -> None:
    _STATE["held"], _STATE["by_hand"] = False, True
    _start(settings, now)


def next_item(settings: dict[str, Any], now: float) -> None:
    if GAME.state == "voting":
        _place(settings, now)
    elif GAME.state in ("done", "waiting", "stopped"):
        start_now(settings, now)


def stop(settings: dict[str, Any], now: float) -> None:
    _STATE["held"], _STATE["by_hand"] = True, False
    GAME.stop()


def _answer() -> dict[str, Any]:
    out: dict[str, Any] = {"state": "paused" if _STATE["held"] else GAME.state, "topic": GAME.topic,
                           "tiers": {t: list(v) for t, v in GAME.placed.items()}, "month": BOARD.top()}
    if GAME.state == "voting":
        out.update(item=GAME.items[GAME.at], votes=dict(Counter(GAME.votes.values())),
                   secondsLeft=max(0, int(GAME.ends - time.monotonic() + 0.999)))
    return out


def _act(fn):
    def run(api, data):
        fn(sg.need(api, KIND, "Tier Vote", TierVoteSource.defaults), time.monotonic())
        return _answer()
    return run


ACTIONS = {"tiervote.start": ("Tier Vote: the next list now.", start_now, "Start a list"),
           "tiervote.next": ("Tier Vote: place this item now.", next_item, "Place this item now"),
           "tiervote.stop": ("Tier Vote: stop (the card waits).", stop, "End game")}
register_action("tiervote.get", "Tier Vote: the list, the item being voted on and the votes so far.", {},
                lambda api, data: (sg.need(api, KIND, "Tier Vote", TierVoteSource.defaults), _answer())[1])
register_action("tiervote.start", ACTIONS["tiervote.start"][0], {}, _act(start_now))
register_action("tiervote.next", ACTIONS["tiervote.next"][0], {}, _act(next_item))
register_action("tiervote.stop", ACTIONS["tiervote.stop"][0], {}, _act(stop))


# The card -------------------------------------------------------------------------------------------------------

def view(now: float) -> dict[str, Any]:
    out = {"state": "paused" if _STATE["held"] else GAME.state, "topic": GAME.topic,
           "placed": {t: list(v) for t, v in GAME.placed.items()}}
    if GAME.state == "voting":
        out.update(item=GAME.items[GAME.at], number=GAME.at + 1, of=len(GAME.items),
                   votes=dict(Counter(GAME.votes.values())), left=sg.clock(GAME.ends - now),
                   bar=max(0.0, 1 - sg.moment(now - GAME.opened, sg.BAR_FPS) / max(1.0, GAME.ends - GAME.opened)))
        if now - GAME.voted_at < SLIDE_S:
            out.update(before=GAME.before, slide=sg.moment(now - GAME.voted_at))
        if now - GAME.opened < FLY_S:
            out["fresh"] = sg.moment(now - GAME.opened)
    if GAME.landed is not None and GAME.state != "stopped" and now - GAME.landed[2] < FLY_S + 0.4:
        out["landed"] = (*GAME.landed[:2], sg.moment(now - GAME.landed[2]))
    if GAME.state in ("done", "waiting"):
        best = sorted(GAME.matches.items(), key=lambda kv: -kv[1])[:3]
        out["best"] = [(GAME.names.get(k, (k, ""))[0], n) for k, n in best]
        out["items"] = len(GAME.items)
    if GAME.state == "done" and GAME.next_at is not None:
        out["next"] = sg.clock(GAME.next_at - now)
    return out


def layout(pen, items: list[str], room: float, tall: float) -> list[tuple[str, float, float, float, float, float]]:
    """Where a tier's items go: (words, size, x, y, width, height), as big as lets every one of them fit."""
    for size, lines in ((24, 1), (21, 1), (18, 2), (16, 2), (14, 2), (13, 3), (11, 3)):
        gap = 6.0
        h = min(tall - 20, 44.0) if lines == 1 else (tall - 8 - gap * (lines - 1) * 0.6) / lines
        out, x, line = [], 0.0, 0
        for item in items:
            width = min(room, pen.width(item, size) + (28 if lines == 1 else 18))
            if x and x + width > room:
                x, line = 0.0, line + 1
            out.append((item, size, x, line, width, h))
            x += width + gap
        if line < lines:
            used = line + 1
            step = h + gap * 0.6
            top = (tall - used * h - (used - 1) * gap * 0.6) / 2
            return [(i, sz, x, top + n * step, w, h) for i, sz, x, n, w, h in out]
    return [(i, sz, x, 4 + n * h, w, h) for i, sz, x, n, w, h in out if n < 3]


ROWS = (146.0, 72.0, 78.0)  # the first tier's top, a tier's height, from one tier to the next


def paint(v: dict[str, Any], settings: dict[str, Any], detail: float = 1.0):
    from PySide6.QtCore import QRectF, Qt
    from PySide6.QtGui import QColor, QFont

    image, p = painted.canvas(W, H, detail)
    black, center = QFont.Weight.Black, Qt.AlignmentFlag.AlignCenter
    right = (f"{v['number']} of {v['of']} · {v['left']}" if v.get("item") else
             f"Next list in {v['next']}" if v.get("next") else "")
    pen = sg.frame(p, W, H, settings, str(settings.get("title") or "Tier Vote"), right,
                   "Type S, A, B, C, D or F in chat" if v.get("item") else "")
    if v.get("topic"):
        pen.text(QRectF(48, 94, 780, 44), v["topic"], 30, pen.text_color, weight=QFont.Weight.DemiBold)
    top, row_h, step = ROWS
    landed = v.get("landed")
    flying = None
    for i, tier in enumerate(TIERS):
        y = top + i * step
        color = QColor(TIER_COLORS[i])
        hit = landed is not None and landed[1] == tier and landed[2] >= FLY_S * 0.8
        glow = max(0.0, 1 - (landed[2] - FLY_S * 0.8) / 0.5) if hit else 0.0  # the row lights up as an item lands
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(color)
        p.drawRoundedRect(QRectF(48, y, 84, row_h), 18, 18)
        pen.text(QRectF(48, y, 84, row_h), tier, 42, QColor("#1b1b12"), center, black)
        wash = QColor(color)
        wash.setAlpha(int(30 + 110 * glow))
        p.setBrush(wash)
        p.drawRoundedRect(QRectF(140, y, 696, row_h), 18, 18)
        items = v["placed"].get(tier, [])
        for n, (words, size, x, dy, w, h) in enumerate(layout(pen, items, 676, row_h)):
            spot = QRectF(150 + x, y + dy, w, h)
            if landed is not None and landed[1] == tier and n == len(items) - 1 and landed[2] < FLY_S:
                flying = (words, size, spot, color, landed[2] / FLY_S)
                continue
            _chip(p, pen, spot, words, size, color)
    if v.get("item"):
        _votes(p, pen, v)
    elif v.get("state") in ("done", "waiting"):
        lines = [("Chat's list is done!", 32, pen.gold)]
        if v.get("best"):
            lines.append(("Read the room best", 22, pen.dim))
            lines += [(f"{name}  ·  {n} of {v.get('items', n)}", 25, pen.text_color) for name, n in v["best"]]
        lines.append((f"Next list in {v['next']}" if v.get("next") else "Next list when you start it", 20, pen.dim))
        sg.panel(p, pen, QRectF(864, 190, 372, 340), lines)
    elif v.get("state") in ("stopped", "paused"):
        sg.panel(p, pen, QRectF(864, 220, 372, 280),
                 [("Game over" if v["state"] == "paused" else "Tier Vote", 34, pen.gold),
                  ("Starts when you go live" if v["state"] == "stopped" else "Start a list to play again",
                   22, pen.text_color)])
    if flying is not None:  # over everything: from the vote to its place on the list
        words, size, spot, color, t = flying
        k = sg.ease_out(t)
        big = QRectF(884, 170, 332, 64)
        at = QRectF(big.x() + (spot.x() - big.x()) * k, big.y() + (spot.y() - big.y()) * k,
                    big.width() + (spot.width() - big.width()) * k, big.height() + (spot.height() - big.height()) * k)
        _chip(p, pen, at, words, 40 + (size - 40) * k, color, solid=1 - k * 0.7)
    p.end()
    return image


def _chip(p, pen, rect, words: str, size: float, color, solid: float = 0.3) -> None:
    from PySide6.QtCore import QRectF, Qt
    from PySide6.QtGui import QColor

    fill = QColor(20, 26, 23, int(150 + 80 * solid))
    edge = QColor(color)
    edge.setAlpha(190)
    p.setPen(edge)
    p.setBrush(fill)
    r = min(14.0, rect.height() / 2)
    p.drawRoundedRect(rect, r, r)
    pen.text(QRectF(rect.x() + 4, rect.y(), rect.width() - 8, rect.height()), words, size, None, Qt.AlignmentFlag.AlignCenter)


def _votes(p, pen, v: dict[str, Any]) -> None:
    """The item chat votes on now: its name, the time left and a bar for each tier."""
    from PySide6.QtCore import QRectF, Qt
    from PySide6.QtGui import QColor, QFont

    black, center = QFont.Weight.Black, Qt.AlignmentFlag.AlignCenter
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(255, 255, 255, 16))
    p.drawRoundedRect(QRectF(864, 146, 372, 462), 28, 28)
    votes, before = v.get("votes") or {}, v.get("before")
    total, was = sum(votes.values()), sum((before or {}).values())
    k = sg.ease_out(v["slide"] / SLIDE_S) if before is not None and "slide" in v else 1.0
    grow = sg.pop((v["fresh"] - 0.25) / 0.4) if "fresh" in v else 1.0  # it pops in once the last one has left
    if grow > 0:
        p.save()
        p.translate(1050, 202)
        p.scale(grow, grow)
        pen.text(QRectF(-174, -38, 348, 76), v["item"], 46, pen.gold, center, black)
        p.restore()
    bar = float(v.get("bar", 1.0))
    sg.time_bar(p, QRectF(888, 252, 324, 10), bar, pen.accent if bar > 0.25 else QColor("#ff6b6b"))
    most = max(votes.values(), default=0)
    for i, tier in enumerate(TIERS):
        y = 278 + i * 46
        n = votes.get(tier, 0)
        now, then = n / max(1, total), (before or {}).get(tier, 0) / max(1, was)
        share = then + (now - then) * k
        leads = n == most and n > 0
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(255, 255, 255, 20))
        p.drawRoundedRect(QRectF(932, y, 280, 36), 12, 12)
        color = QColor(TIER_COLORS[i])
        if share > 0.004:
            fill = QColor(color)
            fill.setAlpha(255 if leads else 150)
            p.setBrush(fill)
            p.drawRoundedRect(QRectF(932, y, max(24.0, 280 * share), 36), 12, 12)
        pen.text(QRectF(884, y, 40, 36), tier, 28, color, center, black)
        if n:
            words = f"{round(now * 100)}%"
            inside = 280 * share > 74
            pen.text(QRectF(944, y, 200, 36) if inside else QRectF(932 + max(24.0, 280 * share) + 8, y, 100, 36), words, 20,
                     QColor("#1b1b12") if inside else pen.text_color, weight=black)
    pen.text(QRectF(884, 560, 332, 34), f"{total} vote{'' if total == 1 else 's'}" if total else "Be the first to vote", 21,
             pen.dim, center)


def sample_view() -> dict[str, Any]:
    return {"state": "voting", "topic": "Snacks", "item": "Popcorn", "number": 4, "of": 8, "left": "0:12", "bar": 0.6,
            "votes": {"S": 9, "A": 14, "B": 4, "C": 1}, "placed": {"S": ["Cookies"], "A": ["Chips"],
                                                                  "B": [], "C": ["Pretzels"], "D": [], "F": []}}


@register(KIND)
class TierVoteSource(Source):
    label = "Tier Vote"
    defaults = {"lists": LISTS, "vote_s": 20, "auto_restart": True, "next_s": 30, "only_live": True, "hide_idle": False,
                **sg.PLACE_DEFAULTS, "give_leaves": True, "match_leaves": 5, "monthly_reset": True,
                "say_rounds": True, "say_winner": True, "title": "Tier Vote", **sg.LOOK_DEFAULTS}
    ranges = {"vote_s": (5, 300, 5, "s"), "next_s": (5, 600, 5, "s"), "match_leaves": (0, 10_000, 1, "")}
    labels = {"lists": "Lists", "vote_s": "Vote Time", "auto_restart": "Restart On Its Own",
              "next_s": "Pause Between Lists", "only_live": "Only While Live", "hide_idle": "Hide When Not Playing", **sg.PLACE_LABELS,
              "give_leaves": "Give Leaves", "match_leaves": "Leaves for Matching Chat",
              "monthly_reset": "Reset Board Each Month", "say_rounds": "Say Each List", "say_winner":
              "Say the Month's Winner", "title": "Title"}
    tables = {"lists": (("Topic", "text", "Snacks"), ("Items, with commas", "text", "chips, popcorn, cookies"))}
    shows_when = {"next_s": ("auto_restart", (True,)), "match_leaves": ("give_leaves", (True,))}
    cards = (("Game", ("lists", "vote_s", "auto_restart", "next_s", "only_live")),
             ("Chat", ("play_twitch", "play_youtube", "play_kick", "give_leaves", "match_leaves", "say_rounds")),
             ("Board", ("monthly_reset", "say_winner")),
             ("Card", ("hide_idle", "title", "accent_color", "text_color", "card_color", "font")))
    steps = (("Who Plays", ("play_twitch", "play_youtube", "play_kick", "only_live", "give_leaves", "match_leaves")),
             ("The Lists", ("lists", "vote_s", "auto_restart", "next_s", "say_rounds", "monthly_reset", "say_winner")),
             ("Pick a Look", ("hide_idle", "title", "accent_color", "text_color", "card_color", "font")))
    hints = {"give_leaves": "Chat Bot Points", "lists": "Up to 12 Items Each", "only_live": "Start It by Hand to Try It",
             "match_leaves": "For Each Item"}
    sleeps = True
    keeps_picture = True
    sharp = True
    own_sprig = (W, H)
    own_sprig_corner = "top_left"
    own_sprig_height = 0.5
    channel_order = painted.Frame.channel_order

    @classmethod
    def sample(cls, settings: dict[str, Any], detail: float = 1.0):
        return paint(sample_view(), {**cls.defaults, **settings}, detail)

    def __init__(self, source_id: str, settings: dict[str, Any]):
        super().__init__(source_id, settings)
        self._frame = painted.Frame()
        self._card = painted.Aside(self._frame)
        self.status = "ok"

    @property
    def size(self) -> tuple[int, int]:
        return W, H

    def update(self, settings: dict[str, Any]) -> None:
        super().update(settings)
        self._card.forget()

    def sleep(self) -> None:
        self._frame.release()

    def video_frame(self) -> np.ndarray | None:
        shown = view(time.monotonic())
        return sg.show_card(self, shown, shown["state"] not in ("stopped", "paused"), paint, W, H)


sg.controls(KIND, "Tier Vote", ACTIONS, TierVoteSource.defaults)
