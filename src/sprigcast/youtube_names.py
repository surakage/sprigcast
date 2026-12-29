"""YouTube viewers' names stay fresh. YouTube's Developer Policies (III.E.4) let an app keep what YouTube told it about
a viewer (channel id and name) for 30 days: then it's read again or deleted. SprigCast keeps both in points, levels,
the Pouch and the games' boards, so once a day:

- A viewer who chatted lately is fresh: chat brought their name, and the boards take it from the points. No call.
- The others are looked up when their name turns REFRESH_DAYS old: channels.list, 50 viewers for 1 unit of YouTube's
  daily limit, at most MOST_CALLS a day.
- A channel YouTube no longer has, on two looks at least SURE_AFTER_S apart: that viewer's data is deleted, as Delete
  My Data does. One look is never enough, and a failed or odd answer deletes nothing.
- A name that couldn't be read again in KEEP_DAYS (no YouTube sign-in, or every look failed) becomes NO_NAME. Points
  and progress stay under the channel's id, and the viewer's next chat line or a later look brings the name back.
- The AI's notes about YouTube viewers go after KEEP_DAYS (chat_ai.forget_old).

Files are read and YouTube is asked on a worker. The changes are made on the UI thread, one file a second, and only in
files that need one. Kept in plugins-data/youtube-names.json: {"since" (the first look: names from before it count from there), "looked", "at": {key: when its name was last
read}, "missing": {key: when YouTube first didn't have it}}. The log gets counts, never a name or an id.
"""

from __future__ import annotations

import logging
import re
import time
import urllib.parse
from collections.abc import Callable
from pathlib import Path
from typing import Any

from sprigcast import community

log = logging.getLogger(__name__)

FILE = "youtube-names.json"
DAY_S = 86_400
KEEP_DAYS = 30  # YouTube's limit
REFRESH_DAYS = 25  # looked up a little early: a few days off or a used-up daily limit still keeps to it
A_CALL = 50  # ids in one channels.list
MOST_CALLS = 20  # a day: 1,000 viewers, so 25,000 are looked up within REFRESH_DAYS
SURE_AFTER_S = 20 * 3600
FIRST_AFTER_S = 180.0  # not while SprigCast starts
RETRY_S = 6 * 3600
NO_NAME = "YouTube Viewer"
SHORT = 25  # some files keep only this much of a long name: that much of it is the same name

_YOUTUBE = re.compile(r"youtube:UC[A-Za-z0-9_-]{22}")
_VIEWER = re.compile(r"(?:twitch|youtube|kick|tiktok):.+")
_HANDLE = re.compile(r"[\w.\-·]+")
# Held in memory by their own module, or without names: never changed as files
_NOT_BOARDS = ("punishments.json", "acorn-toss.json", "critter-health.json", "viewer-requests.json",
               "extension-perks.json", "extension-forget.json", "critter-bingo-squares.json")


class _Run:
    def __init__(self):
        self.busy = False
        self.next_at: float | None = None
        self.todo: list[Callable[[], None]] = []


RUN = _Run()


def _path() -> Path | None:
    return community.data_file(FILE)


def reset() -> None:
    """Tests: as after a restart."""
    RUN.__init__()


# What a file holds ----------------------------------------------------------------------------------------------


def names_in(data: Any, found: dict[str, set[str]] | None = None, part: str = "") -> dict[str, set[str]]:
    """{viewer key: the names it has here} for every viewer in a file: rows by key, {"names": {key: name}}, and rows
    that say whose they are ({"key", "name"})."""
    found = {} if found is None else found
    if isinstance(data, dict):
        own = data.get("key")
        if isinstance(own, str) and _VIEWER.fullmatch(own):
            found.setdefault(own, set()).update([data["name"]] if isinstance(data.get("name"), str) else ())
        for k, v in data.items():
            if isinstance(k, str) and _VIEWER.fullmatch(k):
                names = found.setdefault(k, set())
                if isinstance(v, dict) and isinstance(v.get("name"), str):
                    names.add(v["name"])
                elif part == "names" and isinstance(v, str):
                    names.add(v)
            names_in(v, found, str(k))
    elif isinstance(data, list):
        for v in data:
            names_in(v, found, part)
    return found


