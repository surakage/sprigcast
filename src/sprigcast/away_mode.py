"""Away mode: one tap sets SprigCast for stepping away, and Back puts everything exactly as it was.

(User 2027-01-01, Honeysuckle's thread, phase 1 "Looks good"; the same steps were done by hand on the 12-31 live
chat-only stream.) What it does is set once on the PC (Tools > Phone & Guests > Your Phones > Away Mode):

    hide     the webcam sprigs or leaves you picked (and any overlay), as item.hide does
    mute     the mics you picked, as sound.mute does
    guard    pause Break & End Guard, so its clock doesn't end the stream while you're away (break.pause)
    bloom    optional (off to start): a bloom to put on air, like Be Right Back; Back puts the one before back

Chat plugins (the chat bot, commands, points games) keep running: Away mode never touches them.

Start it from the phone, a Deck key, a hotkey or Start in Your Phones; while it's on, the top bar shows how long
you've been away, with Back. What was there before is kept in plugins-data/away-mode.json with the settings, so
Back works after SprigCast restarts too. Back only undoes what Away changed: a mic that was already muted stays
muted, a webcam you showed again by hand stays shown.

From an app or the phone:
    {"do": "away.start"}      {"do": "away.back"}      {"do": "away.status"}  -> {"away", "since", "did"}
    {"do": "away.settings"} -> the settings; with "set": {...} changes them (home only: not on the allow-list)

Apps hear "away.changed" ({"away", "since"}). The log says Away and Back with counts only, never names.
"""

from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable
from typing import Any

log = logging.getLogger(__name__)

FILE = "away-mode.json"
DEFAULTS: dict[str, Any] = {"hide": [], "mute": [], "guard": True, "bloom": ""}
_LOCK = threading.RLock()
_DATA: dict[str, Any] = {}
_LISTENERS: list[Callable[[bool], None]] = []


def _file():
    from sprigcast import community

    return community.data_file(FILE)


def load() -> dict[str, Any]:
    with _LOCK:
        if not _DATA:
            from sprigcast import community

            got = community.load_json(_file())
            _DATA.update({**DEFAULTS, "settings_version": 1, **{k: v for k, v in got.items()
                                                               if k in (*DEFAULTS, "state")}})
        return _DATA


def _save() -> None:
    from sprigcast import community

    with _LOCK:
        community.save_json(_file(), dict(load()))


def forget() -> None:
    """Read the file again next time (tests)."""
    with _LOCK:
        _DATA.clear()


def settings() -> dict[str, Any]:
    data = load()
    return {key: data.get(key, DEFAULTS[key]) for key in DEFAULTS}


def set_settings(changes: dict[str, Any]) -> dict[str, Any]:
    """Change what Away does (only the keys given). hide: [{"item", "bloom"?, "sprig"?}], mute: [sound names]."""
    with _LOCK:
        data = load()
        if "hide" in changes:
            data["hide"] = [{k: str(v) for k, v in entry.items() if k in ("item", "bloom", "sprig") and v}
                            for entry in changes["hide"] if isinstance(entry, dict) and entry.get("item")]
        if "mute" in changes:
            data["mute"] = [str(name) for name in changes["mute"] if str(name).strip()]
        if "guard" in changes:
            data["guard"] = bool(changes["guard"])
        if "bloom" in changes:
            data["bloom"] = str(changes["bloom"] or "")
        _save()
        return settings()


def is_away() -> bool:
    return bool(load().get("state"))


def status() -> dict[str, Any]:
    state = load().get("state") or {}
    return {"away": bool(state), "since": state.get("since"),
            "did": {"hidden": len(state.get("hidden", [])), "muted": len(state.get("muted", [])),
                    "guard": bool(state.get("guard")), "bloom": bool(state.get("bloom_before"))}}


def muted_by_away() -> list[str]:
    """The sounds Away muted (the Mic On While Away alert watches these)."""
    return list((load().get("state") or {}).get("muted", []))


def on_changed(fn: Callable[[bool], None]) -> None:
    _LISTENERS.append(fn)


