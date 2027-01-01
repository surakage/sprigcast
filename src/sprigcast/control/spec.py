"""The SprigCast API described for programs: protocol.json, and the reference page made from it.

Every action already says what it does and lists its fields in words (@action in native.py). This module adds
what a program needs to call them without guessing: each field's type, whether it's needed, its default, its
range or the words it takes; every event with its group and fields; every error code, error reason and close
code. protocol() puts it all in one JSON object: SprigCast answers it as app.protocol and at /api/protocol.json,
and docs/api/protocol.json and docs/api/reference.md are written from it (python -m sprigcast.control.spec).

The keys in the description itself are camelCase, the style the API is settling on (2026-11-27). The fields it
describes keep the spelling they have today.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from typing import Any

from sprigcast.core.scene import ALIGNS, MOVE_EASINGS, MOVE_UNMATCHED, TRANSITION_KINDS

SHAPES = ("both", "horizontal", "vertical")

# Each field name's type wherever it's used. "ref" is text naming something by its name or its id.
FIELD_TYPES: dict[str, dict[str, Any]] = {
    **{name: {"type": "string", "accepts": "name or id"} for name in (
        "bloom", "sprig", "source", "item", "sound", "media", "filter", "in")},
    **{name: {"type": "string", "accepts": "name"} for name in ("garden", "path", "copy")},
    "room": {"type": "string", "accepts": "a YouTube video id (chat.received's room)"},
    "place": {"type": "string", "accepts": "id, name or service"},
    "hotkey": {"type": "string", "accepts": "hotkey action id"},
    "audio": {"type": "string", "values": ["stream", "vod"]},
    "queue": {"type": "string", "accepts": "queue name"},
    "face": {"type": "string", "accepts": "a Critter Faces filter (faces.wear)"},
    "name": {"type": "string"},
    "banId": {"type": "string", "accepts": "chat.ban's banId (YouTube)"},
    "answer": {"type": "string", "accepts": "what a viewer typed (Canopy Quiz)"},
    "column": {"type": "integer", "accepts": "1 = the first column"},
    "row": {"type": "integer", "accepts": "1 = the cheapest tile"},
    "lines": {"type": "array", "items": "string"},
    "all": {"type": "boolean"},
    "code": {"type": "string"},
    "battery": {"type": "object"},
    "maxSide": {"type": "integer"},
    "label": {"type": "string"},
    "picture": {"type": "string", "accepts": "c:<critter> or my:<your picture>"},
    "top": {"type": "string"},
    "bottom": {"type": "string"},
    "args": {"type": "string"},
    "slow": {"type": "integer"},
    "followersOnly": {"type": "integer"},
    "subsOnly": {"type": "boolean"},
    "emoteOnly": {"type": "boolean"},
    "shield": {"type": "boolean"},
    "onShow": {"type": "object"},
    "onHide": {"type": "object"},
    "kind": {"type": "string"},
    "state": {"type": ["string", "null"]},
    "expression": {"type": "string"},
    "how": {"type": "string", "values": ["pixelate", "blackout"]},
    "direction": {"type": "string"},
    "style": {"type": "string", "values": ["bars", "wave", "circle", "line"]},
    "color": {"type": "string"},
    "peak_color": {"type": "string"},
    "shape": {"type": "string", "values": list(SHAPES), "default": "both"},
    "to": {"type": "string", "values": ["top", "bottom", "up", "down"]},
    "horizontal": {"type": "string"},
    "into": {"type": "string"},
    "bounds": {"type": "string", "values": ["off", "fit", "fill", "stretch"]},
    "align": {"type": "string", "values": list(ALIGNS)},
    "bounds_align": {"type": "string", "values": list(ALIGNS)},
    "easing": {"type": "string", "values": list(MOVE_EASINGS)},
    "unmatched": {"type": "string", "values": list(MOVE_UNMATCHED)},
    **{name: {"type": "number"} for name in (
        "balance", "change", "db", "degrees", "dx", "dy", "rotation", "scale", "scale_x", "scale_y", "seconds",
        "x", "y", "bounds_width", "bounds_height", "speed", "sensitivity", "minutes")},
    **{name: {"type": "integer"} for name in (
        "bitrateKbps", "index", "ms", "width", "amount", "count", "size", "turns")},
    **{name: {"type": "boolean"} for name in (
        "bandwidth_test", "enhanced", "flat", "force", "locked", "muted", "on", "overlaps", "save", "visible")},
    "enhancedMaxKbps": {"type": "integer", "minimum": 0, "maximum": 100000},
    "enhancedMaxTracks": {"type": "integer", "minimum": 0, "maximum": 5},
    "data": {"type": "boolean"},
    "crop": {"type": "object", "keys": ["left", "top", "right", "bottom"]},
    "settings": {"type": "object"},
    "places": {"type": "array", "items": "string"},
    # Store plugins' fields.
    "back": {"type": "boolean"},
    "number": {"type": "integer"},
    "messages": {"type": ["array", "string"], "items": "string"},
    **{name: {"type": "string"} for name in ("outfit", "text", "user", "title", "prompt", "message", "command",
                                             "timer", "folder")},
    "reaction": {"type": "string", "values": ["hop", "sparkle", "shake"]},
    "viewers": {"type": "integer"},
    "emote": {"type": "string", "accepts": "https picture link"},
    "critter": {"type": "string", "accepts": "name or number"},
    # The Events reader, Alerts, Rewards, Chat bot and Polls (names agreed 2026-12-05, before they're built).
    "platform": {"type": "string"},
    **{name: {"type": "string", "accepts": "name or id"} for name in ("reward", "outcome")},
    **{name: {"type": "string", "accepts": "id"} for name in ("rewardId", "outcomeId", "redemption", "userId")},
    **{name: {"type": "integer"} for name in ("cost", "cooldownSeconds", "maxPerStream", "maxPerViewer",
                                              "pointsPerVote")},
    **{name: {"type": "boolean"} for name in ("needsInput", "skipQueue", "liveOnly", "paused", "show", "added")},
    "choices": {"type": "array", "items": "string"},
    "outcomes": {"type": "array", "items": "string"},
    "as": {"type": "string", "values": ["me", "bot"], "default": "me"},
    "goal": {"type": "integer", "values": [1, 2, 3], "default": 1},  # Goal tracker: which goal
    **{name: {"type": "boolean"} for name in ("knownBots", "ownAccount")},  # the Ignore List
    "link": {"type": "string", "accepts": "YouTube video link"},  # Video Requests
    "entry": {"type": "string", "accepts": "request id (from vr.list)"},
    "names": {"type": "array", "items": "object", "keys": ["name", "place"]},
    "target": {"type": "integer"},
    # Stream details (details.get / details.set / details.categories)
    "categoryId": {"type": "string", "accepts": "id (details.categories), \"\" for none"},
    "tags": {"type": "array", "items": "string"},
    "description": {"type": "string"},
    "privacy": {"type": "string", "values": ["public", "unlisted", "private"]},
    "latency": {"type": "string", "values": ["normal", "low", "ultraLow"]},
    "videoCategoryId": {"type": "string", "accepts": "id (details.get videoCategories)"},
    "query": {"type": "string"},
    "type": {"type": "string", "accepts": "a sound type's name (sounds.list soundTypes); Browser means Web Pages"},
    "tracks": {"type": "array", "items": "integer"},
    "list": {"type": "string", "values": ["bot_phrases", "bot_sales", "words", "sites"]},
    "ban": {"type": "string", "accepts": "ban id (automod.bans)"},
    # Twitch's own moderation (moderation.*)
    "held": {"type": "string", "accepts": "held line id (moderation.needs)"},
    "allow": {"type": "boolean"},
    "request": {"type": "string", "accepts": "unban request id (moderation.needs)"},
    "approve": {"type": "boolean"},
    "note": {"type": "string"},
    "special": {"type": "string", "accepts": "an Acorn Toss special's id (acorns.special)"},
    "reason": {"type": "string"},
    "status": {"type": "string", "values": ["monitored", "restricted", "none"]},
    "settle": {"type": "string", "values": ["lock", "resolve", "cancel"]},
    "sayInChat": {"type": "boolean"},
    "shopItems": {"type": "array", "items": "object"},
    "waitingId": {"type": "integer"},
    "yes": {"type": "boolean"},
    # App Split (audioSplit.*) and Leaf Record (leafRecord.*)
    "channel": {"type": "string", "values": ["Music", "SFX", "TTS", "Voice"]},
    "app": {"type": "string", "accepts": "the app's name, e.g. Spotify.exe"},
    "streamDb": {"type": "number"},
    "headphoneDb": {"type": "number"},
    "leaf": {"type": "string", "accepts": "name or id"},
    # Build's faster setup (bloom.quickLayout, sprig.addToBlooms...) and the Chat Bot's Saps
    "layout": {"type": "string", "values": ["camCorner", "gameCam", "justChatting"]},
    "blooms": {"type": "array", "items": "string"},
    "sprout": {"type": "string", "accepts": "name or id"},
    "viewer": {"type": "string"},
    "sap": {"type": "string", "accepts": "a Sap's name (chatbot.saps)"},
    "field": {"type": "string"},
    "raiseBy": {"type": "integer", "minimum": 0},
    "who": {"type": "string", "values": ["everyone", "subscribers", "vips", "moderators"]},
    "draw": {"type": "boolean"},
    "track": {"type": "boolean"},
    "checkNow": {"type": "boolean"},
    "forget": {"type": "string", "accepts": "a viewer id from unfollows, or all"},
    # Groups (group.make / group.ungroup; group.* names the sprig.* actions)
    "group": {"type": "string", "accepts": "name or id"},
    "items": {"type": "array", "items": "string"},
}

# Event fields' types, where the field isn't one actions take too (FIELD_TYPES covers those).
EVENT_FIELD_TYPES: dict[str, Any] = {
    **{name: "string" for name in (
        "album", "app", "artist", "bloomId", "effect", "file", "id", "itemId", "login", "mode", "monitor", "reason",
        "service", "sourceId", "sprigId", "step", "text", "title", "was", "from", "at", "event", "raid", "raidLogin",
        "list", "during", "userLogin", "tier", "currency", "amountText", "giftName", "messageId", "redemptionId",
        "status", "choice", "choiceId", "winner", "args", "user_id", "reward_id", "tier", "money", "ref", "picture", "room",
        "kind", "color", "code", "model")},
    **{name: "number" for name in (
        "time", "volumeDb", "duration", "length", "position", "breakLeft", "nextBreakIn", "endIn", "amount")},
    **{name: "integer" for name in (
        "reconnects", "months", "streakMonths", "totalGifted", "level", "progress", "goal", "total", "votes",
        "secondsLeft", "redeemedThisStream", "redeemedTotal", "queued", "behindMs", "soundBehindMs", "skipped")},
    "events": "array",
    **{name: "boolean" for name in (
        "applied", "done", "dropped", "loop", "onAir", "onBreak", "paused", "playing", "restart", "running", "removed",
        "test", "gifted", "firstTime", "mine", "vodSafe", "action", "notice", "usb", "musicMode")},
    **{name: "array" for name in (
        "blooms", "items", "files", "gardens", "paths", "plugins", "sources", "changes", "added", "renamed",
        "badges", "rewards", "goals", "parts", "badgeInfo")},
    **{name: "object" for name in ("levels",)},
    "first": "boolean",
    "until": ["number", "null"],
    "timersPaused": "boolean",
    "automod": "boolean",
    "games": "boolean",
    "what": "array",
    "count": "integer",  # moderation.needs
    "totals": "array", "byPlace": "object", "open": "boolean", "winners": "array", "state": "string",  # poll.changed
}


def event_field_type(name: str) -> Any:
    """An event field's type: EVENT_FIELD_TYPES, else what actions say for the same field, else "any"."""
    if name in EVENT_FIELD_TYPES:
        return EVENT_FIELD_TYPES[name]
    known = FIELD_TYPES.get(name) or FIELD_TYPES.get(_snake(name))
    return known["type"] if known else "any"


