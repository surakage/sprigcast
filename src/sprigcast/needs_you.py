"""Needs You (user 2026-12-24: "when someone sends these to be inspected need a way for it to alert me in sprigcast to
inspect ... and for all other plugins that need me to inspect"): one alert for everything that waits for the
streamer's yes or no.

Everything on the shared waiting list (viewer_requests: requests, memes and webcam snaps, drawings, Bingo squares)
alerts by itself, because viewer_requests.ask() calls ping(). A plugin with a waiting list of its own adds it once
and pings as each one comes:

    needs_you.add_list("tier_vote", "Tier Vote ideas", count_fn, open_fn)   # count_fn() -> int; open_fn() opens it
    needs_you.ping("tier_vote", viewer_name)                                # when one arrives

The alert is only for the streamer: SprigCast's window (app/needs_you_alert.py: a card at its top right, the
count until it's all answered, the taskbar or tray) and a chime on the Listen through device (your headphones), never
in the stream's picture or sound. Nothing here writes a viewer's name to the log or to a file.
"""

from __future__ import annotations

import logging
import threading
import time
from collections import deque
from typing import Callable

log = logging.getLogger(__name__)

# what one waiting thing is called, for "Fern sent a drawing" (a plugin's own list gives its own words)
WORDS = {"request": "a request", "meme": "a meme", "drawing": "a drawing", "bingo": "a Bingo square"}
KEPT = 20  # pings the window hasn't shown yet, at most

_LOCK = threading.Lock()
_LISTS: dict[str, tuple[str, Callable[[], int], Callable[[], None] | None]] = {}  # key -> (title, count, open)
_PINGS: deque = deque(maxlen=KEPT)  # (n, kind, who, words, at), newest last
VERSION = [0]  # goes up with each ping
_HEARD: list[Callable[[], None]] = []  # told after each ping (phone_actions: needs.changed for the apps)


def add_list(key: str, title: str, count: Callable[[], int], open_it: Callable[[], None] | None = None,
             words: str = "") -> None:
    """A plugin's own waiting list: how many wait (count) and what opens it (open_it, on the UI thread). words: what
    one is called ("an idea"), for the alert."""
    with _LOCK:
        _LISTS[key] = (title, count, open_it)
        if words:
            WORDS[key] = words


def remove_list(key: str) -> None:
    with _LOCK:
        _LISTS.pop(key, None)


def ping(kind: str, who: str = "") -> None:
    """Something new waits for the streamer (any thread). kind: the waiting list's kind or a list's key."""
    with _LOCK:
        VERSION[0] += 1
        _PINGS.append((VERSION[0], kind, " ".join(str(who or "").split())[:40], WORDS.get(kind, "something"),
                       time.time()))
    log.info("needs you: %s waits for the streamer", kind)
    for fn in list(_HEARD):
        try:
            fn()
        except Exception:  # noqa: BLE001 - a listener never stops the alert
            log.exception("needs you: a listener failed")


def on_ping(fn: Callable[[], None]) -> None:
    if fn not in _HEARD:
        _HEARD.append(fn)


def since(n: int) -> list[tuple[int, str, str, str, float]]:
    """The pings after number n, oldest first: (n, kind, who, words, at)."""
    with _LOCK:
        return [p for p in _PINGS if p[0] > n]


def lists() -> list[tuple[str, str, int, Callable[[], None] | None]]:
    """Every list with something waiting: (key, title, how many, open). The shared waiting list comes first."""
    from sprigcast import viewer_requests

    out = []
    try:
        shared = len(viewer_requests.waiting())
    except Exception:  # noqa: BLE001 - a list that can't be read never stops the alert
        shared = 0
    if shared:
        out.append(("waiting", "Waiting for You", shared, None))
    with _LOCK:
        own = list(_LISTS.items())
    for key, (title, count, open_it) in own:
        try:
            many = int(count() or 0)
        except Exception:  # noqa: BLE001
            log.exception("needs you: %s's count failed", key)
            many = 0
        if many:
            out.append((key, title, many, open_it))
    return out


def count() -> int:
    """How many things wait for the streamer, on every list."""
    return sum(row[2] for row in lists())


def words(kind: str, who: str) -> str:
    """ "Fern sent a drawing" (or "A drawing came in" with no name)."""
    what = WORDS.get(kind, "something")
    return f"{who} sent {what}" if who else f"{what[0].upper()}{what[1:]} came in"
