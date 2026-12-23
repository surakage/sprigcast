"""Critter Catch: wild Village Critters wander onto the stream now and then, and viewers throw Baskets to catch them.

Add Critter Catch (+ → Plugins → Critter Catch) and connect Twitch (Settings → Stream). It's for Twitch only (user
2026-12-06): while you're live and signed in to Twitch a critter wanders in every 6 to 12 minutes (Shortest / Longest
wait) and stays a while (Common 90 s, Uncommon 75, Rare 60, Guardian 120). Viewers throw a Jar by typing !catch in
Twitch chat (YouTube and Kick chat are left alone; Seconds between a viewer's throws, 30), or with channel point rewards SprigCast makes (its own, so it may refund them): Throw a Jar
(500), Throw a Honey Jar (1,500, 1.5 times the catch chance) and Throw a Moon Jar (4,000, 2.5 times), each
renamed with its own setting (Jar reward name...; a rename on Twitch stays too). The rewards are open only while
a critter is on screen; one that can't throw (the critter just left, you caught it already) is refunded.

Each throw is rolled: the critter's catch rate times the Jar, at most Highest catch chance (90%; Guardians 25%).
Everyone whose Jar lands adds it to their Field Journal (or only the first, then it leaves). A miss can scare it off
(Common 5%, Uncommon 10%, Rare 15%, Guardian 20%). Visits are shared Common 55, Uncommon 30, Rare 12, Guardian 3, at
most 3 Guardians a month, and about 1 in 200 is a shiny Glimmer (a little harder to catch). Field Journals never
reset; monthly catches start again on the 1st (Reset Each Month, on; off, they keep adding up), and the month's top
Keeper is kept. Right-click the leaf → Reset This Month (or its hotkey) starts them again by hand.

Chat: !catch, !catch journal (or !catch dex: the Critter Dex, by rarity), !catch top, !catch info Moplet (its
guide entry, once caught). A critter already in someone's Field Journal is said and not thrown at (their Jar's
points come back), unless Catch Again is on; a Glimmer of one they have is still new. Moderators and you: !catch spawn [name], !catch end,
!catch pause, !catch resume. Replies go to your Twitch chat.

The 151 Village Critters and their art come from THSV StreamBridge's Critter Catch (same artist, same rules), drawn
once into small pictures so nothing heavy runs on stream.

Moves (user 2026-12-08, mockup "Critter Catch: Alive"; Look: Just the Critter, or Name and Timer with its plate): a
critter jumps in with a puff, a sparkle and its own call (a short chirp made from its number, type and rarity), then
breathes, blinks (37 critters with clear eyes, assets/critters/art.json) and calls out now and then. A throw is a Woven
Basket: it falls from the sky, a beam of light pulls the critter up inside, it drops over the spot and rocks three
times; caught, it settles with stars and sits a few seconds; broke out, it cracks to pieces or is thrown aside (a
random pick), and only then the critter grows back; a fled one hops off. Time's up: it looks around and scurries off.
Every moment has its own sound, all made from tones and noise (no sound files; Sounds, Sound Level). Moves are drawn
about 30 times a second, breathing 12; nothing is drawn while no critter is out.

Light: a one-second look on the UI thread only while it's added; the card is painted only when its words change
(once a second while a critter's time runs down); chat read from the Chat panel's own reader; Twitch calls on a
helper thread; the Field Journals are a small file beside your settings.

Apps: crittercatch.get, crittercatch.spawn {"critter": "Moplet"}, crittercatch.end, crittercatch.pause,
crittercatch.resume, crittercatch.resetMonth.

A SprigCast store plugin: add it from Tools → Plugin store.
"""

from __future__ import annotations

import json
import logging
import random
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np

from sprigcast import community
from sprigcast.chat.feed import CHAT_READERS, FEED
from sprigcast.community import number
from sprigcast.control.native import ApiError, register_action
from sprigcast.core import cards, painted
from sprigcast.core import motion
from sprigcast.core import showing as on_screen
from sprigcast.core.source import Source, register
from sprigcast.events import EVENT_READERS, EVENTS, StreamEvent
from sprigcast.plugin_hooks import live_for_viewers, register_hotkeys, register_item_menu

log = logging.getLogger(__name__)

PLUGIN = {"id": "critter_catch", "name": "Critter Catch", "version": 71, "adds": "Source",
          "platforms": ("twitch", "youtube", "kick"),
          "works_with": "Twitch and Kick channel rewards, and YouTube chat",
          "about": "Wild Village Critters wander onto your stream; viewers throw Baskets to fill their Field Journal.",
          "new": "A Test Only stream doesn't count as live: no critters visit and nothing is said in chat."}

KIND = "critter_catch"
EVENT_READERS.add(KIND)
CHAT_READERS.add(KIND)  # !catch comes from chat
ASSETS = Path(__file__).resolve().parent / "assets" / "critters"
H = cards.H
W = 1000
ART = 300  # the critter's picture above the card, box units
TALL = ART + H
RARITIES = ("common", "uncommon", "rare", "guardian")
STAY_S = {"common": 90, "uncommon": 75, "rare": 60, "guardian": 120}
FLEE = {"common": 5, "uncommon": 10, "rare": 15, "guardian": 20}  # percent after a miss
# (user 2026-12-08: Woven Baskets in place of Jars) The keys stay "jar", "honey" and "moon", so rewards, settings and
# Field Journals made before keep working; only the words changed.
JARS = {"jar": ("Basket", 1.0, 500, "Throw a Basket at the critter on screen!"),
        "honey": ("Honey Basket", 1.5, 1500, "A sticky Honey Basket: 1.5 times the catch chance."),
        "moon": ("Moon Basket", 2.5, 4000, "A glowing Moon Basket: 2.5 times the catch chance.")}
OLD_TITLES = {"Throw a Jar", "Throw a Honey Jar", "Throw a Moon Jar"}  # the Jar days' default names
REWARD_TITLE = "Throw a {jar}"
RESULT_S = 4.0  # a throw's result stays on the card this long
END_S = 6.0  # the card after a visit ends
MOST_KEEPERS = 2000

SPAWN = "A wild {critter} ({rarity}) wandered in! {how}"
GLIMMER_SPAWN = "A shimmering Glimmer {critter} ({rarity}) wandered in! {how}"
CAUGHT = "{name} caught {critter} with a {jar}! Field Journal: {count} of {total}."
GLIMMER_CAUGHT = "{name} caught a Glimmer {critter} with a {jar}! Field Journal: {count} of {total}."
ENTRY = "Field Journal #{number} {critter}: {entry}"
MISSED = "{critter} broke out of {name}'s {jar}!"
FLED = "{critter} broke out of {name}'s {jar} and scurried off into the woods."
LEFT = "{critter} wandered off. Watch for the next visitor!"
NONE_HERE = "{name}, no critter is wandering about right now. Watch the stream!"
TOO_LATE = "{name}, too late: {critter} already wandered off, so no Jar was thrown. Watch for the next visitor!"
TOO_LATE_S = 10.0  # a !catch this soon after a critter left is told it was too late (it may have been typed in time)
ALREADY = "{name}, you already caught {critter} on this visit. Wait for the next critter!"
HAVE_IT = "{name}, {critter} is already in your Field Journal (#{number}). Let someone else catch it!"
CAUGHT_AGAIN = "{name} caught {critter} again with a {jar}! It's already in their Field Journal ({count} of {total})."
DEX = ("{name}'s Field Journal: {count} of {total} critters ({common} Common, {uncommon} Uncommon, {rare} Rare, "
       "{guardian} Guardian), {glimmers} Glimmer. {month} caught this month.")
COOLDOWN = "{name}, catch your breath. You can throw again in {seconds}s."
REFUNDED = "{name}, your {jar} wasn't thrown: {reason}. Your points are back."
TOP = "Top Keepers this month: {top}"
NO_CATCHES = "Nobody has caught a critter yet this month."
INFO = "#{number} {critter} ({rarity} {type}): {entry}"
NOT_CAUGHT = "{name}, you haven't caught {critter} yet."


@dataclass(frozen=True)
class Critter:
    num: int
    name: str
    rarity: str
    type: str
    stage: str
    entry: str
    rate: float  # base catch chance, percent

    @property
    def art(self) -> str:
        return self.name.lower()

    @property
    def number(self) -> str:
        return f"{self.num:03d}"


_VILLAGE: list[Critter] = []


def _assets() -> Path:
    if (ASSETS / "village.json").exists():
        return ASSETS
    from sprigcast import (
        plugin_store,  # installed in the plugins folder: the art stays with SprigCast
    )

    return plugin_store.STORE_DIR / "assets" / "critters"


def village() -> list[Critter]:
    if not _VILLAGE:
        rows = json.loads((_assets() / "village.json").read_text("utf-8"))
        _VILLAGE.extend(Critter(int(r[0]), str(r[1]), str(r[2]), str(r[3]), str(r[4]), str(r[5]), float(r[6]))
                        for r in rows)
    return _VILLAGE


def find(text: str) -> Critter | None:
    wanted = str(text or "").strip().lower().lstrip("#")
    if not wanted:
        return None
    for critter in village():
        if critter.name.lower() == wanted or (wanted.isdigit() and critter.num == int(wanted)):
            return critter
    return None


def chance(critter: Critter, jar: str, glimmer: bool, settings: dict[str, Any]) -> float:
    """Percent that one throw lands: base rate x the Jar, x0.8 for a Glimmer, capped."""
    cap = (number(settings, "guardian_cap", 25, 1, 100) if critter.rarity == "guardian"
           else number(settings, "catch_cap", 90, 1, 100))
    value = critter.rate * JARS.get(jar, JARS["jar"])[1] * (0.8 if glimmer else 1.0)
    return max(1.0, min(cap, round(value, 1)))


def pick(settings: dict[str, Any], guardians_this_month: int, rng: random.Random | None = None) -> Critter:
    """A rarity by the visit shares (Guardians stop after the month's limit), then a critter of it."""
    rng = rng or random
    pool = village()
    weights = {r: number(settings, f"{r}_share", (55, 30, 12, 3)[i], 0, 1000) for i, r in enumerate(RARITIES)}
    if guardians_this_month >= number(settings, "guardians_per_month", 3, 0, 100):
        weights["guardian"] = 0
    allowed = [r for r in RARITIES if weights[r] > 0]
    if not allowed:
        return rng.choice(pool)
    rarity = rng.choices(allowed, [weights[r] for r in allowed])[0]
    return rng.choice([c for c in pool if c.rarity == rarity])


def _has(mask: str, num: int) -> bool:
    try:
        return bool((int(mask or "0", 16) >> num) & 1)
    except ValueError:
        return False


def _with(mask: str, num: int) -> str:
    try:
        return format(int(mask or "0", 16) | (1 << num), "x")
    except ValueError:
        return format(1 << num, "x")


class Journal:
    """Every Keeper's Field Journal (a bit per critter caught, and per Glimmer), the month's catches and its top
    Keepers. Changed on the UI thread only."""

    def __init__(self, path=None):
        self.path = path
        data = community.load_json(path)
        self.month = str(data.get("month") or "")
        self.keepers: dict[str, dict] = dict(data.get("keepers") or {})  # key -> {name, v, g, catches, month, at}
        self.guardians = int(data.get("guardians") or 0)  # Guardian visits this month
        self.hall: list[dict] = list(data.get("hall") or [])[-12:]  # [{month, name, catches}]

    def save(self) -> None:
        community.save_json(self.path, {"month": self.month, "keepers": self.keepers, "guardians": self.guardians,
                                        "hall": self.hall[-12:]})

    def turn_month(self, now: float) -> None:
        month = community.month_of(now)
        if not self.month:
            self.month = month
            return
        if month == self.month or not _SETTINGS.get("monthly_reset", True):
            return
        top = self.top(1)
        if top:
            self.hall.append({"month": self.month, "name": top[0]["name"], "catches": top[0]["month"]})
        for keeper in self.keepers.values():
            keeper["month"] = 0
        self.month, self.guardians = month, 0
        self.save()

    def reset_month(self, now: float) -> None:
        """This month's catches start again now (by hand): Field Journals stay, no top Keeper is kept."""
        for keeper in self.keepers.values():
            keeper["month"] = 0
        self.month, self.guardians = community.month_of(now), 0
        self.save()

    def keeper(self, key: str, name: str) -> dict:
        keeper = self.keepers.get(key)
        if keeper is None:
            if len(self.keepers) >= MOST_KEEPERS:  # the one seen longest ago makes room
                del self.keepers[min(self.keepers, key=lambda k: self.keepers[k].get("at", 0))]
            keeper = self.keepers[key] = {"name": name, "v": "", "g": "", "catches": 0, "month": 0, "at": 0}
        keeper["name"] = name
        return keeper

    def record(self, key: str, name: str, critter: Critter, glimmer: bool, now: float) -> int:
        """Adds the catch; how many different critters this Keeper has now."""
        keeper = self.keeper(key, name)
        keeper["v"] = _with(keeper["v"], critter.num)
        if glimmer:
            keeper["g"] = _with(keeper["g"], critter.num)
        keeper["catches"] = int(keeper.get("catches", 0)) + 1
        keeper["month"] = int(keeper.get("month", 0)) + 1
        keeper["at"] = now
        self.save()
        return self.count(keeper)

    @staticmethod
    def count(keeper: dict, glimmers: bool = False) -> int:
        try:
            return int(keeper.get("g" if glimmers else "v") or "0", 16).bit_count()
        except ValueError:
            return 0

    def top(self, n: int = 3) -> list[dict]:
        rows = [k for k in self.keepers.values() if int(k.get("month", 0)) > 0]
        rows.sort(key=lambda k: (-int(k.get("month", 0)), k.get("at", 0)))
        return rows[:n]


