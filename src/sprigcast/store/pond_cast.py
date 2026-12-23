"""Pond Cast: viewers cast a line into a pond on your stream and see what bites (Twitch, YouTube and Kick).

Add Pond Cast (+ → Plugins → Pond Cast): it gets a sprig of its own with the pond. A viewer types !cast; casts wait
their turn in a line, one at a time on the pond. The bobber floats, something bites, and the catch shows with its
size. Each catch is worth Leaves (Chat Bot points) by how rare and big it is. Each viewer waits Cast Wait between
casts.

162 fish (18 legendary) and 20 curios (junk and treasures). Four spots, Garden Pond, Willow Marsh, Lantern Pond and
Pine Lake, each with 36 fish of its own, plus 18 that swim everywhere. The season follows the calendar (winter freezes
the pond for ice fishing, spring blossoms, fall leaves) and day and night follow your clock; many fish bite only in
one season, or only by day or by night. Pick a spot, or let the pond move on its own every Spot Time.

Fights: a big fish fights back. Everyone in chat can type !reel to help pull it in before Fight Time runs out, or
it gets away; helpers get Leaves when it's landed. The line can snap on a big fish (less with a better rod), and the
bait goes with it. Nothing needs quick timing, so stream delay doesn't matter.

Rods and bait, bought with Leaves: !pond shop lists them; !pond buy willow buys a rod and holds it (!pond rod twig
swaps back to one you own). Better rods make rare fish bite more and fish a little bigger. Bait is paid for one cast
at a time: !cast honey. Each bait lifts some kinds of fish, and works twice as well at its own spot.

Fish Book: !pond book shows how many fish a viewer has found at each spot; filling a spot's page gives Page Bonus
Leaves. Records: the biggest of each fish ever caught here, by whom (!pond record koi). Tournaments: for a few
minutes casts come quicker and the biggest catch (or everything caught, added up) wins the prizes; start one by hand
or every so often on its own.

Boards: this month's (Leaves caught, starts again on the 1st) and each viewer's best single catch. Controls
(right-click, hotkeys, the Stream Deck's Run action, the phone's deck, apps): pondcast.get, pondcast.skip (the cast
on now), pondcast.clear (empty the line), pondcast.pause, pondcast.resume, pondcast.move (the next spot),
pondcast.tournament (start, or end one now). Moderators: !cast for @name, !pond move [spot], !pond tournament
[minutes], !pond tournament end.

Light: each spot is a small 3D scene (core/lowpoly.py) drawn once and kept; after that only the bobber, the splash
and the catch are drawn, and only when they change (a few times a cast). Chat is read once a second.

A SprigCast store plugin: add it from Tools → Plugin store.
"""

from __future__ import annotations

import logging
import math
import random
import time
from typing import Any

import numpy as np

from sprigcast import community, pond_game as pg, stream_games as sg
from sprigcast.chat.feed import CHAT_READERS, FEED
from sprigcast.control.native import register_action
from sprigcast.core import painted
from sprigcast.core.source import Source, register

log = logging.getLogger(__name__)

PLUGIN = {"id": "pond_cast", "name": "Pond Cast", "version": 70, "adds": "Source",
          "platforms": ("twitch", "youtube", "kick"),
          "works_with": "Chat on Twitch, YouTube and Kick",
          "about": "Viewers !cast at four pond spots, buy rods and bait with Leaves, fill a Fish Book, set records "
                   "and fish in tournaments.",
          "new": "New: 162 fish across seasons and day and night, fights chat helps reel in, rods and bait, records and tournaments."}

KIND = "pond_cast"
CHAT_READERS.add(KIND)
W, H = 1100, 620
RARITY = pg.RARITY
FISH, FISH_BY_ID = pg.FISH, pg.FISH_BY_ID

POND = pg.Pond()
BOARD = sg.account_board("pond_cast.json")
READER = sg.ChatReader()
_STATE: dict[str, Any] = {"spot_at": None, "tourney_at": None, "said": ""}


def _gear() -> pg.Gear:
    return pg.Gear(BOARD.extra.setdefault("gear", {}))


def _book() -> pg.Book:
    return pg.Book(BOARD.extra.setdefault("books", {}), BOARD.extra.setdefault("pages", {}),
                   BOARD.extra.setdefault("records", {}))


def _old_books() -> None:
    """Books from before the spots (a list of ids) become {id: cm}."""
    books = BOARD.extra.get("books") or {}
    for key, have in list(books.items()):
        if isinstance(have, list):
            books[key] = {f: 1 for f in have if f in FISH_BY_ID}


def _word(settings: dict[str, Any]) -> str:
    return "!" + (str(settings.get("command") or "cast").strip().lstrip("!").lower() or "cast")


def _pay_gear(cast: dict, settings: dict[str, Any]) -> tuple[str, str]:
    """The rod the viewer holds, and the bait if they can pay for it now (else they fish without)."""
    rod, bait = _gear().rod(cast["key"]), cast.get("bait", "")
    if bait in pg.BAIT:
        cost = pg.price(pg.BAIT[bait][1], settings)
        if not sg.spend(cast["key"], cost):
            sg.say(f"@{cast['name']} not enough Leaves for {pg.BAIT[bait][0]} ({cost}), fishing without bait.",
                   settings, (cast["place"],))
            bait = ""
    return rod, bait


