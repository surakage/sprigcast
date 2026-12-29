"""Voices viewers (or a Sprout, a hotkey, an app) put on the streamer for a while: voice.set, voice.stop, voice.list.

    {"do": "voice.set", "voice": "robot", "seconds": 30}              (the mics: every sound of type Voice)
    {"do": "voice.set", "voice": "Surprise", "seconds": 20, "source": "Mic"}
    {"do": "voice.stop"}                                               (the one on now, and every one waiting)

One voice plays at a time. One asked for while another plays waits its turn (startsIn); more than VOICES_WAITING
waiting is refused ("busy"), so whoever asked can give the points back. Each is a filter of its own (voice_timed),
so the streamer's own Voice filter is never changed: it only rests ("resting_until") while a viewer's plays.

Everything runs on the window's thread, as every Control API action does. Nothing here is saved or undone: like
quick_looks.py it goes to the engine only.
"""

from __future__ import annotations

import itertools
import json
import logging
import random
import time

from sprigcast.core import voices

log = logging.getLogger(__name__)

KIND = "voice_timed"
OWN = "voice"
LINKED = "voices/mic"  # QSettings: the id of the mic the voice changer is linked to ("": every voice mic)
SECONDS = (3.0, 600.0, 30.0)  # shortest, longest, usual
VOICES_WAITING = 5
OFF_AFTER_S = 0.1

_runs = itertools.count(int(time.time()) % 1_000_000_000)
_line: list[dict] = []  # the one playing first, then those waiting: {run, voice, seconds, targets, starts, ends}
_clock = time.monotonic


def _later(seconds: float, run) -> None:
    from PySide6.QtCore import QTimer

    QTimer.singleShot(max(0, int(seconds * 1000)), run)


def _commit(api) -> None:
    quiet = getattr(api.host, "commit_quiet", None)
    if quiet is not None:
        quiet()
    else:
        api.host.commit("filters")


def mics(col) -> list:
    """Every mic of the garden, in its order."""
    return [s for s in col.sources if s.kind == "audio_input"]


def linked_mic() -> str:
    """The id of the mic the voice changer is linked to (user 2026-12-27: "allow it to link the mic"), or "": every
    voice mic."""
    from PySide6.QtCore import QSettings

    return str(QSettings().value(LINKED, "") or "")


def mic_targets(col) -> list:
    """The sounds a voice goes on when no source is named: the linked mic, else every sound of type Voice (mics),
    else every mic."""
    from sprigcast.audio.split import channel_of

    sounds = mics(col)
    linked = linked_mic()
    one = [s for s in sounds if linked and s.id == linked]  # (a mic that's gone, or another garden's: as unlinked)
    voiced = [s for s in sounds if channel_of(s) == "Voice"]
    return one or voiced or sounds


def link_mic(col, source_id: str) -> bool:
    """The voice changer on this mic only ("": every voice mic). The voice that is on moves with it. True: a mic's
    filters changed."""
    from PySide6.QtCore import QSettings

    from sprigcast.core.scene import Filter, new_filter_id

    before = mic_targets(col)
    kept = next((f for s in before for f in s.filters if f.kind == OWN), None)
    QSettings().setValue(LINKED, str(source_id or ""))
    after = mic_targets(col)
    changed = False
    for source in mics(col):
        has = next((f for f in source.filters if f.kind == OWN), None)
        if source in after and has is None and kept is not None:
            taken = {f.id for s in col.sources for f in s.filters}
            source.filters.append(Filter(id=new_filter_id(taken), kind=OWN, name=kept.name,
                                         settings=dict(kept.settings), enabled=kept.enabled))
            changed = True
        elif source not in after and has is not None:
            source.filters[:] = [f for f in source.filters if f.kind != OWN]
            changed = True
    log.info("voices: linked to %s", "one mic" if linked_mic() else "every voice mic")
    return changed


