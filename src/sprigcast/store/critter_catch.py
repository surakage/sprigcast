"""Critter Catch: wild Village Critters wander onto the stream now and then, and viewers throw Baskets to catch them.

Add Critter Catch (+ → Plugins → Critter Catch) and connect Twitch, YouTube or Kick (Settings › Going Live › Destinations). While
you're live a critter wanders in every 6 to 12 minutes (Shortest / Longest wait) and stays a while (Common 90 s,
Uncommon 75, Rare 60, Guardian 120). Viewers throw Baskets: on Twitch with the channel point Baskets you pick in
Tools → Rewards (Basket, Honey Basket 1.5 times the catch chance, Moon Basket 2.5 times), or the Catch button in the
SprigCast Twitch extension (Bits), and by typing !catch only if Twitch Chat is on in its settings; on YouTube by typing
!catch (Seconds between a viewer's throws, 30); on Kick with its channel rewards. The Basket rewards are open only
while a critter is on screen; one that can't throw (the critter just left, you caught it already) is refunded.

Each throw is rolled: the critter's catch rate times the Basket, at most Highest catch chance (90%; Guardians 25%).
Everyone whose Basket lands adds it to their Field Journal (or only the first, then it leaves). A miss can scare it off
(Common 5%, Uncommon 10%, Rare 15%, Guardian 20%). Visits are shared Common 55, Uncommon 30, Rare 12, Guardian 3, at
most 3 Guardians a month, and about 1 in 200 is a shiny Glimmer (a little harder to catch). Field Journals never
reset; monthly catches start again on the 1st (Reset Each Month, on; off, they keep adding up), and the month's top
Keeper is kept. Right-click the leaf → Reset This Month (or its hotkey) starts them again by hand.

Chat: !critters [name] (the critter guide on the website), !catch, !catch journal (or !catch dex: the Critter Dex, by rarity), !catch top, !catch info Moplet (its
guide entry, once caught). A critter already in someone's Field Journal is said and not thrown at (their Basket's
points come back), unless Catch Again is on; a Glimmer of one they have is still new. Moderators and you: !catch spawn [name], !catch end,
!catch pause, !catch resume. Replies go to the chat the throw came from.

Partners (Partners Help Catch, on): a wild critter has health, by its level and kind (critter_battle.stats_at), and
its type badges and a health bar show on the stage (in Just the Critter, once it has been struck). A viewer with a
partner critter types !catch send (or presses Send Partner in the Twitch extension): the partner runs in and uses its
best strike for that matchup, which takes health off by the shared battle sums (a strong type matchup more, a weak
one less). The lower its health, the better every Basket works, up to twice the chance at a sliver (5%) of health,
still under the highest catch chance; viewers can never knock it out. About one move in three the wild critter hits
back, and a partner that runs out of health sits out the rest of that visit. A viewer's partner can go in every 20 s.
The first viewer of a visit to send a partner in gets 8 s from when
its strike lands in which they throw first. Baskets others throw meanwhile wait in line in the order they came in
and are thrown, first come first, as soon as that viewer's Basket fails or the 8 s are up (if it's caught first,
their points come back and Bits Baskets are saved). The health bar shows only once the critter has arrived, and
drops when a strike lands on the stage, which is also when its words are said. When it's caught, the others whose partners helped are named after the
caught line and each earn half the catch's Chat Bot Points (helping pays even when someone else's Basket lands).
A viewer's first !catch of a visit does both: their partner goes in, and their Basket follows by itself (Twitch refuses
the same line twice in a row). A throw works as before and needs no partner. Moves are said in chat only if Say Partner Moves In Chat is on; "worn
out" is said once.

Levels (always on, the numbers are fixed and not a setting; user 2026-12-24 "Levels should be set n can't change"): every critter turns up at a level, by how grown it is and its
family (each family grows at its own levels: a Sprout from 2 to just under the level it grows at, 12 to 24; a Bloomed
from there to just under its own, 31 to 37; an Elder from there to 12 above; one that never grows 5 to 40, a Guardian
50; high levels are the uncommon ones),
shown as "Lv 22" on screen and in chat. Each Basket is comfortable up to a level (Basket 15, Honey Basket 30, Moon
Basket any): every level above it takes 3% off the catch chance, never below a quarter of it, so a strong critter wants
a better Basket but is never impossible. The Field Journal keeps the highest level caught of each critter, and one a
Keeper already has can be thrown at again when the wild one's level is higher than theirs.

Leaves (Chat Bot Points, when Points are on): a catch pays Chat Bot Points (25), and with Rarer Critters Pay More a
Common pays that, Uncommon 2 times, Rare 4, Guardian 10, and a Glimmer twice as much again. Field Journal milestones:
25, 50, 100 and all 151 different critters each pay bonus Leaves once and give the Keeper a title (Sprout Keeper,
Grove Keeper, Forest Keeper, Village Warden), said in chat, shown by !catch journal and on the extension's Field Journal.

Migrations (on): about 1 visit in 10 starts a Migration, three critters one after another with a short wait between
and twice the Rare and Guardian odds (the Guardian limit still holds). Seasonal Critters (on): the season's type turns
up three times as often (spring Bloom, summer Ember, fall Moss, winter Night).

Stream Recap: right-click the leaf → Show Recap (or its hotkey, or crittercatch.recap) shows this stream's catches,
Glimmers and top Keeper on the stage for 20 seconds, drawn once; Recap In Chat says it in chat when the stream ends.

The 151 Village Critters come from THSV StreamBridge's Critter Catch (same artist, same rules).

Moves (user 2026-12-08, mockup "Critter Catch: Alive"; Look: Just the Critter, or Name and Timer with its plate; drawn
again 2026-12-23 as the animated critters Chat Walkers has, with 3D Baskets: critter_stage's films): a critter leaps out
with a puff, a sparkle and its own call (a short chirp made from its number, type and rarity), then breathes, blinks,
looks about and calls out now and then. A throw is a Woven Basket: it tumbles from the sky while the critter stares up at
it, its lids open and a beam of light pulls the critter up inside, kicking; it drops over the spot and rocks three times,
harder each time; caught, the flower on top opens with stars and it sits a few seconds; broke out, the Basket
breaks apart, and only then the critter springs back; a fled one bolts. Time's up: it looks
around and scurries off. Every moment has its own sound, all made from tones and noise (no sound files; Sounds, Sound
Level). Moves are drawn about 30 times a second, a waiting critter only when its picture changes (about 4 times a second,
12 while it looks about); nothing is drawn while no critter is out.

Light: a one-second look on the UI thread only while it's added; the card is painted only when its words change
(once a second while a critter's time runs down); chat read from the Chat panel's own reader; Twitch calls on a
helper thread; the Field Journals are a small file beside your settings.

Apps: crittercatch.get, crittercatch.spawn {"critter": "Moplet"}, crittercatch.end, crittercatch.pause,
crittercatch.resume, crittercatch.resetMonth, crittercatch.recap. For the phone app's page (critter_phone.py):
crittercatch.keepers, crittercatch.keeper, crittercatch.critter, crittercatch.guide, crittercatch.shop, crittercatch.picture
and the event crittercatch.changed.

A SprigCast store plugin: add it from Tools → Plugin store.
"""

from __future__ import annotations

import json
import logging
import os
import random
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np

from sprigcast import (community, critter_battle, critter_growth, critter_move_fx, critter_phone, critter_stage,
                       critter_types, partners)
from sprigcast.chat.feed import CHAT_READERS, FEED
from sprigcast.community import number
from sprigcast.control.native import ApiError, register_action, send_event
from sprigcast.core import cards, drawn, painted, system_fonts
from sprigcast.core import motion
from sprigcast.core import showing as on_screen
from sprigcast.core.source import Source, register
from sprigcast.events import EVENT_READERS, EVENTS, StreamEvent
from sprigcast.plugin_hooks import live_for_viewers, register_hotkeys, register_item_menu, register_tool

log = logging.getLogger(__name__)

PLUGIN = {"id": "critter_catch", "name": "Critter Catch", "version": 114, "adds": "Source",
          "platforms": ("twitch", "youtube", "kick"),
          "works_with": "Twitch and Kick channel rewards, and YouTube, Kick and TikTok chat",
          "needs": ("Twitch channel points for the Basket rewards (Affiliate or Partner); YouTube viewers type !catch, Kick uses its channel rewards",
                    "The SprigCast Twitch extension, for its Catch button (optional)",
                    "Bits turned on for the extension, for the Catch button (optional)",
                    "Chat Bot Points turned on, for Leaves on a catch and Field Journal milestones (optional)",
                    "TikFinity on Windows with Send TikTok Chat on, for catching from TikTok chat (optional)",),
          "about": "Wild Village Critters wander onto your stream; viewers throw Baskets to fill their Field Journal.",
          "new": "!catch is answered where Baskets are thrown with a reward, and Quick Start says when points let a chat "
                 "type it. "
                 "Before: Critter names use SprigCast's own font, so a Mac or Linux computer no longer stops a moment to "
                 "look for one it doesn't have. "
                 "Before: A chat whose stream has ended is no longer told when a critter comes or leaves. "
                 "Before: Each rarity shows its real chance, and Quick Start says how each chat plays. "
                 "Before: chances were in parts."}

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
# (user 2026-12-26 "create new basket variations with special perks n design in the same style n each basket as a
# different catch animation") Bag-only kinds (bought in the shop, never a channel reward, so not in JARS): each has
# its own film, its own light and sparkle (CATCH_LOOK) and one perk. name, times the catch chance.
SPECIAL_BASKETS = {"frost": ("Frost Basket", 1.2), "ember": ("Ember Basket", 1.2), "star": ("Star Basket", 1.0)}
BASKETS = {**{jar: (row[0], row[1]) for jar, row in JARS.items()}, **SPECIAL_BASKETS}  # every kind there is
NO_FLEE = ("frost",)  # a critter that breaks out of this one is too cold to run: it never flees from it
SCORCH = {"ember": 0.15}  # one that breaks out of this one loses this share of its full health anyway
GLIMMER_TIMES = {"star": 3.0}  # times the chance on a Glimmer (any other Basket: 0.8, they're slippery)
# (user 2026-12-24 "caught at different levels not just level 1 which increases the catch difficulty ... some are
# easier to catch with the basic, while other are harder ... not impossible but harder and would need to use a better
# basket") Numbers agreed with Fennel (Starter Critter Office).
# (07:33Z "each as different levels to evolve not set one specific level") The levels are critter_growth's, one table
# for the wild levels here and the partners' growing: a wild one never turns up past the level it would have grown at.
COMFORT = {"jar": 15, "honey": 30, "moon": 999, "frost": 22, "ember": 22, "star": 22}  # the highest level a Basket holds with no trouble
LEVEL_OFF, LEVEL_FLOOR = 0.03, 0.25  # each level above it, and the least that's left of the chance
ON_CATCH: list[Any] = []  # fn(key, name, critter, glimmer, level) on every catch (Fennel's partners); a failing one is skipped
REWARD_TITLE = "Throw a {jar}"
RESULT_S = 4.0  # a throw's result stays on the card this long
END_S = 6.0  # the card after a visit ends
MOST_KEEPERS = 2000

SPAWN = "A wild {critter} ({rarity}{level}) wandered in! {how}"
GLIMMER_SPAWN = "A shimmering Glimmer {critter} ({rarity}{level}) wandered in! {how}"
CAUGHT = "{name} caught {critter} with a {jar}! Field Journal: {count} of {total}."
GLIMMER_CAUGHT = "{name} caught a Glimmer {critter} with a {jar}! Field Journal: {count} of {total}."
ENTRY = "Field Journal #{number} {critter}: {entry}"
MISSED = "{critter} broke out of {name}'s {jar}!"
FLED = "{critter} broke out of {name}'s {jar} and scurried off into the woods."
LEFT = "{critter} wandered off. Watch for the next visitor!"
NONE_HERE = "{name}, no critter is wandering about right now. Watch the stream!"
NONE_CHAT = "{name}, no critter is wandering about right now."  # (Overlay: Hide, Chat Only)
TOO_LATE = "{name}, too late: {critter} already wandered off, so no Basket was thrown. Watch for the next visitor!"
TOO_LATE_S = 10.0  # a !catch this soon after a critter left is told it was too late (it may have been typed in time)
IN_BASKET = "{name}, {critter} is in a Basket right now. Watch the stream!"
# (user 2026-12-26 "When I did !catch i did not battle": their Basket missed without a word and another viewer caught
# it. A !catch always gets an answer now.)
NEXT_IN = " The next one comes in about {minutes} min."
HOW_HERE = "{name}, here Baskets are thrown with the \"{title}\" {reward}.{send}"
HOW_LATER = "{name}, no critter is about right now. When one comes, throw a Basket with the \"{title}\" {reward}.{next}"
SEND_HINT = " Type {command} send to send your partner in first: a worn-down critter is easier to catch."
MISS_HINT = " Type {command} send and your partner wears it down first."
MISS_HELD = " It tried to run, but the frost held it."  # (Frost Basket)
MISS_SCORCHED = " The heat wore it down to {health}% health."  # (Ember Basket)
# The Basket bag and shop (user 2026-12-26 "create a shop for baskets, when you pick a starter you start off with a set
# amount of starter baskets afterwards you got to buy with points or bits to get more"): a typed throw uses a Basket
# from the viewer's bag (their Pouch, acorn_extras: one small number per kind, nothing kept in memory here). Channel
# point, Kick and Bits Baskets are paid for as they're thrown, so those never touch the bag. Only where Chat Bot
# Points count: without points nobody could buy, so there a typed throw stays free.
STARTER_BASKETS = 10
SHOP = {"jar": 50, "honey": 150, "moon": 400}  # Chat Bot Points for one Basket (critter_items.ITEMS holds the same)
SHOP_WORD = "baskets"
BAG_ITEM, BAG_GIVEN = "bag-{jar}", "bag-given"
BUY_MOST = 25  # in one go
BAG_GIFT = "{name} got {count} starter Baskets! "
BAG = "{name} carries: {have}. Type !{word} shop for prices."
BAG_SHOP = "Shop: {prices}. {name} has {points} points. Type !{word} buy honey 2.{more}"
# (the shop holds over twenty items: one part a line, so the line stays short in every chat)
SHOP_PARTS = (("basket", ("", "baskets", "basket")), ("healing", ("heal", "healing", "health")),
              ("energy", ("moves", "move", "zest", "energy")), ("cure", ("cures", "cure", "remedies", "remedy")))
BAG_SHOP_MORE = " More: !{word} shop heal, !{word} shop moves, !{word} shop cures."
BAG_BOUGHT = "{name} bought {count} {jar} for {cost} points. In the bag: {have}."
BAG_SHORT = "{name}, {count} {jar} costs {cost} points and you have {points}."
BAG_OUT = "{name}, you're out of Baskets. Type !{word} shop to buy more with your points."
BAG_NONE = "{name}, you have no {jar} in your bag. {have}"
BAG_NEED_STARTER = "{name}, pick your starter critter first (!starter) and you get {count} Baskets to start."
JAR_WORDS = {"basket": "jar", "plain": "jar", "jar": "jar", "honey": "honey", "moon": "moon", "frost": "frost",
             "ember": "ember", "star": "star"}


def shop_open(settings: dict[str, Any], key: str) -> bool:
    """The bag counts for this viewer: the switch is on and Chat Bot Points count in their chat."""
    if not settings.get("basket_bag", True) or key.startswith("test:"):
        return False
    try:
        from sprigcast import chat_bot

        points = chat_bot.load()["points"]
        return bool(points["enabled"]) and key.split(":", 1)[0] in points["places"]
    except Exception:  # noqa: BLE001 (no chat bot yet: throws stay free)
        return False


def bag(key: str, name: str = "") -> tuple[dict[str, int], bool]:
    """Their Baskets by kind, and whether the starter Baskets were just handed over (once, with a partner)."""
    from sprigcast import acorn_extras

    mine = acorn_extras.pouch(key)
    gift = False
    if not mine.get(BAG_GIVEN) and partners.PARTNERS.partner(key) is not None:
        acorn_extras.pouch_add(key, BAG_GIVEN, 1, name)
        acorn_extras.pouch_add(key, BAG_ITEM.format(jar="jar"), STARTER_BASKETS, name)
        mine, gift = acorn_extras.pouch(key), True
    return {jar: mine.get(BAG_ITEM.format(jar=jar), 0) for jar in BASKETS}, gift


# (user 2026-12-26 "When they check in or send a message for the first time the get a free basket of 5 so they never
# run out also a message to check the shop") Their first chat line of a day while live. One number in their Pouch
# says which day they last had them; the thanks are said together, a few names a line, never line for line.
DAILY_BASKETS = 5
BAG_DAY = "bag-day"  # the day of the year (1 to 366) they last got the day's Baskets
DAILY = "{names} got {count} free Baskets for stopping by today! Type !{word} to see your bag and the shop."
DAILY_SAY_S = 20.0  # the thanks wait this long for more names
DAILY_NAMED = 6
_DAILY: dict[str, Any] = {"day": 0, "seen": set(), "names": [], "since": None, "place": "twitch"}


def daily_baskets(settings: dict[str, Any], key: str, name: str, now: float) -> bool:
    """The day's free Baskets for a viewer with a partner, on their first line of the day: True when given."""
    today = time.localtime().tm_yday
    if _DAILY["day"] != today:
        _DAILY["day"], _DAILY["seen"] = today, set()
    if key in _DAILY["seen"]:
        return False
    if len(_DAILY["seen"]) > 5000:  # (never grows with the chat: the Pouch still knows who had theirs)
        _DAILY["seen"].clear()
    _DAILY["seen"].add(key)
    if not shop_open(settings, key) or partners.PARTNERS.partner(key) is None:
        return False
    from sprigcast import acorn_extras

    mine = acorn_extras.pouch(key)
    if mine.get(BAG_DAY) == today:
        return False
    bag(key, name)  # (their starter Baskets first, if they never had them)
    # (Maple, 0.7 test build 8) set in one go: taking the old day away one by one wrote the whole file up to 365
    # times on the window's thread, 0.8 to 0.9 s for a viewer coming back late in the year
    acorn_extras.pouch_set(key, BAG_DAY, today, name)
    acorn_extras.pouch_add(key, BAG_ITEM.format(jar="jar"), DAILY_BASKETS, name)
    if not _DAILY["names"]:
        _DAILY["since"], _DAILY["place"] = now, key.partition(":")[0] or "twitch"
    if len(_DAILY["names"]) < 50:
        _DAILY["names"].append(name)
    return True


def daily_said(settings: dict[str, Any], now: float) -> None:
    """The thanks for the day's Baskets, once the names have waited DAILY_SAY_S."""
    names = _DAILY["names"]
    if not names or _DAILY["since"] is None or now - _DAILY["since"] < DAILY_SAY_S:
        return
    _DAILY["names"], _DAILY["since"] = [], None
    more = len(names) - DAILY_NAMED
    said = ", ".join(names[:DAILY_NAMED]) + (f" and {more} more" if more > 0 else "")
    _say(settings, community.words(DAILY, names=said, count=DAILY_BASKETS, word=SHOP_WORD), _DAILY["place"])


SHOP_PACKS = ((100, "jar", 5), (250, "honey", 5), (500, "moon", 5))  # Bits -> kind, how many (a stated number of
# Baskets, never odds; each Bits amount is one of the extension's catch-<n> products)
# (user 2026-12-26 "Some are point based while others are bits for twitch, gifts n points for tiktok, points for
# YouTube n kick but if monetization is unlock then use those") What a platform's own paid gift buys, by the same
# list: Kick's Kicks and TikTok's gift coins count as Bits do (one of each costs a viewer about a cent). They only
# ever arrive on a channel that has them unlocked. A YouTube Super Chat's amount is in the viewer's own currency
# (500 yen is not 500 dollars), so any one of them is one pack of plain Baskets. Paid Baskets always land in the
# bag, in a stated number: paying never changes the odds or a critter's strength. Twitch's Bits are the
# extension's packs (extension_buy), so a cheer in Twitch chat isn't counted twice here.
PAID_BY_AMOUNT = ("kick", "tiktok")
PAID_ANY = {"youtube": ("jar", 5)}
PAID = "{name} got {count} {jar} for {paid}! They're in the bag: type {command} {kind} to throw one."
# (Elm, TikFinity Office) TikTok takes few lines (2 every 15 s, 12 waiting at most, the oldest dropped): gifts there
# are thanked together in one line of at most 150 characters, never a line each. The words say what a gift
# bought, a fixed number of Baskets: TikTok allows no "chance to win" with gifts.
PAID_TOGETHER = ("tiktok",)
PAID_WAIT_S, PAID_NAMED, PAID_LINE_MOST = 15.0, 4, 150
PAID_MANY = "Baskets for their gifts are in the bag for {names}. Type {command} to throw one."
_PAID_LATER: dict[str, Any] = {}  # place -> [when the first of them came, [viewer names]]


def paid_pack(platform: str, amount: int) -> tuple[str, int] | None:
    """(Basket kind, how many) a paid gift of this size buys on this platform; None: nothing (too small, or a
    platform whose gifts aren't counted here)."""
    if platform in PAID_ANY:
        return PAID_ANY[platform] if amount > 0 else None
    if platform not in PAID_BY_AMOUNT:
        return None
    pack = next((p for p in sorted(SHOP_PACKS, reverse=True) if amount >= p[0]), None)
    return (pack[1], pack[2]) if pack else None


def paid_said(settings: dict[str, Any], now: float) -> None:
    """The one line for the gifts of a place that takes few lines, once they have waited PAID_WAIT_S."""
    for place, (since, names) in list(_PAID_LATER.items()):
        if now - since < PAID_WAIT_S:
            continue
        del _PAID_LATER[place]
        for named in range(min(PAID_NAMED, len(names)), 0, -1):  # as many names as fit the line
            more = len(names) - named
            said = ", ".join(n[:20] for n in names[:named]) + (f" and {more} more" if more > 0 else "")
            line = community.words(PAID_MANY, names=said, command=_word(settings))
            if len(line) <= PAID_LINE_MOST or named == 1:
                _say(settings, line[:PAID_LINE_MOST], place)
                break


def paid_gift(event: StreamEvent, settings: dict[str, Any], now: float | None = None) -> str | None:
    """A viewer's paid gift (Kicks, TikTok gift coins, a YouTube Super Chat): its Baskets go in their bag and chat
    is told. "paid" when it did; None: not counted (the switch is off, a test, nobody to give to, too small)."""
    if (event.kind != "cheer" or event.test or not event.user or not settings.get("paid_baskets", True)
            or not settings.get("basket_bag", True)):
        return None
    pack = paid_pack(event.platform, int(event.amount or 0))
    if pack is None:
        return None
    kind, count = pack
    key = f"{event.platform}:{event.user_id or event.user.lower()}"
    bag_add(key, kind, count, event.user)
    log.info("critter catch: a paid gift's Baskets went in a bag")
    if event.platform in PAID_TOGETHER:  # said with the others in a moment (paid_said)
        waiting = _PAID_LATER.setdefault(event.platform, [time.monotonic() if now is None else now, []])
        if event.user not in waiting[1]:
            waiting[1].append(event.user)
        return "paid"
    _say(settings, community.words(PAID, name=event.user, count=count, jar=BASKETS[kind][0] + ("s" if count != 1 else ""),
                                   paid=event.money or f"{event.amount:,}", command=_word(settings),
                                   kind="" if kind == "jar" else kind).replace("  ", " "), event.platform)
    return "paid"


def bag_add(key: str, jar: str, count: int, name: str = "") -> int:
    """Puts Baskets in a viewer's bag (bought, or kept for them while the game is off): how many of that kind now."""
    from sprigcast import acorn_extras

    jar = jar if jar in BASKETS else "jar"
    return acorn_extras.pouch_add(key, BAG_ITEM.format(jar=jar), max(0, int(count)), name)


def extension_shop(settings: dict[str, Any], key: str = "twitch:") -> dict | None:
    """For the extension's shop card: None while the shop is off, else the prices in points and the Bits packs."""
    if not shop_open(settings, key):
        return None
    from sprigcast import critter_items

    sold = critter_items.sold()  # (Briar) every item's price by id; "baskets" says which of them are Baskets
    return {"open": True, "prices": {row["id"]: row["points"] for row in sold},
            "baskets": [row["id"] for row in sold if row["kind"] == "basket"],
            "packs": [list(pack) for pack in SHOP_PACKS],
            "names": {row["id"]: row["name"] for row in sold if row["kind"] == "basket"},
            "items": critter_items.shop()["items"]}


def extension_buy(settings: dict[str, Any], key: str, name: str, jar: str, count: int = 1, bits: int = 0) -> str:
    """The shop card's Buy: with Chat Bot Points, or (bits > 0, Twitch's receipt already checked) a Bits pack, which
    is always put in the bag: Bits are never lost. The line for the viewer."""
    from sprigcast import critter_items

    if bits > 0:  # (Heather) the receipt's amount alone picks the pack: never the viewer's own count or kind
        pack = next((p for p in SHOP_PACKS if p[0] == bits), None)
        if pack is None:
            return "That pack isn't sold here."
        have = bag_add(key, pack[1], pack[2], name)
        log.info("critter catch: a Bits pack went in a bag")
        return f"{pack[2]} {JARS[pack[1]][0]} added. You have {have}."
    if not shop_open(settings, key):
        return "The Basket shop is closed on this stream."
    if not any(row["id"] == jar for row in critter_items.sold()):  # (Briar) by its exact id: never something else
        return "That isn't sold here."
    return shop_command(["buy", jar, str(count)], name, key, settings).replace(f"{name} bought", "Bought").replace(
        f"{name}, ", "")


