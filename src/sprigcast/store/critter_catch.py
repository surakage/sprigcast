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
from sprigcast.core import showing as on_screen
from sprigcast.core.source import Source, register
from sprigcast.events import EVENT_READERS, EVENTS, StreamEvent
from sprigcast.plugin_hooks import output_since, register_hotkeys, register_item_menu

log = logging.getLogger(__name__)

PLUGIN = {"id": "critter_catch", "name": "Critter Catch", "version": 12, "adds": "Source",
          "platforms": ("twitch", "youtube", "kick"),
          "works_with": "Twitch and Kick channel rewards, and YouTube chat",
          "about": "Wild Village Critters wander onto your stream; viewers throw Jars to fill their Field Journal.",
          "new": "Jars use rewards you pick (made in Tools > Rewards), on Twitch and Kick. It no longer makes its own; "
                 "the ones it made before stay picked."}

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
    card: tuple = ()  # what the stage shows now (card_now) or ()
    moves: list = field(default_factory=list)  # moves to draw: (kind, start (time.monotonic()), jar, result, Keeper)
    call: tuple = ()  # the newest spawn call: (count, sound) — each leaf plays a new one once


JOURNAL = Journal(community.data_file("critter-catch.json"))
STATE = State()
REWARDS: dict[str, community.OwnReward] = {}  # jar -> its reward
KICK_REWARDS: dict = {}  # jar -> its Kick reward (community.KickReward, Root PR 1367)
_OPEN: dict[str, bool] = {}  # jar -> shown to viewers, as last told to Twitch
_SETTINGS: dict[str, Any] = {}
_SEEN: list = [-1, None]  # chat FEED version and the time of the newest line read (None: not read yet)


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
    title = str(settings.get("jar_title") or REWARD_TITLE.format(jar="Jar")).strip()
    if place == "kick":
        return f"Redeem \"{title}\" in Kick's channel rewards to catch it."
    if place != "twitch":
        return f"Type {command} to throw a Jar."
    rewards = settings.get("jar_rewards", True)
    if rewards and settings.get("twitch_typed", False):
        return f"Redeem \"{title}\" with your channel points or type {command} to catch it."
    if rewards:
        return f"Redeem \"{title}\" with your channel points to catch it."
    return f"Type {command} to throw a Jar."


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
    try:  # made here, not on the mixer thread
        STATE.call = (STATE.call[0] + 1 if STATE.call else 1, call_of(critter, glimmer))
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
    """One Jar: "caught", "missed" or "fled" when it was thrown, else why not ("none", "already", "cooldown")."""
    rng = rng or random
    visit = STATE.visit
    def say(text: str) -> None:  # (user 2026-12-08) answered in the chat it came from
        _say(settings, text, key.partition(":")[0] or "twitch")

    if visit is None or visit.status != "wild":
        if not paid:
            say(community.words(NONE_HERE, name=name))
        return "none"
    if now >= visit.ends:
        end(settings, now)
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
        say(community.words(said, count=count, total=len(village()), **words))
        if not have and not visit.entry_said and settings.get("journal_entry", True):  # new to their journal
            visit.entry_said = True
            say(community.words(ENTRY, number=critter.number, critter=critter.name, entry=critter.entry))
        _queue("throw", jar, "caught", name, now=now)
        if settings.get("first_only", False):
            end(settings, now, "caught")
        return "caught"
    if rng.randrange(100) < FLEE[critter.rarity]:
        visit.line = f"It broke out of {name}'s {jar_name}!"
        _queue("throw", jar, "fled", name, now=now)
        end(settings, now, "fled")
        say(community.words(FLED, **words))
        return "fled"
    visit.line, visit.line_until = f"It broke out of {name}'s {jar_name}!", now + RESULT_S
    _queue("throw", jar, "missed", name, now=now)
    if settings.get("say_misses", False):
        say(community.words(MISSED, **words))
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
    live(output_since("stream") is not None and (_twitch_signed_in() or _youtube_chat()), settings, now)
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
            title = str(settings.get(f"{jar}_title") or first).strip() or first
            reward = REWARDS.setdefault(jar, community.OwnReward(first, cost, prompt, key=f"critter_catch:{jar}"))
            reward.ensure(title, int(number(settings, f"{jar}_cost", cost, 1, 1_000_000)),
                          picked=settings.get(f"{jar}_reward_id"))
    kick_reward = getattr(community, "KickReward", None)  # (Root PR 1367) Kick channel rewards
    if kick_reward is not None and settings.get("kick_jars", True):
        for jar, (jar_name, _bonus, cost, prompt) in JARS.items():
            first = REWARD_TITLE.format(jar=jar_name)
            title = str(settings.get(f"{jar}_title") or first).strip() or first
            reward = KICK_REWARDS.setdefault(jar, kick_reward(first, cost, prompt, key=f"critter_catch:kick:{jar}"))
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
WALK_S, LEAVE_S = 1.5, 0.9
SHOW_S, FLY_S, LAND_S, LID_S, SWIRL_S, SHUT_S, REST_S = 0.25, 0.8, 0.22, 0.2, 0.7, 0.16, 0.25
PRE_S = SHOW_S + FLY_S + LAND_S + LID_S + SWIRL_S + SHUT_S + REST_S  # 2.58 s until the first wobble
WOBBLE_S, WOBBLE_GAP_S = 0.52, 0.38
WOBBLES = {"caught": 3, "missed": 2, "fled": 1}
BANNER_S = 2.6
FIELD_W = ART * 2.3  # the stage's width in use, from its right edge
WALK_FROM = FIELD_W / ART - 1.0  # in ART units left of its spot: the field's left edge, still inside the leaf
JAR_W = ART * 0.26
JAR_H = JAR_W * 4 / 3
JAR_LOOK = {"jar": ("#cfeee6", 0.38, "#9a6a3c", "#e8d6b0", "#7bc96f"),
            "honey": ("#f4b13a", 0.55, "#e2b23a", "#fff0c2", "#f0a92e"),
            "moon": ("#a9d4ff", 0.5, "#d9def0", "#2a3a66", "#fff8d6")}
