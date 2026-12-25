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
from typing import Any

from sprigcast import critter_types

STATS = ("Health", "Power", "Guard", "Speed")
KNOWS = 4  # the newest moves it has reached
OWN_TYPE_TIMES = 1.2  # a move of the critter's own type
LUCK = 0.1  # a hit lands this much harder or softer at most

_MOVES: dict[str, dict[str, Any]] = {}
_CRITTERS: dict[int, dict[str, Any]] = {}


def _read() -> None:
    if _MOVES:
        return
    folder = critter_types.FOLDER
    for move in json.loads((folder / "moves.json").read_text("utf-8"))["moves"]:
        _MOVES[move["name"]] = move
    for num, row in json.loads((folder / "battle.json").read_text("utf-8"))["critters"].items():
        _CRITTERS[int(num)] = row


def moves() -> dict[str, dict[str, Any]]:
    """Every move by name: {"name", "type", "kind", "power", "plays", "about"}."""
    _read()
    return _MOVES


def learns(num: int) -> list[tuple[int, str]]:
    """(level, move) for everything this critter learns, lowest level first."""
    _read()
    return [(int(level), str(name)) for level, name in (_CRITTERS.get(int(num)) or {}).get("moves", ())]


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
    """Its stats at a level. Health starts higher and grows a little slower, so fights last a few turns at any level."""
    level = max(1, min(100, int(level)))
    health, power, guard, speed = base_stats(num)
    grow = 1 + level / 25
    return (round(20 + level + health * (1 + level / 40)), round(power * grow / 2 + 5), round(guard * grow / 2 + 5),
            round(speed * grow / 2 + 5))


def damage(move: str, level: int, power: int, guard: int, own: str, foe: str, luck: float = 0.0) -> int:
    """What one strike takes off: the move's power, the attacker's level and Power against the foe's Guard, x1.2 for
    a move of the attacker's own type, the type matchup, and `luck` from -1 to 1 (at most LUCK either way). A move
    that isn't a strike does none. `own` and `foe` are the two critters' types as village.json words them."""
    _read()
    known = _MOVES.get(move)
    if not known or known["kind"] != "strike":
        return 0
    hit = (2 * max(1, level) / 5 + 2) * known["power"] * max(1, power) / max(1, guard) / 22 + 2
    if known["type"] in critter_types.types_of(own):
        hit *= OWN_TYPE_TIMES
    hit *= critter_types.times(known["type"], foe)
    return max(1, round(hit * (1 + LUCK * max(-1.0, min(1.0, luck)))))
