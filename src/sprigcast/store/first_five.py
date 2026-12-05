"""First Five: the first five viewers each stream claim 1st to 5th place with channel points.

Add First Five (+ → Plugins → First Five) and connect Twitch (Settings → Stream): SprigCast makes five rewards,
"First Five: Claim 1st Place" to "5th Place" (its own, so it may refund them). When you go live only 1st is open;
each claim renames that reward ("Fern was 1st"), closes it and opens the next. A claim out of turn, or from a viewer
who already has a place this stream, is refunded and chat says why. Going offline closes all five; going live again
starts them fresh. Each place scores for the month (5, 4, 3, 2, 1); ties go to more 1st places, then whoever scored
first. A card shows who just claimed and this stream's places.

    Cost (100), Claim title "First Five: Claim {place} Place", Claimed title "{name} was {place}"
    Claimed words {name} {place} {points}, Say refunds (on) + Refund words {name} {reason}
    Say the winner (on) + Winner words {name} {points} {firsts} {month}, Card seconds (15), Style tab

Light: nothing runs between claims; Twitch calls go on a helper thread; the month's scores are a small file beside
your settings (Twitch ids, names and numbers).

Apps: {"do": "firstfive.get"} (places this stream, month leaders), firstfive.reset (clears this stream's places and
opens 1st again).

A SprigCast store plugin: add it from Tools → Plugin store.
"""

from __future__ import annotations

import logging
import time
from typing import Any

import numpy as np

from sprigcast import community
from sprigcast.community import number
from sprigcast.control.native import ApiError, register_action
from sprigcast.core import cards, painted
from sprigcast.core.source import Source, register
from sprigcast.events import EVENT_READERS, EVENTS, StreamEvent
from sprigcast.plugin_hooks import output_since

log = logging.getLogger(__name__)

PLUGIN = {"id": "first_five", "name": "First Five", "version": 1, "adds": "Source",
          "works_with": "Twitch channel points",
          "about": "The first five viewers each stream claim 1st to 5th place, with a monthly leaderboard.",
          "new": "New: First Five, places for your earliest viewers each stream."}

KIND = "first_five"
EVENT_READERS.add(KIND)
H = cards.H
W = 900
PLACES = ("1st", "2nd", "3rd", "4th", "5th")
SCORES = (5, 4, 3, 2, 1)
CLAIM_TITLE = "First Five: Claim {place} Place"
CLAIMED_TITLE = "{name} was {place}"
CLAIMED = "{name} is {place} today! +{points} for the month."
REFUND = "{name}, that First Five claim wasn't taken: {reason}. Your points are back."
WINNER = "{name} won the {month} First Five with {points} points and {firsts}!"


class Board:
    """This stream's places and the month's scores. Changed on the UI thread only."""

    def __init__(self, path=None):
        self.path = path
        data = community.load_json(path)
        self.month = str(data.get("month") or "")
        self.rows: dict[str, dict] = dict(data.get("rows") or {})  # uid -> {"name", "points", "firsts", "first"}
        self.places: list[dict] = list(data.get("places") or [])  # this stream: [{"id", "name"}], in order
        self.winners: list[dict] = list(data.get("winners") or [])[-24:]
        self.shown_until = 0.0

    def save(self) -> None:
        community.save_json(self.path, {"month": self.month, "rows": self.rows, "places": self.places,
                                        "winners": self.winners[-24:]})

    def turn_month(self, now: float) -> dict | None:
        month = community.month_of(now)
        if not self.month:
            self.month = month
            return None
        if month == self.month:
            return None
        winner = None
        if self.rows:
            uid, row = min(self.rows.items(), key=lambda kv: (-kv[1].get("points", 0), -kv[1].get("firsts", 0),
                                                              kv[1].get("first", 0)))
            winner = {"month": self.month, "id": uid, **{k: row.get(k, 0) for k in ("points", "firsts")},
                      "name": row.get("name", "")}
            self.winners.append(winner)
        self.month, self.rows = month, {}
        self.save()
        return winner

    def why_not(self, uid: str, place: int) -> str:
        if any(p["id"] == uid for p in self.places):
            return "you already have a place this stream"
        if place >= len(PLACES) or len(self.places) >= len(PLACES):
            return "all five places are taken"
        if place != len(self.places):
            return f"{PLACES[len(self.places)]} place is next"
        return ""

    def claim(self, uid: str, name: str, now: float) -> int:
        """They take the next place: its score."""
        place = len(self.places)
        self.places.append({"id": uid, "name": name})
        row = self.rows.setdefault(uid, {"name": name, "points": 0, "firsts": 0, "first": now})
        row["name"] = name
        row["points"] = int(row.get("points", 0)) + SCORES[place]
        row["firsts"] = int(row.get("firsts", 0)) + (1 if place == 0 else 0)
        self.save()
        return SCORES[place]

    def leaders(self, most: int = 10) -> list[dict]:
        rows = sorted(self.rows.values(), key=lambda r: (-r.get("points", 0), -r.get("firsts", 0), r.get("first", 0)))
        return [{"name": r.get("name", ""), "points": r.get("points", 0), "firsts": r.get("firsts", 0)}
                for r in rows[:most]]


