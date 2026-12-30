"""Sprouts (user 2026-12-22): "when this happens, do these things". A viewer redeems Flash Bang and a sound plays, the
game goes white, the camera shakes; you go live and Shield Mode comes on for five minutes.

A Sprout is saved in plugins-data/sprouts.json:

    {"id", "name", "icon", "on", "when": [...], "do": [...], "viewer_wait_s", "one_at_a_time"}

When (any of them starts it), each {"kind": ...} with the fields WHENS lists: a reward, a chat command, money (a Super
Chat, cheer or Kicks), a TikTok gift; going live or offline, a bloom, recording, an ad break, every few minutes; a
follow, sub, raid, first-time chatter, hype train or clip. Do: the steps, in order, with the fields STEPS lists.

How it runs:
- Each run has a thread of its own (a Wait of five minutes must not hold a shared worker). The window is only ever
  asked for short jobs.
- Steps with "For" (for_s) start, and the next step goes on at once; what they changed goes back when their time is up,
  also when a later step fails or the run is stopped. HELD keeps what to go back to, on disk too, so a muted
  microphone or a hidden leaf comes back after a crash. Two runs holding the same thing: it goes back when the last one
  ends. Something the streamer changed meanwhile is left as they put it.
- One At A Time: runs wait in one line, which shares the Redemptions queue with the redemption plugins (Streamer
  Punishments and others), so two never play over each other. Stream things (going live, a bloom, an ad...) never wait.
- A reward or a points command that can't run gives its points back. Money and gifts can't be given back, so those are
  never dropped: they wait however long the line is, and pass the viewer's wait.
- A step whose plugin isn't added is skipped. A step that fails ends a viewer's run (and refunds it); in a stream
  Sprout the rest still run, so Shield Mode still goes off again.
- A Sprout never sets itself off: what a run causes (a bloom, a clip) can't start a Sprout already in that chain.

The log says which kind of step ran and never a name or what anyone wrote.
"""

from __future__ import annotations

import copy
import logging
import math
import random
import re
import threading
import time
import uuid
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from types import SimpleNamespace
from typing import Any

from sprigcast import sprout_files, sprout_history, sprout_values

log = logging.getLogger(__name__)

FILE, HELD_FILE = "sprouts.json", "sprouts-held.json"
PLACES = ("twitch", "youtube", "kick", "tiktok")
MOST_SPROUTS, MOST_WHENS, MOST_STEPS = 100, 12, 30
MOST_WAITING = 20  # more than this many that can be refunded (or are free): refunded, or left out
MOST_RUNNING = 8
LONGEST_S = 3600
TICK_MS, FAST_MS = 1000, 250  # fast only while a run is on, or a Sprout watches blooms or recording
REWARDS_EVERY_S = 10.0
QUEUE = {"queue": "Redemptions", "other_redeem_wait": 0}
SAID_S = 15.0

# When ---------------------------------------------------------------------------------------------------------

_ALL = list(PLACES)
_WHO = ("everyone", "subscribers", "vips", "moderators")
_DAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
# kind: (label, group, {field: (type, default, ...)}). Types: text (longest), num (least, most), pick (choices),
# flag, places (which there are)
WHENS: dict[str, tuple[str, str, dict[str, tuple]]] = {
    "reward": ("Reward", "viewers", {"platform": ("pick", "twitch", ("twitch", "kick")), "reward": ("text", "", 80)}),
    "command": ("Chat Command", "viewers", {"word": ("text", "", 30), "more": ("text", "", 200), "places": ("places", _ALL, PLACES),
                                            "who": ("pick", "everyone", _WHO), "cost": ("num", 0, 0, 1_000_000)}),
    "money": ("Super Chat or Bits", "viewers", {"platform": ("pick", "youtube", ("twitch", "youtube", "kick")),
                                                "least": ("num", 0, 0, 1_000_000), "most": ("num", 0, 0, 1_000_000)}),
    "gift": ("TikTok Gift", "viewers", {"gift": ("text", "", 60), "least": ("num", 0, 0, 1_000_000)}),
    "live": ("Goes Live", "stream", {"places": ("places", _ALL, PLACES)}),
    "offline": ("Goes Offline", "stream", {"places": ("places", _ALL, PLACES)}),
    "bloom": ("Bloom Changes", "stream", {"bloom": ("text", "", 120)}),
    "record": ("Recording", "stream", {"state": ("pick", "starts", ("starts", "stops"))}),
    "ad": ("Ad Break", "stream", {"state": ("pick", "starts", ("starts", "ends"))}),
    "every": ("Every Few Minutes", "stream", {"minutes": ("num", 15, 1, 720)}),
    "follow": ("Follow", "community", {"places": ("places", _ALL, PLACES)}),
    "sub": ("Sub or Gift Sub", "community", {"places": ("places", _ALL, PLACES),
                                            "what": ("pick", "any", ("any", "sub", "resub", "gift")),
                                            "least": ("num", 0, 0, 10_000)}),
    "raid": ("Raid", "community", {"places": ("places", ["twitch", "kick"], ("twitch", "kick")),
                                   "least": ("num", 0, 0, 1_000_000)}),
    "first": ("First-Time Chatter", "community", {"places": ("places", _ALL, PLACES)}),
    "hype": ("Hype Train", "community", {}),
    "clip": ("Clip Made", "community", {}),
    "word": ("Word in Chat", "viewers", {"words": ("text", "", 300), "how": ("pick", "anywhere", ("anywhere", "starts", "exact")),
                                         "places": ("places", _ALL, PLACES), "who": ("pick", "everyone", _WHO)}),
    "hotkey": ("Hotkey", "more", {}),  # its key is the garden's, as every hotkey's (hotkeys())
    "clock": ("Time of Day", "more", {"time": ("text", "20:00", 5), "days": ("places", list(_DAYS), _DAYS),
                                      "live_only": ("flag", False)}),
    "value": ("A Value Changes", "more", {"name": ("text", "", 40), "how": ("pick", "changes", ("changes", "reaches", "drops", "is")),
                                          "to": ("text", "", 200)}),
    "signal": ("Signal", "more", {"name": ("text", "", 40)}),
    "sap": ("Sap Changes", "more", {"sap": ("text", "", 120), "how": ("pick", "changes", ("changes", "reaches", "drops", "is")),
                                    "to": ("text", "", 200)}),  # "apex.rp": one field of a Sap, looked at every SAP_S
    "share": ("TikTok Share", "community", {}),
    "likes": ("TikTok Likes", "community", {"least": ("num", 0, 0, 100_000_000)}),
    "opens": ("SprigCast Opens", "more", {}),
    "program": ("Program Opens or Closes", "more", {"program": ("text", "", 260),
                                                           "state": ("pick", "opens", ("opens", "closes"))}),
}
# These never wait in the line, and the streamer is behind them
STREAM = (*(k for k, (_l, group, _f) in WHENS.items() if group == "stream"), "clock", "opens", "program", "sap")
_YOURS = ("you", "hotkey")
_INSIDE = ("signal", "value")  # another Sprout did it: no waits, and never behind the one that may be waiting for it
_EVENT_WHENS = ("reward", "money", "gift", "ad", "follow", "sub", "raid", "hype", "share", "likes")  # come from the shared stream events
_WATCHED = ("bloom", "record")

# Do -----------------------------------------------------------------------------------------------------------

_ON = {"on_kind": ("pick", "source", ("source", "sprig")), "on": ("text", "", 120), "in": ("text", "", 120)}


_EASINGS = ("smooth", "ease_out", "ease_in", "linear", "back", "bounce", "elastic")


def _for(default: float, least: float = 0.5, most: float = 600) -> dict[str, tuple]:
    return {"for_s": ("num", default, least, most)}


# for_s 0 on a step below means it stays that way
_SPOTS = ("stay", "by", "center", "left", "right", "top", "bottom", "top_left", "top_right", "bottom_left",
          "bottom_right", "off_left", "off_right", "off_top", "off_bottom", "at", "home")  # glides.SPOTS
_FILE = {"file": ("text", "", 400), "place": ("pick", "center", sprout_files.PLACES), "size": ("num", 50, 5, 100)}
_TESTS = ("role", "viewer", "platform", "message", "amount", "chance", "live", "recording", "bloom", "shown", "words")
_OPS = ("is", "not", "more", "less", "has")
_QUESTION = {"test": ("pick", "role", _TESTS), "op": ("pick", "is", _OPS), "left": ("text", "", 200),
             "right": ("text", "", 200)}  # + And: more of them in "also", with "any" for any instead of all
_MOST_ASKED = 6
SAP_S = 30.0  # how often a Sap a Sprout waits for is looked at
_MATH = ("set", "add", "take", "times", "divide", "random", "round", "join", "pick", "flip", "clear")
_LIVE_THINGS = ("viewers", "points", "volume", "muted", "shown", "across", "down", "size", "turned", "bloom", "title",
                "category", "time", "day")
STEPS: dict[str, tuple[str, str, dict[str, tuple]]] = {
    "glide": ("Move, Grow or Turn", "look", {  # glides.py
        **_ON, "where": ("pick", "center", _SPOTS), "x": ("num", 0, -8000, 8000), "y": ("num", 0, -8000, 8000),
        "size": ("num", 100, 1, 1000), "turn": ("num", 0, -3600, 3600), "seconds": ("num", 1, 0.1, 60),
        "easing": ("pick", "smooth", _EASINGS), "for_s": ("num", 3, 0, LONGEST_S), "wait": ("flag", True)}),
    "brightness": ("Brightness", "look", {**_ON, **_for(3, 0.5, 10), "soft": ("flag", True)}),
    "blur": ("Mist", "look", {**_ON, **_for(10), "size": ("num", 16, 1, 64)}),
    "pixelate": ("Mosaic", "look", {**_ON, **_for(10), "size": ("num", 32, 2, 200)}),
    "freeze": ("Freeze", "look", {**_ON, **_for(5)}),
    "spin": ("Spin", "look", {**_ON, **_for(5), "speed": ("num", 0.5, 0.1, 3)}),
    "flip": ("Flip", "look", {**_ON, **_for(10), "how": ("pick", "upside_down", ("sideways", "upside_down", "both"))}),
    "shake": ("Shake", "look", {**_ON, **_for(1), "strength": ("pick", "medium", ("light", "medium", "strong"))}),
    "tint": ("Color Tint", "look", {**_ON, **_for(10), "color": ("color", "#ff4040"),
                                    "strength": ("num", 100, 1, 100)}),
    # a picture, video or sound of the garden (item, sound), or a file of its own, or one at random from a folder
    "picture": ("Picture", "show", {"item": ("text", "", 120), "in": ("text", "", 120), **_FILE, **_for(5, 0, LONGEST_S)}),
    "video": ("Video", "show", {"item": ("text", "", 120), "in": ("text", "", 120), **_FILE, "volume": ("num", 100, 0, 100),
                                **_for(0, 0, LONGEST_S)}),
    "text": ("Text", "show", {"item": ("text", "", 120), "in": ("text", "", 120), "words": ("text", "", 300),
                              **_for(5, 0, LONGEST_S)}),
    "leaf": ("Show or Hide Sprig", "show", {"item": ("text", "", 120), "in": ("text", "", 120), "show": ("flag", True), "flip": ("flag", False),
                                          "how": ("pick", "own", ("own", "fade", "slide", "swipe")),
                                          "side": ("pick", "left", ("left", "right", "up", "down")),
                                          **_for(0, 0, LONGEST_S)}),
    "sound": ("Play Sound", "sound", {"sound": ("text", "", 120), "file": ("text", "", 400), "volume": ("num", 100, 0, 100),
                                      "wait": ("flag", False)}),
    "mute": ("Mute", "sound", {"sound": ("text", "", 120), "muted": ("flag", True), "flip": ("flag", False), **_for(10, 0, LONGEST_S)}),
    "read": ("Read Aloud", "sound", {"words": ("text", "", 300)}),
    "volume": ("Volume", "sound", {"sound": ("text", "", 120), "db": ("num", -10, -100, 26),
                                   **_for(10, 0, LONGEST_S)}),
    "bloom": ("Switch Bloom", "stream", {"bloom": ("text", "", 120), **_for(0, 0, LONGEST_S)}),
    "clip": ("Clip", "stream", {}),
    "say": ("Say in Chat", "stream", {"words": ("text", "", 400), "places": ("places", [], PLACES)}),
    "chat_mode": ("Chat Mode", "stream", {"mode": ("pick", "shield", ("shield", "slow", "followers", "emote", "subs")),
                                          "turn_on": ("flag", True), "amount": ("num", 0, 0, 129_600)}),
    "live": ("Go Live or End", "stream", {"go": ("pick", "live", ("live", "end"))}),
    "record": ("Record", "stream", {"go": ("pick", "start", ("start", "stop"))}),
    "shoutout": ("Shoutout", "stream", {"who": ("text", "", 60)}),
    "wait": ("Wait", "stream", {"seconds": ("num", 5, 0.1, LONGEST_S), "most": ("num", 0, 0, LONGEST_S)}),
    "lights": ("Lights", "stream", {}),  # light_steps.clean keeps its fields
    "punishment": ("Punishment", "stream", {"name": ("text", "", 60)}),
    "alert": ("My Alert", "show", {"alert": ("text", "", 60)}),  # one of Alerts' own, by its name
    "api": ("Any SprigCast Action", "more", {}),  # sprout_actions.py: what the API can do
    # Flow. "do" and "else" hold steps of their own, two levels deep at most
    "if": ("If / Else", "flow", dict(_QUESTION)),
    "switch": ("Switch", "flow", {"left": ("text", "{message}", 200)}),  # "cases": [{"is", "do"}], and "else"
    "while": ("Do While", "flow", {**_QUESTION, "times": ("num", 50, 1, 1000)}),  # done once, then again while it's so
    "value": ("Set a Value", "flow", {"name": ("text", "", 40), "how": ("pick", "set", _MATH),
                                      "to": ("text", "1", 200), "keep": ("flag", False),
                                      "each": ("flag", False)}),  # each: one of its own for each viewer
    "get": ("Get a Value", "flow", {"what": ("pick", "viewers", _LIVE_THINGS), "of": ("text", "", 120),
                                    "name": ("text", "", 40), "keep": ("flag", False)}),
    "until": ("Wait Until", "flow", {**_QUESTION, "most_s": ("num", 30, 0.5, LONGEST_S)}),
    "each": ("For Each", "flow", {"list": ("text", "", 400), "name": ("text", "item", 40)}),  # commas between them
    "try": ("Try||step", "flow", {}),  # "do", and "else" when one of those doesn't work ({value:problem} says why)
    "leave": ("Leave the Loop", "flow", {}),
    "next": ("Skip to the Next Round", "flow", {}),
    "signal": ("Send a Signal", "flow", {"name": ("text", "", 40), "words": ("text", "", 300)}),
    "wait_signal": ("Wait for a Signal", "flow", {"name": ("text", "", 40), "most_s": ("num", 30, 0.5, LONGEST_S)}),
    "line": ("Read a Line", "more", {"file": ("text", "", 400), "which": ("pick", "random", ("random", "first", "last", "number")),
                                     "number": ("num", 1, 1, 1_000_000), "name": ("text", "line", 40)}),  # sprout_pc.py
    "add_line": ("Add a Line", "more", {"file": ("text", "", 400), "words": ("text", "", 400)}),
    "notify": ("Notify Me", "more", {"words": ("text", "", 200)}),
    "key": ("Press a Key", "more", {"key": ("text", "", 40)}),
    "program": ("Open a Program", "more", {"program": ("text", "", 400)}),
    "link": ("Send to a Link", "more", {"url": ("text", "", 500), "words": ("text", "", 1500)}),
    "random": ("One at Random", "flow", {}),
    "together": ("All at Once", "flow", {}),
    "repeat": ("Repeat", "flow", {"times": ("num", 3, 1, 100)}),
    "sprout": ("Run Another Sprout", "flow", {"sprout": ("text", "", 60)}),
    "sprout_on": ("Sprout On or Off", "flow", {"sprout": ("text", "", 60), "turn": ("pick", "on", ("on", "off", "flip"))}),
    "end": ("Stop Here", "flow", {}),
}
BLOCKS = ("if", "switch", "while", "each", "try", "random", "together", "repeat")
MOST_CASES = 12
DEEPEST = 2  # a block in a block, no further
_NAMED = {"sound": "sound", "mute": "sound", "volume": "sound", "bloom": "bloom", "picture": "item", "video": "item",
          "text": "item", "leaf": "item", "say": "words", "read": "words", "punishment": "name",
          "alert": "alert"}