def _landed(cast: dict, settings: dict[str, Any]) -> None:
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
    BOARD.save()
    helpers = _thank_helpers(cast, settings)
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


def _thank_helpers(cast: dict, settings: dict[str, Any]) -> str:
    """Leaves for everyone (but the angler) who typed !reel in a fight that was won; their names for the line."""
    fight = cast.get("fight")
    if fight is None:
        return ""
    each = max(0, int(settings.get("help_leaves", 5) or 0))
    names = []
    for key, _at in fight.helpers.items():
        if key == cast["key"]:
            continue
        name = key.split(":", 1)[1] if ":" in key else key
        name = next((n for n in fight.names if n.lower() == name.lower()), name)
        if each:
            sg.reward(key, name, each, settings, "Pond Cast reel")
        names.append(name)
    return ", ".join(names[:5]) + (f" and {len(names) - 5} more" if len(names) > 5 else "")


def _hooked(cast: dict, settings: dict[str, Any]) -> None:
    fight = cast["fight"]
    if settings.get("say_catches", True) and fight.need:
        rarity = cast["hooked"]["rarity"]
        sg.say(f"{cast['name']} hooked something {rarity}! Everyone type !{_reel_word(settings)} to help: "
               f"{fight.need} pulls in {int(fight.length)} seconds!", settings)


def _lost(cast: dict, settings: dict[str, Any]) -> None:
    hooked = cast["hooked"]
    log.info("pond cast: a %s %s (%d of %d pulls)", hooked["rarity"],
             "snapped the line" if cast["lost"] == "snapped" else "got away", cast["fight"].reels, cast["fight"].need)
    if not settings.get("say_catches", True):
        return
    if cast["lost"] == "snapped":
        sg.say(f"SNAP! The line broke and {pg.an(hooked['rarity'])} {hooked['name']} swam off"
               f"{' with the bait' if cast.get('bait') else ''}.", settings, (cast["place"],))
    else:
        sg.say(f"It got away! {pg.an(hooked['name']).capitalize()} slipped off the hook.", settings, (cast["place"],))


def _reel_word(settings: dict[str, Any]) -> str:
    return str(settings.get("reel_command") or "reel").strip().lstrip("!").lower() or "reel"


def _season_clock(settings: dict[str, Any]) -> None:
    import datetime as dt

    wall = dt.datetime.now()
    pick = str(settings.get("season") or "auto")
    POND.season = pick if pick in pg.SEASONS else pg.season_of(wall.month, pick == "auto_south")
    daytime = str(settings.get("daytime") or "auto")
    POND.time = daytime if daytime in pg.TIMES else pg.time_of(wall.hour, int(settings.get("day_from", 6)),
                                                                int(settings.get("night_from", 19)))


def _shop(settings: dict[str, Any]) -> str:
    rods = ", ".join(f"{n} {pg.price(c, settings)}" for n, c, *_r in list(pg.RODS.values())[1:])
    bait = ", ".join(f"{n} {pg.price(c, settings)}" for n, c, *_r in pg.BAIT.values())
    word = _word(settings)
    return f"Rods (keep): {rods}. !pond buy <rod>. Bait (one cast): {bait}. {word} <bait>."


def _book_line(key: str, name: str) -> str:
    book = _book()
    parts = [f"{s['name']} {book.found(key, sid)}/{book.total(sid)}" for sid, s in pg.SPOTS.items()]
    return (f"@{name} your Fish Book: {' · '.join(parts)} ({book.found(key)} of {book.total()} fish, "
            f"{book.curios(key)} of {len(pg.CURIOS)} curios).")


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


def start_tournament(settings: dict[str, Any], now: float, minutes: float | None = None) -> bool:
    if POND.tournament is not None:
        return False
    length = max(1.0, float(minutes or settings.get("tournament_min", 5) or 5))
    POND.tournament = pg.Tournament(now + length * 60, str(settings.get("tournament_score") or "biggest"),
                                    pg.prizes_of(settings.get("tournament_prizes", "300, 150, 75")))
    POND.waits.clear()  # everyone can cast straight away
    POND.version += 1
    what = "biggest catch" if POND.tournament.score == "biggest" else "most caught (cm added up)"
    sg.say(f"Pond Cast tournament! {int(length)} minutes, {what} wins. Prizes: "
           f"{', '.join(str(p) for p in POND.tournament.prizes)} Leaves. Type {_word(settings)}!", settings)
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
    if paid:
        unit = "cm"
        sg.say("Tournament over! " + ", ".join(f"{i}. {row['name']} {row['points']} {unit} +{prize}"
                                               for i, (_k, row, prize) in enumerate(paid, 1)), settings)
    else:
        sg.say("Tournament over: nobody caught a fish.", settings)
    log.info("pond cast: tournament over, %d anglers", len(tourney.rows))
    return paid


