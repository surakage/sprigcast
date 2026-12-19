"""Seed Race: viewers join a race of rolling seeds down a garden track on your stream (Twitch, YouTube, Kick).

Add Seed Race (+ → Plugins → Seed Race): it gets a sprig of its own with the track. When joining opens, viewers type
!join (Join Time); then the seeds roll down the winding track, each with its viewer's name, bumping faster and
slower on the way. The first one home wins the Prize in Leaves (Chat Bot points), plus every Entry Cost paid (with
Chat Bot Points on; 0 = free); 2nd and 3rd get a little too. Fewer than two racers: no race, joining opens again
next time. Restart On Its Own (on): joining opens again after Pause Between Races; off, it waits for you.

Boards: this month's (Leaves won, starts again on the 1st) and each viewer's best win. Controls (right-click,
hotkeys, the Stream Deck's Run action, the phone's deck, apps): seedrace.get, seedrace.open (joining now),
seedrace.go (start the race now), seedrace.stop. Moderators: !seeds open, !seeds go, !seeds stop.

Light: the track is drawn from shapes; only while seeds roll is it drawn often (15 times a second), otherwise only
when something changes. Chat is read once a second.

A SprigCast store plugin: add it from Tools → Plugin store.
"""

from __future__ import annotations

import logging
import math
import random
import time
from typing import Any

import numpy as np

from sprigcast import community, stream_games as sg
from sprigcast.chat.feed import CHAT_READERS, FEED
from sprigcast.control.native import register_action
from sprigcast.core import painted
from sprigcast.core.source import Source, register

log = logging.getLogger(__name__)

PLUGIN = {"id": "seed_race", "name": "Seed Race", "version": 1, "adds": "Source",
          "platforms": ("twitch", "youtube", "kick"),
          "works_with": "Chat on Twitch, YouTube and Kick",
          "about": "Viewers !join a race of rolling seeds down a garden track; the winner takes the Leaves.",
          "new": "New: !join, watch your seed roll down the garden track, and win the pot."}

KIND = "seed_race"
CHAT_READERS.add(KIND)
W, H = 1280, 720
MOST_RACERS = 30
STEP_S = 0.25  # the race is worked out ahead in steps this long
FPS = 15
SEED_COLORS = ("#f2b84b", "#ff7a6b", "#8fd16a", "#6bc5f2", "#b18cf2", "#f5c6d6", "#f5e06b", "#c48a52",
               "#5bd69a", "#e0457b")
PLACE_LEAVES = (1.0, 0.25, 0.1)  # the Prize's share for 1st, 2nd, 3rd


def plan_race(count: int, rng: random.Random, length_s: float = 16.0) -> list[list[float]]:
    """Each racer's distance along the track (0 to 1) at every step until all are home: steady average speeds
    with bumps, so the lead changes hands."""
    paths = []
    for _ in range(count):
        base = rng.uniform(0.9, 1.1) / length_s
        at, out = 0.0, [0.0]
        while at < 1.0:
            at = min(1.0, at + max(0.0, base * STEP_S * rng.uniform(0.3, 1.8)))
            out.append(at)
        paths.append(out)
    return paths


def at_time(path: list[float], t: float) -> float:
    i = t / STEP_S
    lo = int(i)
    if lo >= len(path) - 1:
        return path[-1]
    return path[lo] + (path[lo + 1] - path[lo]) * (i - lo)


def finish_order(paths: list[list[float]]) -> list[int]:
    """Racer indexes by who got home first (by step, then by how far past the step they'd have gone)."""
    def home(i):
        path = paths[i]
        return next((k for k, d in enumerate(path) if d >= 1.0), len(path))
    return sorted(range(len(paths)), key=lambda i: (home(i), i))


def track_point(d: float) -> tuple[float, float]:
    """The point d (0 to 1) along the winding track, in card units: three switchbacks from top left to bottom."""
    rows = (180.0, 340.0, 500.0, 600.0)
    left, right = 110.0, 1170.0
    leg = min(2.999, d * 3)
    row = int(leg)
    part = leg - row
    y = rows[row]
    x = left + (right - left) * part if row % 2 == 0 else right - (right - left) * part
    if part > 0.9:  # the turn down to the next row
        y = rows[row] + (rows[row + 1] - rows[row]) * ((part - 0.9) / 0.1)
    return x, y


