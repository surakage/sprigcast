"""Streamer Punishments: viewers spend channel points on short screen effects or on-camera exercises.

Add Streamer Punishments (+ → Plugins → Streamer Punishments) and connect Twitch (Settings › Going Live › Destinations). Make a channel
point reward for each line of Screen effects and Exercises in Tools → Rewards (SprigCast's own, so it may refund them)
and pick it in that line's Reward column. A redeem of a reward no line has picked is left alone (said once in the log).

    Screen effects, one a line:   Name | effect | leaf or sprig | seconds | cost | reward | extension | chat | filter | kind
                                  | gift | kick reward | also on
        effect "filter" (user 2026-12-27): a filter already on that leaf (its id, and its kind) is switched on for the
        seconds, then off again; its own settings are never touched. Any other effect is
        a ready-made filter, which SprigCast adds to that sprig itself, off, the first time it plays: blackout
        (Curtain), pixelate (Mosaic), roll (Spin), freeze (Freeze), flip (Flip).
        e.g.  Curtain | blackout | Game | 10 | 500 | <reward id>
        also on (user 2026-12-30 "Punishments should affect both canvases"): a second sprig, the vertical canvas's own
        camera say, that gets the same filter at the same moment for the same seconds.
    Exercises, one a line:        Name | reps | cost | reward | extension | chat | gift
                                  e.g.  Pushups | 10 | 1000 | <reward id>
    reward: the picked reward's id, "none" for none. Left out (lines from before the column): the reward SprigCast
    made for that line before rewards were picked, written in once it's found.

A screen effect runs at once on that leaf or sprig for its seconds, one at a time (Gap between effects, 1 s); more
than Effects that can wait (5) are refunded, and so is one that can't run (its plugin isn't added, no such leaf).

The cost is in the Chat Bot's points, for the extension and, on a line with "chat", for a viewer's !punish <name>.
A reward's own price is set where the reward is made and never touched here.

An exercise joins the owed list. When none is in progress the first one starts: a card counts down Grace (30 s) so
you can get somewhere safe in your game, then SprigCast switches to your Bloom for exercises (empty: stay put) and
the card says what to do. You or a moderator types !done in Twitch chat (or a Stream Deck key runs punish.done) and
it switches back (Switch back when done, unless you've moved on), and the next owed one starts with its own
grace. !punish next starts the next owed one, !punish off
puts the one in progress back on the list, !punish clear clears the list, and anyone may type !punishments for this
month's totals and what's owed. Most exercises per stream (5, all exercises together; 0 for no limit): more are
refunded. Ending the stream puts an exercise in progress back on the list; the list and the month's totals are kept.
The totals start again each month (Reset Totals Each Month, on; off, they keep adding up); right-click the leaf →
Reset This Month (or its hotkey) starts them again by hand. Its rewards show on Twitch only while the bloom on air
holds a Punishments leaf (inside a sprig too, eye on); switch to a bloom without it and they hide. A reward with its
own blooms picked in Tools → Rewards → Show In follows those instead.

Light: a one-second look on the UI thread only while it's added, the card painted only when its words change, chat
read from the Chat panel's own reader, Twitch calls on a helper thread.

From the Twitch extension (Punish page): each line's Extension column says how viewers trigger it there
(user 2026-12-24 "some as points and others for bits"): Off, Points, Bits, or Points or Bits.
    Points   the line's Cost in the Chat Bot's points, taken at once and given back when it can't run.
    Bits     only SprigCast's own punishments, under SprigCast's own names (Twitch doesn't let Bits go to things
             a streamer names): the five screen effects, and exercises whose name is on the built-in list
             (BUILT_IN: Pushups, Squats, Sit-Ups...). Another exercise set to Bits isn't offered for Bits. Bits
             for an Effect / Bits for an Exercise pick the price (0 off; the nearest of 25, 50, 100, 250, 500).
             Bits are never lost: one that can't run waits in the viewer's Pouch.

From TikTok gifts (user 2026-12-30 "start using gifts and integrating it", optional), through the TikFinity app on
Windows: each card's TikTok Gift (its line's last part, e.g. Rose on a Mosaic card) plays that punishment when a
viewer sends that gift (a streak counts once, at its end): an effect waits its turn like any other, an exercise
joins the owed list. No gift picked: gifts trigger nothing. A gift can't be given back, so one that can't run is
said in TikTok chat and dropped. If TikFinity also runs its own action for that gift (a keystroke, say), turn
that one off, or it plays twice.

Apps: punish.get, punish.add, punish.done, punish.next, punish.off, punish.clear, punish.resetMonth.

A SprigCast store plugin: add it from Tools → Plugin store.
"""

from __future__ import annotations

import logging
import sys
import time
from collections import deque
from dataclasses import dataclass, replace
from typing import Any

import numpy as np

from sprigcast import community
from sprigcast.chat.feed import CHAT_READERS, FEED
from sprigcast.community import number
from sprigcast.control.native import ApiError, register_action
from sprigcast.core import cards, family, painted
from sprigcast.core.scene import CARD_START
from sprigcast.core import showing as on_screen
from sprigcast.core.filter_list import PLAYED_ONLY as MOVES
from sprigcast.core.filter_list import READY_OF
from sprigcast.core.source import Source, register
from sprigcast.events import EVENT_READERS, EVENTS, StreamEvent
from sprigcast.plugin_hooks import live_for_viewers, register_hotkeys, register_item_menu

log = logging.getLogger(__name__)

PLUGIN = {"id": "punishments", "name": "Streamer Punishments", "version": 84, "adds": "Source",
          "platforms": ("twitch", "kick", "tiktok"),
          "works_with": "Twitch channel points, Kick rewards, chat commands and the Twitch extension; TikTok gifts through TikFinity",
          "about": "Viewers spend channel points on screen effects or exercises you do on camera.",
          "new": "A punishment can play on both canvases at once: pick a second sprig in Also On. Before: A Kick reward can play a punishment too: pick it on each card. Before: The choice to play in chat only is now called Hide, Chat Only, as in the games. Before: TikTok gifts can play a punishment, through the TikFinity app on Windows (pick it on each card). Before: One list of filters: the sprig's own, then ready-made ones SprigCast adds for you, with the names the Filters window uses. Before: Every effect plays on a whole sprig too. A Freeze, Spin or Flip filter lasts the punishment's seconds. An effect ends even if SprigCast closes in the middle of it, and one still waiting gives the points back. Before: On Build its card shows only while you right-click it and pick Show Sample, so it never covers the canvas. Before: Each punishment is a card. Turn on any filter a sprig has, for a while, and let viewers type !punish."}

KIND = "punishments"
EVENT_READERS.add(KIND)
CHAT_READERS.add(KIND)  # the moderators' !done comes from chat
H = cards.H
W = 900
EFFECTS = {"blackout": "hide.blackout", "pixelate": "hide.pixelate", "roll": "roll.spin", "freeze": "freeze.start",
           "flip": "hang.start", "filter": ""}
SAMPLE_EFFECTS = "Curtain | blackout | Game | 10 | 500 |  | points\nFreeze | freeze | Game | 10 | 500 |  | bits"
SAMPLE_EXERCISES = ("Pushups | 10 | 1000 |  | points\nSquats | 20 | 1000 |  | points\n"
                    "Jumping Jacks | 20 | 800 |  | both\nBurpees | 5 | 1500 |  | bits")
EFFECT_SAID = "{viewer} hit the stream with {name} for {seconds}s!"
BOUGHT = "{viewer} bought {reps} {name}! Starting in {seconds}s."
STARTS = "Time for {reps} {name} from {viewer}! A mod types !done when they're done."
DONE = "{reps} {name} done! {name} this month: {month}."
CLOSED = "SprigCast closed before its turn"
LEFT = "{remaining} of {limit} exercises left this stream."
NONE_LEFT = "No exercises left this stream ({used} of {limit} used). Your points are back."
REFUNDED = "{viewer}, {name} couldn't run: {reason}. Your points are back."
# What the Twitch extension may offer for Bits: SprigCast's own names only (Twitch's extension rule 6.2.8: Bits
# can't go to things a broadcaster or viewer specifies). A streamer's line counts when its name is one of these.
# An effect goes by its filter's name (user 2026-12-29 "Use these everywhere"); viewers may still type the old one
OLD_NAMES = {"blackout": ("blackout",), "pixelate": ("hide it", "pixelate"), "roll": ("barrel roll",),
             "freeze": ("freeze frame",), "flip": ("hang",)}
