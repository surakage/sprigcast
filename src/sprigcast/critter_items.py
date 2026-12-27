"""What a viewer carries for the critter games: Baskets and healing items, and how hurt their partner is.

(user 2026-12-26 "need an inventory to track items along with healing ones" .. "They heal over time slowly by ticks but
to speed up they can use healing item" .. "Shop should sell healing items give them a unique name")

No Qt, and nothing of the game is imported: Critter Catch, the Critter Catch window, the phone page and the Twitch
extension all read the same list here. The counts live in the viewer's Pouch (acorn_extras: one small number per
item), a partner's health in one small file; healing is worked out when it's asked for, so nothing ticks."""

from __future__ import annotations

import logging
import threading
import time
from typing import Any

from sprigcast import community

log = logging.getLogger(__name__)

# id, name, kind, what it does (one short line), Chat Bot Points for one. Shown in this order.
ITEMS: tuple[dict[str, Any], ...] = (
    {"id": "jar", "name": "Basket", "kind": "basket", "does": "A plain woven Basket.", "points": 50},
    {"id": "honey", "name": "Honey Basket", "kind": "basket", "does": "Sticky: 1.5 times the catch chance.", "points": 150},
    {"id": "moon", "name": "Moon Basket", "kind": "basket", "does": "Glowing: 2.5 times the catch chance.", "points": 400},
    {"id": "frost", "name": "Frost Basket", "kind": "basket", "does": "Icy: 1.2 times the chance, and it can't run off.",
     "points": 220},
    {"id": "ember", "name": "Ember Basket", "kind": "basket", "does": "Hot: 1.2 times the chance, and breaking out costs it health.",
     "points": 220},
    {"id": "star", "name": "Star Basket", "kind": "basket", "does": "Lucky: 3 times the catch chance on a Glimmer.",
     "points": 300},
    # (user 2026-12-27 "need variation, heals 25 50 100 and full heal same with moves, 2 4 6 full and status effect
    # should have one item individually for each ailment"; names and prices as the user approved them in the
    # extension's redesign) "health": health points it gives back ("heals": that as a share, where a caller doesn't
    # say how much health the critter has); "adds": uses it gives back on EVERY move; "restores"/"heals" 1.0: all
    {"id": "dewdrop", "name": "Dewdrop", "kind": "healing", "does": "Heals 25 health.", "points": 40, "health": 25,
     "heals": 0.25},
    {"id": "dewberry", "name": "Dewberry", "kind": "healing", "does": "Heals 50 health.", "points": 70, "health": 50,
     "heals": 0.5},
    {"id": "honeyberry", "name": "Honeyberry", "kind": "healing", "does": "Heals 100 health.", "points": 120,
     "health": 100, "heals": 0.75},
    {"id": "sunpetal", "name": "Sunpetal Tonic", "kind": "healing", "does": "Heals your partner all the way.",
     "points": 200, "heals": 1.0},
    {"id": "zestseed", "name": "Zest Seed", "kind": "energy", "does": "Gives every move 2 uses back.", "points": 30,
     "adds": 2},
    {"id": "zestsprig", "name": "Zest Sprig", "kind": "energy", "does": "Gives every move 4 uses back.", "points": 55,
     "adds": 4},
    {"id": "zestroot", "name": "Zestroot", "kind": "energy", "does": "Gives every move 6 uses back.", "points": 80,
     "adds": 6},
    {"id": "zestbloom", "name": "Zest Bloom", "kind": "energy", "does": "Refills every move your partner knows.",
     "points": 150, "restores": 1.0},
    # (user 2026-12-26 "status effects ... affects the critter until it heals it self through grit and friendship
    # level, or by item") One remedy for each effect, and one for any. "cures": critter_battle.effects() names
    {"id": "coolmint", "name": "Coolmint Leaf", "kind": "cure", "does": "Cures Singed.", "points": 80,
     "cures": ("Singed",)},
    {"id": "warmstone", "name": "Warmstone", "kind": "cure", "does": "Cures Chilled.", "points": 80,
     "cures": ("Chilled",)},
    {"id": "drymoss", "name": "Dry Moss", "kind": "cure", "does": "Cures Soaked.", "points": 80,
     "cures": ("Soaked",)},
    {"id": "shears", "name": "Snipvine Shears", "kind": "cure", "does": "Cures Tangled.", "points": 80,
     "cures": ("Tangled",)},
    {"id": "clearbell", "name": "Clearbell", "kind": "cure", "does": "Cures Dazed.", "points": 80,
     "cures": ("Dazed",)},
    {"id": "wakepepper", "name": "Wakepepper", "kind": "cure", "does": "Cures Drowsy.", "points": 80,
     "cures": ("Drowsy",)},
    {"id": "bravenut", "name": "Bravenut", "kind": "cure", "does": "Cures Spooked.", "points": 80,
     "cures": ("Spooked",)},
    {"id": "balm", "name": "Meadow Balm", "kind": "cure", "does": "Cures any effect.", "points": 200, "cures": ()},
)
# (user 2026-12-26 "want move limit that needs an item as well to refresh also heals over time" .. "Each moves as a
# set number depending on the move and how strong it is") Every move a partner knows has its own number of uses,
# fewer the harder it hits; used ones come back with time like its health does.
MOVE_USES = ((100, 5), (80, 10), (60, 20), (0, 30))  # a move this strong or stronger: this many uses (the move's own
# "uses" in the battle data wins, when Hickory's table gives one)
MOVES_FULL_S = 1800.0  # all of a move's uses are back after this long
_MOVES = "move|"  # a move's uses are kept beside the partner's health, as move|<move>|<viewer>
HEAL_FULL_S = 1800.0  # a partner at nothing is whole again after this long, a little at a time
SPENT = 0.2  # below this share of its health a partner sits out until it has healed (or been given an item)
FILE = "critter-health.json"
MOST = 5000  # hurt partners kept (the longest healed go first; a healed one isn't kept at all)