def extension_use(settings: dict[str, Any], key: str, name: str, item_id: str) -> str:
    """(Briar) The Bag's Use on a phone or in the extension: exactly the item tapped, on their partner, or nothing
    is used. The line for the viewer."""
    from sprigcast import critter_items

    got = partners.PARTNERS.partner(key)
    row = critter_items.item(str(item_id))
    if got is None:
        return "Pick a starter first."
    if row is None or row["kind"] not in ("healing", "energy", "cure"):
        return "That can't be used on a partner."
    partner = partners.name_of(got[0], got[1])
    who = critter_items.of(key, got[0], got[1])
    if not critter_items.inventory(key).get(row["id"]):
        return f"You have no {row['name']}."
    if row["kind"] == "healing":
        after = critter_items.heal_with(key, who, row["id"], most=critter_battle.stats_at(got[0], got[2])[0])
        return f"{partner} is at full health." if after is None else f"{partner} is at {round(100 * after)}% health."
    if row["kind"] == "energy":
        if not critter_items.restore_with(key, who, row["id"]):
            return f"{partner}'s moves are all fresh."
        return (f"Every move of {partner} is fresh again." if not row.get("adds")
                else f"{partner}'s moves each got {row['adds']} uses back.")
    ill = critter_items.cure_with(key, who, row["id"])
    return f"{partner} is no longer {ill}." if ill else f"A {row['name']} won't help {partner} right now."


def _bag_words(have: dict[str, int]) -> str:
    return ", ".join(f"{n} {BASKETS[jar][0]}" for jar, n in have.items() if n) or "none"


def shop_command(words: list[str], name: str, key: str, settings: dict[str, Any]) -> str:
    """!baskets (what they carry), !baskets shop, !baskets buy <item> [how many]: the line for chat."""
    from sprigcast import chat_bot, critter_items

    if partners.PARTNERS.partner(key) is None:
        return community.words(BAG_NEED_STARTER, name=name, count=STARTER_BASKETS)
    _have, gift = bag(key, name)
    lead = community.words(BAG_GIFT, name=name, count=STARTER_BASKETS) if gift else ""
    sub = words[0].lower() if words else ""
    asked = words[1].lower() if sub in ("shop", "prices", "store") and len(words) > 1 else ""
    part = next((kind for kind, names in SHOP_PARTS if asked in names), "basket")
    prices = ", ".join(f"{row['name']} {row['points']}" for row in critter_items.sold() if row["kind"] == part)
    listing = community.words(BAG_SHOP, name=name, word=SHOP_WORD, points=chat_bot.points_of(key), prices=prices,
                              more=community.words(BAG_SHOP_MORE, word=SHOP_WORD) if part == "basket" else "")
    if sub in ("shop", "prices", "store"):
        return lead + listing
    if sub == "buy":
        rest = words[1:]
        count = 1
        if rest and rest[-1].isdigit():
            count, rest = max(1, min(BUY_MOST, int(rest[-1]))), rest[:-1]
        row = critter_items.find(" ".join(rest) or "basket")
        if row is None or row not in critter_items.sold():
            return lead + listing
        cost = row["points"] * count
        if not chat_bot.spend(key, cost, f"{count} {row['name']}"):  # (said in their last spends and the log)
            return lead + community.words(BAG_SHORT, name=name, count=count, jar=row["name"], cost=cost,
                                          points=chat_bot.points_of(key))
        chat_bot.save_points()
        critter_items.add(key, row["id"], count, name)
        return lead + community.words(BAG_BOUGHT, name=name, count=count, jar=row["name"], cost=cost,
                                      have=_carried(key))
    return lead + community.words(BAG, name=name, have=_carried(key), word=SHOP_WORD)


def _carried(key: str) -> str:
    from sprigcast import critter_items

    have = critter_items.inventory(key)
    return ", ".join(f"{n} {critter_items.item(i)['name']}" for i, n in have.items()) or "nothing"


def heal_command(words: list[str], name: str, key: str) -> str:
    """!heal [item]: gives their partner a healing item they carry (the one named, else the smallest that helps)."""
    from sprigcast import critter_items

    got = partners.PARTNERS.partner(key)
    if got is None:
        return community.words(HELP_NO_PARTNER, name=name)
    partner = partners.name_of(got[0], got[1])
    who = critter_items.of(key, got[0], got[1])  # health and moves are the critter's own, in every game
    now_at = round(100 * critter_items.health(who))
    have = critter_items.inventory(key)
    named = critter_items.find(" ".join(words)) if words else None
    ill = critter_items.effect(who)  # a status effect goes first: the item named, else one they carry that fits
    if ill or (named is not None and named["kind"] == "cure"):
        cure = named if named is not None and named["kind"] == "cure" else next(
            (r for r in critter_items.ITEMS if have.get(r["id"]) and critter_items.cures(r["id"], ill)), None)
        if cure is not None and critter_items.cure_with(key, who, cure["id"]):
            return community.words(HEAL_CURED, name=name, partner=partner, item=cure["name"], effect=ill)
        if named is not None and named["kind"] == "cure":
            return community.words(HEAL_NO_CURE, name=name, partner=partner, item=named["name"])
    zest = named if named is not None and named["kind"] == "energy" else next(
        (r for r in critter_items.ITEMS if r["kind"] == "energy" and have.get(r["id"])), None)
    if zest is not None and (named is zest or now_at >= 100):  # its moves: the item named, or nothing else to mend
        if critter_items.restore_with(key, who, zest["id"]):
            if zest.get("adds"):
                return community.words(HEAL_MOVES_SOME, name=name, partner=partner, item=zest["name"],
                                       count=zest["adds"])
            return community.words(HEAL_MOVES, name=name, partner=partner, item=zest["name"])
    if now_at >= 100:
        return community.words(HEAL_WHOLE, name=name, partner=partner)
    row = named if named is not None and named["kind"] == "healing" and have.get(named["id"]) else next(
        (r for r in critter_items.ITEMS if r["kind"] == "healing" and have.get(r["id"])), None)
    after = (critter_items.heal_with(key, who, row["id"], most=critter_battle.stats_at(got[0], got[2])[0])
             if row is not None else None)
    if after is None:
        return community.words(HEAL_NONE, name=name, partner=partner, health=now_at, word=SHOP_WORD)
    return community.words(HEALED, name=name, partner=partner, item=row["name"], health=round(100 * after))


AGAIN_XP = " Their {partner} learned from it: +{xp} XP ({percent}% of a level)."
HINT_EVERY_S = 60.0  # the same viewer is told how (or that none is about) once in this long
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
MATCHUP = "{critter} is strong against {strong}, weak to {weak}, and neutral to {neutral}."  # said after INFO: its types' matchups
NOT_CAUGHT = "{name}, you haven't caught {critter} yet."
TITLE_LINE = " Title: {title}."
# Catching with a partner (user 2026-12-25: "have level n other things in play, moveset and also how to catch ... a
# true partner critter that supports you"). The numbers are fixed for every streamer, like the levels.
SLIVER = 0.05  # viewers never knock a wild critter out: its health stops at this share of its full health
WORN_TIMES = 2.0  # every Basket's chance, times this when it is worn down to that sliver (in between: in step)
HELP_EVERY_S = 20.0  # a viewer's partner can go in this often
HIT_BACK = 1  # the wild critter hits back one time in this many: every time (user 2026-12-26 "have the critter
# fight back that lowers the viewer hp"; it was 3)
HELP_DRAWN = 2  # a partner's move is drawn while fewer moves than this wait (its damage always counts)
HELP_WORDS = ("send", "partner", "fight", "attack")  # !catch send
HELPED = "{name}'s {partner} used {move} on {critter}!{how} It's at {health}% health."
HELP_STRONG, HELP_WEAK = " It hit hard!", " It barely stung."
HIT_BACK_LINE = " {critter} hit back with {move}: {partner} is at {left}% health."
KNOCKED_OUT = " {partner} is worn out and sits out the rest of this visit."
# Status effects (user 2026-12-26 "status effects certain moves can cause effects, that affects the critter until it
# heals it self through grit and friendship level, or by item" .. "effect carries over to other areas"). The seven
# and what each does are critter_battle.effects() (Hickory's table); a partner's is kept by critter_items for every
# game, the wild one's lasts its visit. One send is one turn: an effect is shaken off (its own odds, more with bond)
# or does its thing: "skip" loses the turn, "miss" misses, "power" hits weaker, "guard" takes more, "health" costs
# a share of full health, "speed" makes a partner wait longer between sends and a wild one too slow to run off.
HELD = "{name}, {partner} is {effect} and lost its turn. It may shake it off next time, or type !heal to use a remedy."
FUMBLED = "{name}'s {partner} used {move} on {critter}, but it is {effect} and missed!"
SHOOK_OFF, GOT_EFFECT = " {words}", " {words}"  # (the effect's own "over" and "got" words follow the move's line)
CANT_ANSWER = " {critter} is {effect} and couldn't hit back."
ANSWER_MISSED = " {critter} is {effect} and its {move} missed."
EFFECT_HURT = " Being {effect} cost {critter} some health."
WORN_OUT = "{critter} is worn out! Every Basket works twice as well now."
FIRST_S = 8.0  # (user 2026-12-25 "first attacker gets a few seconds first") after the visit's first partner move
# lands, only that viewer can throw for this long
FIRST = "{name}'s {partner} struck first! Only {name} can throw for the next {seconds}s."
IN_LINE = "{name}, {first} struck first and throws first. Your {jar} is in line and goes right after."
IN_LINE_ALREADY = "{name}, your Basket is already in line behind {first}."
ASSIST = " With help from {helpers}."  # after the caught line: whose partners wore it down (they earn Leaves too)
ASSIST_SHARE = 0.5  # of the catch's Chat Bot Points, to each viewer whose partner helped
ASSIST_NAMED = 3
NEED_STARTER = "{name}, pick your starter critter before you catch: {choices}. Type !starter <name>."
HELP_NO_PARTNER = "{name}, you need a partner critter to send in. Pick one with !starter."
HELP_OUT = "{name}, {partner} is worn out and sits out this visit. It's back for the next critter."
HELP_WAIT = "{name}, {partner} is catching its breath. Send it in again in {seconds}s."
HELP_HURT = ("{name}, {partner} is too hurt to fight ({health}% health). It heals with time, or type !heal to use a "
             "healing item.")
HELP_TIRED = "{name}, {partner} has used up its moves. They come back with time, or type !heal to use a Zestroot."
HEAL_MOVES = "{name}'s {partner} had a {item}: every move is fresh again."
HEAL_MOVES_SOME = "{name}'s {partner} had a {item}: each move got {count} uses back."
HEAL_WORD = "heal"
HEALED = "{name}'s {partner} had a {item}: it's at {health}% health."
HEAL_WHOLE = "{name}, {partner} is at full health."
HEAL_CURED = "{name}'s {partner} had a {item}: it's no longer {effect}."
HEAL_NO_CURE = "{name}, a {item} won't help {partner} right now."
HEAL_NONE = "{name}, you have no healing items ({partner} is at {health}% health and heals with time). Type !{word} shop."
HELP_OFF = "{name}, partners aren't helping with catches on this stream."
# (user 2026-12-23 "implement them all but make sure its light weight") Leaves by rarity, Field Journal milestones,
# Migrations, seasonal critters and the Stream Recap. All of it is a few numbers per catch or visit: no timers, no
# pictures kept, the recap card drawn once.
PAYS = {"common": 1, "uncommon": 2, "rare": 4, "guardian": 10}  # x the Chat Bot Points setting; a Glimmer x2
MILESTONES = ((25, "Sprout Keeper", 100), (50, "Grove Keeper", 250), (100, "Forest Keeper", 500),
              (151, "Village Warden", 1500))  # (different critters, title, bonus Leaves)
MILESTONE = "{name} reached {count} critters in their Field Journal and is now a {title}! +{leaves} Leaves."
MIGRATION_SIZE = 3  # critters in a Migration, this one included
MIGRATION_WAIT = (20, 40)  # seconds between them
MIGRATION_BOOST = {"rare": 2, "guardian": 2}
MIGRATION = "A Critter Migration! {count} critters are passing through, one after another. Rare ones turn up more."
SEASON_TYPES = {"spring": "Bloom", "summer": "Ember", "fall": "Moss", "winter": "Night"}
SEASON_BOOST = 3
RECAP_S = 20.0  # the Stream Recap card stays this long on the stage
RECAP = "Critter Catch this stream: {visits}, {caught} caught{glimmers}. Top Keeper: {top}."
NO_RECAP = "Critter Catch this stream: {visits}, nobody caught one this time."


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
_VILLAGE_LOCK = threading.Lock()


def _assets() -> Path:
    if (ASSETS / "village.json").exists():
        return ASSETS
    from sprigcast import (
        plugin_store,  # installed in the plugins folder: the art stays with SprigCast
    )

    return plugin_store.STORE_DIR / "assets" / "critters"


def village() -> list[Critter]:
    if not _VILLAGE:  # (read whole, then put in place at once: warm() may be reading it on a worker)
        rows = json.loads((_assets() / "village.json").read_text("utf-8"))
        all_of_them = [Critter(int(r[0]), str(r[1]), str(r[2]), str(r[3]), str(r[4]), str(r[5]), float(r[6]))
                       for r in rows]
        with _VILLAGE_LOCK:
            if not _VILLAGE:
                _VILLAGE.extend(all_of_them)
    return _VILLAGE


def find(text: str) -> Critter | None:
    wanted = str(text or "").strip().lower().lstrip("#")
    if not wanted:
        return None
    for critter in village():
        if critter.name.lower() == wanted or (wanted.isdigit() and critter.num == int(wanted)):
            return critter
    return None


def level_range(critter: Critter) -> tuple[int, int]:
    return critter_growth.wild_range(critter.num, critter.stage)


def roll_level(critter: Critter, rng: random.Random | None = None) -> int:
    """The level a wild one turns up at: the lower of two rolls in its stage's range, so high ones are the finds."""
    low, high = level_range(critter)
    one = random.Random(rng.random()) if rng is not None else random  # (one draw from rng: seeded visits stay as they were)
    return min(one.randint(low, high), one.randint(low, high))


def level_factor(jar: str, level: int) -> float:
    """What's left of the chance when the critter's level is above what this Basket holds comfortably."""
    over = max(0, int(level) - COMFORT.get(jar, COMFORT["jar"]))
    return max(LEVEL_FLOOR, 1.0 - LEVEL_OFF * over)


HEALTH_DROP_S = 0.3  # the bar slides down this long, from the moment a strike lands


def health_shown(visit: Any, now: float) -> float:
    """The health its bar shows at `now`, 0 to 1: a partner's strike takes its health when it lands on the stage,
    not when it was sent (user 2026-12-25 "when attack the life goes down before being attack")."""
    if visit is None or visit.health_max <= 0:
        return 1.0
    health = float(visit.health)
    for kind, start, told, _result, _keeper in list(STATE.moves):
        if kind != "help":
            continue
        try:
            took = int(told.split("|")[3])
        except (IndexError, ValueError):
            continue
        since = now - (start + HELP_HIT_S)
        health += took * max(0.0, min(1.0, 1 - since / HEALTH_DROP_S))
    for at, took in visit.scorched:
        health += took * max(0.0, min(1.0, 1 - (now - at) / HEALTH_DROP_S))
    return round(max(0.0, min(1.0, health / visit.health_max)), 3)


def worn(visit: Any) -> float:
    """How worn down a wild critter is by viewers' partners: 0 (untouched) to 1 (down to its sliver of health)."""
    full = int(getattr(visit, "health_max", 0) or 0)
    if full <= 0:
        return 0.0
    least = sliver(full)
    return max(0.0, min(1.0, (full - visit.health) / max(1, full - least)))


def sliver(full: int) -> int:
    """The health a wild critter is never taken below."""
    return max(1, round(full * SLIVER))


def chance(critter: Critter, jar: str, glimmer: bool, settings: dict[str, Any], level: int = 0,
           worn: float = 0.0) -> float:
    """Percent that one throw lands: base rate x the Jar, x0.8 for a Glimmer, less for a level above the Jar's
    comfort (level 0: none rolled), up to twice for one worn down by partners (worn 0 to 1), capped. Levels aren't a
    setting; only tests of the plain odds pass "levels": False."""
    cap = (number(settings, "guardian_cap", 25, 1, 100) if critter.rarity == "guardian"
           else number(settings, "catch_cap", 90, 1, 100))
    value = critter.rate * BASKETS.get(jar, BASKETS["jar"])[1] * (GLIMMER_TIMES.get(jar, 0.8) if glimmer else 1.0)
    if level and settings.get("levels", True):
        value *= level_factor(jar, level)
    value *= 1.0 + (WORN_TIMES - 1.0) * max(0.0, min(1.0, worn))
    return max(1.0, min(cap, round(value, 1)))


def _lv(settings: dict[str, Any], visit: Any, lead: str = " ") -> str:
    return f"{lead}Lv {visit.level}" if settings.get("levels", True) and visit.level else ""


def kept_level(keeper: dict, num: int) -> int:
    """The highest level this Keeper caught of a critter; 0 when no level was kept (never caught, or before levels)."""
    try:
        return int((keeper.get("lv") or {}).get(str(num), 0))
    except (TypeError, ValueError, AttributeError):
        return 0


def pick(settings: dict[str, Any], guardians_this_month: int, rng: random.Random | None = None) -> Critter:
    """A rarity by the visit shares (Guardians stop after the month's limit), then a critter of it."""
    rng = rng or random
    pool = village()
    weights = {r: number(settings, f"{r}_share", (55, 30, 12, 3)[i], 0, 1000) for i, r in enumerate(RARITIES)}
    if STATE.migration > 0:  # a Migration: Rares and Guardians twice as often
        weights = {r: w * MIGRATION_BOOST.get(r, 1) for r, w in weights.items()}
    # (Petal 12-27: a number box never means "off") Guardians have their own switch; a 0 saved before still means none
    if not settings.get("guardians", True) or guardians_this_month >= number(settings, "guardians_per_month", 3, 0, 100):
        weights["guardian"] = 0
    allowed = [r for r in RARITIES if weights[r] > 0]
    if not allowed:
        return rng.choice(pool)
    rarity = rng.choices(allowed, [weights[r] for r in allowed])[0]
    of = [c for c in pool if c.rarity == rarity]
    kind = season_type(time.time()) if settings.get("seasonal", True) else ""
    if kind and any(kind in c.type for c in of):  # the season's type, three times as often
        return rng.choices(of, [SEASON_BOOST if kind in c.type else 1 for c in of])[0]
    return rng.choice(of)