CHIP_INK = {"common": "#ffffff", "uncommon": "#9fe0a8", "rare": "#8fc6ff", "guardian": "#f2c94c", "glimmer": "#f2c94c"}


def _move_length(kind: str, result: str = "") -> float:
    if kind == "spawn":
        return WALK_S + 0.9
    if kind == "run":
        return LEAVE_S
    told = PRE_S + WOBBLES.get(result, 2) * (WOBBLE_S + WOBBLE_GAP_S)
    return told + BANNER_S + (0.0 if result == "caught" else 0.87)


def _queue(kind: str, jar: str = "", result: str = "", keeper: str = "", now: float | None = None) -> None:
    """A move to play: a walk-in plays now; throws and the walk-off wait for the move before them."""
    now = time.monotonic() if now is None else now  # the caller's clock, so moves and visits keep one time
    if kind == "spawn":
        STATE.moves = [(kind, now, jar, result, keeper)]
        return
    last = max((m[1] + _move_length(m[0], m[3]) for m in STATE.moves), default=now)
    STATE.moves = (STATE.moves + [(kind, max(now, last), jar, result, keeper)])[-12:]


def moving(now: float | None = None) -> tuple:
    """The move being drawn now, as (kind, seconds into it, jar, result, Keeper), or () when the stage is still."""
    t = time.monotonic() if now is None else now
    while STATE.moves and t - STATE.moves[0][1] >= _move_length(STATE.moves[0][0], STATE.moves[0][3]):
        STATE.moves.pop(0)
    if not STATE.moves or t < STATE.moves[0][1]:
        return ()
    kind, started, jar, result, keeper = STATE.moves[0]
    return kind, t - started, jar, result, keeper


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
        "spark": _bezier(.2, .7, .3, 1)}


