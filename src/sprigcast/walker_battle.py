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

A viewer's partner fights as it is (user 2026-12-26: "damage heals over time not full health, and effect carries over
to other areas"): its Health, each move's uses and its status effect come from critter_items, the one record Critter
Catch and team battles share, and what the fight cost goes back there when it ends (settle). Nobody is locked out:
a hurt partner still joins at FLOOR_SHARE of its Health, and one out of uses fights with a Tackle that never runs
out (STRUGGLE). Fighters pick for themselves with critter_battle.plan (strength and Health, never dice). An effect
does its harm each turn (status blows: [when, who, "status", effect, Health lost, word]), then may be shaken off.
"""

from __future__ import annotations

import json
from typing import Any

from sprigcast import critter_battle, critter_items, critter_types, partners

FAR = 1e6  # the placeholder last blow, until somebody is knocked out
PICK_S = {"duel": 6.0, "cup": 5.0, "royale": 3.5, "teams": 3.5, "battle": 6.0}  # each turn's time to type a move's number
IDLE_PICK_S = 2.5  # the same, after a turn nobody picked for: a fight chat isn't steering keeps moving
QUICK_S = 1.0  # a turn starts this soon once every fighter's move is picked
ACT_S = 1.25  # one move on screen, before the other one answers
AFTER_S = 0.9  # after a turn's last move, before the next pick
CHARGE_S = 1.25  # the winner's wind-up before the knock-out blow (walker_fight.CHARGE_S)
HIT_TIMES = {"duel": 1.0, "cup": 1.25, "royale": 1.6, "teams": 1.6, "battle": 2.1}  # (a team battle: six critters)  # shorter fights where many wait their turn
LONG_TURNS = 8  # from this turn on every hit does twice as much and nothing dodges: no fight goes on and on
DEFAULT_LEVEL = 10
DODGE = (0.04, 0.12, 0.02, 0.20)  # a strike misses: base, more per Speed over the foe's, and at least / at most
AUTO = ("house:", "test:", "sample:")  # walkers no viewer picks moves for
FLOOR_SHARE = 0.25  # a hurt partner joins a fight with at least this share of its Health (nobody is locked out)
STRUGGLE = "Tackle"  # what a fighter out of uses fights with: it never runs out
# The short words a fight shows when an effect lands and when it's shaken off (effects.json says it in sentences).
GOT = {"Drowsy": "Asleep!"}
OVER = {"Singed": "Cooled off!", "Chilled": "Warmed up!", "Soaked": "Dried off!", "Tangled": "Tore free!",
        "Dazed": "Clear head!", "Drowsy": "Woke up!", "Spooked": "Brave again!"}
SKIPS = {"Drowsy": "Zzz...", "Tangled": "Tangled up!"}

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


def fighter(key: str, hint: int, now: float | None = None) -> dict[str, Any]:
    got = CRITTER_OF[0](key) or (1, 0)
    num, level = int(got[0] or 1), int(got[1] or 0) or max(1, int(hint))
    glimmer = bool(got[2]) if len(got) > 2 else False
    return fighter_of(key, num, level, glimmer, mine=bool(got[1]), now=now)


def fighter_of(key: str, num: int, level: int, glimmer: bool = False, viewer: str = "", mine: bool = True,
               now: float | None = None) -> dict[str, Any]:
    """One critter as a fighter. key: who it is in the fight (a viewer, or a team's "<viewer>#<slot>"); viewer:
    whose critter it is (the key itself when ""); mine: a viewer's own critter, so its record (critter_items) is
    read and, at settle(), written."""
    viewer = viewer or key
    health, power, guard, speed = critter_battle.stats_at(num, level)
    auto = key.startswith(AUTO)
    moves = partners.moves_of(viewer, num, level) or [STRUGGLE]
    who = critter_items.of(viewer, num, glimmer) if not auto and mine else ""  # (a partner: its own record)
    share, effect, left = 1.0, "", {}
    if who:
        share, effect = critter_items.health(who, now), critter_items.effect(who)
        table = critter_battle.moves()
        left = {m: critter_items.moves_left(who, m, critter_items.uses_of(table.get(m)), now) for m in moves}
    hp = max(1, round(health * max(FLOOR_SHARE, share)))
    return {"num": num, "level": level, "types": type_of(num), "hp": hp, "most": health, "power": power,
            "guard": guard, "speed": speed, "moves": moves, "used": [], "braced": False, "boost": 0, "swift": 0,
            "weak": 0, "auto": auto, "who": who, "share": share, "start": hp, "effect": effect, "had": effect,
            "left": left, "spent": {}, "bond": partners.PARTNERS.bond(viewer) if who else 0, "num_glimmer": glimmer,
            "viewer": viewer}


def new_bout(a: str, b: str, mode: str, start: float, hint: int) -> dict[str, Any]:
    """A pair's fight; its first pick opens `start` seconds in (once they've run up to each other)."""
    return bout_of(a, fighter(a, hint), b, fighter(b, hint), mode, start)


def bout_of(a: str, fa: dict, b: str, fb: dict, mode: str, start: float) -> dict[str, Any]:
    """A fight between two fighters made already (fighter_of): a team battle's next pair, one of them carrying on."""
    fighters = {a: fa, b: fb}
    return {"a": a, "b": b, "mode": mode, "loser": "", "end": None, "finish": "slam", "fighters": fighters,
            "hp": {k: [[0.0, f["hp"]]] for k, f in fighters.items()}, "settled": False, "turn": 0, "opened": start,
            "pick_until": start + PICK_S.get(mode, 3.5), "picks": {}, "blows": [[FAR, a, "hit", "", 0, 1.0]]}


