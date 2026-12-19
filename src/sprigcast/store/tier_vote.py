"""Tier Vote: chat ranks things together, one at a time, into tiers on your stream (Twitch, YouTube and Kick).

Add Tier Vote (+ → Plugins → Tier Vote): it gets a sprig of its own with the tier list. Lists: one a row, a topic
and its items with commas between (up to 12 items). Each item comes up in turn; chat votes by typing a tier letter (S, A,
B, C, D or F) on its own, or !tier S. When Vote Time ends the item goes to the tier most of chat picked (a tie goes
to the middle of the tied ones) and everyone who picked that tier gets Leaves (Chat Bot points) for reading the room.
After the last item the finished list stays up; Restart On Its Own starts the next list after a pause, else it waits
for you. A month's board counts who matched chat the most; each viewer's best list is kept too.

Controls (right-click, Tools → Hotkeys → Plugins, the Stream Deck's Run action, the phone's deck, apps):
tiervote.get, tiervote.start (the next list now), tiervote.next (place this item now), tiervote.stop.
Moderators: !tier start, !tier next, !tier stop.

Light: it reads the chat SprigCast already has once a second, only while the leaf is in your garden.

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

PLUGIN = {"id": "tier_vote", "name": "Tier Vote", "version": 1, "adds": "Source",
          "platforms": ("twitch", "youtube", "kick"),
          "works_with": "Chat on Twitch, YouTube and Kick",
          "about": "Chat ranks things into S to F tiers together, one item at a time, on your stream.",
          "new": "New: chat votes each item's tier and the list builds on screen; matching chat earns Leaves."}

KIND = "tier_vote"
CHAT_READERS.add(KIND)
W, H = 1280, 720
TIERS = ("S", "A", "B", "C", "D", "F")
TIER_COLORS = ("#ff6b6b", "#f2b84b", "#f5e06b", "#8fd16a", "#6bc5f2", "#b18cf2")
MOST_ITEMS = 12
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

    def start(self, lists: list[tuple[str, list[str]]], now: float, settings: dict[str, Any]) -> bool:
        if not lists:
            return False
        self.list_index = (self.list_index + 1) % len(lists)
        self.topic, self.items = lists[self.list_index]
        self.at, self.placed, self.matches = 0, {t: [] for t in TIERS}, {}
        self._open(now, settings)
        return True

    def _open(self, now: float, settings: dict[str, Any]) -> None:
        self.state, self.votes, self.next_at = "voting", {}, None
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
    allowed = not _STATE["held"] and (not settings.get("only_live", True) or sg.live_now())
    if not allowed:
        if GAME.state != "stopped":
            GAME.stop()
        return
    if GAME.state == "stopped":
        _start(settings, now)
    for message in READER.new(FEED, settings):
        text = message.text.strip()
        low = text.lower()
        if sg.is_mod(message) and low in ("!tier start", "!tier next", "!tier stop"):
            {"!tier start": start_now, "!tier next": next_item, "!tier stop": stop}[low](settings, now)
            continue
        GAME.vote(sg.key_of(message), message.user or "Someone", message.platform, vote_of(text))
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
    _STATE["held"] = False
    _start(settings, now)


def next_item(settings: dict[str, Any], now: float) -> None:
    if GAME.state == "voting":
        _place(settings, now)
    elif GAME.state in ("done", "waiting", "stopped"):
        start_now(settings, now)


def stop(settings: dict[str, Any], now: float) -> None:
    _STATE["held"] = True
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


ACTIONS = {"tiervote.start": ("Tier Vote: the next list now.", start_now, "Start the next list"),
           "tiervote.next": ("Tier Vote: place this item now.", next_item, "Place this item now"),
           "tiervote.stop": ("Tier Vote: stop (the card waits).", stop, "Stop")}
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
                   votes=dict(Counter(GAME.votes.values())), left=sg.clock(GAME.ends - now))
    if GAME.state == "done" and GAME.next_at is not None:
        out["next"] = sg.clock(GAME.next_at - now)
    return out


def paint(v: dict[str, Any], settings: dict[str, Any], detail: float = 1.0):
    from PySide6.QtCore import QRectF, Qt
    from PySide6.QtGui import QColor, QFont

    image, p = painted.canvas(W, H, detail)
    right = (f"{v['number']} of {v['of']} · {v['left']} left" if v.get("item") else
             f"Next list in {v['next']}" if v.get("next") else "")
    pen = sg.frame(p, W, H, settings, str(settings.get("title") or "Tier Vote"), right,
                   "Type S, A, B, C, D or F in chat" if v.get("item") else "")
    if v.get("topic"):
        pen.text(QRectF(48, 98, 760, 40), v["topic"], 30, pen.dim, weight=QFont.Weight.DemiBold)
    top, row_h = 150, 72
    for i, tier in enumerate(TIERS):
        y = top + i * (row_h + 6)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(TIER_COLORS[i]))
        p.drawRoundedRect(QRectF(48, y, 80, row_h), 14, 14)
        pen.text(QRectF(48, y, 80, row_h), tier, 40, QColor("#1b1b12"), Qt.AlignmentFlag.AlignCenter,
                 QFont.Weight.Black)
        p.setBrush(QColor(255, 255, 255, 18))
        p.drawRoundedRect(QRectF(136, y, 700, row_h), 14, 14)
        x = 148.0
        for item in v["placed"].get(tier, []):
            size = 22
            width = min(250.0, pen.width(item, size) + 28)
            if x + width > 826:
                break
            p.setBrush(QColor(255, 255, 255, 34))
            p.drawRoundedRect(QRectF(x, y + 14, width, row_h - 28), 12, 12)
            pen.text(QRectF(x + 14, y + 14, width - 28, row_h - 28), item, size)
            x += width + 8
    if v.get("item"):
        votes = v.get("votes") or {}
        total = max(1, sum(votes.values()))
        pen.text(QRectF(870, 150, 362, 80), v["item"], 44, pen.gold, Qt.AlignmentFlag.AlignCenter, QFont.Weight.Black)
        for i, tier in enumerate(TIERS):
            y = 250 + i * 54
            share = votes.get(tier, 0) / total
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(255, 255, 255, 22))
            p.drawRoundedRect(QRectF(920, y, 300, 40), 10, 10)
            if share > 0:
                p.setBrush(QColor(TIER_COLORS[i]))
                p.drawRoundedRect(QRectF(920, y, max(20, 300 * share), 40), 10, 10)
            pen.text(QRectF(870, y, 40, 40), tier, 28, QColor(TIER_COLORS[i]), Qt.AlignmentFlag.AlignCenter,
                     QFont.Weight.Black)
            pen.text(QRectF(1130, y, 82, 40), str(votes.get(tier, 0)), 22, QColor("#1b1b12") if share > 0.3
                     else pen.text_color, Qt.AlignmentFlag.AlignRight)
    elif v.get("state") in ("done", "waiting"):
        sg.panel(p, pen, QRectF(870, 220, 362, 300),
                 [("Chat's list is done!", 30, pen.gold),
                  (f"Next list in {v['next']}" if v.get("next") else "Next list when you start it", 22,
                   pen.text_color)])
    elif v.get("state") in ("stopped", "paused"):
        sg.panel(p, pen, QRectF(870, 220, 362, 300),
                 [("Paused" if v["state"] == "paused" else "Tier Vote", 34, pen.gold),
                  ("Starts when you go live" if v["state"] == "stopped" else "Start the next list to carry on",
                   22, pen.text_color)])
    p.end()
    return image


def sample_view() -> dict[str, Any]:
    return {"state": "voting", "topic": "Snacks", "item": "Popcorn", "number": 4, "of": 8, "left": "0:12",
            "votes": {"S": 9, "A": 14, "B": 4, "C": 1}, "placed": {"S": ["Cookies"], "A": ["Chips"], "B": [],
                                                                  "C": ["Pretzels"], "D": [], "F": []}}


@register(KIND)
class TierVoteSource(Source):
    label = "Tier Vote"
    defaults = {"lists": LISTS, "vote_s": 20, "auto_restart": True, "next_s": 30, "only_live": True,
                **sg.PLACE_DEFAULTS, "give_leaves": True, "match_leaves": 5, "monthly_reset": True,
                "say_rounds": True, "say_winner": True, "title": "Tier Vote", **sg.LOOK_DEFAULTS}
    ranges = {"vote_s": (5, 300, 5, "s"), "next_s": (5, 600, 5, "s"), "match_leaves": (0, 10_000, 1, "")}
    labels = {"lists": "Lists", "vote_s": "Vote Time", "auto_restart": "Restart On Its Own",
              "next_s": "Pause Between Lists", "only_live": "Only While Live", **sg.PLACE_LABELS,
              "give_leaves": "Give Leaves (Chat Bot Points)", "match_leaves": "Leaves for Matching Chat",
              "monthly_reset": "Reset Board Each Month", "say_rounds": "Say Each List", "say_winner":
              "Say the Month's Winner", "title": "Title"}
    tables = {"lists": (("Topic", "text", "Snacks"), ("Items, with commas", "text", "chips, popcorn, cookies"))}
    shows_when = {"next_s": ("auto_restart", (True,)), "match_leaves": ("give_leaves", (True,))}
    cards = (("Game", ("lists", "vote_s", "auto_restart", "next_s", "only_live")),
             ("Chat", ("play_twitch", "play_youtube", "play_kick", "give_leaves", "match_leaves", "say_rounds")),
             ("Board", ("monthly_reset", "say_winner")),
             ("Card", ("title", "accent_color", "text_color", "card_color", "font")))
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
        settings = {**self.defaults, **self.settings}
        shown = view(time.monotonic())
        key = (repr(sorted(shown.items())), repr(sorted(settings.items())), self.detail)
        return self._card.picture(key, paint, shown, settings, self.detail)


sg.controls(KIND, "Tier Vote", ACTIONS, TierVoteSource.defaults)
