"""Critter Catch for apps (the companion phone app's Critter Catch page): what crittercatch.keepers, .keeper,
.critter, .guide, .shop and .picture answer, what .get says about the game now, and when crittercatch.changed goes out.

The facts are critter_book.py's (the Critter Catch window reads the same ones). The actions themselves are registered
by the plugin, so an app finds them only while Critter Catch is added. Everything runs on the window's thread.

A viewer's key holds their platform id, so an app gets a keeperId made from it instead. No name is ever logged."""

from __future__ import annotations

import base64
import hashlib
from typing import Any

from sprigcast import critter_book, critter_items, partners

SORTS = tuple(name for name, _words in critter_book.SORTS)
MOST = 50  # Keepers in one answer
FIRST_KEEPERS = 6  # who has a critter: this many are named, the rest are counted

_PEOPLE: dict[str, Any] = {"version": None, "rows": [], "ids": {}}  # everyone, made again only after a change
_GUIDE: dict[str, Any] = {}
_TOLD: list = [None]  # what the apps were last told about: (the game, the viewers)


def keeper_id(key: str) -> str:
    return hashlib.blake2s(key.encode("utf-8"), digest_size=8).hexdigest()


def _people() -> list[dict]:
    """critter_book.viewers() with their keeperId, most caught first: kept until somebody's catches or partner change."""
    version = critter_book.version()
    if _PEOPLE["version"] != version:
        rows = [{**row, "id": keeper_id(row["key"])} for row in critter_book.viewers()]
        _PEOPLE.update(version=version, rows=rows, ids={row["id"]: row for row in rows})
    return _PEOPLE["rows"]


def _row(row: dict) -> dict:
    partner = row["partner"]
    return {"keeperId": row["id"], "keeper": row["name"], "place": row["place"], "caught": row["caught"],
            "glimmers": row["glimmers"], "month": row["month"], "title": row["title"],
            "partner": None if partner is None else {
                "number": partner[0], "glimmer": bool(partner[1]), "level": partner[2]}}


def keepers(search: str = "", offset: int = 0, limit: int = MOST, sort: str = "caught") -> dict:
    wanted = search.strip().lower().lstrip("@")
    rows = [row for row in _people() if wanted in row["name"].lower()]
    if sort == "month":
        rows = sorted((row for row in rows if row["month"] > 0), key=lambda row: -row["month"])
    elif sort == "name":
        rows = sorted(rows, key=lambda row: row["name"].lower())
    return {"keepers": [_row(row) for row in rows[offset:offset + limit]], "total": len(rows)}


def keeper(wanted: str) -> dict | None:
    """One viewer's Field Journal and partner; None when no Keeper has that id."""
    _people()
    row = _PEOPLE["ids"].get(wanted)
    if row is None:
        return None
    book = critter_book.book(row["key"])
    out = {**_row(row), "numbers": book["caught"], "glimmerNumbers": book["glimmers"],
           "levels": {str(num): level for num, level in book["levels"].items()}}
    partner = book["partner"]
    if partner is not None:
        out["partner"] = {"number": partner["num"], "glimmer": bool(partner["glimmer"]), "level": partner["level"],
                          "xp": partner["xp"][0], "xpNeeded": partner["xp"][1], "growsAt": partner["at"],
                          "health": partner["health"], "fullHealth": partner["stats"][0], "effect": partner["effect"]}
    carried = book["items"]
    out["items"] = [{"id": row["id"], "name": row["name"], "kind": row["kind"], "count": carried.get(row["id"], 0)}
                    for row in critter_items.ITEMS if row["kind"] == "basket" or carried.get(row["id"])]
    return out


def shop() -> dict:
    """What viewers can buy with Chat Bot Points, for the streamer to look at."""
    return critter_book.shop()


def critter(num: int) -> dict | None:
    """Who has this critter: how many, and the first few with the level theirs was caught at."""
    if critter_book.entry(num) is None:
        return None
    found, count = [], 0
    for row in _people():
        got = critter_book.book_caught(row["key"], num)
        if got is None:
            continue
        count += 1
        if len(found) < FIRST_KEEPERS:
            found.append({**_row(row), "caughtLevel": got})
    return {"number": num, "count": count, "keepers": found}


def guide() -> dict:
    """The 151 with what the guide says about each, and a mark that changes when any picture does."""
    if not _GUIDE:
        rows = []
        for entry in critter_book.entries():
            num = entry["num"]
            more = critter_book.more(num)
            line = [n for n, _at in more["family"]]
            at = line.index(num)
            rows.append({"number": num, "name": entry["name"], "rarity": entry["rarity"], "types": entry["types"],
                         "stage": entry["stage"], "entry": entry["entry"], "kind": entry["kind"],
                         "home": entry["home"], "snack": entry["snack"], "strong": more["strong"],
                         "weak": more["weak"], "growsFrom": line[at - 1] if at else None,
                         "growsInto": line[at + 1] if at + 1 < len(line) else None, "growsAt": partners.grows_at(num)})
        sizes = [critter_book.picture(num, glimmer).stat().st_size
                 for num in range(1, len(rows) + 1) for glimmer in (False, True)]
        _GUIDE.update(critters=rows, pictures=hashlib.blake2s(repr(sizes).encode(), digest_size=6).hexdigest())
    return dict(_GUIDE)


def picture(num: int, glimmer: bool = False) -> str | None:
    """The critter's picture as it ships (WebP, 256 x 256, about 12 KB), in base64: nothing is drawn or packed again."""
    if critter_book.entry(num) is None:
        return None
    return base64.b64encode(critter_book.picture(num, glimmer).read_bytes()).decode("ascii")


def game_now() -> dict:
    """What crittercatch.get says beside its older fields: the critter's types and health, and this stream's counts."""
    got = critter_book.now_playing()
    if got is None:
        return {"live": False, "visits": 0, "caught": 0, "glimmers": 0}
    here = got["critter"]
    return {"live": got["live"], "visits": got["visits"], "caught": got["caught"], "glimmers": got["glimmers"],
            "here": None if here is None else {
                "types": critter_book.entry(here["num"])["types"], "health": round(here["health"], 2)}}


def changed() -> list[str]:
    """What the apps should read again since the last call: "game" (a visit, its health, paused or this stream's
    counts), "keepers" (somebody's catches or partner). The first call only looks."""
    got = critter_book.now_playing()
    here = got and got["critter"]
    game = None if got is None else (
        got["paused"], got["live"], got["visits"], got["caught"], got["next"] is None,
        here and (here["num"], here["glimmer"], round(here["health"], 2), len(here["caught_by"])))
    now, before = (game, critter_book.version()), _TOLD[0]
    _TOLD[0] = now
    if before is None:
        return []
    return [what for what, new, old in zip(("game", "keepers"), now, before, strict=True) if new != old]
