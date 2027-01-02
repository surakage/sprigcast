"""What Acorn Toss keeps for each viewer between streams (user 2026-12-23, "All of the list" of what we take from
Viewer Attack, our own way; "when they redeem them, does it store for them ... what if they dont use it right away?").

    Pouch        what a viewer has bought or earned and not thrown yet: bundles (10 or 25 of one throwable for less),
                 a free special from a full Stamp Card, a Bits Basket that found no critter out, and any Bits
                 purchase that couldn't play (Acorn Toss wasn't on screen). Kept on this PC, across streams and
                 restarts; nothing runs out. Thrown from the extension any time Acorn Toss is on.
    Medals       Bronze, Silver, Gold and Platinum for throwing one thing 5, 10, 15 and 25 times.
    Stamp Card   one stamp a stream day; Stamps In a Row in a row fill the card and give a random special (in the
                 Pouch). Missing a stream day starts the row again, unless the viewer buys that day's stamp with Bits.
    Golden       how many Golden Acorns a viewer has thrown (the Bits goal's prize).
    Earnings     Bits and Leaves spent each day, and what was thrown most (Tools > Twitch Extension).

One small file a Twitch account (plugins-data/accounts/twitch-<login>/acorn-toss.json), saved when it changes.
Critter Catch keeps its saved Bits Baskets here too (item "basket"), so they outlast a restart.
"""

from __future__ import annotations

import logging
import threading
import time
from typing import Any

log = logging.getLogger(__name__)

FILE = "acorn-toss.json"
MEDALS = ((25, "platinum"), (15, "gold"), (10, "silver"), (5, "bronze"))  # throws of one thing -> medal
MEDAL_NAMES = {"bronze": "Bronze", "silver": "Silver", "gold": "Gold", "platinum": "Platinum"}
POUCH_MOST = 999  # of one thing in one viewer's Pouch
VIEWERS_MOST = 20_000  # the least-recently seen go past it (their Pouch is kept: only those with an empty one go)
DAYS_KEPT = 120  # of earnings
STREAM_DAYS_KEPT = 60
_LOCK = threading.RLock()
_DATA: dict[str, Any] = {}
_AT: list[Any] = [None]  # the file _DATA was read from (None: signed out, nothing is kept)
_LISTED = [False]  # whether community's backups know this file (_listed)
CHANGED: set[str] = set()  # viewers whose part changed since the extension was last sent theirs


def _file():
    from sprigcast import community

    return community.account_file(FILE)


def load() -> dict[str, Any]:
    """Everything kept, for the account signed in now: another account's file is read when that changes, so one
    account's Pouches are never saved over another's."""
    with _LOCK:
        path = _file()
        if not _DATA or path != _AT[0]:
            from sprigcast import community

            if _DATA:
                log.info("acorn toss: another account, so its own Pouches, stamps and medals are read")
            _listed()
            _AT[0] = path
            CHANGED.clear()
            _read(community.load_json(path))
        return _DATA


def _read(got: dict[str, Any]) -> None:
    _DATA.clear()
    for key in ("pouch", "names", "thrown", "stamps", "golden", "earned", "seen"):
        _DATA[key] = got.get(key) if isinstance(got.get(key), dict) else {}
    _DATA["days"] = [d for d in got.get("days") or [] if isinstance(d, str)][-STREAM_DAYS_KEPT:]


def _listed() -> None:
    """Restore (and another account signing in) tells this file's keeper."""
    if not _LISTED[0]:
        from sprigcast import community

        _LISTED[0] = True
        community.board(FILE, None, _put_back)


def _put_back(_obj, path) -> None:
    """The file was swapped (Restore). Pouches hold what viewers used Bits on, for other plugins too, so nobody's ever
    gets smaller: of each thing, the most there was before or in the backup."""
    with _LOCK:
        if not _DATA or path is None or path != _AT[0]:
            return  # nothing read yet, or another account: load() reads the right file when it's asked
        from sprigcast import community

        was = {key: dict(_DATA[key]) for key in ("pouch", "names", "seen")}
        sent = {k for part in ("pouch", "thrown", "stamps", "golden") for k in _DATA[part]}
        _read(community.load_json(path))
        short = False
        for key, mine in was["pouch"].items():
            theirs = _DATA["pouch"].setdefault(key, {})
            for item, n in mine.items():
                if int(n) > int(theirs.get(item, 0)):
                    theirs[item], short = int(n), True
            for part in ("names", "seen"):
                if key in was[part]:
                    _DATA[part].setdefault(key, was[part][key])
        if short:
            save()
        CHANGED.update(sent)
        mark_all()


def clear_counts() -> None:
    """Clear Data: every viewer's stamps, medals and Golden Acorns, and the earnings. Pouches stay: viewers used Bits
    on what's in them, and Critter Catch, Pond Cast and others keep their things there too."""
    with _LOCK:
        data = load()
        CHANGED.update(k for part in ("thrown", "stamps", "golden") for k in data[part])
        for part in ("thrown", "stamps", "golden", "earned"):
            data[part] = {}
        data["days"] = []
        for part in ("names", "seen"):
            data[part] = {k: v for k, v in data[part].items() if k in data["pouch"]}
        save()


