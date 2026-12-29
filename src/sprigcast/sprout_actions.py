"""Sprouts' Do That steps: what the SprigCast API can do, as ready steps with plain names and boxes (user 2026-12-29:
"Just create actions that allow the user to have more freedom based on the api").

A step is {"kind": "api", "do": <Ready.key>, "fields": {box: value}}. READY names SprigCast's own; every added plugin's
actions join by themselves (ready()). A number or words box also takes fill-ins ({amount}, {user}, a Sap), worked out
when the step runs. Left out: what only reads, what an app needs an id or an object for, and what deletes things."""

from __future__ import annotations

import logging
import math
import re
from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Any

log = logging.getLogger(__name__)

GROUPS = ("Screen", "Sound", "Stream", "Chat", "Viewers", "Plugins")
MOST_TEXT = 500
MOST_LINES = 10


@dataclass(frozen=True)
class Ready:
    key: str
    label: str
    group: str
    action: str
    boxes: tuple[str, ...] = ()
    fixed: dict[str, Any] = field(default_factory=dict)
    live: bool = False  # viewers would see or hear it, or it changes the stream itself: left out of Try It
    trusted: bool = False  # never from a viewer's own command or reward
    plugin: str = ""
    must: tuple[str, ...] = ()  # boxes that can't be empty, though the API lets them be


def _r(key: str, label: str, group: str, boxes: str = "", /, action: str = "", *, must: str = "", **more: Any) -> Ready:
    return Ready(key, label, group, action or key.partition(":")[0], tuple(boxes.split()), must=tuple(must.split()),
                 **more)


_THEM = {"platform": "{platform}", "userId": "{userid}"}  # the viewer who set it off
_RAN = "bloom sprig"

