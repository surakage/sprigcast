"""Is YouTube showing the stream SprigCast sends? For the status word's "YouTube isn't showing this stream".

YouTube shows a stream only in a broadcast bound to its key. A broadcast made for one stream is used up when that
stream ends, so going live again with nothing waiting sends to a key nobody watches: Dew 01-01 sent 2 minutes that
way while SprigCast said live (Studio showed nothing, chat said "YouTube stream not started").

While live on YouTube, a worker looks (liveBroadcasts.list, 1 unit of the YouTube limit every SprigCast shares)
FIRST_S after the start, then every AGAIN_S, every LATER_S once it has looked for LATER_AFTER_S, and never again once
a live broadcast on the key is found, nor after LAST_S. The window's thread calls look() once a second: that call never waits.
The log says what was found and when, never a key, a title or an id.
"""

from __future__ import annotations

import logging
import threading
import time
from typing import Any

log = logging.getLogger(__name__)

FIRST_S = 40.0  # YouTube takes 10 to 30 s to put a stream live
AGAIN_S = 20.0
LATER_S = 60.0
LATER_AFTER_S = 180.0
LAST_S = 600.0  # looked this long and never shown: stop asking (what was found stands)

_lock = threading.Lock()
_state: dict[str, Any] = {"places": (), "since": 0.0, "next": 0.0, "shown": None, "reading": False}


def look(places: list[tuple[str, str | None]], now: float | None = None) -> bool:
    """places: (canvas, stream key ref) of each YouTube place sending now. True when YouTube was asked and shows
    no live stream on any of those keys (the status word says so); False while it shows one, or can't tell yet."""
    now = time.monotonic() if now is None else now
    wanted = tuple(sorted((c, r) for c, r in places if r))
    with _lock:
        if wanted != _state["places"]:
            if _state["places"] and _state["shown"] is False:
                log.info("youtube shown: the stream ended or moved, YouTube never showed it")
            _state.update(places=wanted, since=now, next=now + FIRST_S, shown=None)
        if not wanted or _state["shown"]:
            return False
        if not _state["reading"] and now >= _state["next"] and now - _state["since"] <= LAST_S:
            _state["reading"] = True
            gap = LATER_S if now - _state["since"] >= LATER_AFTER_S else AGAIN_S
            _state["next"] = now + gap
            threading.Thread(target=_read, args=(wanted, now), name="youtube-shown", daemon=True).start()
        return _state["shown"] is False


def _read(places: tuple[tuple[str, str], ...], asked: float) -> None:
    try:
        shown = _fetch([ref for _canvas, ref in places])
    except Exception as exc:  # noqa: BLE001 (signed out, offline, the limit: can't tell, nothing said)
        log.info("youtube shown: couldn't ask YouTube (%s)", type(exc).__name__)
        shown = None
    with _lock:
        _state["reading"] = False
        if _state["places"] != places:
            return  # ended or changed meanwhile
        was = _state["shown"]
        _state["shown"] = shown
    took = asked - _state["since"]
    if shown and was is not True:
        log.info("youtube shown: YouTube shows the stream (looked %.0f s after the start)", took)
    elif shown is False and was is not False:
        log.info("youtube shown: YouTube shows no live stream on this key %.0f s after the start (nothing was "
                 "waiting on it?)", took)


def _fetch(refs: list[str]) -> bool | None:
    """True: a live broadcast is bound to one of these keys' streams. False: none is. None: the keys aren't the
    signed-in channel's, so it can't be told."""
    from sprigcast.output import stream_details as sd
    from sprigcast.output.keys import get_key

    keys = [get_key(ref) for ref in refs]

    def call(token: str) -> bool | None:
        ids = {s["id"] for s in sd._youtube_streams_for_keys(token, *keys) if s and s.get("id")}
        if not ids:
            return None
        active = sd._yt(token, "GET", "liveBroadcasts?part=id,contentDetails&broadcastStatus=active"
                                      "&broadcastType=all&maxResults=25").get("items") or []
        return any((b.get("contentDetails") or {}).get("boundStreamId") in ids for b in active)

    return sd._with_token("youtube", call)


def forget() -> None:
    with _lock:
        _state.update(places=(), since=0.0, next=0.0, shown=None)
