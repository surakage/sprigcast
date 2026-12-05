"""Fan Crown: a "king of the hill" crown your viewers take from each other with a channel point reward.

Add Fan Crown (+ → Plugins → Fan Crown) and connect Twitch (Settings → Stream): SprigCast makes the "Fan Crown"
reward on your channel (it must be SprigCast's own, as Twitch lets only the app that made a reward refund it).
Each claim that follows the rules takes the crown: the price goes up, the reward is renamed "Pal holds the Fan
Crown", chat hears about it and a card shows the new holder for Card seconds. A claim that breaks a rule (the holder
again, too soon) is refunded and chat says why.

Each capture adds what it cost to the viewer's score this month. At the turn of the month the best (points, then
captures, then longest reign) wins the season, chat hears it, and the crown and price start again.

    Base cost (500), Each capture adds (250) or Multiply by (1.25 when above 1), Highest cost (10,000), Round up to (50)
    Holder must be challenged (on), Cooldown per viewer (0 minutes), You may take it (on)
    New crown each stream (off): the crown and price start again when you go live (the month's scores stay)
    Chat says (on): Capture words, Refund words, Winner words, with {name} {cost} {next} {captures} {reason}
    Card seconds (20) and the Style tab

Light: it does nothing between claims. Twitch calls (rename, refund, chat) go on a helper thread. The crown and the
month's scores are a small file beside your settings (only Twitch ids, names and numbers; no chat).

Apps: {"do": "fancrown.get"} (holder, cost, next, leaderboard), fancrown.reset (crown and price), fancrown.resetMonth
(clears this month's scores too).

A SprigCast store plugin: add it from Tools → Plugin store.
"""

from __future__ import annotations

import json
import logging
import math
import time
from datetime import datetime
from pathlib import Path
from typing import Any

import numpy as np

from sprigcast.control.native import ApiError, register_action
from sprigcast.core import cards, painted
from sprigcast.core.source import Source, register
from sprigcast.events import EVENT_READERS, EVENTS, StreamEvent

log = logging.getLogger(__name__)

PLUGIN = {"id": "fan_crown", "name": "Fan Crown", "version": 1, "adds": "Source",
          "works_with": "Twitch channel points",
          "about": "Viewers take a crown from each other with channel points; a monthly leaderboard picks a winner.",
          "new": "New: Fan Crown, a king of the hill crown for your Twitch viewers."}

KIND = "fan_crown"
EVENT_READERS.add(KIND)
H = cards.H
W = 900
TITLE = "Fan Crown"
HOLDER_TITLE = "{name} holds the Fan Crown"
CAPTURE = "{name} took the Fan Crown for {cost} points! Next challenge: {next}."
REFUND = "{name}, that Fan Crown claim wasn't taken: {reason}. Your points are back."
WINNER = "{name} won the {month} Fan Crown season with {points} points and {captures} captures!"
LOOK_EVERY_MS = 5000
TRY_AGAIN_S = 120.0


def _n(settings: dict[str, Any], key: str, default: float, low: float, high: float) -> float:
    try:
        value = float(settings.get(key, default))
    except (TypeError, ValueError):
        return default
    return min(high, max(low, value)) if math.isfinite(value) else default


def next_cost(cost: int, settings: dict[str, Any]) -> int:
    """The price after a capture at `cost`."""
    times = _n(settings, "multiply_by", 1.0, 1.0, 10.0)
    raised = cost * times if times > 1.0 else cost + _n(settings, "each_capture_adds", 250, 0, 1_000_000)
    step = int(_n(settings, "round_to", 50, 1, 100_000))
    raised = math.ceil(raised / step) * step
    return int(min(raised, _n(settings, "highest_cost", 10_000, 1, 10_000_000)))


def month_of(when: float) -> str:
    return datetime.fromtimestamp(when).strftime("%Y-%m")


def month_name(month: str) -> str:
    try:
        return datetime.strptime(month, "%Y-%m").strftime("%B %Y")
    except ValueError:
        return month