@dataclass
class Visit:
    critter: Critter
    glimmer: bool
    ends: float  # time.monotonic()
    caught_by: list[str] = field(default_factory=list)  # Keeper names, in order
    keys: set[str] = field(default_factory=set)
    last_throw: dict[str, float] = field(default_factory=dict)
    status: str = "wild"  # "wild", then "caught", "fled" or "left"
    entry_said: bool = False  # the Field Journal entry is said once a visit, to the first Keeper it's new to
    line: str = ""  # the newest throw's result, on the card until line_until
    line_until: float = 0.0
    ended: float = 0.0
    thrown_line: str = ""  # "Fern throws a Honey Jar!", on the card while the Jar flies and wobbles


@dataclass
class State:
    visit: Visit | None = None
    next_at: float | None = None  # time.monotonic() of the next visit (None: not planned)
    paused: bool = False
    live: bool = False
    card: tuple = ()  # what the stage shows now (card_now) or ()
    moves: list = field(default_factory=list)  # moves to draw: (kind, start, jar, result, Keeper, flung)
    call: tuple = ()  # the newest call: (count, sound) — each leaf plays a new one once
    look: str = "critter"  # "critter" (Just the Critter) or "card" (Name and Timer): how long a walk-in takes
    next_call: float | None = None  # when the waiting critter calls out again
    later: list = field(default_factory=list)  # chat lines held until their throw has played: (at, text, place)


JOURNAL = community.board("critter-catch.json",
                          Journal(community.account_file("critter-catch.json")), Journal.__init__)
STATE = State()
REWARDS: dict[str, community.OwnReward] = {}  # jar -> its reward
KICK_REWARDS: dict = {}  # jar -> its Kick reward (community.KickReward, Root PR 1367)
_OPEN: dict[str, bool] = {}  # jar -> shown to viewers, as last told to Twitch
_SETTINGS: dict[str, Any] = {}
_SEEN: list = [-1, None]  # chat FEED version and the time of the newest line read (None: not read yet)


def _say_later(settings: dict[str, Any], at: float, text: str, place: str = "twitch") -> None:
    """A throw's result, said once its Basket has played out on stream (user 2026-12-20 "chat said i caught before
    animation ended"): viewers watch the stream a few seconds behind chat, so it's said at the end, never before."""
    if settings.get("chat_replies", True):
        STATE.later.append((at, text, place))


def say_due(settings: dict[str, Any], now: float) -> None:
    """The held lines whose throw has played out, in the order they were held."""
    due = [line for line in STATE.later if line[0] <= now]
    if not due:
        return
    STATE.later = [line for line in STATE.later if line[0] > now]
    for _, text, place in due:
        _say(settings, text, place)


def _say(settings: dict[str, Any], text: str, place: str = "twitch") -> None:
    """A line in chat where it's about: Twitch (as the chat bot when one is signed in), YouTube or Kick."""
    if not settings.get("chat_replies", True):
        return
    if place == "twitch":
        community.say(text)
    else:
        from sprigcast import chat_bot

        chat_bot.say(text, (place,))


def _places(settings: dict[str, Any]) -> list[str]:
    """Where critters can be caught now (user 2026-12-08): Twitch by its Jar rewards (and !catch only if Twitch
    Chat Throws Too is on), YouTube by typing !catch."""
    out = []
    if _twitch_signed_in() and (settings.get("jar_rewards", True) or settings.get("twitch_typed", False)):
        out.append("twitch")
    if settings.get("chat_throws", True) and _youtube_chat():
        out.append("youtube")
    if settings.get("kick_jars", True) and any(r.id for r in KICK_REWARDS.values()):
        out.append("kick")
    return out


def _how(settings: dict[str, Any], place: str = "twitch") -> str:
    """How to catch it, said in that place's chat when a critter wanders in (no hint on screen)."""
    command = "!" + str(settings.get("command") or "catch").strip().lstrip("!")
    title = _title(settings, "jar")
    if place == "kick":
        return f"Redeem \"{title}\" in Kick's channel rewards to catch it."
    if place != "twitch":
        return f"Type {command} to throw a Basket."
    rewards = settings.get("jar_rewards", True)
    if rewards and settings.get("twitch_typed", False):
        return f"Redeem \"{title}\" with your channel points or type {command} to catch it."
    if rewards:
        return f"Redeem \"{title}\" with your channel points to catch it."
    return f"Type {command} to throw a Basket."


def _title(settings: dict[str, Any], jar: str) -> str:
    """A Basket reward's name: the setting, unless it's still a Jar-days default name."""
    first = REWARD_TITLE.format(jar=JARS[jar][0])
    title = str(settings.get(f"{jar}_title") or "").strip()
    return first if not title or title in OLD_TITLES else title


def plan(settings: dict[str, Any], now: float, rng: random.Random | None = None) -> None:
    low = number(settings, "wait_min", 6, 1, 240)
    high = max(low, number(settings, "wait_max", 12, 1, 240))
    STATE.next_at = now + (rng or random).uniform(low, high) * 60


def spawn(settings: dict[str, Any], now: float, wanted: Critter | None = None,
          rng: random.Random | None = None) -> Visit:
    rng = rng or random
    JOURNAL.turn_month(time.time())
    critter = wanted or pick(settings, JOURNAL.guardians, rng)
    odds = int(number(settings, "glimmer_odds", 200, 0, 100000))
    glimmer = odds > 0 and rng.randrange(odds) == 0
    if critter.rarity == "guardian":
        JOURNAL.guardians += 1
        JOURNAL.save()
    STATE.visit = Visit(critter, glimmer, now + STAY_S[critter.rarity])
    STATE.next_at = None
    _queue("spawn", now=now)
    STATE.next_call = now + rng.uniform(*CALL_EVERY)
    try:  # made here, not on the mixer thread
        STATE.call = (STATE.call[0] + 1 if STATE.call else 1, spawn_sound(critter, glimmer))
        for name in ("whoosh", "suck", "hum", "thud", "tock", "caught", "crack", "fling", "pop", "escape", "runaway"):
            sfx(name)  # the mixer thread only plays them
    except Exception:  # noqa: BLE001 (a call that can't be made is only quiet)
        log.debug("critter catch: no call for %s", critter.name, exc_info=True)
    for place in _places(settings):
        _say(settings, community.words(GLIMMER_SPAWN if glimmer else SPAWN, critter=critter.name,
                                       rarity=critter.rarity.title(), how=_how(settings, place)), place)
    return STATE.visit


def end(settings: dict[str, Any], now: float, status: str = "left", announce: bool = True) -> None:
    visit = STATE.visit
    if visit is None or visit.status != "wild":
        return
    visit.status, visit.ended = status, now
    if status == "left" and not visit.caught_by:
        _queue("run", now=now)
    plan(settings, now)
    if announce and status == "left" and not visit.caught_by:
        for place in _places(settings):
            _say(settings, community.words(LEFT, critter=visit.critter.name), place)


def throw(settings: dict[str, Any], key: str, name: str, jar: str, now: float, paid: bool,
          rng: random.Random | None = None) -> str:
    """One Jar: "caught", "missed" or "fled" when it was thrown, else why not ("none", "too late", "already",
    "cooldown")."""
    rng = rng or random
    visit = STATE.visit
    place = key.partition(":")[0] or "twitch"
    def say(text: str) -> None:  # (user 2026-12-08) answered in the chat it came from
        _say(settings, text, place)

    def said_after(start: float, result: str, *texts: str) -> None:  # once that throw has played out
        for text in texts:
            _say_later(settings, start + _move_length("throw", result), text, place)

    if visit is not None and (visit.status == "wild" and now >= visit.ends or visit.status == "left"
                              and visit.ended is not None and now - visit.ended < TOO_LATE_S):
        # (user 2026-12-19 "also if its thrown after the message or right as the message is sent") time's up: no
        # Jar is thrown and none plays, and the thrower is told it was too late (one already thrown plays out
        # first, then it runs)
        if visit.status == "wild" and not throw_playing(now):
            end(settings, now)
        if not paid:  # a paid Jar is refunded with the same reason (heard)
            say(community.words(TOO_LATE, name=name, critter=visit.critter.name))
        return "too late"
    if visit is None or visit.status != "wild":
        if not paid:
            say(community.words(NONE_HERE, name=name))
        return "none"
    critter = visit.critter
    if key in visit.keys:
        if not paid:
            say(community.words(ALREADY, name=name, critter=critter.name))
        return "already"
    keeper = JOURNAL.keepers.get(key) or {}
    have = _has(keeper.get("v", ""), critter.num) and (not visit.glimmer or _has(keeper.get("g", ""), critter.num))
    if have and not settings.get("catch_again", False):  # in their Field Journal already: said, not thrown
        if not paid:  # a paid Jar is refunded with the reason (heard)
            say(community.words(HAVE_IT, name=name, critter=critter.name, number=critter.number))
        return "have it"
    gap = number(settings, "chat_cooldown", 30, 0, 3600)
    last = visit.last_throw.get(key)
    if not paid and last is not None and now - last < gap:
        say(community.words(COOLDOWN, name=name, seconds=max(1, int(gap - (now - last) + 0.999))))
        return "cooldown"
    visit.last_throw[key] = now
    jar_name = JARS.get(jar, JARS["jar"])[0]
    visit.thrown_line = f"{name} throws a {jar_name}!"
    words = {"name": name, "critter": critter.name, "jar": jar_name}
    if rng.random() * 100 < chance(critter, jar, visit.glimmer, settings):
        count = JOURNAL.record(key, name, critter, visit.glimmer, time.time())
        visit.caught_by.append(name)
        visit.keys.add(key)
        visit.line, visit.line_until = f"{name} caught it!", now + RESULT_S
        said = CAUGHT_AGAIN if have else GLIMMER_CAUGHT if visit.glimmer else CAUGHT
        lines = [community.words(said, count=count, total=len(village()), **words)]
        if not have and not visit.entry_said and settings.get("journal_entry", True):  # new to their journal
            visit.entry_said = True
            lines.append(community.words(ENTRY, number=critter.number, critter=critter.name, entry=critter.entry))
        said_after(_queue("throw", jar, "caught", name, now=now), "caught", *lines)
        from sprigcast import chat_bot  # (user 2026-12-17) a catch also earns Chat Bot points, when Points are on

        chat_bot.reward(key, settings.get("chat_points", 25), name, "Critter Catch")
        # (Dew, build 18) a new key for build 18's new default: "first_only" was saved off in every older leaf
        if settings.get("first_catch_only", True):
            end(settings, now, "caught")
        return "caught"
    if rng.randrange(100) < FLEE[critter.rarity]:
        visit.line = f"It broke out of {name}'s {jar_name}!"
        start = _queue("throw", jar, "fled", name, now=now)
        end(settings, now, "fled")
        said_after(start, "fled", community.words(FLED, **words))
        return "fled"
    visit.line, visit.line_until = f"It broke out of {name}'s {jar_name}!", now + RESULT_S
    start = _queue("throw", jar, "missed", name, now=now)
    if settings.get("say_misses", False):
        said_after(start, "missed", community.words(MISSED, **words))
    return "missed"


def heard(event: StreamEvent, now: float | None = None) -> str | None:
    """A Jar reward redeemed: what the throw did (refunded unless thrown). None: not ours."""
    settings = dict(_SETTINGS)
    if not settings or event.platform not in ("twitch", "kick"):
        return None
    if event.kind in ("online", "offline"):
        if event.platform == "twitch":
            live(event.kind == "online", settings, time.monotonic() if now is None else now)
        return None
    if event.kind != "redeem" or not event.reward_id:
        return None
    own = KICK_REWARDS if event.platform == "kick" else REWARDS  # (user 2026-12-08) Kick throws by its rewards too
    jar = next((j for j, reward in own.items() if reward.id and reward.id == event.reward_id), None)
    if jar is None:
        return None
    if why := community.gated(event, KIND, own[jar]):
        return why
    name = event.user or "Someone"
    key = f"{event.platform}:{event.user_id or name.lower()}"
    result = throw(settings, key, name, jar, time.monotonic() if now is None else now, paid=True)
    thrown = result in ("caught", "missed", "fled")
    own[jar].settle(event.ref, thrown)
    if not thrown:
        reason = {"already": "you caught it already",
                  "too late": f"too late, {STATE.visit.critter.name if STATE.visit else 'it'} already wandered off",
                  "have it": f"{STATE.visit.critter.name if STATE.visit else 'it'} is already in your Field Journal"
                  }.get(result, "no critter is here right now")
        _say(settings, community.words(REFUNDED, name=name, jar=JARS[jar][0], reason=reason), event.platform)
    return result


def live(on: bool, settings: dict[str, Any], now: float) -> None:
    if on == STATE.live:
        return
    STATE.live = on
    if on:
        plan(settings, now)
    else:  # the stream ended: the critter slips away quietly, and nothing visits until you're back
        end(settings, now, "left", announce=False)
        STATE.next_at = None