def renamed(data: Any, new: dict[str, str]) -> Any:
    """`data` with these viewers' names changed. Past winners and helpers are kept by name only: theirs change when
    nobody else in the file has that name."""
    from sprigcast.forget_viewer import WINNERS

    holders: dict[str, set[str]] = {}
    for key, names in names_in(data).items():
        for name in names:
            holders.setdefault(name, set()).add(key)
    by_name = {name: new[key] for name, keys in holders.items() if name and name != NO_NAME and len(keys) == 1
               for key in keys if key in new}

    def walk(value: Any, part: str = "", key: str = "") -> Any:
        if isinstance(value, dict):
            own = value.get("key")
            who = own if isinstance(own, str) and own in new else key
            if not who and part in WINNERS and not own and "id" not in value and value.get("name") in by_name:
                return {**value, "name": by_name[value["name"]]}
            out = {k: new[k] if part == "names" and k in new and isinstance(v, str)
                   else walk(v, str(k), k if k in new else "") for k, v in value.items()}
            if who and isinstance(value.get("name"), str):
                out["name"] = new[who]
            return out
        if isinstance(value, list):
            return [by_name.get(v, v) if part == "helped" and isinstance(v, str) else walk(v, part) for v in value]
        return value

    return walk(data)


def _files() -> list[Path]:
    """Every account's board files (a board waits in its file while its account is signed out), and who walks as what."""
    walkers = community.data_file("chat-walkers.json")
    if walkers is None:
        return []
    folder = walkers.parent / "accounts"
    boards = [p for p in sorted(folder.glob("*/*.json")) if p.name not in _NOT_BOARDS] if folder.is_dir() else []
    return [*boards, *([walkers] if walkers.exists() else [])]


# Asking YouTube -------------------------------------------------------------------------------------------------


class Odd(RuntimeError):
    """An answer that isn't a list of channels."""


def ask(ids: list[str]) -> dict[str, tuple[str, str]]:
    """{channel id: (name, handle)} for the channels YouTube still has. 1 unit for up to 50. Worker thread."""
    from sprigcast.output import stream_details as sd

    path = f"channels?part=snippet&maxResults={A_CALL}&id={urllib.parse.quote(','.join(ids), safe=',')}"
    reply = sd._with_token("youtube", lambda token: sd._yt(token, "GET", path))
    if not isinstance(reply, dict) or reply.get("kind") != "youtube#channelListResponse":
        raise Odd("not a list of channels")
    out = {}
    for item in reply.get("items") or []:
        snippet = item.get("snippet") or {}
        out[str(item.get("id") or "")] = (str(snippet.get("title") or ""),
                                          str(snippet.get("customUrl") or "").lstrip("@"))
    if not out and len(ids) > 4:
        raise Odd("none of the channels")  # (every one of them closed at once: far likelier trouble at YouTube)
    return out


def _paused(_ids: list[str]) -> dict:
    raise Odd("YouTube's daily limit is used up")


def name_now(old: set[str], title: str, handle: str) -> str:
    """What to call them: chat gives a handle for some and the channel's name for others, so whichever they had."""
    had = {n.lower() for n in old if n and n != NO_NAME}
    for name in (handle, title):
        if name and name.lower() in had:
            return name
    if handle and had and all(_HANDLE.fullmatch(n) for n in had):
        return handle
    return title or handle


def _differs(names: set[str], name: str) -> bool:
    return any(n != name and not (len(n) >= SHORT and name.startswith(n)) for n in names)


# One look a day -------------------------------------------------------------------------------------------------


def _ledger_file() -> tuple[dict[str, set[str]], dict[str, int], dict[str, str]]:
    """The points as last saved: (names, last seen, the name chat last gave) of every account's YouTube viewers."""
    from sprigcast import chat_bot

    names: dict[str, set[str]] = {}
    last: dict[str, int] = {}
    said: dict[str, str] = {}
    accounts = community.load_json(chat_bot._ledger_path()).get("accounts")
    for viewers in accounts.values() if isinstance(accounts, dict) else ():
        for key, row in viewers.items() if isinstance(viewers, dict) else ():
            if not _YOUTUBE.fullmatch(str(key)) or not isinstance(row, dict):
                continue
            name, seen = str(row.get("name") or ""), int(row.get("last") or 0)
            names.setdefault(key, set()).add(name)
            if seen >= last.get(key, 0):
                last[key], said[key] = seen, name
    return names, last, said