def _keys(frames: list, at: float, ease: str = "linear") -> tuple:
    """CSS keyframes: frames [(offset 0..1, (values...))], at 0..1; the easing runs between each pair."""
    at = max(0.0, min(1.0, at))
    for (a, va), (b, vb) in zip(frames, frames[1:]):
        if at <= b:
            k = EASE[ease]((at - a) / (b - a) if b > a else 1.0)
            return tuple(x + (y - x) * k for x, y in zip(va, vb))
    return frames[-1][1]


class _Pose:
    """Where everything is in one frame of the stage."""

    def __init__(self):
        self.critter = (0.0, 0.0, 1.0, 1.0, 0.0, 1.0)  # dx, dy, scale x, scale y, turn, opacity
        self.shown = True
        self.plate = 1.0
        self.keeper = ""
        self.jar: tuple | None = None  # x, y (top left), turn, scale x, scale y, opacity, lid dx, lid dy, lid turn, glow
        self.banner: tuple | None = None  # big, small, colour, seconds into it
        self.sparks: list = []  # (x, y, at 0..1, spread, colours, count, seed)


def _pose(card: tuple, move: tuple) -> _Pose:
    import math

    pose = _Pose()
    here = card[6] if len(card) > 6 else True
    pose.shown = here
    pose.plate = 1.0 if here else 0.0
    if not move:
        return pose
    kind, at, jar, result, keeper = move
    cx, cy = W - ART / 2, TALL - ART / 2  # the critter's middle
    if kind == "spawn":  # fades in on the left of the stage, hops over to its spot, then its plate shows
        # (Dew 2026-12-08: walking in from past the right edge cut it off at the leaf's edge, so it stays inside.)
        k = at / WALK_S
        frames = [(0.0, (-WALK_FROM, 0.0))] + [(i / 6, (-WALK_FROM + i * WALK_FROM / 6, -0.08 if i % 2 else 0.0))
                                                 for i in range(1, 6)] + [(1.0, (0.0, 0.0))]
        x, y = _keys(frames, k)
        pose.critter = (x * ART, y * ART, 1.0, 1.0, 0.0, min(1.0, k / 0.25))
        pose.shown = True
        pose.plate = 0.0 if at < WALK_S else min(1.0, (at - WALK_S) / 0.3)
        if card[1] and at >= WALK_S:  # a Glimmer twinkles as it arrives
            pose.sparks.append((cx, cy - ART * 0.1, (at - WALK_S) / 0.9, ART * 0.7,
                                ("#fff3b0", "#ffd36e", "#ffffff"), 14, 3))
        return pose
    if kind == "run":  # a little hop back, then off to the left, fading before the stage ends
        k = at / LEAVE_S
        x, y = _keys([(0.0, (0.0, 0.0)), (0.2, (0.2, -0.06)), (1.0, (-WALK_FROM, 0.0))], k, "in")
        pose.critter = (x * ART, y * ART, 1.0, 1.0, 0.0, max(0.0, min(1.0, (1 - k) / 0.4)))
        pose.shown, pose.plate = True, 0.0
        return pose
    # A throw
    pose.shown, pose.plate = True, 1.0
    glimmer = bool(card[1])
    pose.keeper = keeper or JARS.get(jar, JARS["jar"])[0]
    end_x = cx - JAR_W / 2
    end_y = TALL - ART * 0.1 - JAR_H
    kx, ky = _keeper_spot(pose.keeper)
    start_x, start_y = kx - JAR_W / 2, ky - JAR_H * 0.6
    mouth_x = end_x + JAR_W / 2 - cx
    mouth_y = end_y + JAR_H * 0.15 - cy
    t = at - SHOW_S
    if t < 0:
        return pose
    if t < FLY_S:  # the Jar arcs in, turning twice
        k = t / FLY_S
        peak = min(start_y, end_y) - ART * 0.6
        y = (1 - k) ** 2 * start_y + 2 * (1 - k) * k * peak + k * k * end_y
        pose.jar = (start_x + (end_x - start_x) * k, y, 720 * k, 1, 1, 1, 0, 0, 0, 0)
        return pose
    t -= FLY_S
    jar_at = (end_x, end_y)

    def jar(turn=0.0, sx=1.0, sy=1.0, op=1.0, lid=(0.0, 0.0, 0.0), glow=0.0, x=None, y=None):
        pose.jar = (jar_at[0] if x is None else x, jar_at[1] if y is None else y, turn, sx, sy, op, *lid, glow)

    lid_open = (-0.3, -0.9, -35.0)
    if t < LAND_S:  # lands with a squash
        sx, sy = _keys([(0, (1, 1)), (0.5, (1.12, 0.9)), (1, (1, 1))], t / LAND_S, "ease")
        jar(sx=sx, sy=sy)
        return pose
    t -= LAND_S
    if t < LID_S:  # the lid flips open
        jar(lid=_keys([(0, (0, 0, 0)), (1, lid_open)], t / LID_S, "pop"))
        return pose
    t -= LID_S
    if t < SWIRL_S:  # the critter swirls into it
        k = t / SWIRL_S
        dx, dy, s, turn, op = _keys([(0, (0, 0, 1, 0, 1)), (0.4, (mouth_x * 0.4, mouth_y * 0.3, 0.7, -120, 1)),
                                     (1, (mouth_x, mouth_y, 0.05, -540, 0.6))], k, "in")
        pose.critter = (dx, dy, s, s, turn, op)
        pose.plate = max(0.0, 1 - k / 0.3)
        jar(lid=lid_open)
        pose.sparks.append((end_x + JAR_W / 2, end_y + JAR_H * 0.2, k * SWIRL_S / 1.0, ART * 0.5,
                            ("#e8fff6", "#b6e37a", "#ffffff"), 10, 5))
        return pose
    t -= SWIRL_S
    pose.shown, pose.plate = False, 0.0
    swirl_sparks = (end_x + JAR_W / 2, end_y + JAR_H * 0.2, (t + SWIRL_S) / 1.0, ART * 0.5,
                    ("#e8fff6", "#b6e37a", "#ffffff"), 10, 5)
    if t < SHUT_S + REST_S:  # the lid shuts, a breath
        jar(lid=_keys([(0, lid_open), (1, (0, 0, 0))], t / SHUT_S, "in"))
        pose.sparks.append(swirl_sparks)
        return pose
    t -= SHUT_S + REST_S
    wobbles = WOBBLES.get(result, 2)
    each = WOBBLE_S + WOBBLE_GAP_S
    if t < wobbles * each:  # it wobbles
        n, w = divmod(t, each)
        turn = _keys([(0, (0,)), (0.3, (-16,)), (0.65, (14,)), (1, (0,))], w / WOBBLE_S, "in-out")[0] \
            if w < WOBBLE_S else 0.0
        jar(turn=turn)
        if w >= WOBBLE_S:
            pose.sparks.append((end_x + JAR_W / 2, end_y, (w - WOBBLE_S) / 0.9, JAR_W * 0.7, ("#ffffff",), 3,
                                11 + int(n)))
        return pose
    t -= wobbles * each
    name = next((c.name for c in village() if c.art == card[0]), "")
    if result == "caught":
        pose.banner = ("Caught!", f"{keeper} · {name}" if keeper else name, "#f2c94c" if glimmer else "#b6e37a", t)
        pose.sparks.append((end_x + JAR_W / 2, end_y + JAR_H / 2, t / 1.1, ART * 1.1,
                            ("#fff3b0", "#ffd36e", "#ffffff", "#f2c94c") if glimmer
                            else ("#b6e37a", "#7bc96f", "#ffffff", "#f2c94c"), 30 if glimmer else 20, 17))
        glow = min(1.0, t / 0.4)
        if t < 0.9:
            jar(glow=glow)
            return pose
        t2 = t - 0.9
        if t2 < 0.7:  # flies home to the Keeper, smaller and fading
            hx, hy = kx - JAR_W / 2, ky - JAR_H * 0.5
            x, y, s, op = _keys([(0, (end_x, end_y, 1, 1)), (0.5, ((end_x + hx) / 2, end_y - ART * 0.4, 0.7, 1)),
                                 (1, (hx, hy, 0.25, 0))], t2 / 0.7, "in")
            jar(sx=s, sy=s, op=op, glow=1.0, x=x, y=y)
            return pose
        pose.keeper = ""
        if here:  # still wild: it pops back for the next Keeper
            k = (t2 - 0.7) / 0.5
            s, op = _keys([(0, (0.2, 0)), (0.7, (1.06, 1)), (1, (1, 1))], k, "out")
            pose.shown, pose.critter, pose.plate = True, (0, 0, s, s, 0, op), min(1.0, max(0.0, k))
        return pose
    # missed or fled: the lid pops off and the critter springs back out
    fled = result == "fled"
    pose.banner = None
    if t < 0.22:
        jar(lid=_keys([(0, (0, 0, 0)), (1, (0.4, -1.4, 50))], t / 0.22, "out"))
        return pose
    t -= 0.22
    lid_gone = (0.4, -1.4, 50.0)
    if t < 0.65:
        k = t / 0.65
        dx, dy, sx, sy = _keys([(0, (mouth_x, mouth_y, 0.05, 0.05)), (0.55, (mouth_x * 0.5, mouth_y - ART * 0.3, 0.8, 0.8)),
                                (0.85, (0, 0, 1.06, 0.94)), (1, (0, 0, 1, 1))], k, "out")
        pose.shown, pose.critter = True, (dx, dy, sx, sy, 0, 1)
        op, drop = _keys([(0, (1, 0)), (1, (0, 10))], k / (0.5 / 0.65), "ease")
        jar(op=op, y=end_y + drop, lid=lid_gone)
        return pose
    t -= 0.65
    pose.keeper = ""
    pose.shown = True
    pose.banner = ("It ran off!" if fled else "Broke free!", f"{name} · {keeper}" if keeper and not fled else name,
                   "#ffd2c8", t)
    if fled:
        pose.plate = 0.0
        if t >= 0.5:
            k = (t - 0.5) / 0.8
            x, y = _keys([(0, (0, 0)), (0.2, (0.2, -0.06)), (1, (-WALK_FROM, 0))], k, "in")
            pose.critter = (x * ART, y * ART, 1, 1, 0, max(0.0, min(1.0, (1 - k) / 0.4)))
            pose.shown = t < 1.3
    else:
        pose.plate = 0.0 if t < 0.7 else min(1.0, (t - 0.7) / 0.3)
    return pose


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


