"""Village Critter battle data: each critter's stats, the moves it learns and at which level, and the plain math a
fight or a catch needs (user 2026-12-25: "have level n other things in play, moveset ... a true partner critter",
"create moveset for each along with there type moves, n the level they can learn them").

The data is two files beside village.json, shared with the guide website: moves.json (every move) and battle.json
(per critter: base Health, Power, Guard, Speed, and [level, move] in the order it learns them). This module reads
them and does the sums. It changes no game by itself: Chat Walkers and Critter Catch call it when they use it.

No Qt, no pictures, no clock: numbers in, numbers out.
"""
from __future__ import annotations

import json
import threading
from typing import Any

from sprigcast import critter_types

STATS = ("Health", "Power", "Guard", "Speed")
KNOWS = 4  # the newest moves it has reached
OWN_TYPE_TIMES = 1.2  # a move of the critter's own type
LUCK = 0.35  # a hit lands this much harder or softer at most
LUCKY_ODDS, LUCKY_TIMES = 1 / 6, 1.75  # a lucky hit: how often, and how much harder
POWER_CURVE = 0.3  # how much Power over Guard counts

_MOVES: dict[str, dict[str, Any]] = {}
_EFFECTS: dict[str, dict[str, Any]] = {}
_SHAKE = [0.005, 0.75]  # effects.json: more shake-off odds per point of bond, and the most
_CRITTERS: dict[int, dict[str, Any]] = {}


_READING = threading.Lock()
_READ = [False]


def _read() -> None:
    """The three data files, read once. (report SC-QEEB52: on a slow disk the first read held the window for 0.9 s at
    a spawn) Safe from any thread, so a game can call warm() on a worker when it starts; the tables are filled
    aside and put in place whole, so nobody sees them half read."""
    if _READ[0]:
        return
    with _READING:
        if _READ[0]:
            return
        folder = critter_types.FOLDER
        moves_read = {move["name"]: move for move in json.loads((folder / "moves.json").read_text("utf-8"))["moves"]}
        critters = {int(num): row
                    for num, row in json.loads((folder / "battle.json").read_text("utf-8"))["critters"].items()}
        file = json.loads((folder / "effects.json").read_text("utf-8"))
        _SHAKE[:] = [float(file.get("bond_shake", 0.005)), float(file.get("most_shake", 0.75))]
        _MOVES.update(moves_read)
        _CRITTERS.update(critters)
        _EFFECTS.update({effect["name"]: effect for effect in file["effects"]})
        _READ[0] = True


def warm() -> None:
    """Read the data files now (call it on a worker thread at start, so the first fight or spawn doesn't wait)."""
    _read()


def moves() -> dict[str, dict[str, Any]]:
    """Every move by name: {"name", "type", "kind", "power", "uses", "plays", "about"} and, for a strike that may
    leave an effect, "effect" and "odds". A signature move also has "only" (its critter's number) and "look"."""
    _read()
    return _MOVES


def uses(move: str) -> int:
    """How many times a move can be used before it must rest (user 2026-12-26: "Each moves as a set number depending
    on the move and how strong it is"). A move nobody knows: 0. Who has used what, and uses coming back with time or
    an item, is critter_items' (it keeps them per viewer)."""
    _read()
    return int((_MOVES.get(move) or {}).get("uses", 0))


def effects() -> dict[str, dict[str, Any]]:
    """Every effect a move can leave, by name: {"name", "about", "got", "over", "shake"} and what it does
    ("health", "power", "guard", "speed", "skip", "miss": see effects.json)."""
    _read()
    return _EFFECTS


def effect_of(move: str, foe: str = "", roll: float = 0.0) -> str:
    """The effect this strike leaves on a foe of these types ("" for none): the move's own, when `roll` (0 to 1)
    falls under its odds, and never on a foe of the strike's own type (an Ember critter is not Singed by fire)."""
    _read()
    known = _MOVES.get(move) or {}
    effect = _EFFECTS.get(str(known.get("effect", "")))
    if not effect or roll >= float(known.get("odds", 0.0)) or known.get("type") in critter_types.types_of(foe):
        return ""
    return effect["name"]


def shakes_off(effect: str, bond: int = 0, roll: float = 0.0) -> bool:
    """Whether a critter shakes an effect off this turn ("through grit and friendship level"): the effect's own odds,
    a little more for every point of bond, never surer than most_shake. An effect nobody knows is always shaken."""
    _read()
    known = _EFFECTS.get(effect)
    if not known:
        return True
    return roll < min(_SHAKE[1], float(known["shake"]) + _SHAKE[0] * max(0, int(bond)))


def learns(num: int) -> list[tuple[int, str]]:
    """(level, move) for everything this critter learns, lowest level first: its family's moves and its own signature."""
    _read()
    row = _CRITTERS.get(int(num)) or {}
    out = [(int(level), str(name)) for level, name in row.get("moves", ())]
    own = row.get("signature")
    if own and (_MOVES.get(own[1]) or {}).get("only") == int(num):
        out.append((int(own[0]), str(own[1])))
        out.sort(key=lambda pair: pair[0])  # (stable: the family's moves keep their order)
    return out