def season_type(wall: float) -> str:
    """The critter type the season brings out (northern seasons by month)."""
    month = time.localtime(wall).tm_mon
    season = ("winter", "spring", "summer", "fall")[(month % 12) // 3]
    return SEASON_TYPES[season]


def pays(critter: Critter, glimmer: bool, settings: dict[str, Any]) -> int:
    """Leaves for one catch: the Chat Bot Points setting, times its rarity with Rarer Critters Pay More, x2 Glimmer."""
    base = int(number(settings, "chat_points", 25, 0, 100_000))
    if not settings.get("rarer_pays_more", True):
        return base
    return base * PAYS.get(critter.rarity, 1) * (2 if glimmer else 1)


def milestones(keeper: dict, count: int) -> list[tuple[int, str, int]]:
    """The milestones this Keeper has just reached (marked reached; the newest title kept)."""
    reached = set(keeper.get("miles") or [])
    total = len(village())
    new = [(min(need, total), title, leaves) for need, title, leaves in MILESTONES
           if count >= min(need, total) and need not in reached]
    if new:
        keeper["miles"] = sorted(reached | {need for need, _t, _l in MILESTONES if count >= min(need, total)})
        keeper["title"] = new[-1][1]
    return new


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
        fresh = not community.in_season(data) and bool(data.get("keepers"))
        if not community.in_season(data):
            # (user 2026-12-25 "reset all captures for the new update as well so they all start as new") once: every
            # Field Journal starts empty (a copy of the old file is kept beside it), and the Twitch extension's
            # helper is told to forget the copies it holds (Heather: extension-forget.json, worked off by her side)
            if fresh and not community.keep_copy(path):  # (Fennel) no copy, no wipe: the old file is left alone,
                self.path, fresh = None, False  # nothing is saved over it this run, and the next start tries again
            elif fresh:
                community.forget_at_extension(path, data.get("keepers") or {})
            data = {"hall": data.get("hall")}
        self.month = str(data.get("month") or "")
        self.keepers: dict[str, dict] = dict(data.get("keepers") or {})  # key -> {name, v, g, catches, month, at}
        self.guardians = int(data.get("guardians") or 0)  # Guardian visits this month
        self.hall: list[dict] = list(data.get("hall") or [])[-12:]  # [{month, name, catches}]
        if fresh:
            self.save()
            log.info("critter catch: every Field Journal starts as new this season (a copy of the old file is kept)")

    def save(self) -> None:
        community.save_soon(self.path, {"month": self.month, "keepers": self.keepers, "guardians": self.guardians,
                                        "hall": self.hall[-12:], "season": community.SEASON})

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

    def record(self, key: str, name: str, critter: Critter, glimmer: bool, now: float, level: int = 0) -> int:
        """Adds the catch (and its level, when that's their highest of it); how many different critters this Keeper
        has now."""
        keeper = self.keeper(key, name)
        keeper["v"] = _with(keeper["v"], critter.num)
        if level > kept_level(keeper, critter.num):
            if not isinstance(keeper.get("lv"), dict):
                keeper["lv"] = {}
            keeper["lv"][str(critter.num)] = int(level)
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
    level: int = 0  # the level it turned up at (LEVELS); 0: none rolled
    caught_by: list[str] = field(default_factory=list)  # Keeper names, in order
    keys: set[str] = field(default_factory=set)
    last_throw: dict[str, float] = field(default_factory=dict)
    miss_hinted: set[str] = field(default_factory=set)  # told once, after a miss, that a partner can help
    scorched: list = field(default_factory=list)  # (Ember Basket) [(when it bursts out, health it lost), ...]
    status: str = "wild"  # "wild", then "caught", "fled" or "left"
    entry_said: bool = False  # the Field Journal entry is said once a visit, to the first Keeper it's new to
    line: str = ""  # the newest throw's result, on the card until line_until
    line_until: float = 0.0
    ended: float = 0.0
    thrown_line: str = ""  # "Fern throws a Honey Jar!", on the card while the Jar flies and wobbles
    health: int = 0  # what partners have left it (never under its sliver); 0 with health_max 0: not in play
    health_max: int = 0
    helpers: dict[str, int] = field(default_factory=dict)  # viewer key -> the health their partner took off
    partner_health: dict[str, int] = field(default_factory=dict)  # viewer key -> their partner's health this visit
    helper_names: dict[str, str] = field(default_factory=dict)  # viewer key -> "Fern's Cinderpup"
    first: tuple = ()  # the first to send a partner in: (viewer key, name, until when only they can throw)
    waiting: list = field(default_factory=list)  # Baskets thrown meanwhile, in the order they came in:
    # (viewer key, name, Basket, paid, settings, what to do with its result or None)
    out: set[str] = field(default_factory=set)  # viewers whose partner was knocked out: it sits out this visit
    last_help: dict[str, float] = field(default_factory=dict)
    worn_said: bool = False
    effect: str = ""  # the wild one's status effect this visit (one at a time; critter_battle.effects() names)
    effect_from: float = 0.0  # ...shown on the stage from here on: when the strike that left it has landed


@dataclass
class State:
    visit: Visit | None = None
    next_at: float | None = None  # time.monotonic() of the next visit (None: not planned)
    paused: bool = False
    live: bool = False
    card: tuple = ()  # what the stage shows now (card_now) or ()
    moves: list = field(default_factory=list)  # moves to draw: (kind, start, jar, result, Keeper)
    call: tuple = ()  # the newest call: (count, sound) — each leaf plays a new one once
    look: str = "critter"  # "critter" (Just the Critter) or "card" (Name and Timer): how long a walk-in takes
    next_call: float | None = None  # when the waiting critter calls out again
    later: list = field(default_factory=list)  # chat lines held until their throw has played: (at, text, place)
    gone: Visit | None = None  # the last one that ran off by itself (a !catch just after is told it was too late)
    coming: tuple = ()  # a critter asked for while the last one's move still plays: (Critter or None for any,)
    still: float = 0.0  # when the last move ended and it stood still again
    migration: int = 0  # critters still to come in this Migration (0: none on)
    session: dict = field(default_factory=lambda: {"visits": 0, "caught": [], "glimmers": []})  # this stream
    recap: tuple = ()  # the Stream Recap on the stage: (until, title, lines) or ()


JOURNAL = community.board("critter-catch.json",
                          Journal(community.account_file("critter-catch.json")), Journal.__init__)
STATE = State()
REWARDS: dict[str, community.OwnReward] = {}  # jar -> its reward
KICK_REWARDS: dict = {}  # jar -> its Kick reward (community.KickReward, Root PR 1367)
_OPEN: dict[str, bool] = {}  # jar -> shown to viewers, as last told to Twitch
_SETTINGS: dict[str, Any] = {}
_SEEN: list = [-1, None]  # chat FEED version and the time of the newest line read (None: not read yet)


def _say_later(settings: dict[str, Any], at: float, text: str, place: str = "twitch", news: bool = False) -> None:
    """A throw's result, said once its Basket has played out on stream (user 2026-12-20 "chat said i caught before
    animation ended"): viewers watch the stream a few seconds behind chat, so it's said at the end, never before.
    `news`: about the critter, not an answer to a viewer, so it's dropped if that stream has ended by then."""
    if settings.get("chat_replies", True):
        STATE.later.append((at, text, place, news))


def say_due(settings: dict[str, Any], now: float) -> None:
    """The held lines whose throw has played out, in the order they were held."""
    due = [line for line in STATE.later if line[0] <= now]
    if not due:
        return
    STATE.later = [line for line in STATE.later if line[0] > now]
    for _, text, place, news in due:
        if not news or place in _news_places(settings):
            _say(settings, text, place)


def _say(settings: dict[str, Any], text: str, place: str = "twitch") -> None:
    """A line in chat where it's about: Twitch (as the chat bot when one is signed in), YouTube or Kick."""
    if not settings.get("chat_replies", True):
        return
    if place == "twitch":
        community.say(text)
    elif place == "tiktok":
        _tiktok_say(text, time.monotonic())
    else:
        from sprigcast import chat_bot

        chat_bot.say(text, (place,))


# TikTok chat takes few lines (Elm, TikFinity Office: two in 15 seconds at most, 150 characters, never a line for
# every try). So Critter Catch says one line there every TIKTOK_EVERY_S, keeps a few waiting, drops what waited too
# long (the stream showed it meanwhile), and never says a miss there at all.
TIKTOK_EVERY_S, TIKTOK_WAITING, TIKTOK_STALE_S = 8.0, 4, 40.0
_TIKTOK: dict[str, Any] = {"sent": -1e9, "waiting": []}  # when the last line went out; (when it was said, the line)


def _tiktok_say(text: str, now: float) -> None:
    if now - _TIKTOK["sent"] >= TIKTOK_EVERY_S and not _TIKTOK["waiting"]:
        _tiktok_send(text, now)
    elif len(_TIKTOK["waiting"]) < TIKTOK_WAITING:  # (a full line: what's said later would be older news anyway)
        _TIKTOK["waiting"].append((now, text))


def _tiktok_send(text: str, now: float) -> None:
    from sprigcast import chat_bot

    _TIKTOK["sent"] = now
    chat_bot.say(text, ("tiktok",))


def tiktok_said(now: float | None = None) -> None:
    """The next waiting TikTok line, once TIKTOK_EVERY_S has passed since the last (called from tick)."""
    now = time.monotonic() if now is None else now
    _TIKTOK["waiting"] = [row for row in _TIKTOK["waiting"] if now - row[0] <= TIKTOK_STALE_S]
    if _TIKTOK["waiting"] and now - _TIKTOK["sent"] >= TIKTOK_EVERY_S:
        _tiktok_send(_TIKTOK["waiting"].pop(0)[1], now)


def tiktok_typed(settings: dict[str, Any]) -> bool:
    """TikTok chat can type the commands (user 2026-12-26 "gifts n points for tiktok"): only on Windows with
    Tools → TikFinity on and able to write chat, and when TikTok Chat is on or Chat Bot Points count on
    TikTok (their Baskets come from the bag then)."""
    try:
        from sprigcast.chat import tikfinity
    except Exception:  # noqa: BLE001
        return False
    if not tikfinity.SUPPORTED or not _tiktok_chat():
        return False
    return bool(settings.get("tiktok_typed", False)) or shop_open(settings, "tiktok:")


def _tiktok_chat() -> bool:
    """TikTok's chat is being read and can be answered (TikFinity, both switches)."""
    try:
        from sprigcast import chat_bot

        return bool(chat_bot._channel("tiktok"))
    except Exception:  # noqa: BLE001
        return False


def _places(settings: dict[str, Any]) -> list[str]:
    """Where critters can be caught now (user 2026-12-08): Twitch by its Jar rewards (and !catch if Twitch
    is on in its settings, or no reward is picked), YouTube by typing !catch."""
    out = []
    if _twitch_signed_in() and (settings.get("jar_rewards", True) or settings.get("twitch_typed", False)):
        out.append("twitch")
    if settings.get("chat_throws", True) and _youtube_chat():
        out.append("youtube")
    if (settings.get("kick_jars", True) and any(r.id for r in KICK_REWARDS.values())) or (
            kick_typed(settings) and _kick_chat()):
        out.append("kick")
    if tiktok_typed(settings):
        out.append("tiktok")
    return out


def _live_here() -> set[str] | None:
    """The chats whose stream is on now; None when that can't be told (no window yet, or a custom place, which may
    be a service that passes the stream on to any of them)."""
    from sprigcast import chat_bot, chat_extras

    live = chat_extras.live_places()
    if live is None or live & {"", "custom"}:
        return None
    return live | ({"tiktok"} if chat_bot._tiktok_live() else set())  # (live there from TikTok LIVE Studio)


def _news_places(settings: dict[str, Any]) -> list[str]:
    """Where a critter's comings and goings are told: the chats it can be caught from whose stream is on (the user's
    New Year live: Kick's stream had ended, Twitch's went on, and Kick's chat was still told of each critter). What a
    viewer did themselves is still answered in the chat they wrote in."""
    if not STATE.live:  # (off air: chat isn't told; Maple 12-23)
        return []
    live = _live_here()
    return [p for p in _places(settings) if live is None or p in live]


def _word(settings: dict[str, Any]) -> str:
    return "!" + str(settings.get("command") or "catch").strip().lstrip("!")


try:
    from sprigcast.chat import tikfinity as _tikfinity

    _TIKFINITY_HERE = bool(_tikfinity.SUPPORTED)
except Exception:  # noqa: BLE001
    _TIKFINITY_HERE = False
_TIKTOK_KEYS = ("tiktok_typed",) if _TIKFINITY_HERE else ()  # (TikFinity is Windows only: not offered elsewhere)
_HINTED: dict[str, float] = {}  # viewer -> when they were last told how to catch, or that no critter is about


def _hint_due(key: str, now: float) -> bool:
    """True once per viewer in HINT_EVERY_S (a chat that keeps typing !catch isn't answered line for line)."""
    last = _HINTED.get(key)
    if last is not None and 0 <= now - last < HINT_EVERY_S:
        return False
    if len(_HINTED) > 200:  # never grows with the chat
        _HINTED.clear()
    _HINTED[key] = now
    return True


def _how(settings: dict[str, Any], place: str = "twitch") -> str:
    """How to catch it, said in that place's chat when a critter wanders in (no hint on screen)."""
    how = _how_throw(settings, place)
    if settings.get("partner_help", True):  # the battle is one word away: say so (user 2026-12-26)
        how += f" {_word(settings)} send sends your partner in first."
    return how


def kick_typed(settings: dict[str, Any]) -> bool:
    """Kick chat can type the commands (user 2026-12-26 "points for YouTube n kick"): when Chat Bot Points count on
    Kick, so their Baskets come from the bag and the shop, or when Kick Chat is on. Kick has no
    extension, so typing is the only way a Kick viewer reaches their bag."""
    return bool(settings.get("kick_typed", False)) or shop_open(settings, "kick:")


def _kick_chat() -> bool:
    """Kick's chat is being read and can be answered."""
    try:
        from sprigcast import chat_bot

        return bool(chat_bot._channel("kick"))
    except Exception:  # noqa: BLE001
        return False


def _picked() -> str:
    """The first Basket with a Twitch reward picked for it, "" when none has one."""
    return next((jar for jar in JARS if getattr(REWARDS.get(jar), "id", "")), "")


def twitch_typed(settings: dict[str, Any]) -> bool:
    """Twitch chat can type !catch: when it's on, or when no Basket has a reward picked (user 2026-12-30 "shows
    redeem reward but it is not set, so leave it as !catch only so they use points the extension or mobile")."""
    return bool(settings.get("twitch_typed", False)) or (settings.get("jar_rewards", True) and not _picked())


def _plays(key: str, settings: dict[str, Any]) -> str:
    """How a place's viewers throw, by the settings on the form: "!catch", "By Rewards", or neither. Where chat types
    it though the card's own switch is off, it says why (Dew's overnight check: Kick read as off while !catch worked)."""
    from sprigcast.core.lang import tr

    word = "!" + (str(settings.get("command") or "catch").strip().lstrip("!") or "catch")
    if key == "chat_throws":
        return word if settings.get("chat_throws", True) else "Off"
    if key == "tiktok_typed":
        # (Violet) Points on TikTok turn it on too
        return ("Off" if not tiktok_typed(settings) else word if settings.get(key, False)
                else tr("{word}, with Points", word=word))
    twitch = key == "twitch_typed"
    kept, on = (REWARDS, "jar_rewards") if twitch else (KICK_REWARDS, "kick_jars")
    picked = False
    for jar in JARS:
        chosen = settings.get(f"{jar}_reward_id" if twitch else f"kick_{jar}_reward_id")
        picked = picked or bool(getattr(kept.get(jar), "id", "") if chosen is None else chosen)
    if twitch:  # (as twitch_typed: with no reward picked chat types it)
        typed = bool(settings.get("twitch_typed", False)) or (settings.get("jar_rewards", True) and not picked)
    else:
        typed = kick_typed(settings)
    if typed and not settings.get(key, False):
        return tr("{word}, No Reward Set", word=word) if twitch else tr("{word}, with Points", word=word)
    return word if typed else "By Rewards" if picked and settings.get(on, True) else "Off"


def _left_quiet(place: str, settings: dict[str, Any]) -> None:
    """The log says once a stream for each place that a typed !catch has no way to throw there, and why."""
    told = STATE.session.setdefault("quiet", set())
    if not STATE.live or place in told:
        return
    told.add(place)
    log.info("critter catch: a typed catch on %s gets no Basket: its switch is off, %s", place,
             "rewards throw them there" if _reward_there(settings, place) else "no reward and no points there")


def _reward_there(settings: dict[str, Any], place: str) -> bool:
    if place == "twitch":
        return bool(settings.get("jar_rewards", True) and _picked())
    return place == "kick" and bool(settings.get("kick_jars", True) and any(r.id for r in KICK_REWARDS.values()))


def _by_rewards(name: str, key: str, settings: dict[str, Any], now: float) -> str:
    """What a typed !catch is told where Baskets are thrown with a reward only, "" when that isn't so there (or they
    were told a moment ago). With no critter about it's said too (Dew's overnight check: nothing said why it was quiet)."""
    twitch = key.startswith("twitch:")
    first = _picked() if twitch else next((j for j in JARS if getattr(KICK_REWARDS.get(j), "id", "")), "")
    if (not STATE.live or not (twitch or key.startswith("kick:")) or not settings.get("jar_rewards" if twitch else "kick_jars", True)
            or not (twitch or first) or not _hint_due(key, now)):
        return ""
    title = _title(settings, first or "jar", "twitch" if twitch else "kick")
    reward = "channel points reward" if twitch else "channel reward"
    if STATE.visit is not None and STATE.visit.status == "wild":
        # (Kick's chat isn't read for anything else while it's off there, so "send" is only told on Twitch)
        send = community.words(SEND_HINT, command=_word(settings)) if twitch and settings.get("partner_help", True) else ""
        return community.words(HOW_HERE, name=name, title=title, reward=reward, send=send)
    wait = None if STATE.next_at is None or STATE.paused else STATE.next_at - now
    return community.words(HOW_LATER, name=name, title=title, reward=reward,
                           next=community.words(NEXT_IN, minutes=max(1, round(wait / 60))) if wait and wait > 0 else "")


def _elsewhere(settings: dict[str, Any]) -> str:
    """Where else a Twitch viewer can throw from, as far as it's connected: " or use the Twitch extension"."""
    from sprigcast import extension_link, phone_viewers

    try:
        ways = ([] if not settings.get("extension_button", True) or not extension_link.LINK.status.startswith("connected")
                else ["the Twitch extension"]) + (["the SprigCast app"] if phone_viewers.sharing() else [])
    except Exception:  # noqa: BLE001
        return ""
    return f", or use {' or '.join(ways)}" if ways else ""


def _how_throw(settings: dict[str, Any], place: str = "twitch") -> str:
    command = _word(settings)
    if place == "kick":
        first = next((jar for jar in JARS if getattr(KICK_REWARDS.get(jar), "id", "")), "jar")
        title = _title(settings, first, "kick")
    else:
        title = _title(settings, _picked() or "jar")
    if place == "kick":
        rewards = settings.get("kick_jars", True) and any(r.id for r in KICK_REWARDS.values())
        if kick_typed(settings):
            return (f"Redeem \"{title}\" in Kick's channel rewards or type {command} to catch it." if rewards
                    else f"Type {command} to throw a Basket.")
        return f"Redeem \"{title}\" in Kick's channel rewards to catch it."
    if place != "twitch":
        return f"Type {command} to throw a Basket."
    rewards = settings.get("jar_rewards", True) and _picked()
    if rewards and settings.get("twitch_typed", False):
        return f"Redeem \"{title}\" with your channel points or type {command} to catch it."
    if rewards:
        return f"Redeem \"{title}\" with your channel points to catch it."
    return f"Type {command} to throw a Basket{_elsewhere(settings)}."


def _title(settings: dict[str, Any], jar: str, place: str = "twitch") -> str:
    """A Basket reward's name as viewers see it: the name of the reward the streamer picked. (user 2026-12-27 "dont
    allow plugins to set the reward cost for channel redemption .. only allow it to select the correct reward") The
    name and the cost are set where the reward is made, in Tools > Rewards; the old name and cost settings stay
    saved and aren't used."""
    del settings
    reward = (KICK_REWARDS if place == "kick" else REWARDS).get(jar)
    picked = getattr(reward, "id", "")
    if picked:
        from sprigcast import rewards

        found = next((r for r in rewards.LAST.get(place, []) if r.id == picked), None)
        if found is not None and found.title:
            return str(found.title)
    return REWARD_TITLE.format(jar=JARS[jar][0])


# (user 2026-12-26 "the spawn should be based on traffic in chat ignored bots n your sign in accounts" .. "Less traffic
# the slower one spawns") How many different viewers chatted lately stretches or shortens the wait for the next
# visit. Bots, the Ignore List and your own accounts never count. One time per chatter is kept, a few hundred at most.
TRAFFIC_S = 600.0  # "lately"
TRAFFIC_TIMES = ((30, 0.5), (15, 0.75), (5, 1.0), (2, 1.4), (1, 2.0), (0, 3.0))  # this many chatters or more: the wait x this
_CHATTERS: dict[str, float] = {}


def chatted(message: Any, now: float) -> None:
    """A chat line counts its sender as traffic, when it's a viewer's."""
    from sprigcast import ignored

    try:
        if getattr(message, "ignored", "") or ignored.who(message) != "viewer":
            return
    except Exception:  # noqa: BLE001 (the Ignore List can't be read: nobody is counted twice for it)
        return
    if len(_CHATTERS) >= 400:
        for key in [k for k, at in _CHATTERS.items() if now - at > TRAFFIC_S] or list(_CHATTERS)[:200]:
            del _CHATTERS[key]
    _CHATTERS[f"{message.platform}:{message.user_id or message.user.lower()}"] = now


def traffic(now: float) -> int:
    """How many different viewers chatted in the last TRAFFIC_S."""
    return sum(1 for at in _CHATTERS.values() if 0 <= now - at <= TRAFFIC_S)


def traffic_times(settings: dict[str, Any], now: float) -> float:
    if not settings.get("follow_chat", True):
        return 1.0
    busy_now = traffic(now)
    return next(times for least, times in TRAFFIC_TIMES if busy_now >= least)


def plan(settings: dict[str, Any], now: float, rng: random.Random | None = None) -> None:
    if STATE.migration > 0:  # the next critter of a Migration comes soon
        STATE.next_at = now + (rng or random).uniform(*MIGRATION_WAIT)
        return
    low = number(settings, "wait_min", 6, 1, 240)
    high = max(low, number(settings, "wait_max", 12, 1, 240))
    STATE.next_at = now + (rng or random).uniform(low, high) * 60 * traffic_times(settings, now)


def spawn(settings: dict[str, Any], now: float, wanted: Critter | None = None,
          rng: random.Random | None = None) -> Visit:
    rng = rng or random
    JOURNAL.turn_month(time.time())
    if STATE.migration <= 0 and wanted is None and settings.get("migrations", True):
        odds = int(number(settings, "migration_odds", 10, 0, 1000))
        if odds > 0 and rng.randrange(odds) == 0:
            STATE.migration = MIGRATION_SIZE
            for place in _news_places(settings):
                _say(settings, community.words(MIGRATION, count=MIGRATION_SIZE), place)
    critter = wanted or pick(settings, JOURNAL.guardians, rng)
    if STATE.migration > 0:  # (counted after the pick, so every critter of it gets the better odds)
        STATE.migration -= 1
    STATE.session["visits"] = int(STATE.session.get("visits", 0)) + 1
    odds = int(number(settings, "glimmer_odds", 200, 0, 100000)) if settings.get("glimmers", True) else 0
    glimmer = odds > 0 and rng.randrange(odds) == 0
    if critter.rarity == "guardian":
        JOURNAL.guardians += 1
        JOURNAL.save()
    STATE.visit = Visit(critter, glimmer, now + STAY_S[critter.rarity], roll_level(critter))
    STATE.visit.health = STATE.visit.health_max = critter_battle.stats_at(critter.num, STATE.visit.level or 1)[0]
    STATE.next_at = None
    STATE.coming, STATE.gone = (), None
    _queue("spawn", now=now)
    STATE.card = card_now(settings, now)  # at once: the leaf drew the last critter, or none, till the next look
    STATE.next_call = now + rng.uniform(*CALL_EVERY)
    try:  # made here, not on the mixer thread
        if not unseen():
            STATE.call = (STATE.call[0] + 1 if STATE.call else 1, spawn_sound(critter, glimmer))
        for name in ("whoosh", "suck", "hum", "thud", "tock", "caught", "crack", "pop", "escape", "runaway") if not unseen() else ():
            sfx(name)  # the mixer thread only plays them
    except Exception:  # noqa: BLE001 (a call that can't be made is only quiet)
        log.debug("critter catch: no call for %s", critter.name, exc_info=True)
    for place in _news_places(settings):
        _say(settings, community.words(GLIMMER_SPAWN if glimmer else SPAWN, critter=critter.name,
                                       rarity=critter.rarity.title(), level=_lv(settings, STATE.visit, ", "),
                                       how=_how(settings, place)), place)
    return STATE.visit


def end(settings: dict[str, Any], now: float, status: str = "left", announce: bool = True) -> None:
    visit = STATE.visit
    if visit is None or visit.status != "wild":
        return
    visit.status, visit.ended = status, now
    if status == "left":  # caught by some or not, it's still standing there: it runs off
        _queue("run", now=now)
    STATE.card = card_now(settings, now)
    plan(settings, now)
    if announce and status == "left" and not visit.caught_by:
        for place in _news_places(settings):
            _say(settings, community.words(LEFT, critter=visit.critter.name), place)


def no_starter(key: str) -> bool:
    """A viewer who hasn't picked their starter critter yet can't catch (test: keys are the streamer's own tests)."""
    return not key.startswith("test:") and partners.PARTNERS.partner(key) is None


def starter_line(name: str) -> str:
    return community.words(NEED_STARTER, name=name, choices=", ".join(partners.name_of(n) for n in partners.starters()))


def throw(settings: dict[str, Any], key: str, name: str, jar: str, now: float, paid: bool,
          rng: random.Random | None = None, after: Any = None, lands: float = 0.0) -> str:
    """One Jar: "caught", "missed" or "fled" when it was thrown, else why not ("none", "too late", "already",
    "cooldown"), or "queued": the first attacker's few seconds are on, so it waits in line in the order it came in
    and is thrown when their Basket fails or their time is up (user 2026-12-25 "check whose throw comes in first and
    que them if the first fails"); `after(result)` is then told how it went (a reward to settle, Bits to keep).
    `lands`: their partner went in first and strikes then, so nothing is answered in chat before that."""
    result = _throw(settings, key, name, jar, now, paid, rng or random, after, lands)
    visit = STATE.visit
    if visit is not None and visit.first and visit.first[0] == key and result in ("caught", "missed", "fled"):
        visit.first = (*visit.first[:2], now)  # they've had their throw: the line moves on
    if result != "queued":
        throw_waiting(now, rng)
    return result


def throw_waiting(now: float, rng: random.Random | None = None) -> None:
    """The Baskets in line are thrown, first come first, once the first attacker's time is over (or the visit is)."""
    visit = STATE.visit
    if visit is None or not visit.waiting or (visit.status == "wild" and visit.first and now < visit.first[2]):
        return
    waiting, visit.waiting = visit.waiting, []
    if visit.status == "wild" and now >= visit.ends:
        visit.ends = now + 0.5  # (they were in line in time: it doesn't wander off under them)
    for settings, key, name, jar, paid, after in waiting:
        result = _throw(settings, key, name, jar, now, paid, rng or random, None)
        if after is not None:
            try:
                after(result)
            except Exception:  # noqa: BLE001 (one viewer's trouble never stops the line)
                log.warning("critter catch: a Basket in line couldn't be settled", exc_info=True)


def _throw(settings: dict[str, Any], key: str, name: str, jar: str, now: float, paid: bool,
           rng: random.Random, after: Any, lands: float = 0.0) -> str:
    visit = STATE.visit or STATE.gone
    place = key.partition(":")[0] or "twitch"
    def say(text: str) -> None:  # (user 2026-12-08) answered in the chat it came from
        if lands > now:
            _say_later(settings, lands, text, place)
        else:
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
    if visit is not None and visit.status != "wild" and throw_playing(now):
        # the Basket that ends the visit still plays: how it ends isn't given away, nor is it "no critter"
        if not paid:
            say(community.words(IN_BASKET, name=name, critter=visit.critter.name))
        return "in a basket"
    if visit is None or visit.status != "wild":
        if not paid and _hint_due(key, now):
            wait = None if STATE.next_at is None or STATE.paused or not STATE.live else STATE.next_at - now
            say(community.words(NONE_CHAT if unseen() else NONE_HERE, name=name)
                + (community.words(NEXT_IN, minutes=max(1, round(wait / 60))) if wait is not None and wait > 0 else ""))
        return "none"
    critter = visit.critter
    if no_starter(key):  # (user 2026-12-25) "they have to pick there starters first before they can start catching"
        if not paid:  # (a reward's Basket is given back with the same words: heard)
            say(starter_line(name))
        claim = getattr(partners, "claim_invite", None)  # (Fennel) told how to pick: the welcome doesn't repeat it
        if claim is not None:
            claim(key)
        return "no starter"
    if key in visit.keys:
        if not paid:
            say(community.words(ALREADY, name=name, critter=critter.name))
        return "already"
    if visit.first and visit.first[0] != key and now < visit.first[2]:  # the first attacker's few seconds
        if any(row[1] == key for row in visit.waiting):
            say(community.words(IN_LINE_ALREADY, name=name, first=visit.first[1]))
            return "first"
        visit.waiting.append((settings, key, name, jar, paid, after))
        say(community.words(IN_LINE, name=name, first=visit.first[1], jar=BASKETS.get(jar, BASKETS["jar"])[0]))
        return "queued"
    keeper = JOURNAL.keepers.get(key) or {}
    have = _has(keeper.get("v", ""), critter.num) and (not visit.glimmer or _has(keeper.get("g", ""), critter.num))
    levels = bool(settings.get("levels", True)) and visit.level > 0
    # a stronger one than theirs is worth a Basket (Fennel's partners take the higher level; the count stays)
    stronger = levels and have and visit.level > max(kept_level(keeper, critter.num), level_range(critter)[0])
    if have and not stronger and not settings.get("catch_again", False):  # in their Field Journal already: said, not thrown
        if not paid:  # a paid Jar is refunded with the reason (heard)
            say(community.words(HAVE_IT, name=name, critter=critter.name, number=critter.number))
        return "have it"
    gap = number(settings, "chat_cooldown", 30, 0, 3600)
    last = visit.last_throw.get(key)
    if not paid and last is not None and now - last < gap:
        say(community.words(COOLDOWN, name=name, seconds=max(1, int(gap - (now - last) + 0.999))))
        return "cooldown"
    visit.last_throw[key] = now
    jar_name = BASKETS.get(jar, BASKETS["jar"])[0]
    visit.thrown_line = f"{name} throws a {jar_name}!"
    words = {"name": name, "critter": critter.name + _lv(settings, visit), "jar": jar_name}
    if rng.random() * 100 < chance(critter, jar, visit.glimmer, settings, visit.level, worn(visit)):
        level = visit.level if levels else level_range(critter)[0]
        count = JOURNAL.record(key, name, critter, visit.glimmer, time.time(), level if levels else 0)
        for hook in list(ON_CATCH):
            try:
                hook(key, name, critter, visit.glimmer, level)
            except Exception:  # noqa: BLE001 (another part's trouble never loses the catch)
                log.warning("critter catch: a catch hook failed", exc_info=True)
        STATE.session["caught"].append(name)
        if visit.glimmer:
            STATE.session["glimmers"].append(f"{name} ({critter.name})")
        visit.caught_by.append(name)
        visit.keys.add(key)
        visit.line, visit.line_until = f"{name} caught it!", now + RESULT_S
        said = CAUGHT_AGAIN if have else GLIMMER_CAUGHT if visit.glimmer else CAUGHT
        lines = [community.words(said, count=count, total=len(village()), **words)]
        grew: list[str] = []
        if have:  # (user 2026-12-26 "if you catch a critter you already have it gives xp, so a feedback message for
            # that too") one they have teaches their partner instead: said with the catch
            earn, got = getattr(partners, "earn", None), partners.PARTNERS.partner(key)
            xp = earn(key, "again", level, grew.append) if earn is not None and got is not None else 0
            if xp:
                takes = max(1, partners.xp_for(got[2] + 1) - partners.xp_for(got[2]))
                lines[0] += community.words(AGAIN_XP, partner=partners.name_of(got[0], got[1]), xp=xp,
                                            percent=max(1, round(100 * xp / takes)))
        if not have and not visit.entry_said and settings.get("journal_entry", True):  # new to their journal
            visit.entry_said = True
            lines.append(community.words(ENTRY, number=critter.number, critter=critter.name, entry=critter.entry))
        from sprigcast import chat_bot  # (user 2026-12-17) a catch also earns Chat Bot points, when Points are on

        chat_bot.reward(key, pays(critter, visit.glimmer, settings), name, "Critter Catch")
        # (user 2026-12-25 "So the person who attacks first might lose the chance to catch it?") helping always
        # pays: everyone else whose partner wore it down is named, and earns a share of the catch's points
        helped = [k for k in sorted(visit.helpers, key=visit.helpers.get, reverse=True) if k != key]
        if helped:
            share = max(1, round(pays(critter, visit.glimmer, settings) * ASSIST_SHARE))
            for other in helped:
                chat_bot.reward(other, share, visit.helper_names.get(other, "").partition("'s ")[0], "Critter Catch assist")
            names = [visit.helper_names.get(k, "a partner") for k in helped[:ASSIST_NAMED]]
            more = len(helped) - len(names)
            lines[0] += community.words(ASSIST, helpers=", ".join(names) + (f" and {more} more" if more > 0 else ""))
        if not have and settings.get("milestones", True):  # a new critter can reach a Field Journal milestone
            keeper = JOURNAL.keepers.get(key) or {}
            reached = milestones(keeper, count)
            if reached:
                JOURNAL.save()
            for need, title, leaves in reached:
                given = chat_bot.reward(key, leaves, name, "Critter Catch milestone")
                lines.append(community.words(MILESTONE, name=name, count=need, title=title, leaves=given or leaves)
                             if given else community.words(MILESTONE.split(" +")[0], name=name, count=need,
                                                           title=title))
        said_after(_queue("throw", jar, "caught", name, now=now), "caught", *lines, *grew)
        # (Dew, build 18) a new key for build 18's new default: "first_only" was saved off in every older leaf
        if settings.get("first_catch_only", True):
            end(settings, now, "caught")
        return "caught"
    slow = float((critter_battle.effects().get(visit.effect) or {}).get("speed", 1.0))  # (Soaked: slower to bolt)
    bolts = rng.randrange(100) < FLEE[critter.rarity] * slow
    held = bolts and jar in NO_FLEE  # (Frost Basket) it would have run off: too cold to
    if bolts and not held:
        visit.line = f"It broke out of {name}'s {jar_name}!"
        start = _queue("throw", jar, "fled", name, now=now)
        end(settings, now, "fled")
        said_after(start, "fled", community.words(FLED, **words))
        return "fled"
    visit.line, visit.line_until = f"It broke out of {name}'s {jar_name}!", now + RESULT_S
    start = _queue("throw", jar, "missed", name, now=now)
    scorched = 0
    if jar in SCORCH and visit.health_max > 0:  # (Ember Basket) breaking out of it still singes: easier next throw
        before = visit.health
        visit.health = max(sliver(visit.health_max), before - max(1, round(visit.health_max * SCORCH[jar])))
        scorched = before - visit.health
    if scorched:  # its bar drops when it bursts out on the stage, not when the Basket was thrown
        visit.scorched = [*[row for row in visit.scorched if row[0] > now - 60], (start + BROKE_OUT_S, scorched)]
    # (a new key: "say_misses" was saved off in every older leaf; TikTok is never told a miss: the stream shows it)
    if settings.get("tell_misses", True) and not key.startswith("tiktok:"):
        hint = (settings.get("partner_help", True) and key not in visit.helpers and not no_starter(key)
                and key not in visit.miss_hinted)
        visit.miss_hinted.add(key)
        perk = (community.words(MISS_HELD) if held else community.words(
            MISS_SCORCHED, health=max(1, round(100 * visit.health / visit.health_max))) if scorched else "")
        said_after(start, "missed", community.words(MISSED, **words) + perk
                   + (community.words(MISS_HINT, command=_word(settings)) if hint else ""))
    return "missed"


ON_HELP: dict[str, Any] = {}  # fn(key, name, critter, level, share of its health taken), one per owner (Fennel: XP)


def send_partner(settings: dict[str, Any], key: str, name: str, now: float, rng: random.Random | None = None,
                 quiet: bool = False, throwing: bool = False) -> tuple[str, str]:
    """A viewer sends their partner in for one move (!catch send, or the extension): what happened and the words
    for it. "helped" (it struck), "worn" (it struck and the wild one is down to its sliver), or why not: "none",
    "off", "no partner", "out", "tired" (no moves left), "cooldown". quiet: the words aren't said in chat (the extension shows them).
    throwing: their Basket follows by itself, so nobody has to wait for them to throw first."""
    rng = rng or random
    place = key.partition(":")[0] or "twitch"
    visit = STATE.visit

    def done(result: str, text: str, chat: bool = True) -> tuple[str, str]:
        if chat and not quiet and text:
            _say(settings, text, place)
        return result, text

    if not settings.get("partner_help", True):
        return done("off", community.words(HELP_OFF, name=name))
    if visit is None or visit.status != "wild" or now >= visit.ends or visit.health_max <= 0:
        return done("none", community.words(NONE_CHAT if unseen() else NONE_HERE, name=name))
    got = partners.PARTNERS.partner(key)
    if got is None:
        return done("no partner", community.words(HELP_NO_PARTNER, name=name))
    num, glimmer, level = got
    partner = partners.name_of(num, glimmer)
    from sprigcast import critter_items  # (user 2026-12-26) a partner's hurt is kept, and heals back with time

    who = critter_items.of(key, num, glimmer)  # this critter's own record, shared with fights and team battles
    if key not in visit.out and critter_items.health(who) < critter_items.SPENT:
        return done("out", community.words(HELP_HURT, name=name, partner=partner,
                                           health=round(100 * critter_items.health(who))))
    if key in visit.out:
        return done("out", community.words(HELP_OUT, name=name, partner=partner))
    # (user 2026-12-26 "Each moves as a set number depending on the move and how strong it is") only moves with a use
    # left can be picked; with none, it waits for them to come back (time, or a Zestroot)
    table = critter_battle.moves()
    strikes = [m for m in partners.moves_of(key, num, level) if table[m]["kind"] == "strike"]
    fresh = [m for m in strikes if critter_items.moves_left(who, m, critter_items.uses_of(table[m])) >= 1]
    if strikes and not fresh:
        return done("tired", community.words(HELP_TIRED, name=name, partner=partner))
    effects = critter_battle.effects()
    ill = critter_items.effect(who)  # its status effect, from this game or any other
    mine_ill = effects.get(ill) or {}
    every = HELP_EVERY_S / max(0.25, float(mine_ill.get("speed", 1.0)))  # (Soaked: slower back on its feet)
    last = visit.last_help.get(key)
    if last is not None and now - last < every:
        return done("cooldown", community.words(HELP_WAIT, name=name, partner=partner,
                                                seconds=max(1, int(every - (now - last) + 0.999))))
    visit.last_help[key] = now
    wild = visit.critter
    wild_level = visit.level or 1
    shook = ""
    if ill and critter_battle.shakes_off(ill, partners.PARTNERS.bond(key), rng.random()):  # grit and friendship
        critter_items.set_effect(who, "")
        shook = community.words(SHOOK_OFF, words=community.words(mine_ill.get("over", ""), critter=partner))
        ill, mine_ill = "", {}
    if ill and rng.random() < float(mine_ill.get("skip", 0.0)):  # (Tangled, Drowsy) its turn is lost
        _effect_costs(who, mine_ill)
        return done("held", community.words(HELD, name=name, partner=partner, effect=ill.lower()))
    own_type = next((c.type for c in village() if c.num == num), "")
    mine, theirs = critter_battle.stats_at(num, level), critter_battle.stats_at(wild.num, wild_level)
    known = fresh
    move = critter_battle.pick(known, own_type, wild.type) if known else ""
    if move:
        critter_items.use_move(who, move, critter_items.uses_of(table[move]))
    hit = critter_battle.damage(move, level, mine[1], theirs[2], own_type, wild.type, rng.uniform(-1, 1)) if move else 1
    wild_ill = effects.get(visit.effect) or {}
    fumbled = bool(ill) and rng.random() < float(mine_ill.get("miss", 0.0))  # (Dazed) the strike misses
    hit = 0 if fumbled else max(1, round(hit * float(mine_ill.get("power", 1.0)) / max(0.25, float(wild_ill.get("guard", 1.0)))))
    kind = critter_battle.moves().get(move, {}).get("type", "Plain")
    times = critter_types.times(kind, wild.type)
    before = visit.health
    visit.health = max(sliver(visit.health_max), visit.health - (0 if fumbled else max(1, hit)))
    # the wild one's own effect, once a turn: shaken off (grit alone: it has no friend here), or it does its thing
    wild_notes = ""
    if visit.effect and critter_battle.shakes_off(visit.effect, 0, rng.random()):
        wild_notes += community.words(SHOOK_OFF, words=community.words(wild_ill.get("over", ""), critter=wild.name))
        visit.effect, wild_ill = "", {}
    elif wild_ill.get("health"):  # (Singed) with the strike, so its bar drops when the strike lands
        visit.health = max(sliver(visit.health_max), visit.health - max(1, round(visit.health_max * float(wild_ill["health"]))))
        wild_notes += community.words(EFFECT_HURT, effect=visit.effect.lower(), critter=wild.name)
    took = before - visit.health
    visit.helpers[key] = visit.helpers.get(key, 0) + took
    visit.helper_names[key] = f"{name}'s {partner}"
    struck_first = not visit.first
    how = "strong" if times > 1 else "weak" if times < 1 else "hit"
    if fumbled:
        how = "hit"
        text = community.words(FUMBLED, name=name, partner=partner, move=move or "a bump", critter=wild.name,
                               effect=ill.lower())
    else:
        text = community.words(HELPED, name=name, partner=partner, move=move or "a bump", critter=wild.name,
                               how=HELP_STRONG if times > 1 else HELP_WEAK if times < 1 else "",
                               health=max(1, round(100 * visit.health / visit.health_max)))
    text += shook + wild_notes  # (what was shaken off first, then what this strike left)
    if move and not fumbled and not visit.effect and critter_battle.moves().get(move, {}).get("effect"):
        gave = critter_battle.effect_of(move, wild.type, rng.random())  # a strong strike can leave its effect
        if gave:
            visit.effect, visit.effect_from = gave, now + HELP_HIT_S
            text += community.words(GOT_EFFECT, words=community.words(effects[gave].get("got", ""), critter=wild.name))
    wild_ill = effects.get(visit.effect) or {}
    back = ""
    if rng.randrange(HIT_BACK) == 0:  # now and then it hits back
        answers = [m for m in critter_battle.moves_at(wild.num, wild_level)
                   if critter_battle.moves()[m]["kind"] == "strike"]
        back = critter_battle.pick(answers, wild.type, own_type) if answers else ""
    if back and wild_ill.get("skip") and rng.random() < float(wild_ill["skip"]):  # (Tangled, Drowsy) no answer
        text += community.words(CANT_ANSWER, critter=wild.name, effect=visit.effect.lower())
        back = ""
    if back and wild_ill.get("miss") and rng.random() < float(wild_ill["miss"]):  # (Dazed) its answer misses
        text += community.words(ANSWER_MISSED, critter=wild.name, effect=visit.effect.lower(), move=back)
        back = ""
    if back:
        answer = critter_battle.damage(back, wild_level, theirs[1], mine[2], wild.type, own_type, rng.uniform(-1, 1))
        answer = max(1, round(answer * float(wild_ill.get("power", 1.0)) / max(0.25, float(mine_ill.get("guard", 1.0)))))
        left = round(mine[0] * critter_items.health(who)) - answer
        visit.partner_health[key] = left
        critter_items.set_health(who, max(0, left) / max(1, mine[0]))
        how += " back"
        text += community.words(HIT_BACK_LINE, critter=wild.name, move=back, partner=partner,
                                left=max(0, round(100 * left / max(1, mine[0]))))
        if left <= 0:
            visit.out.add(key)
            how += " out"
            text += community.words(KNOCKED_OUT, partner=partner)
        elif not critter_items.effect(who) and critter_battle.moves().get(back, {}).get("effect"):
            caught_it = critter_battle.effect_of(back, own_type, rng.random())  # and its answer can leave one too
            if caught_it:
                critter_items.set_effect(who, caught_it)
                text += community.words(GOT_EFFECT, words=community.words(effects[caught_it].get("got", ""),
                                                                           critter=partner))
    if ill:  # (Singed) what its own effect costs it each turn it takes
        cost = _effect_costs(who, mine_ill)
        if cost:
            text += community.words(EFFECT_HURT, effect=ill.lower(), critter=partner)
    lands = now  # when its strike lands on the stage: its words are said then, never before it's seen
    if unseen():
        visit.effect_from = min(visit.effect_from, now)
    elif len(STATE.moves) < HELP_DRAWN:  # drawn while the stage isn't busy: Baskets never wait behind a row of partners
        colour = critter_types.COLORS.get(kind, "#ffffff")
        art = next((c.art for c in village() if c.num == num), "")
        # (the move it used, so the stage plays that move's own animation, and the effect the partner has itself)
        told = f"{art}|{int(glimmer)}|{colour}|{took}|{move}|{critter_items.effect(who)}"
        lands = _queue("help", told, how, f"{name}'s {partner}", now=now) + HELP_HIT_S
        if visit.effect_from > now:
            visit.effect_from = lands
    earn = getattr(partners, "earn", None)  # (Fennel) a partner that helps earns experience
    if earn is not None:
        try:
            earn(key, "help", wild_level, lambda line: _say(settings, line, place))
        except Exception:  # noqa: BLE001
            log.warning("critter catch: no experience for a helping partner", exc_info=True)
    for hook in list(ON_HELP.values()):
        try:
            hook(key, name, wild, wild_level, took / visit.health_max)
        except Exception:  # noqa: BLE001 (another part's trouble never loses the move)
            log.warning("critter catch: a help hook failed", exc_info=True)
    STATE.card = card_now(settings, now)
    is_worn = visit.health <= sliver(visit.health_max)
    if not quiet and (settings.get("say_helps", False) or "out" in how or unseen()):
        _say_later(settings, lands, text, place)
    if struck_first and throwing:
        visit.first = (key, name, now)
    elif struck_first:  # theirs to throw at first: until FIRST_S after the strike has landed
        until = lands + FIRST_S
        visit.first = (key, name, until)
        visit.ends = max(visit.ends, until)  # (it never wanders off inside their few seconds)
        for where in _news_places(settings):
            _say_later(settings, lands, community.words(FIRST, name=name, partner=partner, seconds=int(FIRST_S)), where,
                       news=True)
    if is_worn and not visit.worn_said:
        visit.worn_said = True
        for where in _news_places(settings):
            _say_later(settings, lands, community.words(WORN_OUT, critter=wild.name), where, news=True)
    return ("fumbled" if fumbled else "worn" if is_worn else "helped"), text


def _effect_costs(who: str, effect: dict[str, Any]) -> float:
    """A turn with an effect that costs health (Singed): the share of its full health the critter lost."""
    from sprigcast import critter_items

    share = float(effect.get("health", 0.0))
    if share > 0:
        critter_items.set_health(who, max(0.0, critter_items.health(who) - share))
    return share


HELP_SAYS = {"helped": "{partner} struck! It's at {health}% health.", "worn": "It's worn out! Baskets work twice as well.",
             "none": "No critter is out right now.", "off": "Partners aren't helping on this stream.",
             "no partner": "Pick a partner critter first.", "out": "{partner} sits out this visit.",
             "cooldown": "{partner} is catching its breath.", "tired": "{partner} has no moves left for now.",
             "held": "{partner} is {effect} and lost its turn.", "fumbled": "{partner} is {effect} and missed."}  # (Heather) each fits one toast: under 60 characters
HELP_SAYS_BACK = "{partner} struck and was hit back! {health}% health."


def extension_help(settings: dict[str, Any], key: str, name: str, now: float | None = None) -> str:
    """The extension's Send Partner button (free: Bits never buy a stronger critter): a short line for the viewer."""
    result, text = send_partner(settings, key, name, time.monotonic() if now is None else now, quiet=True)
    got, visit = partners.PARTNERS.partner(key), STATE.visit
    partner = partners.name_of(got[0], got[1]) if got else "Your partner"
    health = max(1, round(100 * visit.health / visit.health_max)) if visit is not None and visit.health_max else 0
    if result in ("helped", "worn") and visit is not None and key in visit.out:
        return community.words(HELP_SAYS["out"], partner=partner)[:60]
    line = HELP_SAYS_BACK if result == "helped" and "hit back" in text else HELP_SAYS.get(result, "Something went wrong.")
    effect = next((n.lower() for n in critter_battle.effects() if f" is {n.lower()} and " in text), "unwell")
    return community.words(line, partner=partner, health=health, effect=effect)[:60]


EXTENSION_SAYS = {"caught": "You caught it! It's in your Field Journal.", "missed": "It broke out of your Basket! Try again.",
                  "fled": "It broke out and ran off!", "none": "No critter is out right now.",
                  "too late": "Too late, it wandered off.", "in a basket": "It's in a Basket right now. Wait a moment.",
                  "already": "You caught this one already.", "have it": "It's already in your Field Journal.",
                  "cooldown": "Your arm needs a rest. Try again in a few seconds.",
                  "first": "Your Basket is already in line.",
                  "no starter": "Pick your starter critter first, then catch.",
                  "queued": "You're in line. Your Basket goes right after theirs."}


EXTENSION_BITS = (25, 50, 100, 250, 500)  # the extension's catch-<n> products in the developer console
SAVED_ITEM = "basket"  # Bits Baskets that couldn't be thrown yet wait in the viewer's Pouch (acorn_extras), kept
NO_THROW = ("none", "too late", "in a basket", "already", "first", "no starter")


def extension_throw(settings: dict[str, Any], key: str, name: str, now: float | None = None, bits: int = 0,
                    jar: str | None = None) -> str:
    """The Catch button in the SprigCast Twitch extension (user 2026-12-23): on Twitch a catch costs something, as
    the channel point Baskets do, so the button throws for Bits (Twitch's receipt checked by the helper). Bits can't
    be given back, so a Basket that can't be thrown now (no critter out) is saved and thrown the next time they press
    it. What to tell the viewer."""
    if not settings.get("extension_button", True):
        return "The Catch button is off for this stream."
    from sprigcast import acorn_extras

    now = time.monotonic() if now is None else now
    if jar is not None and bits <= 0:  # (Heather) a Basket from their bag, by kind: used only when really thrown
        kind = jar if jar in BASKETS else "jar"
        if not bag(key, name)[0].get(kind):
            return f"No {BASKETS[kind][0]} in your bag. Buy more in the shop."

        def used(result: str) -> None:
            if result in ("caught", "missed", "fled"):
                acorn_extras.pouch_take(key, BAG_ITEM.format(jar=kind))

        result = throw(settings, key, name, kind, now, paid=True, after=used)
        used(result)
        return EXTENSION_SAYS.get(result, "Something went wrong. Try again.")
    if bits <= 0 and not acorn_extras.pouch(key).get(SAVED_ITEM):
        return "Throw a Basket with Bits here, or redeem one with channel points under the chat."
    jar = str(settings.get("extension_jar") or "honey")
    jar = jar if jar in JARS else "jar"
    def kept(result: str) -> None:  # its turn came: Bits for a Basket that still couldn't go are never lost
        if result not in ("caught", "missed", "fled") and bits > 0:
            acorn_extras.pouch_add(key, SAVED_ITEM, 1, name)
        elif result in ("caught", "missed", "fled") and bits <= 0:
            acorn_extras.pouch_take(key, SAVED_ITEM)

    result = throw({**settings, "catch_again": True}, key, name, jar, now, paid=True, after=kept)
    if result == "queued":
        return EXTENSION_SAYS["queued"]
    if result in NO_THROW:
        if bits > 0:
            acorn_extras.pouch_add(key, SAVED_ITEM, 1, name)
            log.info("critter catch: a Bits Basket was saved for the next critter")
            if result == "no starter":
                return "Your Basket is saved. Pick your starter critter first, then press Catch."
            return "No critter to throw at right now, so your Basket is saved. Press Catch when the next one is out."
        return EXTENSION_SAYS.get(result, "Something went wrong. Try again.")
    if bits <= 0:
        acorn_extras.pouch_take(key, SAVED_ITEM)
    elif settings.get("say_bits", True):
        _say(settings, f"{name} threw a {JARS[jar][0]} for {bits} Bits!", "twitch")
    return EXTENSION_SAYS.get(result, "Something went wrong. Try again.")


def extension_view(now: float, wall: float, settings: dict[str, Any] | None = None) -> dict | None:
    """For the extension's Catch tab: the critter out now and when it leaves (Unix seconds), what the Catch button
    costs in Bits and throws, and the channel point Baskets (title, cost) when they're on. None: no critter out."""
    visit = STATE.visit
    if visit is None or visit.status != "wild" or now >= visit.ends:
        return None
    settings = settings or {}
    out = {"name": visit.critter.name, "art": visit.critter.art, "glimmer": bool(visit.glimmer),
           "until": int(wall + visit.ends - now)}
    if settings.get("levels", True) and visit.level:
        out["level"] = visit.level
    out["types"] = list(critter_types.types_of(visit.critter.type))
    shop = extension_shop(settings)
    if shop:
        out["shop"] = shop  # (Heather) the shop card: prices in points, Bits packs
    out["starter"] = True  # (Heather) catching needs a starter: the page asks a viewer without one to pick first
    if visit.health_max > 0 and settings.get("partner_help", True):
        out["health"] = [visit.health, visit.health_max]  # the Send Partner button shows while this is here
        if visit.first and now < visit.first[2]:  # whose few seconds it is, and until when (Unix seconds)
            place, _, uid = visit.first[0].partition(":")  # (Heather) the page tells "is this me" by the Twitch id
            out["first"] = [visit.first[1], int(wall + visit.first[2] - now), uid if place == "twitch" else ""]
    try:
        bits = int(settings.get("extension_bits", 50))
    except (TypeError, ValueError):
        bits = 50
    jar = str(settings.get("extension_jar") or "honey")
    out["bits"] = bits if bits in EXTENSION_BITS else 50
    out["jar"] = BASKETS.get(jar, BASKETS["jar"])[0]
    if settings.get("jar_rewards", True) and REWARDS:
        out["rewards"] = [[_title(settings, jar), r.live_cost or r.cost] for jar, r in REWARDS.items()
                          if getattr(r, "id", "")][:3]
    return out


def heard(event: StreamEvent, now: float | None = None) -> str | None:
    """A Jar reward redeemed: what the throw did (refunded unless thrown). None: not ours."""
    settings = dict(_SETTINGS)
    if settings and event.kind == "cheer":
        return paid_gift(event, settings, now)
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
    def settle(result: str) -> None:  # the reward is kept when its Basket was thrown, given back when not
        thrown = result in ("caught", "missed", "fled")
        own[jar].settle(event.ref, thrown)
        if not thrown:
            _refund_line(settings, result, name, jar, event.platform)

    result = throw(settings, key, name, jar, time.monotonic() if now is None else now, paid=True, after=settle)
    if result != "queued":  # (in line: settled when its turn comes)
        settle(result)
    return result


def _refund_line(settings: dict[str, Any], result: str, name: str, jar: str, place: str) -> None:
    """A reward's Basket that wasn't thrown: the viewer is told why their points came back."""
    here = STATE.visit or STATE.gone
    named = here.critter.name if here else "it"
    reason = {"already": "you caught it already",
              "too late": f"too late, {named} already wandered off",
              "in a basket": f"{named} is in a Basket right now",
              "have it": f"{named} is already in your Field Journal",
              "first": "your other Basket is already in line",
              "no starter": "pick your starter critter first with !starter"
              }.get(result, "no critter is here right now")
    _say(settings, community.words(REFUNDED, name=name, jar=JARS[jar][0], reason=reason), place)


def live(on: bool, settings: dict[str, Any], now: float) -> None:
    if on and STATE.live:
        STATE.session["aired"] = _live_here() or STATE.session.get("aired")
    if on == STATE.live:
        return
    STATE.live = on
    if on:
        STATE.session = {"visits": 0, "caught": [], "glimmers": []}
        STATE.migration = 0
        plan(settings, now)
    else:  # the stream ended: the critter slips away quietly, and nothing visits until you're back
        end(settings, now, "left", announce=False)
        STATE.next_at, STATE.migration = None, 0
        if settings.get("recap_chat", True) and STATE.session.get("caught"):  # (none caught: it stays quiet)
            aired = STATE.session.get("aired")  # where it was on last: a place that ended earlier isn't told
            for place in ("twitch", "youtube", "kick"):
                if aired and place not in aired:
                    continue
                if place in _places(settings) or place == "twitch" and _twitch_signed_in():
                    _say(settings, recap_line(), place)


def recap_lines() -> tuple[str, list[str]]:
    """This stream's Critter Catch, for the Stream Recap card: a title and up to 4 short lines."""
    s = STATE.session
    caught = list(s.get("caught") or [])
    lines = [f"{_visits(s)}, {len(caught)} caught"]
    if caught:
        counts: dict[str, int] = {}
        for name in caught:
            counts[name] = counts.get(name, 0) + 1
        top = sorted(counts.items(), key=lambda kv: -kv[1])[:3]
        lines.append("Top Keepers: " + ", ".join(f"{n} {c}" for n, c in top))
    else:
        lines.append("Nobody caught one this time")
    glimmers = list(s.get("glimmers") or [])
    if glimmers:
        lines.append("Glimmers: " + ", ".join(glimmers[:3]))
    return "Stream Recap", lines


def _visits(session: dict) -> str:
    n = int(session.get("visits", 0))
    return f"{n} visit" if n == 1 else f"{n} visits"


def recap_line() -> str:
    s = STATE.session
    caught = list(s.get("caught") or [])
    if not caught:
        return community.words(NO_RECAP, visits=_visits(s))
    top = max(dict.fromkeys(caught), key=caught.count)  # (a tie: the first to catch one)
    glimmers = len(s.get("glimmers") or [])
    return community.words(RECAP, visits=_visits(s), caught=len(caught), top=top,
                           glimmers=f", {glimmers} Glimmer{'s' if glimmers != 1 else ''}" if glimmers else "")


def show_recap(now: float | None = None) -> None:
    """The Stream Recap on the stage for RECAP_S (by hand: menu, hotkey, crittercatch.recap)."""
    now = time.monotonic() if now is None else now
    title, lines = recap_lines()
    STATE.recap = (now + RECAP_S, title, tuple(lines))


def command(text: str, name: str, key: str, boss: bool, settings: dict[str, Any], now: float) -> str:
    """A chat line: what it did ("" for nothing)."""
    lands = 0.0  # when their partner strikes, if it goes in first: their Basket's words come after that

    def say(text: str) -> None:  # (user 2026-12-08) answered in the chat it came from
        if lands > 0:
            _say_later(settings, lands, text, key.partition(":")[0] or "twitch")
        else:
            _say(settings, text, key.partition(":")[0] or "twitch")

    words = text.strip().split()
    word = "!" + str(settings.get("command") or "catch").strip().lstrip("!").lower()
    if words and words[0].lower() == "!critters" and word != "!critters":  # the critter guide on the website
        line = partners.guide_line(key, name, " ".join(words[1:])) if STATE.live else ""
        if line:
            say(line)
        return "guide" if line else ""
    if words and words[0].lower() == "!starter" and word != "!starter":
        # picking a starter comes before catching, so it works here too (Chat Walkers hears it as well; one answers)
        line = partners.starter(key, name, " ".join(words[1:]), settings) if STATE.live else ""
        if line:
            say(line)
        return "starter" if line else ""
    if words and words[0].lower() == "!" + SHOP_WORD and word != "!" + SHOP_WORD:  # the Basket bag and shop
        if not STATE.live or not shop_open(settings, key):
            return ""
        say(shop_command(words[1:], name, key, settings))
        return "shop"
    if words and words[0].lower() == "!" + HEAL_WORD and word != "!" + HEAL_WORD:  # a healing item for their partner
        if not STATE.live or not shop_open(settings, key):
            return ""
        say(heal_command(words[1:], name, key))
        return "heal"
    if not words or words[0].lower() != word:
        return ""
    sub = words[1].lower() if len(words) > 1 else ""
    if sub in ("journal", "dex"):  # the Critter Dex: what they've caught, by rarity
        keeper = JOURNAL.keepers.get(key) or {"v": "", "g": "", "month": 0}
        by = {r: f"{sum(_has(keeper.get('v', ''), c.num) for c in village() if c.rarity == r)}/"
                 f"{sum(c.rarity == r for c in village())}" for r in ("common", "uncommon", "rare", "guardian")}
        say(community.words(DEX, name=name, count=Journal.count(keeper), total=len(village()),
                                       glimmers=Journal.count(keeper, glimmers=True),
                                       month=int(keeper.get("month", 0)), **by)
            + (community.words(TITLE_LINE, title=keeper["title"]) if keeper.get("title") else ""))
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
        strong, weak = critter_types.strong_against(critter.type), critter_types.weak_to(critter.type)
        if strong and weak:
            say(community.words(MATCHUP, critter=critter.name, strong=", ".join(strong), weak=", ".join(weak),
                                neutral=", ".join(critter_types.neutral_to(critter.type))))
        return "info"
    if sub in HELP_WORDS:
        return send_partner(settings, key, name, now)[0]
    if sub in ("spawn", "end", "pause", "resume"):
        if not boss:
            return ""
        return boss_command(sub, " ".join(words[2:]), settings, now)
    typed = (twitch_typed(settings) if key.startswith("twitch:") else kick_typed(settings)
             if key.startswith("kick:") else tiktok_typed(settings) if key.startswith("tiktok:")
             else settings.get("chat_throws", True))
    if not typed:  # Baskets are thrown another way here: said, not silence (once in a while per viewer, on air)
        _left_quiet(key.partition(":")[0], settings)
        line = _by_rewards(name, key, settings, now)
        if line:
            say(line)
        return "how" if line else ""
    # (user 2026-12-26 "When I did !catch i did not battle" .. "Yes to weaken the critter") their first !catch of a
    # visit sends their partner in to wear it down, and their Basket is thrown right after (user 2026-12-30 "it should
    # throw basket right after, because twitch block the person from typing !catch back to back"). Rewards and the extension's
    # Baskets are thrown as they are: those have their own Send Partner.
    visit = STATE.visit
    if (settings.get("partner_help", True) and visit is not None and visit.status == "wild" and now < visit.ends
            and visit.health_max > 0 and key not in visit.helpers and key not in visit.last_help
            and key not in visit.out and key not in visit.keys
            and not (visit.first and visit.first[0] != key and now < visit.first[2])
            and partners.PARTNERS.partner(key) is not None):
        waiting = STATE.moves
        result, text = send_partner(settings, key, name, now, quiet=True, throwing=True)
        if result in ("helped", "worn", "fumbled", "held"):  # what its move did (and took back), as it strikes
            lands = STATE.moves[-1][1] + HELP_HIT_S if STATE.moves and STATE.moves is not waiting else now
            _say_later(settings, lands, text, key.partition(":")[0] or "twitch")
    if not shop_open(settings, key) or no_starter(key):
        return throw(settings, key, name, "jar", now, paid=False, lands=lands)
    # a Basket from their bag: the kind they named (!catch honey), else the plain one, else the best they have
    from sprigcast import acorn_extras

    have, gift = bag(key, name)
    if gift:
        say(community.words(BAG_GIFT, name=name, count=STARTER_BASKETS).strip())
    wanted = JAR_WORDS.get(sub, "")
    if wanted and not have[wanted]:
        say(community.words(BAG_NONE, name=name, jar=BASKETS[wanted][0],
                            have=community.words(BAG, name=name, have=_carried(key), word=SHOP_WORD)))
        return "no baskets"
    jar = wanted or next((j for j in JARS if have[j]), "") or next((j for j in BASKETS if have[j]), "")
    if not jar:
        if _hint_due("bag:" + key, now):
            say(community.words(BAG_OUT, name=name, word=SHOP_WORD))
        return "no baskets"

    def used(result: str) -> None:  # only a Basket that was really thrown leaves the bag
        if result in ("caught", "missed", "fled"):
            acorn_extras.pouch_take(key, BAG_ITEM.format(jar=jar))

    result = throw(settings, key, name, jar, now, paid=False, after=used, lands=lands)
    used(result)
    return result


def call_in(settings: dict[str, Any], now: float, wanted: Critter | None = None) -> None:
    """A critter sent by hand: now, or once the last one's move has played out (it was cut off before)."""
    if busy(now):
        STATE.coming = (wanted,)
    else:
        spawn(settings, now, wanted)


def boss_command(sub: str, rest: str, settings: dict[str, Any], now: float) -> str:
    if sub == "spawn":
        if STATE.visit is not None and STATE.visit.status == "wild":
            return ""
        call_in(settings, now, find(rest))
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
    if STATE.live:  # (Fennel) !starter is answered here when Chat Walkers doesn't: the Chat Bot's hello may tell
        takes, taken = getattr(partners, "takes_starters", None), getattr(partners, "starters_taken_by", None)
        if takes is not None and not (taken is not None and taken("chat_walkers")):  # viewers how to pick
            takes("critter_catch")
    version = FEED.version
    if version == _SEEN[0]:
        return
    _SEEN[0], lines = FEED.snapshot()
    if _SEEN[1] is None:  # what chat said before it was added isn't a throw now
        _SEEN[1] = max((line.at for line in lines), default=0.0)
        return
    newest = _SEEN[1]
    # (user 2026-12-08) YouTube throws by chat; Twitch by its rewards (chat only if asked); Kick by its rewards, and
    # by chat once its viewers have a bag (kick_typed). Asked once a read, not for every line.
    typed_here = ("twitch", "youtube", *(("kick",) if kick_typed(settings) else ()),
                  *(("tiktok",) if tiktok_typed(settings) else ()))
    for line in lines:
        if line.at <= _SEEN[1]:
            continue
        newest = max(newest, line.at)
        message = line.message
        if not message.notice:
            chatted(message, now)
        if (STATE.live and not message.notice and not getattr(message, "ignored", "")
                and message.platform in typed_here):
            daily_baskets(settings, f"{message.platform}:{message.user_id or message.user.lower()}",
                          message.user or "Someone", now)
        if message.notice or getattr(message, "ignored", "") or not message.text.startswith("!"):
            continue
        if message.platform not in typed_here:  # Kick by its rewards only: a plain !catch is told so, no more
            if message.platform in ("kick", "tiktok") and message.text.strip().lower() == _word(settings).lower():
                command(message.text, message.user or "Someone", f"{message.platform}:{message.user_id or message.user.lower()}",
                        False, settings, now)
            continue
        key = f"{message.platform}:{message.user_id or message.user.lower()}"
        boss = bool({"moderator", "broadcaster"} & set(message.badges))
        command(message.text, message.user or "Someone", key, boss, settings, now)
    _SEEN[1] = newest


def tick(settings: dict[str, Any], now: float) -> None:
    """Once a second on the UI thread: live or not, visits coming and going, chat, the rewards, the card."""
    join_partners()
    live(live_for_viewers() is not None and (_twitch_signed_in() or _youtube_chat()), settings, now)
    say_due(settings, now)
    daily_said(settings, now)
    paid_said(settings, now)
    tiktok_said()
    if not busy(now):  # a look changed halfway through a move left a gap before the next one
        STATE.look = _look(settings)
    throw_waiting(now)  # the first attacker's time is up: the Baskets in line go, first come first
    visit = STATE.visit
    if visit is not None and visit.status == "wild" and now >= visit.ends and not throw_playing(now):
        end(settings, now)  # (user 2026-12-19) a Jar thrown just before time's up plays out before it runs off
    elif (visit is None or visit.status != "wild") and not busy(now):
        if STATE.coming:
            spawn(settings, now, STATE.coming[0])
        elif STATE.live and not STATE.paused and STATE.next_at is not None and now >= STATE.next_at:
            spawn(settings, now)
    visit = STATE.visit
    if (visit is not None and visit.status == "wild" and STATE.next_call is not None and now >= STATE.next_call
            and not unseen() and not STATE.moves and _standing(now) < 8 and (_stand(visit.critter.art, now) or 0) < STAND_STILL):
        # (never halfway through a look about) it calls out now and then while it waits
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
    chip = f"{'Glimmer' if visit.glimmer else critter.rarity.title()} · {critter.type}{_lv(settings, visit, ' · ')}"
    more = ()
    if visit.health_max > 0 and settings.get("partner_help", True):  # its health (0..1), whether it was hit, its types
        shown = health_shown(visit, now)
        more = (shown, shown < 1.0, critter_types.types_of(critter.type),
                visit.effect if now >= visit.effect_from else "")  # (its effect, once the strike has landed)
    # (caught or run off by the Basket right behind a partner's move: it still stands there while that move plays)
    if visit.status == "wild" or (moving(now) or ("",))[0] == "help":
        share = max(0.0, min(1.0, (visit.ends - now) / STAY_S[critter.rarity]))
        return (critter.art, visit.glimmer, name, chip, critter.rarity, round(share, 2), True, *more)
    if moving(now):
        return (critter.art, visit.glimmer, name, chip, critter.rarity, 0.0, False, *more)
    STATE.visit, STATE.gone = None, visit if visit.status == "left" else None
    return ()


def _heard(event: StreamEvent) -> None:
    heard(event)


EVENTS.listen(_heard)


def clear_out() -> None:
    """Critter Catch was taken off the garden: nothing is left waiting on a stage, and its rewards are hidden (left
    open, viewers' points went into Baskets nobody threw)."""
    if STATE.visit is not None or STATE.moves or STATE.card or STATE.next_at is not None or any(_OPEN.values()):
        STATE.visit = STATE.gone = STATE.next_at = None
        STATE.moves, STATE.later, STATE.card, STATE.coming, STATE.live = [], [], (), (), False
        open_rewards({})


_WARMED = [False]


def warm() -> None:
    """(report SC-QEEB52, a low-end PC: the first spawn held the window for 0.9 s reading the battle data) What a
    spawn reads from disk the first time is read once on a worker, as soon as Critter Catch is in the garden."""
    if _WARMED[0]:
        return
    _WARMED[0] = True

    def read() -> None:
        try:
            critter_battle.warm()
            village()
        except Exception:  # noqa: BLE001 (a spawn reads it itself then, as before)
            log.debug("critter catch: warming the critter data failed", exc_info=True)

    threading.Thread(target=read, name="critter-catch-warm", daemon=True).start()


def look_now(api) -> None:
    settings = community.settings_of(api, KIND, CritterCatchSource.defaults)
    _SETTINGS.clear()
    if settings is None:
        if api is not None:  # (None: no window yet, so nothing is known)
            clear_out()
        return
    _SETTINGS.update(settings)
    warm()
    if settings.get("jar_rewards", True):
        for jar, (jar_name, _bonus, cost, prompt) in JARS.items():
            first = REWARD_TITLE.format(jar=jar_name)
            reward = REWARDS.get(jar)
            if reward is None:  # made once: each one made joins SprigCast's list of its own rewards for good
                reward = REWARDS[jar] = community.OwnReward(first, cost, prompt, key=f"critter_catch:{jar}")
            reward.manages_on = True  # shown only while a critter is out (Show In leaves it to Critter Catch)
            reward.ensure(picked=settings.get(f"{jar}_reward_id"))  # pick only: never a name or a cost
    kick_reward = getattr(community, "KickReward", None)  # (Root PR 1367) Kick channel rewards
    if kick_reward is not None and settings.get("kick_jars", True):
        for jar, (jar_name, _bonus, cost, prompt) in JARS.items():
            first = REWARD_TITLE.format(jar=jar_name)
            reward = KICK_REWARDS.get(jar)
            if reward is None:
                reward = KICK_REWARDS[jar] = kick_reward(first, cost, prompt, key=f"critter_catch:kick:{jar}")
            reward.manages_on = True
            reward.ensure(picked=settings.get(f"kick_{jar}_reward_id"))
    tick(settings, time.monotonic())
    _tell_apps(api)


def _tell_apps(api) -> None:
    """crittercatch.changed for the phone app, at most once a second and only when something did change."""
    what = critter_phone.changed()
    if what and api is not None:
        send_event(api, "crittercatch.changed", {"what": what})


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

PAINTED = os.environ.get("SPRIGCAST_CATCH_PAINTED", "") == "1"  # paint the whole stage even with the native engine
MOVE_FPS = 30
IDLE_FPS = 12  # looking about while nothing else moves: smooth enough, and light
WALK_S = 1.5
BANNER_S = 2.6
FIELD_W = ART * 2.3  # the stage's width in use, from its right edge
WALK_FROM = FIELD_W / ART - 1.0  # in ART units left of its spot: the field's left edge, still inside the leaf
CHIP_INK = {"common": "#ffffff", "uncommon": "#9fe0a8", "rare": "#8fc6ff", "guardian": "#f2c94c", "glimmer": "#f2c94c"}
LOOKS = (("critter", "Just the Critter"), ("card", "Name and Timer"))

# Alive (user 2026-12-08 "i want it to feel alive", mockup "Critter Catch: Alive"): it breathes, blinks, looks about, and
# now and then calls out.
BREATH_S = 2.2
ROUND_S = 7.0  # once in this long it looks about, and blinks once more at another moment
BLINK_S = 0.16
CALL_S = 0.6
CALL_EVERY = (14.0, 26.0)  # seconds between its calls while it waits
LEAP_S, LAND_S = 0.6, 0.45  # Just the Critter: a puff, then it leaps out and lands
SPAWN_S = 0.15 + LEAP_S + LAND_S
LOOK_AROUND_S, SCURRY_S = 0.9, 0.9  # time's up: it looks around, then scurries off
STRIDE_S = 0.5

# The Woven Basket (user 2026-12-08, picked over the Jar; "falls from the sky"): it falls from above and stops over the
# critter, a beam of light pulls the critter up inside, it drops over the spot and rocks three times. Caught: a click,
# its flower opens with stars, and it sits a few seconds. Broke out: it struggles, then the Basket breaks apart
# (always: user 2026-12-23, thrown aside "flies away awkwardly"), and only once it's gone does the critter spring back;
# a fled one then bolts.
SKY_FADE = ART * 0.2  # the top of the stage where a falling Basket fades in (box units)
FALL_S, BEAM_S, PULL_S, BEAM_OFF_S, DROP_S, SQUASH_S = 0.8, 0.22, 0.65, 0.32, 0.3, 0.24
ROCK_WAIT_S, ROCK_S, ROCKS = 0.32, 0.52, 3
PRE_S = FALL_S + BEAM_S + PULL_S + BEAM_OFF_S + DROP_S + SQUASH_S + ROCKS * (ROCK_WAIT_S + ROCK_S)  # 5.05 s
CAUGHT_WAIT_S, SETTLE_S, SIT_S, FADE_S, GROW_S = 0.25, 0.55, 2.8, 0.5, 0.65
CAUGHT_S = CAUGHT_WAIT_S + SETTLE_S + SIT_S + FADE_S + GROW_S
STRUGGLE_WAIT_S, STRUGGLE_S, BREAK_S, OUT_GAP_S, OUT_HOLD_S = 0.2, 0.6, 1.15, 0.15, 0.35
BROKE_OUT_S = PRE_S + STRUGGLE_WAIT_S + STRUGGLE_S  # into a throw that fails, the Basket cracks open
OUT_S = STRUGGLE_WAIT_S + STRUGGLE_S + BREAK_S + OUT_GAP_S + GROW_S + OUT_HOLD_S
FREE_S = BREAK_S + OUT_GAP_S + GROW_S + OUT_HOLD_S  # "Broke free!": from the Basket's break to the move's end
RAN_S = 1.8  # "It ran off!": from when it bolts (SCURRY_S), so it's read before it goes
M = ART / 170  # the mockup's pixels (its critter is 170 px) in box units
BASKET_W = ART * 0.66
BASKET_H = BASKET_W * 62 / 66
BASKET_UNIT = BASKET_W / 2.12 / 84  # box units for one pixel of a Basket's film (its mouth is 2.12 units of 84 across)
SCALE = 1.5 / critter_stage.UNIT  # box units for one pixel of a critter's film: as tall as its drawing in an ART square
GROUND = TALL - ART * 0.09  # where feet and Baskets stand (big paws reach a little below it)


# A partner's move: it runs in from the left, strikes (the wild one flinches, its health drops), now and then takes
# a hit back, and runs off again (or, knocked out, sinks away)
# (user 2026-12-26 "the moves come out while the critter is spawning to attack": a move starts only once the partner
# has arrived and stands still, so its strike lands HELP_STRIKE_AT_S after that: longer than any move takes to reach)
HELP_RUN_S, HELP_STRIKE_AT_S, HELP_FLINCH_S, HELP_BACK_S, HELP_LEAVE_S = 0.55, 0.85, 0.5, 0.6, 0.6
HELP_HIT_S = HELP_RUN_S + HELP_STRIKE_AT_S  # when its strike lands
HELP_BUMP_S = 0.2  # a bump (no move) starts this long before it lands
HELP_STRIKE_S = 0.45
# How a partner's body moves with its move (critter_move_fx.look): how far it goes toward the wild one (in ART; below
# 0: back first, then in), how high it hops, how much taller it rears
HELP_BODY = {"": (0.22, 0.0, 0.0), "throw": (-0.1, 0.03, 0.04), "spray": (-0.07, 0.0, 0.1), "drop": (0.06, 0.14, 0.0),
             "swipe": (0.36, 0.04, 0.0), "rush": (0.5, 0.0, -0.06), "storm": (0.04, 0.08, 0.14)}
FX_SIZE = ART * 0.46  # what critter_move_fx takes as a critter's height: its pictures stay inside the stage at this
ILL_FPS = 12
ILL_MOST = ART * 0.52  # a status effect's pictures are drawn for a critter this tall at most (they stay in the stage)
PARTNER_X = -ART * 0.82  # where a partner stands, from the wild critter's feet


def unseen() -> bool:
    """Overlay: Hide, Chat Only. Nothing is drawn or played, so no move takes time and chat answers at once."""
    return on_screen.chat_only(_SETTINGS) if _SETTINGS else False


def _move_length(kind: str, result: str = "") -> float:
    if unseen():
        return 0.0
    look = STATE.look
    if kind == "spawn":
        return SPAWN_S if look == "critter" else WALK_S + 0.9
    if kind == "run":
        return LOOK_AROUND_S + SCURRY_S
    if kind == "call":
        return CALL_S
    if kind == "help":
        return HELP_HIT_S + HELP_FLINCH_S + (HELP_BACK_S if "back" in result else 0.0) + HELP_LEAVE_S
    if result == "caught":
        return PRE_S + CAUGHT_S
    return PRE_S + OUT_S + (RAN_S if result == "fled" else 0.0)


QUEUE_MOST = 12  # throws waiting their turn; dropping the one playing left the critter standing idle for minutes


def _queue(kind: str, jar: str = "", result: str = "", keeper: str = "", now: float | None = None) -> float:
    """A move to play, and when it starts: a walk-in plays now; throws and the walk-off wait for the move before
    them."""
    now = time.monotonic() if now is None else now  # the caller's clock, so moves and visits keep one time
    if unseen():
        STATE.moves = []
        return now
    if kind == "spawn":
        STATE.moves = [(kind, now, jar, result, keeper)]
        return now
    if kind == "throw" and result == "missed" and len(STATE.moves) >= QUEUE_MOST:
        return max(m[1] + _move_length(m[0], m[3]) for m in STATE.moves)  # a long wait already: said, not drawn
    start = max(now, max((m[1] + _move_length(m[0], m[3]) for m in STATE.moves), default=now))
    STATE.moves = STATE.moves + [(kind, start, jar, result, keeper)]
    return start


def throw_playing(now: float) -> bool:
    """A Jar thrown is still playing (or waiting its turn) on the stage. Time's up waits for it: !catch just before
    the end showed the critter running off in chat while the Jar still fell, then it ran (user 2026-12-19)."""
    return any(m[0] == "throw" and m[1] + _move_length(m[0], m[3]) > now for m in STATE.moves)


def busy(now: float) -> bool:
    """Any move is still playing or waiting its turn."""
    return any(m[1] + _move_length(m[0], m[3]) > now for m in STATE.moves)


def moving(now: float | None = None) -> tuple:
    """The move being drawn now, as (kind, seconds into it, jar, result, Keeper, whether another
    move follows), or () when still."""
    t = time.monotonic() if now is None else now
    while STATE.moves and t - STATE.moves[0][1] >= _move_length(STATE.moves[0][0], STATE.moves[0][3]):
        last = STATE.moves.pop(0)
        STATE.still = last[1] + _move_length(last[0], last[3])
    if not STATE.moves or t < STATE.moves[0][1]:
        return ()
    kind, started, jar, result, keeper = STATE.moves[0]
    return kind, t - started, jar, result, keeper, len(STATE.moves) > 1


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
        "shard": _bezier(.2, .6, .4, 1), "grow": _bezier(.3, 1.4, .5, 1)}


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
        self.critter = (0.0, 0.0, 1.0, 1.0, 0.0, 1.0)  # dx, dy, scale x, scale y, turn, opacity (about its feet)
        self.act = ("idle", 0)  # the picture of its film: the move, and how far through it
        self.right = True  # it faces right, as drawn
        self.shown = True
        self.glow = 0.0  # the beam's light on the critter as it's pulled up
        self.shadow = 1.0
        self.shadow_dx = 0.0  # the shadow follows a critter that runs off
        self.plate = 1.0
        self.keeper = ""
        self.sky = False  # something comes down through the top of the stage: it fades in there, never cut off
        self.keeper_over: tuple | None = None  # the pill sits over a partner instead: its middle x, its bottom y
        self.basket: tuple | None = None  # its foot x, y, opacity, size, and its film's move and picture
        self.beam: tuple | None = None  # top y, bottom y, opacity
        self.beam_look: tuple = ("#fff4c4", "#ffe27a")  # the beam's light at the Basket and lower down (its kind's)
        self.motes: tuple | None = None  # (top y, ground y, seconds into the pull)
        self.puff: float = -1.0  # seconds into a puff of smoke at its feet
        self.dust: list = []  # little puffs along the ground: (x, seconds old)
        self.banner: tuple | None = None  # big, small, colour, seconds into it
        self.sparks: list = []  # (x, y, at 0..1, spread, colours, count, seed)
        self.partner: tuple | None = None  # a viewer's partner: art, glimmer, dx from the wild one, dy, act, opacity,
        # faces right, squash
        self.rings: list = []  # a strike landing: (x, y, 0..1, colour)
        self.number: tuple | None = None  # the health a strike took: (text, 0..1)
        self.health = 0.0  # the health bar's opacity
        self.fx: tuple | None = None  # a move's own animation (critter_move_fx): move, seconds in, from x, y, to x, y
        self.ills: list = []  # a status effect playing on a critter: (effect, x, y of its middle, its height)