def command(text: str, name: str, key: str, boss: bool, settings: dict[str, Any], now: float) -> str:
    """A chat line: what it did ("" for nothing)."""
    def say(text: str) -> None:  # (user 2026-12-08) answered in the chat it came from
        _say(settings, text, key.partition(":")[0] or "twitch")

    words = text.strip().split()
    word = "!" + str(settings.get("command") or "catch").strip().lstrip("!").lower()
    if not words or words[0].lower() != word:
        return ""
    sub = words[1].lower() if len(words) > 1 else ""
    if sub in ("journal", "dex"):  # the Critter Dex: what they've caught, by rarity
        keeper = JOURNAL.keepers.get(key) or {"v": "", "g": "", "month": 0}
        by = {r: f"{sum(_has(keeper.get('v', ''), c.num) for c in village() if c.rarity == r)}/"
                 f"{sum(c.rarity == r for c in village())}" for r in ("common", "uncommon", "rare", "guardian")}
        say(community.words(DEX, name=name, count=Journal.count(keeper), total=len(village()),
                                       glimmers=Journal.count(keeper, glimmers=True),
                                       month=int(keeper.get("month", 0)), **by))
        return "journal"
    if sub == "top":
        JOURNAL.turn_month(time.time())
        top = JOURNAL.top(3)
        say(community.words(TOP, top=", ".join(f"{k['name']} {k['month']}" for k in top)) if top
             else NO_CATCHES)
        return "top"
    if sub == "info":
        critter = find(" ".join(words[2:]))
        if critter is None:
            return ""
        if not _has((JOURNAL.keepers.get(key) or {}).get("v", ""), critter.num):
            say(community.words(NOT_CAUGHT, name=name, critter=critter.name))
            return "not caught"
        say(community.words(INFO, number=critter.number, critter=critter.name,
                                       rarity=critter.rarity.title(), type=critter.type, entry=critter.entry))
        return "info"
    if sub in ("spawn", "end", "pause", "resume"):
        if not boss:
            return ""
        return boss_command(sub, " ".join(words[2:]), settings, now)
    typed = settings.get("twitch_typed", False) if key.startswith("twitch:") else settings.get("chat_throws", True)
    if not typed:
        return ""
    return throw(settings, key, name, "jar", now, paid=False)



def boss_command(sub: str, rest: str, settings: dict[str, Any], now: float) -> str:
    if sub == "spawn":
        if STATE.visit is not None and STATE.visit.status == "wild":
            return ""
        spawn(settings, now, find(rest))
        return "spawn"
    if sub == "end":
        if STATE.visit is None or STATE.visit.status != "wild":
            return ""
        end(settings, now)
        return "end"
    if sub == "pause":
        STATE.paused = True
        return "pause"
    STATE.paused = False
    if STATE.next_at is None and STATE.live:
        plan(settings, now)
    return "resume"


def read_chat(settings: dict[str, Any], now: float) -> None:
    version = FEED.version
    if version == _SEEN[0]:
        return
    _SEEN[0], lines = FEED.snapshot()
    if _SEEN[1] is None:  # what chat said before it was added isn't a throw now
        _SEEN[1] = max((line.at for line in lines), default=0.0)
        return
    newest = _SEEN[1]
    for line in lines:
        if line.at <= _SEEN[1]:
            continue
        newest = max(newest, line.at)
        message = line.message
        if message.notice or getattr(message, "ignored", "") or message.platform not in ("twitch", "youtube") \
                or not message.text.startswith("!"):
            continue  # (user 2026-12-08) YouTube throws by chat; Twitch by its rewards (chat only if asked); Kick later
        key = f"{message.platform}:{message.user_id or message.user.lower()}"
        boss = bool({"moderator", "broadcaster"} & set(message.badges))
        command(message.text, message.user or "Someone", key, boss, settings, now)
    _SEEN[1] = newest


def tick(settings: dict[str, Any], now: float) -> None:
    """Once a second on the UI thread: live or not, visits coming and going, chat, the rewards, the card."""
    live(live_for_viewers() is not None and (_twitch_signed_in() or _youtube_chat()), settings, now)
    say_due(settings, now)
    visit = STATE.visit
    if visit is not None and visit.status == "wild" and now >= visit.ends and not throw_playing(now):
        end(settings, now)  # (user 2026-12-19) a Jar thrown just before time's up plays out before it runs off
    elif ((visit is None or visit.status != "wild") and STATE.live and not STATE.paused
          and STATE.next_at is not None and now >= STATE.next_at):
        spawn(settings, now)
    STATE.look = _look(settings)
    visit = STATE.visit
    if (visit is not None and visit.status == "wild" and STATE.next_call is not None and now >= STATE.next_call
            and not STATE.moves):  # it calls out now and then while it waits
        STATE.next_call = now + random.uniform(*CALL_EVERY)
        _queue("call", now=now)
        try:
            STATE.call = (STATE.call[0] + 1 if STATE.call else 1, call_of(visit.critter, visit.glimmer))
        except Exception:  # noqa: BLE001
            log.debug("critter catch: no call", exc_info=True)
    read_chat(settings, now)
    open_rewards(settings)
    STATE.card = card_now(settings, now)


def _twitch_signed_in() -> bool:
    """Critters visit only with Twitch signed in (Twitch only): QSettings, cheap enough for the one-second look."""
    from sprigcast.output import twitch_auth

    try:
        return bool(twitch_auth.remembered_login())
    except Exception:  # noqa: BLE001
        return False


def _youtube_chat() -> bool:
    """YouTube's live chat is being read (a YouTube stream is on): critters can be caught there."""
    try:
        from sprigcast import chat_bot

        return bool(chat_bot._channel("youtube"))
    except Exception:  # noqa: BLE001
        return False


def open_rewards(settings: dict[str, Any]) -> None:
    """The Jar rewards show on Twitch only while a critter is on screen (and while they're turned on); with no critter
    they're hidden, not just paused (user 2026-12-06). Twitch is told only when that changes: a visit start or end."""
    wild = STATE.visit is not None and STATE.visit.status == "wild"
    for jar, reward in [*REWARDS.items(), *((f"kick:{j}", r) for j, r in KICK_REWARDS.items())]:
        want = wild and bool(settings.get("kick_jars" if jar.startswith("kick:") else "jar_rewards", True))
        if reward.id and _OPEN.get(jar) != want:
            _OPEN[jar] = want
            reward.change(paused=False, enabled=want)


def card_now(settings: dict[str, Any], now: float) -> tuple:
    """What the stage shows now (user 2026-12-08 "the spawn like streambridge ... instead of a card"): the critter
    and its name plate, as (art, glimmer, plate name, chip, rarity, time left 0..1, here), or () for nothing.
    here: still wild (standing on the stage); a visit that ended stays while its last move plays."""
    visit = STATE.visit
    if visit is None:
        return ()
    critter = visit.critter
    name = f"{'Glimmer' if visit.glimmer else 'A wild'} {critter.name}"
    chip = f"{'Glimmer' if visit.glimmer else critter.rarity.title()} · {critter.type}"
    if visit.status == "wild":
        share = max(0.0, min(1.0, (visit.ends - now) / STAY_S[critter.rarity]))
        return critter.art, visit.glimmer, name, chip, critter.rarity, round(share, 2), True
    if moving(now):
        return critter.art, visit.glimmer, name, chip, critter.rarity, 0.0, False
    STATE.visit = None
    return ()


def _heard(event: StreamEvent) -> None:
    heard(event)


EVENTS.listen(_heard)


def look_now(api) -> None:
    settings = community.settings_of(api, KIND, CritterCatchSource.defaults)
    _SETTINGS.clear()
    if settings is None:
        return
    _SETTINGS.update(settings)
    if settings.get("jar_rewards", True):
        for jar, (jar_name, _bonus, cost, prompt) in JARS.items():
            first = REWARD_TITLE.format(jar=jar_name)
            title = _title(settings, jar)
            reward = REWARDS.get(jar)
            if reward is None:  # made once: each one made joins SprigCast's list of its own rewards for good
                reward = REWARDS[jar] = community.OwnReward(first, cost, prompt, key=f"critter_catch:{jar}")
            reward.manages_on = True  # shown only while a critter is out (Show In leaves it to Critter Catch)
            reward.ensure(title, int(number(settings, f"{jar}_cost", cost, 1, 1_000_000)),
                          picked=settings.get(f"{jar}_reward_id"))
    kick_reward = getattr(community, "KickReward", None)  # (Root PR 1367) Kick channel rewards
    if kick_reward is not None and settings.get("kick_jars", True):
        for jar, (jar_name, _bonus, cost, prompt) in JARS.items():
            first = REWARD_TITLE.format(jar=jar_name)
            title = _title(settings, jar)
            reward = KICK_REWARDS.get(jar)
            if reward is None:
                reward = KICK_REWARDS[jar] = kick_reward(first, cost, prompt, key=f"critter_catch:kick:{jar}")
            reward.manages_on = True
            reward.ensure(title, int(number(settings, f"{jar}_cost", cost, 1, 1_000_000)),
                          picked=settings.get(f"kick_{jar}_reward_id"))
    tick(settings, time.monotonic())


_TIMER = community.every(1000, look_now)


_PICTURES: dict[tuple[str, bool], Any] = {}


def _picture(art: str, glimmer: bool):
    """A critter's picture, read once (each frame of a move draws it again)."""
    from PySide6.QtGui import QImage

    if not art:
        return None
    key = (art, glimmer)
    if key not in _PICTURES:
        image = QImage(str(_assets() / f"{art}{'-glimmer' if glimmer else ''}.webp"))
        _PICTURES[key] = None if image.isNull() else image
        if len(_PICTURES) > 24:
            _PICTURES.pop(next(iter(_PICTURES)))
    return _PICTURES[key]


# The stage -----------------------------------------------------------------------------------------------------
# StreamBridge's Critter Catch overlay, moved here (user 2026-12-08 "with the same animation"): the critter walks in
# from the side with little hops and its name plate shows above it (name, rarity and type, a time-left bar). A
# throw: the Keeper's pill shows, the Jar arcs in turning twice, lands with a squash, its lid flips open, the critter
# swirls in, the lid shuts, the Jar wobbles, then "Caught!" (sparkles, the Jar flies home) or "Broke free!" (the lid
# pops off, the critter springs back out) or "It ran off!" (then it runs). Throws play one after another. No card.
# Box units: the stage is W x TALL (the leaf's size never changes), the critter ART square at the bottom right.

MOVE_FPS = 30
IDLE_FPS = 12  # breathing and blinking while nothing else moves: smooth enough, and light
WALK_S, LEAVE_S = 1.5, 0.9
BANNER_S = 2.6
FIELD_W = ART * 2.3  # the stage's width in use, from its right edge
WALK_FROM = FIELD_W / ART - 1.0  # in ART units left of its spot: the field's left edge, still inside the leaf
CHIP_INK = {"common": "#ffffff", "uncommon": "#9fe0a8", "rare": "#8fc6ff", "guardian": "#f2c94c", "glimmer": "#f2c94c"}
LOOKS = (("critter", "Just the Critter"), ("card", "Name and Timer"))

# Alive (user 2026-12-08 "i want it to feel alive", mockup "Critter Catch: Alive"): it breathes, blinks where its art
# has clear eyes (assets/critters/art.json, tools/critter_art/eyes.py), and now and then hops and calls out.
BREATH_S = 2.2
BLINK_EVERY_S, BLINK_S = 3.4, 0.16
CALL_S = 0.42
CALL_EVERY = (14.0, 26.0)  # seconds between its calls while it waits
SPAWN_S = 0.15 + 0.7 + 0.1  # Just the Critter: a puff, then it jumps out
LOOK_AROUND_S, SCURRY_S = 0.72, 0.9  # time's up: it looks around, then scurries off

# The Woven Basket (user 2026-12-08, picked over the Jar; "falls from the sky"): it falls from above and stops over the
# critter, a beam of light pulls the critter up inside, it drops over the spot and rocks three times. Caught: a click,
# stars, it settles and sits still a few seconds. Broke out: it struggles, then cracks to pieces or is thrown aside
# (a random pick each time), and only once it's gone does the critter grow back from small; a fled one then hops off.
FALL_S, BEAM_S, PULL_S, BEAM_OFF_S, DROP_S, SQUASH_S = 0.8, 0.22, 0.65, 0.32, 0.3, 0.24
ROCK_WAIT_S, ROCK_S, ROCKS = 0.32, 0.52, 3
PRE_S = FALL_S + BEAM_S + PULL_S + BEAM_OFF_S + DROP_S + SQUASH_S + ROCKS * (ROCK_WAIT_S + ROCK_S)  # 5.05 s
CAUGHT_WAIT_S, SETTLE_S, SIT_S, FADE_S, GROW_S = 0.25, 0.38, 2.8, 0.5, 0.65
CAUGHT_S = CAUGHT_WAIT_S + SETTLE_S + SIT_S + FADE_S + GROW_S
STRUGGLE_WAIT_S, STRUGGLE_S, BREAK_S, OUT_GAP_S, OUT_HOLD_S = 0.2, 0.6, 0.9, 0.15, 0.35
OUT_S = STRUGGLE_WAIT_S + STRUGGLE_S + BREAK_S + OUT_GAP_S + GROW_S + OUT_HOLD_S
HOPS, HOP_S = 4, 0.22
M = ART / 170  # the mockup's pixels (its critter is 170 px) in box units
BASKET_W = ART * 0.66
BASKET_H = BASKET_W * 62 / 66
BASKET_LOOK = {"jar": ("#c8924e", "#e0aa62", "#4fd88f"),  # wicker, rim, the little gem
               "honey": ("#d6a445", "#f2c46a", "#f4b13a"),
               "moon": ("#b58f6a", "#d9def0", "#a9d4ff")}


def _move_length(kind: str, result: str = "") -> float:
    look = STATE.look
    if kind == "spawn":
        return SPAWN_S if look == "critter" else WALK_S + 0.9
    if kind == "run":
        return LOOK_AROUND_S + SCURRY_S if look == "critter" else LEAVE_S
    if kind == "call":
        return CALL_S
    if result == "caught":
        return PRE_S + CAUGHT_S
    return PRE_S + OUT_S + (HOPS * HOP_S + 0.2 if result == "fled" else 0.0)


