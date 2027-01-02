"""Pond Cast: viewers cast a line into a pond on your stream and see what bites (Twitch, YouTube and Kick).

Add Pond Cast (+ → Plugins → Pond Cast): it gets a sprig of its own with the pond. How viewers cast: on Twitch (and
Kick) with the channel point reward you pick (Tools > Rewards), on YouTube and anywhere else by typing !cast, paid in
Leaves (Chat Cast Costs). Bits, a sub and gifted subs cast too (the gifter once for each sub). Casts wait their turn in
a line; Cast Delay holds a paid cast back a few seconds so it lands after its alert.

On the card, 30 pictures a second while something moves: the bobber flies out in an arc, bobs, nibbles twice, a "!"
pops up at the bite, a fish leaps out and its catch card pops in: rarity, the fish's picture, length, weight, stars,
the Leaves counting up, NEW! and Record!, and the angler's Leaves now.

Fish: 162 made up (18 legendary) and 101 real kinds with their real lengths and weights, each with its own picture
(pond_art.py), plus 20 curios and your own catches from a picture folder ("Name (rare).png"). Five spots, Garden Pond,
Willow Marsh, Lantern Pond, Pine Lake and Seaside Cove, each rendered for every season, by day and by night. The season
follows the calendar (winter freezes the pond for ice fishing) and day and night follow your clock; many fish bite
only in one season, or only by day or by night, and about four in ten only in their own weather. Weather changes on
its own: wind, rain (quicker bites), fog (more rare fish), storms (legendary fish stir), snow; `!pond weather` names
fish that bite only now and `!pond when koi` says where and when a fish bites. A feeding frenzy now and then: 90 seconds of quick bites and rare fish.

Fights: a big fish fights back and pulls the line out all the time. Everyone but the angler types !reel to pull it in
before the time runs out, or it gets away; a better rod pulls a little on its own. Helpers get Leaves when it's
landed. The line can snap on a big fish (less with a better rod). Nothing needs quick timing, so stream delay is fine.

Rods and bait, bought with Leaves: !pond shop, !pond buy willow, !cast honey. Fish Book (!dex): how many fish a
viewer has found; filling a spot's page gives Page Bonus Leaves. !fishtop says the board, !fishstats a viewer's
Leaves, finds and rank, !fishhelp how to fish here. Records: !pond record koi. Tournaments by hand or on a timer.

Controls (right-click, hotkeys, the Stream Deck's Run action, the phone's deck, apps): pondcast.get, pondcast.skip,
pondcast.clear, pondcast.pause, pondcast.resume, pondcast.move, pondcast.tournament. Moderators: !cast for @name,
!pond move [spot], !pond tournament [minutes|end], !pond frenzy.

Light: each spot's picture is read once and kept, with the line and board; each moving picture copies it and draws only the
bobber, splashes, the fish and the card (2-10 ms, on the pictures lane). With SprigCast's engine drawing, the pond, the
angler, the rod, the fish and a landed catch's card are placed by it, and only the rings, drops, line and new words are
painted (listed(); SPRIGCAST_POND_PAINTED=1 paints it all, as before). Nothing is drawn while the pond is quiet
(rain and snow drift at 12 a second). Hide When Quiet takes the card away until the next cast.

A SprigCast store plugin: add it from Tools → Plugin store.
"""

from __future__ import annotations

import logging
import math
import os
import random
import time
from pathlib import Path
from typing import Any

import numpy as np

from sprigcast import art_packs
from sprigcast import community
from sprigcast import plugin_store
from sprigcast import pond_game as pg
from sprigcast import pond_sounds
from sprigcast import stream_games as sg
from sprigcast.chat.feed import CHAT_READERS, FEED
from sprigcast.control.native import register_action
from sprigcast.core import drawn, painted, showing
from sprigcast.core.source import Source, register
from sprigcast.events import EVENT_READERS, EVENTS, StreamEvent

log = logging.getLogger(__name__)

PLUGIN = {"id": "pond_cast", "name": "Pond Cast", "version": 122, "adds": "Source",
          "platforms": ("twitch", "youtube", "kick", "tiktok"),
          "works_with": "Chat on Twitch, YouTube, Kick and TikTok (through TikFinity)",
          "about": "Viewers !cast at five fishing spots, buy rods and bait with Leaves, fill a Fish Book, set records "
                   "and fish in tournaments.",
          "new": "Test and Preview list the catch and the fight for every site, and the Bits event under Twitch. Before: "
                 "all three were under Twitch."}

KIND = "pond_cast"
CHAT_READERS.add(KIND)
W, H = 1100, 620
SMALL_W, SMALL_H = 470, 132  # Card Size: Small, a strip for a corner of the stream
RARITY = pg.RARITY
FISH, FISH_BY_ID, ROW_BY_ID = pg.FISH, pg.FISH_BY_ID, pg.ROW_BY_ID
BOOK_PAGE, BOOK_PAGES, PAGE_S, BOARD_S = 6, 4, 6.0, 10.0  # the Fishing Book on the card: fish a page, pages, seconds

POND = pg.Pond()
BOARD = sg.account_board("pond_cast.json")
READER = sg.ChatReader()
_STATE: dict[str, Any] = {"spot_at": None, "tourney_at": None, "said": ""}
EVENT_READERS.add(KIND)  # channel points, Bits and subs cast too
REWARDS: dict[str, Any] = {}  # "twitch" / "kick" -> the channel point reward the streamer picked for a cast
_SETTINGS: dict[str, Any] = {}  # the leaf's settings at the last look, for events heard between looks
_OWN: dict[str, str] = {}  # own catch id -> its picture's path
OWN_TYPES = (".png", ".jpg", ".jpeg", ".webp", ".gif")
WEATHER = ("clear", "wind", "rain", "fog", "storm", "snow")
WEATHER_WORDS = {"clear": "The sky cleared: the fair-weather fish are back.",
                 "wind": "The wind picked up: the wind fish are out.",
                 "rain": "It's raining: fish bite sooner, and the rain fish are out!",
                 "fog": "Fog rolled in: rare fish and fog fish come up in the fog.",
                 "storm": "A storm! Legendary fish stir, and storm fish only bite now.",
                 "snow": "Snow is falling: fish bite slowly, and the snow fish are out."}
WEATHER_SHOWS = {"clear": "", "wind": "Windy", "rain": "Rain", "fog": "Fog", "storm": "Storm", "snow": "Snow"}
FRENZY_S = 90  # a feeding frenzy: bites come twice as quick and rare fish twice as often


def _gear() -> pg.Gear:
    return pg.Gear(BOARD.extra.setdefault("gear", {}))


def _book() -> pg.Book:
    return pg.Book(BOARD.extra.setdefault("books", {}), BOARD.extra.setdefault("pages", {}),
                   BOARD.extra.setdefault("records", {}))


def _log() -> pg.Log:
    return pg.Log(BOARD.extra.setdefault("log", {}))


def _old_books() -> None:
    """Books from before the spots (a list of ids) become {id: cm}."""
    books = BOARD.extra.get("books") or {}
    for key, have in list(books.items()):
        if isinstance(have, list):
            books[key] = {f: 1 for f in have if f in FISH_BY_ID}
    if books and not (BOARD.extra.get("log") or {}).get("fish"):  # books from before the details
        _log().take_old(books, {k: r.get("name", "") for k, r in {**BOARD.best, **BOARD.rows}.items()})


def _word(settings: dict[str, Any]) -> str:
    return "!" + (str(settings.get("command") or "cast").strip().lstrip("!").lower() or "cast")


# Bait is kept in the viewer's Pouch (acorn_extras: the same place as their Baskets and throwables), as "bait-<id>",
# so the Twitch extension's page shows their bag with nothing more sent. "bait-day" is the day of the year they last
# got the day's Worms.
BAIT_ITEM, BAIT_DAY = "bait-{bait}", "bait-day"
DAILY = "{names} got {count} Worms for chatting today! A plain {word} uses one. !pond bait shows your bag."
DAILY_SAY_S = 20.0  # the thanks wait this long for more names, and are said together
DAILY_NAMED = 6
_DAILY: dict[str, Any] = {"day": 0, "seen": set(), "names": [], "since": None, "place": "twitch", "count": 0}


def bag_of(key: str) -> dict[str, int]:
    """The viewer's bait: {bait id: how many}, only what they have, in the shop's order."""
    from sprigcast import acorn_extras

    mine = acorn_extras.pouch(key)
    return {b: mine[BAIT_ITEM.format(bait=b)] for b in pg.BAIT if mine.get(BAIT_ITEM.format(bait=b), 0) > 0}


def bag_add(key: str, name: str, bait: str, count: int = 1) -> int:
    """How many were put in (a bag holds pg.BAIT_MOST of each)."""
    from sprigcast import acorn_extras

    if bait not in pg.BAIT:
        return 0
    count = max(0, min(int(count), pg.BAIT_MOST - bag_of(key).get(bait, 0)))
    if count:
        acorn_extras.pouch_add(key, BAIT_ITEM.format(bait=bait), count, name)
    return count


def bag_take(key: str, bait: str) -> bool:
    from sprigcast import acorn_extras

    return bait in pg.BAIT and acorn_extras.pouch_take(key, BAIT_ITEM.format(bait=bait))


def _pay_gear(cast: dict, settings: dict[str, Any]) -> tuple[str, str]:
    """The rod the viewer holds and the bait that goes on the hook: the one they asked for, out of their bag; else
    the free one while Bait for All runs (once each); else a Worm when they have one. One is used up a cast."""
    key, asked = cast["key"], cast.get("bait", "")
    rod = _gear().rod(key)
    if asked in pg.BAIT and bag_take(key, asked):
        return rod, asked
    gift = _STATE.get("gift_bait")
    if gift and gift["until"] > time.monotonic() and key not in gift["had"]:
        gift["had"].add(key)
        return rod, gift["bait"]
    if bag_take(key, pg.REGULAR_BAIT):
        if not bag_of(key).get(pg.REGULAR_BAIT) and settings.get("say_catches", True):
            sg.say(f"@{cast['name']} that was your last Worm. Chat tomorrow for more, or !pond buy worm.",
                   settings, (cast["place"],))
        return rod, pg.REGULAR_BAIT
    return rod, ""


def daily_bait(key: str, name: str, settings: dict[str, Any], now: float) -> int:
    """A viewer who chats gets the day's Worms, once a day (Daily Bait for Chatting): how many were given. Each
    viewer is looked up once a day; the thanks are said together (daily_said), never line for line."""
    count = max(0, int(settings.get("daily_bait", 5) or 0))
    today = time.localtime().tm_yday
    if _DAILY["day"] != today:
        _DAILY["day"], _DAILY["seen"] = today, set()
    if not count or key in _DAILY["seen"]:
        return 0
    if len(_DAILY["seen"]) > 5000:  # (never grows with the chat: the Pouch still knows who had theirs)
        _DAILY["seen"].clear()
    _DAILY["seen"].add(key)
    from sprigcast import acorn_extras

    mine = acorn_extras.pouch(key)
    if mine.get(BAIT_DAY) == today:
        return 0
    acorn_extras.pouch_set(key, BAIT_DAY, today, name)  # (one save, not one for each day of the old number)
    given = bag_add(key, name, pg.REGULAR_BAIT, count)
    if given:
        if not _DAILY["names"]:
            _DAILY["since"], _DAILY["place"], _DAILY["count"] = now, key.partition(":")[0] or "twitch", given
        if len(_DAILY["names"]) < 50:
            _DAILY["names"].append(name)
    return given


def daily_said(settings: dict[str, Any], now: float) -> None:
    """The thanks for the day's Worms, once the names have waited DAILY_SAY_S."""
    names = _DAILY["names"]
    if not names or _DAILY["since"] is None or now - _DAILY["since"] < DAILY_SAY_S:
        return
    shown = ", ".join(names[:DAILY_NAMED]) + (f" and {len(names) - DAILY_NAMED} more" if len(names) > DAILY_NAMED else "")
    _DAILY["names"], _DAILY["since"] = [], None
    if settings.get("say_catches", True):
        sg.say(DAILY.format(names=shown, count=_DAILY["count"], word=_word(settings)), settings, (_DAILY["place"],))


def _bag_line(key: str, name: str, settings: dict[str, Any]) -> str:
    bag = bag_of(key)
    if not bag:
        return f"@{name} your bait bag is empty: you fish with a bare hook. Chat each day for Worms, or !pond buy <bait>."
    return f"@{name} your bait: " + ", ".join(f"{n} {pg.BAIT[b][0]}" for b, n in bag.items()) + \
        f". {_word(settings)} <bait> uses one; a plain cast uses a Worm."


def buy_bait(key: str, name: str, bait: str, count: int, settings: dict[str, Any]) -> tuple[bool, str]:
    """`count` of a bait for Leaves into the viewer's bag: (bought, words for them)."""
    if bait not in pg.BAIT:
        return False, "No bait called that."
    room = pg.BAIT_MOST - bag_of(key).get(bait, 0)
    if room <= 0:
        return False, f"Your bag is full of {pg.BAIT[bait][0]}s."
    count = max(1, min(room, int(count or 1)))
    cost = pg.price(pg.BAIT[bait][1], settings) * count
    if cost and not sg.spend(key, cost):
        return False, f"{count} {pg.BAIT[bait][0]} cost{'s' if count == 1 else ''} {cost} Leaves."
    bag_add(key, name, bait, count)
    log.info("pond cast: bait bought (%d %s)", count, bait)
    return True, f"Bought {count} {pg.BAIT[bait][0]}: you have {bag_of(key)[bait]} now."


def _partner_ease(key: str) -> float:
    """Pulls a second the angler's partner adds in a fight: a Brook partner reels a little (pg.PARTNER_PULL), any
    other partner, or none, adds nothing. A dict look-up; 0.0 in a build without partners."""
    try:
        from sprigcast import partners

        got = partners.PARTNERS.partner(key)
        return pg.PARTNER_PULL if got is not None and "Brook" in partners.type_of(got[0]) else 0.0
    except Exception:  # noqa: BLE001
        return 0.0


def _send_out(cast: dict, settings: dict[str, Any]) -> tuple[str, str]:
    """What the cast goes out with: the rod and bait it could pay for, and its partner's help on the reel."""
    cast["ease"] = _partner_ease(cast["key"])
    return _pay_gear(cast, settings)


def _partner_xp(cast: dict, settings: dict[str, Any]) -> None:
    """A caught fish (not a curio) is experience for the angler's partner; a grow or a new move is said in chat."""
    try:
        from sprigcast import partners

        partners.earn(cast["key"], "fish", 0, lambda text: sg.say(text, settings, (cast["place"],)))
    except Exception:
        log.info("pond cast: no partner experience given", exc_info=True)


def _monster_landed(cast: dict, settings: dict[str, Any]) -> None:
    """The Pond Monster came in: nobody keeps it (no book, board or tournament), every viewer who reeled is paid
    Each Monster Helper's Leaves."""
    caught, fight = cast["caught"], cast["fight"]
    each = max(0, int(settings.get("monster_leaves", 100) or 0))
    helped = []
    for key in sorted(fight.pulls, key=lambda k: -fight.pulls[k]):
        name = fight.named.get(key) or key.split(":", 1)[-1]
        if each:
            sg.reward(key, name, each, settings, "Pond Cast monster")
        _log().help(key, name, fight.pulls[key], each)
        helped.append((name, fight.pulls[key], each))
    cast.update(helped=helped, new=False, record=False, page="", count=0, total=None)
    BOARD.save()
    log.info("pond cast: the monster was landed by %d viewers", len(helped))
    names = ", ".join(n for n, _p, _g in helped[:8]) + (f" and {len(helped) - 8} more" if len(helped) > 8 else "")
    sg.say(f"The chat landed the {caught['name']}: {caught['cm']} cm! "
           + (f"+{each} Leaves each for {names}. " if each and helped else "")
           + f"Thanks {cast.get('by') or 'everyone'} for waking it!", settings)


def _landed(cast: dict, settings: dict[str, Any]) -> None:
    if cast.get("monster"):
        return _monster_landed(cast, settings)
    caught = cast["caught"]
    sg.turn_month(BOARD, settings, "Pond Cast", time.time())
    sg.reward(cast["key"], cast["name"], caught["leaves"], settings, "Pond Cast")
    BOARD.add(cast["key"], cast["name"], caught["leaves"], time.time())
    marks = _book().add(cast["key"], cast["name"], caught)
    cast.update(new=marks["new"], record=marks["record"], page=marks["page"])
    bonus = max(0, int(settings.get("page_bonus", 250) or 0)) if marks["page"] else 0
    if bonus:
        sg.reward(cast["key"], cast["name"], bonus, settings, "Pond Cast page")
    tourney = POND.tournament
    if tourney is not None:
        cast["moved_up"] = tourney.add(cast["key"], cast["name"], cast["place"], caught)
    helpers = _thank_helpers(cast, settings)
    entry = _log().add(cast["key"], cast["name"], caught, time.time(), cast.get("rod", ""), cast.get("bait", ""),
                       tuple(h[0] for h in cast.get("helped", ())))
    cast["count"] = entry["n"] if entry else 0
    BOARD.save()
    try:  # the angler's Leaves now, for the card
        from sprigcast import chat_bot

        cast["total"] = chat_bot.points_of(cast["key"]) if settings.get("give_leaves", True) else None
    except Exception:  # noqa: BLE001
        cast["total"] = None
    if settings.get("say_catches", True):
        extra = ""
        if marks["record"]:
            extra = " A new pond record!"
        elif marks["new"]:
            extra = " New curio!" if caught.get("curio") else " New in your Fish Book!"
        if marks["page"]:
            extra += f" {pg.SPOTS[marks['page']]['name']} page done: +{bonus}!"
        if helpers:
            extra += f" Thanks to {helpers} for reeling!"
        if caught.get("curio"):
            sg.say(f"{cast['name']} fished up {pg.an(caught['name'])}! +{caught['leaves']}.{extra}", settings,
                   (cast["place"],))
        else:
            sg.say(f"{cast['name']} caught {pg.an(caught['name'])} ({caught['cm']} cm, {caught['rarity']})! "
                   f"+{caught['leaves']}.{extra}", settings, (cast["place"],))
    if not caught.get("curio"):
        _partner_xp(cast, settings)


def _thank_helpers(cast: dict, settings: dict[str, Any]) -> str:
    """Each viewer (but the angler) who typed !reel in a won fight gets their share: Helpers' Share of the catch's
    Leaves split by who pulled the most, at least Leaves for Helping each. On top of the angler's, never out of them."""
    fight = cast.get("fight")
    if fight is None:
        return ""
    pulls = {k: n for k, n in fight.pulls.items() if k != cast["key"]}
    pot = round(cast["caught"]["leaves"] * max(0, int(settings.get("help_share", 50) or 0)) / 100)
    each = pg.shares(pot, pulls, max(0, int(settings.get("help_leaves", 5) or 0)))
    helped = []
    for key in sorted(pulls, key=lambda k: -pulls[k]):
        name = fight.named.get(key) or key.split(":", 1)[-1]
        if each[key]:
            sg.reward(key, name, each[key], settings, "Pond Cast reel")
        _log().help(key, name, pulls[key], each[key])
        helped.append((name, pulls[key], each[key]))
    cast["helped"] = helped  # for the card and the angler's book
    return ", ".join(f"{n} +{got}" if got else n for n, _p, got in helped[:5]) + \
        (f" and {len(helped) - 5} more" if len(helped) > 5 else "")


def _hooked(cast: dict, settings: dict[str, Any]) -> None:
    fight = cast["fight"]
    if cast.get("monster"):
        sg.say(f"THE POND MONSTER IS ON THE LINE! Everyone type !{_reel_word(settings)}, again and again: "
               f"{fight.need} pulls in {int(fight.length)} seconds, and it pulls back hard!", settings)
        return
    if settings.get("say_catches", True) and fight.need:
        rarity = cast["hooked"]["rarity"]
        partner = " Their Brook partner is reeling too." if fight.ease else ""
        sg.say(f"{cast['name']} hooked something {rarity}! Everyone else type !{_reel_word(settings)} to help reel "
               f"it in: {fight.need} pulls in {int(fight.length)} seconds, and it pulls back!{partner}", settings)


def _lost(cast: dict, settings: dict[str, Any]) -> None:
    hooked = cast["hooked"]
    log.info("pond cast: a %s %s (%d of %d pulls)", hooked["rarity"],
             "snapped the line" if cast["lost"] == "snapped" else "got away", cast["fight"].reels, cast["fight"].need)
    if cast.get("monster"):
        sg.say(f"The Pond Monster got away with {cast['fight'].reels} of {cast['fight'].need} pulls. It will be back!",
               settings)
        return
    if not settings.get("say_catches", True):
        return
    if cast["lost"] == "snapped":
        sg.say(f"SNAP! The line broke and {pg.an(hooked['rarity'])} {hooked['name']} swam off"
               f"{' with the bait' if cast.get('bait') else ''}.", settings, (cast["place"],))
    else:
        sg.say(f"It got away! {pg.an(hooked['name']).capitalize()} slipped off the hook.", settings, (cast["place"],))


def _frenzy_left(now: float) -> float:
    return max(0.0, float(_STATE.get("frenzy_until") or 0.0) - now)


def _reel_word(settings: dict[str, Any]) -> str:
    return str(settings.get("reel_command") or "reel").strip().lstrip("!").lower() or "reel"


def _season_clock(settings: dict[str, Any]) -> None:
    import datetime as dt

    wall = dt.datetime.now()
    pick = str(settings.get("season") or "auto")
    POND.season = pick if pick in pg.SEASONS else pg.season_of(wall.month, pick == "auto_south")
    daytime = str(settings.get("daytime") or "auto")
    was, first, last = POND.time, int(settings.get("day_from", 6)), int(settings.get("night_from", 19))
    POND.time = daytime if daytime in pg.TIMES else pg.time_of(wall.hour, first, last)
    if POND.time != was:
        log.info("pond cast: %s at the pond now (%s, day from %d:00 to %d:00)", POND.time, daytime, first, last)


def _shop(settings: dict[str, Any]) -> str:
    rods = ", ".join(f"{n} {pg.price(c, settings)}" for n, c, *_r in list(pg.RODS.values())[1:])
    bait = ", ".join(f"{n} {pg.price(c, settings)}" for n, c, *_r in pg.BAIT.values())
    word = _word(settings)
    return (f"Rods (keep): {rods}. !pond buy <rod>. Bait (each, one a cast): {bait}. !pond buy <bait> 5, then "
            f"{word} <bait>. !pond bait shows your bag.")


def _book_line(key: str, name: str) -> str:
    book = _book()
    parts = [f"{s['name']} {book.found(key, sid)}/{book.total(sid)}" for sid, s in pg.SPOTS.items()]
    return (f"@{name} your Fish Book: {' · '.join(parts)} ({book.found(key)} of {book.total()} fish, "
            f"{book.curios(key)} of {len(pg.CURIOS)} curios). !dex <fish> for one of them.")


def _size(e: dict) -> str:
    return f"{e['cm']} cm" + (f", {e['kg']} kg" if e.get("kg") else "")


def _day(at: float) -> str:
    return f"{time.strftime('%b', time.localtime(at))} {time.localtime(at).tm_mday}" if at else ""


def _show(now: float, sheet: dict[str, Any], settings: dict[str, Any]) -> None:
    """Open the Fishing Book or a size board on the card, once no catch is on it."""
    if settings.get("show_book", True) and not showing.chat_only(settings):
        _STATE["sheet"] = {**sheet, "asked": now}


def _open_book(key: str, name: str, now: float, settings: dict[str, Any], only: str = "") -> None:
    book, pages = _book(), _log().pages(key)
    if only:
        pages = [ke for ke in pages if ke[0] == only]
    rows = tuple((k, ROW_BY_ID[k]["name"], ROW_BY_ID[k]["rarity"], e["cm"], e.get("kg", 0), e.get("stars", 0), e["n"],
                  _day(e.get("at", 0)), pg.SPOTS.get(e.get("spot", ""), {}).get("name", ""),
                  tuple(e.get("helped") or ())) for k, e in pages[:BOOK_PAGE * BOOK_PAGES])
    if rows:
        _show(now, {"kind": "book", "who": name, "rows": rows, "found": book.found(key), "of": book.total()}, settings)


def _entry_line(name: str, kind: str, e: dict | None) -> str:
    fish = ROW_BY_ID[kind]["name"]
    number = f"No. {pg.DEX.get(kind, 0)} "
    facts = pg.facts_of(kind)
    note = f" {facts['note']}." if facts else ""
    if e is None:  # not in their Dex yet: where to look for it
        return f"@{name} {number}{fish}: not caught yet. {_when_line(kind)}{note}"[:400]
    where = " · ".join(w for w in (pg.SPOTS.get(e.get("spot", ""), {}).get("name", ""), _day(e.get("at", 0))) if w)
    helped = f" Reeled in with {', '.join(e['helped'])}." if e.get("helped") else ""
    board = _log().biggest(kind, "cm", 1000)
    place = next((i for i, r in enumerate(board, 1) if r["key"] == _log().who(name)), 0)
    stars = "★" * int(e.get("stars", 1))
    return (f"@{name} {number}{fish} ({ROW_BY_ID[kind]['rarity']}): biggest {_size(e)}, {pg.grade(kind, e['cm'])} {stars}"
            + (f", {where}" if where else "")
            + f". Caught {e['n']}." + (f" #{place} of {len(board)} by size." if place else "") + helped + note)[:400]


def _size_board(what: str, now: float, settings: dict[str, Any]) -> str:
    """A board by size: "" or "size" (length, any kind), "weight", a type ("sharks"), or one fish by name."""
    log_ = _log()
    if what in ("helpers", "reel", "reelers"):
        rows = log_.top_helpers()
        _show(now, {"kind": "helpers", "title": "Best Helpers",
                    "rows": tuple((r["name"], f"{r['fish']} fish", f"{r['pulls']} pulls", "") for r in rows)}, settings)
        return "Best helpers: " + (", ".join(f"{i}. {r['name']} {r['pulls']} pulls, {r['fish']} fish, +{r['leaves']:,}"
                                             for i, r in enumerate(rows, 1)) or "nobody has reeled one in yet") + "."
    by = "kg" if what in ("weight", "heavy", "heaviest", "kg") else "cm"
    pick = "" if by == "kg" or what in ("size", "biggest", "length", "longest", "cm") else \
        pg.TYPE_WORDS.get(what) or pg.kind_of(pg.fish_of(what))
    if not pick and by == "cm" and what not in ("size", "biggest", "length", "longest", "cm"):
        return f"No fish called {what[:20]}. Try size, weight, helpers, {', '.join(('sharks', 'rays', 'crabs', 'shells'))}."
    title = "Heaviest Catches" if by == "kg" else "Biggest Catches" if not pick else \
        f"Biggest {pg.TYPES[pick]}" if pick in pg.TYPES else f"Biggest {ROW_BY_ID[pick]['name']}"
    rows = log_.biggest(pick, by)
    if rows:
        _show(now, {"kind": "sizes", "title": title,
                    "rows": tuple((r["name"], r["fish"], f"{r[by]} {by}", r["kind"]) for r in rows)}, settings)
    one = bool(pick) and pick not in pg.TYPES
    return f"{title}: " + (", ".join(f"{i}. {r['name']} {r[by]} {by}" + ("" if one else f" {r['fish']}")
                                     for i, r in enumerate(rows, 1)) or "none caught yet") + "."


def _when_line(fish: str) -> str:
    """Where and when a fish bites: its spots, seasons, day or night, and its weather."""
    kind = pg.kind_of(fish) or fish
    rows = [r for r in pg.ROWS if r.get("kind", r["id"]) == kind] or [ROW_BY_ID[fish]]
    row = rows[0]
    spots = "any pond" if row["spot"] == "*" else " and ".join(pg.SPOTS[r["spot"]]["name"] for r in rows)
    seasons = "all year" if len(row["seasons"]) == 4 else "in " + ", ".join(row["seasons"])
    times = "day and night" if len(row["times"]) == 2 else f"by {row['times'][0]}" if row["times"][0] == "day" else "at night"
    weather = pg.weather_words(row)
    return (f"{row['name']} ({row['rarity']}) bites at {spots}, {seasons}, {times}, "
            + (f"only in {weather}." if weather else "in any weather."))


def _record_line(text: str) -> str:
    records = BOARD.extra.get("records") or {}
    fish = pg.fish_of(text)
    if fish:
        best = records.get(fish)
        name = FISH_BY_ID[fish][1]
        return f"{name} record: {best['cm']} cm by {best['name']}." if best else f"No {name} caught here yet."
    rare = sorted(records.items(), key=lambda kv: (-pg.RARITIES.index(FISH_BY_ID[kv[0]][2]), -kv[1]["cm"]))[:4]
    if not rare:
        return "No pond records yet."
    return "Pond records: " + ", ".join(f"{FISH_BY_ID[f][1]} {r['cm']} cm ({r['name']})" for f, r in rare) + "."


PRIZE_KEYS = ("tournament_first", "tournament_second", "tournament_third")


def prizes_of(settings: dict[str, Any]) -> tuple[int, ...]:
    """The Leaves for 1st, 2nd and 3rd place, from their three boxes (a place left at 0 and those after it win none)."""
    out = []
    for key, usual in zip(PRIZE_KEYS, (300, 150, 75)):
        prize = int(settings.get(key, usual) or 0)
        if prize <= 0:
            break
        out.append(prize)
    return tuple(out)


def start_tournament(settings: dict[str, Any], now: float, minutes: float | None = None) -> bool:
    if POND.tournament is not None:
        return False
    length = max(1.0, float(minutes or settings.get("tournament_min", 5) or 5))
    POND.tournament = pg.Tournament(now + length * 60, str(settings.get("tournament_score") or "biggest"),
                                    prizes_of(settings))
    POND.waits.clear()  # everyone can cast straight away
    POND.version += 1
    title, what, _unit = pg.SCORING[POND.tournament.score]
    big = _big_prize(settings)
    sg.say(f"Pond Cast tournament: {title}! {int(length)} minutes, {what} wins. Prizes: "
           f"{', '.join(str(p) for p in POND.tournament.prizes)} Leaves"
           + (f", and {big} for the Big Fish" if big else "") + f". Type {_word(settings)}!", settings)
    log.info("pond cast: tournament starts (%d min, %s)", int(length), POND.tournament.score)
    return True


def end_tournament(settings: dict[str, Any]) -> list[tuple[str, dict, int]]:
    tourney, POND.tournament = POND.tournament, None
    if tourney is None:
        return []
    POND.version += 1
    paid = []
    for (key, row), prize in zip(tourney.standings(), tourney.prizes):
        sg.reward(key, row["name"], prize, settings, "Pond Cast tournament")
        paid.append((key, row, prize))
    big, prize = tourney.big, _big_prize(settings)
    if big and prize:
        sg.reward(big["key"], big["name"], prize, settings, "Pond Cast Big Fish")
    if paid:
        sg.say("Tournament over! " + ", ".join(f"{i}. {row['name']} {pg.points_text(row['points'], tourney.score)} +{prize}"
                                               for i, (_k, row, prize) in enumerate(paid, 1))
               + (f". Big Fish: {big['name']}'s {big['fish']}, {big['kg']} kg +{prize}" if big and prize else ""), settings)
    else:
        sg.say("Tournament over: nobody caught a fish.", settings)
    log.info("pond cast: tournament over, %d anglers", len(tourney.rows))
    return paid