def _told(api, away: bool) -> None:
    try:
        from sprigcast.control.native import send_event

        send_event(api, "away.changed", {"away": away, "since": (load().get("state") or {}).get("since")})
    except Exception:  # noqa: BLE001 - apps not hearing it never stops Away
        log.debug("away mode: apps couldn't be told", exc_info=True)
    for fn in list(_LISTENERS):
        try:
            fn(away)
        except Exception:  # noqa: BLE001
            log.debug("away mode: a listener failed", exc_info=True)


def _try(api, name: str, data: dict[str, Any]) -> Any:
    try:
        return api.run(name, data)
    except Exception as exc:  # noqa: BLE001 - one missing webcam or mic never stops the rest
        log.info("away mode: %s didn't work (%s)", name, getattr(exc, "code", type(exc).__name__))
        return None


def start(api) -> dict[str, Any]:
    """Away now. Already away: nothing changes (the first Away's before-state is kept)."""
    with _LOCK:
        if is_away():
            return status()
        conf = settings()
        state: dict[str, Any] = {"since": int(time.time()), "hidden": [], "muted": [], "guard": False,
                                 "bloom_before": ""}
        for entry in conf["hide"]:
            where = {k: entry[k] for k in ("item", "bloom", "sprig") if entry.get(k)}
            shown = _try(api, "item.status", where)
            if shown and shown.get("visible") and _try(api, "item.hide", where) is not None:
                state["hidden"].append(where)
        sounds = {s.get("name"): s for s in (_try(api, "sounds.list", {}) or {}).get("sounds", [])}
        for name in conf["mute"]:
            sound = sounds.get(name)
            if sound is not None and not sound.get("muted") and _try(api, "sound.mute",
                                                                       {"sound": name, "muted": True}) is not None:
                state["muted"].append(name)
        if conf["guard"]:
            got = _try(api, "break.get", {}) or {}
            if not got.get("paused") and _try(api, "break.pause", {"on": True}) is not None:
                state["guard"] = True
        if conf["bloom"]:
            on_air = (_try(api, "bloom.current", {}) or {}).get("onAir") or {}
            first = next((b for b in on_air.values() if b), None)  # the horizontal bloom when there is one
            now = first.get("name", "") if first else ""
            if now and now != conf["bloom"] and _try(api, "bloom.show", {"bloom": conf["bloom"]}) is not None:
                state["bloom_before"] = now
        load()["state"] = state
        _save()
    log.info("away mode: away (%d hidden, %d muted, guard %s, bloom %s)", len(state["hidden"]), len(state["muted"]),
             "paused" if state["guard"] else "left", "switched" if state["bloom_before"] else "left")
    _told(api, True)
    return status()


def back(api) -> dict[str, Any]:
    """Put back what Away changed, and only that. Not away: nothing changes."""
    with _LOCK:
        state = load().get("state")
        if not state:
            return status()
        for where in state.get("hidden", []):
            _try(api, "item.show", where)
        for name in state.get("muted", []):
            _try(api, "sound.mute", {"sound": name, "muted": False})
        if state.get("guard"):
            _try(api, "break.pause", {"on": False})
        if state.get("bloom_before"):
            _try(api, "bloom.show", {"bloom": state["bloom_before"]})
        load()["state"] = None
        _save()
    log.info("away mode: back after %.0f min", (time.time() - state.get("since", time.time())) / 60)
    _told(api, False)
    return status()


def toggle(api) -> dict[str, Any]:
    """The Away and Back hotkey: Back while away, else Away."""
    return back(api) if is_away() else start(api)


def register_actions() -> None:
    from sprigcast.control.native import register_action

    register_action("away.start", "Away mode: hide the webcam, mute the mic and pause Break & End Guard, as set.",
                    {}, lambda api, data: start(api))
    register_action("away.back", "Back from Away mode: put back exactly what it changed.", {},
                    lambda api, data: back(api))
    register_action("away.toggle", "Away mode on or off (the Away and Back hotkey).", {},
                    lambda api, data: toggle(api))
    register_action("away.status", "Whether Away mode is on, since when, and what it changed (counts).", {},
                    lambda api, data: status())
    register_action("away.settings", "What Away mode does; with set: {hide, mute, guard, bloom} changes it.",
                    {"set": "?the settings to change"},
                    lambda api, data: set_settings(data["set"]) if isinstance(data.get("set"), dict)
                    else settings())
