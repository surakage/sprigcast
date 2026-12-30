"""Roll Call: a daily check-in for your viewers with a channel point reward, and a monthly leaderboard.

Add Roll Call (+ → Plugins → Roll Call) and connect Twitch (Settings › Going Live › Destinations): SprigCast makes the "Roll Call"
reward on your channel. Each viewer checks in once a day (your PC's calendar). A check-in is kept (chat says their
count and rank, and a card shows who checked in and the top names); a second one the same day is refunded and,
with Say already, chat tells them. At the turn of the month the viewer with the most check-ins wins (a tie goes to
whoever checked in first that month), chat hears it, and the counts start again (Reset Each Month, on; off, they
keep adding up). Right-click the leaf → Reset This Month (or its hotkey) starts them again by hand.

    Reset Each Month (on), Cost (100), Checked-in words {name} {checkins} {count} {rank} {month}, Say already (on) + Already words {name},
    Say the winner (on) + Winner words {name} {checkins} {count} {month}, Names on the card (5), Card seconds (20), Style tab

Light: nothing runs between check-ins; Twitch calls go on a helper thread; the month's counts are a small file
beside your settings (Twitch ids, names and counts only).

Apps: {"do": "rollcall.get"} (month, leaders), rollcall.resetMonth.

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
from sprigcast.core.lang import tr, tt
from sprigcast.core import avatars, cards, painted, people_card, showing
from sprigcast.core.scene import CARD_START
from sprigcast.core.source import Source, register
from sprigcast.events import EVENT_READERS, EVENTS, StreamEvent
from sprigcast.plugin_hooks import register_hotkeys, register_item_menu

log = logging.getLogger(__name__)

PLUGIN = {"id": "roll_call", "name": "Roll Call", "version": 76, "adds": "Source",
          "platforms": ("twitch", "kick"),
          "works_with": "Twitch channel points and Kick rewards",
          "about": "A daily check-in for your viewers with channel points, and a monthly leaderboard.",
          "new": "Viewers can check in with a Kick reward too: pick it beside the Twitch one. Before: The choice to play in chat only is now called Hide, Chat Only, as in the games. Before: On Build its card shows only while you right-click it and pick Show Sample, so it never covers the canvas."}

KIND = "roll_call"
TURNS = community.Turns()  # the card's booked turns on screen (one redemption card at a time)
EVENT_READERS.add(KIND)
H = people_card.TALL  # (user 2026-12-09) the glass card with the row of pictures
BOX = (700, H)
W = BOX[0]
TITLE = "Roll Call"
CHECKED = "{name} checked in! You have {checkins} for {month} and rank #{rank}."
ALREADY = "{name}, you already checked in today. Your points are back."
WINNER = "{name} won the {month} Roll Call with {checkins}!"


class Book:
    """This month's check-ins: user id -> {"name", "count", "first", "day"}. Changed on the UI thread only."""

    def __init__(self, path=None):
        self.path = path
        data = community.load_json(path)
        self.month = str(data.get("month") or "")
        self.rows: dict[str, dict] = dict(data.get("rows") or {})
        self.winners: list[dict] = list(data.get("winners") or [])[-24:]
        self.shown_until = 0.0
        self.last_name = ""

    def save(self) -> None:
        community.save_json(self.path, {"month": self.month, "rows": self.rows, "winners": self.winners[-24:]})

    def turn_month(self, now: float, monthly: bool = True) -> dict | None:
        """A new month: its winner (kept, and returned to be said), counts start again. Reset Each Month off: the
        counts keep adding up."""
        month = community.month_of(now)
        if not self.month:
            self.month = month
            return None
        if month == self.month or not monthly:
            return None
        winner = None
        if self.rows:
            uid, row = min(self.rows.items(), key=lambda kv: (-kv[1].get("count", 0), kv[1].get("first", 0)))
            winner = {"month": self.month, "id": uid, "name": row.get("name", ""), "count": row.get("count", 0)}
            self.winners.append(winner)
        self.month, self.rows = month, {}
        self.save()
        return winner

    def check_in(self, uid: str, name: str, now: float) -> bool:
        """False when they checked in today already."""
        day = community.day_of(now)
        row = self.rows.get(uid)
        if row is not None and row.get("day") == day:
            return False
        if row is None:
            row = self.rows[uid] = {"name": name, "count": 0, "first": now}
        row.update(name=name, count=int(row.get("count", 0)) + 1, day=day)
        self.save()
        return True

    def ranked(self) -> list[tuple[str, dict]]:
        return sorted(self.rows.items(), key=lambda kv: (-kv[1].get("count", 0), kv[1].get("first", 0)))

    def rank(self, uid: str) -> int:
        return next((i for i, (u, _) in enumerate(self.ranked(), 1) if u == uid), 0)