_LOOKS = ("brightness", "blur", "pixelate", "freeze", "spin", "flip", "shake", "tint")
BIG = ("bloom", "chat_mode", "live", "record")  # a command with one of these starts as Mods only
# Try It leaves these out: other people would see them, or they change the stream itself
NOT_TRIED = ("say", "chat_mode", "live", "record", "shoutout", "clip", "punishment", "link",
             "signal", "add_line", "key", "program")


class Missing(Exception):
    """This step can't run here (its plugin isn't added, no lights): it's skipped, and the run goes on."""


def _clean_fields(raw: dict[str, Any], fields: dict[str, tuple]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for name, (kind, default, *rest) in fields.items():
        value = raw.get(name, default)
        if kind == "text":
            out[name] = " ".join(str(value or "").split())[:rest[0]]
        elif kind == "num":
            try:
                number = float(value)
                number = float(default) if math.isnan(number) else number
            except (TypeError, ValueError):
                number = float(default)
            number = max(rest[0], min(rest[1], number))
            out[name] = int(number) if number == int(number) else round(number, 2)
        elif kind == "pick":
            out[name] = value if value in rest[0] else default
        elif kind == "flag":
            out[name] = bool(value)
        elif kind == "color":
            text = str(value or "").lower()
            ok = len(text) == 7 and text[0] == "#" and all(c in "0123456789abcdef" for c in text[1:])
            out[name] = text if ok else default
        elif kind == "places":
            out[name] = [p for p in rest[0] if p in (value if isinstance(value, (list, tuple)) else default)]
    return out


def clean_when(raw: dict[str, Any]) -> dict[str, Any] | None:
    kind = (raw or {}).get("kind")
    if kind not in WHENS:
        return None
    out = {"kind": kind, **_clean_fields(raw, WHENS[kind][2])}
    if kind == "command":
        out["word"] = out["word"].lstrip("!").split(" ")[0].lower()
        more = [w.strip().lstrip("!").lower() for w in out["more"].replace(" ", ",").split(",")]
        out["more"] = ", ".join(dict.fromkeys(w for w in more if w and w != out["word"]))
    elif kind == "clock":
        at = re.fullmatch(r"(\d{1,2}):(\d{2})", out["time"])
        ok = at is not None and int(at[1]) < 24 and int(at[2]) < 60
        out["time"] = f"{int(at[1]):02}:{at[2]}" if ok else "20:00"
    elif kind in ("value", "signal"):
        out["name"] = _value_name(out["name"])
    return out


def words_of(when: dict[str, Any]) -> list[str]:
    """Every word a Chat Command answers to."""
    return [w for w in (when["word"], *(when.get("more") or "").split(", ")) if w]


def every_step(steps: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """These steps and the ones inside them."""
    out = []
    for step in steps:
        out += [step, *every_step(step.get("do") or [] if step["kind"] in BLOCKS else []),
                *every_step(step.get("else") or []), *(s for c in step.get("cases") or [] for s in every_step(c["do"]))]
    return out


def is_big(steps: list[dict[str, Any]]) -> bool:
    """A new command with one of these starts as Mods only."""
    from sprigcast import sprout_actions

    return any(s["kind"] in BIG or (s["kind"] == "api" and sprout_actions.is_live(s)) for s in every_step(steps))


def marks_of(steps: list[dict[str, Any]], at: str = "") -> dict[str, dict[str, Any]]:
    """{where: step} for these and the ones inside them: "2" is the third, "2.do.0" the first inside it, "2.else.0",
    and "2.c1.0" the first of a Switch's second case. How a test says how each went."""
    out: dict[str, dict[str, Any]] = {}
    for n, step in enumerate(steps):
        here = f"{at}{n}"
        out[here] = step
        if step["kind"] in BLOCKS:
            rows = {"do": step.get("do") or [], "else": step.get("else") or [],
                    **{f"c{i}": c["do"] for i, c in enumerate(step.get("cases") or [])}}
            for part, inside in rows.items():
                out.update(marks_of(inside, f"{here}.{part}."))
    return out


def is_quiet(step: dict[str, Any]) -> bool:
    """Does Try It leave this one out?"""
    from sprigcast import sprout_actions

    return step["kind"] in NOT_TRIED or (step["kind"] == "api" and sprout_actions.is_live(step))


def _clean_steps(rows: Any, depth: int = 0) -> list[dict[str, Any]]:
    rows = rows if isinstance(rows, (list, tuple)) else []
    return [s for s in (clean_step(x, depth) for x in rows if isinstance(x, dict)) if s][:MOST_STEPS]


def _clean_also(raw: dict[str, Any]) -> dict[str, Any]:
    rows = raw.get("also") if isinstance(raw.get("also"), list) else []
    return {"also": [_clean_fields(q, _QUESTION) for q in rows if isinstance(q, dict)][:_MOST_ASKED - 1],
            "any": bool(raw.get("any"))}


def clean_step(raw: dict[str, Any], depth: int = 0) -> dict[str, Any] | None:
    """The step with safe values. "off" is there only on one that's switched off."""
    out = _clean_step(raw, depth)
    return {**out, "off": True} if out and raw.get("off") else out


def _clean_step(raw: dict[str, Any], depth: int) -> dict[str, Any] | None:
    kind = (raw or {}).get("kind")
    if kind not in STEPS:
        return None
    if kind == "api":
        from sprigcast import sprout_actions

        return sprout_actions.clean(raw)
    if kind in BLOCKS:
        if depth >= DEEPEST:
            return None
        out = {"kind": kind, **_clean_fields(raw, STEPS[kind][2])}
        if kind == "switch":
            rows = raw.get("cases") if isinstance(raw.get("cases"), list) else []
            out["cases"] = [{**_clean_fields(c, {"op": ("pick", "is", _OPS), "is": ("text", "", 200)}), "do": _clean_steps(c.get("do"), depth + 1)}
                            for c in rows if isinstance(c, dict)][:MOST_CASES]
        else:
            out["do"] = _clean_steps(raw.get("do"), depth + 1)
        if kind in ("if", "while"):
            out.update(_clean_also(raw))
        if kind in ("if", "switch", "try"):
            out["else"] = _clean_steps(raw.get("else"), depth + 1)
        return out
    if kind == "lights":
        from sprigcast import light_steps

        return {"kind": kind, **light_steps.clean(raw)}
    out = {"kind": kind, **_clean_fields(raw, STEPS[kind][2])}
    return {**out, **_clean_also(raw)} if kind == "until" else out


def clean(raw: dict[str, Any]) -> dict[str, Any]:
    """A Sprout with safe values. A new one's command is Mods only when a step is a big one (BIG)."""
    steps = _clean_steps(raw.get("do"))
    whens = []
    for row in raw.get("when") or []:
        if not isinstance(row, dict):
            continue
        if row.get("kind") == "command" and row.get("who") not in _WHO and is_big(steps):
            row = {**row, "who": "moderators"}
        when = clean_when(row)
        if when:
            whens.append(when)
    rest = _clean_fields(raw, {"name": ("text", "New Sprout", 60), "icon": ("text", "", 40), "on": ("flag", True),
                               "viewer_wait_s": ("num", 60, 0, 86_400), "everyone_wait_s": ("num", 0, 0, 86_400),
                               "one_at_a_time": ("flag", True), "folder": ("text", "", 40)})
    only = raw.get("only") if isinstance(raw.get("only"), list) else []
    return {"id": str(raw.get("id") or uuid.uuid4().hex[:12]), **rest, "name": rest["name"] or "New Sprout",
            "when": whens[:MOST_WHENS], "do": steps, "only_any": bool(raw.get("only_any")),
            "only": [_clean_fields(q, _QUESTION) for q in only if isinstance(q, dict)][:_MOST_ASKED]}


# The saved Sprouts --------------------------------------------------------------------------------------------

_LOCK = threading.RLock()
_DATA: dict[str, Any] = {}
_LINKS: dict[tuple[str, str, str], Any] = {}  # (Sprout id, platform, reward id) -> sprout_rewards.RewardLink


def _path(name: str = FILE):
    from sprigcast import community

    return community.data_file(name)


def _items() -> list[dict[str, Any]]:
    """The Sprouts themselves (not a copy): read only."""
    with _LOCK:
        if not _DATA:
            from sprigcast import community

            kept = community.load_json(_path())
            saved, names = kept.get("sprouts"), kept.get("folders")
            _DATA["folders"] = [str(f)[:40] for f in names if str(f).strip()] if isinstance(names, list) else []
            _DATA["sprouts"] = [clean(s) for s in saved if isinstance(s, dict)] if isinstance(saved, list) else []
        return _DATA["sprouts"]


def all_sprouts() -> list[dict[str, Any]]:
    with _LOCK:
        return copy.deepcopy(_items())


def get(sprout_id: str) -> dict[str, Any] | None:
    return next((s for s in all_sprouts() if s["id"] == sprout_id), None)


def _taken_words(but: str = "") -> set[str]:
    return {x for s in _items() if s["id"] != but for w in s["when"] if w["kind"] == "command" for x in words_of(w)}


def taken(sprout: dict[str, Any], when: dict[str, Any]) -> bool:
    """Is this When's command word another Sprout's or the Chat Bot's?"""
    return when.get("kind") == "command" and bool(when.get("word")) and bool(why_not({**sprout, "when": [when]}))


def why_not(sprout: dict[str, Any]) -> str:
    """What's wrong with it, in plain words for the window ("" when nothing): asked before save()."""
    from sprigcast import chat_bot

    taken = _taken_words(str(sprout.get("id") or ""))
    commands = {n for c in chat_bot.load()["commands"] for n in (c["name"], *c["aliases"])}
    for when in clean(sprout)["when"]:
        if when["kind"] == "command":
            if not when["word"]:
                return "Give the command a word."
            for word in words_of(when):
                if word in taken:
                    return f"Another Sprout already uses !{word}."
                if word in commands:
                    return f"The Chat Bot already has a !{word} command."
        if when["kind"] == "reward" and not when["reward"]:
            return "Pick a reward."
        if when["kind"] == "word" and not when["words"].strip(" ,"):
            return "Give it a word to listen for."
        if when["kind"] in ("value", "signal") and not when["name"]:
            return "Give the value a name." if when["kind"] == "value" else "Give the signal a name."
        if when["kind"] == "program" and not when["program"]:
            return "Pick a program."
        if when["kind"] == "sap" and not when["sap"]:
            return "Pick a Sap."
    return ""


def save(sprout: dict[str, Any]) -> dict[str, Any]:
    """Keep this Sprout (a new one, or its new version) and hear its triggers from now on. The window's thread."""
    new = clean(sprout)
    with _LOCK:
        items = _items()
        at = next((n for n, s in enumerate(items) if s["id"] == new["id"]), None)
        if at is None:
            if len(items) >= MOST_SPROUTS:
                raise ValueError(f"That's {MOST_SPROUTS} Sprouts, the most there can be.")
            items.append(new)
        else:
            items[at] = new
        _keep()
    _changed()
    return copy.deepcopy(new)


def delete(sprout_id: str) -> None:
    """Remove a Sprout: its runs stop, what they changed goes back, and its waiting viewers get their points back."""
    with _LOCK:
        items = _items()
        items[:] = [s for s in items if s["id"] != sprout_id]
        _keep()
    stop(sprout_id, waiting=True)
    RESULTS.pop(sprout_id, None)
    _changed()


def reorder(ids: list[str]) -> None:
    with _LOCK:
        _items().sort(key=lambda s: ids.index(s["id"]) if s["id"] in ids else len(ids))
        _keep()


def _keep() -> None:
    from sprigcast import community

    community.save_json(_path(), {"sprouts": _DATA["sprouts"], "folders": _DATA.get("folders") or []})


def folders() -> list[str]:
    """The folders, in the streamer's order, one with nothing in it too."""
    with _LOCK:
        items = _items()
        return list(dict.fromkeys([*(_DATA.get("folders") or []), *(s["folder"] for s in items if s["folder"])]))


def set_folders(names: list[str]) -> None:
    """Their order, new ones, and those taken away: their Sprouts stay, in no folder."""
    with _LOCK:
        items = _items()
        _DATA["folders"] = list(dict.fromkeys(" ".join(str(n).split())[:40] for n in names if str(n).strip()))
        for sprout in items:
            if sprout["folder"] not in _DATA["folders"]:
                sprout["folder"] = ""
        _keep()


def rename_folder(old: str, new: str) -> None:
    new = " ".join(new.split())[:40]
    if not new or new == old:
        return
    with _LOCK:
        names = [new if f == old else f for f in folders()]
        for sprout in _items():
            if sprout["folder"] == old:
                sprout["folder"] = new
        set_folders(names)


def wants(kind: str) -> bool:
    """Is a Sprout that's on waiting for this kind of thing?"""
    return any(w["kind"] == kind for s in _items() if s["on"] for w in s["when"])


def chat_words() -> dict[str, str]:
    """{word: "Sprouts"}: the commands Sprouts answer, so the Chat Bot leaves them alone and lists them."""
    return {x: "Sprouts" for s in _items() if s["on"] for w in s["when"] if w["kind"] == "command" for x in words_of(w)}


def needs(step: dict[str, Any]) -> str:
    """The plugin a step needs that isn't added ("" when it's ready), for "Needs Barrel Roll" and Add Plugin."""
    from sprigcast.control import native

    action = {"pixelate": "hide.pixelate", "freeze": "freeze.start", "spin": "roll.spin", "flip": "hang.start",
              "read": "tts.say", "punishment": "punish.add", "alert": "alerts.play"}.get(step.get("kind", ""))
    if not action or action in native._PLUGIN_ACTIONS:
        return ""
    return native._store_action_plugins().get(action, "")


def when_needs(when: dict[str, Any]) -> str:
    """Why this trigger can't be heard yet, in plain words ("" when it can)."""
    scope = {"hype": "HYPE_SCOPE", "ad": "ADS_SCOPE"}.get(when.get("kind", ""))
    if not scope:
        return ""
    from sprigcast.output import twitch_auth

    tokens = twitch_auth._load() or {}
    if not tokens:
        return "Sign in to Twitch"
    return "" if getattr(twitch_auth, scope) in (tokens.get("scope") or []) else "Connect Twitch again"


# What a run holds, to put back ----------------------------------------------------------------------------------

_CLOSING = threading.Event()
HELD: dict[tuple[str, ...], dict[str, Any]] = {}  # what -> {"was", "ours", "runs"}


def _api():
    from sprigcast import community
    from sprigcast.chat_actions import ActionError

    api = community.window_api()
    if api is None:
        raise ActionError("SprigCast isn't ready yet.")
    return api


def _on_window(job: Callable[[], Any]) -> Any:
    from sprigcast import chat_actions
    from sprigcast.control.native import ApiError

    try:
        return chat_actions._on_window(job)
    except ApiError as exc:
        if exc.code in ("plugin_missing", "unknown_action"):
            raise Missing(exc.message) from exc
        raise chat_actions.ActionError(exc.message) from exc


def _do(name: str, data: dict[str, Any]) -> Any:
    return _on_window(lambda: _api().run(name, data))


def _read(api, key: tuple[str, ...]) -> Any:
    """How the thing held is now. The window's thread."""
    kind, *who = key
    if kind == "mute":
        return bool(api._sound({"sound": who[0]}).settings.get("muted", False))
    if kind == "volume":
        return float(api._sound({"sound": who[0]}).settings.get("volume_db", 0.0))
    if kind == "words":
        return str(api.run("source.get", {"source": who[0]})["settings"].get("text", ""))
    if kind == "spot":
        from sprigcast import glides

        return glides.read(api, who[0])
    if kind == "leaf":
        return bool(api.run("item.status", {"item": who[0], who[1]: who[2]})["visible"])
    scene = api.col.active_scene(who[0])  # bloom: one shape's
    return scene.id if scene is not None else None


def _write(api, key: tuple[str, ...], value: Any, quick: bool = False) -> None:
    kind, *who = key
    if kind == "mute":
        api.run("sound.mute", {"sound": who[0], "muted": bool(value)})
    elif kind == "volume":
        api.run("sound.volume", {"sound": who[0], "db": float(value)})
    elif kind == "words":
        api.run("source.set", {"source": who[0], "settings": {"text": str(value)}})
    elif kind == "spot":
        from sprigcast import glides

        glides.back(api, who[0], value, glides.SETTLE_S if quick else None)
    elif kind == "leaf":
        api.run("item.show" if value else "item.hide", {"item": who[0], who[1]: who[2]})
    elif value:
        api.run("bloom.show", {"bloom": value, "shape": who[0]})


def _keep_held() -> None:
    from sprigcast import community

    with _LOCK:
        rows = [{"key": list(k), "was": h["was"], "ours": h["ours"]} for k, h in HELD.items()]
    community.save_json(_path(HELD_FILE), {"held": rows})


def _change(run: Run, key: tuple[str, ...], value: Any, for_s: float, write: Callable[[Any], None] | None = None) -> None:
    """Set it, and put it back after for_s (0: it stays). write(api): its own way to set it."""
    def job():
        api = _api()
        before = _read(api, key)
        with _LOCK:
            held = HELD.get(key)
        if before != value:
            write(api) if write is not None else _write(api, key, value)
        now = _read(api, key)
        with _LOCK:
            if for_s:
                if held is None:
                    if before == now:
                        return  # it was that way already: nothing to put back
                    HELD[key] = held = {"was": before, "ours": now, "runs": 0}
                held["ours"] = now
                held["runs"] += 1
                run.ends.append((time.monotonic() + for_s, lambda: _put_back(key, run.stopped.is_set()), True))
            elif held is not None:
                held["was"] = held["ours"] = now  # this one stays: the others' end leaves it so

    _on_window(job)
    if for_s:
        _keep_held()


def _put_back(key: tuple[str, ...], quick: bool = False) -> None:
    if _CLOSING.is_set():
        return  # the garden is saved already: put_back_leftovers does it next time
    def job():
        with _LOCK:
            held = HELD.get(key)
            if held is None:
                return
            held["runs"] -= 1
            if held["runs"] > 0:
                return
            del HELD[key]
        api = _api()
        if _read(api, key) == held["ours"]:  # changed by hand since: left as it is now
            _write(api, key, held["was"], quick)

    try:
        _on_window(job)
    except Exception as exc:  # noqa: BLE001 (the leaf or sound was removed, the window closed)
        log.info("sprouts: a %s couldn't go back (%s)", key[0], exc)
    _keep_held()


def put_back_leftovers() -> None:
    """What a crash or a closed SprigCast left muted, hidden or turned down goes back. The window's thread, once the
    garden is loaded. A bloom isn't: SprigCast opens on the one you left on."""
    from sprigcast import community

    try:
        sprout_files.sweep(_api())
    except Exception as exc:  # noqa: BLE001 (no garden yet)
        log.info("sprouts: no look for files left from last time (%s)", exc)
    rows = community.load_json(_path(HELD_FILE)).get("held") or []
    for row in rows:
        try:
            key = tuple(row["key"])
            if key in HELD or key[0] == "bloom":
                continue
            api = _api()
            if _read(api, key) == row["ours"]:
                _write(api, key, row["was"])
                log.info("sprouts: a %s left from last time went back", key[0])
        except Exception as exc:  # noqa: BLE001 (gone since, another garden)
            log.info("sprouts: something left from last time couldn't go back (%s)", exc)
    if rows:
        _keep_held()


# The steps ----------------------------------------------------------------------------------------------------

def _where(step: dict[str, Any]) -> dict[str, Any]:
    out = {step["on_kind"]: step["on"]}
    if step["in"]:
        out["in"] = step["in"]
    return out


def _look(run: Run, step: dict[str, Any]) -> None:
    from sprigcast.chat_actions import ActionError

    if not step["on"]:
        raise ActionError("it has nothing picked to change")
    kind, where, seconds = step["kind"], _where(step), step["for_s"]
    do, more, ends = {
        "brightness": ("look.flash", {"soft": step.get("soft", True)}, ("look.stop", {"look": "flash"})),
        "shake": ("look.shake", {"strength": step.get("strength")}, ("look.stop", {"look": "shake"})),
        "blur": ("look.blur", {"size": step.get("size")}, ("look.stop", {"look": "blur"})),
        "tint": ("look.tint", {"color": step.get("color"), "strength": step.get("strength")},
                 ("look.stop", {"look": "tint"})),
        "pixelate": ("hide.pixelate", {"size": step.get("size")}, ("hide.show", {})),
        "freeze": ("freeze.start", {}, ("freeze.stop", {})),
        "spin": ("roll.spin", {"speed": step.get("speed")}, None),  # a roll ends by itself, always upright
        "flip": ("hang.start", {"how": step.get("how")}, ("hang.stop", {})),
    }[kind]
    out = _do(do, {**where, **more, "seconds": seconds})
    starts_in = float((out or {}).get("startsIn") or 0) if isinstance(out, dict) else 0.0
    if starts_in:  # flashes take turns over the whole canvas: the next step waits for this one
        run.sleep(starts_in)
    stop_it = (lambda: _do(ends[0], {**where, **ends[1]})) if ends else (lambda: None)
    run.ends.append((time.monotonic() + seconds, stop_it, False))


def _leaf_key(step: dict[str, Any]) -> tuple[str, ...]:
    """The leaf and the bloom or sprig it's in now, so it goes back there also after a bloom switch."""
    def job():
        api = _api()
        data: dict[str, Any] = {"item": step["item"]}
        if step["in"]:
            sprigs = {s.id for s in api.col.scenes if s.kind == "part"} | {
                s.name for s in api.col.scenes if s.kind == "part"}
            data["sprig" if step["in"] in sprigs else "bloom"] = step["in"]
        else:  # The Bloom on Air (the default): there, or in a sprig it shows (Alder, build 7: "bloom is missing")
            data.update(_on_air_holder(api.col, step["item"]))
        holder, _found = api._items(data)
        return ("leaf", step["item"], "sprig" if holder.kind == "part" else "bloom", holder.id)

    return _on_window(job)


def _on_air_holder(col, item: str) -> dict[str, str]:
    """Where a picked item is in the bloom on air: {"bloom": id} when the bloom itself (or its own sprig) holds it,
    else {"sprig": id} of the first sprig shown in it that does. Raises ActionError when it isn't there."""
    from sprigcast.chat_actions import ActionError

    on_air = next((col.active_scenes.get(c.id) for c in col.canvases if col.active_scenes.get(c.id)), None)
    bloom = next((s for s in col.scenes if s.id == on_air), None)
    if bloom is None:
        raise ActionError("no bloom is on air")
    names = {s.id: s.name for s in col.sources}

    def holds(scene) -> bool:
        return any(i.source == item or names.get(i.source) == item for i in scene.items)

    own = col.bloom_sprig(bloom)
    if holds(bloom) or (own is not None and holds(col.shape_for(own, bloom.canvas))):
        return {"bloom": bloom.id}
    seen, todo = {bloom.id}, [bloom]
    while todo:
        for placed in todo.pop(0).items:
            config = next((c for c in col.sources if c.id == placed.source), None)
            part = col.part_of(config) if config is not None else None
            if part is None or part.id in seen:
                continue
            seen.add(part.id)
            layout = col.shape_for(part, bloom.canvas)
            if holds(layout):
                return {"sprig": part.id}
            todo.append(layout)
    raise ActionError("it isn't in the bloom on air")


def _own_file(run: Run, step: dict[str, Any], wait: bool = False) -> None:
    """A Picture, Video or Play Sound with a file of its own: over the bloom on air for its time."""
    kind = step["kind"]
    path = sprout_files.pick(step["file"], kind)
    whole = 0.0 if kind == "picture" else sprout_files.length(path)
    seconds = step.get("for_s") or whole or 5.0
    source = _on_window(lambda: sprout_files.put(_api(), path, kind, step.get("place", "center"), step.get("size", 50),
                                                 step.get("volume", 100)))
    run.ends.append((time.monotonic() + seconds + (0.0 if kind == "picture" else 0.3),
                     lambda: _on_window(lambda: sprout_files.take_out(_api(), source)), True))
    if wait:
        run.hold(seconds)


def _leaf(run: Run, step: dict[str, Any]) -> None:
    from sprigcast.chat_actions import ActionError

    if step.get("file"):
        _own_file(run, step)
        return
    if not step["item"]:
        raise ActionError("it has no sprig picked")
    key = _leaf_key(step)
    if step["kind"] == "text" and step["words"]:
        # Its own words come back a moment after it hides, so they never flash up
        _change(run, ("words", step["item"]), run.fill(step["words"]), step["for_s"] and step["for_s"] + 1.0)
    how, on = step.get("how", "own"), step.get("show", True)
    if step.get("flip"):  # The Other Way: shown if it's hidden, hidden if it's shown
        on = not _on_window(lambda: _read(_api(), key))
    write = None
    if how != "own":
        from sprigcast import glides

        def write(api) -> None:
            glides.show(api, {"item": key[1], key[2]: key[3]}, on, how, step["side"], 0.5)
    _change(run, key, on, step["for_s"], write)
    if step["kind"] == "video":
        _do("media.restart", {"media": step["item"]})


def _sound(run: Run, step: dict[str, Any]) -> None:
    from sprigcast.chat_actions import ActionError

    if step["file"]:
        _own_file(run, step, step["wait"])
        return
    if not step["sound"]:
        raise ActionError("it has no sound picked")
    _do("media.restart", {"media": step["sound"]})  # (still playing from the last one: from the start again)
    run.stops.append(lambda: _do("media.stop", {"media": step["sound"]}))
    if step["wait"]:
        about = _do("media.status", {"media": step["sound"]})
        run.hold(min(LONGEST_S, float((about or {}).get("duration") or 0)))


def _mute(run: Run, step: dict[str, Any]) -> None:
    from sprigcast.chat_actions import ActionError

    if not step["sound"]:
        raise ActionError("it has no sound picked")
    key = ("mute", step["sound"])
    _change(run, key, not _on_window(lambda: _read(_api(), key)) if step["flip"] else step["muted"], step["for_s"])


def _volume(run: Run, step: dict[str, Any]) -> None:
    from sprigcast.chat_actions import ActionError

    if not step["sound"]:
        raise ActionError("it has no sound picked")
    _change(run, ("volume", step["sound"]), float(step["db"]), step["for_s"])


def _read_aloud(run: Run, step: dict[str, Any]) -> None:
    _do("tts.say", {"text": run.fill(step["words"])})


def _bloom(run: Run, step: dict[str, Any]) -> None:
    run.causes("bloom", 5.0)

    def job():
        api = _api()
        before = {shape: (scene or {}).get("id") for shape, scene in api.run("bloom.current", {})["onAir"].items()}
        api.run("bloom.show", {"bloom": step["bloom"]})
        after = {shape: (scene or {}).get("id") for shape, scene in api.run("bloom.current", {})["onAir"].items()}
        with _LOCK:
            for shape, now in after.items():
                key, held = ("bloom", shape), HELD.get(("bloom", shape))
                if not step["for_s"]:
                    if held is not None:
                        held["was"] = held["ours"] = now
                    continue
                if held is None:
                    if before.get(shape) == now:
                        continue
                    HELD[key] = held = {"was": before.get(shape), "ours": now, "runs": 0}
                held["ours"] = now
                held["runs"] += 1
                run.ends.append((time.monotonic() + step["for_s"], lambda k=key: (run.causes("bloom", 5.0),
                                                                                  _put_back(k)), True))

    _on_window(job)


def _clip(run: Run, _step: dict[str, Any]) -> None:
    from sprigcast import chat_actions

    run.causes("clip", 60.0)
    chat_actions.clip(None, [])


def _say(run: Run, step: dict[str, Any]) -> None:
    from sprigcast import chat_bot, chat_extras

    words = run.fill(step["words"])[:chat_bot.REPLY_MAX]
    if not words:
        return
    if step["places"]:
        live = _on_window(chat_extras.live_places)
        places = [p for p in step["places"] if not live or p in live or p == run.who.platform]
    elif run.who.place:
        places = [run.who.place]
    else:
        places = sorted((_on_window(chat_extras.live_places) or set()) & set(PLACES))
    if places:
        remember_said(words)
        chat_bot.say(words, places)


def remember_said(words: str) -> None:
    """A line of our own: never heard as a command."""
    _SAID.append((time.monotonic(), " ".join(words.split())))


def _chat_mode(_run: Run, step: dict[str, Any]) -> None:
    from sprigcast import chat_modes
    from sprigcast.chat_actions import ActionError

    on, amount = step["turn_on"], int(step["amount"])
    change = {"shield": {"shield": on}, "slow": {"slow": (amount or 30) if on else 0},
              "followers": {"followersOnly": amount if on else -1}, "emote": {"emoteOnly": on},
              "subs": {"subsOnly": on}}[step["mode"]]
    try:
        chat_modes.set_modes(change, "twitch")
    except ValueError as exc:
        raise ActionError(str(exc)) from exc


def _live(run: Run, step: dict[str, Any]) -> None:
    if not run.trusted:
        raise Missing("Only you, a moderator or the stream itself can go live or end the stream.")
    run.causes("live", 60.0)
    run.causes("offline", 60.0)
    _do("stream.start" if step["go"] == "live" else "stream.stop", {})


def _record(run: Run, step: dict[str, Any]) -> None:
    from sprigcast.plugin_hooks import output_since

    run.causes("record", 30.0)
    if (output_since("record") is not None) != (step["go"] == "start"):
        _do(f"record.{step['go']}", {})


def _shoutout(run: Run, step: dict[str, Any]) -> None:
    from sprigcast import chat_actions

    name = run.fill(step["who"] or "{user}").lstrip("@").strip()
    if not name:
        raise Missing("Nobody to shout out.")
    chat_actions.shoutout(SimpleNamespace(platform="twitch", user=""), [name])


def _wait(run: Run, step: dict[str, Any]) -> None:
    run.sleep(random.uniform(step["seconds"], step["most"]) if step["most"] > step["seconds"] else step["seconds"])


def _glide(run: Run, step: dict[str, Any]) -> None:
    from sprigcast import glides
    from sprigcast.chat_actions import ActionError

    if not step["on"]:
        raise ActionError("it has nothing picked to move")

    def aim() -> list[tuple[str, list]]:
        api = _api()
        out = []
        for place in glides.places(api, step):
            home = run.homes.setdefault(place.id, glides.spot(place.item))
            with _LOCK:  # (another run may have moved it already: home is before that)
                home = HELD.get(("spot", place.id), {}).get("was") or home
            out.append((place.id, glides.target(api, place, step, home)))
        return out

    seconds, stays = step["seconds"], step["for_s"] and step["where"] != "home"
    for place_id, to in _on_window(aim):
        def write(api, place_id=place_id, to=to) -> None:
            from sprigcast.plugin_hooks import target_by_id

            glides._HOW[place_id] = (seconds, step["easing"])
            glides.go(api, target_by_id(api.col, place_id), to, seconds, step["easing"], save=not stays)
        _change(run, ("spot", place_id), to, seconds + step["for_s"] if stays else 0, write)
    if step["wait"]:
        run.hold(seconds)


# Flow ---------------------------------------------------------------------------------------------------------

def _is(run: Run, step: dict[str, Any]) -> bool:
    """A block's question, with its + And rows."""
    asked = (_one_is(run, q) for q in (step, *step["also"]))
    return any(asked) if step["any"] else all(asked)


def _compare(left: str, op: str, right: str) -> bool:
    if op in ("more", "less"):
        a, b = _as_number(left), _as_number(right)
        return not (math.isnan(a) or math.isnan(b)) and (a > b if op == "more" else a < b)
    if op == "has":
        return bool(right.strip()) and right.strip().lower().lstrip("@") in left.lower()
    return _same(left, right) != (op == "not")


def _one_is(run: Run, step: dict[str, Any]) -> bool:
    test, op, who = step["test"], step["op"], run.who
    right = run.fill(step["right"]) if step["right"] else ""
    if test == "chance":
        return random.uniform(0, 100) < _as_number(right, 50.0)
    if test == "role":
        got = right in ("", "everyone") or who.mod or right in who.roles
    elif test == "live":
        from sprigcast.plugin_hooks import live_for_viewers

        got = live_for_viewers() is not None
    elif test == "recording":
        from sprigcast.plugin_hooks import output_since

        got = output_since("record") is not None
    elif test == "bloom":
        from sprigcast import chat_extras

        got = any(right in bloom for bloom in _on_window(chat_extras.blooms_on_air) or ())
    elif test == "shown":
        def look() -> bool:
            api = _api()
            return bool(api.run("item.status", {"item": step["right"], **_on_air_holder(api.col, step["right"])})["visible"])

        got = _on_window(look)
    else:
        left = {"viewer": who.user, "platform": who.platform, "message": who.text,
                "amount": str(who.amount)}.get(test)
        asked = re.fullmatch(r"\s*\{value:([^{}]+)\}\s*", step["left"]) if left is None and op == "has" else None
        if asked and (sprout_values.made(_value_name(asked[1])) or {}).get("kind") == "list":
            return any(_same(one, right) for one in sprout_values.items(run.value_now(_value_name(asked[1]), "")))
        left = run.fill(step["left"]) if left is None else left
        return _compare(left, op, right)
    return got != (op == "not")


_as_number = sprout_values.number


def _if(run: Run, step: dict[str, Any]) -> None:
    run.steps(step["do"] if _is(run, step) else step["else"])


def _same(one: str, two: str) -> bool:
    a, b = one.strip().lower().lstrip("@"), two.strip().lower().lstrip("@")
    x, y = _as_number(a), _as_number(b)
    return a == b if math.isnan(x) or math.isnan(y) else x == y


def _switch(run: Run, step: dict[str, Any]) -> None:
    """The first case that is it (several words with commas: any of them), else Anything Else."""
    now = run.fill(step["left"])
    for case in step["cases"]:
        words = [w for w in case["is"].split(",") if w.strip()] if case["op"] == "is" else [case["is"]]
        if any(_compare(now, case["op"], run.fill(word)) for word in words):
            run.steps(case["do"])
            return
    run.steps(step["else"])


class _Leave(Exception):
    """Leave the Loop."""


class _Next(_Leave):
    """Skip to the Next Round."""


def _loop(run: Run, step: dict[str, Any], rounds: Any, again: Callable[[], bool] = lambda: True) -> None:
    """A loop's steps, once for each of rounds, until Leave the Loop, Stop or again() says no."""
    run.loops += 1
    try:
        for _round in rounds:
            try:
                if not run.steps(step["do"]):
                    return
            except _Next:
                pass
            run.sleep(0.05)  # never a flood of actions on the window
            if run.stopped.is_set() or not again():
                return
    except _Leave:
        pass
    finally:
        run.loops -= 1


def _while(run: Run, step: dict[str, Any]) -> None:
    _loop(run, step, range(int(step["times"])), lambda: _is(run, step))


def _each(run: Run, step: dict[str, Any]) -> None:
    name = _value_name(step["name"]) or "item"

    def rounds():
        for word in sprout_values.items(run.fill(step["list"]))[:sprout_values.MOST_ITEMS]:
            run.values[name] = word
            yield word
    _loop(run, step, rounds())


def _leave(run: Run, _step: dict[str, Any]) -> None:
    if not run.loops:
        raise Missing("It isn't in a loop.")
    raise _Leave


def _next_round(run: Run, _step: dict[str, Any]) -> None:
    if not run.loops:
        raise Missing("It isn't in a loop.")
    raise _Next


_SIGNALS: dict[str, tuple[int, str]] = {}  # name -> (how many were sent, the last one's words)


def send_signal(name: str, words: str = "", run: Run | None = None, values: dict[str, str] | None = None) -> int:
    """Set off every Sprout that waits for this signal, and the ones waiting in the middle. How many it set off. The
    window's thread."""
    name = _value_name(name)
    with _LOCK:
        if name not in _SIGNALS and len(_SIGNALS) >= sprout_values.MOST:
            _SIGNALS.pop(next(iter(_SIGNALS)))
        _SIGNALS[name] = (_SIGNALS.get(name, (0, ""))[0] + 1, words)
    who = replace(run.who, text=words or run.who.text) if run else Who(text=words)
    return _set_off("signal", lambda w: w["name"] == name, who, run, values)


def _set_off(kind: str, ok: Callable[[dict[str, Any]], bool], who: Who, run: Run | None,
             values: dict[str, str] | None = None) -> int:
    """What a run did sets others off: never itself again, and as trusted as it was."""
    found = _matching(kind, ok)
    for sprout, _when in found:
        offer(Run(sprout, kind, who, chain=run.chain | {run.sprout["id"]} if run else frozenset(),
                  sure=run is None or run.trusted, values=dict(values or {})))
    return len(found)


def _signal(run: Run, step: dict[str, Any]) -> None:
    from sprigcast.chat_actions import ActionError

    if not step["name"]:
        raise ActionError("the signal has no name")
    words = run.fill(step["words"])
    _on_window(lambda: send_signal(step["name"], words, run))


def _wait_signal(run: Run, step: dict[str, Any]) -> None:
    """Until it's sent once more; its words are {value:signal}. Too long: the steps go on."""
    from sprigcast.chat_actions import ActionError

    name = _value_name(step["name"])
    before = _SIGNALS.get(name, (0, ""))[0]
    end = time.monotonic() + (min(1.0, step["most_s"]) if run.trying else step["most_s"])
    while not run.stopped.is_set():
        count, words = _SIGNALS.get(name, (0, ""))
        if count != before:
            run.values["signal"] = words
            return
        if time.monotonic() >= end:
            if run.tries:
                raise ActionError("it waited too long")
            return
        run.sleep(0.1)


def _line(run: Run, step: dict[str, Any]) -> None:
    from sprigcast import sprout_pc

    run.values[_value_name(step["name"]) or "line"] = sprout_pc.read_line(step["file"], step["which"], int(step["number"]))[:400]


def _add_line(run: Run, step: dict[str, Any]) -> None:
    from sprigcast import sprout_pc

    sprout_pc.add_line(step["file"], run.fill(step["words"]))


def _notify(run: Run, step: dict[str, Any]) -> None:
    from sprigcast import sprout_pc

    words = run.fill(step["words"]) or run.sprout["name"]
    _on_window(lambda: sprout_pc.notify(words))


def _key(_run: Run, step: dict[str, Any]) -> None:
    from sprigcast import sprout_pc

    used = _on_window(lambda: {k for k in (getattr(_api().col, "hotkeys", None) or {}).values() if k})
    sprout_pc.press(step["key"], used)


def _program(run: Run, step: dict[str, Any]) -> None:
    from sprigcast import sprout_pc
    from sprigcast.chat_actions import ActionError

    if not run.trusted:
        raise ActionError("only you, a mod or your stream can open a program")
    sprout_pc.open_program(step["program"])


def _try(run: Run, step: dict[str, Any]) -> None:
    run.tries += 1
    try:
        run.steps(step["do"])
        return
    except _Leave:
        raise
    except Exception as exc:  # noqa: BLE001 (that's what it's for)
        run.values["problem"] = str(exc) or "it didn't work"
    finally:
        run.tries -= 1
    run.steps(step["else"])


def _until(run: Run, step: dict[str, Any]) -> None:
    from sprigcast.chat_actions import ActionError

    end = time.monotonic() + (min(1.0, step["most_s"]) if run.trying else step["most_s"])
    while not run.stopped.is_set() and not _is(run, step):
        if time.monotonic() >= end:
            if run.tries:
                raise ActionError("it waited too long")
            return
        run.sleep(0.25)


def _link(run: Run, step: dict[str, Any]) -> None:
    """Post the words to the streamer's own link (a Discord webhook, another app). Its answer is {value:answer}. The
    link itself is never filled in, so a viewer can't pick where it goes, and never logged: it may hold a key."""
    import json
    import urllib.error
    import urllib.parse
    import urllib.request

    from sprigcast.chat_actions import ActionError

    parts = urllib.parse.urlsplit(step["url"])
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise ActionError("the link has to start with https://" if step["url"] else "it has no link")
    words = run.fill(step["words"])
    # "content" is what Discord reads and "text" what most others do; nobody in the words is pinged
    body = json.dumps({"content": words, "text": words, "allowed_mentions": {"parse": []}}).encode()
    ask = urllib.request.Request(step["url"], data=body, method="POST",
                                 headers={"Content-Type": "application/json", "User-Agent": "SprigCast"})
    try:
        with urllib.request.urlopen(ask, timeout=10) as answer:  # (http or https only, above)
            got = answer.read(4096).decode("utf-8", "replace")
    except urllib.error.HTTPError as exc:
        raise ActionError(f"{parts.hostname} said no ({exc.code})") from None
    except (OSError, ValueError):
        raise ActionError(f"{parts.hostname} couldn't be reached") from None
    run.values["answer"] = " ".join(got.split())[:300]


def _get(run: Run, step: dict[str, Any]) -> None:
    """Something as it is now, kept as a value."""
    from sprigcast.chat_actions import ActionError
    from sprigcast.control.native import Later

    what, of = step["what"], step["of"]
    name = _value_name(step["name"] or what)

    def look() -> Any:
        api = _api()
        if what in ("volume", "muted"):
            sound = api._sound({"sound": of}).settings
            return sound.get("volume_db", 0.0) if what == "volume" else "on" if sound.get("muted") else "off"
        if what == "shown":
            seen = api.run("item.status", {"item": of, **_on_air_holder(api.col, of)})["visible"]
            return "on" if seen else "off"
        if what in ("across", "down", "size", "turned"):
            holder = _on_air_holder(api.col, of)
            _scene, items = api._items({"item": of, **holder})
            item = items[0]
            return {"across": item.x, "down": item.y, "size": item.scale * 100, "turned": item.rotation}[what]
        if what == "bloom":
            return next((s["name"] for s in api.run("bloom.current", {})["onAir"].values() if s), "")
        if what == "viewers":
            return api.run("viewers.counts", {})
        return api.run("details.get", {"platform": of or run.who.platform or "twitch"})

    if what in ("volume", "muted", "shown", "across", "down", "size", "turned") and not of:
        raise ActionError("it has nothing picked to read")
    if what == "points":
        from sprigcast import chat_bot

        got: Any = chat_bot.points_of(run.who.key) if run.who.key else 0
    elif what in ("time", "day"):
        got = time.strftime("%H:%M" if what == "time" else "%A")
    else:
        got = _on_window(look)
        if isinstance(got, Later):
            from sprigcast.sprout_actions import finish

            got = finish(got)
        if what == "viewers":
            got = sum(_numbers(got))
        elif what in ("title", "category"):
            got = got.get(what) or ""
            got = got.get("name", "") if isinstance(got, dict) else got
    if isinstance(got, float):
        got = int(got) if got == int(got) else round(got, 2)
    _value(run, {"name": name, "how": "set", "to": str(got).replace("{", "(").replace("}", ")"), "keep": step["keep"],
                 "each": False})


def _numbers(counts: Any) -> list[int]:
    """The viewers on each platform in viewers.counts' answer."""
    return [int(p.get("viewers") or 0) for p in counts["platforms"].values()]


# Values: {value:name}. A run's own, or kept in sprouts-values.json ------------------------------------------------

_VALUES, _THEIRS, _VALUES_READ = sprout_values.KEPT, sprout_values.THEIRS, sprout_values.READ
_value_name, values, viewer_values = sprout_values.plain, sprout_values.kept, sprout_values.of_viewers
keep_value, keep_viewer_value = sprout_values.keep, sprout_values.keep_theirs


def _reckon(how: str, kind: str, was: str, new: str) -> str:
    """What a value becomes: was is what it holds, new what the step says."""
    from sprigcast.chat_actions import ActionError

    if how == "clear":
        return ""
    if how == "flip":
        return "no" if sprout_values.fit("yesno", was) == "yes" else "yes"
    if how == "random":  # "1-100", "1 to 100" or just "100"
        ends = [_as_number(x) for x in re.split(r"(?<=\d)\s*(?:-|to)\s*", new, maxsplit=1)]
        if any(math.isnan(x) or abs(x) > 1e12 for x in ends):
            raise ActionError("a random number needs two numbers, like 1-100")
        low, high = sorted((ends[0], ends[1] if len(ends) > 1 else 1.0))
        return str(random.randint(math.ceil(low), max(math.ceil(low), math.floor(high))))
    if how == "pick":
        words = sprout_values.items(new)
        return random.choice(words) if words else ""
    if kind == "list" and how in ("add", "join"):
        return ", ".join([*sprout_values.items(was), *sprout_values.items(new)])
    if kind == "list" and how == "take":  # each one named, once
        left = sprout_values.items(was)
        for gone in sprout_values.items(new):
            at = next((n for n, one in enumerate(left) if _same(one, gone)), None)
            if at is not None:
                del left[at]
        return ", ".join(left)
    if how == "join":
        return f"{was}{new}"
    if how == "round":
        return sprout_values.fit("whole", new)
    if how == "set":
        return new
    a, b = _as_number(was, 0.0), _as_number(new)
    if math.isnan(b):
        raise ActionError(f"{new or 'nothing'} isn't a number")
    if how == "divide" and b == 0:
        raise ActionError("it can't divide by 0")
    out = {"add": a + b, "take": a - b, "times": a * b, "divide": a / b if b else 0.0}[how]
    if not math.isfinite(out) or abs(out) > 1e15:
        raise ActionError("the value got too big")
    return sprout_values.as_words(out)


def _value(run: Run, step: dict[str, Any]) -> None:
    from sprigcast.chat_actions import ActionError

    name, how, key = _value_name(step["name"]), step["how"], run.who.key
    if not name:
        raise ActionError("the value has no name")
    made = sprout_values.made(name)  # one that was made says itself how it's kept
    each = made["each"] if made else step["each"]
    keep = made["lasts"] != "run" if made else step["keep"] or each
    if each and not key:
        raise Missing("Nobody set it off.")
    new = run.fill(step["to"])
    with sprout_values.LOCK:  # (two runs adding at once both count)
        usual = made["start"] if made else "" if how == "join" else "0"
        was = run.value_now(name, usual)
        if each and name not in run.values:
            was = viewer_values(name).get(key, usual)
        elif keep and not each and name not in run.values:
            was = values().get(name, usual)
        new = _reckon(how, made["kind"] if made else "", was, new)
        new = made["start"] if made and how == "clear" else sprout_values.fit(made["kind"] if made else "text", new)
        if not keep or run.trying:  # (Try It never changes what's kept)
            run.values[name] = new
            return
        if each:
            keep_viewer_value(name, key, new)
        else:
            keep_value(name, new)
        run.values.pop(name, None)
    _value_moved(run, name, was, new)


def _names_in(row: Any, old: str, new: str | None) -> tuple[Any, bool]:
    """A Sprout (or a part of one) with the value old called new, and whether it was in there. new None: only look."""
    if isinstance(row, list):
        done = [_names_in(x, old, new) for x in row]
        return [d[0] for d in done], any(d[1] for d in done)
    if isinstance(row, dict):
        found, out = False, {}
        for key, value in row.items():
            if key == "name" and row.get("kind") in ("value", "get", "line") and isinstance(value, str):
                same = _value_name(value) == old
                out[key], found = new if same and new else value, found or same
            else:
                out[key], had = _names_in(value, old, new)
                found = found or had
        return out, found
    if not isinstance(row, str) or "{value:" not in row:
        return row, False
    found = False

    def swap(mark: re.Match) -> str:
        nonlocal found
        name = _value_name(mark[1])
        part = name[len(old):] if name == old or re.fullmatch(re.escape(old) + r" (count|first|last|random|\d+)", name) else None
        found = found or part is not None
        return mark[0] if part is None or not new else f"{{value:{new}{part}}}"
    return re.sub(r"\{value:([^{}]+)\}", swap, row), found


def users_of(name: str) -> list[str]:
    """The Sprouts that use this value, by name."""
    return [s["name"] for s in all_sprouts() if _names_in({k: s[k] for k in ("when", "do", "only")}, _value_name(name), None)[1]]


def rename_value(old: str, new: str) -> None:
    """A value's new name, here and in every Sprout that uses it. The window's thread."""
    old, new = _value_name(old), _value_name(new)
    if old == new or not new:
        return
    sprout_values.rename(old, new)
    with _LOCK:
        items = _items()
        for n, sprout in enumerate(items):
            parts, found = _names_in({k: sprout[k] for k in ("when", "do", "only")}, old, new)
            if found:
                items[n] = clean({**sprout, **parts})
        _keep()
    _changed()


def set_value(name: str, words: str) -> str:
    """From My Values or an app: what it is now. The window's thread."""
    from sprigcast.chat_actions import ActionError

    name = _value_name(name)
    made = sprout_values.made(name)
    if not name:
        raise ActionError("the value has no name")
    if made and (made["each"] or made["lasts"] == "run"):
        raise ActionError("each viewer has their own" if made["each"] else "it only lasts while a Sprout runs")
    old, new = values().get(name, sprout_values.start_of(name)), sprout_values.fit(made["kind"] if made else "text", words)
    keep_value(name, new)
    _value_moved(None, name, old, new)
    return new


def _value_moved(run: Run | None, name: str, old: str, new: str) -> None:
    """A kept value is another one now: the Sprouts that wait for that."""
    if new == old or not wants("value"):
        return
    _on_window(lambda: _set_off("value", lambda w: w["name"] == name and _went(w, old, new),
                                run.who if run else Who(), run))


def _went(when: dict[str, Any], old: str, new: str) -> bool:
    """Did going from old to new do what this When waits for?"""
    a, b, to = _as_number(old, 0.0), _as_number(new), _as_number(when["to"])
    return {"changes": True, "is": _same(new, when["to"]), "reaches": a < to <= b, "drops": a > to >= b}[when["how"]]


def _random(run: Run, step: dict[str, Any]) -> None:
    if step["do"]:
        run.steps([random.choice(step["do"])])


def _together(run: Run, step: dict[str, Any]) -> None:
    """Each is started without waiting for the one before; the step after this one waits for the longest."""
    outer, run.longest = run.longest, 0.0
    try:
        run.steps(step["do"])
        longest = run.longest
    finally:
        run.longest = outer
    run.hold(longest)


def _repeat(run: Run, step: dict[str, Any]) -> None:
    _loop(run, step, range(int(step["times"])))


def _sprout(run: Run, step: dict[str, Any]) -> None:
    from sprigcast.chat_actions import ActionError

    if run.trying:
        raise Missing("Try It doesn't start other Sprouts.")
    sprout = get(step["sprout"])
    if sprout is None:
        raise ActionError("that Sprout is gone" if step["sprout"] else "it has no Sprout picked")
    chain = run.chain | {run.sprout["id"]}
    if sprout["id"] in chain:
        raise ActionError("it would set itself off")
    _on_window(lambda: _go(Run({**sprout, "one_at_a_time": False}, run.kind, run.who, chain=chain, sure=run.trusted)))


def _sprout_on(run: Run, step: dict[str, Any]) -> None:
    from sprigcast.chat_actions import ActionError

    if run.trying:
        raise Missing("Try It doesn't turn Sprouts on or off.")
    def job() -> None:
        sprout = get(step["sprout"])
        if sprout is None:
            raise ActionError("that Sprout is gone" if step["sprout"] else "it has no Sprout picked")
        save({**sprout, "on": not sprout["on"] if step["turn"] == "flip" else step["turn"] == "on"})

    _on_window(job)


def _end(run: Run, _step: dict[str, Any]) -> None:
    run.over = True


def _api_step(run: Run, step: dict[str, Any]) -> None:
    from sprigcast import sprout_actions

    sprout_actions.run(run, step)


def _lights(run: Run, step: dict[str, Any]) -> None:
    from sprigcast import light_steps
    from sprigcast.chat_actions import ActionError

    if not light_steps.available():
        raise Missing("No lights added.")
    why = light_steps.run(step)
    if why:
        raise ActionError(why)
    if step["for_s"]:
        end_now = getattr(light_steps, "stop", None)  # they go back by themselves; stop: sooner
        run.ends.append((time.monotonic() + step["for_s"], end_now or (lambda: None), False))


def _punishment(run: Run, step: dict[str, Any]) -> None:
    _do("punish.add", {"name": step["name"], "viewer": run.who.user or "Someone"})


def _alert(run: Run, step: dict[str, Any]) -> None:
    _do("alerts.play", {"name": step["alert"], "viewer": run.who.user, "text": run.who.text})


RUNNERS: dict[str, Callable[[Any, dict[str, Any]], None]] = {
    **{kind: _look for kind in _LOOKS}, "picture": _leaf, "video": _leaf, "text": _leaf, "leaf": _leaf,
    "sound": _sound, "mute": _mute, "read": _read_aloud, "volume": _volume, "bloom": _bloom, "clip": _clip,
    "say": _say, "chat_mode": _chat_mode, "live": _live, "record": _record, "shoutout": _shoutout, "wait": _wait,
    "lights": _lights, "punishment": _punishment, "alert": _alert,
    "glide": _glide, "api": _api_step, "if": _if, "switch": _switch, "while": _while, "value": _value, "get": _get, "until": _until, "each": _each, "try": _try,
    "leave": _leave, "next": _next_round, "signal": _signal, "wait_signal": _wait_signal, "line": _line,
    "add_line": _add_line, "notify": _notify, "key": _key, "program": _program, "link": _link, "random": _random, "together": _together, "repeat": _repeat,
    "sprout": _sprout, "sprout_on": _sprout_on, "end": _end}


# A run --------------------------------------------------------------------------------------------------------

@dataclass(frozen=True)
class Who:
    """Who or what set a Sprout off."""

    platform: str = ""
    user: str = ""
    user_id: str = ""
    place: str = ""  # where its chat replies go ("" for the places you're live on)
    text: str = ""
    amount: int = 0
    what: str = ""  # "$5.00", "Rose ×5"
    mod: bool = False
    roles: frozenset = frozenset()  # "subscribers", "vips", "moderators": what a chat line said they are

    @property
    def key(self) -> str:
        return f"{self.platform}:{self.user_id or self.user.lower()}" if self.user or self.user_id else ""


@dataclass(eq=False)
class Run:
    sprout: dict[str, Any]
    kind: str  # the When that started it; "you": the window, a hotkey or an app
    who: Who = field(default_factory=Who)
    refund: Callable[[bool], None] | None = None  # called once: True keeps the viewer's points, False gives them back
    paid: bool = False  # it can't be refunded, so it's never dropped
    chain: frozenset = frozenset()
    trying: bool = False
    sure: bool = False  # set off by a run that was trusted
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:12])
    step: int = -1
    skipped: list[int] = field(default_factory=list)
    problem: str = ""
    failed: int = -1  # the step the problem was in (the one on the list itself, for one inside a block)
    worked: int = 0
    empty_ok: bool = False  # an If that had nothing to do, or Stop Here, isn't a problem
    over: bool = False  # Stop Here: the steps after it don't run
    loops: int = 0  # how many loops it is inside now
    tries: int = 0  # and how many Trys: a problem there is theirs to handle
    longest: float | None = None  # inside All at Once: how long its longest step takes
    values: dict[str, str] = field(default_factory=dict)  # its own {value:name}s
    homes: dict[str, list] = field(default_factory=dict)  # place id -> where a glide first found it
    ends: list[tuple[float, Callable[[], Any], bool]] = field(default_factory=list)  # (when, how, also at its time?)
    stops: list[Callable[[], Any]] = field(default_factory=list)  # only when stopped
    stopped: threading.Event = field(default_factory=threading.Event)
    where: dict[int, str] = field(default_factory=dict)  # id(step) -> where it is (marks_of)
    marks: dict[str, dict[str, Any]] = field(default_factory=dict)  # where -> {"went": run, done, bad, left (out of
    # tests) or skip, "why", "until" (time.monotonic() it's still going till)}
    bad_kind: str = ""  # the kind of step the problem was in, also inside a block
    slow: bool = True  # may wait for the web (never on the window's thread)
    again: bool = False  # Run Again: whatever its Only If says

    def __post_init__(self) -> None:
        if not self.where:
            self.where = {id(step): at for at, step in marks_of(self.sprout["do"]).items()}

    @property
    def lined_up(self) -> bool:
        return self.sprout["one_at_a_time"] and self.kind not in STREAM and self.kind not in _INSIDE

    @property
    def trusted(self) -> bool:
        return self.sure or self.who.mod or self.kind in _YOURS or self.kind in STREAM

    def causes(self, kind: str, for_s: float) -> None:
        """What this run does next may set Sprouts off: they join its chain."""
        with _LOCK:
            _CAUSED[kind] = (self.chain | {self.sprout["id"]}, time.monotonic() + for_s)

    def fill(self, words: str) -> str:
        """The fill-ins ({user}, {amount}, {what}, {message} and the Chat Bot's own). A viewer's words go in last, so
        nothing they typed is read as a fill-in."""
        from sprigcast import chat_bot

        theirs = {"{user}": self.who.user or "Someone", "{message}": self.who.text, "{what}": self.who.what,
                  "{amount}": f"{self.who.amount:,}" if self.who.amount else "", "{platform}": self.who.platform,
                  "{userid}": self.who.user_id}
        if "{value:" in words:  # (what one holds may be a viewer's words: put in last too)
            for name in set(re.findall(r"\{value:([^{}]+)\}", words)):
                key = _value_name(name)
                theirs[f"{{value:{name}}}"] = self.value_now(key)
        marks = {}
        for n, (name, value) in enumerate(theirs.items()):
            marks[chr(0xE000 + n)] = value
            words = words.replace(name, chr(0xE000 + n))
        if "{" in words:
            words = chat_bot.fill_words(words, self.who.platform or "twitch", slow=self.slow)
        for mark, value in marks.items():
            words = words.replace(mark, value)
        return " ".join(words.split())

    def sleep(self, seconds: float) -> None:
        """Wait, putting back whatever's time is up meanwhile. Ends at once when stopped."""
        until = time.monotonic() + seconds
        while not self.stopped.is_set():
            now = time.monotonic()
            for row in [e for e in self.ends if e[0] <= now]:
                self.ends.remove(row)
                if row[2]:  # (a look or a light ends by itself)
                    self._quietly(row[1])
            if now >= until:
                return
            self.stopped.wait(max(0.01, min([until, *(e[0] for e in self.ends)]) - now))

    def value_now(self, name: str, usual: str = "0") -> str:
        return sprout_values.now(name, self.values, self.who.key, usual)

    def hold(self, seconds: float) -> None:
        """Wait for a step's own time to pass; inside All at Once, the block waits for its longest instead."""
        if self.longest is None:
            self.sleep(seconds)
        else:
            self.longest = max(self.longest, seconds)

    def _quietly(self, job: Callable[[], Any]) -> None:
        try:
            job()
        except Exception as exc:  # noqa: BLE001 (the rest still go back)
            log.info("sprouts: something couldn't go back (%s)", exc)

    def settle(self, ran: bool) -> None:
        refund, self.refund = self.refund, None
        if refund is not None and not self.trying:
            self._quietly(lambda: refund(ran))

    def steps(self, steps: list[dict[str, Any]], top: bool = False) -> bool:
        """These steps, in order (a block's are run by its own step). False when the run is to go no further."""
        for n, step in enumerate(steps):
            if self.stopped.is_set() or self.over:
                return False
            if top:
                self.step = n
                _moved()
            if step.get("off"):
                self.empty_ok = True
                continue
            if self.trying and is_quiet(step):
                self._skip()
                self._mark(step, "left")
                continue
            self.sleep(0)
            began = time.monotonic()
            self._mark(step, "run", until=began + _spends(step))
            try:
                RUNNERS[step["kind"]](self, step)
                self._mark(step, "done", until=began + max(_spends(step), step.get("for_s") or 0.0))
                self.worked += step["kind"] not in ("wait", "if", "switch", "while", "random", "together", "repeat", "each", "try", "value",
                                                    "get", "until", "line", "wait_signal")
                self.empty_ok = self.empty_ok or step["kind"] in ("if", "switch", "end", "value", "get", "until", "each", "try",
                                                                  "line", "wait_signal")
            except _Leave:
                self._mark(step, "done")
                raise
            except Missing as exc:
                self._mark(step, "skip", str(exc))
                if self.tries:
                    raise
                self._skip()
                log.info("sprouts: a %s step was skipped (%s)", step["kind"], exc)
            except Exception as exc:
                self._mark(step, "bad", str(exc) or "it didn't work")
                if self.tries:
                    raise
                self.problem, self.bad_kind = str(exc) or "it didn't work", step["kind"]
                self.failed = self.step
                log.info("sprouts: a %s step didn't work (%s)", step["kind"], self.problem)
                if self.kind not in STREAM:
                    self.over = True
                    return False
        return not self.over

    def _mark(self, step: dict[str, Any], went: str, why: str = "", until: float = 0.0) -> None:
        if self.trying:
            self.marks[self.where.get(id(step), "")] = {"went": went, "why": why, "until": until}
            _moved()

    def _keep_history(self) -> None:
        """What History says of it."""
        if self.trying:
            return
        went = "stopped" if self.stopped.is_set() else "bad" if self.problem else "worked"
        _history(self, went, self.problem if went == "bad" else "", self.bad_kind)

    def _skip(self) -> None:
        if self.step not in self.skipped:
            self.skipped.append(self.step)

    def work(self) -> None:
        """The steps, in order, on this run's own thread."""
        try:
            self.steps(self.sprout["do"], top=True)
            worked = self.worked
            if not worked and not self.problem and (self.skipped or not self.empty_ok):
                self.problem = "its steps can't run here yet"
            ran = self.stopped.is_set() or ((worked > 0 or self.empty_ok) and (not self.problem or self.kind in STREAM))
            if not ran and self.refund is not None and not self.trying:
                _tell(self.who, f"{self.sprout['name']} couldn't run. Your points are back.")
            self.settle(ran)
            while self.ends and not self.stopped.is_set():
                self.sleep(max(0.0, max(e[0] for e in self.ends) - time.monotonic()))
        except Exception:
            log.exception("sprouts: a run failed")
        finally:
            if self.stopped.is_set():
                for job in self.stops:
                    self._quietly(job)
            for _at, job, _own in reversed(self.ends):
                self._quietly(job)
            self.ends.clear()
            self.settle(False)  # (only when it broke off before it was settled)
            with _LOCK:
                RESULTS[self.sprout["id"]] = {"trying": self.trying, "stopped": self.stopped.is_set(),
                                              "step": self.failed, "problem": self.problem,
                                              "skipped": list(self.skipped), "marks": dict(self.marks),
                                              "run": self.id}
                if self in RUNNING:
                    RUNNING.remove(self)
            self._quietly(self._keep_history)
            log.info("sprouts: a run %s (%s)", "was stopped" if self.stopped.is_set() else "ended", self.kind)
            _moved()