def save() -> None:
    from sprigcast import community

    with _LOCK:
        data = load()
        if len(data["seen"]) > VIEWERS_MOST:
            for key, _at in sorted(data["seen"].items(), key=lambda kv: kv[1])[:len(data["seen"]) - VIEWERS_MOST]:
                if not data["pouch"].get(key):
                    for part in ("names", "thrown", "stamps", "golden", "seen"):
                        data[part].pop(key, None)
        community.save_soon(_file(), {k: v for k, v in data.items()})  # (often from the window's thread, in chat)


def forget() -> None:
    """(tests, and a change of Twitch account) read the file again next time."""
    with _LOCK:
        _DATA.clear()
        CHANGED.clear()


def forget_viewer(key: str) -> None:
    """Their Pouch, stamps and medals go (Delete My Data in the phone app: forget_viewer.py)."""
    with _LOCK:
        data = load()
        had = [data[part].pop(key, None) for part in ("pouch", "names", "thrown", "stamps", "golden", "seen")]
        CHANGED.discard(key)
        if any(value is not None for value in had):
            save()


def take_changed(most: int = 100) -> list[str]:
    """Up to `most` viewers whose part changed (taken: put back with mark_all after a call that didn't go)."""
    with _LOCK:
        keys = list(CHANGED)[:most]
        CHANGED.difference_update(keys)
        return keys


def mark_all() -> None:
    """Every viewer with something is sent again (after pairing, or a round that didn't go through)."""
    with _LOCK:
        data = load()
        CHANGED.update(k for part in ("pouch", "thrown", "stamps", "golden") for k in data[part])


def today() -> str:
    return time.strftime("%Y-%m-%d")


def _seen(key: str, name: str = "") -> None:
    CHANGED.add(key)
    data = load()
    data["seen"][key] = int(time.time())
    if name:
        data["names"][key] = str(name)[:25]


# Pouch -----------------------------------------------------------------------------------------------------------


def pouch(key: str) -> dict[str, int]:
    with _LOCK:
        return {item: int(n) for item, n in (load()["pouch"].get(key) or {}).items() if int(n) > 0}


def pouch_add(key: str, item: str, n: int = 1, name: str = "") -> int:
    """Puts n of `item` in the viewer's Pouch; how many they have now."""
    with _LOCK:
        data = load()
        mine = data["pouch"].setdefault(key, {})
        mine[item] = min(POUCH_MOST, int(mine.get(item, 0)) + max(0, int(n)))
        _seen(key, name)
        save()
        return mine[item]


def pouch_set(key: str, item: str, n: int, name: str = "") -> None:
    """The viewer has exactly n of `item` from now on, in one save."""
    with _LOCK:
        load()["pouch"].setdefault(key, {})[item] = max(0, min(POUCH_MOST, int(n)))
        _seen(key, name)
        save()


def pouch_take(key: str, item: str) -> bool:
    """Takes one `item` out of the Pouch: False when there's none."""
    with _LOCK:
        data = load()
        mine = data["pouch"].get(key) or {}
        if int(mine.get(item, 0)) <= 0:
            return False
        CHANGED.add(key)
        mine[item] = int(mine[item]) - 1
        if mine[item] <= 0:
            del mine[item]
        if not mine:
            data["pouch"].pop(key, None)
        save()
        return True


# Medals ----------------------------------------------------------------------------------------------------------


def medal_for(count: int) -> str:
    return next((medal for least, medal in MEDALS if count >= least), "")


def count_throw(key: str, item: str, name: str = "") -> str:
    """Counts a throw: the medal it just earned ("gold"), or ""."""
    with _LOCK:
        data = load()
        mine = data["thrown"].setdefault(key, {})
        before = int(mine.get(item, 0))
        mine[item] = before + 1
        _seen(key, name)
        save()
        new = medal_for(before + 1)
        return new if new != medal_for(before) else ""


def medals(key: str) -> list[list]:
    """[[item, medal or "", throws]] of everything the viewer has thrown, most first."""
    with _LOCK:
        thrown = load()["thrown"].get(key) or {}
        return [[item, medal_for(int(n)), int(n)] for item, n in sorted(thrown.items(), key=lambda kv: -int(kv[1]))]


# Stamp Card ------------------------------------------------------------------------------------------------------


def _stream_days(data: dict[str, Any], day: str) -> list[str]:
    if not data["days"] or data["days"][-1] != day:
        data["days"].append(day)
        del data["days"][:-STREAM_DAYS_KEPT]
    return data["days"]


def _row(stamped: set[str], days: list[str], day: str) -> tuple[int, str]:
    """(stamps in a row up to now, the stream day the row broke on: "" when none is missed). Today not stamped yet
    doesn't break it."""
    row, missed = 0, ""
    for d in reversed(days):
        if d in stamped:
            row += 1
        elif d == day:
            continue
        else:
            missed = d
            break
    return row, missed


