"""Unfollows (Twitch only; user asked 2026-12-17): who stopped following your Twitch channel, and when.

Twitch sends no event when someone unfollows, so with this turned on SprigCast reads your whole follower list now
and then (a minute after start, then every 30 minutes while SprigCast is open) and compares it with the last one:
* someone in the last list but not this one unfollowed (or their account was closed or banned by Twitch);
* someone who comes back is marked "came back" on their line.

Private: never said in chat, never shown on stream. Off until you turn it on (Chat Bot > Unfollows). It needs the
follower permission the Activity tab already uses (moderator:read:followers); an older Twitch sign-in says to
connect Twitch again.

Light: the list is read on a worker, 100 followers a request; nothing runs on the window's thread but a clock check
once a second. A list that doesn't add up (Twitch's own total differs, a page failed) is thrown away rather than
compared, so a hiccup never shows everyone as gone.

Kept per Twitch account in plugins-data/chat-unfollows.json:

    {"on": true,
     "accounts": {"<your user id>": {"login": "suraruisuh", "checked": 1734400000,
                                    "followers": {"<id>": "Name", ...},
                                    "unfollows": [{"id": "1", "name": "Fern", "left": 1734400000, "back": 0}]}}}
"""

from __future__ import annotations

import logging
import threading
import time
from typing import Any

log = logging.getLogger(__name__)

FILE = "chat-unfollows.json"
EVERY_S = 30 * 60.0
FIRST_AFTER_S = 60.0  # not while SprigCast is starting
RETRY_S = 10 * 60.0  # a look that failed (offline, signed out)
PAGE = 100
MOST_FOLLOWERS = 50_000  # past this the list isn't read (500 requests); the screen says so
SLACK = 0.01  # followers can come and go while the pages are read: Twitch's total may differ by 1% (at least 5)
KEEP = 1000  # unfollow lines kept per account, newest first

_LOCK = threading.RLock()
_DATA: dict[str, Any] = {}


class State:
    def __init__(self) -> None:
        self.next_at: float | None = None
        self.busy = False
        self.problem = ""  # why the last look didn't work ("" once it does)
        self.changed = False  # the worker found something: tell apps from the window's thread


RUN = State()


def _path():
    from sprigcast import community

    return community.data_file(FILE)


def _load() -> dict[str, Any]:
    with _LOCK:
        if not _DATA:
            from sprigcast import community

            raw = community.load_json(_path())
            accounts = raw.get("accounts") if isinstance(raw.get("accounts"), dict) else {}
            _DATA.update(on=bool(raw.get("on", False)),
                         accounts={str(k): v for k, v in accounts.items() if isinstance(v, dict)})
        return _DATA


def _save() -> None:
    from sprigcast import community

    with _LOCK:
        community.save_json(_path(), _DATA)


def is_on() -> bool:
    return bool(_load()["on"])


def set_on(on: bool) -> None:
    """Turn the tracker on or off. On: the first look a minute from now (it only notes who follows; unfollows
    show from the next look on)."""
    with _LOCK:
        _load()["on"] = bool(on)
        _save()
    RUN.next_at = None
    RUN.problem = ""


def read_followers() -> tuple[str, str, dict[str, str]]:
    """Every follower of the signed-in Twitch channel: (your user id, your login, {id: name}). Raises when it can't
    (signed out, old sign-in, offline) or when the pages don't add up. A worker thread only."""
    from sprigcast.output import twitch_auth

    me: dict[str, str] = {}
    followers: dict[str, str] = {}
    after, total = "", None
    while True:
        def path(uid: str, after=after) -> str:
            me["id"] = uid
            return (f"/channels/followers?broadcaster_id={uid}&first={PAGE}"
                    + (f"&after={after}" if after else ""))

        page = twitch_auth.helix_get(path, twitch_auth.FOLLOWERS_SCOPE)
        if total is None:
            total = int(page.get("total") or 0)
            if total > MOST_FOLLOWERS:
                raise TooMany(f"{total:,} followers is more than this can check ({MOST_FOLLOWERS:,}).")
        for row in page.get("data") or []:
            if isinstance(row, dict) and row.get("user_id"):
                followers[str(row["user_id"])] = str(row.get("user_name") or row.get("user_login") or "someone")
        after = str((page.get("pagination") or {}).get("cursor") or "")
        if not after or not page.get("data"):
            break
        if len(followers) > MOST_FOLLOWERS + PAGE:
            raise TooMany("The follower list kept going.")
    if abs(len(followers) - (total or 0)) > max(5, int((total or 0) * SLACK)):
        raise Uneven(f"Twitch said {total} followers but listed {len(followers)}.")
    return me.get("id", ""), str(twitch_auth.remembered_login() or ""), followers


class TooMany(RuntimeError):
    pass


class Uneven(RuntimeError):
    pass