def _big_prize(settings: dict[str, Any]) -> int:
    return max(0, int(settings.get("tournament_big_fish", 100) or 0))


def _move(settings: dict[str, Any], spot: str = "") -> bool:
    spot = spot or pg.next_spot(POND.spot)
    if not POND.move(spot):
        return False
    if settings.get("say_spot", True):
        sg.say(f"The pond moves to {pg.SPOTS[spot]['name']}: new fish to find! Type {_word(settings)}.", settings)
    return True


def _cast_cost(settings: dict[str, Any]) -> int:
    return max(0, int(settings.get("cast_cost", 25) or 0))


def _chat_may_cast(place: str, settings: dict[str, Any]) -> bool:
    """Twitch casts by its channel point reward once one is picked, and by chat as well while Chat Casts Too is on
    (it is, unless switched off); YouTube has no channel points, so it casts by chat (paid in Leaves); Kick casts
    by its reward too when one is picked."""
    if place == "twitch" and settings.get("twitch_reward_id"):
        return bool(settings.get("twitch_chat_too", True))
    if place == "kick" and settings.get("kick_reward_id"):
        return bool(settings.get("twitch_chat_too", True))
    return True


def _plays(place: str, settings: dict[str, Any]) -> str:
    """How a place's viewers cast, on its card in the settings (Dew 12-31: they said nothing under the name)."""
    if not settings.get(f"play_{place}", True):
        return "Off"
    return "!" + _word(settings).lstrip("!") if _chat_may_cast(place, settings) else "By Rewards"


def paid_cast(key: str, name: str, place: str, now: float, settings: dict[str, Any], why: str, count: int = 1) -> int:
    """Casts paid for outside chat (channel points, Bits, a sub, gifted subs): into the line after Cast Delay, so
    they don't land on top of the alert. How many were taken."""
    count = max(0, min(10, int(count)))
    if not count:
        return 0
    delay = max(0.0, float(settings.get("cast_delay_s", 0) or 0))
    later = _STATE.setdefault("later", [])
    room = pg.MOST_WAITING - len(POND.line) - len(later)
    count = min(count, max(0, room))
    for _ in range(count):
        later.append((now + delay, key, name, place))
    if count:
        log.info("pond cast: %d paid cast(s) (%s)", count, why)
    return count


def _later(now: float, settings: dict[str, Any]) -> None:
    later = _STATE.get("later") or []
    due = [c for c in later if c[0] <= now]
    if due:
        _STATE["later"] = [c for c in later if c[0] > now]
        for _at, key, name, place in due:
            POND.cast(key, name, place, now, settings, paid=True)


def heard(event: StreamEvent, settings: dict[str, Any] | None = None, now: float | None = None) -> str | None:
    """A stream event that casts: the picked channel point reward, Bits, a sub or resub, gifted subs."""
    settings = settings if settings is not None else (dict(_SETTINGS) or None)
    if settings is None:
        return None
    now = time.monotonic() if now is None else now
    place = event.platform
    if place in sg.PLACES and not settings.get(f"play_{place}", True):
        return None
    if settings.get("only_live", True) and not sg.live_now() and not event.test:
        return None
    key = f"{place}:{event.user_id or str(event.user).lower()}"
    name = event.user or "Someone"
    if event.kind == "redeem":
        reward = REWARDS.get(place)
        if reward is None or not reward.id or event.reward_id != reward.id:
            return None
        took = paid_cast(key, name, place, now, settings, "channel points")
        reward.settle(event.ref, bool(took))
        if not took:
            sg.say(f"@{name} the pond is full, your channel points are back.", settings, (place,))
        return "cast" if took else "refunded"
    if event.kind == "cheer" and event.user:
        if place != "twitch":  # only Twitch has Bits: a TikTok gift comes as a "cheer" too, with coins in its amount
            return None
        each = max(0, int(settings.get("bits_per_cast", 100) or 0))
        if not each or event.amount < each:
            return None
        count = event.amount // each if settings.get("bits_many", True) else 1
        return "cast" if paid_cast(key, name, place, now, settings, "bits", min(5, count)) else None
    if event.kind in ("sub", "resub") and event.user:
        return "cast" if paid_cast(key, name, place, now, settings, "sub", int(settings.get("sub_casts", 1) or 0)) else None
    if event.kind == "gift" and event.user:  # the gifter casts once for each sub given
        each = int(settings.get("gift_casts", 1) or 0)
        return "cast" if paid_cast(key, name, place, now, settings, "gifts", each * max(1, event.amount)) else None
    return None


def cast_for(place: str, name: str, key: str, settings: dict[str, Any] | None = None, now: float | None = None) -> str:
    """One cast for a viewer from outside chat, already paid for (a Bits cast saved from the Twitch extension):
    "ok", or why not in a few words -- "off" (Pond Cast isn't out, or this place is switched off), "offline" (the
    stream isn't live) or "full" (the pond's line is full). Nothing is taken on anything but "ok", so the caller can
    keep the viewer's Bits cast saved for later. The catch is the same as any other cast: no better odds."""
    settings = settings if settings is not None else (dict(_SETTINGS) or None)
    if settings is None or (place in sg.PLACES and not settings.get(f"play_{place}", True)):
        return "off"
    if settings.get("only_live", True) and not sg.live_now():
        return "offline"
    now = time.monotonic() if now is None else now
    return "ok" if paid_cast(key, name or "Someone", place, now, settings, "extension") else "full"


def _no_pranks(settings: dict[str, Any]) -> bool:
    """Nothing is there to splash or swim across: chat only, or the one thin line. Nobody pays Bits for a prank then."""
    return showing.chat_only(settings) or _small(settings)


def extension_boosts(settings: dict[str, Any] | None = None) -> list[list]:
    """What the Twitch extension's panel offers here. First a cast, [id, label, 0, Leaves]: the same Leaves as !cast
    (Chat Cast Costs; 0 is free) and never Bits, since a Bits cast caught nothing a Leaves cast didn't (user
    2026-12-26 "cast uses points and cast on the extension uses points"). A row with a fourth number is paid in
    points (extension_points). Then, while Bits for Everyone is on, the things Bits do for everyone,
    [id, label, Bits] (BITS, played by extension_boost): the spot the pond is at isn't offered to move to."""
    settings = settings if settings is not None else dict(_SETTINGS)
    rows = [["cast", "Cast Now", 0, _cast_cost(settings)]]
    if settings.get("bits_pond", True):
        rows += [[item, label, bits] for item, (label, bits) in BITS.items()
                 if item != f"move_{POND.spot}" and not (item.startswith("prank_") and _no_pranks(settings))]
    return rows


def extension_shop(settings: dict[str, Any]) -> dict[str, Any]:
    """The bait shop for the Twitch extension: {"items": [[id, name, Leaves each, what it does]]} in the shop's
    order. What a viewer has is in their Pouch as "bait-<id>" (BAIT_ITEM), which the extension already gets."""
    return {"items": [[bait, name, pg.price(cost, settings), pg.BAIT_SAYS[bait]]
                      for bait, (name, cost, *_rest) in pg.BAIT.items()]}


def extension_buy(settings: dict[str, Any], key: str, name: str, item: str, count: int = 1) -> str:
    """A viewer buys bait in the extension for Leaves: the words for them."""
    return buy_bait(key, name or "Someone", str(item), count, settings)[1][:160]


def extension_points(key: str, name: str, item: str) -> str:
    """A viewer pressed a points row in the extension: the words for them. Checked and charged as !cast is."""
    if item != "cast":
        return "Pond Cast doesn't have that."
    return extension_cast(key, name)[:160]


def extension_cast(key: str, name: str, settings: dict[str, Any] | None = None, now: float | None = None) -> str:
    """The extension's Cast button: one cast for the same Leaves as !cast in chat, in words for the viewer. Nothing
    is taken unless the line goes out (or joins the pond's line)."""
    settings = settings if settings is not None else (dict(_SETTINGS) or None)
    place = key.split(":", 1)[0] if ":" in key else "twitch"
    if settings is None or (place in sg.PLACES and not settings.get(f"play_{place}", True)):
        return "Pond Cast isn't out right now."
    if settings.get("only_live", True) and not sg.live_now():
        return "The stream isn't live."
    now = time.monotonic() if now is None else now
    name = name or "Someone"
    if any(c["key"] == key for c in POND.line) or (POND.now is not None and POND.now["key"] == key):
        return "Your line is already out."
    if POND.waits.get(key, 0.0) > now:
        return f"You can cast again in {max(1, int(POND.waits[key] - now + 0.999))} s."
    cost = _cast_cost(settings)
    if cost and not sg.spend(key, cost):
        return f"A cast costs {cost} Leaves."
    done = POND.cast(key, name, place, now, settings)
    if done != "cast":
        if cost:
            sg.reward(key, name, cost, settings, "Pond Cast refund")
        return "The pond's line is full." if done == "full" else "Your line is already out."
    return "Your line is going out!"


def extension_boost(key: str, name: str, boost: str) -> tuple[bool, str]:
    """A viewer used Bits in the extension for `boost`: (played, words for the viewer). When it can't be played right
    now it says why, and the extension keeps it for them to use later with no more Bits. "cast" is a cast saved from
    when a cast was for Bits; the rest change the pond for everyone (bits_event)."""
    place = key.split(":", 1)[0] if ":" in key else "twitch"
    if boost == "cast":
        why = cast_for(place, name, key)
        return why == "ok", {"ok": "Your line is going out!", "off": "Pond Cast isn't out right now.",
                             "offline": "The stream isn't live.",
                             "full": "The pond's line is full."}[why]
    if boost not in BITS:
        return False, "Pond Cast doesn't have that."
    settings = dict(_SETTINGS) or None
    if settings is None or (place in sg.PLACES and not settings.get(f"play_{place}", True)):
        return False, "Pond Cast isn't out right now."
    if settings.get("only_live", True) and not sg.live_now():
        return False, "The stream isn't live."
    return bits_event(key, name, boost, settings, time.monotonic())


def _heard(event: StreamEvent) -> None:
    heard(event)


EVENTS.listen(_heard)


def _help_line(settings: dict[str, Any]) -> str:
    word = "!" + _word(settings).lstrip("!")
    ways = []
    if settings.get("twitch_reward_id"):
        ways.append("Twitch channel points")
    if settings.get("kick_reward_id"):
        ways.append("Kick channel rewards")
    cost = _cast_cost(settings)
    ways.append(f"{word}" + (f" ({cost} Leaves)" if cost else ""))
    if int(settings.get("bits_per_cast", 100) or 0):
        ways.append(f"{settings.get('bits_per_cast', 100)} Bits")
    if int(settings.get("sub_casts", 1) or 0):
        ways.append("a sub")
    reel = "!" + _reel_word(settings)
    return (f"Fish by {', '.join(ways)}. When a big one bites, everyone else types {reel} to help land it. "
            f"!dex your Fishing Book, !fishtop size the biggest catches, !fishstats yours, !pond shop rods and bait.")


def command(message, settings: dict[str, Any], now: float) -> str | None:
    text = message.text.strip()
    low = " ".join(text.lower().split())
    word = _word(settings)
    key, name, place = sg.key_of(message), message.user or "Someone", message.platform
    mod = sg.is_mod(message)
    if low == word or low.startswith(word + " "):
        rest = text[len(word):].strip()
        if rest.lower().startswith("for ") and mod:
            other = rest[4:].strip().lstrip("@")
            if other:
                return POND.cast(f"{place}:{other.lower()}", other, place, now, settings, paid=True)
        if not _chat_may_cast(place, settings):
            sg.say(f"@{name} cast with the channel point reward.", settings, (place,))
            return "reward"
        bait = pg.find(rest, pg.BAIT) if rest else ""
        if rest and not bait:
            sg.say(f"@{name} no bait called {rest[:20]}. {_shop(settings)}", settings, (place,))
            return "nobait"
        if bait and not bag_of(key).get(bait):
            sg.say(f"@{name} no {pg.BAIT[bait][0]} in your bag: !pond buy {bait}.", settings, (place,))
            return "nobait"
        cost = _cast_cost(settings)
        if POND.waits.get(key, 0.0) > now or any(c["key"] == key for c in POND.line) or \
                (POND.now is not None and POND.now["key"] == key):
            return "waiting"
        if cost and not sg.spend(key, cost):
            sg.say(f"@{name} a cast costs {cost} Leaves.", settings, (place,))
            return "poor"
        done = POND.cast(key, name, place, now, settings, bait)
        if done != "cast" and cost:
            sg.reward(key, name, cost, settings, "Pond Cast refund")
        return done
    if low == "!" + _reel_word(settings):
        cast = POND.now
        if cast is not None and cast["key"] == key and cast.get("fight") is not None:
            return "own"  # the angler can't help: chat reels it in for them
        return "reel" if POND.reel(key, name, now) else "noreel"
    alias = {"!fishhelp": "help", "!dex": "book", "!fishdex": "book", "!fishbook": "book", "!fishtop": "top",
             "!fishstats": "stats"}
    first, _space, after = low.partition(" ")
    if first in alias:
        low = f"!pond {alias[first]} {after}".strip()
    if low != "!pond" and not low.startswith("!pond "):
        return None
    args = low.split()[1:]
    what = args[0] if args else "book"
    rest = " ".join(args[1:])
    if what == "help":
        sg.say(_help_line(settings), settings, (place,))
        return "help"
    if what == "top" and rest:
        sg.say(_size_board(rest, now, settings), settings, (place,))
        return "sizes"
    if what == "top":
        rows = BOARD.top(5)
        sg.say("This month: " + (", ".join(f"{i + 1}. {r['name']} {r['score']:,}" for i, r in enumerate(rows))
                                 or "nobody yet. Cast a line!"), settings, (place,))
        _STATE["show_top_until"] = now + 12
        return "top"
    if what == "stats":
        row = BOARD.rows.get(key)
        found = _book().found(key)
        try:
            from sprigcast import chat_bot

            leaves = chat_bot.points_of(key)
        except Exception:  # noqa: BLE001
            leaves = 0
        reeled = _log().helpers.get(key)
        biggest = max((_log().fish.get(key) or {}).items(), key=lambda ke: ke[1]["cm"], default=None)
        sg.say(f"@{name} {leaves:,} Leaves, {found} of {pg.FISH_COUNT} fish found"
               + (f", biggest {ROW_BY_ID[biggest[0]]['name']} {_size(biggest[1])}" if biggest and biggest[0] in ROW_BY_ID
                  else "")
               + (f", helped land {reeled['fish']} (+{reeled['leaves']:,})" if reeled else "")
               + (f", {row['score']:,} caught this month (#{BOARD.rank(key)})." if row else "."), settings, (place,))
        return "stats"
    if what == "book" and rest.startswith("@"):  # someone else's book
        other = _log().who(rest)
        if not other:
            sg.say(f"@{name} no book for {rest[:26]} yet.", settings, (place,))
            return "nobook"
        shown = _log().names[other]
        _open_book(other, shown, now, settings)
        sg.say(_book_line(other, shown).replace("your Fish Book", "Fish Book"), settings, (place,))
        return "book"
    if what == "book" and rest:  # one fish, with everything written down about it
        kind = pg.kind_of(pg.fish_of(rest))
        if not kind or ROW_BY_ID[kind]["curio"]:
            sg.say(f"@{name} no fish called {rest[:20]}.", settings, (place,))
            return "nofish"
        sg.say(_entry_line(name, kind, (_log().fish.get(key) or {}).get(kind)), settings, (place,))
        _open_book(key, name, now, settings, kind)
        return "entry"
    if what == "book":
        sg.say(_book_line(key, name), settings, (place,))
        _open_book(key, name, now, settings)
        return "book"
    if what == "best":
        best = BOARD.best.get(key)
        row = BOARD.rows.get(key)
        sg.say(f"@{name} best catch: {best['best'] if best else 0} Leaves."
               + (f" This month: {row['score']} Leaves, #{BOARD.rank(key)}." if row else ""), settings, (place,))
        return "best"
    if what == "shop":
        sg.say(_shop(settings), settings, (place,))
        return "shop"
    if what in ("bait", "bag"):
        sg.say(_bag_line(key, name, settings), settings, (place,))
        return "bag"
    if what == "buy" and rest:
        words = rest.split()
        count = int(words[-1]) if len(words) > 1 and words[-1].isdigit() else 1
        bait = pg.find(" ".join(words[:-1]) if len(words) > 1 and words[-1].isdigit() else rest, pg.BAIT)
        if bait and not pg.find(rest, pg.RODS):
            bought, text = buy_bait(key, name, bait, count, settings)
            sg.say(f"@{name} {text}", settings, (place,))
            return "bait" if bought else "poor"
    if what in ("buy", "rod"):
        rod = pg.find(rest, pg.RODS)
        gear = _gear()
        if not rod:
            sg.say(f"@{name} you hold the {pg.RODS[gear.rod(key)][0]}. {_shop(settings)}", settings, (place,))
            return "rods"
        if gear.owns(key, rod):
            gear.hold(key, rod)
            BOARD.save()
            sg.say(f"@{name} now fishing with the {pg.RODS[rod][0]}.", settings, (place,))
            return "hold"
        if what == "rod":
            sg.say(f"@{name} you don't have the {pg.RODS[rod][0]} yet: !pond buy {rod}.", settings, (place,))
            return "notyours"
        cost = pg.price(pg.RODS[rod][1], settings)
        if not sg.spend(key, cost):
            sg.say(f"@{name} the {pg.RODS[rod][0]} costs {cost} Leaves.", settings, (place,))
            return "poor"
        gear.give(key, rod)
        BOARD.save()
        sg.say(f"@{name} bought the {pg.RODS[rod][0]}! Rare fish bite more now.", settings, (place,))
        log.info("pond cast: a rod bought (%s)", rod)
        return "bought"
    if what in ("record", "records"):
        sg.say(_record_line(rest), settings, (place,))
        return "record"
    if what in ("spot", "season", "time", "weather"):
        weather = _STATE.get("weather", "clear")
        only = [ROW_BY_ID[f]["name"] for f in pg.pool(POND.spot, POND.season, POND.time, weather)
                if 0 < len(ROW_BY_ID[f]["weather"]) < len(pg.WEATHERS)]
        random.Random(f"{POND.spot}{POND.season}{POND.time}{weather}").shuffle(only)
        sg.say(f"Fishing at {pg.SPOTS[POND.spot]['name']}: {POND.season} {POND.time}, "
               f"{pg.WEATHER_NAMES.get(weather, weather)}. "
               + (f"Biting only in this weather: {', '.join(only[:4])}"
                  + (f" and {len(only) - 4} more. " if len(only) > 4 else ". ") if only else "")
               + "Fish change with the season, the weather and from day to night.", settings, (place,))
        return "spot"
    if what in ("when", "where", "find") and rest:
        fish = pg.fish_of(rest)
        if not fish:
            sg.say(f"@{name} no fish called {rest[:20]}.", settings, (place,))
            return "nofish"
        sg.say(_when_line(fish), settings, (place,))
        return "when"
    if what == "move" and mod:
        return "moved" if _move(settings, pg.spot_of(rest)) else "same"
    if what == "frenzy" and mod:
        start_frenzy(settings, now)
        return "frenzy"
    if what == "tournament" and mod:
        if rest in ("end", "stop"):
            end_tournament(settings)
            return "ended"
        minutes = float(rest) if rest.replace(".", "", 1).isdigit() else None
        return "started" if start_tournament(settings, now, minutes) else "running"
    return None


def start_frenzy(settings: dict[str, Any], now: float, seconds: float = FRENZY_S, by: str = "") -> None:
    seconds = int(seconds)
    _STATE["frenzy_until"] = now + seconds
    if settings.get("say_spot", True) or by:
        length = f"{seconds} seconds" if seconds < 120 else f"{seconds // 60} minutes"
        sg.say((f"{by} called a feeding frenzy! " if by else "Feeding frenzy! ")
               + f"For the next {length} bites come quick and rare fish bite twice as "
               f"often. {_help_line(settings).split('.')[0]}!", settings)


def _frenzy_clock(settings: dict[str, Any], now: float) -> None:
    every = float(settings.get("frenzy_every_min", 20) or 0) * 60 if settings.get("frenzy", True) else 0.0
    if every <= 0:
        _STATE["frenzy_at"] = None
        return
    if _STATE.get("frenzy_at") is None:
        _STATE["frenzy_at"] = now + every * random.uniform(0.6, 1.2)
    elif now >= _STATE["frenzy_at"]:
        _STATE["frenzy_at"] = now + every * random.uniform(0.7, 1.3)
        start_frenzy(settings, now)


def _weather_clock(settings: dict[str, Any], now: float) -> None:
    pick = str(settings.get("weather") or "auto")
    if pick in WEATHER:
        _STATE["weather"] = pick
        return
    if pick == "clear_only":
        _STATE["weather"] = "clear"
        return
    if _STATE.get("weather_at") is not None and now < _STATE["weather_at"]:
        if POND.season == "winter" and _STATE.get("weather") in ("rain", "storm"):
            _STATE["weather"] = "snow"
        return
    _STATE["weather_at"] = now + random.uniform(10, 25) * 60
    choices = (("clear", 5), ("snow", 3), ("fog", 2), ("wind", 2)) if POND.season == "winter" else \
        (("clear", 6), ("rain", 3), ("wind", 3), ("fog", 2), ("storm", 1))
    weather = random.choices([w for w, _k in choices], [k for _w, k in choices])[0]
    if weather != _STATE.get("weather", "clear") and _STATE.get("weather") is not None and settings.get("say_spot", True):
        sg.say(WEATHER_WORDS[weather], settings)
    _STATE["weather"] = weather


def _held(settings: dict[str, Any], now: float) -> None:
    """What a viewer set for the whole pond with Bits stays for its time, over the clocks: the weather, the night."""
    held = _STATE.get("weather_held")
    if held:
        if now < held[1]:
            _STATE["weather"] = held[0]
        else:
            _STATE["weather_held"] = None
            _STATE["weather_at"] = None  # the sky's own weather again, picked afresh
    if float(_STATE.get("night_until") or 0.0) > now:
        POND.time = "night"


# Bits for the whole pond (user 2026-12-26: "so no bits unless we can find a reasonable reason for bits", then picked
# these): each changes the pond for everyone watching, never one viewer's own odds or catch. The Twitch extension
# offers them as [id, label, Bits]; its Bits products are 25, 50, 100, 250 and 500. The list is fixed here: Twitch
# doesn't let a streamer or viewer write what Bits buy, sell a random prize, or sell an entry to a contest (the
# tournament a viewer starts is free for everyone and gives its caller no entry or head start).
BITS_FRENZY_S = 180
BITS_HOLD_S = 600  # a picked weather, night or spot stays this long
BITS_TOURNAMENT_MIN = 10
GIFT_BAIT = "bug"
GIFT_S = 600  # Bait for All: each viewer's next cast in this time goes out with a free Glow Bug
PRANK_S = {"splash": 4.0, "fish": 7.0}  # how long a prank shows
BITS_WEATHER = {"rain": "Rain Over The Pond", "fog": "Fog Over The Pond", "snow": "Snow Over The Pond",
                "storm": "A Storm Over The Pond"}
# Labels are shown by the extension as sent: Title Case, every word (the designer's rule for the panel), and short.
BITS = {"frenzy": ("Feeding Frenzy · 3 min", 100), "monster": ("Pond Monster", 250),
        "prank_splash": ("Splash The Screen", 50), "prank_fish": ("Giant Fish Swims By", 50),
        "bait_all": ("Bait For All", 100), "tournament": ("Start A Tournament · 10 min", 250),
        **{f"weather_{w}": (label, 50) for w, label in BITS_WEATHER.items()},
        "night": ("Starry Night", 50),
        **{f"move_{spot}": (f"Move To {row['name']}", 100) for spot, row in pg.SPOTS.items()}}


TOAST_S = 6.0  # how long the pond says who did what


def _toast(text: str, now: float) -> None:
    _STATE["toast"] = {"text": text, "at": now, "until": now + TOAST_S}
    POND.version += 1


def bits_event(key: str, name: str, boost: str, settings: dict[str, Any], now: float) -> tuple[bool, str]:
    """A viewer's Bits change the pond for everyone: (played, words for them). Not played (and so kept for them)
    while the same thing is already going. The pond says who did it (a few seconds, over the water)."""
    played, text = _bits_event(key, name, boost, settings, now)
    if played:
        log.info("pond cast: Bits for the whole pond (%s)", boost)
    return played, text


def _bits_event(key: str, name: str, boost: str, settings: dict[str, Any], now: float) -> tuple[bool, str]:
    name = name or "Someone"
    place = key.split(":", 1)[0] if ":" in key else "twitch"
    if boost == "frenzy":
        if _frenzy_left(now) > 0:
            return False, "A feeding frenzy is already on."
        start_frenzy(settings, now, BITS_FRENZY_S, name)
        _toast(f"{name} called a Feeding Frenzy!", now)
        return True, "Feeding frenzy! Fish bite fast for everyone."
    if boost.startswith("weather_") and boost[8:] in BITS_WEATHER:
        weather = boost[8:]
        if (_STATE.get("weather_held") or ("", 0.0))[1] > now:
            return False, "Someone just picked the weather."
        if weather in ("rain", "storm") and POND.season == "winter":
            weather = "snow"  # it doesn't rain on a frozen pond
        _STATE["weather_held"] = (weather, now + BITS_HOLD_S)
        _STATE["weather"] = weather
        sg.say(f"{name} changed the weather! {WEATHER_WORDS[weather]}", settings)
        _toast(f"{name} brought the {WEATHER_SHOWS[weather].lower()}!", now)
        return True, f"{pg.WEATHER_NAMES.get(weather, weather).capitalize()} over the pond for 10 minutes."
    if boost == "night":
        if float(_STATE.get("night_until") or 0.0) > now or POND.time == "night":
            return False, "It is night at the pond already."
        _STATE["night_until"] = now + BITS_HOLD_S
        POND.time = "night"
        _toast(f"{name} brought out the stars!", now)
        sg.say(f"{name} brought out the stars! Night falls over the pond for 10 minutes: the night fish are biting.",
               settings)
        return True, "Night falls over the pond for 10 minutes."
    if boost.startswith("move_") and boost[5:] in pg.SPOTS:
        spot = boost[5:]
        if spot == POND.spot:
            return False, f"The pond is at {pg.SPOTS[spot]['name']} already."
        if (_STATE.get("spot_held") or ("", 0.0))[1] > now:
            return False, "Someone just moved the pond."
        if POND.tournament is not None:
            return False, "The pond stays put during a tournament."
        POND.move(spot)
        _STATE["spot_held"] = (spot, now + BITS_HOLD_S)
        _toast(f"{name} moved the pond to {pg.SPOTS[spot]['name']}!", now)
        sg.say(f"{name} moved the pond to {pg.SPOTS[spot]['name']}: new fish to find! Type {_word(settings)}.", settings)
        return True, f"Everyone is at {pg.SPOTS[spot]['name']} for 10 minutes."
    if boost == "tournament":
        if POND.tournament is not None:
            return False, "A tournament is already on."
        sg.say(f"{name} started a tournament, free for everyone!", settings)
        start_tournament(settings, now, BITS_TOURNAMENT_MIN)
        _toast(f"{name} started a tournament!", now)
        return True, "The tournament is on: everyone can join for free."
    if boost == "bait_all":
        gift = _STATE.get("gift_bait")
        if gift and gift["until"] > now:
            return False, "Bait for All is already on."
        _STATE["gift_bait"] = {"bait": GIFT_BAIT, "until": now + GIFT_S, "had": set(), "by": name}
        _toast(f"{name} put out bait for all!", now)
        sg.say(f"{name} put out bait for all! For 10 minutes everyone's next cast goes out with a free "
               f"{pg.BAIT[GIFT_BAIT][0]}: rare fish bite more. Type {_word(settings)}!", settings)
        return True, f"Everyone's next cast has a free {pg.BAIT[GIFT_BAIT][0]}."
    if boost == "monster":
        if not POND.monster(name, place, now):
            return False, "A Pond Monster is already about."
        _toast(f"{name} woke the Pond Monster!", now)
        sg.say(f"{name} woke the Pond Monster! Get ready: when it bites, EVERYONE types !{_reel_word(settings)}.",
               settings)
        return True, "The Pond Monster is coming up!"
    if boost in ("prank_splash", "prank_fish"):
        if _no_pranks(settings):
            return False, "The pond isn't on screen right now."
        prank = _STATE.get("prank")
        if prank and prank["until"] > now and not prank.get("demo"):  # a real one takes a preview's place
            return False, "A prank is already showing."
        kind = boost[6:]
        _STATE["prank"] = {"kind": kind, "at": now, "until": now + PRANK_S[kind], "by": name}
        if kind == "fish":  # the biggest thing that swims here
            _STATE["prank"]["fish"] = pg.monster_of(POND.spot, POND.season, POND.time)["id"]
        POND.version += 1
        return True, "Splash!" if kind == "splash" else "Here it comes!"
    return False, "Pond Cast doesn't have that."


def _boost(settings: dict[str, Any], now: float) -> None:
    """How likely rare fish are and how quick bites come now: Rare Boost, a frenzy, the weather."""
    rare = max(0.0, float(settings.get("rare_boost", 100) or 0) / 100)
    boost = {"rare": rare, "epic": rare, "legendary": rare}
    quick = 1.0
    if _frenzy_left(now) > 0:
        quick *= 0.5
        for r in ("rare", "epic", "legendary"):
            boost[r] *= 2.0
    weather = _STATE.get("weather", "clear")
    if weather == "rain":
        quick *= 0.7
    elif weather == "fog":
        for r in ("rare", "epic"):
            boost[r] *= 1.3
    elif weather == "storm":
        boost["legendary"] *= 1.8
    elif weather == "snow":
        quick *= 1.3
    POND.boost, POND.quick, POND.weather = boost, quick, weather


def _own_catches(settings: dict[str, Any]) -> None:
    """The streamer's own catches from a picture folder: "Name.png", or "Name (rare).png" for its rarity."""
    import re
    from pathlib import Path

    folder = str(settings.get("own_folder") or "").strip()
    if folder == _STATE.get("own_from"):
        return
    _STATE["own_from"] = folder
    found = []
    _OWN.clear()
    if folder:
        try:
            files = sorted(p for p in Path(folder).expanduser().iterdir() if p.suffix.lower() in OWN_TYPES)[:200]
        except OSError:
            files = []
        for path in files:
            match = re.match(r"^(.*?)\s*\((junk|common|uncommon|rare|epic|legendary)\)\s*$", path.stem, re.I)
            name, rarity = (match.group(1), match.group(2).lower()) if match else (path.stem, "rare")
            name = " ".join(name.replace("_", " ").split())[:40] or "Mystery Catch"
            fish_id = "own-" + pg.pond_fish.slug(name)
            if fish_id in pg.ROW_BY_ID and fish_id not in _OWN:
                continue
            _OWN[fish_id] = str(path)
            found.append((fish_id, name, rarity))
    pg.set_own(found)
    if found:
        log.info("pond cast: %d own catches", len(found))