BOOK = community.board("roll_call.json", Book(community.account_file("roll_call.json")), Book.__init__)
REWARD = community.OwnReward(TITLE, 100, "Check in for today!")
KICK_REWARD = community.KickReward(TITLE, 100, "Check in for today!", key="roll_call:kick")
_SETTINGS: dict[str, Any] = {}


def _checkins(count: int) -> str:
    return f"{count:,} check-in{'' if count == 1 else 's'}"


def _winner(winner: dict | None, settings: dict[str, Any]) -> None:
    if winner and settings.get("say_winner", True):
        text = community.words(str(settings.get("winner_words") or WINNER), name=winner["name"],
                               count=winner["count"], checkins=_checkins(winner["count"]),
                               month=community.month_name(winner["month"]))
        community.say(text)
        if KICK_REWARD.id:
            community.say_on("kick", text)


def heard(event: StreamEvent, now: float | None = None) -> str | None:
    """"in", "already" or None (not ours)."""
    settings = dict(_SETTINGS)
    if not settings:
        return None
    now = time.time() if now is None else now
    if event.kind == "online" and event.platform == "twitch":
        _winner(BOOK.turn_month(now, bool(settings.get("monthly_reset", True))), settings)
        return None
    reward = community.redeemed(event, REWARD, KICK_REWARD)
    if reward is None:
        return None
    if why := community.gated(event, KIND, reward):
        return why
    _winner(BOOK.turn_month(now, bool(settings.get("monthly_reset", True))), settings)
    who = community.viewer_key(event)
    if not BOOK.check_in(who, event.user, now):
        reward.settle(event.ref, False)
        if settings.get("say_already", True):
            community.say_on(event.platform, community.words(str(settings.get("already_words") or ALREADY),
                                                             name=event.user))
        return "already"
    reward.settle(event.ref, True)
    from sprigcast import chat_bot  # (user 2026-12-17) a check-in also earns Chat Bot points, when Points are on

    chat_bot.reward(f"{event.platform}:{event.user_id or event.user.lower()}", settings.get("chat_points", 10), event.user,
                    "Roll Call")
    row = BOOK.rows[who]
    community.say_on(event.platform, community.words(str(settings.get("checked_words") or CHECKED), name=event.user,
                                                     count=int(row["count"]), checkins=_checkins(int(row["count"])),
                                                     rank=BOOK.rank(who), month=community.month_name(BOOK.month)))
    BOOK.last_name = event.user
    avatars.want(event)  # their picture on the card (user 2026-12-09)
    TURNS.add(community.take_turn(KIND, number(settings, "card_seconds", 20, 0, 300), settings))  # waits its turn in its queue (Queue)
    return "in"


def _heard(event: StreamEvent) -> None:
    heard(event)


EVENTS.listen(_heard)