def pick(bout: dict, key: str, number: int) -> str:
    """A viewer typed a move's number: their critter uses it this turn. The move's name, or "" when it can't."""
    f = bout["fighters"].get(key)
    if f is None or bout["loser"] or not 1 <= number <= len(f["moves"]) or not _can(f, f["moves"][number - 1]):
        return ""
    bout["picks"][key] = f["moves"][number - 1]
    return bout["picks"][key]


def _can(f: dict, move: str) -> bool:
    """Whether a fighter has a use of this move left (a move with no record never runs out)."""
    return f["left"].get(move, 1) > 0


def queue(bout: dict, key: str, move: str) -> str:
    """A move picked while a turn plays (a Twitch extension tap arrives seconds late): it's that fighter's pick for
    the next turn, once. A newer one replaces it."""
    f = bout["fighters"].get(key)
    if f is None or bout["loser"] or move not in f["moves"] or not _can(f, move):
        return ""
    bout.setdefault("queued", {})[key] = move
    return move


def waiting(bout: dict, t: float) -> float:
    """Seconds left to pick this turn's moves (0 when the turn is playing or the fight is over)."""
    if bout["loser"] or t < bout["opened"]:
        return 0.0
    return max(0.0, bout["pick_until"] - t)


def effect_at(bout: dict, key: str, t: float) -> str:
    """The status effect a fighter shows t seconds in ("" for none): what it came in with, then each status blow."""
    f = bout["fighters"].get(key)
    if f is None:
        return ""
    now = f["had"]
    for at, who, how, name, *more in bout["blows"]:
        if at > t:
            break
        if who == key and how == "status":
            now = "" if more and more[1] in OVER.values() else name
    return now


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


def _view(f: dict) -> dict[str, Any]:
    """A fighter as critter_battle.plan() reads it."""
    return {"types": f["types"], "level": f["level"], "power": round(f["power"] * critter_battle.BOOST_TIMES ** f["boost"]),
            "guard": round(f["guard"] * critter_battle.WEAKEN_TIMES ** f["weak"]),
            "speed": round(f["speed"] * critter_battle.SWIFT_TIMES ** f["swift"]), "health": f["hp"], "full": f["most"],
            "effect": f["effect"], "guarding": f["braced"], "moves": f["moves"]}


def _choose(bout: dict, key: str, foe: str, late: bool) -> str:
    """This turn's move: the viewer's pick, else what the critter thinks through (plan); STRUGGLE when it has no
    uses left of anything."""
    me, them = bout["fighters"][key], bout["fighters"][foe]
    table = critter_battle.moves()
    move = bout["picks"].get(key, "")
    if not move or not _can(me, move):
        known = [m for m in me["moves"] if _can(me, m)]
        if late:  # a long fight: hit, don't wait
            known = [m for m in known if (table.get(m) or {}).get("kind") == "strike"] or known
        move = critter_battle.plan(known, _view(me), _view(them), me["left"], tuple(me["used"])) if known else ""
    if late and (table.get(move) or {}).get("kind") != "strike":
        move = next((m for m in me["moves"] if (table.get(m) or {}).get("kind") == "strike" and _can(me, m)), "")
    return move or STRUGGLE


def _spend(f: dict, move: str) -> None:
    if move in f["left"]:
        f["left"][move] = max(0, f["left"][move] - 1)
        f["spent"][move] = f["spent"].get(move, 0) + 1


def _effect(f: dict, name: str) -> float:
    """What the fighter's effect does to one of its stats (1.0: nothing) or how often (skip, miss: 0.0)."""
    return float((critter_battle.effects().get(f["effect"]) or {}).get(name, 0.0 if name in ("skip", "miss", "health")
                                                                      else 1.0))