def _snake(name: str) -> str:
    return re.sub(r"([A-Z])", lambda m: "_" + m.group(1).lower(), name)

# Where one action uses a field name differently from the rest.
ACTION_FIELD_TYPES: dict[tuple[str, str], dict[str, Any]] = {
    ("sprouts.stop", "waiting"): {"type": "boolean"},
    ("sprouts.run", "values"): {"type": "object"},
    ("sprouts.signal", "words"): {"type": "string"},
    ("sprouts.setValue", "words"): {"type": "string"},
    ("twitch.pin", "id"): {"type": "string", "accepts": "a Twitch chat line's id (chat.recent)"},
    ("twitch.unpin", "id"): {"type": "string", "accepts": "the pinned line's id"},
    ("pondcast.book", "what"): {"type": "string", "accepts": "a type of fish or a fish's name"},
    ("tiervote.start", "list"): {"type": "string", "accepts": "a list's topic, or its number"},
    ("tiervote.pick", "tier"): {"type": "string", "values": ["S", "A", "B", "C", "D", "F"]},
    ("tiervote.move", "item"): {"type": "string", "accepts": "one item's name"},
    ("tiervote.move", "tier"): {"type": "string", "accepts": "S, A, B, C, D or F; left out, the item goes back to the tray"},
    ("tiervote.move", "at"): {"type": "integer", "accepts": "its place in the tier, counted from 0; the end when left out"},
    ("tiervote.ask", "topic"): {"type": "string", "accepts": "what the ideas are for"},
    ("tiervote.approve", "item"): {"type": "string", "accepts": "one idea's words; every idea when left out"},
    ("crittercatch.keepers", "search"): {"type": "string"},
    ("crittercatch.keepers", "offset"): {"type": "integer", "minimum": 0},
    ("crittercatch.keepers", "limit"): {"type": "integer", "minimum": 1, "maximum": 50, "default": 50},
    ("crittercatch.keepers", "sort"): {"type": "string", "values": ["caught", "month", "name"], "default": "caught"},
    ("crittercatch.keeper", "keeperId"): {"type": "string"},
    ("crittercatch.critter", "num"): {"type": "integer", "minimum": 1, "maximum": 151},
    ("crittercatch.picture", "num"): {"type": "integer", "minimum": 1, "maximum": 151},
    ("crittercatch.picture", "glimmer"): {"type": "boolean"},
    ("chatbot.quotes", "search"): {"type": "string", "accepts": "words, or #n for one quote"},
    ("chatbot.quotes", "offset"): {"type": "integer", "minimum": 0},
    ("chatbot.quotes", "limit"): {"type": "integer", "minimum": 1, "maximum": 200, "default": 50},
    ("chatbot.quotes", "add"): {"type": "string", "accepts": "a new quote's words"},
    ("chatbot.quotes", "number"): {"type": "integer", "accepts": "the quote to change or delete"},
    ("chatbot.quotes", "text"): {"type": "string", "accepts": "its new words"},
    ("chatbot.quotes", "game"): {"type": "string"},
    ("points.top", "period"): {"type": "string", "values": ["month", "all", "points"], "default": "month"},
    ("points.top", "count"): {"type": "integer", "minimum": 1, "maximum": 50, "default": 10},
    ("giveaway.open", "cost"): {"type": "integer", "minimum": 0, "maximum": 1000000},
    ("giveaway.open", "most"): {"type": "integer", "minimum": 1, "maximum": 1000},
    ("giveaway.end", "refund"): {"type": "boolean", "default": False},
    ("bet.open", "choices"): {"type": "array", "items": "string", "minItems": 2, "maxItems": 5},
    ("bet.settle", "choice"): {"type": "integer", "minimum": 1, "maximum": 5},
    ("points.bigWins", "count"): {"type": "integer", "minimum": 1, "maximum": 10, "default": 10},
    ("points.games", "game"): {"type": "string", "values": ["roulette", "slots", "coinflip", "duel", "pot"]},
    ("points.get", "platform"): {"type": "string", "values": ["twitch", "youtube", "kick", "tiktok"]},
    ("points.give", "platform"): {"type": "string", "values": ["twitch", "youtube", "kick", "tiktok"]},
    ("chatbot.quotes", "delete"): {"type": "boolean"},
    ("app.broadcast", "data"): {"type": "object"},
    **{(name, "id"): {"type": "string", "accepts": "chat line id (chat.received)"} for name in ("chat.delete", "chat.pin")},
    ("sound.monitor", "mode"): {"type": "string", "values": ["off", "on", "only"]},
    ("audioSplit.setChannel", "mode"): {"type": "string", "values": ["stream", "me", "both"]},
    ("bloom.startFromCanvas", "shape"): {"type": "string", "values": ["horizontal", "vertical"]},
    ("transition.set", "kind"): {"type": "string", "values": list(TRANSITION_KINDS)},
    ("hang.start", "how"): {"type": "string", "values": ["sideways", "upside_down", "both"]},
    ("hang.toggle", "how"): {"type": "string", "values": ["sideways", "upside_down", "both"]},
    ("hide.toggle", "how"): {"type": "string", "values": ["pixelate", "blackout"], "default": "pixelate"},
    ("bloom.new", "shape"): {"type": "string", "values": list(SHAPES), "default": "both"},
    ("walkers.royale", "entry"): {"type": "integer"},  # points, not Video Requests' request id
    ("walkers.teams", "entry"): {"type": "integer"},
    ("walkers.tourney", "entry"): {"type": "integer"},
    ("media.set", "plays"): {"type": "string", "values": ["bloom", "hand", "open"]},
    ("media.set", "backOnAir"): {"type": "string", "values": ["restart", "resume"]},
    **{("media.set", f): {"type": "number"} for f in ("fadeIn", "fadeOut", "crossfade")},
    ("media.set", "loopList"): {"type": "boolean"},
    ("look.flash", "soft"): {"type": "boolean", "default": True},
    ("voice.set", "voice"): {"type": "string"},
    ("voice.set", "seconds"): {"type": "number", "default": 30},
    ("voice.set", "by"): {"type": "string"},
    ("look.shake", "strength"): {"type": "string", "values": ["light", "medium", "strong"], "default": "medium"},
    ("look.tint", "strength"): {"type": "integer", "default": 100},
    ("look.stop", "look"): {"type": "string", "values": ["flash", "shake", "blur", "tint"]},
    ("memes.show", "mood"): {"type": "string", "values": ["random", "shocked", "angry", "crying", "dizzy", "hyped",
                                                    "love", "sleepy", "confused", "dancing", "nervous"]},
    ("memes.show", "look"): {"type": "string", "values": ["classic", "bubble", "polaroid"]},

}

_RANGE = re.compile(r"(-?\d+(?:\.\d+)?) to (-?\d+(?:\.\d+)?)")