def look_now(api) -> None:
    settings = community.settings_of(api, KIND, RollCallSource.defaults)
    _SETTINGS.clear()
    if settings is None:
        return
    _SETTINGS.update(settings)
    _winner(BOOK.turn_month(time.time(), bool(settings.get("monthly_reset", True))), settings)
    for uid, row in BOOK.ranked()[:3]:  # the top three's pictures, saved from an earlier run (user 2026-12-11)
        avatars.want_known(*community.viewer_of(uid), row.get("name", ""))
    REWARD.ensure(str(settings.get("title") or TITLE), int(number(settings, "cost", 100, 1, 1_000_000)),
                  picked=settings.get("reward_id"))
    KICK_REWARD.ensure(str(settings.get("title") or TITLE), picked=settings.get("kick_reward_id"))


_TIMER = community.every(5000, look_now)


def card_words(settings: dict[str, Any]) -> tuple[str, str]:
    most = int(number(settings, "names_on_card", 5, 1, 10))
    top = " · ".join(f"{i}. {row.get('name', '')} {row.get('count', 0)}"
                     for i, (_, row) in enumerate(BOOK.ranked()[:most], 1))
    return f"{cards.marked(BOOK.last_name)} checked in!", top


EYEBROW = "Roll Call"  # (user 2026-12-06, plugin looks redesign) the card's top line


def paint_fitted(big: str, small: str, settings: dict[str, Any], detail: float = 1.0):
    """(user 2026-12-09) the glass card: who checked in, then the month's top three as viewers' pictures, 1st in
    the middle with a crown, each name with their check-ins this month."""
    look = cards.look_of(settings)
    from datetime import datetime

    rows = []  # small is "1. Name 12 · 2. Name 10 · ..."
    for part in small.split(" · ") if small else []:
        place, dot, rest = part.partition(". ")
        if not dot or not place.isdigit():
            continue  # (the open card's "Check in with channel points")
        name, _, count = rest.rpartition(" ")
        rows.append((name or rest, count))
    people = []
    for i in range(3):
        if i < len(rows):
            name, count = rows[i]
            shown_name = f"{name} · {count}" if count.isdigit() else name  # their check-ins this month
            people.append(people_card.Person(shown_name, people_card.face(name), ("1st", "2nd", "3rd")[i], crown=i == 0))
        else:
            people.append(people_card.Person("", None, ("1st", "2nd", "3rd")[i], open=True))
    title = big.replace("!", "") if big.endswith("checked in!") else big
    shown = cards.Words(title + ("!" if title != big else ""), eyebrow=EYEBROW, chip=datetime.now().strftime("%B"))
    return people_card.paint_podium(BOX[0], shown, people, look, detail, height=BOX[1])