def _spends(step: dict[str, Any]) -> float:
    """How long the run stays at it, as far as it says."""
    return float(step["seconds"] if step["kind"] == "wait" or (step["kind"] == "glide" and step["wait"]) else 0.0)


def _history(run: Run, went: str, why: str = "", step: str = "", asked: dict[str, Any] | None = None) -> None:
    who = run.who
    sprout_history.add({"sprout": run.sprout["id"], "name": run.sprout["name"], "kind": run.kind, "went": went,
                        "why": why, "step": step, "asked": asked,
                        "who": {"platform": who.platform, "user": who.user, "user_id": who.user_id, "place": who.place,
                                "text": who.text, "amount": who.amount, "what": who.what, "mod": who.mod,
                                "roles": sorted(who.roles)}})


def length(sprout: dict[str, Any]) -> float:
    """About how long a run takes: its waits, and its last look to end."""
    def took(steps: list[dict[str, Any]], at: float, together: bool = False) -> tuple[float, float]:
        began = end = at
        longest = 0.0
        for step in steps:
            kind = step["kind"]
            if kind == "wait":
                at += max(step["seconds"], step["most"])
            elif kind == "glide":
                end = max(end, at + 2 * step["seconds"] + step["for_s"])
                if step["wait"] and not together:
                    at += step["seconds"]
                elif step["wait"]:
                    longest = max(longest, step["seconds"])
            elif kind in BLOCKS:
                rows = [step.get("do") or [], step.get("else") or [], *(c["do"] for c in step.get("cases") or [])]
                if kind == "random":
                    rows = [[s] for s in step["do"]]
                done = [took(row, at, together or kind == "together") for row in rows] or [(at, at)]
                spent, last = max(d[0] for d in done) - at, max(d[1] for d in done) - at
                times = int(step["times"]) if kind == "repeat" else 1  # (a Do While: once at least)
                end = max(end, at + spent * (times - 1) + last)
                at += spent * times
            else:
                end = max(end, at + float(step.get("for_s") or 0))
        return max(at, began + longest), max(at, end)

    return min(float(LONGEST_S), max(*took(sprout["do"], 0.0), 1.0))