def field_spec(action: str, name: str, words: str) -> dict[str, Any]:
    """One field of an action, from the words @action gives it ("?" first: optional) and FIELD_TYPES."""
    required = not words.startswith("?")
    about = words.lstrip("?").strip()
    spec: dict[str, Any] = {"name": name, "required": required, "about": about}
    if "_" in name:  # also answers to its camelCase spelling (scale_x: scaleX)
        head, *rest = name.split("_")
        spec["camelCase"] = head + "".join(word.title() for word in rest)
    known = ACTION_FIELD_TYPES.get((action, name)) or FIELD_TYPES.get(name)
    spec.update(known or {"type": "any"})
    if spec["type"] in ("number", "integer"):
        found = _RANGE.search(about)
        if found:
            low, high = (float(v) for v in found.groups())
            spec["min"], spec["max"] = (int(low), int(high)) if spec["type"] == "integer" else (low, high)
    if spec["type"] == "boolean" and "default" not in spec:
        if re.search(r"\btrue \(default\)", about):
            spec["default"] = True
        elif re.search(r"\bfalse \(default\)", about):
            spec["default"] = False
    if required:
        spec.pop("default", None)
    return spec


def action_group(name: str) -> str:
    """The noun an action belongs to: blooms.list -> bloom, plugins.list -> app."""
    head = name.split(".", 1)[0]
    if head in ("plugins", "viewers"):
        return {"plugins": "app", "viewers": "viewers"}[head]
    return head[:-1] if head.endswith("s") else head


# Every stream event (alert.*) carries these; under API 1 user_id and reward_id come as userId and rewardId.
_ALERT_FIELDS = ["platform", "kind", "user", "user_id", "amount", "text", "reward", "reward_id", "tier", "money",
                 "test", "id", "ref", "picture"]

# Every event SprigCast sends: name -> group and the fields it carries. A plugin's events are in group "plugin".
EVENTS: dict[str, dict[str, Any]] = {
    "app.closing": {"group": None, "about": "SprigCast is closing or turning its API off; every app gets it. "
                    "The connection closes next: look again in a second or two, it's often a restart.",
                    "fields": []},
    "bloom.shown": {"group": "bloom", "about": "A bloom went on air.", "fields": ["bloom", "bloomId", "shape"]},
    "blooms.changed": {"group": "bloom", "about": "Blooms were added, removed or renamed.", "fields": ["blooms"]},
    "item.changed": {"group": "item", "about": "Something in a bloom or sprig was shown or hidden.",
                     "fields": ["bloom", "sprig", "shape", "item", "itemId", "visible", "blooms"]},
    "items.changed": {"group": "item", "about": "Something was added to or taken out of a bloom or sprig.",
                      "fields": ["bloom", "sprig", "shape", "items"]},
    "item.moved": {"group": "item", "about": "Something was moved, sized, cropped or turned, by hand or by an app.",
                   "fields": ["bloom", "sprig", "shape", "item", "itemId", "x", "y", "scale_x", "scale_y", "rotation",
                              "align", "crop", "bounds"]},
    "sprig.state": {"group": "sprig", "about": "A sprig switched Live state.", "fields": ["sprig", "sprigId", "state"]},
    "sound.changed": {"group": "sound", "about": "A sound's mute, volume, balance, monitor (off, on, only) or "
                      "VOD-safe mix changed.",
                      "fields": ["id", "name", "muted", "volumeDb", "balance", "monitor", "vodSafe", "musicMode",
                                 "type"]},
    "sound.ducking": {"group": "sound", "about": "Ducking (lower everything else while your mic talks) was turned "
                      "on or off.", "fields": ["on"]},
    "filter.changed": {"group": "filter", "about": "A filter was added, switched or changed.",
                       "fields": ["source", "id", "name", "kind", "on", "settings", "added"]},
    "filter.removed": {"group": "filter", "about": "A filter was removed.", "fields": ["source", "id", "name"]},
    "effect.ended": {"group": "filter", "about": "A timed effect (Hide it, Barrel Roll, Freeze) ended.",
                     "fields": ["source", "sourceId", "effect", "reason"]},
    "source.changed": {"group": "source", "about": "A source's settings changed.",
                       "fields": ["source", "sourceId", "settings"]},
    "sources.changed": {"group": "source", "about": "Sources were added, removed or renamed.",
                        "fields": ["sources", "added", "removed", "renamed"]},
    "stream.changed": {"group": "output", "about": "The stream started or ended.", "fields": ["on"]},
    "record.changed": {"group": "output", "about": "Recording started or stopped.", "fields": ["on"]},
    "record.paused": {"group": "output", "about": "The recording was paused or carried on.", "fields": ["paused"]},
    "clips.changed": {"group": "output", "about": "Clips were made ready or stopped.", "fields": ["on"]},
    "clip.saved": {"group": "output", "about": "A clip's files are written.", "fields": ["files"]},
    "record.saved": {"group": "output", "about": ("A stopped recording's files are closed and finished, under their "
                                                  "last names (with Save as MP4 on, the .mp4s)."),
                     "fields": ["files"]},
    "optimize.finished": {"group": "output", "about": "Optimize for this PC closed: applied says if anything was, "
                          "changes names each change, restart says the canvas waits for the next start.",
                          "fields": ["applied", "changes", "restart"]},
    "camera.changed": {"group": "output", "about": "SprigCast Camera was turned on or off.", "fields": ["on"]},
    "place.changed": {"group": "output", "about": "One place started, dropped, is trying again, came back or stopped.",
                      "fields": ["place", "name", "service", "shape", "state", "was", "reconnects", "dropped"]},
    "transition.changed": {"group": "transition", "about": "The usual transition changed.", "fields": ["kind", "ms"]},
    "media.changed": {"group": "media", "about": "A video or sound file played, paused, stopped or ended.",
                      "fields": ["media", "id", "file", "loop", "state", "position", "duration"]},
    "garden.changed": {"group": "garden", "about": "Another garden is in use.", "fields": ["garden"]},
    "gardens.changed": {"group": "garden", "about": "Gardens were added, removed or renamed.", "fields": ["gardens"]},
    "path.changed": {"group": "path", "about": "Another path is in use.", "fields": ["path"]},
    "paths.changed": {"group": "path", "about": "Paths were added, removed or renamed.", "fields": ["paths"]},
    "custom": {"group": "custom", "about": "Sent by another app with app.broadcast.", "fields": ["data"]},
    "plugins.changed": {"group": "plugin", "about": "A plugin was added or removed.",
                        "fields": ["plugins", "added", "removed"]},
    "meters": {"group": "meters", "about": "Sound levels, about 15 a second; only when asked for by name.",
               "fields": ["levels"]},
    # Stream events from Twitch, Kick, YouTube and TikTok through TikFinity (group "alert"; events.test sends made-up ones with test true).
    **{f"alert.{kind}": {"group": "alert", "about": about, "fields": _ALERT_FIELDS} for kind, about in (
        ("follow", "Someone followed."), ("sub", "Someone subscribed (tier says which; YouTube: a new member)."),
        ("resub", "Someone subscribed again; amount is their months in all, text their message."),
        ("gift", "Someone gifted subs; amount says how many (user empty: anonymous)."),
        ("cheer", "Someone cheered: Twitch bits (amount), a YouTube Super Chat, Kick's Kicks or a TikTok gift "
                  "(money says what was paid, as the platform shows it; TikTok: coins in amount, the gift in reward)."),
        ("raid", "Someone raided in; amount is how many viewers came."),
        ("redeem", "A viewer redeemed a channel point reward: reward, reward_id, amount (points), text (what they "
                   "typed); ref is the redemption's id."),
        ("share", "Someone shared your TikTok LIVE (once a viewer a session)."),
        ("likes", "Your TikTok LIVE reached a like milestone; amount is the likes so far, user who reached it."),
        ("online", "The channel went live on that platform."), ("offline", "The channel went offline there."),
        ("ad", "An ad break started on Twitch; amount is its seconds."),
        ("hype", "A Hype Train started on Twitch; amount is its level."))},
    # Chat lines (group "chat": high volume, only for apps that ask for it by name).
    "chat.received": {"group": "chat", "about": "A chat line from Twitch, YouTube, Kick or TikTok, as the Chat panel shows it "
                      "(parts: the words in order, {text} or an emote picture {emote, url, w, h}, w and h at 28 tall). "
                      "badgeInfo: {id, title, url} for each badge (url empty for now; badges keeps the plain names). "
                      "first: their first line in this channel (Twitch). notice: an event the platform announced "
                      "(sub, raid); kind and amountText say which. time: "
                      "when it came, in seconds since 1970. room: on YouTube, the live video it was written in "
                      "(a channel live twice, horizontal and vertical, has a chat for each; empty elsewhere). who: "
                      "you, bot (yours or a well-known one), listed (on your Ignore List) or viewer.",
                      "fields": ["platform", "id", "user", "userId", "text", "color", "badges", "action", "notice",
                                 "kind", "amountText", "time", "first", "parts", "badgeInfo", "room", "who"]},
    "chat.deleted": {"group": "chat", "about": "A moderator deleted one line.", "fields": ["platform", "id"]},
    "chat.cleared": {"group": "chat", "about": "A chatter's lines were removed (a timeout or ban), or the whole chat "
                     "when userId is empty.", "fields": ["platform", "userId"]},
    "chat.batch": {"group": "chat", "about": "A phone linked from away from home gets every chat event in these, never one "
                   "by one: events is the events in order, each just as it would have come alone; skipped is how "
                   "many older lines a flood left out. At most one about every 1.5 seconds.",
                   "fields": ["events", "skipped"]},
    "chat.status": {"group": "chat", "about": "How reading chat is going changed: places has {platform, state, why?} "
                    "for twitch, youtube and kick; state is connected, connecting, failed or off.",
                    "fields": ["places"]},
    "chat.pinned": {"group": "chat", "about": "A chat line was pinned on stream (chat.pin). until: when it comes down, "
                    "in seconds since 1970, or null until unpinned.", "fields": ["platform", "id", "until"]},
    "sprouts.changed": {"group": "plugin", "about": "A Sprout started, ended or joined the line, or your Sprouts "
                        "changed: read sprouts.list again.", "fields": []},
    "chatbot.changed": {"group": "chat", "about": "The Chat Bot changed: timersPaused (chatbot.timers), automod (Auto "
                        "Mod on or off), games (chatbot.games: the points games on or off), or neither when commands "
                        "were added, removed or renamed (read chatbot.list again).",
                        "fields": ["timersPaused", "automod", "games"]},
    "chatbot.unfollows.changed": {"group": "chat", "about": "The Unfollows list changed (a look found who left "
                                  "or came back): read chatbot.unfollows again.", "fields": []},
    "poll.changed": {"group": "chat", "about": "The poll started, got votes or ended: as poll.status's poll.",
                     "fields": ["title", "choices", "totals", "byPlace", "open", "winners"]},
    "prediction.changed": {"group": "chat", "about": "The Twitch prediction changed: as poll.status's prediction.",
                           "fields": ["id", "title", "outcomes", "state", "winner"]},
    "moderation.needs": {"group": "chat", "about": "What waits on you as a Twitch moderator changed (moderation.needs "
                         "has the list): kind is held, unban, suspicious or warned.", "fields": ["kind", "count"]},
    "chat.modes.changed": {"group": "chat", "about": "Chat modes changed (chat.modes.set): places as chat.modes.get.",
                           "fields": ["places"]},
    "chat.unpinned": {"group": "chat", "about": "The pinned chat line came down (chat.unpin or its seconds ran out).",
                      "fields": ["platform", "id"]},
    # Store plugins' own events (group "plugin").
    "crittercatch.changed": {"group": "plugin", "plugin": "Critter Catch", "about": "Something to read again, at most "
                             "once a second: game (crittercatch.get) and/or keepers (crittercatch.keepers, .keeper, "
                             ".critter and .shop).", "fields": ["what"]},
    "break.started": {"group": "plugin", "plugin": "Break & End Guard", "about": "A break started.",
                      "fields": ["onBreak", "breakLeft", "nextBreakIn", "endIn"]},
    "break.ended": {"group": "plugin", "plugin": "Break & End Guard", "about": "A break ended.",
                    "fields": ["onBreak", "breakLeft", "nextBreakIn", "endIn"]},
    "stream.limit": {"group": "plugin", "plugin": "Break & End Guard", "about": "The stream limit is close.",
                     "fields": []},
    "ad.started": {"group": "plugin", "plugin": "Break & End Guard",
                   "about": "A Twitch ad started, during a break or the end.", "fields": ["seconds", "during"]},
    "ad.ended": {"group": "plugin", "plugin": "Break & End Guard",
                 "about": "The Twitch ad finished.", "fields": ["seconds", "during"]},
    "end.changed": {"group": "plugin", "plugin": "Break & End Guard",
                    "about": "The ending moved on a step: ad, wait, raid, offline or stopped.",
                    "fields": ["step", "seconds", "raid", "raidLogin", "list"]},
    "move.changed": {"group": "plugin", "plugin": "Move", "about": "Something's Move played: it's away (moved) or home.",
                     "fields": ["source", "in", "at", "sprig"]},
    "countdown.changed": {"group": "plugin", "plugin": "Countdown", "about": "A countdown changed.",
                          "fields": ["source", "seconds", "running", "done", "text"]},
    "countdown.done": {"group": "plugin", "plugin": "Countdown", "about": "A countdown reached 0 on screen.",
                       "fields": ["source"]},
    "goal.changed": {"group": "plugin", "plugin": "Goal tracker",
                     "about": "A goal's count or target changed (a sub, follow or cheer, a hotkey or an app).",
                     "fields": ["goals"]},
    "deaths.changed": {"group": "plugin", "plugin": "Death count", "about": "The death count changed.",
                       "fields": ["count"]},
    "nowplaying.changed": {"group": "plugin", "plugin": "Now playing",
                           "about": "The song changed, paused or jumped while the card is on screen.",
                           "fields": ["playing", "title", "artist", "album", "app", "length", "position"]},
    "pngtuber.expression": {"group": "plugin", "plugin": "PNGtuber", "about": "The expression changed.",
                            "fields": ["expression"]},
    "phone.keyframe": {"group": "phone", "about": "The engine just opened this Phone leaf's stream: the phone sends "
                       "a keyframe now (at most once a second per leaf).", "fields": ["code"]},
    "phone.tally": {"group": "phone", "about": "A Phone leaf went on or off air (showing in a bloom on air while "
                    "live or recording): the phone shows its On Air dot.", "fields": ["code", "onAir"]},
    "phone.away": {"group": "phone", "about": "Camera From Anywhere's state changed for a Phone Camera leaf: off, "
                   "connecting, watching (ready for the phone), in use (the leaf shows the call), no internet, taken "
                   "over (another SprigCast with this phone's key) or pair again.", "fields": ["code", "on", "room", "state"]},
    "phone.health": {"group": "phone", "about": "How far behind this PC is taking a phone's stream, about once a "
                     "second while behind, then once with 0: the phone eases its bitrate off (it needn't poll /health). "
                     "soundBehindMs: how much later its sound arrives than its picture of the same moment (null: "
                     "not known); also sent while that is 200 ms or more either way.",
                     "fields": ["code", "behindMs", "soundBehindMs"]},
    "phone.usb": {"group": "phone", "about": "A phone plugged in by cable now reaches this PC at 127.0.0.1 (adb "
                  "reverse of the page's and the API's ports), or no longer does (unplugged, adb stopped): the app "
                  "can move over to the cable without waiting for its next look.", "fields": ["usb", "model"]},
    "replay.started": {"group": "plugin", "plugin": "Instant replay", "about": "A replay started playing.",
                       "fields": ["source", "sourceId", "seconds", "speed"]},
    "replay.ended": {"group": "plugin", "plugin": "Instant replay", "about": "A replay ended.",
                     "fields": ["source", "sourceId", "reason"]},
    "replay.saved": {"group": "plugin", "plugin": "Instant replay",
                     "about": "Save This Replay wrote its file (file is empty, with error, when it couldn't).",
                     "fields": ["source", "sourceId", "file"]},
    "snap.taken": {"group": "plugin", "plugin": "Snap", "about": "A screenshot became a polaroid on stream.",
                   "fields": []},
    "timer.changed": {"group": "plugin", "plugin": "Stream timer", "about": "A stream timer changed.",
                      "fields": ["source", "mode", "seconds", "running", "done", "text"]},
    "timer.done": {"group": "plugin", "plugin": "Stream timer", "about": "A countdown reached 0 on screen.",
                   "fields": ["source"]},
}