@register(KIND)
class RollCallSource(Source):
    label = "Roll Call"
    defaults = {**community.WAIT_DEFAULTS, "monthly_reset": True, "title": TITLE, "cost": 100, "chat_points": 10, "checked_words": CHECKED, "say_already": True, "already_words": ALREADY,
                "say_winner": True, "winner_words": WINNER, "names_on_card": 5, "on_screen": showing.HIDE, "card_seconds": 20,
                "text_color": "#f2f7f3", "card_color": "#151c19e0", "accent_color": "#7ed87a", "font": "",
                "text_scale": 100, "corners": "leaf", "show_badge": False, "custom_look": ""}
    choices = {community.QUEUE_KEY: community.queue_choices, "on_screen": showing.CHAT_CHOICES}
    reward_picks = {"reward_id": ("twitch", lambda: REWARD), "kick_reward_id": ("kick", lambda: KICK_REWARD)}  # (user 2026-12-08) picked from Tools > Rewards
    labels = {**community.WAIT_LABELS, "on_screen": showing.LABEL, "reward_id": "Twitch Reward",
              "kick_reward_id": "Kick Reward", "chat_points": "Chat Bot Points",
              "monthly_reset": "Reset Each Month", "names_on_card": "Names on the Card",
              "checked_words": "Checked-In Words"}
    ranges = {**community.WAIT_RANGES, "cost": (1, 1_000_000, 25, ""), "names_on_card": (1, 10, 1, ""), "card_seconds": (0, 300, 1, "s"),
              "chat_points": (0, 100_000, 10, "")}
    # (user 2026-12-05 "all plugins need a v1 makeover") titled cards on Settings, units beside the boxes
    # (user 2026-12-27 "only allow it to select the correct reward") the cost is set where the reward is made:
    # Tools > Rewards. The old setting stays saved, unused
    form_hides = ("cost",)
    cards = (
        ("Check-In", ("reward_id", "kick_reward_id", "title", "chat_points", "names_on_card", "on_screen", "card_seconds", "monthly_reset")),
        ("Chat", ("checked_words", "say_already", "already_words", "say_winner", "winner_words")),
        ("Queue", community.WAIT_KEYS),
    )
    # (user 2026-12-22 "with this style") the 3-step page; the queue waits under More
    steps = (("Quick Start", ("reward_id", "kick_reward_id", "title", "chat_points")),
             ("The Card", ("names_on_card", "on_screen", "card_seconds")),
             ("Leaderboard", ("monthly_reset",)),  # (user 2026-12-27, Petal plugins9) its table, Reset, Past Winners
             ("What Chat Says", ("checked_words", "say_already", "already_words", "say_winner", "winner_words")))
    step_platforms = {"Quick Start": ("twitch", "kick")}  # a Twitch reward: greyed with Sign In until Twitch is signed in
    long_text = ("checked_words", "already_words", "winner_words")
    shows_when = {"card_seconds": (showing.KEY, (showing.HIDE,)), "already_words": ("say_already", (True,)), "winner_words": ("say_winner", (True,))}
    sleeps = True
    keeps_picture = True
    sharp = True
    own_sprig = BOX  # the glass card with its row of pictures
    own_sprig_corner = "top_left"
    own_sprig_height = CARD_START  # (user 2026-12-08) starts 480 wide on 1080p, height by its shape
    channel_order = painted.Frame.channel_order

    @classmethod
    def sample(cls, settings: dict[str, Any], detail: float = 1.0, simulation: str | None = None):
        """A check-in's card with stand-in names (the pop-up's Preview, and its Simulate pick): nothing changes."""
        s = {**cls.defaults, **settings}
        big, small = cls._sample_words(s)
        return paint_fitted(big, small, s, detail)

    @classmethod
    def simulations(cls, settings: dict[str, Any]) -> list[tuple[str, str, str]]:
        return [("twitch:redeem", "Check-In", "twitch")]  # a channel point reward: Twitch's own

    def simulate(self, simulation: str) -> bool:
        """The card with made-up words on this leaf for its usual time: no reward, board or chat touched."""
        if simulation not in {sid for sid, _, _ in self.simulations(self.settings)}:
            return False
        s = {**self.defaults, **self.settings}
        self._trial.show(self._sample_words(s), number(s, "card_seconds", 20, 1, 300), KIND, s)  # waits its turn like a real one
        self._hidden_key = None
        return True

    @classmethod
    def _sample_words(cls, s: dict[str, Any]) -> tuple[str, str]:
        from sprigcast.community import SAMPLE_NAMES

        most = int(number(s, "names_on_card", 5, 1, 10))
        top = " · ".join(f"{i}. {n} {14 - 2 * i}" for i, n in enumerate(SAMPLE_NAMES[:most], 1))
        return f"{cards.marked(SAMPLE_NAMES[0])} checked in!", top

    def __init__(self, source_id: str, settings: dict[str, Any]):
        super().__init__(source_id, settings)
        self._trial = community.Trial()  # a Simulate moment (simulate)
        self._frame = painted.Frame()
        self._card = painted.Aside(self._frame)
        self._hidden_key: tuple | None = None
        s = {**self.defaults, **settings}
        self._show = showing.Showing(placed_for=number(s, "card_seconds", 20, 0, 300), owner=self.id)
        self._w = W
        self.status = "waiting for check-ins"

    @property
    def size(self) -> tuple[int, int]:
        return self._w, H

    def update(self, settings: dict[str, Any]) -> None:
        super().update(settings)
        self._hidden_key = None
        self._card.forget()
        s = {**self.defaults, **settings}
        self._show.placed(number(s, "card_seconds", 20, 0, 300))  # settings changed: shown so you see it

    def sleep(self) -> None:
        self._frame.release()

    def video_frame(self) -> np.ndarray | None:
        settings = self.settings
        self.status = (f"{len(BOOK.rows)} checked in this month" if REWARD.id or KICK_REWARD.id
                       else "pick its reward in Settings")
        trial = self._trial.now()
        has = bool(BOOK.last_name)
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
        big, small = trial or (card_words(settings) if has else ("Roll Call is open", card_words(settings)[1] or "Check in with channel points"))
        key = (big, small, cards.look_of(settings).key, self.detail, avatars.LANDED[0])  # (drawn again as pictures arrive)
        frame = self._card.picture(key, paint_fitted, big, small, dict(settings), self.detail)
        if frame is not None:
            self._w = self._card.width(frame)
        return self._show.out(frame)