def _spot(card: tuple) -> tuple[float, float, float, float]:
    """The critter's feet (x, ground y), its top and where the Basket's foot hovers, in box units. One that's wide
    stands a little further in, so it's never cut by the stage's edge."""
    known = critter_stage.info(card[0]) or {"size": (240, 240), "foot": (120, 235), "tall": 180}
    beyond = (known["size"][0] - known["foot"][0]) * SCALE + 4
    top = GROUND - known["tall"] * SCALE
    return W - max(ART / 2, min(ART * 0.8, beyond)), GROUND, top, max(4.0, top - BASKET_H - ART * 0.05) + BASKET_H


def _standing(now: float) -> int:
    """Its picture while it waits: breathing, and once a round (ROUND_S) a look about and, at another moment, a blink.
    A little uneven, as in life, and the same on every leaf."""
    turn = int(now // ROUND_S)
    t = now - turn * ROUND_S
    rng = random.Random(turn)
    look, blink = rng.uniform(0.3, 3.0), rng.uniform(4.6, ROUND_S - BLINK_S)
    if 0 <= t - look < 16 / IDLE_FPS and turn * ROUND_S + look >= STATE.still:  # never from halfway, after a move
        return 8 + int((t - look) * IDLE_FPS)
    if 0 <= t - blink < BLINK_S:
        return 24
    return int((now % BREATH_S) / BREATH_S * 8)


STAND_LIGHT_FPS = 6
STAND_STILL = 8  # a standing film's first pictures: it faces ahead, so a call can start from them with no jump


def _stand(art: str, now: float) -> int | None:
    """The picture of a critter's own standing film, when it has one ("stand" in stage.json): one long loop drawn
    for it alone, breathing, shifting, looking about and blinking, shown IDLE_FPS times a second (user 2026-12-24,
    of eight breathing pictures over 2.2 s: "the idle animation, looks robotic"). It starts over when a move ends, so
    it carries on from the pose the move left it in. None: it has the 26 idle pictures only (_standing)."""
    count = next((n for move, n in (critter_stage.info(art) or {}).get("actions", ()) if move == "stand"), 0)
    if not count:
        return None
    rate = motion.fps(IDLE_FPS, STAND_LIGHT_FPS)  # (Light plug-in motion: every other picture, so half the redraws)
    return int(int(max(0.0, now - STATE.still) * rate) / rate * IDLE_FPS + 0.001) % count


def _film_at(t: float, length: float, first: int, last: int) -> int:
    """The picture, first to last, for t seconds into a stretch that long."""
    return first + min(last - first, int(max(0.0, t) / length * (last - first + 1)))


TURN_S = 0.28  # a rebuilt critter that bolts from standing turns and drops onto all fours first (its look's end)


def _scurry(pose: _Pose, t: float, turns: bool = False) -> None:
    """It runs off to the left, kicking up dust, fading before the stage ends. turns: from standing still, in a film
    whose "look" ends turned to go (a rebuilt critter's: those with a "stand"); the others' just start running."""
    if turns and t < TURN_S:
        pose.act, pose.shown, pose.plate, pose.shadow = ("look", 8 + min(6, int(t / TURN_S * 7))), True, 0.0, 1.0
        return
    t -= TURN_S if turns else 0.0
    k = max(0.0, min(1.0, t / SCURRY_S))

    def where(share: float) -> float:
        return _keys([(0, (0.0,)), (1, (-WALK_FROM * ART,))], share, "in")[0]
    fade = max(0.0, min(1.0, (1 - k) / 0.3))
    pose.act, pose.right = ("run", int(t / STRIDE_S * 16) % 16), False
    pose.critter = (where(k), 0.0, 1.0, 1.0, 0.0, fade)
    pose.shown, pose.plate, pose.shadow, pose.shadow_dx = fade > 0, 0.0, fade, where(k)
    pose.dust = [(where(i * 0.09 / SCURRY_S) + ART * 0.12, t - i * 0.09) for i in range(int(min(t, SCURRY_S) / 0.09) + 1)]


def _pose(card: tuple, move: tuple, look: str = "critter", now: float = 0.0) -> _Pose:
    """One frame: where everything is. Its health bar comes and goes with the name plate (Name and Timer: never
    before the critter has arrived; user 2026-12-25 "the life shows before its spawn")."""
    pose = _pose_of(card, move, look, now)
    if look == "card" and not (move and move[0] == "help"):
        pose.health = pose.plate
    return pose


def _pose_of(card: tuple, move: tuple, look: str = "critter", now: float = 0.0) -> _Pose:
    pose = _Pose()
    here = card[6] if len(card) > 6 else True
    pose.shown = here
    pose.plate = 1.0 if here and look == "card" else 0.0
    pose.shadow = 1.0 if here else 0.0
    pose.act = ("idle", _standing(now))
    stand = _stand(card[0], now) if card else None
    if stand is not None:
        pose.act = ("stand", stand)
    hurt = len(card) > 8 and bool(card[8])  # Just the Critter: its health shows once a partner has struck it
    pose.health = pose.plate if look == "card" else 1.0 if here and hurt else 0.0
    ill = card[10] if len(card) > 10 else ""
    if ill and here:  # its status effect plays on it for as long as it has it
        cx, ground, top, _hover = _spot(card)
        pose.ills.append((ill, cx, (ground + top) / 2, ground - top))
    if not move:
        return pose
    kind, at, jar, result, keeper = move[:5]
    cx, ground, top, _hover = _spot(card)
    pose.health = pose.health if look == "card" or kind in ("help", "call") else 0.0
    if kind == "help":
        _help_pose(pose, card, at, jar, result, keeper)
        return pose
    twinkle = (cx, (ground + top) / 2, ART * 0.7, ("#fff3b0", "#ffd36e", "#ffffff"), 14, 3)
    if kind == "call":  # its head back, it calls out (its time may run out meanwhile: it's still there)
        pose.shown, pose.shadow = True, 1.0
        pose.act = ("call", _film_at(at, CALL_S, 0, 8))
        return pose
    if kind == "spawn" and look == "critter":  # a puff, then it leaps out and lands with a squash
        pose.plate = 0.0
        pose.puff = at
        t = at - 0.15
        if t < 0:
            pose.shown, pose.shadow = False, 0.0
            return pose
        dy, size = _keys([(0, (8 * M, 0.25)), (0.5, (-62 * M, 0.95)), (1, (0, 1))], t / LEAP_S, "out" if t < LEAP_S / 2
                         else "in")
        pose.act = ("spawn", _film_at(t, LEAP_S, 0, 9) if t < LEAP_S else _film_at(t - LEAP_S, LAND_S, 10, 16))
        pose.shown, pose.shadow, pose.critter = True, min(1.0, t / 0.3), (0.0, dy, size, size, 0.0, 1.0)
        if t >= LEAP_S:
            pose.dust = _thump(t - LEAP_S)
        if card[1]:  # a Glimmer twinkles as it lands
            pose.sparks.append((*twinkle[:2], t / 0.9, *twinkle[2:]))
        return pose
    if kind == "spawn":  # Name and Timer: it runs in from the left to its spot, then its plate shows
        # (Dew 2026-12-08: coming in from past the right edge cut it off at the leaf's edge, so it stays inside.)
        k = at / WALK_S
        if k < 1:
            x = _keys([(0, (-WALK_FROM * ART,)), (1, (0.0,))], k, "ease")[0]
            pose.act, pose.critter = ("run", int(at / STRIDE_S * 16) % 16), (x, 0.0, 1.0, 1.0, 0.0, min(1.0, k / 0.2))
            pose.shadow_dx, pose.shadow = x, min(1.0, k / 0.2)
        pose.shown = True
        pose.plate = 0.0 if k < 1 else min(1.0, (at - WALK_S) / 0.3)
        if card[1] and k >= 1:  # a Glimmer twinkles as it arrives
            pose.sparks.append((*twinkle[:2], (at - WALK_S) / 0.9, *twinkle[2:]))
        return pose
    if kind == "run":  # time's up: it looks around, then scurries off and fades
        if at < LOOK_AROUND_S:
            pose.act, pose.plate, pose.shown, pose.shadow = ("look", _film_at(at, LOOK_AROUND_S, 0, 14)), 0.0, True, 1.0
        else:
            _scurry(pose, at - LOOK_AROUND_S)
        return pose
    _basket_pose(pose, card, at, jar, result, keeper, look, here or len(move) > 5 and bool(move[5]))
    return pose


def _help_pose(pose: _Pose, card: tuple, at: float, told: str, result: str, keeper: str) -> None:
    """One frame of a partner's move (HELP_*): `told` is "art|glimmer|colour|health taken"."""
    import math

    art, glimmer, colour, took, used, ill = (told.split("|") + ["", "0", "#ffffff", "0", "", ""])[:6]
    how = critter_move_fx.look(used) if used in critter_battle.moves() else ""
    cx, ground, top, _hover = _spot(card)
    pose.shown, pose.shadow = True, 1.0
    pose.keeper = keeper
    pose.health = 1.0 if len(card) > 7 else 0.0
    far = -WALK_FROM * ART  # the field's left edge, from the wild one's feet
    x, dy, act, op, right, squash = PARTNER_X, 0.0, ("idle", int(at * 8) % 8), 1.0, True, 1.0
    middle = (ground + top) / 2
    if at < HELP_RUN_S:
        k = at / HELP_RUN_S
        x = _keys([(0, (far,)), (1, (PARTNER_X,))], k, "out")[0]
        act, op = ("run", int(at / STRIDE_S * 16) % 16), min(1.0, k / 0.25)
    lead = critter_move_fx.lands(used) if how else HELP_BUMP_S  # the move begins this long before it lands
    starts = HELP_HIT_S - lead  # (never before HELP_RUN_S: see HELP_STRIKE_AT_S)
    if HELP_RUN_S <= at and 0 <= at - starts < HELP_STRIKE_S:
        t = at - starts
        swing = math.sin(math.pi * t / HELP_STRIKE_S)
        # The critter itself moves with its move (user 2026-12-26 "animate the different moves to show the
        # difference"): it dashes right up to the wild one for a rush or a swipe, hops for what drops from above,
        # rears up for a storm, leans back and then in for what it throws or sprays
        reach, hop, grow = HELP_BODY.get(how, HELP_BODY[""])
        x = PARTNER_X + (swing if reach >= 0 else math.sin(2 * math.pi * t / HELP_STRIKE_S)) * ART * abs(reach)
        dy = -swing * ART * hop
        squash = 1.0 + swing * grow
        act = ("call", _film_at(t, HELP_STRIKE_S, 0, 8))
    if how:  # the move's own picture, timed so that it reaches the wild one just as the strike lands
        begun = at - max(HELP_RUN_S, HELP_HIT_S - lead)
        if 0 <= begun < critter_move_fx.length(used):
            tall = (critter_stage.info(art) or {"tall": 150})["tall"] * SCALE
            pose.fx = (used, begun, cx + PARTNER_X + ART * 0.08, ground - tall * 0.55, cx - ART * 0.1, middle)
    since = at - HELP_HIT_S
    if 0 <= since < HELP_FLINCH_S:  # the strike lands: the wild one flinches, a burst in the move's colour
        knock = ART * 0.06 * (1 - since / HELP_FLINCH_S)
        pose.act, pose.critter = ("alarm", _film_at(since, HELP_FLINCH_S, 0, 7)), (knock, 0.0, 1.0, 1.0, 0.0, 1.0)
    if 0 <= since < 1.2:
        pose.rings.append((cx - ART * 0.12, middle, since / 0.35, colour))
        if not how:  # (a bump, or a move nobody knows: the plain burst)
            pose.sparks.append((cx - ART * 0.12, middle, since / 0.8, ART * 0.4, (colour, "#ffffff"), 9, 11))
        if took not in ("", "0"):
            pose.number = (f"-{took}", since / 0.9)
    leave = HELP_HIT_S + HELP_FLINCH_S
    if "back" in result:
        t = at - leave
        if 0 <= t < HELP_BACK_S:  # it hits back: a lunge and its call, and the partner flinches
            pose.act = ("call", _film_at(t, HELP_BACK_S, 0, 8))
            pose.critter = (-math.sin(math.pi * min(1.0, t / 0.4)) * ART * 0.2, 0.0, 1.0, 1.0, 0.0, 1.0)
            if t >= 0.2:
                act, x = ("alarm", _film_at(t - 0.2, HELP_BACK_S - 0.2, 0, 7)), PARTNER_X - ART * 0.05
                pose.rings.append((cx + PARTNER_X + ART * 0.1, ground - ART * 0.25, (t - 0.2) / 0.35, "#ffffff"))
        leave += HELP_BACK_S
    t = at - leave
    if t >= 0:
        k = min(1.0, t / HELP_LEAVE_S)
        if "out" in result:  # knocked out: it sinks down and fades
            act, squash, op, dy = ("alarm", 7), 1 - 0.35 * k, 1 - k, 0.0
            pose.keeper = "" if k > 0.6 else pose.keeper
        else:  # back the way it came
            x = _keys([(0, (PARTNER_X,)), (1, (far,))], k, "in")[0]
            act, right, op = ("run", int(t / STRIDE_S * 16) % 16), False, min(1.0, (1 - k) / 0.25)
    pose.partner = (art, glimmer == "1", x, dy, act, op, right, squash)
    tall = (critter_stage.info(art) or {"tall": 150})["tall"] * SCALE
    if ill and op > 0.5:  # the partner's own status effect, on it while it's here
        pose.ills.append((ill, cx + x, ground - tall / 2, tall))
    _reach, hop, grow = HELP_BODY.get(how, HELP_BODY[""])  # (over the highest its move takes it, so it never bobs)
    pose.keeper_over = (cx + x, ground - tall * (1 + max(0.0, grow)) - ART * (0.04 + hop))  # whose it is, over its
    # head, never on top of it


# (user 2026-12-26 "each basket as a different catch animation") Each kind pulls the critter up in its own light and
# settles with its own sparkle: the beam's two colours, the sparkles' colours, how many, how wide they fly, and a
# second ring of them a moment later for the showier kinds. Only colours and counts: nothing more is kept or drawn.
CATCH_LOOK = {
    "jar": (("#fff4c4", "#ffe27a"), ("#ffe27a", "#ffffff", "#b6e37a"), 12, 0.60, 0.0),
    "honey": (("#fff0b8", "#ffb52e"), ("#ffb52e", "#ffd75e", "#fff4d0"), 16, 0.50, 0.25),
    "moon": (("#eef2ff", "#aab8ff"), ("#cfe6ff", "#ffffff", "#ffe9a0"), 18, 0.75, 0.0),
    "frost": (("#f4fdff", "#9fdcf2"), ("#ffffff", "#d6f1ff", "#9fdcf2"), 22, 0.80, 0.2),
    "ember": (("#ffe2b0", "#ff6a2a"), ("#ffb347", "#ff6a2a", "#ffe9a0"), 20, 0.55, 0.15),
    "star": (("#fffbe0", "#ffd04a"), ("#fff1a0", "#ffffff", "#ffd04a"), 26, 0.85, 0.3),
}


def _thump(t: float, wide: float = ART * 0.16) -> list:
    """Dust flying out both ways where something lands."""
    return [(side * (wide + ART * (0.10 + 0.05 * i) * min(1.0, t / 0.35)), t + 0.05 * i) for side in (-1, 1) for i in range(2)]


def _basket_pose(pose: _Pose, card: tuple, at: float, jar: str, result: str, keeper: str, look: str,
                 stays: bool) -> None:
    """One frame of a Basket throw (see the Woven Basket note above)."""
    cx, ground, _top, hover = _spot(card)
    glimmer = bool(card[1])
    pose.shown, pose.plate, pose.shadow = True, 1.0 if look == "card" else 0.0, 1.0
    pose.keeper = (keeper or BASKETS.get(jar, BASKETS["jar"])[0]) if look == "card" else ""
    beam, sparkle, sparkles, fly, again = CATCH_LOOK.get(jar, CATCH_LOOK["jar"])
    pose.beam_look = beam

    def basket(y: float, move: str, i: int, op: float = 1.0, size: float = 1.0) -> None:
        pose.basket = (cx, y, op, size, move, i)

    t = at
    if look == "card":  # the plate makes room for the Basket
        pose.plate = max(0.0, 1 - t / 0.3)
    if t < FALL_S + BEAM_S:  # a start, then it stares up at what's coming, trembling
        pose.act = ("alarm", min(3, int(t * 14)) if t < 4 / 14 else 4 + int(t * 14) % 4)
    if t < FALL_S:  # tumbles from the sky straight above it, stops, sways a little
        y = _keys([(0, (-30,)), (0.7, (hover + 14 * M,)), (0.85, (hover - 6 * M,)), (1, (hover,))], t / FALL_S, "fall")[0]
        basket(y, "fall", _film_at(t, FALL_S * 0.8, 0, 13))
        pose.sky = True  # (Thyme 2026-12-26: the Basket showed cut at the top of its box while it came down)
        return
    t -= FALL_S
    bob = -6 * M * (1 - abs(((t / 0.6) % 1) * 2 - 1))  # a gentle bob while the beam is on
    beam_top = hover + bob - 8 * M
    if t < BEAM_S + PULL_S + BEAM_OFF_S:
        if t < BEAM_S:  # its lids open and light comes out
            basket(hover + bob, "open", _film_at(t, BEAM_S, 0, 5))
            pose.beam = (beam_top, ground, t / BEAM_S)
            return
        t2 = t - BEAM_S
        if t2 < PULL_S:  # the critter lights up and is pulled up into it, kicking
            k = t2 / PULL_S
            basket(hover + bob, "hover", int(t2 * 16) % 8)
            tall = ground - _top
            rise = beam_top - 6 * M - ground
            dy, size, glow, op = _keys([(0, (0, 1, 0, 1)), (0.35, (-12 * M, 0.94, 0.45, 1)), (0.9, (rise + tall * 0.08, 0.16, 0.9, 1)),
                                        (1, (rise, 0.05, 1.0, 0.2))], k, "in")
            pose.act = ("flail", int(t2 * 18) % 8)
            pose.critter, pose.glow = (0.0, dy, size, size, 0.0, op), glow
            pose.shadow = 1 - 0.6 * k
            pose.beam, pose.motes = (beam_top, ground, 1.0), (beam_top, ground, t2)
            return
        t3 = t2 - PULL_S
        pose.shown, pose.plate, pose.shadow = False, 0.0, 0.4
        pose.beam = (beam_top, ground, max(0.0, 1 - t3 / 0.14))
        basket(hover + bob, "shut", _film_at(t3, BEAM_OFF_S, 0, 7))
        return
    t -= BEAM_S + PULL_S + BEAM_OFF_S
    pose.shown, pose.plate = False, 0.0
    if t < DROP_S:  # falls down over the spot
        pose.shadow = 0.4 + 0.6 * t / DROP_S
        basket(_keys([(0, (hover,)), (1, (ground,))], t / DROP_S, "drop")[0], "shut", 7)
        return
    t -= DROP_S
    if t < 0.5:
        pose.dust = _thump(t, BASKET_W * 0.42)
    if t < SQUASH_S:  # lands with a thud and a squash
        basket(ground, "land", _film_at(t, SQUASH_S, 0, 7))
        return
    t -= SQUASH_S
    each = ROCK_WAIT_S + ROCK_S
    if t < ROCKS * each:  # rocks from edge to edge of its mouth, further each time
        n, w = divmod(t, each)
        basket(ground, f"rock{min(3, int(n) + 1)}", _film_at(w - ROCK_WAIT_S, ROCK_S, 0, 13))
        return
    t -= ROCKS * each
    name = next((c.name for c in village() if c.art == card[0]), "")
    if result == "caught":
        if t < CAUGHT_WAIT_S:
            basket(ground, "caught", 0)
            return
        t -= CAUGHT_WAIT_S
        if look == "card":
            pose.banner = ("Caught!", f"{keeper} · {name}" if keeper else name, "#f2c94c" if glimmer else "#b6e37a",
                           t, BANNER_S)
        colours = (*sparkle, "#f2c94c") if glimmer else sparkle
        pose.sparks.append((cx, ground - BASKET_H * 0.8, t / 0.9, ART * fly, colours, sparkles + (8 if glimmer else 0), 17))
        if again and t > again:  # the showier kinds: a second ring a moment later
            pose.sparks.append((cx, ground - BASKET_H * 0.8, (t - again) / 0.9, ART * fly * 0.6, colours[::-1],
                                sparkles // 2, 23))
        if t < SETTLE_S:  # a click, and the flower on it opens
            basket(ground, "caught", _film_at(t, SETTLE_S, 0, 15))
            return
        t -= SETTLE_S
        if t < SIT_S:  # sits still, its charm glowing softly
            basket(ground, "sit", int(t / 1.4 * 12) % 12)
            return
        t -= SIT_S
        if t < FADE_S:  # up and away to its Keeper
            k = EASE["in"](t / FADE_S)
            basket(ground - ART * 0.3 * k, "sit", int(t / 1.4 * 12) % 12, op=1 - k, size=1 - 0.45 * k)
            pose.keeper, pose.shadow = "", 1 - k
            return
        t -= FADE_S
        pose.keeper = ""
        if stays:  # still wild, or it has another move to play: it's back
            _grow(pose, t, look, "spawn", 8, GROW_S)
        else:
            pose.shadow = 0.0
        return
    # It breaks out: a struggle, then the Basket breaks apart; once it's gone the critter springs back
    if t < STRUGGLE_WAIT_S:
        basket(ground, "struggle", 0)
        return
    t -= STRUGGLE_WAIT_S
    if t < STRUGGLE_S:
        basket(ground, "struggle", _film_at(t, STRUGGLE_S, 0, 13))
        return
    t -= STRUGGLE_S
    if look == "card" and result != "fled":  # (it was cut off halfway through when it waited for the critter)
        pose.banner = ("Broke free!", f"{name} · {keeper}" if keeper else name, "#ffd2c8", t, FREE_S)
    if t < BREAK_S:
        k = t / BREAK_S
        fade = min(1.0, (1 - k) / 0.26)  # its pieces land, lie there a moment, and fade
        pose.shadow = 1 - min(1.0, k / 0.4)
        basket(ground, "burst", _film_at(t, BREAK_S * 0.75, 0, 25), op=fade)  # its walls fly apart
        pose.dust = _thump(t, BASKET_W * 0.42) if t < 0.5 else []
        pose.keeper = "" if k > 0.5 else pose.keeper
        return
    t -= BREAK_S
    pose.keeper = ""
    if t < OUT_GAP_S:
        pose.shadow = 0.0
        return
    t -= OUT_GAP_S
    if t < GROW_S + OUT_HOLD_S or result != "fled":
        pose.puff = t
        _grow(pose, t, look if result != "fled" else "critter", "burst", 0)  # a fled one's plate stays away
        return
    t -= GROW_S + OUT_HOLD_S
    if look == "card":  # said as it bolts, not while it still stands there
        pose.banner = ("It ran off!", name, "#ffd2c8", t, RAN_S)
    _scurry(pose, t, _stand(card[0], 0.0) is not None)  # and it bolts


def _grow(pose: _Pose, t: float, look: str, move: str, first: int, length: float = GROW_S + OUT_HOLD_S) -> None:
    """The critter springs back out, from small to its full size, and shakes itself (its film's move, from `first` on)."""
    dy, size, op = _keys([(0, (0, 0.12, 0.3)), (0.18, (-34 * M, 0.9, 1)), (0.36, (0, 1, 1)), (1, (0, 1, 1))], t / GROW_S, "out")
    pose.act = (move, _film_at(t, length - 0.05, first, 16))
    pose.shown, pose.critter, pose.shadow = True, (0.0, dy, size, size, 0.0, op), min(1.0, op)
    pose.plate = (0.0 if t < GROW_S else min(1.0, (t - GROW_S) / 0.3)) if look == "card" else 0.0


def _keeper_spot(keeper: str) -> tuple[float, float]:
    """The Keeper pill's middle (bottom left of the stage)."""
    return W - FIELD_W + _keeper_width(keeper) / 2, TALL - ART * 0.06 - _KEEPER_H / 2


_KEEPER_H = ART * 0.065 * 1.5 + 12


def _font(px: float, weight: int, spacing: float = 0.0):
    from PySide6.QtGui import QFont

    f = QFont()
    f.setFamilies(["Nunito", *system_fonts.sans()])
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
        size = ART * 0.045 * (0.2 + (grow - 0.2) * e)
        # (the stage is never cut: a star heading for an edge stops short of it, where it has all but faded anyway)
        sx = max(size, min(W - size, x + math.cos(angle) * reach * e))
        sy = max(size, min(TALL - size, y + math.sin(angle) * reach * e))
        _star(p, sx, sy, size, turn * e, colours[i % len(colours)], 1 - e)


def _draw_film(p, film, act: tuple, scale: float, light: float = 0.0) -> bool:
    """A film's picture about the painter's origin (its feet), `scale` units a pixel; light: how lit up white it is."""
    from PySide6.QtCore import QRectF
    from PySide6.QtGui import QColor, QImage, QPainter

    found = film.at(*act) if film is not None else None
    if found is None:
        return False
    image, x, y = found
    grown = scale / film.shrink  # (kept smaller than its own size: critter_stage.shrink_for)
    box = QRectF(x * scale, y * scale, image.width() * grown, image.height() * grown)
    p.drawImage(box, image)
    if light > 0.01:
        white = QImage(image)
        q = QPainter(white)
        q.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceIn)
        q.fillRect(white.rect(), QColor("#fffbe8"))
        q.end()
        p.setOpacity(p.opacity() * light)
        p.drawImage(box, white)
    return True


def _draw_basket(p, jar: str, x: float, y: float, op: float, size: float, move: str, i: int,
                 detail: float = 1.0) -> None:
    """The Basket, its foot's middle at (x, y)."""
    p.save()
    p.setOpacity(max(0.0, min(1.0, op)))
    p.translate(x, y)
    keep = critter_stage.shrink_for(BASKET_UNIT * detail)  # (at its full size: one film for the whole throw)
    _draw_film(p, critter_stage.film(f"basket-{jar if jar in BASKETS else 'jar'}", shrink=keep), (move, i),
               BASKET_UNIT * size)
    p.restore()


def _draw_dust(p, cx: float, ground: float, dust: list) -> None:
    """Little puffs along the ground, growing and fading."""
    from PySide6.QtCore import QPointF, Qt
    from PySide6.QtGui import QColor

    p.save()
    p.setPen(Qt.PenStyle.NoPen)
    for x, age in dust:
        k = age / 0.45
        if not 0 <= k < 1:
            continue
        r = ART * (0.022 + 0.04 * EASE["out"](k))
        for dy, colour in ((0.12, "#a9bcb0"), (0.0, "#e9f3ee")):  # its shaded underside, then its light top
            c = QColor(colour)
            c.setAlphaF(0.75 * (1 - k))
            p.setBrush(c)
            p.drawEllipse(QPointF(cx + x, ground - r * (0.7 + 0.8 * k - dy)), r, r * 0.86)
    p.restore()


def _draw_beam(p, cx: float, top: float, bottom: float, op: float, look: tuple = ("#fff4c4", "#ffe27a")) -> None:
    from PySide6.QtCore import QPointF, Qt
    from PySide6.QtGui import QColor, QLinearGradient, QPolygonF

    if op <= 0.01:
        return
    wide = 170 * M
    g = QLinearGradient(0, top, 0, bottom)
    for at, colour, alpha in ((0, look[0], 0.93), (0.7, look[1], 0.33), (1, look[1], 0.0)):
        c = QColor(colour)
        c.setAlphaF(alpha)
        g.setColorAt(at, c)
    p.save()
    p.setOpacity(min(1.0, op))
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(g)
    for i in range(6):  # soft at its sides, bright in the middle
        share = 1.0 - i * 0.13
        p.setOpacity(min(1.0, op) * 0.27)
        p.drawPolygon(QPolygonF([QPointF(cx - BASKET_W * 0.40 * share, top), QPointF(cx + BASKET_W * 0.40 * share, top),
                                 QPointF(cx + wide / 2 * share, bottom), QPointF(cx - wide / 2 * share, bottom)]))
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
    """A cloud of smoke at its feet (a spawn, or as it springs back out): balls rolling outwards and up, shrinking away."""
    import math

    from PySide6.QtCore import QPointF, Qt
    from PySide6.QtGui import QColor, QPainterPath

    k = t / 0.62
    if not 0 <= k < 1:
        return
    e = EASE["out"](k)
    cloud, under = QPainterPath(), QPainterPath()
    for path in (cloud, under):  # one shape each, so where balls overlap doesn't show
        path.setFillRule(Qt.FillRule.WindingFill)
    for i in range(11):
        rng = random.Random(i + 5)
        a = math.pi * (i + rng.random() * 0.6) / 11
        reach = ART * (0.05 + 0.31 * e) * (0.8 + 0.3 * rng.random())
        r = ART * (0.05 + 0.07 * math.sin(math.pi * min(1.0, k * 1.15 + 0.18))) * (0.75 + 0.5 * rng.random()) * (1 - 0.75 * k ** 3)
        x, y = cx + math.cos(a) * reach, ground - math.sin(a) * reach * 0.62 - r * 0.6
        under.addEllipse(QPointF(x, y + r * 0.16), r, r)
        cloud.addEllipse(QPointF(x, y), r, r * 0.92)
    p.save()
    p.setPen(Qt.PenStyle.NoPen)
    for path, colour in ((under, "#a9bcb0"), (cloud, "#edf5f0")):
        c = QColor(colour)
        c.setAlphaF(min(1.0, (1 - k) / 0.5))
        p.setBrush(c)
        p.drawPath(path)
    p.restore()


_TYPE_ICONS: dict[str, Any] = {}  # a type's badge, drawn once (seven small pictures at most)
HEALTH_INK = ((0.5, "#7ddc6b"), (0.2, "#f2c94c"), (0.0, "#ff7a6b"))  # plenty, some, nearly worn out


def _type_icon(kind: str):
    """A type's round badge as a small picture, or None when it can't be drawn (a dot in its colour is shown)."""
    if kind not in _TYPE_ICONS:
        icon = None
        try:
            from PySide6.QtCore import Qt
            from PySide6.QtGui import QImage, QPainter
            from PySide6.QtSvg import QSvgRenderer

            drawn = QSvgRenderer(str(critter_types.icon(kind)))
            if drawn.isValid():
                icon = QImage(64, 64, QImage.Format.Format_ARGB32_Premultiplied)
                icon.fill(Qt.GlobalColor.transparent)
                q = QPainter(icon)
                drawn.render(q)
                q.end()
        except Exception:  # noqa: BLE001 (no badge: the dot)
            log.debug("critter catch: no type badge", exc_info=True)
        _TYPE_ICONS[kind] = icon
    return _TYPE_ICONS[kind]


def _draw_health(p, mid: float, y: float, tall: float, share: float, types: tuple, op: float, ill: str = "",
                 now: float = 0.0) -> None:
    """The wild critter's health bar, its type badges to the left: centred on `mid`, its top at y. ill: the status
    effect it has, as a small sign at the bar's right end."""
    from PySide6.QtCore import QRectF, Qt
    from PySide6.QtGui import QColor, QPen

    wide = ART * 0.6
    badge = tall * 2.2
    sign = badge + 4 if ill else 0.0
    whole = wide + len(types) * (badge + 4) + sign
    left = min(mid - whole / 2, W - 4 - whole)  # (with a sign it's wider: it stays inside the stage)
    p.save()
    p.setOpacity(max(0.0, min(1.0, op)))
    p.setRenderHint(p.RenderHint.SmoothPixmapTransform, True)
    for kind in types:
        box = QRectF(left, y + tall / 2 - badge / 2, badge, badge)
        icon = _type_icon(kind)
        if icon is not None:
            p.drawImage(box, icon)
        else:
            p.setPen(QPen(QColor(255, 255, 255, 200), 1.5))
            p.setBrush(QColor(critter_types.COLORS.get(kind, "#ffffff")))
            p.drawEllipse(box.center(), badge * 0.4, badge * 0.4)
        left += badge + 4
    bar = QRectF(left, y, wide, tall)
    if ill:
        critter_move_fx.badge(p, ill, bar.right() + 4 + badge / 2, y + tall / 2, badge, now)
    p.setPen(QPen(QColor(255, 255, 255, 60), 1))
    p.setBrush(QColor(10, 18, 13, 209))
    p.drawRoundedRect(bar, tall / 2, tall / 2)
    share = max(0.0, min(1.0, share))
    if share > 0:
        inner = bar.adjusted(2, 2, -2, -2)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(next(ink for least, ink in HEALTH_INK if share > least or least == 0.0)))
        p.drawRoundedRect(QRectF(inner.left(), inner.top(), max(inner.height(), inner.width() * share), inner.height()),
                          inner.height() / 2, inner.height() / 2)
    p.restore()


def _look(settings: dict[str, Any]) -> str:
    return "card" if settings.get("look") == "card" else "critter"


class _Whole:
    """The stage painted whole, by one QPainter (`on`): each part is drawn straight onto it."""

    def __init__(self, p):
        self.on = p

    def part(self, name: str, shows, box: tuple, draw) -> None:
        self.on.save()
        draw(self.on)
        self.on.restore()

    def shadow(self, name: str, x: float, ground: float, wide: float, op: float) -> None:
        self.on.save()
        _shadow(self.on, x, ground, wide, op)
        self.on.restore()


class _Listed:
    """The stage as a list for the engine (`on`, a core/drawn.Drawn): films go in as they are, and each part is a
    small picture painted again only when it changes."""

    def __init__(self, on: drawn.Drawn, parts: drawn.Parts, detail: float):
        self.on, self.parts, self.detail = on, parts, detail

    def part(self, name: str, shows, box: tuple, draw) -> None:
        self.parts.put(self.on, name, shows, box, self.detail, draw)

    def shadow(self, name: str, x: float, ground: float, wide: float, op: float) -> None:
        self.on.save()
        self.on.translate(x, ground - 2)
        self.on.setOpacity(op)
        self.part(name, round(wide, 1), (-wide - 2, -wide * 0.15 - 2, wide + 2, wide * 0.15 + 2),
                  lambda p: _shadow(p, 0.0, 2.0, wide, 1.0))
        self.on.restore()


def _shadow(p, x: float, ground: float, wide: float, op: float) -> None:
    from PySide6.QtCore import QPointF, Qt
    from PySide6.QtGui import QColor

    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(0, 0, 0, round(71 * min(1.0, op))))
    p.drawEllipse(QPointF(x, ground - 2), wide, wide * 0.15)