# What the looking actions answer: field, type, about (the obs-websocket "response fields" for each). A test runs
# each one and checks its answer has exactly these fields at the top, so this can't drift from the code.
ANSWERS: dict[str, list[tuple[str, str, str]]] = {
    "app.actions": [("actions", "array", "{do, about, fields} for every action, plugins' too")],
    "app.info": [("app", "string", "SprigCast"), ("version", "string", "e.g. 0.5.0"),
                 ("build", "string", "the name people see, e.g. Beta 0.5 test build 42"),
                 ("api", "integer", "the API version"), ("preview", "boolean", "true until the API settles"),
                 ("shapes", "array", "the shapes that are on: horizontal, vertical"),
                 ("canvases", "array", "{id, width, height, fps, enabled} for each shape"),
                 ("events", "array", "the event groups"), ("features", "array", "every feature name (see Features)"),
                 ("streaming", "boolean", "SprigCast itself is sending a stream (not the channel live from a phone or "
                  "another program)"), ("recording", "boolean", "SprigCast is recording")],
    "app.protocol": [("app", "string", "SprigCast"), ("actions", "array", "this page, for programs (and more keys: "
                      "see protocol.json)")],
    "app.stats": [("activeFps", "number", "frames per second now"),
                  ("averageFrameRenderTime", "number", "ms to draw a frame"),
                  ("renderSkippedFrames", "integer", "frames the drawing missed"),
                  ("memoryUsage", "number", "MB SprigCast uses"), ("cpuUsage", "number", "% of the whole PC"),
                  ("availableDiskSpace", "number", "MB free where recordings go"),
                  ("recordDirectory", "string", "where recordings go"),
                  ("helperRestarts", "integer", "times SprigCast's helper programs restarted since it opened")],
    "bloom.current": [("onAir", "object", "for each shape, {id, name} of the bloom on air, or null")],
    "blooms.list": [("blooms", "array", "{id, name, shapes: {horizontal: id, vertical: id}, onAir, folder (always null), live (Show on Live)}"),
                    ("onAir", "object", "for each shape, the id of the bloom on air")],
    "camera.status": [("on", "boolean", "SprigCast Camera is on")],
    "clips.status": [("on", "boolean", "clips are kept ready"), ("seconds", "integer", "how long a clip is (5-600)"),
                     ("shapes", "string", "which shapes clips take"),
                     ("tracks", "array", "the sound tracks a clip keeps: 0 the Clips mix, 1-5 the tracks"),
                     ("trackNames", "array", "names for 0-5, as Settings shows them"),
                     ("last", "array", "the last clip's files")],
    "filters.kinds": [("kinds", "array", "{kind, label, media, settings: [{key, label, type, default, min, max}]}")],
    "filters.list": [("filters", "array", "{id, name, kind, on, settings}, in order")],
    "gardens.list": [("garden", "string", "the one in use"), ("gardens", "array", "every garden's name")],
    "hotkey.list": [("hotkeys", "array", "{id, about}: ids for hotkey.run")],
    "item.status": [("visible", "boolean", "shown")],
    "items.list": [("shapes", "object", "for each shape, [{id, name, visible, locked, sprig}], top first")],
    "layout.get": [("bloom", "string", "its name"), ("id", "string", "its id"),
                   ("shapes", "object", "for each shape, {canvas: {width, height}, items: [{id, name, kind, sprig, "
                    "visible, shown, locked, x, y, scale_x, scale_y, rotation, align, crop, bounds, source_size, "
                    "size, corners, box}]}")],
    "media.list": [("media", "array", "what media.status says, for every video or sound file")],
    "media.status": [("media", "string", "its name"), ("id", "string", "its id"), ("file", "string", "the file"),
                     ("loop", "boolean", "loops"),
                     ("state", "string", "playing, paused, stopped, ended, or unloaded (its bloom hasn't been on "
                      "screen yet)"), ("position", "number", "seconds in (when loaded)"),
                     ("duration", "number", "seconds long (when loaded)"), ("video", "boolean", "has pictures"),
                     ("playlist", "array", "a sound file's playlist: its files in order (only when it has one)"),
                     ("shuffle", "boolean", "the playlist plays in a mixed order (only with a playlist)"),
                     ("track", "string", "the playlist's file now, as \"Name (2 of 5)\" (loaded, with a playlist)"),
                     ("tracks", "number", "how many files the playlist has (loaded, with a playlist)"),
                     ("loopList", "boolean", "the playlist starts over after its last file (only with a playlist)"),
                     ("crossfade", "number", "seconds the next file fades in over the last one, 0 off (only with a "
                      "playlist)"),
                     ("plays", "string", "a sound file: bloom (while a bloom it's in is on air), hand (Play or its "
                      "key) or open (from when SprigCast opens)"),
                     ("backOnAir", "string", "a sound file: restart or resume when its bloom is back on air"),
                     ("fadeIn", "number", "a sound file: seconds it fades in on play"),
                     ("fadeOut", "number", "a sound file: seconds it fades out on pause or stop")],
    "paths.list": [("path", "string", "the one in use"), ("paths", "array", "every path's name")],
    "places.list": [("places", "array", "{id, service, shape, on, bitrateKbps, name, fullName, ready, problem, size, "
                     "fps}, plus enhanced, enhancedMaxKbps, enhancedMaxTracks (0: Twitch decides) and bandwidth_test "
                     "where the service has them")],
    "plugins.list": [("plugins", "array", "{id, plugin, name, version, enabled, actions}")],
    "record.status": [("on", "boolean", "recording"), ("seconds", "number", "for how long (when on)"),
                      ("path", "string", "the file (when on)"),
                      ("files", "array", "every file being written, one per canvas (when on)"),
                      ("paused", "boolean", "paused (when on)")],
    "record.stop": [("file", "string", "the first file, as it is being written"),
                    ("files", "array", "every file, one per canvas (record.saved gives their last names)")],
    "phone.log": [("saved", "integer", "how many lines were kept")],
    "details.get": [("platform", "string", "twitch, youtube or kick"), ("title", "string", "the title"),
                    ("category", "object", "{id, name}, or null when none (Twitch, Kick)"),
                    ("tags", "array", "the tags (Twitch, YouTube)"),
                    ("canCategory", "boolean", "details.categories works here (Twitch, Kick)"),
                    ("canTags", "boolean", "tags can be set here (Twitch, YouTube; Kick has none)"),
                    ("limits", "object", ("{title, tags, tagLength, tagLetters}: most letters in a title, most "
                                          "tags and letters per tag (Twitch), letters of all tags together "
                                          "(YouTube); null where none")),
                    ("description", "string", "YouTube"), ("privacy", "string", "YouTube: public, unlisted, private"),
                    ("latency", "string", "YouTube: normal, low, ultraLow (the stream's latency, your last pick)"),
                    ("videoCategoryId", "string", "YouTube: its category id (\"\" = left as it is)"),
                    ("videoCategories", "array", "YouTube: {id, name} for each category"),
                    ("waiting", "boolean", "YouTube: a stream is waiting (false: Save makes one)"),
                    ("youtubePrivacy", "string", ("YouTube: the privacy the waiting stream really has there "
                                                  "(privacy is your choice for it); null with nothing waiting")),
                    ("note", "string", "what didn't go through, or where the details came from (when any)")],
    "details.categories": [("categories", "array", "{id, name} for each match, at most 12")],
    "phone.streamKeys": [("waiting", "boolean", "the PC is still asking the person: ask again in 2 s"),
                         ("places", "array", ("after Send: {place, service (twitch, youtube or kick), name, "
                                              "shape, server, key} for each place with a saved key"))],
    "phone.cameras": [("cameras", "array", "{source, sourceId, name, kind (camera or screen), url (the phone's page, https; empty without a "
                                         "home network), code (the leaf's code: phone.keyframe and phone.health name it), "
                                         "fingerprint (SHA-256 of the page's certificate, hex: pin it), live (a phone is "
                                         "sending now), state, paired, streamCaps (what /stream takes, as /caps; rotation sprg1 "
                                         "when SprigCast reads turn notes), battery ({pct, charging} as phone.update last said, "
                                         "or null), onAir (showing in a bloom on air while live or recording), "
                                         "away (Phone Camera leaves: {on, room, state} of Camera From Anywhere, state "
                                         "as event phone.away)}"),
                      ("pcId", "string", "this PC's id (16 hex; mDNS _sprigcast._tcp says it as id=)"),
                      ("usb", "boolean", "an Android phone reaches this PC by cable (adb reverse of the page's and the "
                                         "API's ports): the app can try 127.0.0.1 first")],
    "phone.away": [("on", "boolean", "the switch is on"),
                   ("secret", "string", "on: 32 bytes, base64url without padding; room = first 16 letters of "
                                        "b64u(HMAC-SHA256(secret, \"room\")), pass = b64u(HMAC(secret, \"pass\"))"),
                   ("room", "string", "on: the guest link room the phone joins as its guest")],
    "phone.thumb": [("jpeg", "string", "the picture, JPEG as base64"), ("width", "integer", "its width"),
                    ("height", "integer", "its height")],
    "stream.marker": [("ok", "boolean", "marked"), ("where", "array", "what got it: recording, twitch")],
    "phone.addLeaf": [("source", "string", "the new leaf's name"), ("sourceId", "string", "its id, for phone.cameraKey"),
                      ("name", "string", "the new leaf's name"), ("kind", "string", "camera or screen"),
                      ("code", "string", "the leaf's code"), ("bloom", "string", "the bloom it went in"),
                      ("visible", "boolean", "false when it was added hidden, because SprigCast is live or recording")],
    "phone.cameraKey": [("url", "string", "the phone's page for this leaf (https; empty without a home network)"),
                        ("key", "string", "send it as X-Key, as a phone that typed the pairing code would"),
                        ("fingerprint", "string", "SHA-256 of the page's certificate (DER, hex): trust only that one"),
                        ("pcId", "string", "this PC's id")],
    "chat.recent": [("lines", "array", "chat.received's fields for each line, oldest first"),
                    ("reading", "object", "twitch, youtube, kick: live, connecting, waiting: <why> or offline: <why>")],
    "chat.status": [("places", "array", ("{platform, state, why?} for twitch, youtube, kick; state: connected, "
                                         "connecting, failed or off. tiktok too while TikFinity is linked, with send: "
                                         "true when chat.send takes tiktok"))],
    "automod.get": [("settings", "object", "Auto Mod's settings: on, act, places, level (light, balanced, strict or "
                                           "custom; setting one of the first three sets every rule and its numbers), "
                                           "action, timeout_s, warning, rules, rule_actions (a filter's own "
                                           "action: {rule: {action, seconds}}; action \"default\" takes it out), "
                                           "rule_warnings ({rule: text}), ladder, ladder_steps, bot_ban, "
                                           "bot_phrases, words, sites and the limits"),
                    ("done", "object", "since SprigCast opened: matched, acted, failed, held_back, warn, delete, timeout, "
                                       "ban (how many of each), rules (by rule)"),
                    ("rules", "array", "the rule keys, in the order they're checked"),
                    ("actions", "array", "observe, warn, delete, timeout, ban")],
    "chat.checkNow": [("checking", "array", "the chats being read (twitch, youtube, kick); only those waiting for "
                                            "a stream look again")],
    "chat.delete": [("done", "string", "delete: the place did it"),
                  ("queued", "string", "delete: sent on (in a batch, where the answer can't wait)")],
    "chat.timeout": [("done", "string", "timeout: the place did it"),
                  ("queued", "string", "timeout: sent on (in a batch, where the answer can't wait)")],
    "chat.ban": [("done", "string", "ban: the place did it"),
                  ("banId", "string", "YouTube only: the ban's id, for chat.unban"),
                  ("queued", "string", "ban: sent on (in a batch, where the answer can't wait)")],
    "chat.unban": [("undone", "boolean", "the place lifted the ban"),
                   ("queued", "boolean", "sent on (in a batch, where the answer can't wait)")],
    "chat.pin": [("platform", "string", "the line's platform"), ("id", "string", "the line's id"),
                 ("until", "number", "when it comes down (seconds since 1970), or null until unpinned")],
    "chat.unpin": [("platform", "string", "the line that was pinned (empty if none)"),
                   ("id", "string", "its id (empty if none)")],
    "rewards.list": [("rewards", "array", "{reward, rewardId, platform, cost, on, paused, mine, prompt, needsInput, "
                      "cooldownSeconds, maxPerStream, maxPerViewer, skipQueue, color}, SprigCast's own first")],
    "sounds.list": [("sounds", "array", "{id, name, kind, muted, volumeDb, balance, monitor, vodSafe, musicMode, type}"),
                    ("ducking", "boolean", "Ducking is on"),
                    ("soundTypes", "array", "your Sound types in order: {name, color}")],
    "chatbot.list": [("commands", "array", "{name, about?, level, alsoDoes?, on, places, group?, asks?, refused?}"),
                     ("timers", "array", "{id, name, everyMin, on, places, refused?} (refused: {place: why} for a line "
                      "a place turned down last time)"), ("timersPaused", "boolean", "timed messages paused"),
                     ("youtubeLines", "object", "today's bot lines on YouTube (its chat costs quota): {day, sent, games, "
                      "limit, gameLimit, quotaGone}"),
                     ("automod", "object", "{on}"), ("games", "object", "{on}: the points games")],
    "chatbot.games": [("on", "boolean", "the points games are on"),
                      ("pointsOn", "boolean", "Points are on (the games need them)")],
    "chat.modes.get": [("places", "object", "{twitch: {slow, followersOnly, subsOnly, emoteOnly, shield}}: only places "
                                            "an app may set")],
    "automod.bans": [("bans", "array", "{id, when, platform, user, rule, text, places, undone}, newest first")],
    "moderation.needs": [("held", "array", "{id, userId, user, text, why, at}: lines Twitch's AutoMod held"),
                         ("unban", "array", "{id, userId, user, text, at}: unban requests"),
                         ("suspicious", "array", "{userId, user, status, why, evader, sharedBans, lines, at}"),
                         ("warned", "integer", "how many still have to accept a warning")],
    "poll.status": [("poll", "object", "{title, choices, seconds, places, started, ends, open, totals, byPlace, failed, "
                                       "winners} or null"),
                    ("prediction", "object", "{id, title, outcomes [{id, title, users, points}], window, started, "
                                             "state, winner} or null")],
    "shop.get": [("on", "boolean", "the shop is open"), ("sayInChat", "boolean", "yes and no are said in chat"),
                 ("items", "array", "{id, name, cost, about, ok, also, stock, each, cooldown_s, level, places, on}"),
                 ("waiting", "array", "{n, kind, key, name, what, cost, at, id, note}: waiting for your OK")],
    "blockedWords.sync": [("toTwitch", "integer", "words added to Twitch"),
                          ("fromTwitch", "integer", "words added to Auto Mod"),
                          ("failed", "integer", "words Twitch turned down")],
    "moderation.channels": [("channels", "array", "{id, login, name}: channels your Twitch account moderates")],
    "audioSplit.get": [("on", "boolean", "App Split is on"),
                       ("channels", "array", ("{name, on, mode, mixed, streamDb, headphoneDb, apps, devices "
                                              "[{device, soundId}], soundIds}: Music, SFX, TTS, Voice")),
                       ("modes", "array", "stream, me, both")],
    "sprouts.list": [("sprouts", "array", "{id, name, on}"),
                     ("running", "array", "{id, sprout, name, user, platform, step, skipped, trying}"),
                     ("waiting", "array", "the same, the next first")],
    "sprouts.run": [("running", "array", "as sprouts.list"), ("waiting", "array", "as sprouts.list")],
    "sprouts.signal": [("started", "integer", "how many it started")],
    "sprouts.values": [("values", "array", "{name, kind, start, each, lasts, now (null when each viewer has one), viewers}")],
    "sprouts.setValue": [("now", "string", "what it is now, as its kind holds it")],
    "sprouts.stop": [("stopped", "integer", "how many were running")],
    "chatbot.stats": [("commands", "object", "{name: {used, top}} this stream"), ("timers", "object", "{id: times sent}"),
                      ("never", "array", "turned-on commands nobody used"), ("last", "object", "the stream before's")],
    "chatbot.try": [("reply", "string", "what the bot would say (empty: nothing)"),
                    ("does", "array", "what Also Does would do"), ("why", "string", "why there's no reply")],
    "chatbot.quotes": [("quotes", "array", ("{id, text, addedBy, platform, game, at} newest first (id = the "
                                            "quote's number, kept for good)")),
                       ("total", "integer", "quotes matching search"), ("all", "integer", "quotes in the book"),
                       ("changed", ["object", "null"], "the quote added or changed; null when none")],
    "crittercatch.get": [("critter", ["object", "null"], "{name, number, rarity, glimmer, level, secondsLeft, caughtBy, "
                          "types, health}: health 0 to 1; null when none is on screen"),
                         ("paused", "boolean", "no visits until resumed"),
                         ("nextInSeconds", ["integer", "null"], "until the next visit; null when none is planned"),
                         ("top", "array", "{name, caught}: this month's top three Keepers"),
                         ("keepers", "integer", "how many Keepers have a Field Journal"),
                         ("live", "boolean", "visits come by themselves"),
                         ("visits", "integer", "critters that visited this stream"),
                         ("caught", "integer", "catches this stream"),
                         ("glimmers", "integer", "Glimmers caught this stream")],
    "crittercatch.keepers": [("keepers", "array", "{keeperId, keeper, place, caught, glimmers, month, title, partner}: "
                              "keeper is the viewer's name, caught and glimmers count different critters, partner is "
                              "{number, glimmer, level} or null"),
                             ("total", "integer", "Keepers matching search")],
    "crittercatch.keeper": [("keeperId", "string", "as asked"), ("keeper", "string", "the viewer's name"),
                            ("place", "string", "twitch, youtube, kick or tiktok"),
                            ("caught", "integer", "different critters caught"),
                            ("glimmers", "integer", "different Glimmers caught"),
                            ("month", "integer", "catches this month"),
                            ("title", "string", "their Keeper title (empty: none yet)"),
                            ("partner", ["object", "null"], "{number, glimmer, level, xp, xpNeeded, growsAt, health, "
                             "fullHealth, effect}: growsAt is null when it's full grown, health is 0 to 1 of fullHealth, "
                             "effect is its status effect (empty: none); null when they have no partner"),
                            ("items", "array", "{id, name, kind, count}: what they carry; every Basket is listed, count "
                             "0 or more"),
                            ("numbers", "array", "the numbers of the critters caught"),
                            ("glimmerNumbers", "array", "the numbers caught as a Glimmer"),
                            ("levels", "object", "number: the highest level they caught it at")],
    "crittercatch.critter": [("number", "integer", "as asked"), ("count", "integer", "how many Keepers have it"),
                             ("keepers", "array", "the first six, as crittercatch.keepers, with caughtLevel (0: not "
                              "known)")],
    "crittercatch.guide": [("critters", "array", "{number, name, rarity, types, stage, entry, kind, home, snack, "
                            "strong, weak, growsFrom, growsInto, growsAt}, in number order"),
                           ("pictures", "string", "changes when any crittercatch.picture does")],
    "crittercatch.shop": [("open", "boolean", "viewers can buy now"),
                          ("items", "array", "{id, name, kind, does, points}: kind is basket, healing, energy or cure, "
                           "points is the price of one in Chat Bot Points")],
    "crittercatch.picture": [("webp", "string", "the picture in base64")],
    "acorns.special": [("played", "string", "the special's id")],
    "acorns.get": [("paused", "boolean", "viewers' throws are paused"), ("onStream", "boolean", "Acorn Toss is on stream now"),
                   ("onScreen", "integer", "throws flying or splatted now")],
    "acorns.pause": [("paused", "boolean", "true")],
    "acorns.resume": [("paused", "boolean", "false")],
    "acorns.togglePause": [("paused", "boolean", "paused now")],
    "giveaway.get": [("giveaway", "object", "{open, cost, most, tickets, people}, or null when none runs")],
    "giveaway.open": [("giveaway", "object", "{open, cost, most, tickets, people}, or null when none runs")],
    "giveaway.close": [("giveaway", "object", "{open, cost, most, tickets, people}, or null when none runs")],
    "giveaway.draw": [("winner", "object", "{user, platform, tickets}, or null when nobody holds a ticket"), ("giveaway", "object", "{open, cost, most, tickets, people}, or null when none runs")],
    "giveaway.end": [("people", "integer", "how many were still in"), ("refunded", "boolean", "points given back")],
    "bet.get": [("bet", "object", "{title, locked, choices: [{name, points, people}]}, or null when none runs")],
    "bet.open": [("bet", "object", "{title, locked, choices: [{name, points, people}]}, or null when none runs")],
    "bet.lock": [("bet", "object", "{title, locked, choices: [{name, points, people}]}, or null when none runs")],
    "bet.settle": [("choice", "string", "the winning choice's name"), ("pool", "integer", "points put in, in all"),
                   ("winners", "integer", "how many were on it"),
                   ("top", "object", "{user, points}: the biggest winner, or null"),
                   ("returned", "boolean", "nobody was on it: every bet given back")],
    "bet.cancel": [("returned", "integer", "how many bets were given back")],
    "points.get": [("user", "string", "their name"), ("platform", "string", "where they chat"),
                   ("points", "integer", "to spend now"), ("month", "integer", "earned this month"),
                   ("earned", "integer", "earned all time"), ("rank", "integer", "place on this month's board (0: none)")],
    "points.top": [("period", "string", "as asked"),
                   ("top", "array", "{user, platform, score, points}, highest first: score is for the period")],
    "points.games": [("on", "boolean", "the points games are on"),
                     ("games", "object", "{roulette, slots, coinflip, duel, pot}: each game's own on")],
    "points.bigWins": [("wins", "array", "{user, platform, best}: this month's biggest single wins, biggest first"),
                       ("streak", ["object", "null"], "{user, best}: the longest win streak; null when none")],
    "chatbot.raffle": [("entries", "integer", "how many joined"),
                       ("winner", ["object", "null"], "{user, platform} with draw true; null when nobody joined")],
    "chatbot.unfollows": [("on", "boolean", "tracking unfollows"), ("login", "string", "the Twitch account"),
                          ("checked", "integer", "last look, Unix seconds (0: not yet)"),
                          ("followers", "integer", "followers at the last look"),
                          ("problem", "string", "why the last look didn't work (empty when it did)"),
                          ("unfollows", "array", "{id, name, left, back} newest first; left/back Unix seconds, back 0 "
                           "until they follow again")],
    "chatbot.saps": [("saps", "array", "{name, site, style, cacheS, hasKey, preset}; never keys or links")],
    "leafRecord.list": [("leaves", "array", "{leafId, leaf, sounds [{soundId, sound}]}: leaves with a file of their own"),
                        ("most", "integer", "how many can at once here (3, or 1 on the CPU)"),
                        ("recording", "boolean", "recording now (changes wait until it stops)")],
    "source.get": [("id", "string", "its id"), ("name", "string", "its name"), ("kind", "string", "its kind"),
                   ("settings", "object", "its settings, as source.set takes them"),
                   ("loaded", "boolean", "running now"),
                   ("state", "string", "what it's doing, e.g. capturing 1920x1080 (when loaded)"),
                   ("size", "array", "[width, height] it draws at (when loaded)"),
                   ("cameraSize", "array", "[width, height] the camera sends (a camera, when loaded)"),
                   ("asleep", "boolean", "resting while off screen (when loaded)")],
    "sources.list": [("sources", "array", "{id, name, kind, filters (how many)}")],
    "sprigs.list": [("sprigs", "array", "{id, name, state, states, shapes}")],
    "stream.status": [("on", "boolean", "live"), ("seconds", "number", "for how long (when on)"),
                      ("frames", "integer", "frames sent (when on)"), ("skipped", "integer", "frames skipped (when on)"),
                      ("bytes", "integer", "bytes sent (when on)"),
                      ("reconnecting", "boolean", "a place is trying again (when on)"),
                      ("places", "array", "each place on its own: {place, name, service, shape, state, ...}")],
    "transition.get": [("kind", "string", "the usual transition"), ("ms", "integer", "how long"),
                       ("easing", "string", "its easing"), ("unmatched", "string", "what a Move does with "
                       "something only one bloom has"), ("kinds", "array", "every kind"),
                       ("easings", "array", "every easing"), ("unmatched_choices", "array", "every unmatched word")],
}