def _spot_clock(settings: dict[str, Any], now: float) -> None:
    held = _STATE.get("spot_held")
    if held:  # a viewer moved the pond (Bits): it stays there for its time, then the usual way again
        if now < held[1]:
            return
        _STATE["spot_held"] = None
        _STATE["spot_at"] = None
    pick = str(settings.get("spot") or "rotate")
    if pick in pg.SPOTS:
        _STATE["spot_at"] = None
        POND.move(pick)
        return
    every = max(1.0, float(settings.get("spot_minutes", 30) or 30)) * 60
    if _STATE.get("spot_at") is None:
        _STATE["spot_at"] = now + every
    elif now >= _STATE["spot_at"] and POND.now is None and POND.tournament is None:
        _STATE["spot_at"] = now + every
        _move(settings)


def _tournament_clock(settings: dict[str, Any], now: float) -> None:
    if POND.tournament is not None and POND.tournament.left(now) <= 0 and POND.now is None:
        end_tournament(settings)
    every = float(settings.get("auto_tournament_min", 0) or 0) * 60 if settings.get("auto_tournaments") else 0.0
    if every <= 0:
        _STATE["tourney_at"] = None
        return
    if _STATE.get("tourney_at") is None:
        _STATE["tourney_at"] = now + every
    elif now >= _STATE["tourney_at"] and POND.tournament is None:
        _STATE["tourney_at"] = now + every
        start_tournament(settings, now)


def tick(settings: dict[str, Any], now: float) -> None:
    if settings.get("only_live", True) and not sg.live_now():
        return
    _old_books()
    for message in READER.new(FEED, settings):
        daily_bait(sg.key_of(message), message.user or "Someone", settings, now)
        if message.text.startswith("!"):
            command(message, settings, now)
    daily_said(settings, now)
    _spot_clock(settings, now)
    _tournament_clock(settings, now)
    _season_clock(settings)
    _weather_clock(settings, now)
    _frenzy_clock(settings, now)
    _held(settings, now)
    _boost(settings, now)
    _later(now, settings)
    POND.next_cast(now, lambda cast: _send_out(cast, settings))
    done = POND.tick(now, settings)
    if done is None:
        if POND.now is None:  # the last cast just ended: the next in line goes out now, not a second later
            POND.next_cast(now, lambda cast: _send_out(cast, settings))
        return
    if showing.chat_only(settings) and "until" in done:
        done["until"] = now  # no catch card to look at: the next in line goes out at once
    if "caught" in done:
        _landed(done, settings)
    elif "lost" in done:
        _lost(done, settings)
    else:
        _hooked(done, settings)


def mend_saved(saved: dict[str, Any]) -> None:
    """Settings saved before the card pop-up: a Tournament Every above 0 meant a timer and a Feeding Frenzy Every of
    0 meant none (each is a switch now), and the prizes were one line of text (three boxes now)."""
    if "auto_tournaments" not in saved and int(saved.get("auto_tournament_min", 0) or 0) > 0:
        saved["auto_tournaments"] = True
    if "frenzy" not in saved and "frenzy_every_min" in saved and int(saved.get("frenzy_every_min") or 0) <= 0:
        saved["frenzy"] = False
    if "tournament_prizes" in saved and not any(k in saved for k in PRIZE_KEYS):
        old = pg.prizes_of(saved.pop("tournament_prizes"))
        for n, key in enumerate(PRIZE_KEYS):
            saved[key] = old[n] if n < len(old) else 0


def look_now(api) -> None:
    for leaf in (api.col.sources if api is not None else ()):
        if leaf.kind == KIND:
            mend_saved(leaf.settings)
            break
    settings = community.settings_of(api, KIND, PondCastSource.defaults)
    _SETTINGS.clear()
    if settings is None:
        READER.reset()
        return
    if showing.chat_only(settings):
        settings["say_catches"] = True  # chat is all there is
    _SETTINGS.update(settings)
    _rewards(settings)
    _own_catches(settings)
    tick(settings, time.monotonic())


def _rewards(settings: dict[str, Any]) -> None:
    """The channel point rewards the streamer picked for a cast (made in Tools > Rewards)."""
    if "twitch" not in REWARDS:
        REWARDS["twitch"] = community.OwnReward("Cast a Line", 300, "Cast a line in Pond Cast", key="pond_cast:cast")
    REWARDS["twitch"].ensure(picked=settings.get("twitch_reward_id"))
    kick = getattr(community, "KickReward", None)
    if kick is not None:
        if "kick" not in REWARDS:
            REWARDS["kick"] = kick("Cast a Line", 300, "Cast a line in Pond Cast", key="pond_cast:kick:cast")
        REWARDS["kick"].ensure(picked=settings.get("kick_reward_id"))


_TIMER = community.every(1000, look_now)


def skip(settings: dict[str, Any], now: float) -> None:
    POND.now = None
    POND.version += 1


def clear(settings: dict[str, Any], now: float) -> None:
    POND.line.clear()
    POND.version += 1


def pause(settings: dict[str, Any], now: float) -> None:
    POND.paused = True
    POND.version += 1


def resume(settings: dict[str, Any], now: float) -> None:
    POND.paused = False
    POND.version += 1


def move(settings: dict[str, Any], now: float) -> None:
    _move(settings)
    _STATE["spot_at"] = None


def tournament(settings: dict[str, Any], now: float) -> None:
    if POND.tournament is None:
        start_tournament(settings, now)
    else:
        end_tournament(settings)


def _answer() -> dict[str, Any]:
    cast = POND.now
    t = POND.tournament
    fight = (cast or {}).get("fight")
    fighting = fight is not None and "caught" not in cast and "lost" not in cast
    return {"paused": POND.paused, "waiting": len(POND.line), "month": BOARD.top(), "spot": POND.spot,
            "season": POND.season, "time": POND.time,
            "casting": cast["name"] if cast else "", "caught": (cast or {}).get("caught", {}).get("name", ""),
            "lost": (cast or {}).get("lost", ""), "weather": _STATE.get("weather", "clear"),
            "frenzy": _frenzy_left(time.monotonic()) > 0,
            "fight": None if not fighting else {"reels": fight.reels, "need": fight.need, "helpers": len(fight.helpers),
                                                "secondsLeft": int(max(0.0, fight.until - time.monotonic()) + 0.999)},
            "tournament": None if t is None else {"secondsLeft": round(t.left(time.monotonic())), "score": t.score,
                                                  "top": [{"name": r["name"], "points": r["points"]}
                                                          for _k, r in t.standings()[:5]]}}


def _book_answer(data: dict[str, Any]) -> dict[str, Any]:
    log_ = _log()
    what = str(data.get("what") or "").lower().strip()
    pick = pg.TYPE_WORDS.get(what) or pg.kind_of(pg.fish_of(what)) if what else ""
    key = log_.who(str(data.get("viewer") or ""))

    def board(by: str) -> list[dict]:
        return [{k: r[k] for k in ("name", "fish", "cm", "kg")} for r in log_.biggest(pick, by, 10)]

    return {"viewer": log_.names.get(key, ""), "found": _book().found(key), "of": pg.FISH_COUNT,
            "dex": pg.dex_of(log_.fish.get(key) or {}),
            "fish": [{"id": k, "number": pg.DEX.get(k, 0), "name": ROW_BY_ID[k]["name"], "rarity": ROW_BY_ID[k]["rarity"],
                      "type": pg.type_of(k), "grade": pg.grade(k, e.get("cm", 0)), **pg.facts_of(k), **e}
                     for k, e in log_.pages(key)],
            "longest": board("cm"), "heaviest": board("kg"),
            "helpers": [dict(r) for r in log_.top_helpers(10)]}


def _act(fn):
    def run(api, data):
        fn(sg.need(api, KIND, "Pond Cast", PondCastSource.defaults), time.monotonic())
        return _answer()
    return run


ACTIONS = {"pondcast.skip": ("Pond Cast: end the cast on the pond now.", skip, "Skip this cast"),
           "pondcast.clear": ("Pond Cast: empty the line of waiting casts.", clear, "Empty the line"),
           "pondcast.pause": ("Pond Cast: pause the pond.", pause, "Pause"),
           "pondcast.resume": ("Pond Cast: carry on after a pause.", resume, "Carry on"),
           "pondcast.move": ("Pond Cast: move to the next fishing spot.", move, "Next spot"),
           "pondcast.tournament": ("Pond Cast: start a tournament, or end the one on now.", tournament,
                                   "Start or end a tournament")}
register_action("pondcast.get", "Pond Cast: who's casting, the line, the spot, the tournament and this month's board.",
                {}, lambda api, data: (sg.need(api, KIND, "Pond Cast", PondCastSource.defaults), _answer())[1])
register_action("pondcast.book", "Pond Cast: a viewer's Fishing Book, and the size boards.",
                {"viewer": "?the viewer's name (left out: only the boards).",
                 "what": "?a type (shark, ray, crustacean, shellfish, squid, fish) or a fish's name, for the boards."},
                lambda api, data: _book_answer(data))
register_action("pondcast.skip", ACTIONS["pondcast.skip"][0], {}, _act(skip))
register_action("pondcast.clear", ACTIONS["pondcast.clear"][0], {}, _act(clear))
register_action("pondcast.pause", ACTIONS["pondcast.pause"][0], {}, _act(pause))
register_action("pondcast.resume", ACTIONS["pondcast.resume"][0], {}, _act(resume))
register_action("pondcast.move", ACTIONS["pondcast.move"][0], {}, _act(move))
register_action("pondcast.tournament", ACTIONS["pondcast.tournament"][0], {}, _act(tournament))


# The card -------------------------------------------------------------------------------------------------------

FPS = 30  # new pictures a second while something moves on the pond (Light plug-in motion: fewer); none when quiet
FADE_S = 0.4  # a catch card fades out over its last moments
ROW_S, ROWS_SMALL = 2.0, 8  # the small card: seconds on each fish of a book or board, and the most it shows
IDLE_LINE_S, JUMP_EVERY_S, JUMP_S = 8.0, 24.0, 1.5  # a quiet pond: its sign's lines, and a fish that jumps
SOUND_TOP = 0.67  # at 100% a catch peaks near -4.5 dB, as Word Bloom's sounds do, and a jumping fish near -8 dB:
# a pond just added played at -1 dB before the streamer had set anything (a tester's report)
SOUND_REST_S = 120.0  # this long with nothing heard, and the sounds made are let go
HIDE_AFTER_S = 8.0  # Hide When Quiet: the card goes this long after the last cast


def _step(seconds: float) -> float:
    """A time rounded to the frame it falls in: the same frame for the same moment, so nothing is drawn twice."""
    from sprigcast.core import motion

    rate = motion.fps(FPS)
    return round(math.floor(seconds * rate) / rate, 3)


def _small(settings: dict[str, Any]) -> bool:
    return settings.get("card_size") == "small"


def _box(settings: dict[str, Any]) -> tuple[int, int]:
    return (SMALL_W, SMALL_H) if _small(settings) else (W, H)


# Preview (Dew, build 6: "a streamer can't see a catch, a fight or a Bits event before going live") ----------------
# A made-up cast played on the card: it is never in POND.now, so nothing is said in chat, paid, saved or scored.

PREVIEWS = (("twitch:catch", "A Catch"), ("twitch:fight", "A Big Fish Fight"), ("twitch:bits", "A Bits Event"))
DEMO_NAME, DEMO_WAIT_S, DEMO_FIGHT_S, DEMO_SHOW_S = "Moplet", 2.5, 6.0, 6.0
DEMO_CATCH = {"id": "rainbow-trout", "name": "Rainbow Trout", "rarity": "uncommon", "size": 1.2, "leaves": 17,
              "cm": 51, "kg": 1.6, "stars": 2}
DEMO_BIG = {"id": "tiger-muskie", "name": "Tiger Muskie", "rarity": "epic", "size": 1.6, "leaves": 180,
            "cm": 118, "kg": 14.2, "stars": 3}


class _DemoFight:
    """A fight that wins itself: the bar fills as three made-up helpers reel."""

    need, helpers = 12, ("Budling", "Hootlet", "Kettlekit")
    shares = tuple((name, "twitch", 30) for name in helpers)

    def __init__(self, now: float):
        self.start, self.until = now, now + DEMO_FIGHT_S + 4.0

    def progress(self, now: float) -> float:
        return max(0.0, min(float(self.need), self.need * (now - self.start) / DEMO_FIGHT_S))


def preview(kind: str, now: float) -> bool:
    """Play a made-up catch, fight or Bits event on the card. False while a real cast or another preview is on."""
    if kind == "bits":
        prank = _STATE.get("prank")
        if prank and prank["until"] > now:
            return False
        _STATE["prank"] = {"kind": "fish", "at": now, "until": now + PRANK_S["fish"], "by": DEMO_NAME, "demo": True,
                           "fish": pg.monster_of(POND.spot, POND.season, POND.time)["id"]}
        POND.version += 1
        return True
    if kind not in ("catch", "fight") or POND.now is not None or _STATE.get("demo") is not None:
        return False
    _STATE["demo"] = _made_up(kind, now)
    POND.version += 1
    return True


def _demo(now: float) -> dict[str, Any] | None:
    """The made-up cast as it stands at `now` (the same dict all through, as a real cast is), None once it is over
    or a real cast has started."""
    cast = _STATE.get("demo")
    if cast is None:
        return None
    if POND.now is not None or now > cast.get("until", now):
        _STATE["demo"] = None
        return None
    return _play_on(cast, now)


def _made_up(kind: str, now: float) -> dict[str, Any]:
    return {"kind": kind, "demo": True, "name": DEMO_NAME, "place": "twitch", "key": "", "rod": "willow",
            "bait": "honey", "start": now, "bite_at": now + pg.CAST_S + DEMO_WAIT_S}


def _play_on(cast: dict[str, Any], now: float) -> dict[str, Any]:
    """A made-up cast brought on to `now`: its bite, its fight and its catch, each when its moment comes."""
    bite = cast["bite_at"]
    if cast["kind"] == "catch":
        if now >= bite and "caught" not in cast:
            cast.update(caught=dict(DEMO_CATCH), landed_at=bite, new=True, total=1240,
                        until=bite + pg.LEAP_S + DEMO_SHOW_S)
    elif now >= bite + DEMO_FIGHT_S and "caught" not in cast:
        cast.update(caught=dict(DEMO_BIG), landed_at=bite + DEMO_FIGHT_S, new=True, total=1240,
                    helped=_DemoFight.shares, until=bite + DEMO_FIGHT_S + DEMO_SHOW_S)
    elif now >= bite and "fight" not in cast:
        cast.update(hooked=dict(DEMO_BIG), hooked_at=bite, fight=_DemoFight(bite))
    return cast


def preview_view(kind: str) -> dict[str, Any]:
    """One still of a preview, for the settings pop-up's picture."""
    out = sample_view()
    if kind == "fight":
        out.pop("caught", None)
        out.update(phase="fight", at=2.0, fight=(7.0, _DemoFight.need, 9, 3, DEMO_BIG["rarity"]))
    elif kind == "bits":
        out.pop("caught", None)
        out.update(phase="idle", line=[], waiting=0,
                   prank=("fish", 3.0, DEMO_NAME, pg.monster_of(out["spot"], out["season"], out["time"])["id"]))
    return out