def _tell(who: Who, words: str) -> None:
    from sprigcast import chat_bot

    if who.place and who.user:
        chat_bot.say(f"{who.user}, {words}", [who.place])


# The line -----------------------------------------------------------------------------------------------------

RUNNING: list[Run] = []
WAITING: deque[Run] = deque()
version = 0  # moves when a run starts, moves on, waits or ends: the window reads state() again
_LAST: dict[tuple[str, str], float] = {}  # (Sprout, viewer) -> when it last went for them
_CAUSED: dict[str, tuple[frozenset, float]] = {}
RESULTS: dict[str, dict[str, Any]] = {}  # Sprout id -> how its last run went: {"trying", "stopped", "step", "problem",
# "skipped"}, for the window to say it (Try It that did nothing said nothing, user 2026-12-29 "its buggy")
_SAID: deque[tuple[float, str]] = deque(maxlen=20)  # what Say In Chat said: never heard as a command


def _moved() -> None:
    global version
    version += 1


def state() -> dict[str, Any]:
    """What's running and who's waiting, for the window and apps."""
    def row(run: Run) -> dict[str, Any]:
        return {"id": run.id, "sprout": run.sprout["id"], "name": run.sprout["name"], "user": run.who.user,
                "platform": run.who.platform, "step": run.step, "skipped": list(run.skipped), "trying": run.trying,
                "marks": dict(run.marks)}

    with _LOCK:
        return {"running": [row(r) for r in RUNNING], "waiting": [row(r) for r in WAITING]}


