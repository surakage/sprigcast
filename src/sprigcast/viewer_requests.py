"""Viewer Requests (user 2026-12-23, Twitch extension idea 3): viewers spend Chat Bot points (your "Leaves") on a
list you write, and you approve each one. Critter Memes waits here for your OK too.

The list and the waiting requests are kept in plugins-data/viewer-requests.json, beside the Chat Bot's files:

    {"enabled": false, "list": "Sing a song, 1000\\nPlay my pick next, 500", "say": true,
     "waiting": [{"n", "kind", "key", "name", "what", "id", "note", "cost", "at", ...}], "next": 1}

A request takes its points when it's asked (so nobody asks for more than they have), and gives them back when you
say no. Yes or no is said in your Twitch chat (Say In Chat). The Twitch extension window (Tools → Twitch Extension)
has the list and the Waiting for You card. Nothing here writes a viewer's name or note to the log.
"""

from __future__ import annotations

import logging
import re
import threading
import time
from typing import Any, Callable

log = logging.getLogger(__name__)

FILE = "viewer-requests.json"
WAITING_MOST = 100
NOTE_MOST = 100
LIST_MOST = 30
DEFAULTS: dict[str, Any] = {"enabled": False, "list": "Sing a song, 1000\nPick my next game, 2500\nSay hi on stream, 200",
                            "say": True}

_LOCK = threading.RLock()
_DATA: dict[str, Any] = {}
_APPROVED: dict[str, Callable[[dict], Any]] = {}  # kind -> what a yes does (Critter Memes shows the meme); False: it
# couldn't, so the points go back
_DECLINED: dict[str, Callable[[dict], None]] = {}  # kind -> what a no lets go of (a meme's webcam still)
_CHANGED: list[Callable[[], None]] = []  # windows that show the waiting list
VERSION = [0]  # goes up with each change to what's waiting


def _file():
    from sprigcast import community

    return community.account_file(FILE)


def load() -> dict[str, Any]:
    with _LOCK:
        if not _DATA:
            from sprigcast import community

            got = community.load_json(_file())
            _DATA.update({**DEFAULTS, "waiting": [], "next": 1, **{k: v for k, v in got.items() if k in
                                                                    (*DEFAULTS, "waiting", "next")}})
            if not isinstance(_DATA.get("waiting"), list):
                _DATA["waiting"] = []
        return _DATA


def save() -> None:
    from sprigcast import community

    with _LOCK:
        community.save_json(_file(), dict(load()))
    VERSION[0] += 1
    for fn in list(_CHANGED):
        try:
            fn()
        except Exception:  # noqa: BLE001 (a closed window)
            log.debug("viewer requests: a window couldn't be told", exc_info=True)


def forget() -> None:
    """Read the file again next time (the account changed, or a test)."""
    with _LOCK:
        _DATA.clear()


def on_changed(fn: Callable[[], None]) -> None:
    _CHANGED.append(fn)


def on_approved(kind: str, fn: Callable[[dict], Any]) -> None:
    _APPROVED[kind] = fn


def on_declined(kind: str, fn: Callable[[dict], None]) -> None:
    _DECLINED[kind] = fn


def poke() -> None:
    """Something a waiting row shows changed (a meme's picture is ready, on any thread): Waiting for You looks at
    VERSION each second and shows it again. Windows aren't called from here (it may not be their thread)."""
    VERSION[0] += 1


def slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", str(name).lower()).strip("-")[:40] or "request"


def parse(text: str) -> list[dict[str, Any]]:
    """The list as typed, one a line: "Sing a song, 1000" (no number: free). [{"id", "name", "cost"}]."""
    out: list[dict[str, Any]] = []
    seen: set[str] = set()
    for line in str(text or "").splitlines():
        line = line.strip()
        if not line:
            continue
        name, cost = line, 0
        m = re.match(r"(.*?)[,;:\s]\s*(\d[\d_ ]*)\s*$", line)
        if m and m[1].strip():
            name, cost = m[1].strip(" ,;:"), int(re.sub(r"\D", "", m[2]) or 0)
        name = name[:60]
        made = slug(name)
        if made in seen:
            continue
        seen.add(made)
        out.append({"id": made, "name": name, "cost": min(cost, 10_000_000)})
        if len(out) >= LIST_MOST:
            break
    return out


def items() -> list[dict[str, Any]]:
    data = load()
    return parse(data.get("list", "")) if data.get("enabled") else []


def set_settings(enabled: bool | None = None, text: str | None = None, say: bool | None = None) -> None:
    data = load()
    if enabled is not None:
        data["enabled"] = bool(enabled)
    if text is not None:
        data["list"] = str(text)[:4000]
    if say is not None:
        data["say"] = bool(say)
    save()


def waiting() -> list[dict[str, Any]]:
    return list(load()["waiting"])