def look(signed_in: bool, now: float, asks: Callable[[list[str]], dict] = ask) -> list[Callable[[], None]]:
    """One day's look (worker thread). What's left to do on the UI thread, in order; nothing is changed here."""
    from sprigcast import acorn_extras

    state = community.load_json(_path())
    at = {k: float(v) for k, v in (state.get("at") or {}).items() if isinstance(v, (int, float))}
    missing = {k: float(v) for k, v in (state.get("missing") or {}).items() if isinstance(v, (int, float))}
    since = float(state.get("since") or now)
    held, last, said = _ledger_file()
    community.finish_saves()  # (a Pouch saved a moment ago is a file to look in)
    in_files: dict[Path, dict[str, set[str]]] = {}
    pouch = community.account_file(acorn_extras.FILE)
    for path in [*_files(), *([pouch] if pouch is not None and pouch.exists() else [])]:
        in_files[path] = {k: v for k, v in names_in(community.load_json(path)).items() if _YOUTUBE.fullmatch(k)}
        for key, names in in_files[path].items():
            held.setdefault(key, set()).update(names)

    fresh = {k: max(at.get(k, 0.0), last.get(k, 0)) for k in held}
    new: dict[str, str] = {}  # what their name should be everywhere
    for key, name in said.items():  # chat's own name, newer than any look: free
        if name and last[key] > at.get(key, 0) and now - last[key] < REFRESH_DAYS * DAY_S:
            new[key] = name
    gone: list[str] = []
    asked, looked = 0, now
    if signed_in:
        due = sorted((k for k in held if now - fresh[k] >= REFRESH_DAYS * DAY_S), key=lambda k: fresh[k])
        for n in range(0, min(len(due), MOST_CALLS * A_CALL), A_CALL):
            batch = due[n:n + A_CALL]
            try:
                answer = asks([k.partition(":")[2] for k in batch])
            except Exception as exc:  # noqa: BLE001 (offline, the daily limit, signed out: the rest wait)
                log.info("youtube names: couldn't look: %s", type(exc).__name__)
                looked = now - DAY_S + RETRY_S
                break
            asked += 1
            for key in batch:
                got = answer.get(key.partition(":")[2])
                if got is not None:
                    at[key] = now
                    missing.pop(key, None)
                    if name := name_now(held[key], *got):
                        new[key] = name[:40]
                elif now - missing.setdefault(key, now) >= SURE_AFTER_S:
                    gone.append(key)
    new.update({k: NO_NAME for k in held if now - max(at.get(k, 0.0), last.get(k, 0), since) >= KEEP_DAYS * DAY_S})

    # what doesn't match yet
    todo: list[Callable[[], None]] = []
    wrong = {k: v for k, v in new.items() if _differs(held[k], v)}
    for key in gone:
        todo.append(lambda key=key: _forget(key, last.get(key, 0)))
    if wrong or gone:
        todo.append(lambda: _points(wrong, gone, last))
    for path, names in in_files.items():
        theirs = {k: wrong[k] for k in names if k in wrong and _differs(names[k], wrong[k])}
        closed = [k for k in gone if k in names]
        if theirs or closed:
            change = _pouch if path == pouch else _file
            todo.append(lambda path=path, theirs=theirs, closed=closed, change=change: change(path, theirs, closed))
    left = set(held) - set(gone)
    keep = {"since": since, "looked": looked, "at": {k: int(v) for k, v in at.items() if k in left},
            "missing": {k: int(v) for k, v in missing.items() if k in left}}
    todo.append(lambda: community.save_json(_path(), keep))  # last: cut short, the day's look is made again
    if held:
        log.info("youtube names: %d viewers, %d calls, %d names to change, %d closed channels", len(held), asked,
                 len(wrong), len(gone))
    return todo


# The changes, on the UI thread ----------------------------------------------------------------------------------