_OWN: tuple[Ready, ...] = (
    # Screen
    _r("item.toggle", "Show or Hide, the Other Way", "Screen", "item " + _RAN),
    _r("item.place", "Move, Size or Turn", "Screen", "item x y scale rotation " + _RAN),
    _r("item.place:by", "Move By", "Screen", "item dx dy " + _RAN),
    _r("item.order", "Bring Forward or Back", "Screen", "item to " + _RAN),
    _r("item.swap", "Swap Two Sprigs", "Screen", "item source " + _RAN),
    _r("source.rotate", "Turn", "Screen", "source degrees"),
    _r("source.set:text", "Change Text", "Screen", "source settings.text", must="settings.text"),
    _r("source.set:url", "Change Web Page", "Screen", "source settings.url", must="settings.url"),
    _r("source.set:path", "Change Picture", "Screen", "source settings.path", must="settings.path"),
    _r("source.refresh", "Reload Web Page", "Screen", "source"),
    _r("source.standBy", "Please Stand By", "Screen", "source on"),
    _r("sprig.state", "Switch Live State", "Screen", "sprig state"),
    _r("filter.set", "Filter On or Off", "Screen", "filter on source sprig", must="filter"),
    _r("filter.set:value", "Change a Filter", "Screen", "filter setting value source sprig", must="setting value"),
    _r("bloom.quickLayout", "Quick Layout", "Screen", "layout bloom"),
    _r("transition.set", "Change Transition", "Screen", "kind ms"),
    _r("screenshot.take", "Take a Screenshot", "Screen", "source bloom"),
    # Sound
    _r("sound.volume:by", "Volume Up or Down", "Sound", "sound change", must="change"),
    _r("sound.toggle", "Mute or Unmute, the Other Way", "Sound", "sound"),
    _r("sound.balance", "Left or Right", "Sound", "sound balance"),
    _r("sound.monitor", "Who Hears It", "Sound", "sound mode"),
    _r("sound.vodSafe", "Keep Out of VODs", "Sound", "sound on"),
    _r("sound.micFirst", "Mic First", "Sound", "on"),
    _r("media.play", "Play", "Sound", "media"),
    _r("media.pause", "Pause", "Sound", "media"),
    _r("media.toggle", "Play or Pause", "Sound", "media"),
    _r("media.stop", "Stop", "Sound", "media"),
    _r("media.restart", "Play From the Start", "Sound", "media"),
    _r("media.next", "Next in Playlist", "Sound", "media"),
    _r("media.previous", "Previous in Playlist", "Sound", "media"),
    _r("media.seek", "Jump To", "Sound", "media seconds", must="seconds"),
    _r("media.seek:by", "Skip Ahead or Back", "Sound", "media change", must="change"),
    _r("media.loop", "Loop", "Sound", "media on"),
    _r("media.shuffle", "Shuffle", "Sound", "media on"),
    _r("audioSplit.set", "App Split", "Sound", "on"),
    _r("audioSplit.setChannel", "App Split Channel", "Sound", "channel on mode streamDb headphoneDb"),
    # Stream
    _r("details.set:title", "Change Title", "Stream", "platform title", must="title", live=True),
    _r("details.set:tags", "Change Tags", "Stream", "platform tags", must="tags", live=True),
    _r("stream.marker", "Stream Marker", "Stream", "label", live=True),
    _r("record.toggle_pause", "Pause or Resume Recording", "Stream", live=True),
    _r("record.chapter", "Recording Chapter", "Stream", "name", live=True),
    _r("clips.set", "Keep Clips Ready", "Stream", "on seconds", live=True),
    _r("camera.set", "SprigCast Camera", "Stream", "on", live=True),
    _r("place.start", "Start Sending to a Place", "Stream", "place", live=True, trusted=True),
    _r("place.stop", "Stop Sending to a Place", "Stream", "place", live=True, trusted=True),
    _r("path.switch", "Switch Path", "Stream", "path", live=True, trusted=True),
    _r("garden.switch", "Switch Garden", "Stream", "garden", live=True, trusted=True),
    _r("hotkey.run", "Press a SprigCast Hotkey", "Stream", "hotkey", live=True),
    # Chat
    _r("chat.announce", "Announcement", "Chat", "text color", live=True),
    _r("chat.clear", "Clear Chat", "Chat", live=True, trusted=True),
    _r("chat.unpin", "Take Pinned Message Down", "Chat", live=True),
    _r("poll.start", "Start a Poll", "Chat", "title choices seconds", live=True),
    _r("poll.end", "End the Poll", "Chat", live=True),
    _r("prediction.start", "Start a Prediction", "Chat", "title outcomes seconds", live=True),
    _r("prediction.settle:lock", "Lock the Prediction", "Chat", live=True, fixed={"settle": "lock"}),
    _r("prediction.settle:cancel", "Cancel the Prediction", "Chat", live=True, fixed={"settle": "cancel"}),
    _r("prediction.settle", "Pay Out the Prediction", "Chat", "outcome", live=True, trusted=True,
       fixed={"settle": "resolve"}),
    _r("chatbot.run", "Run a Chat Command", "Chat", "command args", live=True),
    _r("chatbot.timers", "Pause Timed Messages", "Chat", "paused", live=True),
    # Viewers
    _r("points.give", "Give or Take Points", "Viewers", "user amount", live=True, fixed={"platform": "{platform}"}),
    _r("chat.timeout", "Time Them Out", "Viewers", "seconds", live=True, fixed=_THEM),
    _r("chat.ban", "Ban Them", "Viewers", live=True, fixed=_THEM),
    _r("moderation.warn", "Warn Them", "Viewers", "reason", live=True, fixed={"userId": "{userid}"}),
    _r("reward.pause", "Pause a Reward", "Viewers", "reward platform", live=True),
    _r("reward.resume", "Resume a Reward", "Viewers", "reward platform", live=True),
    _r("points.games", "Points Games", "Viewers", "game on", live=True),
    _r("giveaway.open", "Open a Giveaway", "Viewers", "cost most", live=True),
    _r("giveaway.close", "Close the Giveaway", "Viewers", live=True),
    _r("giveaway.draw", "Draw a Winner", "Viewers", live=True, trusted=True),
    _r("giveaway.end", "End the Giveaway", "Viewers", "refund", live=True, trusted=True),
    _r("bet.open", "Open a Bet", "Viewers", "title choices", live=True),
    _r("bet.lock", "Lock the Bet", "Viewers", live=True),
    _r("bet.settle", "Pay Out the Bet", "Viewers", "choice", live=True, trusted=True),
    _r("bet.cancel", "Cancel the Bet", "Viewers", live=True, trusted=True),
)
READY: dict[str, Ready] = {r.key: r for r in _OWN}