def _move(settings: dict[str, Any], spot: str = "") -> bool:
    spot = spot or pg.next_spot(POND.spot)
    if not POND.move(spot):
        return False
    if settings.get("say_spot", True):
        sg.say(f"The pond moves to {pg.SPOTS[spot]['name']}: new fish to find! Type {_word(settings)}.", settings)
    return True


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
                return POND.cast(f"{place}:{other.lower()}", other, place, now, settings)
        bait = pg.find(rest, pg.BAIT) if rest else ""
        if rest and not bait:
            sg.say(f"@{name} no bait called {rest[:20]}. {_shop(settings)}", settings, (place,))
            return "nobait"
        return POND.cast(key, name, place, now, settings, bait)
    if low == "!" + _reel_word(settings):
        return "reel" if POND.reel(key, name, now) else "noreel"
    if low != "!pond" and not low.startswith("!pond "):
        return None
    args = low.split()[1:]
    what = args[0] if args else "book"
    rest = " ".join(args[1:])
    if what == "book":
        sg.say(_book_line(key, name), settings, (place,))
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
    if what in ("spot", "season", "time"):
        sg.say(f"Fishing at {pg.SPOTS[POND.spot]['name']}: {POND.season} {POND.time}. Fish change with the "
               f"season and from day to night.", settings, (place,))
        return "spot"
    if what == "move" and mod:
        return "moved" if _move(settings, pg.spot_of(rest)) else "same"
    if what == "tournament" and mod:
        if rest in ("end", "stop"):
            end_tournament(settings)
            return "ended"
        minutes = float(rest) if rest.replace(".", "", 1).isdigit() else None
        return "started" if start_tournament(settings, now, minutes) else "running"
    return None


def _spot_clock(settings: dict[str, Any], now: float) -> None:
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
    every = float(settings.get("auto_tournament_min", 0) or 0) * 60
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
        if message.text.startswith("!"):
            command(message, settings, now)
    _spot_clock(settings, now)
    _tournament_clock(settings, now)
    _season_clock(settings)
    POND.next_cast(now, lambda cast: _pay_gear(cast, settings))
    done = POND.tick(now, settings)
    if done is None:
        return
    if "caught" in done:
        _landed(done, settings)
    elif "lost" in done:
        _lost(done, settings)
    else:
        _hooked(done, settings)


def look_now(api) -> None:
    settings = community.settings_of(api, KIND, PondCastSource.defaults)
    if settings is None:
        READER.reset()
        return
    tick(settings, time.monotonic())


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
            "lost": (cast or {}).get("lost", ""),
            "fight": None if not fighting else {"reels": fight.reels, "need": fight.need, "helpers": len(fight.helpers),
                                                "secondsLeft": int(max(0.0, fight.until - time.monotonic()) + 0.999)},
            "tournament": None if t is None else {"secondsLeft": round(t.left(time.monotonic())), "score": t.score,
                                                  "top": [{"name": r["name"], "points": r["points"]}
                                                          for _k, r in t.standings()[:5]]}}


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
register_action("pondcast.skip", ACTIONS["pondcast.skip"][0], {}, _act(skip))
register_action("pondcast.clear", ACTIONS["pondcast.clear"][0], {}, _act(clear))
register_action("pondcast.pause", ACTIONS["pondcast.pause"][0], {}, _act(pause))
register_action("pondcast.resume", ACTIONS["pondcast.resume"][0], {}, _act(resume))
register_action("pondcast.move", ACTIONS["pondcast.move"][0], {}, _act(move))
register_action("pondcast.tournament", ACTIONS["pondcast.tournament"][0], {}, _act(tournament))


# The card -------------------------------------------------------------------------------------------------------

def view(now: float) -> dict[str, Any]:
    cast = POND.now
    t = POND.tournament
    out: dict[str, Any] = {"paused": POND.paused, "line": [c["name"] for c in POND.line[:4]], "spot": POND.spot,
                           "season": POND.season, "time": POND.time, "waiting": len(POND.line), "top": [(r["name"], r["score"]) for r in BOARD.top(3)]}
    if t is not None:
        out["tourney"] = (int(t.left(now) + 0.999), t.score, tuple((r["name"], r["points"]) for _k, r in t.standings()[:3]))
    if cast is not None:
        out.update(name=cast["name"], place=cast["place"], caught=cast.get("caught"), new=cast.get("new", False),
                   record=cast.get("record", False), page=cast.get("page", ""), rod=cast.get("rod", "twig"),
                   bait=cast.get("bait", ""), bob=int(now * 2) % 2 if "caught" not in cast else 0)
        fight = cast.get("fight")
        if "lost" in cast:
            out["lost"] = (cast["lost"], cast["hooked"]["name"], cast["hooked"]["rarity"])
        elif fight is not None and "caught" not in cast:
            # (pulls so far, pulls needed, seconds left, helpers, the rarity on the line); the tug flips twice a second
            out["fight"] = (fight.reels, fight.need, int(max(0.0, fight.until - now) + 0.999), len(fight.helpers),
                            cast["hooked"]["rarity"])
            out["bob"] = int(now * 4) % 2
    return out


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
    snowy = (0.5, 0.56, 0.74)  # snow under the moon stays pale
    for name in ("hills", "grass", "sand", "bed", "fir"):
        look[name] = _dim(look[name], night, snowy if season == "winter" and name != "fir" else (0.36, 0.42, 0.62))
    look["crowns"] = tuple(_dim(c, night) for c in look["crowns"])
    if night:
        look.update(sky=NIGHT_SKY, fog=NIGHT_FOG, ambient=0.42, sun=(0.2, 0.7, -0.5), edge=(170, 190, 255, 120))
        water = ((60, 80, 130, 220), (22, 40, 86, 215), (12, 22, 54, 220)) if season != "winter" else \
            ((120, 140, 186, 240), (96, 118, 168, 236), (80, 100, 150, 236))
    else:
        look.update(ambient=0.68 if season == "winter" else 0.6, sun=(0.6, 0.5, 0.4) if look.get("warm") else
                    (-0.35, 0.86, -0.36), edge=(255, 255, 255, 200) if season == "winter" else (235, 250, 250, 150))
    look["water"] = water
    look["fireflies"] = night and (season in ("spring", "summer") or (spot == "lantern" and season != "winter"))
    look["sunset"] = bool(look.get("warm")) and not night and season != "winter"
    return look


