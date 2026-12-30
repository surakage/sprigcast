"""Fan Crown: a "king of the hill" crown your viewers take from each other with a channel point reward.

Add Fan Crown (+ → Plugins → Fan Crown) and connect Twitch (Settings › Going Live › Destinations): SprigCast makes the "Fan Crown"
reward on your channel (it must be SprigCast's own, as Twitch lets only the app that made a reward refund it).
Each claim that follows the rules takes the crown: the price goes up, the reward is renamed "Pal holds the Fan
Crown", chat hears about it and a card shows the new holder for Card seconds. A claim that breaks a rule (the holder
again, too soon) is refunded and chat says why.

Each capture adds what it cost to the viewer's score this month. At the turn of the month the best (points, then
captures, then longest reign) wins the season, chat hears it, and the crown and price start again.

    Base cost (500), Price goes up by Add Points (Each capture adds 250) or Multiply (Multiply by 1.25),
    Highest cost (10,000), Round up to (50)
    Holder must be challenged (on), Cooldown per viewer (0 minutes), You may take it (on), Moderators may take it
    (on; off reads your moderator list every 10 minutes, after connecting Twitch again once)
    New crown each stream (off): the crown and price start again when you go live (the month's scores stay)
    Reset Each Month (on): the season ends on the 1st; off, scores keep adding up. Right-click → Reset This Month
    Chat says (on): Capture words, Refund words, Winner words, with {name} {cost} {next} {captures} {reason}
    Card seconds (20) and the Style tab

Light: it does nothing between claims. Twitch calls (rename, refund, chat) go on a helper thread. The crown and the
month's scores are a small file beside your settings (only Twitch ids, names and numbers; no chat).

Apps: {"do": "fancrown.get"} (holder, cost, next, leaderboard), fancrown.reset (crown and price), fancrown.resetMonth
(clears this month's scores too).

A SprigCast store plugin: add it from Tools → Plugin store.
"""

from __future__ import annotations

import logging
import math
import time
from dataclasses import replace
from pathlib import Path
from typing import Any

import numpy as np

from sprigcast import community
from sprigcast.community import month_name, month_of
from sprigcast.core.lang import tr, tt
from sprigcast.community import number as _n
from sprigcast.community import words as _words
from sprigcast.control.native import ApiError, register_action
from sprigcast.core import avatars, cards, family, painted, people_card, showing
from sprigcast.core.scene import CARD_START
from sprigcast.core.source import Source, register
from sprigcast.events import EVENT_READERS, EVENTS, StreamEvent
from sprigcast.plugin_hooks import register_hotkeys, register_item_menu

log = logging.getLogger(__name__)

PLUGIN = {"id": "fan_crown", "name": "Fan Crown", "version": 77, "adds": "Source",
          "platforms": ("twitch", "kick"),
          "works_with": "Twitch channel points and Kick rewards",
          "about": "Viewers take a crown from each other with channel points; a monthly leaderboard picks a winner.",
          "new": "The crown can be taken with a Kick reward too, at one price on both platforms. Before: The choice to play in chat only is now called Hide, Chat Only, as in the games. Before: On Build its card shows only while you right-click it and pick Show Sample, so it never covers the canvas."}

KIND = "fan_crown"
TURNS = community.Turns()  # the card's booked turns on screen (one redemption card at a time)
EVENT_READERS.add(KIND)
H = cards.H
BOX = (780, H)  # (user 2026-12-09) the glass card with the holder's picture
W = BOX[0]
TITLE = "Fan Crown"
HOLDER_TITLE = "{name} holds the Fan Crown"
CAPTURE = "{name} took the Fan Crown for {cost} points! Next challenge: {next}."
REFUND = "{name}, that Fan Crown claim wasn't taken: {reason}. Your points are back."
WINNER = "{name} won the {month} Fan Crown season with {points} points and {captures} captures!"
LOOK_EVERY_MS = 5000


PRICE_MODES = (("add", "Add Points"), ("multiply", "Multiply"))  # StreamBridge's fixed / multiplier


