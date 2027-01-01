"""Stream health alerts for phones linked from anywhere (user 2027-01-01, phase 1): the phone buzzes even with the
app closed. The relay sends each as a notification only when no phone has the app open, at most one of a kind in 5
minutes, and the words travel sealed (control/anywhere.py seal_alert): Google and Apple carry a locked note.

    frames      the stream or recording really loses frames: the status word turns Struggling while live (the
                same judge as the header's word, never a new one)
    platform    a place that was live dropped and isn't back in PLATFORM_WAIT_S
    mic_away    a mic Away mode muted is turned back on while Away is still on
    ends_soon   Break & End Guard's end warning (End warning minutes before the limit, 15 to start)
    recording   a recording stopped by itself (a full drive or an error), never one you stopped
    pc_offline  sent by the relay itself: the PC's link went quiet while live (the PC can't send that one)

Nothing here runs while no phone has Control From Anywhere on. The log names the kind only.
"""

from __future__ import annotations

import logging
from typing import Any

log = logging.getLogger(__name__)

PLATFORM_WAIT_S = 20
_state: dict[str, Any] = {"word": "Smooth", "live": False, "down": {}, "server": None}


def attach(server) -> None:
    """The window's control server, whose Links carry the alerts; its events come here."""
    _state["server"] = server
    server.listen(event)


def _links():
    links = getattr(_state["server"], "anywhere", None)
    return links if links is not None and links.links else None


def _send(kind: str, words: str) -> None:
    links = _links()
    if links is not None:
        links.alert(kind, words)


def live_changed(on: bool) -> None:
    _state["live"] = bool(on)
    links = _links()
    if links is not None:
        links.live(on)


def status_word(word: str) -> None:
    """The header's status word, each time it changes."""
    was, _state["word"] = _state["word"], word
    if word == "Struggling" and was != "Struggling" and _state["live"]:
        from sprigcast.core.lang import tr

        _send("frames", tr("Your stream is dropping frames"))


def event(name: str, data: dict[str, Any]) -> None:
    """Every SprigCast API event (control_server.listen)."""
    from sprigcast.core.lang import tr

    if name == "stream.changed":
        live_changed(bool(data.get("on")))
    elif name == "place.changed":
        place = str(data.get("place", ""))
        if data.get("dropped") and data.get("state") != "live":
            _state["down"].setdefault(place, str(data.get("name") or ""))
            from PySide6.QtCore import QTimer

            QTimer.singleShot(PLATFORM_WAIT_S * 1000, lambda p=place: _still_down(p))
        elif data.get("state") in ("live", "stopped"):
            _state["down"].pop(place, None)
    elif name == "sound.changed" and data.get("muted") is False:
        from sprigcast import away_mode

        if away_mode.is_away() and data.get("name") in away_mode.muted_by_away():
            _send("mic_away", tr("Your mic is on while you're away"))


def ends_soon(seconds: float) -> None:
    """Break & End Guard's end warning (End warning minutes before the limit)."""
    from sprigcast.core.lang import tr

    _send("ends_soon", tr("Your stream ends in {minutes} minutes", minutes=max(1, round(seconds / 60))))


def _still_down(place: str) -> None:
    name = _state["down"].get(place)
    if name is None or not _state["live"]:
        return
    from sprigcast.core.lang import tr

    _send("platform", tr("{name} disconnected", name=name or tr("A destination")))


def recording_stopped_by_itself(why: str) -> None:
    from sprigcast.core.lang import tr

    _send("recording", tr("Your recording stopped: {why}", why=why))