def stamp_view(key: str, goal: int, day: str | None = None) -> dict[str, Any]:
    """{"row", "goal", "today": stamped today, "missed": a day Bits can fill ("" none)} for the extension."""
    day = day or today()
    with _LOCK:
        data = load()
        stamped = set((data["stamps"].get(key) or {}).get("days") or [])
        days = data["days"] + ([day] if not data["days"] or data["days"][-1] != day else [])
        row, missed = _row(stamped, days, day)
        return {"row": row, "goal": goal, "today": day in stamped, "missed": missed if stamped else ""}


def stamp(key: str, goal: int, name: str = "", bought: bool = False, day: str | None = None) -> tuple[str, int]:
    """Today's stamp (or, `bought` with Bits, the missed day's). (what happened: "stamped", "full", "already",
    "nothing missed"; stamps in a row now). "full": the card is full: it starts again (the caller gives the prize)."""
    day = day or today()
    with _LOCK:
        data = load()
        days = _stream_days(data, day)
        mine = data["stamps"].setdefault(key, {"days": []})
        stamped = set(mine.get("days") or [])
        if bought:
            _row_now, missed = _row(stamped, days, day)
            if not missed:
                return "nothing missed", _row_now
            stamped.add(missed)
        elif day in stamped:
            return "already", _row(stamped, days, day)[0]
        else:
            stamped.add(day)
        row, _missed = _row(stamped, days, day)
        what = "stamped"
        if row >= goal:
            what, stamped = "full", set()
        mine["days"] = sorted(d for d in stamped if d in days)
        _seen(key, name)
        save()
        return what, row


# Golden Acorns, earnings -----------------------------------------------------------------------------------------


def golden(key: str, name: str = "") -> int:
    with _LOCK:
        data = load()
        data["golden"][key] = int(data["golden"].get(key, 0)) + 1
        _seen(key, name)
        save()
        return data["golden"][key]


def golden_of(key: str) -> int:
    with _LOCK:
        return int(load()["golden"].get(key, 0))


def earned(item: str, bits: int = 0, leaves: int = 0, day: str | None = None) -> None:
    """Counts what one throw (or stamp, or bundle) brought in."""
    day = day or today()
    with _LOCK:
        data = load()
        row = data["earned"].setdefault(day, {"bits": 0, "leaves": 0, "items": {}})
        row["bits"] = int(row.get("bits", 0)) + max(0, int(bits))
        row["leaves"] = int(row.get("leaves", 0)) + max(0, int(leaves))
        row.setdefault("items", {})[item] = int(row["items"].get(item, 0)) + 1
        for old in sorted(data["earned"])[:-DAYS_KEPT]:
            del data["earned"][old]
        save()


def earnings(days: int = 30) -> dict[str, Any]:
    """{"days": [[date, Bits, Leaves]] oldest first, "bits", "leaves" in all, "top": [[item, throws]] most first}."""
    with _LOCK:
        rows = sorted(load()["earned"].items())[-days:]
    top: dict[str, int] = {}
    for _day, row in rows:
        for item, n in (row.get("items") or {}).items():
            top[item] = top.get(item, 0) + int(n)
    return {"days": [[d, int(r.get("bits", 0)), int(r.get("leaves", 0))] for d, r in rows],
            "bits": sum(int(r.get("bits", 0)) for _d, r in rows), "leaves": sum(int(r.get("leaves", 0)) for _d, r in rows),
            "top": sorted(top.items(), key=lambda kv: -kv[1])[:10]}


def viewer(key: str, stamp_goal: int) -> dict[str, Any]:
    """One viewer's part, for the extension: {"pouch": [[item, n]], "medals": [[item, medal, throws]],
    "stamps": stamp_view, "golden": n}."""
    return {"pouch": sorted([item, n] for item, n in pouch(key).items()), "medals": medals(key)[:24],
            "stamps": stamp_view(key, stamp_goal), "golden": golden_of(key)}


def twitch_rows(keys, stamp_goal: int) -> dict[str, Any]:
    """{the helper's name for a viewer: their part, short, for the helper: {"p", "m", "g", "s": [in a row, goal, today, missed]}}."""
    out: dict[str, Any] = {}
    from sprigcast import phone_viewers

    for key in keys:
        uid = phone_viewers.uid_of(key)
        if not uid:
            continue
        v = viewer(key, stamp_goal)
        st = v["stamps"]
        out[uid] = {"p": v["pouch"], "m": v["medals"], "g": v["golden"],
                    "s": [st["row"], st["goal"], int(st["today"]), int(bool(st["missed"]))]}
    return out


NAMES = {"acorn": "Acorn", "berry": "Berry", "pinecone": "Pinecone", "leaves": "Leaf Pile", "mud": "Mud Ball",
         "basket": "Basket", "stamp": "Stamp", "golden": "Golden Acorn"}


def thrown_name(item: str) -> str:
    """A thing's name as the streamer reads it (Earnings)."""
    if item.startswith("sp:"):
        from sprigcast import acorn_specials

        return acorn_specials.NAMES.get(item[3:], "Special")
    if item.startswith("my:"):
        return item[3:].replace("_", " ").replace("-", " ").title()
    return NAMES.get(item, item.title())