def _back(key: str, seen: int) -> bool:
    """They chatted since the look: chat's name is the newer one, and their channel is there."""
    from sprigcast import chat_bot

    with chat_bot._LEDGER_LOCK:
        return int((chat_bot._ledger()["viewers"].get(key) or {}).get("last") or 0) > seen


def _forget(key: str, seen: int) -> None:
    from sprigcast import forget_viewer

    if not _back(key, seen):
        forget_viewer.forget(key, "their YouTube channel is closed")


def _points(new: dict[str, str], gone: list[str], last: dict[str, int]) -> None:
    from sprigcast import chat_bot

    with chat_bot._LEDGER_LOCK:
        chat_bot._ledger()
        chat_bot._split_back()
        for owner, viewers in chat_bot._STORE.items():
            if not owner.startswith("youtube:"):
                continue
            for key in gone:
                if key in viewers and int(viewers[key].get("last") or 0) <= last.get(key, 0):
                    del viewers[key]
            for key, name in new.items():
                row = viewers.get(key)
                if row is not None and int(row.get("last") or 0) <= last.get(key, 0):
                    row["name"] = name
        chat_bot._show(dict(chat_bot._LEDGER.get("owners") or {}))
        chat_bot.save_points()


def _pouch(path: Path, new: dict[str, str], _gone: list[str]) -> None:
    from sprigcast import acorn_extras

    with acorn_extras._LOCK:
        if community.account_file(acorn_extras.FILE) != path:
            return  # another account since the look
        names = acorn_extras.load()["names"]
        names.update({k: v[:25] for k, v in new.items() if k in names})
        acorn_extras.save()


def _file(path: Path, new: dict[str, str], gone: list[str]) -> None:
    """One board's file, and the board read again from it where it's the one in use."""
    from sprigcast import extension_link, forget_viewer, partners

    here = community.account_file(path.name) == path
    if here and path.name == partners.FILE:
        partners.PARTNERS.flush()  # (chat XP waits up to 15 s to be written)
    data = community.load_json(path)
    if not data:
        return
    changed = renamed(data, new)
    if not here:  # (the account in use: forget_viewer took theirs out)
        for key in gone:
            changed = forget_viewer._without(changed, key, names_in(changed).get(key, set()) - {"", NO_NAME})
    if changed == data:
        return
    if path == community.data_file("chat-walkers.json"):
        walkers = extension_link._loaded("chat_walkers")
        if walkers is not None:  # (its rows are the newest: the names go into those)
            for key, name in new.items():
                if key in walkers.PICKS.rows:
                    walkers.PICKS.rows[key]["name"] = name
            walkers.PICKS.save()
            return
    community.save_json(path, changed)
    if here:
        for name, obj, reload in list(community._BOARDS):
            if name == path.name:
                reload(obj, path)


def tick(now: float) -> None:
    """Once a second on the UI thread (from chat_bot.tick): one change of the last look, or a new look once a day."""
    if RUN.todo:
        change = RUN.todo.pop(0)
        try:
            change()
        except Exception:
            log.warning("youtube names: a change didn't go", exc_info=True)
        return
    if RUN.busy:
        return
    if RUN.next_at is None:
        RUN.next_at = now + FIRST_AFTER_S
    if now < RUN.next_at or _path() is None:
        return
    from sprigcast import chat_ai, chat_bot
    from sprigcast.chat import youtube
    from sprigcast.core import workers

    RUN.next_at = now + 3600.0  # (a look a day by the file's clock, so a restart doesn't make another)
    signed_in = bool(chat_bot._signed_in("youtube"))
    asks = (_paused,) if youtube.quota_paused() else ()  # (no calls now; names that got too old still go)
    RUN.busy = True

    def job() -> None:
        try:
            wall = time.time()
            looked = community.load_json(_path()).get("looked")
            if not isinstance(looked, (int, float)) or not 0 <= wall - looked < DAY_S:
                chat_ai.forget_old("youtube", wall - KEEP_DAYS * DAY_S)
                RUN.todo = look(signed_in, wall, *asks)
        finally:
            RUN.busy = False

    workers.run(job, name="youtube names")
