"""Stream health alerts for phones linked from anywhere (user 2027-01-01, phase 1): the phone buzzes even with the
app closed. The relay sends each as a notification only when no phone has the app open. Each alert carries its kind
and details, never words: the phone writes the title and line from the approved drawings in its own language
(Poppy), and the note travels sealed (control/anywhere.py seal_alert), so Google and Apple carry a locked note.

    frames      the status word turns Struggling while live (the header's own judge): {"what": "stream"} when the
                stream lost frames that second, else {"what": "recording"}
    platform    a place that was live dropped and isn't back in PLATFORM_WAIT_S: {"name"} (may be ""), and "places":
                the names still live
    needs       something waits on the Needs You list: {"id", "what": "tts"|"video"|"drawing"|"meme"|..., "name",
                "text"} (the viewer's words, cut to NEEDS_TEXT letters; the note is sealed); Allow and Skip answer it
    mic_away    a mic Away mode muted is turned back on while Away is still on: {"name"}
    ends_soon   Break & End Guard's end warning (End warning minutes before the limit, 15 to start): {"minutes"}
    recording   a recording stopped by itself, never one you stopped: {"why": "disk" | "error"}
    pc_offline  sent by the relay itself: the PC's link went quiet while live (the PC can't send that one)

Phone Alerts settings (Bramble's screen): a main switch, each kind on or off, and Same Alert Again After (1 to 60
minutes, 5 to start) in plugins-data/phone-alerts.json. The PC keeps to them for its kinds; the relay gets
pc_offline's switch and the minutes (relay_rules, sent as {"t": "alerts"} each time the link is ready or they
change). Nothing here runs while no phone has Control From Anywhere on. The log names the kind only.
"""

from __future__ import annotations

import logging
import threading
import time
from typing import Any

log = logging.getLogger(__name__)

PLATFORM_WAIT_S = 20
NEEDS_TEXT = 200
KINDS = ("pc_offline", "frames", "platform", "recording", "mic_away", "ends_soon", "needs")
FILE = "phone-alerts.json"
DEFAULTS: dict[str, Any] = {"on": True, "kinds": {kind: True for kind in KINDS}, "again_minutes": 5}
_state: dict[str, Any] = {"word": "Smooth", "live": False, "down": {}, "up": {}, "server": None, "last": {}}
_LOCK = threading.RLock()
_DATA: dict[str, Any] = {}


def _file():
    from sprigcast import community

    return community.data_file(FILE)


def settings() -> dict[str, Any]:
    with _LOCK:
        if not _DATA:
            from sprigcast import community

            got = community.load_json(_file())
            kinds = got.get("kinds") if isinstance(got.get("kinds"), dict) else {}
            _DATA.update(on=bool(got.get("on", True)),
                         kinds={kind: bool(kinds.get(kind, True)) for kind in KINDS},
                         again_minutes=_minutes(got.get("again_minutes", 5)))
        return {"on": _DATA["on"], "kinds": dict(_DATA["kinds"]), "again_minutes": _DATA["again_minutes"]}


def _minutes(value: Any) -> int:
    try:
        return max(1, min(60, int(value)))
    except (TypeError, ValueError):
        return 5


def set_settings(changes: dict[str, Any]) -> dict[str, Any]:
    """Change only the keys given: on, kinds {kind: bool}, again_minutes (1 to 60)."""
    from sprigcast import community

    with _LOCK:
        settings()
        if "on" in changes:
            _DATA["on"] = bool(changes["on"])
        if isinstance(changes.get("kinds"), dict):
            _DATA["kinds"].update({k: bool(v) for k, v in changes["kinds"].items() if k in KINDS})
        if "again_minutes" in changes:
            _DATA["again_minutes"] = _minutes(changes["again_minutes"])
        community.save_json(_file(), {"settings_version": 1, **settings()})
    log.info("phone alerts: settings changed")
    links = _links()
    if links is not None:
        links.alert_rules()
    return settings()


def forget() -> None:
    """Read the file again next time (tests)."""
    with _LOCK:
        _DATA.clear()
        _state["last"].clear()