WAS = {"Curtain": "Blackout", "Freeze": "Freeze Frame"}  # the sample lines, whose rewards were made under these
BUILT_IN = {"pushups": "Pushups", "squats": "Squats", "situps": "Sit-Ups", "jumpingjacks": "Jumping Jacks",
            "lunges": "Lunges", "burpees": "Burpees", "crunches": "Crunches", "plank": "Plank", "wallsit": "Wall Sit",
            "highknees": "High Knees", "calfraises": "Calf Raises", "mountainclimbers": "Mountain Climbers",
            "jumpsquats": "Jump Squats", "starjumps": "Star Jumps", "sidelunges": "Side Lunges",
            "buttkicks": "Butt Kicks", "legraises": "Leg Raises", "flutterkicks": "Flutter Kicks",
            "bicyclecrunches": "Bicycle Crunches", "russiantwists": "Russian Twists", "glutebridges": "Glute Bridges",
            "tricepdips": "Tricep Dips", "armcircles": "Arm Circles", "toetouches": "Toe Touches",
            "shadowboxing": "Shadow Boxing", "jumprope": "Jump Rope", "bearcrawl": "Bear Crawl",
            "supermans": "Supermans", "skaterhops": "Skater Hops", "kneepushups": "Knee Pushups",
            "widepushups": "Wide Pushups", "sumosquats": "Sumo Squats", "sideplank": "Side Plank",
            "stepups": "Step-Ups", "runninginplace": "Running in Place", "stretches": "Stretches"}
EXT = ("off", "points", "bits", "both")  # a line's Extension column
GIFTS_ON = sys.platform == "win32"  # TikFinity (TikTok gifts) is a Windows app: a card's TikTok Gift shows there
GIFT_SAID = "{viewer} sent {gift}: {name}!"
GIFT_LOST = "{viewer}, thanks for the {gift}! {name} couldn't run: {reason}."
BOOST_BITS = (25, 50, 100, 250, 500)  # the Bits products the extension has
GIVEN_BACK = "{viewer}, {name} couldn't run: {reason}. Your {unit} are back."
NONE = "none"  # a line's Reward column set to None: no reward (kept apart from "", a line from before the column)


@dataclass(frozen=True)
class Effect:
    name: str
    effect: str
    target: str
    seconds: float
    cost: int
    reward: str = ""  # the Twitch reward picked for this line (its id), NONE for none, "" never picked (older lines)
    ext: str = "off"  # how the Twitch extension's viewers trigger it: one of EXT
    chat: bool = False  # viewers may type !punish <name> for its cost in points
    filter: str = ""  # effect "filter": the filter on the target it switches on, then off (its id)
    kind: str = ""  # and that filter's kind, for SprigCast's own name for it
    gift: str = ""  # (user 2026-12-30) the TikTok gift that plays it, through TikFinity ("" none)
    kick: str = ""  # (user 2026-12-30) the Kick reward that plays it (its id), NONE or "" for none
    also: str = ""  # (user 2026-12-30) a second sprig it plays on too, on the other canvas say ("" none)


@dataclass(frozen=True)
class Exercise:
    name: str
    reps: int
    cost: int
    reward: str = ""  # as Effect.reward
    ext: str = "off"  # as Effect.ext
    chat: bool = False  # as Effect.chat
    gift: str = ""  # as Effect.gift
    kick: str = ""  # as Effect.kick

    @property
    def title(self) -> str:
        return f"{self.reps} {self.name}"


def _int(text: str, default: int, low: int, high: int) -> int:
    try:
        return max(low, min(high, int(float(text))))
    except (TypeError, ValueError):
        return default


def _ext(parts: list[str], at: int) -> str:
    return parts[at].lower() if len(parts) > at and parts[at].lower() in EXT else "off"


def _chat(parts: list[str], at: int) -> bool:
    return len(parts) > at and parts[at].lower() == "chat"


def parse_effects(text: str) -> list[Effect]:
    out = []
    for line in str(text or "").splitlines():
        parts = [p.strip() for p in line.split("|")]
        if len(parts) < 3 or not parts[0] or parts[1].lower() not in EFFECTS or not parts[2]:
            continue
        picked = parts[8] if len(parts) > 8 else ""
        if parts[1].lower() == "filter" and not picked:
            continue  # no filter picked yet
        seconds = _int(parts[3] if len(parts) > 3 else "", 10, 1, 600)
        out.append(Effect(parts[0][:45], parts[1].lower(), parts[2], seconds,
                          _int(parts[4] if len(parts) > 4 else "", 500, 1, 1_000_000),
                          parts[5] if len(parts) > 5 else "", _ext(parts, 6), _chat(parts, 7), picked,
                          parts[9] if len(parts) > 9 else "", parts[10] if len(parts) > 10 else "",
                          parts[11] if len(parts) > 11 else "", parts[12] if len(parts) > 12 else ""))
    return out


def parse_exercises(text: str) -> list[Exercise]:
    out = []
    for line in str(text or "").splitlines():
        parts = [p.strip() for p in line.split("|")]
        if not parts[0]:
            continue
        out.append(Exercise(parts[0][:38], _int(parts[1] if len(parts) > 1 else "", 10, 1, 10_000),
                            _int(parts[2] if len(parts) > 2 else "", 1000, 1, 1_000_000),
                            parts[3] if len(parts) > 3 else "", _ext(parts, 4), _chat(parts, 5),
                            parts[6] if len(parts) > 6 else "", parts[7] if len(parts) > 7 else ""))
    return out


class Tracker:
    """Effects waiting, exercises owed and in progress, and the month's totals. Changed on the UI thread only."""

    def __init__(self, path=None):
        self.path = path
        data = community.load_json(path)
        self.owed: list[dict] = list(data.get("owed") or [])  # {"name", "reps", "viewer"}
        self.month = str(data.get("month") or "")
        self.totals: dict[str, int] = dict(data.get("totals") or {})  # exercise name -> reps this month
        self.effects: deque[tuple[Effect, str, str]] = deque()  # (effect, viewer, redemption id)
        self.effect_until = 0.0  # time.monotonic(): the next effect may start then
        self.now: dict | None = None  # the exercise in progress: {..., "phase": "grace" | "doing", "at", "back"}
        # the filter a punishment switched on, still to switch off: {"key", "target", "filter", "until"}, and under
        # "also" the one on its second sprig. Saved, so one left on by a closed app goes off again at the next start
        # (until 0: at once)
        lit = data.get("lit")
        self.lit: dict | None = {**lit, "until": 0.0} if isinstance(lit, dict) else None
        # effects still waiting when SprigCast closed, to give back: [name, viewer, reward id, redemption id or ref]
        self.back: list[list] = [w for w in data.get("waiting") or [] if isinstance(w, list) and len(w) == 4]
        self.used = 0  # exercises bought this stream
        self.live = False
        self.card: tuple[str, str] = ("", "")  # what the leaf shows, read by the render thread

    def save(self) -> None:
        community.save_json(self.path, {"owed": self.owed, "month": self.month, "totals": self.totals,
                                        "lit": self.lit, "waiting": self.back + [
                                            [e.name, who, "" if isinstance(ref, tuple) or e.name not in REWARDS
                                             else REWARDS[e.name].id, ref] for e, who, ref in self.effects]})

    def turn_month(self, now: float) -> None:
        month = community.month_of(now)
        if month != self.month and (not self.month or _SETTINGS.get("monthly_reset", True)):
            self.month, self.totals = month, {} if self.month else self.totals
            self.save()

    def reset_month(self, now: float) -> None:
        """This month's totals start again now (by hand); what's owed stays."""
        self.month, self.totals = community.month_of(now), {}
        self.save()


TRACK = community.board("punishments.json",
                        Tracker(community.account_file("punishments.json")), Tracker.__init__)