class Race:
    def __init__(self, rng: random.Random | None = None):
        self.rng = rng or random.Random()
        self.state = "stopped"  # "joining", "racing", "finished", "waiting", "stopped"
        self.racers: list[dict] = []  # {"key", "name", "place", "paid"}
        self.ends = 0.0
        self.started = 0.0
        self.paths: list[list[float]] = []
        self.order: list[int] = []
        self.next_at: float | None = None
        self.note = ""
        self.version = 0

    def open(self, now: float, settings: dict[str, Any]) -> None:
        self.state, self.racers, self.paths, self.order, self.note = "joining", [], [], [], ""
        self.ends = now + max(10, int(settings.get("join_s", 30) or 30))
        self.next_at = None
        self.version += 1

    def join(self, key: str, name: str, place: str, settings: dict[str, Any]) -> str:
        """"in", "already", "full", "closed" or "cost" (couldn't pay the entry)."""
        if self.state != "joining":
            return "closed"
        if any(r["key"] == key for r in self.racers):
            return "already"
        if len(self.racers) >= MOST_RACERS:
            return "full"
        cost = int(settings.get("entry_cost", 0) or 0)
        if not sg.spend(key, cost):
            return "cost"
        self.racers.append({"key": key, "name": name, "place": place, "paid": cost})
        self.version += 1
        return "in"

    def go(self, now: float) -> bool:
        if self.state != "joining":
            return False
        if len(self.racers) < 2:
            self.note = "Not enough racers this time"
            self.state = "finished"
            self.next_at = now + 8
            self.version += 1
            return False
        self.paths = plan_race(len(self.racers), self.rng)
        self.order = finish_order(self.paths)
        self.started, self.state = now, "racing"
        self.version += 1
        return True

    def length(self) -> float:
        return max(len(p) for p in self.paths) * STEP_S if self.paths else 0.0

    def tick(self, now: float, settings: dict[str, Any]) -> str:
        """"go" (joining closed: the race starts), "home" (the race just ended), "open" (open joining now) or ""."""
        if self.state == "joining" and now >= self.ends:
            return "go"
        if self.state == "racing" and now - self.started >= self.length() + 0.5:
            auto = settings.get("auto_restart", True)
            self.state = "finished" if auto else "waiting"
            self.next_at = now + max(10, int(settings.get("next_s", 60) or 60)) if auto else None
            self.version += 1
            return "home"
        if self.state == "finished" and self.next_at is not None and now >= self.next_at:
            return "open"
        return ""

    def prizes(self, settings: dict[str, Any]) -> list[tuple[dict, int]]:
        prize = int(settings.get("prize", 100) or 0)
        pot = sum(r["paid"] for r in self.racers)
        out = []
        for place, index in enumerate(self.order[:3]):
            amount = round(prize * PLACE_LEAVES[place]) + (pot if place == 0 else 0)
            if amount > 0:
                out.append((self.racers[index], amount))
        return out

    def stop(self) -> None:
        self.state, self.next_at = "stopped", None
        self.version += 1


RACE = Race()
BOARD = sg.account_board("seed_race.json")
READER = sg.ChatReader()
_STATE = {"held": False}


def _open(settings: dict[str, Any], now: float) -> None:
    sg.turn_month(BOARD, settings, "Seed Race", time.time())
    RACE.open(now, settings)
    if settings.get("say_races", True):
        word = "!" + (str(settings.get("command") or "join").strip().lstrip("!") or "join")
        cost = int(settings.get("entry_cost", 0) or 0)
        sg.say(f"Seed Race! Type {word} to roll a seed" + (f" ({cost} to enter)" if cost else "") +
               f". The winner gets {int(settings.get('prize', 100) or 0)}+.", settings)


def _home(settings: dict[str, Any]) -> None:
    prizes = RACE.prizes(settings)
    for racer, amount in prizes:
        sg.reward(racer["key"], racer["name"], amount, settings, "Seed Race")
        BOARD.add(racer["key"], racer["name"], amount, time.time())
    BOARD.save()
    if prizes and settings.get("say_races", True):
        winner, amount = prizes[0]
        sg.say(f"{winner['name']}'s seed wins the Seed Race! +{amount}", settings)


def tick(settings: dict[str, Any], now: float) -> None:
    allowed = not _STATE["held"] and (not settings.get("only_live", True) or sg.live_now())
    if not allowed:
        if RACE.state not in ("stopped", "racing"):
            RACE.stop()
        return
    if RACE.state == "stopped" and settings.get("auto_restart", True):
        _open(settings, now)
    word = "!" + (str(settings.get("command") or "join").strip().lstrip("!").lower() or "join")
    for message in READER.new(FEED, settings):
        low = message.text.strip().lower()
        if sg.is_mod(message) and low in ("!seeds open", "!seeds go", "!seeds stop"):
            {"!seeds open": open_now, "!seeds go": go_now, "!seeds stop": stop}[low](settings, now)
            continue
        if low == word:
            RACE.join(sg.key_of(message), message.user or "Someone", message.platform, settings)
    happened = RACE.tick(now, settings)
    if happened == "go":
        RACE.go(now)
    elif happened == "home":
        _home(settings)
    elif happened == "open":
        _open(settings, now)