def relay_rules() -> dict[str, Any]:
    now = settings()
    return {"pc_offline": now["on"] and now["kinds"]["pc_offline"], "again_s": 60 * now["again_minutes"]}


def register_actions() -> None:
    from sprigcast.control.native import register_action

    register_action("alerts.settings", "Phone Alerts: the main switch, each kind, and Same Alert Again After; with "
                    "set: {on, kinds, again_minutes} changes them.", {"set": "?the settings to change"},
                    lambda api, data: set_settings(data["set"]) if isinstance(data.get("set"), dict)
                    else settings())


def attach(server) -> None:
    """The window's control server, whose Links carry the alerts; its events come here."""
    _state["server"] = server
    server.listen(event)


def _links():
    links = getattr(_state["server"], "anywhere", None)
    return links if links is not None and links.links else None


def _send(kind: str, details: dict[str, Any]) -> None:
    links = _links()
    if links is None:
        return
    now = settings()
    if not now["on"] or not now["kinds"].get(kind, False):
        return
    at = time.monotonic()
    last = _state["last"].get(kind)
    if last is not None and at - last < 60 * now["again_minutes"]:
        return
    _state["last"][kind] = at
    links.alert(kind, details)


def live_changed(on: bool) -> None:
    _state["live"] = bool(on)
    links = _links()
    if links is not None:
        links.live(on)


def status_word(word: str, stream_lost: bool = True) -> None:
    """The header's status word, each time it changes; stream_lost: the stream itself lost frames that second."""
    was, _state["word"] = _state["word"], word
    if word == "Struggling" and was != "Struggling" and _state["live"]:
        _send("frames", {"what": "stream" if stream_lost else "recording"})


def event(name: str, data: dict[str, Any]) -> None:
    """Every SprigCast API event (control_server.listen)."""
    if name == "stream.changed":
        live_changed(bool(data.get("on")))
        if not data.get("on"):
            _state["up"].clear()
            _state["down"].clear()
    elif name == "place.changed":
        place = str(data.get("place", ""))
        if data.get("dropped") and data.get("state") != "live":
            _state["down"].setdefault(place, str(data.get("name") or ""))
            from PySide6.QtCore import QTimer

            QTimer.singleShot(PLATFORM_WAIT_S * 1000, lambda p=place: _still_down(p))
            _state["up"].pop(place, None)
        elif data.get("state") in ("live", "stopped"):
            _state["down"].pop(place, None)
            if data.get("state") == "live":
                _state["up"][place] = str(data.get("name") or "")
            else:
                _state["up"].pop(place, None)
    elif name == "sound.changed" and isinstance(data.get("muted"), bool):
        from sprigcast import away_mode

        away_mode.note_sound(str(data.get("name") or ""), data["muted"])
        if data["muted"] is False and away_mode.is_away() and data.get("name") in away_mode.muted_by_away():
            _send("mic_away", {"name": str(data.get("name") or "")})


def ends_soon(seconds: float) -> None:
    """Break & End Guard's end warning (End warning minutes before the limit)."""
    _send("ends_soon", {"minutes": max(1, round(seconds / 60))})


def _still_down(place: str) -> None:
    name = _state["down"].get(place)
    if name is None or not _state["live"]:
        return
    _send("platform", {"name": name, "places": [n for n in _state["up"].values() if n]})


def recording_stopped_by_itself(why: str) -> None:
    """why: "disk" (the drive is almost full) or "error"."""
    _send("recording", {"why": why if why in ("disk", "error") else "error"})


def needs(item_id: str, what: str, name: str = "", text: str = "") -> None:
    """Something new on the Needs You list (Root's needs.* actions call this): one alert each, so the same-kind
    wait doesn't apply; the phone's Allow and Skip buttons answer with needs.allow / needs.skip {id}."""
    links = _links()
    now = settings()
    if links is None or not now["on"] or not now["kinds"]["needs"]:
        return
    links.alert("needs", {"id": str(item_id), "what": str(what), "name": str(name)[:60],
                          "text": str(text)[:NEEDS_TEXT]})
