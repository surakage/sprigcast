"""The Critter Catch window's facts, with no Qt: the critter guide, each viewer's catches and partner, and what the
game is doing now (user 2026-12-25: "a critter catch window along with a version inside the companion app to make it
easier to track"). Every answer is plain lists and dicts, so the phone app can show the same thing.

Nothing here changes a file or the game: the catches are Critter Catch's (its Field Journals), the partners are
partners.py's, and the guide is store/assets/critters. With Critter Catch not added, the guide still works and the
catches are read from its file."""

from __future__ import annotations

import json
import sys
import time
from typing import Any

from sprigcast import community, critter_battle, critter_growth, critter_items, critter_types, partners

KIND = "critter_catch"
FILE = "critter-catch.json"
RARITIES = (("common", "Common"), ("uncommon", "Uncommon"), ("rare", "Rare"), ("guardian", "Guardian"))
SORTS = (("caught", "Most Caught"), ("month", "Most This Month"), ("name", "A to Z"))

_ENTRIES: list[dict] = []
_FROM_FILE: dict[str, Any] = {"stamp": None, "keepers": {}}


def game():
    """The Critter Catch plugin as SprigCast loaded it, or None. Never imported by name: that would run a second
    copy of the game beside the real one."""
    from sprigcast.core.source import source_class

    cls = source_class(KIND)
    return sys.modules.get(cls.__module__) if cls is not None else None


# The guide --------------------------------------------------------------------------------------------------------

def entries() -> list[dict]:
    """The 151, in number order: {"num", "name", "rarity", "type", "types", "stage", "entry", "kind", "height",
    "weight", "home", "snack"}."""
    if not _ENTRIES:
        folder = partners._assets()
        facts = json.loads((folder / "facts.json").read_text("utf-8"))
        for num, name, rarity, kind, stage, entry, *_ in json.loads((folder / "village.json").read_text("utf-8")):
            more = facts.get(str(num)) or {}
            _ENTRIES.append({"num": int(num), "name": name, "rarity": rarity, "type": kind,
                             "types": list(critter_types.types_of(kind)), "stage": stage, "entry": entry,
                             "kind": more.get("kind", ""), "height": more.get("height_cm"),
                             "weight": more.get("weight_kg"), "home": more.get("home", ""),
                             "snack": more.get("snack", "")})
    return _ENTRIES


def entry(num: int) -> dict | None:
    rows = entries()
    return rows[num - 1] if 1 <= num <= len(rows) else None


def picture(num: int, glimmer: bool = False):
    """The file of a critter's picture (256 x 256)."""
    return partners._assets() / f"{partners.name_of(num).lower()}{'-glimmer' if glimmer else ''}.webp"


def family(num: int) -> list[tuple[int, int | None]]:
    """Its family from the first form on: [(number, the level it grows at or None), ...]."""
    first = num
    while first > 1 and partners.next_form(first - 1) == first:
        first -= 1
    line = [first]
    while (after := partners.next_form(line[-1])) is not None:
        line.append(after)
    return [(n, partners.grows_at(n)) for n in line]


def more(num: int) -> dict:
    """What the guide's page adds: {"strong", "weak", "wild": (low, high), "moves": [(level, move, type)], "family"}."""
    row = entry(num) or {}
    known = critter_battle.moves()
    return {"strong": list(critter_types.strong_against(row.get("type", ""))),
            "weak": list(critter_types.weak_to(row.get("type", ""))),
            "wild": critter_growth.wild_range(num, row.get("stage", "")),
            "moves": [(at, move, known[move]["type"]) for at, move in critter_battle.learns(num) if move in known],
            "family": family(num)}


def guide(words: str = "", rarity: str = "", kind: str = "") -> list[int]:
    """The numbers that match a search (a name, a number or a type), a rarity and a type."""
    wanted = words.strip().lower().lstrip("#")
    found = []
    for row in entries():
        if rarity and row["rarity"] != rarity or kind and kind not in row["types"]:
            continue
        if wanted and wanted not in row["name"].lower() and not row["type"].lower().startswith(wanted) \
                and not (wanted.isdigit() and int(wanted) == row["num"]):
            continue
        found.append(row["num"])
    return found


# The viewers ------------------------------------------------------------------------------------------------------

def _keepers() -> dict[str, dict]:
    """key -> their Field Journal: the running game's, or its file's when the game isn't added."""
    cc = game()
    if cc is not None:
        return cc.JOURNAL.keepers
    path = community.account_file(FILE)
    try:
        stamp = (str(path), path.stat().st_mtime_ns) if path is not None else None
    except OSError:
        stamp = None
    if stamp != _FROM_FILE["stamp"]:
        data = community.load_json(path) if stamp else {}
        current = getattr(community, "in_season", None)
        old = current is not None and not current(data)  # from before everyone started as new: empty
        _FROM_FILE.update(stamp=stamp, keepers={} if old else dict(data.get("keepers") or {}))
    return _FROM_FILE["keepers"]


def _numbers(mask: Any) -> list[int]:
    try:
        bits = int(str(mask or "0"), 16)
    except ValueError:
        return []
    return [n for n in range(1, len(entries()) + 1) if bits >> n & 1]


def version() -> tuple:
    """Changes when a viewer's catches or partner did, so a page is only filled again then."""
    keepers = _keepers()
    return (len(keepers), sum(int(k.get("catches", 0)) for k in keepers.values()), partners.PARTNERS.version,
            critter_items.version(), shop()["open"])