def _draw_jar(p, jar: str, pose_jar: tuple) -> None:
    """StreamBridge's Jar (60 x 80 drawing): glass, a shine, a label band with its mark, the lid."""
    from PySide6.QtCore import QPointF, QRectF, Qt
    from PySide6.QtGui import QColor, QPainterPath, QPen

    x, y, turn, sx, sy, op, lid_dx, lid_dy, lid_turn, glow = pose_jar
    glass, alpha, lid, band, mark = JAR_LOOK.get(jar, JAR_LOOK["jar"])
    k = JAR_W / 60
    p.save()
    p.setOpacity(max(0.0, min(1.0, op)))
    p.translate(x + JAR_W / 2, y + JAR_H / 2)
    p.rotate(turn)
    p.scale(sx * k, sy * k)
    p.translate(-30, -40)
    ink = QColor("#16211a")
    if glow > 0:
        halo = QColor("#b6e37a")
        halo.setAlphaF(0.5 * glow)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(halo)
        p.drawEllipse(QPointF(30, 46), 30 + 10 * glow, 38 + 10 * glow)
    body = QPainterPath()
    body.moveTo(12, 22)
    body.cubicTo(8, 26, 8, 30, 8, 36)
    body.lineTo(8, 66)
    body.cubicTo(8, 74, 14, 78, 22, 78)
    body.lineTo(38, 78)
    body.cubicTo(46, 78, 52, 74, 52, 66)
    body.lineTo(52, 36)
    body.cubicTo(52, 30, 52, 26, 48, 22)
    body.closeSubpath()
    fill = QColor(glass)
    fill.setAlphaF(alpha)
    pen = QPen(ink, 3.2)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    p.setPen(pen)
    p.setBrush(fill)
    p.drawPath(body)
    shine = QPainterPath()
    shine.moveTo(15, 30)
    shine.cubicTo(13, 40, 13, 56, 15, 68)
    white = QColor(255, 255, 255, 140)
    sp = QPen(white, 3)
    sp.setCapStyle(Qt.PenCapStyle.RoundCap)
    p.setPen(sp)
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawPath(shine)
    label = QColor(band)
    label.setAlphaF(0.9)
    p.setPen(QPen(ink, 2))
    p.setBrush(label)
    p.drawRoundedRect(QRectF(16, 30, 28, 22), 4, 4)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(mark))
    p.drawEllipse(QPointF(30, 41), 6, 4.5)
    p.save()  # the lid turns about its bottom left corner
    p.translate(9 + lid_dx * 42, 23 + lid_dy * 13)
    p.rotate(lid_turn)
    p.setPen(QPen(ink, 3.2))
    p.setBrush(QColor(lid))
    p.drawRoundedRect(QRectF(0, -13, 42, 13), 4, 4)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(255, 255, 255, 77))
    p.drawRoundedRect(QRectF(3, -10, 36, 3), 1.5, 1.5)
    p.restore()
    p.restore()


