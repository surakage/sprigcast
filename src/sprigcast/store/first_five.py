"""First Five: the first viewers each stream claim 1st to 5th place with channel points (1 to 5 places, you pick).

Add First Five (+ → Plugins → First Five) and connect Twitch (Settings › Going Live › Destinations): SprigCast makes one reward per
place, "First Five: Claim 1st Place" up to "5th Place" (its own, so it may refund them). Places (1 to 5, user
2026-12-05: "if they just want 1 redeem they can set it up for that"): places you don't use are hidden from
viewers, not deleted, so turning them back on keeps their history. When you go live only 1st is open;
each claim renames that reward ("Fern was 1st"), closes it and opens the next. A claim out of turn, or from a viewer
who already has a place this stream, is refunded and chat says why. Going offline closes all five; going live again
starts them fresh. Each place scores for the month (5, 4, 3, 2, 1); ties go to more 1st places, then whoever scored
first. A card shows who just claimed and this stream's places.

Kept for each viewer (user 2026-12-05 "track the data"): points, how many times they took each place, their claims
in all and their last claim, plus each stream's places and each month's winner. Reset Each Month (on) starts the
scores again on the 1st (the winner is said and kept); off, they add up for good. Right-click the leaf → Reset
This Month starts them again by hand.

    Places (5), Reset Each Month (on), Cost (100), Claim title "First Five: Claim {place} Place", Claimed title "{name} was {place}"
    Claimed words {name} {place} {points}, Say refunds (on) + Refund words {name} {reason}
    Say the winner (on) + Winner words {name} {points} {firsts} {month}, Card seconds (15), Style tab

Light: nothing runs between claims; Twitch calls go on a helper thread; the month's scores are a small file beside
your settings (Twitch ids, names and numbers).

Apps: {"do": "firstfive.get"} (places this stream, month leaders with their counts, past winners), firstfive.reset
(clears this stream's places and opens 1st again), firstfive.resetMonth (starts this month's scores again).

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
from sprigcast.core import avatars, cards, painted, people_card, showing
from sprigcast.core.scene import CARD_START
from sprigcast.core.source import Source, register
from sprigcast.events import EVENT_READERS, EVENTS, StreamEvent
from sprigcast.plugin_hooks import live_for_viewers, register_hotkeys, register_item_menu

log = logging.getLogger(__name__)

PLUGIN = {"id": "first_five", "name": "First Five", "version": 79, "adds": "Source",
          "platforms": ("twitch", "kick"),
          "works_with": "Twitch channel points and Kick rewards",
          "about": "The first five viewers each stream claim 1st to 5th place, with a monthly leaderboard.",
          "new": "Each place's Twitch and Kick rewards sit side by side on one line. Before: Places can be claimed with Kick rewards too: a place taken on one platform is taken on both. Before: The choice to play in chat only is now called Hide, Chat Only, as in the games. Before: On Build its card shows only while you right-click it and pick Show Sample, so it never covers the canvas. Before: Quick Start: pick how many places and their rewards. The rest has its own steps."}

KIND = "first_five"
TURNS = community.Turns()  # the card's booked turns on screen (one redemption card at a time)
EVENT_READERS.add(KIND)
H = people_card.TALL  # (user 2026-12-09) the glass card with the row of pictures
BOX = (780, H)
W = BOX[0]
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

    def turn_month(self, now: float, monthly: bool = True) -> dict | None:
        """A new month: the old one's winner (kept, and returned to be said), scores start again. With Reset Each
        Month off the scores keep adding up."""
        month = community.month_of(now)
        if not self.month:
            self.month = month
            return None
        if month == self.month or not monthly:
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

    def reset_month(self, now: float) -> None:
        """Scores start again now (by hand): no winner is said."""
        self.month, self.rows = community.month_of(now), {}
        self.save()

    def why_not(self, uid: str, place: int, count: int = 5) -> str:
        if any(p["id"] == uid for p in self.places):
            return "you already have a place this stream"
        if place >= count or len(self.places) >= count:
            return "every place is taken" if count > 1 else "1st place is taken"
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
        taken = list(row.get("taken") or [0] * len(PLACES))[:len(PLACES)]
        taken += [0] * (len(PLACES) - len(taken))
        taken[place] += 1
        row["taken"] = taken  # how many times they took 1st, 2nd... 5th
        row["claims"] = int(row.get("claims", 0)) + 1
        row["last"] = now
        self.save()
        return SCORES[place]

    def leaders(self, most: int = 10) -> list[dict]:
        from sprigcast import ignored

        rows = sorted((r for r in self.rows.values() if not ignored.is_ignored("", r.get("name", ""))), key=lambda r: (-r.get("points", 0), -r.get("firsts", 0), r.get("first", 0)))
        return [{"name": r.get("name", ""), "points": r.get("points", 0), "firsts": r.get("firsts", 0),
                 "claims": r.get("claims", r.get("firsts", 0)), "taken": list(r.get("taken") or [])}
                for r in rows[:most]]


BOARD = community.board("first_five.json", Board(community.account_file("first_five.json")), Board.__init__)
REWARDS = [community.OwnReward(CLAIM_TITLE.format(place=p), 100, "Be one of the first five!") for p in PLACES]
KICK_REWARDS = [community.KickReward(CLAIM_TITLE.format(place=p), 100, "Be one of the first five!",
                                     key=f"first_five:kick:{i}") for i, p in enumerate(PLACES, 1)]
STREAM = community.NewStream()
for _reward in REWARDS + KICK_REWARDS:
    _reward.manages_on = True  # one place shows at a time: Tools → Rewards → Show In leaves these to First Five
_SETTINGS: dict[str, Any] = {}
_LIVE = [None]  # what the rewards were last set for: True live, False offline, None not yet
_COUNT: list = [None]  # how many places, and which rewards, were last set


def _ready(count: int) -> bool:
    """Every place offered has its reward, on Twitch or on Kick."""
    return all(r.id for r in REWARDS[:count]) or all(r.id for r in KICK_REWARDS[:count])


def count_of(settings: dict[str, Any]) -> int:
    """How many places are offered (1 to 5)."""
    return int(number(settings, "places", 5, 1, len(PLACES)))


def _title(settings: dict[str, Any], i: int) -> str:
    if i < len(BOARD.places):
        return community.words(str(settings.get("claimed_title") or CLAIMED_TITLE), name=BOARD.places[i]["name"],
                               place=PLACES[i])
    return _claim_title(settings, i)


def _claim_title(settings: dict[str, Any], i: int) -> str:
    return community.words(str(settings.get("claim_title") or CLAIM_TITLE), place=PLACES[i])


def set_rewards(settings: dict[str, Any], live: bool) -> None:
    """Titles and what viewers see (user 2026-12-06: one place shows at a time, the next appears once it's claimed;
    "at the end of the stream it resets back and disables the ones that were enabled"). Live: places taken show with
    their Keeper's name, closed; the next place shows, open; places after it stay hidden until their turn. Offline:
    every place has its claim name back and is hidden. Places not used are always hidden."""
    count = count_of(settings)
    taken = len(BOARD.places) if live else 0
    open_at = taken if live and taken < count else -1
    for i, reward in (*enumerate(REWARDS), *enumerate(KICK_REWARDS)):  # one set of places, the same on both
        if i >= count:
            reward.change(paused=True, enabled=False)
        elif not live:
            reward.change(_claim_title(settings, i), paused=True, enabled=False)
        else:
            reward.change(_title(settings, i), paused=i != open_at, enabled=i < taken or i == open_at)
    _LIVE[0] = live


def _winner(winner: dict | None, settings: dict[str, Any]) -> None:
    if winner and settings.get("say_winner", True):
        text = community.words(str(settings.get("winner_words") or WINNER), name=winner["name"], points=winner["points"],
                               firsts=f"{winner['firsts']} first place{'' if winner['firsts'] == 1 else 's'}",
                               month=community.month_name(winner["month"]))
        community.say(text)
        if any(r.id for r in KICK_REWARDS):
            community.say_on("kick", text)


def _new_stream(settings: dict[str, Any], now: float) -> None:
    _winner(BOARD.turn_month(now, bool(settings.get("monthly_reset", True))), settings)
    BOARD.places = []
    BOARD.save()
    set_rewards(settings, True)


def heard(event: StreamEvent, now: float | None = None) -> str | None:
    """"taken", a refund reason, or None (not ours)."""
    settings = dict(_SETTINGS)
    if not settings or event.platform not in ("twitch", "kick"):
        return None
    now = time.time() if now is None else now
    monthly = bool(settings.get("monthly_reset", True))
    if event.kind == "online":
        if STREAM.twitch():
            _new_stream(settings, now)
        return None
    if event.kind == "offline":
        set_rewards(settings, False)
        return None
    rewards = KICK_REWARDS if event.platform == "kick" else REWARDS
    reward = community.redeemed(event, *rewards)
    if reward is None:
        return None
    place = rewards.index(reward)
    if why := community.gated(event, KIND, reward):
        return why
    _winner(BOARD.turn_month(now, monthly), settings)
    count = count_of(settings)
    who = community.viewer_key(event)
    reason = BOARD.why_not(who, place, count)
    if reason:
        reward.settle(event.ref, False)
        if settings.get("say_refunds", True):
            community.say_on(event.platform, community.words(str(settings.get("refund_words") or REFUND),
                                                             name=event.user, reason=reason))
        return reason
    points = BOARD.claim(who, event.user, now)
    _chat_points(event, settings)
    avatars.want(event)  # their picture on the card (user 2026-12-09)
    reward.settle(event.ref, True)
    for both in (REWARDS, KICK_REWARDS):  # taken on one platform is taken on both
        both[place].change(_title(settings, place), paused=True)
        if place + 1 < count:
            both[place + 1].change(_title(settings, place + 1), paused=False, enabled=True)  # the next place appears
    community.say_on(event.platform, community.words(str(settings.get("claimed_words") or CLAIMED), name=event.user,
                                                     place=PLACES[place], points=points))
    TURNS.add(community.take_turn(KIND, number(settings, "card_seconds", 15, 0, 300), settings))  # waits its turn in its queue (Queue)
    return "taken"


def _chat_points(event: StreamEvent, settings: dict) -> None:
    """(user 2026-12-17) a claim also earns Chat Bot points, when Points are on."""
    from sprigcast import chat_bot

    chat_bot.reward(f"{event.platform}:{event.user_id or event.user.lower()}", settings.get("chat_points", 50),
                    event.user, "First Five")


def _heard(event: StreamEvent) -> None:
    heard(event)


EVENTS.listen(_heard)


def look_now(api) -> None:
    settings = community.settings_of(api, KIND, FirstFiveSource.defaults)
    _SETTINGS.clear()
    if settings is None:
        return
    _SETTINGS.update(settings)
    _winner(BOARD.turn_month(time.time(), bool(settings.get("monthly_reset", True))), settings)
    for place in BOARD.places:  # pictures of places taken in an earlier run (user 2026-12-11)
        avatars.want_known(*community.viewer_of(place.get("id", "")), place.get("name", ""))
    cost = int(number(settings, "cost", 100, 1, 1_000_000))
    count = count_of(settings)
    for i, reward in enumerate(REWARDS[:count]):  # only the places used are made (1 place: 1 reward)
        reward.ensure(community.words(str(settings.get("claim_title") or CLAIM_TITLE), place=PLACES[i]), cost,
                      also=(_title(settings, i),), picked=settings.get(f"reward_id_{i + 1}"))
    for i, reward in enumerate(KICK_REWARDS[:count]):
        reward.ensure(_claim_title(settings, i), picked=settings.get(f"kick_reward_id_{i + 1}"))
    if _ready(count):
        live = live_for_viewers() is not None
        if any(r.id for r in KICK_REWARDS[:count]) and STREAM.look() and _LIVE[0] is False:
            _new_stream(settings, time.time())  # Kick doesn't say when a stream starts
        picked = (count, *(r.id for r in REWARDS[:count] + KICK_REWARDS[:count]))
        # first look, the stream ended without word from Twitch, or Places changed: titles and what's open again
        if _LIVE[0] is None or (_LIVE[0] and not live) or _COUNT[0] != picked:
            _COUNT[0] = picked
            set_rewards(settings, live)


_TIMER = community.every(5000, look_now)


def card_words() -> tuple[str, str]:
    if not BOARD.places:
        return "", ""
    last = BOARD.places[-1]
    rest = " · ".join(f"{PLACES[i]} {p['name']}" for i, p in enumerate(BOARD.places))
    return f"{cards.marked(last['name'])} is {PLACES[len(BOARD.places) - 1]}!", rest


EYEBROW = "First Five"  # (user 2026-12-06, plugin looks redesign) the card's top line


def paint_fitted(big: str, small: str, settings: dict[str, Any], detail: float = 1.0):
    """(user 2026-12-09) the glass card: who just got a place, then the places as a row of viewers' pictures,
    1st in the middle with a crown, 2nd and 3rd beside it, 4th and 5th beside those; open places show "?"."""
    look = cards.look_of(settings)
    count = count_of(settings)
    names = [part.partition(" ")[2] for part in small.split(" · ")] if small else []
    taken = len(names)
    people = [people_card.Person(names[i], people_card.face(names[i]), PLACES[i], crown=i == 0) if i < taken
              else people_card.Person("", None, PLACES[i], open=True) for i in range(count)]
    shown = cards.Words(big, eyebrow=EYEBROW, chip=f"{taken} of {count}" if taken else "")
    return people_card.paint_podium(BOX[0], shown, people, look, detail, height=BOX[1])


PICKS = tuple(f"{kick}reward_id_{n}" for kick in ("", "kick_") for n in range(1, len(PLACES) + 1))


@register(KIND)
class FirstFiveSource(Source):
    label = "First Five"
    defaults = {**community.WAIT_DEFAULTS, "places": 5, "monthly_reset": True, "cost": 100, "chat_points": 50, "claim_title": CLAIM_TITLE, "claimed_title": CLAIMED_TITLE, "claimed_words": CLAIMED,
                "say_refunds": True, "refund_words": REFUND, "say_winner": True, "winner_words": WINNER,
                "on_screen": showing.HIDE, "card_seconds": 15, "text_color": "#f2f7f3", "card_color": "#151c19e0", "accent_color": "#f2b84b",
                "font": "", "text_scale": 100, "corners": "leaf", "show_badge": False, "custom_look": ""}
    ranges = {**community.WAIT_RANGES, "cost": (1, 1_000_000, 25, ""), "card_seconds": (0, 300, 1, "s"),
              "chat_points": (0, 100_000, 10, "")}
    choices = {community.QUEUE_KEY: community.queue_choices, "on_screen": showing.CHAT_CHOICES, "places": tuple((n, str(n)) for n in range(1, len(PLACES) + 1))}
    # (user 2026-12-05 "all plugins need a v1 makeover") titled cards on Settings, units beside the boxes
    # (user 2026-12-27 "only allow it to select the correct reward") the cost is set where the reward is made:
    # Tools > Rewards. The old setting stays saved, unused
    form_hides = ("cost",)
    cards = (
        ("Claims", ("places", *PICKS, "chat_points", "monthly_reset")),
        ("Card", ("claim_title", "claimed_title", "on_screen", "card_seconds")),
        ("Chat", ("claimed_words", "say_refunds", "refund_words", "say_winner", "winner_words")),
        ("Queue", community.WAIT_KEYS),
    )
    # (Petal's plugins12, user "Looks good" 2026-12-27) as many reward picks as Places; what else chat says and the
    # queue are under More
    steps = (("Quick Start", ("places", *PICKS)),
             ("The Card", ("claim_title", "claimed_title", "claimed_words", "on_screen", "card_seconds")),
             ("Leaderboard", ("monthly_reset",)))  # (user 2026-12-27) its table, Reset, Past Winners
    step_bars = {"reward_id_1": "Rewards"}
    pair_rows = {f"reward_id_{n}": f"kick_reward_id_{n}" for n in range(1, len(PLACES) + 1)}  # one line a place
    pair_heads = ("Twitch", "Kick")  # as many picks as Places
    step_platforms = {"Quick Start": ("twitch", "kick")}  # Twitch rewards: greyed with Sign In until Twitch is signed in
    long_text = ("claimed_words", "refund_words", "winner_words")
    # (user 2026-12-08) each place's reward picked from Tools > Rewards; only the places used show
    reward_picks = {f"reward_id_{n}": ("twitch", lambda n=n: REWARDS[n - 1]) for n in range(1, len(PLACES) + 1)} | {
        f"kick_reward_id_{n}": ("kick", lambda n=n: KICK_REWARDS[n - 1]) for n in range(1, len(PLACES) + 1)}
    labels = {**community.WAIT_LABELS, "on_screen": showing.LABEL, "places": "How Many Places", "chat_points": "Chat Bot Points", **{f"{kick}reward_id_{n}": f"{place} Place" for kick in ("", "kick_") for n, place in enumerate(PLACES, 1)}}
    shows_when = {**{f"{kick}reward_id_{n}": ("places", tuple(range(n, len(PLACES) + 1)))
                     for kick in ("", "kick_") for n in range(2, len(PLACES) + 1)},
                  "card_seconds": (showing.KEY, (showing.HIDE,)), "refund_words": ("say_refunds", (True,)), "winner_words": ("say_winner", (True,))}
    sleeps = True
    keeps_picture = True
    sharp = True
    own_sprig = BOX  # the glass card with its row of pictures
    own_sprig_corner = "top_left"
    own_sprig_height = CARD_START  # (user 2026-12-08) starts 480 wide on 1080p, height by its shape
    channel_order = painted.Frame.channel_order

    @classmethod
    def sample(cls, settings: dict[str, Any], detail: float = 1.0, simulation: str | None = None):
        """The card as the third place is taken, with stand-in names (the pop-up's Preview, and its Simulate pick): nothing changes."""
        s = {**cls.defaults, **settings}
        big, small = cls._sample_words(s)
        return paint_fitted(big, small, s, detail)

    @classmethod
    def simulations(cls, settings: dict[str, Any]) -> list[tuple[str, str, str]]:
        return [("twitch:redeem", "Place Claimed", "twitch")]  # a channel point reward: Twitch's own

    def simulate(self, simulation: str) -> bool:
        """The card with made-up words on this leaf for its usual time: no reward, board or chat touched."""
        if simulation not in {sid for sid, _, _ in self.simulations(self.settings)}:
            return False
        s = {**self.defaults, **self.settings}
        self._trial.show(self._sample_words(s), number(s, "card_seconds", 15, 1, 300), KIND, s)  # waits its turn like a real one
        self._hidden_key = None
        return True

    @classmethod
    def _sample_words(cls, s: dict[str, Any]) -> tuple[str, str]:
        from sprigcast.community import SAMPLE_NAMES

        names = SAMPLE_NAMES[:min(3, count_of(s))] or SAMPLE_NAMES[:1]
        return f"{cards.marked(names[-1])} is {PLACES[len(names) - 1]}!", " · ".join(f"{PLACES[i]} {n}" for i, n in enumerate(names))

    def __init__(self, source_id: str, settings: dict[str, Any]):
        super().__init__(source_id, settings)
        self._trial = community.Trial()  # a Simulate moment (simulate)
        self._frame = painted.Frame()
        self._card = painted.Aside(self._frame)
        self._hidden_key: tuple | None = None
        s = {**self.defaults, **settings}
        self._show = showing.Showing(placed_for=number(s, "card_seconds", 15, 0, 300), owner=self.id)
        self._w = W
        self.status = "waiting for claims"

    @property
    def size(self) -> tuple[int, int]:
        return self._w, H

    def update(self, settings: dict[str, Any]) -> None:
        super().update(settings)
        self._hidden_key = None
        self._card.forget()
        s = {**self.defaults, **settings}
        self._show.placed(number(s, "card_seconds", 15, 0, 300))  # settings changed: shown so you see it

    def sleep(self) -> None:
        self._frame.release()

    def video_frame(self) -> np.ndarray | None:
        settings = self.settings
        count = count_of(settings)
        self.status = (f"{min(len(BOARD.places), count)} of {count} place{'s' if count > 1 else ''} taken"
                       if _ready(count) else "pick its rewards in Settings")
        trial = self._trial.now()
        has = bool(BOARD.places)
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
        big, small = trial or (card_words() if has else ("First Five is open", "Claim a place with channel points"))
        key = (big, small, cards.look_of(settings).key, self.detail, avatars.LANDED[0])  # (drawn again as pictures arrive)
        frame = self._card.picture(key, paint_fitted, big, small, dict(settings), self.detail)
        if frame is not None:
            self._w = self._card.width(frame)
        return self._show.out(frame)


def _settings(api) -> dict[str, Any]:
    settings = community.settings_of(api, KIND, FirstFiveSource.defaults)
    if settings is None:
        raise ApiError("not_found", "Add First Five first (+ → Plugins → First Five).")
    return settings


def _get(api, data):
    settings = _settings(api)
    count = count_of(settings)
    return {"places": [{"place": PLACES[i], "name": p["name"]} for i, p in enumerate(BOARD.places)],
            "count": count, "month": BOARD.month, "monthly": bool(settings.get("monthly_reset", True)),
            "leaders": BOARD.leaders(), "winners": BOARD.winners[-12:],
            "rewards": _ready(count)}


def _reset(api, data):
    settings = _settings(api)
    BOARD.places = []
    BOARD.save()
    set_rewards(settings, live_for_viewers() is not None)
    return _get(api, data)


def _reset_month(api, data):
    _settings(api)
    BOARD.reset_month(time.time())
    return _get(api, data)


def _menu(api, source, add):
    if source is None or source.kind != KIND:
        return
    add("Reset This Month", lambda: BOARD.reset_month(time.time()))


def _hotkeys(collection):
    if not any(s.kind == KIND for s in collection.sources):
        return []
    return [("first_five:reset_month", "First Five: Reset This Month")]


def _run_hotkey(api, hid):
    if hid == "first_five:reset_month":
        BOARD.reset_month(time.time())
    return None


register_item_menu(_menu)
register_hotkeys(_hotkeys, _run_hotkey)
register_action("firstfive.get", "This stream's First Five places, the month's leaderboard and past winners.", {},
                _get)
register_action("firstfive.resetMonth", "Start this month's First Five scores again (no winner is said).", {},
                _reset_month)
register_action("firstfive.reset", "Clear this stream's First Five places (1st opens again while live).", {}, _reset)


def board_rows() -> list[tuple]:
    """(user 2026-12-27) First Five's leaderboard: points (5 for 1st ... 1 for 5th), how often 1st, all claims."""
    return [(r["name"], f"{int(r['points']):,}", str(r["firsts"]), str(r["claims"])) for r in BOARD.leaders()]


def past_winners() -> list[tuple]:
    from sprigcast.core.lang import tt

    return [(community.month_name(w.get("month", "")), w.get("name", ""),
             tt("{points} points", points=f"{int(w.get('points', 0)):,}")) for w in reversed(BOARD.winners)]


FirstFiveSource.leaderboard = community.Leaderboard("Leaderboard", ("Points", "Firsts", "Claims"), board_rows,
                                                    past_winners, lambda: BOARD.reset_month(time.time()),
                                                    files=("first_five.json",))
