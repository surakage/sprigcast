"""Critter Catch: wild Village Critters wander onto the stream now and then, and viewers throw Jars to catch them.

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

Moves (user 2026-12-06): a critter pops in with a puff and its own call (a short chirp made from its number, type
and rarity: no sound files; Spawn Sound, Sound Level), a thrown Jar arcs in, the critter is pulled inside, the Jar
wobbles three times, then clicks shut with stars (caught) or pops open (missed); one that flees or wanders off hops
away. Only these few seconds are drawn frame by frame (about 30 a second); the rest of a visit is the still card.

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
from sprigcast.core.source import Source, register
from sprigcast.events import EVENT_READERS, EVENTS, StreamEvent
from sprigcast.plugin_hooks import output_since, register_hotkeys, register_item_menu

log = logging.getLogger(__name__)

PLUGIN = {"id": "critter_catch", "name": "Critter Catch", "version": 8, "adds": "Source",
          "platforms": ("twitch",),
          "works_with": "Twitch channel points and Twitch chat",
          "about": "Wild Village Critters wander onto your stream; viewers throw Jars to fill their Field Journal.",
          "new": "New card look: a header row with a status chip, and viewer names in the accent color."}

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
JARS = {"jar": ("Jar", 1.0, 500, "Throw a Jar at the critter on screen!"),
        "honey": ("Honey Jar", 1.5, 1500, "A sticky Honey Jar: 1.5 times the catch chance."),
        "moon": ("Moon Jar", 2.5, 4000, "A glowing Moon Jar: 2.5 times the catch chance.")}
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
    card: tuple = ()  # what the card shows now: (art, glimmer, big, small, vine) or ()
    moment: tuple = ()  # what's moving now: (kind, started (time.monotonic()), jar, result) or ()
    call: tuple = ()  # the newest spawn call: (count, sound) — each leaf plays a new one once


JOURNAL = Journal(community.data_file("critter-catch.json"))
STATE = State()
REWARDS: dict[str, community.OwnReward] = {}  # jar -> its reward
_OPEN: dict[str, bool] = {}  # jar -> shown to viewers, as last told to Twitch
_SETTINGS: dict[str, Any] = {}
_SEEN: list = [-1, None]  # chat FEED version and the time of the newest line read (None: not read yet)


def _say(settings: dict[str, Any], text: str) -> None:
    if settings.get("chat_replies", True):
        community.say(text)


def _how(settings: dict[str, Any]) -> str:
    typed = settings.get("chat_throws", True)
    rewards = settings.get("jar_rewards", True)
    command = "!" + str(settings.get("command") or "catch").strip().lstrip("!")
    if typed and rewards:
        return f"Type {command} or redeem a Jar to throw one."
    if rewards:
        return "Redeem a Jar channel point reward to throw one."
    return f"Type {command} to throw a Jar."


def _hint(settings: dict[str, Any]) -> str:
    typed = settings.get("chat_throws", True)
    rewards = settings.get("jar_rewards", True)
    command = "!" + str(settings.get("command") or "catch").strip().lstrip("!")
    return f"{command} or a Jar reward" if typed and rewards else ("Redeem a Jar" if rewards else f"Type {command}")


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
    STATE.moment = ("spawn", time.monotonic(), "", "")
    try:  # made here, not on the mixer thread
        STATE.call = (STATE.call[0] + 1 if STATE.call else 1, call_of(critter, glimmer))
    except Exception:  # noqa: BLE001 (a call that can't be made is only quiet)
        log.debug("critter catch: no call for %s", critter.name, exc_info=True)
    _say(settings, community.words(GLIMMER_SPAWN if glimmer else SPAWN, critter=critter.name,
                                   rarity=critter.rarity.title(), how=_how(settings)))
    return STATE.visit


def end(settings: dict[str, Any], now: float, status: str = "left", announce: bool = True) -> None:
    visit = STATE.visit
    if visit is None or visit.status != "wild":
        return
    visit.status, visit.ended = status, now
    if status == "left" and not visit.caught_by and not moving():
        STATE.moment = ("run", time.monotonic(), "", "")
    plan(settings, now)
    if announce and status == "left" and not visit.caught_by:
        _say(settings, community.words(LEFT, critter=visit.critter.name))


def throw(settings: dict[str, Any], key: str, name: str, jar: str, now: float, paid: bool,
          rng: random.Random | None = None) -> str:
    """One Jar: "caught", "missed" or "fled" when it was thrown, else why not ("none", "already", "cooldown")."""
    rng = rng or random
    visit = STATE.visit
    if visit is None or visit.status != "wild":
        if not paid:
            _say(settings, community.words(NONE_HERE, name=name))
        return "none"
    if now >= visit.ends:
        end(settings, now)
        return "none"
    critter = visit.critter
    if key in visit.keys:
        if not paid:
            _say(settings, community.words(ALREADY, name=name, critter=critter.name))
        return "already"
    keeper = JOURNAL.keepers.get(key) or {}
    have = _has(keeper.get("v", ""), critter.num) and (not visit.glimmer or _has(keeper.get("g", ""), critter.num))
    if have and not settings.get("catch_again", False):  # in their Field Journal already: said, not thrown
        if not paid:  # a paid Jar is refunded with the reason (heard)
            _say(settings, community.words(HAVE_IT, name=name, critter=critter.name, number=critter.number))
        return "have it"
    gap = number(settings, "chat_cooldown", 30, 0, 3600)
    last = visit.last_throw.get(key)
    if not paid and last is not None and now - last < gap:
        _say(settings, community.words(COOLDOWN, name=name, seconds=max(1, int(gap - (now - last) + 0.999))))
        return "cooldown"
    visit.last_throw[key] = now
    jar_name = JARS.get(jar, JARS["jar"])[0]
    thrown = time.monotonic()
    visit.thrown_line = f"{name} throws a {jar_name}!"
    words = {"name": name, "critter": critter.name, "jar": jar_name}
    if rng.random() * 100 < chance(critter, jar, visit.glimmer, settings):
        count = JOURNAL.record(key, name, critter, visit.glimmer, time.time())
        visit.caught_by.append(name)
        visit.keys.add(key)
        visit.line, visit.line_until = f"{name} caught it!", now + RESULT_S
        said = CAUGHT_AGAIN if have else GLIMMER_CAUGHT if visit.glimmer else CAUGHT
        _say(settings, community.words(said, count=count, total=len(village()), **words))
        if not have and not visit.entry_said and settings.get("journal_entry", True):  # new to their journal
            visit.entry_said = True
            _say(settings, community.words(ENTRY, number=critter.number, critter=critter.name, entry=critter.entry))
        STATE.moment = ("throw", thrown, jar, "caught")
        if settings.get("first_only", False):
            end(settings, now, "caught")
        return "caught"
    if rng.randrange(100) < FLEE[critter.rarity]:
        visit.line = f"It broke out of {name}'s {jar_name}!"
        STATE.moment = ("throw", thrown, jar, "fled")
        end(settings, now, "fled")
        _say(settings, community.words(FLED, **words))
        return "fled"
    visit.line, visit.line_until = f"It broke out of {name}'s {jar_name}!", now + RESULT_S
    STATE.moment = ("throw", thrown, jar, "missed")
    if settings.get("say_misses", False):
        _say(settings, community.words(MISSED, **words))
    return "missed"


def heard(event: StreamEvent, now: float | None = None) -> str | None:
    """A Jar reward redeemed: what the throw did (refunded unless thrown). None: not ours."""
    settings = dict(_SETTINGS)
    if not settings or event.platform != "twitch":
        return None
    if event.kind in ("online", "offline"):
        live(event.kind == "online", settings, time.monotonic() if now is None else now)
        return None
    if event.kind != "redeem" or not event.reward_id:
        return None
    jar = next((j for j, reward in REWARDS.items() if reward.id and reward.id == event.reward_id), None)
    if jar is None:
        return None
    if why := community.gated(event, KIND, REWARDS[jar]):
        return why
    name = event.user or "Someone"
    key = f"twitch:{event.user_id or name.lower()}"
    result = throw(settings, key, name, jar, time.monotonic() if now is None else now, paid=True)
    thrown = result in ("caught", "missed", "fled")
    REWARDS[jar].settle(event.ref, thrown)
    if not thrown:
        reason = {"already": "you caught it already",
                  "have it": f"{STATE.visit.critter.name if STATE.visit else 'it'} is already in your Field Journal"
                  }.get(result, "no critter is here right now")
        _say(settings, community.words(REFUNDED, name=name, jar=JARS[jar][0], reason=reason))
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
    words = text.strip().split()
    word = "!" + str(settings.get("command") or "catch").strip().lstrip("!").lower()
    if not words or words[0].lower() != word:
        return ""
    sub = words[1].lower() if len(words) > 1 else ""
    if sub in ("journal", "dex"):  # the Critter Dex: what they've caught, by rarity
        keeper = JOURNAL.keepers.get(key) or {"v": "", "g": "", "month": 0}
        by = {r: f"{sum(_has(keeper.get('v', ''), c.num) for c in village() if c.rarity == r)}/"
                 f"{sum(c.rarity == r for c in village())}" for r in ("common", "uncommon", "rare", "guardian")}
        _say(settings, community.words(DEX, name=name, count=Journal.count(keeper), total=len(village()),
                                       glimmers=Journal.count(keeper, glimmers=True),
                                       month=int(keeper.get("month", 0)), **by))
        return "journal"
    if sub == "top":
        JOURNAL.turn_month(time.time())
        top = JOURNAL.top(3)
        _say(settings, community.words(TOP, top=", ".join(f"{k['name']} {k['month']}" for k in top)) if top
             else NO_CATCHES)
        return "top"
    if sub == "info":
        critter = find(" ".join(words[2:]))
        if critter is None:
            return ""
        if not _has((JOURNAL.keepers.get(key) or {}).get("v", ""), critter.num):
            _say(settings, community.words(NOT_CAUGHT, name=name, critter=critter.name))
            return "not caught"
        _say(settings, community.words(INFO, number=critter.number, critter=critter.name,
                                       rarity=critter.rarity.title(), type=critter.type, entry=critter.entry))
        return "info"
    if sub in ("spawn", "end", "pause", "resume"):
        if not boss:
            return ""
        return boss_command(sub, " ".join(words[2:]), settings, now)
    if not settings.get("chat_throws", True):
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
        if message.notice or message.platform != "twitch" or not message.text.startswith("!"):
            continue  # Twitch only (user 2026-12-06): YouTube and Kick chat don't throw
        key = f"{message.platform}:{message.user_id or message.user.lower()}"
        boss = bool({"moderator", "broadcaster"} & set(message.badges))
        command(message.text, message.user or "Someone", key, boss, settings, now)
    _SEEN[1] = newest


def tick(settings: dict[str, Any], now: float) -> None:
    """Once a second on the UI thread: live or not, visits coming and going, chat, the rewards, the card."""
    live(output_since("stream") is not None and _twitch_signed_in(), settings, now)
    visit = STATE.visit
    if visit is not None and visit.status == "wild" and now >= visit.ends:
        end(settings, now)
    elif ((visit is None or visit.status != "wild") and STATE.live and not STATE.paused
          and STATE.next_at is not None and now >= STATE.next_at):
        spawn(settings, now)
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


def open_rewards(settings: dict[str, Any]) -> None:
    """The Jar rewards show on Twitch only while a critter is on screen (and while they're turned on); with no critter
    they're hidden, not just paused (user 2026-12-06). Twitch is told only when that changes: a visit start or end."""
    wild = STATE.visit is not None and STATE.visit.status == "wild"
    for jar, reward in REWARDS.items():
        want = wild and bool(settings.get("jar_rewards", True))
        if reward.id and _OPEN.get(jar) != want:
            _OPEN[jar] = want
            reward.change(paused=False, enabled=want)


def card_now(settings: dict[str, Any], now: float) -> tuple:
    visit = STATE.visit
    if visit is None:
        return ()
    critter = visit.critter
    shown = ("Glimmer " if visit.glimmer else "") + critter.name
    move = moving(now)
    if move and move[0] in ("caught", "missed", "fled") and move[1] < SHUT_AT:  # the result isn't told yet
        return critter.art, visit.glimmer, f"A wild {cards.marked(shown)}!", visit.thrown_line, None
    if visit.status == "wild":
        small = visit.line if now < visit.line_until else (
            f"{critter.rarity.title()} · {_hint(settings)}")
        share = max(0.0, min(1.0, (visit.ends - now) / STAY_S[critter.rarity]))
        return critter.art, visit.glimmer, f"A wild {cards.marked(shown)}!", small, round(share, 2)
    if now - visit.ended >= END_S:
        STATE.visit = None
        return ()
    if visit.caught_by:
        who = visit.caught_by[0] if len(visit.caught_by) == 1 else f"{len(visit.caught_by)} Keepers"
        return critter.art, visit.glimmer, f"{cards.marked(who)} caught {shown}!", f"Field Journal #{critter.number}", None
    if visit.status == "fled":  # it ran off (the run is drawn): the card without it
        return "", visit.glimmer, f"{shown} ran off!", visit.line, None
    return "", visit.glimmer, f"{shown} wandered off", "Watch for the next visitor!", None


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
            title = str(settings.get(f"{jar}_title") or first).strip() or first
            reward = REWARDS.setdefault(jar, community.OwnReward(first, cost, prompt, key=f"critter_catch:{jar}"))
            reward.ensure(title, int(number(settings, f"{jar}_cost", cost, 1, 1_000_000)))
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


# Moves ---------------------------------------------------------------------------------------------------------

MOVE_S = {"spawn": 1.0, "run": 1.1, "caught": 3.3, "missed": 3.0, "fled": 3.9}  # how long each move is drawn
FPS = 30
FLY_S, PULL_S, WOBBLE_S = 0.6, 0.35, 1.5  # a throw: the Jar flies in, pulls the critter in, wobbles three times
SHUT_AT = FLY_S + PULL_S + WOBBLE_S  # then it clicks shut (caught) or pops open (missed, fled)
JAR_LOOK = {"jar": ("#d8eef5", 95, "#8a5a2b"), "honey": ("#f2b53c", 150, "#c98a1e"), "moon": ("#9fb2ff", 130, "#d9def0")}


def moving(now: float | None = None) -> tuple:
    """The move being drawn now, as (kind, seconds into it, jar), or () when the card is still."""
    if not STATE.moment:
        return ()
    kind, started, jar, result = STATE.moment
    at = (time.monotonic() if now is None else now) - started
    length = MOVE_S[result if kind == "throw" else kind]
    if at < 0 or at >= length:
        return ()
    return (result if kind == "throw" else kind), at, jar


def _ease_out(x: float) -> float:
    x = max(0.0, min(1.0, x))
    return 1 - (1 - x) ** 3


def _ease_back(x: float) -> float:  # overshoots a little, then settles: a pop
    x = max(0.0, min(1.0, x))
    c = 1.7
    return 1 + (c + 1) * (x - 1) ** 3 + c * (x - 1) ** 2


def _jar(p, cx: float, bottom: float, size: float, jar: str, turn: float = 0.0, lid_up: float = 0.0,
         glow: float = 0.0) -> None:
    """A glass Jar drawn here (no picture): its body, a shine, and its lid lid_up box units above it."""
    from PySide6.QtCore import QPointF, QRectF, Qt
    from PySide6.QtGui import QColor, QPen

    glass, alpha, lid = JAR_LOOK.get(jar, JAR_LOOK["jar"])
    w, h = size * 0.78, size
    p.save()
    p.translate(cx, bottom)
    p.rotate(turn)
    if glow > 0:
        halo = QColor("#fff6c9")
        halo.setAlphaF(min(1.0, glow) * 0.55)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(halo)
        p.drawEllipse(QPointF(0, -h * 0.5), w * (0.8 + glow * 0.3), h * (0.7 + glow * 0.3))
    body = QColor(glass)
    body.setAlpha(alpha)
    edge = QColor(glass).darker(160)
    p.setPen(QPen(edge, max(2.0, size * 0.035)))
    p.setBrush(body)
    p.drawRoundedRect(QRectF(-w / 2, -h * 0.86, w, h * 0.86), w * 0.22, w * 0.22)
    p.setPen(Qt.PenStyle.NoPen)
    shine = QColor(255, 255, 255, 120)
    p.setBrush(shine)
    p.drawRoundedRect(QRectF(-w * 0.34, -h * 0.74, w * 0.1, h * 0.5), w * 0.05, w * 0.05)
    p.setBrush(QColor(lid))
    p.setPen(QPen(QColor(lid).darker(150), max(2.0, size * 0.03)))
    p.drawRoundedRect(QRectF(-w * 0.42, -h - lid_up, w * 0.84, h * 0.16), w * 0.06, w * 0.06)
    p.restore()


def _sparks(p, cx: float, cy: float, at: float, reach: float, colour: str, count: int = 8) -> None:
    """A ring of little stars flying out and fading (at: 0..1)."""
    import math

    from PySide6.QtCore import QPointF, Qt
    from PySide6.QtGui import QColor

    if not 0 <= at < 1:
        return
    shade = QColor(colour)
    shade.setAlphaF(1 - at)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(shade)
    out = reach * _ease_out(at)
    dot = max(3.0, reach * 0.07 * (1 - at * 0.6))
    for i in range(count):
        a = math.tau * i / count + 0.3
        p.drawEllipse(QPointF(cx + math.cos(a) * out, cy + math.sin(a) * out), dot, dot)


def _draw_move(p, picture, move: tuple) -> None:
    """One frame of a move above the card: the critter's art box is (W - ART) / 2, 0, ART, ART."""
    import math

    from PySide6.QtCore import QRectF

    kind, at, jar = move
    cx, cy, floor = W / 2, ART / 2, ART * 0.96

    def critter(scale: float, dx: float = 0.0, dy: float = 0.0, fade: float = 1.0) -> None:
        if picture is None or scale <= 0.01 or fade <= 0.01:
            return
        side = ART * scale
        p.save()
        p.setOpacity(max(0.0, min(1.0, fade)))
        p.drawImage(QRectF(cx + dx - side / 2, floor + dy - side * 0.98, side, side), picture,
                    QRectF(0, 0, picture.width(), picture.height()))
        p.restore()

    if kind == "spawn":  # a puff, then it pops up out of it
        _sparks(p, cx, floor - ART * 0.2, at / 0.8, ART * 0.55, "#e9f7d9", 10)
        critter(_ease_back(at / 0.55), fade=at / 0.2)
        return
    if kind == "run":  # hops off to the left and fades
        hop = abs(math.sin(at * math.tau * 2.2)) * ART * 0.12
        critter(1.0, dx=-W * 0.55 * _ease_out(at / MOVE_S["run"]) ** 1.4, dy=-hop, fade=(MOVE_S["run"] - at) / 0.35)
        return
    jar_size = ART * 0.42
    if at < FLY_S:  # the Jar arcs in from the right, turning
        k = at / FLY_S
        x = W - 40 + (cx - (W - 40)) * k
        y = floor - math.sin(k * math.pi) * ART * 0.55 + (1 - k) * -ART * 0.1
        critter(1.0)
        _jar(p, x, y, jar_size * (0.8 + 0.2 * k), jar, turn=-360 * k)
        return
    if at < FLY_S + PULL_S:  # a flash: the critter shrinks into it
        k = (at - FLY_S) / PULL_S
        critter(1 - _ease_out(k), dy=-ART * 0.1 * k, fade=1 - k * 0.6)
        _sparks(p, cx, floor - jar_size * 0.5, k, ART * 0.3, "#ffffff", 6)
        _jar(p, cx, floor, jar_size, jar, glow=1 - k)
        return
    if at < SHUT_AT:  # three wobbles
        k = (at - FLY_S - PULL_S) / WOBBLE_S
        turn = math.sin(k * math.tau * 3) * 14 * (1 - abs(math.sin(k * math.pi * 3)) * 0.3)
        _jar(p, cx, floor, jar_size, jar, turn=turn)
        return
    k = at - SHUT_AT
    if kind == "caught":  # it clicks shut: stars and a glow
        _jar(p, cx, floor, jar_size, jar, glow=max(0.0, 1 - k / 0.8))
        _sparks(p, cx, floor - jar_size * 0.55, k / 0.8, ART * 0.45, "#ffe27a", 12)
        return
    # missed or fled: the lid pops and the critter springs back out
    _jar(p, cx, floor, jar_size, jar, lid_up=ART * 0.35 * _ease_out(k / 0.3), turn=8 * math.sin(k * 30) * max(0, 1 - k * 3))
    if kind == "missed" or k < 0.5:
        critter(_ease_back(k / 0.45), fade=k / 0.1)
    else:  # fled: then off it runs
        r = k - 0.5
        hop = abs(math.sin(r * math.tau * 2.2)) * ART * 0.12
        critter(1.0, dx=-W * 0.55 * _ease_out(r / 0.9) ** 1.4, dy=-hop, fade=(0.9 - r) / 0.3)


_PLATES: dict[tuple, Any] = {}


RARITY_COLOURS = {"common": "#4fd88f", "uncommon": "#5ec8f2", "rare": "#c79bff", "guardian": "#f4cc63",
                  "glimmer": "#f4cc63"}  # (173) the rarity chip's colour


def paint(card: tuple, settings: dict[str, Any], detail: float = 1.0, move: tuple = ()):
    """The critter's picture over its card, W x TALL box units; move: one frame of a move (moving())."""
    from PySide6.QtCore import QRectF

    art, glimmer, big, small, vine = card
    look = cards.look_of(settings)
    key = (big, small, vine, look.key, detail)
    held = _PLATES.get(key)  # each frame of a move draws the same card: painted once
    if held is None:
        caught = " caught " in cards.plain(big)
        critter = next((c for c in village() if c.art == art), None)
        rarity = critter.rarity if critter is not None else ""
        chip = "Glimmer" if glimmer else ("" if caught else rarity.title())
        shown = cards.Words(big, small, vine=vine, eyebrow="Caught" if caught else "Critter Visit", chip=chip,
                            chip_colour=RARITY_COLOURS.get("glimmer" if glimmer else rarity, ""))  # (173)
        width = min(W, cards.house(shown, look, 18, 40))  # one box size (user 2026-12-08)
        held = _PLATES[key] = (width, cards.paint(width, shown, detail=detail, look=look))
        while len(_PLATES) > 6:
            _PLATES.pop(next(iter(_PLATES)))
    width, plate = held
    image, p = painted.canvas(W, TALL, detail)
    picture = _picture(art, glimmer) or (_picture(STATE.visit.critter.art, glimmer) if move and STATE.visit else None)
    if move:
        _draw_move(p, picture, move)
    elif picture is not None:
        p.drawImage(QRectF((W - ART) / 2, 0, ART, ART), picture, QRectF(0, 0, picture.width(), picture.height()))
    p.drawImage(QRectF((W - width) / 2, ART, width, H), plate, QRectF(0, 0, plate.width(), plate.height()))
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


@register(KIND)
class CritterCatchSource(Source):
    label = "Critter Catch"
    defaults = {"command": "catch", "chat_throws": True, "chat_cooldown": 30, "jar_rewards": True,
                "jar_cost": 500, "honey_cost": 1500, "moon_cost": 4000, "jar_title": "Throw a Jar",
                "honey_title": "Throw a Honey Jar", "moon_title": "Throw a Moon Jar", "wait_min": 6, "wait_max": 12,
                "first_only": False, "catch_cap": 90, "guardian_cap": 25, "glimmer_odds": 200,
                "common_share": 55, "uncommon_share": 30, "rare_share": 12, "guardian_share": 3,
                "guardians_per_month": 3, "monthly_reset": True, "chat_replies": True, "journal_entry": True, "catch_again": False, "say_misses": False,
                "text_color": "#f2f7f3", "card_color": "#151c19e0", "accent_color": "#8fd46b", "font": "",
                "text_scale": 100, "corners": "leaf", "show_badge": False, "custom_look": "",
                "spawn_sound": True, "sound_level": 80}
    ranges = {"chat_cooldown": (0, 3600, 5, "s"), "jar_cost": (1, 1_000_000, 100, ""),
              "honey_cost": (1, 1_000_000, 100, ""), "moon_cost": (1, 1_000_000, 100, ""),
              "wait_min": (1, 240, 1, "min"), "wait_max": (1, 240, 1, "min"), "catch_cap": (1, 100, 1, "%"),
              "guardian_cap": (1, 100, 1, "%"), "glimmer_odds": (0, 100000, 10, ""),
              "common_share": (0, 1000, 1, ""), "uncommon_share": (0, 1000, 1, ""), "rare_share": (0, 1000, 1, ""),
              "guardian_share": (0, 1000, 1, ""), "guardians_per_month": (0, 100, 1, ""),
              "sound_level": (0, 200, 5, "%")}
    # (user 2026-12-05 "all plugins need a v1 makeover") titled cards on Settings, units beside the boxes
    cards = (
        ("Catching", ("command", "chat_throws", "chat_cooldown", "first_only", "catch_again")),
        ("Channel Point Jars", ("jar_cost", "honey_cost", "moon_cost")),
        ("Visits", ("wait_min", "wait_max", "common_share", "uncommon_share", "rare_share", "guardian_share",
                    "guardians_per_month", "glimmer_odds")),
        ("Catch Chance", ("catch_cap", "guardian_cap")),
        ("Chat", ("chat_replies", "journal_entry", "say_misses", "monthly_reset")),
        ("Sound", ("spawn_sound", "sound_level")),
    )
    card_switches = {"Channel Point Jars": "jar_rewards"}
    shows_when = {"chat_cooldown": ("chat_throws", (True,)), "jar_cost": ("jar_rewards", (True,)),
                  "honey_cost": ("jar_rewards", (True,)), "moon_cost": ("jar_rewards", (True,)),
                  "sound_level": ("spawn_sound", (True,))}
    sleeps = True
    keeps_picture = True
    sharp = True
    own_sprig = (W, TALL)
    own_sprig_corner = "right"
    own_sprig_height = 0.32
    channel_order = painted.Frame.channel_order

    @classmethod
    def sample(cls, settings: dict[str, Any], detail: float = 1.0, simulation: str | None = None):
        """A wild critter's visit, or (a Simulate pick) a catch (the pop-up's Preview): nothing is spawned."""
        card = cls._sample_card({**cls.defaults, **settings}, simulation)
        return paint(card, {**cls.defaults, **settings}, detail) if card else None

    @classmethod
    def simulations(cls, settings: dict[str, Any]) -> list[tuple[str, str, str]]:
        s = {**cls.defaults, **settings}
        out = [("twitch:visit", "Critter Visit", "twitch")]
        if s.get("jar_rewards", True):
            out.append(("twitch:redeem", "Jar Throw", "twitch"))
        if s.get("chat_throws", True):
            out += [(f"{p}:chat", f"!{str(s.get('command') or 'catch').lstrip('!')} in Chat", p)
                    for p in ("twitch", "youtube", "kick")]
        return out

    def simulate(self, simulation: str) -> bool:
        """The visit or catch on this leaf for a few seconds: nothing spawned, caught, rewarded or said in chat."""
        if simulation not in {sid for sid, _, _ in self.simulations(self.settings)}:
            return False
        card = self._sample_card({**self.defaults, **self.settings}, simulation)
        if not card:
            return False
        self._trial.show(card, 8)
        self._hidden = False
        return True

    @classmethod
    def _sample_card(cls, s: dict[str, Any], simulation: str | None) -> tuple:
        from sprigcast.community import SAMPLE_NAMES

        critter = find("moplet") or next(iter(village()), None)
        if critter is None:
            return ()
        if simulation and not simulation.endswith(":visit"):
            return critter.art, False, f"{cards.marked(SAMPLE_NAMES[1])} caught {critter.name}!", f"Field Journal #{critter.number}", None
        return critter.art, False, f"A wild {cards.marked(critter.name)}!", f"{critter.rarity.title()} · {_hint(s)}", 0.7

    def __init__(self, source_id: str, settings: dict[str, Any]):
        super().__init__(source_id, settings)
        self._trial = community.Trial()  # a Simulate moment (simulate)
        self._frame = painted.Frame()
        self._card = painted.Aside(self._frame)
        self._hidden = False
        self.status = "waiting"
        self._heard_call = STATE.call[0] if STATE.call else 0  # a call made before this leaf came isn't played
        self._sound: np.ndarray | None = None  # the call playing, read by the mixer thread
        self._sound_at = 0
        self._quiet: np.ndarray | None = None

    @property
    def size(self) -> tuple[int, int]:
        return W, TALL

    def update(self, settings: dict[str, Any]) -> None:
        super().update(settings)
        self._hidden = False
        self._card.forget()

    def sleep(self) -> None:
        self._frame.release()
        self._sound = None

    def video_frame(self) -> np.ndarray | None:
        card = self._trial.now() or STATE.card
        visit = STATE.visit
        self.status = community.taken_words(r.title for r in REWARDS.values()) or (
            f"{visit.critter.name} is here" if visit is not None and visit.status == "wild"
            else "paused" if STATE.paused else "waiting")
        if not card:
            if self._hidden:
                return None
            self._hidden = True
            self._card.drop()
            self._frame.release()
            return painted.clear_frame(W, TALL)
        self._hidden = False
        move = () if self._trial.now() else moving()
        step = (move[0], int(move[1] * FPS), move[2]) if move else ()  # a new picture 30 times a second
        key = (card, cards.look_of(self.settings).key, self.detail, step)
        if move:
            move = (move[0], step[1] / FPS, move[2])
        return self._card.picture(key, paint, card, dict(self.settings), self.detail, move)

    # Sound (mixer thread) -------------------------------------------------------------------------------------

    def read_block(self, count: int) -> np.ndarray:
        call = STATE.call
        if call and call[0] != self._heard_call:
            self._heard_call = call[0]
            if self.settings.get("spawn_sound", True):
                self._sound, self._sound_at = call[1], 0
        sound = self._sound
        if sound is None:
            if self._quiet is None or len(self._quiet) != count:
                self._quiet = np.zeros((count, 2), dtype=np.float32)
            return self._quiet
        at = self._sound_at
        block = sound[at:at + count]
        self._sound_at = at + count
        if len(block) < count:
            self._sound = None
            block = np.concatenate([block, np.zeros((count - len(block), 2), dtype=np.float32)])
        level = number(self.settings, "sound_level", 80, 0, 200) / 100
        return block * level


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