_LOCK = threading.RLock()
_EFFECTS: dict[str, str] = {}  # critter (of()) -> the one status effect it has now
_EFFECTS_KEY = "~effects"  # where the saved file keeps them
_HURT: dict[str, list[float]] = {}  # critter (of()) -> [share of its health missing, when that was true (Unix seconds)]
_STATE: dict[str, Any] = {"read": None, "version": 0}


def item(item_id: str) -> dict[str, Any] | None:
    return next((row for row in ITEMS if row["id"] == item_id), None)


EFFECTS_LIVE = True  # a game gives critters status effects (Critter Catch 97 on), so their remedies are sold


def sold() -> list[dict[str, Any]]:
    """The items on sale now, in the order to show. A remedy is only sold once critters can get the effects it
    cures (nobody pays for something that does nothing yet)."""
    return [row for row in ITEMS if EFFECTS_LIVE or row["kind"] != "cure"]


def find(words: str) -> dict[str, Any] | None:
    """An item by what a viewer typed: its id, its name, or the first word of its name."""
    said = " ".join(str(words or "").lower().split())
    if said in ("basket", "plain"):
        return item("jar")
    for row in ITEMS:
        name = row["name"].lower()
        if said and said in (row["id"], name, name.split()[0], name.replace(" basket", "")):
            return row
    return None


def pouch_id(item_id: str) -> str:
    row = item(item_id)
    return f"bag-{item_id}" if row is None or row["kind"] == "basket" else f"item-{item_id}"


def version() -> int:
    """Moves when anybody's items or health changed here (a page fills again then)."""
    return int(_STATE["version"])


def changed() -> None:
    _STATE["version"] += 1