BOARD = Board(community.data_file("first_five.json"))
REWARDS = [community.OwnReward(CLAIM_TITLE.format(place=p), 100, "Be one of the first five!") for p in PLACES]
_SETTINGS: dict[str, Any] = {}
_LIVE = [None]  # what the rewards were last set for: True live, False offline, None not yet


def _title(settings: dict[str, Any], i: int) -> str:
    if i < len(BOARD.places):
        return community.words(str(settings.get("claimed_title") or CLAIMED_TITLE), name=BOARD.places[i]["name"],
                               place=PLACES[i])
    return community.words(str(settings.get("claim_title") or CLAIM_TITLE), place=PLACES[i])


def set_rewards(settings: dict[str, Any], live: bool) -> None:
    """Titles and which reward is open: live, only the next place; offline, none."""
    open_at = len(BOARD.places) if live else -1
    for i, reward in enumerate(REWARDS):
        reward.change(_title(settings, i), paused=i != open_at)
    _LIVE[0] = live


def _winner(winner: dict | None, settings: dict[str, Any]) -> None:
    if winner and settings.get("say_winner", True):
        community.say(community.words(str(settings.get("winner_words") or WINNER), name=winner["name"],
                                      points=winner["points"],
                                      firsts=f"{winner['firsts']} first place{'' if winner['firsts'] == 1 else 's'}",
                                      month=community.month_name(winner["month"])))


def heard(event: StreamEvent, now: float | None = None) -> str | None:
    """"taken", a refund reason, or None (not ours)."""
    settings = dict(_SETTINGS)
    if not settings or event.platform != "twitch":
        return None
    now = time.time() if now is None else now
    if event.kind == "online":
        _winner(BOARD.turn_month(now), settings)
        BOARD.places = []
        BOARD.save()
        set_rewards(settings, True)
        return None
    if event.kind == "offline":
        set_rewards(settings, False)
        return None
    ids = [r.id for r in REWARDS]
    if event.kind != "redeem" or not event.reward_id or event.reward_id not in ids:
        return None
    place = ids.index(event.reward_id)
    _winner(BOARD.turn_month(now), settings)
    reason = BOARD.why_not(event.user_id, place)
    if reason:
        REWARDS[place].settle(event.ref, False)
        if settings.get("say_refunds", True):
            community.say(community.words(str(settings.get("refund_words") or REFUND), name=event.user,
                                          reason=reason))
        return reason
    points = BOARD.claim(event.user_id, event.user, now)
    REWARDS[place].settle(event.ref, True)
    REWARDS[place].change(_title(settings, place), paused=True)
    if place + 1 < len(REWARDS):
        REWARDS[place + 1].change(_title(settings, place + 1), paused=False)
    community.say(community.words(str(settings.get("claimed_words") or CLAIMED), name=event.user,
                                  place=PLACES[place], points=points))
    BOARD.shown_until = time.monotonic() + number(settings, "card_seconds", 15, 0, 300)
    return "taken"


def _heard(event: StreamEvent) -> None:
    heard(event)


EVENTS.listen(_heard)