def _queue(kind: str, jar: str = "", result: str = "", keeper: str = "", now: float | None = None) -> float:
    """A move to play, and when it starts: a walk-in plays now; throws and the walk-off wait for the move before
    them. A throw that breaks out picks here whether the Basket cracks or is thrown aside, so every leaf shows the
    same."""
    now = time.monotonic() if now is None else now  # the caller's clock, so moves and visits keep one time
    flung = kind == "throw" and result != "caught" and random.random() < 0.5
    if kind == "spawn":
        STATE.moves = [(kind, now, jar, result, keeper, flung)]
        return now
    start = max(now, max((m[1] + _move_length(m[0], m[3]) for m in STATE.moves), default=now))
    STATE.moves = (STATE.moves + [(kind, start, jar, result, keeper, flung)])[-12:]
    return start


def throw_playing(now: float) -> bool:
    """A Jar thrown is still playing (or waiting its turn) on the stage. Time's up waits for it: !catch just before
    the end showed the critter running off in chat while the Jar still fell, then it ran (user 2026-12-19)."""
    return any(m[0] == "throw" and m[1] + _move_length(m[0], m[3]) > now for m in STATE.moves)


def moving(now: float | None = None) -> tuple:
    """The move being drawn now, as (kind, seconds into it, jar, result, Keeper, flung), or () when still."""
    t = time.monotonic() if now is None else now
    while STATE.moves and t - STATE.moves[0][1] >= _move_length(STATE.moves[0][0], STATE.moves[0][3]):
        STATE.moves.pop(0)
    if not STATE.moves or t < STATE.moves[0][1]:
        return ()
    kind, started, jar, result, keeper, *rest = STATE.moves[0]
    return kind, t - started, jar, result, keeper, bool(rest and rest[0])


def _peek(now: float) -> tuple:
    """The move playing now and when it started, without changing the list (the mixer thread's look)."""
    for move in list(STATE.moves):
        if move[1] <= now < move[1] + _move_length(move[0], move[3]):
            return move
    return ()


def _bezier(x1: float, y1: float, x2: float, y2: float):
    def at(x: float) -> float:
        x = max(0.0, min(1.0, x))
        lo, hi = 0.0, 1.0
        for _ in range(24):  # find the curve's t for this x, then its y
            mid = (lo + hi) / 2
            bx = 3 * (1 - mid) ** 2 * mid * x1 + 3 * (1 - mid) * mid ** 2 * x2 + mid ** 3
            lo, hi = (mid, hi) if bx < x else (lo, mid)
        t = (lo + hi) / 2
        return 3 * (1 - t) ** 2 * t * y1 + 3 * (1 - t) * t ** 2 * y2 + t ** 3
    return at


EASE = {"linear": lambda x: max(0.0, min(1.0, x)), "ease": _bezier(.25, .1, .25, 1), "in": _bezier(.42, 0, 1, 1),
        "out": _bezier(0, 0, .58, 1), "in-out": _bezier(.42, 0, .58, 1), "pop": _bezier(.3, 1.6, .6, 1),
        "spark": _bezier(.2, .7, .3, 1), "fall": _bezier(.3, .6, .4, 1), "drop": _bezier(.55, 0, 1, .45),
        "fling": _bezier(.3, .6, .5, 1), "shard": _bezier(.2, .6, .4, 1), "grow": _bezier(.3, 1.4, .5, 1)}


def _keys(frames: list, at: float, ease: str = "linear") -> tuple:
    """CSS keyframes: frames [(offset 0..1, (values...))], at 0..1; the easing runs between each pair."""
    at = max(0.0, min(1.0, at))
    for (a, va), (b, vb) in zip(frames, frames[1:]):
        if at <= b:
            k = EASE[ease]((at - a) / (b - a) if b > a else 1.0)
            return tuple(x + (y - x) * k for x, y in zip(va, vb))
    return frames[-1][1]


_ART: dict[str, dict] = {}


def art_info(art: str) -> dict:
    """A critter's eyes, ground shadow and top, as shares of its picture (assets/critters/art.json)."""
    if not _ART:
        try:
            _ART.update(json.loads((_assets() / "art.json").read_text()))
        except Exception:  # noqa: BLE001  (no file: no blinks, the art keeps its own shadow)
            _ART["-"] = {}
    return _ART.get(art) or {}


class _Pose:
    """Where everything is in one frame of the stage."""

    def __init__(self):
        self.critter = (0.0, 0.0, 1.0, 1.0, 0.0, 1.0)  # dx, dy, scale x, scale y, turn, opacity (about its feet)
        self.shown = True
        self.glow = 0.0  # the beam's light on the critter as it's pulled up
        self.shadow = 1.0
        self.shadow_dx = 0.0  # the shadow follows a critter that hops or runs off
        self.breath = 0.0  # 0..1
        self.blink = 0.0  # 0..1 lids closed
        self.plate = 1.0
        self.keeper = ""
        self.basket: tuple | None = None  # x, y (top left), turn, scale x, scale y, opacity, glow
        self.pieces: list = []  # broken Basket: (part 0..3, dx, dy, turn, opacity)
        self.bits: tuple | None = None  # wicker bits flying: (x, y, at 0..1)
        self.beam: tuple | None = None  # top y, bottom y, opacity
        self.motes: tuple | None = None  # (top y, ground y, seconds into the pull)
        self.puff: float = -1.0  # seconds into a puff of smoke at its feet
        self.banner: tuple | None = None  # big, small, colour, seconds into it
        self.sparks: list = []  # (x, y, at 0..1, spread, colours, count, seed)


def _spot(card: tuple) -> tuple[float, float, float, float]:
    """The critter's feet (x, ground y), its top and the Basket's hover top, in box units."""
    info = art_info(card[0])
    shadow = info.get("shadow") or ()
    ground = TALL - ART + ART * ((shadow[1] + shadow[3]) / 2 if shadow else 0.93)
    top = TALL - ART + ART * float(info.get("top", 0.1))
    return W - ART / 2, ground, top, max(4.0, top - BASKET_H - ART * 0.07)


def _alive(pose: _Pose, card: tuple, now: float) -> None:
    """Breathing all the time; a blink every few seconds where its art has eyes."""
    import math

    pose.breath = (1 - math.cos(math.tau * (now % BREATH_S) / BREATH_S)) / 2
    if art_info(card[0]).get("eyes"):
        # a little uneven, as a real blink is: the gap moves a bit each time, the same on every leaf
        cycle = int(now // BLINK_EVERY_S)
        start = random.Random(cycle).uniform(0, BLINK_EVERY_S - BLINK_S)
        k = (now - cycle * BLINK_EVERY_S - start) / BLINK_S
        pose.blink = math.sin(math.pi * k) if 0 <= k <= 1 else 0.0


def _pose(card: tuple, move: tuple, look: str = "critter", now: float = 0.0) -> _Pose:
    pose = _Pose()
    here = card[6] if len(card) > 6 else True
    pose.shown = here
    pose.plate = 1.0 if here and look == "card" else 0.0
    pose.shadow = 1.0 if here else 0.0
    _alive(pose, card, now)
    if not move:
        return pose
    kind, at, jar, result, keeper = move[:5]
    flung = bool(move[5]) if len(move) > 5 else False
    cx, cy = W - ART / 2, TALL - ART / 2  # the critter's middle
    if kind == "call":  # a little hop as it calls out
        dy, sx, sy = _keys([(0, (0, 1, 1)), (0.33, (-18 * M, 0.95, 1.06)), (0.66, (0, 1.06, 0.94)), (1, (0, 1, 1))],
                           at / CALL_S, "ease")
        pose.critter = (0.0, dy, sx, sy, 0.0, 1.0)
        return pose
    if kind == "spawn" and look == "critter":  # a puff, then it jumps out and lands with a squash
        pose.plate = 0.0
        pose.puff = at
        t = at - 0.15
        if t < 0:
            pose.shown, pose.shadow = False, 0.0
            return pose
        dy, sx, sy = _keys([(0, (30 * M, 0.2, 0.2)), (0.5, (-70 * M, 0.9, 1.12)), (0.85, (0, 1.15, 0.82)),
                            (1, (0, 1, 1))], t / 0.7, "out")
        pose.shown, pose.shadow, pose.critter = True, min(1.0, t / 0.2), (0.0, dy, sx, sy, 0.0, 1.0)
        if card[1]:  # a Glimmer twinkles as it lands
            pose.sparks.append((cx, cy - ART * 0.1, t / 0.9, ART * 0.7, ("#fff3b0", "#ffd36e", "#ffffff"), 14, 3))
        return pose
    if kind == "spawn":  # Name and Timer: it fades in on the left and hops over to its spot, then its plate shows
        # (Dew 2026-12-08: walking in from past the right edge cut it off at the leaf's edge, so it stays inside.)
        k = at / WALK_S
        frames = [(0.0, (-WALK_FROM, 0.0))] + [(i / 6, (-WALK_FROM + i * WALK_FROM / 6, -0.08 if i % 2 else 0.0))
                                                 for i in range(1, 6)] + [(1.0, (0.0, 0.0))]
        x, y = _keys(frames, k)
        pose.critter = (x * ART, y * ART, 1.0, 1.0, 0.0, min(1.0, k / 0.25))
        pose.shown, pose.shadow = True, 1.0 if at >= WALK_S else 0.0
        pose.plate = 0.0 if at < WALK_S else min(1.0, (at - WALK_S) / 0.3)
        if card[1] and at >= WALK_S:  # a Glimmer twinkles as it arrives
            pose.sparks.append((cx, cy - ART * 0.1, (at - WALK_S) / 0.9, ART * 0.7,
                                ("#fff3b0", "#ffd36e", "#ffffff"), 14, 3))
        return pose
    if kind == "run" and look == "critter":  # time's up: it looks around, then scurries off and fades
        pose.plate, pose.shown = 0.0, True
        if at < LOOK_AROUND_S:
            side = (-1, 1, -1)[min(2, int(at / (LOOK_AROUND_S / 3)))]
            pose.critter = (0.0, 0.0, float(side), 1.0, 0.0, 1.0)
            return pose
        k = (at - LOOK_AROUND_S) / SCURRY_S
        x = _keys([(0, (0.0,)), (1, (-WALK_FROM * ART,))], k, "in")[0]
        pose.critter = (x, -abs(((k * 6) % 1) - 0.5) * 16 * M, 1.0, 1.0, 0.0, max(0.0, min(1.0, (1 - k) / 0.4)))
        pose.shadow, pose.shadow_dx = max(0.0, min(1.0, (1 - k) / 0.4)), x
        return pose
    if kind == "run":  # Name and Timer: a little hop back, then off to the left, fading before the stage ends
        k = at / LEAVE_S
        x, y = _keys([(0.0, (0.0, 0.0)), (0.2, (0.2, -0.06)), (1.0, (-WALK_FROM, 0.0))], k, "in")
        pose.critter = (x * ART, y * ART, 1.0, 1.0, 0.0, max(0.0, min(1.0, (1 - k) / 0.4)))
        pose.shown, pose.plate = True, 0.0
        pose.shadow, pose.shadow_dx = max(0.0, min(1.0, (1 - k) / 0.4)), x * ART
        return pose
    _basket_pose(pose, card, at, jar, result, keeper, flung, look)
    return pose


def _basket_pose(pose: _Pose, card: tuple, at: float, jar: str, result: str, keeper: str, flung: bool,
                 look: str) -> None:
    """One frame of a Basket throw (see the Woven Basket note above)."""
    cx, ground, _top, hover = _spot(card)
    here = card[6] if len(card) > 6 else True
    glimmer = bool(card[1])
    left = cx - BASKET_W / 2
    sat = ground - BASKET_H  # its top once it's down over the critter
    pose.shown, pose.plate, pose.shadow = True, 1.0 if look == "card" else 0.0, 1.0
    pose.keeper = (keeper or JARS.get(jar, JARS["jar"])[0]) if look == "card" else ""

    def basket(y: float, turn: float = 0.0, sx: float = 1.0, sy: float = 1.0, op: float = 1.0, glow: float = 0.0,
               dx: float = 0.0) -> None:
        pose.basket = (left + dx, y, turn, sx, sy, op, glow)

    t = at
    if look == "card":  # the plate makes room for the Basket
        pose.plate = max(0.0, 1 - t / 0.3)
    if t < FALL_S:  # falls from the sky straight above it, sways a little, stops
        y, turn = _keys([(0, (-BASKET_H - 30, -6)), (0.7, (hover + 14 * M, 4)), (0.85, (hover - 6 * M, -2)),
                         (1, (hover, 0))], t / FALL_S, "fall")
        basket(y, turn)
        return
    t -= FALL_S
    bob = -6 * M * (1 - abs(((t / 0.6) % 1) * 2 - 1))  # a gentle bob while the beam is on
    beam_top = hover + BASKET_H - 10 * M
    if t < BEAM_S + PULL_S + BEAM_OFF_S:
        basket(hover + bob)
        if t < BEAM_S:
            pose.beam = (beam_top, ground, t / BEAM_S)
            return
        t2 = t - BEAM_S
        if t2 < PULL_S:  # the critter lights up and is pulled up into it
            k = t2 / PULL_S
            mouth = beam_top - (ground - ART * 0.3)
            dy, sx, sy, glow, op = _keys([(0, (0, 1, 1, 0, 1)), (0.35, (-10 * M, 0.8, 1.1, 0.75, 1)),
                                          (1, (mouth, 0.08, 0.2, 1.0, 0.6))], k, "in")
            pose.critter, pose.glow = (0.0, dy, sx, sy, 0.0, op), glow
            pose.beam, pose.motes = (beam_top, ground, 1.0), (beam_top, ground, t2)
            return
        t3 = t2 - PULL_S
        pose.shown, pose.plate, pose.shadow = False, 0.0, 0.5
        pose.beam = (beam_top, ground, max(0.0, 1 - t3 / 0.2))
        basket(hover + bob, glow=max(0.0, 1 - abs(t3 - 0.1) / 0.2))
        return
    t -= BEAM_S + PULL_S + BEAM_OFF_S
    pose.shown, pose.plate = False, 0.0
    if t < DROP_S:  # falls down over the spot
        pose.shadow = 0.5
        basket(_keys([(0, (hover,)), (1, (sat,))], t / DROP_S, "drop")[0])
        return
    t -= DROP_S
    if t < SQUASH_S:  # lands with a thud and a squash
        sx, sy = _keys([(0, (1.12, 0.86)), (0.5, (0.96, 1.04)), (1, (1, 1))], t / SQUASH_S, "ease")
        basket(sat, sx=sx, sy=sy)
        return
    t -= SQUASH_S
    each = ROCK_WAIT_S + ROCK_S
    if t < ROCKS * each:  # rocks side to side, bigger each time
        n, w = divmod(t, each)
        r = 10 + 5 * int(n)
        turn = _keys([(0, (0,)), (0.33, (-r,)), (0.66, (r * 0.85,)), (1, (0,))], (w - ROCK_WAIT_S) / ROCK_S,
                     "in-out")[0] if w >= ROCK_WAIT_S else 0.0
        basket(sat, turn)
        return
    t -= ROCKS * each
    name = next((c.name for c in village() if c.art == card[0]), "")
    if result == "caught":
        if t < CAUGHT_WAIT_S:
            basket(sat)
            return
        t -= CAUGHT_WAIT_S
        if look == "card":
            pose.banner = ("Caught!", f"{keeper} · {name}" if keeper else name, "#f2c94c" if glimmer else "#b6e37a",
                           t)
        pose.sparks.append((cx, ground - BASKET_H * 0.55, t / 0.9, ART * 0.6,
                            ("#fff3b0", "#ffd36e", "#ffffff", "#f2c94c") if glimmer else ("#ffe27a", "#ffffff"),
                            20 if glimmer else 12, 17))
        if t < SETTLE_S:  # settles: one soft squash
            sx, sy = _keys([(0, (1, 1)), (0.5, (1.05, 0.95)), (1, (1, 1))], t / SETTLE_S, "out")
            basket(sat, sx=sx, sy=sy)
            return
        t -= SETTLE_S
        if t < SIT_S:  # sits still, glowing softly twice
            import math

            basket(sat, glow=0.6 * (1 - math.cos(math.tau * (t % 1.4) / 1.4)) / 2)
            return
        t -= SIT_S
        if t < FADE_S:
            basket(sat, op=1 - t / FADE_S)
            pose.keeper = ""
            return
        t -= FADE_S
        pose.keeper = ""
        if here:  # still wild: it grows back for the next Keeper
            _grow(pose, t, look)
        else:
            pose.shadow = 0.0
        return
    # It breaks out: a struggle, then the Basket cracks or is thrown aside; once it's gone the critter grows back
    if t < STRUGGLE_WAIT_S:
        basket(sat)
        return
    t -= STRUGGLE_WAIT_S
    if t < STRUGGLE_S:
        i, w = divmod(t, STRUGGLE_S / 3)
        dy, turn = _keys([(0, (0, 0)), (0.5, (-(8 + 4 * i) * M, -9 if int(i) % 2 == 0 else 9)), (1, (0, 0))],
                         w / (STRUGGLE_S / 3), "ease")
        basket(sat + dy, turn)
        return
    t -= STRUGGLE_S
    if t < BREAK_S:
        k = t / BREAK_S
        if flung:  # thrown aside, spinning off to the left
            dx, dy, turn, s = _keys([(0, (0, 0, 0, 1)), (0.35, (-60 * M, -120 * M, -200, 1)),
                                     (1, (-(cx + 200 * M), -40 * M, -620, 0.7))], k, "fling")
            basket(sat + dy, turn, s, s, op=min(1.0, (1 - k) / 0.3), dx=dx)
        else:  # cracks into four pieces with wicker bits flying
            for part, (sx, sy) in enumerate(((-1, -1), (1, -1), (-1, 1), (1, 1))):
                lift = 90 + 40 * random.Random(part + 7).random()
                reach = sx * (1.0 if sx < 0 else 0.45)  # it sits at the stage's right edge: keep pieces inside
                dx, dy, turn, op = _keys([(0, (0, 0, 0, 1)), (0.4, (reach * 70 * M, -lift * M, sx * 40, 1)),
                                          (1, (reach * 150 * M, 30 * M, sx * 120, 0))], k, "shard")
                pose.pieces.append((part, left + dx, sat + dy, turn, op))
            pose.bits = (cx, ground - BASKET_H / 2, min(1.0, t / 0.65))
        pose.keeper = "" if k > 0.5 else pose.keeper
        return
    t -= BREAK_S
    pose.keeper = ""
    if look == "card":
        pose.banner = ("It ran off!" if result == "fled" else "Broke free!",
                       f"{name} · {keeper}" if keeper and result != "fled" else name, "#ffd2c8", t)
    if t < OUT_GAP_S:
        return
    t -= OUT_GAP_S
    if t < GROW_S + OUT_HOLD_S or result != "fled":
        pose.puff = t
        _grow(pose, t, look if result != "fled" else "critter")  # a fled one's plate stays away
        return
    t -= GROW_S + OUT_HOLD_S
    pose.plate = 0.0
    hop, w = divmod(t, HOP_S)  # hops off to the left, fading over the last two
    hop = min(hop, HOPS - 1)
    k = min(1.0, w / HOP_S) if t < HOPS * HOP_S else 1.0
    x = -(hop + k) * 120 * M
    y = -40 * M * (1 - abs(k * 2 - 1)) if t < HOPS * HOP_S else 0.0
    op = max(0.0, min(1.0, (HOPS - (hop + k)) / 2))
    pose.critter = (x, y, 1.0, 1.0, 0.0, op)
    pose.shadow, pose.shadow_dx = op, x
    pose.shown = op > 0


def _grow(pose: _Pose, t: float, look: str) -> None:
    """The critter shows again, growing from small to its full size."""
    s, op = _keys([(0, (0.08, 0.2)), (0.7, (1.12, 1)), (1, (1, 1))], t / GROW_S, "grow")
    sy = _keys([(0, (0.08,)), (0.7, (0.92,)), (1, (1,))], t / GROW_S, "grow")[0]
    pose.shown, pose.critter, pose.shadow = True, (0.0, 0.0, s, sy, 0.0, op), min(1.0, op)
    pose.plate = (0.0 if t < GROW_S else min(1.0, (t - GROW_S) / 0.3)) if look == "card" else 0.0


def _keeper_spot(keeper: str) -> tuple[float, float]:
    """The Keeper pill's middle (bottom left of the stage)."""
    return W - FIELD_W + _keeper_width(keeper) / 2, TALL - ART * 0.06 - _KEEPER_H / 2


_KEEPER_H = ART * 0.065 * 1.5 + 12


def _font(px: float, weight: int, spacing: float = 0.0):
    from PySide6.QtGui import QFont

    f = QFont()
    f.setFamilies(["Inter", "Nunito", "Segoe UI", "sans-serif"])
    f.setPixelSize(max(1, round(px)))
    f.setWeight(QFont.Weight(weight))
    if spacing:
        f.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, px * spacing)
    return f


