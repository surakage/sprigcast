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
    {"id": "dewberry", "name": "Dewberry", "kind": "healing", "does": "Heals half of your partner's health.", "points": 60,
     "heals": 0.5},
    {"id": "sunpetal", "name": "Sunpetal Tonic", "kind": "healing", "does": "Heals your partner all the way.", "points": 150,
     "heals": 1.0},
    {"id": "zestroot", "name": "Zestroot", "kind": "energy", "does": "Refills every move your partner knows.", "points": 90,
     "restores": 1.0},
)
# (user 2026-12-26 "want move limit that needs an item as well to refresh also heals over time" .. "Each moves as a
# set number depending on the move and how strong it is") Every move a partner knows has its own number of uses,
# fewer the harder it hits; used ones come back with time like its health does.
MOVE_USES = ((100, 3), (80, 5), (60, 8), (0, 12))  # a move this strong or stronger: this many uses (the move's own
# "uses" in the battle data wins, when Hickory's table gives one)
MOVES_FULL_S = 1800.0  # all of a move's uses are back after this long
_MOVES = "move|"  # a move's uses are kept beside the partner's health, as move|<move>|<viewer>
HEAL_FULL_S = 1800.0  # a partner at nothing is whole again after this long, a little at a time
SPENT = 0.2  # below this share of its health a partner sits out until it has healed (or been given an item)
FILE = "critter-health.json"
MOST = 5000  # hurt partners kept (the longest healed go first; a healed one isn't kept at all)

_LOCK = threading.RLock()
_HURT: dict[str, list[float]] = {}  # viewer -> [share of its health missing, when that was true (Unix seconds)]
_STATE: dict[str, Any] = {"read": None, "version": 0}


def item(item_id: str) -> dict[str, Any] | None:
    return next((row for row in ITEMS if row["id"] == item_id), None)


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
            "items": [{k: row[k] for k in ("id", "name", "kind", "does", "points")} for row in ITEMS]}


# Health ------------------------------------------------------------------------------------------------------------


def _path():
    return community.account_file(FILE)


def _read() -> None:
    path = _path()
    if _STATE["read"] == path:
        return
    _STATE["read"] = path
    _HURT.clear()
    try:
        for key, row in (community.load_json(path) or {}).items():
            _HURT[str(key)] = [max(0.0, min(1.0, float(row[0]))), float(row[1])]
    except Exception:  # noqa: BLE001 (a broken file: everybody is whole)
        log.info("critter items: health not read", exc_info=True)


def forget() -> None:
    """(tests, and a change of account) read the file again next time."""
    with _LOCK:
        _HURT.clear()
        _STATE["read"] = None


def health(key: str, now: float | None = None, full_s: float = HEAL_FULL_S) -> float:
    """The share of its health a viewer's partner has now (0 to 1): what it lost heals back with time."""
    now = time.time() if now is None else now
    with _LOCK:
        _read()
        row = _HURT.get(key)
        if row is None:
            return 1.0
        missing = row[0] - max(0.0, now - row[1]) / full_s
        if missing <= 0:
            del _HURT[key]
            return 1.0
        return 1.0 - missing


def set_health(key: str, share: float, now: float | None = None) -> float:
    """Their partner has this share of its health from now on (hit, or healed by an item)."""
    now = time.time() if now is None else now
    share = max(0.0, min(1.0, float(share)))
    with _LOCK:
        _read()
        if share >= 1.0:
            _HURT.pop(key, None)
        else:
            if len(_HURT) >= MOST and key not in _HURT:
                for old in sorted(_HURT, key=lambda k: _HURT[k][1])[:MOST // 10]:
                    del _HURT[old]
            _HURT[key] = [1.0 - share, now]
        changed()
        try:
            community.save_json(_path(), {k: [round(v[0], 3), int(v[1])] for k, v in _HURT.items()})
        except Exception:  # noqa: BLE001 (not saved: it only heals a little sooner after a restart)
            log.info("critter items: health not saved", exc_info=True)
    return share


def heal_with(key: str, item_id: str, now: float | None = None) -> float | None:
    """Uses one healing item: the partner's health after it, or None (not a healing item, none left, or it's whole)."""
    row = item(item_id)
    if row is None or row["kind"] != "healing" or health(key, now) >= 1.0 or not take(key, item_id):
        return None
    return set_health(key, health(key, now) + float(row["heals"]), now)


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


def moves_left(key: str, name: str, most: int, now: float | None = None) -> int:
    """How many uses of this move a viewer's partner has now (0 to most): used ones come back with time."""
    return int(health(f"{_MOVES}{name}|{key}", now, MOVES_FULL_S) * most + 1e-6)


def use_move(key: str, name: str, most: int, now: float | None = None) -> bool:
    """One use of a move: False when it has none left."""
    share = health(f"{_MOVES}{name}|{key}", now, MOVES_FULL_S)
    if share * most + 1e-6 < 1:
        return False
    set_health(f"{_MOVES}{name}|{key}", share - 1.0 / max(1, most), now)
    return True


def tired(key: str, now: float | None = None) -> list[str]:
    """The moves of this viewer's partner that aren't at their full count."""
    with _LOCK:
        _read()
        names = [k.split("|")[1] for k in _HURT if k.startswith(_MOVES) and k.endswith("|" + key)]
    return [name for name in names if health(f"{_MOVES}{name}|{key}", now, MOVES_FULL_S) < 1.0]


def restore_with(key: str, item_id: str, now: float | None = None) -> bool:
    """Uses one energy item: every move is back at its full count. False: not one, none left, or nothing to restore."""
    row = item(item_id)
    names = tired(key, now)
    if row is None or row["kind"] != "energy" or not names or not take(key, item_id):
        return False
    for name in names:
        set_health(f"{_MOVES}{name}|{key}", 1.0, now)
    return True