def signature(num: int) -> str:
    """The one move only this critter can learn (user 2026-12-26: "each critter should have one unique attack that is
    special to them, that cannot be learned by any other"); "" when it has none. A grown form has its own, so growing
    swaps the old form's signature for the new one's: the one move growing doesn't keep."""
    _read()
    own = (_CRITTERS.get(int(num)) or {}).get("signature")
    return str(own[1]) if own and (_MOVES.get(own[1]) or {}).get("only") == int(num) else ""


def moves_at(num: int, level: int) -> list[str]:
    """The moves it knows at this level: the newest KNOWS it has reached, oldest first. It always keeps one strike."""
    reached = [name for at, name in learns(num) if at <= max(1, int(level))]
    known = reached[-KNOWS:]
    if known and not any(_MOVES[name]["kind"] == "strike" for name in known):
        strikes = [name for name in reached if _MOVES[name]["kind"] == "strike"]
        known = [strikes[-1], *known[1:]] if strikes else known
    return known


def base_stats(num: int) -> tuple[int, int, int, int]:
    """Health, Power, Guard, Speed as battle.json gives them (a critter not there: a plain 60 each)."""
    _read()
    got = (_CRITTERS.get(int(num)) or {}).get("stats") or (60, 60, 60, 60)
    return tuple(int(v) for v in got)  # type: ignore[return-value]


def stats_at(num: int, level: int) -> tuple[int, int, int, int]:
    """Its stats at a level. They grow gently (about twice from level 1 to 100), so a few levels are an edge and
    not a wall, and a fight lasts about as many turns at level 5 as at level 90."""
    level = max(1, min(100, int(level)))
    health, power, guard, speed = base_stats(num)
    grow = 1 + level / 40
    return (round(40 + health * (1 + level / 50)), round(power * grow / 2 + 5), round(guard * grow / 2 + 5),
            round(speed * grow / 2 + 5))


def damage(move: str, level: int, power: int, guard: int, own: str, foe: str, luck: float = 0.0,
           lucky: bool = False) -> int:
    """What one strike takes off: the move's power, the attacker's level, its Power against the foe's Guard (softly:
    twice the Power is not twice the hit), x1.2 for a move of the attacker's own type, the type matchup, `luck` from
    -1 to 1 (at most LUCK either way) and LUCKY_TIMES for a lucky hit (the caller rolls LUCKY_ODDS). A move that
    isn't a strike does none. `own` and `foe` are the two critters' types as village.json words them.

    Tuned by playing thousands of fights (2026-12-25): about 5 to 10 turns at every level; the same critter four
    levels lower wins about one fight in five, ten levels lower hardly ever, unless its type has the upper hand,
    when it is close to even; at equal levels the type with the upper hand nearly always wins."""
    _read()
    known = _MOVES.get(move)
    if not known or known["kind"] != "strike":
        return 0
    hit = known["power"] / 40 * (max(1, power) / max(1, guard)) ** POWER_CURVE * (80 + 0.8 * max(1, level)) / 10
    if known["type"] in critter_types.types_of(own):
        hit *= OWN_TYPE_TIMES
    hit *= critter_types.times(known["type"], foe)
    hit *= 1 + LUCK * max(-1.0, min(1.0, luck))
    return max(1, round(hit * (LUCKY_TIMES if lucky else 1.0)))


# What the moves that aren't strikes do, the same in every game (Chat Walkers fights, Critter Catch).
GUARD_TIMES = 0.5  # guard: the next hit on it does this much
BOOST_TIMES = 1.3  # boost: its Power, each use
SWIFT_TIMES = 1.3  # swift: its Speed, each use
WEAKEN_TIMES = 0.75  # weaken: the foe's Guard, each use
MOST_USES = 2  # a boost, swift or weaken counts at most this often in one fight
HEAL_SHARE = 0.3  # heal: this much of its full Health back


def pick(known: list[str], own: str, foe: str, health: float = 1.0, used: tuple[str, ...] = (), roll: float = 0.5) -> str:
    """The move a critter picks for itself: mostly its hardest-hitting strike against this foe; it heals when it is
    hurt (health = what is left, 0 to 1), and now and then opens with a helping move it hasn't used up. `roll` is
    0 to 1 from the caller's own dice, so a fight can be played again the same way."""
    _read()
    known = [name for name in known if name in _MOVES]
    if not known:
        return ""

    def worth(name: str) -> float:
        move = _MOVES[name]
        return move["power"] * critter_types.times(move["type"], foe) * (
            OWN_TYPE_TIMES if move["type"] in critter_types.types_of(own) else 1.0)

    strikes = sorted((name for name in known if _MOVES[name]["kind"] == "strike"), key=worth, reverse=True)
    heals = [name for name in known if _MOVES[name]["kind"] == "heal"]
    helps = [name for name in known if _MOVES[name]["kind"] in ("guard", "boost", "swift", "weaken")
             and used.count(name) < (1 if _MOVES[name]["kind"] == "guard" else MOST_USES)]
    if heals and health < 0.35 and roll < 0.6 and used.count(heals[0]) < MOST_USES:
        return heals[0]
    if helps and health > 0.5 and roll > 0.75:
        return helps[int(roll * 97) % len(helps)]
    return strikes[0] if strikes else known[0]