# Plugin actions with a step of their own already, that are for an app's own lists, or that empty a kept board
_NOT_STEPS = ("look.", "hide.", "freeze.", "hang.", "roll.", "ignore.", "events.", "vr.move", "vr.remove", "vr.playNow",
              "punish.add", "tts.say", "tiervote.move", "tiervote.approve", "crittercatch.", "quiz.accept",
              "quiz.reject")
_YES_STEPS = ("crittercatch.spawn", "crittercatch.end", "crittercatch.pause", "crittercatch.resume",
              "crittercatch.recap")
_LOOKS_ONLY = (".resetMonth", ".test", ".list", ".get", ".status", ".state", ".answers", ".expressions", ".outfits",
               ".book", ".practice")

LABELS = {"item": "Sprig", "source": "Sprig", "sprig": "In Group", "bloom": "Bloom", "sound": "Sound", "media": "Sound or Video",
          "db": "Volume", "change": "By", "x": "Left Edge", "y": "Top Edge", "dx": "Right By", "dy": "Down By",
          "scale": "Size", "rotation": "Turned", "to": "Where", "on": "Turn", "settings.text": "Words",
          "settings.url": "Link", "settings.path": "File", "ms": "Length", "streamDb": "Stream Volume",
          "headphoneDb": "Headphone Volume", "command": "Command", "args": "Words After It", "user": "Viewer",
          "seconds": "Seconds", "most": "Most Tickets", "cost": "Ticket Price", "kind": "Kind", "mode": "Who Hears It",
          "refund": "Give Points Back", "paused": "Pause", "outcome": "Winner", "choice": "Winner's Number"}
_UNITS = {"ms": "ms", "seconds": "s", "minutes": "min", "db": "dB", "streamDb": "dB", "headphoneDb": "dB", "x": "px",
          "y": "px", "dx": "px", "dy": "px", "rotation": "°", "degrees": "°"}
_LISTS = ("item", "source", "sprig", "bloom", "sound", "media", "filter", "reward", "place", "path", "garden", "hotkey")
# What the API's words don't say in a way a program can read
_KNOWN: dict[tuple[str, str], dict[str, Any]] = {
    ("chat.announce", "color"): {"values": ["primary", "blue", "green", "orange", "purple"], "required": False},
    ("details.set", "platform"): {"values": ["twitch", "youtube", "kick"]},
    ("reward.pause", "platform"): {"values": ["twitch", "kick"]},
    ("reward.resume", "platform"): {"values": ["twitch", "kick"]},
    ("filter.set", "setting"): {"type": "string", "required": True},
    ("filter.set", "value"): {"type": "any", "required": True},
    ("source.set", "settings.text"): {"type": "string", "required": True},
    ("source.set", "settings.url"): {"type": "string", "required": True},
    ("source.set", "settings.path"): {"type": "string", "required": True},
    ("sprig.state", "state"): {"type": "string", "required": False},
}
_AS_WRITTEN = ("settings.url", "settings.path")  # never filled in: a viewer's words can't pick a page or a file


def _words(name: str) -> str:
    return re.sub(r"(?<=[a-z0-9])(?=[A-Z])", " ", name).replace("_", " ").title()


def ready() -> dict[str, Ready]:
    """Every step there is now: SprigCast's own, then each added plugin's."""
    from sprigcast.control import native

    out = dict(READY)
    names = native._store_action_plugins() if native._PLUGIN_ACTIONS else {}
    for name, action in sorted(native._PLUGIN_ACTIONS.items()):
        if name.endswith(_LOOKS_ONLY) or name in out or (name.startswith(_NOT_STEPS) and name not in _YES_STEPS):
            continue
        boxes = tuple(f for f in action.fields if _type(name, f, action.fields[f]) not in ("object",))
        if any(f not in boxes and not action.fields[f].startswith("?") for f in action.fields):
            continue
        head, _, verb = name.partition(".")
        plugin = names.get(name) or _words(head)
        out[name] = Ready(name, f"{plugin}: {_words(verb)}", "Plugins", name, boxes, plugin=plugin)
    return out