def _on_pixel(x: float, y: float, detail: float) -> tuple[float, float]:
    """The nearest whole pixel: words kept as a picture stay sharp there."""
    k = detail if detail > 0 else 1.0
    return round(x * k) / k, round(y * k) / k


def _box(x0: float, y0: float, x1: float, y1: float) -> tuple:
    """A part's box, inside the stage."""
    return max(0.0, x0), max(0.0, y0), min(float(W), x1), min(float(TALL), y1)


def paint(card: tuple, settings: dict[str, Any], detail: float = 1.0, move: tuple = (), now: float = 0.0):
    """The stage painted, W x TALL box units: the critter (and in Name and Timer its name plate), one frame of a move
    (moving()), or waiting at `now`."""
    image, p = painted.canvas(W, TALL, detail)
    try:
        if card:
            _put_stage(_Whole(p), card, settings, detail, move, now)
    finally:
        p.end()
    return image


def listed(parts: drawn.Parts, card: tuple, settings: dict[str, Any], detail: float = 1.0, move: tuple = (),
           now: float = 0.0) -> drawn.Drawn:
    """The same stage as paint(), as a list the engine draws (user 2026-12-30): a waiting critter costs one small
    picture of its film, not a stage painted and copied to the graphics card 12 times a second. `parts` keeps what's
    painted between one frame and the next."""
    d = drawn.Drawn(W, TALL)
    if card:
        d.clip(0, 0, W, TALL)
        if _pose(card, move, _look(settings), now).sky:  # everything fades in at the top together: one picture
            parts.put(d, "sky", None, (W - FIELD_W - 8, 0, W, TALL), detail,
                      lambda p: _put_stage(_Whole(p), card, settings, detail, move, now))
        else:
            _put_stage(_Listed(d, parts, detail), card, settings, detail, move, now)
    parts.done()
    return d


