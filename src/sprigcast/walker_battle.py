"""Chat Walkers' fights, turn by turn (user 2026-12-25: "make this into a true Pokémon experience and a true partner
critter", plan part 3: "A Chat Walkers duel becomes a turn-by-turn battle between the two partners").

Each fighter is its walker's critter at its partner's level, with that critter's stats, moves and types from
critter_battle / critter_types (the same numbers Critter Catch uses). Every turn opens with a few seconds for each
viewer to type a move's number (1 to 4); a fighter nobody picks for chooses itself (critter_battle.pick), so a fight
never stalls. Then the faster one moves first, the other answers, and their Health bars go down. The first at 0 is
knocked out with the finishing move walker_fight already plays.

A bout keeps the shape walker_fight and the picture know: `blows` are [when, who, how, move, amount, note] in the
fight's own seconds (a hit also says whether it was a lucky one), with `how` "hit", "miss" or "help" (a move that isn't a strike). Until somebody is knocked out
the last blow is a placeholder far in the future (FAR), so nothing ends early; at the knock-out it becomes the real
last blow, `loser` is set and `end` says when. `hp` keeps each fighter's Health over time for the bars.

A walker with no level (house walkers, Simulate's, a viewer with Starter Critters off) fights at the average level of
the others in it (DEFAULT_LEVEL when nobody has one). No Qt here: numbers in, numbers out.
"""

from __future__ import annotations

import json
from typing import Any

from sprigcast import critter_battle, critter_types, partners

FAR = 1e6  # the placeholder last blow, until somebody is knocked out
PICK_S = {"duel": 6.0, "cup": 5.0, "royale": 3.5, "teams": 3.5}  # each turn's time to type a move's number
IDLE_PICK_S = 2.5  # the same, after a turn nobody picked for: a fight chat isn't steering keeps moving
QUICK_S = 1.0  # a turn starts this soon once every fighter's move is picked
ACT_S = 1.25  # one move on screen, before the other one answers
AFTER_S = 0.9  # after a turn's last move, before the next pick
CHARGE_S = 1.25  # the winner's wind-up before the knock-out blow (walker_fight.CHARGE_S)
HIT_TIMES = {"duel": 1.0, "cup": 1.25, "royale": 1.6, "teams": 1.6}  # shorter fights where many wait their turn
LONG_TURNS = 8  # from this turn on every hit does twice as much and nothing dodges: no fight goes on and on
DEFAULT_LEVEL = 10
DODGE = (0.04, 0.12, 0.02, 0.20)  # a strike misses: base, more per Speed over the foe's, and at least / at most
AUTO = ("house:", "test:", "sample:")  # walkers no viewer picks moves for

CRITTER_OF: list = [lambda key: None]  # key -> (critter number, its level or 0); set by Chat Walkers
_TYPES: dict[int, str] = {}


def type_of(num: int) -> str:
    """A critter's type as village.json words it ("Moss", "Brook / Night")."""
    if not _TYPES:
        try:
            rows = json.loads((critter_types.FOLDER / "village.json").read_text("utf-8"))
            _TYPES.update((int(r[0]), str(r[3])) for r in rows)
        except (OSError, ValueError, IndexError):
            _TYPES[0] = ""
    return _TYPES.get(int(num), "")


def average_level(keys) -> int:
    """The level a walker without one fights at: the others' average."""
    levels = [got[1] for got in (CRITTER_OF[0](k) for k in keys) if got and got[1]]
    return round(sum(levels) / len(levels)) if levels else DEFAULT_LEVEL


def fighter(key: str, hint: int) -> dict[str, Any]:
    got = CRITTER_OF[0](key) or (1, 0)
    num, level = int(got[0] or 1), int(got[1] or 0) or max(1, int(hint))
    health, power, guard, speed = critter_battle.stats_at(num, level)
    return {"num": num, "level": level, "types": type_of(num), "hp": health, "most": health, "power": power,
            "guard": guard, "speed": speed, "moves": partners.moves_of(key, num, level) or ["Tackle"], "used": [],
            "braced": False, "boost": 0, "swift": 0, "weak": 0, "auto": key.startswith(AUTO)}