_SCENES: dict[tuple, Any] = {}  # (detail, spot, season, time) -> the pond's picture (drawn once: it never changes)


def _camera():
    from sprigcast.core import lowpoly

    return lowpoly.Camera(EYE, LOOK_AT, FOV, SCENE)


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


def pond_picture(detail: float, spot: str = "garden", season: str = "summer", time: str = "day"):
    """The pond at a spot, season and time of day as one picture (a QImage of the scene's box), drawn once each."""
    from PySide6.QtCore import QPointF, QRectF, Qt
    from PySide6.QtGui import QColor, QImage, QLinearGradient, QPainter, QPen, QPolygonF, QRadialGradient

    from sprigcast.core import lowpoly as lp

    spot = spot if spot in SPOT_PARTS else "garden"
    kept = _SCENES.get((detail, spot, season, time))
    if kept is not None:
        return kept
    look = look_of(spot, season, time)
    night, winter = look["night"], look["winter"]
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
    for x, z, r, tall in ((-70, 110, 50, 26), (10, 130, 70, 34), (80, 112, 52, 24)):
        land.add(*lp.ball((x, -3, z), (r, tall, 26), 9, 4), color=look["hills"], vary=0.06)
    xs = [-66 + i * 3.3 for i in range(41)]
    zs = [-48 + i * 3.3 for i in range(36)]
    verts, faces = lp.ground(xs, zs, bank)
    for vert in verts:
        vert[0] += land.rng.uniform(-1.1, 1.1)
        vert[2] += land.rng.uniform(-1.1, 1.1)
        vert[1] = bank(vert[0], vert[2])
    colors = []
    bed, sand, grass = look["bed"], look["sand"], look["grass"]
    for face in faces:
        cx, _cy, cz = verts[face].mean(axis=0)
        r = _shore(cx, cz)
        if r < 0.95:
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
            things.add(*lp.prism((x, bank(x, z), z), 0.16, 0.05, tall, 3), color=reed, vary=0.1)
            if rng.random() < 0.5:
                things.add(*lp.prism((x, bank(x, z) + tall - 0.4, z), 0.3, 0.3, 1.3, 5), color=_dim((120, 78, 46), night))
    stone = _dim((150, 150, 144), night)
    rocks = ((-27, -12, 2.0), (-30, -8, 1.3), (25, -13, 1.8), (29, 9, 2.2), (-6, 19.5, 1.6), (4, -19, 1.2))
    if spot == "pine":
        rocks += ((-34, 12, 2.8), (33, -4, 2.4), (14, 22, 2.0), (-16, -18, 1.8))
    for x, z, size in rocks:
        lp.rock(things, x, bank(x, z), z, size, stone)
        if winter:
            things.add(*lp.ball((x, bank(x, z) + size * 0.62, z), (size * 0.8, size * 0.22, size * 0.62), 6, 2),
                       color=_dim((246, 250, 255), night))
    snow = _dim((246, 250, 255), night)
    trees = ((-46, 20, 12, 0), (-36, 30, 10, 1), (-20, 34, 13, 0), (2, 36, 10, 1), (22, 33, 12, 0), (40, 24, 11, 1),
             (52, 10, 13, 0), (-56, 2, 11, 1), (48, -14, 10, 0), (-50, -18, 12, 0), (34, 40, 14, 0), (-8, 44, 12, 1))
    for n, (x, z, tall, kind) in enumerate(trees):
        y = bank(x, z)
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
        things.add(*lp.prism((x, bank(x, z), z), 0.07, 0.07, 0.9, 3), color=_dim((70, 140, 70), night))
        things.add(*lp.ball((x, bank(x, z) + 1.1, z), 0.5, 6, 3), color=_dim(_rgb(rng.choice(tints)), night))
    lanterns = ((-26, -10), (-30, 4), (-18, 16), (0, 21), (18, 17), (31, 3), (26, -11), (-6, -21), (DOCK_X + 3, -9))
    if look["lanterns"]:
        for x, z in lanterns:  # posts with paper lanterns
            y = bank(x, z) if (x, z) != (DOCK_X + 3, -9) else 1.7
            things.add(*lp.prism((x, y, z), 0.22, 0.18, 5.2, 5), color=_dim((70, 54, 42), night), vary=0.05)
            things.add(*lp.box((x, y + 5.6, z), (1.3, 1.6, 1.3)), color=(255, 186, 96) if night else (232, 96, 80),
                       vary=0.04)
            things.add(*lp.box((x, y + 6.5, z), (1.5, 0.25, 1.5)), color=_dim((60, 44, 34), night))
    things.draw(p, camera)
    p.setPen(Qt.PenStyle.NoPen)
    if look["lanterns"] and night:  # each lantern glows
        for x, z in lanterns:
            y = bank(x, z) if (x, z) != (DOCK_X + 3, -9) else 1.7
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
    if len(_SCENES) > 2:  # keep the look on screen and one more, not all 32
        _SCENES.pop(next(iter(_SCENES)))
    _SCENES[(detail, spot, season, time)] = image
    return image