def _put_stage(s: _Whole | _Listed, card: tuple, settings: dict[str, Any], detail: float, move: tuple,
               now: float) -> None:
    """One frame of the stage, from back to front, onto `s`."""
    from PySide6.QtCore import QPointF, QRectF, Qt
    from PySide6.QtGui import QColor, QFontMetricsF, QPen, QRadialGradient

    art, glimmer, name, chip, rarity, share = card[:6]
    p = s.on
    keep = critter_stage.shrink_for(SCALE * detail)  # films are kept at about the size this leaf draws them
    look = _look(settings)
    pose = _pose(card, move, look, now)
    cx, ground, top, _hover = _spot(card)
    known = critter_stage.info(art)
    health_h = max(9.0, ART * 0.045) if len(card) > 7 else 0.0  # its health bar sits right above the critter
    lift = health_h + ART * 0.03 if health_h else 0.0  # ...and the name plate above that
    if health_h and pose.health > 0.01:
        mid, y = min(cx, W - ART / 2), min(TALL - ART * 0.98 + lift, top - ART * 0.02) - health_h
        types, ill = card[9] if len(card) > 9 else (), card[10] if len(card) > 10 else ""
        left_share = min(1.0, float(card[7]))
        half = (ART * 0.6 + (len(types) + 1) * (health_h * 2.2 + 4)) / 2 + 6
        s.part("health", (left_share, types, pose.health, mid, y, ill, now if ill else 0.0),
               _box(mid - 2 * half, y - health_h, mid + half + 6, y + 2 * health_h + 2),
               lambda p: _draw_health(p, mid, y, health_h, left_share, types, pose.health, ill, now))
    # The name plate above the critter (Name and Timer): its name, a chip (rarity and type), the time left
    plate_left = float(W)  # a partner's pill keeps to the left of the name plate
    if pose.plate > 0.01:
        mid = min(cx, W - ART / 2)
        name_font, chip_font = _font(ART * 0.09, 900), _font(ART * 0.05, 800, 0.06)
        nm, cm = QFontMetricsF(name_font), QFontMetricsF(chip_font)
        gap = ART * 0.022
        bar_h = max(5.0, ART * 0.022)
        chip_text = chip.upper()
        chip_h = cm.height() + 4
        bottom = min(TALL - ART * 0.98, top - ART * 0.02 - lift)  # over the tallest antlers and ears too
        bar_top = bottom - bar_h
        chip_top = bar_top - gap - chip_h
        name_base = chip_top - gap - nm.descent()
        cw = cm.horizontalAdvance(chip_text) + 22
        box = QRectF(min(mid - cw / 2, W - 4 - cw), chip_top, cw, chip_h)  # a long one (two types, a level) stays in
        words = nm.horizontalAdvance(name)
        plate_left = min(box.left(), mid - words / 2)
        bw = ART * 0.72

        def words_and_chip(p) -> None:
            p.setOpacity(pose.plate)
            _shadowed(p, mid - words / 2, name_base, name, name_font, "#ffffff", 2)
            p.setPen(QPen(QColor(255, 255, 255, 46), 1))
            p.setBrush(QColor(10, 18, 13, 209))
            p.drawRoundedRect(box, chip_h / 2, chip_h / 2)
            p.setFont(chip_font)
            p.setPen(QColor(CHIP_INK.get("glimmer" if glimmer else rarity, "#ffffff")))
            p.drawText(box, Qt.AlignmentFlag.AlignCenter, chip_text)

        def time_left(p) -> None:
            p.setOpacity(pose.plate)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(0, 0, 0, 115))
            p.drawRoundedRect(QRectF(mid - bw / 2, bar_top, bw, bar_h), bar_h / 2, bar_h / 2)
            if share > 0:
                p.setBrush(QColor("#b6e37a"))
                p.drawRoundedRect(QRectF(mid - bw / 2, bar_top, bw * share, bar_h), bar_h / 2, bar_h / 2)

        s.part("plate", (name, chip_text, rarity, glimmer, mid, name_base, pose.plate),
               _box(plate_left - 8, name_base - nm.ascent() - 4, max(box.right(), mid + words / 2) + 8,
                    max(box.bottom() + 2, name_base + nm.descent() + 4)), words_and_chip)
        s.part("time left", (share, mid, bar_top, pose.plate), _box(mid - bw / 2 - 2, bar_top - 2, mid + bw / 2 + 2,
                                                                    bar_top + bar_h + 2), time_left)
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
        if pose.keeper_over is not None:
            edge = W - 4.0  # never over the wild one's health bar and badges
            if health_h and pose.health > 0.01:
                badges = len(card[9]) if len(card) > 9 else 0
                edge = min(cx, W - ART / 2) - (ART * 0.6 + badges * (health_h * 2.2 + 4)) / 2 - 10
            edge = min(edge, plate_left - 10)
            box.moveTo(max(W - FIELD_W, min(edge - kw, pose.keeper_over[0] - kw / 2)),
                       max(2.0, pose.keeper_over[1] - _KEEPER_H))
        pill = m.elidedText(pose.keeper, Qt.TextElideMode.ElideRight, kw - 28)

        def whose(p) -> None:
            p.setPen(QPen(QColor(255, 255, 255, 46), 1))
            p.setBrush(QColor(10, 18, 13, 209))
            p.drawRoundedRect(box, _KEEPER_H / 2, _KEEPER_H / 2)
            p.setFont(font)
            p.setPen(QColor("#ffffff"))
            p.drawText(QPointF(box.left() + 14, box.center().y() + m.capHeight() / 2), pill)

        s.part("keeper", (pill, box.left(), box.top(), kw), _box(box.left() - 2, box.top() - 2, box.right() + 2,
                                                                 box.bottom() + 2), whose)
    if pose.shadow > 0.01:  # one shadow, on the ground: it stays there while the critter jumps
        wide = known["half"] * SCALE * 1.15 if pose.shown and known else BASKET_W * 0.60
        s.shadow("shadow", cx + pose.shadow_dx, ground, wide, min(1.0, pose.shadow))
    if pose.beam is not None:
        half = max(170 * M / 2, BASKET_W * 0.4) + 2
        s.part("beam", (cx, pose.beam, pose.beam_look), _box(cx - half, pose.beam[0] - 2, cx + half, pose.beam[1] + 2),
               lambda p: _draw_beam(p, cx, pose.beam[0], pose.beam[1], pose.beam[2], pose.beam_look))
    if pose.puff >= 0:
        if pose.puff < 0.62:
            s.part("puff", None, _box(cx - ART * 0.6, ground - ART * 0.6, cx + ART * 0.6, ground + ART * 0.2),
                   lambda p: _draw_puff(p, cx, ground, pose.puff))
    if pose.dust:
        spots = [cx + x for x, age in pose.dust if 0 <= age < 0.45]
        if spots:
            s.part("dust", None, _box(min(spots) - ART * 0.07, ground - ART * 0.16, max(spots) + ART * 0.07,
                                      ground + ART * 0.03), lambda p: _draw_dust(p, cx, ground, pose.dust))
    jar = move[2] if move else "jar"
    pulled = pose.act[0] == "flail"  # pulled up into the light, in front of the Basket's mouth
    if pulled and pose.basket is not None:
        _draw_basket(p, jar, *pose.basket, detail)
    # The critter, about its feet, lit by the beam
    dx, dy, sx, sy, turn, op = pose.critter
    if pose.shown and op > 0.01 and abs(sx) > 0.01:
        p.save()
        p.setOpacity(min(1.0, op))
        p.translate(cx + dx, ground + dy)
        p.rotate(turn)
        p.scale(sx if pose.right else -sx, sy)
        tall = ground - top
        if glimmer:  # a soft golden glow behind a Glimmer
            def halo(p) -> None:
                g = QRadialGradient(QPointF(0, -tall / 2), ART * 0.45)
                g.setColorAt(0, QColor(255, 240, 180, 90))
                g.setColorAt(1, QColor(255, 240, 180, 0))
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(g)
                p.drawEllipse(QPointF(0, -tall / 2), ART * 0.45, ART * 0.45)

            s.part("halo", tall, (-ART * 0.45, -tall / 2 - ART * 0.45, ART * 0.45, -tall / 2 + ART * 0.45), halo)
        if not _draw_film(p, critter_stage.film(art, glimmer, True, keep), pose.act, SCALE, pose.glow):
            picture = _picture(art, glimmer)  # its film can't be read here: its still picture hops through the moves
            if picture is not None:
                p.drawImage(QRectF(-tall / 2, -tall, tall, tall), picture, QRectF(0, 0, picture.width(), picture.height()))
        p.restore()
    if pose.motes is not None:
        s.part("motes", None, _box(cx - 80 * M, pose.motes[0] - 6 * M, cx + 80 * M, pose.motes[1] + 2),
               lambda p: _draw_motes(p, cx, pose.motes))
    if pose.basket is not None and not pulled:
        _draw_basket(p, jar, *pose.basket, detail)
    if pose.partner is not None and pose.partner[5] > 0.01:  # a viewer's partner, in front of the wild one
        its, shiny, px, pdy, act, op, right, squash = pose.partner
        s.shadow("partner shadow", cx + px, ground, (critter_stage.info(its) or {"half": 80})["half"] * SCALE * 1.15,
                 min(1.0, op))
        p.save()
        p.setOpacity(min(1.0, op))
        p.translate(cx + px, ground + pdy)
        p.scale(1.0 if right else -1.0, squash)
        if not _draw_film(p, critter_stage.film(its, shiny, shrink=keep), act, SCALE):
            picture = _picture(its, shiny)
            if picture is not None:
                tall = ART * 0.6
                p.drawImage(QRectF(-tall / 2, -tall, tall, tall), picture, QRectF(0, 0, picture.width(), picture.height()))
        p.restore()
    for i, (x, y, k, colour) in enumerate(pose.rings):  # a strike landing: a ring in the move's type colour, growing
        if 0 <= k < 1:  # and fading
            reach = ART * 0.33 * EASE["ease"](k) + ART * 0.03 + 2
            s.part(f"ring {i}", None, _box(x - reach, y - reach, x + reach, y + reach),
                   lambda p, x=x, y=y, k=k, colour=colour: _draw_ring(p, x, y, k, colour))
    if pose.fx is not None:  # the move itself: leaves, flame, water... in its own shape (Hickory's shared painter)
        used, begun, ax, ay, bx, by = pose.fx
        reach = FX_SIZE * critter_move_fx.REACH
        s.part("move", None, _box(min(ax, bx) - reach, min(ay, by) - reach, max(ax, bx) + reach, max(ay, by) + reach),
               lambda p: critter_move_fx.draw(p, used, begun, (ax, ay), (bx, by), FX_SIZE))
    for i, (ill, x, y, tall) in enumerate(pose.ills):  # a status effect on the critter that has it, in a loop
        size = min(ILL_MOST, tall)
        x = max(size * 0.75, min(W - size * 0.75, x))  # (nothing of it past the stage's edge)
        y, at = max(size * 0.75, y), now if now else (move[1] if move else 0.0)
        s.part(f"effect {i}", None, _box(x - size * 0.75, y - size * 0.75, x + size * 0.75, y + size * 0.75),
               lambda p, ill=ill, at=at, x=x, y=y, size=size: critter_move_fx.effect(p, ill, at, x, y, size))
    if pose.number is not None and 0 <= pose.number[1] < 1:
        e = EASE["ease"](pose.number[1])
        font = _font(ART * 0.12, 900)
        m, words = QFontMetricsF(font), pose.number[0]
        half = m.horizontalAdvance(words) / 2
        p.save()
        p.setOpacity(1.0 if e < 0.7 else (1 - e) / 0.3)
        p.translate(*_on_pixel(cx, top + ART * 0.34 - ART * 0.16 * e, detail))
        s.part("number", words, (-half - 6, -m.ascent() - 2, half + 6, m.descent() + 5),
               lambda p: _shadowed(p, -half, 0, words, font, "#ffffff", 3))
        p.restore()
    for i, spark in enumerate(pose.sparks):
        if 0 <= spark[2] < 1.2:
            reach = spark[3] + ART * 0.05
            s.part(f"sparkles {i}", None, _box(spark[0] - reach, spark[1] - reach, spark[0] + reach, spark[1] + reach),
                   lambda p, spark=spark: _sparkles(p, spark))
    if pose.banner is not None:  # "Caught!" over the stage: pops in, holds, rises away
        big, small, colour, t, length = pose.banner
        k = t / length
        if 0 <= k < 1:
            grown, op, rise = _keys([(0, (0.6, 0, 0)), (0.25, (1.08, 1, 0)), (0.35, (1, 1, 0)), (0.85, (1, 1, 0)),
                                 (1, (1, 0, -10))], k, "ease")
            mid = W - FIELD_W / 2
            big_font, small_font = _font(ART * 0.2, 900), _font(ART * 0.07, 800)
            bm, sm = QFontMetricsF(big_font), QFontMetricsF(small_font)
            p.save()
            p.setOpacity(op)
            p.translate(*_on_pixel(mid, rise + bm.ascent(), detail))
            p.scale(grown, grown)
            half = max(bm.horizontalAdvance(big), sm.horizontalAdvance(small) if small else 0.0) / 2

            def said(p) -> None:
                _shadowed(p, -bm.horizontalAdvance(big) / 2, 0, big, big_font, colour, 4)
                if small:
                    _shadowed(p, -sm.horizontalAdvance(small) / 2, bm.descent() + 2 + sm.ascent(), small, small_font,
                              "#ffffff", 2)

            s.part("banner", (big, small, colour), (-half - 8, -bm.ascent() - 4, half + 8,
                                                    bm.descent() + 6 + sm.height() + 6), said)
            p.restore()
    if pose.sky:  # the top of the stage fades out: what falls in from the sky appears out of the air
        from PySide6.QtGui import QLinearGradient, QPainter

        fade = QLinearGradient(0, 0, 0, SKY_FADE)
        fade.setColorAt(0, QColor(0, 0, 0, 0))
        fade.setColorAt(1, QColor(0, 0, 0, 255))
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_DestinationIn)
        p.fillRect(QRectF(0, 0, W, SKY_FADE), fade)