def _go(run: Run) -> None:
    if run.lined_up:
        from sprigcast import community

        community.stage_hold("Sprouts", length(run.sprout), settings=QUEUE)
    with _LOCK:
        RUNNING.append(run)
    log.info("sprouts: a run started (%s, %d steps)", run.kind, len(run.sprout["do"]))
    _moved()
    threading.Thread(target=run.work, name="sprout", daemon=True).start()


def _line_free() -> bool:
    from sprigcast import community

    with _LOCK:
        if any(r.lined_up for r in RUNNING) or len(RUNNING) >= MOST_RUNNING:
            return False
    return not community.stage_busy("Sprouts", QUEUE)


def _next() -> None:
    """Start the ones whose turn it is. The window's thread."""
    while WAITING:
        first = WAITING[0]
        if not (_line_free() if first.lined_up else len(RUNNING) < MOST_RUNNING):
            return
        WAITING.popleft()
        _go(first)


def offer(run: Run) -> str:
    """Start this run or put it in the line: "" or why not (its points are given back). The window's thread."""
    now, sid = time.monotonic(), run.sprout["id"]
    why = ""
    if sid in run.chain:
        why = "it would set itself off"
    elif run.kind in STREAM and any(r.sprout["id"] == sid and r.kind in STREAM for r in RUNNING):
        why = "it's still running"
    elif not run.paid and run.kind not in _YOURS and run.kind not in _INSIDE:
        key, wait = (sid, run.who.key), run.sprout["viewer_wait_s"]
        rest = 0.0 if run.kind in STREAM or run.who.mod else run.sprout["everyone_wait_s"] - (now - _LAST.get((sid, ""), -1e9))
        if rest > 0:
            why = f"it can go again in {max(1, round(rest))} s"
        elif run.who.key and wait and not run.who.mod and now - _LAST.get(key, -1e9) < wait:
            why = f"you can use it again in {max(1, round(wait - (now - _LAST[key])))} s"
        elif len(WAITING) >= MOST_WAITING:
            why = "too many are waiting"
    if not why and not run.again:
        asked = _only_if(run)
        if asked is not None:
            why = "it isn't on right now"
            _history(run, "left", asked=asked)
    if why:
        log.info("sprouts: one wasn't started (%s)", "a wait" if why.endswith(" s") else why)
        if run.refund is not None:
            run.settle(False)
            _tell(run.who, f"{why[0].upper()}{why[1:]}. Your points are back.")
        return why
    if run.who.key:
        if len(_LAST) > 5000:
            for old in [k for k, at in _LAST.items() if now - at > 86_400]:
                del _LAST[old]
        _LAST[(sid, run.who.key)] = now
    _LAST[(sid, "")] = now
    if run.kind in STREAM or (run.kind in _INSIDE and len(RUNNING) < MOST_RUNNING):
        _go(run)
    else:
        WAITING.append(run)
        _moved()
        _next()
        _pace()
    return ""