REWARDS: dict[str, community.OwnReward] = {}  # reward title -> its reward
KICK_REWARDS: dict[str, community.KickReward] = {}  # and the one picked for it on Kick
_SETTINGS: dict[str, Any] = {}
_OPEN: dict[tuple[str, str], bool] = {}  # (platform, reward title) -> shown to viewers, as last told to Twitch


def shows_on_air(col) -> bool:
    """A Punishments leaf shows in a bloom on air on any canvas, inside sprigs too (its eye on all the way down)."""
    from sprigcast.plugin_hooks import on_air_sources

    ids = {s.id for s in col.sources if s.kind == KIND}
    return bool(ids & on_air_sources(col))


def open_rewards(api) -> None:
    """(user 2026-12-12 "rewards should only be visible in scenes its actively in") the picked rewards show on
    Twitch only while the bloom on air holds a Punishments leaf; any other bloom hides them (not just paused). Twitch
    is told only when that changes: a bloom switch, or the leaf's eye."""
    col = getattr(api, "col", None)
    if getattr(col, "canvases", None) is None:
        return  # no garden to look in: leave them as they are
    want = shows_on_air(col)
    from sprigcast import reward_blooms

    for (place, name), reward in ((k, r) for p, rs in (("twitch", REWARDS), ("kick", KICK_REWARDS))
                                  for k, r in (((p, n), r) for n, r in rs.items())):
        if reward_blooms.picked(place, reward.id):
            continue  # its own blooms picked in Tools → Rewards → Show In: those decide, not this leaf
        if reward.id and _OPEN.get((place, name)) != want:
            _OPEN[place, name] = want
            reward.change(paused=False, enabled=want)
_SEEN: list = [-1, None]  # chat FEED version and the time of the newest line read (None: not read yet)
_API = [None]


def _say(settings: dict[str, Any], text: str, place: str = "twitch") -> None:
    if settings.get("chat_replies", True):
        community.say_on(place, text)


def _bought(settings: dict[str, Any], reward_id: str, place: str = "twitch"):
    rewards = KICK_REWARDS if place == "kick" else REWARDS
    for effect in parse_effects(settings.get("effects", "")):
        reward = rewards.get(effect.name)
        if reward is not None and reward.id == reward_id:
            return effect, reward
    for exercise in parse_exercises(settings.get("exercises", "")):
        reward = rewards.get(exercise.title)
        if reward is not None and reward.id == reward_id:
            return exercise, reward
    return None, None


def _plain_gift(name: str) -> str:
    return " ".join(str(name or "").lower().split())


def _gift_name(event: StreamEvent) -> str:
    """The gift's own name: TikFinity's "Rose ×10" (a streak) is a Rose."""
    return str(event.reward or "").rsplit(" ×", 1)[0].strip()


def gift_line(settings: dict[str, Any], gift_name: str):
    """The first card whose TikTok Gift is this gift, or None."""
    wanted = _plain_gift(gift_name)
    lines = parse_effects(settings.get("effects", "")) + parse_exercises(settings.get("exercises", ""))
    found = [x for x in lines if wanted and _plain_gift(x.gift) == wanted]
    if len(found) > 1 and wanted not in _TWICE:
        _TWICE.add(wanted)
        log.info("punishments: %d cards pick the same TikTok gift; only the first plays", len(found))
    return found[0] if found else None


_TWICE: set[str] = set()  # gifts already said (once) to be on more than one card


def _tiktok_say(settings: dict[str, Any], text: str) -> None:
    if not settings.get("chat_replies", True):
        return
    try:
        from sprigcast import chat_bot

        chat_bot.say(text, ("tiktok",))
    except Exception:  # noqa: BLE001 - a reply that can't go is only a reply
        log.debug("punishments: a TikTok reply couldn't go", exc_info=True)


def gift(event: StreamEvent, settings: dict[str, Any]) -> str | None:
    """A TikTok gift (TikFinity's "cheer" from TikTok) picked on a card: "effect", "owed", or why it couldn't run.
    None: no card has that gift."""
    gift_name = _gift_name(event)
    line = gift_line(settings, gift_name)
    if line is None:
        return None
    viewer = event.user or "Someone"
    if isinstance(line, Effect):
        # a gift can't be given back, so it isn't held to one waiting effect each; only the line's length
        if len(TRACK.effects) >= int(number(settings, "waiting_effects", 5, 0, 50)):
            _tiktok_say(settings, community.words(GIFT_LOST, viewer=viewer, gift=gift_name, name=line.name,
                                                  reason="too many effects are waiting"))
            return "too many effects are waiting"
        TRACK.effects.append((replace(line, reward=NONE), viewer, ("gift", event.user_id, gift_name)))
        TRACK.save()
        _tiktok_say(settings, community.words(GIFT_SAID, viewer=viewer, gift=gift_name, name=line.name))
        return "effect"
    limit = int(number(settings, "most_exercises", 5, 0, 1000))
    if limit and TRACK.used >= limit:
        _tiktok_say(settings, community.words(GIFT_LOST, viewer=viewer, gift=gift_name, name=line.title,
                                              reason=f"no exercises left this stream ({TRACK.used} of {limit})"))
        return "none left"
    TRACK.used += 1
    TRACK.owed.append({"name": line.name, "reps": line.reps, "viewer": viewer})
    TRACK.save()
    _tiktok_say(settings, community.words(GIFT_SAID, viewer=viewer, gift=gift_name, name=line.title))
    if TRACK.now is None:
        start_next(settings, time.monotonic())
    return "owed"


def heard(event: StreamEvent, now: float | None = None) -> str | None:
    """A redemption of one of our rewards: "effect", "owed", or a refund reason. None: not ours."""
    settings = dict(_SETTINGS)
    if settings and event.platform == "tiktok" and event.kind == "cheer" and GIFTS_ON:
        return gift(event, settings)
    place = event.platform
    if not settings or place not in ("twitch", "kick"):
        return None
    if event.kind in ("online", "offline"):
        live(event.kind == "online", settings)
        return None
    if event.kind != "redeem" or not event.reward_id:
        return None
    bought, reward = _bought(settings, event.reward_id, place)
    if bought is None:
        _not_linked(settings, event)
        return None
    if why := community.gated(event, KIND, reward):
        return why
    viewer = event.user or "Someone"
    if isinstance(bought, Effect):
        if event.user and any(who == viewer for _effect, who, _ref in TRACK.effects):  # one waiting effect each
            return _refund(settings, reward, event, bought.name, "yours is still waiting")
        if len(TRACK.effects) >= int(number(settings, "waiting_effects", 5, 0, 50)):
            return _refund(settings, reward, event, bought.name, "too many effects are waiting")
        # (a Kick one carries its platform, so it's settled there, also after SprigCast closed with it waiting)
        TRACK.effects.append((bought, viewer, ("kick", event.ref, "") if place == "kick" else event.ref))
        TRACK.save()
        return "effect"
    limit = int(number(settings, "most_exercises", 5, 0, 1000))
    if limit and TRACK.used >= limit:
        reward.settle(event.ref, False)
        _say(settings, community.words(NONE_LEFT, used=TRACK.used, limit=limit), place)
        return "none left"
    reward.settle(event.ref, True)
    TRACK.used += 1
    TRACK.owed.append({"name": bought.name, "reps": bought.reps, "viewer": viewer,
                       **({"place": place} if place != "twitch" else {})})
    TRACK.save()
    grace = int(number(settings, "grace", 30, 0, 600))
    _say(settings, community.words(BOUGHT, viewer=viewer, reps=bought.reps, name=bought.name, seconds=grace), place)
    if limit:
        _say(settings, community.words(LEFT, remaining=limit - TRACK.used, used=TRACK.used, limit=limit), place)
    if TRACK.now is None:
        start_next(settings, time.monotonic() if now is None else now)
    return "owed"


_UNLINKED: set[str] = set()  # reward ids already said to be named like a line but not picked for it