def look_now(api) -> None:
    settings = community.settings_of(api, KIND, FirstFiveSource.defaults)
    _SETTINGS.clear()
    if settings is None:
        return
    _SETTINGS.update(settings)
    _winner(BOARD.turn_month(time.time()), settings)
    cost = int(number(settings, "cost", 100, 1, 1_000_000))
    for i, reward in enumerate(REWARDS):
        reward.ensure(community.words(str(settings.get("claim_title") or CLAIM_TITLE), place=PLACES[i]), cost,
                      also=(_title(settings, i),))
    if all(r.id for r in REWARDS):
        live = output_since("stream") is not None
        if _LIVE[0] is None or (_LIVE[0] and not live):  # first look, or the stream ended without word from Twitch
            set_rewards(settings, live)


_TIMER = community.every(5000, look_now)


def card_words() -> tuple[str, str]:
    if not BOARD.places:
        return "", ""
    last = BOARD.places[-1]
    rest = " · ".join(f"{PLACES[i]} {p['name']}" for i, p in enumerate(BOARD.places))
    return f"{last['name']} is {PLACES[len(BOARD.places) - 1]}!", rest


def paint_fitted(big: str, small: str, settings: dict[str, Any], detail: float = 1.0):
    look = cards.look_of(settings)
    shown = cards.Words(big, small)
    return cards.paint(cards.card_width([shown], look), shown, detail=detail, look=look)


@register(KIND)
class FirstFiveSource(Source):
    label = "First Five"
    defaults = {"cost": 100, "claim_title": CLAIM_TITLE, "claimed_title": CLAIMED_TITLE, "claimed_words": CLAIMED,
                "say_refunds": True, "refund_words": REFUND, "say_winner": True, "winner_words": WINNER,
                "card_seconds": 15, "text_color": "#f2f7f3", "card_color": "#151c19e0", "accent_color": "#f2b84b",
                "font": "", "text_scale": 100, "corners": "leaf", "show_badge": False, "custom_look": ""}
    ranges = {"cost": (1, 1_000_000, 25, ""), "card_seconds": (0, 300, 1, "s")}
    sleeps = True
    keeps_picture = True
    sharp = True
    own_sprig = (W, H)
    own_sprig_corner = "top_left"
    own_sprig_height = 0.14
    channel_order = painted.Frame.channel_order

    def __init__(self, source_id: str, settings: dict[str, Any]):
        super().__init__(source_id, settings)
        self._frame = painted.Frame()
        self._card = painted.Aside(self._frame)
        self._hidden_key: tuple | None = None
        self._w = W
        self.status = "waiting for claims"

    @property
    def size(self) -> tuple[int, int]:
        return self._w, H

    def update(self, settings: dict[str, Any]) -> None:
        super().update(settings)
        self._hidden_key = None
        self._card.forget()

    def sleep(self) -> None:
        self._frame.release()

    def video_frame(self) -> np.ndarray | None:
        settings = self.settings
        self.status = (f"{len(BOARD.places)} of 5 places taken" if all(r.id for r in REWARDS)
                       else "connect Twitch to make its rewards")
        if not BOARD.places or time.monotonic() >= BOARD.shown_until:
            key = ("hidden", self._w)
            if key == self._hidden_key:
                return None
            self._hidden_key = key
            self._card.drop()
            self._frame.release()
            return painted.clear_frame(self._w, H)
        self._hidden_key = None
        big, small = card_words()
        key = (big, small, cards.look_of(settings).key, self.detail)
        frame = self._card.picture(key, paint_fitted, big, small, dict(settings), self.detail)
        if frame is not None:
            self._w = int(frame.shape[1])
        return frame


def _settings(api) -> dict[str, Any]:
    settings = community.settings_of(api, KIND, FirstFiveSource.defaults)
    if settings is None:
        raise ApiError("not_found", "Add First Five first (+ → Plugins → First Five).")
    return settings


def _get(api, data):
    _settings(api)
    return {"places": [{"place": PLACES[i], "name": p["name"]} for i, p in enumerate(BOARD.places)],
            "month": BOARD.month, "leaders": BOARD.leaders(), "rewards": all(r.id for r in REWARDS)}


def _reset(api, data):
    settings = _settings(api)
    BOARD.places = []
    BOARD.save()
    set_rewards(settings, output_since("stream") is not None)
    return _get(api, data)


register_action("firstfive.get", "This stream's First Five places and the month's leaderboard.", {}, _get)
register_action("firstfive.reset", "Clear this stream's First Five places (1st opens again while live).", {}, _reset)