def _draw_ring(p, x: float, y: float, k: float, colour: str) -> None:
    from PySide6.QtCore import QPointF, Qt
    from PySide6.QtGui import QColor, QPen

    e = EASE["ease"](k)
    ink = QColor(colour)
    ink.setAlphaF(1 - e)
    p.setPen(QPen(ink, ART * 0.03 * (1 - e) + 1))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawEllipse(QPointF(x, y), ART * 0.3 * e, ART * 0.3 * e)


def paint_recap(recap: tuple, detail: float = 1.0):
    """The Stream Recap card on the stage (W x TALL box units), drawn once while it shows: title and its lines."""
    from PySide6.QtCore import QRectF, Qt
    from PySide6.QtGui import QColor, QFontMetricsF, QPen

    _until, title, lines = recap
    image, p = painted.canvas(W, TALL, detail)
    title_font, line_font = _font(ART * 0.11, 900), _font(ART * 0.065, 800)
    tm, lm = QFontMetricsF(title_font), QFontMetricsF(line_font)
    pad, gap = ART * 0.07, ART * 0.03
    wide = min(W - 8, max([tm.horizontalAdvance(title)] + [lm.horizontalAdvance(t) for t in lines]) + pad * 2)
    tall = pad * 2 + tm.height() + gap + len(lines) * (lm.height() + gap * 0.6)
    box = QRectF(W - wide - 4, TALL - tall - 4, wide, tall)
    p.setPen(QPen(QColor(255, 255, 255, 46), 2))
    p.setBrush(QColor(10, 18, 13, 220))
    p.drawRoundedRect(box, ART * 0.06, ART * 0.06)
    y = box.top() + pad + tm.ascent()
    _shadowed(p, box.left() + pad, y, title, title_font, "#b6e37a", 2)
    y += tm.descent() + gap
    p.setFont(line_font)
    for text in lines:
        y += lm.ascent()
        p.setPen(QColor("#ffffff"))
        p.drawText(QRectF(box.left() + pad, y - lm.ascent(), wide - pad * 2, lm.height()),
                   Qt.AlignmentFlag.AlignLeft, lm.elidedText(text, Qt.TextElideMode.ElideRight, wide - pad * 2))
        y += lm.descent() + gap * 0.6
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
              "crack": 0.35, "pop": 0.2, "escape": 0.5, "runaway": 1.0}.get(name, 0.5)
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