def _not_linked(settings: dict[str, Any], event: StreamEvent) -> None:
    """(user 2026-12-19: a Situps redeem "was not registered") a redeem of a reward named like one of the lines, but
    not the reward picked for that line: said once in the log, so the cause is plain."""
    title = str(event.reward or "").strip().lower()
    names = [e.name for e in parse_effects(settings.get("effects", ""))]
    names += [n for x in parse_exercises(settings.get("exercises", "")) for n in (x.name, x.title)]
    if not title or event.reward_id in _UNLINKED or not any(title == n.lower() or n.lower() in title for n in names):
        return
    _UNLINKED.add(event.reward_id)
    log.info("punishments: a redeem of \"%s\" came in, but that reward isn't picked on any line, so it was left"
             " alone; pick it in that line's Reward column (Streamer Punishments' settings)", event.reward)


def _refund(settings, reward, event: StreamEvent, name: str, reason: str) -> str:
    reward.settle(event.ref, False)
    _say(settings, community.words(REFUNDED, viewer=event.user or "Someone", name=name, reason=reason),
         event.platform)
    return reason


def live(on: bool, settings: dict[str, Any]) -> None:
    if on == TRACK.live:
        return
    TRACK.live = on
    if on:
        TRACK.used = 0
        TRACK.turn_month(time.time())
    else:
        put_back()


def put_back() -> None:
    """The exercise in progress goes back to the front of the owed list."""
    if TRACK.now is not None:
        TRACK.owed.insert(0, {k: TRACK.now[k] for k in ("name", "reps", "viewer", "place") if k in TRACK.now})
        TRACK.now = None
        TRACK.save()


def start_next(settings: dict[str, Any], now: float) -> bool:
    if TRACK.now is not None or not TRACK.owed:
        return False
    TRACK.now = {**TRACK.owed.pop(0), "phase": "grace", "at": now + number(settings, "grace", 30, 0, 600), "back": ""}
    TRACK.save()
    return True


def done(settings: dict[str, Any], api=None) -> dict | None:
    """The exercise in progress is done: counted for the month, and back to the bloom you were on."""
    current = TRACK.now
    if current is None:
        return None
    TRACK.now = None
    TRACK.turn_month(time.time())
    TRACK.totals[current["name"]] = int(TRACK.totals.get(current["name"], 0)) + int(current["reps"])
    TRACK.save()
    _say(settings, community.words(DONE, reps=int(current["reps"]), name=current["name"],
                                   month=TRACK.totals[current["name"]]), current.get("place", "twitch"))
    back = current.get("back")
    if back and api is not None and settings.get("switch_back", True):
        try:
            on_air = api.run("bloom.current", {}).get("onAir", {})
            target = str(settings.get("exercise_bloom") or "")
            if any(b and target in (b.get("name"), b.get("id")) for b in on_air.values()):
                api.run("bloom.show", {"bloom": back})
        except ApiError as exc:
            log.info("punishments: couldn't switch back (%s)", exc.message)
    # The next owed one starts on its own, its grace countdown first (user 2026-12-19: "when multiple is redeemed
    # it only shows one and when i press done for that it does not trigger the next one").
    start_next(settings, time.monotonic())
    return current


HIDES = ("blackout", "pixelate")  # kept in TRACK.lit too: saved black when SprigCast closes, they'd stay black
PLAYED = {"freeze": "freeze.start", "barrel_roll": "roll.spin", "hang": "hang.start"}  # filters with a time of their own: played for the
# punishment's seconds instead (that time's setting stays as it is)


def _filter_on(row: dict) -> bool:
    """On and doing something: a Freeze or Flip whose time ran out counts as off, and so does a Spin (it spins once)."""
    if row.get("kind") == "barrel_roll":
        return False
    until = float((row.get("settings") or {}).get("until", 0) or 0) if row.get("kind") in ("freeze", "hang") else 0
    return bool(row.get("on")) and (not until or time.time() < until)


def _keep_lit(key: str, target: str, flt: str, until: float) -> None:
    """Remembered (and saved) as switched on, to switch off again: the first one, then the one on its second sprig."""
    row = {"key": key, "target": target, "filter": flt, "until": until}
    TRACK.lit = {**TRACK.lit, "also": row} if TRACK.lit is not None else row
    TRACK.save()


def _light(api, effect: Effect, target: str, now: float) -> str:
    """(user 2026-12-27) a filter already on the leaf is switched on for the punishment's seconds; its settings are
    never touched. "" when it's on, else why not."""
    for key in ("source", "sprig"):
        try:
            rows = (api.run("filters.list", {key: target}) or {}).get("filters") or []
            second = target != effect.target  # its second sprig has a filter of its own: the same kind
            row = next((f for f in rows if f.get("id") == effect.filter), None) or next(
                (f for f in rows if key == "sprig" and f.get("kind") == effect.filter  # (each place has its own)
                 or second and effect.kind and f.get("kind") == effect.kind), None)
            if row is None:
                if second and (ready := READY_OF.get(effect.kind)):  # not there yet: SprigCast adds it, as for any
                    return _run_on(api, replace(effect, effect=ready), target, now)
                return "its filter isn't on that sprig anymore"
            if row.get("kind") in MOVES:
                return "a filter that moves things can't be switched on for a while"
            if _filter_on(row):
                return "it's on already"
            if action := PLAYED.get(str(row.get("kind"))):
                api.run(action, {key: target, "seconds": effect.seconds})
                return ""
            flt = str(row.get("kind") if key == "sprig" else row.get("id")) if second else effect.filter
            was = TRACK.lit
            _keep_lit(key, target, flt, now + effect.seconds)
            try:
                api.run("filter.set", {key: target, "filter": flt, "on": True})
            except ApiError:
                TRACK.lit = was
                TRACK.save()
                raise
            return ""
        except ApiError as exc:
            if exc.code != "not_found":
                return exc.message
    return "its sprig is gone"


def _unlight(api) -> None:
    """The filter the last punishment switched on goes off again, on both sprigs (gone since: nothing to do)."""
    lit, TRACK.lit = TRACK.lit, None
    TRACK.save()
    for row in (lit, lit.get("also")):
        if not isinstance(row, dict):
            continue
        try:
            api.run("filter.set", {row["key"]: row["target"], "filter": row["filter"], "on": False})
        except (ApiError, KeyError) as exc:
            log.info("punishments: a filter couldn't be switched off (%s)", exc)


def _run_effect(api, effect: Effect, now: float = 0.0) -> str:
    """"" when it runs, else why not. With a second sprig it plays on both at once; one of them is enough for it to
    count, so a sprig that's gone or hidden by hand never stops it on the other canvas."""
    why = _run_on(api, effect, effect.target, now)
    if effect.also and effect.also != effect.target:
        also = _run_on(api, effect, effect.also, now)
        if also and not why:
            log.info("punishments: an effect played on its first sprig only (%s)", also)
        why = why and also and why
    return why


def _run_on(api, effect: Effect, target: str, now: float) -> str:
    if effect.effect == "filter":
        return _light(api, effect, target, now)
    action = EFFECTS[effect.effect]
    data = {"seconds": effect.seconds}
    for key in ("source", "sprig"):
        try:
            if effect.effect in HIDES:
                rows = (api.run("filters.list", {key: target}) or {}).get("filters") or []
                if any(f.get("kind") in HIDES and f.get("on") for f in rows):
                    return "it's hidden already"  # (hidden by the streamer: it never comes back into view by this)
            api.run(action, {**data, key: target})
            if effect.effect in HIDES:
                _keep_lit(key, target, effect.effect, now + effect.seconds)
            return ""
        except ApiError as exc:
            if exc.code != "not_found":
                return exc.message
    return f"there's no {target}"


def _give_back(settings: dict[str, Any]) -> None:
    """Effects that were waiting when SprigCast closed: their points go back (a Bits one waits in the Pouch)."""
    back, TRACK.back = TRACK.back, []
    TRACK.save()
    for name, viewer, reward_id, ref in back:
        if isinstance(ref, list):
            if len(ref) == 3:
                _undo(settings, tuple(ref), str(viewer), str(name), CLOSED)
        elif reward_id and ref:
            from sprigcast.output import twitch_auth

            community.twitch_call(twitch_auth.settle, reward_id, ref, False)
            _say(settings, community.words(REFUNDED, viewer=viewer, name=name, reason=CLOSED))


