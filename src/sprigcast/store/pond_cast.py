"""Pond Cast: viewers cast a line into a pond on your stream and see what bites (Twitch, YouTube and Kick).

Add Pond Cast (+ → Plugins → Pond Cast): it gets a sprig of its own with the pond. A viewer types !cast; casts wait
their turn in a line, one at a time on the pond. The bobber floats, something bites, and the catch shows with its
size. Each catch is worth Leaves (Chat Bot points) by how rare and big it is. Each viewer waits Cast Wait between
casts.

Four spots, each with its own nine fish (common to legendary) and its own look: Garden Pond, Lantern Pond (night),
Frost Hole (ice fishing) and Willow Marsh (sunset). Pick one, or let the pond move on its own every Spot Time.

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
          "new": "New: four spots, rods and bait, a Fish Book, pond records and tournaments."}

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
    if settings.get("say_catches", True):
        extra = ""
        if marks["record"]:
            extra = " A new pond record!"
        elif marks["new"]:
            extra = " New in your Fish Book!"
        if marks["page"]:
            extra += f" {pg.SPOTS[marks['page']]['name']} page done: +{bonus}!"
        sg.say(f"{cast['name']} caught {pg.an(caught['name'])} ({caught['cm']} cm, {caught['rarity']})! "
               f"+{caught['leaves']}.{extra}", settings, (cast["place"],))


def _shop(settings: dict[str, Any]) -> str:
    rods = ", ".join(f"{n} {pg.price(c, settings)}" for n, c, *_r in list(pg.RODS.values())[1:])
    bait = ", ".join(f"{n} {pg.price(c, settings)}" for n, c, *_r in pg.BAIT.values())
    word = _word(settings)
    return f"Rods (keep): {rods}. !pond buy <rod>. Bait (one cast): {bait}. {word} <bait>."


def _book_line(key: str, name: str) -> str:
    book = _book()
    parts = [f"{s['name']} {book.found(key, sid)}/{book.total(sid)}" for sid, s in pg.SPOTS.items()]
    return f"@{name} your Fish Book: {' · '.join(parts)} ({book.found(key)} of {book.total()})."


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
    if what == "spot":
        sg.say(f"Fishing at {pg.SPOTS[POND.spot]['name']}.", settings, (place,))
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
    POND.next_cast(now, lambda cast: _pay_gear(cast, settings))
    landed = POND.tick(now)
    if landed is not None:
        _landed(landed, settings)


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
    return {"paused": POND.paused, "waiting": len(POND.line), "month": BOARD.top(), "spot": POND.spot,
            "casting": cast["name"] if cast else "", "caught": (cast or {}).get("caught", {}).get("name", ""),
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
                           "waiting": len(POND.line), "top": [(r["name"], r["score"]) for r in BOARD.top(3)]}
    if t is not None:
        out["tourney"] = (int(t.left(now) + 0.999), t.score, tuple((r["name"], r["points"]) for _k, r in t.standings()[:3]))
    if cast is not None:
        out.update(name=cast["name"], place=cast["place"], caught=cast.get("caught"), new=cast.get("new", False),
                   record=cast.get("record", False), page=cast.get("page", ""), rod=cast.get("rod", "twig"),
                   bait=cast.get("bait", ""), bob=int(now * 2) % 2 if "caught" not in cast else 0)
    return out


SCENE = (28.0, 108.0, 712.0, 484.0)  # where the pond is drawn on the card
EYE, LOOK_AT, FOV = (0.0, 31.0, -60.0), (0.0, 0.0, -4.0), 36.0
POND_A, POND_B = 30.0, 19.0  # the pond's half-widths across and away
BOBBER = (5.0, 0.0, 1.0)
DOCK_X, DOCK_END = -11.0, -8.0
ROD_TIP = (-4.0, 9.5, -2.5)
# How each spot looks: sky top/bottom, fog, far hills, grass, the bed and sand, the water (far, middle, near, alpha),
# the trees' leaves, flowers, how many reeds, the sun and how bright it is.
LOOKS: dict[str, dict[str, Any]] = {
    "garden": {"sky": ("#7cc4e8", "#e6f4dc"), "fog": (214, 236, 222), "hills": (110, 170, 112),
               "grass": (98, 170, 86), "sand": (214, 196, 150), "bed": (150, 140, 104),
               "water": ((150, 214, 226, 215), (52, 150, 178, 200), (26, 96, 130, 205)),
               "leaf": ((74, 148, 84), (96, 168, 88)), "flowers": 40, "reeds": 5, "pads": 6, "ambient": 0.6,
               "sun": (-0.35, 0.86, -0.36), "edge": (235, 250, 250, 150)},
    "lantern": {"sky": ("#0d1430", "#2a3466"), "fog": (34, 42, 78), "hills": (34, 52, 70),
                "grass": (38, 70, 64), "sand": (92, 96, 104), "bed": (40, 48, 62),
                "water": ((60, 80, 130, 220), (22, 40, 86, 215), (12, 22, 54, 220)),
                "leaf": ((30, 62, 60), (40, 74, 66)), "flowers": 0, "reeds": 3, "pads": 4, "ambient": 0.42,
                "sun": (0.2, 0.7, -0.5), "edge": (170, 190, 255, 120)},
    "frost": {"sky": ("#a9c7e6", "#eef4fa"), "fog": (226, 236, 246), "hills": (226, 234, 242),
              "grass": (236, 242, 248), "sand": (220, 230, 240), "bed": (150, 170, 190),
              "water": ((226, 242, 252, 240), (196, 226, 244, 236), (172, 208, 234, 236)),
              "leaf": ((70, 112, 100), (84, 122, 108)), "flowers": 0, "reeds": 1, "pads": 0, "ambient": 0.68,
              "sun": (-0.5, 0.7, -0.3), "edge": (255, 255, 255, 200)},
    "marsh": {"sky": ("#f08a5d", "#ffd9a0"), "fog": (240, 196, 150), "hills": (130, 120, 80),
              "grass": (112, 140, 70), "sand": (178, 150, 104), "bed": (110, 96, 64),
              "water": ((255, 196, 130, 220), (196, 140, 96, 210), (92, 84, 70, 215)),
              "leaf": ((98, 130, 64), (126, 150, 70)), "flowers": 26, "reeds": 9, "pads": 9, "ambient": 0.58,
              "sun": (0.6, 0.5, 0.4), "edge": (255, 226, 180, 150), "fog_at": (55.0, 190.0)},
}
FLOWER_TINTS = {"garden": ("#8fd16a", "#6bc5f2", "#b18cf2", "#f2b84b"), "marsh": ("#f2a65b", "#f7e7c6", "#e06a5a")}
_SCENES: dict[tuple, Any] = {}  # (detail, spot) -> the pond's picture (drawn once: it never changes)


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
    tall = {"fish": 0.4, "round": 0.66, "long": 0.2}[shape] * length
    long = length * (0.8 if shape != "round" else 0.64)
    thick = tall * (0.5 if shape != "round" else 0.8)
    verts, faces = lp.moved(lp.ball((0, 0, 0), (tall / 2, long / 2, thick / 2), 12, 8), tilt_z=-math.pi / 2)
    colors = []
    rng = random.Random(fish_id)
    for face in faces:
        cx, cy, _cz = verts[face].mean(axis=0)
        if fish_id == "koi" and rng.random() < 0.3 and cy > -tall * 0.1:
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


def pond_picture(detail: float, spot: str = "garden"):
    """A spot's pond, banks, dock, reeds and trees as one picture (a QImage of the scene's box), drawn once a size."""
    from PySide6.QtCore import QPointF, QRectF, Qt
    from PySide6.QtGui import QColor, QImage, QLinearGradient, QPainter, QPen, QPolygonF, QRadialGradient

    from sprigcast.core import lowpoly as lp

    spot = spot if spot in LOOKS else "garden"
    kept = _SCENES.get((detail, spot))
    if kept is not None:
        return kept
    look = LOOKS[spot]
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
    rng = random.Random(spot)
    p.setPen(Qt.PenStyle.NoPen)
    if spot == "lantern":  # stars and a moon
        for _ in range(60):
            p.setBrush(QColor(255, 255, 240, rng.randint(90, 220)))
            p.drawEllipse(QPointF(x0 + rng.uniform(0, w), y0 + rng.uniform(0, h * 0.16)), 1.2, 1.2)
        p.setBrush(QColor(250, 246, 220))
        p.drawEllipse(QPointF(x0 + w * 0.8, y0 + 34), 20, 20)
        p.setBrush(QColor(look["sky"][0]))
        p.drawEllipse(QPointF(x0 + w * 0.8 + 9, y0 + 29), 17, 17)
    elif spot == "marsh":  # a low sun behind the hills
        glow = QRadialGradient(QPointF(x0 + w * 0.3, y0 + 70), 120)
        glow.setColorAt(0.0, QColor(255, 244, 200, 255))
        glow.setColorAt(0.25, QColor(255, 214, 140, 200))
        glow.setColorAt(1.0, QColor(255, 180, 120, 0))
        p.setBrush(glow)
        p.drawEllipse(QPointF(x0 + w * 0.3, y0 + 70), 120, 120)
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
            colors.append((bed[0] - 60 * (0.95 - r), bed[1] - 30 * (0.95 - r), bed[2]))  # the bed going dark
        elif r < 1.1:
            colors.append(sand)
        else:
            warm = 0 if spot == "frost" else 22 * min(1.0, r - 1.1)  # grass yellows away from the water
            colors.append((min(255, grass[0] + warm), grass[1], grass[2]))
    land.add(verts, faces, color=colors, vary=0.035)
    land.draw(p, camera)
    p.setPen(Qt.PenStyle.NoPen)
    if spot != "frost":
        for fx, fz, long, turn in ((-12, 6, 4.0, 0.3), (13, -6, 3.2, 2.6), (16, 8, 4.6, 3.4), (-18, -3, 2.8, 5.6)):
            ring = [(fx + long * math.cos(turn) * math.cos(a) - long * 0.3 * math.sin(turn) * math.sin(a), -1.2,
                     fz + long * math.sin(turn) * math.cos(a) + long * 0.3 * math.cos(turn) * math.sin(a))
                    for a in (i * math.pi / 8 for i in range(16))]
            tail = [(fx - long * math.cos(turn), -1.2, fz - long * math.sin(turn)),
                    (fx - long * 1.5 * math.cos(turn) + long * 0.4 * math.sin(turn), -1.2,
                     fz - long * 1.5 * math.sin(turn) - long * 0.4 * math.cos(turn)),
                    (fx - long * 1.5 * math.cos(turn) - long * 0.4 * math.sin(turn), -1.2,
                     fz - long * 1.5 * math.sin(turn) + long * 0.4 * math.cos(turn))]
            p.setBrush(QColor(20, 40, 50, 120))  # fish shadows under the water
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
    if spot == "frost":  # cracks in the ice and the hole the line goes down
        p.setPen(QPen(QColor(150, 190, 220, 150), 1.4))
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
        for radius, rgba in ((4.6, (240, 250, 255, 255)), (3.6, (30, 70, 104, 255)), (2.9, (16, 46, 76, 255))):
            xy, _ = camera.project([(bx + radius * math.cos(a), 0.05, bz + radius * math.sin(a))
                                    for a in (i * math.pi / 14 for i in range(28))])
            p.setBrush(QColor(*rgba))
            p.drawPolygon(QPolygonF([QPointF(float(x), float(y)) for x, y in xy]))
    else:
        glint = (255, 255, 255, 60) if spot != "lantern" else (255, 226, 160, 70)
        for gx, gz, long in ((-14, 10, 7), (-2, 12, 5), (14, 3, 6), (-18, -5, 5), (8, -10, 7), (20, -4, 4)):  # glints
            (ax, ay), (bx2, by2) = camera.project(((gx - long / 2, 0, gz), (gx + long / 2, 0, gz)))[0]
            p.setBrush(QColor(*glint))
            p.drawRoundedRect(QRectF(ax, ay - 1.5, bx2 - ax, 3), 1.5, 1.5)
    things = lp.Scene(sun=look["sun"], ambient=look["ambient"] - 0.1, fog=fog, seed=9)
    rng = things.rng
    pads = ((-17, 9, 3.0, 0.4), (-12, 12, 2.2, 2.0), (17, 6, 2.8, 4.0), (21, 1, 2.0, 1.0), (12, -11, 2.4, 3.0),
            (-22, -2, 2.2, 5.0), (-6, 14, 2.0, 1.4), (23, -6, 2.4, 2.2), (-24, 5, 2.6, 0.9))
    for px, pz, r, turn in pads[:look["pads"]]:
        things.add(*lp.disc((px, 0.08, pz), r, 10, gap=0.12, turn=turn), color=(74, 156, 82) if spot != "lantern"
                   else (40, 96, 70), vary=0.06)
    if look["pads"]:
        for px, pz in ((-17, 9), (17, 6)):
            petal = (245, 198, 214) if spot != "lantern" else (220, 232, 255)
            things.add(*lp.prism((px, 0.1, pz), 1.0, 0.0, 1.0, 6), color=petal, vary=0.06)
            things.add(*lp.prism((px, 0.1, pz), 0.5, 0.0, 1.3, 5, turn=0.5), color=(255, 232, 240))
    planks = 12
    wood = ((176, 132, 88), (160, 118, 78)) if spot != "frost" else ((150, 120, 92), (138, 108, 82))
    for i in range(planks):  # the dock: planks on posts, out from the near bank
        z = -36 + (DOCK_END + 36) * (i + 0.5) / planks
        things.add(*lp.box((DOCK_X, 1.5, z), (5.4, 0.4, (DOCK_END + 36) / planks - 0.2)), color=wood[i % 2], vary=0.05)
        if spot == "frost" and i % 3 == 0:
            things.add(*lp.box((DOCK_X, 1.75, z), (5.0, 0.1, (DOCK_END + 36) / planks - 0.6)), color=(244, 248, 252))
    for z in (-30, -19, DOCK_END - 0.6):
        for side in (-2.9, 2.9):
            things.add(*lp.prism((DOCK_X + side, -3.0, z), 0.42, 0.42, 5.6, 6), color=(112, 82, 54), vary=0.06)
    things.add(*lp.box((DOCK_X + 1.6, 2.4, DOCK_END - 2.2), (1.8, 1.4, 1.4)), color=(226, 96, 84), vary=0.05)  # a tackle box
    things.add(*lp.box((DOCK_X + 1.6, 3.2, DOCK_END - 2.2), (1.9, 0.25, 1.5)), color=(240, 232, 214))
    reed = (86, 150, 76) if spot != "frost" else (150, 130, 100)
    for a in (0.25, 0.5, 0.95, 1.2, 1.9, 2.3, 2.75, 3.6, 5.9, 5.5):  # reeds and cattails round the edge
        for _ in range(look["reeds"]):
            r = rng.uniform(0.97, 1.08)
            x, z = POND_A * r * math.cos(a + rng.uniform(-0.07, 0.07)), POND_B * r * math.sin(a + rng.uniform(-0.07, 0.07))
            tall = rng.uniform(3.5, 6.5) * (1.25 if spot == "marsh" else 1.0)
            things.add(*lp.prism((x, bank(x, z), z), 0.16, 0.05, tall, 3), color=reed, vary=0.1)
            if rng.random() < 0.5:
                things.add(*lp.prism((x, bank(x, z) + tall - 0.4, z), 0.3, 0.3, 1.3, 5), color=(120, 78, 46))
    stone = (150, 150, 144) if spot != "lantern" else (84, 90, 108)
    for x, z, size in ((-27, -12, 2.0), (-30, -8, 1.3), (25, -13, 1.8), (29, 9, 2.2), (-6, 19.5, 1.6), (4, -19, 1.2)):
        lp.rock(things, x, bank(x, z), z, size, stone)
        if spot == "frost":
            things.add(*lp.ball((x, bank(x, z) + size * 0.62, z), (size * 0.8, size * 0.22, size * 0.62), 6, 2),
                       color=(246, 250, 255))
    fir, round_leaf = look["leaf"]
    for x, z, tall, kind in ((-46, 20, 12, 0), (-36, 30, 10, 1), (-20, 34, 13, 0), (2, 36, 10, 1), (22, 33, 12, 0),
                             (40, 24, 11, 1), (52, 10, 13, 0), (-56, 2, 11, 1), (48, -14, 10, 0), (-50, -18, 12, 0),
                             (34, 40, 14, 0), (-8, 44, 12, 1)):
        y = bank(x, z)
        if spot == "frost":
            lp.tree(things, x, y, z, tall, fir)
            for i, (at, wide) in enumerate(((0.3, 0.3), (0.53, 0.23), (0.74, 0.15))):  # snow on each layer
                things.add(*lp.prism((x, y + tall * at + tall * 0.12, z), tall * wide * 0.92, 0.0, tall * 0.2, 7,
                                     turn=i * 0.4), color=(246, 250, 255), vary=0.03)
        elif spot == "marsh" and kind == 1:  # willows: a round crown with hanging strands
            lp.round_tree(things, x, y, z, tall * 1.1, round_leaf)
            for i in range(8):
                a = i * math.pi / 4
                rx, rz = x + tall * 0.34 * math.cos(a), z + tall * 0.34 * math.sin(a)
                things.add(*lp.prism((rx, y + tall * 0.3, rz), 0.3, 0.1, tall * 0.45, 3), color=round_leaf, vary=0.1)
        else:
            (lp.tree if kind == 0 else lp.round_tree)(things, x, y, z, tall, fir if kind == 0 else round_leaf)
    tints = FLOWER_TINTS.get(spot, ())
    for _ in range(look["flowers"]):
        x, z = rng.uniform(-60, 60), rng.uniform(-40, 40)
        if _shore(x, z) < 1.25 or (abs(x - DOCK_X) < 5 and z < 0):
            continue
        tint = _rgb(rng.choice(tints))
        things.add(*lp.prism((x, bank(x, z), z), 0.07, 0.07, 0.9, 3), color=(70, 140, 70))
        things.add(*lp.ball((x, bank(x, z) + 1.1, z), 0.5, 6, 3), color=tint)
    lanterns = ((-26, -10), (-30, 4), (-18, 16), (0, 21), (18, 17), (31, 3), (26, -11), (-6, -21), (DOCK_X + 3, -9))
    if spot == "lantern":
        for x, z in lanterns:  # posts with paper lanterns
            y = bank(x, z) if (x, z) != (DOCK_X + 3, -9) else 1.7
            things.add(*lp.prism((x, y, z), 0.22, 0.18, 5.2, 5), color=(70, 54, 42), vary=0.05)
            things.add(*lp.box((x, y + 5.6, z), (1.3, 1.6, 1.3)), color=(255, 186, 96), vary=0.04)
            things.add(*lp.box((x, y + 6.5, z), (1.5, 0.25, 1.5)), color=(60, 44, 34))
    things.draw(p, camera)
    if spot == "lantern":  # each lantern glows, and its light lies on the water
        p.setPen(Qt.PenStyle.NoPen)
        for x, z in lanterns:
            y = bank(x, z) if (x, z) != (DOCK_X + 3, -9) else 1.7
            sx, sy, k = camera.point(x, y + 5.6, z)
            glow = QRadialGradient(QPointF(sx, sy), 5.5 * k)
            glow.setColorAt(0.0, QColor(255, 210, 130, 170))
            glow.setColorAt(1.0, QColor(255, 180, 90, 0))
            p.setBrush(glow)
            p.drawEllipse(QPointF(sx, sy), 5.5 * k, 5.5 * k)
        for _ in range(26):  # fireflies
            x, z = rng.uniform(-40, 40), rng.uniform(-22, 36)
            sx, sy, k = camera.point(x, rng.uniform(2, 9), z)
            glow = QRadialGradient(QPointF(sx, sy), 0.9 * k)
            glow.setColorAt(0.0, QColor(240, 255, 160, 230))
            glow.setColorAt(1.0, QColor(240, 255, 160, 0))
            p.setBrush(glow)
            p.drawEllipse(QPointF(sx, sy), 0.9 * k, 0.9 * k)
    elif spot == "frost":  # falling snow, drawn into the kept picture (still, light)
        p.setPen(Qt.PenStyle.NoPen)
        for _ in range(110):
            p.setBrush(QColor(255, 255, 255, rng.randint(140, 230)))
            p.drawEllipse(QPointF(x0 + rng.uniform(0, w), y0 + rng.uniform(0, h)), *(rng.uniform(1.0, 2.4),) * 2)
    if spot == "marsh":  # the low sun's warm light over everything, strongest at the far side
        warm = QLinearGradient(QPointF(0, y0), QPointF(0, y0 + h))
        warm.setColorAt(0.0, QColor(255, 170, 110, 110))
        warm.setColorAt(0.6, QColor(255, 170, 110, 40))
        warm.setColorAt(1.0, QColor(255, 170, 110, 0))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(warm)
        p.drawRect(QRectF(x0, y0, w, h))
    p.end()
    if len(_SCENES) > 2:  # keep the spot on screen and one more, not all four
        _SCENES.pop(next(iter(_SCENES)))
    _SCENES[(detail, spot)] = image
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
    right = pg.SPOTS[spot]["name"] + (" · Paused" if v.get("paused") else
                                      (f" · {v['waiting']} waiting" if v.get("waiting") else ""))
    word = "!" + (str(settings.get("command") or "cast").strip().lstrip("!") or "cast")
    pen = sg.frame(p, W, H, settings, str(settings.get("title") or "Pond Cast"), right)
    box = QRectF(*SCENE)
    window = QPainterPath()
    window.addRoundedRect(box, 30, 30)
    p.save()
    p.setClipPath(window)
    p.drawImage(box, pond_picture(detail, spot))
    camera = _camera()
    caught = v.get("caught")
    bx, by, bz = BOBBER
    banner: list[tuple[str, float, Any, Any]] = []
    if v.get("name"):  # the rod leans out from the dock's end, its line down to the water
        base = camera.point(DOCK_X + 0.5, 1.7, DOCK_END - 1.0)
        tip = camera.point(*ROD_TIP)
        p.setPen(QPen(QColor(pg.RODS.get(v.get("rod") or "twig", pg.RODS["twig"])[4]), 5, Qt.PenStyle.SolidLine,
                      Qt.PenCapStyle.RoundCap))
        p.drawLine(QPointF(base[0], base[1]), QPointF(tip[0], tip[1]))
    if v.get("name") and not caught:
        dip = 0.35 if v.get("bob") else 0.0
        _ring(p, camera, bx, bz, 2.2 + dip * 2, 150)
        _ring(p, camera, bx, bz, 4.2 + dip * 3, 80)
        sx, sy, k = camera.point(bx, by + 0.5 - dip, bz)
        path = QPainterPath(QPointF(tip[0], tip[1]))
        path.quadTo(QPointF((tip[0] + sx) / 2, (tip[1] + sy) / 2 + 26), QPointF(sx, sy - 0.9 * k))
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
        banner = [(f"{v['name']} caught {'an' if caught['name'][:1] in 'AEIOU' else 'a'} {caught['name']}!", 28, pen.text_color, QFont.Weight.Black),
                  (f"{caught['cm']} cm · {caught['rarity'].title()} · +{caught['leaves']}"
                   + (" · Pond record!" if v.get("record") else (" · New!" if v.get("new") else ""))
                   + (f" · {pg.SPOTS[v['page']]['name']} page done!" if v.get("page") in pg.SPOTS else ""),
                   22, tint, QFont.Weight.Bold)]
    else:
        banner = [(f"The pond is quiet. Type {word} to fish", 26, pen.text_color, QFont.Weight.Bold)]
    if banner:
        tall = 22 + sum(size + 12 for _w, size, _c, _b in banner)
        strip = QRectF(box.x(), box.bottom() - tall, box.width(), tall)
        p.fillRect(strip, QColor(12, 18, 16, 190))
        y = strip.y() + 10
        for words, size, color, weight in banner:
            fitted = pen.fit(words, size, strip.width() - 40, weight)
            pen.text(QRectF(strip.x() + 20, y, strip.width() - 40, size + 10), words, fitted, color,
                     Qt.AlignmentFlag.AlignCenter, weight)
            y += size + 12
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
            "spot": "garden", "rod": "willow", "bait": "honey",
            "caught": {"id": "koi", "name": "Lily Koi", "rarity": "rare", "size": 1.2, "leaves": 36, "cm": 36},
            "new": True, "top": [("Moplet", 240), ("Budling", 120), ("Kettlekit", 75)]}


@register(KIND)
class PondCastSource(Source):
    label = "Pond Cast"
    defaults = {"command": "cast", "cast_wait_s": 60, "only_live": True, **sg.PLACE_DEFAULTS, "give_leaves": True,
                "spot": "rotate", "spot_minutes": 30, "say_spot": True, "price_scale": 100, "page_bonus": 250,
                "tournament_min": 5, "tournament_score": "biggest", "tournament_prizes": "300, 150, 75",
                "tournament_wait_s": 20, "auto_tournament_min": 0,
                "say_catches": True, "monthly_reset": True, "say_winner": True, "title": "Pond Cast",
                **sg.LOOK_DEFAULTS}
    choices = {"spot": [("rotate", "Move On Its Own"), *((k, s["name"]) for k, s in pg.SPOTS.items())],
               "tournament_score": [("biggest", "Biggest Catch Wins"), ("total", "Most Caught (cm Added Up)")]}
    ranges = {"cast_wait_s": (0, 3600, 10, "s"), "spot_minutes": (5, 240, 5, " min"), "price_scale": (0, 500, 10, "%"),
              "page_bonus": (0, 10000, 50, ""), "tournament_min": (1, 60, 1, " min"),
              "tournament_wait_s": (0, 600, 5, "s"), "auto_tournament_min": (0, 240, 5, " min")}
    labels = {"command": "Chat Command", "cast_wait_s": "Cast Wait", "only_live": "Only While Live",
              **sg.PLACE_LABELS, "give_leaves": "Give Leaves", "spot": "Fishing Spot",
              "spot_minutes": "Spot Time", "say_spot": "Say When the Spot Moves", "price_scale": "Shop Prices",
              "page_bonus": "Page Bonus", "tournament_min": "Tournament Length",
              "tournament_score": "Tournament Winner", "tournament_prizes": "Tournament Prizes",
              "tournament_wait_s": "Cast Wait in a Tournament", "auto_tournament_min": "Tournament Every",
              "say_catches": "Say Each Catch", "monthly_reset": "Reset Board Each Month",
              "say_winner": "Say the Month's Winner", "title": "Title"}
    shows_when = {"spot_minutes": ("spot", ("rotate",)), "say_spot": ("spot", ("rotate",))}
    hints = {"command": "No ! Needed", "give_leaves": "Chat Bot Points", "price_scale": "Rods and Bait",
             "page_bonus": "Leaves for a Full Spot", "auto_tournament_min": "0 Means Only by Hand",
             "tournament_prizes": "Leaves for 1st, 2nd, 3rd"}
    cards = (("Game", ("command", "cast_wait_s", "only_live", "spot", "spot_minutes", "say_spot")),
             ("Shop and Book", ("price_scale", "page_bonus")),
             ("Tournaments", ("tournament_min", "tournament_score", "tournament_prizes", "tournament_wait_s",
                              "auto_tournament_min")),
             ("Chat", ("play_twitch", "play_youtube", "play_kick", "give_leaves", "say_catches")),
             ("Board", ("monthly_reset", "say_winner")),
             ("Card", ("title", "accent_color", "text_color", "card_color", "font")))
    step_tabs = {"Who Plays": "Players", "The Pond": "Pond", "Tournaments": "Tournaments", "Pick a Look": "Look"}
    steps = (("Who Plays", ("play_twitch", "play_youtube", "play_kick", "command", "only_live", "give_leaves")),
             ("The Pond", ("spot", "spot_minutes", "say_spot", "cast_wait_s", "price_scale", "page_bonus",
                           "say_catches", "monthly_reset", "say_winner")),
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

