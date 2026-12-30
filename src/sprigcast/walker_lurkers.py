"""Who is in your Twitch chat, lurkers included, for Chat Walkers' "Everyone in Chat" (user 2026-12-30: "show critter
for anyone who joins and lurks or hang out in chat and it keeps walking until they leave").

Twitch's Get Chatters (Helix /chat/chatters, the moderator:read:chatters permission) lists everyone signed in to the
chat, whether they type or not. It's asked once a minute on a thread of its own, and only while a Chat Walkers leaf
wants it and you're live, so nothing waits for it. YouTube and Kick don't say who is watching (only how many), so
there only chatters walk; TikTok's joins come through TikFinity (no leave, so they walk for Leave After).

No Qt here: the leaf reads `chatters()` each frame, a set it can read at once.
"""

from __future__ import annotations

import logging
import threading
import time

log = logging.getLogger(__name__)

SCOPE = "moderator:read:chatters"  # (twitch_auth.CHATTERS_SCOPE)
EVERY_S = 60.0  # Twitch updates the list about once a minute
STALE_S = 3 * EVERY_S  # a list older than this isn't trusted to say who left
PAGE = 1000  # Twitch's most a page; Most Walkers is at most 100, so one page is plenty
WANTED_S = 5.0  # asked for in the last few seconds: a leaf on air still wants it

_LOCK = threading.Lock()
_STATE = {"wanted": 0.0, "at": 0.0, "chatters": {}, "busy": False, "why": "", "sign_in": False}


def want(now: float | None = None) -> None:
    """A Chat Walkers leaf on Everyone in Chat, live: keep the list fresh (asked on a thread when it's due)."""
    now = time.monotonic() if now is None else now
    with _LOCK:
        _STATE["wanted"] = now
        due = not _STATE["busy"] and now - _STATE["at"] >= EVERY_S
        if due:
            _STATE["busy"] = True
            _STATE["at"] = now  # (a failed ask waits a minute too: never more than one a minute)
    if due:
        threading.Thread(target=_fetch, name="walker-lurkers", daemon=True).start()


def chatters(now: float | None = None) -> dict[str, str] | None:
    """{"twitch:<user id>": shown name} of everyone in your Twitch chat, or None when there's no fresh list (signed
    out, no permission yet, Twitch didn't answer)."""
    now = time.monotonic() if now is None else now
    with _LOCK:
        if not _STATE["chatters"] and _STATE["why"]:
            return None
        if now - _STATE["at"] > STALE_S:
            return None
        return dict(_STATE["chatters"])


def why_not() -> str:
    """What stands in the way, worded for the streamer ("" when the list comes)."""
    with _LOCK:
        return str(_STATE["why"])


def needs_sign_in() -> bool:
    """Twitch is signed out, or signed in before this permission: a sign-in fixes it (not Twitch being quiet)."""
    with _LOCK:
        return bool(_STATE["sign_in"])


def _fetch() -> None:
    from sprigcast.output import twitch_auth

    try:
        got = _ask()
        with _LOCK:
            _STATE["chatters"], _STATE["why"], _STATE["sign_in"] = got, "", False
    except Exception as exc:  # noqa: BLE001 (an unanswered list never stops the walkers)
        why = str(exc) or "Twitch didn't answer."
        with _LOCK:
            if why != _STATE["why"]:
                log.info("chat walkers: no Twitch chatter list (%s)", why)
            _STATE["chatters"], _STATE["why"] = {}, why
            _STATE["sign_in"] = isinstance(exc, twitch_auth.TwitchAuthError)
    finally:
        with _LOCK:
            _STATE["busy"] = False


def _ask() -> dict[str, str]:
    from sprigcast.output import twitch_auth

    me = []

    def path(uid: str) -> str:
        me.append(uid)
        return f"/chat/chatters?broadcaster_id={uid}&moderator_id={uid}&first={PAGE}"

    reply = twitch_auth.helix_get(path, scope=SCOPE)
    out = {}
    for row in reply.get("data") or []:
        uid = str(row.get("user_id") or "")
        name = str(row.get("user_name") or row.get("user_login") or "")
        if uid and name and uid not in me:  # you're in your own chat too, but get no walker
            out[f"twitch:{uid}"] = name
    return out


def reset() -> None:
    """(tests) forget the list."""
    with _LOCK:
        _STATE.update(wanted=0.0, at=0.0, chatters={}, busy=False, why="", sign_in=False)


def put(found: dict[str, str], now: float | None = None) -> None:
    """(tests, and the 24/7 add-on's made-up lurkers) the list as if Twitch had just said it."""
    with _LOCK:
        _STATE.update(at=time.monotonic() if now is None else now, chatters=dict(found), why="", busy=False,
                      sign_in=False)