def inventory(key: str) -> dict[str, int]:
    """{item id: how many}, only what they have. Reading never changes anything."""
    from sprigcast import acorn_extras

    mine = acorn_extras.pouch(key)
    return {row["id"]: mine[pouch_id(row["id"])] for row in ITEMS if mine.get(pouch_id(row["id"]))}


def add(key: str, item_id: str, count: int = 1, name: str = "") -> int:
    from sprigcast import acorn_extras

    changed()
    return acorn_extras.pouch_add(key, pouch_id(item_id), max(0, int(count)), name)


def take(key: str, item_id: str) -> bool:
    from sprigcast import acorn_extras

    changed()
    return acorn_extras.pouch_take(key, pouch_id(item_id))


def shop(is_open: bool = True) -> dict[str, Any]:
    """For a page: {"open", "items": [{"id", "name", "kind", "does", "points"}]} in the order to show."""
    return {"open": bool(is_open),
            "items": [{k: row[k] for k in ("id", "name", "kind", "does", "points")} for row in sold()]}


# Health ------------------------------------------------------------------------------------------------------------


def _path():
    return community.account_file(FILE)


def _read() -> None:
    path = _path()
    if _STATE["read"] == path:
        return
    _STATE["read"] = path
    _HURT.clear()
    _EFFECTS.clear()
    try:
        saved = dict(community.load_json(path) or {})
        _EFFECTS.update({str(k): str(v) for k, v in dict(saved.pop(_EFFECTS_KEY, None) or {}).items() if v})
        for key, row in saved.items():
            _HURT[str(key)] = [max(0.0, min(1.0, float(row[0]))), float(row[1])]
    except Exception:  # noqa: BLE001 (a broken file: everybody is whole)
        log.info("critter items: health not read", exc_info=True)


def forget() -> None:
    """(tests, and a change of account) read the file again next time."""
    with _LOCK:
        _HURT.clear()
        _EFFECTS.clear()
        _STATE["read"] = None


def of(key: str, num: int, glimmer: bool = False) -> str:
    """The name one critter of one viewer is kept under here. (user 2026-12-26 "damage heals over time not full
    health, and effect carries over to other areas") Health, move uses and the status effect belong to the critter,
    not the viewer, and every game reads and writes the same record: Critter Catch, Chat Walkers fights and team
    battles (a team has three). Pass what this returns as `who` below."""
    return f"{key}#{int(num)}{'*' if glimmer else ''}"


def forget_viewer(key: str) -> None:
    """(Delete My Data) health, move uses and effects of every critter this viewer has. Their items are in the Pouch."""
    with _LOCK:
        _read()
        mine = [(kept, who) for kept in (_HURT, _EFFECTS) for who in kept
                if (rest := who.split("|")[-1]) == key or rest.startswith(f"{key}#")]
        for kept, who in mine:
            del kept[who]
        if mine:
            changed()
            _save()


def _save() -> None:
    try:
        rows: dict[str, Any] = {k: [round(v[0], 3), int(v[1])] for k, v in _HURT.items()}
        if _EFFECTS:
            rows[_EFFECTS_KEY] = dict(_EFFECTS)
        community.save_json(_path(), rows)
    except Exception:  # noqa: BLE001 (not saved: it only heals a little sooner after a restart)
        log.info("critter items: health not saved", exc_info=True)


def effect(who: str) -> str:
    """The status effect this critter has now ("" for none; one at a time). Names are critter_battle.effects()'s."""
    with _LOCK:
        _read()
        return _EFFECTS.get(who, "")


def set_effect(who: str, name: str = "") -> None:
    """It has this effect from now on, in every game, until it shakes it off or an item cures it ("" clears it)."""
    with _LOCK:
        _read()
        if (name or "") == _EFFECTS.get(who, ""):
            return
        if name:
            if len(_EFFECTS) >= MOST:
                _EFFECTS.pop(next(iter(_EFFECTS)))
            _EFFECTS[who] = str(name)
        else:
            _EFFECTS.pop(who, None)
        changed()
        _save()