def _only_if(run: Run) -> dict[str, Any] | None:
    """The Only If that isn't so now (None: it may run). The window's thread, so a Sap in it gives its last answer."""
    asked = run.sprout["only"]
    if not asked:
        return None
    run.slow = False
    try:
        wrong = next((q for q in asked if not _one_is(run, q)), None) if not run.sprout["only_any"] else \
            None if any(_one_is(run, q) for q in asked) else asked[0]
    except Exception as exc:  # noqa: BLE001 (a sprig that's gone: not so)
        log.info("sprouts: an Only If couldn't be asked (%s)", exc)
        wrong = asked[0]
    finally:
        run.slow = True
    return wrong


def run_again(row: dict[str, Any]) -> str:
    """A History row once more, for the same viewer: "" or why not. Nobody's points are taken."""
    sprout = get(str(row.get("sprout")))
    if sprout is None:
        return "That Sprout is gone."
    was = row.get("who") or {}
    who = Who(**{k: was[k] for k in ("platform", "user", "user_id", "place", "text", "amount", "what", "mod") if k in was},
              roles=frozenset(was.get("roles") or ()))
    return offer(Run(sprout, "you", who, again=True))


def start_now(sprout_id: str, kind: str = "you", values: dict[str, str] | None = None) -> str:
    """Run it for real, from a hotkey or an app, with its {value:name}s if there are any: "" or why not."""
    sprout = get(sprout_id) or next((s for s in all_sprouts() if s["name"] == sprout_id), None)
    if sprout is None:
        return "There's no Sprout called that."
    return offer(Run(sprout, kind, values={_value_name(k): str(v)[:400] for k, v in (values or {}).items()}))