def known_event(name: str) -> bool:
    """Whether an app may ask for this event by name: one SprigCast sends, or one from a plugin that's added
    (its first word is a plugin's actions' or events' first word)."""
    if name in EVENTS:
        return True
    from sprigcast.control import native

    head = name.split(".", 1)[0]
    return head in native._PLUGIN_EVENTS or any(a.split(".", 1)[0] == head for a in native._PLUGIN_ACTIONS)


ERROR_CODES: dict[str, str] = {
    "bad_request": "A field is missing or has the wrong type or value; field and reason say which and why.",
    "not_found": "No such bloom, sprig, item, sound, source, filter or place; what and name say what was asked for.",
    "not_allowed": "It can't be done here, e.g. putting a sprig on air.",
    "busy": "Already doing it (already live), or the name is taken (reason already_exists).",
    "unknown_action": "No such action.",
    "doctor_warnings": "Going live or recording would have asked first: nothing started; warnings lists why, "
                       "force: true goes ahead.",
    "places_differ": "stream.start was given places and the places switched on aren't exactly those: nothing "
                     "started; places lists the ones switched on.",
    "plugin_missing": "The action comes with a store plugin that isn't added; the message names it.",
    "declined": "The person at the PC said no (Don't Send), or no one answered in time: nothing was sent.",
    "failed": "Something went wrong inside SprigCast.",
}