def _keeper_width(keeper: str) -> float:
    from PySide6.QtGui import QFontMetricsF

    return min(ART * 1.1, QFontMetricsF(_font(ART * 0.065, 800)).horizontalAdvance(keeper) + 28)


def _shadowed(p, x: float, base: float, text: str, font, colour: str, drop: float) -> None:
    """Words with StreamBridge's dark drop under them (text-shadow 0 2px 0 #0b120d)."""
    from PySide6.QtCore import QPointF
    from PySide6.QtGui import QColor

    p.setFont(font)
    p.setPen(QColor("#0b120d"))
    p.drawText(QPointF(x, base + drop), text)
    p.setPen(QColor(colour))
    p.drawText(QPointF(x, base), text)


def _star(p, cx: float, cy: float, size: float, turn: float, colour: str, alpha: float) -> None:
    from PySide6.QtCore import QPointF, Qt
    from PySide6.QtGui import QColor, QPolygonF

    shade = QColor(colour)
    shade.setAlphaF(max(0.0, min(1.0, alpha)))
    pts = ((50, 0), (62, 38), (100, 50), (62, 62), (50, 100), (38, 62), (0, 50), (38, 38))
    p.save()
    p.translate(cx, cy)
    p.rotate(turn)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(shade)
    p.drawPolygon(QPolygonF([QPointF((a - 50) / 100 * size, (b - 50) / 100 * size) for a, b in pts]))
    p.restore()


def _sparkles(p, spark: tuple) -> None:
    """StreamBridge's sparkles: little four-point stars flying out from a spot and fading (the same every frame)."""
    import math

    x, y, at, spread, colours, count, seed = spark
    if not 0 <= at < 1.2:
        return
    rng = random.Random(seed)
    for i in range(count):
        angle = rng.random() * math.tau
        reach = spread * (0.4 + rng.random() * 0.6)
        grow, turn, life = 0.7 + rng.random(), rng.random() * 180, (700 + rng.random() * 500) / 1000
        k = at / life
        if k >= 1:
            continue
        e = EASE["spark"](k)
        _star(p, x + math.cos(angle) * reach * e, y + math.sin(angle) * reach * e, ART * 0.045 * (0.2 + (grow - 0.2) * e),
              turn * e, colours[i % len(colours)], 1 - e)


_BASKET: dict[str, Any] = {}


def _basket_paths():
    """The Woven Basket (the mockup's 74 x 88 drawing): its body, the weave and the rim."""
    from PySide6.QtCore import QPointF
    from PySide6.QtGui import QPainterPath

    if not _BASKET:
        body = QPainterPath()
        body.moveTo(6, 32)
        body.lineTo(68, 32)
        body.lineTo(60, 84)
        body.quadTo(QPointF(37, 90), QPointF(14, 84))
        body.closeSubpath()
        weave = QPainterPath()
        for y in (44, 56, 68):
            inset = 2 + (y - 44) / 6
            weave.moveTo(6 + inset, y)
            weave.quadTo(QPointF(37, y + 6), QPointF(68 - inset, y))
        for x0, x1, y1 in ((22, 20, 84), (37, 37, 88), (52, 54, 84)):
            weave.moveTo(x0, 34)
            weave.lineTo(x1, y1)
        _BASKET.update(body=body, weave=weave)
    return _BASKET["body"], _BASKET["weave"]