def new_bout(a: str, b: str, mode: str, start: float, hint: int) -> dict[str, Any]:
    """A pair's fight; its first pick opens `start` seconds in (once they've run up to each other)."""
    fighters = {a: fighter(a, hint), b: fighter(b, hint)}
    return {"a": a, "b": b, "mode": mode, "loser": "", "end": None, "finish": "slam", "fighters": fighters,
            "hp": {k: [[0.0, f["most"]]] for k, f in fighters.items()}, "turn": 0, "opened": start,
            "pick_until": start + PICK_S.get(mode, 3.5), "picks": {}, "blows": [[FAR, a, "hit", "", 0, 1.0]]}


def pick(bout: dict, key: str, number: int) -> str:
    """A viewer typed a move's number: their critter uses it this turn. The move's name, or "" when it can't."""
    f = bout["fighters"].get(key)
    if f is None or bout["loser"] or not 1 <= number <= len(f["moves"]):
        return ""
    bout["picks"][key] = f["moves"][number - 1]
    return bout["picks"][key]


def queue(bout: dict, key: str, move: str) -> str:
    """A move picked while a turn plays (a Twitch extension tap arrives seconds late): it's that fighter's pick for
    the next turn, once. A newer one replaces it."""
    f = bout["fighters"].get(key)
    if f is None or bout["loser"] or move not in f["moves"]:
        return ""
    bout.setdefault("queued", {})[key] = move
    return move


def waiting(bout: dict, t: float) -> float:
    """Seconds left to pick this turn's moves (0 when the turn is playing or the fight is over)."""
    if bout["loser"] or t < bout["opened"]:
        return 0.0
    return max(0.0, bout["pick_until"] - t)


def hp_at(bout: dict, key: str, t: float) -> tuple[int, int]:
    """(Health, full Health) as the bar shows it t seconds in."""
    rows = bout["hp"].get(key) or [[0.0, 1]]
    now = rows[0][1]
    for at, hp in rows:
        if at > t:
            break
        now = hp
    return now, bout["fighters"][key]["most"]


def step(bout: dict, t: float, rnd) -> bool:
    """Play the next turn once its moves are picked or its time to pick is up. Whether a turn was played."""
    if bout["loser"] or t < bout["opened"]:
        return False
    people = [k for k, f in bout["fighters"].items() if not f["auto"]]
    ready = all(k in bout["picks"] for k in people) and t >= bout["opened"] + QUICK_S
    if t < bout["pick_until"] and not ready:
        return False
    _turn(bout, t, rnd)
    return True


def _turn(bout: dict, t: float, rnd) -> None:
    fighters = bout["fighters"]
    a, b = bout["a"], bout["b"]
    fast = lambda k: fighters[k]["speed"] * critter_battle.SWIFT_TIMES ** fighters[k]["swift"]
    order = [a, b] if fast(a) > fast(b) or (fast(a) == fast(b) and rnd.random() < 0.5) else [b, a]
    late = bout["turn"] >= LONG_TURNS
    at = t + 0.3
    for key in order:
        foe = b if key == a else a
        me, them = fighters[key], fighters[foe]
        move = bout["picks"].get(key) or critter_battle.pick(me["moves"], me["types"], them["types"],
                                                             me["hp"] / me["most"], tuple(me["used"]), rnd.random())
        if late and critter_battle.moves()[move]["kind"] != "strike":  # a long fight: hit, don't wait
            move = next((m for m in me["moves"] if critter_battle.moves()[m]["kind"] == "strike"), move)
        me["used"].append(move)
        if _act(bout, key, foe, move, at, late, rnd):
            return
        at += ACT_S
    bout["turn"] += 1
    steered = bool(bout["picks"])
    bout["picks"] = dict(bout.get("queued") or {})  # moves picked while this turn played (the Twitch extension)
    bout["queued"] = {}
    bout["opened"] = at - ACT_S + AFTER_S + 0.2
    bout["pick_until"] = bout["opened"] + min(PICK_S.get(bout["mode"], 3.5), PICK_S.get(bout["mode"], 3.5)
                                              if steered else IDLE_PICK_S)