def pick(name: str) -> voices.Voice | None:
    """A built-in voice by id or name (any case); "surprise" picks one at random."""
    wanted = str(name or "").strip().casefold()
    if wanted in ("surprise", "surprise me", "random"):
        return random.choice(voices.BUILT_IN)
    return next((v for v in voices.BUILT_IN if wanted in (v.id.casefold(), v.name.casefold())), None)


def _put_on(api, entry: dict) -> None:
    from sprigcast.core.scene import Filter, new_filter_id
    from sprigcast.plugin_hooks import find_filter, target_by_id

    until = time.time() + entry["seconds"] + OFF_AFTER_S
    log.info("voices: %s for %.0f s on %d sound%s", entry["voice"].id, entry["seconds"], len(entry["targets"]),
             "" if len(entry["targets"]) == 1 else "s")
    on = False
    for target_id in entry["targets"]:
        target = target_by_id(api.col, target_id)
        if target is None:
            continue
        flt = find_filter(target, KIND)
        if flt is None:
            taken = {f.id for s in api.col.sources for f in s.filters}
            flt = Filter(id=new_filter_id(taken), kind=KIND, name="Viewer Voice")
            target.filters.append(flt)
        voice = entry["voice"]
        recipe = json.dumps(voice.to_json()) if voice.id == voices.CUSTOM else ""  # (Make a Voice's Try)
        flt.settings = {"voice": voice.id, "recipe": recipe, "resting_until": 0.0, "until": until}
        flt.enabled = True
        own = find_filter(target, OWN)
        if own is not None:
            own.settings = {**own.settings, "resting_until": until}
        on = True
    if on:
        _commit(api)
    run = entry["run"]
    _later(entry["seconds"] + OFF_AFTER_S, lambda: _finish(api, run))


def _take_off(api, target_ids) -> list[str]:
    from sprigcast.plugin_hooks import find_filter, target_by_id

    off = []
    for target_id in target_ids:
        target = target_by_id(api.col, target_id)
        if target is None:
            continue
        left = [f for f in target.filters if f.kind != KIND]
        own = find_filter(target, OWN)
        if own is not None and own.settings.get("resting_until"):
            own.settings = {**own.settings, "resting_until": 0.0}
        if len(left) != len(target.filters):
            target.filters[:] = left
            off.append(target.name)
    if off:
        _commit(api)
    return off


def _finish(api, run: int) -> None:
    """A voice's time is up: off it comes, and the next one waiting starts."""
    if not _line or _line[0]["run"] != run:
        return  # stopped early
    done = _line.pop(0)
    _take_off(api, done["targets"])
    if _line:
        _line[0]["starts"] = _clock()
        _put_on(api, _line[0])


def set_voice(api, voice: voices.Voice, seconds: float, targets: list, by: str = "") -> float:
    """Play a voice for seconds on these sounds, or line it up (by: the viewer who asked, for the extension's
    page). Returns the seconds until it starts."""
    from sprigcast.control.native import ApiError

    if len(_line) > VOICES_WAITING:
        raise ApiError("busy", "Too many voices are waiting already.")
    now = _clock()
    starts = now  # after the one playing and every one waiting
    if _line:
        starts = max(now, _line[0]["starts"] + _line[0]["seconds"] + sum(e["seconds"] for e in _line[1:]))
    entry = {"run": next(_runs), "voice": voice, "seconds": seconds, "targets": [t.id for t in targets],
             "starts": starts, "by": str(by or "")[:40]}
    _line.append(entry)
    if len(_line) == 1:
        _put_on(api, entry)
    return max(0.0, starts - now)


def stop(api, target_ids: list[str] | None = None) -> bool:
    """Every voice off and none waiting (or only those on these sounds)."""
    if target_ids is None:
        stopping = list(_line)
        _line.clear()
    else:
        wanted = set(target_ids)
        stopping = [e for e in _line if wanted & set(e["targets"])]
        playing_stops = bool(_line) and _line[0] in stopping
        _line[:] = [e for e in _line if e not in stopping]
        if playing_stops and _line:
            _line[0]["starts"] = _clock()
            _put_on(api, _line[0])
    ids = sorted({t for e in stopping for t in e["targets"]})
    if ids:
        _take_off(api, ids)
    return bool(stopping)