def tick(api, settings: dict[str, Any], now: float) -> None:
    """Once a second on the UI thread: effects, the exercise's grace countdown, chat commands, the card."""
    live(live_for_viewers() is not None, settings)
    if TRACK.back:
        _give_back(settings)
    open_rewards(api)
    if TRACK.lit is not None and api is not None and now >= TRACK.lit["until"]:
        _unlight(api)
    if TRACK.effects and now >= TRACK.effect_until and api is not None \
            and not community.stage_busy(KIND, settings, now):  # one redemption on screen at a time
        effect, viewer, ref = TRACK.effects.popleft()
        TRACK.save()
        ours = isinstance(ref, tuple)  # from the Twitch extension: ("points", key, cost) or ("bits", key, item)
        reward = None if ours else REWARDS.get(effect.name)
        why = _run_effect(api, effect, now)
        if why:
            if ours:
                _undo(settings, ref, viewer, effect.name, why)
            elif reward is not None:
                reward.settle(ref, False)
            if not ours:
                _say(settings, community.words(REFUNDED, viewer=viewer, name=effect.name, reason=why))
        else:
            kick = ours and ref[0] == "kick"
            if kick:
                _kick_settle(ref[1], True)
            elif reward is not None:
                reward.settle(ref, True)
            _say(settings, community.words(EFFECT_SAID, viewer=viewer, name=effect.name, seconds=int(effect.seconds)),
                 "kick" if kick else "twitch")
            TRACK.effect_until = now + effect.seconds + max(0.5, number(settings, "effect_gap", 1, 0, 60))
            community.stage_hold(KIND, effect.seconds, now, settings)
    current = TRACK.now
    if current is not None and current["phase"] == "grace" and now >= current["at"] \
            and not community.stage_busy(KIND, settings, now):  # the exercise waits for a redemption on screen
        current["phase"] = "doing"
        bloom = str(settings.get("exercise_bloom") or "").strip()
        if bloom and api is not None:
            try:
                on_air = api.run("bloom.current", {}).get("onAir", {})
                first = next((b for b in on_air.values() if b), None)
                current["back"] = first["id"] if first else ""
                api.run("bloom.show", {"bloom": bloom})
            except ApiError as exc:
                log.info("punishments: couldn't switch to the exercise bloom (%s)", exc.message)
        _say(settings, community.words(STARTS, reps=current["reps"], name=current["name"], viewer=current["viewer"]),
             current.get("place", "twitch"))
    read_chat(api, settings)
    TRACK.card = card_words(settings, now)


def _kick_settle(ref: str, keep: bool) -> None:
    from sprigcast import rewards

    community.twitch_call(rewards.kick_settle, [ref], keep)


def _undo(settings: dict[str, Any], ref: tuple, viewer: str, name: str, why: str) -> None:
    """An effect from the extension couldn't run: the points go back, or the Bits one waits in their Pouch."""
    how, key, what = ref
    if how == "gift":  # a TikTok gift can't be given back: thanked and told, in TikTok chat
        _tiktok_say(settings, community.words(GIFT_LOST, viewer=viewer, gift=what, name=name, reason=why))
        return
    if how == "kick":  # a Kick reward: its points go back there
        _kick_settle(key, False)
        _say(settings, community.words(REFUNDED, viewer=viewer, name=name, reason=why), "kick")
        return
    if how == "points":
        from sprigcast import viewer_requests

        viewer_requests.give_back(key, int(what), viewer)
        unit = viewer_requests._points("twitch")[1]
        _say(settings, community.words(GIVEN_BACK, viewer=viewer, name=name, reason=why, unit=unit))
    else:
        from sprigcast import acorn_extras

        acorn_extras.pouch_add(key, str(what), 1, viewer)
        _say(settings, f"{viewer}, {name} couldn't run: {why}. It's saved for you in the extension.")


def _plain(name: str) -> str:
    """The built-in exercise a name means ("Push-ups", "pushup" and "Pushups" are one), else its plain letters."""
    plain = "".join(ch for ch in str(name).lower() if ch.isalpha())
    return plain if plain in BUILT_IN or plain + "s" not in BUILT_IN else plain + "s"


def extension_menu(settings: dict[str, Any]) -> list[list]:
    """The Punish page's list: [name, cost, "effect" | "exercise", 1 when points trigger it there], effects first
    (a row's place is its id)."""
    return ([[e.name, e.cost, "effect", int(e.ext in ("points", "both"))] for e in parse_effects(settings.get("effects", ""))]
            + [[x.title, x.cost, "exercise", int(x.ext in ("points", "both"))]
               for x in parse_exercises(settings.get("exercises", ""))])


def _own_name(effect: Effect) -> tuple[str, str]:
    """(id, SprigCast's own name) of an effect: a filter goes by its kind's name, never the streamer's."""
    from sprigcast.core import filter_list
    from sprigcast.core.filters import filter_kind

    ready = effect.effect if effect.effect != "filter" else filter_list.READY_OF.get(effect.kind, "")
    if ready:  # one and the same, whichever way the line was made
        return ready, filter_list.ready_name(ready)
    info = filter_kind(effect.kind)
    return f"f-{effect.kind}"[:20], info.label if info is not None else ""


def _also_called(line) -> set[str]:
    """What a viewer may type for an effect besides its name: its filter's name, and the one it had before."""
    if not isinstance(line, Effect):
        return set()
    own_id, own = _own_name(line)
    return {own.lower(), *OLD_NAMES.get(own_id, ())} - {""}


def _bits(settings: dict[str, Any], key: str) -> int:
    asked = int(number(settings, key, 0, 0, 100000))
    return min(BOOST_BITS, key=lambda bits: abs(bits - asked)) if asked > 0 else 0


def _bits_lines(settings: dict[str, Any]) -> dict[str, tuple[Any, str, int]]:
    """{id: (line, SprigCast's own name for it, Bits)} for what Bits may trigger: the first line of each built-in
    effect and exercise."""
    out: dict[str, tuple[Any, str, int]] = {}
    if bits := _bits(settings, "ext_effect_bits"):
        for effect in (e for e in parse_effects(settings.get("effects", "")) if e.ext in ("bits", "both")):
            own_id, own = _own_name(effect)
            if own:
                out.setdefault(own_id, (effect, f"{own} · {int(effect.seconds)}s", bits))
    if bits := _bits(settings, "ext_exercise_bits"):
        for exercise in parse_exercises(settings.get("exercises", "")):
            if exercise.ext in ("bits", "both") and (plain := _plain(exercise.name)) in BUILT_IN:
                out.setdefault(plain, (exercise, f"{exercise.reps} {BUILT_IN[plain]}", bits))
    return out


def extension_boosts(settings: dict[str, Any] | None = None) -> list[list]:
    """What the extension's Punish page offers for Bits: [[id, label, Bits]]."""
    settings = settings if settings is not None else dict(_SETTINGS)
    return [[key, label, bits] for key, (_line, label, bits) in _bits_lines(settings).items()][:12]


def _take(settings: dict[str, Any], line, viewer: str, ref: tuple, name: str) -> tuple[bool, str]:
    """A punishment from the extension or chat joins the same lists a redeem does: (it went, words for the viewer)."""
    if isinstance(line, Effect):
        if any(who == viewer for _effect, who, _ref in TRACK.effects):
            return False, "Yours is still waiting."
        if len(TRACK.effects) >= int(number(settings, "waiting_effects", 5, 0, 50)):
            return False, "Too many effects are waiting."
        TRACK.effects.append((replace(line, name=name, reward=NONE), viewer, ref))
        TRACK.save()
        return True, f"{name} is on its way!"
    limit = int(number(settings, "most_exercises", 5, 0, 1000))
    if limit and TRACK.used >= limit:
        return False, f"No exercises left this stream ({TRACK.used} of {limit} used)."
    TRACK.used += 1
    TRACK.owed.append({"name": name, "reps": line.reps, "viewer": viewer})
    TRACK.save()
    grace = int(number(settings, "grace", 30, 0, 600))
    _say(settings, community.words(BOUGHT, viewer=viewer, reps=line.reps, name=name, seconds=grace))
    if TRACK.now is None:
        start_next(settings, time.monotonic())
    return True, f"{line.reps} {name} added to the list!"