def find(key: str) -> Ready | None:
    if key in READY:
        return READY[key]
    return ready().get(key)


def _fields(action: str) -> dict[str, str]:
    from sprigcast.control import native

    if action in native._PLUGIN_ACTIONS:
        return dict(native._PLUGIN_ACTIONS[action].fields)
    return _own_fields().get(action, {})


_OWN_FIELDS: dict[str, dict[str, str]] = {}


def _own_fields() -> dict[str, dict[str, str]]:
    if not _OWN_FIELDS:
        from sprigcast.control import native

        found = (getattr(getattr(native.NativeApi, a), "_action", None) for a in dir(native.NativeApi))
        _OWN_FIELDS.update({name: fields for name, _about, fields in (f for f in found if f)})
    return _OWN_FIELDS


def _type(action: str, name: str, words: str) -> str:
    from sprigcast.control import spec

    kind = spec.field_spec(action, name, words)["type"]
    return kind[0] if isinstance(kind, list) else kind


def boxes(key: str) -> list[dict[str, Any]]:
    """The boxes of a step, for the window: name, label, kind (list, pick, switch, number, words, lines, file or
    any), of (a list's: item, sound ...), values, min, max, unit and required."""
    from sprigcast.control import spec

    step = find(key)
    if step is None:
        return []
    fields, out = _fields(step.action), []
    for name in step.boxes:
        about = {**(spec.field_spec(step.action, name, fields[name]) if name in fields else {}),
                 **_KNOWN.get((step.action, name), {})}
        kind = about.get("type", "string")
        kind = kind[0] if isinstance(kind, list) else kind
        row: dict[str, Any] = {"name": name, "label": LABELS.get(name) or _words(name.rpartition(".")[2]),
                               "required": bool(about.get("required")) or name in step.must}
        if about.get("values"):
            row.update(kind="pick", values=list(about["values"]))
        elif kind == "boolean":  # not required: left out, it goes the other way
            row.update(kind="switch", flips=not row["required"])
        elif kind in ("number", "integer"):
            row.update(kind="number", whole=kind == "integer", min=about.get("min", about.get("minimum")),
                       max=about.get("max", about.get("maximum")), unit=_UNITS.get(name, ""))
        elif kind == "array":
            row["kind"] = "lines"
        elif name == "settings.path":
            row["kind"] = "file"
        elif name in _LISTS:
            row.update(kind="list", of=name)
        else:
            row["kind"] = "any" if kind == "any" and name == "value" else "words"
        out.append(row)
    return out


def clean(raw: dict[str, Any]) -> dict[str, Any]:
    """The step with safe values. One whose plugin isn't added now keeps its boxes for when it is again."""
    key = str(raw.get("do") or "")[:80]
    given = raw.get("fields") if isinstance(raw.get("fields"), dict) else {}
    rows = {b["name"]: b for b in boxes(key)}
    out: dict[str, Any] = {}
    for name, value in list(given.items())[:30]:
        row, name = rows.get(name), str(name)[:60]
        if row is None and rows:
            continue
        if isinstance(value, bool) or value is None:
            if value is not None:
                out[name] = value
        elif isinstance(value, (int, float)):
            if abs(value) < 1e12:  # (never true for NaN)
                out[name] = value
        elif isinstance(value, (list, tuple)):
            out[name] = [" ".join(str(v).split())[:120] for v in list(value)[:MOST_LINES] if str(v).strip()]
        else:
            text = " ".join(str(value).split())[:MOST_TEXT]
            if text:
                out[name] = text
    return {"kind": "api", "do": key, "fields": out}


def _number(text: Any, row: dict[str, Any]) -> float | int:
    from sprigcast.chat_actions import ActionError

    try:
        value = float(str(text).replace(",", "").strip())
        if not math.isfinite(value):
            raise ValueError
    except ValueError:
        raise ActionError(f"{row['label']} isn't a number") from None
    low, high = row.get("min"), row.get("max")
    value = max(low, value) if low is not None else value
    value = min(high, value) if high is not None else value
    return int(value) if row.get("whole") or value == int(value) else value