def view(now: float, small: bool = False) -> dict[str, Any]:
    """What the card shows at `now`: the parts that change only when something happens, and the moving parts as
    a phase ("idle", "cast", "wait", "bite", "fight", "leap", "lost") and how far into it (seconds, to the frame)."""
    cast = _demo(now) or POND.now  # (a real cast ends a preview for good)
    t = POND.tournament
    out: dict[str, Any] = {"paused": POND.paused, "line": [c["name"] for c in POND.line[:4]], "spot": POND.spot,
                           "season": POND.season, "time": POND.time, "waiting": len(POND.line),
                           "weather": _STATE.get("weather", "clear"), "frenzy": _frenzy_left(now) > 0,
                           "top": [(r["name"], r["score"]) for r in BOARD.top(3)], "phase": "idle"}
    if t is not None:
        out["tourney"] = (int(t.left(now) + 0.999), t.score,
                          tuple((r["name"], pg.points_text(r["points"], t.score)) for _k, r in t.standings()[:3]))
    if out["weather"] != "clear" and not POND.paused:
        out["clock"] = round(math.floor((now % 600) * 12) / 12, 3)  # rain, snow and fog drift while it waits too
    if out["frenzy"]:
        out["frenzy_left"] = int(_frenzy_left(now) + 0.999)
    gift = _STATE.get("gift_bait")
    if gift and gift["until"] > now:
        out["gift"] = (pg.BAIT[gift["bait"]][0], int((gift["until"] - now) / 60) + 1)
    toast = _STATE.get("toast")
    if toast and toast["until"] > now and not small:
        out["toast"] = (toast["text"], _step(now - toast["at"]), round(toast["until"] - toast["at"], 2))
    prank = _STATE.get("prank")
    if prank and prank["until"] > now and not small:  # a splash over the pond, or a giant fish swimming by
        out["prank"] = (prank["kind"], _step(now - prank["at"]), prank["by"], prank.get("fish", ""))
    sheet = _STATE.get("sheet")
    if sheet is not None and not POND.paused and (cast is None or not ({"caught", "lost", "fight"} & set(cast))):
        opened = sheet.setdefault("open", now)  # it waits for a catch or a fight to finish first
        turns = max(1, math.ceil(len(sheet["rows"]) / BOOK_PAGE)) if sheet["kind"] == "book" else 1
        long = turns * PAGE_S if sheet["kind"] == "book" else BOARD_S
        if small:  # the small card shows a book or board one fish at a time
            long = ROW_S * max(1, min(ROWS_SMALL, len(sheet["rows"])))
        if now - opened >= long:
            _STATE["sheet"] = None
        elif small:
            row = int((now - opened) / ROW_S)
            out["sheet"] = {**{k: v for k, v in sheet.items() if k not in ("open", "asked")},
                            "rows": sheet["rows"][row:row + 1], "row": row + 1}
        else:
            turn = min(turns - 1, int((now - opened) / PAGE_S))
            rows = sheet["rows"][turn * BOOK_PAGE:(turn + 1) * BOOK_PAGE] if sheet["kind"] == "book" else sheet["rows"]
            out["sheet"] = {**{k: v for k, v in sheet.items() if k not in ("open", "asked")}, "rows": rows,
                            "turn": turn + 1, "turns": turns}
    elif sheet is not None and "open" in sheet:
        _STATE["sheet"] = None  # a bite shut it
    if cast is None:
        if not POND.paused:  # a quiet pond stays alive, cheaply: its sign changes
            out["idle"] = int(now // IDLE_LINE_S)  # every few seconds, and now and then a fish jumps (drawn only then)
            if now % JUMP_EVERY_S < JUMP_S:
                out["jump"] = (int(now // JUMP_EVERY_S), _step(now % JUMP_EVERY_S))
        return out
    return _cast_view(cast, now, out)


def _cast_view(cast: dict[str, Any], now: float, out: dict[str, Any]) -> dict[str, Any]:
    """The cast's own part of view(): who, the phase and how far into it."""
    out.update(name=cast["name"], place=cast["place"], rod=cast.get("rod", "twig"), bait=cast.get("bait", ""),
               angler=angler_of(str(cast.get("key") or "")))
    if cast.get("demo"):
        out.pop("angler")  # a preview shows the critter that ships with the pond, never an empty dock
    if cast.get("monster"):
        out.update(name="The chat", monster=str(cast.get("by") or "Someone"))
    start = cast.get("start", now)
    out["clock"] = _step(now % 600)
    fight = cast.get("fight")
    if "lost" in cast:
        out.update(phase="lost", at=_step(now - cast.get("lost_at", now)),
                   lost=(cast["lost"], cast["hooked"]["name"], cast["hooked"]["rarity"]))
        out["left"] = _step(max(0.0, cast.get("until", now) - now))
    elif "caught" in cast:
        show = cast.get("landed_at", now) + (0.0 if fight is not None else pg.LEAP_S)
        if now < show:
            out.update(phase="bite", at=_step(now - cast.get("landed_at", now)))
        else:
            out.update(phase="leap", at=_step(now - show), caught=cast["caught"], new=cast.get("new", False),
                       fought=fight is not None,
                       record=cast.get("record", False), page=cast.get("page", ""), total=cast.get("total"),
                       helped=tuple(cast.get("helped") or ()))
            out["left"] = _step(max(0.0, cast.get("until", now) - now))
    elif fight is not None:
        out.update(phase="fight", at=_step(now - cast.get("hooked_at", now)),
                   fight=(round(fight.progress(now), 2), fight.need, int(max(0.0, fight.until - now) + 0.999),
                          len(fight.helpers), cast["hooked"]["rarity"]))
    elif now - start < pg.CAST_S:
        out.update(phase="cast", at=_step(now - start))
    else:
        out.update(phase="wait", at=_step(now - start - pg.CAST_S),
                   bite_in=round(cast.get("bite_at", now) - now, 3))
    return out


# Sound: what should be heard right now, each thing once (user 2026-12-24 "did u add sound effects") -----------------

_HEARD: dict[Any, dict[str, Any]] = {}  # where it's heard (Source.heard_on) -> {"cast", "done", "prank"} given there
JINGLES = {"junk": "", "common": "catch", "uncommon": "catch", "treasure": "rare", "rare": "rare", "epic": "rare",
           "legendary": "legend"}
REEL_EVERY_S = 0.5  # the reel's clicks are half a second long and follow one another through a fight


def sound_cues(now: float, lively: bool = True, where: Any = None) -> list[tuple[str, float]]:
    """The sounds that start at `now`, as (name in pond_sounds, how loud): the cast and the lure landing, nibbles,
    the bite, the reel through a fight, the splash and jingle of a catch, a snap or a miss, and a fish jumping on a
    quiet pond. Each is given once for each `where` (Source.heard_on), so a pond on both canvases isn't twice as loud;
    one whose moment has passed (the card was added mid-cast) is never played late."""
    cast = _demo(now) or POND.now  # (a real cast ends a preview for good)
    given = _HEARD.setdefault(where, {"cast": None, "done": set(), "prank": None})
    done: set = given["done"]
    out: list[tuple[str, float]] = []

    def once(key, name: str, gain: float = 1.0) -> None:
        if name and key not in done:
            done.add(key)
            out.append((name, gain))

    prank = _STATE.get("prank")
    if prank and now - prank["at"] < 0.5 and given["prank"] is not prank:  # a splash, or the giant fish's wake
        given["prank"] = prank
        out.append(("splash", 1.0 if prank["kind"] == "splash" else 0.6))
    if cast is None:
        if given["cast"] is not None or len(done) > 32:
            done.clear()
            given["cast"] = None
        frozen = POND.season == "winter" and POND.spot != "cove"
        if lively and not POND.paused and not frozen and now % JUMP_EVERY_S < 0.3:
            once(("jump", int(now // JUMP_EVERY_S)), "jump", 0.55)
        return out
    if given["cast"] is not cast:
        done.clear()
        given["cast"] = cast
    _cast_cues(cast, now, once)
    return out


def _cast_cues(cast: dict[str, Any], now: float, once) -> None:
    """A cast's own part of sound_cues(): once(key, sound, loudness) for each sound whose moment is `now`."""
    start = float(cast.get("start", now))
    fight = cast.get("fight")
    waiting = fight is None and "caught" not in cast and "lost" not in cast
    if waiting and now - start < 0.4:
        once("cast", "cast")
    if waiting and 0.0 <= now - start - pg.CAST_S < 0.4:
        once("plop", "plop")
    if "lost" in cast:
        if now - float(cast.get("lost_at", now)) < 0.5:
            once("lost", "snap" if cast["lost"] == "snapped" else "away")
    elif "caught" in cast:
        landed = float(cast.get("landed_at", now))
        if fight is None and now - landed < 0.5:
            once("bite", "bite")
        show = landed + (0.0 if fight is not None else pg.LEAP_S)
        if 0.0 <= now - show < 0.5:
            rarity = cast["caught"].get("rarity", "common")
            once("out", "thud" if rarity == "junk" else "splash")
        if 0.25 <= now - show < 0.9:  # the jingle a beat after the splash, as its card pops
            once("jingle", JINGLES.get(cast["caught"].get("rarity", "common"), "catch"))
    elif fight is not None:
        since = now - float(cast.get("hooked_at", now))
        if since < 0.5:
            once("bite", "bite")
        if since >= 0.4:
            once(("reel", int((since - 0.4) / REEL_EVERY_S)), "reel", 0.3 + 0.25 * tug(now % 600))  # under the rest, louder as the fish pulls
    elif now - start >= pg.CAST_S:
        left = float(cast.get("bite_at", now + 9.0)) - now
        for n in (1.6, 0.7):
            if n - 0.3 < left <= n:
                once(("nibble", n), "nibble", 0.8)


class Film:
    """A preview played in the settings pop-up's own Preview (user 2026-12-28 "doesnt show the actual preview properly
    or does it make any sounds"): moving pictures and the sound that goes with them. It touches nothing of the real
    pond, so it plays the same with the pond busy, paused or not on a bloom at all."""

    def __init__(self, kind: str, settings: dict[str, Any]):
        self.kind, self.settings = kind, settings
        lasts = {"catch": pg.CAST_S + DEMO_WAIT_S + pg.LEAP_S + DEMO_SHOW_S,
                 "fight": pg.CAST_S + DEMO_WAIT_S + DEMO_FIGHT_S + DEMO_SHOW_S}
        self.seconds = lasts.get(kind, PRANK_S["fish"])
        self._cast = _made_up(kind, 0.0)
        self._rest = sample_view()
        for key in ("caught", "at", "left", "clock", "new"):
            self._rest.pop(key, None)

    def view(self, t: float) -> dict[str, Any]:
        out = {**self._rest, "phase": "idle"}
        if self.kind == "bits":
            fish = pg.monster_of(out["spot"], out["season"], out["time"])["id"]
            return {**out, "idle": 0, "prank": ("fish", _step(t), DEMO_NAME, fish)}
        if t < self._cast["start"]:
            return out
        if t < self._cast.get("landed_at", 0.0) or t < self._cast.get("hooked_at", 0.0):  # played again from its start
            self._cast = _made_up(self.kind, 0.0)
        return _cast_view(_play_on(self._cast, t), t, out)

    def picture(self, t: float, detail: float = 0.5):
        return paint(self.view(max(0.0, min(t, self.seconds))), self.settings, detail)

    def sound(self) -> np.ndarray | None:
        """The whole of it, 48 kHz stereo, as loud as the pond's own Sound Level makes it. None with Sounds off."""
        if not self.settings.get("sound", True):
            return None
        out = np.zeros((int(self.seconds * pond_sounds.RATE), 2), dtype=np.float32)
        done: set = set()

        def put(t: float, name: str, gain: float) -> None:
            part = pond_sounds.sfx(name)[:max(0, len(out) - int(t * pond_sounds.RATE))]
            out[int(t * pond_sounds.RATE):][:len(part)] += part * gain

        if self.kind == "bits":
            put(0.0, "splash", 0.6)  # the giant fish's wake
            return _loudness(out, self.settings)
        cast = _made_up(self.kind, 0.0)
        for step in range(int(self.seconds * 100)):
            t = step / 100

            def once(key, name: str, gain: float = 1.0, t: float = t) -> None:
                if name and key not in done:
                    done.add(key)
                    put(t, name, gain)

            _cast_cues(_play_on(cast, t), t, once)
        return _loudness(out, self.settings)


def _loudness(block: np.ndarray, settings: dict[str, Any]) -> np.ndarray:
    """Sounds added up, at the pond's Sound Level: never breaking up when they pile on."""
    level = max(0, min(200, int(settings.get("sound_level", 100) or 0))) / 100
    out = np.tanh(block * (1.2 * level)) / np.tanh(1.2)
    return np.clip(out * SOUND_TOP, -1.0, 1.0).astype(np.float32)


SCENE = (28.0, 108.0, 712.0, 484.0)  # where the pond is drawn on the card
EYE, LOOK_AT, FOV = (0.0, 31.0, -60.0), (0.0, 0.0, -4.0), 36.0
POND_A, POND_B = 30.0, 19.0  # the pond's half-widths across and away
BOBBER = (5.0, 0.0, 1.0)
DOCK_X, DOCK_END = -11.0, -8.0
ROD_TIP = (-4.0, 9.5, -2.5)
# How a pond looks is built from three parts: the spot (what stands round it), the season (colours, ice, blossom,
# falling leaves) and the time of day (sky, light, lanterns lit, fireflies). 4 x 4 x 2 looks, one drawn at a time.
SPOT_PARTS: dict[str, dict[str, Any]] = {
    "garden": {"pads": 6, "reeds": 5, "flowers": 40, "willows": False, "lanterns": False, "firs": 0.5},
    "marsh": {"pads": 9, "reeds": 9, "flowers": 26, "willows": True, "lanterns": False, "firs": 0.5, "warm": True},
    "lantern": {"pads": 5, "reeds": 3, "flowers": 14, "willows": False, "lanterns": True, "firs": 0.5},
    "pine": {"pads": 0, "reeds": 2, "flowers": 12, "willows": False, "lanterns": False, "firs": 1.0},
    # the sea: a beach and a pier, open water out to the sky, palms, shells on the sand; it never freezes
    "cove": {"pads": 0, "reeds": 0, "flowers": 0, "willows": False, "lanterns": False, "firs": 0.0, "sea": True},
}
SEASON_LOOKS: dict[str, dict[str, Any]] = {
    "spring": {"sky": ("#8fd0f0", "#f2f8e4"), "fog": (220, 238, 228), "hills": (130, 186, 120), "grass": (118, 186, 92),
               "sand": (218, 200, 156), "bed": (150, 140, 104), "fir": (74, 148, 84),
               "crowns": ((246, 184, 206), (250, 214, 226), (236, 160, 190)),
               "flowers": ("#f5a3b8", "#ffffff", "#f2d16b", "#b18cf2"), "float": (250, 200, 220),
               "water": ((156, 214, 230, 215), (60, 150, 178, 200), (30, 98, 130, 205))},
    "summer": {"sky": ("#7cc4e8", "#e6f4dc"), "fog": (214, 236, 222), "hills": (110, 170, 112), "grass": (98, 170, 86),
               "sand": (214, 196, 150), "bed": (150, 140, 104), "fir": (74, 148, 84),
               "crowns": ((96, 168, 88), (84, 156, 80), (110, 176, 92)),
               "flowers": ("#8fd16a", "#6bc5f2", "#b18cf2", "#f2b84b", "#ff8f7a"), "float": None,
               "water": ((150, 214, 226, 215), (52, 150, 178, 200), (26, 96, 130, 205))},
    "fall": {"sky": ("#9cc2de", "#f4e2c4"), "fog": (236, 222, 200), "hills": (176, 136, 76), "grass": (150, 152, 82),
             "sand": (206, 180, 132), "bed": (130, 116, 86), "fir": (66, 118, 80),
             "crowns": ((226, 120, 50), (240, 180, 60), (190, 70, 50), (214, 150, 60)),
             "flowers": ("#f2a65b", "#e06a5a"), "float": (226, 120, 50),
             "water": ((170, 200, 200, 215), (66, 128, 140, 205), (34, 84, 100, 210))},
    "winter": {"sky": ("#a9c7e6", "#eef4fa"), "fog": (226, 236, 246), "hills": (226, 234, 242),
               "grass": (236, 242, 248), "sand": (220, 230, 240), "bed": (150, 170, 190), "fir": (70, 112, 100),
               "crowns": ((150, 130, 110), (140, 120, 100)), "flowers": (), "float": None,
               "water": ((226, 242, 252, 240), (196, 226, 244, 236), (172, 208, 234, 236))},
}
NIGHT_SKY, NIGHT_FOG = ("#0d1430", "#2a3466"), (34, 42, 78)


def _dim(color, night: bool, k=(0.36, 0.42, 0.62)):
    """A colour under the night sky (bluer and darker)."""
    if not night:
        return color
    return tuple(int(c * f) for c, f in zip(color[:3], k)) + tuple(color[3:])


def look_of(spot: str, season: str, time: str) -> dict[str, Any]:
    parts = SPOT_PARTS.get(spot, SPOT_PARTS["garden"])
    base = SEASON_LOOKS.get(season, SEASON_LOOKS["summer"])
    night = time == "night"
    look = {**parts, **base, "night": night, "winter": season == "winter", "season": season, "spot": spot}
    water = base["water"]
    if spot == "marsh" and season != "winter":
        look.update(grass=(112, 140, 70), hills=(130, 120, 80), sand=(178, 150, 104), bed=(110, 96, 64))
        water = ((255, 196, 130, 220), (196, 140, 96, 210), (92, 84, 70, 215)) if not night else water
        if not night:
            look.update(sky=("#f08a5d", "#ffd9a0"), fog=(240, 196, 150), fog_at=(55.0, 190.0))
    elif spot == "pine" and season != "winter":
        water = ((120, 190, 220, 220), (40, 110, 160, 210), (20, 70, 110, 215))
    elif spot == "lantern" and season != "winter":
        water = ((130, 200, 214, 215), (40, 128, 150, 205), (20, 80, 104, 210))
    elif look.get("sea"):  # warm sand all round and clear sea; in winter a grey sea, still open water
        cold = season == "winter"
        look.update(winter=False, grass=(222, 206, 160) if not cold else (200, 196, 180),
                    sand=(236, 222, 180) if not cold else (210, 206, 192), bed=(120, 196, 190) if not cold else (110, 150, 160),
                    hills=(214, 196, 150), crowns=((80, 160, 90), (96, 172, 96), (70, 150, 84)), flowers=(), float=None)
        water = ((150, 226, 230, 215), (40, 170, 192, 205), (16, 100, 146, 210)) if not cold else \
            ((164, 196, 210, 220), (74, 122, 150, 212), (34, 72, 102, 218))
        if cold:
            look.update(sky=("#9fb4c6", "#e2eaf0"), fog=(214, 224, 232))
    snowy = (0.5, 0.56, 0.74)  # snow under the moon stays pale
    for name in ("hills", "grass", "sand", "bed", "fir"):
        look[name] = _dim(look[name], night, snowy if look["winter"] and name != "fir" else (0.36, 0.42, 0.62))
    look["crowns"] = tuple(_dim(c, night) for c in look["crowns"])
    if night:
        look.update(sky=NIGHT_SKY, fog=NIGHT_FOG, ambient=0.42, sun=(0.2, 0.7, -0.5), edge=(170, 190, 255, 120))
        water = ((60, 80, 130, 220), (22, 40, 86, 215), (12, 22, 54, 220)) if not look["winter"] else \
            ((120, 140, 186, 240), (96, 118, 168, 236), (80, 100, 150, 236))
    else:
        look.update(ambient=0.68 if season == "winter" else 0.6, sun=(0.6, 0.5, 0.4) if look.get("warm") else
                    (-0.35, 0.86, -0.36), edge=(255, 255, 255, 200) if season == "winter" else (235, 250, 250, 150))
    look["water"] = water
    look["fireflies"] = night and not look.get("sea") and (season in ("spring", "summer") or
                                                           (spot == "lantern" and season != "winter"))
    look["sunset"] = bool(look.get("warm")) and not night and season != "winter"
    return look


_SCENES: dict[tuple, Any] = getattr(painted, "Kept", dict)()  # (detail, spot, season, time) -> the pond's picture (drawn once: it never changes)


# A cast is shown from three places (user 2026-12-24: "third person view and a close up at the lure in the water"): from
# behind the angler as the line goes out, low over the water at the float while it waits and bites, and the whole pond
# for the fight and the catch. The same numbers as VIEWS in tools/fish_art/pond_scenes.py, which renders each pond from
# there; a pond without those pictures keeps the whole-pond view throughout.
VIEWS = {"": (EYE, LOOK_AT, FOV), "behind": ((-17.0, 10.0, -31.0), (1.0, -3.5, 3.0), 38.0),
         "close": ((1.2, 1.5, -8.5), (5.0, 0.5, 1.0), 26.0), "fight": ((-15.5, 6.0, -21.5), (0.0, -2.5, -1.0), 40.0)}
ANGLER_AT = (DOCK_X + 0.3, 1.25, DOCK_END - 2.2)  # where the angler stands on the dock
# From SprigCast, not from beside this file: adding a plugin copies only its .py, so its pictures were never found
def angler_art() -> Path:
    return art_packs.folder("pond_cast/angler")
ANGLER_FOOT, ANGLER_TALL, ANGLER_PX = (138 / 286, 310 / 314), 314, 150 / 2.3  # its feet in the picture; dots a game unit
ANGLER_HAND = (0.62, 1.55)  # where it holds the rod, in front of its body: game units right of and above its feet
# The rod's tip with nothing on the line, per view: seen close from behind, the angler holds it lower and further out.
ROD_TIPS = {"fight": (ANGLER_AT[0] + 5.2, 6.4, ANGLER_AT[2] + 3.0)}
LURES = plugin_store.STORE_DIR / "assets" / "pond_cast" / "lures"
LURE_TIE, LURE_MIDDLE, LURE_MOUTH = (0.116, 0.375), (0.5, 0.47), (0.2, 0.47)  # shares of the lure's picture
LURE_LONG = 3.4  # game units, nose ring to tail hook, on the whole pond (sign-sized, like the old float)
ROD_LURES = {"twig": "perch", "bamboo": "shad", "willow": "fire", "moon": "night"}  # each rod comes with its own
_ANGLERS: dict[tuple, Any] = getattr(painted, "Kept", dict)()
_LURES: dict[str, Any] = {}
_NO_VIEW: set[tuple] = set()


def _camera(view: str = ""):
    from sprigcast.core import lowpoly

    return lowpoly.Camera(*VIEWS.get(view, VIEWS[""]), SCENE)


def view_of(phase: str) -> str:
    return {"cast": "behind", "wait": "close", "bite": "close", "fight": "fight"}.get(phase, "")


def _view_picture(detail: float, spot: str, season: str, time: str, view: str):
    """A pond seen from behind the angler or close at the lure, or None when that picture isn't there."""
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QImage

    key = (detail, spot, season, time, view)
    kept = _SCENES.get(key)
    if kept is not None:
        return kept
    if key[1:] in _NO_VIEW:
        return None
    image = QImage(str(ponds_art() / f"{spot}-{season}-{time}-{view}.webp"))
    if image.isNull():
        _NO_VIEW.add(key[1:])
        return None
    _x, _y, w, h = SCENE
    image = image.scaled(max(1, round(w * detail)), max(1, round(h * detail)), Qt.AspectRatioMode.IgnoreAspectRatio,
                         Qt.TransformationMode.SmoothTransformation)
    return _keep_scene(key, image.convertToFormat(QImage.Format.Format_ARGB32_Premultiplied))


def angler_pose(phase: str, at: float, clock: float) -> tuple[str, float, float]:
    """Which picture of the angler to show, how far it leans (degrees, back from the water is below zero) and how
    much it squashes down (0-1): it winds up and throws on a cast, stands breathing while it waits, braces and heaves
    against a fish, throws its arms up at a catch and droops when one gets away."""
    if phase == "cast":
        if at < 0.3:  # winds up, leaning back
            return f"back{min(2, int(at / 0.1))}", -9.0 * math.sin(at / 0.3 * math.pi / 2), 0.0
        if at < 0.72:  # and throws, following through
            u = (at - 0.3) / 0.42
            return f"throw{min(5, int(u * 6))}", -9.0 + 17.0 * _ease_out(u), 0.05 * math.sin(u * math.pi)
        return f"stand{int(clock * 5) % 6}", 8.0 * math.exp(-(at - 0.72) * 7.0), 0.0
    if phase == "bite":  # it starts, then sets the hook
        return f"strike{min(1, int(at / 0.12))}", -12.0 * min(1.0, at / 0.18), 0.06 * math.exp(-at * 8.0)
    if phase == "fight":
        heave = tug(clock)
        return f"pull{int(clock * 9) % 8}", -7.0 - 9.0 * heave + 1.2 * math.sin(clock * 13.0), 0.05 * heave
    if phase == "leap":
        if at < 0.6:
            return "pull2", -16.0 * (1 - at / 0.6), 0.0
        hop = abs(math.sin((at - 0.6) * 7.0)) * math.exp(-(at - 0.6) * 0.9)  # a few happy hops
        return f"cheer{(0, 1, 2, 1)[int(at * 8) % 4]}", 0.0, -0.07 * hop
    if phase == "lost":
        return f"droop{min(1, int(at / 0.4))}", 5.0 * (1 - math.exp(-at * 3.0)), 0.07 * (1 - math.exp(-at * 3.0))
    return f"stand{int(clock * 5) % 6}", 0.0, 0.0


def tug(clock: float) -> float:
    """How hard a hooked fish is pulling right now, 0-1: it surges, eases while the angler gains line, and surges
    again, never quite on the beat."""
    return max(0.0, math.sin(clock * 2.3) * 0.75 + math.sin(clock * 3.7 + 1.3) * 0.35) ** 1.6


ANGLER_DEFAULT = "pilfurr"  # the first critter with its own fishing set (Hickory, 2026-12-24)
_HAS_SET: dict[str, bool] = {}


def angler_of(key: str) -> str:
    """Which critter fishes for this viewer: their own partner critter when it has a fishing set (pictures named
    <critter>-<move><n>.webp in the angler folder), the default angler when theirs has no set yet, and "" when they
    haven't chosen a critter: then the rod stands in a holder on the dock and fishes without one (user 2026-12-24:
    "if a critter is not chosen then continue the games ... animation without them as well")."""
    try:
        from sprigcast import partners

        critter = str(partners.critter_id(key) or "")
    except Exception:  # no partners in this build
        critter = ""
    if not critter:
        return ""
    critter = critter.split("-glimmer")[0]
    if critter and critter not in _HAS_SET:
        _HAS_SET[critter] = (angler_art() / f"{critter}-stand0.webp").is_file()
    if not _HAS_SET[critter] and not (angler_art() / f"{ANGLER_DEFAULT}-stand0.webp").is_file():
        return ""  # (the pictures aren't downloaded yet: the rod stands in its holder)
    return critter if _HAS_SET[critter] else ANGLER_DEFAULT


# A set without its own strike, cheer or droop pictures borrows these.
POSE_STAND_INS = {"strike": "pull", "cheer": "back", "droop": "stand"}
_SETS: dict[str, dict] = {}


def _rod_holder(p, camera) -> tuple[float, float, bool]:
    """A steel rod holder clamped to the dock, for a cast with no critter: a post, a cradle and its shadow. Returns
    where the rod's butt sits in it."""
    from PySide6.QtCore import QPointF, QRectF, Qt
    from PySide6.QtGui import QColor, QLinearGradient, QPen

    x, y, k = camera.point(ANGLER_AT[0] + 0.5, ANGLER_AT[1], ANGLER_AT[2])
    top = (x + 0.12 * k, y - 1.15 * k)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(0, 0, 0, 70))
    p.drawEllipse(QRectF(x - 0.5 * k, y - 0.1 * k, 1.0 * k, 0.2 * k))
    steel = QLinearGradient(QPointF(x - 0.12 * k, 0), QPointF(x + 0.14 * k, 0))
    for stop, shade in ((0.0, "#4a5056"), (0.45, "#c9d0d6"), (1.0, "#5b6269")):
        steel.setColorAt(stop, QColor(shade))
    p.setBrush(steel)
    p.drawRoundedRect(QRectF(x - 0.3 * k, y - 0.12 * k, 0.6 * k, 0.16 * k), 0.05 * k, 0.05 * k)  # its foot plate
    p.setPen(QPen(steel, max(1.5, 0.16 * k), Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
    p.drawLine(QPointF(x, y - 0.08 * k), QPointF(*top))
    p.setPen(QPen(QColor("#2e3338"), max(1.5, 0.2 * k), Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
    p.drawLine(QPointF(top[0] - 0.1 * k, top[1] + 0.22 * k), QPointF(top[0] + 0.12 * k, top[1] - 0.18 * k))  # the cradle
    p.setPen(Qt.PenStyle.NoPen)
    return top[0], top[1], True


def fishing_set(critter: str) -> dict:
    """How a critter's fishing pictures are laid out, from <critter>-fishing.json beside them: {"foot": [x, y] (its
    feet in the picture), "tall": the picture's height, "grip": {pose: [x, y]} (where it holds the rod in each
    picture: paws, mouth, tail or whatever suits its body), "aim": {pose: degrees}, "over": true, false or
    {pose: bool} (is the rod drawn in front of it)}. A set without the file holds the rod in front of its body."""
    found = _SETS.get(critter)
    if found is None:
        found = {}
        try:
            import json

            found = json.loads((angler_art() / f"{critter}-fishing.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            pass
        if not isinstance(found, dict):
            found = {}
        _SETS[critter] = found
    return found


def _angler(p, camera, pose: str, detail: float, lean: float = 0.0, squash: float = 0.0,
            draw: bool = True, critter: str = ANGLER_DEFAULT) -> tuple[float, float, bool]:
    """The angler on the dock, seen from behind, turned about its feet by `lean`. Returns where it holds the rod, and
    whether the rod goes in front of it."""
    from PySide6.QtCore import QRectF, Qt
    from PySide6.QtGui import QColor, QImage

    image = _ANGLERS.get((critter, pose))
    if image is None:
        image = QImage(str(angler_art() / f"{critter}-{pose}.webp"))
        move = pose.rstrip("0123456789")
        if image.isNull() and move in POSE_STAND_INS:
            pose = POSE_STAND_INS[move] + pose[len(move):]
            image = QImage(str(angler_art() / f"{critter}-{pose}.webp"))
        if len(_ANGLERS) > 60:  # a couple of critters' sets at most are kept
            _ANGLERS.clear()
        _ANGLERS[(critter, pose)] = image
    layout = fishing_set(critter)
    high = float(layout.get("tall") or ANGLER_TALL)
    wide_px = float(image.width() or 286)
    foot = layout.get("foot") or (ANGLER_FOOT[0] * wide_px, ANGLER_FOOT[1] * high)
    x, y, k = camera.point(*ANGLER_AT)
    tall = ANGLER_TALL / ANGLER_PX * k
    dot = tall / high  # screen dots for each of the picture's
    grip = (layout.get("grip") or {}).get(pose)
    over = layout.get("over", False)
    over = bool(over.get(pose, False)) if isinstance(over, dict) else bool(over)
    turn = math.radians(lean)
    up = 1.0 - squash
    if grip:
        hx, hy = (grip[0] - foot[0]) * dot * (1 + squash * 0.6), (grip[1] - foot[1]) * dot * up
    else:
        hx, hy = ANGLER_HAND[0] * k * (1 + squash * 0.6), -ANGLER_HAND[1] * k * up
    hand = (x + hx * math.cos(turn) - hy * math.sin(turn), y + hx * math.sin(turn) + hy * math.cos(turn), over)
    if image.isNull() or not draw:
        return hand
    wide = wide_px * dot
    p.save()
    p.setPen(Qt.PenStyle.NoPen)
    for size, dark in ((0.40, 50), (0.27, 70)):  # its shadow on the boards, darkest right under it
        p.setBrush(QColor(0, 0, 0, dark))
        p.drawEllipse(QRectF(x - wide * size, y - tall * 0.05, wide * size * 2, tall * 0.1))
    p.translate(x, y)
    p.rotate(lean)
    p.scale(1 + squash * 0.6, up)
    p.drawImage(QRectF(-foot[0] * dot, -foot[1] * dot, wide, image.height() * dot), image)
    p.restore()
    return hand


def _lure(p, at, long: float, turn: float = 0.0, look: str = "perch", hold=LURE_MIDDLE, water: float | None = None,
          alpha: float = 1.0) -> tuple[float, float]:
    """The lure: a painted minnow plug with a diving lip, split rings and two treble hooks, nose to the left where the
    line ties. `hold` (a share of its picture) is put at `at` and it is turned about that point by `turn` degrees.
    With `water` (the surface's height on screen) what is under it shows dimly, and a bright line marks where the
    water meets it. Returns where the line ties, so the line always ends on its ring."""
    from PySide6.QtCore import QPointF, QRectF, Qt
    from PySide6.QtGui import QColor, QImage, QPen

    image = _LURES.get(look)
    if image is None:
        image = QImage(str(LURES / f"{look}.webp"))
        _LURES[look] = image
    tall = long / 0.87 * 220 / 380  # the lure fills 87 in 100 of its picture's width
    wide = long / 0.87
    angle = math.radians(turn)
    dx, dy = (LURE_TIE[0] - hold[0]) * wide, (LURE_TIE[1] - hold[1]) * tall
    tie = (at[0] + dx * math.cos(angle) - dy * math.sin(angle), at[1] + dx * math.sin(angle) + dy * math.cos(angle))
    if image.isNull():
        return tie
    reach = wide + tall

    def draw(top: float, bottom: float, see: float) -> None:
        if bottom <= top:
            return
        p.save()
        p.setClipRect(QRectF(at[0] - reach, top, 2 * reach, bottom - top), Qt.ClipOperation.IntersectClip)
        p.setOpacity(see)
        p.translate(at[0], at[1])
        p.rotate(turn)
        p.drawImage(QRectF(-hold[0] * wide, -hold[1] * tall, wide, tall), image)
        p.restore()

    if water is None:
        draw(at[1] - reach, at[1] + reach, alpha)
        return tie
    draw(at[1] - reach, water, alpha)
    draw(water, at[1] + reach, 0.34 * alpha)
    half = math.sqrt(max(0.0, 1 - ((water - at[1]) / (0.21 * tall)) ** 2)) * 0.36 * wide  # the body is an oval, about
    if half > 1.0:
        p.setPen(QPen(QColor(255, 255, 255, int(190 * alpha)), max(1.2, 0.012 * wide), Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.setBrush(Qt.BrushStyle.NoBrush)
        middle = at[0] + (0.47 - hold[0]) * wide * math.cos(angle)
        p.drawArc(QRectF(middle - half, water - half * 0.09, 2 * half, half * 0.18), 180 * 16, 180 * 16)
        p.drawLine(QPointF(middle - half, water), QPointF(middle - half * 0.82, water))
    return tie


def _shore(x: float, z: float) -> float:
    return math.hypot(x / POND_A, z / POND_B)  # 1.0 at the water's edge


def bank(x: float, z: float) -> float:
    """How high the ground is at (x, z): a bowl under the water, a low bank and rolling grass around it."""
    r = _shore(x, z)
    if r < 0.95:
        return -4.5 * (1.0 - (r / 0.95) ** 2) - 0.2
    part = min(1.0, (r - 0.95) / 0.4)
    part = part * part * (3 - 2 * part)
    return -0.2 + 1.9 * part + (1.4 * math.sin(x * 0.17 + 0.6) * math.cos(z * 0.15) + 0.8) * part * min(1.0, r - 0.95)


ISLE = (20.0, 36.0, 9.0)  # the cove's island out in the sea: x, z, half-width


def sea_bank(x: float, z: float) -> float:
    """The cove's ground: the same beach near the pier, sloping under the sea further out."""
    out = min(1.0, max(0.0, (z - 2.0) / 14.0))
    out = out * out * (3 - 2 * out)
    return bank(x, z) * (1 - out) - 3.2 * out


def fish_shape(scene, fish_id: str, at: tuple[float, float, float], length: float, turn: float = 0.45,
               tilt: float = 0.5) -> None:
    """One of the pond's fish as a solid shape (no picture files), nose up and to the right, added to `scene`."""
    from PySide6.QtGui import QColor

    from sprigcast.core import lowpoly as lp

    _id, _name, _rarity, body_hex, fin_hex, shape = FISH_BY_ID[fish_id]
    body, fin = QColor(body_hex), QColor(fin_hex)
    body_c, fin_c = (body.red(), body.green(), body.blue()), (fin.red(), fin.green(), fin.blue())

    def put(part, color, vary=0.05):
        scene.add(*lp.moved(part, turn_y=turn, tilt_z=tilt, to=at), color=color, vary=vary)

    if shape == "boot":
        length *= 0.7
        put(lp.box((-0.05 * length, 0.3 * length, 0), (0.3 * length, 0.62 * length, 0.3 * length)), body_c)
        put(lp.box((-0.05 * length, 0.63 * length, 0), (0.34 * length, 0.08 * length, 0.34 * length)), fin_c)
        put(lp.box((0.12 * length, 0.1 * length, 0), (0.62 * length, 0.22 * length, 0.3 * length)), body_c)
        put(lp.box((0.12 * length, -0.03 * length, 0), (0.66 * length, 0.06 * length, 0.33 * length)), (50, 38, 28))
        return
    if shape == "box":  # a curio: a box with a lid band (a chest, a can, a map case, a key's tag)
        length *= 0.6
        put(lp.box((0, 0, 0), (length, 0.62 * length, 0.6 * length)), body_c)
        put(lp.box((0, 0.2 * length, 0), (length * 1.04, 0.1 * length, 0.64 * length)), fin_c)
        put(lp.box((0, 0.05 * length, 0.31 * length), (0.14 * length, 0.18 * length, 0.04 * length)), (240, 210, 110))
        return
    if shape == "orb":  # a round curio: a bottle, an egg, a duck, a coin, an acorn, a globe
        length *= 0.55
        put(lp.ball((0, 0, 0), (length * 0.5, length * 0.56, length * 0.5), 10, 6), body_c, 0.04)
        put(lp.ball((0, length * 0.5, 0), (length * 0.18, length * 0.16, length * 0.18), 6, 3), fin_c)
        put(lp.ball((-length * 0.18, length * 0.2, length * 0.36), length * 0.1, 5, 3), (255, 255, 255), 0.0)
        return
    tall = {"fish": 0.4, "round": 0.66, "long": 0.2}[shape] * length
    long = length * (0.8 if shape != "round" else 0.64)
    thick = tall * (0.5 if shape != "round" else 0.8)
    verts, faces = lp.moved(lp.ball((0, 0, 0), (tall / 2, long / 2, thick / 2), 12, 8), tilt_z=-math.pi / 2)
    colors = []
    rng = random.Random(fish_id)
    for face in faces:
        cx, cy, _cz = verts[face].mean(axis=0)
        if pg.ROW_BY_ID[fish_id]["color"] == "koi" and rng.random() < 0.3 and cy > -tall * 0.1:
            colors.append(fin_c)
        elif cy < -tall * 0.18:
            colors.append(tuple(min(255, c + 46) for c in body_c))  # a pale belly
        else:
            colors.append(body_c)
    put((verts, faces), colors, 0.06)
    back = -long / 2
    tail = np.array(((back * 0.82, 0, 0), (back - length * 0.2, tall * 0.5, 0), (back - length * 0.12, 0, 0),
                     (back - length * 0.2, -tall * 0.5, 0)), dtype=np.float64)
    put((tail, np.array(((0, 1, 2, 2), (0, 2, 3, 3)))), fin_c)
    top = np.array(((long * 0.12, tall * 0.42, 0), (-long * 0.1, tall * 0.85, 0), (-long * 0.26, tall * 0.36, 0)))
    put((top, np.array(((0, 1, 2, 2),))), fin_c)
    for side in (-1, 1):
        fin_side = np.array(((long * 0.12, -tall * 0.1, side * thick * 0.46), (-long * 0.06, -tall * 0.5, side * thick),
                             (-long * 0.02, -tall * 0.05, side * thick * 0.48)))
        put((fin_side, np.array(((0, 1, 2, 2),))), fin_c)
        put(lp.ball((long * 0.33, tall * 0.1, side * thick * 0.36), tall * 0.075, 6, 3), (24, 24, 20), 0.0)


def _rgb(text: str) -> tuple[int, int, int]:
    text = text.lstrip("#")
    return int(text[0:2], 16), int(text[2:4], 16), int(text[4:6], 16)


def ponds_art() -> Path:
    return art_packs.folder("pond_cast/ponds")


def _art_here(pack: str) -> None:
    """The big pictures were downloaded: what was drawn without them is made again."""
    if pack == "pond_cast":
        for kept in (_HAS_SET, _SETS, _ANGLERS, _SCENES, _NO_VIEW, _BASES, _ROUND):
            kept.clear()


art_packs.on_ready(_art_here)


def _keep_scene(key: tuple, image):
    if len(_SCENES) > 4:  # keep the look on screen with its two cast views and a little more, not all 40
        _SCENES.pop(next(iter(_SCENES), None), None)
    _SCENES[key] = image
    return image


def _real_pond(detail: float, spot: str, season: str, time: str):
    """The pond rendered from real plants, rocks and wood (tools/fish_art/pond_scenes.py), or None if it isn't there."""
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QImage

    image = QImage(str(ponds_art() / f"{spot}-{season}-{time}.webp"))
    if image.isNull():
        return None
    _x, _y, w, h = SCENE
    image = image.scaled(max(1, round(w * detail)), max(1, round(h * detail)), Qt.AspectRatioMode.IgnoreAspectRatio,
                         Qt.TransformationMode.SmoothTransformation)
    return _keep_scene((detail, spot, season, time),
                       image.convertToFormat(QImage.Format.Format_ARGB32_Premultiplied))


def pond_picture(detail: float, spot: str = "garden", season: str = "summer", time: str = "day"):
    """The pond at a spot, season and time of day as one picture (a QImage of the scene's box), made once each: the
    render in assets/pond_cast/ponds, or painted here when that file is missing."""
    from PySide6.QtCore import QPointF, QRectF, Qt
    from PySide6.QtGui import (
        QColor,
        QImage,
        QLinearGradient,
        QPainter,
        QPen,
        QPolygonF,
        QRadialGradient,
    )

    from sprigcast.core import lowpoly as lp

    spot = spot if spot in SPOT_PARTS else "garden"
    kept = _SCENES.get((detail, spot, season, time))
    if kept is not None:
        return kept
    real = _real_pond(detail, spot, season, time)
    if real is not None:
        return real
    look = look_of(spot, season, time)
    night, winter = look["night"], look["winter"]
    sea = bool(look.get("sea"))
    ground = sea_bank if sea else bank
    x0, y0, w, h = SCENE
    image = QImage(max(1, round(w * detail)), max(1, round(h * detail)), QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(Qt.GlobalColor.transparent)
    p = QPainter(image)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.scale(detail, detail)
    p.translate(-x0, -y0)
    sky = QLinearGradient(QPointF(0, y0), QPointF(0, y0 + h * 0.5))
    sky.setColorAt(0.0, QColor(look["sky"][0]))
    sky.setColorAt(1.0, QColor(look["sky"][1]))
    p.fillRect(QRectF(x0, y0, w, h), sky)
    rng = random.Random(f"{spot}{season}{time}")
    p.setPen(Qt.PenStyle.NoPen)
    if night:  # stars and a moon
        for _ in range(60):
            p.setBrush(QColor(255, 255, 240, rng.randint(90, 220)))
            p.drawEllipse(QPointF(x0 + rng.uniform(0, w), y0 + rng.uniform(0, h * 0.16)), 1.2, 1.2)
        p.setBrush(QColor(250, 246, 220))
        p.drawEllipse(QPointF(x0 + w * 0.8, y0 + 34), 20, 20)
        p.setBrush(QColor(look["sky"][0]))
        p.drawEllipse(QPointF(x0 + w * 0.8 + 9, y0 + 29), 17, 17)
    camera = _camera()
    fog = (look["fog"], *look.get("fog_at", (120.0, 260.0)))
    land = lp.Scene(sun=look["sun"], ambient=look["ambient"], fog=fog, seed=5)
    for x, z, r, tall in (() if sea else ((-70, 110, 50, 26), (10, 130, 70, 34), (80, 112, 52, 24))):
        land.add(*lp.ball((x, -3, z), (r, tall, 26), 9, 4), color=look["hills"], vary=0.06)
    xs = [-66 + i * 3.3 for i in range(41)]
    zs = [-48 + i * 3.3 for i in range(36)]
    verts, faces = lp.ground(xs, zs, bank)
    for vert in verts:
        vert[0] += land.rng.uniform(-1.1, 1.1)
        vert[2] += land.rng.uniform(-1.1, 1.1)
        vert[1] = ground(vert[0], vert[2])
    colors = []
    bed, sand, grass = look["bed"], look["sand"], look["grass"]
    for face in faces:
        cx, _cy, cz = verts[face].mean(axis=0)
        r = _shore(cx, cz)
        if sea:
            under = ground(cx, cz)
            colors.append(sand if under > -0.4 else (max(0, bed[0] + 8 * under), max(0, bed[1] + 10 * under),
                                                       max(0, bed[2] + 6 * under)))
        elif r < 0.95:
            colors.append((max(0, bed[0] - 60 * (0.95 - r)), max(0, bed[1] - 30 * (0.95 - r)), bed[2]))
        elif r < 1.1:
            colors.append(sand)
        else:
            warm = 0 if winter or night else 22 * min(1.0, r - 1.1)  # grass yellows away from the water
            colors.append((min(255, grass[0] + warm), grass[1], grass[2]))
    land.add(verts, faces, color=colors, vary=0.035)
    land.draw(p, camera)
    p.setPen(Qt.PenStyle.NoPen)
    if not winter:
        for fx, fz, long, turn in ((-12, 6, 4.0, 0.3), (13, -6, 3.2, 2.6), (16, 8, 4.6, 3.4), (-18, -3, 2.8, 5.6)):
            ring = [(fx + long * math.cos(turn) * math.cos(a) - long * 0.3 * math.sin(turn) * math.sin(a), -1.2,
                     fz + long * math.sin(turn) * math.cos(a) + long * 0.3 * math.cos(turn) * math.sin(a))
                    for a in (i * math.pi / 8 for i in range(16))]
            tail = [(fx - long * math.cos(turn), -1.2, fz - long * math.sin(turn)),
                    (fx - long * 1.5 * math.cos(turn) + long * 0.4 * math.sin(turn), -1.2,
                     fz - long * 1.5 * math.sin(turn) - long * 0.4 * math.cos(turn)),
                    (fx - long * 1.5 * math.cos(turn) - long * 0.4 * math.sin(turn), -1.2,
                     fz - long * 1.5 * math.sin(turn) + long * 0.4 * math.cos(turn))]
            p.setBrush(QColor(20, 40, 50, 120 if not night else 60))  # fish shadows under the water
            for shape in (ring, tail):
                xy, _ = camera.project(shape)
                p.drawPolygon(QPolygonF([QPointF(float(x), float(y)) for x, y in xy]))
    edge = [(POND_A * 0.985 * math.cos(a), 0.0, POND_B * 0.985 * math.sin(a))
            for a in (i * 2 * math.pi / 72 for i in range(72))]
    xy, _ = camera.project(edge)
    water = QPolygonF([QPointF(float(x), float(y)) for x, y in xy])
    if sea:  # the pond's water opens out into the sea, all the way to the sky
        from PySide6.QtGui import QPainterPath

        out = [(-400.0, 0.0, 6.0), (400.0, 0.0, 6.0), (400.0, 0.0, 150.0), (-400.0, 0.0, 150.0)]
        far, _ = camera.project(out)
        shape = QPainterPath()
        shape.addPolygon(water)
        open_sea = QPainterPath()
        open_sea.addPolygon(QPolygonF([QPointF(float(x), float(y)) for x, y in far]))
        water = shape.united(open_sea).toFillPolygon()
        xy = np.array([(pt.x(), pt.y()) for pt in water])
    top, bottom = float(xy[:, 1].min()), float(xy[:, 1].max())
    wash = QLinearGradient(QPointF(0, top), QPointF(0, bottom))
    for at, rgba in zip((0.0, 0.45, 1.0), look["water"]):
        wash.setColorAt(at, QColor(*rgba))
    p.setBrush(wash)
    p.setPen(QPen(QColor(*look["edge"]), 2.0))  # a thin bright line where the water meets the bank
    p.drawPolygon(water)
    p.setPen(Qt.PenStyle.NoPen)
    if winter:  # cracks in the ice and the hole the line goes down
        p.setPen(QPen(QColor(150, 190, 220, 150) if not night else QColor(60, 80, 120, 150), 1.4))
        for _ in range(14):
            a, r = rng.uniform(0, 2 * math.pi), rng.uniform(0.15, 0.8)
            pts = [(POND_A * r * math.cos(a), 0.02, POND_B * r * math.sin(a))]
            for _step in range(3):
                a += rng.uniform(-0.5, 0.5)
                r = min(0.92, r + rng.uniform(0.04, 0.12))
                pts.append((POND_A * r * math.cos(a), 0.02, POND_B * r * math.sin(a)))
            xy, _ = camera.project(pts)
            for (ax, ay), (bx2, by2) in zip(xy[:-1], xy[1:]):
                p.drawLine(QPointF(float(ax), float(ay)), QPointF(float(bx2), float(by2)))
        p.setPen(Qt.PenStyle.NoPen)
        bx, _by, bz = BOBBER
        rim = (240, 250, 255, 255) if not night else (150, 166, 200, 255)
        for radius, rgba in ((4.6, rim), (3.6, (30, 70, 104, 255)), (2.9, (16, 46, 76, 255))):
            xy, _ = camera.project([(bx + radius * math.cos(a), 0.05, bz + radius * math.sin(a))
                                    for a in (i * math.pi / 14 for i in range(28))])
            p.setBrush(QColor(*rgba))
            p.drawPolygon(QPolygonF([QPointF(float(x), float(y)) for x, y in xy]))
    else:
        glint = (255, 255, 255, 60) if not night else (255, 236, 190, 60)
        for gx, gz, long in ((-14, 10, 7), (-2, 12, 5), (14, 3, 6), (-18, -5, 5), (8, -10, 7), (20, -4, 4)):  # glints
            (ax, ay), (bx2, by2) = camera.project(((gx - long / 2, 0, gz), (gx + long / 2, 0, gz)))[0]
            p.setBrush(QColor(*glint))
            p.drawRoundedRect(QRectF(ax, ay - 1.5, bx2 - ax, 3), 1.5, 1.5)
    things = lp.Scene(sun=look["sun"], ambient=look["ambient"] - 0.1, fog=fog, seed=9)
    rng = things.rng
    pads = ((-17, 9, 3.0, 0.4), (-12, 12, 2.2, 2.0), (17, 6, 2.8, 4.0), (21, 1, 2.0, 1.0), (12, -11, 2.4, 3.0),
            (-22, -2, 2.2, 5.0), (-6, 14, 2.0, 1.4), (23, -6, 2.4, 2.2), (-24, 5, 2.6, 0.9))
    if not winter:
        pad = _dim((74, 156, 82) if look["season"] != "fall" else (130, 140, 70), night)
        for px, pz, r, turn in pads[:look["pads"]]:
            things.add(*lp.disc((px, 0.08, pz), r, 10, gap=0.12, turn=turn), color=pad, vary=0.06)
        if look["pads"] and look["season"] in ("spring", "summer"):
            for px, pz in ((-17, 9), (17, 6)):
                things.add(*lp.prism((px, 0.1, pz), 1.0, 0.0, 1.0, 6), color=_dim((245, 198, 214), night), vary=0.06)
                things.add(*lp.prism((px, 0.1, pz), 0.5, 0.0, 1.3, 5, turn=0.5), color=_dim((255, 232, 240), night))
        if look["float"]:  # petals in spring, leaves in fall, drifting on the water
            for _ in range(22):
                a, r = rng.uniform(0, 2 * math.pi), rng.uniform(0.2, 0.9)
                things.add(*lp.disc((POND_A * r * math.cos(a), 0.06, POND_B * r * math.sin(a)), rng.uniform(0.5, 0.9),
                                    5, turn=rng.uniform(0, 6)), color=_dim(look["float"], night), vary=0.12)
    planks = 12
    wood = tuple(_dim(c, night) for c in ((176, 132, 88), (160, 118, 78)))
    for i in range(planks):  # the dock: planks on posts, out from the near bank
        z = -36 + (DOCK_END + 36) * (i + 0.5) / planks
        things.add(*lp.box((DOCK_X, 1.5, z), (5.4, 0.4, (DOCK_END + 36) / planks - 0.2)), color=wood[i % 2], vary=0.05)
        if winter and i % 3 == 0:
            things.add(*lp.box((DOCK_X, 1.75, z), (5.0, 0.1, (DOCK_END + 36) / planks - 0.6)),
                       color=_dim((244, 248, 252), night))
    for z in (-30, -19, DOCK_END - 0.6):
        for side in (-2.9, 2.9):
            things.add(*lp.prism((DOCK_X + side, -3.0, z), 0.42, 0.42, 5.6, 6), color=_dim((112, 82, 54), night),
                       vary=0.06)
    things.add(*lp.box((DOCK_X + 1.6, 2.4, DOCK_END - 2.2), (1.8, 1.4, 1.4)), color=_dim((226, 96, 84), night),
               vary=0.05)  # a tackle box
    things.add(*lp.box((DOCK_X + 1.6, 3.2, DOCK_END - 2.2), (1.9, 0.25, 1.5)), color=_dim((240, 232, 214), night))
    reed = _dim((86, 150, 76) if look["season"] in ("spring", "summer") else (150, 130, 100), night)
    for a in (0.25, 0.5, 0.95, 1.2, 1.9, 2.3, 2.75, 3.6, 5.9, 5.5):  # reeds and cattails round the edge
        for _ in range(look["reeds"] if not winter else 1):
            r = rng.uniform(0.97, 1.08)
            x, z = POND_A * r * math.cos(a + rng.uniform(-0.07, 0.07)), POND_B * r * math.sin(a + rng.uniform(-0.07, 0.07))
            tall = rng.uniform(3.5, 6.5) * (1.25 if spot == "marsh" else 1.0)
            things.add(*lp.prism((x, ground(x, z), z), 0.16, 0.05, tall, 3), color=reed, vary=0.1)
            if rng.random() < 0.5:
                things.add(*lp.prism((x, ground(x, z) + tall - 0.4, z), 0.3, 0.3, 1.3, 5), color=_dim((120, 78, 46), night))
    stone = _dim((150, 150, 144), night)
    rocks = ((-27, -12, 2.0), (-30, -8, 1.3), (25, -13, 1.8), (29, 9, 2.2), (-6, 19.5, 1.6), (4, -19, 1.2))
    if sea:  # rocks out in the sea and along the beach
        rocks = ((-27, -12, 2.4), (-31, -8, 1.5), (26, -14, 2.0), (34, 14, 3.2), (-36, 20, 2.6), (40, 26, 2.2))
    if spot == "pine":
        rocks += ((-34, 12, 2.8), (33, -4, 2.4), (14, 22, 2.0), (-16, -18, 1.8))
    for x, z, size in rocks:
        lp.rock(things, x, ground(x, z), z, size, stone)
        if winter:
            things.add(*lp.ball((x, ground(x, z) + size * 0.62, z), (size * 0.8, size * 0.22, size * 0.62), 6, 2),
                       color=_dim((246, 250, 255), night))
    snow = _dim((246, 250, 255), night)
    trees = ((-46, 20, 12, 0), (-36, 30, 10, 1), (-20, 34, 13, 0), (2, 36, 10, 1), (22, 33, 12, 0), (40, 24, 11, 1),
             (52, 10, 13, 0), (-56, 2, 11, 1), (48, -14, 10, 0), (-50, -18, 12, 0), (34, 40, 14, 0), (-8, 44, 12, 1))
    if sea:  # palms on the beach in place of the woods (those would stand in the sea)
        trees = ()
        trunk, frond = _dim((150, 112, 72), night), _dim((70, 150, 80), night)
        ix, iz, iw = ISLE  # a little island out in the sea, with two palms
        things.add(*lp.ball((ix, -0.6, iz), (iw, 2.6, iw * 0.7), 10, 4), color=_dim((232, 214, 168), night), vary=0.05)
        lp.rock(things, ix + iw * 0.6, 0.4, iz - 1.5, 1.6, _dim((150, 150, 144), night))
        for x, z, tall, lean in ((ix - 3, iz + 0.5, 11, -0.2), (ix + 2.5, iz - 1.5, 9, 0.3)):
            y = 1.6
            for i in range(6):  # a trunk of rings, leaning
                t = i / 6
                things.add(*lp.prism((x + lean * tall * t * t, y + tall * t, z), tall * (0.06 - 0.015 * t),
                                     tall * (0.055 - 0.015 * t), tall / 6 + 0.2, 6), color=trunk, vary=0.08)
            top_x, top_y = x + lean * tall, y + tall
            for k in range(7):  # fronds hanging out all round
                a = k * 2 * math.pi / 7 + 0.3
                leaf = lp.moved(lp.box((tall * 0.28, 0, 0), (tall * 0.56, tall * 0.03, tall * 0.12)), tilt_z=-0.45,
                                turn_y=a, to=(top_x, top_y, z))
                things.add(*leaf, color=frond, vary=0.1)
            things.add(*lp.ball((top_x, top_y - 0.4, z), tall * 0.07, 6, 3), color=_dim((110, 80, 46), night))
        for _ in range(26):  # shells and starfish on the sand
            x, z = rng.uniform(-60, 60), rng.uniform(-44, 2)
            if _shore(x, z) < 1.1 or (abs(x - DOCK_X) < 5 and z < 0):
                continue
            tint = rng.choice(((246, 222, 214), (240, 196, 170), (230, 120, 80), (250, 240, 228)))
            things.add(*lp.disc((x, ground(x, z) + 0.05, z), rng.uniform(0.35, 0.6), 5, turn=rng.uniform(0, 6)),
                       color=_dim(tint, night), vary=0.05)
    for n, (x, z, tall, kind) in enumerate(trees):
        y = ground(x, z)
        if look["firs"] >= 1.0:
            kind = 0
        crown = look["crowns"][n % len(look["crowns"])]
        if kind == 0:
            lp.tree(things, x, y, z, tall, look["fir"])
            if winter:
                for i, (at, wide) in enumerate(((0.3, 0.3), (0.53, 0.23), (0.74, 0.15))):  # snow on each layer
                    things.add(*lp.prism((x, y + tall * at + tall * 0.12, z), tall * wide * 0.92, 0.0, tall * 0.2, 7,
                                         turn=i * 0.4), color=snow, vary=0.03)
        elif winter:  # bare branches with a cap of snow
            things.add(*lp.prism((x, y, z), tall * 0.07, tall * 0.04, tall * 0.7, 5), color=crown, vary=0.06)
            for i in range(5):
                a = i * 1.3
                things.add(*lp.moved(lp.prism((0, 0, 0), tall * 0.03, tall * 0.01, tall * 0.35, 4), tilt_z=0.7,
                                     turn_y=a, to=(x, y + tall * (0.4 + 0.06 * i), z)), color=crown)
            things.add(*lp.ball((x, y + tall * 0.72, z), (tall * 0.12, tall * 0.06, tall * 0.12), 6, 2), color=snow)
        elif look["willows"]:  # willows: a round crown with hanging strands
            lp.round_tree(things, x, y, z, tall * 1.1, crown)
            for i in range(8):
                a = i * math.pi / 4
                rx, rz = x + tall * 0.34 * math.cos(a), z + tall * 0.34 * math.sin(a)
                things.add(*lp.prism((rx, y + tall * 0.3, rz), 0.3, 0.1, tall * 0.45, 3), color=crown, vary=0.1)
        else:
            lp.round_tree(things, x, y, z, tall, crown)
    tints = look["flowers"]
    count = SPOT_PARTS.get(spot, SPOT_PARTS["garden"])["flowers"] if tints else 0
    for _ in range(count):
        x, z = rng.uniform(-60, 60), rng.uniform(-40, 40)
        if _shore(x, z) < 1.25 or (abs(x - DOCK_X) < 5 and z < 0):
            continue
        things.add(*lp.prism((x, ground(x, z), z), 0.07, 0.07, 0.9, 3), color=_dim((70, 140, 70), night))
        things.add(*lp.ball((x, ground(x, z) + 1.1, z), 0.5, 6, 3), color=_dim(_rgb(rng.choice(tints)), night))
    lanterns = ((-26, -10), (-30, 4), (-18, 16), (0, 21), (18, 17), (31, 3), (26, -11), (-6, -21), (DOCK_X + 3, -9))
    if look["lanterns"]:
        for x, z in lanterns:  # posts with paper lanterns
            y = ground(x, z) if (x, z) != (DOCK_X + 3, -9) else 1.7
            things.add(*lp.prism((x, y, z), 0.22, 0.18, 5.2, 5), color=_dim((70, 54, 42), night), vary=0.05)
            things.add(*lp.box((x, y + 5.6, z), (1.3, 1.6, 1.3)), color=(255, 186, 96) if night else (232, 96, 80),
                       vary=0.04)
            things.add(*lp.box((x, y + 6.5, z), (1.5, 0.25, 1.5)), color=_dim((60, 44, 34), night))
    things.draw(p, camera)
    p.setPen(Qt.PenStyle.NoPen)
    if look["lanterns"] and night:  # each lantern glows
        for x, z in lanterns:
            y = ground(x, z) if (x, z) != (DOCK_X + 3, -9) else 1.7
            sx, sy, k = camera.point(x, y + 5.6, z)
            glow = QRadialGradient(QPointF(sx, sy), 5.5 * k)
            glow.setColorAt(0.0, QColor(255, 210, 130, 170))
            glow.setColorAt(1.0, QColor(255, 180, 90, 0))
            p.setBrush(glow)
            p.drawEllipse(QPointF(sx, sy), 5.5 * k, 5.5 * k)
    if look["fireflies"]:
        for _ in range(26):
            x, z = rng.uniform(-40, 40), rng.uniform(-22, 36)
            sx, sy, k = camera.point(x, rng.uniform(2, 9), z)
            glow = QRadialGradient(QPointF(sx, sy), 0.9 * k)
            glow.setColorAt(0.0, QColor(240, 255, 160, 230))
            glow.setColorAt(1.0, QColor(240, 255, 160, 0))
            p.setBrush(glow)
            p.drawEllipse(QPointF(sx, sy), 0.9 * k, 0.9 * k)
    if winter:  # falling snow, drawn into the kept picture (still, light)
        for _ in range(110):
            p.setBrush(QColor(255, 255, 255, rng.randint(140, 230) if not night else rng.randint(80, 160)))
            p.drawEllipse(QPointF(x0 + rng.uniform(0, w), y0 + rng.uniform(0, h)), *(rng.uniform(1.0, 2.4),) * 2)
    if look["sunset"]:  # the low sun's warm light over everything, strongest at the far side
        warm = QLinearGradient(QPointF(0, y0), QPointF(0, y0 + h))
        warm.setColorAt(0.0, QColor(255, 170, 110, 110))
        warm.setColorAt(0.6, QColor(255, 170, 110, 40))
        warm.setColorAt(1.0, QColor(255, 170, 110, 0))
        p.setBrush(warm)
        p.drawRect(QRectF(x0, y0, w, h))
    p.end()
    return _keep_scene((detail, spot, season, time), image)


def _ring(p, camera, x: float, z: float, radius: float, alpha: int, width: float = 2.0) -> None:
    from PySide6.QtCore import QPointF, Qt
    from PySide6.QtGui import QColor, QPen, QPolygonF

    xy, _ = camera.project([(x + radius * math.cos(a), 0.05, z + radius * math.sin(a))
                            for a in (i * math.pi / 14 for i in range(28))])
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.setPen(QPen(QColor(255, 255, 255, alpha), width))
    p.drawPolygon(QPolygonF([QPointF(float(x), float(y)) for x, y in xy]))


def _ease_out(t: float) -> float:
    t = max(0.0, min(1.0, t))
    return 1 - (1 - t) ** 3


def _pop(t: float) -> float:
    """0 -> 1 with a little overshoot (a card or a "!" popping in)."""
    t = max(0.0, min(1.0, t))
    c = 1.9
    return 1 + (c + 1) * (t - 1) ** 3 + c * (t - 1) ** 2


_BASES: dict[tuple, Any] = getattr(painted, "Kept", dict)()  # the parts that only change when something happens, drawn once and copied each frame
painted.at_rest("pond cast", lambda: (_BASES.clear(), _SCENES.clear()))


def _base(v: dict[str, Any], settings: dict[str, Any], detail: float):
    """The card's glass and title, the pond, the line of casts and the board: everything that holds still."""
    from PySide6.QtCore import QRectF, Qt
    from PySide6.QtGui import QColor, QFont, QPainterPath, QPen

    spot, season, daytime = v["spot"], v["season"], v["time"]
    key = (detail, spot, season, daytime, v.get("paused"), tuple(v.get("line") or ()), tuple(v.get("top") or ()),
           v.get("tourney"), v.get("frenzy"), v.get("weather"), repr(sorted(settings.items())))
    image = _BASES.get(key)
    if image is not None:
        return image
    image, p = painted.canvas(W, H, detail)
    right = f"{pg.SPOTS[spot]['name']} · {season.title()} {daytime.title()}" \
        + (f" · {WEATHER_SHOWS[v['weather']]}" if WEATHER_SHOWS.get(v.get("weather", "clear")) else "") \
        + (" · Paused" if v.get("paused") else "")
    pen = sg.frame(p, W, H, settings, str(settings.get("title") or "Pond Cast"), right)
    box = QRectF(*SCENE)
    window = QPainterPath()
    window.addRoundedRect(box, 30, 30)
    p.save()
    p.setClipPath(window)
    p.drawImage(box, pond_picture(detail, spot, season, daytime))
    weather = v.get("weather", "clear")
    if weather == "fog":
        p.fillRect(box, QColor(226, 232, 230, 70))
    elif weather in ("rain", "storm"):
        p.fillRect(box, QColor(40, 54, 70, 60 if weather == "rain" else 100))
    elif weather == "snow":
        p.fillRect(box, QColor(214, 226, 240, 44))
    elif weather == "wind":
        p.fillRect(box, QColor(206, 214, 200, 22))
    p.restore()
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.setPen(QPen(QColor(255, 255, 255, 40), 2))
    p.drawPath(window)
    side = QRectF(766, 112, 292, 476)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(255, 255, 255, 10))
    p.drawRoundedRect(side, 26, 26)
    inner = side.adjusted(16, 14, -16, -14)
    quiet = QColor(pen.dim)

    def heading(y: float, words: str, colour=quiet, right: str = "") -> None:
        pen.text(QRectF(inner.x(), y, inner.width(), 26), words.upper(), 19, colour, weight=QFont.Weight.Black)
        if right:
            pen.text(QRectF(inner.x(), y, inner.width(), 26), right, 19, colour, Qt.AlignmentFlag.AlignRight, QFont.Weight.Black)
        p.setPen(QPen(QColor(255, 255, 255, 28), 1))
        p.drawLine(int(inner.x()), int(y + 29), int(inner.right()), int(y + 29))

    def row(y: float, mark: str, mark_colour, name: str, right: str = "", right_colour=None) -> None:
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(255, 255, 255, 14))
        p.drawRoundedRect(QRectF(inner.x(), y, inner.width(), 36), 18, 18)
        p.setBrush(mark_colour)
        p.drawEllipse(QRectF(inner.x() + 5, y + 5, 26, 26))
        pen.text(QRectF(inner.x() + 5, y + 5, 26, 26), mark, 17, QColor(22, 26, 24), Qt.AlignmentFlag.AlignCenter, QFont.Weight.Black)
        room = inner.width() - 50 - (84 if right else 0)
        pen.text(QRectF(inner.x() + 40, y, room, 36), pen.short(name, 23, room, QFont.Weight.Bold), 23, weight=QFont.Weight.Bold)
        if right:
            pen.text(QRectF(inner.right() - 90, y, 80, 36), right, 22, right_colour or pen.accent, Qt.AlignmentFlag.AlignRight,
                     QFont.Weight.Black)

    y = inner.y()
    if v.get("frenzy"):
        band = QColor(RARITY["epic"][2])
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(band.red(), band.green(), band.blue(), 60))
        p.drawRoundedRect(QRectF(inner.x(), y, inner.width(), 32), 16, 16)
        pen.text(QRectF(inner.x(), y, inner.width(), 32), "Feeding frenzy!", 20, band, Qt.AlignmentFlag.AlignCenter, QFont.Weight.Black)
        y += 42
    if v.get("line"):
        heading(y, "Next up")
        for i, name in enumerate(v["line"][:4 if not v.get("frenzy") else 3]):
            row(y + 40 + i * 42, str(i + 1), QColor(255, 255, 255, 150), name)
    medals = (QColor("#f2c14e"), QColor("#cfd6da"), QColor("#d0905a"))
    tourney = v.get("tourney")
    board_y = inner.y() + 222
    if tourney:  # a tournament takes the board's place: time left and the leaders
        left, score, rows = tourney
        gold = QColor(RARITY["legendary"][2])
        heading(board_y, pg.SCORING.get(score, pg.SCORING["biggest"])[0], gold, sg.clock(left))
        if not rows:
            pen.text(QRectF(inner.x(), board_y + 40, inner.width(), 30),
                     pg.SCORING.get(score, pg.SCORING["biggest"])[1].capitalize() + " wins", 20, pen.dim)
        for i, (name, points) in enumerate(rows):
            row(board_y + 40 + i * 42, str(i + 1), medals[i % 3], name, str(points), gold)
    elif v.get("top"):
        heading(board_y, "This month")
        for i, (name, score) in enumerate(v["top"]):
            row(board_y + 40 + i * 42, str(i + 1), medals[i % 3], name, f"{score:,}")
    how = QRectF(inner.x(), inner.bottom() - 38, inner.width(), 38)
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.setPen(QPen(QColor(pen.accent.red(), pen.accent.green(), pen.accent.blue(), 120), 1.5))
    p.drawRoundedRect(how, 19, 19)
    words = _how_line(settings)
    pen.text(how, words, pen.fit(words, 20, how.width() - 24, QFont.Weight.Bold), pen.accent, Qt.AlignmentFlag.AlignCenter,
             QFont.Weight.Bold)
    p.end()
    if len(_BASES) > 3:
        _BASES.pop(next(iter(_BASES), None), None)
    _BASES[key] = image
    return image


def _how_line(settings: dict[str, Any]) -> str:
    word = "!" + (str(settings.get("command") or "cast").strip().lstrip("!") or "cast")
    if settings.get("twitch_reward_id") or settings.get("kick_reward_id"):
        return f"Channel points or {word}"
    return f"Type {word} · !fishhelp"


def _drops(p, camera, seed: int, x: float, z: float, t: float, count: int = 10, power: float = 1.0,
           size: float = 1.0) -> None:
    """Water thrown up at (x, z) t seconds ago, falling back."""
    from sprigcast.core import lowpoly as lp

    rng = random.Random(seed)
    for _ in range(count):
        vx, vz, vy = rng.uniform(-3, 3) * power, rng.uniform(-1.5, 1.5) * power, rng.uniform(5, 11) * power
        y = vy * t - 14 * t * t
        if y < 0:
            continue
        qx, qy, qk = camera.point(x + vx * t, y, z + vz * t)
        lp.orb(p, qx, qy, rng.uniform(0.22, 0.45) * qk * size, "#d6f1f6")


# How each rod looks: (dark edge, wood, light edge, grip, wrapping, metal, thickness at the butt)
ROD_LOOKS = {"twig": ("#3f2a17", "#7d5836", "#b48a5c", "#5e4128", "#c9b083", "#8f8a80", 6.4),
             "bamboo": ("#7a6430", "#cfb566", "#f3e2a4", "#b98a58", "#3f6a3a", "#c9a24a", 5.6),
             "willow": ("#2f3f24", "#6d8c52", "#b6cf94", "#c79a68", "#e8dcc0", "#d4d9dd", 5.4),
             "moon": ("#3c4a86", "#93a9f6", "#eef3ff", "#2f345e", "#f2d98a", "#f0d27a", 5.2)}


ROD_FLEX = {"twig": 2.0, "bamboo": 2.3, "willow": 2.7, "moon": 2.5}  # higher keeps the butt stiffer, the tip whippier


RODS_ART = plugin_store.STORE_DIR / "assets" / "pond_cast" / "rods"
ROD_PICTURE = (15.0, 770.0, 35.0)  # in a rod's picture (800 x 100): where its butt and tip are, and how far down its middle
_RODS: dict[str, Any] = {}


def _rod(p, base, rest, tip, kind: str) -> tuple[float, float]:
    """The angler's rod, from its butt to its tip, in the same realistic finish as the lure and the ponds: a picture
    of a straight rod (tools/fish_art/rods.py: grip, reel seat, spinning reel, wraps and guides) cut into slices and
    laid along a curve. `rest` is where its tip sits with nothing on the line and `tip` where the pull has taken it:
    the butt stays put and the rod curves over more and more toward the tip, like a real blank under load. Returns
    where the tip really is (a bent rod is no longer than a straight one)."""
    from PySide6.QtCore import QRectF
    from PySide6.QtGui import QImage

    kind = kind if kind in ROD_FLEX else "twig"
    ax, ay = base[0], base[1]
    ux, uy, px, py = rest[0] - ax, rest[1] - ay, tip[0] - rest[0], tip[1] - rest[1]
    flex = ROD_FLEX[kind]
    reach, run, last = 1.0, 0.0, (ax, ay)  # stop where its length runs out
    full = math.hypot(ux, uy) * 1.03
    for i in range(1, 49):
        t = i / 48
        here = (ax + ux * t + px * t ** flex, ay + uy * t + py * t ** flex)
        step = math.hypot(here[0] - last[0], here[1] - last[1])
        if run + step >= full:
            reach = (i - 1 + (full - run) / (step or 1.0)) / 48
            break
        run, last = run + step, here
    steps = 36
    places = []
    for i in range(steps + 1):
        t = i / steps * reach
        places.append((ax + ux * t + px * t ** flex, ay + uy * t + py * t ** flex))
    image = _RODS.get(kind)
    if image is None:
        image = QImage(str(RODS_ART / f"{kind}.webp"))
        _RODS[kind] = image
    if image.isNull() or full < 2.0:
        return places[-1]
    butt, end, middle = ROD_PICTURE
    each = (end - butt) / steps  # of the picture, per slice
    fat = max(full / (end - butt), 0.42)  # seen small, it keeps enough thickness to read
    high = image.height()
    for i in range(steps):
        (x0, y0), (x1, y1) = places[i], places[i + 1]
        long = math.hypot(x1 - x0, y1 - y0)
        first = butt + each * i - (butt if i == 0 else 0.0)  # the first slice takes the butt cap with it
        wide = each + (butt if i == 0 else 0.0) + (image.width() - end if i == steps - 1 else 0.0)
        scale = long / each
        p.save()
        p.translate(x0, y0)
        p.rotate(math.degrees(math.atan2(y1 - y0, x1 - x0)))
        p.drawImage(QRectF(-(butt * scale if i == 0 else 0.0), -middle * fat, wide * scale + 0.7, high * fat),
                    image, QRectF(first, 0.0, wide + 0.7 / scale, high))
        p.restore()
    return places[-1]


def _line(p, tip, end, sag: float, alpha: int = 170, shake: float = 0.0, tint=None) -> None:
    """The fishing line from the rod's tip: it hangs in a curve when slack (sag), and runs straight and quivers
    (shake, in pixels) when a fish pulls. A thin dark edge keeps it readable over bright water and snow."""
    from PySide6.QtCore import QPointF, Qt
    from PySide6.QtGui import QColor, QPainterPath, QPen

    ax, ay, bx, by = tip[0], tip[1], end[0], end[1]
    long = math.hypot(bx - ax, by - ay) or 1.0
    nx, ny = -(by - ay) / long, (bx - ax) / long
    path = QPainterPath(QPointF(ax, ay))
    path.cubicTo(QPointF(ax + (bx - ax) * 0.33 + nx * shake, ay + (by - ay) * 0.33 + sag * 0.75 + ny * shake),
                 QPointF(ax + (bx - ax) * 0.70 - nx * shake, ay + (by - ay) * 0.70 + sag - ny * shake), QPointF(bx, by))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.setPen(QPen(QColor(10, 20, 24, alpha // 3), 3.2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
    p.drawPath(path)
    colour = QColor(tint) if tint is not None else QColor(255, 255, 255)
    colour.setAlpha(alpha)
    p.setPen(QPen(colour, 1.7, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
    p.drawPath(path)


LAND = (-4.0, -1.5)  # where a fish is brought in to, off the end of the dock


def _fish_at(clock: float, share: float, ice: bool = False, come: float = 0.85) -> tuple[float, float]:
    """Where a hooked fish is: it runs from side to side, and comes in toward the dock as the reeling goes (share 0-1).
    Under ice it can only tug at the hole."""
    share = max(0.0, min(1.0, share))
    if ice:
        return BOBBER[0] + 0.5 * math.sin(clock * 7.0), BOBBER[2] + 0.3 * math.sin(clock * 5.0 + 1.0)
    cx, cz = BOBBER[0] + (LAND[0] - BOBBER[0]) * share * come, BOBBER[2] + (LAND[1] - BOBBER[2]) * share * come
    run = 7.5 * (1 - 0.6 * share)
    return (cx + run * (math.sin(clock * 1.9) + 0.3 * math.sin(clock * 4.3 + 1.0)),
            cz + 0.42 * run * math.sin(clock * 1.3 + 0.8))


def _hud(p, pen, box, banner, bar) -> None:
    """The words over the bottom of the pond, on a floating dark plate: what is happening, and the fight's bar."""
    from PySide6.QtCore import QPointF, QRectF, Qt
    from PySide6.QtGui import QColor, QPainterPath, QPen, QPolygonF

    tall = 20 + sum(size + 12 for _w, size, _c, _b in banner) + (34 if bar else 0)
    plate = QRectF(box.x() + 14, box.bottom() - tall - 14, box.width() - 28, tall)
    shape = QPainterPath()
    shape.addRoundedRect(plate, 22, 22)
    p.fillPath(shape, QColor(10, 16, 14, 214))
    lead = QColor(banner[0][2])
    if lead == QColor(pen.text_color):
        lead = QColor(pen.accent)
    p.save()
    p.setClipPath(shape)
    p.fillRect(QRectF(plate.x(), plate.y(), 7, plate.height()), lead)
    p.restore()
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.setPen(QPen(QColor(255, 255, 255, 46), 1.2))
    p.drawPath(shape)
    y = plate.y() + 9
    for words, size, color, weight in banner:
        fitted = pen.fit(words, size, plate.width() - 48, weight)
        pen.text(QRectF(plate.x() + 24, y, plate.width() - 48, size + 10), words, fitted, color, Qt.AlignmentFlag.AlignCenter, weight)
        y += size + 12
    if not bar:
        return
    progress, need, helpers, tint = bar  # the fight: the fish is pulled along the track to the hook at its end
    track = QRectF(plate.x() + 34, y + 6, plate.width() - 230, 14)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(255, 255, 255, 40))
    p.drawRoundedRect(track, 7, 7)
    share = min(1.0, progress / need) if need else 0.0
    if need:
        for n in range(1, int(need)):  # a notch for each pull it takes
            x = track.x() + track.width() * n / need
            p.fillRect(QRectF(x - 0.75, track.y() + 3, 1.5, track.height() - 6), QColor(255, 255, 255, 70))
        fill = QRectF(track.x(), track.y(), max(14.0, track.width() * share), track.height())
        p.setBrush(tint)
        p.drawRoundedRect(fill, 7, 7)
    fx, fy = track.x() + max(22.0, track.width() * share), track.center().y()  # its tail stays on the track
    p.setBrush(QColor(255, 255, 255))
    p.drawEllipse(QPointF(fx, fy), 13, 8.5)  # a little fish, nose toward the hook
    p.drawPolygon(QPolygonF([QPointF(fx - 11, fy), QPointF(fx - 21, fy - 8), QPointF(fx - 21, fy + 8)]))
    p.setBrush(QColor(20, 26, 24))
    p.drawEllipse(QPointF(fx + 7, fy - 2), 1.8, 1.8)
    hook = QPainterPath(QPointF(track.right() + 14, track.y() - 6))
    hook.lineTo(QPointF(track.right() + 14, track.y() + 12))
    hook.arcTo(QRectF(track.right() + 2, track.y() + 6, 12, 12), 0, -200)
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.setPen(QPen(QColor(230, 236, 240), 2.4, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
    p.drawPath(hook)
    if not need:  # nobody can help with this one
        return
    chip = QRectF(plate.right() - 164, y - 2, 146, 30)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(tint.red(), tint.green(), tint.blue(), 70))
    p.drawRoundedRect(chip, 15, 15)
    pen.text(chip, f"{helpers} helping", 18, pen.text_color, Qt.AlignmentFlag.AlignCenter)


def _alert(p, pen, x: float, y: float, grow: float, color) -> None:
    """The "!" over the bobber when something bites."""
    from PySide6.QtCore import QPointF, QRectF, Qt
    from PySide6.QtGui import QColor, QFont, QPen

    if grow <= 0:
        return
    r = 26 * grow
    p.setPen(QPen(QColor(30, 30, 30, 160), 3))
    p.setBrush(QColor(color))
    p.drawEllipse(QPointF(x, y), r, r)
    pen.text(QRectF(x - r, y - r, 2 * r, 2 * r), "!", 38 * grow, QColor(30, 26, 20), Qt.AlignmentFlag.AlignCenter,
             QFont.Weight.Black, fit=False)


def _fish_image(caught: dict, width: int):
    """The catch's picture: a fish painted by pond_art, or a curio drawn as a solid shape."""
    row = pg.ROW_BY_ID.get(caught["id"])
    if row is None:
        return None
    if row.get("own"):  # the streamer's own picture, fitted to the width
        key = ("own", caught["id"], width)
        image = _CURIOS.get(key)
        if image is None:
            from PySide6.QtCore import Qt
            from PySide6.QtGui import QImage

            image = QImage(_OWN.get(caught["id"], ""))
            if image.isNull():
                return None
            image = image.scaled(width, int(width * 0.6), Qt.AspectRatioMode.KeepAspectRatio,
                                 Qt.TransformationMode.SmoothTransformation)
            if len(_CURIOS) > 6:
                _CURIOS.pop(next(iter(_CURIOS)))
            _CURIOS[key] = image
        return image
    if not row["curio"]:
        from sprigcast import pond_art

        return pond_art.picture(row, width)
    from sprigcast import pond_curios

    drawn = pond_curios.picture(caught["id"], width)
    if drawn is not None:
        return drawn
    key = ("curio", caught["id"], width)
    image = _CURIOS.get(key)
    if image is None:
        from PySide6.QtGui import QImage, QPainter

        from sprigcast.core import lowpoly as lp

        image = QImage(width, int(width * 0.6), QImage.Format.Format_ARGB32_Premultiplied)
        image.fill(0)
        q = QPainter(image)
        q.setRenderHint(QPainter.RenderHint.Antialiasing)
        camera = lp.Camera((0.0, 6.0, -30.0), (0.0, 0.0, 0.0), 30.0, (0.0, 0.0, float(width), width * 0.6))
        scene = lp.Scene(sun=(-0.35, 0.86, -0.36), ambient=0.62)
        fish_shape(scene, caught["id"], (0.0, -3.0, 0.0), 14.0)
        scene.draw(q, camera)
        q.end()
        if len(_CURIOS) > 6:
            _CURIOS.pop(next(iter(_CURIOS)))
        _CURIOS[key] = image
    return image


_CURIOS: dict[tuple, Any] = {}
CARD = (190.0, 122.0, 388.0, 446.0)  # the catch card, over the pond
CARD_STILL_S = 1.65  # by then it has popped in, been stamped and its Leaves are counted


def _catch_card(p, pen, v: dict[str, Any], settings: dict[str, Any], at: float, detail: float) -> None:
    """The catch card at one moment. Once it has popped in and counted up only its fish bobs (and a rare one's rays
    turn), so when the engine draws the card its paper and its words are kept."""
    x, y, w, h = CARD
    still = at >= CARD_STILL_S and v.get("left", 9.0) >= FADE_S and isinstance(p, drawn.Layered)
    shows = (repr(sorted(v["caught"].items())), (pen.text_color.rgba(), pen.accent.rgba(), pen.family),
             *(repr(v.get(k)) for k in ("name", "total", "helped", "page", "new", "record")))
    whole = (x - 0.17 * w - 4, y - 0.07 * h - 4, x + 1.17 * w + 4, y + 1.07 * h + 4)
    for layer in ("paper", "rays", "halo", "fish", "words", "sparks"):
        if still and layer in ("paper", "halo", "words"):
            p.part(f"card {layer}", shows, whole,
                   lambda q, layer=layer: _draw_card(q, sg.Pen(q, settings), v, at, detail, layer))
        else:
            _draw_card(p, pen, v, at, detail, layer)


def _draw_card(p, pen, v: dict[str, Any], at: float, detail: float, layer: str) -> None:
    """One layer of the catch card, back to front: its "paper" (with a glow round it), slow "rays" behind a rare fish,
    a "halo", the "fish", the "words" (rarity, name, who caught it, its length, weight and stars, the Leaves it gave,
    counting up, and the angler's Leaves now, with NEW! and Record! when they apply) and a rare one's "sparks"."""
    from PySide6.QtCore import QPointF, QRectF, Qt
    from PySide6.QtGui import (
        QColor,
        QFont,
        QLinearGradient,
        QPainterPath,
        QPen,
        QRadialGradient,
    )

    caught = v["caught"]
    tint = QColor(RARITY[caught["rarity"]][2])
    pop = _pop((at - 0.45) / 0.35)
    if pop <= 0:
        return
    pop = min(pop, 1 + (pop - 1) * 0.3)  # only a small bounce: the card stays on the pond
    fade = min(1.0, max(0.0, v.get("left", 9.0) / FADE_S))
    x, y, w, h = CARD
    cx, cy = x + w / 2, y + h / 2
    p.save()
    p.setOpacity(fade)
    p.translate(cx, cy)
    p.scale(pop, pop)
    p.translate(-cx, -cy)
    card = QRectF(x, y, w, h)
    shape = QPainterPath()
    shape.addRoundedRect(card, 28, 28)
    p.setPen(Qt.PenStyle.NoPen)
    if layer == "paper":
        glow = QRadialGradient(QPointF(cx, cy), w * 0.66)
        glow.setColorAt(0.6, QColor(tint.red(), tint.green(), tint.blue(), 90))
        glow.setColorAt(1.0, QColor(tint.red(), tint.green(), tint.blue(), 0))
        p.setBrush(glow)
        p.drawEllipse(QPointF(cx, cy), w * 0.66, h * 0.56)
        paper = QLinearGradient(card.topLeft(), card.bottomLeft())
        paper.setColorAt(0.0, QColor.fromRgbF(1 - (1 - tint.redF()) * 0.25, 1 - (1 - tint.greenF()) * 0.25,
                                              1 - (1 - tint.blueF()) * 0.25))
        paper.setColorAt(0.55, QColor(250, 248, 240))
        paper.setColorAt(1.0, QColor(244, 240, 228))
        p.setBrush(paper)
        p.drawPath(shape)
    rare = caught["rarity"] in ("epic", "legendary", "treasure")
    picture = QRectF(x + 22, y + 58, w - 44, 196)
    if layer == "rays" and (rare or caught["rarity"] == "rare"):  # slow rays behind the fish
        p.save()
        p.setClipRect(picture.adjusted(-10, -10, 10, 10))
        p.translate(picture.center())
        p.rotate((at * 18) % 360)
        p.setBrush(QColor(255, 255, 255, 90))
        for i in range(12):
            ray = QPainterPath(QPointF(0, 0))
            a, b = math.radians(i * 30), math.radians(i * 30 + 12)
            ray.lineTo(QPointF(260 * math.cos(a), 260 * math.sin(a)))
            ray.lineTo(QPointF(260 * math.cos(b), 260 * math.sin(b)))
            ray.closeSubpath()
            p.drawPath(ray)
        p.restore()
    if layer == "halo":
        halo = QRadialGradient(picture.center(), picture.width() * 0.5)
        halo.setColorAt(0.0, QColor(tint.red(), tint.green(), tint.blue(), 140))
        halo.setColorAt(1.0, QColor(tint.red(), tint.green(), tint.blue(), 0))
        p.setBrush(halo)
        p.drawEllipse(picture.center(), picture.width() * 0.5, picture.height() * 0.55)
    if layer == "fish":
        image = _fish_image(caught, int((picture.width() - 10) * detail))
        if image is not None:
            bob = math.sin(at * 2.4) * 4
            room = picture.adjusted(4, 4, -4, -4)
            tall = room.width() * image.height() / image.width()
            p.drawImage(QRectF(room.x(), room.center().y() - tall / 2 + bob, room.width(), tall), image)
    if layer == "words":
        p.save()
        p.setClipPath(shape)
        p.fillRect(QRectF(x, y, w, 46), tint)
        p.restore()
        pen.text(QRectF(x, y + 4, w, 40), caught["rarity"].upper(), 24, QColor(24, 24, 22), Qt.AlignmentFlag.AlignCenter,
                 QFont.Weight.Black)
        ink, soft = QColor(32, 36, 34), QColor(96, 100, 96)
        pen.text(QRectF(x + 16, y + 258, w - 32, 44), caught["name"], 34, ink, Qt.AlignmentFlag.AlignCenter,
                 QFont.Weight.Black)
        who = f"{'fished up' if caught.get('curio') else 'caught'} by {v.get('name', '')}"
        pen.text(QRectF(x + 16, y + 300, w - 32, 26), who, 18, soft, Qt.AlignmentFlag.AlignCenter, QFont.Weight.Bold)
        chips = [] if caught.get("curio") else [f"{caught['cm']} cm", f"{caught.get('kg', 0)} kg",
                                                "★" * caught.get("stars", 1) + "☆" * (3 - caught.get("stars", 1))]
        if chips:
            cw = (w - 56) / 3
            for i, words in enumerate(chips):
                chip = QRectF(x + 20 + i * (cw + 8), y + 334, cw, 34)
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(QColor(0, 0, 0, 22))
                p.drawRoundedRect(chip, 17, 17)
                gold = i == 2
                pen.text(chip, words, 20, QColor(196, 140, 30) if gold else ink, Qt.AlignmentFlag.AlignCenter,
                         QFont.Weight.Black)
        count = min(1.0, max(0.0, (at - 0.8) / 0.8))
        shown = round(caught["leaves"] * _ease_out(count))
        pen.text(QRectF(x + 16, y + 376, w - 32, 36), "Landed by the chat!" if caught.get("monster") else f"+{shown} Leaves",
                 30, QColor(60, 140, 50), Qt.AlignmentFlag.AlignCenter, QFont.Weight.Black)
        if v.get("total") and not v.get("helped"):
            pen.text(QRectF(x + 16, y + 410, w - 32, 24), f"{v.get('name', '')} has {v['total']:,} Leaves", 17, soft,
                     Qt.AlignmentFlag.AlignCenter, QFont.Weight.Bold)
        if v.get("helped"):  # who reeled, and each one's share
            for shown_n in (3, 2, 1):  # as many helpers as fit at a readable size, long names cut short
                names = [(n if len(n) <= 14 else n[:13].rstrip(" _-") + "…", got) for n, _p, got in v["helped"][:shown_n]]
                more = len(v["helped"]) - len(names)
                words = "Helpers: " + " · ".join(f"{n} +{got}" for n, got in names) + (f" +{more} more" if more > 0 else "")
                if pen.width(words, 14, QFont.Weight.Bold) <= w - 40:
                    break
            pen.text(QRectF(x + 20, y + 408, w - 40, 22), words, 17, QColor(60, 140, 50), Qt.AlignmentFlag.AlignCenter,
                     QFont.Weight.Bold)
        p.setBrush(Qt.BrushStyle.NoBrush)  # the card's edge goes on before the stamps, so it never cuts across them
        p.setPen(QPen(tint, 5))
        p.drawPath(shape)
        if v.get("page") in pg.SPOTS:  # a ribbon on the card's bottom edge, inside the pond's picture
            ribbon = QRectF(cx - 150, y + h - 14, 300, 30)
            p.setPen(QPen(QColor(RARITY["legendary"][2]), 2))
            p.setBrush(QColor(24, 28, 26, 240))
            p.drawRoundedRect(ribbon, 15, 15)
            pen.text(ribbon.adjusted(12, 0, -12, 0), f"{pg.SPOTS[v['page']]['name']} page done!", 19,
                     QColor(RARITY["legendary"][2]), Qt.AlignmentFlag.AlignCenter, QFont.Weight.Black)
        stamp = _pop((at - 0.9) / 0.3)
        for words, color, sx, turn, shown_ in (("NEW!", QColor(230, 60, 60), x + 12, -14, v.get("new")),
                                               ("RECORD!", QColor(236, 176, 40), x + w - 12, 12, v.get("record"))):
            if not shown_ or stamp <= 0:
                continue
            p.save()
            p.translate(sx, y + 64)
            p.rotate(turn)
            p.scale(stamp, stamp)
            width = 112 if words == "NEW!" else 156  # the burst is as wide as its word needs, so no letter is cut
            star = QPainterPath()
            for i in range(24):
                r = (width / 2) * (1.0 if i % 2 == 0 else 0.84)
                a = math.pi * 2 * i / 24
                pt = QPointF(r * math.cos(a), r * 0.62 * math.sin(a))
                star.moveTo(pt) if i == 0 else star.lineTo(pt)
            star.closeSubpath()
            p.setPen(QPen(QColor(255, 255, 255), 3))
            p.setBrush(color)
            p.drawPath(star)
            room = width * 0.66
            pen.text(QRectF(-width / 2, -20, width, 40), words, pen.fit(words, 22, room, QFont.Weight.Black),
                     QColor(255, 255, 255), Qt.AlignmentFlag.AlignCenter, QFont.Weight.Black)
            p.restore()
    if rare and layer == "sparks":  # sparkles round the card
        for i in range(8):
            a = at * 1.3 + i * math.pi / 4
            sx, sy = cx + math.cos(a) * w * 0.56, cy + math.sin(a) * h * 0.53
            s = 7 + 4 * math.sin(at * 5 + i)
            if not (SCENE[1] + 16 < sy < SCENE[1] + SCENE[3] - 16):  # one that would leave the pond's picture hides
                continue
            spark = QPainterPath(QPointF(sx, sy - s))
            for dx, dy in ((0.25, -0.25), (1, 0), (0.25, 0.25), (0, 1), (-0.25, 0.25), (-1, 0), (-0.25, -0.25), (0, -1)):
                spark.lineTo(QPointF(sx + dx * s, sy + dy * s))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(255, 246, 200, 230))
            p.drawPath(spark)
    p.restore()


def _weather(p, box, v: dict[str, Any], camera=None) -> None:
    """Rain with rings where it lands, a storm's heavier slanted rain and lightning, snow in three depths, drifting
    fog banks, and wind: streaks, blown leaves and ruffled water. A few dozen plain shapes each, nothing blurred."""
    from PySide6.QtCore import QPointF, QRectF, Qt
    from PySide6.QtGui import QColor, QPen

    weather, clock = v.get("weather", "clear"), float(v.get("clock") or 0.0)
    w, h, x0, y0 = box.width(), box.height(), box.x(), box.y()
    camera = camera or _camera()
    open_water = not (v.get("season") == "winter" and v.get("spot") != "cove")  # not iced over

    def on_water(rng: random.Random) -> tuple[float, float, float]:
        """A place on the pond (and how big things look there), spread evenly over it; off the picture when it is
        behind the camera."""
        turn, out = rng.uniform(0, math.tau), math.sqrt(rng.uniform(0.0, 0.72))
        spot = (POND_A * out * math.cos(turn), 0.0, POND_B * out * math.sin(turn))
        if float(camera.project((spot,))[1][0]) < 2.0:
            return -9999.0, -9999.0, 0.0
        return camera.point(*spot)

    if weather in ("rain", "storm"):
        storm = weather == "storm"
        gust = math.sin(clock * 0.7) * 0.5 + 0.5 if storm else 0.0
        slant = 0.18 + (0.34 + 0.2 * gust if storm else 0.0)
        rng = random.Random(4)
        for layer, (count, alpha, wide, long) in enumerate(((60, 70, 1.0, 11), (50 if not storm else 90, 120, 1.5, 17))):
            p.setPen(QPen(QColor(220, 236, 250, alpha), wide))
            for _ in range(count):
                start, speed = rng.uniform(0, w + 160), rng.uniform(520, 760) * (0.8 + 0.3 * layer) * (1.25 if storm else 1.0)
                y = (rng.uniform(0, h) + clock * speed) % (h + 30) - 15
                x = (start - clock * speed * slant) % (w + 160) - 80
                p.drawLine(QPointF(x0 + x, y0 + y), QPointF(x0 + x - long * slant, y0 + y + long))
        p.setBrush(Qt.BrushStyle.NoBrush)
        rng = random.Random(6)
        for _ in range((18 if not storm else 30) if open_water else 0):  # rings where drops land on the water
            px, py, size = on_water(rng)
            age = ((clock + rng.uniform(0, 2)) / rng.uniform(0.7, 1.3)) % 1.0
            p.setPen(QPen(QColor(232, 244, 252, int(170 * (1 - age))), 1.2))
            p.drawEllipse(QPointF(px, py), (0.2 + 1.0 * age) * size, (0.08 + 0.38 * age) * size)
        if storm:
            beat = (clock * 10) % 97
            if beat < 1.2 or 2.4 < beat < 3.0:  # lightning: a flash, then a fainter second one
                p.fillRect(box, QColor(255, 255, 255, 90 if beat < 1.2 else 50))
    elif weather == "snow":
        rng = random.Random(5)
        p.setPen(Qt.PenStyle.NoPen)
        for count, alpha, size, fall in ((46, 120, 1.3, 22), (40, 190, 2.2, 38), (16, 235, 3.6, 60)):
            p.setBrush(QColor(255, 255, 255, alpha))
            for _ in range(count):
                start, speed, r = rng.uniform(0, w), rng.uniform(0.8, 1.25) * fall, rng.uniform(0.75, 1.25) * size
                y = (rng.uniform(0, h) + clock * speed) % h
                x = (start + math.sin(clock * 0.8 + start) * (8 + size * 3) + clock * 7) % w
                p.drawEllipse(QPointF(x0 + x, y0 + y), r, r)
    elif weather == "fog":
        p.setPen(Qt.PenStyle.NoPen)
        for i in range(5):
            x = (clock * (9 + i * 5) + i * 230) % (w + 520) - 260
            p.setBrush(QColor(236, 240, 238, 30 + 6 * (i % 3)))
            p.drawEllipse(QPointF(x0 + x, y0 + h * (0.34 + 0.13 * i)), 250 + 30 * (i % 2), 34 + 9 * i)
    elif weather == "wind":
        gust = 0.6 + 0.4 * math.sin(clock * 0.9)
        rng = random.Random(7)
        for _ in range(14):  # long faint streaks rushing across
            start, y, speed, long = rng.uniform(0, w + 300), rng.uniform(0.06, 0.94), rng.uniform(380, 620), rng.uniform(50, 130)
            x = (start + clock * speed) % (w + 300) - 150
            wave = math.sin(clock * 2.0 + start) * 5
            p.setPen(QPen(QColor(255, 255, 255, int(46 * gust)), 1.3, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            p.drawLine(QPointF(x0 + x, y0 + y * h + wave), QPointF(x0 + x + long, y0 + y * h + wave - 3))
        p.setBrush(Qt.BrushStyle.NoBrush)
        for i in range(26 if open_water else 0):  # the water ruffles: short bright dashes that slide downwind and fade
            px, py, size = on_water(rng)
            age = (clock * rng.uniform(0.5, 0.9) + i * 0.37) % 1.0
            p.setPen(QPen(QColor(244, 250, 252, int(150 * math.sin(age * math.pi) * gust)), 1.3,
                          Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            p.drawLine(QPointF(px + (age - 0.5) * 1.4 * size, py), QPointF(px + (age - 0.5) * 1.4 * size + 1.1 * size, py))
        season = v.get("season", "summer")
        leaves = {"fall": ((214, 120, 40), (196, 70, 38), (226, 170, 54)), "winter": ((250, 252, 255),),
                  "spring": ((250, 190, 208), (255, 226, 234))}.get(season, ((96, 150, 70), (140, 176, 82)))
        p.setPen(Qt.PenStyle.NoPen)
        for i in range(16 if season != "winter" else 30):  # leaves (petals in spring, snow dust in winter) tumbling by
            start, lane, speed = rng.uniform(0, w + 80), rng.uniform(0.05, 0.9), rng.uniform(170, 300)
            x = (start + clock * speed) % (w + 80) - 40
            y = lane * h + math.sin(clock * 2.4 + start) * 16 + math.sin(clock * 0.6 + i) * 22
            red, green, blue = leaves[i % len(leaves)]
            p.setBrush(QColor(red, green, blue, 220))
            if season == "winter":
                p.drawEllipse(QPointF(x0 + x, y0 + y), 1.6, 1.6)
                continue
            p.save()
            p.translate(x0 + x, y0 + y)
            p.rotate((clock * 300 + i * 50) % 360)
            p.drawEllipse(QRectF(-4.6, -2.0 * abs(math.cos(clock * 5 + i)) - 0.5, 9.2, 4.0 * abs(math.cos(clock * 5 + i)) + 1.0))
            p.restore()


def _sheet(p, pen, box, sheet: dict[str, Any], detail: float) -> None:
    """The Fishing Book (six fish a page: picture, length, weight, stars, how many, where and when) or a size board,
    on paper over the pond."""
    from PySide6.QtCore import QRectF, Qt
    from PySide6.QtGui import QColor, QFont

    left, center, right = Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, Qt.AlignmentFlag.AlignCenter, \
        Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
    black, bold = QFont.Weight.Black, QFont.Weight.Bold
    ink, soft = QColor(32, 36, 34), QColor(92, 96, 90)
    paper = QRectF(box.x() + 16, box.y() + 14, box.width() - 32, box.height() - 28)
    p.fillRect(box, QColor(8, 14, 14, 110))
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(250, 247, 236))
    p.drawRoundedRect(paper, 22, 22)

    def picture(kind: str, room: QRectF) -> None:
        if kind not in pg.ROW_BY_ID:
            return
        image = _fish_image({"id": kind}, max(8, int(room.width() * detail)))
        if image is None:
            return
        k = min(room.width() / image.width(), room.height() / image.height())
        w, h = image.width() * k, image.height() * k
        p.drawImage(QRectF(room.center().x() - w / 2, room.center().y() - h / 2, w, h), image)

    x, y, w = paper.x() + 22, paper.y() + 12, paper.width() - 44
    if sheet["kind"] != "book":
        pen.text(QRectF(x, y, w, 44), sheet["title"], 32, ink, left, black)
        for i, (name, what, much, kind) in enumerate(sheet["rows"][:5]):
            row = QRectF(x, y + 58 + i * 74, w, 66)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(0, 0, 0, 14))
            p.drawRoundedRect(row, 16, 16)
            pen.text(QRectF(row.x() + 12, row.y(), 40, 66), str(i + 1), 30, QColor(190, 134, 24) if i == 0 else soft,
                     center, black)
            shift = 64
            if kind:
                picture(kind, QRectF(row.x() + 62, row.y() + 5, 104, 56))
                shift = 182
            room = row.width() - shift - 170
            pen.text(QRectF(row.x() + shift, row.y() + 7, room, 30), pen.short(name, 18, room, black),
                     max(18, pen.fit(name, 23, room, black)), ink, left, black, fit=False)
            pen.text(QRectF(row.x() + shift, row.y() + 35, room, 24), what, pen.fit(what, 17, room, bold), soft, left, bold)
            pen.text(QRectF(row.right() - 166, row.y(), 150, 66), much, 26, QColor(46, 122, 44), right, black)
        return
    title = f"{sheet['who']}'s Fishing Book"
    pen.text(QRectF(x, y, w - 150, 40), title, pen.fit(title, 28, w - 150, black), ink, left, black)
    pen.text(QRectF(x + w - 150, y, 150, 40), f"{sheet['found']} of {sheet['of']}", 21, soft, right, bold)
    single = len(sheet["rows"]) == 1 and sheet["turns"] == 1
    for i, (kind, name, rarity, cm, kg, stars, n, day, spot, helped) in enumerate(sheet["rows"]):
        cell = QRectF(x, y + 50, w, 372) if single else \
            QRectF(x + (i % 3) * (w + 10) / 3, y + 48 + (i // 3) * 190, (w - 20) / 3, 182)
        big = 1.55 if single else 1.0
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(0, 0, 0, 13))
        p.drawRoundedRect(cell, 14, 14)
        p.setBrush(QColor(RARITY[rarity][2]))
        p.drawRoundedRect(QRectF(cell.x() + 12, cell.y() + 8, cell.width() - 24, 5), 2.5, 2.5)
        top = cell.height() * (0.44 if single else 0.42)
        picture(kind, QRectF(cell.x() + 14, cell.y() + 18, cell.width() - 28, top - 4))
        lines = [(name, 18, ink, black), (f"{cm} cm · {kg} kg", 17, QColor(46, 122, 44), black),
                 (("★" * stars + "☆" * (3 - stars) + "  " if stars else "") + f"Caught {n}", 15, soft, bold),
                 (" · ".join(t for t in (spot, day) if t), 14, soft, bold)]
        if single and kind in ROW_BY_ID:
            lines.append(("Bites " + _when_line(kind).split(" bites ", 1)[-1], 13, soft, bold))
        if single and helped:
            cut = [n if len(n) <= 16 else n[:15].rstrip(" _-") + "…" for n in helped[:3]]
            lines.append(("Reeled in with " + ", ".join(cut) + (f" +{len(helped) - 3}" if len(helped) > 3 else ""),
                          14, soft, bold))
        at = cell.y() + 18 + top
        for words, size, color, weight in lines:
            fitted = pen.fit(words, size * big, cell.width() - 16, weight)
            pen.text(QRectF(cell.x() + 8, at, cell.width() - 16, (size + 5) * big), words, fitted, color, center, weight)
            at += (size + 5) * big
    if sheet["turns"] > 1:
        pen.text(QRectF(x, paper.bottom() - 26, w, 22), f"Page {sheet['turn']} of {sheet['turns']}", 14, soft, center, bold)


def _chip(p, pen, x: float, y: float, words: str, tint, size: float = 18) -> float:
    """A small rounded label over the pond; returns its width."""
    from PySide6.QtCore import QRectF, Qt
    from PySide6.QtGui import QColor, QFont

    wide = min(420.0, pen.width(words, size, QFont.Weight.Bold) + 36)
    plate = QRectF(x, y, wide, size + 16)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(10, 16, 14, 205))
    p.drawRoundedRect(plate, plate.height() / 2, plate.height() / 2)
    p.setBrush(QColor(tint))
    p.drawEllipse(QRectF(x + 9, y + plate.height() / 2 - 5, 10, 10))
    pen.text(QRectF(x + 25, y, wide - 33, plate.height()), words, size, QColor(255, 255, 255),
             Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, QFont.Weight.Bold)
    return wide


def _events(p, pen, box, v: dict[str, Any], detail: float) -> None:
    """What viewers set going for the whole pond (Bits in the Twitch extension), drawn inside the pond's window: the
    chips for a frenzy and Bait for All, who did what (a few seconds), a splash over the screen, a giant fish
    swimming by. Plain shapes and one fish picture, drawn only while they show."""
    from PySide6.QtCore import QPointF, QRectF, Qt
    from PySide6.QtGui import QColor, QFont, QPainterPath, QPen

    x, y = box.x() + 16, box.y() + 14
    if v.get("frenzy") and v.get("frenzy_left"):
        x += _chip(p, pen, x, y, f"Feeding Frenzy · {sg.clock(v['frenzy_left'])}", QColor(RARITY["epic"][2])) + 8
    if v.get("gift"):
        _chip(p, pen, x, y, f"Free {v['gift'][0]} on your next cast · {v['gift'][1]} min", QColor("#7fd36b"))
    prank = v.get("prank")
    if prank:
        kind, t, by, fish = prank
        if kind == "fish":
            long = PRANK_S["fish"]
            picture = _fish_image({"id": fish}, int(640 * detail)) if fish else None
            if picture is not None and not picture.isNull():
                u = t / long
                wide = box.width() * 0.86
                tall = wide * picture.height() / picture.width()
                cx = box.right() + wide / 2 - (box.width() + wide) * u  # the pictures face left: it swims right to left
                cy = box.center().y() - 10 + 16 * math.sin(t * 2.4)
                p.save()
                p.translate(cx, cy)
                p.rotate(3.5 * math.sin(t * 2.4 + 1.2))
                p.setOpacity(0.28)  # its shadow on the water
                p.drawImage(QRectF(-wide / 2 + 14, -tall / 2 + 26, wide, tall), picture)
                p.setOpacity(1.0)
                p.drawImage(QRectF(-wide / 2, -tall / 2, wide, tall), picture)
                p.restore()
                rng = random.Random(7)
                p.setPen(Qt.PenStyle.NoPen)
                for n in range(14):  # bubbles in its wake
                    age = (t * 1.3 + n * 0.37) % 1.6
                    bx = cx + wide * 0.42 + rng.uniform(0, 120) + age * 50
                    by_ = cy + rng.uniform(-60, 60) - age * 34
                    if box.left() < bx < box.right():
                        p.setBrush(QColor(255, 255, 255, int(150 * max(0.0, 1 - age / 1.6))))
                        p.drawEllipse(QPointF(bx, by_), 3 + 5 * rng.random(), 3 + 5 * rng.random())
        else:  # a wave slaps the screen, then drops run down the glass
            long = PRANK_S["splash"]
            rise = min(1.0, t / 0.35)
            fall = max(0.0, (t - 0.55) / 0.9)
            if fall < 1.0:
                top = box.bottom() - box.height() * 1.05 * _ease_out(rise) + box.height() * 1.2 * fall * fall
                wave = QPainterPath(QPointF(box.left(), box.bottom() + 2))
                wave.lineTo(box.left(), top)
                for n in range(1, 13):
                    wx = box.left() + box.width() * n / 12
                    wave.quadTo(wx - box.width() / 24, top - 26 - 18 * math.sin(n * 1.7 + t * 9), wx, top + 10 * math.sin(n * 2.3))
                wave.lineTo(box.right(), box.bottom() + 2)
                wave.closeSubpath()
                p.setPen(QPen(QColor(255, 255, 255, 200), 5))
                p.setBrush(QColor(120, 190, 235, 190))
                p.drawPath(wave)
            rng = random.Random(11)
            fade = max(0.0, min(1.0, (long - t) / 0.8)) * min(1.0, max(0.0, (t - 0.3) / 0.3))
            p.setPen(Qt.PenStyle.NoPen)
            for _n in range(46):
                dx, dy = box.left() + rng.uniform(0.02, 0.98) * box.width(), box.top() + rng.uniform(0.0, 0.8) * box.height()
                size, speed = rng.uniform(7, 26), rng.uniform(14, 70)
                dy = min(box.bottom() - size, dy + speed * max(0.0, t - 0.4) * (0.4 + size / 26))
                p.setBrush(QColor(150, 205, 240, int(120 * fade)))
                p.drawEllipse(QPointF(dx, dy), size * 0.8, size)
                p.setBrush(QColor(255, 255, 255, int(190 * fade)))
                p.drawEllipse(QPointF(dx - size * 0.25, dy - size * 0.35), size * 0.2, size * 0.26)
        if t < min(long, 4.5):
            words = f"{by} sent a giant fish swimming by!" if kind == "fish" else f"{by} splashed the screen!"
            grow = _pop(min(1.0, t / 0.3)) * max(0.0, min(1.0, (min(long, 4.5) - t) / 0.4))
            if grow > 0.02:
                wide = min(box.width() - 60, 560.0)
                plate = QRectF(box.center().x() - wide / 2, box.y() + 58, wide, 46)
                p.setOpacity(min(1.0, grow))
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(QColor(10, 16, 14, 220))
                p.drawRoundedRect(plate, 23, 23)
                pen.text(plate.adjusted(18, 0, -18, 0), words, 24, QColor("#8fd3ff"), Qt.AlignmentFlag.AlignCenter, QFont.Weight.Black)
                p.setOpacity(1.0)
    toast = v.get("toast")
    if toast and not prank:
        words, t, long = toast
        grow = _pop(min(1.0, t / 0.3)) * max(0.0, min(1.0, (long - t) / 0.5))
        if grow > 0.02:
            wide = min(box.width() - 60, 560.0)
            plate = QRectF(box.center().x() - wide / 2, box.y() + 58, wide, 46)
            p.setOpacity(min(1.0, grow))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(10, 16, 14, 220))
            p.drawRoundedRect(plate, 23, 23)
            p.setBrush(QColor("#9146ff"))
            p.drawEllipse(QRectF(plate.x() + 14, plate.center().y() - 7, 14, 14))
            pen.text(plate.adjusted(38, 0, -18, 0), words, 24, QColor(255, 255, 255), Qt.AlignmentFlag.AlignCenter, QFont.Weight.Black)
            p.setOpacity(1.0)


PAINTED = os.environ.get("SPRIGCAST_POND_PAINTED", "") == "1"  # paint the whole card even with the native engine


def _known(v: dict[str, Any]) -> dict[str, Any]:
    return {**v, "spot": v.get("spot") if v.get("spot") in pg.SPOTS else "garden",
            "season": v.get("season") if v.get("season") in pg.SEASONS else "summer",
            "time": v.get("time") if v.get("time") in pg.TIMES else "day"}


def listed(parts: drawn.Parts, v: dict[str, Any], settings: dict[str, Any], detail: float = 1.0) -> drawn.Drawn:
    """The same card as paint(), as a list the engine draws: the pond, the angler, the rod and the fish are placed by
    it, and only the rings, drops and words are painted (user 2026-12-30). `parts` keeps what holds still."""
    v = _known(v)
    p = drawn.Layered(parts, W, H, detail)
    try:
        base = _base(v, settings, detail)
        p.drawn.image(f"base:{base.cacheKey()}", base, 0, 0, W, H)
        _moving(p, v, settings, detail)
        return p.finish()
    finally:  # a painter left open on a picture brings SprigCast down
        p.end()


def _part(p, name: str, shows, box, paint) -> None:
    """paint(p), a bit of the card that holds still while `shows` is the same: kept when the engine draws the card."""
    if isinstance(p, drawn.Layered):
        p.part(name, shows, box, paint)
    else:
        paint(p)


def paint(v: dict[str, Any], settings: dict[str, Any], detail: float = 1.0):
    """The card at one moment: the still parts copied, the moving parts drawn over them."""
    from PySide6.QtGui import QPainter

    v = _known(v)
    if _small(settings):
        return _paint_small(v, settings, detail)
    image = _base(v, settings, detail).copy()
    p = QPainter(image)
    try:
        if detail != 1.0:
            p.scale(image.width() / W, image.height() / H)
        _moving(p, v, settings, detail)
    finally:  # a painter left open on a picture brings SprigCast down
        p.end()
    return image


_ROUND: dict[tuple, Any] = {}  # the small card's round look at the pond, one for each spot, season and time


def _porthole(spot: str, season: str, daytime: str, detail: float):
    """The pond in a circle for the small card, cut once from the big picture."""
    from PySide6.QtCore import QRectF, Qt
    from PySide6.QtGui import QImage, QPainter, QPainterPath

    key = (spot, season, daytime, detail)
    image = _ROUND.get(key)
    if image is None:
        side = max(8, round(108 * detail))
        image = QImage(side, side, QImage.Format.Format_ARGB32_Premultiplied)
        image.fill(Qt.GlobalColor.transparent)
        pond = pond_picture(detail, spot, season, daytime)
        q = QPainter(image)
        q.setRenderHint(QPainter.RenderHint.Antialiasing)
        q.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        circle = QPainterPath()
        circle.addEllipse(QRectF(0, 0, side, side))
        q.setClipPath(circle)
        cut = pond.height() * 0.62  # the water and the bank behind it
        q.drawImage(QRectF(0, 0, side, side), pond, QRectF(pond.width() * 0.56 - cut / 2, pond.height() * 0.2, cut, cut))
        q.end()
        if len(_ROUND) > 3:
            _ROUND.pop(next(iter(_ROUND)))
        _ROUND[key] = image
    return image


def _paint_small(v: dict[str, Any], settings: dict[str, Any], detail: float):
    """Card Size: Small. One strip: the pond (or the catch) on the left, two lines and a fight's bar beside it."""
    from PySide6.QtCore import QPointF, QRectF, Qt
    from PySide6.QtGui import QColor, QFont, QPainterPath, QPen

    from sprigcast.core.style import qcolor

    image, p = painted.canvas(SMALL_W, SMALL_H, detail)
    pen = sg.Pen(p, settings)
    black, bold = QFont.Weight.Black, QFont.Weight.Bold
    phase, at, clock = v.get("phase", "idle"), float(v.get("at") or 0.0), float(v.get("clock") or 0.0)
    name = str(v.get("name") or "")
    sheet = v.get("sheet")
    edge, picture, stamp, bar = QColor(143, 209, 106, 90), None, "", None
    lines: list[tuple[str, float, Any, Any]] = []
    if sheet and sheet.get("rows"):
        row = sheet["rows"][0]
        if sheet["kind"] == "book":
            kind, what, rarity, cm, kg, _stars, n = row[:7]
            edge = QColor(RARITY[rarity][2])
            lines = [(f"{sheet['who']}'s Fishing Book · {sheet['found']} of {sheet['of']}", 17, pen.dim, bold),
                     (what, 26, pen.text_color, black),
                     (f"{cm} cm · {kg} kg · caught {n}", 18, pen.accent, bold)]
        else:
            who, what, much, kind = row
            lines = [(sheet["title"], 17, pen.dim, bold), (f"{sheet['row']}. {who}", 26, pen.text_color, black),
                     (" · ".join(t for t in (much, what) if t), 18, pen.accent, bold)]
        picture = {"id": kind} if kind in pg.ROW_BY_ID else None
    elif phase == "leap":
        caught = v["caught"]
        edge = picture_tint = QColor(RARITY[caught["rarity"]][2])
        picture = caught
        stamp = "RECORD!" if v.get("record") else "NEW!" if v.get("new") else ""
        shown = round(caught["leaves"] * _ease_out(min(1.0, max(0.0, (at - 0.3) / 0.8))))
        size = "" if caught.get("curio") else f"{caught['cm']} cm · {caught.get('kg', 0)} kg · "
        lines = [(f"{name} {'fished up' if caught.get('curio') else 'caught'}", 17, pen.dim, bold),
                 (caught["name"], 26, picture_tint, black), (f"{size}+{shown} Leaves", 18, pen.text_color, bold)]
    elif phase == "lost":
        how, fish_name, rarity = v["lost"]
        edge = QColor(RARITY.get(rarity, RARITY["common"])[2])
        lines = [("SNAP! The line broke" if how == "snapped" else "It got away…", 24, pen.text_color, black),
                 (f"It was {pg.an(fish_name)}", 18, edge, bold)]
    elif phase == "fight":
        progress, need, left, helpers, rarity = v["fight"]
        edge = QColor(RARITY.get(rarity, RARITY["common"])[2])
        lines = [(f"{name} hooked something {rarity}!", 22, edge, black),
                 (f"Help: type !{_reel_word(settings)} · {sg.clock(left)}" if need else f"Hold on… {sg.clock(left)}", 18,
                  pen.text_color, bold)]
        bar = (progress, need, helpers)
    elif name and phase in ("cast", "wait", "bite"):
        lines = [("A bite!" if phase == "bite" else f"{name} is fishing…", 24,
                  QColor("#ffd24a") if phase == "bite" else pen.text_color, black),
                 ("Feeding frenzy!" if v.get("frenzy") else pg.SPOTS[v["spot"]]["name"], 18,
                  QColor(RARITY["epic"][2]) if v.get("frenzy") else pen.dim, bold)]
    else:
        lines = [(f"Next up: {v['line'][0]}" if v.get("line") else str(settings.get("title") or "Pond Cast"), 24,
                  pen.text_color, black), (_how_line(settings), 18, pen.dim, bold)]
    fade = min(1.0, max(0.0, v.get("left", 9.0) / FADE_S))
    p.setOpacity(fade)
    card = QRectF(3, 3, SMALL_W - 6, SMALL_H - 6)
    p.setBrush(qcolor(str(settings.get("card_color") or "#151c19e8")))
    p.setPen(QPen(edge, 3))
    p.drawRoundedRect(card, 34, 34)
    left = 134.0
    shot = _fish_image(picture, int(152 * detail)) if picture is not None else None
    if shot is not None:  # the catch, popping in over a soft glow of its rarity
        left = 178.0
        room = QRectF(16, 14, 152, SMALL_H - 28)
        k = min(room.width() / shot.width(), room.height() / shot.height()) * (_pop(at / 0.35) if phase == "leap" else 1.0)
        w, h = shot.width() * k, shot.height() * k
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(255, 255, 255, 26))
        p.drawRoundedRect(QRectF(12, 12, 158, SMALL_H - 24), 26, 26)
        bob = math.sin(at * 2.4) * 2 if phase == "leap" else 0.0
        p.drawImage(QRectF(room.center().x() - w / 2, room.center().y() - h / 2 + bob, w, h), shot)
    elif picture is None:
        circle = QRectF(12, 12, 108, 108)
        p.drawImage(circle, _porthole(v["spot"], v["season"], v["time"], detail))
        if name:
            _small_bobber(p, circle, phase, at, clock, float(v.get("bite_in", 9.0)), edge)
    tall = sum(size * 1.32 for _w, size, _c, _b in lines) + (22 if bar else 0)
    y, wide = (SMALL_H - tall) / 2, SMALL_W - left - 20
    for words, size, color, weight in lines:
        pen.text(QRectF(left, y, wide, size * 1.32), words, size, color, weight=weight)
        y += size * 1.32
    if bar:
        progress, need, helpers = bar
        words = f"{helpers} helping"
        room = pen.width(words, 15, bold) + 10
        track = QRectF(left, y + 7, wide - room, 12)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(255, 255, 255, 46))
        p.drawRoundedRect(track, 6, 6)
        if need:
            p.setBrush(edge)
            p.drawRoundedRect(QRectF(track.x(), track.y(), max(12.0, track.width() * min(1.0, progress / need)), 12), 6, 6)
        pen.text(QRectF(track.right() + 10, y + 2, room, 22), words, 15, pen.text_color, weight=bold)
    if stamp and at > 0.5:
        k = _pop((at - 0.5) / 0.3)
        color = QColor(230, 60, 60) if stamp == "NEW!" else QColor(200, 134, 20)
        width = pen.width(stamp, 14, black) + 18
        p.translate(QPointF(16 + width / 2, 20))
        p.rotate(-6)
        p.scale(k, k)
        tag = QPainterPath()
        tag.addRoundedRect(QRectF(-width / 2, -11, width, 22), 11, 11)
        p.fillPath(tag, color)
        pen.text(QRectF(-width / 2, -11, width, 22), stamp, 14, QColor(255, 255, 255), Qt.AlignmentFlag.AlignCenter, black)
    p.end()
    return image


def _small_bobber(p, circle, phase: str, at: float, clock: float, bite_in: float, tint) -> None:
    """The bobber on the small card's round pond: it lands, bobs, dips before a bite and thrashes in a fight."""
    from PySide6.QtCore import QPointF, QRectF, Qt
    from PySide6.QtGui import QColor, QPen

    if phase in ("lost", "leap"):
        return
    x, water = circle.center().x(), circle.center().y() + 16
    y, sunk = water, 0.0
    if phase == "cast":
        u = _ease_out(min(1.0, at / pg.CAST_S))
        x, y = circle.x() + 14 + (x - circle.x() - 14) * u, water - 40 * math.sin(u * math.pi)
    elif phase == "wait":
        y += 1.6 * math.sin(clock * 3.7)
        sunk = 7 * sum(math.exp(-((bite_in - n) / 0.12) ** 2) for n in (1.6, 0.7))
    else:
        sunk = 9
        if phase == "fight":
            x += 15 * math.sin(clock * 2.3)
    if phase != "cast":
        p.setBrush(Qt.BrushStyle.NoBrush)
        for i in range(2):
            grow = (clock * (0.45 if phase == "wait" else 1.4) + i / 2) % 1.0
            p.setPen(QPen(QColor(255, 255, 255, int(170 * (1 - grow))), 1.8))
            p.drawEllipse(QPointF(x, water + 5), 6 + 20 * grow, 2.5 + 8 * grow)
    p.setPen(Qt.PenStyle.NoPen)
    p.save()
    p.setClipRect(QRectF(circle.x(), circle.y(), circle.width(), water + 6 - circle.y()), Qt.ClipOperation.IntersectClip)
    p.setBrush(QColor(250, 250, 246))
    p.drawEllipse(QPointF(x, y + sunk), 8, 8)
    p.setBrush(QColor("#e8503a") if phase != "fight" else tint)
    p.drawPie(QRectF(x - 8, y + sunk - 8, 16, 16), 0, 180 * 16)
    p.restore()


def _moving(p, v: dict[str, Any], settings: dict[str, Any], detail: float) -> None:
    from PySide6.QtCore import QPointF, QRectF, Qt
    from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen

    from sprigcast.core import lowpoly as lp

    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setRenderHint(QPainter.RenderHint.TextAntialiasing)
    p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    pen = sg.Pen(p, settings)
    box = QRectF(*SCENE)
    inside = (box.x(), box.y(), box.right(), box.bottom())
    look_of = (pen.text_color.rgba(), pen.accent.rgba(), pen.family)
    window = QPainterPath()
    window.addRoundedRect(box, 30, 30)
    p.save()
    p.setClipPath(window)
    bx, _by, bz = BOBBER
    ice = v.get("season") == "winter" and v.get("spot") != "cove"  # fishing through a hole
    phase, at, clock = v.get("phase", "idle"), float(v.get("at") or 0.0), float(v.get("clock") or 0.0)
    view = view_of(phase) if v.get("name") and settings.get("cast_views", True) else ""
    if view:
        plate = _view_picture(detail, v["spot"], v["season"], v["time"], view)
        if plate is None:
            view = ""
        else:
            tint = {"fog": (226, 232, 230, 70), "rain": (40, 54, 70, 60), "storm": (40, 54, 70, 100),
                    "snow": (214, 226, 240, 44), "wind": (206, 214, 200, 22)}.get(v.get("weather", "clear"))

            def the_view(p) -> None:
                p.setClipPath(window)
                p.drawImage(box, plate)
                if tint:
                    p.fillRect(box, QColor(*tint))

            _part(p, "view", (plate.cacheKey(), tint), inside, the_view)
    camera = _camera(view)
    near = view == "close"
    small = 0.55 if near else 1.0  # close at the float, things are drawn at their true size, not the sign-sized ones
    banner: list[tuple[str, float, Any, Any]] = []
    bar = None
    word = "!" + (str(settings.get("command") or "cast").strip().lstrip("!") or "cast")
    card = False
    if v.get("name"):  # the angler stands on the dock with the rod; it bends and turns toward a fish that pulls
        look = ROD_LURES.get(v.get("rod") or "twig", "perch")
        long = LURE_LONG * small  # the lure's length in game units
        rod_tip = ROD_TIPS.get(view, ROD_TIP)
        bend, lean = 0.0, 0.0
        fx, fz = bx, bz
        heave = 0.0
        if phase == "cast":
            bend = -3.4 * math.sin(min(1.0, at / 0.3) * math.pi) if at < 0.3 else \
                2.6 * math.exp(-(at - 0.3) * 6.0) * math.sin((at - 0.3) * 14.0 + 1.2)  # back, then it whips forward
        elif phase == "wait":
            bite_in = float(v.get("bite_in", 9.0))
            dip = sum(0.55 * math.exp(-((bite_in - n) / 0.12) ** 2) for n in (1.6, 0.7))  # two nibbles first
            bend = 1.8 * dip
        elif phase == "fight":
            progress, need, left, helpers, rarity = v["fight"]
            share = min(1.0, progress / need) if need else 0.25
            come = 0.12 if view == "fight" else 0.85  # seen from the dock, it stays out in front of the angler
            fx, fz = _fish_at(clock, share, ice, come)
            heave = tug(clock)
            far = min(1.3, math.hypot(fx - ROD_TIP[0], fz - ROD_TIP[2]) / 13.0)
            bend = 2.0 + 1.8 * far + 1.9 * heave + 0.25 * math.sin(clock * 15.0)
            lean = (fx - ROD_TIP[0]) * 0.3
            if view == "fight":  # seen close, the same pull is a smaller share of the rod
                bend, lean = bend * 0.5, lean * 0.3
        elif phase == "bite":
            bend = 3.0 * min(1.0, at / 0.2)
        elif phase == "leap":
            bend = 4.2 * max(0.0, 1 - at / 0.6) - 0.9 * math.exp(-max(0.0, at - 0.6) * 5.0) * math.sin(max(0.0, at - 0.6) * 16.0)
        elif phase == "lost":
            bend = -2.4 * math.exp(-at * 4.0) * math.cos(at * 16.0)  # it springs back and quivers
        sway = 0.0
        if v.get("weather") in ("wind", "storm"):  # the wind works the tip
            sway = 0.28 * math.sin(clock * 3.1) + 0.14 * math.sin(clock * 7.3)
        elif phase in ("wait", "idle"):
            sway = 0.06 * math.sin(clock * 1.7)
        rest = camera.point(*rod_tip)
        tip = camera.point(rod_tip[0] + bend * 0.62 + lean + sway, rod_tip[1] - bend * (1.0 if bend > 0 else 0.6),
                           rod_tip[2] + bend * 0.25)

        def draw_rod() -> None:  # in the angler's hand; seen close from behind it is drawn bigger, like the angler
            nonlocal tip
            grow = max(1.0, camera.point(*ANGLER_AT)[2] / 24.0)
            p.save()
            p.translate(hand[0], hand[1])
            p.scale(grow, grow)
            end = _rod(p, (0.0, 0.0), ((rest[0] - hand[0]) / grow, (rest[1] - hand[1]) / grow),
                       ((tip[0] - hand[0]) / grow, (tip[1] - hand[1]) / grow), v.get("rod") or "twig")
            p.restore()
            tip = (hand[0] + end[0] * grow, hand[1] + end[1] * grow, tip[2])

        hand = (0.0, 0.0, False)
        def draw_angler() -> None:
            nonlocal hand
            pose, tilt, squash = angler_pose(phase, at, clock)
            who = str(v.get("angler", ANGLER_DEFAULT))
            if not who:  # nobody's critter: the rod stands in a holder on the dock
                hand = _rod_holder(p, camera)
                draw_rod()
                return
            hand = _angler(p, camera, pose, detail, tilt, squash, False, who)
            if hand[2]:  # this critter's set says the rod shows in front of it here
                _angler(p, camera, pose, detail, tilt, squash, True, who)
                draw_rod()
            else:  # held in front of its body: from behind, the body hides the grip
                draw_rod()
                _angler(p, camera, pose, detail, tilt, squash, True, who)

        if not near and phase != "fight":  # close at the lure the angler and rod are out of the picture
            draw_angler()  # (in a fight it is drawn after the water, which it stands in front of)
        gear = pg.RODS.get(v.get("rod") or "twig", pg.RODS["twig"])[0]
        if v.get("bait") in pg.BAIT:
            gear += f" · {pg.BAIT[v['bait']][0]}"
        if phase == "cast":  # the lure flies out in an arc, the line trailing loose behind it, and lands with a splash
            u = _ease_out(at / pg.CAST_S)
            x = rod_tip[0] + (bx - rod_tip[0]) * u
            z = rod_tip[2] + (bz - rod_tip[2]) * u
            y = rod_tip[1] * (1 - u) + 7.0 * math.sin(u * math.pi)
            sx, sy, k = camera.point(x, y + 0.2, z)
            tie = _lure(p, (sx, sy), long * k, -38 + 80 * u + 10 * math.sin(at * 23), look)
            _line(p, tip, tie, -18 * math.sin(u * math.pi) + 22 * u, 190, 5 * math.sin(at * 14) * (1 - u))
            banner = [(f"{v['name']} cast a line!", 28, pen.text_color, QFont.Weight.Black), (gear, 20, pen.dim, QFont.Weight.DemiBold)]
        elif phase == "wait":
            twitch = math.exp(-((clock % 2.6) / 0.22) ** 2) if dip < 0.05 else 0.0  # now and then the angler twitches it
            bob = 0.1 * math.sin(clock * 3.7) - 1.1 * dip
            lx = bx - 0.7 * small * twitch
            for i in range(3):  # rings spread from the lure
                grow = ((clock * 0.45 + i / 3) % 1.0)
                _ring(p, camera, lx, bz, 1.6 + grow * 6.5, int(150 * (1 - grow)), 1.8)
            if at < 0.6:
                _drops(p, camera, 11, bx, bz, at, 9, 0.8 * small, small * small)
                _ring(p, camera, bx, bz, 2 + at * 10, int(200 * (1 - at / 0.6)), 2.5)
            if dip > 0.05:
                _ring(p, camera, bx, bz, 1.2 + dip * 3, int(220 * min(1.0, dip * 2)), 2.2)
            if near and not ice:  # something dark noses up to the lure before each nibble, and at the bite
                for n in (1.6, 0.7, 0.0):
                    come = 1 - min(1.0, abs(bite_in - n - 0.25) / 0.9)
                    if come > 0:
                        lp.shadow(p, camera, bx + 1.2 + (1 - come) * 5.0, -0.3, bz + 0.8 + (1 - come) * 2.5,
                                  1.3 + 0.5 * come, int(170 * come))
            wx, wy, k = camera.point(lx, 0.0, bz)
            settle = min(1.0, at / 0.8)  # it plunges in after the cast and bobs back up; a nibble tips its tail down
            plunge = 0.9 * math.exp(-at * 5.0) * math.cos(at * 9.0)
            tie = _lure(p, (wx, wy - (bob - plunge) * small * k - 0.03 * long * k), long * k,
                        3 * math.sin(clock * 2.1) - 16 * twitch + 24 * min(1.0, dip * 2), look, water=wy)
            sag = 22 + 12 * settle + 4.5 * math.sin(clock * 1.1) - 30 * min(1.0, dip * 1.6) - 26 * twitch
            _line(p, tip, tie, sag, 185, 2.2 * math.sin(clock * 0.9 + 1) + 6 * dip * math.sin(clock * 30))
            banner = [(f"{v['name']} is fishing…", 28, pen.text_color, QFont.Weight.Bold), (gear, 20, pen.dim, QFont.Weight.DemiBold)]
        elif phase == "bite":  # the lure is snatched under and dragged off, the line going tight
            under = _ease_out(min(1.0, at / 0.22))
            _ring(p, camera, bx, bz, 2.4 + (clock * 9) % 4.0, 160, 2.4)
            _ring(p, camera, bx, bz, 5.0 + (clock * 7) % 4.0, 90)
            if near and not ice:
                lp.shadow(p, camera, bx + 0.9 + 0.8 * under, -0.3, bz + 0.4, 1.9, 190)
            wx, wy, k = camera.point(bx + 0.9 * small * under + 0.12 * small * math.sin(at * 31), 0.0, bz)
            tie = _lure(p, (wx, wy + (1.5 * under - 0.03) * small * k * 0.9 + 0.05 * long * k * under), long * k,
                        -34 * under + 5 * math.sin(at * 27), look, water=wy, alpha=1.0 - 0.25 * under)
            _drops(p, camera, 12, bx, bz, at, 14, 1.0 * small, small * small)
            _line(p, tip, tie, 26 * (1 - under), 220, 1.6 * math.sin(clock * 38))
            sx, sy, k = camera.point(bx, 6.5 if not near else 1.9, bz)
            _alert(p, pen, sx, sy - 10 + 4 * math.sin(at * 18), _pop(at / 0.25) * (1.0 if at < 0.9 else max(0.0, (1.1 - at) / 0.2)),
                   QColor("#ffd24a"))
            banner = [("A bite!", 30, QColor("#ffd24a"), QFont.Weight.Black), (gear, 20, pen.dim, QFont.Weight.DemiBold)]
        elif phase == "fight":
            tint = QColor(RARITY.get(rarity, RARITY["common"])[2])
            big = {"common": 0.0, "uncommon": 0.3, "rare": 0.6, "epic": 0.9, "legendary": 1.3}.get(rarity, 0.5)
            ahead = _fish_at(clock + 0.1, share, ice, come)
            hx, hz = ahead[0] - fx, ahead[1] - fz
            long_way = math.hypot(hx, hz) or 1.0
            hx, hz = hx / long_way, hz / long_way
            for n in range(1, 6):  # its wake: rings left behind where it has just been
                if ice:
                    break
                wx, wz = _fish_at(clock - 0.14 * n, share, False, come)
                _ring(p, camera, wx, wz, 0.9 + 0.55 * n, int(120 * (1 - n / 6)), 1.4)
            if not ice:  # the fish, dark under the water: body and a tail that beats harder as it surges
                beat = math.sin(clock * (9.0 + 9.0 * heave)) * (0.5 + 0.7 * heave)
                lp.shadow(p, camera, fx, -0.3, fz, 2.8 + big, 210)
                lp.shadow(p, camera, fx - hx * (2.2 + big) - hz * beat, -0.3, fz - hz * (2.2 + big) + hx * beat,
                          1.8 + 0.6 * big, 170)
            burst = clock / 1.1  # now and then it thrashes at the top; a surge throws water too
            _drops(p, camera, int(burst), fx, fz, (burst % 1.0) * 1.1, 9, 0.75 if not ice else 0.45)
            if heave > 0.55:
                _drops(p, camera, int(clock * 2.3 / math.tau), fx, fz, (heave - 0.55) * 0.9, 12, 0.9 if not ice else 0.5)
                _ring(p, camera, fx, fz, 2.0 + 5.0 * (heave - 0.55), int(200 * (1 - heave) + 40), 2.2)
            if not ice:
                _ring(p, camera, fx, fz, 1.0 + 0.35 * math.sin(clock * 9), 210, 1.8)
            draw_angler()
            end = camera.point(fx - hx * 0.4, -0.1, fz - hz * 0.4)
            close = max(0.0, 1 - left / 4.0) if need else 0.0  # the line reddens when time is nearly up
            strain = QColor(255, int(255 - 150 * close), int(255 - 170 * close))
            _line(p, tip, end, 0, 235, 0.8 + 1.8 * heave + 1.6 * close, strain)
            p.setPen(QPen(QColor(255, 255, 255, 210), 1.6, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            cut = 3.0 + 0.16 * end[2]  # the little V where the line cuts the water
            p.drawLine(QPointF(end[0], end[1]), QPointF(end[0] + cut, end[1] - cut * 0.3))
            p.drawLine(QPointF(end[0], end[1]), QPointF(end[0] + cut, end[1] + cut * 0.3))
            sx, sy, _k = camera.point(fx, 3.2 if view == "fight" else 6.0, fz)
            if at < 1.0:
                _alert(p, pen, sx, sy - 10 + 4 * math.sin(at * 18), _pop(at / 0.25) * (1.0 if at < 0.9 else max(0.0, (1.1 - at) / 0.2)), tint)
            reel = "!" + _reel_word(settings)
            banner = [(f"{v['name']} hooked something {rarity}!", 28, tint, QFont.Weight.Black),
                      ((f"Everyone but {v['name']}: type {reel} · {sg.clock(left)}" if need else
                        f"Hold on… {sg.clock(left)}"), 20, pen.text_color, QFont.Weight.Bold)]
            bar = (progress, need, helpers, tint)
        elif phase == "leap":
            caught = v["caught"]
            tint = QColor(RARITY[caught["rarity"]][2])
            from_x, from_z = (BOBBER[0] + (LAND[0] - BOBBER[0]) * 0.85, BOBBER[2] + (LAND[1] - BOBBER[2]) * 0.85) if \
                v.get("fought") and not ice else (bx, bz)
            u = min(1.0, at / 0.6)
            if at < 0.9:
                _ring(p, camera, from_x, from_z, 2.0 + at * 12, int(200 * max(0.0, 1 - at / 0.9)), 2.5)
                _ring(p, camera, from_x, from_z, 1.0 + at * 7, int(160 * max(0.0, 1 - at / 0.7)), 2.0)
                _drops(p, camera, 13, from_x, from_z, at, 18, 1.2)
            if u < 1.0:  # the fish comes out of the water on the line, swinging in toward where its card will be
                x = from_x + (-1.0 - from_x) * u
                z = from_z + (2.0 - from_z) * u
                sx, sy, k = camera.point(x, 0.4 + 7.5 * math.sin(u * math.pi * 0.72), z)
                size = 130 + 120 * min(1.0, caught["cm"] / 120)
                picture = _fish_image(caught, int(size * detail))
                turn = math.radians(-64 + 58 * u + 9 * math.sin(at * 34))
                grow = 0.55 + 0.45 * u
                mouth = (sx - math.cos(turn) * size * 0.44 * grow, sy - math.sin(turn) * size * 0.44 * grow)
                if picture is not None:
                    p.save()
                    p.translate(sx, sy)
                    p.rotate(math.degrees(turn))
                    p.scale(grow, grow)
                    tall = size * picture.height() / picture.width()
                    p.drawImage(QRectF(-size / 2, -tall / 2, size, tall), picture)
                    p.restore()
                else:
                    mouth = (sx, sy)
                mouth = _lure(p, mouth, 30 + 16 * grow, math.degrees(turn) + 62, look, hold=LURE_MOUTH)  # in its lip
                _line(p, tip, mouth, 0, 230, 1.2)
                _drops(p, camera, 14, x, z, at * 0.7, 8, 0.5)  # water running off it
            card = True
            curio = bool(caught.get("curio"))
            if at < 0.45:
                banner = [(f"{v['name']} {'fished up' if curio else 'caught'} {pg.an(caught['name'])}!", 28, tint,
                           QFont.Weight.Black)]
        elif phase == "lost":
            how, fish_name, rarity = v["lost"]
            tint = QColor(RARITY.get(rarity, RARITY["common"])[2])
            gone_x, gone_z = _fish_at(clock - at, 0.3, ice)  # where it was when it got off
            back = _ease_out(at / 0.45)  # the loose line flies back toward the rod and hangs from its tip
            was = camera.point(gone_x, 0.0, gone_z)
            hang = (tip[0] + 10 + 26 * math.exp(-at * 3.0) * math.sin(at * 20), tip[1] + (64 if how == "snapped" else 118))
            end = (was[0] + (hang[0] - was[0]) * back, was[1] + (hang[1] - was[1]) * back)
            _line(p, tip, end, 30 * math.sin(back * math.pi), 190, 9 * math.exp(-at * 2.5) * math.sin(at * 26))
            if how != "snapped":  # the lure comes back with nothing on it, swinging on the end
                swing = 90 - 70 * (1 - back) + 24 * math.exp(-at * 2.0) * math.sin(at * 9.0)
                _lure(p, end, LURE_LONG * 0.8 * camera.point(*ROD_TIP)[2], swing, look, hold=LURE_TIE)
            _ring(p, camera, gone_x, gone_z, 3.0 + at * 5, int(150 * max(0.0, 1 - at / 2.5)), 2.0)
            if not ice:
                lp.shadow(p, camera, gone_x + at * 4.5, -0.5, gone_z + at * 1.5, 4.0, int(110 * max(0.0, 1 - at / 3)))
            if how == "snapped" and not ice:  # the bobber drifts away on its own
                wx, wy, k = camera.point(gone_x + at * 1.2, 0.0, gone_z - at * 0.5)
                _lure(p, (wx, wy - 0.1 * k * math.sin(clock * 3.7)), LURE_LONG * k, 4 * math.sin(clock * 2.1), look, water=wy)
            shake = 6 * math.exp(-at * 4) * math.sin(at * 40)
            words = "SNAP! The line broke" if how == "snapped" else "It got away…"
            sign = QRectF(box.x() + 90 + shake, box.y() + 132, box.width() - 180, 84)
            grow = _pop(at / 0.3) if at < 0.3 else 1.0
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(10, 16, 14, int(200 * min(1.0, grow))))
            p.drawRoundedRect(sign, 26, 26)
            pen.text(sign, words, 42 * grow, QColor(255, 120, 110) if how == "snapped" else QColor(255, 255, 255),
                     Qt.AlignmentFlag.AlignCenter, QFont.Weight.Black)
            banner = [(f"It was {pg.an(fish_name)} ({rarity})", 24, tint, QFont.Weight.Bold)]
    else:
        how = "use channel points or type " + word if settings.get("twitch_reward_id") or \
            settings.get("kick_reward_id") else "type " + word
        banner = [(f"The pond is quiet. To fish, {how}", 26, pen.text_color, QFont.Weight.Bold)]
        biting = [f for f in pg.pool(v["spot"], v["season"], v["time"], v.get("weather", "")) if not ROW_BY_ID[f]["curio"]]
        turn = int(v.get("idle", 0))
        if biting and turn % 3:  # what is biting right now, or who leads the month: a reason to cast
            rng = random.Random(turn * 7919)
            if turn % 3 == 1 or not v.get("top"):
                names = [ROW_BY_ID[f]["name"] for f in rng.sample(biting, min(3, len(biting)))]
                line = "Biting now: " + ", ".join(names)
            else:
                line = f"{v['top'][0][0]} leads the month with {v['top'][0][1]:,} Leaves"
            banner = [(line, 26, pen.text_color, QFont.Weight.Bold), (f"To fish, {how}", 20, pen.dim, QFont.Weight.DemiBold)]
        if v.get("jump") and biting and not ice:  # a fish leaps clear of the water and drops back in
            index, t = v["jump"]
            rng = random.Random(index * 104729 + 7)
            small_ones = [f for f in biting if pg.type_of(pg.kind_of(f) or f) == "fish"  # fish jump; crabs don't
                          and ROW_BY_ID[f].get("cm", (20, 40))[1] <= 150] or biting
            fish = rng.choice(small_ones)
            jx, jz, way = rng.uniform(-13.0, 15.0), rng.uniform(-5.0, 7.0), rng.choice((-1, 1))
            u = t / JUMP_S * 1.25  # in the air for the first four fifths, then only its rings
            if u < 1.0:
                x = jx + way * 3.2 * u
                sx, sy, k = camera.point(x, 5.0 * math.sin(u * math.pi), jz)
                picture = _fish_image({"id": fish}, int(96 * detail))
                if picture is not None:
                    wide = 3.6 * k
                    tall = wide * picture.height() / picture.width()
                    p.save()
                    p.translate(sx, sy)
                    if way > 0:  # the pictures face left
                        p.scale(-1, 1)
                    p.rotate(-62 * math.cos(u * math.pi))
                    p.drawImage(QRectF(-wide / 2, -tall / 2, wide, tall), picture)
                    p.restore()
                _drops(p, camera, index, jx, jz, t, 9, 0.7)
            _ring(p, camera, jx, jz, 1.0 + t * 7.0, int(190 * max(0.0, 1 - t / JUMP_S)), 2.0)
            if u > 0.95:
                down = t - 0.95 * JUMP_S / 1.25
                _ring(p, camera, jx + way * 3.2, jz, 1.0 + down * 9.0, int(210 * max(0.0, 1 - down / 0.4)), 2.2)
                _drops(p, camera, index + 1, jx + way * 3.2, jz, down, 10, 0.8)
    _weather(p, box, v, camera)
    if v.get("monster") and banner:  # the Pond Monster: the whole chat's fish
        reel = "!" + _reel_word(settings)
        gold = QColor(RARITY["legendary"][2])
        if phase in ("cast", "wait"):
            banner = [("Something huge is stirring…", 28, gold, QFont.Weight.Black),
                      (f"{v['monster']} woke the Pond Monster: get ready to type {reel}", 20, pen.text_color, QFont.Weight.DemiBold)]
        elif phase == "bite":
            banner = [("THE POND MONSTER!", 30, gold, QFont.Weight.Black)]
        elif phase == "fight":
            banner = [("POND MONSTER! Everyone reel it in!", 28, gold, QFont.Weight.Black),
                      (f"Everyone: type {reel}, again and again · {sg.clock(v['fight'][2])}", 20, pen.text_color, QFont.Weight.Bold)]
        elif phase == "lost":
            banner = [("The Pond Monster got away… it will be back", 24, gold, QFont.Weight.Bold)]
    if v.get("sheet"):
        banner = []

        def the_sheet(p) -> None:
            p.setClipPath(window)
            _sheet(p, sg.Pen(p, settings), box, v["sheet"], detail)

        _part(p, "sheet", (repr(v["sheet"]), look_of), inside, the_sheet)
    if banner:
        shows = ([(words, size, QColor(color).rgba(), weight) for words, size, color, weight in banner],
                 bar and (*bar[:3], bar[3].rgba()), look_of)
        _part(p, "words", shows, (box.x() + 12, box.bottom() - 180, box.right() - 12, box.bottom() - 12),
              lambda p: _hud(p, sg.Pen(p, settings), box, banner, bar))
    _events(p, pen, box, v, detail)
    p.restore()
    if card:  # over everything, and free of the pond's edge: it pops a little past it
        _catch_card(p, pen, v, settings, at, detail)


def sample_view() -> dict[str, Any]:
    return {"paused": False, "line": ["Budling", "Hootlet"], "waiting": 2, "name": "Moplet", "place": "twitch",
            "spot": "garden", "season": "spring", "time": "day", "rod": "willow", "bait": "honey", "weather": "clear",
            "phase": "leap", "at": 2.2, "left": 4.0, "clock": 12.0, "total": 1240,
            "caught": {"id": "rainbow-trout", "name": "Rainbow Trout", "rarity": "uncommon", "size": 1.2, "leaves": 17,
                       "cm": 51, "kg": 1.6, "stars": 2},
            "new": True, "top": [("Moplet", 240), ("Budling", 120), ("Kettlekit", 75)]}


def hours() -> list[tuple[int, str]]:
    """The day's hours as this computer's language says them: "6 AM", or "6:00" where clocks run to 24."""
    from PySide6.QtCore import QLocale

    if "AP" in QLocale().timeFormat(QLocale.FormatType.ShortFormat).upper():
        return [(h, f"{h % 12 or 12} {'AM' if h < 12 else 'PM'}") for h in range(24)]
    return [(h, f"{h}:00") for h in range(24)]


@register(KIND)
class PondCastSource(Source):
    label = "Pond Cast"
    defaults = {"command": "cast", "cast_cost": 25, "twitch_chat_too": True, "cast_views": True, "idle_life": True,
                "sound": True, "sound_level": 100,
                "bits_per_cast": 100, "bits_many": True, "bits_pond": True, "daily_bait": 5, "monster_leaves": 100,
                "sub_casts": 1, "gift_casts": 1, "cast_delay_s": 0, "on_screen": showing.STAY, "card_size": "full", "hide_idle": False,
                "weather": "auto", "frenzy": True, "frenzy_every_min": 20, "rare_boost": 100, "own_folder": "",
                "cast_wait_s": 60, "only_live": True, **sg.PLACE_DEFAULTS, "play_tiktok": True, "give_leaves": True,
                "spot": "rotate", "spot_minutes": 30, "say_spot": True, "price_scale": 100, "page_bonus": 250,
                "season": "auto", "daytime": "auto", "day_from": 6, "night_from": 19,
                "fights": True, "snaps": True, "reel_command": "reel", "fight_reels": 100, "fight_time": 100,
                "help_leaves": 5, "help_share": 50, "show_book": True,
                "tournament_min": 5, "tournament_score": "limit",
                "tournament_first": 300, "tournament_second": 150, "tournament_third": 75,
                "tournament_big_fish": 100,
                "tournament_wait_s": 20, "auto_tournaments": False, "auto_tournament_min": 30,
                "say_catches": True, "monthly_reset": True, "say_winner": True, "title": "Pond Cast",
                **sg.LOOK_DEFAULTS}
    choices = {"on_screen": showing.OVERLAY, "card_size": [("full", "Full Pond"), ("small", "Small Strip")],
               "day_from": hours, "night_from": hours,
               "spot": [("rotate", "Moves on Its Own"), *((k, s["name"]) for k, s in pg.SPOTS.items())],
               "tournament_score": [("biggest", "Big Fish"), ("limit", "Five-Fish Limit"), ("length", "Catch and Release"),
                                    ("weight", "Every Fish Counts"), ("slam", "Slam"), ("total", "Total Length")],
               "season": [("auto", "Follow the Calendar"), ("auto_south", "Follow the Calendar (South)"),  # short: the long one was cut off in its box
                          *((k, k.title()) for k in pg.SEASONS)],
               "daytime": [("auto", "Follow Your Clock"), ("day", "Always Day"), ("night", "Always Night")],
               "weather": [("auto", "Changes on Its Own"), ("clear_only", "Always Clear"), ("rain", "Always Rain"),
                           ("wind", "Always Windy"), ("fog", "Always Fog"), ("storm", "Always Storms"),
                           ("snow", "Always Snow")]}
    ranges = {"cast_wait_s": (0, 3600, 10, "s"), "spot_minutes": (5, 240, 5, " min"), "price_scale": (0, 500, 10, "%"),
              "page_bonus": (0, 10000, 50, " leaves"), "tournament_min": (1, 60, 1, " min"),
              "tournament_wait_s": (0, 600, 5, "s"), "tournament_big_fish": (0, 100000, 25, " leaves"), "auto_tournament_min": (5, 240, 5, " min"),
              "tournament_first": (0, 100000, 25, " leaves"), "tournament_second": (0, 100000, 25, " leaves"),
              "tournament_third": (0, 100000, 25, " leaves"), "fight_reels": (25, 300, 25, "%"),
              "fight_time": (50, 300, 25, "%"), "help_leaves": (0, 500, 1, " leaves"), "help_share": (0, 200, 5, "%"), "cast_cost": (0, 100000, 5, " leaves"),
              "daily_bait": (0, 50, 1, " worms"), "monster_leaves": (0, 100000, 25, " leaves"),
              "bits_per_cast": (0, 100000, 50, ""), "sound_level": (0, 200, 10, "%"), "sub_casts": (0, 10, 1, ""), "gift_casts": (0, 10, 1, ""),
              "cast_delay_s": (0, 60, 1, "s"), "frenzy_every_min": (5, 240, 5, " min"), "rare_boost": (0, 1000, 25, "%")}
    labels = {"command": "Chat Command", "cast_wait_s": "Cast Wait", "only_live": "Only While Live",
              **sg.PLACE_LABELS, "give_leaves": "Give Leaves", "spot": "Fishing Spot",
              "spot_minutes": "Spot Time", "say_spot": "When the Spot Moves", "price_scale": "Shop Prices",
              "page_bonus": "Page Bonus", "tournament_min": "Length",
              "tournament_score": "Kind", "tournament_first": "First Place",
              "tournament_second": "Second Place", "tournament_third": "Third Place",
              "tournament_big_fish": "Biggest Fish",
              "tournament_wait_s": "Cast Wait", "auto_tournaments": "On a Timer", "auto_tournament_min": "One Every",
              "say_catches": "Each Catch", "monthly_reset": "Reset Board Each Month",
              "say_winner": "The Month's Winner", "title": "Title", "season": "Season",
              "daytime": "Day and Night", "day_from": "Day Is From", "night_from": "Night Starts",
              "fights": "Big Fish Fight Back", "snaps": "Lines Can Snap", "reel_command": "Reel Command",
              "fight_reels": "Fish Strength", "fight_time": "Time to Land It", "help_leaves": "Leaves for Helping", "help_share": "Helpers' Share",
              "show_book": "Show Books and Boards",
              "cast_cost": "Chat Cast Costs", "twitch_chat_too": "Chat Casts Too", "twitch_reward_id": "Twitch Reward",
              "kick_reward_id": "Kick Reward", "bits_per_cast": "Bits for a Cast", "bits_many": "More Bits, More Casts",
              "bits_pond": "Bits for Everyone", "daily_bait": "Daily Bait for Chatting",
              "monster_leaves": "Each Monster Helper",
              "sub_casts": "Casts for a Sub", "gift_casts": "Casts for Each Gifted Sub", "cast_delay_s": "Cast Delay",
              "on_screen": showing.LABEL, "card_size": "Card Size", "cast_views": "Follow the Cast", "sound": "Sounds", "sound_level": "Sound Level", "idle_life": "Lively Pond", "hide_idle": "Hide When Quiet", "weather": "Weather", "frenzy": "Feeding Frenzy", "frenzy_every_min": "A Frenzy Every",
              "rare_boost": "Rare Boost", "own_folder": "Your Own Catches"}
    shows_when = {"hide_idle": ("card_size", ("full",)), "sound_level": ("sound", (True,)), "cast_views": ("card_size", ("full",)), "idle_life": ("card_size", ("full",)), "spot_minutes": ("spot", ("rotate",)), "say_spot": ("spot", ("rotate",)),
                  "day_from": ("daytime", ("auto",)), "night_from": ("daytime", ("auto",)),
                  "snaps": ("fights", (True,)), "reel_command": ("fights", (True,)),
                  "fight_reels": ("fights", (True,)), "fight_time": ("fights", (True,)),
                  "auto_tournament_min": ("auto_tournaments", (True,)), "frenzy_every_min": ("frenzy", (True,)),
                  "help_leaves": ("fights", (True,)), "help_share": ("fights", (True,))}
    # (Petal 2026-12-27, the less-text rule for the shared pop-up) no grey lines under the rows: a number's meaning
    # is its unit
    reward_picks = {"twitch_reward_id": ("twitch", lambda: REWARDS.get("twitch")),
                    "kick_reward_id": ("kick", lambda: REWARDS.get("kick"))}
    cards = (("Game", ("command", "cast_wait_s", "only_live", "spot", "spot_minutes", "say_spot", "season",
                       "daytime", "day_from", "night_from", "weather", "frenzy", "frenzy_every_min", "rare_boost", "own_folder")),
             ("How to Cast", ("twitch_reward_id", "kick_reward_id", "cast_cost", "twitch_chat_too", "bits_per_cast",
                              "bits_many", "bits_pond", "monster_leaves", "daily_bait", "sub_casts", "gift_casts",
                              "cast_delay_s")),
             ("Fights", ("fights", "snaps", "reel_command", "fight_reels", "fight_time", "help_share", "help_leaves")),
             ("Shop and Book", ("price_scale", "page_bonus", "show_book")),
             ("Tournaments", ("tournament_min", "tournament_score", *PRIZE_KEYS, "tournament_big_fish", "tournament_wait_s",
                              "auto_tournaments", "auto_tournament_min")),
             ("Chat", ("play_twitch", "play_youtube", "play_kick", "play_tiktok", "give_leaves", "say_catches")),
             ("Board", ("monthly_reset", "say_winner")),
             ("Card", ("on_screen", "card_size", "cast_views", "idle_life", "sound", "sound_level", "hide_idle", "title", "accent_color", "text_color", "card_color", "font")))
    # (user 2026-12-27 "looks better", Petal's pondcast-settings drawing; Petal 12-31: eight) short steps of cards, drawn by the shared
    # pop-up (app/step_cards.py): where chat plays as logo cards, on/off extras as switch cards, the card's size as two
    # pick cards. No number box holds a word: a timer or a frenzy is a switch with its minutes under it.
    step_tabs = {"Quick Start": "Start", "Casting": "Casting", "The Pond": "Pond", "Fights": "Fights",
                 "Tournaments": "Tournaments", "Sound and Chat": "Sound",
                 "Leaderboard": "Board||tab", "Pick a Look": "Look"}
    steps = (("Quick Start", ("command", "on_screen", "twitch_reward_id", "kick_reward_id", "only_live",
                              "play_twitch", "play_youtube", "play_kick", "play_tiktok")),
             ("Casting", ("twitch_chat_too", "cast_cost", "cast_wait_s", "cast_delay_s",
                          "sub_casts", "gift_casts", "bits_per_cast", "bits_many", "bits_pond",
                          "give_leaves", "daily_bait", "price_scale", "page_bonus")),
             ("The Pond", ("spot", "spot_minutes", "season", "daytime", "day_from", "night_from", "weather",
                           "frenzy", "frenzy_every_min", "rare_boost", "own_folder")),
             ("Fights", ("fights", "reel_command", "fight_reels", "fight_time", "snaps",
                         "help_share", "help_leaves", "monster_leaves")),
             ("Tournaments", ("tournament_score", "tournament_min", "tournament_wait_s", "auto_tournaments",
                              "auto_tournament_min", *PRIZE_KEYS, "tournament_big_fish")),
             ("Sound and Chat", ("sound", "sound_level", "say_catches", "say_spot", "say_winner")),
             ("Leaderboard", ("show_book", "monthly_reset")),
             ("Pick a Look", ("card_size", "cast_views", "idle_life", "hide_idle", "title", "accent_color",
                              "text_color", "card_color", "font")))
    # each step's cards, named at their first setting
    step_bars = {"command": "Quick Start", "play_twitch": "Chat Plays",
                 "twitch_chat_too": "Casts", "sub_casts": "Subs and Bits", "bits_many": "Extras",
                 "give_leaves": "Leaves and Shop", "spot": "Spot", "season": "Sky", "frenzy": "Fish",
                 "fights": "Fights", "help_share": "Helpers",
                 "tournament_score": "Tournaments", "tournament_first": "Prizes",
                 "sound": "Sound", "say_catches": "Chat Lines",
                 "card_size": "On Screen", "cast_views": "Extras", "title": "Title and Colors"}
    place_cards = ("play_twitch", "play_youtube", "play_kick", "play_tiktok")
    place_notes = {f"play_{p}": (lambda s, p=p: _plays(p, s)) for p in ("twitch", "youtube", "kick", "tiktok")}
    switch_cards = {"bits_many": "bolt", "bits_pond": "people",
                    "cast_views": "eye", "idle_life": "leaf", "hide_idle": "eye-off"}
    pick_cards = {"card_size": {"full": ("monitor", "The Whole Pond"), "small": ("menu", "One Thin Line")}}
    number_pairs = {"day_from": ("night_from", "to")}  # "Day Is From 6 AM to 7 PM"
    board_above = ("show_book",)  # (Petal) in the Leaderboard card, over the Reset card
    sleeps = True
    keeps_picture = True
    sharp = True
    own_sprig = (W, H)
    own_sprig_corner = "top_left"
    own_sprig_height = 0.45
    heard = True  # (user 2026-12-28) you hear it too, not only the stream, unless its Monitor is off
    channel_order = painted.Frame.channel_order

    @classmethod
    def sample(cls, settings: dict[str, Any], detail: float = 1.0, simulation: str | None = None):
        shown = preview_view(simulation.split(":", 1)[-1]) if simulation else sample_view()
        return paint(shown, {**cls.defaults, **settings}, detail)

    @classmethod
    def simulations(cls, settings: dict[str, Any]) -> list[tuple[str, str, str]]:
        """A catch and a fight look the same from every site's chat, so they stand under no site's name (Dew,
        2027-01-02: "only Twitch events, though YouTube, Kick and TikTok are on"). Bits are Twitch's own."""
        s = {**cls.defaults, **settings}
        bits = bool(s.get("play_twitch", True)) and not _small(s)  # the strip shows no pranks
        return [(sid, label, "twitch" if sid == "twitch:bits" else "") for sid, label in PREVIEWS
                if bits or sid != "twitch:bits"]

    @classmethod
    def film(cls, settings: dict[str, Any], simulation: str) -> Film | None:
        full = {**cls.defaults, **settings}
        return Film(simulation.split(":", 1)[1], full) if simulation in {s[0] for s in cls.simulations(full)} else None

    def simulate(self, simulation: str) -> bool:
        if simulation not in {sid for sid, _label, _place in self.simulations(self.settings)}:
            return False
        return preview(simulation.split(":", 1)[1], time.monotonic())

    def __init__(self, source_id: str, settings: dict[str, Any]):
        super().__init__(source_id, settings)
        self._frame = painted.Frame()
        self._card = painted.Aside(self._frame)
        self._parts = drawn.Parts()  # what's painted of a card the engine draws, kept between frames
        self._size = _box({**self.defaults, **self.settings})  # of what is on screen, so nothing stretches on a change
        self._playing: list[list] = []  # [sound, how far in, how loud]
        self._quiet: np.ndarray | None = None
        self._heard_at = 0.0
        self.status = "ok"

    @property
    def size(self) -> tuple[int, int]:
        return self._size

    def update(self, settings: dict[str, Any]) -> None:
        super().update(settings)
        self._card.forget()

    def sleep(self) -> None:
        self._frame.release()
        self._playing = []
        pond_sounds.rest()

    # Sound (mixer thread) ------------------------------------------------------------------------------------------

    def read_block(self, count: int) -> np.ndarray:
        settings = self.settings
        now = time.monotonic()
        # A pond that's silent (muted, off air, asleep) takes no sound: another one may be heard (Dew, build 13)
        unheard = self.asleep or self.heard_on == ()
        if settings.get("sound", True) and not unheard and not showing.chat_only(settings):
            lively = bool(settings.get("idle_life", True)) and not settings.get("hide_idle") and not _small(settings)
            try:
                cues = sound_cues(now, lively, self.heard_on)
            except (KeyError, TypeError, AttributeError):  # the cast changed under us (another thread): next block
                cues = []
            for name, gain in cues:
                self._playing.append([pond_sounds.sfx(name), 0, gain])
                self._heard_at = now
        if not self._playing:
            if self._heard_at and now - self._heard_at > SOUND_REST_S:  # quiet for a while: the sounds are let go
                self._heard_at = 0.0
                pond_sounds.rest()
            if self._quiet is None or len(self._quiet) != count:
                self._quiet = np.zeros((count, 2), dtype=np.float32)
            return self._quiet
        block = np.zeros((count, 2), dtype=np.float32)
        for playing in self._playing:
            sound, at, gain = playing
            part = sound[at:at + count]
            block[:len(part)] += part if gain == 1.0 else part * gain
            playing[1] = at + count
        self._playing = [p for p in self._playing if p[1] < len(p[0])][-8:]
        return _loudness(block, settings)

    def video_frame(self) -> np.ndarray | None:
        settings = {**self.defaults, **self.settings}
        if showing.chat_only(settings):
            return showing.nothing(self, *self._size)
        now = time.monotonic()
        small = _small(settings)
        shown = view(now, small)
        if small or not settings.get("idle_life", True) or settings.get("hide_idle"):
            shown.pop("idle", None)  # nothing moves on a quiet pond unless Lively Pond is on
            shown.pop("jump", None)
        if shown["phase"] != "idle" or any(shown.get(k) for k in ("line", "sheet", "prank", "toast")):
            _STATE["busy_at"] = now
        elif small or settings.get("hide_idle"):
            hidden = ("hidden", _box(settings))
            if self._card.landed == hidden:
                return None
            if self._card.landed is None or now - float(_STATE.get("busy_at") or 0.0) > (0.0 if small else HIDE_AFTER_S):
                self._card.drop()
                self._card.landed = hidden
                self._size = hidden[1]
                return painted.clear_frame(*hidden[1])
        key = (repr(sorted(shown.items())), repr(sorted(settings.items())), self.detail)
        if drawn.wanted() and not PAINTED and not small:
            frame = self._card.picture(("listed", key), listed, self._parts, shown, settings, self.detail)
        else:
            frame = self._card.picture(key, paint, shown, settings, self.detail)
        if frame is not None and self._card.box:
            self._size = self._card.box
        return frame


sg.controls(KIND, "Pond Cast", ACTIONS, PondCastSource.defaults)


# The Leaderboard step in its settings, and Back Up, Restore and Clear Data in the pop-up's foot (user 2026-12-27:
# "a leaderboard within the plugin option", "all data should have a backup or clear option") --------------------

def board_rows() -> list[tuple]:
    """This month's board, best first: who, the Leaves their catches earned, and how many catches."""
    return [(row.get("name", ""), f"{int(row.get('score', 0)):,}", f"{int(row.get('plays', 0)):,}")
            for _key, row in BOARD.ranked()]


def past_winners() -> list[tuple]:
    return [(community.month_name(w.get("month", "")), w.get("name", ""), f"{int(w.get('score', 0)):,} Leaves")
            for w in reversed(BOARD.winners)]


def reset_month_now() -> None:
    """Reset Now: this month's scores start again (nobody is made the month's winner; Fishing Books, records, rods
    and past winners stay)."""
    BOARD.rows = {}
    BOARD.save()


def clear_boards() -> None:
    """Clear Data (the file is backed up first): this month's board, each viewer's best and the past winners start
    again. What viewers own and have found stays: rods, Fishing Books, records and the catch log."""
    BOARD.rows, BOARD.best, BOARD.winners = {}, {}, []
    BOARD.save()


PondCastSource.leaderboard = community.Leaderboard("Leaderboard", ("Leaves", "Catches"), board_rows, past_winners,
                                                   reset_month_now, files=("pond_cast.json",), clear=clear_boards)