def extension_buy(key: str, name: str, index: int, cost: int) -> str:
    """A viewer triggered row `index` of the Punish page for the Chat Bot's points: what to tell them."""
    from sprigcast import viewer_requests

    settings = dict(_SETTINGS)
    if not settings:
        return "Streamer Punishments isn't on right now."
    lines = parse_effects(settings.get("effects", "")) + parse_exercises(settings.get("exercises", ""))
    if not 0 <= index < len(lines) or lines[index].cost != cost:
        return "The list just changed. Have another look."
    line = lines[index]
    if line.ext not in ("points", "both"):
        return "That one isn't for points."
    if why := viewer_requests.charge(key, line.cost):
        return why
    went, text = _take(settings, line, name, ("points", key, line.cost), line.name)
    if not went:
        viewer_requests.give_back(key, line.cost, name)
        return f"{text} Your {viewer_requests._points('twitch')[1]} are back."
    return text


def chat_buy(key: str, viewer: str, wanted: str, settings: dict[str, Any]) -> str:
    """(user 2026-12-27) a viewer typed !punish <name>: paid with the Chat Bot's points. What it did ("" when no
    punishment for chat has that name)."""
    wanted = " ".join(wanted.lower().split())
    lines = parse_effects(settings.get("effects", "")) + parse_exercises(settings.get("exercises", ""))
    line = next((x for x in lines if x.chat and wanted in (x.name.lower(), getattr(x, "title", x.name).lower())), None)
    if line is None:
        line = next((x for x in lines if x.chat and wanted in _also_called(x)), None)
    if line is None:
        return ""
    from sprigcast import viewer_requests

    if why := viewer_requests.charge(key, line.cost):
        _say(settings, f"{viewer}, {why[0].lower()}{why[1:]}")
        return "no points"
    went, text = _take(settings, line, viewer, ("points", key, line.cost), line.name)
    if not went:
        viewer_requests.give_back(key, line.cost, viewer)
        _say(settings, f"{viewer}, {text[0].lower()}{text[1:]} Your {viewer_requests._points('twitch')[1]} are back.")
        return "back"
    return "bought"


def extension_boost(key: str, name: str, boost: str) -> tuple[bool, str]:
    """A viewer used Bits in the extension for `boost`: (played, words for the viewer). One that can't run isn't
    played, and the extension keeps it for them to use later with no more Bits."""
    settings = dict(_SETTINGS)
    found = _bits_lines(settings).get(boost) if settings else None
    if found is None:
        return False, "That punishment isn't on right now."
    from sprigcast import extension_perks

    line, label, _bits_ = found
    own = _own_name(line)[1] if isinstance(line, Effect) else BUILT_IN[_plain(line.name)]
    return _take(settings, line, name, ("bits", key, extension_perks.boost_item(KIND, boost)), own)


def read_chat(api, settings: dict[str, Any]) -> None:
    version = FEED.version
    if version == _SEEN[0]:
        return
    _SEEN[0], lines = FEED.snapshot()
    if _SEEN[1] is None:  # what chat said before it was added isn't a command now
        _SEEN[1] = max((line.at for line in lines), default=0.0)
        return
    newest = _SEEN[1]
    for line in lines:
        if line.at <= _SEEN[1]:
            continue
        newest = max(newest, line.at)
        message = line.message
        if message.platform != "twitch" or message.notice or getattr(message, "ignored", "") not in ("", "own"):
            continue  # an Ignore List account's commands do nothing (your own still work)
        command(message.text, bool({"moderator", "broadcaster"} & set(message.badges)), settings, api,
                message)
    _SEEN[1] = newest


def command(text: str, boss: bool, settings: dict[str, Any], api=None, message=None) -> str:
    """A chat command: what it did ("" for none). message: who typed it, for !punish <name>."""
    words = text.strip().lower().split()
    if not words:
        return ""
    if words[0] == "!punishments":
        owed = ", ".join(f"{o['reps']} {o['name']}" for o in TRACK.owed) or "nothing"
        month = ", ".join(f"{name} {reps}" for name, reps in TRACK.totals.items()) or "none yet"
        _say(settings, f"Owed: {owed}. This month: {month}.")
        return "told"
    if words[0] == "!punish" and message is not None and not (boss and words[1:] in (["next"], ["off"], ["clear"])):
        from sprigcast.chat_bot import viewer_key

        return chat_buy(viewer_key(message), str(message.user), " ".join(words[1:]), settings) if words[1:] else ""
    if not boss:
        return ""
    if words[0] == "!done":
        return "done" if done(settings, api) else ""
    if words[0] == "!punish" and len(words) > 1:
        if words[1] == "next":
            return "next" if start_next(settings, time.monotonic()) else ""
        if words[1] == "off":
            put_back()
            return "off"
        if words[1] == "clear":
            TRACK.owed = []
            TRACK.save()
            return "clear"
    return ""


def card_words(settings: dict[str, Any], now: float) -> tuple[str, str]:
    current = TRACK.now
    if current is not None:
        what = f"{current['reps']} {current['name']}"
        if current["phase"] == "grace":
            left = max(0, int(current["at"] - now + 0.999))
            return f"{what} in {left // 60}:{left % 60:02d}", f"from {current['viewer']}"
        return f"{what}!", f"from {current['viewer']} · a mod types !done"  # (the viewer in the small line)
    if TRACK.owed and settings.get("show_tracker", True):
        return f"Owed: {len(TRACK.owed)}", ", ".join(f"{o['reps']} {o['name']}" for o in TRACK.owed[:4])
    return "", ""


def _heard(event: StreamEvent) -> None:
    heard(event)


EVENTS.listen(_heard)


def look_now(api) -> None:
    settings = community.settings_of(api, KIND, PunishmentsSource.defaults)
    _SETTINGS.clear()
    if settings is None:
        if TRACK.lit is not None and api is not None:
            _unlight(api)  # its last leaf removed while a filter was on
        open_rewards(api)  # its last leaf removed: its rewards hide too
        return
    _SETTINGS.update(settings)
    old = settings.get("reward_ids")  # (older setups) {effect or exercise name: the reward picked for it}
    old = old if isinstance(old, dict) else None
    for effect in parse_effects(settings.get("effects", "")):
        if effect.name not in REWARDS:  # made once (each one made stays in SprigCast's list of its own rewards)
            REWARDS[effect.name] = community.OwnReward(effect.name, effect.cost, "A screen effect",
                                                       key="" if effect.reward else WAS.get(effect.name, ""))
        REWARDS[effect.name].ensure(effect.name, effect.cost, picked=_pick(effect.reward, old, effect.name))
    for exercise in parse_exercises(settings.get("exercises", "")):
        if exercise.title not in REWARDS:
            REWARDS[exercise.title] = community.OwnReward(exercise.title, exercise.cost, "An exercise")
        REWARDS[exercise.title].ensure(exercise.title, exercise.cost,
                                       picked=_pick(exercise.reward, old, exercise.title))
    lines = [(e.name, e.kick, "A screen effect") for e in parse_effects(settings.get("effects", ""))]
    lines += [(x.title, x.kick, "An exercise") for x in parse_exercises(settings.get("exercises", ""))]
    for name, kick, about in lines:
        picked = "" if kick == NONE else kick
        if name not in KICK_REWARDS and picked:
            KICK_REWARDS[name] = community.KickReward(name, 500, about, key=f"{KIND}:kick:{name}")
        if name in KICK_REWARDS:
            KICK_REWARDS[name].ensure(name, picked=picked)
    for name in set(KICK_REWARDS) - {name for name, _kick, _about in lines}:
        KICK_REWARDS[name].ensure(picked="")  # its line was deleted or renamed: nothing to look for on Kick
    _fill_rewards(api, settings)
    tick(api, settings, time.monotonic())


def _pick(line_reward: str, old: dict | None, name: str) -> str | None:
    """The reward id a line uses: its Reward column's; None there, none; a line from before the column, the pick an
    older setup kept by name, else (None) the reward SprigCast made for it before rewards were picked."""
    if line_reward == NONE:
        return ""
    if line_reward:
        return line_reward
    return None if old is None else str(old.get(name) or old.get(WAS.get(name, "")) or "")