def next_cost(cost: int, settings: dict[str, Any]) -> int:
    """The price after a capture at `cost`: Price Goes Up by adding points (Each capture adds) or by multiplying
    (Multiply by), like StreamBridge's fixed and multiplier modes; then rounded up and capped."""
    if settings.get("price_mode", "add") == "multiply":
        raised = cost * _n(settings, "multiply_by", 1.25, 1.0, 10.0)
    else:
        raised = cost + _n(settings, "each_capture_adds", 250, 0, 1_000_000)
    step = int(_n(settings, "round_to", 1, 1, 100_000))
    raised = math.ceil(raised / step) * step
    return int(min(raised, _n(settings, "highest_cost", 10_000, 1, 10_000_000)))


class Crown:
    """Who holds it, its price, and this month's scores. Changed on the UI thread only; saved after each change."""

    def __init__(self, path: Path | None = None):
        self.path = path
        self.holder: dict | None = None  # {"id", "name", "since"} (since: time.time())
        self.cost = 0  # 0: the starting price (start)
        # (user 2026-12-27: plugins never set a reward's cost; the rising price stays, by adding or multiplying) the
        # picked reward's own cost on Twitch while nobody had raised it: where the price starts and goes back to
        self.start = 0
        self.month = ""
        self.board: dict[str, dict] = {}  # user id -> {"name", "points", "captures", "longest"} (longest: seconds)
        self.last_claim: dict[str, float] = {}  # user id -> time.time() of their last capture (cooldowns)
        self.winners: list[dict] = []  # past seasons: {"month", "name", "points", "captures"}
        self.shown_until = 0.0  # time.monotonic(): the card shows until then

    # Saving -----------------------------------------------------------------------------------------------------

    def load(self) -> None:
        data = community.load_json(self.path)
        self.holder = data.get("holder") or None
        self.cost = int(data.get("cost") or 0)
        self.start = int(data.get("start") or 0)
        self.month = str(data.get("month") or "")
        self.board = dict(data.get("board") or {})
        self.winners = list(data.get("winners") or [])[-24:]

    def save(self) -> None:
        community.save_json(self.path, {"holder": self.holder, "cost": self.cost, "start": self.start, "month": self.month,
                                        "board": self.board, "winners": self.winners[-24:]})

    # The rules --------------------------------------------------------------------------------------------------

    def price(self, settings: dict[str, Any]) -> int:
        # (an old setup's hidden base_cost only until the reward's own cost is known)
        return self.cost or self.start or int(_n(settings, "base_cost", 500, 1, 10_000_000))

    def learn_start(self, cost: int | None) -> None:
        """The picked reward's cost, as the streamer set it, while the price isn't raised: the price to start from."""
        if cost and not self.cost and int(cost) != self.start:
            self.start = int(cost)
            self.save()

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
        if month == self.month or not settings.get("monthly_reset", True):  # off: the scores keep adding up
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

    def why_not(self, event: StreamEvent, now: float, settings: dict[str, Any], own_id: str = "",
                mods: set[str] | frozenset = frozenset()) -> str:
        """Why this claim can't take the crown ("" when it can)."""
        if self.holder and self.holder.get("id") == event.user_id and settings.get("holder_challenged", True):
            return "you already hold it, so someone else has to take it first"
        wait = _n(settings, "cooldown", 0, 0, 1440) * 60
        last = self.last_claim.get(event.user_id, 0.0)
        if wait and now - last < wait:
            return f"you can claim it again in {math.ceil((wait - (now - last)) / 60)} min"
        if own_id and event.user_id == own_id and not settings.get("you_may_take_it", True):
            return "the streamer can't take it"
        if event.user_id in mods and not settings.get("mods_may_take_it", True):
            return "moderators can't take it"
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
            self.board, self.month = {}, month_of(time.time())
        self.save()

    def leaders(self, most: int = 10) -> list[dict]:
        from sprigcast import ignored

        rows = sorted((r for r in self.board.values() if not ignored.is_ignored("", r.get("name", ""))), key=lambda r: (-r.get("points", 0), -r.get("captures", 0),
                                                          -r.get("longest", 0)))
        return [{"name": r.get("name", ""), "points": r.get("points", 0), "captures": r.get("captures", 0),
                 "longestMinutes": int(r.get("longest", 0)) // 60} for r in rows[:most]]


def _crown_for(crown: Crown, path: Path | None) -> None:
    crown.__init__(path)
    crown.load()


CROWN = community.board("fan_crown.json", Crown(community.account_file("fan_crown.json")), _crown_for)
CROWN.load()
REWARD = community.OwnReward(TITLE, 500, "Take the crown!")
KICK_REWARD = community.KickReward(TITLE, 500, "Take the crown!", key="fan_crown:kick")
STREAM = community.NewStream()
_KICK_COST: list = [None]  # (Kick reward, price) last set beside the Twitch one, so it's sent once
_SETTINGS: dict[str, Any] = {}  # the Fan Crown leaf's settings (the first one), for the event handler
MODS_EVERY_S = 600.0  # your moderator list is read again this often, only while Moderators may take it is off
MODS: dict[str, Any] = {"ids": frozenset(), "at": None, "note": ""}  # note: why it couldn't be read


def look_mods(settings: dict[str, Any], now: float | None = None) -> None:
    """With Moderators may take it off, read who your moderators are (a helper thread, every MODS_EVERY_S); a sign-in
    from before this needs Twitch connected again once, said on the leaf. On (the default), nothing is read."""
    from sprigcast.output import twitch_auth

    if settings.get("mods_may_take_it", True):
        MODS.update(ids=frozenset(), at=None, note="")
        return
    now = time.monotonic() if now is None else now
    if MODS["at"] is not None and now - MODS["at"] < MODS_EVERY_S:
        return
    MODS["at"] = now
    if not twitch_auth.has_scope(twitch_auth.MODS_SCOPE):
        MODS["note"] = "connect Twitch again to check moderators"
        return

    def read():
        try:
            MODS.update(ids=frozenset(twitch_auth.moderator_ids()), note="")
        except Exception:  # noqa: BLE001 - kept as it was; tried again later
            log.info("Fan Crown: couldn't read the moderator list", exc_info=True)

    community.twitch_call(read)


def _say(text: str, platform: str = "twitch") -> None:
    if _SETTINGS.get("chat_says", True):
        community.say_on(platform, text)


def _rename(settings: dict[str, Any]) -> None:
    title = _words(str(settings.get("holder_title") or HOLDER_TITLE), name=CROWN.holder["name"]) if CROWN.holder \
        else str(settings.get("title") or TITLE)
    REWARD.change(title, CROWN.price(settings))
    KICK_REWARD.change(title, CROWN.price(settings))  # one crown, one price on both


def _winner(winner: dict | None, settings: dict[str, Any]) -> None:
    if winner:
        text = _words(str(settings.get("winner_words") or WINNER), name=winner["name"], points=winner["points"],
                      captures=winner["captures"], month=month_name(winner["month"]))
        _say(text)
        if KICK_REWARD.id:
            _say(text, "kick")
        _rename(settings)


def heard(event: StreamEvent, now: float | None = None, own_id: str = "") -> str | None:
    """A stream event, on the UI thread: a claim of our reward takes the crown or is refunded. What happened:
    "taken", a refund reason, or None for an event that isn't ours."""
    settings = dict(_SETTINGS)
    if not settings:
        return None
    now = time.time() if now is None else now
    if event.kind == "online" and event.platform == "twitch" and settings.get("new_each_stream", False):
        if STREAM.twitch():
            CROWN.reset()
            _rename(settings)
        return None
    reward = community.redeemed(event, REWARD, KICK_REWARD)
    if reward is None:
        return None
    if why := community.gated(event, KIND, reward):
        return why
    _winner(CROWN.turn_month(now, settings), settings)
    who = replace(event, user_id=community.viewer_key(event))
    reason = CROWN.why_not(who, now, settings, own_id, MODS["ids"])
    if reason:
        reward.settle(event.ref, False)
        _say(_words(str(settings.get("refund_words") or REFUND), name=event.user, reason=reason), event.platform)
        return reason
    cost, upcoming = CROWN.take(who, now, settings)
    avatars.want(event)  # their picture on the card (user 2026-12-09)
    reward.settle(event.ref, True)
    from sprigcast import chat_bot  # (user 2026-12-17) taking the crown also earns Chat Bot points, when Points are on

    chat_bot.reward(f"{event.platform}:{event.user_id or event.user.lower()}", settings.get("chat_points", 100), event.user,
                    "Fan Crown")
    _rename(settings)
    row = CROWN.board.get(who.user_id, {})
    _say(_words(str(settings.get("capture_words") or CAPTURE), name=event.user, cost=cost, next=upcoming,
                captures=int(row.get("captures", 1))), event.platform)
    TURNS.add(community.take_turn(KIND, _n(settings, "card_seconds", 20, 0, 300), settings))  # waits its turn in its queue (Queue)
    return "taken"


def _heard(event: StreamEvent) -> None:
    own = ""
    if event.kind == "redeem" and event.platform == "kick":  # Kick's sign-in keeps your name, not your id
        from sprigcast.output import stream_details

        if event.user and event.user.lower().replace("_", "-") == stream_details.account("kick").lower().replace("_", "-"):
            own = community.viewer_key(event)
    elif event.kind == "redeem":
        own = community.own_id()
    heard(event, own_id=own)


EVENTS.listen(_heard)


def look_now(api) -> None:
    """Every few seconds on the UI thread: with a Fan Crown added and Twitch connected, make sure the reward is
    there (made once), and keep the leaf's settings at hand for the events."""
    settings = community.settings_of(api, KIND, FanCrownSource.defaults)
    _SETTINGS.clear()
    if settings is None:
        return
    _SETTINGS.update(settings)
    _winner(CROWN.turn_month(time.time(), settings), settings)
    look_mods(settings)
    if CROWN.holder:  # the holder's picture when they took it in an earlier run (user 2026-12-11)
        avatars.want_known(*community.viewer_of(CROWN.holder.get("id", "")), CROWN.holder.get("name", ""))
    holder_title = _words(str(settings.get("holder_title") or HOLDER_TITLE), name=CROWN.holder["name"]) \
        if CROWN.holder else ""
    REWARD.ensure(str(settings.get("title") or TITLE), CROWN.price(settings),
                  also=(holder_title,) if holder_title else (), picked=settings.get("reward_id"), set_cost=True)
    KICK_REWARD.ensure(str(settings.get("title") or TITLE), CROWN.price(settings),
                       picked=settings.get("kick_reward_id"), set_cost=True)
    # the crown's price starts at the Twitch reward's own cost, or the Kick one's when it's the only one picked
    main = REWARD if REWARD.id else KICK_REWARD
    CROWN.learn_start(main.live_cost if main.live_cost is not None
                      else community._picked_cost(getattr(main, "platform", "twitch"), main.id))
    if REWARD.id and KICK_REWARD.id and CROWN.start and _KICK_COST[0] != (KICK_REWARD.id, CROWN.price(settings)):
        _KICK_COST[0] = (KICK_REWARD.id, CROWN.price(settings))
        if (KICK_REWARD.live_cost or community._picked_cost("kick", KICK_REWARD.id)) != CROWN.price(settings):
            KICK_REWARD.change(cost=CROWN.price(settings))
    if KICK_REWARD.id and STREAM.look() and settings.get("new_each_stream", False):
        CROWN.reset()
        _rename(settings)


_TIMER = community.every(LOOK_EVERY_MS, look_now)


# The card ----------------------------------------------------------------------------------------------------

def card_words(settings: dict[str, Any]) -> tuple[str, str]:
    name = CROWN.holder["name"] if CROWN.holder else ""
    big = _words(str(settings.get("holder_title") or HOLDER_TITLE), name=cards.marked(name))
    return big, f"Next challenge: {CROWN.price(settings):,} points"


EYEBROW = "Fan Crown"  # (user 2026-12-06, plugin looks redesign) the card's top line


def tiles(settings: dict[str, Any], name: str) -> list[tuple[str, str]]:
    """(173) the card's three stat tiles: next challenge, the holder's captures, how long they've held it."""
    price = f"{CROWN.price(settings):,}"
    if CROWN.holder and CROWN.holder.get("name") == name:
        row = CROWN.board.get(CROWN.holder.get("id"), {})
        held = max(0, int((time.time() - float(CROWN.holder.get("since") or time.time())) // 60))
        return [("Next Challenge", price), ("Captures", str(int(row.get("captures", 1)))),
                ("Held", f"{held} min" if held < 60 else f"{held // 60} h {held % 60} min")]
    if name:  # the Preview's stand-in holder
        return [("Next Challenge", price), ("Captures", "3"), ("Held", "12 min")]
    return [("Next Challenge", price), ("Captures", "0"), ("Held", "0 min")]


def paint_fitted(big: str, small: str, settings: dict[str, Any], detail: float = 1.0):
    """(user 2026-12-09) the glass card with the one crowned viewer: their picture, who holds the crown, and the
    next challenge's cost under it."""
    look = cards.look_of(settings)
    name, _rest = family.split_name(big)
    shown = cards.Words(big, eyebrow=EYEBROW, chip="Holder" if name else "Up for Grabs")
    person = people_card.Person(name, people_card.face(name), crown=True, open=not name)
    return people_card.paint_spotlight(BOX[0], shown, person, small, look, detail, height=BOX[1])


@register(KIND)
class FanCrownSource(Source):
    label = "Fan Crown"
    defaults = {**community.WAIT_DEFAULTS, "monthly_reset": True, "title": TITLE, "holder_title": HOLDER_TITLE, "base_cost": 500, "each_capture_adds": 250, "chat_points": 100,
                "price_mode": "add", "multiply_by": 1.25, "highest_cost": 10000, "round_to": 1, "holder_challenged": True, "cooldown": 0,
                "you_may_take_it": True, "mods_may_take_it": True, "new_each_stream": False, "chat_says": True, "capture_words": CAPTURE,
                "refund_words": REFUND, "winner_words": WINNER, "on_screen": showing.HIDE, "card_seconds": 20,
                "text_color": "#ffffff", "card_color": "#201335f0", "accent_color": "#f4cc63", "font": "",
                "text_scale": 100, "corners": "leaf", "show_badge": False, "custom_look": ""}
    ranges = {**community.WAIT_RANGES, "base_cost": (1, 1_000_000, 50, ""), "each_capture_adds": (0, 100_000, 50, ""),
              "highest_cost": (1, 1_000_000, 500, ""), "round_to": (1, 10_000, 1, ""), "cooldown": (0, 1440, 1, "min"),
              "card_seconds": (0, 300, 1, "s"), "chat_points": (0, 100_000, 10, ""),
              "multiply_by": (1.0, 10.0, 0.05, "×")}  # (user 2026-12-24) decimal sliders
    # (user 2026-12-05 "all plugins need a v1 makeover") titled cards on Settings, units beside the boxes
    # (user 2026-12-27) the price starts at the picked reward's own cost: no starting cost to set here
    form_hides = ("base_cost",)
    cards = (
        ("Crown", ("reward_id", "kick_reward_id", "title", "holder_title", "new_each_stream", "monthly_reset", "on_screen", "card_seconds")),
        ("Cost", ("price_mode", "each_capture_adds", "multiply_by", "highest_cost", "round_to",
                  "cooldown")),
        ("Rules", ("holder_challenged", "you_may_take_it", "mods_may_take_it", "chat_points")),
        ("Chat", ("capture_words", "refund_words", "winner_words")),
        ("Queue", community.WAIT_KEYS),
    )
    card_switches = {"Chat": "chat_says"}
    # (user 2026-12-22, Petal's step pages) numbered steps; the queue (fine as it is for most) waits under More
    steps = (("Quick Start", ("reward_id", "kick_reward_id", "title", "holder_title", "on_screen", "card_seconds")),
             ("Rising Price", ("price_mode", "each_capture_adds", "multiply_by", "highest_cost", "round_to",
                       "cooldown")),
             ("Rules", ("holder_challenged", "you_may_take_it", "mods_may_take_it", "chat_points", "new_each_stream")),
             ("Leaderboard", ("monthly_reset",)),  # (user 2026-12-27, Petal plugins9) its table, Reset, Past Winners
             ("What Chat Says", ("chat_says", "capture_words", "refund_words", "winner_words")))
    step_platforms = {"Quick Start": ("twitch", "kick")}  # a Twitch reward: greyed with Sign In until Twitch is signed in
    long_text = ("capture_words", "refund_words", "winner_words")
    reward_picks = {"reward_id": ("twitch", lambda: REWARD), "kick_reward_id": ("kick", lambda: KICK_REWARD)}  # (user 2026-12-08) picked from Tools > Rewards
    labels = {**community.WAIT_LABELS, "on_screen": showing.LABEL, "reward_id": "Twitch Reward",
              "kick_reward_id": "Kick Reward", "chat_points": "Chat Bot Points",
              "chat_says": "Chat Messages"}
    choices = {community.QUEUE_KEY: community.queue_choices, "on_screen": showing.CHAT_CHOICES, "price_mode": PRICE_MODES}
    shows_when = {"card_seconds": (showing.KEY, (showing.HIDE,)), "each_capture_adds": ("price_mode", ("add",)), "multiply_by": ("price_mode", ("multiply",)),
                  "capture_words": ("chat_says", (True,)), "refund_words": ("chat_says", (True,)),
                  "winner_words": ("chat_says", (True,))}
    sleeps = True
    keeps_picture = True
    sharp = True
    own_sprig = BOX  # the glass card with the holder's picture
    own_sprig_corner = "top_left"
    own_sprig_height = CARD_START  # (user 2026-12-08) starts 480 wide on 1080p, height by its shape
    channel_order = painted.Frame.channel_order

    @classmethod
    def sample(cls, settings: dict[str, Any], detail: float = 1.0, simulation: str | None = None):
        """The crown's card with a stand-in holder (the pop-up's Preview, and its Simulate pick): nothing changes."""
        s = {**cls.defaults, **settings}
        big, small = cls._sample_words(s)
        return paint_fitted(big, small, s, detail)

    @classmethod
    def simulations(cls, settings: dict[str, Any]) -> list[tuple[str, str, str]]:
        return [("twitch:redeem", "Crown Claim", "twitch")]  # a channel point reward: Twitch's own

    def simulate(self, simulation: str) -> bool:
        """The card with made-up words on this leaf for its usual time: no reward, board or chat touched."""
        if simulation not in {sid for sid, _, _ in self.simulations(self.settings)}:
            return False
        s = {**self.defaults, **self.settings}
        self._trial.show(self._sample_words(s), _n(s, "card_seconds", 20, 1, 300), KIND, s)  # waits its turn like a real one
        self._hidden_key = None
        return True

    @classmethod
    def _sample_words(cls, s: dict[str, Any]) -> tuple[str, str]:
        from sprigcast.community import SAMPLE_NAMES

        big = _words(str(s.get("holder_title") or HOLDER_TITLE), name=cards.marked(SAMPLE_NAMES[0]))
        cost = next_cost(int(_n(s, "base_cost", 500, 1, 10_000_000)), s)  # (a sample: no reward read)
        return big, f"Next challenge: {cost:,} points"

    def __init__(self, source_id: str, settings: dict[str, Any]):
        super().__init__(source_id, settings)
        self._trial = community.Trial()  # a Simulate moment (simulate)
        self._frame = painted.Frame()
        self._card = painted.Aside(self._frame)
        self._hidden_key: tuple | None = None
        s = {**self.defaults, **settings}
        self._show = showing.Showing(placed_for=_n(s, "card_seconds", 20, 0, 300), owner=self.id)
        self._w = W
        self.status = "waiting for a claim"

    @property
    def size(self) -> tuple[int, int]:
        return self._w, H

    def update(self, settings: dict[str, Any]) -> None:
        super().update(settings)
        self._hidden_key = None
        self._card.forget()
        s = {**self.defaults, **settings}
        self._show.placed(_n(s, "card_seconds", 20, 0, 300))  # settings changed: shown so you see it

    def sleep(self) -> None:
        self._frame.release()

    def video_frame(self) -> np.ndarray | None:
        settings = self.settings
        holder = CROWN.holder["name"] if CROWN.holder else ""
        self.status = MODS["note"] or (f"{holder} holds it" if holder else (
            "waiting for a claim" if REWARD.id or KICK_REWARD.id else "pick its reward in Settings"))
        trial = self._trial.now()
        has = bool(holder)
        # (user 2026-12-08) Stay On Screen, or Hide After its seconds: shown when placed, then only when set off
        want = (trial is not None or showing.stays(settings) or self._show.placing()
                or (has and TURNS.on()))
        self._show.step(want, never=showing.chat_only(settings))
        if self._show.hidden:
            self._show.gone()
            key = ("hidden", self._w)
            if key == self._hidden_key:
                return None
            self._hidden_key = key
            self._card.drop()
            self._frame.release()
            return painted.clear_frame(self._w, H)
        self._hidden_key = None
        big, small = trial or (card_words(settings) if has else ("The Fan Crown is up for grabs", f"Claim it for {CROWN.price(settings):,} points"))
        if has and trial is None:  # (user 2026-12-09) how long they've held it, under their name
            small = f"Held {tiles(settings, holder)[2][1]} · Next challenge {CROWN.price(settings):,} points"
        key = (big, small, cards.look_of(settings).key, self.detail, avatars.LANDED[0])  # (drawn again as pictures arrive)
        frame = self._card.picture(key, paint_fitted, big, small, dict(settings), self.detail)
        if frame is not None:
            self._w = self._card.width(frame)
        return self._show.out(frame)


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
            "reward": bool(REWARD.id or KICK_REWARD.id)}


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


def _menu(api, source, add):
    if source is not None and source.kind == KIND:
        add("Reset This Month", lambda: _reset_month(api, {}))


def _hotkeys(collection):
    if not any(s.kind == KIND for s in collection.sources):
        return []
    return [("fan_crown:reset_month", "Fan Crown: Reset This Month")]


def _run_hotkey(api, hid):
    if hid != "fan_crown:reset_month":
        return None
    try:
        _reset_month(api, {})
    except ApiError as exc:
        return exc.message
    return None


register_item_menu(_menu)
register_hotkeys(_hotkeys, _run_hotkey)
register_action("fancrown.get", "Who holds the Fan Crown, its price, and this month's leaderboard.", {}, _get)
register_action("fancrown.reset", "Take the Fan Crown back and start the price again (scores stay).", {}, _reset)
register_action("fancrown.resetMonth", "Start the Fan Crown and this month's scores again.", {}, _reset_month)



def _longest(minutes: int) -> str:
    """Petal's board: "1h 40m", "52m"."""
    return tr("{h}h {m}m", h=minutes // 60, m=minutes % 60) if minutes >= 60 else tr("{m}m", m=minutes)


def board_rows() -> list[tuple]:
    """(user 2026-12-27) Fan Crown's leaderboard: who spent most taking the crown (as the month's winner is picked),
    their captures, and their longest reign."""
    return [(r["name"], f"{r['points']:,}", str(r["captures"]), _longest(int(r["longestMinutes"])))
            for r in CROWN.leaders()]


def past_winners() -> list[tuple]:
    return [(month_name(w.get("month", "")), w.get("name", ""), tr("{points} points", points=f"{int(w.get('points', 0)):,}"))
            for w in reversed(CROWN.winners)]


def reset_month_now() -> None:
    """Reset Now in its settings: the month starts over (as fancrown.resetMonth)."""
    CROWN.reset(month_too=True)
    _rename(dict(_SETTINGS) or FanCrownSource.defaults)


FanCrownSource.leaderboard = community.Leaderboard("Leaderboard", ("Points", "Captures", "Longest"), board_rows,
                                                   past_winners, reset_month_now, files=("fan_crown.json",))