def hotkeys(_collection=None) -> list[tuple[str, str]]:
    """The Sprouts that wait for a hotkey, for Settings > Hotkeys, where each gets its key."""
    return [(f"sprout:{s['id']}", s["name"]) for s in all_sprouts() if any(w["kind"] == "hotkey" for w in s["when"])]


def _hotkey(_api_now, hid: str) -> str:
    sprout = get(hid.partition(":")[2])
    return "" if sprout is None or not sprout["on"] else start_now(sprout["id"], "hotkey")


_TESTER = Who(platform="twitch", user="SprigTester", text="Hello!", amount=100, what="$5.00")


def try_it(sprout: dict[str, Any], only: str = "", when: dict[str, Any] | None = None, user: str = "",
           amount: int | None = None, text: str | None = None) -> str:
    """Test: the steps as they are in the window, saved or not, for a made-up viewer; its id. Nothing is said in chat,
    and going live, recording, chat modes, clips and shoutouts are left out (is_quiet). only: just the step there
    (marks_of), also one that's off. when: as if that trigger set it off, with the name, amount and message given."""
    new, who, kind = clean(sprout), _TESTER, "you"
    if when is not None:
        kind = when["kind"]
        place = when.get("platform") or next(iter(when.get("places") or []), "tiktok" if kind == "gift" else "twitch")
        many = _TESTER.amount if amount is None else int(amount)
        what = {"money": f"${many:,}.00" if place == "youtube" else f"{many:,} bits",
                "gift": when.get("gift") or "Rose"}.get(kind, "")
        who = replace(_TESTER, platform=place, user=user or _TESTER.user, amount=many, what=what,
                      text=_TESTER.text if text is None else text)
    run = Run(new, kind, who, trying=True)
    if only:
        step = marks_of(new["do"]).get(only)
        if step is None:
            return ""
        step.pop("off", None)
        run.sprout = {**new, "do": [step]}
    stop(new["id"])
    _go(run)
    _pace()
    return run.id


def stop(sprout_id: str = "", waiting: bool = False) -> int:
    """Stop this Sprout's runs now ("" for every Sprout's): what they changed goes back at once. waiting: those in
    the line too, with their points back. How many were running."""
    with _LOCK:
        gone = [r for r in WAITING if waiting and sprout_id in ("", r.sprout["id"])]
        for run in gone:
            WAITING.remove(run)
        runs = [r for r in RUNNING if sprout_id in ("", r.sprout["id"])]
    for run in gone:
        run.settle(False)
    for run in runs:
        run.stopped.set()
    if gone:
        _moved()
    return len(runs)


def drop(run_id: str) -> bool:
    """Take one out of the line (its points go back)."""
    with _LOCK:
        run = next((r for r in WAITING if r.id == run_id), None)
        if run is None:
            return False
        WAITING.remove(run)
    run.settle(False)
    _moved()
    return True


# Hearing the triggers -----------------------------------------------------------------------------------------

def _matching(kind: str, ok: Callable[[dict[str, Any]], bool]) -> list[tuple[dict[str, Any], dict[str, Any]]]:
    """(Sprout, the When that matched) for each one that's on: a Sprout once, however many of its Whens match."""
    with _LOCK:
        out = []
        for sprout in _items():
            when = next((w for w in sprout["when"] if w["kind"] == kind and ok(w)), None) if sprout["on"] else None
            if when is not None:
                out.append((copy.deepcopy(sprout), when))
        return out


def _chain(kind: str) -> frozenset:
    chain, until = _CAUSED.get(kind, (frozenset(), 0.0))
    return chain if time.monotonic() < until else frozenset()


def fire(kind: str, ok: Callable[[dict[str, Any]], bool] = lambda _w: True, who: Who | None = None) -> int:
    """Something happened: start every Sprout waiting for it. How many."""
    found = _matching(kind, ok)
    for sprout, _when in found:
        offer(Run(sprout, kind, who or Who(), paid=kind in ("money", "gift"), chain=_chain(kind)))
    return len(found)


def _gift_name(reward: str) -> str:
    return reward.rpartition(" ×")[0].strip().lower() or reward.strip().lower()


def heard_event(event) -> None:
    """A stream event (EVENTS.listen, the window's thread)."""
    if event.test or not _items():
        return  # Simulate shows alerts; Try It is a Sprout's own
    if event.kind == "redeem":
        _redeemed(event)
        return
    from sprigcast import community

    if event.kind == "ad":
        _AD[0] = time.monotonic() + max(0, event.amount)
        fire("ad", lambda w: w["state"] == "starts")
        _pace()
        return
    if event.kind == "hype":
        fire("hype", who=Who(platform=event.platform, amount=event.amount))
        return
    if community.ignored_event(event):
        return
    who = Who(event.platform, event.user, event.user_id, event.platform, event.text, event.amount,
              event.money or event.reward or (f"{event.amount:,} bits" if event.kind == "cheer" else ""))
    here = lambda w: event.platform in w["places"]
    if event.kind == "cheer" and event.platform == "tiktok":
        fire("gift", lambda w: (not w["gift"] or w["gift"].lower() == _gift_name(event.reward))
             and event.amount >= w["least"], who)
    elif event.kind == "cheer":
        fire("money", lambda w: w["platform"] == event.platform and event.amount >= w["least"]
             and (not w["most"] or event.amount <= w["most"]), who)
    elif event.kind in ("share", "likes"):
        fire(event.kind, lambda w: event.amount >= w.get("least", 0), who)
    elif event.kind == "follow":
        fire("follow", here, who)
    elif event.kind in ("sub", "resub", "gift"):
        many = event.amount if event.kind != "sub" else 1
        fire("sub", lambda w: here(w) and w["what"] in ("any", event.kind) and many >= w["least"], who)
    elif event.kind == "raid":
        fire("raid", lambda w: here(w) and event.amount >= w["least"], who)


def _redeemed(event) -> None:
    for (sid, _platform, _reward), link in list(_LINKS.items()):
        if not link.matches(event):
            continue
        sprout = next((s for s in _items() if s["id"] == sid and s["on"]), None)
        if sprout is None:
            continue  # turned off just now: left for the streamer in Twitch's queue
        why = link.admit(event, f"sprout:{sid}")
        if why:
            continue
        who = Who(event.platform, event.user, event.user_id, event.platform, event.text, event.amount, event.reward)
        run = Run(copy.deepcopy(sprout), "reward", who, paid=link.no_refunds)
        if not link.no_refunds:
            run.refund = lambda ran, link=link: link.done(event, ran)
        offer(run)


