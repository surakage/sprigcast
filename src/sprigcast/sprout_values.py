"""Sprouts' values ({value:name}): what a Sprout remembers. One can be made with a type (Text, Whole Number, Decimal,
Yes / No, List), what it starts as, whether each viewer has one of their own, and how long it lasts; one that was
never made just holds words. Kept in sprouts-values.json as words: a list is its items with commas between."""

from __future__ import annotations

import math
import random
import threading
import time
from typing import Any

from sprigcast.chat_actions import ActionError

FILE = "sprouts-values.json"
KINDS = ("text", "whole", "decimal", "yesno", "list")
LASTS = ("always", "stream", "run")  # stream: new for each stream; run: only while the Sprout runs
STARTS = {"text": "", "whole": "0", "decimal": "0", "yesno": "no", "list": ""}
MOST = 200
MOST_VIEWERS = 5000  # for each name; past that the one longest unchanged goes
MOST_ITEMS = 500
LONGEST = 400
SAME_STREAM_S = 15 * 60  # back live this soon after it ended: still the same stream
_YES, _NO = ("yes", "true", "on", "1"), ("no", "false", "off", "0", "")

LOCK = threading.RLock()
KEPT: dict[str, str] = {}
THEIRS: dict[str, dict[str, str]] = {}  # name -> {viewer: theirs}, the one who changed theirs last at the end
MADE: dict[str, dict[str, Any]] = {}  # name -> {"kind", "start", "each", "lasts"}
_ENDED = [0.0]  # when the last stream ended (time.time())
READ = [False]


def plain(name: str) -> str:
    return " ".join(str(name).lower().replace("{", "").replace("}", "").split())


def number(text: str, usual: float = math.nan) -> float:
    try:
        got = float(str(text).replace(",", "").strip().rstrip("%"))
    except ValueError:
        return usual
    return got if math.isfinite(got) else usual


def as_words(value: float) -> str:
    return str(int(value)) if value == int(value) else f"{value:.4f}".rstrip("0").rstrip(".")


def items(words: str) -> list[str]:
    return [w for w in (" ".join(w.split()) for w in str(words).split(",")) if w]


def fit(kind: str, words: str) -> str:
    """These words as this type holds them, or why it can't."""
    words = " ".join(str(words).split())
    if kind in ("whole", "decimal"):
        got = number(words)
        if math.isnan(got):
            raise ActionError(f"{words[:60] or 'nothing'} isn't a number")
        if abs(got) > 1e15:
            raise ActionError("the value got too big")
        return as_words(math.floor(got + 0.5) if kind == "whole" else got)
    if kind == "yesno":
        if words.lower() in _YES:
            return "yes"
        if words.lower() in _NO:
            return "no"
        raise ActionError(f"{words[:60]} isn't yes or no")
    if kind == "list":
        got = items(words)
        if len(got) > MOST_ITEMS:
            raise ActionError(f"the list is full ({MOST_ITEMS})")
        return ", ".join(w[:LONGEST] for w in got)
    return words[:LONGEST]


# Kept on this PC --------------------------------------------------------------------------------------------------

def _file():
    from sprigcast import sprouts

    return sprouts._path(FILE)


def _take(saved: Any) -> None:
    saved = saved if isinstance(saved, dict) else {}
    rows = {key: saved.get(key) if isinstance(saved.get(key), dict) else {} for key in ("values", "viewers", "made")}
    KEPT.update({str(k): str(v) for k, v in rows["values"].items()})
    THEIRS.update({str(n): {str(k): str(v) for k, v in who.items()} for n, who in rows["viewers"].items()
                   if isinstance(who, dict)})
    MADE.update({str(n): _clean(row) for n, row in rows["made"].items() if isinstance(row, dict)})
    try:
        _ENDED[0] = float(saved.get("ended") or 0)
    except (TypeError, ValueError):
        _ENDED[0] = 0.0


def _read() -> None:
    from sprigcast import community

    if not READ[0]:
        READ[0] = True
        _take(community.load_json(_file()))


def _save() -> None:
    from sprigcast import community

    community.save_json(_file(), _all())


def _all() -> dict[str, Any]:
    return {"values": dict(KEPT), "viewers": {n: dict(w) for n, w in THEIRS.items()}, "made": dict(MADE),
            "ended": _ENDED[0]}


def _clean(row: dict[str, Any]) -> dict[str, Any]:
    kind = row.get("kind") if row.get("kind") in KINDS else "text"
    try:
        start = fit(kind, str(row.get("start") or STARTS[kind]))
    except ActionError:
        start = STARTS[kind]
    lasts = row.get("lasts") if row.get("lasts") in LASTS else "always"
    return {"kind": kind, "start": start, "each": bool(row.get("each")) and lasts != "run", "lasts": lasts}


def make(name: str, kind: str = "text", start: str = "", each: bool = False, lasts: str = "always") -> dict[str, Any]:
    """Make a value, or change one: what it holds now stays if the new type can hold it."""
    name = plain(name)
    if not name:
        raise ActionError("the value has no name")
    if start:
        fit(kind if kind in KINDS else "text", start)  # (says why not)
    with LOCK:
        _read()
        if name not in MADE and len(MADE) >= MOST:
            raise ActionError(f"that's {MOST} values, the most there can be")
        MADE[name] = made = _clean({"kind": kind, "start": start, "each": each, "lasts": lasts})
        if made["each"] or made["lasts"] == "run":
            KEPT.pop(name, None)
        if not made["each"]:
            THEIRS.pop(name, None)
        for rows, key in [(KEPT, name)] * (name in KEPT) + [(THEIRS[name], k) for k in THEIRS.get(name, {})]:
            try:
                rows[key] = fit(made["kind"], rows[key])
            except ActionError:
                rows[key] = made["start"]
        _save()
        return dict(made)