def _ring(p, camera, x: float, z: float, radius: float, alpha: int, width: float = 2.0) -> None:
    from PySide6.QtCore import QPointF, Qt
    from PySide6.QtGui import QColor, QPen, QPolygonF

    xy, _ = camera.project([(x + radius * math.cos(a), 0.05, z + radius * math.sin(a))
                            for a in (i * math.pi / 14 for i in range(28))])
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.setPen(QPen(QColor(255, 255, 255, alpha), width))
    p.drawPolygon(QPolygonF([QPointF(float(x), float(y)) for x, y in xy]))


def paint(v: dict[str, Any], settings: dict[str, Any], detail: float = 1.0):
    from PySide6.QtCore import QPointF, QRectF, Qt
    from PySide6.QtGui import QColor, QFont, QPainterPath, QPen, QRadialGradient

    from sprigcast.core import lowpoly as lp

    image, p = painted.canvas(W, H, detail)
    spot = v.get("spot") if v.get("spot") in pg.SPOTS else "garden"
    season = v.get("season") if v.get("season") in pg.SEASONS else "summer"
    daytime = v.get("time") if v.get("time") in pg.TIMES else "day"
    right = f"{pg.SPOTS[spot]['name']} · {season.title()} {daytime.title()}" + (" · Paused" if v.get("paused") else "")
    word = "!" + (str(settings.get("command") or "cast").strip().lstrip("!") or "cast")
    pen = sg.frame(p, W, H, settings, str(settings.get("title") or "Pond Cast"), right)
    box = QRectF(*SCENE)
    window = QPainterPath()
    window.addRoundedRect(box, 30, 30)
    p.save()
    p.setClipPath(window)
    p.drawImage(box, pond_picture(detail, spot, season, daytime))
    camera = _camera()
    caught = v.get("caught")
    bx, by, bz = BOBBER
    banner: list[tuple[str, float, Any, Any]] = []
    fight, lost = v.get("fight"), v.get("lost")
    bar = None
    if v.get("name"):  # the rod leans out from the dock's end, its line down to the water
        base = camera.point(DOCK_X + 0.5, 1.7, DOCK_END - 1.0)
        tip = camera.point(*ROD_TIP)
        p.setPen(QPen(QColor(pg.RODS.get(v.get("rod") or "twig", pg.RODS["twig"])[4]), 5, Qt.PenStyle.SolidLine,
                      Qt.PenCapStyle.RoundCap))
        p.drawLine(QPointF(base[0], base[1]), QPointF(tip[0], tip[1]))
    if v.get("name") and not caught and not lost:
        dip = (0.35 if v.get("bob") else 0.0) if not fight else (0.9 if v.get("bob") else 0.6)
        _ring(p, camera, bx, bz, 2.2 + dip * 2, 150)
        _ring(p, camera, bx, bz, 4.2 + dip * 3, 80)
        if fight:  # the fish tugs: splashes round the bobber
            _ring(p, camera, bx + (0.8 if v.get("bob") else -0.8), bz, 6.5, 120, 2.5)
            drops = random.Random(v.get("bob"))
            for _ in range(7):
                qx, qy, qk = camera.point(bx + drops.uniform(-3, 3), drops.uniform(0.4, 2.6), bz + drops.uniform(-2, 2))
                lp.orb(p, qx, qy, drops.uniform(0.2, 0.4) * qk, "#bfe9f2")
        sx, sy, k = camera.point(bx, by + 0.5 - dip, bz)
        path = QPainterPath(QPointF(tip[0], tip[1]))
        sag = 26 if not fight else 0  # a fish on pulls the line straight
        path.quadTo(QPointF((tip[0] + sx) / 2, (tip[1] + sy) / 2 + sag), QPointF(sx, sy - 0.9 * k))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(QColor(255, 255, 255, 170), 1.6))
        p.drawPath(path)
        lp.orb(p, sx, sy, 0.95 * k, "#ff5a5a")
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(250, 250, 250))
        p.drawChord(QRectF(sx - 0.95 * k, sy - 0.95 * k, 1.9 * k, 1.9 * k), 0, 180 * 16)  # the white top half
        p.setBrush(QColor(255, 255, 255, 190))
        p.drawEllipse(QPointF(sx - 0.35 * k, sy - 0.45 * k), 0.2 * k, 0.13 * k)
        gear = pg.RODS.get(v.get("rod") or "twig", pg.RODS["twig"])[0]
        if v.get("bait") in pg.BAIT:
            gear += f" · {pg.BAIT[v['bait']][0]}"
        if fight:
            reels, need, left, helpers, rarity = fight
            tint = QColor(RARITY.get(rarity, RARITY["common"])[2])
            reel = "!" + _reel_word(settings)
            banner = [(f"{v['name']} hooked something {rarity}!", 28, tint, QFont.Weight.Black),
                      (f"Type {reel} to help · {sg.clock(left)}" if need else f"Hold on… {sg.clock(left)}", 20,
                       pen.text_color, QFont.Weight.Bold)]
            bar = (reels, need, helpers, tint)
        else:
            banner = [(f"{v['name']} is fishing…", 28, pen.text_color, QFont.Weight.Bold),
                      (gear, 20, pen.dim, QFont.Weight.DemiBold)]
    elif caught:
        _ring(p, camera, bx, bz, 3.0, 170, 2.5)
        _ring(p, camera, bx, bz, 5.5, 110)
        _ring(p, camera, bx, bz, 8.0, 60)
        length = 9.0 + 7.0 * min(1.4, caught["size"]) / 1.4
        up = 9.5
        sx, sy, k = camera.point(bx, up, bz)
        tint = QColor(RARITY[caught["rarity"]][2])
        glow = QRadialGradient(QPointF(sx, sy), length * k * 0.95)
        glow.setColorAt(0.0, QColor(tint.red(), tint.green(), tint.blue(), 150))
        glow.setColorAt(1.0, QColor(tint.red(), tint.green(), tint.blue(), 0))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(glow)
        p.drawEllipse(QPointF(sx, sy), length * k * 0.95, length * k * 0.95)
        lp.shadow(p, camera, bx, 0.0, bz, length * 0.45, 70)
        drops = random.Random(caught["id"])
        for _ in range(12):  # the splash
            dx, dz, dy = drops.uniform(-6, 6), drops.uniform(-3, 3), drops.uniform(0.6, 6.5)
            qx, qy, qk = camera.point(bx + dx, dy, bz + dz)
            lp.orb(p, qx, qy, drops.uniform(0.25, 0.55) * qk, "#bfe9f2")
        tip_line = camera.point(*ROD_TIP)
        p.setPen(QPen(QColor(255, 255, 255, 170), 1.6))
        p.drawLine(QPointF(tip_line[0], tip_line[1]), QPointF(sx + length * k * 0.3, sy - length * k * 0.18))
        fish = lp.Scene(sun=(-0.35, 0.86, -0.36), ambient=0.62)
        fish_shape(fish, caught["id"], (bx, up, bz), length)
        fish.draw(p, camera)
        curio = bool(caught.get("curio"))
        banner = [(f"{v['name']} {'fished up' if curio else 'caught'} {pg.an(caught['name'])}!", 28, pen.text_color,
                   QFont.Weight.Black),
                  (("" if curio else f"{caught['cm']} cm · ") + f"{caught['rarity'].title()} · +{caught['leaves']}"
                   + (" · Pond record!" if v.get("record") else (" · New!" if v.get("new") else ""))
                   + (f" · {pg.SPOTS[v['page']]['name']} page done!" if v.get("page") in pg.SPOTS else ""),
                   22, tint, QFont.Weight.Bold)]
    elif lost:
        how, fish_name, rarity = lost
        tint = QColor(RARITY.get(rarity, RARITY["common"])[2])
        tip = camera.point(*ROD_TIP)
        p.setPen(QPen(QColor(255, 255, 255, 170), 1.6))  # the line hangs loose from the rod's tip
        p.drawLine(QPointF(tip[0], tip[1]), QPointF(tip[0] + 6, tip[1] + (60 if how == "snapped" else 110)))
        _ring(p, camera, bx, bz, 4.0, 120, 2.0)
        _ring(p, camera, bx, bz, 7.0, 60)
        lp.shadow(p, camera, bx + 6, -0.5, bz + 3, 5.0, 90)  # the fish's shadow swimming off
        banner = [("SNAP! The line broke" if how == "snapped" else "It got away…", 30, pen.text_color,
                   QFont.Weight.Black),
                  (f"It was {pg.an(fish_name)} ({rarity})", 22, tint, QFont.Weight.Bold)]
    else:
        banner = [(f"The pond is quiet. Type {word} to fish", 26, pen.text_color, QFont.Weight.Bold)]
    if banner:
        tall = 22 + sum(size + 12 for _w, size, _c, _b in banner) + (30 if bar else 0)
        strip = QRectF(box.x(), box.bottom() - tall, box.width(), tall)
        p.fillRect(strip, QColor(12, 18, 16, 190))
        y = strip.y() + 10
        for words, size, color, weight in banner:
            fitted = pen.fit(words, size, strip.width() - 40, weight)
            pen.text(QRectF(strip.x() + 20, y, strip.width() - 40, size + 10), words, fitted, color,
                     Qt.AlignmentFlag.AlignCenter, weight)
            y += size + 12
        if bar:  # the fight: pulls so far against pulls needed
            reels, need, helpers, tint = bar
            track = QRectF(strip.x() + 60, y + 2, strip.width() - 220, 16)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(255, 255, 255, 40))
            p.drawRoundedRect(track, 8, 8)
            if need:
                fill = QRectF(track.x(), track.y(), track.width() * min(1.0, reels / need), track.height())
                p.setBrush(tint)
                p.drawRoundedRect(fill, 8, 8)
            pen.text(QRectF(track.right() + 12, y - 6, 140, 30), f"{reels}/{need} · {helpers} helping", 18,
                     pen.text_color)
    p.restore()
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.setPen(QPen(QColor(255, 255, 255, 40), 2))
    p.drawPath(window)
    side = QRectF(772, 120, 280, 400)
    if v.get("line"):
        pen.text(QRectF(side.x(), side.y(), side.width(), 34), "Next up", 24, pen.dim)
        for i, name in enumerate(v["line"]):
            pen.text(QRectF(side.x(), side.y() + 40 + i * 36, side.width(), 34), name, 24)
    tourney = v.get("tourney")
    if tourney:  # a tournament takes the board's place: time left and the leaders
        left, score, rows = tourney
        gold = QColor(RARITY["legendary"][2])
        band = QRectF(side.x() - 14, side.y() + 206, side.width() + 28, 172)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(gold.red(), gold.green(), gold.blue(), 34))
        p.drawRoundedRect(band, 16, 16)
        pen.text(QRectF(side.x(), side.y() + 214, 190, 34), "Tournament", 24, gold, weight=QFont.Weight.Black)
        pen.text(QRectF(side.x() + 150, side.y() + 214, 130, 34), sg.clock(left), 24, gold,
                 Qt.AlignmentFlag.AlignRight, QFont.Weight.Bold)
        if not rows:
            pen.text(QRectF(side.x(), side.y() + 256, side.width(), 34),
                     "Biggest catch wins" if score == "biggest" else "Most caught wins", 20, pen.dim)
        for i, (name, points) in enumerate(rows):
            y = side.y() + 256 + i * 36
            pen.text(QRectF(side.x(), y, 190, 34), f"{i + 1}. {name}", 22)
            pen.text(QRectF(side.x() + 190, y, 90, 34), f"{points} cm", 22, gold, Qt.AlignmentFlag.AlignRight)
    elif v.get("top"):
        pen.text(QRectF(side.x(), side.y() + 220, side.width(), 34), "This month", 24, pen.dim)
        for i, (name, score) in enumerate(v["top"]):
            y = side.y() + 260 + i * 36
            pen.text(QRectF(side.x(), y, 190, 34), f"{i + 1}. {name}", 22)
            pen.text(QRectF(side.x() + 190, y, 90, 34), f"{score:,}", 22, pen.accent, Qt.AlignmentFlag.AlignRight)
    pen.text(QRectF(side.x(), box.bottom() - 40, side.width(), 34), f"Type {word} · !pond shop", 22, pen.dim)
    p.end()
    return image