def paint(card: tuple, settings: dict[str, Any], detail: float = 1.0, move: tuple = ()):
    """The stage, W x TALL box units: the critter, its name plate, and one frame of a move (moving())."""
    from PySide6.QtCore import QPointF, QRectF, Qt
    from PySide6.QtGui import QColor, QFontMetricsF, QPen, QRadialGradient

    image, p = painted.canvas(W, TALL, detail)
    if not card:
        p.end()
        return image
    art, glimmer, name, chip, rarity, share = card[:6]
    pose = _pose(card, move)
    ax, ay = W - ART, TALL - ART
    # The name plate above the critter: its name, a chip (rarity and type), the time left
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
    # The Keeper's pill, bottom left, while their Jar is out
    if pose.keeper:
        font = _font(ART * 0.065, 800)
        m = QFontMetricsF(font)
        kw = _keeper_width(pose.keeper)
        box = QRectF(W - FIELD_W, TALL - ART * 0.06 - _KEEPER_H, kw, _KEEPER_H)
        p.setPen(QPen(QColor(255, 255, 255, 46), 1))
        p.setBrush(QColor(10, 18, 13, 209))
        p.drawRoundedRect(box, _KEEPER_H / 2, _KEEPER_H / 2)
        p.setFont(font)
        p.setPen(QColor("#ffffff"))
        p.drawText(QPointF(box.left() + 14, box.center().y() + m.capHeight() / 2),
                   m.elidedText(pose.keeper, Qt.TextElideMode.ElideRight, kw - 28))
    # The critter
    picture = _picture(art, glimmer)
    if pose.shown and picture is not None:
        dx, dy, sx, sy, turn, op = pose.critter
        if op > 0.01 and sx > 0.01:
            p.save()
            p.setOpacity(min(1.0, op))
            p.translate(ax + ART / 2 + dx, ay + ART / 2 + dy)
            p.rotate(turn)
            p.scale(sx, sy)
            if glimmer:  # a soft golden glow behind a Glimmer
                g = QRadialGradient(QPointF(0, 0), ART * 0.45)
                g.setColorAt(0, QColor(255, 240, 180, 90))
                g.setColorAt(1, QColor(255, 240, 180, 0))
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(g)
                p.drawEllipse(QPointF(0, 0), ART * 0.45, ART * 0.45)
            p.drawImage(QRectF(-ART / 2, -ART / 2, ART, ART), picture, QRectF(0, 0, picture.width(), picture.height()))
            p.restore()
    if pose.jar is not None:
        _draw_jar(p, move[2] if move else "jar", pose.jar)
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