def health(who: str, now: float | None = None, full_s: float = HEAL_FULL_S) -> float:
    """The share of its health a viewer's partner has now (0 to 1): what it lost heals back with time."""
    now = time.time() if now is None else now
    with _LOCK:
        _read()
        row = _HURT.get(who)
        if row is None:
            return 1.0
        missing = row[0] - max(0.0, now - row[1]) / full_s
        if missing <= 0:
            del _HURT[who]
            return 1.0
        return 1.0 - missing


def set_health(who: str, share: float, now: float | None = None) -> float:
    """Their partner has this share of its health from now on (hit, or healed by an item)."""
    now = time.time() if now is None else now
    share = max(0.0, min(1.0, float(share)))
    with _LOCK:
        _read()
        if share >= 1.0:
            _HURT.pop(who, None)
        else:
            if len(_HURT) >= MOST and who not in _HURT:
                for old in sorted(_HURT, key=lambda k: _HURT[k][1])[:MOST // 10]:
                    del _HURT[old]
            _HURT[who] = [1.0 - share, now]
        changed()
        _save()
    return share


def heal_with(key: str, who: str, item_id: str, now: float | None = None, most: float = 0.0) -> float | None:
    """Uses one healing item: the partner's health after it (a share, 0 to 1), or None (not a healing item, none
    left, or it's whole). most: the critter's full health in points, so an item that heals so many points gives
    exactly those; without it the item's share is used."""
    row = item(item_id)
    if row is None or row["kind"] != "healing" or health(who, now) >= 1.0 or not take(key, item_id):
        return None
    gives = float(row["health"]) / most if most > 0 and row.get("health") else float(row["heals"])
    return set_health(who, health(who, now) + gives, now)


def uses_of(move: dict[str, Any] | None) -> int:
    """How many uses a move has when it's fresh (move: its row in the battle data)."""
    move = move or {}
    try:
        if int(move.get("uses") or 0) > 0:
            return int(move["uses"])
    except (TypeError, ValueError):
        pass
    power = float(move.get("power") or 0)
    return next(uses for least, uses in MOVE_USES if power >= least)


def moves_left(who: str, name: str, most: int, now: float | None = None) -> int:
    """How many uses of this move a viewer's partner has now (0 to most): used ones come back with time."""
    return int(health(f"{_MOVES}{name}|{who}", now, MOVES_FULL_S) * most + 1e-6)


def use_move(who: str, name: str, most: int, now: float | None = None) -> bool:
    """One use of a move: False when it has none left."""
    share = health(f"{_MOVES}{name}|{who}", now, MOVES_FULL_S)
    if share * most + 1e-6 < 1:
        return False
    set_health(f"{_MOVES}{name}|{who}", share - 1.0 / max(1, most), now)
    return True


def keep(who: str, share: float, spent: dict[str, int] | None = None, effect: str | None = None,
         most: dict[str, int] | None = None, now: float | None = None) -> None:
    """What one fight cost a critter, kept in one go (one save): its Health share now, the uses it spent of each move
    ({move: count}, out of most[move]), and its effect (None: as it was, "" cleared). Chat Walkers calls it when a
    fight ends; set_health / use_move / set_effect would save once each."""
    now = time.time() if now is None else now
    with _LOCK:
        _read()
        rows = [(who, max(0.0, min(1.0, float(share))))]
        for name, count in (spent or {}).items():
            full = max(1, int((most or {}).get(name) or 1))
            rows.append((f"{_MOVES}{name}|{who}", health(f"{_MOVES}{name}|{who}", now, MOVES_FULL_S) - count / full))
        for name, left in rows:
            left = max(0.0, min(1.0, left))
            if left >= 1.0:
                _HURT.pop(name, None)
                continue
            if len(_HURT) >= MOST and name not in _HURT:
                for old in sorted(_HURT, key=lambda k: _HURT[k][1])[:MOST // 10]:
                    del _HURT[old]
            _HURT[name] = [1.0 - left, now]
        if effect is not None:
            if effect:
                if len(_EFFECTS) >= MOST and who not in _EFFECTS:
                    _EFFECTS.pop(next(iter(_EFFECTS)))
                _EFFECTS[who] = str(effect)
            else:
                _EFFECTS.pop(who, None)
        changed()
        _save()


def tired(who: str, now: float | None = None) -> list[str]:
    """The moves of this viewer's partner that aren't at their full count."""
    with _LOCK:
        _read()
        names = [k.split("|")[1] for k in _HURT if k.startswith(_MOVES) and k.endswith("|" + who)]
    return [name for name in names if health(f"{_MOVES}{name}|{who}", now, MOVES_FULL_S) < 1.0]


def restore_with(key: str, who: str, item_id: str, now: float | None = None) -> bool:
    """Uses one energy item: every tired move gets the item's uses back (its "adds"), or is back at its full count
    (its "restores"). False: not one, none left, or nothing to restore."""
    row = item(item_id)
    names = tired(who, now)
    if row is None or row["kind"] != "energy" or not names or not take(key, item_id):
        return False
    adds = int(row.get("adds") or 0)
    table: dict[str, Any] = {}
    if adds:
        from sprigcast import critter_battle

        table = critter_battle.moves()
    for name in names:
        spot = f"{_MOVES}{name}|{who}"
        set_health(spot, health(spot, now, MOVES_FULL_S) + adds / uses_of(table.get(name)) if adds else 1.0, now)
    return True


def cures(item_id: str, name: str) -> bool:
    """Whether this item cures this effect (an item with no list cures any)."""
    row = item(item_id)
    return bool(row and row["kind"] == "cure" and name and (not row["cures"] or name in row["cures"]))


def cure_with(key: str, who: str, item_id: str) -> str:
    """Uses one cure item on this critter: the effect it took away, or "" (wrong item, none left, or no effect)."""
    name = effect(who)
    if not cures(item_id, name) or not take(key, item_id):
        return ""
    set_effect(who, "")
    return name


def hurt(who: str, now: float | None = None) -> list[float] | None:
    """For a page that works the healing out itself: [share of its health missing, Unix seconds when that was true],
    or None when it's whole. It only changes when something happens to the critter, never while it heals."""
    health(who, now)  # (a healed one is dropped)
    with _LOCK:
        row = _HURT.get(who)
        return None if row is None else [row[0], row[1]]


def used(who: str, counts: dict[str, int] | None = None, now: float | None = None) -> list[list[Any]]:
    """Its moves that aren't at their full count: [[move, share missing, Unix seconds when that was true, full
    count], ...]. counts: {move: full count}; without it the battle data's own (uses_of)."""
    if counts is None:
        from sprigcast import critter_battle

        table = critter_battle.moves()
        counts = {name: uses_of(table.get(name)) for name in tired(who, now)}
    out = []
    with _LOCK:
        for name in tired(who, now):
            row = _HURT.get(f"{_MOVES}{name}|{who}")
            if row is not None:
                out.append([name, row[0], row[1], int(counts.get(name) or uses_of(None))])
    return out


def row_of(who: str, now: float | None = None) -> dict[str, Any]:
    """What a page's partner row gains (Briar's phone, Heather's extension): "hurt" [share missing x 1000, Unix
    seconds], "used" [[move, share missing x 1000, Unix seconds, full count], ...], "effect" its name; each left out
    when there's nothing to say, so a whole critter adds nothing."""
    out: dict[str, Any] = {}
    if (lost := hurt(who, now)) is not None:
        out["hurt"] = [round(lost[0] * 1000), int(lost[1])]
    if moves := used(who, now=now):
        out["used"] = [[name, round(share * 1000), int(at), full] for name, share, at, full in moves]
    if name := effect(who):
        out["effect"] = name
    return out