ERROR_REASONS: dict[str, str] = {
    "missing": "A field that's needed wasn't sent.",
    "empty": "A field was sent empty.",
    "wrong_type": "A field has the wrong type (text where a number goes...).",
    "out_of_range": "A number is outside what the field takes.",
    "not_one_of": "A word the field doesn't take.",
    "already_exists": "Something already has that name.",
    "already_running": "It's already going (live, recording).",
    "conflict": "Two spellings of one field (bloom and bloomId) name different things.",
    "not_mine": "Twitch and Kick let only the app that made a reward change it, and SprigCast didn't make this one.",
    "needs_affiliate": "The channel needs Twitch Affiliate or Partner for this (channel points, polls, predictions).",
    "missing_scope": "The sign-in is missing a permission; scope names it, and Settings › Going Live › Destinations reconnects.",
    "not_paired": "Only a paired device (Settings › Connections) may ask this, not a web link or password sign-in.",
}

CLOSE_CODES: dict[int, str] = {
    1001: "SprigCast closed, or its API was turned off (app.closing came first).",
    4002: "A message wasn't a JSON object.",
    4009: "Wrong password or key.",
    4010: "The app asked for an API version SprigCast doesn't speak (hello's apis lists them).",
    4011: "Wrong or expired pairing code, or too many wrong codes (pairing locks for a minute).",
}