def plan(known: list[str], me: dict[str, Any], foe: dict[str, Any], left: dict[str, int] | None = None,
         used: tuple[str, ...] = ()) -> str:
    """The move a critter picks when it thinks the turn through (user 2026-12-26: "fight based on strength and hp
    expenditure so they not just attacking randomly make every move precise"; also what plays when a viewer doesn't
    pick in time). No dice: the same turn always gets the same answer.

    me and foe: {"types", "level", "power", "guard", "speed", "health", "full"} and, when they have them, "effect",
    "guarding" (its guard is up) and "moves" (the foe's four, to judge how hard it hits back). left: uses left by
    move (a move at 0 is never picked); used: what it has played this fight.

    In order: a strike that finishes the foe, the one with the most uses left among those sure to (the rare move is
    kept for later); a heal when the foe can't finish it through the heal and it gives back more than the foe takes;
    a boost, weaken or swift only when the sums say the fight ends a turn sooner (or it gets to move first) with it;
    otherwise the strike that ends the fight in the fewest turns, and among equals the one with the most uses left,
    then one that may leave an effect on a foe that has none."""
    _read()
    left = left or {}
    can = [name for name in known if name in _MOVES and left.get(name, 1) > 0]
    if not can:
        return ""
    mine, theirs = effects().get(me.get("effect", ""), {}), effects().get(foe.get("effect", ""), {})
    health, foe_health = max(1, int(me["health"])), max(1, int(foe["health"]))

    def hit(name: str, power_times: float = 1.0, guard_times: float = 1.0) -> int:
        took = damage(name, me["level"], round(me["power"] * mine.get("power", 1.0) * power_times),
                      round(foe["guard"] * theirs.get("guard", 1.0) * guard_times), me["types"], foe["types"])
        return max(1, round(took * GUARD_TIMES)) if foe.get("guarding") else took

    def turns(took: int) -> int:
        return -(-foe_health // max(1, took))

    back = max((damage(name, foe["level"], round(foe["power"] * theirs.get("power", 1.0)),
                       round(me["guard"] * mine.get("guard", 1.0)), foe["types"], me["types"])
                for name in foe.get("moves", ()) if name in _MOVES), default=0)
    strikes = {name: hit(name) for name in can if _MOVES[name]["kind"] == "strike"}
    spare = lambda name: left.get(name, uses(name))  # noqa: E731

    sure = [name for name, took in strikes.items() if took * (1 - LUCK) >= foe_health]
    if sure:
        return max(sure, key=lambda name: (spare(name), -strikes[name]))
    best = max(strikes.values(), default=0)
    first = me["speed"] * mine.get("speed", 1.0) >= foe["speed"] * theirs.get("speed", 1.0)
    if best >= foe_health and (first or back < health):
        return max((name for name, took in strikes.items() if took >= foe_health), key=lambda name: (spare(name), strikes[name]))

    for name in can:  # rest: only when it is worth more than it costs
        if _MOVES[name]["kind"] == "heal" and used.count(name) < MOST_USES:
            gain = min(me["full"] - health, round(me["full"] * HEAL_SHARE))
            hurt = health <= me["full"] * 0.4 or (back and back * 2 >= health)
            if hurt and gain > back and health + (gain if first else 0) > back:
                return name
    if strikes:
        need = turns(best)
        for name in can:
            kind = _MOVES[name]["kind"]
            if kind not in ("boost", "weaken", "swift") or used.count(name) >= MOST_USES or (back and back * 2 >= health):
                continue  # (no time for it when two hits end it)
            if kind == "swift":
                if not first and me["speed"] * mine.get("speed", 1.0) * SWIFT_TIMES >= foe["speed"] * theirs.get("speed", 1.0) and need >= 3:
                    return name
                continue
            with_it = max(hit(strike, BOOST_TIMES if kind == "boost" else 1.0, WEAKEN_TIMES if kind == "weaken" else 1.0)
                          for strike in strikes)
            if turns(with_it) + 1 < need:
                return name
        fewest = min(turns(took) for took in strikes.values())
        fresh = not foe.get("effect")
        return max((name for name, took in strikes.items() if turns(took) == fewest),
                   key=lambda name: (spare(name), bool(fresh and effect_of(name, foe["types"], 0.0)), strikes[name]))
    guards = [name for name in can if _MOVES[name]["kind"] == "guard"]
    return guards[0] if guards and back else can[0]