def sample_view() -> dict[str, Any]:
    return {"paused": False, "line": ["Budling", "Hootlet"], "waiting": 2, "name": "Moplet", "place": "twitch",
            "spot": "garden", "season": "spring", "time": "day", "rod": "willow", "bait": "honey",
            "caught": {"id": "lily-koi", "name": "Lily Koi", "rarity": "rare", "size": 1.2, "leaves": 36, "cm": 36},
            "new": True, "top": [("Moplet", 240), ("Budling", 120), ("Kettlekit", 75)]}


@register(KIND)
class PondCastSource(Source):
    label = "Pond Cast"
    defaults = {"command": "cast", "cast_wait_s": 60, "only_live": True, **sg.PLACE_DEFAULTS, "give_leaves": True,
                "spot": "rotate", "spot_minutes": 30, "say_spot": True, "price_scale": 100, "page_bonus": 250,
                "season": "auto", "daytime": "auto", "day_from": 6, "night_from": 19,
                "fights": True, "snaps": True, "reel_command": "reel", "fight_reels": 100, "fight_time": 100,
                "help_leaves": 5,
                "tournament_min": 5, "tournament_score": "biggest", "tournament_prizes": "300, 150, 75",
                "tournament_wait_s": 20, "auto_tournament_min": 0,
                "say_catches": True, "monthly_reset": True, "say_winner": True, "title": "Pond Cast",
                **sg.LOOK_DEFAULTS}
    choices = {"spot": [("rotate", "Move On Its Own"), *((k, s["name"]) for k, s in pg.SPOTS.items())],
               "tournament_score": [("biggest", "Biggest Catch Wins"), ("total", "Most Caught (cm Added Up)")],
               "season": [("auto", "Follow the Calendar"), ("auto_south", "Follow the Calendar (South of the Equator)"),
                          *((k, k.title()) for k in pg.SEASONS)],
               "daytime": [("auto", "Follow Your Clock"), ("day", "Always Day"), ("night", "Always Night")]}
    ranges = {"cast_wait_s": (0, 3600, 10, "s"), "spot_minutes": (5, 240, 5, " min"), "price_scale": (0, 500, 10, "%"),
              "page_bonus": (0, 10000, 50, ""), "tournament_min": (1, 60, 1, " min"),
              "tournament_wait_s": (0, 600, 5, "s"), "auto_tournament_min": (0, 240, 5, " min"),
              "day_from": (0, 23, 1, ":00"), "night_from": (0, 23, 1, ":00"), "fight_reels": (25, 300, 25, "%"),
              "fight_time": (50, 300, 25, "%"), "help_leaves": (0, 500, 1, "")}
    labels = {"command": "Chat Command", "cast_wait_s": "Cast Wait", "only_live": "Only While Live",
              **sg.PLACE_LABELS, "give_leaves": "Give Leaves", "spot": "Fishing Spot",
              "spot_minutes": "Spot Time", "say_spot": "Say When the Spot Moves", "price_scale": "Shop Prices",
              "page_bonus": "Page Bonus", "tournament_min": "Tournament Length",
              "tournament_score": "Tournament Winner", "tournament_prizes": "Tournament Prizes",
              "tournament_wait_s": "Cast Wait in a Tournament", "auto_tournament_min": "Tournament Every",
              "say_catches": "Say Each Catch", "monthly_reset": "Reset Board Each Month",
              "say_winner": "Say the Month's Winner", "title": "Title", "season": "Season",
              "daytime": "Day and Night", "day_from": "Day Starts", "night_from": "Night Starts",
              "fights": "Big Fish Fight Back", "snaps": "Lines Can Snap", "reel_command": "Reel Command",
              "fight_reels": "Pulls Needed", "fight_time": "Fight Time", "help_leaves": "Leaves for Helping"}
    shows_when = {"spot_minutes": ("spot", ("rotate",)), "say_spot": ("spot", ("rotate",)),
                  "day_from": ("daytime", ("auto",)), "night_from": ("daytime", ("auto",)),
                  "snaps": ("fights", (True,)), "reel_command": ("fights", (True,)),
                  "fight_reels": ("fights", (True,)), "fight_time": ("fights", (True,)),
                  "help_leaves": ("fights", (True,))}
    hints = {"command": "No ! Needed", "give_leaves": "Chat Bot Points", "price_scale": "Rods and Bait",
             "page_bonus": "Leaves for a Full Spot", "auto_tournament_min": "0 Means Only by Hand",
             "tournament_prizes": "Leaves for 1st, 2nd, 3rd", "fights": "Chat Types !reel to Help",
             "help_leaves": "For Each Viewer Who Reeled", "daytime": "Some Fish Only Bite at Night"}
    cards = (("Game", ("command", "cast_wait_s", "only_live", "spot", "spot_minutes", "say_spot", "season",
                       "daytime", "day_from", "night_from")),
             ("Fights", ("fights", "snaps", "reel_command", "fight_reels", "fight_time", "help_leaves")),
             ("Shop and Book", ("price_scale", "page_bonus")),
             ("Tournaments", ("tournament_min", "tournament_score", "tournament_prizes", "tournament_wait_s",
                              "auto_tournament_min")),
             ("Chat", ("play_twitch", "play_youtube", "play_kick", "give_leaves", "say_catches")),
             ("Board", ("monthly_reset", "say_winner")),
             ("Card", ("title", "accent_color", "text_color", "card_color", "font")))
    step_tabs = {"Who Plays": "Players", "The Pond": "Pond", "Fights": "Fights", "Tournaments": "Tournaments",
                 "Pick a Look": "Look"}
    steps = (("Who Plays", ("play_twitch", "play_youtube", "play_kick", "command", "only_live", "give_leaves")),
             ("The Pond", ("spot", "spot_minutes", "say_spot", "season", "daytime", "day_from", "night_from",
                           "cast_wait_s", "price_scale", "page_bonus", "say_catches", "monthly_reset", "say_winner")),
             ("Fights", ("fights", "snaps", "reel_command", "fight_reels", "fight_time", "help_leaves")),
             ("Tournaments", ("tournament_min", "tournament_score", "tournament_prizes", "tournament_wait_s",
                              "auto_tournament_min")),
             ("Pick a Look", ("title", "accent_color", "text_color", "card_color", "font")))
    sleeps = True
    keeps_picture = True
    sharp = True
    own_sprig = (W, H)
    own_sprig_corner = "top_left"
    own_sprig_height = 0.45
    channel_order = painted.Frame.channel_order

    @classmethod
    def sample(cls, settings: dict[str, Any], detail: float = 1.0):
        return paint(sample_view(), {**cls.defaults, **settings}, detail)

    def __init__(self, source_id: str, settings: dict[str, Any]):
        super().__init__(source_id, settings)
        self._frame = painted.Frame()
        self._card = painted.Aside(self._frame)
        self.status = "ok"

    @property
    def size(self) -> tuple[int, int]:
        return W, H

    def update(self, settings: dict[str, Any]) -> None:
        super().update(settings)
        self._card.forget()

    def sleep(self) -> None:
        self._frame.release()

    def video_frame(self) -> np.ndarray | None:
        settings = {**self.defaults, **self.settings}
        shown = view(time.monotonic())
        key = (repr(sorted(shown.items())), repr(sorted(settings.items())), self.detail)
        return self._card.picture(key, paint, shown, settings, self.detail)


sg.controls(KIND, "Pond Cast", ACTIONS, PondCastSource.defaults)