def _act(bout: dict, key: str, foe: str, move: str, at: float, late: bool, rnd) -> bool:
    """One move, `at` seconds in. Whether it knocked the foe out."""
    me, them = bout["fighters"][key], bout["fighters"][foe]
    known = critter_battle.moves().get(move) or {"kind": "strike", "type": "Plain", "plays": "punch"}
    kind = known["kind"]
    blows = bout["blows"]
    if kind != "strike":
        note = _help(me, them, kind)
        if kind == "heal" and note:
            bout["hp"][key].append([at + 0.3, me["hp"]])
        blows.insert(-1, [round(at, 2), key, "help", move, note[1] if note else 0, note[0] if note else "No effect"])
        return False
    speed = me["speed"] * critter_battle.SWIFT_TIMES ** me["swift"]
    theirs = them["speed"] * critter_battle.SWIFT_TIMES ** them["swift"]
    base, more, least, most = DODGE
    if not late and rnd.random() < max(least, min(most, base + more * (theirs / max(1, speed) - 1))):
        blows.insert(-1, [round(at, 2), key, "miss", move, 0, 1.0])
        return False
    times = critter_types.times(known["type"], them["types"]) if known["type"] != "Plain" else 1.0
    hit = critter_battle.damage(move, me["level"], round(me["power"] * critter_battle.BOOST_TIMES ** me["boost"]),
                                round(them["guard"] * critter_battle.WEAKEN_TIMES ** them["weak"]), me["types"],
                                them["types"], rnd.uniform(-1.0, 1.0), lucky := rnd.random() < critter_battle.LUCKY_ODDS)
    hit *= HIT_TIMES.get(bout["mode"], 1.0) * (2 if late else 1)
    if them["braced"]:
        hit *= critter_battle.GUARD_TIMES
        them["braced"] = False
    hit = max(1, round(hit))
    them["hp"] = max(0, them["hp"] - hit)
    if them["hp"] > 0:
        blows.insert(-1, [round(at, 2), key, "hit", move, hit, times, lucky])
        bout["hp"][foe].append([round(at, 2), them["hp"]])
        return False
    end = round(at + CHARGE_S, 2)  # the winner gathers itself, then the finishing move lands
    blows[-1] = [end, key, "hit", move, hit, times, lucky]
    bout["hp"][foe].append([end, 0])
    bout["loser"], bout["end"] = foe, end
    bout["finish"] = ("slam", "dash", "spin")[(len(move) + bout["turn"]) % 3]
    return True


def _help(me: dict, them: dict, kind: str) -> tuple[str, int] | None:
    """A move that isn't a strike: what it did, as (the word shown, Health won back), or None when it's used up."""
    if kind == "guard":
        me["braced"] = True
        return "Braced!", 0
    if kind == "heal":
        heals = sum(1 for m in me["used"][:-1] if (critter_battle.moves().get(m) or {}).get("kind") == "heal")
        if heals >= critter_battle.MOST_USES or me["hp"] >= me["most"]:
            return None
        back = min(me["most"] - me["hp"], round(me["most"] * critter_battle.HEAL_SHARE))
        me["hp"] += back
        return f"+{back}", back
    field, word, who = {"boost": ("boost", "Power up!", me), "swift": ("swift", "Speed up!", me),
                        "weaken": ("weak", "Guard down!", them)}.get(kind, ("", "", me))
    if not field or who[field] >= critter_battle.MOST_USES:
        return None
    who[field] += 1
    return word, 0


def moves_line(bout: dict, key: str, name: str) -> str:
    """"Fern (Lv 12): 1 Scratch, 2 Leaf Swipe, 3 Quick Step" for chat."""
    f = bout["fighters"][key]
    return f"{name} (Lv {f['level']}): " + ", ".join(f"{i} {m}" for i, m in enumerate(f["moves"], 1))