def _draw_basket(p, jar: str, x: float, y: float, turn: float = 0.0, sx: float = 1.0, sy: float = 1.0,
                 op: float = 1.0, glow: float = 0.0, part: int | None = None) -> None:
    """The Basket, opening down, its top left at (x, y); it turns and squashes about its bottom middle. part 0..3:
    only that quarter (a piece of a broken Basket)."""
    from PySide6.QtCore import QPointF, QRectF, Qt
    from PySide6.QtGui import QColor, QPen

    wicker, rim, gem = BASKET_LOOK.get(jar, BASKET_LOOK["jar"])
    body, weave = _basket_paths()
    k = BASKET_W / 66
    p.save()
    p.setOpacity(max(0.0, min(1.0, op)))
    p.translate(x + BASKET_W / 2, y + BASKET_H)
    p.rotate(turn if part is None else 0.0)
    p.scale(sx, sy)
    p.translate(-BASKET_W / 2, -BASKET_H)
    p.scale(k, k)
    p.translate(-4, -26)  # the drawing's own box: x 4..70, y 26..88
    if part is not None:  # a piece turns about its own middle
        piece = QRectF(4 + 33 * (part % 2), 26 + 31 * (part // 2), 33, 31)
        p.translate(piece.center())
        p.rotate(turn)
        p.translate(-piece.center())
        p.setClipRect(piece)
    p.translate(37, 72)  # (the mockup's translate(0, 28) rotate(180 37 44): opening down, never turned over)
    p.rotate(180)
    p.translate(-37, -44)
    if glow > 0:
        halo = QColor("#ffe27a")
        halo.setAlphaF(0.55 * min(1.0, glow))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(halo)
        p.drawEllipse(QPointF(37, 58), 40, 36)
    edge = QColor("#6e4422")
    pen = QPen(edge, 2.5)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    p.setPen(pen)
    p.setBrush(QColor(wicker))
    p.drawPath(body)
    line = QPen(QColor("#8a5a2b"), 2.2)
    line.setCapStyle(Qt.PenCapStyle.RoundCap)
    p.setPen(line)
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawPath(weave)
    p.setPen(QPen(edge, 2))
    p.setBrush(QColor(rim))
    p.drawRoundedRect(QRectF(4, 28, 66, 8), 4, 4)
    shine = QColor(gem)
    shine.setAlphaF(0.45)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(shine)
    p.drawEllipse(QPointF(58, 52), 6, 6)
    p.restore()


def _draw_beam(p, cx: float, top: float, bottom: float, op: float) -> None:
    from PySide6.QtCore import QPointF, Qt
    from PySide6.QtGui import QColor, QLinearGradient, QPolygonF

    if op <= 0.01:
        return
    wide = 230 * M
    g = QLinearGradient(0, top, 0, bottom)
    for at, colour, alpha in ((0, "#fff4c4", 0.93), (0.7, "#ffe27a", 0.33), (1, "#ffe27a", 0.0)):
        c = QColor(colour)
        c.setAlphaF(alpha)
        g.setColorAt(at, c)
    p.save()
    p.setOpacity(min(1.0, op))
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(g)
    p.drawPolygon(QPolygonF([QPointF(cx - wide * 0.12, top), QPointF(cx + wide * 0.12, top),
                             QPointF(cx + wide / 2, bottom), QPointF(cx - wide / 2, bottom)]))
    p.restore()


def _draw_motes(p, cx: float, motes: tuple) -> None:
    """Little lights rising up the beam with the critter."""
    from PySide6.QtCore import QPointF, Qt
    from PySide6.QtGui import QColor

    top, ground, t = motes
    p.save()
    p.setPen(Qt.PenStyle.NoPen)
    for i in range(10):
        k = (t - i * 0.045) / 0.7
        if not 0 <= k < 1:
            continue
        off = (random.Random(i + 31).random() - 0.5) * 150 * M
        e = EASE["in"](k)
        x = cx + off * (1 - e)
        y = ground - 10 * M + (top - ground + 10 * M) * e
        c = QColor("#fff6cf")
        c.setAlphaF(k / 0.3 if k < 0.3 else max(0.0, (1 - k) / 0.7))
        p.setBrush(c)
        r = 4 * M * (1 - 0.6 * e)
        p.drawEllipse(QPointF(x, y), r, r)
    p.restore()


def _draw_puff(p, cx: float, ground: float, t: float) -> None:
    """A puff of smoke at its feet (a spawn, or as it grows back out)."""
    from PySide6.QtCore import QPointF, Qt
    from PySide6.QtGui import QColor

    if not 0 <= t < 0.9:
        return
    p.save()
    p.setPen(Qt.PenStyle.NoPen)
    for i in range(6):
        k = (t - i * 0.03) / 0.75
        if not 0 <= k < 1:
            continue
        e = EASE["out"](k)
        c = QColor("#e9f3ee")
        c.setAlphaF(0.8 * (1 - k))
        p.setBrush(c)
        r = 25 * M * (0.3 + 1.2 * e)
        p.drawEllipse(QPointF(cx - 75 * M + i * 28 * M + 25 * M * 0.3, ground - r * 0.6 - 24 * M * e), r, r)
    p.restore()


def _draw_bits(p, bits: tuple) -> None:
    """Wicker bits flying out of a cracked Basket."""
    import math

    from PySide6.QtCore import QRectF, Qt
    from PySide6.QtGui import QColor

    x, y, k = bits
    if not 0 <= k < 1:
        return
    p.save()
    p.setPen(Qt.PenStyle.NoPen)
    for i in range(8):
        rng = random.Random(i + 53)
        a = rng.random() * math.tau
        e = EASE["out"](k)
        p.save()
        p.translate(x + math.cos(a) * 110 * M * e, y + (math.sin(a) * 70 - 30) * M * e)
        p.rotate(rng.random() * 360 * e)
        c = QColor("#c8924e")
        c.setAlphaF(1 - k)
        p.setBrush(c)
        p.drawRoundedRect(QRectF(-5 * M, -1.5 * M, 10 * M, 3 * M), 1.5 * M, 1.5 * M)
        p.restore()
    p.restore()


_BODIES: dict[tuple, Any] = {}


def _body(art: str, glimmer: bool, light: bool = False):
    """The critter's picture with its own ground shadow taken out (the stage draws one that stays on the ground);
    light: its white shape, for the beam's glow."""
    from PySide6.QtGui import QImage

    key = (art, glimmer, light)
    if key in _BODIES:
        return _BODIES[key]
    picture = _picture(art, glimmer)
    if picture is None:
        return None
    image = picture.convertToFormat(QImage.Format.Format_ARGB32)
    shadow = art_info(art).get("shadow")
    w, h = image.width(), image.height()
    pixels = np.frombuffer(image.bits(), np.uint8).reshape(h, image.bytesPerLine())[:, : w * 4].reshape(h, w, 4)
    pixels = pixels.copy()
    if shadow:  # BGRA: soft dark pixels in the shadow's rows
        y0, y1 = int(shadow[1] * h) - 1, int(shadow[3] * h) + 2
        rows = pixels[max(0, y0):min(h, y1)]
        lum = rows[..., 2] * 0.299 + rows[..., 1] * 0.587 + rows[..., 0] * 0.114
        rows[(rows[..., 3] < 170) & (lum < 60)] = 0
    if light:
        pixels[..., :3] = 255
    out = QImage(pixels.data, w, h, w * 4, QImage.Format.Format_ARGB32).copy()
    _BODIES[key] = out
    if len(_BODIES) > 24:
        _BODIES.pop(next(iter(_BODIES)))
    return out


def _look(settings: dict[str, Any]) -> str:
    return "card" if settings.get("look") == "card" else "critter"


def paint(card: tuple, settings: dict[str, Any], detail: float = 1.0, move: tuple = (), now: float = 0.0):
    """The stage, W x TALL box units: the critter (and in Name and Timer its name plate), one frame of a move
    (moving()), breathing and blinking at `now`."""
    from PySide6.QtCore import QPointF, QRectF, Qt
    from PySide6.QtGui import QColor, QFontMetricsF, QPen, QRadialGradient

    image, p = painted.canvas(W, TALL, detail)
    if not card:
        p.end()
        return image
    art, glimmer, name, chip, rarity, share = card[:6]
    look = _look(settings)
    pose = _pose(card, move, look, now)
    cx, ground, _top, _hover = _spot(card)
    ax, ay = W - ART, TALL - ART
    info = art_info(art)
    # The name plate above the critter (Name and Timer): its name, a chip (rarity and type), the time left
    if pose.plate > 0.01:
        p.save()
        p.setOpacity(pose.plate)
        mid = W - ART / 2
        name_font, chip_font = _font(ART * 0.09, 900), _font(ART * 0.05, 800, 0.06)
        nm, cm = QFontMetricsF(name_font), QFontMetricsF(chip_font)
        gap = ART * 0.022
        bar_h = max(5.0, ART * 0.022)
        chip_text = chip.upper()
        chip_h = cm.height() + 4
        bottom = TALL - ART * 0.98
        bar_top = bottom - bar_h
        chip_top = bar_top - gap - chip_h
        name_base = chip_top - gap - nm.descent()
        _shadowed(p, mid - nm.horizontalAdvance(name) / 2, name_base, name, name_font, "#ffffff", 2)
        cw = cm.horizontalAdvance(chip_text) + 22
        box = QRectF(mid - cw / 2, chip_top, cw, chip_h)
        p.setPen(QPen(QColor(255, 255, 255, 46), 1))
        p.setBrush(QColor(10, 18, 13, 209))
        p.drawRoundedRect(box, chip_h / 2, chip_h / 2)
        p.setFont(chip_font)
        p.setPen(QColor(CHIP_INK.get("glimmer" if glimmer else rarity, "#ffffff")))
        p.drawText(box, Qt.AlignmentFlag.AlignCenter, chip_text)
        bw = ART * 0.72
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(0, 0, 0, 115))
        p.drawRoundedRect(QRectF(mid - bw / 2, bar_top, bw, bar_h), bar_h / 2, bar_h / 2)
        if share > 0:
            p.setBrush(QColor("#b6e37a"))
            p.drawRoundedRect(QRectF(mid - bw / 2, bar_top, bw * share, bar_h), bar_h / 2, bar_h / 2)
        p.restore()
    # The Keeper's pill, bottom left, while their Basket is out (Name and Timer)
    if pose.keeper:
        font = _font(ART * 0.065, 800)
        m = QFontMetricsF(font)
        kw = _keeper_width(pose.keeper)
        least = font.pixelSize() * 0.7  # a long name gets smaller before it's ever cut (user 2026-12-11)
        while m.horizontalAdvance(pose.keeper) > kw - 28 and font.pixelSize() > least:
            font.setPixelSize(font.pixelSize() - 1)
            m = QFontMetricsF(font)
        box = QRectF(W - FIELD_W, TALL - ART * 0.06 - _KEEPER_H, kw, _KEEPER_H)
        p.setPen(QPen(QColor(255, 255, 255, 46), 1))
        p.setBrush(QColor(10, 18, 13, 209))
        p.drawRoundedRect(box, _KEEPER_H / 2, _KEEPER_H / 2)
        p.setFont(font)
        p.setPen(QColor("#ffffff"))
        p.drawText(QPointF(box.left() + 14, box.center().y() + m.capHeight() / 2),
                   m.elidedText(pose.keeper, Qt.TextElideMode.ElideRight, kw - 28))
    shadow = info.get("shadow")
    if shadow and pose.shadow > 0.01:  # one shadow, on the ground: it stays there while the critter jumps
        p.save()
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(0, 0, 0, round(71 * min(1.0, pose.shadow))))
        p.drawEllipse(QRectF(ax + pose.shadow_dx + ART * shadow[0], ay + ART * shadow[1], ART * (shadow[2] - shadow[0]),
                             ART * (shadow[3] - shadow[1])))
        p.restore()
    if pose.beam is not None:
        _draw_beam(p, cx, pose.beam[0], pose.beam[1], pose.beam[2])
    if pose.puff >= 0:
        _draw_puff(p, cx, ground, pose.puff)
    # The critter, about its feet: breathing, blinking, lit by the beam
    picture = _body(art, glimmer) if shadow else _picture(art, glimmer)
    if pose.shown and picture is not None:
        dx, dy, sx, sy, turn, op = pose.critter
        feet = ground - ay if shadow else ART * 0.88
        breath = 0.035 * pose.breath
        if op > 0.01 and abs(sx) > 0.01:
            p.save()
            p.setOpacity(min(1.0, op))
            p.translate(cx + dx, ay + feet + dy)
            p.rotate(turn)
            p.scale(sx * (1 + breath), sy * (1 - breath))
            box = QRectF(-ART / 2, -feet, ART, ART)
            if glimmer:  # a soft golden glow behind a Glimmer
                g = QRadialGradient(QPointF(0, ART / 2 - feet), ART * 0.45)
                g.setColorAt(0, QColor(255, 240, 180, 90))
                g.setColorAt(1, QColor(255, 240, 180, 0))
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(g)
                p.drawEllipse(QPointF(0, ART / 2 - feet), ART * 0.45, ART * 0.45)
            p.drawImage(box, picture, QRectF(0, 0, picture.width(), picture.height()))
            if pose.blink > 0.02:  # lids come down over each eye, in the skin colour just above it
                for ex, ey, rx, ry, lid in info.get("eyes") or ():
                    eye = QRectF(box.left() + ART * (ex - rx * 1.3), box.top() + ART * (ey - ry * 1.3),
                                 ART * rx * 2.6, ART * ry * 2.6)
                    p.save()
                    p.setClipRect(QRectF(eye.left(), eye.top(), eye.width(), eye.height() * pose.blink))
                    p.setPen(Qt.PenStyle.NoPen)
                    p.setBrush(QColor(lid))
                    p.drawEllipse(eye)
                    p.restore()
            if pose.glow > 0.01:
                light = _body(art, glimmer, light=True)
                if light is not None:
                    p.setOpacity(min(1.0, op) * pose.glow)
                    p.drawImage(box, light, QRectF(0, 0, light.width(), light.height()))
            p.restore()
    if pose.motes is not None:
        _draw_motes(p, cx, pose.motes)
    jar = move[2] if move else "jar"
    if pose.basket is not None:
        _draw_basket(p, jar, *pose.basket)
    for part, x, y, turn, op in pose.pieces:
        _draw_basket(p, jar, x, y, turn, op=op, part=part)
    if pose.bits is not None:
        _draw_bits(p, pose.bits)
    for spark in pose.sparks:
        _sparkles(p, spark)
    if pose.banner is not None:  # "Caught!" over the stage: pops in, holds, rises away
        big, small, colour, t = pose.banner
        k = t / BANNER_S
        if 0 <= k < 1:
            s, op, rise = _keys([(0, (0.6, 0, 0)), (0.25, (1.08, 1, 0)), (0.35, (1, 1, 0)), (0.85, (1, 1, 0)),
                                 (1, (1, 0, -10))], k, "ease")
            mid = W - FIELD_W / 2
            big_font, small_font = _font(ART * 0.2, 900), _font(ART * 0.07, 800)
            bm, sm = QFontMetricsF(big_font), QFontMetricsF(small_font)
            p.save()
            p.setOpacity(op)
            p.translate(mid, rise + bm.ascent())
            p.scale(s, s)
            _shadowed(p, -bm.horizontalAdvance(big) / 2, 0, big, big_font, colour, 4)
            if small:
                _shadowed(p, -sm.horizontalAdvance(small) / 2, bm.descent() + 2 + sm.ascent(), small, small_font,
                          "#ffffff", 2)
            p.restore()
    p.end()
    return image


# Calls ---------------------------------------------------------------------------------------------------------

_CALLS: dict[tuple[int, bool], np.ndarray] = {}