def _points(place: str = "twitch") -> tuple[bool, str]:
    """(Points are on for this place, what they're called)."""
    try:
        from sprigcast import chat_bot

        points = chat_bot.load()["points"]
        return bool(points["enabled"] and place in points["places"]), str(points.get("name") or "points")
    except Exception:  # noqa: BLE001 (no chat bot file yet)
        return False, "points"


def charge(key: str, cost: int, place: str = "twitch") -> str:
    """Takes `cost` points: "" when it went (or it's free), else why not, said to the viewer. `place`: where they
    asked from (Critter Memes' !meme on YouTube or Kick); the extension is Twitch."""
    if cost <= 0:
        return ""
    on, unit = _points(place)
    if not on:
        return f"{unit.title()} aren't on in the streamer's Chat Bot right now."
    from sprigcast import chat_bot

    if not chat_bot.spend(key, cost):
        return f"That takes {cost:,} {unit}, and you have {chat_bot.points_of(key):,}."
    chat_bot.save_points()
    return ""


def give_back(key: str, cost: int, name: str = "") -> None:
    if cost > 0:
        from sprigcast import chat_bot

        chat_bot.refund(key, cost, name)
        chat_bot.save_points()


def lowered(key: str, amount: int, since: float) -> None:
    """A subscriber got `amount` of a waiting request's points back already (extension_acts): a no gives back only
    the rest, so nobody gains points by asking."""
    with _LOCK:
        rows = [w for w in load()["waiting"] if w["key"] == key and float(w.get("at") or 0) >= since]
        if rows:
            rows[-1]["cost"] = max(0, int(rows[-1].get("cost") or 0) - int(amount))
    if rows:
        save()


def ask(kind: str, key: str, name: str, what: str, cost: int, place: str = "twitch", **more: Any) -> tuple[bool, str]:
    """A viewer's request (or meme) for the streamer's OK: its points are taken now. (asked, what to tell them)."""
    data = load()
    if len(data["waiting"]) >= WAITING_MOST:
        return False, "The streamer has a lot waiting already. Try again later."
    if sum(1 for w in data["waiting"] if w["key"] == key) >= 3:
        return False, "You have 3 waiting already. Wait for the streamer to answer those first."
    why = charge(key, cost, place)
    if why:
        return False, why
    with _LOCK:
        row = {"n": int(data.get("next") or 1), "kind": kind, "key": key, "name": str(name)[:40], "what": str(what)[:60],
               "cost": int(cost), "at": time.time(), **more}
        data["next"] = row["n"] + 1
        data["waiting"].append(row)
    save()
    log.info("viewer requests: a %s waits for the streamer's OK", kind)
    from sprigcast import needs_you

    needs_you.ping(kind, "" if more.get("anon") else name)  # SprigCast's alert: only the streamer sees it
    return True, "Sent! The streamer will say yes or no." if kind == "request" else "Sent! It shows once the streamer says yes."


def request(key: str, name: str, item_id: str, note: str = "") -> str:
    """Viewer Requests from the extension: what to tell the viewer."""
    item = next((i for i in items() if i["id"] == item_id), None)
    if item is None:
        return "That request isn't on the list anymore."
    _asked, told = ask("request", key, name, item["name"], item["cost"], id=item["id"],
                       note=" ".join(str(note or "").split())[:NOTE_MOST])
    return told


def _take(n: int) -> dict | None:
    with _LOCK:
        data = load()
        row = next((w for w in data["waiting"] if w["n"] == n), None)
        if row is not None:
            data["waiting"].remove(row)
        return row


def _say(text: str) -> None:
    if load().get("say", True):
        from sprigcast import community

        community.say(text)


def approve(n: int) -> bool:
    """Yes: a meme shows, a request is said in chat. Its points stay spent."""
    row = _take(n)
    if row is None:
        return False
    save()
    if row["kind"] == "request":
        _say(f"@{row['name']} your request \"{row['what']}\" is a yes!")
    fn = _APPROVED.get(row["kind"])
    if fn is not None:
        try:
            shown = fn(row)
        except Exception:  # noqa: BLE001 (its plugin hit a problem: like one taken off, the points go back)
            log.info("viewer requests: an approved %s couldn't be shown", row["kind"], exc_info=True)
            shown = False
        if shown is False:  # (a meme with Critter Memes off, or its webcam still gone): nothing showed, nothing spent
            give_back(row["key"], int(row.get("cost") or 0), row.get("name", ""))
    return True


def decline(n: int) -> bool:
    """No: its points go back."""
    row = _take(n)
    if row is None:
        return False
    give_back(row["key"], int(row.get("cost") or 0), row.get("name", ""))
    save()
    fn = _DECLINED.get(row["kind"])
    if fn is not None:
        try:
            fn(row)
        except Exception:  # noqa: BLE001
            log.debug("viewer requests: a declined %s couldn't let go", row["kind"], exc_info=True)
    if row["kind"] == "request":
        _say(f"@{row['name']} your request \"{row['what']}\" wasn't picked this time. Your points are back.")
    return True


def decline_all() -> int:
    count = 0
    for row in waiting():
        count += decline(row["n"])
    return count