def _actions(include_plugins: bool, store: list[tuple[str, str, dict[str, str], str]] | None = None,
             ) -> list[tuple[str, str, dict[str, str], str | None]]:
    from sprigcast.control import native

    found = [getattr(getattr(native.NativeApi, attr), "_action", None) for attr in dir(native.NativeApi)]
    out = [(name, about, fields, None) for name, about, fields in (f for f in found if f)]
    built_in = {a[0] for a in out}
    if store is not None:
        out += [a for a in store if a[0] not in built_in]
    elif include_plugins:
        out += [(a.name, a.about, a.fields, a.module.removeprefix("sprigcast_plugin_") or None)
                for a in native._PLUGIN_ACTIONS.values() if a.name not in built_in]
    return sorted(out, key=lambda a: a[0])


_STORE_SCRIPT = """
import importlib, json, pkgutil, sys
import sprigcast.store as store
from sprigcast.control import native
for m in pkgutil.iter_modules(store.__path__):
    importlib.import_module("sprigcast.store." + m.name)
importlib.import_module("sprigcast.community")
from sprigcast import quick_looks
from sprigcast.events import register_actions
register_actions()
quick_looks.register_actions()
from sprigcast import voice_actions
voice_actions.register_actions()
from sprigcast import effects
effects.load_all()  # (user 2026-12-27) the filters that were plugins: built in, so no "plugin" on their actions
built = {"sprigcast_plugin_" + pid for pid in effects.BUILT_IN}
names = native._store_action_plugins()
json.dump([[a.name, a.about, a.fields, None if a.module in built else names.get(a.name) or a.module.rsplit(".", 1)[-1]]
           for a in native._PLUGIN_ACTIONS.values()], sys.stdout)
"""


def store_plugin_actions() -> list[tuple[str, str, dict[str, str], str]]:
    """Every store plugin's actions, with the plugin's name ("Barrel Roll"). The plugins are loaded in a separate
    Python, so loading them here doesn't add their actions, hotkeys or menus to this one."""
    import os
    import subprocess

    env = {**os.environ, "QT_QPA_PLATFORM": "offscreen",
           "PYTHONPATH": os.pathsep.join([str(Path(__file__).resolve().parents[2]), os.environ.get("PYTHONPATH", "")])}
    done = subprocess.run([sys.executable, "-c", _STORE_SCRIPT], capture_output=True, text=True, env=env,
                          timeout=300, check=True)
    return [(name, about, fields, plugin) for name, about, fields, plugin in json.loads(done.stdout)]


def protocol(include_plugins: bool = True, app_version: bool = True,
             store: list[tuple[str, str, dict[str, str], str]] | None = None) -> dict[str, Any]:
    """Everything about the API in one object. docs/api/protocol.json is this without the version, with every
    store plugin's actions (store); a running SprigCast's has the plugins that are added."""
    from sprigcast.control import native

    out: dict[str, Any] = {"app": "SprigCast"}
    if app_version:
        from sprigcast import __version__

        out["version"] = __version__
    out.update({
        "api": native.API_VERSION, "apis": list(native.APIS), "preview": native.PREVIEW,
        "connect": {"path": "/sprigcast", "defaultPort": 4455, "webLinks": "/api/<action>"},
        "eventGroups": [{"group": g, "highVolume": g in native.HIGH_VOLUME}
                        for g in (*native.EVENT_GROUPS, *native.HIGH_VOLUME)],
        "events": [{"name": name, **{k: v for k, v in info.items() if k != "fields"}, "fields": info["fields"],
                    "fieldTypes": {f: event_field_type(f) for f in info["fields"]}}
                   for name, info in sorted(EVENTS.items())],
        "errorCodes": [{"code": c, "about": a} for c, a in ERROR_CODES.items()],
        "errorReasons": [{"reason": r, "about": a} for r, a in ERROR_REASONS.items()],
        "closeCodes": [{"code": c, "about": a} for c, a in sorted(CLOSE_CODES.items())],
        "features": list(native.FEATURES),
        "limits": {"steps": native.MAX_STEPS, "waitMs": native.MAX_WAIT_MS},
        "api1": {"camelCaseAnswers": [{"from": old, "to": new} for old, new in sorted(native.CAMEL_OUT.items())],
                 "keptAsTheyAre": sorted(native.KEEP_INSIDE),
                 "needValue": [{"action": a, "field": f, "toggle": t} for a, (f, t) in sorted(native.NEEDS_VALUE.items())]},
        "actionAliases": [{"name": new, "sameAs": old} for new, old in sorted(native.ACTION_ALIASES.items())],
        "idFields": [{"field": f, "for": base} for f, base in native.ID_FIELDS.items()],
        "actions": [],
    })
    for name, about, fields, plugin in _actions(include_plugins, store):
        entry: dict[str, Any] = {"name": name, "group": action_group(name), "about": about,
                                 "fields": [field_spec(name, f, words) for f, words in fields.items()],
                                 "looksOnly": name.endswith(native.LOOKING_SUFFIXES),
                                 "oneStep": name in native.BATCH_ACTIONS}
        if name in ANSWERS:
            entry["answers"] = [{"name": f, "type": t, "about": a} for f, t, a in ANSWERS[name]]
        if plugin:
            entry["plugin"] = plugin
        out["actions"].append(entry)
    return out