def _editing_picture(cls, settings: dict[str, Any], detail: float):
    """(Dew, 0.6 test build 2: the plugin's sprig showed nothing in Build) its Preview sample, so the streamer sees
    where it sits while editing; nothing of it goes out (showing.EDITING is off once a stream or recording runs)."""
    return cls.sample(settings, detail)

@register(KIND)
class CritterCatchSource(Source):
    label = "Critter Catch"
    defaults = {"command": "catch", "chat_throws": True, "twitch_typed": False, "kick_jars": True, "chat_cooldown": 30, "jar_rewards": True,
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
        ("Catching", ("command", "chat_throws", "twitch_typed", "chat_cooldown", "first_only", "catch_again")),
        ("Channel Point Jars", ("jar_cost", "honey_cost", "moon_cost", "kick_jars")),
        ("Visits", ("wait_min", "wait_max", "common_share", "uncommon_share", "rare_share", "guardian_share",
                    "guardians_per_month", "glimmer_odds")),
        ("Catch Chance", ("catch_cap", "guardian_cap")),
        ("Chat", ("chat_replies", "journal_entry", "say_misses", "monthly_reset")),
        ("Sound", ("spawn_sound", "sound_level")),
    )
    card_switches = {"Channel Point Jars": "jar_rewards"}
    labels = {"chat_throws": "YouTube Chat Throws", "twitch_typed": "Twitch Chat Throws Too", "kick_jars": "Kick Jars"}
    shows_when = {"jar_cost": ("jar_rewards", (True,)),
                  "honey_cost": ("jar_rewards", (True,)), "moon_cost": ("jar_rewards", (True,)),
                  "sound_level": ("spawn_sound", (True,))}
    sleeps = True
    keeps_picture = True
    sharp = True
    own_sprig = (W, TALL)
    own_sprig_corner = "right"
    own_sprig_height = 0.26  # (user 2026-12-08) not overbearing
    channel_order = painted.Frame.channel_order

    @classmethod
    def sample(cls, settings: dict[str, Any], detail: float = 1.0, simulation: str | None = None):
        """A wild critter standing on the stage, or (a Simulate pick) its Jar landing: nothing is spawned."""
        from sprigcast.community import SAMPLE_NAMES

        card = cls._sample_card({**cls.defaults, **settings}, simulation)
        if not card:
            return None
        if simulation and not simulation.endswith(":visit"):  # the moment it's caught
            at = PRE_S + WOBBLES["caught"] * (WOBBLE_S + WOBBLE_GAP_S) + 0.5
            return paint(card, {**cls.defaults, **settings}, detail, ("throw", at, "jar", "caught", SAMPLE_NAMES[1]))
        return paint(card, {**cls.defaults, **settings}, detail)

    @classmethod
    def simulations(cls, settings: dict[str, Any]) -> list[tuple[str, str, str]]:
        s = {**cls.defaults, **settings}
        out = [("twitch:visit", "Critter Visit", "twitch")]
        if s.get("jar_rewards", True):
            out.append(("twitch:redeem", "Jar Throw", "twitch"))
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
        if not card and on_screen.EDITING:  # Build, nothing going out: the sample shows where it sits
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
        step = (move[0], int(move[1] * MOVE_FPS), *move[2:]) if move else ()  # a new picture 30 times a second
        key = (card, self.detail, step)
        if move:
            move = (move[0], step[1] / MOVE_FPS, *move[2:])
        return self._card.picture(key, paint, card, dict(self.settings), self.detail, move)

    def _sim_move(self) -> tuple:
        """A Simulate pick's move on this leaf only: the walk-in, or a Jar caught."""
        if not self._sim:
            return ()
        started, kind, keeper = self._sim
        at = time.monotonic() - started
        length = _move_length(kind, "caught")
        if at >= length:
            return ()
        return (kind, at, "jar", "caught", keeper) if kind == "throw" else (kind, at, "", "", "")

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