def heard_line(message) -> bool:
    """A chat line: does it start a Sprout? (From the Chat Bot's look at new lines, the window's thread.)"""
    text = str(getattr(message, "text", "") or "").strip()
    if not text.startswith("!") or len(text) < 2:
        return _heard_word(message, text)
    word = text[1:].split()[0].lower() if text[1:].split() else ""
    found = _matching("command", lambda w: word in words_of(w) and message.platform in w["places"])
    if not found:
        return False
    from sprigcast import chat_bot

    now = time.monotonic()
    if _own_line(message, text):
        return False
    badges = set(getattr(message, "badges", ()) or ())
    mod = bool(badges & chat_bot.MODS)
    key = chat_bot.viewer_key(message)
    for sprout, when in found:
        if not chat_bot._rank_ok(when["who"], badges):
            continue
        wait = sprout["viewer_wait_s"]
        if not mod and (now - _LAST.get((sprout["id"], key), -1e9) < wait
                        or now - _LAST.get((sprout["id"], ""), -1e9) < sprout["everyone_wait_s"]):
            continue  # quiet, as the Chat Bot's own commands are
        cost = 0 if mod else int(when["cost"])
        place = chat_bot.reply_place(message)
        who = Who(message.platform, message.user, str(getattr(message, "user_id", "") or ""), place,
                  " ".join(text.split()[1:])[:300], cost, mod=mod,
                  roles=frozenset(r for r in _WHO[1:] if chat_bot._rank_ok(r, badges)))
        run = Run(sprout, "command", who)
        if cost:
            if not chat_bot.spend(key, cost):
                unit = chat_bot.load()["points"]["name"]
                _tell(who, f"!{word} costs {cost:,} {unit} (you have {chat_bot.points_of(key):,}).")
                continue
            run.refund = lambda ran, key=key, cost=cost, name=message.user: None if ran else _give_back(key, cost, name)
        offer(run)
    return True


def _own_line(message, text: str) -> bool:
    """A Sprout's own line or a bot's: it never sets one off."""
    from sprigcast import chat_bot

    now, plain = time.monotonic(), " ".join(text.split())
    return any(now - at < SAID_S and plain == said for at, said in _SAID) \
        or str(message.user).lower() in chat_bot.bot_names()


def _says(when: dict[str, Any], text: str) -> bool:
    """Is one of a Word in Chat's words (or phrases) in this line? Whole words, in any case."""
    line = " ".join(text.lower().split())
    for words in (" ".join(w.lower().split()) for w in when["words"].split(",")):
        if not words:
            continue
        if when["how"] == "exact":
            if line == words:
                return True
        elif re.search(("^" if when["how"] == "starts" else r"(?<!\w)") + re.escape(words) + r"(?!\w)", line):
            return True
    return False


def _heard_word(message, text: str) -> bool:
    found = _matching("word", lambda w: message.platform in w["places"] and _says(w, text)) if text else []
    if not found or _own_line(message, text):
        return False
    from sprigcast import chat_bot

    now = time.monotonic()
    badges = set(getattr(message, "badges", ()) or ())
    who = Who(message.platform, message.user, str(getattr(message, "user_id", "") or ""), chat_bot.reply_place(message),
              " ".join(text.split())[:300], mod=bool(badges & chat_bot.MODS),
              roles=frozenset(r for r in _WHO[1:] if chat_bot._rank_ok(r, badges)))
    for sprout, when in found:
        if chat_bot._rank_ok(when["who"], badges) and (who.mod or (
                now - _LAST.get((sprout["id"], who.key), -1e9) >= sprout["viewer_wait_s"]
                and now - _LAST.get((sprout["id"], ""), -1e9) >= sprout["everyone_wait_s"])):
            offer(Run(sprout, "word", who))
    return True


def _give_back(key: str, cost: int, name: str) -> None:
    from sprigcast import chat_bot

    chat_bot.refund(key, cost, name)


def first_chat(message) -> None:
    """A viewer's first line ever (chat_bot._first_time)."""
    from sprigcast import chat_bot

    fire("first", lambda w: message.platform in w["places"],
         Who(message.platform, message.user, str(getattr(message, "user_id", "") or ""),
             chat_bot.reply_place(message), message.text))


def clip_made() -> None:
    fire("clip")


# The look at the stream ---------------------------------------------------------------------------------------

_AD = [0.0]  # when the ad break playing ends
_SEEN: dict[str, Any] = {"live": None, "places": set(), "blooms": None, "record": None, "rewards": -1e9, "told": 0}
_EVERY: dict[str, tuple[int, float]] = {}  # Sprout id -> (its minutes, when it goes next)
_TIMER: list = [None]
_OPENED = [False]  # SprigCast just opened: said at the first look
_CLOCK: list = [None]  # when the time of day was looked at last
_SAPS: dict[str, str] = {}  # "apex.rp" -> what it said last
_SAPS_AT = [-1e9]
_PROGRAMS: list = [None]  # sprout_pc.Programs, while a Sprout waits for one


def _clock_look(live: bool) -> None:
    """The times of day since the last look. After a long sleep of the PC, the ones it slept through are left out."""
    import datetime

    now, last = datetime.datetime.now(), _CLOCK[0]  # noqa: DTZ005 (the clock on the wall)
    _CLOCK[0] = now
    if last is None or not datetime.timedelta(0) < now - last < datetime.timedelta(minutes=10):
        return

    def due(when: dict[str, Any]) -> bool:
        hour, minute = (int(x) for x in when["time"].split(":"))
        return (live or not when["live_only"]) and any(
            last < at <= now and _DAYS[at.weekday()] in when["days"]
            for at in (day.replace(hour=hour, minute=minute, second=0, microsecond=0) for day in {last, now}))

    fire("clock", due)


def _sap_look(now: float) -> None:
    """The Saps a Sprout waits for: read on a helper thread, each compared with what it said last."""
    from sprigcast.core import workers

    if now - _SAPS_AT[0] < SAP_S:
        return
    _SAPS_AT[0] = now
    with _LOCK:
        wanted = {w["sap"] for s in _items() if s["on"] for w in s["when"] if w["kind"] == "sap" and w["sap"]}
    for gone in set(_SAPS) - wanted:
        _SAPS.pop(gone, None)

    def read() -> None:
        from sprigcast import chat_sap

        for name in sorted(wanted):
            new = chat_sap.fill("{sap:" + name + "|}", lambda link: link)
            if new:
                _on_window(lambda name=name, new=new: _sap_said(name, new))

    if wanted:
        workers.run(read, name="sprout-saps")


def _sap_said(name: str, new: str) -> None:
    old = _SAPS.get(name)
    _SAPS[name] = new
    if old is not None and old != new:  # (the first look only learns what it is)
        fire("sap", lambda w: w["sap"] == name and _went(w, old, new), Who(what=new, text=new))


def _program_moved(what: str, name: str) -> None:
    from sprigcast.sprout_pc import plain_name

    fire("program", lambda w: w["state"] == what and plain_name(w["program"]) == name, Who(what=name))


def tick(now: float | None = None) -> None:
    """Goes live, blooms, recording, ads, every few minutes, and the line. The window's thread."""
    from sprigcast import chat_extras
    from sprigcast.plugin_hooks import live_for_viewers, output_since

    now = time.monotonic() if now is None else now
    if _OPENED[0]:
        _OPENED[0] = False
        fire("opens")
    if _AD[0] and now >= _AD[0]:
        _AD[0] = 0.0
        fire("ad", lambda w: w["state"] == "ends")
    since = live_for_viewers()  # a Test Only stream isn't live for viewers
    places = chat_extras.live_places() if since is not None else set()
    here = set(PLACES) if places is None else places  # not known yet: every place
    if since is not None and since != _SEEN["live"] and here:
        _SEEN.update(live=since, places=set(here))
        sprout_values.stream_began()
        _EVERY.clear()
        fire("live", lambda w: bool(here & set(w["places"])))
    elif since is None and _SEEN["live"] is not None:
        were = _SEEN["places"]
        _SEEN.update(live=None, places=set())
        sprout_values.stream_ended()
        fire("offline", lambda w: bool(were & set(w["places"])))
    elif since is not None:
        new = here - _SEEN["places"]
        if new:  # a place that came on later: only for the Sprouts that hadn't one yet
            before, _SEEN["places"] = _SEEN["places"], _SEEN["places"] | here
            fire("live", lambda w: bool(new & set(w["places"])) and not before & set(w["places"]))
    record = output_since("record") is not None
    if _SEEN["record"] is not None and record != _SEEN["record"]:
        fire("record", lambda w: w["state"] == ("starts" if record else "stops"))
    _SEEN["record"] = record
    if wants("bloom"):
        blooms = chat_extras.blooms_on_air()
        if _SEEN["blooms"] is not None and blooms:
            new = {x for bloom in blooms if bloom not in _SEEN["blooms"] for x in bloom}
            if new:
                fire("bloom", lambda w: not w["bloom"] or w["bloom"] in new)
        _SEEN["blooms"] = blooms or _SEEN["blooms"]
    else:
        _SEEN["blooms"] = None
    if _SEEN["live"] is not None:
        timed = _matching("every", lambda _w: True)
        for gone in set(_EVERY) - {sprout["id"] for sprout, _when in timed}:
            del _EVERY[gone]  # turned off: on again, it waits its whole time first
        for sprout, when in timed:
            minutes, due = _EVERY.get(sprout["id"], (0, 0.0))
            if minutes != when["minutes"]:  # new, or its time was changed: counted from now
                _EVERY[sprout["id"]] = (when["minutes"], now + when["minutes"] * 60)
            elif now >= due:
                _EVERY[sprout["id"]] = (minutes, now + minutes * 60)
                offer(Run(sprout, "every"))
    if wants("clock"):
        _clock_look(since is not None)
    else:
        _CLOCK[0] = None
    if wants("sap"):
        _sap_look(now)
    elif _SAPS:
        _SAPS.clear()
    sprout_history.save()
    if wants("program"):
        if _PROGRAMS[0] is None:
            from sprigcast.sprout_pc import Programs

            _PROGRAMS[0] = Programs()
        _PROGRAMS[0].look(now, _program_moved)
    else:
        _PROGRAMS[0] = None
    if now - _SEEN["rewards"] >= REWARDS_EVERY_S:
        _SEEN["rewards"] = now
        _show_rewards()
    _next()
    if version != _SEEN["told"]:
        _SEEN["told"] = version
        _tell_apps()
    _pace()


def _safe_tick() -> None:
    try:
        tick()
    except Exception:
        log.info("sprouts: a look failed", exc_info=True)


def _pace() -> None:
    """How often to look: four times a second while something runs or a bloom is watched, else once, and never with
    no Sprout on."""
    timer = _TIMER[0]
    if timer is None:
        return
    busy = bool(RUNNING or WAITING) or any(wants(k) for k in _WATCHED)
    if not busy and not _AD[0] and not any(s["on"] for s in _items()):
        if version == _SEEN["told"]:
            timer.stop()
        return
    if not timer.isActive() or timer.interval() != (FAST_MS if busy else TICK_MS):
        timer.start(FAST_MS if busy else TICK_MS)


def _links() -> None:
    """One reward link for each reward a Sprout waits for (sprout_rewards), made and forgotten as they change."""
    from sprigcast.sprout_rewards import RewardLink

    wanted = {(s["id"], w["platform"], w["reward"]) for s in _items() for w in s["when"]
              if w["kind"] == "reward" and w["reward"]}
    for key in [k for k in _LINKS if k not in wanted]:
        _LINKS.pop(key).forget()
    for sid, platform, reward in sorted(wanted):
        if (sid, platform, reward) in _LINKS:
            _LINKS[(sid, platform, reward)].catch_up()  # (Twitch's list read since: the pick can take now)
        else:
            link = RewardLink(f"{sid}:{reward}", platform)
            if link.pick(reward):
                link.forget()  # not one of SprigCast's: the picker says why
            else:
                _LINKS[(sid, platform, reward)] = link


def _show_rewards() -> None:
    """A Sprout's reward shows while the Sprout is on (one that two share: while either is)."""
    on = {(w["platform"], w["reward"]) for s in _items() if s["on"] for w in s["when"] if w["kind"] == "reward"}
    for (_sid, platform, reward), link in _LINKS.items():
        link.catch_up()
        link.set_on((platform, reward) in on)


def _tell_apps() -> None:
    from sprigcast import community
    from sprigcast.control.native import send_event

    try:
        api = community.window_api()
        if api is not None:
            send_event(api, "sprouts.changed", {})
    except Exception:
        log.debug("sprouts: apps weren't told", exc_info=True)


def _changed() -> None:
    """The Sprouts changed: listen for what they wait for, and for nothing else."""
    from sprigcast import chat_bot
    from sprigcast.events import EVENTS

    _links()
    _SEEN["rewards"] = -1e9
    EVENTS.want("sprouts", any(wants(k) for k in _EVENT_WHENS))
    chat_bot._chat_wanted_changed()
    _moved()
    _pace()


def start() -> None:
    """The main window, once its garden is loaded."""
    from sprigcast.events import EVENTS
    from sprigcast.plugin_hooks import register_hotkeys

    EVENTS.listen(heard_event)
    register_hotkeys(hotkeys, _hotkey)
    _OPENED[0] = True
    if _TIMER[0] is None:
        from PySide6.QtCore import QCoreApplication, QTimer

        timer = QTimer()
        timer.timeout.connect(_safe_tick)
        _TIMER[0] = timer
        app = QCoreApplication.instance()
        if app is not None:
            app.aboutToQuit.connect(_CLOSING.set)
            app.aboutToQuit.connect(lambda: sprout_history.save(now=True))
    put_back_leftovers()
    _changed()


def reset() -> None:
    """Forget everything in memory (tests)."""
    stop()
    for link in _LINKS.values():
        link.forget()
    for kept in (_DATA, _LINKS, _LAST, _CAUSED, _EVERY, HELD, WAITING, RUNNING, _SAID, RESULTS, _VALUES, _THEIRS, sprout_values.MADE, _SIGNALS, _SAPS):
        kept.clear()
    sprout_history.reset()
    _SAPS_AT[0] = -1e9
    _OPENED[0], _CLOCK[0], _PROGRAMS[0] = False, None, None
    _VALUES_READ[0] = False
    _AD[0] = 0.0
    _SEEN.update(live=None, places=set(), blooms=None, record=None, rewards=-1e9, told=0)