def _cell(text: Any) -> str:
    return str(text).replace("|", "\\|").replace("\n", " ")


def _field_cell(spec: dict[str, Any]) -> str:
    kind = spec["type"] if isinstance(spec["type"], str) else " or ".join(spec["type"])
    bits = [kind]
    if "values" in spec:
        bits = [" \\| ".join(f"`{v}`" for v in spec["values"])]
    if "min" in spec:
        bits.append(f"{spec['min']} to {spec['max']}")
    if "default" in spec:
        bits.append(f"default `{json.dumps(spec['default'])}`")
    return ", ".join(bits)


def _anchor(name: str) -> str:
    """The link GitHub gives a heading: `bloom.show` -> bloomshow, Barrel Roll -> barrel-roll."""
    return re.sub(r"[^a-z0-9_ -]", "", name.lower()).replace(" ", "-")


def _link(name: str) -> str:
    return f"[`{name}`](#{_anchor(name)})"


def _action_lines(entry: dict[str, Any]) -> list[str]:
    tags = [t for t, on in (("looks only", entry["looksOnly"]), ("can be in one_step", entry["oneStep"])) if on]
    lines = [f"#### `{entry['name']}`", "", entry["about"] + (f" *({', '.join(tags)})*" if tags else ""), ""]
    if entry["fields"]:
        lines += ["| Field | Needed | Type | About |", "| --- | --- | --- | --- |"]
        for f in entry["fields"]:
            about = f["about"] + (f" ({f['accepts']})" if "accepts" in f and f["accepts"] not in f["about"] else "")
            named = f"`{f['name']}`" + (f" or `{f['camelCase']}`" if "camelCase" in f else "")
            lines.append(f"| {named} | {'yes' if f['required'] else 'no'} | {_field_cell(f)} | {_cell(about)} |")
        lines.append("")
    if entry.get("answers"):
        lines += ["| Answer | Type | About |", "| --- | --- | --- |"]
        lines += [f"| `{f['name']}` | {f['type']} | {_cell(f['about'])} |" for f in entry["answers"]]
        lines.append("")
    example = {"id": "1", "do": entry["name"]}
    example.update({f["name"]: _example(f) for f in entry["fields"] if f["required"]})
    return lines + ["```json", json.dumps(example), "```", ""]


def reference_markdown(spec: dict[str, Any]) -> str:
    """docs/api/reference.md: every action, event, error and close code, written from protocol()."""
    from sprigcast.control import native

    own = [a for a in spec["actions"] if "plugin" not in a]
    store = [a for a in spec["actions"] if "plugin" in a]
    groups: dict[str, list[dict[str, Any]]] = {}
    for entry in own:
        groups.setdefault(entry["group"], []).append(entry)
    plugins: dict[str, list[dict[str, Any]]] = {}
    for entry in store:
        plugins.setdefault(entry["plugin"], []).append(entry)
    event_groups: dict[str, list[dict[str, Any]]] = {}
    for event in spec["events"]:
        event_groups.setdefault(event["group"] or "every app", []).append(event)
    group_order = [g for g in ("every app", *native.EVENT_GROUPS, *native.HIGH_VOLUME) if g in event_groups]

    lines = [
        "# SprigCast API reference",
        "",
        "<!-- Written by `python -m sprigcast.control.spec` from the actions in the code. Don't edit by hand:",
        "     tests/test_control_spec.py fails when this page is behind. -->",
        "",
        "Every action, field, answer, event and error, as SprigCast itself describes them. The same description, for "
        "programs, is [protocol.json](protocol.json); a running SprigCast also answers it as `app.protocol` and at "
        "`http://127.0.0.1:<port>/api/protocol.json`. How to connect and how messages look: "
        "[the control API](../control-api.md). Naming, versions and errors: [conventions](conventions.md).",
        "",
        f"API version {spec['api']}{' (preview)' if spec['preview'] else ''}.",
        "",
        "Each action lists its fields (what you send) and, where it looks something up, its answer (what comes back "
        "in `result`). An action that changes something answers with what it changed. Field names are shown as "
        "SprigCast declares them; a snake_case field also takes its camelCase spelling.",
        "",
        "## Contents",
        "",
        "- [Actions](#actions)",
    ]
    lines += [f"  - **{g}**: " + ", ".join(_link(e["name"]) for e in groups[g]) for g in sorted(groups)]
    if plugins:
        lines.append("- [Store plugin actions](#store-plugin-actions)")
        lines += [f"  - **[{p}](#{_anchor(p)})**: " + ", ".join(_link(e["name"]) for e in plugins[p])
                  for p in sorted(plugins)]
    lines += ["- [Other names](#other-names)", "- [Events](#events)"]
    lines += [f"  - [{g}](#{_anchor(g + ' events')})" for g in group_order]
    lines += ["- [Error codes](#error-codes)", "- [Error reasons](#error-reasons)", "- [Close codes](#close-codes)",
              "", "## Actions", ""]
    for group in sorted(groups):
        lines += [f"### {group}", ""]
        for entry in groups[group]:
            lines += _action_lines(entry)
    if plugins:
        lines += ["## Store plugin actions", "",
                  "These come with a store plugin. While it isn't added, the action answers `plugin_missing` naming "
                  "the plugin to add. `plugins.list` says which are added.", ""]
        for plugin in sorted(plugins):
            lines += [f"### {plugin}", ""]
            for entry in plugins[plugin]:
                lines += _action_lines(entry)
    lines += ["## Other names", "", "Newer names for older actions (both work):", ""]
    lines += [f"- `{a['name']}` is `{a['sameAs']}`" for a in spec["actionAliases"]]
    lines += ["", "Fields that name exactly one thing by its id, never by a name:", ""]
    lines += [f"- `{f['field']}` in place of `{f['for']}`" for f in spec["idFields"]]
    lines += ["", "## Events", "",
              "Ask for groups (`\"bloom\"`) or single events by name (`\"place.changed\"`) in `events`. With API 0 "
              "an event comes as `{\"event\": name, ...fields}`; with API 1 as `{\"event\", \"group\", \"data\", "
              "\"at\"}`, its fields under `data` in camelCase. High-volume groups come only when asked for by name.",
              ""]
    for group in group_order:
        high = " (high volume: only when asked for by name)" if group in native.HIGH_VOLUME else ""
        lines += [f"### {group} events", ""]
        if high:
            lines += [high.strip(" ()").capitalize() + ".", ""]
        lines += ["| Event | Fields | About |", "| --- | --- | --- |"]
        for event in event_groups[group]:
            fields = ", ".join(f"`{f}` {event['fieldTypes'][f]}" for f in event["fields"]) or "none"
            about = event["about"] + (f" ({event['plugin']} plugin)" if "plugin" in event else "")
            lines.append(f"| `{event['name']}` | {fields} | {_cell(about)} |")
        lines.append("")
    lines += ["## Error codes", "", "| Code | About |", "| --- | --- |"]
    lines += [f"| `{e['code']}` | {_cell(e['about'])} |" for e in spec["errorCodes"]]
    lines += ["", "## Error reasons", "", "| Reason | About |", "| --- | --- |"]
    lines += [f"| `{e['reason']}` | {_cell(e['about'])} |" for e in spec["errorReasons"]]
    lines += ["", "## Close codes", "", "| Code | About |", "| --- | --- |"]
    lines += [f"| `{e['code']}` | {_cell(e['about'])} |" for e in spec["closeCodes"]]
    return "\n".join(lines) + "\n"


def _example(spec: dict[str, Any]) -> Any:
    if "values" in spec:
        return spec["values"][0]
    kind = spec["type"] if isinstance(spec["type"], str) else spec["type"][0]
    if kind in ("number", "integer"):
        return spec.get("min", 1) if spec.get("min", 0) > 0 else 1
    return {"string": "Name", "boolean": True, "object": {}, "array": []}.get(kind, "Name")


DOCS = Path(__file__).resolve().parents[3] / "docs" / "api"


def written_files() -> dict[Path, str]:
    """The files `python -m sprigcast.control.spec` writes, and what goes in them."""
    spec = protocol(include_plugins=False, app_version=False, store=store_plugin_actions())
    return {DOCS / "protocol.json": json.dumps(spec, indent=2) + "\n", DOCS / "reference.md": reference_markdown(spec)}


if __name__ == "__main__":
    for path, text in written_files().items():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8", newline="\n")
        print(f"wrote {path}", file=sys.stderr)