def _check(api) -> None:
    if community.settings_of(api, KIND, {}) is None:
        raise ApiError("not_found", "Add Roll Call first (+ → Plugins → Roll Call).")


def _get(api, data):
    _check(api)
    return {"month": BOOK.month, "reward": bool(REWARD.id or KICK_REWARD.id),
            "leaders": [{"name": r.get("name", ""), "count": r.get("count", 0)} for _, r in BOOK.ranked()[:10]]}


def reset_month() -> None:
    """The month's counts start again now (by hand): no winner is said."""
    BOOK.month, BOOK.rows = community.month_of(time.time()), {}
    BOOK.save()


def _reset_month(api, data):
    _check(api)
    reset_month()
    return _get(api, data)


def _menu(api, source, add):
    if source is not None and source.kind == KIND:
        add("Reset This Month", reset_month)


def _hotkeys(collection):
    if not any(s.kind == KIND for s in collection.sources):
        return []
    return [("roll_call:reset_month", "Roll Call: Reset This Month")]


def _run_hotkey(api, hid):
    if hid == "roll_call:reset_month":
        reset_month()
    return None


register_item_menu(_menu)
register_hotkeys(_hotkeys, _run_hotkey)


register_action("rollcall.get", "This month's Roll Call check-ins, most first.", {}, _get)
register_action("rollcall.resetMonth", "Start this month's Roll Call counts again.", {}, _reset_month)


def _day_words(day: str, today=None) -> str:
    """A check-in's day ("2026-12-27") as "Today", "Yesterday" or "Dec 24" (Petal pc-08 plugins9)."""
    try:
        from datetime import date, timedelta

        d = date.fromisoformat(str(day))
        now = today or date.today()
        if d == now:
            return tr("Today")
        if d == now - timedelta(days=1):
            return tr("Yesterday")
        return f"{d:%b} {d.day}"  # (not %-d: Windows has no such code)
    except ValueError:
        return str(day)


def board_rows() -> list[tuple]:
    """(user 2026-12-27 "roll call track how many times they check in track with a leaderboard") most check-ins
    first, with each viewer's last check-in day."""
    from sprigcast import ignored

    return [(row.get("name", ""), str(int(row.get("count", 0))), _day_words(row.get("day", "")))
            for _uid, row in BOOK.ranked() if not ignored.is_ignored("", row.get("name", ""))]


def past_winners() -> list[tuple]:
    return [(community.month_name(w.get("month", "")), w.get("name", ""),
             tr("{count} check-ins", count=int(w.get("count", 0)))) for w in reversed(BOOK.winners)]


RollCallSource.leaderboard = community.Leaderboard("Leaderboard", ("Check-Ins", "Last Check-In"), board_rows,
                                                   past_winners, reset_month, files=("roll_call.json",))