def shop() -> dict:
    """(Briar) The shop for a page: {"open": is it on for this stream, "items": [{"id", "name", "kind" ("basket",
    "healing"), "does", "points"}]} in the order to show. Chat Bot Points only: Bits packs are the extension's."""
    module = game()
    settings = getattr(module, "_SETTINGS", None) or {}
    is_open = bool(module is not None and settings.get("basket_bag", True))
    return critter_items.shop(is_open)


def inventory(key: str) -> dict[str, int]:
    """(Briar) {item id: how many} a viewer carries. Read only: opening a page never hands out anything."""
    return critter_items.inventory(key)


def viewers(words: str = "", sort: str = "caught") -> list[dict]:
    """Everyone with a catch or a partner: {"key", "place", "name", "caught", "glimmers", "month", "title",
    "partner": (number, glimmer, level) or None}."""
    keepers = _keepers()
    book = partners.PARTNERS
    with book.lock:
        names = {k: str(r.get("name") or "") for k, r in book.viewers.items() if r.get("now")}
    wanted, rows = words.strip().lower().lstrip("@"), []
    for key in dict.fromkeys([*keepers, *names]):
        place = key.partition(":")[0]
        if place not in ("twitch", "youtube", "kick", "tiktok"):  # the streamer's own tests, house walkers
            continue
        k = keepers.get(key) or {}
        name = str(k.get("name") or names.get(key) or "") or key.partition(":")[2]
        if wanted and wanted not in name.lower():
            continue
        rows.append({"key": key, "place": place, "name": name, "caught": len(_numbers(k.get("v"))),
                     "glimmers": len(_numbers(k.get("g"))), "month": int(k.get("month", 0)),
                     "title": str(k.get("title") or ""), "partner": book.partner(key)})
    rows.sort(key=lambda r: r["name"].lower())
    if sort in ("caught", "month"):
        rows.sort(key=lambda r: -r[sort])
    return rows


def book(key: str) -> dict:
    """One viewer's: {"caught": [numbers], "glimmers": [numbers], "levels": {number: highest caught}, "partner": as
    partners.view() or None}. A partner that grew counts, as it does in their Field Journal."""
    keeper = _keepers().get(key) or {}
    levels = keeper.get("lv") if isinstance(keeper.get("lv"), dict) else {}
    return {"caught": _numbers(keeper.get("v")), "glimmers": _numbers(keeper.get("g")),
            "levels": {int(n): int(lv) for n, lv in levels.items() if str(n).isdigit()},
            "partner": _with_health(partners.PARTNERS.view(key), key), "items": inventory(key)}


def _with_health(partner: Any, key: str) -> Any:
    """Their partner's row with "health": the share of its health it has now (0 to 1; it heals with time)."""
    if isinstance(partner, dict):
        got = partners.PARTNERS.partner(key)
        who = critter_items.of(key, got[0], got[1]) if got else key
        partner = {**partner, "health": round(critter_items.health(who), 3), "effect": critter_items.effect(who)}
    return partner


def book_caught(key: str, num: int) -> int | None:
    """The highest level this viewer caught this critter at (0: caught before levels, or grown); None: not caught."""
    keeper = _keepers().get(key) or {}
    try:
        if not int(str(keeper.get("v") or "0"), 16) >> num & 1:
            return None
    except ValueError:
        return None
    levels = keeper.get("lv") if isinstance(keeper.get("lv"), dict) else {}
    return int(levels.get(str(num), 0))


def caught_by(num: int) -> int:
    """How many viewers have caught this critter."""
    bit = 1 << num
    total = 0
    for keeper in _keepers().values():
        try:
            total += bool(int(str(keeper.get("v") or "0"), 16) & bit)
        except ValueError:
            continue
    return total


def keepers_of(num: int, most: int = 5) -> list[str]:
    """The names of the first few who have caught this critter, whoever has caught the most first."""
    return [row["name"] for row in viewers() if num in _numbers((_keepers().get(row["key"]) or {}).get("v"))][:most]


# The game now -----------------------------------------------------------------------------------------------------

def now_playing(now: float | None = None) -> dict | None:
    """None when Critter Catch isn't added. {"critter": {"num", "name", "glimmer", "level", "left", "health",
    "caught_by"} or None, "paused", "live", "next" (seconds or None), "visits", "caught", "glimmers", "top":
    [(name, catches this month)]}."""
    cc = game()
    if cc is None:
        return None
    now = time.monotonic() if now is None else now
    state, visit = cc.STATE, cc.STATE.visit
    here = None
    if visit is not None and visit.status == "wild":
        full = int(getattr(visit, "health_max", 0))
        here = {"num": visit.critter.num, "name": visit.critter.name, "glimmer": visit.glimmer, "level": visit.level,
                "left": max(0, round(visit.ends - now)),
                "health": cc.health_shown(visit, now) if full else 1.0, "caught_by": list(visit.caught_by)}
    return {"critter": here, "paused": state.paused, "live": state.live,
            "next": None if state.next_at is None else max(0, round(state.next_at - now)),
            "visits": int(state.session.get("visits", 0)), "caught": len(state.session.get("caught") or []),
            "glimmers": len(state.session.get("glimmers") or []),
            "top": [(k["name"], int(k["month"])) for k in cc.JOURNAL.top(5)]}