SFX_NAMES = ("sparkle", "whoosh", "suck", "hum", "thud", "tock", "caught", "crack", "pop", "escape",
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


def cues(kind: str, result: str = "") -> list[tuple[float, str]]:
    """A move's sounds and when each plays (seconds into it). "call" is the critter's own call, "angry" it higher."""
    if kind == "run":
        return [(0.1, "low call"), (LOOK_AROUND_S, "runaway")]  # it looks about first, then it's off
    if kind == "help":  # a partner runs in and strikes; now and then the wild one answers
        out = [(0.05, "whoosh"), (HELP_HIT_S, "thud")]
        after = HELP_HIT_S + HELP_FLINCH_S
        if "back" in result:
            out += [(after + 0.05, "angry"), (after + 0.25, "thud")]
            after += HELP_BACK_S
        return out + ([(after + 0.1, "pop")] if "out" in result else [])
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
    out.append((t, "crack"))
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
    defaults = {"command": "catch", "chat_throws": True, "twitch_typed": False, "kick_typed": False, "tiktok_typed": False, "kick_jars": True, "chat_cooldown": 30, "chat_points": 25, "rarer_pays_more": True, "milestones": True, "migrations": True, "migration_odds": 10, "seasonal": True, "recap_chat": True, "jar_rewards": True, "extension_button": True, "extension_bits": "50", "extension_jar": "honey",
                "jar_cost": 500, "honey_cost": 1500, "moon_cost": 4000, "jar_title": "Throw a Basket",
                "honey_title": "Throw a Honey Basket", "moon_title": "Throw a Moon Basket", "wait_min": 6, "wait_max": 12,
                "first_catch_only": True, "catch_cap": 90, "guardian_cap": 25, "glimmer_odds": 200, "glimmers": True, "guardians": True,
                "common_share": 55, "uncommon_share": 30, "rare_share": 12, "guardian_share": 3,
                "guardians_per_month": 3, "monthly_reset": True, "chat_replies": True, "journal_entry": True, "catch_again": False, "tell_misses": True, "basket_bag": True, "paid_baskets": True, "follow_chat": True, "partner_help": True, "say_helps": False,
                "text_color": "#f2f7f3", "card_color": "#151c19e0", "accent_color": "#8fd46b", "font": "",
                "text_scale": 100, "corners": "leaf", "show_badge": False, "custom_look": "",
                "spawn_sound": True, "sound_level": 80, "look": "critter", "on_screen": on_screen.STAY}
    # (user 2026-12-13, 2026-12-30 "for slower computers it can be for chat only") Hide, Chat Only: no stage and no sounds, the game goes on in chat
    choices = {"extension_bits": tuple((str(b), f"{b} Bits") for b in EXTENSION_BITS),
               "extension_jar": tuple((j, row[0]) for j, row in JARS.items()), "look": LOOKS, "on_screen": [(on_screen.STAY, "Show"), (on_screen.CHAT, "Hide, Chat Only")]}
    ranges = {"chat_cooldown": (0, 3600, 5, "s"), "jar_cost": (1, 1_000_000, 100, ""),
              "honey_cost": (1, 1_000_000, 100, ""), "moon_cost": (1, 1_000_000, 100, ""),
              "wait_min": (1, 240, 1, "min"), "wait_max": (1, 240, 1, "min"), "catch_cap": (1, 100, 1, "%"),
              "guardian_cap": (1, 100, 1, "%"), "glimmer_odds": (2, 100000, 10, "visits"),
              "common_share": (0, 1000, 1, "%"), "uncommon_share": (0, 1000, 1, "%"),
              "rare_share": (0, 1000, 1, "%"), "guardian_share": (0, 1000, 1, "%"),
              "guardians_per_month": (1, 100, 1, "a month"),
              "sound_level": (0, 200, 5, "%"), "chat_points": (0, 100_000, 5, " points"),
              "migration_odds": (2, 1000, 1, "visits")}
    # (user 2026-12-05 "all plugins need a v1 makeover") titled cards on Settings, units beside the boxes
    cards = (
        ("On Screen", ("on_screen", "look")),
        ("Catching", ("command", "chat_throws", "twitch_typed", "kick_typed", *_TIKTOK_KEYS, "basket_bag", "paid_baskets", "extension_button", "extension_bits", "extension_jar", "chat_cooldown",
                      "first_catch_only", "catch_again", "partner_help", "chat_points", "rarer_pays_more", "milestones")),
        # (user 2026-12-08: plugins never make their own rewards) each basket is a reward picked from Tools > Rewards;
        # their old name and cost boxes sat in the last tab (Sound) as leftovers (Dew's sweep 48)
        ("Channel Point Baskets", ("jar_reward_id", "honey_reward_id", "moon_reward_id", "kick_jars",
                                   "kick_jar_reward_id", "kick_honey_reward_id", "kick_moon_reward_id")),
        ("Visits", ("wait_min", "wait_max", "follow_chat", "migrations", "migration_odds", "seasonal", "recap_chat", "common_share", "uncommon_share", "rare_share", "guardian_share",
                    "guardians_per_month", "glimmer_odds")),
        ("Catch Chance", ("catch_cap", "guardian_cap", "monthly_reset")),  # (sweep 48) the month's reset is the
        ("Chat", ("chat_replies", "journal_entry", "tell_misses", "say_helps")),           # Field Journal's, not chat's
        ("Sound", ("spawn_sound", "sound_level")),
    )
    card_switches = {"Channel Point Baskets": "jar_rewards"}
    # (user 2026-12-27 "all plugin settings will need to have the same layout"; 21:56Z "organized like the other";
    # Petal's drawing critcatch-settings, user 22:10Z "looks better") short steps of cards. Quick Start is all a new
    # streamer needs: the command, where it shows, where chat can type it. Nothing is left for More.
    step_tabs = {"Quick Start": "Start", "Baskets": "Baskets", "Catching": "Catching", "Visits": "Visits",
                 "Rare Critters": "Rare", "Sound and Chat": "Sound", "Leaderboard": "Board"}
    steps = (("Quick Start", ("command", "on_screen", "look", "twitch_typed", "chat_throws", "kick_typed",
                              *_TIKTOK_KEYS)),
             ("Baskets", ("jar_reward_id", "honey_reward_id", "moon_reward_id",
                          "kick_jar_reward_id", "kick_honey_reward_id", "kick_moon_reward_id",
                          "jar_rewards", "kick_jars", "basket_bag", "paid_baskets",
                          "extension_button", "extension_bits", "extension_jar")),
             ("Catching", ("catch_cap", "chat_cooldown", "chat_points",
                           "partner_help", "first_catch_only", "catch_again", "rarer_pays_more", "milestones")),
             ("Visits", ("wait_min", "wait_max", "migrations", "migration_odds", "follow_chat", "seasonal")),
             ("Rare Critters", ("common_share", "uncommon_share", "rare_share", "glimmers", "glimmer_odds",
                                "guardians", "guardian_share", "guardians_per_month", "guardian_cap")),
             ("Sound and Chat", ("spawn_sound", "sound_level",
                                 "chat_replies", "journal_entry", "tell_misses", "say_helps", "recap_chat")),
             ("Leaderboard", ("monthly_reset",)))
    step_bars = {"twitch_typed": "Chat Plays", "jar_rewards": "Ways to Get Baskets",
                 "extension_button": "Twitch Extension", "partner_help": "Extras", "follow_chat": "Extras",
                 "common_share": "How Often Each Visits", "glimmers": "Glimmers", "guardians": "Guardians",
                 "spawn_sound": "Sound", "chat_replies": "Chat Lines"}
    # The cards (app/step_cards). Where chat plays: a small card for each place with its logo. These switches keep
    # their saved names, so the frame is told which place each is about
    row_places = {"twitch_typed": "twitch", "chat_throws": "youtube", "kick_typed": "kick", "tiktok_typed": "tiktok"}
    place_cards = ("twitch_typed", "chat_throws", "kick_typed", "tiktok_typed")
    # (Petal 12-31) each card says how its viewers play as things are set: Twitch and Kick start with rewards, not typed
    place_notes = {k: (lambda s, k=k: _plays(k, s)) for k in place_cards}
    # (Petal 12-31) weights, not percents: beside each box the chance it really gives (settings: plugin_steps._chances)
    chances = {"common_share": "", "uncommon_share": "", "rare_share": "", "guardian_share": "guardians"}
    # A card for each Basket with its own picture; it opens to that Basket's reward on Twitch and on Kick, and its
    # second line names the one that's picked. (A plugin only picks a reward: its name and cost stay the streamer's.)
    page_cards = {"jar_reward_id": tuple(
        (JARS[jar][0], str(_assets() / "baskets" / f"{jar}.webp"), (f"{jar}_reward_id", f"kick_{jar}_reward_id"),
         "Pick a Reward||card") for jar in JARS)}
    switch_cards = {"jar_rewards": "star", "kick_jars": "star", "basket_bag": "folder", "paid_baskets": "ribbon",
                    "partner_help": "people", "first_catch_only": "flag", "catch_again": "refresh",
                    "rarer_pays_more": "trophy", "milestones": "nametag", "follow_chat": "chat",
                    "seasonal": "calendar"}
    number_pairs = {"wait_min": ("wait_max", "to")}  # "A Visit Every 6 to 12 min": both saved numbers on one row
    reward_picks = {**{f"{jar}_reward_id": ("twitch", lambda jar=jar: REWARDS.get(jar)) for jar in JARS},
                    **{f"kick_{jar}_reward_id": ("kick", lambda jar=jar: KICK_REWARDS.get(jar)) for jar in JARS}}
    form_hides = ("jar_cost", "honey_cost", "moon_cost", "jar_title", "honey_title", "moon_title")
    if not _TIKFINITY_HERE:  # (TikFinity is Windows only) not offered elsewhere, not even under More
        form_hides += ("tiktok_typed",)
    labels = {"command": "Chat Command", "monthly_reset": "Reset Board Each Month", "glimmers": "Glimmers",
              "glimmer_odds": "A Glimmer About 1 In", "guardians": "Guardians Visit",
              "guardians_per_month": "Most Visits", "common_share": "Common", "uncommon_share": "Uncommon",
              "rare_share": "Rare", "guardian_share": "How Often", "guardian_cap": "Highest Catch Chance",
              "catch_cap": "Highest Catch Chance", "chat_cooldown": "Wait Between Throws",
              "partner_help": "Partners Help", "first_catch_only": "First Catch Only", "catch_again": "Catch Again",
              "basket_bag": "Bag and Shop", "paid_baskets": "Paid Gifts", "follow_chat": "Follow Chat",
              "chat_points": "Chat Bot Points", "rarer_pays_more": "Rarer Pay More", "milestones": "Journal Titles",
              "migrations": "Migrations", "migration_odds": "A Migration About 1 In",
              "seasonal": "Seasonal Critters", "chat_throws": "YouTube", "twitch_typed": "Twitch",
              "kick_typed": "Kick", "tiktok_typed": "TikTok",
              "extension_button": "Catch Button", "extension_bits": "Costs", "extension_jar": "Throws",
              "jar_rewards": "Twitch Rewards", "kick_jars": "Kick Rewards",
              **{f"{jar}_reward_id": "Twitch Reward" for jar in JARS},
              **{f"kick_{jar}_reward_id": "Kick Reward" for jar in JARS},
              "spawn_sound": "Sounds", "sound_level": "Sound Level", "look": "Look", "on_screen": "Overlay",
              "chat_replies": "Replies", "journal_entry": "Field Journal Entry", "tell_misses": "Misses",
              "say_helps": "Partner Moves", "recap_chat": "Recap", "wait_min": "A Visit Every",
              "wait_max": "Longest Wait"}
    shows_when = {**{f"kick_{jar}_reward_id": ("kick_jars", (True,)) for jar in JARS},
                  **{f"{jar}_reward_id": ("jar_rewards", (True,)) for jar in JARS},
                  "jar_cost": ("jar_rewards", (True,)),
                  "honey_cost": ("jar_rewards", (True,)), "moon_cost": ("jar_rewards", (True,)),
                  "say_helps": ("partner_help", (True,)),
                  "sound_level": ("spawn_sound", (True,)), "migration_odds": ("migrations", (True,)),
                  "glimmer_odds": ("glimmers", (True,)), "guardians_per_month": ("guardians", (True,)),
                  "guardian_share": ("guardians", (True,)), "guardian_cap": ("guardians", (True,)), "look": ("on_screen", (on_screen.STAY,))}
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
                         ("throw", at, "jar", "caught", SAMPLE_NAMES[1]))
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
        if kind == "throw":  # caught: it's gone once the Basket has left (it stood there again before)
            self._trial.show((*card[:6], False), _move_length(kind, "caught"))
        else:
            self._trial.show(card, _move_length(kind) + 1.5)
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
        self._parts = drawn.Parts()  # (the engine draws the stage: what's painted of it, kept while it stays the same)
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
        self._parts = drawn.Parts()
        self._playing = []
        critter_stage.rest_soon()  # (asleep, its films aren't drawn)

    def video_frame(self) -> np.ndarray | drawn.Drawn | None:
        card = self._trial.now() or STATE.card
        visit = STATE.visit
        if len(card) > 9 and card is STATE.card and visit is not None:  # its health as of this very frame
            shown = health_shown(visit, time.monotonic())
            ill = visit.effect if time.monotonic() >= visit.effect_from else ""
            card = (*card[:7], shown, shown < 1.0 or bool(card[8]), card[9], ill, *card[11:])
        self.status = community.taken_words(r.title for r in REWARDS.values()) or (
            f"{visit.critter.name} is here" if visit is not None and visit.status == "wild"
            else "paused" if STATE.paused else "waiting")
        if on_screen.chat_only(self.settings):
            card = ()
        elif not card and on_screen.editing(self.id):  # Build, nothing going out: the sample shows where it sits
            self._hidden = False
            return self._card.picture(("editing", self.detail), _editing_picture, type(self), dict(self.settings),
                                      self.detail)
        if not card and STATE.recap and not on_screen.chat_only(self.settings):
            if time.monotonic() < STATE.recap[0]:  # the Stream Recap: one picture, drawn once
                self._hidden = False
                return self._card.picture(("recap", STATE.recap, self.detail), paint_recap, STATE.recap, self.detail)
            STATE.recap = ()
        if not card:
            if self._hidden:
                return None
            self._hidden = True
            self._card.drop()
            self._parts = drawn.Parts()  # (a new one: the last picture may still be being made with the old)
            self._frame.release()
            critter_stage.rest(2.0)
            critter_stage.rest_soon()  # (a film drawn under 2 s ago outlived the line above)
            return painted.clear_frame(W, TALL)
        self._hidden = False
        move = self._sim_move() if self._trial.now() else moving()
        rate = motion.fps(MOVE_FPS)  # a new picture 30 times a second (Light plug-in motion: fewer)
        step = (move[0], int(move[1] * rate), *move[2:]) if move else ()
        if move:
            move = (move[0], step[1] / rate, *move[2:])
        # waiting: a new picture when its film has one for this moment, on one clock for every leaf
        now = time.monotonic()
        ill = len(card) > 10 and bool(card[10])  # a status effect plays in a loop: a new picture ILL_FPS times a second
        key = (card, self.detail, step, None if move else (_standing(now), _stand(card[0], now)),
               int(now * motion.fps(ILL_FPS)) if ill and not move else 0)
        if not move:
            critter_stage.rest(20.0)  # the Baskets just thrown
        if drawn.wanted() and not PAINTED:
            return self._card.picture(("listed", key), listed, self._parts, card, dict(self.settings), self.detail,
                                      move, now)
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
        return (kind, at, "jar", "caught", keeper) if kind == "throw" else (kind, at, "", "", "")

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
        kind, started, _jar, result, _keeper = move
        at = now - started
        which = (kind, started, result)
        last = self._cued[1] if self._cued and self._cued[0] == which else (-1.0 if at < 0.25 else at)
        self._cued = (which, at)
        visit = STATE.visit
        for when, name in cues(kind, result):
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
    more = critter_phone.game_now()
    here = more.pop("here", None)
    return {**more, "critter": None if visit is None or visit.status != "wild" else {**(here or {}),
                "name": visit.critter.name, "number": visit.critter.num, "rarity": visit.critter.rarity,
                "glimmer": visit.glimmer, "level": visit.level, "secondsLeft": max(0, round(visit.ends - now)), "caughtBy": visit.caught_by},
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
    call_in(settings, time.monotonic(), wanted)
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
def _keepers(api, data):
    _settings(api)
    sort = str(data.get("sort") or "caught")
    if sort not in critter_phone.SORTS:
        raise ApiError("bad_request", f"sort is one of {', '.join(critter_phone.SORTS)}.")
    return critter_phone.keepers(str(data.get("search") or ""), _whole(data, "offset", 0, 0, MOST_KEEPERS),
                                 _whole(data, "limit", critter_phone.MOST, 1, critter_phone.MOST), sort)


def _whole(data, name: str, usual: int | None, low: int, high: int) -> int:
    value = data.get(name, usual)
    if isinstance(value, bool) or not isinstance(value, int) or not low <= value <= high:
        raise ApiError("bad_request", f"{name} must be a whole number from {low} to {high}.")
    return value


def _found(answer, what: str):
    if answer is None:
        raise ApiError("not_found", what)
    return answer


def _keeper(api, data):
    _settings(api)
    return _found(critter_phone.keeper(str(data.get("keeperId") or "")), "There's no Keeper with that id.")


def _critter(api, data):
    _settings(api)
    return critter_phone.critter(_whole(data, "num", None, 1, len(village())))


def _guide(api, data):
    _settings(api)
    return critter_phone.guide()


def _shop_now(api, data):
    _settings(api)
    return critter_phone.shop()


def _guide_picture(api, data):
    _settings(api)
    return {"webp": critter_phone.picture(_whole(data, "num", None, 1, len(village())), data.get("glimmer") is True)}


register_action("crittercatch.keepers", "Everyone with a catch or a partner critter, for a list in an app.",
                {"search": "?part of a name", "offset": "?skip this many (0)", "limit": "?1 to 50 (50)",
                 "sort": "?caught (default), month (only who caught one this month) or name"}, _keepers)
register_action("crittercatch.keeper", "One Keeper's Field Journal and partner critter.",
                {"keeperId": "from crittercatch.keepers"}, _keeper)
register_action("crittercatch.critter", "How many Keepers have caught a critter, and the first few of them.",
                {"num": "the critter's number, 1 to 151"}, _critter)
register_action("crittercatch.guide", "The critter guide: all 151 with their facts. It never changes while SprigCast "
                "is open, so ask once and keep it.", {}, _guide)
register_action("crittercatch.shop", "What viewers can buy for Critter Catch with Chat Bot Points, and whether the shop is open.",
                {}, _shop_now)
register_action("crittercatch.picture", "A critter's picture: WebP, 256 x 256, in base64. Keep it until the guide's "
                "pictures mark changes.",
                {"num": "the critter's number, 1 to 151", "glimmer": "?true for its Glimmer colors"}, _guide_picture)
register_action("crittercatch.end", "The critter on screen wanders off.", {}, _end)
register_action("crittercatch.pause", "No more visits until resumed.", {}, _pause)
register_action("crittercatch.resume", "Visits start again.", {}, _resume)


def _reset_month(api, data):
    _settings(api)
    JOURNAL.reset_month(time.time())
    return _get(api, data)


def _open_window(api) -> None:
    """The Critter Catch window (user 2026-12-25): the guide, each viewer's catches, the game's controls."""
    from sprigcast.app.critter_window import open_critters

    open_critters(getattr(api.host, "w", None) or api.host)


def _menu(api, source, add):
    if source is not None and source.kind == KIND:
        add("Open Critter Catch…", lambda: _open_window(api))
        add("Show Recap", show_recap)
        add("Reset This Month", lambda: JOURNAL.reset_month(time.time()))


def _hotkeys(collection):
    if not any(s.kind == KIND for s in collection.sources):
        return []
    return [("critter_catch:recap", "Critter Catch: Show Recap"),
            ("critter_catch:reset_month", "Critter Catch: Reset This Month")]


def _run_hotkey(api, hid):
    if hid == "critter_catch:reset_month":
        JOURNAL.reset_month(time.time())
    elif hid == "critter_catch:recap":
        show_recap()
    return None


register_item_menu(_menu)
register_tool("Critter Catch", _open_window)
register_hotkeys(_hotkeys, _run_hotkey)
register_action("crittercatch.resetMonth", "Start this month's catches again (Field Journals stay).", {}, _reset_month)


def _recap(api, data):
    _settings(api)
    show_recap()
    title, lines = recap_lines()
    return {"title": title, "lines": lines, "seconds": RECAP_S}


register_action("crittercatch.recap", "Show this stream's Stream Recap card on the stage for 20 seconds.", {}, _recap)


# Partner critters (partners.py, Fennel) ---------------------------------------------------------------------------

def grown(key: str, name: str, num: int, glimmer: bool) -> None:
    """A viewer's partner grew into its next form: that form goes in their Field Journal too, marked "gr" (grown,
    not caught), so it counts towards Keeper titles without adding a catch to the month's board."""
    keeper = JOURNAL.keeper(key, name)
    keeper["v"] = _with(keeper["v"], num)
    if glimmer:
        keeper["g"] = _with(keeper["g"], num)
    keeper["gr"] = _with(str(keeper.get("gr") or ""), num)
    JOURNAL.save()


def registered(key: str, name: str, num: int, glimmer: bool = False, level: int = 0, at: float = 0.0) -> bool:
    """A critter that's theirs without a catch (their starter) goes in their Field Journal, marked as grown forms are:
    no catch is added to the month's board. False when it was there already. The caller saves."""
    kept = JOURNAL.keepers.get(key) or {}
    if _has(kept.get("v", ""), num) and (not glimmer or _has(kept.get("g", ""), num)):
        return False
    keeper = JOURNAL.keeper(key, name)
    keeper["v"] = _with(keeper["v"], num)
    if glimmer:
        keeper["g"] = _with(keeper["g"], num)
    keeper["gr"] = _with(str(keeper.get("gr") or ""), num)
    if level > kept_level(keeper, num):
        keeper["lv"] = {**(keeper["lv"] if isinstance(keeper.get("lv"), dict) else {}), str(num): int(level)}
    keeper["at"] = max(float(keeper.get("at") or 0), at)  # (seen then: a full Journal doesn't drop them first)
    return True


def picked(key: str, name: str, num: int) -> None:
    """(user 2026-12-26 "the dex does not show the starter i pick as registered") a starter counts at once."""
    if registered(key, name, num, level=partners.START_LEVEL, at=time.time()):
        JOURNAL.save()


_JOINED: list = [None]  # the partners file's viewers and the Journal's keepers last looked through together


def join_partners() -> None:
    """Once after start, and after another account signs in: everyone who picked a starter before it was put in the
    Field Journal gets it now, a starter that has grown since too."""
    book = partners.PARTNERS
    if _JOINED[0] is not None and _JOINED[0][0] is book.viewers and _JOINED[0][1] is JOURNAL.keepers:
        return
    _JOINED[0] = (book.viewers, JOURNAL.keepers)
    with book.lock:
        rows = [(key, str(row.get("name") or ""), list(row.get("own") or {}), float(row.get("picked_at") or 0))
                for key, row in book.viewers.items()]
    first = partners.starters()
    added = 0
    for key, name, own, at in rows:
        if key not in JOURNAL.keepers and len(JOURNAL.keepers) >= MOST_KEEPERS:
            continue  # (nobody who has caught one makes room for this)
        for one in own:
            num, glimmer = partners._split(one)
            if num:
                added += registered(key, name, num, glimmer, partners.START_LEVEL if num in first else 0, at)
        grew = str((JOURNAL.keepers.get(key) or {}).get("gr") or "")
        for num in first:
            if (after := partners.next_form(num)) and _has(grew, after):  # it began as this one
                added += registered(key, name, num, False, partners.START_LEVEL, at)
    if added:
        JOURNAL.save()
        log.info("critter catch: %d partner critters were missing in Field Journals and are in them now", added)


partners.ON_PICK["critter_catch"] = picked
ON_CATCH.append(partners.caught)  # every catch is theirs to walk with, at the level it was caught
partners.ON_GROW["critter_catch"] = grown


# The Leaderboard step in its settings, and Back Up, Restore and Clear Data (user 2026-12-27: "a leaderboard within
# the plugin option", "all data should have a backup or clear option") ------------------------------------------

def board_rows() -> list[tuple]:
    """This month's board, best first: who, their catches this month, and how many critters their Journal holds."""
    return [(k.get("name", ""), f"{int(k.get('month', 0)):,}", f"{JOURNAL.count(k):,}")
            for k in JOURNAL.top(len(JOURNAL.keepers))]


def past_winners() -> list[tuple]:
    return [(community.month_name(w.get("month", "")), w.get("name", ""), f"{int(w.get('catches', 0)):,} Caught")
            for w in reversed(JOURNAL.hall)]


def reset_month_now() -> None:
    """Reset Now: this month's catches start again. Every Field Journal stays, and nobody is made the month's top
    Keeper."""
    JOURNAL.reset_month(time.time())


def clear_board() -> None:
    """Clear Data: the month's board and the past months' top Keepers. A viewer's caught critters are never cleared
    here (the file also holds every Field Journal, which Chat Walkers and partners read)."""
    JOURNAL.hall = []
    JOURNAL.reset_month(time.time())


if hasattr(community, "Leaderboard"):  # the shared plugin pop-up draws it
    CritterCatchSource.leaderboard = community.Leaderboard(
        "Leaderboard", ("Caught This Month", "In Journal"), board_rows, past_winners, reset_month_now,
        files=("critter-catch.json",), clear=clear_board)