def _value(text: Any) -> Any:
    """A filter setting typed as words: a number, on/off or the words."""
    if not isinstance(text, str):
        return text
    low = text.strip().lower()
    if low in ("on", "true", "yes", "off", "false", "no"):
        return low in ("on", "true", "yes")
    try:
        value = float(low)
        return text if not math.isfinite(value) else int(value) if value == int(value) else value
    except ValueError:
        return text


def data(step: dict[str, Any], fill) -> dict[str, Any]:
    """What to send the API: the boxes filled in (fill) and turned into the type each needs. ActionError when one
    that's needed is empty or isn't a number."""
    from sprigcast.chat_actions import ActionError

    ready_one = find(step["do"])
    out: dict[str, Any] = {}
    for name, value in ready_one.fixed.items():
        out[name] = fill(value) if isinstance(value, str) else value
        if value.startswith("{") and not out[name]:
            raise ActionError("there's no viewer to do it to")
    for row in boxes(step["do"]):
        name, value = row["name"], step["fields"].get(row["name"])
        if isinstance(value, str) and name not in _AS_WRITTEN:
            value = fill(value)
        elif isinstance(value, list):
            value = [w for w in (fill(v) for v in value) if w]
        if value is None or value == "" or value == []:
            if row["required"]:
                raise ActionError(f"{row['label']} is empty")
            continue
        if row["kind"] == "number":
            value = _number(value, row)
        elif row["kind"] == "switch":
            value = value if isinstance(value, bool) else _value(value) is True
        elif row["kind"] == "lines":
            value = value if isinstance(value, list) else [value]
        elif row["kind"] == "any":
            value = _value(value)
        else:
            value = str(value)
        head, _, tail = name.partition(".")
        if tail:
            out.setdefault(head, {})[tail] = value
        else:
            out[name] = value
    if "setting" in out:
        out["settings"] = {out.pop("setting"): out.pop("value")}
    return out


def run(run, step: dict[str, Any]) -> None:
    """Do it, for a Sprout's run (its own thread)."""
    from sprigcast import sprouts
    from sprigcast.app.hotkeys import TOGGLE_STREAM
    from sprigcast.control.native import Later

    ready_one = find(step["do"])
    if ready_one is None:
        raise sprouts.Missing("Its plugin isn't added." if step["do"] else "Nothing picked.")
    streams = ready_one.action == "hotkey.run" and step["fields"].get("hotkey") == TOGGLE_STREAM
    if (ready_one.trusted or streams) and not run.trusted:
        raise sprouts.Missing("Only you, a moderator or the stream itself can do that.")
    sent = data(step, run.fill)
    for kind in _sets_off(ready_one.action):
        run.causes(kind, 30.0)
    if ready_one.action == "chat.announce":
        sprouts.remember_said(sent["text"])
    answer = sprouts._do(ready_one.action, sent)
    if isinstance(answer, Later):  # slow work first (Twitch's answer, a screenshot): here, never on the window's thread
        answer = finish(answer)
    why = answer.get("note") or answer.get("why") if isinstance(answer, dict) else ""
    if isinstance(why, str) and why and (ready_one.action == "hotkey.run" or answer.get("sent") is False):
        from sprigcast.chat_actions import ActionError

        raise ActionError(why)


def finish(later: Any) -> Any:
    """A Later's answer: its slow work on this thread, the rest on the window's."""
    from sprigcast import sprouts

    done = _outcome(later.job)
    return sprouts._on_window(lambda: later.then(done))


def _outcome(job):
    from concurrent.futures import Future

    done: Future = Future()
    try:
        done.set_result(job())
    except Exception as exc:  # noqa: BLE001 (then() words it, as for an app)
        done.set_exception(exc)
    return done


def _sets_off(action: str) -> Iterable[str]:
    """The Whens it may set off, so a Sprout never starts itself again."""
    if action in ("hotkey.run", "chatbot.run", "path.switch", "garden.switch"):
        return ("bloom", "record", "live", "offline", "clip")
    if action.startswith("break."):
        return ("bloom",)
    return ("record",) if action.startswith("record.") else ()


def is_live(step: dict[str, Any]) -> bool:
    """Left out of Try It, and a new command with it starts as Mods only."""
    ready_one = find(step.get("do", ""))
    return bool(ready_one and (ready_one.live or ready_one.trusted))