def _turn(bout: dict, t: float, rnd) -> None:
    fighters = bout["fighters"]
    a, b = bout["a"], bout["b"]
    fast = lambda k: fighters[k]["speed"] * critter_battle.SWIFT_TIMES ** fighters[k]["swift"] * _effect(fighters[k], "speed")  # noqa: E731
    order = [a, b] if fast(a) > fast(b) or (fast(a) == fast(b) and rnd.random() < 0.5) else [b, a]
    late = bout["turn"] >= LONG_TURNS
    at = t + 0.3
    for key in order:
        foe = b if key == a else a
        me = fighters[key]
        if me["effect"] and rnd.random() < _effect(me, "skip"):  # asleep, or caught in vines: no move this turn
            bout["blows"].insert(-1, [round(at, 2), key, "status", me["effect"], 0, SKIPS.get(me["effect"], "Can't move!")])
        else:
            move = _choose(bout, key, foe, late)
            me["used"].append(move)
            _spend(me, move)
            if _act(bout, key, foe, move, at, late, rnd):
                return
        _after(bout, key, at + 0.75, rnd)
        at += ACT_S
    bout["turn"] += 1
    steered = bool(bout["picks"])
    bout["picks"] = dict(bout.get("queued") or {})  # moves picked while this turn played (the Twitch extension)
    bout["queued"] = {}
    bout["opened"] = at - ACT_S + AFTER_S + 0.2
    bout["pick_until"] = bout["opened"] + min(PICK_S.get(bout["mode"], 3.5), PICK_S.get(bout["mode"], 3.5)
                                              if steered else IDLE_PICK_S)


def _after(bout: dict, key: str, at: float, rnd) -> None:
    """After its move: its effect's harm (never the last of its Health: an effect doesn't knock out), then a chance
    to shake it off, more for a partner with a strong bond."""
    me = bout["fighters"][key]
    if not me["effect"]:
        return
    lose = min(me["hp"] - 1, round(me["most"] * _effect(me, "health")))
    if lose > 0:
        me["hp"] -= lose
        bout["blows"].insert(-1, [round(at, 2), key, "status", me["effect"], lose, f"-{lose}"])
        bout["hp"][key].append([round(at, 2), me["hp"]])
    if critter_battle.shakes_off(me["effect"], me["bond"], rnd.random()):
        bout["blows"].insert(-1, [round(at + 0.3, 2), key, "status", me["effect"], 0, OVER.get(me["effect"], "Better!")])
        me["effect"] = ""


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
    speed, theirs = speed * _effect(me, "speed"), theirs * _effect(them, "speed")
    base, more, least, most = DODGE
    dazed = me["effect"] and rnd.random() < _effect(me, "miss")
    if dazed or (not late and rnd.random() < max(least, min(most, base + more * (theirs / max(1, speed) - 1)))):
        blows.insert(-1, [round(at, 2), key, "miss", move, 0, 1.0])
        return False
    times = critter_types.times(known["type"], them["types"]) if known["type"] != "Plain" else 1.0
    hit = critter_battle.damage(move, me["level"], round(me["power"] * critter_battle.BOOST_TIMES ** me["boost"]
                                                         * _effect(me, "power")),
                                round(them["guard"] * critter_battle.WEAKEN_TIMES ** them["weak"] * _effect(them, "guard")),
                                me["types"],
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
        if not them["effect"]:
            got = critter_battle.effect_of(move, them["types"], rnd.random())
            if got:  # (one at a time; never of the strike's own type)
                them["effect"] = got
                blows.insert(-1, [round(at + 0.4, 2), foe, "status", got, 0, GOT.get(got, f"{got}!")])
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


def settle(bout: dict, now: float | None = None) -> None:
    """The fight is over: what it cost each partner goes back on its record (critter_items), once. Its Health heals
    from there with time; a joined-at-the-floor partner only loses from where it really was."""
    if bout.get("settled") or not bout["loser"]:
        return
    bout["settled"] = True
    for f in bout["fighters"].values():
        if not f["who"]:
            continue
        hp = 0 if f is bout["fighters"].get(bout["loser"]) else f["hp"]
        lost = (f["start"] - hp) / max(1, f["most"])
        share = max(0.0, min(1.0, f["share"] - lost))
        critter_items.keep(f["who"], share, f["spent"], f["effect"] if f["effect"] != f["had"] else None,
                           {m: critter_items.uses_of(critter_battle.moves().get(m)) for m in f["spent"]}, now)
        f.update(share=share, start=hp, spent={}, had=f["effect"])  # (one that fights on is kept from here)


def moves_line(bout: dict, key: str, name: str) -> str:
    """"Fern (Lv 12): 1 Scratch, 2 Leaf Swipe, 3 Quick Step" for chat."""
    f = bout["fighters"][key]
    line = ", ".join(f"{i} {m}" + (" (rested)" if not _can(f, m) else "") for i, m in enumerate(f["moves"], 1))
    return f"{name} (Lv {f['level']}): {line}" + (f" · {f['effect']}" if f["effect"] else "")


_WARMED: list[bool] = []


def warm_tables() -> None:
    """(Hickory, report SC-QEEB52: the first read of the move tables held a low-end PC's window 0.9 s) read them on a
    worker once, when a fighting leaf is made, so the first fight doesn't wait. Only where critter_battle.warm()
    is (its reads are thread-safe from then on)."""
    warm = getattr(critter_battle, "warm", None)
    if warm is None or _WARMED:
        return
    _WARMED.append(True)
    import threading

    threading.Thread(target=warm, name="critter-tables", daemon=True).start()