def call_of(critter: Critter, glimmer: bool = False) -> np.ndarray:
    """A critter's own spawn call (stereo float32 at the mix rate): a short chirp made from its number, type and
    rarity, so each of the 151 sounds its own and the same every visit. No sound files. Guardians are deeper and
    longer; a Glimmer adds a sparkle on top."""
    from sprigcast.sources.audio import SAMPLE_RATE

    key = (critter.num, glimmer)
    if key in _CALLS:
        return _CALLS[key]
    rng = random.Random(critter.num * 7919 + sum(map(ord, critter.type)))
    base = {"common": 620.0, "uncommon": 540.0, "rare": 470.0, "guardian": 260.0}.get(critter.rarity, 560.0)
    base *= 2 ** (rng.uniform(-6, 6) / 12)
    notes = rng.randint(2, 4) + (1 if critter.rarity == "guardian" else 0)
    note_s = rng.uniform(0.07, 0.13) * (1.5 if critter.rarity == "guardian" else 1.0)
    shape = rng.choice(("sine", "soft", "hollow"))
    vibrato = rng.uniform(0, 14)
    parts = []
    for i in range(notes):
        n = int(SAMPLE_RATE * note_s * (1.6 if i == notes - 1 else 1.0))
        tt = np.arange(n, dtype=np.float32) / SAMPLE_RATE
        start = base * 2 ** (rng.choice((-5, -3, 0, 2, 4, 7, 9, 12)) / 12)
        end_f = start * 2 ** (rng.uniform(-4, 7) / 12)
        freq = np.linspace(start, end_f, n, dtype=np.float32) * (1 + 0.012 * np.sin(2 * np.pi * vibrato * tt))
        phase = 2 * np.pi * np.cumsum(freq) / SAMPLE_RATE
        wave = np.sin(phase)
        if shape == "soft":
            wave = wave + 0.25 * np.sin(2 * phase)
        elif shape == "hollow":
            wave = wave + 0.3 * np.sin(3 * phase)
        attack = np.minimum(1.0, tt / 0.008)
        wave = wave * attack * np.exp(-tt / (note_s * 0.6))
        parts.append(wave)
        parts.append(np.zeros(int(SAMPLE_RATE * rng.uniform(0.01, 0.04)), dtype=np.float32))
    mono = np.concatenate(parts)
    if glimmer:  # a sparkle: three quick high pings over it
        for j in range(3):
            n = int(SAMPLE_RATE * 0.09)
            at = int(SAMPLE_RATE * 0.05 * (j + 1))
            tt = np.arange(n, dtype=np.float32) / SAMPLE_RATE
            ping = np.sin(2 * np.pi * (2400 + 500 * j) * tt) * np.exp(-tt / 0.03) * 0.35
            if at + n > len(mono):
                mono = np.concatenate([mono, np.zeros(at + n - len(mono), dtype=np.float32)])
            mono[at:at + n] += ping
    peak = float(np.max(np.abs(mono))) or 1.0
    mono = (mono / peak * 0.5).astype(np.float32)
    sound = np.stack([mono, mono], axis=1)
    _CALLS[key] = sound
    if len(_CALLS) > 16:
        _CALLS.pop(next(iter(_CALLS)))
    return sound





# Sounds (user 2026-12-08: spawn, catch, break out, escape and run away sounds) -------------------------------------
# All made here from tones and filtered noise, as the mockup's: no sound files. Made once each, on the UI thread.

_SFX: dict[str, np.ndarray] = {}


def _tone(buf: np.ndarray, f0: float, f1: float, dur: float, shape: str = "sine", vol: float = 0.18,
          at: float = 0.0) -> None:
    from sprigcast.sources.audio import SAMPLE_RATE

    start, n = int(at * SAMPLE_RATE), int(dur * SAMPLE_RATE)
    n = min(n, len(buf) - start)
    if n <= 0:
        return
    tt = np.arange(n, dtype=np.float32) / SAMPLE_RATE
    freq = f0 * (max(30.0, f1) / f0) ** (tt / dur)
    phase = 2 * np.pi * np.cumsum(freq) / SAMPLE_RATE
    wave = {"square": np.sign(np.sin(phase)) * 0.6, "triangle": 2 / np.pi * np.arcsin(np.sin(phase))}.get(
        shape, np.sin(phase))
    env = np.minimum(1.0, tt / 0.012) * np.exp(-tt / (dur * 0.35))
    buf[start:start + n] += (wave * env * vol).astype(np.float32)


def _noise(buf: np.ndarray, dur: float, vol: float = 0.12, at: float = 0.0, low: float = 800, high: float = 6000,
           seed: int = 1) -> None:
    from sprigcast.sources.audio import SAMPLE_RATE

    start, n = int(at * SAMPLE_RATE), int(dur * SAMPLE_RATE)
    n = min(n, len(buf) - start)
    if n <= 0:
        return
    white = np.random.default_rng(seed).uniform(-1, 1, n)
    spectrum = np.fft.rfft(white)
    freqs = np.fft.rfftfreq(n, 1 / SAMPLE_RATE)
    spectrum[(freqs < low) | (freqs > high)] = 0
    band = np.fft.irfft(spectrum, n)
    band /= float(np.max(np.abs(band))) or 1.0
    buf[start:start + n] += (band * (1 - np.arange(n) / n) * vol).astype(np.float32)


def _stereo(mono: np.ndarray) -> np.ndarray:
    peak = float(np.max(np.abs(mono))) or 1.0
    mono = (mono / max(1.0, peak / 0.7)).astype(np.float32)
    return np.stack([mono, mono], axis=1)


def _pitched(sound: np.ndarray, by: float) -> np.ndarray:
    """A sound played faster (higher) or slower (lower)."""
    n = max(1, int(len(sound) / by))
    at = np.minimum(len(sound) - 1, (np.arange(n) * by).astype(np.int64))
    return sound[at]


def sfx(name: str) -> np.ndarray:
    """One of the stage's sounds (stereo float32 at the mix rate)."""
    from sprigcast.sources.audio import SAMPLE_RATE

    if name in _SFX:
        return _SFX[name]
    length = {"sparkle": 0.5, "whoosh": 0.4, "suck": 0.4, "hum": 0.95, "thud": 0.25, "tock": 0.12, "caught": 0.6,
              "crack": 0.35, "fling": 0.5, "pop": 0.2, "escape": 0.5, "runaway": 1.0}.get(name, 0.5)
    buf = np.zeros(int(length * SAMPLE_RATE), np.float32)
    if name == "sparkle":
        for i in range(4):
            _tone(buf, 880 * 1.26 ** i, 1100 * 1.26 ** i, 0.12, "sine", 0.08, i * 0.06)
        _noise(buf, 0.25, 0.06, 0, 2000, 9000)
    elif name == "whoosh":
        _noise(buf, 0.35, 0.14, 0, 400, 3000)
    elif name == "suck":
        _tone(buf, 900, 180, 0.35, "sine", 0.12)
    elif name == "hum":
        _tone(buf, 240, 330, 0.9, "sine", 0.07)
        _tone(buf, 480, 660, 0.9, "triangle", 0.03)
    elif name == "thud":
        _tone(buf, 140, 70, 0.16, "sine", 0.22)
        _noise(buf, 0.08, 0.12, 0, 150, 1200, 2)
    elif name == "tock":
        _tone(buf, 220, 180, 0.07, "square", 0.07)
        _noise(buf, 0.04, 0.08, 0, 600, 2500, 3)
    elif name == "caught":
        _tone(buf, 1400, 1400, 0.05, "square", 0.08)
        for i, m in enumerate((1, 1.26, 1.5, 2)):
            _tone(buf, 660 * m, 660 * m, 0.22, "sine", 0.12, 0.08 + i * 0.09)
    elif name == "crack":
        _noise(buf, 0.18, 0.3, 0, 900, 9000, 4)
        for i in range(5):
            _tone(buf, 1800 - i * 230, 900 - i * 120, 0.05, "square", 0.05, i * 0.03)
    elif name == "fling":
        _noise(buf, 0.45, 0.16, 0, 600, 4000, 5)
        _tone(buf, 600, 1400, 0.4, "sine", 0.06)
    elif name == "pop":
        _noise(buf, 0.12, 0.25, 0, 300, 8000, 6)
        _tone(buf, 300, 900, 0.12, "triangle", 0.14)
    elif name == "escape":
        for i in range(4):
            _tone(buf, 700 - i * 60, 500 - i * 60, 0.07, "triangle", 0.1, i * 0.11)
    elif name == "runaway":
        _noise(buf, 0.6, 0.07, 0, 500, 2500, 7)
        _tone(buf, 500, 260, 0.5, "sine", 0.07, 0.45)
    _SFX[name] = _stereo(buf)
    return _SFX[name]


SFX_NAMES = ("sparkle", "whoosh", "suck", "hum", "thud", "tock", "caught", "crack", "fling", "pop", "escape",
             "runaway")
_warming: list = []


def warm_sounds() -> None:
    """Make the stage's sounds once, on a thread of their own, as the leaf comes: the first one made on the window
    thread held it 317 ms (Maple's Mac, build 21: numpy's first FFT for the sparkle as a critter spawned).
    SPRIGCAST_CRITTER_SOUNDS_WHEN_HEARD=1: made when first heard, as before."""
    import os
    import threading

    if _warming or os.environ.get("SPRIGCAST_CRITTER_SOUNDS_WHEN_HEARD"):
        return

    def make() -> None:
        for name in SFX_NAMES:
            try:
                sfx(name)
            except Exception:  # (made again when heard)
                log.debug("critter catch: sound %s not made ahead", name, exc_info=True)

    _warming.append(threading.Thread(target=make, name="critter-sounds", daemon=True))
    _warming[0].start()


def _mix(*parts: tuple[float, np.ndarray]) -> np.ndarray:
    """Sounds laid over each other: (start seconds, sound)."""
    from sprigcast.sources.audio import SAMPLE_RATE

    end = max(int(at * SAMPLE_RATE) + len(s) for at, s in parts)
    out = np.zeros((end, 2), np.float32)
    for at, s in parts:
        i = int(at * SAMPLE_RATE)
        out[i:i + len(s)] += s
    return out


def spawn_sound(critter: Critter, glimmer: bool = False) -> np.ndarray:
    """A sparkle as it appears, then its own call."""
    return _mix((0.0, sfx("sparkle")), (0.42, call_of(critter, glimmer)))


def cues(kind: str, result: str = "", flung: bool = False) -> list[tuple[float, str]]:
    """A move's sounds and when each plays (seconds into it). "call" is the critter's own call, "angry" it higher."""
    if kind == "run":
        return [(0.0, "runaway"), (0.1, "low call")]
    if kind != "throw":
        return []
    out = [(0.0, "whoosh"), (FALL_S, "hum"), (FALL_S + BEAM_S, "suck")]
    landed = FALL_S + BEAM_S + PULL_S + BEAM_OFF_S + DROP_S
    out.append((landed, "thud"))
    rocks = landed + SQUASH_S
    out += [(rocks + i * (ROCK_WAIT_S + ROCK_S) + ROCK_WAIT_S, "tock") for i in range(ROCKS)]
    if result == "caught":
        return out + [(PRE_S + CAUGHT_WAIT_S, "caught")]
    t = PRE_S + STRUGGLE_WAIT_S
    out += [(t + i * STRUGGLE_S / 3, "tock") for i in range(3)]
    t += STRUGGLE_S
    out.append((t, "fling" if flung else "crack"))
    t += BREAK_S + OUT_GAP_S
    out += [(t, "pop"), (t + 0.1, "angry")]
    if result == "fled":
        out.append((t + GROW_S + OUT_HOLD_S, "escape"))
    return out


def _editing_picture(cls, settings: dict[str, Any], detail: float):
    """(Dew, 0.6 test build 2: the plugin's sprig showed nothing in Build) its Preview sample, so the streamer sees
    where it sits while editing; nothing of it goes out (showing.EDITING is off once a stream or recording runs)."""
    return cls.sample(settings, detail)