def look_now(api) -> None:
    settings = community.settings_of(api, KIND, SeedRaceSource.defaults)
    if settings is None:
        if RACE.state != "stopped":
            RACE.stop()
        READER.reset()
        return
    tick(settings, time.monotonic())


_TIMER = community.every(1000, look_now)


def open_now(settings: dict[str, Any], now: float) -> None:
    _STATE["held"] = False
    if RACE.state != "racing":
        _open(settings, now)


def go_now(settings: dict[str, Any], now: float) -> None:
    RACE.go(now)


def stop(settings: dict[str, Any], now: float) -> None:
    _STATE["held"] = True
    for racer in RACE.racers if RACE.state == "joining" else []:  # entries back when the race never ran
        if racer["paid"]:
            try:
                from sprigcast import chat_bot

                chat_bot.add_points(racer["key"], racer["paid"], racer["name"])
                chat_bot.save_points()
            except Exception:  # noqa: BLE001
                log.debug("seed race: entry not given back", exc_info=True)
    RACE.stop()


def _answer() -> dict[str, Any]:
    out: dict[str, Any] = {"state": "paused" if _STATE["held"] else RACE.state, "racers": len(RACE.racers),
                           "month": BOARD.top()}
    if RACE.order and RACE.state in ("finished", "waiting", "racing"):
        out["winner"] = RACE.racers[RACE.order[0]]["name"] if RACE.state != "racing" else ""
    return out


def _act(fn):
    def run(api, data):
        fn(sg.need(api, KIND, "Seed Race", SeedRaceSource.defaults), time.monotonic())
        return _answer()
    return run


ACTIONS = {"seedrace.open": ("Seed Race: open joining now.", open_now, "Open joining"),
           "seedrace.go": ("Seed Race: close joining and start the race now.", go_now, "Start the race"),
           "seedrace.stop": ("Seed Race: stop (entries are given back).", stop, "Stop")}
register_action("seedrace.get", "Seed Race: joining, racing or done, the racers and this month's board.", {},
                lambda api, data: (sg.need(api, KIND, "Seed Race", SeedRaceSource.defaults), _answer())[1])
register_action("seedrace.open", ACTIONS["seedrace.open"][0], {}, _act(open_now))
register_action("seedrace.go", ACTIONS["seedrace.go"][0], {}, _act(go_now))
register_action("seedrace.stop", ACTIONS["seedrace.stop"][0], {}, _act(stop))


# The card -------------------------------------------------------------------------------------------------------

def view(now: float) -> dict[str, Any]:
    out: dict[str, Any] = {"state": "paused" if _STATE["held"] else RACE.state,
                           "names": [(r["name"], r["place"]) for r in RACE.racers], "note": RACE.note,
                           "top": [(r["name"], r["score"]) for r in BOARD.top(3)]}
    if RACE.state == "joining":
        out["left"] = sg.clock(RACE.ends - now)
    elif RACE.state == "racing":
        t = round((now - RACE.started) * FPS) / FPS
        out["at"] = [round(at_time(path, t), 4) for path in RACE.paths]
    elif RACE.state in ("finished", "waiting") and RACE.order:
        out["at"] = [1.0] * len(RACE.paths)
        out["podium"] = [RACE.racers[i]["name"] for i in RACE.order[:3]]
        if RACE.next_at is not None:
            out["next"] = sg.clock(RACE.next_at - now)
    elif RACE.state == "finished" and RACE.next_at is not None:
        out["next"] = sg.clock(RACE.next_at - now)
    return out