def compare(account: dict[str, Any], followers: dict[str, str], now: float) -> list[dict[str, Any]]:
    """Note who left since the last list and who came back. Returns the new unfollow lines (newest first). The
    first list only notes who follows."""
    before = account.get("followers")
    lines = [u for u in account.get("unfollows") or [] if isinstance(u, dict)]
    gone: list[dict[str, Any]] = []
    if isinstance(before, dict):
        for user_id, name in before.items():
            if user_id not in followers:
                gone.append({"id": user_id, "name": name, "left": int(now), "back": 0})
        for line in lines:
            if not line.get("back") and line.get("id") in followers and line.get("id") not in before:
                line["back"] = int(now)
    account["followers"] = dict(followers)
    account["unfollows"] = (gone + lines)[:KEEP]
    account["checked"] = int(now)
    return gone


def check() -> list[dict[str, Any]]:
    """One look (a worker thread): read the list, compare, save. Returns the new unfollows."""
    from sprigcast.output import twitch_auth

    try:
        uid, login, followers = read_followers()
        RUN.problem = ""
    except twitch_auth.MissingScope:
        RUN.problem = "Connect Twitch again once to track unfollows (Settings › Going Live › Destinations)."
        raise
    except TooMany as exc:
        RUN.problem = str(exc)
        raise
    except Exception:
        RUN.problem = "Couldn't read your Twitch followers just now; trying again in 10 minutes."
        raise
    if not uid:
        return []
    with _LOCK:
        accounts = _load()["accounts"]
        account = accounts.setdefault(uid, {})
        if login:
            account["login"] = login
        gone = compare(account, followers, time.time())
        _save()
    if gone:
        log.info("unfollows: %d since the last look", len(gone))  # no names in the log
    RUN.changed = True
    return gone


def tick(now: float) -> None:
    """Once a second on the window's thread (from chat_bot.tick): start a look on a worker when one is due, and
    tell apps when the last one changed something. Off: nothing."""
    if RUN.changed:
        RUN.changed = False
        _tell_apps()
    if RUN.busy or not is_on():
        return
    if RUN.next_at is None:
        RUN.next_at = now + FIRST_AFTER_S
    if now < RUN.next_at:
        return
    RUN.busy = True
    RUN.next_at = now + EVERY_S

    def job():
        try:
            check()
        except Exception as exc:  # noqa: BLE001 (offline, signed out: tried again later)
            # Twitch's own words too (worded for the streamer, never a token): "TwitchAuthError" alone, once while
            # going live on builds 12 and 13, couldn't say whether it was the sign-in or Twitch busy (Dew)
            from sprigcast.output.twitch_auth import TwitchAuthError

            words = f" ({str(exc)[:160]})" if isinstance(exc, TwitchAuthError) and str(exc) else ""
            log.info("unfollows: couldn't look: %s%s", type(exc).__name__, words)
            RUN.next_at = time.monotonic() + RETRY_S
        finally:
            RUN.busy = False

    from sprigcast.core import workers

    workers.run(job, name="unfollows")


def check_now() -> None:
    """The next look as soon as the clock ticks (the Check now button)."""
    RUN.next_at = 0.0


def unfollows(account_id: str | None = None) -> dict[str, Any]:
    """For the screen and apps: {"on", "login", "checked" (epoch, 0 = not yet), "followers" (how many),
    "problem", "unfollows": [{id, name, left, back}]} for the signed-in account (else the last one checked)."""
    with _LOCK:
        data = _load()
        accounts = data["accounts"]
        key = account_id if account_id in accounts else _signed_in_id(accounts)
        account = accounts.get(key) or {}
        return {"on": bool(data["on"]), "login": str(account.get("login") or ""),
                "checked": int(account.get("checked") or 0),
                "followers": len(account.get("followers") or {}), "problem": RUN.problem,
                "unfollows": [dict(u) for u in account.get("unfollows") or [] if isinstance(u, dict)]}


def _signed_in_id(accounts: dict[str, Any]) -> str:
    try:
        from sprigcast.output import twitch_auth

        login = str(twitch_auth.remembered_login() or "").lower()
    except Exception:  # noqa: BLE001 (no Twitch module)
        login = ""
    for key, account in accounts.items():
        if login and str(account.get("login") or "").lower() == login:
            return key
    return max(accounts, key=lambda k: int(accounts[k].get("checked") or 0), default="")


def forget(user_id: str | None = None) -> int:
    """Clear one unfollow line (by viewer id) or all of them, for the signed-in account. Returns how many went."""
    with _LOCK:
        accounts = _load()["accounts"]
        account = accounts.get(_signed_in_id(accounts)) or {}
        lines = account.get("unfollows") or []
        kept = [u for u in lines if user_id is not None and u.get("id") != user_id]
        account["unfollows"] = kept
        _save()
        return len(lines) - len(kept)


def _tell_apps() -> None:
    """chatbot.unfollows.changed (group "chat"): apps read chatbot.unfollows again. The window's thread only."""
    try:
        from sprigcast import community
        from sprigcast.control import native

        api = community.window_api()
        if api is not None:
            native.send_event(api, "chatbot.unfollows.changed", {}, group="chat")
    except Exception:
        log.debug("unfollows: apps not told", exc_info=True)


def reset() -> None:
    """Tests: forget what's in memory."""
    with _LOCK:
        _DATA.clear()
    RUN.__init__()