class Crown:
    """Who holds it, its price, and this month's scores. Changed on the UI thread only; saved after each change."""

    def __init__(self, path: Path | None = None):
        self.path = path
        self.holder: dict | None = None  # {"id", "name", "since"} (since: time.time())
        self.cost = 0  # 0: the base cost
        self.month = ""
        self.board: dict[str, dict] = {}  # user id -> {"name", "points", "captures", "longest"} (longest: seconds)
        self.last_claim: dict[str, float] = {}  # user id -> time.time() of their last capture (cooldowns)
        self.winners: list[dict] = []  # past seasons: {"month", "name", "points", "captures"}
        self.shown_until = 0.0  # time.monotonic(): the card shows until then
        self.reward_id = ""

    # Saving -----------------------------------------------------------------------------------------------------

    def load(self) -> None:
        if self.path is None or not self.path.exists():
            return
        try:
            data = json.loads(self.path.read_text("utf-8"))
        except (OSError, ValueError):
            log.info("fan crown: its file couldn't be read; starting fresh")
            return
        self.holder = data.get("holder") or None
        self.cost = int(data.get("cost") or 0)
        self.month = str(data.get("month") or "")
        self.board = dict(data.get("board") or {})
        self.winners = list(data.get("winners") or [])[-24:]

    def save(self) -> None:
        if self.path is None:
            return
        data = {"holder": self.holder, "cost": self.cost, "month": self.month, "board": self.board,
                "winners": self.winners[-24:]}
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps(data), "utf-8")
            tmp.replace(self.path)
        except OSError:
            log.info("fan crown: couldn't save", exc_info=True)

    # The rules --------------------------------------------------------------------------------------------------

    def price(self, settings: dict[str, Any]) -> int:
        return self.cost or int(_n(settings, "base_cost", 500, 1, 10_000_000))

    def _end_reign(self, now: float) -> None:
        if self.holder:
            row = self.board.get(self.holder["id"])
            if row is not None:
                row["longest"] = max(int(row.get("longest", 0)), int(now - float(self.holder.get("since", now))))

    def turn_month(self, now: float, settings: dict[str, Any]) -> dict | None:
        """At a new month: the season's winner (or None), and the crown, price and scores start again."""
        month = month_of(now)
        if not self.month:
            self.month = month
            return None
        if month == self.month:
            return None
        self._end_reign(now)
        winner = None
        if self.board:
            uid, row = max(self.board.items(),
                           key=lambda kv: (kv[1].get("points", 0), kv[1].get("captures", 0), kv[1].get("longest", 0)))
            winner = {"month": self.month, "id": uid, "name": row.get("name", ""), "points": row.get("points", 0),
                      "captures": row.get("captures", 0), "longest": row.get("longest", 0)}
            self.winners.append(winner)
        self.month, self.board, self.holder, self.cost, self.last_claim = month, {}, None, 0, {}
        self.save()
        return winner

    def why_not(self, event: StreamEvent, now: float, settings: dict[str, Any], own_id: str = "") -> str:
        """Why this claim can't take the crown ("" when it can)."""
        if self.holder and self.holder.get("id") == event.user_id and settings.get("holder_challenged", True):
            return "you already hold it, so someone else has to take it first"
        wait = _n(settings, "cooldown", 0, 0, 1440) * 60
        last = self.last_claim.get(event.user_id, 0.0)
        if wait and now - last < wait:
            return f"you can claim it again in {math.ceil((wait - (now - last)) / 60)} min"
        if own_id and event.user_id == own_id and not settings.get("you_may_take_it", True):
            return "the streamer can't take it"
        return ""

    def take(self, event: StreamEvent, now: float, settings: dict[str, Any]) -> tuple[int, int]:
        """The viewer takes the crown: (what it cost, the next price)."""
        cost = self.price(settings)
        self._end_reign(now)
        row = self.board.setdefault(event.user_id, {"name": event.user, "points": 0, "captures": 0, "longest": 0})
        row["name"] = event.user
        row["points"] = int(row.get("points", 0)) + cost
        row["captures"] = int(row.get("captures", 0)) + 1
        self.holder = {"id": event.user_id, "name": event.user, "since": now}
        self.last_claim[event.user_id] = now
        self.cost = next_cost(cost, settings)
        self.save()
        return cost, self.cost

    def reset(self, month_too: bool = False) -> None:
        self.holder, self.cost, self.last_claim = None, 0, {}
        if month_too:
            self.board = {}
        self.save()

    def leaders(self, most: int = 10) -> list[dict]:
        rows = sorted(self.board.values(), key=lambda r: (-r.get("points", 0), -r.get("captures", 0),
                                                          -r.get("longest", 0)))
        return [{"name": r.get("name", ""), "points": r.get("points", 0), "captures": r.get("captures", 0),
                 "longestMinutes": int(r.get("longest", 0)) // 60} for r in rows[:most]]


def _crown_file() -> Path | None:
    try:
        from PySide6.QtCore import QStandardPaths

        base = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppConfigLocation)
        return Path(base) / "plugins-data" / "fan_crown.json" if base else None
    except Exception:  # noqa: BLE001 (no Qt: tests)
        return None


CROWN = Crown(_crown_file())
CROWN.load()
_SETTINGS: dict[str, Any] = {}  # the Fan Crown leaf's settings (the first one), for the event handler
_reward_tried = [0.0]


def _words(template: str, **fill) -> str:
    class Missing(dict):
        def __missing__(self, key):
            return "{" + key + "}"

    try:
        return template.format_map(Missing({k: (f"{v:,}" if isinstance(v, int) else v) for k, v in fill.items()}))
    except (ValueError, IndexError):
        return template


def _twitch(job, *args) -> None:
    """A Twitch call on a helper thread; a failure is logged (no names), never raised at the UI."""
    from sprigcast.core import workers

    def run():
        try:
            job(*args)
        except Exception as exc:  # noqa: BLE001 (signed out, no network, Twitch said no...)
            log.info("fan crown: %s didn't go through (%s)", getattr(job, "__name__", "a Twitch call"), exc)

    workers.run(run, name="fan-crown")


def _say(text: str) -> None:
    from sprigcast.output import twitch_auth

    if text and _SETTINGS.get("chat_says", True):
        login = twitch_auth.connected_account()
        if login:
            _twitch(twitch_auth.send_chat, login, text)


def _rename(settings: dict[str, Any]) -> None:
    from sprigcast.output import twitch_auth

    if not CROWN.reward_id:
        return
    title = _words(str(settings.get("holder_title") or HOLDER_TITLE), name=CROWN.holder["name"]) if CROWN.holder \
        else str(settings.get("title") or TITLE)
    _twitch(twitch_auth.change_reward, CROWN.reward_id, title[:45], CROWN.price(settings))


def heard(event: StreamEvent, now: float | None = None, own_id: str = "") -> str | None:
    """A stream event, on the UI thread: a claim of our reward takes the crown or is refunded. What happened:
    "taken", a refund reason, or None for an event that isn't ours."""
    from sprigcast.output import twitch_auth

    settings = dict(_SETTINGS)
    if not settings:
        return None
    now = time.time() if now is None else now
    if event.kind == "online" and event.platform == "twitch" and settings.get("new_each_stream", False):
        CROWN.reset()
        _rename(settings)
        return None
    if event.kind != "redeem" or event.platform != "twitch" or not CROWN.reward_id \
            or event.reward_id != CROWN.reward_id:
        return None
    winner = CROWN.turn_month(now, settings)
    if winner:
        _say(_words(str(settings.get("winner_words") or WINNER), name=winner["name"], points=winner["points"],
                    captures=winner["captures"], month=month_name(winner["month"])))
    reason = CROWN.why_not(event, now, settings, own_id)
    if reason:
        if event.ref:
            _twitch(twitch_auth.settle, CROWN.reward_id, event.ref, False)
        _say(_words(str(settings.get("refund_words") or REFUND), name=event.user, reason=reason))
        return reason
    cost, upcoming = CROWN.take(event, now, settings)
    if event.ref:
        _twitch(twitch_auth.settle, CROWN.reward_id, event.ref, True)
    _rename(settings)
    row = CROWN.board.get(event.user_id, {})
    _say(_words(str(settings.get("capture_words") or CAPTURE), name=event.user, cost=cost, next=upcoming,
                captures=int(row.get("captures", 1))))
    CROWN.shown_until = time.monotonic() + _n(settings, "card_seconds", 20, 0, 300)
    return "taken"


def _heard(event: StreamEvent) -> None:
    from sprigcast.output import twitch_auth

    tokens = twitch_auth._load() or {}
    heard(event, own_id=str(tokens.get("user_id") or ""))


EVENTS.listen(_heard)


def look_now(api) -> None:
    """Every few seconds on the UI thread: with a Fan Crown added and Twitch connected, make sure the reward is
    there (made once), and keep the leaf's settings at hand for the events."""
    from sprigcast.output import twitch_auth

    found = [s for s in api.col.sources if s.kind == KIND] if api is not None else []
    if not found:
        _SETTINGS.clear()
        return
    _SETTINGS.clear()
    _SETTINGS.update({**FanCrownSource.defaults, **found[0].settings})
    winner = CROWN.turn_month(time.time(), _SETTINGS)
    if winner:
        _say(_words(str(_SETTINGS.get("winner_words") or WINNER), name=winner["name"], points=winner["points"],
                    captures=winner["captures"], month=month_name(winner["month"])))
        _rename(_SETTINGS)
    if CROWN.reward_id or time.monotonic() - _reward_tried[0] < TRY_AGAIN_S or not twitch_auth.remembered_login():
        return
    _reward_tried[0] = time.monotonic()
    settings = dict(_SETTINGS)
    title = str(settings.get("title") or TITLE)
    holder_title = _words(str(settings.get("holder_title") or HOLDER_TITLE), name=CROWN.holder["name"]) \
        if CROWN.holder else ""

    def make():
        CROWN.reward_id = twitch_auth.make_reward(title, CROWN.price(settings), "Take the crown!",
                                                  also=(holder_title,) if holder_title else ())

    _twitch(make)


def _window_api():
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance()
    for widget in app.topLevelWidgets() if app is not None else []:
        if isinstance(getattr(type(widget), "api", None), property) and getattr(widget, "control", None) is not None:
            try:
                return widget.api
            except Exception:  # noqa: BLE001
                return None
    return None


def _make_timer():
    from PySide6.QtCore import QTimer

    timer = QTimer()
    timer.setInterval(LOOK_EVERY_MS)
    timer.timeout.connect(lambda: look_now(_window_api()))
    timer.start()
    return timer


_TIMER = None
try:
    from PySide6.QtWidgets import QApplication as _App

    if _App.instance() is not None:
        _TIMER = _make_timer()
except Exception:  # pragma: no cover  # noqa: BLE001
    log.debug("fan crown: no timer", exc_info=True)


# The card ----------------------------------------------------------------------------------------------------

def card_words(settings: dict[str, Any]) -> tuple[str, str]:
    name = CROWN.holder["name"] if CROWN.holder else ""
    big = _words(str(settings.get("holder_title") or HOLDER_TITLE), name=name)
    return big, f"Next challenge: {CROWN.price(settings):,} points"


def paint_fitted(big: str, small: str, settings: dict[str, Any], detail: float = 1.0):
    look = cards.look_of(settings)
    shown = cards.Words(big, small)
    return cards.paint(cards.card_width([shown], look), shown, detail=detail, look=look)


@register(KIND)
class FanCrownSource(Source):
    label = "Fan Crown"
    defaults = {"title": TITLE, "holder_title": HOLDER_TITLE, "base_cost": 500, "each_capture_adds": 250,
                "multiply_by": 1.0, "highest_cost": 10000, "round_to": 50, "holder_challenged": True, "cooldown": 0,
                "you_may_take_it": True, "new_each_stream": False, "chat_says": True, "capture_words": CAPTURE,
                "refund_words": REFUND, "winner_words": WINNER, "card_seconds": 20,
                "text_color": "#ffffff", "card_color": "#201335f0", "accent_color": "#f4cc63", "font": "",
                "text_scale": 100, "corners": "leaf", "show_badge": False, "custom_look": ""}
    ranges = {"base_cost": (1, 1_000_000, 50, ""), "each_capture_adds": (0, 100_000, 50, ""),
              "highest_cost": (1, 1_000_000, 500, ""), "round_to": (1, 10_000, 1, ""), "cooldown": (0, 1440, 1, "min"),
              "card_seconds": (0, 300, 1, "s")}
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
        self.status = "waiting for a claim"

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
        holder = CROWN.holder["name"] if CROWN.holder else ""
        self.status = f"{holder} holds it" if holder else ("waiting for a claim" if CROWN.reward_id
                                                           else "connect Twitch to make its reward")
        if not holder or time.monotonic() >= CROWN.shown_until:
            key = ("hidden", self._w)
            if key == self._hidden_key:
                return None
            self._hidden_key = key
            self._card.drop()
            self._frame.release()
            return painted.clear_frame(self._w, H)
        self._hidden_key = None
        big, small = card_words(settings)
        key = (big, small, cards.look_of(settings).key, self.detail)
        frame = self._card.picture(key, paint_fitted, big, small, dict(settings), self.detail)
        if frame is not None:
            self._w = int(frame.shape[1])
        return frame


# Apps --------------------------------------------------------------------------------------------------------

def _settings(api) -> dict[str, Any]:
    found = [s for s in api.col.sources if s.kind == KIND]
    if not found:
        raise ApiError("not_found", "Add Fan Crown first (+ → Plugins → Fan Crown).")
    return {**FanCrownSource.defaults, **found[0].settings}


def _get(api, data):
    settings = _settings(api)
    return {"holder": CROWN.holder["name"] if CROWN.holder else None, "cost": CROWN.price(settings),
            "next": next_cost(CROWN.price(settings), settings), "month": CROWN.month, "leaders": CROWN.leaders(),
            "reward": bool(CROWN.reward_id)}


def _reset(api, data):
    settings = _settings(api)
    CROWN.reset()
    _rename(settings)
    return _get(api, data)


def _reset_month(api, data):
    settings = _settings(api)
    CROWN.reset(month_too=True)
    _rename(settings)
    return _get(api, data)


register_action("fancrown.get", "Who holds the Fan Crown, its price, and this month's leaderboard.", {}, _get)
register_action("fancrown.reset", "Take the Fan Crown back and start the price again (scores stay).", {}, _reset)
register_action("fancrown.resetMonth", "Start the Fan Crown and this month's scores again.", {}, _reset_month)