def made(name: str) -> dict[str, Any] | None:
    with LOCK:
        _read()
        return dict(MADE[name]) if name in MADE else None


def start_of(name: str, usual: str = "0") -> str:
    row = made(name)
    return row["start"] if row else usual


def rename(old: str, new: str) -> None:
    """Call it something else (sprouts.rename_value does it in the Sprouts too)."""
    old, new = plain(old), plain(new)
    with LOCK:
        _read()
        if new in MADE or new in KEPT or new in THEIRS:
            raise ActionError("another value is called that")
        for rows in (KEPT, THEIRS, MADE):
            if old in rows:
                rows[new] = rows.pop(old)
        _save()


def forget(name: str) -> None:
    """The value itself and what it holds."""
    with LOCK:
        _read()
        for rows in (KEPT, THEIRS, MADE):
            rows.pop(plain(name), None)
        _save()


def clear(name: str = "") -> None:
    """Back to what it starts as, for everyone ("": every value)."""
    with LOCK:
        _read()
        for rows in (KEPT, THEIRS):
            for one in [plain(name)] if name else list(rows):
                rows.pop(one, None)
        _save()


def back_up(path) -> None:
    from sprigcast import community

    with LOCK:
        _read()
        community.save_json(path, {"sprigcast": "sprout values", **_all()})


def restore(path) -> None:
    """A back-up in place of what's kept now."""
    from sprigcast import community

    saved = community.load_json(path)
    if not isinstance(saved, dict) or saved.get("sprigcast") != "sprout values":
        raise ActionError("that file isn't a back-up of your values")
    with LOCK:
        for rows in (KEPT, THEIRS, MADE):
            rows.clear()
        READ[0] = True
        _take(saved)
        _save()


def stream_ended() -> None:
    with LOCK:
        _read()
        if any(m["lasts"] == "stream" for m in MADE.values()):
            _ENDED[0] = time.time()
            _save()


def stream_began() -> None:
    """The ones that are new for each stream start over, unless it only dropped out for a moment. Not as it ends, so
    a Goes Offline Sprout can still say them."""
    with LOCK:
        _read()
        gone = [n for n, m in MADE.items() if m["lasts"] == "stream" and (n in KEPT or n in THEIRS)]
        if gone and not 0 <= time.time() - _ENDED[0] < SAME_STREAM_S:
            for name in gone:
                KEPT.pop(name, None)
                THEIRS.pop(name, None)
            _save()


# What one is now --------------------------------------------------------------------------------------------------

def kept() -> dict[str, str]:
    with LOCK:
        _read()
        return dict(KEPT)


def of_viewers(name: str) -> dict[str, str]:
    """A value each viewer has their own of: {viewer key: theirs}."""
    with LOCK:
        _read()
        return dict(THEIRS.get(plain(name), {}))


def keep(name: str, value: str | None) -> None:
    """Keep a value, or forget what it holds (None)."""
    with LOCK:
        _read()
        if value is None:
            KEPT.pop(name, None)
        elif name not in KEPT and len(KEPT) >= MOST:
            raise ActionError(f"{MOST} values are kept already, the most there can be")
        else:
            KEPT[name] = value
        _save()


def keep_theirs(name: str, viewer: str, value: str | None) -> None:
    """Keep one viewer's, forget theirs (None), or forget everyone's (viewer "" and None)."""
    with LOCK:
        _read()
        if value is None and not viewer:
            THEIRS.pop(name, None)
        elif value is None:
            THEIRS.get(name, {}).pop(viewer, None)
        else:
            if name not in THEIRS and len(THEIRS) >= MOST:
                raise ActionError(f"{MOST} values are kept already, the most there can be")
            rows = THEIRS.setdefault(name, {})
            rows.pop(viewer, None)
            rows[viewer] = value
            while len(rows) > MOST_VIEWERS:
                rows.pop(next(iter(rows)))
        _save()


def now(name: str, own: dict[str, str], viewer: str, usual: str = "0") -> str:
    """What {value:name} says: the run's own first, then this viewer's, then the kept one, then what it starts as. "raffle count",
    "raffle first", "raffle last", "raffle random" and "raffle 3" read a list."""
    with LOCK:
        _read()
        if name in own:
            return own[name]
        if name in THEIRS or MADE.get(name, {}).get("each"):
            return THEIRS.get(name, {}).get(viewer, start_of(name, usual))
        if name in KEPT:
            return KEPT[name]
        if name in MADE:
            return MADE[name]["start"]
        base, _, part = name.rpartition(" ")
        if base and (part in ("count", "first", "last", "random") or part.isdigit()) and (
                base in own or base in KEPT or base in MADE or base in THEIRS):
            rows = items(now(base, own, viewer, ""))
            if part == "count":
                return str(len(rows))
            if part.isdigit():
                return rows[int(part) - 1] if 0 < int(part) <= len(rows) else ""
            return "" if not rows else random.choice(rows) if part == "random" else rows[0 if part == "first" else -1]
        return usual


def rows() -> list[dict[str, Any]]:
    """Every value, for My Values and apps."""
    with LOCK:
        _read()
        out = []
        for name in sorted({*MADE, *KEPT, *THEIRS}):
            row = MADE.get(name) or {"kind": "text", "start": "", "each": name in THEIRS, "lasts": "always"}
            out.append({"name": name, **row, "now": None if row["each"] else KEPT.get(name, row["start"]),
                        "viewers": len(THEIRS.get(name, {}))})
        return out