def with_costs(text: str, costs: dict[str, Any], name_of, cost_at: int) -> str:
    """The list text with each named line's cost (field cost_at) set to costs[name]; other lines as they are. Also
    sets any other field: the Reward column (field 5 or 3) filled in the same way."""
    out = []
    for line in str(text or "").splitlines():
        parts = [p.strip() for p in line.split("|")]
        name = name_of(parts)
        if name in costs and parts[0]:
            parts += [""] * (cost_at + 1 - len(parts))
            parts[cost_at] = str(costs[name])
            line = " | ".join(parts)
        out.append(line)
    return "\n".join(out)


def _effect_name(parts: list[str]) -> str:
    return parts[0][:45] if parts and parts[0] else ""


def _exercise_title(parts: list[str]) -> str:
    return f"{_int(parts[1] if len(parts) > 1 else '', 10, 1, 10_000)} {parts[0][:38]}" if parts and parts[0] else ""


def _fill_rewards(api, settings: dict[str, Any]) -> None:
    """A line from before the Reward column (none written there) gets the reward it runs on written in, once it has
    one (the one SprigCast made for it before, or an older setup's pick), so the settings show which reward each line
    answers to. One without a reward yet stays as it is (the account's reward list may not be read yet)."""
    effects = {e.name: REWARDS[e.name].id for e in parse_effects(settings.get("effects", ""))
               if not e.reward and REWARDS.get(e.name) is not None and REWARDS[e.name].id}
    exercises = {x.title: REWARDS[x.title].id for x in parse_exercises(settings.get("exercises", ""))
                 if not x.reward and REWARDS.get(x.title) is not None and REWARDS[x.title].id}
    if not (effects or exercises) or api is None:
        return
    source = next((s for s in getattr(api.col, "sources", ()) if s.kind == KIND), None)
    if source is None:
        return
    settings["effects"] = with_costs(settings.get("effects", ""), effects, _effect_name, 5)
    settings["exercises"] = with_costs(settings.get("exercises", ""), exercises, _exercise_title, 3)
    source.settings = {**source.settings, "effects": settings["effects"], "exercises": settings["exercises"]}
    _SETTINGS.update(effects=settings["effects"], exercises=settings["exercises"])
    log.info("punishments: the Reward column filled in for %d lines", len(effects) + len(exercises))
    host = getattr(api, "host", None)
    if host is not None:
        host.commit("sources")


_TIMER = community.every(1000, look_now)


EYEBROW = "Punishment"  # (user 2026-12-06, plugin looks redesign) the card's top line


def paint_fitted(big: str, small: str, settings: dict[str, Any], detail: float = 1.0):
    look = cards.look_of(settings)
    waiting = len(TRACK.owed)
    if family.wanted(look):  # (173) the mockup's card: reps in a ring timer, the exercise and its time, who sent it
        reps, _, what = big.partition(" ")
        ring = reps if reps.isdigit() else ""
        current = TRACK.now
        share = 1.0
        if current is not None and current.get("phase") == "grace":
            grace = max(1.0, number(settings, "grace", 30, 0, 600))
            share = max(0.0, min(1.0, (float(current["at"]) - time.monotonic()) / grace))
        elif " in " in big and current is None:  # the Preview: part way through
            share = 0.7
        card = family.Card(560, 220, family.CORAL, EYEBROW, ((f"{waiting} Waiting", ""),) if waiting else (),
                           ("ring", share, ring or str(waiting or "")), what if ring else big,
                           small=small[:1].upper() + small[1:], foot=("bar", share))
        return family.paint(card, look, H, detail)
    shown = cards.Words(big, small, eyebrow=EYEBROW, chip=f"{waiting} Waiting" if waiting else "")
    return cards.paint(cards.house(shown, look, 18, 24), shown, detail=detail, look=look)  # one box size (user 2026-12-08)



def _editing_picture(cls, settings: dict[str, Any], detail: float):
    """(Dew, 0.6 test build 2: the plugin's sprig showed nothing in Build) its Preview sample, so the streamer sees
    where it sits while editing; nothing of it goes out (showing.EDITING is off once a stream or recording runs)."""
    return cls.sample(settings, detail)