def playing() -> dict | None:
    """The voice on now: {"voice", "seconds", "left"}, for the on-stream badge and the Voices window."""
    if not _line:
        return None
    entry = _line[0]
    return {"voice": entry["voice"].name, "seconds": entry["seconds"],
            "left": max(0.0, entry["starts"] + entry["seconds"] - _clock()), "id": entry["voice"].id,
            "by": entry.get("by", ""), "waiting": len(_line) - 1}


def waiting_for(by: str) -> bool:
    """True while a voice this viewer asked for plays or waits."""
    return bool(by) and any(e.get("by") == by for e in _line)


# The Control API ------------------------------------------------------------------------------------------------


def _targets(api, data) -> list:
    from sprigcast.control.native import ApiError

    if data.get("source") is not None:
        source = api._source(data, "source")
        if source.kind not in ("audio_input", "audio_output", "app_audio"):
            raise ApiError("not_allowed", "A voice goes on a sound.")
        return [source]
    found = mic_targets(api.col)
    if not found:
        raise ApiError("not_found", "There's no mic to put a voice on.")
    return found


def _set_action(api, data):
    from sprigcast.control.native import ApiError

    voice = pick(data.get("voice", ""))
    if voice is None:
        raise ApiError("not_found", "No voice by that name. voice.list names them.")
    seconds = data.get("seconds", SECONDS[2])
    if isinstance(seconds, bool) or not isinstance(seconds, (int, float)) or not SECONDS[0] <= seconds <= SECONDS[1]:
        raise ApiError("bad_request", f"seconds must be {SECONDS[0]:g} to {SECONDS[1]:g}.")
    targets = _targets(api, data)
    by = data.get("by", "")
    starts_in = set_voice(api, voice, float(seconds), targets, by if isinstance(by, str) else "")
    return {"voice": voice.name, "id": voice.id, "on": [t.name for t in targets], "seconds": float(seconds),
            "startsIn": round(starts_in, 2)}


def _stop_action(api, data):
    ids = [t.id for t in _targets(api, data)] if data.get("source") is not None else None
    return {"stopped": stop(api, ids)}


def _list_action(api, data):
    return {"voices": [{"id": v.id, "name": v.name, "group": v.group} for v in voices.BUILT_IN]}


def chat_runner(message, args, target: str = "", back_s: int = 0) -> None:
    """A chat command's Also Does "voice" (chat_bot.ACTION_RUNNERS): target is a voice's id or name, or "surprise";
    back_s how long it stays (the usual 30 s without it). Refused or busy: the words go to chat, and the command's
    cost goes back (chat_bot._act)."""
    from sprigcast.chat_actions import _api_run

    _api_run("voice.set", {"voice": target, "seconds": float(min(SECONDS[1], max(SECONDS[0], back_s or SECONDS[2])))})


def register_actions() -> None:
    """The Control API's voice.* (main_window calls it once at start-up, beside quick_looks')."""
    from sprigcast.control.native import register_action

    register_action("voice.set", "Change the streamer's voice for a while. One at a time: one asked for while "
                    "another plays waits its turn (startsIn).",
                    {"voice": "a voice's id or name, or Surprise", "seconds": "?3 to 600 (30)",
                     "source": "?a sound's name or id (without it: the mics)",
                     "by": "?who asked for it (a viewer's name)"}, _set_action)
    register_action("voice.stop", "Back to the normal voice now, and none waiting.",
                    {"source": "?a sound's name or id (without it: every one)"}, _stop_action)
    register_action("voice.list", "The voices voice.set knows.", {}, _list_action)
    try:
        from sprigcast import chat_bot

        chat_bot.ACTION_RUNNERS["voice"] = chat_runner  # a command that costs points can change the voice
    except Exception:  # noqa: BLE001 (no chat bot in this run)
        log.debug("voices: no chat bot to hand the voice action to")