def paint(v: dict[str, Any], settings: dict[str, Any], detail: float = 1.0):
    from PySide6.QtCore import QPointF, QRectF, Qt
    from PySide6.QtGui import QColor, QFont, QPainterPath, QPen

    image, p = painted.canvas(W, H, detail)
    state = v.get("state")
    right = {"joining": f"{len(v.get('names') or [])} racers · {v.get('left', '')}",
             "racing": "And they're off!", "finished": f"Next race in {v.get('next', '')}" if v.get("next") else ""
             }.get(state, "")
    word = "!" + (str(settings.get("command") or "join").strip().lstrip("!") or "join")
    pen = sg.frame(p, W, H, settings, str(settings.get("title") or "Seed Race"), right,
                   f"Type {word} to roll a seed" if state == "joining" else "")
    for i, (x, y) in enumerate(((300, 260), (620, 250), (940, 262), (420, 420), (760, 426), (1080, 418),
                                (220, 590), (560, 600), (880, 590))):  # the garden between the rows
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(79, 155, 82, 120))
        p.drawEllipse(QPointF(x, y + 8), 34, 10)
        for k in range(5):
            angle = k * 2 * math.pi / 5
            p.setBrush(QColor(SEED_COLORS[(i + 5) % len(SEED_COLORS)]))
            p.drawEllipse(QPointF(x + 9 * math.cos(angle), y - 6 + 9 * math.sin(angle)), 6, 6)
        p.setBrush(QColor("#f2b84b"))
        p.drawEllipse(QPointF(x, y - 6), 5, 5)
    track = QPainterPath()
    steps = 240
    for i in range(steps + 1):
        x, y = track_point(i / steps)
        (track.moveTo if i == 0 else track.lineTo)(x, y)
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.setPen(QPen(QColor("#5b4632"), 46, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
    p.drawPath(track)
    p.setPen(QPen(QColor("#7a5f43"), 34, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
    p.drawPath(track)
    fx, fy = track_point(1.0)
    for i in range(4):  # the finish flag
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("#ffffff") if i % 2 == 0 else QColor("#1b1b12"))
        p.drawRect(QRectF(fx - 12, fy - 24 + i * 12, 24, 12))
    names = v.get("names") or []
    at = v.get("at")
    if at:
        lead = max(range(len(at)), key=lambda i: at[i]) if at else -1
        for i, d in sorted(enumerate(at), key=lambda kv: kv[1]):
            x, y = track_point(d)
            y += ((i % 5) - 2) * 6  # side by side on the track
            p.setPen(QPen(QColor(30, 20, 10, 160), 2))
            p.setBrush(QColor(SEED_COLORS[i % len(SEED_COLORS)]))
            p.drawEllipse(QPointF(x, y), 13, 10)
            if state == "racing" and (i == lead or len(at) <= 8):
                pen.text(QRectF(x - 80, y - 44, 160, 26), names[i][0] if i < len(names) else "", 18,
                         pen.gold if i == lead else pen.text_color, Qt.AlignmentFlag.AlignCenter)
    if state == "joining":
        shown = ", ".join(n for n, _ in names[-12:]) or "Nobody yet"
        sg.panel(p, pen, QRectF(240, 250, 800, 200),
                 [("Joining is open!", 40, pen.gold), (shown, 24, pen.text_color)])
    elif state in ("finished", "waiting"):
        lines = [(f"{v['podium'][0]} wins!", 46, pen.gold)] if v.get("podium") else [(v.get("note") or "", 32, pen.gold)]
        if v.get("podium"):
            lines += [(f"2nd {v['podium'][1]}" + (f" · 3rd {v['podium'][2]}" if len(v["podium"]) > 2 else ""), 26,
                       pen.text_color)]
        lines.append((f"Next race in {v['next']}" if v.get("next") else "Next race when you open it", 22, pen.dim))
        sg.panel(p, pen, QRectF(290, 240, 700, 240), lines)
    elif state in ("stopped", "paused"):
        sg.panel(p, pen, QRectF(340, 250, 600, 200),
                 [("Paused" if state == "paused" else "Seed Race", 44, pen.gold),
                  ("Open joining to carry on" if state == "paused" else "Joining opens when you go live", 24,
                   pen.text_color)])
    p.end()
    return image


def sample_view() -> dict[str, Any]:
    names = [("Moplet", "twitch"), ("Budling", "kick"), ("Hootlet", "youtube"), ("Kettlekit", "twitch"),
             ("Fernbeetle", "twitch")]
    return {"state": "racing", "names": names, "at": [0.52, 0.47, 0.61, 0.33, 0.44], "note": "", "top": []}


@register(KIND)
class SeedRaceSource(Source):
    label = "Seed Race"
    defaults = {"command": "join", "join_s": 30, "entry_cost": 0, "prize": 100, "auto_restart": True, "next_s": 120,
                "only_live": True, **sg.PLACE_DEFAULTS, "give_leaves": True, "say_races": True,
                "monthly_reset": True, "say_winner": True, "title": "Seed Race", **sg.LOOK_DEFAULTS}
    ranges = {"join_s": (10, 600, 5, "s"), "entry_cost": (0, 1_000_000, 10, ""), "prize": (0, 1_000_000, 10, ""),
              "next_s": (10, 3600, 10, "s")}
    labels = {"command": "Chat Command", "join_s": "Join Time", "entry_cost": "Entry Cost", "prize": "Prize",
              "auto_restart": "Restart On Its Own", "next_s": "Pause Between Races", "only_live": "Only While Live",
              **sg.PLACE_LABELS, "give_leaves": "Give Leaves (Chat Bot Points)", "say_races": "Say Each Race",
              "monthly_reset": "Reset Board Each Month", "say_winner": "Say the Month's Winner", "title": "Title"}
    shows_when = {"next_s": ("auto_restart", (True,))}
    cards = (("Game", ("command", "join_s", "entry_cost", "prize", "auto_restart", "next_s", "only_live")),
             ("Chat", ("play_twitch", "play_youtube", "play_kick", "give_leaves", "say_races")),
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


sg.controls(KIND, "Seed Race", ACTIONS, SeedRaceSource.defaults)