@register(KIND)
class CritterCatchSource(Source):
    label = "Critter Catch"
    defaults = {"command": "catch", "chat_throws": True, "twitch_typed": False, "kick_jars": True, "chat_cooldown": 30, "chat_points": 25, "jar_rewards": True,
                "jar_cost": 500, "honey_cost": 1500, "moon_cost": 4000, "jar_title": "Throw a Basket",
                "honey_title": "Throw a Honey Basket", "moon_title": "Throw a Moon Basket", "wait_min": 6, "wait_max": 12,
                "first_catch_only": True, "catch_cap": 90, "guardian_cap": 25, "glimmer_odds": 200,
                "common_share": 55, "uncommon_share": 30, "rare_share": 12, "guardian_share": 3,
                "guardians_per_month": 3, "monthly_reset": True, "chat_replies": True, "journal_entry": True, "catch_again": False, "say_misses": False,
                "text_color": "#f2f7f3", "card_color": "#151c19e0", "accent_color": "#8fd46b", "font": "",
                "text_scale": 100, "corners": "leaf", "show_badge": False, "custom_look": "",
                "spawn_sound": True, "sound_level": 80, "look": "critter", "on_screen": on_screen.STAY}
    # (user 2026-12-13) Chat Message Only: no stage and no sounds, the game goes on in chat
    choices = {"look": LOOKS, "on_screen": [(on_screen.STAY, "On Stage"), (on_screen.CHAT, "Chat Message Only")]}
    ranges = {"chat_cooldown": (0, 3600, 5, "s"), "jar_cost": (1, 1_000_000, 100, ""),
              "honey_cost": (1, 1_000_000, 100, ""), "moon_cost": (1, 1_000_000, 100, ""),
              "wait_min": (1, 240, 1, "min"), "wait_max": (1, 240, 1, "min"), "catch_cap": (1, 100, 1, "%"),
              "guardian_cap": (1, 100, 1, "%"), "glimmer_odds": (0, 100000, 10, ""),
              "common_share": (0, 1000, 1, ""), "uncommon_share": (0, 1000, 1, ""), "rare_share": (0, 1000, 1, ""),
              "guardian_share": (0, 1000, 1, ""), "guardians_per_month": (0, 100, 1, ""),
              "sound_level": (0, 200, 5, "%"), "chat_points": (0, 100_000, 5, "")}
    # (user 2026-12-05 "all plugins need a v1 makeover") titled cards on Settings, units beside the boxes
    cards = (
        ("On Screen", ("on_screen", "look")),
        ("Catching", ("command", "chat_throws", "twitch_typed", "chat_cooldown", "first_catch_only", "catch_again",
                      "chat_points")),
        # (user 2026-12-08: plugins never make their own rewards) each basket is a reward picked from Tools > Rewards;
        # their old name and cost boxes sat in the last tab (Sound) as leftovers (Dew's sweep 48)
        ("Channel Point Baskets", ("jar_reward_id", "honey_reward_id", "moon_reward_id", "kick_jars",
                                   "kick_jar_reward_id", "kick_honey_reward_id", "kick_moon_reward_id")),
        ("Visits", ("wait_min", "wait_max", "common_share", "uncommon_share", "rare_share", "guardian_share",
                    "guardians_per_month", "glimmer_odds")),
        ("Catch Chance", ("catch_cap", "guardian_cap", "monthly_reset")),  # (sweep 48) the month's reset is the
        ("Chat", ("chat_replies", "journal_entry", "say_misses")),           # Field Journal's, not chat's
        ("Sound", ("spawn_sound", "sound_level")),
    )
    card_switches = {"Channel Point Baskets": "jar_rewards"}
    # (user 2026-12-22 "simplify ... easy to setup", Petal's step pages) the everyday settings as steps; the odds,
    # shares and caps (fine as they are for most streams) wait under More
    steps = (("Put It On Screen", ("on_screen", "look")),
             ("How Viewers Catch", ("command", "chat_throws", "twitch_typed", "chat_cooldown", "first_catch_only",
                                    "catch_again", "chat_points")),
             ("Channel Point Baskets", ("jar_rewards", "jar_reward_id", "honey_reward_id", "moon_reward_id",
                                        "kick_jars", "kick_jar_reward_id", "kick_honey_reward_id",
                                        "kick_moon_reward_id")),
             ("Visits, Chat and Sound", ("wait_min", "wait_max", "chat_replies", "journal_entry", "say_misses",
                                         "spawn_sound", "sound_level")))
    reward_picks = {**{f"{jar}_reward_id": ("twitch", lambda jar=jar: REWARDS.get(jar)) for jar in JARS},
                    **{f"kick_{jar}_reward_id": ("kick", lambda jar=jar: KICK_REWARDS.get(jar)) for jar in JARS}}
    form_hides = ("jar_cost", "honey_cost", "moon_cost", "jar_title", "honey_title", "moon_title")
    labels = {"chat_points": "Chat Bot Points", "chat_throws": "YouTube Chat Throws", "twitch_typed": "Twitch Chat Throws Too", "kick_jars": "Kick Baskets",
              "jar_reward_id": "Basket", "honey_reward_id": "Honey Basket", "moon_reward_id": "Moon Basket",
              "kick_jar_reward_id": "Kick Basket", "kick_honey_reward_id": "Kick Honey Basket",
              "kick_moon_reward_id": "Kick Moon Basket",
              "spawn_sound": "Sounds", "look": "Look", "on_screen": "Show",
              "jar_rewards": "Twitch Baskets", "wait_min": "Visits Every (Shortest)",
              "wait_max": "Visits Every (Longest)"}
    shows_when = {**{f"kick_{jar}_reward_id": ("kick_jars", (True,)) for jar in JARS},
                  **{f"{jar}_reward_id": ("jar_rewards", (True,)) for jar in JARS},
                  "jar_cost": ("jar_rewards", (True,)),
                  "honey_cost": ("jar_rewards", (True,)), "moon_cost": ("jar_rewards", (True,)),
                  "sound_level": ("spawn_sound", (True,)), "look": ("on_screen", (on_screen.STAY,))}
    sleeps = True
    keeps_picture = True
    sharp = True
    own_sprig = (W, TALL)
    own_sprig_corner = "right"
    own_sprig_height = 0.26  # (user 2026-12-08) not overbearing
    channel_order = painted.Frame.channel_order

    @classmethod
    def sample(cls, settings: dict[str, Any], detail: float = 1.0, simulation: str | None = None):
        """A wild critter standing on the stage, or (a Simulate pick) the moment it's caught: nothing is spawned."""
        from sprigcast.community import SAMPLE_NAMES

        card = cls._sample_card({**cls.defaults, **settings}, simulation)
        if not card:
            return None
        if simulation and not simulation.endswith(":visit"):  # the moment it's caught
            at = PRE_S + CAUGHT_WAIT_S + 0.5
            return paint(card, {**cls.defaults, **settings}, detail,
                         ("throw", at, "jar", "caught", SAMPLE_NAMES[1], False))
        return paint(card, {**cls.defaults, **settings}, detail)

    @classmethod
    def simulations(cls, settings: dict[str, Any]) -> list[tuple[str, str, str]]:
        s = {**cls.defaults, **settings}
        out = [("twitch:visit", "Critter Visit", "twitch")]
        if s.get("jar_rewards", True):
            out.append(("twitch:redeem", "Basket Throw", "twitch"))
        if s.get("chat_throws", True):
            out.append(("youtube:chat", f"!{str(s.get('command') or 'catch').lstrip('!')} in Chat", "youtube"))
        return out

    def simulate(self, simulation: str) -> bool:
        """The walk-in or a catch on this leaf for a few seconds: nothing spawned, caught, rewarded or said in chat."""
        from sprigcast.community import SAMPLE_NAMES

        if simulation not in {sid for sid, _, _ in self.simulations(self.settings)}:
            return False
        card = self._sample_card({**self.defaults, **self.settings}, simulation)
        if not card:
            return False
        kind = "spawn" if simulation.endswith(":visit") else "throw"
        self._sim = (time.monotonic(), kind, SAMPLE_NAMES[1])
        self._trial.show(card, _move_length(kind, "caught") + 1.5)
        self._hidden = False
        return True

    @classmethod
    def _sample_card(cls, s: dict[str, Any], simulation: str | None) -> tuple:
        critter = find("moplet") or next(iter(village()), None)
        if critter is None:
            return ()
        return (critter.art, False, f"A wild {critter.name}", f"{critter.rarity.title()} · {critter.type}",
                critter.rarity, 0.64, True)

    def __init__(self, source_id: str, settings: dict[str, Any]):
        super().__init__(source_id, settings)
        self._trial = community.Trial()  # a Simulate moment (simulate)
        self._sim: tuple = ()  # (started, "spawn" | "throw", Keeper) of a Simulate pick
        self._frame = painted.Frame()
        self._card = painted.Aside(self._frame)
        self._hidden = False
        self.status = "waiting"
        self._heard_call = STATE.call[0] if STATE.call else 0  # a call made before this leaf came isn't played
        self._playing: list[list] = []  # [sound, at] playing now (mixer thread)
        self._cued: tuple = ()  # ((kind, start, result) of the move, seconds into it last heard) (mixer thread)
        self._quiet: np.ndarray | None = None
        warm_sounds()

    @property
    def size(self) -> tuple[int, int]:
        return W, TALL

    def update(self, settings: dict[str, Any]) -> None:
        super().update(settings)
        self._hidden = False
        self._card.forget()

    def sleep(self) -> None:
        self._frame.release()
        self._playing = []

    def video_frame(self) -> np.ndarray | None:
        card = self._trial.now() or STATE.card
        visit = STATE.visit
        self.status = community.taken_words(r.title for r in REWARDS.values()) or (
            f"{visit.critter.name} is here" if visit is not None and visit.status == "wild"
            else "paused" if STATE.paused else "waiting")
        if on_screen.chat_only(self.settings):
            card = ()
        elif not card and on_screen.EDITING:  # Build, nothing going out: the sample shows where it sits
            self._hidden = False
            return self._card.picture(("editing", self.detail), _editing_picture, type(self), dict(self.settings),
                                      self.detail)
        if not card:
            if self._hidden:
                return None
            self._hidden = True
            self._card.drop()
            self._frame.release()
            return painted.clear_frame(W, TALL)
        self._hidden = False
        move = self._sim_move() if self._trial.now() else moving()
        rate = motion.fps(MOVE_FPS)  # a new picture 30 times a second (Light plug-in motion: fewer)
        step = (move[0], int(move[1] * rate), *move[2:]) if move else ()
        if move:
            move = (move[0], step[1] / rate, *move[2:])
        # breathing and blinking: a new picture IDLE_FPS times a second, on one clock for every leaf
        now = int(time.monotonic() * IDLE_FPS) / IDLE_FPS if (len(card) < 7 or card[6] or move) else 0.0
        key = (card, self.detail, step, now)
        return self._card.picture(key, paint, card, dict(self.settings), self.detail, move, now)

    def _sim_move(self) -> tuple:
        """A Simulate pick's move on this leaf only: the walk-in, or a Jar caught."""
        if not self._sim:
            return ()
        started, kind, keeper = self._sim
        at = time.monotonic() - started
        length = _move_length(kind, "caught")
        if at >= length:
            return ()
        return (kind, at, "jar", "caught", keeper, False) if kind == "throw" else (kind, at, "", "", "", False)

    # Sound (mixer thread) -------------------------------------------------------------------------------------

    def read_block(self, count: int) -> np.ndarray:
        """Its sounds, mixed: a new call (spawn or waiting), and each moment of the move playing now (cues())."""
        on = self.settings.get("spawn_sound", True) and not on_screen.chat_only(self.settings)
        call = STATE.call
        if call and call[0] != self._heard_call:
            self._heard_call = call[0]
            if on:
                self._playing.append([call[1], 0])
        if on:
            self._cue(time.monotonic())
        if not self._playing:
            if self._quiet is None or len(self._quiet) != count:
                self._quiet = np.zeros((count, 2), dtype=np.float32)
            return self._quiet
        block = np.zeros((count, 2), dtype=np.float32)
        for playing in self._playing:
            sound, at = playing
            part = sound[at:at + count]
            block[:len(part)] += part
            playing[1] = at + count
        self._playing = [p for p in self._playing if p[1] < len(p[0])][-6:]
        level = number(self.settings, "sound_level", 80, 0, 200) / 100
        return block * level

    def _cue(self, now: float) -> None:
        """The move's sounds whose time came since the last block (a move already under way when first seen
        starts from where it is, not from its beginning)."""
        move = _peek(now)
        if not move:
            self._cued = ()
            return
        kind, started, _jar, result, _keeper, *rest = move
        at = now - started
        which = (kind, started, result)
        last = self._cued[1] if self._cued and self._cued[0] == which else (-1.0 if at < 0.25 else at)
        self._cued = (which, at)
        visit = STATE.visit
        for when, name in cues(kind, result, bool(rest and rest[0])):
            if not last < when <= at:
                continue
            if name in ("angry", "low call"):
                if visit is None:
                    continue
                own = _CALLS.get((visit.critter.num, visit.glimmer))
                if own is None:
                    continue  # made on the UI thread at spawn; never made here
                self._playing.append([_pitched(own, 1.25 if name == "angry" else 0.8), 0])
            elif name in _SFX:
                self._playing.append([_SFX[name], 0])


def _settings(api) -> dict[str, Any]:
    settings = community.settings_of(api, KIND, CritterCatchSource.defaults)
    if settings is None:
        raise ApiError("not_found", "Add Critter Catch first (+ → Plugins → Critter Catch).")
    return settings


def _get(api, data):
    _settings(api)
    visit = STATE.visit
    now = time.monotonic()
    JOURNAL.turn_month(time.time())
    return {"critter": None if visit is None or visit.status != "wild" else {
                "name": visit.critter.name, "number": visit.critter.num, "rarity": visit.critter.rarity,
                "glimmer": visit.glimmer, "secondsLeft": max(0, round(visit.ends - now)), "caughtBy": visit.caught_by},
            "paused": STATE.paused, "nextInSeconds": None if STATE.next_at is None else max(0, round(STATE.next_at - now)),
            "top": [{"name": k["name"], "caught": k["month"]} for k in JOURNAL.top(3)],
            "keepers": len(JOURNAL.keepers)}


def _spawn(api, data):
    settings = _settings(api)
    if STATE.visit is not None and STATE.visit.status == "wild":
        raise ApiError("not_allowed", f"{STATE.visit.critter.name} is still here.")
    wanted = None
    if data.get("critter"):
        wanted = find(str(data["critter"]))
        if wanted is None:
            raise ApiError("not_found", f"There's no Village Critter called {data['critter']}.")
    spawn(settings, time.monotonic(), wanted)
    return _get(api, data)


def _end(api, data):
    settings = _settings(api)
    if STATE.visit is None or STATE.visit.status != "wild":
        raise ApiError("not_allowed", "No critter is on screen.")
    end(settings, time.monotonic())
    return _get(api, data)


def _pause(api, data):
    boss_command("pause", "", _settings(api), time.monotonic())
    return _get(api, data)


def _resume(api, data):
    boss_command("resume", "", _settings(api), time.monotonic())
    return _get(api, data)


register_action("crittercatch.get", "The critter on screen, when the next one comes and this month's top Keepers.", {},
                _get)
register_action("crittercatch.spawn", "Send a critter now (a random one, or the one named).",
                {"critter": "?a critter's name or number (default: a random one)"},
                _spawn)
register_action("crittercatch.end", "The critter on screen wanders off.", {}, _end)
register_action("crittercatch.pause", "No more visits until resumed.", {}, _pause)
register_action("crittercatch.resume", "Visits start again.", {}, _resume)


def _reset_month(api, data):
    _settings(api)
    JOURNAL.reset_month(time.time())
    return _get(api, data)


def _menu(api, source, add):
    if source is not None and source.kind == KIND:
        add("Reset This Month", lambda: JOURNAL.reset_month(time.time()))


def _hotkeys(collection):
    if not any(s.kind == KIND for s in collection.sources):
        return []
    return [("critter_catch:reset_month", "Critter Catch: Reset This Month")]


def _run_hotkey(api, hid):
    if hid == "critter_catch:reset_month":
        JOURNAL.reset_month(time.time())
    return None


register_item_menu(_menu)
register_hotkeys(_hotkeys, _run_hotkey)
register_action("crittercatch.resetMonth", "Start this month's catches again (Field Journals stay).", {}, _reset_month)