@register(KIND)
class PunishmentsSource(Source):
    label = "Streamer Punishments"
    defaults = {"effects": SAMPLE_EFFECTS, "exercises": SAMPLE_EXERCISES, "grace": 30, "exercise_bloom": "",
                "switch_back": True, "monthly_reset": True, "most_exercises": 5, "waiting_effects": 5, "effect_gap": 1, "chat_replies": True,
                "ext_effect_bits": 100, "ext_exercise_bits": 250,
                "show_tracker": True, "on_screen": on_screen.STAY, **community.WAIT_DEFAULTS, "text_color": "#f2f7f3", "card_color": "#151c19e0", "accent_color": "#ff7a6b",
                "font": "", "text_scale": 100, "corners": "leaf", "show_badge": False, "custom_look": ""}
    ranges = {"grace": (0, 600, 5, "s"), "most_exercises": (0, 100, 1, ""), "waiting_effects": (0, 50, 1, ""),
              "effect_gap": (0, 60, 1, "s"), "ext_effect_bits": (0, 500, 25, ""), "ext_exercise_bits": (0, 500, 25, ""),
              **community.WAIT_RANGES}
    # (user 2026-12-12 "make sure the entire plugin is up to standard") the month's reset names what starts again,
    # the bloom box says what empty does, and Just Numbers (no words, no card) is left out: a punishment is words
    labels = {**community.WAIT_LABELS, "monthly_reset": "Reset Totals Each Month", "on_screen": on_screen.LABEL,
              "waiting_effects": "Most Effects Waiting", "effect_gap": "Gap Between Effects", "grace": "Time to Get Ready",
              "most_exercises": "Most Exercises", "exercise_bloom": "Go to Bloom", "switch_back": "Come Back After",
              "chat_replies": "Chat Replies", "ext_effect_bits": "Bits for an Effect",
              "ext_exercise_bits": "Bits for an Exercise"}
    placeholders = {"exercise_bloom": "Stay on This Bloom"}
    unlooks = ("Just Numbers",)
    # (user 2026-12-13) Chat Message Only: the card never shows (screen effects still play), chat replies say it
    choices = {community.QUEUE_KEY: community.queue_choices,
               "on_screen": on_screen.OVERLAY}
    # (user 2026-12-05 "all plugins need a v1 makeover") titled cards on Settings, units beside the boxes
    cards = (
        ("Screen Effects", ("effects", "waiting_effects", "effect_gap")),
        ("Exercises", ("exercises", "grace", "most_exercises", "exercise_bloom", "switch_back")),
        ("Chat", ("on_screen", "chat_replies", "monthly_reset")),
        ("From the Extension", ("ext_effect_bits", "ext_exercise_bits")),
        ("Queue", community.WAIT_KEYS),
    )
    # (Petal's plugins12, user "Looks good" 2026-12-27) the punishments in Quick Start, a card each (plugins13); the
    # gaps, limits, Extension prices and queue are under More
    steps = (("Quick Start", ("effects", "exercises")),
             ("On Screen", ("on_screen", "show_tracker", "chat_replies", "grace", "exercise_bloom", "switch_back")),
             ("This Month", ("monthly_reset",)))  # (user 2026-12-27) the exercise totals, as a leaderboard
    punishment_cards = ("Quick Start", "effects", "exercises")  # each line a card (app/punishment_cards.py)
    step_platforms = {"Quick Start": ("twitch", "kick")}  # their rewards: greyed with Sign In
    hints = {"grace": "Before the Exercise Starts", "ext_effect_bits": "For Filters Set to Bits",
             "ext_exercise_bits": "Built-In Exercises Only"}
    # (user 2026-12-27 "it ask for numbers so having off makes no sense") a switch, the number under it while it's on
    off_at_zero = {"most_exercises": ("Limit Exercises", 5), "ext_effect_bits": ("Effects for Bits", 100),
                   "ext_exercise_bits": ("Exercises for Bits", 250)}
    number_only = ("grace", "most_exercises", "waiting_effects", "effect_gap", "ext_effect_bits", "ext_exercise_bits")
    bloom_keys = ("exercise_bloom",)
    sleeps = True
    keeps_picture = True
    sharp = True
    own_sprig = (round(H * 560 / 220), H)  # the family card's own shape (560 x 220), drawn H tall
    own_sprig_corner = "top_right"
    own_sprig_height = CARD_START  # (user 2026-12-08) starts 480 wide on 1080p, height by its shape
    channel_order = painted.Frame.channel_order

    @classmethod
    def sample(cls, settings: dict[str, Any], detail: float = 1.0, simulation: str | None = None):
        """An exercise counting down, from a stand-in viewer (the pop-up's Preview, and its Simulate pick). Nothing
        changes."""
        s = {**cls.defaults, **settings}
        what, _, at = str(simulation or "").partition(":")
        big, small = cls._opened_words(s, what, int(at)) if what in ("filter", "exercise") and at.isdigit() \
            else cls._sample_words(s)
        return paint_fitted(big, small, s, detail)

    @classmethod
    def _opened_words(cls, s: dict[str, Any], what: str, at: int) -> tuple[str, str]:
        """The card opened in the settings: "filter:2" is the third line of the effects."""
        from sprigcast.community import SAMPLE_NAMES

        lines = [line for line in str(s.get("effects" if what == "filter" else "exercises", "")).splitlines() if line.strip()]
        if at >= len(lines):
            return cls._sample_words(s)
        if what == "exercise":
            return cls._sample_words({**s, "exercises": lines[at]})
        parts = [p.strip() for p in lines[at].split("|")]
        return f"{parts[0][:45]} for {_int(parts[3] if len(parts) > 3 else '', 10, 1, 600)}s", f"from {SAMPLE_NAMES[1]}"

    @classmethod
    def simulations(cls, settings: dict[str, Any]) -> list[tuple[str, str, str]]:
        return [("twitch:redeem", "Exercise Bought", "twitch")]  # a channel point reward: Twitch's own

    def simulate(self, simulation: str) -> bool:
        """The card with made-up words on this leaf for its usual time: no reward, board or chat touched."""
        if simulation not in {sid for sid, _, _ in self.simulations(self.settings)}:
            return False
        s = {**self.defaults, **self.settings}
        self._trial.show(self._sample_words(s), 8)
        self._hidden_key = None
        return True

    @classmethod
    def _sample_words(cls, s: dict[str, Any]) -> tuple[str, str]:
        from sprigcast.community import SAMPLE_NAMES

        first = next(iter(parse_exercises(s.get("exercises", ""))), Exercise("Push-ups", 10, 1000))
        grace = _int(str(s.get("grace", 30)), 30, 0, 3600)
        return f"{first.title} in {grace // 60}:{grace % 60:02d}", f"from {SAMPLE_NAMES[1]}"

    def __init__(self, source_id: str, settings: dict[str, Any]):
        super().__init__(source_id, settings)
        self._trial = community.Trial()  # a Simulate moment (simulate)
        self._frame = painted.Frame()
        self._card = painted.Aside(self._frame)
        self._hidden_key: tuple | None = None
        self._w = W
        self.status = "waiting"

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
        big, small = self._trial.now() or TRACK.card
        chat_only = on_screen.chat_only(settings)
        if chat_only:
            big, small = "", ""
        self.status = community.taken_words(r.title for r in REWARDS.values()) or (
            f"{len(TRACK.owed)} owed" if TRACK.owed else "nothing owed")
        if not big and on_screen.editing(self.id) and not chat_only:  # Build, nothing going out: the sample shows where it sits
            self._hidden_key = None
            frame = self._card.picture(("editing", cards.look_of(settings).key, self.detail), _editing_picture,
                                       type(self), dict(settings), self.detail)
            if frame is not None:
                self._w = self._card.width(frame)
            return frame
        if not big:
            key = ("hidden", self._w)
            if key == self._hidden_key:
                return None
            self._hidden_key = key
            self._card.drop()
            self._frame.release()
            return painted.clear_frame(self._w, H)
        self._hidden_key = None
        key = (big, small, cards.look_of(settings).key, self.detail)
        frame = self._card.picture(key, paint_fitted, big, small, dict(settings), self.detail)
        if frame is not None:
            self._w = self._card.width(frame)
        return frame


def _settings(api) -> dict[str, Any]:
    settings = community.settings_of(api, KIND, PunishmentsSource.defaults)
    if settings is None:
        raise ApiError("not_found", "Add Streamer Punishments first (+ → Plugins → Streamer Punishments).")
    return settings


def _get(api, data):
    _settings(api)
    now = TRACK.now
    return {"now": None if now is None else {k: now[k] for k in ("name", "reps", "viewer", "phase")},
            "owed": list(TRACK.owed), "month": dict(TRACK.totals), "used": TRACK.used, "effectsWaiting": len(TRACK.effects)}


def _done(api, data):
    if done(_settings(api), api) is None:
        raise ApiError("not_allowed", "No exercise is in progress.")
    return _get(api, data)


def _add(api, data):
    """An exercise onto the owed list (a Sprout's Punishment step), as if its reward was redeemed."""
    settings = _settings(api)
    wanted = str((data or {}).get("name") or "").strip().lower()
    found = next((x for x in parse_exercises(settings.get("exercises", "")) if wanted in (x.name.lower(),
                                                                                           x.title.lower())), None)
    if found is None:
        raise ApiError("not_found", "Streamer Punishments has no exercise called that.")
    limit = int(number(settings, "most_exercises", 5, 0, 1000))
    if limit and TRACK.used >= limit:
        raise ApiError("not_allowed", "No exercises left this stream.")
    TRACK.used += 1
    TRACK.owed.append({"name": found.name, "reps": found.reps,
                       "viewer": str((data or {}).get("viewer") or "Someone")[:60]})
    TRACK.save()
    if TRACK.now is None:
        start_next(settings, time.monotonic())
    return _get(api, data)


def _next(api, data):
    if not start_next(_settings(api), time.monotonic()):
        raise ApiError("not_allowed", "One is in progress already, or nothing is owed.")
    return _get(api, data)


def _off(api, data):
    _settings(api)
    put_back()
    return _get(api, data)


def _clear(api, data):
    _settings(api)
    TRACK.owed = []
    TRACK.save()
    return _get(api, data)


def _reset_month(api, data):
    _settings(api)
    TRACK.reset_month(time.time())
    return _get(api, data)


def _menu(api, source, add):
    if source is not None and source.kind == KIND:
        add("Reset This Month", lambda: TRACK.reset_month(time.time()))


def _hotkeys(collection):
    if not any(s.kind == KIND for s in collection.sources):
        return []
    return [("punishments:reset_month", "Streamer Punishments: Reset This Month")]


def _run_hotkey(api, hid):
    if hid == "punishments:reset_month":
        TRACK.reset_month(time.time())
    return None


register_item_menu(_menu)
register_hotkeys(_hotkeys, _run_hotkey)
register_action("punish.get", "The exercise in progress, what's owed and this month's totals.", {}, _get)
register_action("punish.add", "Put an exercise on the owed list, as its reward does.",
                {"name": "an exercise of yours", "viewer": "?who it's from"}, _add)
register_action("punish.done", "The exercise in progress is done (switches back to the bloom you were on).", {}, _done)
register_action("punish.next", "Start the next owed exercise.", {}, _next)
register_action("punish.off", "Put the exercise in progress back on the owed list.", {}, _off)
register_action("punish.clear", "Clear the owed list.", {}, _clear)
register_action("punish.resetMonth", "Start this month's exercise totals again.", {}, _reset_month)


def board_rows() -> list[tuple]:
    """(user 2026-12-27, the leaderboard in its settings) this month's exercise totals, most reps first."""
    return [(name, f"{int(reps):,}") for name, reps in sorted(TRACK.totals.items(), key=lambda kv: -int(kv[1]))]


PunishmentsSource.leaderboard = community.Leaderboard(
    "This Month", ("Reps",), board_rows, None, lambda: TRACK.reset_month(time.time()), files=("punishments.json",),
    first="Exercise")
